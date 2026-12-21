#!/usr/bin/env python3
"""Unit tests for `tools/fab_gates/uav_gate.py` (pure stdlib)."""

from __future__ import annotations

import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import uav_gate as ug


def _write_box_stl(path: Path, x0: float, x1: float, y0: float, y1: float, z0: float, z1: float) -> None:
    v = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ]
    tris = [
        (v[0], v[2], v[1]), (v[0], v[3], v[2]),
        (v[4], v[5], v[6]), (v[4], v[6], v[7]),
        (v[0], v[1], v[5]), (v[0], v[5], v[4]),
        (v[2], v[3], v[7]), (v[2], v[7], v[6]),
        (v[1], v[2], v[6]), (v[1], v[6], v[5]),
        (v[3], v[0], v[4]), (v[3], v[4], v[7]),
    ]
    buf = bytearray(b"box_stl".ljust(80, b"\x00"))
    buf.extend(struct.pack("<I", len(tris)))
    for a, b, c in tris:
        buf.extend(struct.pack("<12fH", 0.0, 0.0, 0.0, *a, *b, *c, 0))
    path.write_bytes(bytes(buf))


class TestUavGate(unittest.TestCase):
    def test_healthy_2s_physics_spec_passes(self) -> None:
        spec = {
            "cells": 2,
            "auw_g": 62.0,
            "battery_mass_g": 22.0,
            "frame_printed_mass_g": 9.5,
            "wheelbase_mm": 85.0,
            "motor_thrust_3v6_g": 52.0,
            "battery_retention": "velcro_strap",
            "cg_offset_mm": [1.0, 0.5, -2.0],
            "motor_screw_length_mm": 3.0,
            "arm_thickness_mm": 1.8,
            "motor_base_depth_mm": 1.8,
            "battery_connector": "XT30",
            "peak_current_a": 14.0,
            "filter_cap_uf": 330,
            "filter_cap_v": 25,
            "power_wire_awg": 18,
            "motor_wire_awg": 28,
        }
        metrics, fails, warns = ug.check_uav_physics_spec(spec)
        self.assertEqual(fails, [])
        self.assertEqual(warns, [])
        self.assertGreater(metrics["twr_3v6"], 3.0)

    def test_physics_redlines_trigger_failures(self) -> None:
        bad = {
            "cells": 1,
            "auw_g": 55.0,
            "battery_mass_g": 25.0,
            "wheelbase_mm": 65.0,
            "motor_thrust_3v6_g": 22.0,  # total 88g / 55g = 1.6 < 2.0
            "battery_retention": "drawer_latch",
            "cg_offset_mm": [5.0, 0.0, 1.5],
            "motor_screw_length_mm": 4.0,
            "arm_thickness_mm": 1.5,
            "motor_base_depth_mm": 1.8,
            "battery_connector": "PH2.0",
            "peak_current_a": 8.0,
            "power_wire_awg": 24,
        }
        _, fails, _ = ug.check_uav_physics_spec(bad)
        joined = "\n".join(fails)
        for code in ("UAV-MASS-04", "UAV-MASS-03", "UAV-MASS-02", "UAV-MASS-01", "UAV-PROP-03", "UAV-PWR-01", "UAV-PWR-03"):
            self.assertIn(code, joined)

    def test_bom_csv_detects_cw_ccw_motor_and_light_cap(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bom = Path(td) / "bom.csv"
            bom.write_text(
                "item,spec,qty\n"
                "0802 Brushless Motor CW/CCW,19000KV,4\n"
                "Filter Cap,470uF 16V 0.2g,1\n",
                encoding="utf-8",
            )
            fails, warns = ug.check_bom_csv(bom)
            self.assertTrue(any("UAV-PROP-01" in f for f in fails))
            self.assertTrue(any("UAV-PWR-02" in w for w in warns))

    def test_betaflight_dump_checks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            good = Path(td) / "good.txt"
            good.write_text(
                "set vbat_warning_cell_voltage = 350\n"
                "set vbat_min_cell_voltage = 330\n"
                "set failsafe_procedure = DROP\n"
                "set failsafe_off_delay = 10\n"
                "set runaway_takeoff_prevention = ON\n"
                "set runaway_takeoff_deactivate_throttle_percent = 20\n"
                "set crash_recovery = OFF\n",
                encoding="utf-8",
            )
            _, fails, warns = ug.check_betaflight_dump(good)
            self.assertEqual(fails, [])
            self.assertEqual(warns, [])

            bad = Path(td) / "bad.txt"
            bad.write_text(
                "set vbat_warning_cell_voltage = 310\n"
                "set vbat_min_cell_voltage = 320\n"
                "set failsafe_procedure = AUTO-LAND\n"
                "set runaway_takeoff_prevention = OFF\n",
                encoding="utf-8",
            )
            _, bfails, _ = ug.check_betaflight_dump(bad)
            joined = "\n".join(bfails)
            for code in ("UAV-SAFE-02", "UAV-SAFE-03", "UAV-SAFE-04"):
                self.assertIn(code, joined)

    def test_stl_rotor_airflow_blockage_vs_clear(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # Clear central hub away from rotor at (30, 30)
            clear_stl = Path(td) / "clear.stl"
            _write_box_stl(clear_stl, -5, 5, -5, 5, 0, 5)
            rep_ok = ug.check_stl_uav_geometry(clear_stl, motors_xy=[(30.0, 30.0)], prop_diameter_mm=40.0, prop_z_mm=10.0)
            self.assertEqual(rep_ok["failures"], [])

            # Solid slab sealing the rotor disc at Z=[8, 12]
            sealed_stl = Path(td) / "sealed.stl"
            _write_box_stl(sealed_stl, 0, 60, 0, 60, 8, 12)
            rep_bad = ug.check_stl_uav_geometry(sealed_stl, motors_xy=[(30.0, 30.0)], prop_diameter_mm=40.0, prop_z_mm=10.0)
            self.assertTrue(any("UAV-AERO-02" in f for f in rep_bad["failures"]))


if __name__ == "__main__":
    unittest.main()
