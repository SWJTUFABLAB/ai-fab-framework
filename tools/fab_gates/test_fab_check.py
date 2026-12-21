#!/usr/bin/env python3
"""Unit tests for tools/fab_gates/fab_check.py."""

from __future__ import annotations

import json
import shutil
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.fab_gates.fab_check import (
    discover_project_artifacts,
    record_e3_measurements,
    run_fab_check,
)


def _write_watertight_cube_stl(path: Path, size: float = 20.0) -> None:
    """Write a minimal watertight binary STL cube (outward normals, resting on z=0)."""
    s = size
    verts = [
        (0.0, 0.0, 0.0), (s, 0.0, 0.0), (s, s, 0.0), (0.0, s, 0.0),
        (0.0, 0.0, s), (s, 0.0, s), (s, s, s), (0.0, s, s),
    ]
    faces = [
        # bottom (z=0, normal -z)
        (0, 2, 1), (0, 3, 2),
        # top (z=s, normal +z)
        (4, 5, 6), (4, 6, 7),
        # front (y=0, normal -y)
        (0, 1, 5), (0, 5, 4),
        # back (y=s, normal +y)
        (3, 7, 6), (3, 6, 2),
        # left (x=0, normal -x)
        (0, 4, 7), (0, 7, 3),
        # right (x=s, normal +x)
        (1, 2, 6), (1, 6, 5),
    ]
    buf = bytearray(80)
    buf += struct.pack("<I", len(faces))
    for i0, i1, i2 in faces:
        v0, v1, v2 = verts[i0], verts[i1], verts[i2]
        ux, uy, uz = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
        vx, vy, vz = v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        buf += struct.pack("<3f3f3f3fH", nx, ny, nz, *v0, *v1, *v2, 0)
    path.write_bytes(bytes(buf))


def _create_minimal_passing_project(root: Path) -> None:
    (root / "design" / "exports").mkdir(parents=True)
    (root / "firmware" / "src").mkdir(parents=True)
    (root / "firmware" / "test").mkdir(parents=True)

    # 1. Watertight STL box
    _write_watertight_cube_stl(root / "design" / "exports" / "box.stl", size=20.0)

    # 2. Clean mech-spec.json + matching bom.csv
    mech_spec = {
        "power_rail": {
            "voltage_v": 5.0,
            "supply_max_a": 3.0,
            "common_ground": True,
            "bulk_cap_uf": 470,
            "concurrent_stall_count": 1,
        },
        "actuators": [
            {
                "name": "lift_mg90s",
                "type": "servo",
                "rated_torque_kgcm": 1.8,
                "load_torque_kgcm": 0.4,
                "stall_current_a": 0.75,
                "powered_from_mcu_rail": False,
                "stall_protection": ["soft_limit"],
                "mount_wall_mm": 3.0,
                "mount_screw_count": 2,
                "shaft_coupling": "spline",
                "phys_min_deg": 0.0,
                "phys_max_deg": 180.0,
                "work_min_deg": 10.0,
                "work_max_deg": 170.0,
                "cantilever_span_mm": 8.0,
                "radial_load_n": 1.0,
                "dual_support": False,
            }
        ],
        "gear_pairs": [],
        "bearings_and_shafts": [],
        "linkages": [],
        "sweeps_and_cables": {
            "min_sweep_clearance_mm": 2.0,
            "cable_passages": [],
        },
    }
    (root / "design" / "mech-spec.json").write_text(json.dumps(mech_spec), encoding="utf-8")
    (root / "bom.csv").write_text("part,qty,unit_price\nMG90S Servo,1,12.0\n", encoding="utf-8")

    # 3. Clean firmware + host SIL test
    (root / "firmware" / "src" / "main.ino").write_text(
        """
        #include <Arduino.h>
        #define LIFT_MIN_DEG 10
        #define LIFT_MAX_DEG 170
        void setup() {
            Serial.begin(115200);
            liftServo.attach(5);
        }
        void loop() {
            int pos = constrain(90, LIFT_MIN_DEG, LIFT_MAX_DEG);
            liftServo.write(pos);
            delay(50);
        }
        """,
        encoding="utf-8",
    )
    (root / "firmware" / "test" / "test_app.cpp").write_text(
        "#include <cassert>\nint main() { assert(1 + 1 == 2); return 0; }\n",
        encoding="utf-8",
    )


class TestFabCheck(unittest.TestCase):
    def test_empty_dir_returns_empty(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = run_fab_check(Path(td))
            self.assertEqual(res["overall_status"], "EMPTY")
            self.assertEqual(res["evidence_level"], "E2_calc")
            self.assertEqual(res["summary"]["gates_run"], 0)

    def test_auto_discovery_and_pass_flow(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _create_minimal_passing_project(root)
            art = discover_project_artifacts(root)
            self.assertEqual(len(art["stl_files"]), 1)
            self.assertIsNotNone(art["mech_spec"])
            self.assertIsNotNone(art["bom_csv"])
            self.assertIsNotNone(art["firmware_dir"])

            cxx = shutil.which("clang++") or shutil.which("g++") or shutil.which("c++")
            with mock.patch(
                "tools.fab_gates.firmware_gate._find_toolchains",
                return_value={"pio": None, "arduino_cli": None, "cxx": cxx},
            ):
                res = run_fab_check(root)
            self.assertIn(res["overall_status"], ("PASS", "WARN"))
            self.assertEqual(res["evidence_level"], "E2_calc")
            self.assertEqual(res["gates"]["dfm_gate"]["status"], "PASS")
            self.assertIn(res["gates"]["mech_gate"]["status"], ("PASS", "WARN"))
            self.assertEqual(res["gates"]["mech_gate"]["errors"], [])
            if cxx:
                self.assertEqual(res["gates"]["firmware_gate"]["status"], "PASS")

    def test_e3_writeback_upgrades_evidence_only_when_not_failing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _create_minimal_passing_project(root)

            cal_path = record_e3_measurements(
                root,
                ["bore_d5=5.12:5.0", "wall_mm=2.44:2.4"],
                printer="Bambu Lab A1",
                material="PLA+",
                notes="First test coupon",
            )
            self.assertTrue(cal_path.is_file())
            cal_data = json.loads(cal_path.read_text(encoding="utf-8"))
            self.assertEqual(cal_data["evidence_level"], "E3_measured")
            self.assertEqual(len(cal_data["measurements"]), 2)
            self.assertAlmostEqual(cal_data["measurements"][0]["delta_mm"], 0.12, places=3)

            cxx = shutil.which("clang++") or shutil.which("g++") or shutil.which("c++")
            with mock.patch(
                "tools.fab_gates.firmware_gate._find_toolchains",
                return_value={"pio": None, "arduino_cli": None, "cxx": cxx},
            ):
                res = run_fab_check(root)
            self.assertEqual(res["evidence_level"], "E3_measured")
            self.assertEqual(res["e3_measurements_count"], 2)

            # Now introduce a firmware physical-limit violation -> overall FAIL must NOT claim E3_measured
            (root / "firmware" / "src" / "main.ino").write_text(
                """
                #include <Arduino.h>
                void setup() { Serial.begin(115200); liftServo.attach(5); }
                void loop() { liftServo.write(220); delay(50); }
                """,
                encoding="utf-8",
            )
            with mock.patch(
                "tools.fab_gates.firmware_gate._find_toolchains",
                return_value={"pio": None, "arduino_cli": None, "cxx": cxx},
            ):
                res_fail = run_fab_check(root)
            self.assertEqual(res_fail["overall_status"], "FAIL")
            self.assertEqual(res_fail["evidence_level"], "E2_calc")

    def test_e3_upsert_deduplicates_feature(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            record_e3_measurements(root, ["bore_d5=5.20:5.0"])
            cal_path = record_e3_measurements(root, ["bore_d5=5.10:5.0", "slot_w=3.05:3.0"])
            data = json.loads(cal_path.read_text(encoding="utf-8"))
            self.assertEqual(len(data["measurements"]), 2)
            by_feat = {m["feature"]: m for m in data["measurements"]}
            self.assertAlmostEqual(by_feat["bore_d5"]["measured_mm"], 5.10, places=3)

    def test_domain_spec_discovery_and_markdown_render(self) -> None:
        from tools.fab_gates.fab_check import render_markdown_report
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "design").mkdir(parents=True)
            # Minimal thermal-spec.json that triggers thermal_gate
            (root / "design" / "thermal-spec.json").write_text(
                json.dumps({"total_power_w": 0.5, "ambient_c": 25.0, "max_surface_c": 45.0}),
                encoding="utf-8",
            )
            res = run_fab_check(root)
            self.assertIn("thermal_gate", res["gates"])
            md = render_markdown_report(res)
            self.assertIn("# Fab Check Report", md)
            self.assertIn("`thermal_gate`", md)


if __name__ == "__main__":
    unittest.main()
