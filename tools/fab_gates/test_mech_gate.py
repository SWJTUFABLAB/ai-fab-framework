#!/usr/bin/env python3
"""Standard-library unit tests and deterministic fixtures for mech_gate.py.

Covers: one fully green PASS fixture exercising all 15 MECH-* rules,
targeted FAIL counterexamples for every rule, WARN-band checks, inclusive
boundary checks, missing-field no-silent-PASS checks, CLI exit codes and
--out report writing, plus unit tests for all five mech_primitives functions.

Compatible with both the staging layout (mech_primitives.py beside this
file) and the merged layout (../fab_cad/mech_primitives.py).
"""

from __future__ import annotations

import importlib.util
import json
import math
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from mech_gate import ALL_RULES, check_mech_spec  # noqa: E402


def _load_mech_primitives():
    candidates = [
        HERE / "mech_primitives.py",  # staging hand-off directory
        HERE.parent / "fab_cad" / "mech_primitives.py",  # merged tools/fab_gates layout
    ]
    for candidate in candidates:
        if candidate.is_file():
            spec = importlib.util.spec_from_file_location("mech_primitives", candidate)
            if spec is None or spec.loader is None:
                break
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise RuntimeError("Cannot locate mech_primitives.py in staging or merged repository layout")


mech_primitives = _load_mech_primitives()
GATE_PATH = HERE / "mech_gate.py"
RULE_RE = re.compile(r"MECH-[A-Z]+-\d{2}")


def pass_fixture() -> dict:
    """Fresh fully green dual-axis gimbal fixture touching all 15 rules."""
    return {
        "power_rail": {
            "voltage_v": 5.0,
            "supply_max_a": 3.0,
            "common_ground": True,
            "bulk_cap_uf": 470,
            "concurrent_stall_count": 2,
        },
        "actuators": [
            {
                "name": "yaw_mg90s",
                "type": "servo",
                "rated_torque_kgcm": 1.8,
                "load_torque_kgcm": 0.8,
                "stall_current_a": 0.75,
                "powered_from_mcu_rail": False,
                "stall_protection": "soft_limit",
                "mount_wall_mm": 2.5,
                "mount_screw_count": 2,
                "shaft_coupling": "spline",
                "phys_min_deg": 0.0,
                "phys_max_deg": 180.0,
                "work_min_deg": 10.0,
                "work_max_deg": 170.0,
                "cantilever_span_mm": 20.0,
                "radial_load_n": 1.0,
                "dual_support": False,
            },
            {
                "name": "pitch_mg90s",
                "type": "servo",
                "rated_torque_kgcm": 1.8,
                "load_torque_kgcm": 0.8,
                "stall_current_a": 0.75,
                "powered_from_mcu_rail": False,
                "stall_protection": ["soft_limit", "current_sense"],
                "mount_wall_mm": 2.5,
                "mount_screw_count": 4,
                "shaft_coupling": "d_shaft_setscrew",
                "phys_min_deg": 0.0,
                "phys_max_deg": 180.0,
                "work_min_deg": 15.0,
                "work_max_deg": 165.0,
                "cantilever_span_mm": 44.0,
                "radial_load_n": 1.2,
                "dual_support": True,
            },
        ],
        "gear_pairs": [
            {
                "name": "yaw_1to2",
                "mesh_type": "external",
                "module_mm": 1.5,
                "z1": 17,
                "z2": 34,
                "actual_center_dist_mm": 38.5,  # a_nom 38.25 + 0.25 backlash
                "face_width_mm": 6.0,
                "axial_retention": "e_clip",
                "axial_play_mm": 0.3,
                "pinion_material": "PLA",
                "gear_material": "PLA",
            }
        ],
        "bearings_and_shafts": [
            {"name": "yaw_608", "fit_type": "bearing_press", "nominal_d_mm": 22.0, "hole_d_mm": 21.85, "housing_wall_mm": 3.0},
            {"name": "pitch_mr105", "fit_type": "bearing_press", "nominal_d_mm": 10.0, "hole_d_mm": 9.85, "housing_wall_mm": 2.6},
            {"name": "pitch_stub_shaft", "fit_type": "fdm_shaft_slide", "nominal_d_mm": 5.0, "hole_d_mm": 5.3, "housing_wall_mm": 3.0},
        ],
        "linkages": [
            {
                "name": "pitch_pointer",
                "type": "four_bar",
                "ground_mm": 40.0,
                "crank_mm": 15.0,
                "coupler_mm": 40.0,
                "rocker_mm": 30.0,
                "crank_min_deg": 40.0,
                "crank_max_deg": 140.0,
            }
        ],
        "sweeps_and_cables": {
            "min_sweep_clearance_mm": 2.0,
            "cable_passages": [
                {"name": "yaw_harness", "max_rotation_deg": 160.0, "slip_ring": False, "slack_mm": 25.0, "min_bend_radius_mm": 10.0},
                {"name": "pitch_harness", "max_rotation_deg": 120.0, "slip_ring": False, "slack_mm": 20.0, "min_bend_radius_mm": 8.5},
            ],
        },
    }


def _rules_in(findings: list) -> set:
    found = set()
    for text in findings:
        match = RULE_RE.match(text)
        if match:
            found.add(match.group(0))
    return found


class GatePassFixtureTests(unittest.TestCase):
    def test_pass_fixture_is_fully_green(self):
        report = check_mech_spec(pass_fixture())
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])
        self.assertEqual(report["failure_count"], 0)
        self.assertEqual(report["warning_count"], 0)

    def test_pass_fixture_evaluates_all_15_rules(self):
        report = check_mech_spec(pass_fixture())
        self.assertEqual(set(report["metrics"]["rules_evaluated"]), set(ALL_RULES))
        self.assertEqual(report["metrics"]["rules_not_evaluated"], [])

    def test_pass_fixture_metrics_sanity(self):
        metrics = check_mech_spec(pass_fixture())["metrics"]
        self.assertAlmostEqual(metrics["actuators"][0]["torque_safety_factor"], 2.25, places=3)
        self.assertAlmostEqual(metrics["concurrent_stall_a"], 1.5, places=6)
        self.assertAlmostEqual(metrics["stall_budget_a"], 2.4, places=6)
        self.assertAlmostEqual(metrics["gear_pairs"][0]["delta_a_mm"], 0.25, places=5)
        self.assertAlmostEqual(metrics["gear_pairs"][0]["a_nom_mm"], 38.25, places=5)
        linkage = metrics["linkages"][0]
        self.assertTrue(linkage["closure_ok"])
        self.assertGreater(linkage["min_transmission_angle_deg"], 45.0)
        self.assertLess(linkage["min_transmission_angle_deg"], 52.0)

    def test_findings_always_carry_rule_ids(self):
        spec = pass_fixture()
        spec["actuators"][0]["load_torque_kgcm"] = 1.5
        spec["gear_pairs"][0]["actual_center_dist_mm"] = 38.25
        report = check_mech_spec(spec)
        for finding in report["failures"] + report["warnings"]:
            self.assertRegex(finding, RULE_RE)


class GateTargetedFailTests(unittest.TestCase):
    """One targeted mutation per test; each must FAIL on the expected rule."""

    def _assert_fail(self, mutate, rule):
        spec = pass_fixture()
        mutate(spec)
        report = check_mech_spec(spec)
        self.assertEqual(report["status"], "FAIL")
        self.assertIn(rule, _rules_in(report["failures"]), report["failures"])
        return report

    # --- MECH-TORQ ---
    def test_torque_safety_factor_below_2(self):
        self._assert_fail(lambda s: s["actuators"][0].update(load_torque_kgcm=1.5), "MECH-TORQ-01")

    def test_concurrent_stall_over_80pct_supply(self):
        self._assert_fail(lambda s: s["power_rail"].update(supply_max_a=1.5), "MECH-TORQ-02")

    def test_servo_on_mcu_5v_rail(self):
        self._assert_fail(lambda s: s["actuators"][0].update(powered_from_mcu_rail=True), "MECH-TORQ-03")

    def test_missing_common_ground(self):
        self._assert_fail(lambda s: s["power_rail"].update(common_ground=False), "MECH-TORQ-03")

    def test_bulk_cap_below_220uf(self):
        self._assert_fail(lambda s: s["power_rail"].update(bulk_cap_uf=100), "MECH-TORQ-03")

    def test_no_stall_protection(self):
        self._assert_fail(lambda s: s["actuators"][0].update(stall_protection="none"), "MECH-TORQ-04")

    def test_glue_only_shaft(self):
        self._assert_fail(lambda s: s["actuators"][0].update(shaft_coupling="glue_only"), "MECH-TORQ-05")

    def test_mount_wall_below_2mm(self):
        self._assert_fail(lambda s: s["actuators"][0].update(mount_wall_mm=1.5), "MECH-TORQ-05")

    def test_single_mount_screw(self):
        self._assert_fail(lambda s: s["actuators"][0].update(mount_screw_count=1), "MECH-TORQ-05")

    # --- MECH-GEAR ---
    def test_fdm_module_below_1(self):
        def mutate(s):
            s["gear_pairs"][0].update(module_mm=0.8, actual_center_dist_mm=20.65)
        self._assert_fail(mutate, "MECH-GEAR-01")

    def test_pinion_below_12_teeth(self):
        def mutate(s):
            s["gear_pairs"][0].update(z1=10, actual_center_dist_mm=33.25)
        self._assert_fail(mutate, "MECH-GEAR-01")

    def test_zero_backlash_jams(self):
        self._assert_fail(lambda s: s["gear_pairs"][0].update(actual_center_dist_mm=38.25), "MECH-GEAR-02")

    def test_excess_backlash_skips(self):
        self._assert_fail(lambda s: s["gear_pairs"][0].update(actual_center_dist_mm=38.85), "MECH-GEAR-02")

    def test_face_width_too_narrow(self):
        self._assert_fail(lambda s: s["gear_pairs"][0].update(face_width_mm=3.0), "MECH-GEAR-03")

    def test_no_axial_retention(self):
        self._assert_fail(lambda s: s["gear_pairs"][0].update(axial_retention=False), "MECH-GEAR-03")

    def test_axial_play_out_of_band(self):
        self._assert_fail(lambda s: s["gear_pairs"][0].update(axial_play_mm=0.1), "MECH-GEAR-03")

    def test_slide_fit_too_tight(self):
        self._assert_fail(lambda s: s["bearings_and_shafts"][2].update(hole_d_mm=5.05), "MECH-GEAR-04")

    def test_press_fit_zero_allowance(self):
        self._assert_fail(lambda s: s["bearings_and_shafts"][0].update(hole_d_mm=22.0), "MECH-GEAR-04")

    def test_bearing_seat_wall_too_thin(self):
        self._assert_fail(lambda s: s["bearings_and_shafts"][0].update(housing_wall_mm=2.0), "MECH-GEAR-04")

    def test_single_stage_ratio_over_6(self):
        def mutate(s):
            s["gear_pairs"][0].update(z2=119, actual_center_dist_mm=102.25)
        self._assert_fail(mutate, "MECH-GEAR-05")

    def test_metal_pinion_thin_pla_gear(self):
        def mutate(s):
            s["gear_pairs"][0].update(pinion_material="steel", gear_material="PLA", gear_rim_wall_mm=3.0)
        self._assert_fail(mutate, "MECH-GEAR-05")

    # --- MECH-SWEEP ---
    def test_work_range_margin_below_5deg(self):
        self._assert_fail(lambda s: s["actuators"][0].update(work_min_deg=2.0), "MECH-SWEEP-01")

    def test_sweep_clearance_below_1mm(self):
        self._assert_fail(lambda s: s["sweeps_and_cables"].update(min_sweep_clearance_mm=0.8), "MECH-SWEEP-02")

    def test_four_bar_dead_point_below_25deg(self):
        def mutate(s):
            s["linkages"][0].update(coupler_mm=36.0, rocker_mm=20.0, crank_min_deg=60.0, crank_max_deg=180.0)
        report = self._assert_fail(mutate, "MECH-SWEEP-03")
        self.assertLess(report["metrics"]["linkages"][0]["min_transmission_angle_deg"], 25.0)

    def test_four_bar_loop_cannot_close(self):
        def mutate(s):
            s["linkages"][0].update(coupler_mm=20.0, rocker_mm=15.0, crank_min_deg=0.0, crank_max_deg=360.0)
        report = self._assert_fail(mutate, "MECH-SWEEP-03")
        self.assertFalse(report["metrics"]["linkages"][0]["closure_ok"])

    def test_long_cantilever_without_dual_support(self):
        self._assert_fail(lambda s: s["actuators"][1].update(dual_support=False), "MECH-SWEEP-04")

    def test_cable_rotation_over_270_without_slip_ring(self):
        self._assert_fail(lambda s: s["sweeps_and_cables"]["cable_passages"][0].update(max_rotation_deg=300.0), "MECH-SWEEP-05")

    def test_cable_slack_below_15mm(self):
        self._assert_fail(lambda s: s["sweeps_and_cables"]["cable_passages"][0].update(slack_mm=10.0), "MECH-SWEEP-05")

    def test_cable_bend_radius_below_8mm(self):
        self._assert_fail(lambda s: s["sweeps_and_cables"]["cable_passages"][0].update(min_bend_radius_mm=5.0), "MECH-SWEEP-05")


class GateWarnAndBoundaryTests(unittest.TestCase):
    def _warn_only(self, mutate, rule):
        spec = pass_fixture()
        mutate(spec)
        report = check_mech_spec(spec)
        self.assertEqual(report["failure_count"], 0, report["failures"])
        self.assertEqual(report["status"], "WARN")
        self.assertIn(rule, _rules_in(report["warnings"]), report["warnings"])

    def test_teeth_12_to_16_warns_not_fails(self):
        def mutate(s):
            s["gear_pairs"][0].update(z1=16, z2=32, actual_center_dist_mm=36.25)
        self._warn_only(mutate, "MECH-GEAR-01")

    def test_delta_a_just_below_band_warns(self):
        self._warn_only(lambda s: s["gear_pairs"][0].update(actual_center_dist_mm=38.34), "MECH-GEAR-02")

    def test_delta_a_just_above_band_warns(self):
        self._warn_only(lambda s: s["gear_pairs"][0].update(actual_center_dist_mm=38.70), "MECH-GEAR-02")

    def test_sweep_clearance_1_to_1p5_warns(self):
        self._warn_only(lambda s: s["sweeps_and_cables"].update(min_sweep_clearance_mm=1.2), "MECH-SWEEP-02")

    def test_transmission_angle_25_to_30_warns(self):
        def mutate(s):
            s["linkages"][0].update(coupler_mm=36.0, rocker_mm=20.0, crank_min_deg=60.0, crank_max_deg=165.0)
        self._warn_only(mutate, "MECH-SWEEP-03")

    def test_metal_pla_without_rim_declaration_warns(self):
        def mutate(s):
            s["gear_pairs"][0].update(pinion_material="brass", gear_material="PLA")
        self._warn_only(mutate, "MECH-GEAR-05")

    def test_inclusive_boundaries_still_pass(self):
        spec = pass_fixture()
        spec["actuators"][0].update(rated_torque_kgcm=1.6, load_torque_kgcm=0.8)  # SF == 2.0
        spec["actuators"][0].update(work_min_deg=5.0, work_max_deg=175.0)  # margin == 5.0
        spec["power_rail"]["supply_max_a"] = 1.875  # stall 1.5 == 0.8 * 1.875
        spec["gear_pairs"][0].update(z2=102, actual_center_dist_mm=89.35)  # ratio == 6, delta 0.10
        spec["gear_pairs"][0]["axial_play_mm"] = 0.20
        spec["bearings_and_shafts"][2]["hole_d_mm"] = 5.4  # slide clearance == 0.40
        spec["sweeps_and_cables"]["min_sweep_clearance_mm"] = 1.5
        spec["sweeps_and_cables"]["cable_passages"][0].update(max_rotation_deg=270.0, slack_mm=15.0, min_bend_radius_mm=8.0)
        report = check_mech_spec(spec)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])

    def test_internal_mesh_center_distance(self):
        spec = pass_fixture()
        spec["gear_pairs"][0].update(mesh_type="internal", z1=17, z2=51, actual_center_dist_mm=25.75)
        report = check_mech_spec(spec)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])
        self.assertAlmostEqual(report["metrics"]["gear_pairs"][0]["a_nom_mm"], 25.5, places=5)

    def test_slip_ring_lifts_rotation_limit_only(self):
        spec = pass_fixture()
        spec["sweeps_and_cables"]["cable_passages"][0].update(max_rotation_deg=720.0, slip_ring=True)
        report = check_mech_spec(spec)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])
        spec["sweeps_and_cables"]["cable_passages"][0]["slack_mm"] = 5.0
        report = check_mech_spec(spec)
        self.assertIn("MECH-SWEEP-05", _rules_in(report["failures"]))


class GateNoSilentPassTests(unittest.TestCase):
    def test_empty_spec_fails(self):
        report = check_mech_spec({})
        self.assertEqual(report["status"], "FAIL")
        self.assertGreaterEqual(report["failure_count"], 3)

    def test_non_dict_spec_fails(self):
        self.assertEqual(check_mech_spec([])["status"], "FAIL")
        self.assertEqual(check_mech_spec(None)["status"], "FAIL")

    def test_missing_rated_torque_fails(self):
        spec = pass_fixture()
        del spec["actuators"][0]["rated_torque_kgcm"]
        report = check_mech_spec(spec)
        self.assertEqual(report["status"], "FAIL")
        self.assertIn("MECH-TORQ-01", _rules_in(report["failures"]))

    def test_missing_power_rail_fails(self):
        spec = pass_fixture()
        del spec["power_rail"]
        report = check_mech_spec(spec)
        self.assertEqual(report["status"], "FAIL")

    def test_missing_stall_current_fails(self):
        spec = pass_fixture()
        del spec["actuators"][0]["stall_current_a"]
        report = check_mech_spec(spec)
        self.assertIn("MECH-TORQ-03", _rules_in(report["failures"]))

    def test_missing_concurrent_stall_count_fails(self):
        spec = pass_fixture()
        del spec["power_rail"]["concurrent_stall_count"]
        report = check_mech_spec(spec)
        self.assertIn("MECH-TORQ-02", _rules_in(report["failures"]))

    def test_absent_optional_sections_warn_not_silent_pass(self):
        spec = pass_fixture()
        del spec["gear_pairs"]
        del spec["bearings_and_shafts"]
        del spec["linkages"]
        report = check_mech_spec(spec)
        self.assertEqual(report["status"], "WARN")
        warned = _rules_in(report["warnings"])
        for rule in ("MECH-GEAR-01", "MECH-GEAR-04", "MECH-SWEEP-03"):
            self.assertIn(rule, warned)
        self.assertNotIn("MECH-GEAR-02", report["metrics"]["rules_evaluated"])

    def test_empty_optional_lists_are_clean_pass(self):
        spec = pass_fixture()
        spec["gear_pairs"] = []
        spec["bearings_and_shafts"] = []
        spec["linkages"] = []
        spec["sweeps_and_cables"]["cable_passages"] = []
        report = check_mech_spec(spec)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])

    def test_missing_cable_passages_warns(self):
        spec = pass_fixture()
        del spec["sweeps_and_cables"]["cable_passages"]
        report = check_mech_spec(spec)
        self.assertEqual(report["status"], "WARN")
        self.assertIn("MECH-SWEEP-05", _rules_in(report["warnings"]))

    def test_nan_and_bool_inputs_fail(self):
        spec = pass_fixture()
        spec["actuators"][0]["load_torque_kgcm"] = float("nan")
        spec["actuators"][1]["rated_torque_kgcm"] = True
        report = check_mech_spec(spec)
        self.assertEqual(report["status"], "FAIL")
        self.assertIn("MECH-TORQ-01", _rules_in(report["failures"]))


class GateCliTests(unittest.TestCase):
    def _run(self, spec_text, extra=None):
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "mech-spec.json"
            spec_path.write_text(spec_text, encoding="utf-8")
            cmd = [sys.executable, str(GATE_PATH), str(spec_path)]
            out_path = Path(tmp) / "report.json"
            if extra == "out":
                cmd += ["--out", str(out_path)]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            written = out_path.read_text(encoding="utf-8") if out_path.is_file() else None
            return proc, written

    def test_cli_pass_exit_zero(self):
        proc, _ = self._run(json.dumps(pass_fixture()))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["status"], "PASS")

    def test_cli_fail_exit_one(self):
        spec = pass_fixture()
        spec["actuators"][0]["shaft_coupling"] = "glue_only"
        proc, _ = self._run(json.dumps(spec))
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(json.loads(proc.stdout)["status"], "FAIL")

    def test_cli_out_report_matches_stdout(self):
        proc, written = self._run(json.dumps(pass_fixture()), extra="out")
        self.assertEqual(proc.returncode, 0)
        self.assertIsNotNone(written)
        self.assertEqual(json.loads(written), json.loads(proc.stdout))

    def test_cli_malformed_json_fails(self):
        proc, _ = self._run("{not json")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(json.loads(proc.stdout)["status"], "FAIL")

    def test_cli_missing_file_fails(self):
        proc = subprocess.run(
            [sys.executable, str(GATE_PATH), "/nonexistent/mech-spec.json"],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(json.loads(proc.stdout)["status"], "FAIL")


class InvoluteGearPrimitiveTests(unittest.TestCase):
    def test_basic_geometry_fields(self):
        spec = mech_primitives.involute_spur_gear_spec(1.5, 17)
        self.assertAlmostEqual(spec["pitch_d_mm"], 25.5, places=4)
        self.assertAlmostEqual(spec["base_d_mm"], 25.5 * math.cos(math.radians(20.0)), places=4)
        self.assertAlmostEqual(spec["addendum_d_mm"], 28.5, places=4)
        self.assertAlmostEqual(spec["dedendum_d_mm"], 21.75, places=4)
        self.assertAlmostEqual(spec["circular_tooth_thickness_mm"], math.pi * 1.5 / 2.0 - 0.15, places=4)
        self.assertFalse(spec["undercut_risk"])
        self.assertEqual(spec["warnings"], [])

    def test_outline_closed_ccw_and_radial_bounds(self):
        spec = mech_primitives.involute_spur_gear_spec(1.5, 17)
        pts = spec["outline"]
        self.assertEqual(pts[0], pts[-1])
        self.assertTrue(spec["outline_closed"])
        self.assertGreater(len(pts), 17 * 2 * 6)
        r_min = min(math.hypot(x, y) for x, y in pts)
        r_max = max(math.hypot(x, y) for x, y in pts)
        self.assertAlmostEqual(r_max, spec["addendum_d_mm"] / 2.0, places=3)
        self.assertAlmostEqual(r_min, spec["dedendum_d_mm"] / 2.0, places=3)
        area2 = 0.0
        for i in range(len(pts) - 1):
            area2 += pts[i][0] * pts[i + 1][1] - pts[i + 1][0] * pts[i][1]
        self.assertGreater(area2, 0.0)  # CCW

    def test_tooth_periodicity(self):
        spec = mech_primitives.involute_spur_gear_spec(1.0, 20, points_per_flank=5)
        pts = spec["outline"]
        per_tooth = (len(pts) - 1) // 20
        self.assertEqual((len(pts) - 1) % 20, 0)
        ang = 2.0 * math.pi / 20.0
        ca, sa = math.cos(ang), math.sin(ang)
        x0, y0 = pts[0]
        xr = x0 * ca - y0 * sa
        yr = x0 * sa + y0 * ca
        xk, yk = pts[per_tooth]
        self.assertAlmostEqual(xr, xk, places=3)
        self.assertAlmostEqual(yr, yk, places=3)

    def test_backlash_thins_teeth(self):
        thin = mech_primitives.involute_spur_gear_spec(1.5, 17, backlash_mm=0.3)
        fat = mech_primitives.involute_spur_gear_spec(1.5, 17, backlash_mm=0.1)
        self.assertLess(thin["circular_tooth_thickness_mm"], fat["circular_tooth_thickness_mm"])

    def test_undercut_and_module_warnings(self):
        spec = mech_primitives.involute_spur_gear_spec(0.8, 14)
        self.assertTrue(spec["undercut_risk"])
        self.assertTrue(any("MECH-GEAR-01" in w for w in spec["warnings"]))

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            mech_primitives.involute_spur_gear_spec(1.5, 3)
        with self.assertRaises(ValueError):
            mech_primitives.involute_spur_gear_spec(0.0, 17)
        with self.assertRaises(ValueError):
            mech_primitives.involute_spur_gear_spec(1.5, 17, bore_d_mm=25.0)  # bore into root
        with self.assertRaises(ValueError):
            mech_primitives.involute_spur_gear_spec(1.0, 5, backlash_mm=1.45)  # tooth removed
        with self.assertRaises(ValueError):
            mech_primitives.involute_spur_gear_spec(1.5, 17, points_per_flank=1)


class GearPairPrimitiveTests(unittest.TestCase):
    def test_external_pair(self):
        spec = mech_primitives.gear_pair_center_distance_spec(1.5, 17, 34)
        self.assertAlmostEqual(spec["a_nom_mm"], 38.25, places=5)
        self.assertAlmostEqual(spec["a_actual_mm"], 38.5, places=5)
        self.assertAlmostEqual(spec["ratio"], 2.0, places=5)
        self.assertTrue(spec["in_recommended_band"])
        self.assertTrue(spec["interference_free"])
        self.assertFalse(spec["tooth_skip_risk"])
        self.assertEqual(spec["warnings"], [])

    def test_internal_pair(self):
        spec = mech_primitives.gear_pair_center_distance_spec(1.5, 17, 51, mesh_type="internal")
        self.assertAlmostEqual(spec["a_nom_mm"], 25.5, places=5)
        self.assertAlmostEqual(spec["a_actual_mm"], 25.75, places=5)

    def test_jam_and_skip_flags(self):
        jam = mech_primitives.gear_pair_center_distance_spec(1.5, 17, 34, backlash_clearance_mm=0.05)
        self.assertFalse(jam["interference_free"])
        skip = mech_primitives.gear_pair_center_distance_spec(1.5, 17, 34, backlash_clearance_mm=0.6)
        self.assertTrue(skip["tooth_skip_risk"])

    def test_ratio_warning_over_6(self):
        spec = mech_primitives.gear_pair_center_distance_spec(1.5, 17, 119)
        self.assertTrue(any("MECH-GEAR-05" in w for w in spec["warnings"]))

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            mech_primitives.gear_pair_center_distance_spec(1.5, 17, 17, mesh_type="internal")
        with self.assertRaises(ValueError):
            mech_primitives.gear_pair_center_distance_spec(1.5, 17, 34, mesh_type="bevel")

    def test_feeds_gate_pass(self):
        pair = mech_primitives.gear_pair_center_distance_spec(1.5, 17, 34)
        spec = pass_fixture()
        spec["gear_pairs"][0]["actual_center_dist_mm"] = pair["a_actual_mm"]
        report = check_mech_spec(spec)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])


class FourBarPrimitiveTests(unittest.TestCase):
    def test_good_linkage(self):
        spec = mech_primitives.four_bar_kinematics_spec(40.0, 15.0, 40.0, 30.0, 40.0, 140.0, steps=36)
        self.assertTrue(spec["closure_ok"])
        self.assertTrue(spec["transmission_angle_ok"])
        self.assertFalse(spec["dead_point_risk"])
        self.assertEqual(len(spec["samples"]), 37)
        self.assertGreater(spec["min_transmission_angle_deg"], 45.0)
        self.assertLess(spec["min_transmission_angle_deg"], 52.0)
        self.assertIsNotNone(spec["rocker_angle_min_deg"])
        self.assertLess(spec["rocker_angle_min_deg"], spec["rocker_angle_max_deg"])

    def test_matches_gate_sampling(self):
        prim = mech_primitives.four_bar_kinematics_spec(40.0, 15.0, 40.0, 30.0, 40.0, 140.0, steps=36)
        report = check_mech_spec(pass_fixture())
        gate_mu = report["metrics"]["linkages"][0]["min_transmission_angle_deg"]
        self.assertAlmostEqual(prim["min_transmission_angle_deg"], gate_mu, delta=0.05)

    def test_dead_point_detection(self):
        spec = mech_primitives.four_bar_kinematics_spec(40.0, 15.0, 36.0, 20.0, 60.0, 180.0)
        self.assertTrue(spec["closure_ok"])
        self.assertTrue(spec["dead_point_risk"])
        self.assertLess(spec["min_transmission_angle_deg"], 25.0)

    def test_unreachable_loop_reported_not_raised(self):
        spec = mech_primitives.four_bar_kinematics_spec(40.0, 15.0, 20.0, 15.0, 0.0, 360.0)
        self.assertFalse(spec["closure_ok"])
        self.assertTrue(spec["unreachable_crank_deg"])
        self.assertFalse(spec["crank_full_rotation_possible"])

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            mech_primitives.four_bar_kinematics_spec(40.0, 15.0, 40.0, 30.0, 140.0, 40.0)
        with self.assertRaises(ValueError):
            mech_primitives.four_bar_kinematics_spec(40.0, -15.0, 40.0, 30.0, 40.0, 140.0)
        with self.assertRaises(ValueError):
            mech_primitives.four_bar_kinematics_spec(40.0, 15.0, 40.0, 30.0, 40.0, 140.0, steps=1)


class ServoMountPrimitiveTests(unittest.TestCase):
    def test_mg90s_pocket(self):
        spec = mech_primitives.servo_mount_pocket_spec("mg90s", clearance_mm=0.3, wall_mm=2.5)
        self.assertAlmostEqual(spec["pocket"]["length_mm"], 23.4, places=4)
        self.assertAlmostEqual(spec["pocket"]["width_mm"], 12.8, places=4)
        self.assertEqual(len(spec["screw_holes"]), 2)
        self.assertAlmostEqual(spec["screw_holes"][1]["x_mm"], 13.8, places=4)
        self.assertAlmostEqual(spec["screw_holes"][0]["x_mm"], -13.8, places=4)
        self.assertEqual(spec["screw_size"], "M2")
        self.assertEqual(spec["min_screw_count"], 2)
        self.assertTrue(spec["gate_hints"]["wall_ok"])
        self.assertEqual(spec["wire_slot"]["width_mm"], 4.5)
        self.assertEqual(spec["warnings"], [])

    def test_all_servo_types(self):
        for key, length in (("mg90s", 22.8), ("mg996r", 40.7), ("es08a", 23.0)):
            spec = mech_primitives.servo_mount_pocket_spec(key)
            self.assertAlmostEqual(spec["body_mm"][0], length, places=4)
            self.assertEqual(spec["evidence_level"], "E1_wiki_only")

    def test_thin_wall_flags_gate_hint(self):
        spec = mech_primitives.servo_mount_pocket_spec("mg90s", wall_mm=1.5)
        self.assertFalse(spec["gate_hints"]["wall_ok"])
        self.assertTrue(any("MECH-TORQ-05" in w for w in spec["warnings"]))

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            mech_primitives.servo_mount_pocket_spec("sg90")
        with self.assertRaises(ValueError):
            mech_primitives.servo_mount_pocket_spec("mg90s", clearance_mm=-0.1)
        with self.assertRaises(ValueError):
            mech_primitives.servo_mount_pocket_spec("mg90s", wire_slot_w_mm=0.0)


class BearingHousingPrimitiveTests(unittest.TestCase):
    def test_608zz_housing(self):
        spec = mech_primitives.bearing_housing_spec("608zz", press_clearance_mm=0.15, wall_mm=3.0)
        self.assertAlmostEqual(spec["bore_d_mm"], 21.85, places=4)
        self.assertAlmostEqual(spec["outer_d_mm"], 28.0, places=4)
        self.assertAlmostEqual(spec["retention_lip"]["lip_bore_d_mm"], 19.6, places=4)
        self.assertAlmostEqual(spec["seat_depth_mm"], 7.0, places=4)
        self.assertTrue(spec["gate_hints"]["wall_ok"])
        self.assertTrue(spec["gate_hints"]["press_in_band"])
        self.assertEqual(spec["warnings"], [])

    def test_mr105zz_housing(self):
        spec = mech_primitives.bearing_housing_spec("mr105zz")
        self.assertAlmostEqual(spec["bore_d_mm"], 9.85, places=4)
        self.assertAlmostEqual(spec["outer_d_mm"], 16.0, places=4)
        self.assertAlmostEqual(spec["bearing_id_mm"], 5.0, places=4)

    def test_out_of_band_warnings(self):
        spec = mech_primitives.bearing_housing_spec("608zz", press_clearance_mm=0.3, wall_mm=2.0)
        self.assertFalse(spec["gate_hints"]["press_in_band"])
        self.assertFalse(spec["gate_hints"]["wall_ok"])
        self.assertEqual(len(spec["warnings"]), 2)

    def test_feeds_gate_pass(self):
        housing = mech_primitives.bearing_housing_spec("608zz")
        spec = pass_fixture()
        spec["bearings_and_shafts"][0]["hole_d_mm"] = housing["bore_d_mm"]
        report = check_mech_spec(spec)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            mech_primitives.bearing_housing_spec("6001zz")
        with self.assertRaises(ValueError):
            mech_primitives.bearing_housing_spec("608zz", retention_lip_mm=7.0)  # rubs inner ring
        with self.assertRaises(ValueError):
            mech_primitives.bearing_housing_spec("608zz", wall_mm=0.0)




def _write_box_stl(path: Path, x0: float, y0: float, z0: float, x1: float, y1: float, z1: float) -> None:
    """Write a minimal watertight 12-triangle binary STL box."""
    import struct
    v = [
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
    buf = bytearray(80)
    buf += struct.pack("<I", len(tris))
    for i0, i1, i2 in tris:
        buf += struct.pack("<3f", 0.0, 0.0, 0.0)
        for idx in (i0, i1, i2):
            buf += struct.pack("<3f", *v[idx])
        buf += struct.pack("<H", 0)
    path.write_bytes(bytes(buf))


class TestKinematicsSweep3D(unittest.TestCase):
    """Sprint M3: 3D multi-pose swept collision checking against fab-kinematics/v1."""

    def _setup_pair(self, tmp: Path, arm_box, obstacle_box):
        _write_box_stl(tmp / "arm.stl", *arm_box)
        _write_box_stl(tmp / "post.stl", *obstacle_box)

    def test_revolute_sweep_clear_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            self._setup_pair(d, (5.0, -2.0, 0.0, 20.0, 2.0, 4.0), (0.0, 25.0, 0.0, 6.0, 30.0, 6.0))
            spec = pass_fixture()
            spec["kinematics"] = {
                "schema": "fab-kinematics/v1",
                "static_parts": ["post.stl"],
                "joints": [
                    {
                        "id": "yaw",
                        "type": "revolute",
                        "axis": [0, 0, 1],
                        "pivot_mm": [0, 0, 0],
                        "range": [0, 90],
                        "default": 0,
                        "parts": ["arm.stl"],
                    }
                ],
                "sample_steps": 11,
            }
            rep = check_mech_spec(spec, stl_dir=d)
            self.assertEqual(rep["status"], "PASS", rep["failures"])
            self.assertEqual(rep["metrics"]["kinematics_sweep_3d"]["poses_checked"], 11)
            self.assertEqual(rep["metrics"]["kinematics_sweep_3d"]["collisions"], [])

    def test_revolute_sweep_collision_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            # Arm along +X rotates around Z into post on +Y
            self._setup_pair(d, (5.0, -2.0, 0.0, 25.0, 2.0, 4.0), (-2.0, 15.0, 0.0, 2.0, 22.0, 4.0))
            spec = pass_fixture()
            spec["kinematics"] = {
                "schema": "fab-kinematics/v1",
                "static_parts": ["post.stl"],
                "joints": [
                    {
                        "id": "yaw",
                        "type": "revolute",
                        "axis": [0, 0, 1],
                        "pivot_mm": [0, 0, 0],
                        "range": [0, 90],
                        "default": 0,
                        "parts": ["arm.stl"],
                    }
                ],
                "sample_steps": 11,
            }
            rep = check_mech_spec(spec, stl_dir=d)
            self.assertEqual(rep["status"], "FAIL")
            self.assertTrue(any("MECH-SWEEP-02" in f and "3D swept collision" in f for f in rep["failures"]))
            self.assertTrue(rep["metrics"]["kinematics_sweep_3d"]["collisions"])

    def test_ignore_pairs_suppresses_collision(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            self._setup_pair(d, (5.0, -2.0, 0.0, 25.0, 2.0, 4.0), (-2.0, 15.0, 0.0, 2.0, 22.0, 4.0))
            spec = pass_fixture()
            spec["kinematics"] = {
                "schema": "fab-kinematics/v1",
                "static_parts": ["post.stl"],
                "ignore_pairs": [["post.stl", "arm.stl"]],
                "joints": [
                    {
                        "id": "yaw",
                        "type": "revolute",
                        "axis": [0, 0, 1],
                        "pivot_mm": [0, 0, 0],
                        "range": [0, 90],
                        "default": 0,
                        "parts": ["arm.stl"],
                    }
                ],
                "sample_steps": 9,
            }
            rep = check_mech_spec(spec, stl_dir=d)
            self.assertEqual(rep["status"], "PASS", rep["failures"])

    def test_coupled_prismatic_collision_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            self._setup_pair(d, (0.0, 0.0, 0.0, 5.0, 5.0, 5.0), (12.0, 0.0, 0.0, 18.0, 5.0, 5.0))
            spec = pass_fixture()
            spec["kinematics"] = {
                "schema": "fab-kinematics/v1",
                "static_parts": ["post.stl"],
                "joints": [
                    {
                        "id": "pinion",
                        "type": "revolute",
                        "axis": [0, 0, 1],
                        "pivot_mm": [0, 0, 0],
                        "range": [0, 90],
                        "default": 0,
                        "parts": [],
                    },
                    {
                        "id": "rack",
                        "type": "prismatic",
                        "axis": [1, 0, 0],
                        "range": [0, 20],
                        "default": 0,
                        "parts": ["arm.stl"],
                    },
                ],
                "couplings": [
                    {
                        "driver_joint": "pinion",
                        "driven_joint": "rack",
                        "ratio": 0.2,
                        "offset": 0.0,
                        "kind": "rack_pinion",
                    }
                ],
                "sample_steps": 10,
            }
            rep = check_mech_spec(spec, stl_dir=d)
            self.assertEqual(rep["status"], "FAIL")
            self.assertTrue(any("3D swept collision" in f for f in rep["failures"]))

    def test_cli_stl_dir_and_kinematics_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            self._setup_pair(d, (5.0, -2.0, 0.0, 20.0, 2.0, 4.0), (0.0, 25.0, 0.0, 6.0, 30.0, 6.0))
            spec_p = d / "mech-spec.json"
            kin_p = d / "kinematics.json"
            spec_p.write_text(json.dumps(pass_fixture()), encoding="utf-8")
            kin_p.write_text(
                json.dumps(
                    {
                        "schema": "fab-kinematics/v1",
                        "static_parts": ["post.stl"],
                        "joints": [
                            {
                                "id": "yaw",
                                "type": "revolute",
                                "axis": [0, 0, 1],
                                "pivot_mm": [0, 0, 0],
                                "range": [0, 90],
                                "default": 0,
                                "parts": ["arm.stl"],
                            }
                        ],
                        "sample_steps": 7,
                    }
                ),
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, str(GATE_PATH), str(spec_p), "--stl-dir", str(d), "--kinematics", str(kin_p)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "PASS")
            self.assertEqual(payload["metrics"]["kinematics_sweep_3d"]["poses_checked"], 7)

    def test_missing_stl_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            spec = pass_fixture()
            spec["kinematics"] = {
                "schema": "fab-kinematics/v1",
                "static_parts": ["missing_base.stl"],
                "joints": [
                    {
                        "id": "yaw",
                        "type": "revolute",
                        "axis": [0, 0, 1],
                        "pivot_mm": [0, 0, 0],
                        "range": [0, 90],
                        "default": 0,
                        "parts": ["missing_arm.stl"],
                    }
                ],
            }
            rep = check_mech_spec(spec, stl_dir=d)
            self.assertEqual(rep["status"], "FAIL")
            self.assertTrue(any("Missing STL" in f for f in rep["failures"]))


class RackSlideBomCrossCheckTests(unittest.TestCase):
    @staticmethod
    def _fail_rules(rep: dict[str, Any]) -> set[str]:
        return {f.split()[0] for f in rep["failures"]}

    def test_rack_pinion_pass_and_fail(self) -> None:
        import copy

        spec = pass_fixture()
        spec["gear_pairs"] = []
        spec["rack_pinion"] = {
            "name": "lift_rack",
            "module_mm": 1.25,
            "pinion_teeth": 18,
            "rack_teeth": 15,
            "center_distance_offset_mm": 0.27,
            "face_width_mm": 8.0,
            "usable_travel_mm": 43.2,
            "stroke_required_mm": 30.0,
            "pinion_material": "PLA",
            "rack_material": "PLA",
        }
        rep = check_mech_spec(spec)
        self.assertEqual(rep["status"], "PASS", rep)
        self.assertEqual(len(rep["metrics"]["rack_pinions"]), 1)

        bad = copy.deepcopy(spec)
        bad["rack_pinion"]["center_distance_offset_mm"] = 0.02
        bad["rack_pinion"]["usable_travel_mm"] = 20.0
        rep_bad = check_mech_spec(bad)
        self.assertEqual(rep_bad["status"], "FAIL")
        self.assertIn("MECH-GEAR-02", self._fail_rules(rep_bad))
        self.assertIn("MECH-GEAR-03", self._fail_rules(rep_bad))

    def test_linear_guides_slide_01_rules(self) -> None:
        import copy

        spec = pass_fixture()
        spec["linear_guides"] = [
            {
                "name": "dual_rail",
                "guide_length_mm": 30.0,
                "guide_width_mm": 12.0,
                "radial_clearance_mm": 0.25,
                "guide_count": 2,
                "cantilever_offset_mm": 15.0,
            }
        ]
        self.assertEqual(check_mech_spec(spec)["status"], "PASS")

        bad_ld = copy.deepcopy(spec)
        bad_ld["linear_guides"][0]["guide_length_mm"] = 12.0
        rep_ld = check_mech_spec(bad_ld)
        self.assertEqual(rep_ld["status"], "FAIL")
        self.assertIn("MECH-SLIDE-01", self._fail_rules(rep_ld))

        bad_clr = copy.deepcopy(spec)
        bad_clr["linear_guides"][0]["radial_clearance_mm"] = 1.5
        rep_clr = check_mech_spec(bad_clr)
        self.assertEqual(rep_clr["status"], "FAIL")
        self.assertIn("MECH-SLIDE-01", self._fail_rules(rep_clr))

        bad_cant = copy.deepcopy(spec)
        bad_cant["linear_guides"][0]["guide_count"] = 1
        bad_cant["linear_guides"][0]["cantilever_offset_mm"] = 50.0
        rep_cant = check_mech_spec(bad_cant)
        self.assertEqual(rep_cant["status"], "FAIL")
        self.assertIn("MECH-SLIDE-01", self._fail_rules(rep_cant))

        # Prismatic joint without linear_guides -> WARN MECH-SLIDE-01
        warn_spec = pass_fixture()
        warn_spec["kinematics"] = {
            "schema": "fab-kinematics/v1",
            "joints": [{"id": "lift", "type": "prismatic", "axis": [0, 0, 1], "range": [0, 30], "parts": []}],
        }
        rep_warn = check_mech_spec(warn_spec)
        self.assertEqual(rep_warn["status"], "WARN")
        self.assertTrue(any("MECH-SLIDE-01" in w for w in rep_warn["warnings"]))

    def test_bom_crosscheck_current_sense_and_slip_ring(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bom_plain = Path(td) / "bom_plain.csv"
            bom_plain.write_text("item,qty,notes\nMG90S Servo,2,Actuator\nESP32-S3,1,MCU\n", encoding="utf-8")
            bom_hw = Path(td) / "bom_hw.csv"
            bom_hw.write_text("item,qty,notes\nINA219 Current Sensor,1,I2C\nCapsule Slip Ring 6-wire,1,360deg\n", encoding="utf-8")

            spec = pass_fixture()
            spec["actuators"][0]["stall_protection"] = ["soft_limit", "current_sense"]
            spec["sweeps_and_cables"]["cable_passages"][0]["slip_ring"] = True

            rep_fail = check_mech_spec(spec, bom_path=bom_plain)
            self.assertEqual(rep_fail["status"], "FAIL")
            self.assertIn("MECH-TORQ-04", self._fail_rules(rep_fail))
            self.assertIn("MECH-SWEEP-05", self._fail_rules(rep_fail))

            rep_pass = check_mech_spec(spec, bom_path=bom_hw)
            self.assertEqual(rep_pass["status"], "PASS", rep_pass)


class DrivetrainCouplingAndSnapDeadlockTests(unittest.TestCase):
    @staticmethod
    def _fail_rules(rep: dict) -> set[str]:
        return {f.split()[0] for f in rep["failures"]}

    def test_smooth_drive_bore_fails_couple_01_and_horn_pocket_passes(self) -> None:
        spec = pass_fixture()
        spec["bearings_and_shafts"].append({
            "name": "pinion_servo_spline_bore",
            "fit_type": "fdm_shaft_slide",
            "nominal_d_mm": 4.2,
            "hole_d_mm": 4.4,
        })
        rep = check_mech_spec(spec)
        self.assertEqual(rep["status"], "FAIL")
        self.assertIn("MECH-COUPLE-01", self._fail_rules(rep))
        self.assertTrue(any("4.8-4.9" in w for w in rep["warnings"]))

        spec["bearings_and_shafts"][-1].update(nominal_d_mm=4.9, hole_d_mm=5.1, torque_coupling="horn_pocket")
        rep_ok = check_mech_spec(spec)
        self.assertEqual(rep_ok["status"], "PASS", rep_ok["failures"] + rep_ok["warnings"])

    def test_multi_part_revolute_joint_requires_part_coupling(self) -> None:
        spec = pass_fixture()
        spec["kinematics"] = {
            "schema": "fab-kinematics/v1",
            "joints": [
                {
                    "id": "lid_hinge",
                    "type": "revolute",
                    "axis": [-1, 0, 0],
                    "pivot_mm": [0, 42, 39.5],
                    "range": [0, 90],
                    "parts": ["upper_cover.stl", "cover_gear_z36.stl"],
                }
            ],
        }
        rep = check_mech_spec(spec)
        self.assertEqual(rep["status"], "FAIL")
        self.assertIn("MECH-COUPLE-02", self._fail_rules(rep))

        spec["kinematics"]["joints"][0]["part_coupling"] = "flange_bolts"
        rep_ok = check_mech_spec(spec)
        self.assertEqual(rep_ok["status"], "PASS", rep_ok["failures"])

    def test_stroke_ratio_shortfall_fails_couple_03(self) -> None:
        spec = pass_fixture()
        spec["actuators"] = [spec["actuators"][0]]
        spec["actuators"][0].update(work_min_deg=5.0, work_max_deg=135.0)
        spec["power_rail"]["concurrent_stall_count"] = 1
        spec["kinematics"] = {
            "schema": "fab-kinematics/v1",
            "joints": [
                {"id": "servo_drive", "type": "revolute", "axis": [1, 0, 0], "range": [0, 135], "parts": ["pinion.stl"]},
                {"id": "lid_hinge", "type": "revolute", "axis": [-1, 0, 0], "range": [0, 90], "parts": ["lid.stl"]},
            ],
            "couplings": [{"driver_joint": "servo_drive", "driven_joint": "lid_hinge", "ratio": 24.0 / 36.0}],
        }
        rep = check_mech_spec(spec)
        self.assertEqual(rep["status"], "FAIL")
        self.assertIn("MECH-COUPLE-03", self._fail_rules(rep))

        spec["actuators"][0]["work_max_deg"] = 140.0
        rep_ok = check_mech_spec(spec)
        self.assertEqual(rep_ok["status"], "PASS", rep_ok["failures"])

    def test_motorized_lid_snap_fit_requires_release_bevel(self) -> None:
        spec = pass_fixture()
        spec["actuators"][0]["name"] = "lid_mg90s"
        spec["enclosure"] = {"snap_fit": {"count": 2, "undercut_mm": 0.6}}
        rep = check_mech_spec(spec)
        self.assertEqual(rep["status"], "FAIL")
        self.assertIn("MECH-SNAP-01", self._fail_rules(rep))

        spec["enclosure"]["snap_fit"]["release_bevel_deg"] = 45.0
        rep_ok = check_mech_spec(spec)
        self.assertEqual(rep_ok["status"], "PASS", rep_ok["failures"])

    def test_continuous_gear_skipped_teeth_fails_mech_gear_06(self) -> None:
        spec = pass_fixture()
        spec["gear_pairs"][0]["skipped_teeth"] = [44, 45]
        rep = check_mech_spec(spec)
        self.assertEqual(rep["status"], "FAIL")
        self.assertIn("MECH-GEAR-06", self._fail_rules(rep))

        # Single skipped tooth warns instead of failing
        spec["gear_pairs"][0]["skipped_teeth"] = [44]
        rep_warn = check_mech_spec(spec)
        self.assertEqual(rep_warn["status"], "WARN")

        # Full teeth (or non-continuous sector gear) passes cleanly
        spec["gear_pairs"][0]["skipped_teeth"] = []
        rep_ok = check_mech_spec(spec)
        self.assertEqual(rep_ok["status"], "PASS", rep_ok["failures"])

    def test_28byj48_single_d_bore_rejected(self) -> None:
        spec = pass_fixture()
        spec["bearings_and_shafts"].append({
            "name": "pinion_28byj48_motor_shaft",
            "fit_type": "fdm_shaft_slide",
            "nominal_d_mm": 5.0,
            "hole_d_mm": 5.25,
            "seat_wall_mm": 2.8,
            "torque_coupling": "d_flat",
            "bore_type": "single_d",
            "flat_count": 1,
        })
        rep = check_mech_spec(spec)
        self.assertEqual(rep["status"], "FAIL")
        self.assertIn("MECH-COUPLE-01", self._fail_rules(rep))

        spec["bearings_and_shafts"][-1]["bore_type"] = "double_d"
        spec["bearings_and_shafts"][-1]["flat_count"] = 2
        rep_ok = check_mech_spec(spec)
        self.assertEqual(rep_ok["status"], "PASS", rep_ok["failures"])

    def test_bom_fastener_clearance_qty_and_set_screw_crosscheck(self) -> None:
        import tempfile
        spec = pass_fixture()
        spec["fasteners"] = [
            {"name": "motor_clamp", "thread": "M3", "qty": 2, "clearance_hole_d_mm": 2.7},
            {"name": "pinion_lock", "thread": "M3", "qty": 2, "kind": "set_screw"},
        ]
        with tempfile.TemporaryDirectory() as td:
            bom = Path(td) / "bom.csv"
            bom.write_text("item,qty,notes\nM3x8 screw,2,cover only\n", encoding="utf-8")
            rep = check_mech_spec(spec, bom_path=bom)
            self.assertEqual(rep["status"], "FAIL")
            self.assertIn("MECH-BOM-01", self._fail_rules(rep))
            joined = " ".join(rep["failures"])
            self.assertIn("too small for M3", joined)
            self.assertIn("set_screw", joined)
            self.assertIn("only lists 2x", joined)

            # Fix clearance hole, thread, and BOM quantities -> PASS
            spec["fasteners"][0]["thread"] = "M2.5"
            spec["fasteners"][0]["clearance_hole_d_mm"] = 2.8
            bom.write_text(
                "item,qty,notes\nINA219 current sensor,1,stall protection\nM2.5x10 screw,2,motor clamp\nM3x4 紧定顶丝,2,pinion and knob\n",
                encoding="utf-8",
            )
            rep_ok = check_mech_spec(spec, bom_path=bom)
            self.assertEqual(rep_ok["status"], "PASS", rep_ok["failures"])

    def test_fdm_bearing_seat_and_set_screw_hub_thickness(self) -> None:
        spec = pass_fixture()
        spec["bearings_and_shafts"][0] = {
            "name": "yaw_608_petg",
            "fit_type": "fdm_bearing_seat",
            "nominal_d_mm": 22.0,
            "hole_d_mm": 21.85,
            "housing_wall_mm": 3.0,
        }
        spec["fasteners"] = [
            {"name": "pointer_hub_lock", "thread": "M3", "qty": 1, "kind": "set_screw", "hub_thickness_mm": 2.0},
        ]
        with tempfile.TemporaryDirectory() as td:
            bom = Path(td) / "bom.csv"
            bom.write_text("item,qty,notes\nINA219 current sensor,1,stall\nM3x4 顶丝,2,set screw\n", encoding="utf-8")
            rep_bad = check_mech_spec(spec, bom_path=bom)
            self.assertEqual(rep_bad["status"], "FAIL")
            self.assertIn("MECH-GEAR-04", self._fail_rules(rep_bad))
            self.assertIn("MECH-BOM-01", self._fail_rules(rep_bad))

            # Fix bore to +0.16 mm (22.16 mm) and pointer hub thickness to 5.5 mm -> PASS
            spec["bearings_and_shafts"][0]["hole_d_mm"] = 22.16
            spec["fasteners"][0]["hub_thickness_mm"] = 5.5
            rep_ok = check_mech_spec(spec, bom_path=bom)
            self.assertEqual(rep_ok["status"], "PASS", rep_ok["failures"] + rep_ok["warnings"])


if __name__ == "__main__":
    unittest.main(verbosity=2)