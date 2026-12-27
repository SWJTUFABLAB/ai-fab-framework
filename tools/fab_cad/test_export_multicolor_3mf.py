#!/usr/bin/env python3
"""Unit tests for tools/fab_cad/export_multicolor_3mf.py (RES-0028)."""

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
    PrinterProfile,
    SpoolSlot,
    estimate_ams_cost,
    export_multicolor_3mf,
    read_stl_mesh,
    recommend_multicolor_strategy,
)


def _write_box_binary_stl(path: Path, x0: float, y0: float, z0: float, x1: float, y1: float, z1: float) -> None:
    """Write a watertight 12-triangle axis-aligned box as binary STL."""
    pts = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ]
    tris = [
        (0, 2, 1), (0, 3, 2),  # bottom
        (4, 5, 6), (4, 6, 7),  # top
        (0, 1, 5), (0, 5, 4),  # front
        (2, 3, 7), (2, 7, 6),  # back
        (0, 4, 7), (0, 7, 3),  # left
        (1, 2, 6), (1, 6, 5),  # right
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
            # Inlay sits cleanly on top/side without dropping independently to Z=0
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

                # Verify 3D/3dmodel.model has unit=millimeter and ONE <build><item> assembly
                model_root = ET.fromstring(zf.read("3D/3dmodel.model"))
                self.assertEqual(model_root.attrib.get("unit"), "millimeter")
                ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
                build_items = model_root.findall("./m:build/m:item", ns)
                self.assertEqual(len(build_items), 1)
                self.assertEqual(build_items[0].attrib["objectid"], "4")

                # Verify Metadata/model_settings.config 1-based extruders & XML escaping
                ms_root = ET.fromstring(zf.read("Metadata/model_settings.config"))
                parts = ms_root.findall("./object/part")
                self.assertEqual(len(parts), 2)
                ext_vals = [
                    p.find("./metadata[@key='extruder']").attrib["value"]
                    for p in parts
                ]
                self.assertEqual(ext_vals, ["1", "3"])

                # Verify Metadata/project_settings.config 0-based arrays
                proj = json.loads(zf.read("Metadata/project_settings.config").decode("utf-8"))
                self.assertEqual(proj["printer_model"], "Bambu Lab A1")
                self.assertEqual(len(proj["filament_colour"]), 4)
                self.assertEqual(proj["filament_colour"][2], "#33A8FF")

    def test_ams_cost_model_pixel_sword_worked_example(self) -> None:
        # 240x240x26 mm 4-color pixel sword: 0.6 mm (3 layers) face-down vs 4.0 mm (20 layers) relief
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

    def test_strategy_router_z_only_routes_to_m400_layer_swap(self) -> None:
        mono_a1 = PrinterProfile(multicolor_capability="none", max_slots=1, spools=(SpoolSlot(slot=1),))
        rec = recommend_multicolor_strategy(
            mono_a1,
            num_colors=3,
            part_xyz_mm=(80.0, 80.0, 12.0),
            model_mass_g=40.0,
            colors_strictly_by_z=True,
        )
        self.assertEqual(rec.strategy, "m400_layer_swap")
        self.assertEqual(rec.cost_estimate.total_swaps, 2)


if __name__ == "__main__":
    unittest.main()
