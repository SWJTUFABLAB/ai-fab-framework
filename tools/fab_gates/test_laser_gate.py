#!/usr/bin/env python3
"""Standard-library unit tests and deterministic fixtures for laser_gate.py / laser_primitives.py."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from laser_gate import (  # noqa: E402
    EXTENDED_RULE_IDS,
    RULE_IDS,
    SVG_GEOMETRY_RULE_IDS,
    analyze_nesting_svg,
    check_laser_spec,
    check_svg_only,
    rect_gap_mm,
)


def _load_laser_primitives():
    candidates = [
        HERE / "laser_primitives.py",  # staging hand-off directory
        HERE.parent / "fab_cad" / "laser_primitives.py",  # merged tools/fab_gates layout
    ]
    for candidate in candidates:
        if candidate.is_file():
            spec = importlib.util.spec_from_file_location("laser_primitives", candidate)
            if spec is None or spec.loader is None:
                break
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise RuntimeError("Cannot locate laser_primitives.py in staging or merged repository layout")


laser_primitives = _load_laser_primitives()
GATE_PATH = HERE / "laser_gate.py"
RULE_RE = re.compile(r"(?:LASER|SVG)-[A-Z-]+-\d{2}")


def pass_fixture() -> dict:
    """Return a fresh, fully green 3 mm birch-ply organizer fixture (no shared mutable state)."""
    return {
        "material": {
            "name": "birch_plywood",
            "family": "plywood",
            "thickness_nominal_mm": 3.0,
            "thickness_measured_mm": 3.04,
            "kerf_mm": 0.15,
            "kerf_source": "measured",
            "protective_film": True,
            "grain_angle_deg": 0,
        },
        "machine": {
            "name": "CO2-6040",
            "bed_mm": [600, 400],
            "kerf_mm": 0.15,
            "bed_type": "honeycomb",
            "air_assist": True,
        },
        "joints": {
            "finger": [
                {
                    "name": "box_corners",
                    "thickness_mm": 3.04,
                    "finger_w_mm": 8.0,
                    "shoulder_w_mm": 8.0,
                    "inner_corner_r_mm": 0.5,
                    "fit": "slide",
                    "fit_clearance_mm": 0.2,
                    "kerf_compensated": True,
                    "tab_offset_mm": 0.1,
                }
            ],
            "tslot": [
                {
                    "name": "lid_lock",
                    "thickness_mm": 3.04,
                    "screw_d_mm": 3.2,
                    "nut_w_mm": 5.6,
                    "nut_t_mm": 2.0,
                    "screw_len_mm": 12.0,
                    "slot_w_mm": 5.9,
                    "slot_depth_mm": 2.3,
                    "inner_corner_r_mm": 0.5,
                }
            ],
            "living_hinge": [
                {
                    "name": "lid_hinge",
                    "thickness_mm": 3.04,
                    "bend_len_mm": 80,
                    "width_mm": 20,
                    "slit_pitch_mm": 1.8,
                    "bridge_mm": 2.0,
                    "bend_radius_mm": 12.0,
                    "slit_to_grain_angle_deg": 0,
                }
            ],
        },
        "nesting": {
            "bed_mm": [600, 400],
            "margin_mm": 10,
            "min_spacing_mm": 3.0,
            "duplicate_line_count": 0,
            "open_path_count": 0,
            "cut_order": "inner_first",
            "layers": {"inner_cut": "#0000FF", "outer_cut": "#FF0000", "engrave": "#00FF00"},
            "panels": [
                {"name": "bottom", "x_mm": 10, "y_mm": 10, "w_mm": 120, "h_mm": 80},
                {"name": "lid", "x_mm": 140, "y_mm": 10, "w_mm": 120, "h_mm": 80},
                {"name": "left_wall", "x_mm": 10, "y_mm": 100, "w_mm": 80, "h_mm": 76},
            ],
        },
    }


def acrylic_fixture() -> dict:
    """Green cast-acrylic window fixture: clearance fit, R1.5 inner corners, no living hinge."""
    spec = pass_fixture()
    spec["material"] = {
        "name": "cast_acrylic",
        "family": "acrylic",
        "thickness_nominal_mm": 3.0,
        "thickness_measured_mm": 3.02,
        "kerf_mm": 0.12,
        "kerf_source": "measured",
        "protective_film": True,
    }
    spec["machine"]["kerf_mm"] = 0.12
    del spec["joints"]["living_hinge"]
    finger = spec["joints"]["finger"][0]
    finger.update({"thickness_mm": 3.02, "inner_corner_r_mm": 1.5, "fit_clearance_mm": 0.15, "tab_offset_mm": 0.09})
    spec["joints"]["tslot"][0].update({"thickness_mm": 3.02, "inner_corner_r_mm": 1.5})
    return spec


def failure_rule_ids(report: dict) -> set[str]:
    return {match.group(0) for finding in report["failures"] if (match := RULE_RE.search(finding))}


class LaserGateFixtureTests(unittest.TestCase):
    maxDiff = None

    def assert_only_failure_rule(self, report: dict, expected_rule: str) -> None:
        self.assertEqual(report["status"], "FAIL", report)
        self.assertGreater(report["failure_count"], 0, report)
        self.assertIn(expected_rule, failure_rule_ids(report), report["failures"])
        self.assertEqual(failure_rule_ids(report), {expected_rule}, report["failures"])

    def test_01_full_green_pass_fixture_covers_all_15_rules(self) -> None:
        report = check_laser_spec(pass_fixture())
        self.assertEqual(report["status"], "PASS", report)
        self.assertEqual(report["failure_count"], 0, report)
        self.assertEqual(report["warning_count"], 0, report)
        self.assertEqual(report["failures"], [])
        self.assertEqual(report["warnings"], [])
        coverage = report["metrics"]["rule_coverage"]
        self.assertEqual(set(coverage), set(RULE_IDS))
        self.assertEqual(len(RULE_IDS), 15)
        self.assertEqual({rule: state for rule, state in coverage.items() if state != "PASS"}, {}, coverage)
        self.assertEqual(report["metrics"]["rules_evaluated"], 15)

    def test_02_banned_pvc_abs_pc_fail_mat_01(self) -> None:
        for name in ("PVC", "expanded PVC sheet", "ABS", "PC", "polycarbonate"):
            with self.subTest(material=name):
                spec = pass_fixture()
                spec["material"]["name"] = name
                report = check_laser_spec(spec)
                self.assert_only_failure_rule(report, "LASER-MAT-01")

    def test_03_panel_spacing_under_2mm_fails_nest_03(self) -> None:
        spec = pass_fixture()
        spec["nesting"]["panels"][1]["x_mm"] = 131.5  # 1.5 mm from the 120 mm wide bottom panel
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-NEST-03")
        self.assertLess(report["metrics"]["nesting"]["spacing"]["min_panel_gap_mm"], 2.0)
        self.assertGreaterEqual(rect_gap_mm((0, 0, 10, 10), (12, 5, 10, 10)), 2.0)

    def test_04_duplicate_lines_fail_nest_01(self) -> None:
        spec = pass_fixture()
        spec["nesting"]["duplicate_line_count"] = 2
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-NEST-01")

    def test_05_acrylic_sharp_inner_corner_fails_joint_05(self) -> None:
        spec = acrylic_fixture()
        spec["joints"]["finger"][0]["inner_corner_r_mm"] = 0.5
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-JOINT-05")

    def test_06_acrylic_interference_fit_fails_joint_03(self) -> None:
        spec = acrylic_fixture()
        spec["joints"]["finger"][0].update({"fit": "slide", "fit_clearance_mm": -0.1, "tab_offset_mm": 0.34})
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-JOINT-03")
        spec = acrylic_fixture()
        spec["joints"]["finger"][0]["fit"] = "press"
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-JOINT-03")

    def test_07_narrow_finger_fails_joint_01(self) -> None:
        spec = pass_fixture()
        spec["joints"]["finger"][0]["finger_w_mm"] = 3.0
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-JOINT-01")
        spec = pass_fixture()
        spec["joints"]["finger"][0]["shoulder_w_mm"] = 4.0
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-JOINT-01")

    def test_08_missing_critical_field_never_silently_passes(self) -> None:
        spec = pass_fixture()
        del spec["material"]["kerf_mm"]
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-KERF-01")
        self.assertTrue(any("kerf_mm" in finding for finding in report["failures"]))

        spec = pass_fixture()
        del spec["joints"]["finger"][0]["fit_clearance_mm"]
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-KERF-02")

        spec = pass_fixture()
        spec["joints"]["finger"][0]["kerf_compensated"] = False
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-KERF-02")

        report = check_laser_spec({})
        self.assertEqual(report["status"], "FAIL")
        self.assertGreaterEqual(report["failure_count"], 1)
        self.assertIn("LASER-MAT-01", failure_rule_ids(report))
        self.assertIn("JSON object", report["failures"][0])

    def test_09_kerf_out_of_range_fails_kerf_01(self) -> None:
        spec = pass_fixture()
        spec["material"]["kerf_mm"] = 1.8  # slit pitch confused with kerf
        report = check_laser_spec(spec)
        self.assertEqual(report["status"], "FAIL")
        # An implausible kerf also invalidates everything derived from it.
        self.assertEqual(failure_rule_ids(report), {"LASER-KERF-01", "LASER-KERF-02", "LASER-JOINT-04"})

    def test_10_tab_offset_formula_mismatch_fails_kerf_02(self) -> None:
        spec = pass_fixture()
        spec["joints"]["finger"][0]["tab_offset_mm"] = 0.5  # 2*0.15 - 0.2 = 0.10 expected
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-KERF-02")
        self.assertAlmostEqual(report["metrics"]["joints"]["finger"][0]["expected_tab_offset_mm"], 0.1)

    def test_11_thickness_drift_and_unlocked_joint_fail_kerf_03(self) -> None:
        spec = pass_fixture()
        spec["material"]["thickness_measured_mm"] = 2.6  # -13.3% drift
        report = check_laser_spec(spec)
        self.assertEqual(failure_rule_ids(report), {"LASER-KERF-03"})
        self.assertLess(report["metrics"]["material"]["thickness_drift_pct"], -10.0)

        spec = pass_fixture()
        spec["joints"]["tslot"][0]["thickness_mm"] = 5.0  # sized on another sheet
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-KERF-03")

    def test_12_tslot_undersized_and_short_screw_fail_joint_02(self) -> None:
        spec = pass_fixture()
        spec["joints"]["tslot"][0]["slot_w_mm"] = 5.4  # nut is 5.6 mm wide
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-JOINT-02")
        spec = pass_fixture()
        spec["joints"]["tslot"][0]["screw_len_mm"] = 4.0
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-JOINT-02")

    def test_13_living_hinge_bridge_and_radius_fail_joint_04(self) -> None:
        spec = pass_fixture()
        spec["joints"]["living_hinge"][0]["bridge_mm"] = 1.0
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-JOINT-04")
        spec = pass_fixture()
        spec["joints"]["living_hinge"][0]["bend_radius_mm"] = 4.0
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-JOINT-04")

    def test_14_open_paths_and_outer_first_cut_fail_nest(self) -> None:
        spec = pass_fixture()
        spec["nesting"]["open_path_count"] = 1
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-NEST-01")

        spec = pass_fixture()
        spec["nesting"]["cut_order"] = "outer_first"
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-NEST-02")

        spec = pass_fixture()
        spec["nesting"]["layers"] = {"inner_cut": "#FF0000", "outer_cut": "#FF0000", "engrave": "#00FF00"}
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-NEST-02")

    def test_15_bed_margin_violation_fails_nest_04(self) -> None:
        spec = pass_fixture()
        spec["nesting"]["panels"][0]["x_mm"] = 5.0
        report = check_laser_spec(spec)
        self.assert_only_failure_rule(report, "LASER-NEST-04")

    def test_16_missing_nesting_and_unmeasured_kerf_warn(self) -> None:
        spec = pass_fixture()
        del spec["nesting"]
        report = check_laser_spec(spec)
        self.assertEqual(report["status"], "WARN")
        self.assertEqual(report["failure_count"], 0)
        self.assertIn("LASER-NEST-01", {RULE_RE.search(item).group(0) for item in report["warnings"]})
        self.assertEqual(report["metrics"]["rule_coverage"]["LASER-NEST-03"], "NOT_EVALUATED")

        spec = pass_fixture()
        spec["material"]["kerf_source"] = "assumed"
        del spec["material"]["thickness_measured_mm"]
        report = check_laser_spec(spec)
        self.assertEqual(report["status"], "WARN")
        self.assertEqual(report["failure_count"], 0)
        warned = {RULE_RE.search(item).group(0) for item in report["warnings"]}
        self.assertTrue({"LASER-KERF-01", "LASER-KERF-03"} <= warned, report["warnings"])

    def test_17_joints_as_flat_list_are_grouped_by_type(self) -> None:
        spec = pass_fixture()
        joints = spec["joints"]
        spec["joints"] = [
            dict(joints["finger"][0], type="finger"),
            dict(joints["tslot"][0], type="t_slot"),
            dict(joints["living_hinge"][0], type="living_hinge"),
        ]
        report = check_laser_spec(spec)
        self.assertEqual(report["status"], "PASS", report)
        counts = report["metrics"]["joints"]
        self.assertEqual((len(counts["finger"]), len(counts["tslot"]), len(counts["living_hinge"])), (1, 1, 1))

    def test_18_cli_json_report_exit_codes_and_svg(self) -> None:
        with tempfile.TemporaryDirectory(prefix="laser-gate-test-") as temp_dir:
            root = Path(temp_dir)
            spec_path = root / "laser-spec.json"
            report_path = root / "report.json"
            svg_path = root / "nesting.svg"
            spec_path.write_text(json.dumps(pass_fixture()), encoding="utf-8")
            export = laser_primitives.export_panels_to_svg(
                _export_panels(), [600, 400], svg_path
            )
            self.assertEqual(export["panels_outside_bed"], [])

            passed = subprocess.run(
                [sys.executable, str(GATE_PATH), str(spec_path), "--svg", str(svg_path), "--out", str(report_path)],
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(passed.returncode, 0, passed.stdout + passed.stderr)
            report = json.loads(passed.stdout)
            self.assertEqual(report["status"], "PASS", report)
            self.assertEqual(json.loads(report_path.read_text(encoding="utf-8"))["status"], "PASS")
            svg_metrics = report["metrics"]["svg"]
            self.assertTrue(svg_metrics["inner_before_outer"])
            self.assertEqual(svg_metrics["duplicate_cut_count"], 0)
            self.assertEqual(svg_metrics["open_cut_count"], 0)
            self.assertEqual(svg_metrics["counts"]["outer_cut"], 3)
            self.assertGreaterEqual(svg_metrics["spacing"]["min_panel_gap_mm"], 2.0)

            bad = pass_fixture()
            bad["material"]["name"] = "PVC"
            spec_path.write_text(json.dumps(bad), encoding="utf-8")
            failed = subprocess.run(
                [sys.executable, str(GATE_PATH), str(spec_path)],
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(failed.returncode, 1, failed.stdout + failed.stderr)
            self.assertEqual(json.loads(failed.stdout)["status"], "FAIL")

            missing = subprocess.run(
                [sys.executable, str(GATE_PATH), str(root / "does-not-exist.json")],
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(missing.returncode, 1, missing.stdout + missing.stderr)
            self.assertEqual(json.loads(missing.stdout)["failure_count"], 1)


def _export_panels() -> list[dict]:
    finger = laser_primitives.finger_joint_panel_spec(120, 80, 3.0, edges={"top": "tab", "right": "slot", "bottom": "tab", "left": "slot"})
    tslot = laser_primitives.tslot_cutout_spec()
    hinge = laser_primitives.living_hinge_pattern_spec(80, 20)
    return [
        {
            "name": "bottom",
            "x_mm": 15,
            "y_mm": 15,
            "w_mm": 120,
            "h_mm": 80,
            "outline_mm": finger["outline_mm"],
            "holes": [
                {"cx_mm": 15, "cy_mm": 15, "d_mm": 3.2},
                {"outline_mm": [[p[0] + 60.0, p[1] + 40.0] for p in tslot["through_outline_mm"]]},
            ],
            "engraving": [{"text": "BOTTOM", "x_mm": 40, "y_mm": 40}],
        },
        {"name": "lid", "x_mm": 150, "y_mm": 10, "w_mm": 120, "h_mm": 80},
        {
            "name": "hinge_strip",
            "x_mm": 10,
            "y_mm": 100,
            "w_mm": 80,
            "h_mm": 20,
            "holes": [{"outline_mm": _slit_rect(slit)} for slit in hinge["slits"]],
        },
    ]


def _slit_rect(slit: dict) -> list[list[float]]:
    """A kerf-wide rectangle standing in for one hinge slit."""
    half = 0.075
    return [[slit["x_mm"] - half, slit["y_start_mm"]], [slit["x_mm"] + half, slit["y_start_mm"]],
            [slit["x_mm"] + half, slit["y_end_mm"]], [slit["x_mm"] - half, slit["y_end_mm"]]]


class LaserSvgAnalysisTests(unittest.TestCase):
    def _write(self, root: Path, body: str) -> Path:
        path = root / "nesting.svg"
        path.write_text(body, encoding="utf-8")
        return path

    def test_19_svg_detects_duplicate_open_and_outer_first(self) -> None:
        with tempfile.TemporaryDirectory(prefix="laser-svg-test-") as temp_dir:
            root = Path(temp_dir)
            clean = self._write(
                root,
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                '<g stroke="#0000FF" data-panel="a"><circle cx="30" cy="30" r="2"/></g>'
                '<g stroke="#FF0000" data-panel="a"><path d="M 20 20 L 50 20 L 50 50 L 20 50 Z"/></g></svg>',
            )
            report = check_laser_spec(pass_fixture(), svg_path=clean)
            self.assertEqual(report["status"], "PASS", report)
            self.assertTrue(report["metrics"]["svg"]["inner_before_outer"])

            duplicate = self._write(
                root,
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                '<path stroke="#0000FF" d="M 5 5 L 15 5 Z"/><path stroke="#0000FF" d="M 5 5 L 15 5 Z"/>'
                '<path stroke="#FF0000" d="M 0 0 L 20 0 L 20 20 L 0 20 Z"/></svg>',
            )
            analysis = analyze_nesting_svg(duplicate)
            self.assertEqual(analysis["duplicate_cut_count"], 1)

            open_path = self._write(root, '<svg xmlns="http://www.w3.org/2000/svg"><path stroke="#FF0000" d="M 0 0 L 10 0 L 10 10"/></svg>')
            self.assertEqual(analyze_nesting_svg(open_path)["open_cut_count"], 1)

            outer_first = self._write(
                root,
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" stroke="#FF0000">'
                '<g data-panel="a"><path d="M 0 0 L 20 0 L 20 20 L 0 20 Z"/></g>'
                '<circle cx="10" cy="10" r="2" stroke="blue"/></svg>',
            )
            analysis = analyze_nesting_svg(outer_first)
            self.assertFalse(analysis["inner_before_outer"])
            self.assertEqual(analysis["counts"]["inner_cut"], 1)

            missing = analyze_nesting_svg(root / "missing.svg")
            self.assertFalse(missing["ok"])
            report = check_laser_spec(pass_fixture(), svg_path=root / "missing.svg")
            self.assertIn("LASER-NEST-01", failure_rule_ids(report))

    def test_20_exported_svg_is_1to1_mm_and_inner_cuts_come_first(self) -> None:
        with tempfile.TemporaryDirectory(prefix="laser-export-test-") as temp_dir:
            path = Path(temp_dir) / "nested" / "nesting.svg"
            result = laser_primitives.export_panels_to_svg(_export_panels(), [600, 400], path)
            text = path.read_text(encoding="utf-8")
            self.assertIn('width="600mm"', text)
            self.assertIn('height="400mm"', text)
            self.assertIn('viewBox="0 0 600 400"', text)
            self.assertIn('stroke="#0000FF"', text)
            self.assertIn('stroke="#FF0000"', text)
            self.assertIn('stroke="#00FF00"', text)
            self.assertLess(text.index('id="layer-inner-cut"'), text.index('id="layer-outer-cut"'))
            self.assertLess(text.index('id="layer-outer-cut"'), text.index('id="layer-engrave"'))
            self.assertEqual(result["layer_counts"]["outer_cut"], 3)
            self.assertEqual(result["layer_counts"]["inner_cut"], 2 + 44)
            self.assertEqual(result["layer_counts"]["engrave"], 1)
            self.assertIn('<circle cx="30" cy="30" r="1.6"/>', text)
            self.assertEqual(result["panel_boxes_mm"]["lid"], [150.0, 10.0, 270.0, 90.0])
            # Tabs and slots alternate on every jointed edge, so the outline grows one thickness outward.
            self.assertEqual(result["panel_boxes_mm"]["bottom"], [12.0, 12.0, 138.0, 98.0])

    def test_21_export_rejects_bad_input(self) -> None:
        with tempfile.TemporaryDirectory(prefix="laser-export-test-") as temp_dir:
            root = Path(temp_dir)
            with self.assertRaises(ValueError):
                laser_primitives.export_panels_to_svg([], [600, 400], root / "a.svg")
            with self.assertRaises(ValueError):
                laser_primitives.export_panels_to_svg([{"name": "a"}], [0, 400], root / "a.svg")
            with self.assertRaises(ValueError):
                laser_primitives.export_panels_to_svg(
                    [{"name": "a", "w_mm": 10, "h_mm": 10, "holes": [{"d_mm": 3, "r_mm": 1.5}]}], [600, 400], root / "a.svg"
                )


class LaserPrimitiveTests(unittest.TestCase):
    def test_22_finger_joint_edges_mate_and_sum_to_panel_size(self) -> None:
        result = laser_primitives.finger_joint_panel_spec(120, 80, 3.0, kerf_mm=0.15, finger_w_mm=8.0, shoulder_w_mm=8.0, fit_clearance_mm=0.1)
        top, bottom, right = result["edges"]["top"], result["edges"]["bottom"], result["edges"]["right"]
        self.assertEqual((top["pattern"], top["tab_count"], top["slot_count"]), ("tab", 7, 6))
        self.assertEqual((bottom["pattern"], bottom["tab_count"], bottom["slot_count"]), ("tab", 7, 6))
        self.assertEqual((result["edges"]["left"]["tab_count"], result["edges"]["left"]["slot_count"]), (3, 4))
        self.assertEqual((right["pattern"], right["finger_count"]), ("slot", 7))
        for edge in ("top", "right", "bottom", "left"):
            self.assertAlmostEqual(result["edges"][edge]["edge_length_residual_mm"], 0.0, places=6)
        self.assertAlmostEqual(top["tab_w_mm"] - top["slot_w_mm"], 0.2)  # 2*kerf - clearance
        self.assertAlmostEqual(top["tab_w_mm"] - 0.2, top["finger_w_mm"])
        self.assertEqual(result["bbox_mm"], [-3.0, -3.0, 123.0, 83.0])
        self.assertTrue(result["topology_contract"]["closed_outline"])
        self.assertGreater(len(result["outline_mm"]), 20)

    def test_23_finger_joint_edges_parameter_forms(self) -> None:
        by_dict = laser_primitives.finger_joint_panel_spec(60, 40, 3.0, edges={"left": "tab", "right": "slot"})
        by_list = laser_primitives.finger_joint_panel_spec(60, 40, 3.0, edges=("flat", "slot", "flat", "tab"))
        self.assertEqual(by_dict["edges"]["left"]["pattern"], "tab")
        self.assertEqual(by_dict["edges"]["top"]["pattern"], "flat")
        self.assertEqual(by_dict["outline_mm"], by_list["outline_mm"])
        all_tab = laser_primitives.finger_joint_panel_spec(60, 40, 3.0, edges="tab")
        self.assertEqual({all_tab["edges"][edge]["pattern"] for edge in ("top", "right", "bottom", "left")}, {"tab"})
        with self.assertRaises(ValueError):
            laser_primitives.finger_joint_panel_spec(60, 40, 3.0, edges={"diagonal": "tab"})
        with self.assertRaises(ValueError):
            laser_primitives.finger_joint_panel_spec(60, 40, 3.0, edges="wobble")

    def test_24_finger_joint_rejects_impossible_geometry(self) -> None:
        with self.assertRaises(ValueError):
            laser_primitives.finger_joint_panel_spec(12, 40, 3.0, finger_w_mm=8.0, shoulder_w_mm=8.0)  # no room for fingers
        with self.assertRaises(ValueError):
            laser_primitives.finger_joint_panel_spec(120, 0, 3.0)
        with self.assertRaises(ValueError):
            laser_primitives.finger_joint_panel_spec(120, 80, 3.0, fit_clearance_mm=5.0)  # wider than a finger

    def test_25_tslot_keeps_nut_captive_and_screw_engaged(self) -> None:
        result = laser_primitives.tslot_cutout_spec()
        self.assertAlmostEqual(result["shaft_slot_w_mm"], 3.4)
        self.assertAlmostEqual(result["nut_slot_w_mm"], 5.9)
        self.assertAlmostEqual(result["nut_slot_depth_mm"], 2.3)
        self.assertAlmostEqual(result["entry_ligament_mm"], 0.7)
        self.assertAlmostEqual(result["screw_engagement_min_mm"], 2.7)
        self.assertEqual(result["cut_layers"], {"through_outline": "inner_cut", "nut_pocket": "inner_cut"})
        for key in ("through_outline_mm", "nut_pocket_outline_mm"):
            outline = result[key]
            self.assertGreaterEqual(len(outline), 4)
            self.assertNotEqual(outline[0], outline[-1])  # closed ring stored without a repeated vertex
            xs = [point[0] for point in outline]
            ys = [point[1] for point in outline]
            self.assertLess(min(xs), 0.0)
            self.assertGreater(max(xs), 0.0)
            self.assertLess(min(ys), 0.0)
            self.assertGreater(max(ys), 0.0)
        ligament, nut_t = result["cross_section_mm"]["through_channel_uv_mm"], result["cross_section_mm"]["nut_pocket_uv_mm"]
        self.assertAlmostEqual(ligament[3] - nut_t[1], result["nut_slot_depth_mm"])

    def test_26_tslot_rejects_short_screw_and_thin_panel(self) -> None:
        with self.assertRaises(ValueError):
            laser_primitives.tslot_cutout_spec(screw_len_mm=2.0)  # cannot reach the nut
        with self.assertRaises(ValueError):
            laser_primitives.tslot_cutout_spec(thickness_mm=2.2)  # pocket would break through the entry face
        with self.assertRaises(ValueError):
            laser_primitives.tslot_cutout_spec(nut_t_mm=-1.0)

    def test_27_living_hinge_alternates_bridges(self) -> None:
        result = laser_primitives.living_hinge_pattern_spec(80, 20)
        self.assertEqual(result["slit_count"], 44)
        self.assertAlmostEqual(result["slit_pitch_actual_mm"], 80 / 44, places=5)
        self.assertAlmostEqual(result["slit_length_mm"], 18.0)
        self.assertEqual({slit["bridge_side"] for slit in result["slits"]}, {"near", "far"})
        self.assertTrue(all(result["slits"][i]["y_start_mm"] == (0.0 if i % 2 == 0 else 2.0) for i in range(44)))
        self.assertAlmostEqual(result["ligament_between_slits_mm"], 80 / 44 - 0.15, places=5)
        self.assertAlmostEqual(result["cut_length_total_mm"], 44 * 18.0)
        self.assertEqual(result["grain_requirement"], "slits_parallel_to_grain_for_solid_wood")

    def test_28_living_hinge_rejects_weak_geometry(self) -> None:
        with self.assertRaises(ValueError):
            laser_primitives.living_hinge_pattern_spec(80, 20, bridge_mm=0.5)  # snaps on the first fold
        with self.assertRaises(ValueError):
            laser_primitives.living_hinge_pattern_spec(80, 20, slit_pitch_mm=0.1, kerf_mm=0.15)  # slits merge
        with self.assertRaises(ValueError):
            laser_primitives.living_hinge_pattern_spec(2.0, 20)  # one slit is not a hinge
        with self.assertRaises(ValueError):
            laser_primitives.living_hinge_pattern_spec(80, 2.0, bridge_mm=2.0)  # nothing left to cut

    def test_29_living_hinge_open_slits_in_hinge_zone_pass_while_unmarked_open_fails(self) -> None:
        with tempfile.TemporaryDirectory(prefix="laser-hinge-zone-test-") as temp_dir:
            root = Path(temp_dir)
            hinge = laser_primitives.living_hinge_pattern_spec(80, 20)
            panels = [
                {"name": "bottom", "x_mm": 15, "y_mm": 15, "w_mm": 120, "h_mm": 80},
                {"name": "lid", "x_mm": 150, "y_mm": 15, "w_mm": 120, "h_mm": 80},
                {
                    "name": "hinge_strip",
                    "x_mm": 15,
                    "y_mm": 110,
                    "w_mm": 80,
                    "h_mm": 20,
                    "hinge_slits": hinge["slits"],
                },
            ]
            svg_path = root / "hinge_open_slits.svg"
            export = laser_primitives.export_panels_to_svg(panels, [600, 400], svg_path)
            self.assertEqual(export["layer_counts"]["hinge_slit"], 44)
            text = svg_path.read_text(encoding="utf-8")
            self.assertIn('data-hinge-zone="true"', text)

            report = check_laser_spec(pass_fixture(), svg_path=svg_path)
            self.assertEqual(report["status"], "PASS", report)
            svg_metrics = report["metrics"]["svg"]
            self.assertEqual(svg_metrics["hinge_open_slit_count"], 44)
            self.assertEqual(svg_metrics["open_cut_count"], 0)
            self.assertEqual(svg_metrics["duplicate_cut_count"], 0)
            self.assertTrue(svg_metrics["inner_before_outer"])

            # Unmarked open line in inner_cut must still FAIL LASER-NEST-01.
            unmarked_svg = root / "unmarked_open.svg"
            unmarked_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                '<g id="layer-inner-cut" stroke="#0000FF"><line x1="25" y1="25" x2="25" y2="45"/></g>'
                '<g id="layer-outer-cut" stroke="#FF0000"><path d="M 20 20 L 50 20 L 50 50 L 20 50 Z"/></g>'
                '</svg>',
                encoding="utf-8",
            )
            bad_report = check_laser_spec(pass_fixture(), svg_path=unmarked_svg)
            self.assertEqual(bad_report["status"], "FAIL", bad_report)
            self.assertIn("LASER-NEST-01", failure_rule_ids(bad_report))
            self.assertEqual(bad_report["metrics"]["svg"]["open_cut_count"], 1)

            # Duplicate open slit even inside hinge_zone must still FAIL LASER-NEST-01.
            dup_hinge_svg = root / "dup_hinge.svg"
            dup_hinge_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                '<g id="layer-inner-cut" stroke="#0000FF">'
                '<g data-hinge-zone="true">'
                '<line x1="25" y1="25" x2="25" y2="45"/>'
                '<line x1="25" y1="25" x2="25" y2="45"/>'
                '</g></g>'
                '<g id="layer-outer-cut" stroke="#FF0000"><path d="M 20 20 L 50 20 L 50 50 L 20 50 Z"/></g>'
                '</svg>',
                encoding="utf-8",
            )
            dup_report = check_laser_spec(pass_fixture(), svg_path=dup_hinge_svg)
            self.assertEqual(dup_report["status"], "FAIL", dup_report)
            self.assertIn("LASER-NEST-01", failure_rule_ids(dup_report))
            self.assertEqual(dup_report["metrics"]["svg"]["duplicate_cut_count"], 1)

    def test_30_svg_contain_01_catches_floating_cutout_and_overhanging_hinge_slit(self) -> None:
        with tempfile.TemporaryDirectory(prefix="laser-svg-contain-") as temp_dir:
            root = Path(temp_dir)
            floating_svg = root / "floating.svg"
            floating_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">'
                '<g id="layer-inner-cut" stroke="#0000FF">'
                '<g data-panel="rib"><path d="M 120 20 L 140 20 L 140 24 L 120 24 Z"/></g>'
                '<g data-panel="rib" data-hinge-zone="true"><line x1="75" y1="25" x2="95" y2="25"/></g>'
                '</g>'
                '<g id="layer-outer-cut" stroke="#FF0000">'
                '<g data-panel="rib"><path d="M 20 10 L 80 10 L 80 60 L 20 60 Z"/></g>'
                '</g></svg>',
                encoding="utf-8",
            )
            report = check_svg_only(floating_svg)
            self.assertEqual(report["status"], "FAIL", report)
            self.assertIn("SVG-CONTAIN-01", failure_rule_ids(report))
            self.assertEqual(report["metrics"]["svg"]["geometry_audit"]["contain_violation_count"], 2)

    def test_31_svg_open_slot_01_catches_closed_slot_piercing_outer_border(self) -> None:
        with tempfile.TemporaryDirectory(prefix="laser-svg-openslot-") as temp_dir:
            root = Path(temp_dir)
            pierce_svg = root / "pierce.svg"
            pierce_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">'
                '<g id="layer-inner-cut" stroke="#0000FF">'
                '<g data-panel="rib"><path d="M 15 30 L 45 30 L 45 33 L 15 33 Z"/></g>'
                '</g>'
                '<g id="layer-outer-cut" stroke="#FF0000">'
                '<g data-panel="rib"><path d="M 20 10 L 90 10 L 90 60 L 20 60 Z"/></g>'
                '</g></svg>',
                encoding="utf-8",
            )
            report = check_svg_only(pierce_svg)
            self.assertEqual(report["status"], "FAIL", report)
            self.assertIn("SVG-OPEN-SLOT-01", failure_rule_ids(report))
            self.assertEqual(report["metrics"]["svg"]["geometry_audit"]["open_slot_violation_count"], 1)

    def test_32_svg_overlap_01_catches_collisions_and_allows_concentric_ring(self) -> None:
        with tempfile.TemporaryDirectory(prefix="laser-svg-overlap-") as temp_dir:
            root = Path(temp_dir)
            collide_svg = root / "collide.svg"
            collide_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">'
                '<g id="layer-inner-cut" stroke="#0000FF">'
                '<g data-panel="base">'
                '<circle cx="30" cy="30" r="4"/>'
                '<path d="M 28 20 L 32 20 L 32 50 L 28 50 Z"/>'
                '</g>'
                '<g data-panel="base" data-hinge-zone="true"><line x1="25" y1="40" x2="40" y2="40"/></g>'
                '</g>'
                '<g id="layer-outer-cut" stroke="#FF0000">'
                '<g data-panel="base"><path d="M 10 10 L 100 10 L 100 80 L 10 80 Z"/></g>'
                '</g></svg>',
                encoding="utf-8",
            )
            report = check_svg_only(collide_svg)
            self.assertEqual(report["status"], "FAIL", report)
            self.assertIn("SVG-OVERLAP-01", failure_rule_ids(report))
            self.assertGreaterEqual(report["metrics"]["svg"]["geometry_audit"]["overlap_violation_count"], 2)

            # Concentric nested inner cuts (washer / sub-coupon) must PASS
            ring_svg = root / "ring.svg"
            ring_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">'
                '<g id="layer-inner-cut" stroke="#0000FF">'
                '<g data-panel="card">'
                '<circle cx="50" cy="50" r="12"/>'
                '<circle cx="50" cy="50" r="4"/>'
                '</g></g>'
                '<g id="layer-outer-cut" stroke="#FF0000">'
                '<g data-panel="card"><path d="M 10 10 L 100 10 L 100 90 L 10 90 Z"/></g>'
                '</g></svg>',
                encoding="utf-8",
            )
            ring_report = check_svg_only(ring_svg)
            self.assertEqual(ring_report["status"], "PASS", ring_report)
            self.assertEqual(set(ring_report["metrics"]["svg_geometry_rule_coverage"]), set(SVG_GEOMETRY_RULE_IDS))

    def test_33_cli_auto_resolves_sibling_svg_and_accepts_direct_svg(self) -> None:
        with tempfile.TemporaryDirectory(prefix="laser-cli-autosvg-") as temp_dir:
            root = Path(temp_dir)
            spec_path = root / "sheet-1-spec.json"
            svg_path = root / "sheet-1.svg"
            spec_path.write_text(json.dumps(pass_fixture()), encoding="utf-8")
            svg_path.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">'
                '<g id="layer-inner-cut" stroke="#0000FF">'
                '<g data-panel="p1"><path d="M 5 30 L 40 30 L 40 33 L 5 33 Z"/></g>'
                '</g>'
                '<g id="layer-outer-cut" stroke="#FF0000">'
                '<g data-panel="p1"><path d="M 15 15 L 80 15 L 80 70 L 15 70 Z"/></g>'
                '</g></svg>',
                encoding="utf-8",
            )
            # Passing only sheet-1-spec.json must auto-discover sheet-1.svg and FAIL SVG-OPEN-SLOT-01
            auto_run = subprocess.run([sys.executable, str(GATE_PATH), str(spec_path)], text=True, capture_output=True, check=False)
            self.assertEqual(auto_run.returncode, 1, auto_run.stdout + auto_run.stderr)
            auto_rep = json.loads(auto_run.stdout)
            self.assertIn("SVG-OPEN-SLOT-01", failure_rule_ids(auto_rep))

            # Passing sheet-1.svg directly must also work
            direct_run = subprocess.run([sys.executable, str(GATE_PATH), str(svg_path)], text=True, capture_output=True, check=False)
            self.assertEqual(direct_run.returncode, 1, direct_run.stdout + direct_run.stderr)
            direct_rep = json.loads(direct_run.stdout)
            self.assertIn("SVG-OPEN-SLOT-01", failure_rule_ids(direct_rep))

    def test_34_waffle_rib_panel_spec_open_notches_and_ligament_guard(self) -> None:
        rib = laser_primitives.waffle_rib_panel_spec(
            120.0,
            80.0,
            3.0,
            slots=[
                {"edge": "top", "pos_mm": 30.0, "depth_mm": 35.0},
                {"edge": "top", "pos_mm": 90.0, "depth_mm": 35.0, "angle_deg": 60.0},
            ],
            kerf_mm=0.15,
            wavy_edge={"edge": "bottom", "amplitude_mm": 8.0, "cycles": 1.5},
        )
        self.assertTrue(rib["topology_contract"]["closed_outline"])
        self.assertTrue(rib["topology_contract"]["open_notches_merged"])
        self.assertEqual(rib["holes"], [])
        # 60 deg slot must be wider than 90 deg slot (t / sin(60) > t)
        self.assertGreater(rib["slots"][1]["drawn_slot_w_mm"], rib["slots"][0]["drawn_slot_w_mm"])
        self.assertAlmostEqual(rib["slots"][0]["drawn_slot_w_mm"], 3.0 - 0.15, places=5)
        # Reject too-deep slot leaving < 5 mm ligament
        with self.assertRaises(ValueError):
            laser_primitives.waffle_rib_panel_spec(120.0, 80.0, 3.0, slots=[{"edge": "top", "pos_mm": 60.0, "depth_mm": 78.0}])
        # Reject colliding opposing slots
        with self.assertRaises(ValueError):
            laser_primitives.waffle_rib_panel_spec(
                120.0, 80.0, 3.0,
                slots=[{"edge": "top", "pos_mm": 60.0, "depth_mm": 40.0}, {"edge": "bottom", "pos_mm": 60.0, "depth_mm": 38.0}],
            )

    def test_35_laminated_layer_panel_spec_poka_yoke_and_clearance_guard(self) -> None:
        layer = laser_primitives.laminated_layer_panel_spec(
            120.0,
            80.0,
            3.0,
            corner_r_mm=4.0,
            dowel_d_mm=3.0,
            bolt_holes=[{"cx_mm": 12.0, "cy_mm": 68.0, "d_mm": 3.2}, {"cx_mm": 108.0, "cy_mm": 12.0, "d_mm": 3.2}],
            cavity_mm={"x_mm": 35.0, "y_mm": 22.0, "w_mm": 50.0, "h_mm": 36.0},
        )
        self.assertTrue(layer["poka_yoke_asymmetric"])
        self.assertEqual(layer["dowel_count"], 2)
        self.assertEqual(layer["bolt_count"], 2)
        self.assertEqual(len(layer["holes"]), 5)  # 2 dowels + 2 bolts + 1 cavity
        # Reject colliding bolt hole inside cavity
        with self.assertRaises(ValueError):
            laser_primitives.laminated_layer_panel_spec(
                120.0, 80.0, 3.0,
                bolt_holes=[{"cx_mm": 50.0, "cy_mm": 40.0, "d_mm": 3.2}],
                cavity_mm={"x_mm": 35.0, "y_mm": 22.0, "w_mm": 50.0, "h_mm": 36.0},
            )

    def test_36_cantilever_snap_and_beyond_box_primitives_pass_svg_gate(self) -> None:
        snap = laser_primitives.cantilever_snap_panel_spec(
            90.0, 60.0, 3.0, edge="top", arm_len_mm=24.0, root_w_mm=4.5, tip_w_mm=3.0, hook_overhang_mm=1.6, root_radius_mm=1.2
        )
        self.assertTrue(snap["topology_contract"]["closed_outline"])
        self.assertLessEqual(snap["snap_metrics"]["estimated_root_strain"], 0.025)
        # Reject sharp root radius < 1.0 mm and over-strained stiff cantilever
        with self.assertRaises(ValueError):
            laser_primitives.cantilever_snap_panel_spec(90.0, 60.0, 3.0, root_radius_mm=0.4)
        with self.assertRaises(ValueError):
            laser_primitives.cantilever_snap_panel_spec(90.0, 60.0, 3.0, arm_len_mm=12.0, root_w_mm=4.5)

        rib = laser_primitives.waffle_rib_panel_spec(
            100.0, 70.0, 3.0,
            slots=[{"edge": "top", "pos_mm": 30.0, "depth_mm": 30.0}, {"edge": "top", "pos_mm": 70.0, "depth_mm": 30.0}],
            wavy_edge={"edge": "bottom", "amplitude_mm": 6.0, "cycles": 1.5},
        )
        layer = laser_primitives.laminated_layer_panel_spec(
            100.0, 70.0, 3.0, corner_r_mm=3.0, cavity_mm={"x_mm": 30.0, "y_mm": 20.0, "w_mm": 40.0, "h_mm": 30.0}
        )
        with tempfile.TemporaryDirectory(prefix="laser-beyond-box-") as temp_dir:
            svg_path = Path(temp_dir) / "beyond-box.svg"
            laser_primitives.export_panels_to_svg(
                [
                    {"name": "waffle_rib", "x_mm": 15, "y_mm": 20, "w_mm": 100, "h_mm": 70, "outline_mm": rib["outline_mm"]},
                    {"name": "lam_base", "x_mm": 130, "y_mm": 15, "w_mm": 100, "h_mm": 70, "outline_mm": layer["outline_mm"], "holes": layer["holes"]},
                    {"name": "snap_lid", "x_mm": 245, "y_mm": 15, "w_mm": 90, "h_mm": 60, "outline_mm": snap["outline_mm"]},
                ],
                [400, 200],
                svg_path,
            )
            report = check_svg_only(svg_path, bed_mm=(400.0, 200.0), margin_mm=10.0)
            self.assertEqual(report["status"], "PASS", report)
            self.assertEqual(report["failure_count"], 0)
            self.assertEqual(report["metrics"]["svg"]["geometry_audit"]["contain_violation_count"], 0)
            self.assertEqual(report["metrics"]["svg"]["geometry_audit"]["open_slot_violation_count"], 0)
            self.assertEqual(report["metrics"]["svg"]["geometry_audit"]["overlap_violation_count"], 0)

    def test_svg_ligament_fail_warn_pass_and_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            # FAIL case: inner cutout leaves 1.5 mm ligament < max(t=3.0, 2.0)
            bad_svg = Path(temp_dir) / "thin-web.svg"
            bad_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="300mm" height="200mm" viewBox="0 0 300 200">'
                '<g id="base-top">'
                '<rect x="10" y="10" width="80" height="50" fill="none" stroke="#0000FF" stroke-width="0.1"/>'
                '<rect x="11.5" y="20" width="10" height="10" fill="none" stroke="#0000FF" stroke-width="0.1"/>'
                '<rect x="10" y="10" width="80" height="50" fill="none" stroke="#FF0000" stroke-width="0.1"/>'
                '</g></svg>',
                encoding="utf-8",
            )
            # Clean SVG with single outer + single thin-web inner cutout
            bad_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="300mm" height="200mm" viewBox="0 0 300 200">'
                '<g id="base-top">'
                '<rect x="11.5" y="25" width="10" height="10" fill="none" stroke="#0000FF" stroke-width="0.1"/>'
                '<rect x="10" y="10" width="80" height="50" fill="none" stroke="#FF0000" stroke-width="0.1"/>'
                '</g></svg>',
                encoding="utf-8",
            )
            rep_fail = check_svg_only(bad_svg, bed_mm=(300.0, 200.0), thickness_mm=3.0)
            self.assertEqual(rep_fail["status"], "FAIL")
            self.assertIn("SVG-LIGAMENT-01", failure_rule_ids(rep_fail), rep_fail["failures"])
            self.assertGreater(rep_fail["metrics"]["svg"]["utilization_pct"], 5.0)
            self.assertGreater(rep_fail["metrics"]["svg"]["cut_length_mm"], 250.0)

            # PASS case: inner cutout leaves 10 mm ligament >= max(1.5*3.0, 3.5)
            ok_svg = Path(temp_dir) / "good-web.svg"
            ok_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="300mm" height="200mm" viewBox="0 0 300 200">'
                '<g id="base-top">'
                '<rect x="20" y="20" width="10" height="10" fill="none" stroke="#0000FF" stroke-width="0.1"/>'
                '<rect x="10" y="10" width="80" height="50" fill="none" stroke="#FF0000" stroke-width="0.1"/>'
                '</g></svg>',
                encoding="utf-8",
            )
            rep_ok = check_svg_only(ok_svg, bed_mm=(300.0, 200.0), margin_mm=10.0, thickness_mm=3.0)
            self.assertEqual(rep_ok["status"], "PASS", rep_ok)

    def test_laser_label_warning_on_six_unlabeled_panels(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            svg_path = Path(temp_dir) / "six-panels.svg"
            panels = [
                {"name": f"rib-{i}", "x_mm": 15 + i * 42, "y_mm": 15, "w_mm": 35, "h_mm": 50}
                for i in range(6)
            ]
            laser_primitives.export_panels_to_svg(panels, [300, 200], svg_path)
            rep = check_svg_only(svg_path, bed_mm=(300.0, 200.0), thickness_mm=3.0)
            self.assertTrue(any("LASER-LABEL-01" in w for w in rep["warnings"]), rep["warnings"])

    def test_2d_to_3d_ssot_extrusion_and_watertight_stl(self) -> None:
        from tools.fab_gates.stl_gate import check_stl_watertight
        with tempfile.TemporaryDirectory() as temp_dir:
            layer = laser_primitives.laminated_layer_panel_spec(
                w_mm=80.0,
                h_mm=60.0,
                thickness_mm=3.0,
            )
            stl_one = Path(temp_dir) / "layer.stl"
            meta = laser_primitives.extrude_panel_to_stl(
                {"name": "layer", "outline_mm": layer["outline_mm"], "holes": layer["holes"]},
                thickness_mm=3.0,
                out_stl_path=stl_one,
            )
            self.assertTrue(stl_one.exists())
            self.assertGreater(meta["triangle_count"], 20)
            # Verify binary STL header & triangle byte size
            raw = stl_one.read_bytes()
            import struct as _st
            n_tris = _st.unpack("<I", raw[80:84])[0]
            self.assertEqual(len(raw), 84 + n_tris * 50)
            # Verify watertightness via stl_gate
            stl_rep = check_stl_watertight([stl_one])
            self.assertEqual(stl_rep["status"], "PASS", stl_rep)
            self.assertEqual(stl_rep["open_edges"], 0, stl_rep)

            # Multi-panel assembled SSOT export with 3D transform
            stl_asm = Path(temp_dir) / "asm.stl"
            asm_meta = laser_primitives.export_panels_to_stl_ssot(
                [
                    {"name": "base", "w_mm": 80.0, "h_mm": 60.0, "pos_mm": (0, 0, 0), "rot_deg": (0, 0, 0)},
                    {"name": "rib", "w_mm": 60.0, "h_mm": 40.0, "pos_mm": (10, 30, 3), "rot_deg": (90, 0, 0)},
                ],
                thickness_mm=3.0,
                out_stl_path=stl_asm,
            )
            self.assertEqual(asm_meta["panel_count"], 2)
            asm_rep = check_stl_watertight([stl_asm])
            self.assertEqual(asm_rep["status"], "PASS", asm_rep)
            self.assertEqual(asm_rep["open_edges"], 0, asm_rep)

    def test_multi_bed_nesting_plan_300x200_vs_600x400(self) -> None:
        panels = [{"name": f"rib-{i}", "width_mm": 90.0, "height_mm": 75.0} for i in range(10)]
        plans = laser_primitives.compute_sheet_nesting_plan(
            panels,
            beds=((300.0, 200.0), (600.0, 400.0)),
            margin_mm=10.0,
            spacing_mm=2.5,
        )
        self.assertEqual(len(plans), 2)
        desktop, makerspace = plans[0], plans[1]
        self.assertTrue(desktop["fits_all"])
        self.assertTrue(makerspace["fits_all"])
        self.assertGreater(desktop["sheet_count"], makerspace["sheet_count"])
        self.assertEqual(makerspace["sheet_count"], 1)

    def test_cockpit_laser_cut_process_detection_and_rendering(self) -> None:
        from tools.fab_cockpit.build_cockpit import compile_cockpit
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            design_dir = root / "design"
            guide_dir = root / "guide"
            design_dir.mkdir()
            guide_dir.mkdir()

            svg_path = design_dir / "sheet-1.svg"
            laser_primitives.export_panels_to_svg(
                [
                    {"name": "base", "x_mm": 12, "y_mm": 12, "w_mm": 90, "h_mm": 60},
                    {"name": "rib-1", "x_mm": 110, "y_mm": 12, "w_mm": 70, "h_mm": 50},
                ],
                [300, 200],
                svg_path,
            )
            stl_path = design_dir / "base.stl"
            laser_primitives.extrude_panel_to_stl({"name": "base", "w_mm": 90, "h_mm": 60}, 3.0, stl_path)

            manifest_path = guide_dir / "cockpit-manifest.json"
            manifest_path.write_text(
                json.dumps({
                    "title": "激光测试灯",
                    "version": "v1.0",
                    "stage": 5,
                    "parts": [{"id": "base", "name": "底板", "stl": "../design/base.stl", "category": "laser", "process": "3mm 椴木激光切割"}],
                    "pcb": {"mode": "cots_reference", "title": "无自制 PCB"},
                    "downloads": [{"label": "切割图 Sheet-1（1:1 分色）", "href": "../design/sheet-1.svg", "kind": "img"}],
                }, ensure_ascii=False),
                encoding="utf-8",
            )
            out_html = compile_cockpit(manifest_path)
            idx_txt = out_html.read_text(encoding="utf-8")
            mfg_txt = (guide_dir / "manufacturing.html").read_text(encoding="utf-8")
            mfg_body = mfg_txt.split("<script>", 1)[0]
            self.assertIn("激光切割图与拼板方案", idx_txt)
            self.assertIn("01 · 激光切割矢量图（1:1 分色 SVG）", idx_txt)
            self.assertIn("勿 3D 打印", idx_txt)
            self.assertIn("300×200 mm", mfg_body)
            self.assertIn("600×400 mm", mfg_body)
            self.assertNotIn("3D 打印工艺卡（仅含可打印件", mfg_body)

    def test_springfit_slot_panel_spec_geometry_svg_and_watertight_stl(self) -> None:
        from tools.fab_gates.stl_gate import check_stl_watertight
        panel = laser_primitives.springfit_slot_panel_spec(
            100.0, 60.0, 3.0, edge="top", slot_depth_mm=18.0, beam_w_mm=2.5, bump_mm=0.45, root_radius_mm=1.1
        )
        self.assertEqual(panel["primitive"], "springfit_slot")
        self.assertTrue(panel["topology_contract"]["closed_outline"])
        self.assertTrue(panel["topology_contract"]["springfit_compliant"])
        m = panel["springfit_metrics"]
        self.assertLessEqual(m["estimated_root_strain"], m["max_allowable_strain"])
        self.assertAlmostEqual(m["stiffness_index_t_over_L_cubed"], (2.5 / 18.0) ** 3, places=6)
        self.assertGreaterEqual(m["remaining_ligament_mm"], 40.0)

        # Reject sharp root < 1.0 mm, stiff beam (< 4x beam_w), and over-strain
        with self.assertRaises(ValueError):
            laser_primitives.springfit_slot_panel_spec(100.0, 60.0, 3.0, root_radius_mm=0.5)
        with self.assertRaises(ValueError):
            laser_primitives.springfit_slot_panel_spec(100.0, 60.0, 3.0, slot_depth_mm=8.0, beam_w_mm=2.5)
        with self.assertRaises(ValueError):
            laser_primitives.springfit_slot_panel_spec(
                100.0, 60.0, 3.0, slot_depth_mm=10.5, beam_w_mm=2.5, max_deflection_mm=1.4, max_allowable_strain=0.02
            )

        with tempfile.TemporaryDirectory(prefix="laser-springfit-") as temp_dir:
            root = Path(temp_dir)
            svg_path = root / "springfit.svg"
            laser_primitives.export_panels_to_svg(
                [{"name": "spring_rib", "x_mm": 15, "y_mm": 15, "w_mm": 100, "h_mm": 60, "outline_mm": panel["outline_mm"]}],
                [300, 200],
                svg_path,
            )
            svg_rep = check_svg_only(svg_path, bed_mm=(300.0, 200.0), margin_mm=10.0, thickness_mm=3.0)
            self.assertEqual(svg_rep["failure_count"], 0, svg_rep)

            stl_path = root / "springfit.stl"
            laser_primitives.extrude_panel_to_stl(
                {"name": "spring_rib", "w_mm": 100, "h_mm": 60, "outline_mm": panel["outline_mm"]},
                thickness_mm=3.0,
                out_stl_path=stl_path,
            )
            stl_rep = check_stl_watertight([stl_path])
            self.assertEqual(stl_rep["status"], "PASS", stl_rep)
            self.assertEqual(stl_rep["open_edges"], 0, stl_rep)

    def test_foolproof_asymmetric_finger_joint_poka_yoke(self) -> None:
        panel_a = laser_primitives.finger_joint_panel_spec(
            120.0, 80.0, 3.0, edges={"top": "tab", "bottom": "flat", "left": "flat", "right": "flat"},
            shoulder_w_mm=8.0, foolproof=True,
        )
        panel_b = laser_primitives.finger_joint_panel_spec(
            120.0, 80.0, 3.0, edges={"bottom": "slot", "top": "flat", "left": "flat", "right": "flat"},
            shoulder_w_mm=8.0, foolproof=True,
        )
        self.assertTrue(panel_a["foolproof_asymmetric"])
        self.assertTrue(panel_b["topology_contract"]["foolproof_asymmetric"])
        ea, eb = panel_a["edges"]["top"], panel_b["edges"]["bottom"]
        self.assertEqual(ea["asymmetric_shift_mm"], 2.0)
        self.assertEqual(eb["asymmetric_shift_mm"], -2.0)
        self.assertEqual(ea["start_shoulder_w_mm"], 10.0)
        self.assertEqual(ea["end_shoulder_w_mm"], 8.0)
        self.assertEqual(eb["start_shoulder_w_mm"], 8.0)
        self.assertEqual(eb["end_shoulder_w_mm"], 10.0)
        # Opposite-traversal mating edges share identical finger count & zero length residual
        self.assertEqual(ea["finger_count"], eb["finger_count"])
        self.assertAlmostEqual(ea["edge_length_residual_mm"], 0.0, places=6)
        self.assertAlmostEqual(eb["edge_length_residual_mm"], 0.0, places=6)
        # Flipping 180 deg mismatches shoulders (10.0 vs 8.0)
        self.assertNotEqual(ea["start_shoulder_w_mm"], ea["end_shoulder_w_mm"])

    def test_living_hinge_zero_kerf_svg_attr_and_ligament_gate(self) -> None:
        with tempfile.TemporaryDirectory(prefix="laser-hinge-kerf0-") as temp_dir:
            hinge = laser_primitives.living_hinge_pattern_spec(60.0, 20.0)
            svg_path = Path(temp_dir) / "hinge.svg"
            laser_primitives.export_panels_to_svg(
                [{"name": "bend_wall", "x_mm": 15, "y_mm": 15, "w_mm": 60, "h_mm": 20, "hinge_slits": hinge["slits"]}],
                [300, 200],
                svg_path,
            )
            text = svg_path.read_text(encoding="utf-8")
            self.assertIn('data-hinge-zone="true" data-kerf-offset="0"', text)

        # Ligament < 0.5 mm -> FAIL LASER-JOINT-04
        spec_fail = pass_fixture()
        spec_fail["joints"]["living_hinge"][0]["slit_pitch_mm"] = 0.55  # 0.55 - 0.15 = 0.40 mm < 0.5 mm
        rep_fail = check_laser_spec(spec_fail)
        self.assertEqual(rep_fail["status"], "FAIL", rep_fail)
        self.assertIn("LASER-JOINT-04", failure_rule_ids(rep_fail))

        # 0.5 <= ligament < 1.2 mm -> WARN LASER-JOINT-04
        spec_warn = pass_fixture()
        spec_warn["joints"]["living_hinge"][0]["slit_pitch_mm"] = 1.0  # 1.0 - 0.15 = 0.85 mm
        rep_warn = check_laser_spec(spec_warn)
        self.assertEqual(rep_warn["status"], "WARN", rep_warn)
        self.assertEqual(rep_warn["failure_count"], 0)
        self.assertTrue(any("LASER-JOINT-04" in w for w in rep_warn["warnings"]), rep_warn["warnings"])

    def test_double_kerf_guard_fails_kerf_01(self) -> None:
        spec = pass_fixture()
        spec["machine"]["cam_kerf_offset_mm"] = 0.08
        rep = check_laser_spec(spec)
        self.assertEqual(rep["status"], "FAIL", rep)
        self.assertIn("LASER-KERF-01", failure_rule_ids(rep))
        self.assertTrue(rep["metrics"]["extended_process"].get("double_kerf_detected"))

    def test_extended_rule_mat_04_diode_and_thick_plywood(self) -> None:
        self.assertEqual(EXTENDED_RULE_IDS, ("LASER-MAT-04", "LASER-POST-01", "LASER-OPT-01", "LASER-THERM-01"))

        # Blue diode + clear acrylic -> FAIL LASER-MAT-04 + WARN missing kerf_x/kerf_y
        spec = acrylic_fixture()
        spec["machine"]["laser_source"] = "blue_diode"
        spec["material"]["color_opacity"] = "clear"
        rep = check_laser_spec(spec)
        self.assertEqual(rep["status"], "FAIL", rep)
        self.assertIn("LASER-MAT-04", failure_rule_ids(rep))
        self.assertTrue(any("kerf_x_mm" in w for w in rep["warnings"]), rep["warnings"])
        self.assertEqual(rep["metrics"]["extended_rule_coverage"]["LASER-MAT-04"], "FAIL")

        # CO2 + 15 mm plywood -> WARN LASER-MAT-04
        spec_ply = pass_fixture()
        spec_ply["machine"]["laser_source"] = "CO2"
        spec_ply["material"]["thickness_nominal_mm"] = 15.0
        spec_ply["material"]["thickness_measured_mm"] = 15.0
        spec_ply["joints"]["finger"][0].update({"thickness_mm": 15.0, "finger_w_mm": 24.0})
        spec_ply["joints"]["tslot"][0].update({"thickness_mm": 15.0, "screw_len_mm": 22.0})
        del spec_ply["joints"]["living_hinge"]
        rep_ply = check_laser_spec(spec_ply)
        self.assertEqual(rep_ply["status"], "WARN", rep_ply)
        self.assertTrue(any("LASER-MAT-04" in w for w in rep_ply["warnings"]), rep_ply["warnings"])

    def test_extended_rule_post_01_acrylic_bonding_and_cleaning(self) -> None:
        spec_ca = acrylic_fixture()
        spec_ca["process"] = {"adhesive": "502"}
        rep_ca = check_laser_spec(spec_ca)
        self.assertIn("LASER-POST-01", failure_rule_ids(rep_ca))

        spec_ipa = acrylic_fixture()
        spec_ipa["process"] = {"cleaner": "ipa"}
        rep_ipa = check_laser_spec(spec_ipa)
        self.assertIn("LASER-POST-01", failure_rule_ids(rep_ipa))

        spec_solv = acrylic_fixture()
        spec_solv["process"] = {"adhesive": "weld_on_4"}
        rep_solv = check_laser_spec(spec_solv)
        self.assertEqual(rep_solv["status"], "WARN", rep_solv)
        self.assertTrue(any("LASER-POST-01" in w for w in rep_solv["warnings"]), rep_solv["warnings"])

        spec_solv["process"]["annealed_80c"] = True
        rep_ok = check_laser_spec(spec_solv)
        self.assertEqual(rep_ok["status"], "PASS", rep_ok)
        self.assertEqual(rep_ok["metrics"]["extended_rule_coverage"]["LASER-POST-01"], "PASS")

    def test_extended_rule_opt_01_edge_lit_and_diffuser(self) -> None:
        # Edge-lit with extruded acrylic -> FAIL
        spec_bad = acrylic_fixture()
        spec_bad["material"]["name"] = "extruded_acrylic"
        spec_bad["material"]["color_opacity"] = "clear"
        spec_bad["optics"] = {"has_edge_lit_panel": True}
        rep_bad = check_laser_spec(spec_bad)
        self.assertIn("LASER-OPT-01", failure_rule_ids(rep_bad))

        # Edge-lit with 4 mm clear cast acrylic -> PASS
        spec_ok = acrylic_fixture()
        spec_ok["material"]["color_opacity"] = "clear"
        spec_ok["optics"] = {"has_edge_lit_panel": True}
        rep_ok = check_laser_spec(spec_ok)
        self.assertEqual(rep_ok["status"], "PASS", rep_ok)
        self.assertEqual(rep_ok["metrics"]["extended_rule_coverage"]["LASER-OPT-01"], "PASS")

        # Diffuser < 15 mm with SMD LED -> WARN; with high_density_cob_led=True -> PASS
        spec_diff = pass_fixture()
        spec_diff["optics"] = {"has_led_diffuser": True, "led_to_diffuser_mm": 10.0}
        rep_diff = check_laser_spec(spec_diff)
        self.assertEqual(rep_diff["status"], "WARN", rep_diff)
        self.assertTrue(any("LASER-OPT-01" in w for w in rep_diff["warnings"]), rep_diff["warnings"])

        spec_diff["optics"]["high_density_cob_led"] = True
        self.assertEqual(check_laser_spec(spec_diff)["status"], "PASS")

    def test_extended_rule_therm_01_thermal_and_lipo_safety(self) -> None:
        spec_a = acrylic_fixture()
        spec_a["thermal"] = {"max_contact_temp_c": 90.0, "has_high_power_led_strip": True, "aluminum_heatsink_channel": False}
        rep_a = check_laser_spec(spec_a)
        self.assertIn("LASER-THERM-01", failure_rule_ids(rep_a))
        self.assertEqual(rep_a["failure_count"], 2)

        spec_w = pass_fixture()
        spec_w["thermal"] = {"max_contact_temp_c": 110.0, "has_lipo_pouch": True, "lipo_foam_padding": False}
        rep_w = check_laser_spec(spec_w)
        self.assertIn("LASER-THERM-01", failure_rule_ids(rep_w))
        self.assertEqual(rep_w["failure_count"], 2)

        spec_ok = acrylic_fixture()
        spec_ok["thermal"] = {
            "max_contact_temp_c": 65.0,
            "has_high_power_led_strip": True,
            "aluminum_heatsink_channel": True,
            "has_lipo_pouch": True,
            "lipo_foam_padding": True,
        }
        rep_ok = check_laser_spec(spec_ok)
        self.assertEqual(rep_ok["status"], "PASS", rep_ok)
        self.assertEqual(rep_ok["metrics"]["extended_rule_coverage"]["LASER-THERM-01"], "PASS")

    def test_roadkill_subassembly_grouped_nesting_and_colocation(self) -> None:
        panels = [
            {"name": "base_bottom", "w_mm": 110.0, "h_mm": 75.0, "subassembly": "base"},
            {"name": "rib_1", "w_mm": 90.0, "h_mm": 75.0, "subassembly": "shade"},
            {"name": "base_top", "w_mm": 110.0, "h_mm": 75.0, "subassembly": "base"},
            {"name": "rib_2", "w_mm": 90.0, "h_mm": 75.0, "subassembly": "shade"},
            {"name": "rib_3", "w_mm": 90.0, "h_mm": 75.0, "subassembly": "shade"},
            {"name": "rib_4", "w_mm": 90.0, "h_mm": 75.0, "subassembly": "shade"},
        ]
        grouped = laser_primitives.compute_sheet_nesting_plan(
            panels,
            beds=((300.0, 200.0), (600.0, 400.0)),
            margin_mm=10.0,
            spacing_mm=2.5,
            group_by_subassembly=True,
        )
        desktop = grouped[0]
        self.assertEqual(desktop["grouping_mode"], "subassembly")
        self.assertIn("base", desktop["subassembly_summary"])
        self.assertIn("shade", desktop["subassembly_summary"])
        self.assertTrue(desktop["subassembly_summary"]["base"]["colocated"])
        self.assertEqual(desktop["subassembly_summary"]["base"]["panel_count"], 2)
        self.assertEqual(desktop["subassembly_summary"]["shade"]["panel_count"], 4)
        # On 300x200 sheet 1, both base panels stay on the same shelf (same y_mm)
        base_pls = [
            pl for sh in desktop["sheets"] for pl in sh["placements"] if pl.get("subassembly") == "base"
        ]
        self.assertEqual(len(base_pls), 2)
        self.assertEqual(base_pls[0]["y_mm"], base_pls[1]["y_mm"])
        self.assertIn("base", desktop["sheets"][0]["subassemblies"])

        # Opting out falls back to standard area_height FFDH
        flat = laser_primitives.compute_sheet_nesting_plan(
            panels,
            beds=((300.0, 200.0),),
            group_by_subassembly=False,
        )
        self.assertEqual(flat[0]["grouping_mode"], "area_height")
        self.assertEqual(flat[0]["subassembly_summary"], {})

    def test_export_svg_metadata_part_id_subassembly_and_auto_label(self) -> None:
        with tempfile.TemporaryDirectory(prefix="laser-svg-meta-") as temp_dir:
            root = Path(temp_dir)
            panels = [
                {"name": "base_plate", "part_id": "base", "subassembly": "chassis", "x_mm": 12, "y_mm": 12, "w_mm": 80, "h_mm": 50},
                {
                    "name": "lid_plate",
                    "part_id": "lid",
                    "subassembly": "chassis",
                    "x_mm": 110,
                    "y_mm": 12,
                    "w_mm": 80,
                    "h_mm": 50,
                    "engraving": [{"text": "CUSTOM", "x_mm": 20, "y_mm": 20}],
                },
            ]
            svg_default = root / "default.svg"
            res_default = laser_primitives.export_panels_to_svg(panels, [300, 200], svg_default)
            txt_default = svg_default.read_text(encoding="utf-8")
            self.assertIn('data-panel="base_plate" data-part-id="base" data-subassembly="chassis"', txt_default)
            self.assertEqual(res_default["layer_counts"]["engrave"], 1)  # only CUSTOM

            svg_labeled = root / "labeled.svg"
            res_labeled = laser_primitives.export_panels_to_svg(panels, [300, 200], svg_labeled, auto_label=True)
            txt_labeled = svg_labeled.read_text(encoding="utf-8")
            self.assertEqual(res_labeled["layer_counts"]["engrave"], 2)  # auto label + CUSTOM
            self.assertIn("chassis:base_plate", txt_labeled)
            self.assertIn("CUSTOM", txt_labeled)

    def test_cockpit_2d_3d_laser_highlight_bridge_and_subassembly_badges(self) -> None:
        from tools.fab_cockpit.build_cockpit import compile_cockpit
        with tempfile.TemporaryDirectory(prefix="laser-cockpit-bridge-") as temp_dir:
            root = Path(temp_dir)
            design_dir = root / "design"
            guide_dir = root / "guide"
            design_dir.mkdir()
            guide_dir.mkdir()

            svg_path = design_dir / "sheet-1.svg"
            laser_primitives.export_panels_to_svg(
                [
                    {"name": "base", "part_id": "base", "subassembly": "chassis", "x_mm": 12, "y_mm": 12, "w_mm": 90, "h_mm": 60},
                    {"name": "rib-1", "part_id": "rib-1", "subassembly": "shade", "x_mm": 110, "y_mm": 12, "w_mm": 70, "h_mm": 50},
                ],
                [300, 200],
                svg_path,
                auto_label=True,
            )
            stl_path = design_dir / "base.stl"
            laser_primitives.extrude_panel_to_stl({"name": "base", "w_mm": 90, "h_mm": 60}, 3.0, stl_path)

            manifest_path = guide_dir / "cockpit-manifest.json"
            manifest_path.write_text(
                json.dumps({
                    "title": "双向高亮测试灯",
                    "version": "v1.0",
                    "stage": 5,
                    "parts": [{"id": "base", "name": "底板", "stl": "../design/base.stl", "category": "laser", "process": "3mm 椴木激光切割"}],
                    "pcb": {"mode": "cots_reference", "title": "无自制 PCB"},
                    "downloads": [{"label": "切割图 Sheet-1（1:1 分色）", "href": "../design/sheet-1.svg", "kind": "img"}],
                }, ensure_ascii=False),
                encoding="utf-8",
            )
            out_html = compile_cockpit(manifest_path)
            idx_txt = out_html.read_text(encoding="utf-8")
            self.assertIn('data-laser-part="base"', idx_txt)
            self.assertIn("laser-subasm-bar", idx_txt)
            self.assertIn("Roadkill 子装配就近排料", idx_txt)
            self.assertIn("syncLaserHighlight", idx_txt)
            self.assertIn("initLaser2D3DBridge", idx_txt)

    def test_calibration_kerf_strip10_and_vernier_de40_with_slot_recommendations(self) -> None:
        from tools.fab_cad.laser_calibration import compute_kerf_from_measurements

        # 10x10 mm strip (X) + 5x6 mm strip (Y) with rectangular blue-diode spot asymmetry
        res_xy = compute_kerf_from_measurements(
            method="strip10",
            measured_x_mm=98.9,   # (100 - 98.9)/10 = 0.11 mm
            measured_y_mm=29.2,   # (30 - 29.2)/5 = 0.16 mm (diff 0.05 >= 0.03 -> warning)
            nominal_x_mm=100.0,
            cuts_x=10,
            nominal_y_mm=30.0,
            cuts_y=5,
            thickness_measured_mm=2.96,
            material_family="plywood",
        )
        self.assertEqual(res_xy["axis_measured"], "xy")
        self.assertAlmostEqual(res_xy["kerf_x_mm"], 0.11, places=4)
        self.assertAlmostEqual(res_xy["kerf_y_mm"], 0.16, places=4)
        self.assertAlmostEqual(res_xy["kerf_asymmetry_mm"], 0.05, places=4)
        self.assertEqual(res_xy["cam_kerf_offset_if_svg_compensated_mm"], 0.0)
        self.assertTrue(any("asymmetry" in w for w in res_xy["warnings"]), res_xy["warnings"])
        self.assertAlmostEqual(res_xy["slot_recommendations"]["press_fit_slot_x_mm"], 2.74, places=3)

        # LightBurn vernier D.E / 40 (full kerf = D.E / 20) on acrylic
        res_v = compute_kerf_from_measurements(
            method="vernier_de40",
            vernier_de_x=2.4,  # kerf_offset=0.06, full kerf=0.12
            thickness_measured_mm=3.02,
            material_family="acrylic",
        )
        self.assertAlmostEqual(res_v["kerf_x_mm"], 0.12, places=4)
        self.assertAlmostEqual(res_v["cam_kerf_offset_if_uncompensated_mm"], 0.06, places=4)
        self.assertTrue(res_v["slot_recommendations"]["acrylic_interference_forbidden"])
        self.assertTrue(any("LASER-JOINT-03" in w for w in res_v["warnings"]), res_v["warnings"])

    def test_make_profile_builder_guards_units_and_e3_gating(self) -> None:
        from tools.fab_cad.laser_calibration import (
            build_make_profile_record,
            format_make_profile_yaml,
            render_cam_process_card_markdown,
        )

        # Unit normalization + E3 gating with 3 caliper samples
        rec = build_make_profile_record(
            profile_id="MP-CHAIHUO-TEST-001",
            machine_model="Chaihuo SMDX 80-100W CO2",
            laser_source="co2_10600nm",
            cam_software="SmartCarve 4.3 / RDWorks",
            material_name="basswood_plywood",
            material_family="plywood",
            thickness_nominal_mm=3.0,
            thickness_measured_mm=2.96,
            kerf_x_mm=0.11,
            kerf_y_mm=0.11,
            power_max_pct=80.0,
            power_min_pct=50.0,
            speed_mm_min=1800.0,       # -> 30.0 mm/s
            line_density_dpi=254.0,    # -> 100.0 LPCM
            caliper_samples_mm=[2.95, 2.97, 2.96],
            physically_measured=True,
        )
        self.assertEqual(rec["evidence_level"], "E3_physical_verified")
        self.assertAlmostEqual(rec["cut_parameters"]["speed_mm_s"], 30.0, places=3)
        self.assertAlmostEqual(rec["cut_parameters"]["engrave_line_density_lpcm"], 100.0, places=2)
        self.assertAlmostEqual(rec["fit_recommendations_mm"]["press_fit_slot_mm"], 2.74, places=3)

        yaml_text = format_make_profile_yaml(rec)
        self.assertIn('id: "MP-CHAIHUO-TEST-001"', yaml_text)
        self.assertIn('evidence_level: "E3_physical_verified"', yaml_text)
        self.assertIn("speed_mm_s: 30.0", yaml_text)

        card_md = render_cam_process_card_markdown(rec)
        self.assertIn("Ruida SmartCarve / RDWorks", card_md)
        self.assertIn("LightBurn", card_md)
        self.assertIn("xTool Studio / XCS", card_md)
        self.assertIn("Kerf = `0.0 mm`", card_md)

        # Fewer than 3 caliper samples stays E2_cad_verified
        rec_e2 = build_make_profile_record(
            profile_id="MP-CHAIHUO-E2",
            machine_model="Chaihuo SMDX",
            laser_source="co2_10600nm",
            cam_software="SmartCarve",
            material_name="basswood_plywood",
            material_family="plywood",
            thickness_nominal_mm=3.0,
            thickness_measured_mm=2.96,
            kerf_x_mm=0.11,
            power_max_pct=80.0,
            power_min_pct=50.0,
            speed_mm_s=30.0,
            caliper_samples_mm=[2.96],
            physically_measured=True,
        )
        self.assertEqual(rec_e2["evidence_level"], "E2_cad_verified")

        # Blue diode rejects clear acrylic & rejects missing kerf_y_mm
        with self.assertRaises(ValueError):
            build_make_profile_record(
                profile_id="MP-BAD-DIODE",
                machine_model="xTool S1 40W",
                laser_source="blue_diode_450nm",
                cam_software="xTool Studio",
                material_name="cast_acrylic",
                material_family="acrylic",
                color_opacity="clear",
                thickness_nominal_mm=3.0,
                thickness_measured_mm=3.0,
                kerf_x_mm=0.12,
                kerf_y_mm=0.15,
                power_max_pct=100.0,
                speed_mm_s=10.0,
            )
        with self.assertRaises(ValueError):
            build_make_profile_record(
                profile_id="MP-MISSING-Y",
                machine_model="xTool S1 40W",
                laser_source="blue_diode_450nm",
                cam_software="xTool Studio",
                material_name="basswood_plywood",
                material_family="plywood",
                thickness_nominal_mm=3.0,
                thickness_measured_mm=3.0,
                kerf_x_mm=0.12,
                power_max_pct=100.0,
                speed_mm_s=10.0,
            )

    def test_exp0106_calibration_card_svg_passes_laser_gate_and_cli_record(self) -> None:
        repo_root = HERE.parent.parent
        card_svg = repo_root / "experiments" / "EXP-0106-chaihuo-laser-calibration-card" / "exports" / "chaihuo-laser-calibration-card-3mm.svg"
        card_script = repo_root / "experiments" / "EXP-0106-chaihuo-laser-calibration-card" / "generate_calibration_card.py"
        self.assertTrue(card_svg.is_file(), f"Missing {card_svg}")

        rep = check_svg_only(card_svg)
        self.assertEqual(rep["status"], "PASS", rep)
        self.assertEqual(rep["failure_count"], 0, rep)
        self.assertEqual(rep["warning_count"], 0, rep)
        self.assertEqual(rep["metrics"]["svg"]["open_cut_count"], 0)
        self.assertGreater(rep["metrics"]["svg"]["hinge_open_slit_count"], 0)

        svg_txt = card_svg.read_text(encoding="utf-8")
        self.assertIn('data-hinge-zone="true" data-kerf-offset="0"', svg_txt)
        self.assertIn("SPRINGFIT", svg_txt)
        self.assertIn("FOOLPROOF", svg_txt)
        self.assertIn("1B. Y-KERF", svg_txt)

        # CLI --record-measurement emits E3 YAML + multi-CAM card cleanly
        proc = subprocess.run(
            [
                sys.executable,
                str(card_script),
                "--record-measurement",
                "--measured-x", "98.9",
                "--measured-y", "29.45",
                "--thickness-samples", "2.95,2.97,2.96",
                "--power-max", "80",
                "--power-min", "50",
                "--speed-mm-s", "30",
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn('evidence_level: "E3_physical_verified"', proc.stdout)
        self.assertIn("xTool Studio / XCS", proc.stdout)

    def test_cofifab_oblique_slot_formula_and_waffle_rib_integration(self) -> None:
        import math as _m

        # At 90 deg, CofiFab exact == projected == t
        ortho = laser_primitives.cofifab_oblique_slot_width_mm(3.0, 90.0, kerf_mm=0.15)
        self.assertAlmostEqual(ortho["effective_slot_w_mm"], 3.0, places=5)
        self.assertAlmostEqual(ortho["drawn_slot_w_mm"], 2.85, places=5)
        self.assertTrue(ortho["angle_within_safe_window"])

        # At 60 deg, exact s = t * (|cos(60)| + 1) / sin(60) = 3 * 1.5 / (sqrt(3)/2) = 5.196152 mm > t/sin(60) = 3.464102 mm
        oblique = laser_primitives.cofifab_oblique_slot_width_mm(3.0, 60.0, kerf_mm=0.15)
        expected_exact = 3.0 * (abs(_m.cos(_m.radians(60.0))) + 1.0) / _m.sin(_m.radians(60.0))
        self.assertAlmostEqual(oblique["cofifab_exact_w_mm"], expected_exact, places=5)
        self.assertGreater(oblique["cofifab_exact_w_mm"], oblique["projected_w_mm"])
        self.assertAlmostEqual(oblique["drawn_slot_w_mm"], expected_exact - 0.15, places=5)
        self.assertTrue(oblique["angle_within_safe_window"])

        # Symmetry at 120 deg and unsafe angle warning at 25 deg
        oblique_120 = laser_primitives.cofifab_oblique_slot_width_mm(3.0, 120.0)
        self.assertAlmostEqual(oblique_120["cofifab_exact_w_mm"], expected_exact, places=5)
        steep = laser_primitives.cofifab_oblique_slot_width_mm(3.0, 25.0)
        self.assertFalse(steep["angle_within_safe_window"])

        # waffle_rib_panel_spec defaults to CofiFab exact and supports projected override
        rib_cf = laser_primitives.waffle_rib_panel_spec(
            120.0, 80.0, 3.0, slots=[{"edge": "top", "pos_mm": 60.0, "depth_mm": 35.0, "angle_deg": 60.0}], kerf_mm=0.15
        )
        rib_pr = laser_primitives.waffle_rib_panel_spec(
            120.0, 80.0, 3.0, slots=[{"edge": "top", "pos_mm": 60.0, "depth_mm": 35.0, "angle_deg": 60.0}], kerf_mm=0.15,
            oblique_slot_model="projected",
        )
        self.assertEqual(rib_cf["slots"][0]["oblique_slot_model"], "cofifab")
        self.assertAlmostEqual(rib_cf["slots"][0]["drawn_slot_w_mm"], expected_exact - 0.15, places=5)
        self.assertGreater(rib_cf["slots"][0]["drawn_slot_w_mm"], rib_pr["slots"][0]["drawn_slot_w_mm"])

    def test_catmull_rom_spline_smooth_closed_and_open_watertight_stl(self) -> None:
        from tools.fab_gates.stl_gate import check_stl_watertight

        # 8-point coarse organic silhouette -> 64 smooth vertices
        coarse = [
            [0.0, 0.0], [30.0, -4.0], [60.0, 0.0], [68.0, 30.0],
            [56.0, 62.0], [30.0, 70.0], [4.0, 62.0], [-8.0, 30.0],
        ]
        smooth = laser_primitives.sample_catmull_rom_spline(coarse, samples_per_segment=8, closed=True)
        self.assertEqual(len(smooth), 64)
        # Every original control point is interpolated
        for pt in coarse:
            self.assertTrue(any(abs(s[0] - pt[0]) < 1e-4 and abs(s[1] - pt[1]) < 1e-4 for s in smooth))

        # Extrude smooth organic silhouette into watertight binary STL
        with tempfile.TemporaryDirectory(prefix="laser-spline-stl-") as temp_dir:
            stl_path = Path(temp_dir) / "organic_rib.stl"
            meta = laser_primitives.extrude_panel_to_stl(
                {"name": "organic_rib", "w_mm": 80.0, "h_mm": 80.0, "outline_mm": smooth},
                thickness_mm=3.0,
                out_stl_path=stl_path,
            )
            self.assertGreater(meta["triangle_count"], 100)
            rep = check_stl_watertight([stl_path])
            self.assertEqual(rep["status"], "PASS", rep)
            self.assertEqual(rep["open_edges"], 0, rep)

        # Open spline preserves exact start and end points
        open_curve = laser_primitives.sample_catmull_rom_spline([[0, 0], [20, 15], [40, 5], [60, 20]], samples_per_segment=5, closed=False)
        self.assertEqual(open_curve[0], [0.0, 0.0])
        self.assertEqual(open_curve[-1], [60.0, 20.0])
        with self.assertRaises(ValueError):
            laser_primitives.sample_catmull_rom_spline([[0, 0], [10, 0]], closed=True)

    def test_audit_waffle_assembly_connectivity_cycles_ligament_and_tipping(self) -> None:
        # 1. Clean 2-axis X/Y waffle grid (forms a 4-cycle across only 2 plane normals -> PASS)
        good_slices = [
            {"id": "x1", "axis": "x", "thickness_mm": 3.0, "slot_positions_mm": [20.0, 60.0], "bbox_3d_mm": [20, 0, 0, 23, 80, 70]},
            {"id": "x2", "axis": "x", "thickness_mm": 3.0, "slot_positions_mm": [20.0, 60.0], "bbox_3d_mm": [60, 0, 0, 63, 80, 70]},
            {"id": "y1", "axis": "y", "thickness_mm": 3.0, "slot_positions_mm": [20.0, 60.0], "bbox_3d_mm": [0, 20, 0, 80, 23, 70]},
            {"id": "y2", "axis": "y", "thickness_mm": 3.0, "slot_positions_mm": [20.0, 60.0], "bbox_3d_mm": [0, 60, 0, 80, 63, 70]},
        ]
        good_joints = [
            {"a": "x1", "b": "y1"}, {"a": "x1", "b": "y2"},
            {"a": "x2", "b": "y1"}, {"a": "x2", "b": "y2"},
        ]
        rep_ok = laser_primitives.audit_waffle_assembly(good_slices, good_joints)
        self.assertEqual(rep_ok["status"], "PASS", rep_ok)
        self.assertEqual(rep_ok["connected_components"], 1)
        self.assertFalse(rep_ok["has_non_parallel_cycle"])
        self.assertTrue(rep_ok["tipping_stable"])
        self.assertGreater(rep_ok["com_margin_mm"], 10.0)

        # 2. Disconnected floating slice -> FAIL WAFFLE-CONN-01
        float_slices = good_slices + [{"id": "ear_float", "axis": "x", "bbox_3d_mm": [40, 40, 65, 43, 55, 85]}]
        rep_disc = laser_primitives.audit_waffle_assembly(float_slices, good_joints)
        self.assertEqual(rep_disc["status"], "FAIL")
        self.assertEqual(rep_disc["connected_components"], 2)
        self.assertEqual(rep_disc["disconnected_slices"], ["ear_float"])

        # 3. 3-plane non-parallel cycle (X, Y, 45 deg diagonal) -> FAIL WAFFLE-CYCLE-01
        tri_slices = [
            {"id": "sx", "normal": [1, 0, 0], "bbox_3d_mm": [0, 0, 0, 3, 60, 60]},
            {"id": "sy", "normal": [0, 1, 0], "bbox_3d_mm": [0, 0, 0, 60, 3, 60]},
            {"id": "sd", "normal": [1, 1, 0], "bbox_3d_mm": [0, 0, 0, 60, 60, 60]},
        ]
        tri_joints = [{"a": "sx", "b": "sy"}, {"a": "sy", "b": "sd"}, {"a": "sd", "b": "sx"}]
        rep_cyc = laser_primitives.audit_waffle_assembly(tri_slices, tri_joints)
        self.assertEqual(rep_cyc["status"], "FAIL")
        self.assertTrue(rep_cyc["has_non_parallel_cycle"])
        self.assertTrue(any("WAFFLE-CYCLE-01" in f for f in rep_cyc["failures"]))

        # 4. Thin inter-slot web (< 1.5t -> FAIL, 1.5t..3t -> WARN)
        thin_slices = [
            {"id": "r1", "axis": "x", "thickness_mm": 3.0, "slot_positions_mm": [20.0, 26.0]},  # web = 3.0 < 4.5 -> FAIL
            {"id": "r2", "axis": "y", "thickness_mm": 3.0, "slot_positions_mm": [20.0, 30.0]},  # web = 7.0 < 9.0 -> WARN
        ]
        rep_lig = laser_primitives.audit_waffle_assembly(thin_slices, [{"a": "r1", "b": "r2"}])
        self.assertEqual(rep_lig["status"], "FAIL")
        self.assertTrue(any("WAFFLE-LIG-01" in f for f in rep_lig["failures"]))
        self.assertTrue(any("WAFFLE-LIG-01" in w for w in rep_lig["warnings"]))

        # 5. Tipping CoM outside base support hull -> FAIL WAFFLE-TIP-01
        tip_slices = [
            {"id": "base", "axis": "z", "mass_g": 10.0, "com_mm": [10.0, 10.0, 1.5], "footprint_xy_mm": [[0, 0], [20, 0], [20, 20], [0, 20]]},
            {"id": "overhang", "axis": "x", "mass_g": 80.0, "com_mm": [60.0, 10.0, 50.0]},
        ]
        rep_tip = laser_primitives.audit_waffle_assembly(tip_slices, [{"a": "base", "b": "overhang"}])
        self.assertEqual(rep_tip["status"], "FAIL")
        self.assertFalse(rep_tip["tipping_stable"])
        self.assertLess(rep_tip["com_margin_mm"], 0.0)
        self.assertTrue(any("WAFFLE-TIP-01" in f for f in rep_tip["failures"]))

    def test_exp0107_track_c_wave_nightlight_svg_and_auto_label_gate(self) -> None:
        repo_root = HERE.parent.parent
        exp_svg = repo_root / "experiments" / "EXP-0107-laser-track-c-wave-nightlight" / "exports" / "exp0107-wave-nightlight-a4.svg"
        self.assertTrue(exp_svg.is_file(), f"Missing {exp_svg}")
        rep = check_svg_only(exp_svg, bed_mm=(300.0, 200.0), margin_mm=10.0, thickness_mm=3.0)
        self.assertEqual(rep["status"], "PASS", rep)
        self.assertEqual(rep["failure_count"], 0, rep)
        self.assertEqual(rep["warning_count"], 0, rep)
        counts = rep["metrics"]["svg"]["counts"]
        self.assertEqual(counts["outer_cut"], 9)
        self.assertEqual(counts["engrave"], 9)
        self.assertEqual(counts["hinge_slit"], 20)

    def test_rotate_panel_deg_preserves_handedness_and_holes(self) -> None:
        panel = {
            "name": "asym_L",
            "w_mm": 60.0,
            "h_mm": 40.0,
            "outline_mm": [[0.0, 0.0], [60.0, 0.0], [60.0, 12.0], [15.0, 12.0], [15.0, 40.0], [0.0, 40.0]],
            "holes": [{"cx_mm": 8.0, "cy_mm": 30.0, "d_mm": 3.0}],
        }
        r0 = laser_primitives.rotate_panel_deg(panel, 0)
        r90 = laser_primitives.rotate_panel_deg(panel, 90)
        r180 = laser_primitives.rotate_panel_deg(panel, 180)
        r270 = laser_primitives.rotate_panel_deg(panel, 270)
        self.assertEqual((r0["w_mm"], r0["h_mm"]), (60.0, 40.0))
        self.assertEqual((r90["w_mm"], r90["h_mm"]), (40.0, 60.0))
        self.assertEqual((r180["w_mm"], r180["h_mm"]), (60.0, 40.0))
        self.assertEqual((r270["w_mm"], r270["h_mm"]), (40.0, 60.0))
        # Signed area stays positive (det = +1 rigid rotation, no mirror flip)
        for rp in (r0, r90, r180, r270):
            area = laser_primitives._signed_area_2d([(p[0], p[1]) for p in rp["outline_mm"]])
            self.assertGreater(area, 1000.0)
            h = rp["holes"][0]
            self.assertGreaterEqual(h["cx_mm"], 0.0)
            self.assertLessEqual(h["cx_mm"], rp["w_mm"])
            self.assertGreaterEqual(h["cy_mm"], 0.0)
            self.assertLessEqual(h["cy_mm"], rp["h_mm"])
        # 4x 90 deg returns to exact starting hole coordinates
        r360 = laser_primitives.rotate_panel_deg(laser_primitives.rotate_panel_deg(r180, 90), 90)
        self.assertAlmostEqual(r360["holes"][0]["cx_mm"], 8.0, places=4)
        self.assertAlmostEqual(r360["holes"][0]["cy_mm"], 30.0, places=4)

    def test_trueshape_interlocking_concave_l_shapes_and_grain_lock(self) -> None:
        # Two concave L-shapes (100x80 bbox, 24mm arms): bboxes cannot share a 150x100 usable bed,
        # but true-shape 0/180 interlocking nests both comfortably on 1 sheet with >= 3 mm clearance.
        l_outline = [
            [0.0, 0.0], [100.0, 0.0], [100.0, 24.0], [24.0, 24.0], [24.0, 80.0], [0.0, 80.0],
        ]
        panels = [
            {"name": "L_a", "w_mm": 100.0, "h_mm": 80.0, "outline_mm": l_outline, "holes": [{"cx_mm": 12.0, "cy_mm": 12.0, "d_mm": 3.2}]},
            {"name": "L_b", "w_mm": 100.0, "h_mm": 80.0, "outline_mm": l_outline, "grain_locked": True},
        ]
        mr_plan = laser_primitives.compute_sheet_nesting_plan(
            panels, beds=((170.0, 120.0),), margin_mm=10.0, spacing_mm=3.0, packer="maxrects"
        )[0]
        ts_plan = laser_primitives.compute_sheet_nesting_plan(
            panels, beds=((170.0, 120.0),), margin_mm=10.0, spacing_mm=3.0, packer="trueshape"
        )[0]
        self.assertEqual(mr_plan["sheet_count"], 2)
        self.assertEqual(ts_plan["sheet_count"], 1)
        self.assertEqual(ts_plan["packer"], "trueshape")
        # Grain-locked part must stay at 0 or 180 deg
        locked_pl = [p for p in ts_plan["sheets"][0]["placements"] if p["name"] == "L_b"][0]
        self.assertIn(locked_pl["rotation_deg"], (0, 180))

        # Full export + laser_gate true-polygon spacing check must PASS with 0 failures
        with tempfile.TemporaryDirectory(prefix="laser-trueshape-") as temp_dir:
            res = laser_primitives.export_nested_sheets_to_svg(
                panels, temp_dir, "l-interlock", bed_mm=(170.0, 120.0), margin_mm=10.0, spacing_mm=3.0,
                optimize_material=True, auto_label=True,
            )
            self.assertEqual(res["sheet_count"], 1)
            self.assertEqual(res["packer_used"], "trueshape")
            rep = check_svg_only(Path(res["svg_paths"][0]), bed_mm=(170.0, 120.0), margin_mm=10.0, thickness_mm=3.0)
            self.assertEqual(rep["status"], "PASS", rep)
            self.assertEqual(rep["failure_count"], 0, rep)
            self.assertGreaterEqual(rep["metrics"]["svg"]["spacing"]["min_panel_gap_mm"], 3.0)

    def test_laser_gate_allows_interlocked_concave_bboxes_but_catches_real_polygon_collision(self) -> None:
        with tempfile.TemporaryDirectory(prefix="laser-poly-spacing-") as temp_dir:
            root = Path(temp_dir)
            # Interlocked L-shapes: bboxes overlap heavily, but true polygon boundary distance >= 6 mm -> PASS
            ok_svg = root / "interlock_ok.svg"
            ok_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="200mm" height="150mm" viewBox="0 0 200 150">'
                '<g id="layer-outer-cut" stroke="#FF0000" fill="none">'
                '<g data-panel="L1"><path d="M 15 15 L 115 15 L 115 35 L 35 35 L 35 115 L 15 115 Z"/></g>'
                '<g data-panel="L2"><path d="M 45 45 L 125 45 L 125 125 L 105 125 L 105 65 L 45 65 Z"/></g>'
                '</g></svg>',
                encoding="utf-8",
            )
            rep_ok = check_svg_only(ok_svg, bed_mm=(200.0, 150.0), margin_mm=10.0, thickness_mm=3.0)
            self.assertEqual(rep_ok["failure_count"], 0, rep_ok)

            # Real polygon collision (L2 shifted into L1 arm) -> FAIL LASER-NEST-03
            bad_svg = root / "interlock_collide.svg"
            bad_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="200mm" height="150mm" viewBox="0 0 200 150">'
                '<g id="layer-outer-cut" stroke="#FF0000" fill="none">'
                '<g data-panel="L1"><path d="M 15 15 L 115 15 L 115 35 L 35 35 L 35 115 L 15 115 Z"/></g>'
                '<g data-panel="L2"><path d="M 25 25 L 125 25 L 125 105 L 105 105 L 105 45 L 25 45 Z"/></g>'
                '</g></svg>',
                encoding="utf-8",
            )
            rep_bad = check_svg_only(bad_svg, bed_mm=(200.0, 150.0), margin_mm=10.0, thickness_mm=3.0)
            self.assertEqual(rep_bad["status"], "FAIL", rep_bad)
            self.assertIn("LASER-NEST-03", failure_rule_ids(rep_bad))

    def test_multihole_panel_extrusion_watertight(self) -> None:
        """Regression test for multi-hole panel bridging & ear-clipping (0 open / 0 non-manifold edges)."""
        from fab_cad import laser_primitives as lp
        from fab_cad.mech_primitives import verify_watertight_edges

        tray = {
            "name": "tray",
            "w_mm": 120.0,
            "h_mm": 90.0,
            "outline_mm": [[0, 0], [120, 0], [120, 90], [0, 90]],
            "holes": [
                {"outline_mm": [[10, 10], [35, 10], [35, 25], [10, 25]]},
                {"outline_mm": [[45, 10], [75, 10], [75, 25], [45, 25]]},
                {"outline_mm": [[85, 10], [110, 10], [110, 25], [85, 25]]},
                {"outline_mm": [[10, 35], [35, 35], [35, 55], [10, 55]]},
                {"outline_mm": [[45, 35], [75, 35], [75, 55], [45, 55]]},
                {"outline_mm": [[85, 35], [110, 35], [110, 55], [85, 55]]},
                {"cx_mm": 20, "cy_mm": 75, "d_mm": 10},
                {"cx_mm": 50, "cy_mm": 75, "d_mm": 10},
                {"cx_mm": 80, "cy_mm": 75, "d_mm": 10},
                {"cx_mm": 105, "cy_mm": 75, "d_mm": 10},
            ],
        }
        tris, vol = lp._panel_extrusion_triangles(tray, 8.0, circle_segments=48)
        chk = verify_watertight_edges(tris)
        self.assertTrue(chk["watertight"], chk)
        self.assertEqual(chk["open_edges"], 0)
        self.assertEqual(chk["non_manifold_edges"], 0)
        self.assertGreater(vol, 60000.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
