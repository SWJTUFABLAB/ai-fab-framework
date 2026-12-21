#!/usr/bin/env python3
"""Unit tests for Sprint M2 transmission primitives, watertight STL helpers, and FDM coupon."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from fab_cad import mech_primitives as mp


class TestMechPrimitivesM2(unittest.TestCase):
    def test_rack_and_pinion_spec_and_stl(self) -> None:
        spec = mp.rack_and_pinion_spec(
            module_mm=1.5,
            pinion_teeth=18,
            rack_teeth=16,
            pressure_angle_deg=20.0,
            face_width_mm=8.0,
            backing_height_mm=6.0,
            backlash_mm=0.20,
            end_margin_teeth=2,
        )
        self.assertEqual(spec["kind"], "rack_and_pinion")
        self.assertTrue(spec["profile_closed"])
        self.assertAlmostEqual(spec["pitch_mm"], 1.5 * 3.141592653589793, places=4)
        self.assertGreater(spec["center_distance_offset_mm"], 0.25)
        self.assertAlmostEqual(spec["usable_travel_mm"], 12 * spec["pitch_mm"], places=3)
        self.assertEqual(spec["warnings"], [])

        with tempfile.TemporaryDirectory() as td:
            out_stl = Path(td) / "rack.stl"
            res = mp.rack_to_watertight_stl(spec, out_path=out_stl)
            self.assertTrue(out_stl.is_file())
            self.assertGreater(out_stl.stat().st_size, 1000)
            chk = res["watertight_check"]
            self.assertTrue(chk["watertight"], chk)
            self.assertEqual(chk["open_edges"], 0)
            self.assertEqual(chk["non_manifold_edges"], 0)

    def test_planetary_gearset_spec(self) -> None:
        ok = mp.planetary_gearset_spec(module_mm=1.5, z_sun=12, z_planet=12, num_planets=3)
        self.assertEqual(ok["z_ring"], 36)
        self.assertTrue(ok["assembly_conditions"]["all_ok"], ok["assembly_conditions"])
        self.assertAlmostEqual(ok["ratios"]["ring_fixed_sun_in_carrier_out"], 4.0, places=4)
        self.assertEqual(len(ok["planet_centers_mm"]), 3)

        bad_spacing = mp.planetary_gearset_spec(module_mm=1.5, z_sun=13, z_planet=12, num_planets=3)
        self.assertFalse(bad_spacing["assembly_conditions"]["equal_spacing_ok"])
        self.assertTrue(any("condition 2" in w for w in bad_spacing["warnings"]))

    def test_disk_cam_spec_and_stl(self) -> None:
        cam = mp.disk_cam_spec(
            base_radius_mm=18.0,
            lift_mm=8.0,
            rise_deg=120.0,
            dwell_high_deg=60.0,
            return_deg=120.0,
            profile="cycloidal",
            thickness_mm=6.0,
            bore_d_mm=5.0,
        )
        self.assertTrue(cam["outline_closed"])
        self.assertTrue(cam["pressure_angle_ok"], cam["max_pressure_angle_deg"])
        self.assertAlmostEqual(cam["max_radius_mm"], 26.0, places=3)

        with tempfile.TemporaryDirectory() as td:
            out_stl = Path(td) / "cam.stl"
            res = mp.extrude_star_outline_to_stl(
                cam["outline"], height_mm=6.0, bore_d_mm=5.0, bottom_chamfer_mm=0.4, out_path=out_stl
            )
            self.assertTrue(out_stl.is_file())
            self.assertTrue(res["watertight_check"]["watertight"], res["watertight_check"])

    def test_gt2_pulley_spec_and_stl(self) -> None:
        p20 = mp.gt2_pulley_spec(teeth=20, belt_width_mm=6.0, bore_d_mm=5.0)
        self.assertAlmostEqual(p20["pitch_d_mm"], 12.7324, places=3)
        self.assertAlmostEqual(p20["outer_d_mm"], 12.2244, places=3)
        self.assertEqual(p20["groove_width_mm"], 6.8)
        self.assertEqual(p20["warnings"], [])

        p16 = mp.gt2_pulley_spec(teeth=16, belt_width_mm=6.0, bore_d_mm=5.0)
        self.assertTrue(any("z < 20" in w for w in p16["warnings"]))

        res = mp.extrude_star_outline_to_stl(p20["outline"], height_mm=6.8, bore_d_mm=5.0, bottom_chamfer_mm=0.4)
        self.assertTrue(res["watertight_check"]["watertight"], res["watertight_check"])

    def test_spur_gear_watertight_with_bottom_chamfer(self) -> None:
        gear = mp.involute_spur_gear_spec(module_mm=1.5, teeth=18, face_width_mm=6.0, backlash_mm=0.15, bore_d_mm=5.0)
        with tempfile.TemporaryDirectory() as td:
            out_stl = Path(td) / "gear.stl"
            res = mp.extrude_star_outline_to_stl(
                gear["outline"], height_mm=6.0, bore_d_mm=5.0, bottom_chamfer_mm=0.4, out_path=out_stl
            )
            self.assertTrue(out_stl.is_file())
            chk = res["watertight_check"]
            self.assertTrue(chk["watertight"], chk)
            # Confirm bottom z=0 ring is inset compared to z=0.4 ring (MECH-GEAR-06 chamfer).
            z0_max_r = max((x * x + y * y) ** 0.5 for tri in res["tris"] for (x, y, z) in tri if abs(z) < 1e-6)
            z1_max_r = max((x * x + y * y) ** 0.5 for tri in res["tris"] for (x, y, z) in tri if abs(z - 0.4) < 1e-6)
            self.assertAlmostEqual(z1_max_r - z0_max_r, 0.4, places=2)

    def test_generate_mech_test_coupon_stl(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = mp.generate_mech_test_coupon_stl(td)
            self.assertEqual(res["spec"]["target_print_time_min"], 30)
            for key, path_str in res["files"].items():
                self.assertTrue(Path(path_str).is_file(), f"missing {key}")
            for key, chk in res["watertight_checks"].items():
                self.assertTrue(chk["watertight"], f"{key} not watertight: {chk}")

    def test_generate_mech_test_coupon_stl_custom_module_and_rack(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rack = mp.rack_and_pinion_spec(module_mm=1.25, pinion_teeth=18, rack_teeth=12, face_width_mm=8.0)
            res = mp.generate_mech_test_coupon_stl(
                td,
                module_mm=1.25,
                pinion_teeth=18,
                face_width_mm=8.0,
                rack_spec=rack,
            )
            self.assertEqual(res["spec"]["features"]["gear_pair_module_mm"], 1.25)
            self.assertEqual(res["spec"]["features"]["gear_pair_z"], [18, 18])
            self.assertIn("rack_coupon", res["spec"]["features"])
            self.assertTrue(res["files"]["gear_single_stl"].endswith("mech_tolerance_coupon_gear_m1p25_z18.stl"))
            self.assertTrue(res["files"]["rack_stl"].endswith("mech_tolerance_coupon_rack_m1p25_z12.stl"))
            for key, path_str in res["files"].items():
                self.assertTrue(Path(path_str).is_file(), f"missing {key}")
            for key, chk in res["watertight_checks"].items():
                self.assertTrue(chk["watertight"], f"{key} not watertight: {chk}")

    def test_servo_horizontal_mount_and_horn_pocket_specs(self) -> None:
        hz = mp.servo_mount_pocket_spec("mg90s", orientation="horizontal_x", wall_mm=2.5)
        self.assertEqual(hz["orientation"], "horizontal_x")
        self.assertEqual(hz["shaft_axis"], [1.0, 0.0, 0.0])
        self.assertGreater(hz["pocket"]["xyz_mm"][0], 28.0)

        horn = mp.servo_horn_pocket_spec("mg90s", horn_style="single_arm")
        self.assertEqual(horn["torque_coupling"], "horn_pocket")
        self.assertAlmostEqual(horn["spline_od_mm"], 4.9, places=2)
        self.assertEqual(len(horn["pin_screw_holes"]), 2)
        self.assertGreaterEqual(horn["min_gear_hub_thickness_mm"], 4.0)

    def test_28byj48_double_d_bore_and_608zz_seat_specs(self) -> None:
        dd = mp.stepper_28byj48_double_d_bore_spec(clearance_mm=0.25, hub_od_mm=11.0)
        self.assertEqual(dd["flat_count"], 2)
        self.assertAlmostEqual(dd["bore_od_mm"], 5.25, places=3)
        self.assertAlmostEqual(dd["across_flats_mm"], 3.25, places=3)
        self.assertAlmostEqual(dd["flat_half_mm"], 1.625, places=4)
        self.assertGreaterEqual(dd["min_wall_mm"], 2.5)
        with self.assertRaises(ValueError):
            mp.stepper_28byj48_double_d_bore_spec(hub_od_mm=7.0)

        b608 = mp.bearing_608zz_seat_spec(material="petg", fit="snug_press")
        self.assertAlmostEqual(b608["bore_od_mm"], 22.16, places=2)
        self.assertAlmostEqual(b608["bore_r_mm"], 11.08, places=2)
        self.assertAlmostEqual(b608["pin_r_mm"], 3.90, places=2)
        self.assertGreaterEqual(b608["recommended_hub_r_mm"], 13.5)


if __name__ == "__main__":
    unittest.main()
