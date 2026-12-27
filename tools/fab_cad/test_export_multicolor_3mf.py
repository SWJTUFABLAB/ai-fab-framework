#!/usr/bin/env python3
"""Unit tests for tools/fab_cad/export_multicolor_3mf.py (RES-0028 & RES-0029)."""

from __future__ import annotations

import json
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from tools.fab_cad.export_multicolor_3mf import (
    BAMBU_A1_AMS_LITE_DEFAULT,
    PRINTER_PRESETS,
    PrinterProfile,
    SpoolSlot,
    estimate_ams_cost,
    export_multicolor_3mf,
    get_printer_profile,
    read_stl_mesh,
    recommend_multicolor_strategy,
    transform_mesh_part,
)


def _write_box_binary_stl(path: Path, x0: float, y0: float, z0: float, x1: float, y1: float, z1: float) -> None:
    """Write a watertight 12-triangle axis-aligned box as binary STL."""
    pts = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ]
    tris = [
        (0, 2, 1), (0, 3, 2),
        (4, 5, 6), (4, 6, 7),
        (0, 1, 5), (0, 5, 4),
        (2, 3, 7), (2, 7, 6),
        (0, 4, 7), (0, 7, 3),
        (1, 2, 6), (1, 6, 5),
    ]
    buf = bytearray(b"Box STL".ljust(80, b" "))
    buf += struct.pack("<I", len(tris))
    for a, b, c in tris:
        buf += struct.pack("<3f", 0.0, 0.0, 0.0)
        for idx in (a, b, c):
            buf += struct.pack("<3f", *pts[idx])
        buf += struct.pack("<H", 0)
    path.write_bytes(bytes(buf))


class TestMulticolor3MFExporter(unittest.TestCase):
    def test_export_single_composite_assembly_with_1based_extruders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stl_base = root / "base.stl"
            stl_inlay = root / "inlay_blue.stl"
            _write_box_binary_stl(stl_base, 0, 0, 0, 100, 50, 10)
            _write_box_binary_stl(stl_inlay, 10, 10, 10, 40, 30, 10.8)

            p_base = read_stl_mesh(stl_base, name="Sword_Base & Frame", extruder=1)
            p_inlay = read_stl_mesh(stl_inlay, name="Blade_Blue_Inlay", extruder=3)

            out_3mf = root / "sword_4color.3mf"
            res = export_multicolor_3mf(
                [p_base, p_inlay],
                out_3mf,
                profile=BAMBU_A1_AMS_LITE_DEFAULT,
                assembly_name="Minecraft_Sword",
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["part_count"], 2)
            self.assertEqual(res["used_extruder_slots_1based"], [1, 3])
            self.assertTrue(res["fits_bed"])

            with zipfile.ZipFile(out_3mf, "r") as zf:
                names = set(zf.namelist())
                self.assertEqual(
                    names,
                    {
                        "[Content_Types].xml",
                        "_rels/.rels",
                        "3D/3dmodel.model",
                        "Metadata/model_settings.config",
                        "Metadata/project_settings.config",
                    },
                )

                model_root = ET.fromstring(zf.read("3D/3dmodel.model"))
                self.assertEqual(model_root.attrib.get("unit"), "millimeter")
                ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
                build_items = model_root.findall("./m:build/m:item", ns)
                self.assertEqual(len(build_items), 1)
                self.assertEqual(build_items[0].attrib["objectid"], "4")

                ms_root = ET.fromstring(zf.read("Metadata/model_settings.config"))
                parts = ms_root.findall("./object/part")
                self.assertEqual(len(parts), 2)
                ext_vals = [p.find("./metadata[@key='extruder']").attrib["value"] for p in parts]
                self.assertEqual(ext_vals, ["1", "3"])

                proj = json.loads(zf.read("Metadata/project_settings.config").decode("utf-8"))
                self.assertEqual(proj["printer_model"], "Bambu Lab A1")
                self.assertEqual(proj["printer_settings_id"], "Bambu Lab A1 0.4 nozzle")
                self.assertEqual(proj["curr_bed_type"], "Textured PEI Plate")
                self.assertEqual(proj["enable_prime_tower"], "1")
                self.assertEqual(proj["default_wipe_tower_pos"], "1,1")
                self.assertIn("wipe_tower_x", proj)
                self.assertIn("wipe_tower_y", proj)
                self.assertEqual(len(ms_root.findall("./plate/model_instance")), 1)
                self.assertIsNotNone(res["wipe_tower_xy_mm"])
                self.assertEqual(len(proj["filament_colour"]), 4)
                self.assertEqual(proj["filament_colour"][2], "#33A8FF")

    def test_dual_dialect_export_includes_prusaslicer_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stl_a = root / "a.stl"
            stl_b = root / "b.stl"
            _write_box_binary_stl(stl_a, 0, 0, 0, 20, 20, 5)
            _write_box_binary_stl(stl_b, 0, 0, 5, 20, 20, 10)
            out_3mf = root / "core_one.3mf"

            prof = get_printer_profile("core-one")
            res = export_multicolor_3mf(
                [read_stl_mesh(stl_a, name="A", extruder=1), read_stl_mesh(stl_b, name="B", extruder=2)],
                out_3mf,
                profile=prof,
            )
            self.assertEqual(res["three_mf_dialect"], "dual")
            with zipfile.ZipFile(out_3mf, "r") as zf:
                self.assertIn("Metadata/model_settings.config", zf.namelist())
                self.assertIn("Metadata/Slic3r_PE_model.config", zf.namelist())
                slic3r_root = ET.fromstring(zf.read("Metadata/Slic3r_PE_model.config"))
                vols = slic3r_root.findall("./object/volume")
                self.assertEqual(len(vols), 2)
                self.assertEqual(vols[1].find("./metadata[@key='extruder']").attrib["value"], "2")

    def test_printer_presets_catalog_and_aliases(self) -> None:
        self.assertGreaterEqual(len(PRINTER_PRESETS), 22)
        self.assertEqual(get_printer_profile("a1").printer_model, "Bambu Lab A1")
        p3c = get_printer_profile("p3c")
        self.assertEqual(p3c.printer_model, "Bambu Lab P3C")
        self.assertEqual(p3c.bed_xyz_mm, (256.0, 256.0, 260.0))
        self.assertEqual(p3c.multicolor_capability, "toolchanger")
        self.assertEqual(p3c.max_slots, 7)
        self.assertEqual(p3c.active_chamber_temp_c, 0)
        self.assertEqual(p3c.pause_gcode, "M400 U1")
        self.assertEqual(get_printer_profile("h3c").pause_gcode, "M400 U1")
        self.assertEqual(get_printer_profile("ad5x").pause_gcode, "M25")
        self.assertEqual(get_printer_profile("k2-plus").pause_gcode, "PAUSE")
        self.assertEqual(get_printer_profile("cc2").pause_gcode, "M600")
        self.assertEqual(get_printer_profile("u1").multicolor_capability, "toolchanger")

    def test_h2d_dual_nozzle_overlap_ceiling_and_two_color_routing(self) -> None:
        h2d = get_printer_profile("h2d")
        # 310 mm X exceeds 300 mm dual-nozzle overlap -> physical_split
        too_wide = recommend_multicolor_strategy(
            h2d, num_colors=2, part_xyz_mm=(310.0, 200.0, 20.0), model_mass_g=150.0
        )
        self.assertEqual(too_wide.strategy, "physical_split")
        # 280 mm X fits dual-nozzle overlap -> multi_nozzle low-waste route
        fits = recommend_multicolor_strategy(
            h2d, num_colors=2, part_xyz_mm=(280.0, 200.0, 20.0), model_mass_g=150.0
        )
        self.assertEqual(fits.strategy, "multi_nozzle")

    def test_open_frame_printer_warns_on_abs_material(self) -> None:
        a1 = get_printer_profile("a1")
        rec = recommend_multicolor_strategy(
            a1, num_colors=2, part_xyz_mm=(100.0, 100.0, 20.0), model_mass_g=50.0, material="ABS"
        )
        self.assertTrue(any("ABS" in w for w in rec.warnings))

    def test_ams_cost_model_pixel_sword_worked_example(self) -> None:
        flush = estimate_ams_cost(colored_layers=3, colors_per_layer=4, purge_multiplier=0.6, model_mass_g=214.0)
        relief = estimate_ams_cost(colored_layers=20, colors_per_layer=4, purge_multiplier=0.6, model_mass_g=214.0)
        self.assertEqual(flush.total_swaps, 9)
        self.assertEqual(relief.total_swaps, 60)
        self.assertLess(flush.purge_waste_tuned_g, 4.0)
        self.assertGreater(relief.purge_waste_tuned_g, 15.0)
        self.assertLess(flush.extra_swap_time_min, 15.0)

    def test_strategy_router_pixel_sword_routes_to_face_down_flush(self) -> None:
        rec = recommend_multicolor_strategy(
            BAMBU_A1_AMS_LITE_DEFAULT,
            num_colors=4,
            part_xyz_mm=(240.0, 240.0, 26.0),
            model_mass_g=214.0,
            graphic_is_planar_single_face=True,
            colored_zone_height_mm=0.8,
            has_translucent_color=True,
        )
        self.assertEqual(rec.strategy, "face_down_flush")
        self.assertEqual(rec.recommended_color_depth_mm, 0.8)
        self.assertTrue(any("Flush into objects' infill" in tip for tip in rec.dfm_checklist))

    def test_strategy_router_refuses_gt4_colors_on_a1_ams_lite(self) -> None:
        rec = recommend_multicolor_strategy(
            BAMBU_A1_AMS_LITE_DEFAULT,
            num_colors=5,
            part_xyz_mm=(120.0, 120.0, 10.0),
            model_mass_g=80.0,
        )
        self.assertEqual(rec.strategy, "physical_split")
        self.assertTrue(any("exceeding" in w for w in rec.warnings))

    def test_strategy_router_refuses_excessive_swaps_on_3d_multicolor(self) -> None:
        rec = recommend_multicolor_strategy(
            BAMBU_A1_AMS_LITE_DEFAULT,
            num_colors=4,
            part_xyz_mm=(100.0, 100.0, 26.0),
            model_mass_g=80.0,
            graphic_is_planar_single_face=False,
            colored_zone_height_mm=26.0,
            layer_height_mm=0.2,
        )
        self.assertEqual(rec.strategy, "physical_split")
        self.assertGreater(rec.cost_estimate.total_swaps, 150)

    def test_strategy_router_z_only_routes_to_firmware_pause_code(self) -> None:
        ad5x = get_printer_profile("ad5x")
        rec = recommend_multicolor_strategy(
            ad5x,
            num_colors=3,
            part_xyz_mm=(80.0, 80.0, 12.0),
            model_mass_g=40.0,
            colors_strictly_by_z=True,
        )
        self.assertEqual(rec.strategy, "m400_layer_swap")
        self.assertEqual(rec.pause_gcode, "M25")
        self.assertEqual(rec.cost_estimate.total_swaps, 2)

    def test_separate_parts_auto_placed_as_independent_bed_objects(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stl_base = root / "base.stl"
            stl_inlay = root / "inlay.stl"
            stl_cover = root / "led_cover.stl"
            _write_box_binary_stl(stl_base, 0, 0, 0, 100, 50, 10)
            _write_box_binary_stl(stl_inlay, 10, 10, 0, 40, 30, 0.8)
            _write_box_binary_stl(stl_cover, 0, 0, 20, 60, 18, 35)

            p_base = read_stl_mesh(stl_base, name="MainBody", extruder=1)
            p_inlay = read_stl_mesh(stl_inlay, name="Inlay", extruder=3)
            p_cover = transform_mesh_part(
                read_stl_mesh(stl_cover, name="LED_Cover", extruder=1),
                rotate_xyz_deg=(-90, 0, 0),
            )

            out_3mf = root / "plate_multi_obj.3mf"
            res = export_multicolor_3mf(
                [p_base, p_inlay],
                out_3mf,
                profile=BAMBU_A1_AMS_LITE_DEFAULT,
                assembly_name="SwordBody",
                separate_parts=[p_cover],
                dialect="dual",
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["object_count"], 2)
            self.assertEqual(res["part_count"], 3)
            self.assertTrue(res["fits_bed"])
            self.assertEqual(len(res["objects"]), 2)
            self.assertTrue(all(o["placed_on_bed"] for o in res["objects"]))
            self.assertNotEqual(res["objects"][0]["bed_center_xy_mm"], res["objects"][1]["bed_center_xy_mm"])

            with zipfile.ZipFile(out_3mf, "r") as zf:
                ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
                model_root = ET.fromstring(zf.read("3D/3dmodel.model"))
                build_items = model_root.findall("./m:build/m:item", ns)
                self.assertEqual(len(build_items), 2)
                ms_root = ET.fromstring(zf.read("Metadata/model_settings.config"))
                self.assertEqual(len(ms_root.findall("./object")), 2)
                slic3r_root = ET.fromstring(zf.read("Metadata/Slic3r_PE_model.config"))
                self.assertEqual(len(slic3r_root.findall("./object")), 2)


if __name__ == "__main__":
    unittest.main()
