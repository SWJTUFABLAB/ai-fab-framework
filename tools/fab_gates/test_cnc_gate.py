#!/usr/bin/env python3
"""Standard-library unit tests and deterministic fixtures for cnc_gate.py / cnc_primitives.py.

Run:  python3 test_cnc_gate.py
Covers: a fully green fixture that evaluates 15/15 rules, one hard-FAIL counter-example per rule
(plus extra boundary cases), WARN-only cases, missing-field anti-silent-pass checks, the CLI exit
codes and report writer, and the parametric primitives (geometry + rule_checks + gate_fields
round-trip through the gate).
"""

from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from cnc_gate import (  # noqa: E402
    INPUT_RULE_ID,
    RULE_IDS,
    check_cnc_spec,
    main as gate_main,
)


def _load_cnc_primitives():
    candidates = [
        HERE / "cnc_primitives.py",                              # staging hand-off directory
        HERE.parent / "fab_cad" / "cnc_primitives.py",           # merged tools/fab_gates layout
        HERE.parent / "fab_gates" / "cnc_primitives.py",         # flat merged layout
    ]
    for candidate in candidates:
        if candidate.is_file():
            spec = importlib.util.spec_from_file_location("cnc_primitives", candidate)
            if spec is None or spec.loader is None:
                break
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise RuntimeError("Cannot locate cnc_primitives.py in staging or merged repository layout")


cnc_primitives = _load_cnc_primitives()
GATE_PATH = HERE / "cnc_gate.py"


def pass_fixture() -> dict:
    """Fresh, fully green 6061 sensor-chassis + birch fixture-plate spec (15/15 rules PASS, no warnings)."""
    return {
        "stock_and_tool": {
            "material": "aluminum_6061",
            "tool_diameter_mm": 3.175,
            "tool_flute_length_mm": 12.0,
            "min_internal_corner_radius_mm": 1.70,
            "min_slot_width_mm": 5.0,
            "max_pocket_depth_mm": 6.5,
            "min_wall_thickness_mm": 3.0,
            "min_floor_thickness_mm": 3.5,
            "stepdown_doc_mm": 0.6,
            "stepover_ratio": 0.35,
            "part_length_mm": 90.0,
        },
        "features": {
            "has_rectangular_mating_pocket": True,
            "corner_relief_type": "dogbone",
            "relief_radius_mm": 1.70,
            "relief_remaining_wall_mm": 3.0,
            "has_undercut": False,
            "undercut_tooling_declared": False,
            "setup_count": 2,
            "flip_datum_pins_count": 3,
            "flip_datum_asymmetric": True,
            "clearance_hole_delta_mm": 0.4,
            "dowel_pin_fit_declared": True,
            "has_tapped_holes": True,
            "blind_tap_relief_mm": 2.5,
            "edge_deburr_declared": True,
            "datum_edge_flatness_declared": True,
        },
        "fixture": {
            "clamp_xy_clearance_mm": 12.0,
            "max_clamp_height_mm": 18.0,
            "safe_z_mm": 26.0,
            "has_through_cuts": True,
            "spoilboard_present": True,
            "through_cut_overtravel_mm": 0.8,
            "workholding_method": "fixture_bolts",
            "tab_count": 4,
            "tab_width_mm": 4.0,
            "tab_thickness_mm": 1.5,
            "stock_margin_xy_mm": 10.0,
            "clamp_points_count": 4,
            "wcs_origin_declared": True,
            "z_probe_or_touch_off_declared": True,
            "uses_fixture_plate": True,
            "fixture_dowel_pins": 3,
        },
    }


def _mutate(section: str, key: str, value) -> callable:
    def apply(spec: dict) -> None:
        spec[section][key] = value
    return apply


def _delete(section: str, key: str) -> callable:
    def apply(spec: dict) -> None:
        del spec[section][key]
    return apply


# (name, expected rule id, mutation)
FAIL_CASES = [
    ("TOOL-01 corner radius below tool radius", "CNC-TOOL-01", _mutate("stock_and_tool", "min_internal_corner_radius_mm", 1.5)),
    ("TOOL-02 slot narrower than tool", "CNC-TOOL-02", _mutate("stock_and_tool", "min_slot_width_mm", 3.0)),
    ("TOOL-03 pocket deeper than flute", "CNC-TOOL-03", _mutate("stock_and_tool", "max_pocket_depth_mm", 13.0)),
    ("TOOL-03 depth/diameter > 5", "CNC-TOOL-03", _mutate("stock_and_tool", "max_pocket_depth_mm", 16.5)),
    ("TOOL-04 aluminium wall < 1.0", "CNC-TOOL-04", _mutate("stock_and_tool", "min_wall_thickness_mm", 0.8)),
    ("TOOL-04 aluminium floor < 1.0", "CNC-TOOL-04", _mutate("stock_and_tool", "min_floor_thickness_mm", 0.9)),
    ("TOOL-04 hardwood wall < 1.5", "CNC-TOOL-04", lambda s: (s["stock_and_tool"].__setitem__("material", "hardwood"), s["stock_and_tool"].__setitem__("min_wall_thickness_mm", 1.2))),
    ("TOOL-04 unsupported material", "CNC-TOOL-04", _mutate("stock_and_tool", "material", "titanium")),
    ("TOOL-05 aluminium DOC > 0.6D", "CNC-TOOL-05", _mutate("stock_and_tool", "stepdown_doc_mm", 2.0)),
    ("TOOL-05 POM DOC > 1.0D", "CNC-TOOL-05", lambda s: (s["stock_and_tool"].__setitem__("material", "pom"), s["stock_and_tool"].__setitem__("stepdown_doc_mm", 3.5))),
    ("TOOL-05 stepover > 0.70", "CNC-TOOL-05", _mutate("stock_and_tool", "stepover_ratio", 0.75)),
    ("DOG-01 relief type none", "CNC-DOG-01", _mutate("features", "corner_relief_type", "none")),
    ("DOG-01 relief radius below tool radius", "CNC-DOG-01", _mutate("features", "relief_radius_mm", 1.5)),
    ("DOG-02 remaining wall < 1.2", "CNC-DOG-02", _mutate("features", "relief_remaining_wall_mm", 1.0)),
    ("DOG-03 undercut without tooling", "CNC-DOG-03", _mutate("features", "has_undercut", True)),
    ("DOG-03 symmetric flip datum", "CNC-DOG-03", _mutate("features", "flip_datum_asymmetric", False)),
    ("DOG-03 single flip datum pin", "CNC-DOG-03", _mutate("features", "flip_datum_pins_count", 1)),
    ("DOG-04 clearance hole interferes", "CNC-DOG-04", _mutate("features", "clearance_hole_delta_mm", 0.05)),
    ("DOG-04 dowel fit not declared", "CNC-DOG-04", _mutate("features", "dowel_pin_fit_declared", False)),
    ("DOG-04 blind tap relief < 1.0", "CNC-DOG-04", _mutate("features", "blind_tap_relief_mm", 0.8)),
    ("DOG-05 no deburr step", "CNC-DOG-05", _mutate("features", "edge_deburr_declared", False)),
    ("DOG-05 datum flatness not declared", "CNC-DOG-05", _mutate("features", "datum_edge_flatness_declared", False)),
    ("FIX-01 clamp XY clearance < 4", "CNC-FIX-01", _mutate("fixture", "clamp_xy_clearance_mm", 3.0)),
    ("FIX-01 safe Z below clamps", "CNC-FIX-01", _mutate("fixture", "safe_z_mm", 18.0)),
    ("FIX-02 through cuts without spoilboard", "CNC-FIX-02", _mutate("fixture", "spoilboard_present", False)),
    ("FIX-02 overtravel > 3.0", "CNC-FIX-02", _mutate("fixture", "through_cut_overtravel_mm", 3.5)),
    ("FIX-03 workholding none", "CNC-FIX-03", _mutate("fixture", "workholding_method", "none")),
    ("FIX-03 single tab", "CNC-FIX-03", lambda s: (s["fixture"].__setitem__("workholding_method", "tabs"), s["fixture"].__setitem__("tab_count", 1))),
    ("FIX-03 tab width < 3.0", "CNC-FIX-03", lambda s: (s["fixture"].__setitem__("workholding_method", "tabs"), s["fixture"].__setitem__("tab_width_mm", 2.0))),
    ("FIX-04 stock margin below fixture_bolts allowance", "CNC-FIX-04", _mutate("fixture", "stock_margin_xy_mm", 1.5)),
    ("FIX-04 long part with 2 clamp points", "CNC-FIX-04", lambda s: (s["stock_and_tool"].__setitem__("part_length_mm", 150.0), s["fixture"].__setitem__("clamp_points_count", 2))),
    ("FIX-04 stock margin < 5 without fixture_bolts", "CNC-FIX-04", lambda s: (s["fixture"].__setitem__("workholding_method", "vise"), s["fixture"].__setitem__("stock_margin_xy_mm", 3.0))),
    ("FIX-05 WCS origin not declared", "CNC-FIX-05", _mutate("fixture", "wcs_origin_declared", False)),
    ("FIX-05 fixture plate with one dowel", "CNC-FIX-05", _mutate("fixture", "fixture_dowel_pins", 1)),
]

# Mutations that must yield WARN (status WARN, zero failures, exit code 0).
WARN_CASES = [
    ("TOOL-01 corner radius 0.5D-0.55D without relief", "CNC-TOOL-01",
     lambda s: (s["features"].__setitem__("has_rectangular_mating_pocket", False), s["features"].__setitem__("corner_relief_type", "none"), s["stock_and_tool"].__setitem__("min_internal_corner_radius_mm", 1.60))),
    ("TOOL-02 slot width close to tool", "CNC-TOOL-02", _mutate("stock_and_tool", "min_slot_width_mm", 3.4)),
    ("TOOL-03 depth/diameter 4-5", "CNC-TOOL-03", lambda s: (s["stock_and_tool"].__setitem__("tool_flute_length_mm", 20.0), s["stock_and_tool"].__setitem__("max_pocket_depth_mm", 14.0))),
    ("TOOL-04 aluminium wall 1.0-1.5", "CNC-TOOL-04", _mutate("stock_and_tool", "min_wall_thickness_mm", 1.2)),
    ("TOOL-05 stepover 0.6", "CNC-TOOL-05", _mutate("stock_and_tool", "stepover_ratio", 0.6)),
    ("DOG-04 clearance delta > 0.6", "CNC-DOG-04", _mutate("features", "clearance_hole_delta_mm", 0.9)),
    ("FIX-01 safe Z margin < 5", "CNC-FIX-01", _mutate("fixture", "safe_z_mm", 21.0)),
    ("FIX-02 overtravel < 0.1", "CNC-FIX-02", _mutate("fixture", "through_cut_overtravel_mm", 0.05)),
]

# Every key of the green fixture is safety-relevant: removing it must never yield PASS.
MISSING_FIELD_CASES = [(section, key) for section in ("stock_and_tool", "features", "fixture") for key in pass_fixture()[section]]


class GateRuleTests(unittest.TestCase):
    def test_pass_fixture_is_green_and_covers_all_rules(self) -> None:
        report = check_cnc_spec(pass_fixture())
        self.assertEqual(report["status"], "PASS", json.dumps(report["failures"] + report["warnings"], ensure_ascii=False))
        self.assertEqual(report["failure_count"], 0)
        self.assertEqual(report["warning_count"], 0)
        self.assertEqual(set(report["rule_checks"]), set(RULE_IDS))
        self.assertEqual({r: c["status"] for r, c in report["rule_checks"].items()}, {r: "PASS" for r in RULE_IDS})
        self.assertEqual(report["metrics"]["rules_passed"], 15)
        self.assertEqual(report["metrics"]["rules_not_applicable"], 0)

    def test_report_shape(self) -> None:
        report = check_cnc_spec(pass_fixture())
        for key in ("status", "failure_count", "warning_count", "failures", "warnings", "metrics"):
            self.assertIn(key, report)
        self.assertEqual(set(report) - {"rule_checks"}, {"status", "failure_count", "warning_count", "failures", "warnings", "metrics"})
        self.assertEqual(report["metrics"]["min_safe_z_mm"], 23.0)
        self.assertEqual(report["metrics"]["recommended_stepdown_doc_mm"], 1.0)
        self.assertAlmostEqual(report["metrics"]["depth_to_diameter_ratio"], 2.047, places=2)

    def test_hard_fail_counter_examples(self) -> None:
        covered = set()
        for name, rule_id, mutate in FAIL_CASES:
            with self.subTest(case=name):
                spec = pass_fixture()
                mutate(spec)
                report = check_cnc_spec(spec)
                self.assertEqual(report["status"], "FAIL", name + " did not FAIL")
                self.assertGreaterEqual(report["failure_count"], 1, name)
                self.assertEqual(report["rule_checks"][rule_id]["status"], "FAIL", name + " -> " + rule_id)
                self.assertTrue(any(f["rule_id"] == rule_id and f["field"] for f in report["failures"]), name)
                covered.add(rule_id)
        self.assertEqual(covered, set(RULE_IDS), "FAIL cases must cover all 15 rules")

    def test_fail_case_isolated_to_its_rule(self) -> None:
        """A single-field mutation must fail exactly its own rule (no collateral FAILs masking the mapping)."""
        for name, rule_id, mutate in FAIL_CASES:
            with self.subTest(case=name):
                spec = pass_fixture()
                mutate(spec)
                report = check_cnc_spec(spec)
                failed = {r for r, c in report["rule_checks"].items() if c["status"] == "FAIL"}
                expected = {"CNC-TOOL-04", "CNC-TOOL-05"} if "unsupported material" in name else {rule_id}
                self.assertEqual(failed, expected, name)

    def test_warn_only_cases_exit_zero(self) -> None:
        for name, rule_id, mutate in WARN_CASES:
            with self.subTest(case=name):
                spec = pass_fixture()
                mutate(spec)
                report = check_cnc_spec(spec)
                self.assertEqual(report["failure_count"], 0, name + ": " + json.dumps(report["failures"], ensure_ascii=False))
                self.assertEqual(report["status"], "WARN", name)
                self.assertEqual(report["rule_checks"][rule_id]["status"], "WARN", name)

    def test_missing_fields_never_silently_pass(self) -> None:
        for section, key in MISSING_FIELD_CASES:
            with self.subTest(field=section + "." + key):
                spec = pass_fixture()
                del spec[section][key]
                report = check_cnc_spec(spec)
                self.assertIn(report["status"], ("FAIL", "WARN"))
                field = section + "." + key
                findings = report["failures"] + report["warnings"]
                self.assertTrue(any(f["field"] == field for f in findings), field + " not reported")
                # Conditional fields (only relevant with undercut / tabs) may WARN; everything else must FAIL.
                conditional = {"undercut_tooling_declared", "tab_count", "tab_width_mm", "tab_thickness_mm"}
                if report["status"] == "WARN":
                    self.assertIn(key, conditional, field + " should be a hard FAIL when absent")

    def test_missing_sections_and_empty_spec(self) -> None:
        for spec in ({}, {"stock_and_tool": {}}, [], "nope", None):
            with self.subTest(spec=spec):
                report = check_cnc_spec(spec)  # type: ignore[arg-type]
                self.assertEqual(report["status"], "FAIL")
                self.assertGreaterEqual(report["failure_count"], 1)
                self.assertTrue(all(f["rule_id"] in RULE_IDS + (INPUT_RULE_ID,) for f in report["failures"]))

    def test_wrong_types_are_reported(self) -> None:
        spec = pass_fixture()
        spec["stock_and_tool"]["tool_diameter_mm"] = "3.175"
        spec["features"]["setup_count"] = "two"
        report = check_cnc_spec(spec)
        self.assertEqual(report["status"], "FAIL")
        fields = {f["field"] for f in report["failures"]}
        self.assertIn("stock_and_tool.tool_diameter_mm", fields)
        self.assertIn("features.setup_count", fields)

    def test_not_applicable_rules_are_explicit(self) -> None:
        spec = pass_fixture()
        spec["features"]["has_rectangular_mating_pocket"] = False
        spec["features"]["corner_relief_type"] = "none"
        spec["stock_and_tool"]["min_internal_corner_radius_mm"] = 1.8   # clear of the [0.5D, 0.55D) no-relief WARN band
        spec["features"]["setup_count"] = 1
        report = check_cnc_spec(spec)
        self.assertEqual(report["status"], "PASS", report["failures"])
        self.assertEqual(report["rule_checks"]["CNC-DOG-01"]["status"], "NOT_APPLICABLE")
        self.assertEqual(report["rule_checks"]["CNC-DOG-02"]["status"], "NOT_APPLICABLE")
        self.assertEqual(report["metrics"]["rules_not_applicable"], 2)

    def test_deterministic_output(self) -> None:
        a = json.dumps(check_cnc_spec(pass_fixture()), sort_keys=True)
        b = json.dumps(check_cnc_spec(pass_fixture()), sort_keys=True)
        self.assertEqual(a, b)


class GateCliTests(unittest.TestCase):
    def _run(self, spec, *extra: str):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cnc-spec.json"
            path.write_text(json.dumps(spec) if not isinstance(spec, str) else spec, encoding="utf-8")
            out = Path(tmp) / "report.json"
            cmd = [sys.executable, str(GATE_PATH), str(path)]
            if extra:
                cmd += list(extra) + [str(out)]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            report = json.loads(out.read_text(encoding="utf-8")) if extra and out.is_file() else json.loads(proc.stdout)
            return proc, report

    def test_pass_exit_0(self) -> None:
        proc, report = self._run(pass_fixture())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(json.loads(proc.stdout)["status"], "PASS")

    def test_fail_exit_1(self) -> None:
        spec = pass_fixture()
        spec["fixture"]["safe_z_mm"] = 10.0
        proc, report = self._run(spec)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["rule_checks"]["CNC-FIX-01"]["status"], "FAIL")

    def test_out_report_written(self) -> None:
        proc, report = self._run(pass_fixture(), "--out")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(report["status"], "PASS")
        self.assertIn("rule_checks", report)

    def test_warn_exit_0(self) -> None:
        spec = pass_fixture()
        spec["fixture"]["safe_z_mm"] = 21.0
        proc, report = self._run(spec)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertEqual(report["status"], "WARN")
        self.assertEqual(report["warning_count"], 1)

    def test_invalid_json_exit_1(self) -> None:
        proc, report = self._run("{not json")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["failures"][0]["rule_id"], INPUT_RULE_ID)

    def test_main_function_returns_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.json"
            path.write_text(json.dumps(pass_fixture()), encoding="utf-8")
            self.assertEqual(gate_main([str(path)]), 0)
            bad = pass_fixture()
            bad["features"]["edge_deburr_declared"] = False
            path.write_text(json.dumps(bad), encoding="utf-8")
            self.assertEqual(gate_main([str(path)]), 1)
            self.assertEqual(gate_main([str(Path(tmp) / "missing.json")]), 1)


class DogboneReliefTests(unittest.TestCase):
    def test_default_dogbone_geometry(self) -> None:
        s = cnc_primitives.dogbone_relief_spec()
        r_tool = 3.175 / 2.0
        self.assertEqual(s["relief_type"], "dogbone")
        self.assertAlmostEqual(s["relief_radius_mm"], r_tool + 0.1, places=6)
        # centre sits on the 45 deg diagonal at distance r_tool - extra_clearance from the corner
        d = r_tool - 0.1
        self.assertAlmostEqual(s["relief_center_xy"][0], d / 2 ** 0.5, places=4)
        self.assertAlmostEqual(s["relief_center_xy"][1], d / 2 ** 0.5, places=4)
        self.assertAlmostEqual(s["center_offset_from_corner_mm"], d, places=6)
        self.assertAlmostEqual(s["corner_tip_protrusion_mm"], 0.1, places=6)
        # the relief disc contains the corner: distance(centre, corner) + extra == r_tool
        self.assertLessEqual(s["center_offset_from_corner_mm"] + 0.1, r_tool + 1e-9)
        self.assertGreater(s["wall_erosion_mm"]["wall_normal_x_mm"], 0.0)
        self.assertLess(s["max_wall_erosion_mm"], 0.5)
        self.assertAlmostEqual(s["relief_remaining_wall_mm"], 5.0 - s["max_wall_erosion_mm"], places=4)
        self.assertEqual(s["rule_checks"]["CNC-DOG-01"]["status"], "pass")
        self.assertEqual(s["rule_checks"]["CNC-DOG-02"]["status"], "pass")
        self.assertEqual(s["gate_fields"]["features"]["corner_relief_type"], "dogbone")
        self.assertEqual(set(s["rule_checks"]), set(RULE_IDS))

    def test_corner_direction_signs(self) -> None:
        s = cnc_primitives.dogbone_relief_spec(corner_x=20.0, corner_y=10.0, corner_dir=(-1.0, 1.0))
        self.assertEqual(s["corner_xy"], [20.0, 10.0])
        self.assertLess(s["relief_center_xy"][0], 20.0)
        self.assertGreater(s["relief_center_xy"][1], 10.0)
        self.assertAlmostEqual(abs(s["relief_center_xy"][0] - 20.0), abs(s["relief_center_xy"][1] - 10.0), places=6)

    def test_t_bone_bites_single_axis(self) -> None:
        s = cnc_primitives.dogbone_relief_spec(relief_type="t_bone")
        self.assertEqual(s["relief_center_xy"][0], 0.0)
        self.assertAlmostEqual(s["relief_center_xy"][1], 3.175 / 2.0 - 0.1, places=6)
        self.assertAlmostEqual(s["wall_erosion_mm"]["wall_normal_x_mm"], 3.175 / 2.0, places=6)
        self.assertAlmostEqual(s["wall_erosion_mm"]["wall_normal_y_mm"], 0.1, places=6)
        self.assertEqual(s["gate_fields"]["features"]["corner_relief_type"], "t_bone")

    def test_thin_outer_wall_fails_dog_02(self) -> None:
        s = cnc_primitives.dogbone_relief_spec(outer_wall_distance_mm=1.0)
        self.assertEqual(s["rule_checks"]["CNC-DOG-02"]["status"], "fail")
        self.assertEqual(s["rule_checks"]["CNC-DOG-01"]["status"], "pass")

    def test_invalid_inputs_raise(self) -> None:
        with self.assertRaises(ValueError):
            cnc_primitives.dogbone_relief_spec(tool_diameter_mm=0)
        with self.assertRaises(ValueError):
            cnc_primitives.dogbone_relief_spec(extra_clearance_mm=2.0)
        with self.assertRaises(ValueError):
            cnc_primitives.dogbone_relief_spec(relief_type="none")
        with self.assertRaises(ValueError):
            cnc_primitives.dogbone_relief_spec(corner_dir=(0.5, 1.0))


class PocketMachiningTests(unittest.TestCase):
    def test_default_aluminium_pocket(self) -> None:
        s = cnc_primitives.pocket_machining_spec()
        self.assertEqual(s["recommended_stepdown_doc_mm"], 1.0)        # min(0.35 D, 1.0)
        self.assertEqual(s["depth_passes"], 6)
        self.assertEqual(s["stepover_ratio"], 0.40)
        self.assertAlmostEqual(s["stepover_mm"], 1.27, places=6)
        self.assertAlmostEqual(s["depth_to_diameter_ratio"], 6.0 / 3.175, places=2)
        self.assertTrue(s["depth_within_flute_length"])
        self.assertEqual({k: v["status"] for k, v in s["rule_checks"].items() if k.startswith("CNC-TOOL")},
                         {"CNC-TOOL-0" + str(i): "pass" for i in range(1, 6)})
        self.assertEqual(s["gate_fields"]["stock_and_tool"]["stepover_ratio"], 0.40)

    def test_non_metal_limits_and_passes(self) -> None:
        s = cnc_primitives.pocket_machining_spec(material="pom", pocket_depth_mm=4.0, wall_thickness_mm=2.0)
        self.assertAlmostEqual(s["recommended_stepdown_doc_mm"], 0.6 * 3.175, places=6)
        self.assertEqual(s["depth_passes"], 3)
        self.assertEqual(s["min_wall_thickness_mm"], 2.5)
        self.assertEqual(s["min_floor_thickness_mm"], 2.0)
        self.assertEqual(s["rule_checks"]["CNC-TOOL-04"]["status"], "warn")   # 2.0 mm wall is fine for aluminium but marginal for plastics

    def test_tool_failures_surface(self) -> None:
        thin = cnc_primitives.pocket_machining_spec(wall_thickness_mm=0.8, floor_thickness_mm=0.8)
        self.assertEqual(thin["rule_checks"]["CNC-TOOL-04"]["status"], "fail")
        deep = cnc_primitives.pocket_machining_spec(pocket_depth_mm=14.0, tool_flute_length_mm=12.0)
        self.assertEqual(deep["rule_checks"]["CNC-TOOL-03"]["status"], "fail")
        narrow = cnc_primitives.pocket_machining_spec(slot_width_mm=3.0)
        self.assertEqual(narrow["rule_checks"]["CNC-TOOL-02"]["status"], "fail")
        with self.assertRaises(ValueError):
            cnc_primitives.pocket_machining_spec(material="steel")


class FixtureClampTests(unittest.TestCase):
    def test_default_fixture(self) -> None:
        s = cnc_primitives.fixture_clamp_clearance_spec()
        self.assertEqual(s["stock_size_mm"], [106.0, 81.0])
        self.assertEqual(s["min_safe_z_mm"], 23.0)
        self.assertEqual(s["safe_z_margin_mm"], 2.0)
        self.assertEqual(s["clamp_path_keepout_mm"], [126.0, 101.0])
        self.assertEqual(s["spoilboard_remaining_mm"], 17.2)
        fix_rules = ("CNC-FIX-01", "CNC-FIX-02", "CNC-FIX-03", "CNC-FIX-04")
        self.assertEqual({k: v["status"] for k, v in s["rule_checks"].items() if k in fix_rules}, {k: "pass" for k in fix_rules})
        self.assertEqual(s["rule_checks"]["CNC-FIX-05"]["status"], "not_applicable")

    def test_unsafe_fixture_fails(self) -> None:
        s = cnc_primitives.fixture_clamp_clearance_spec(safe_z_mm=17.0, clamp_xy_clearance_mm=3.0)
        self.assertEqual(s["rule_checks"]["CNC-FIX-01"]["status"], "fail")
        s = cnc_primitives.fixture_clamp_clearance_spec(through_cut_overtravel_mm=20.0)
        self.assertEqual(s["rule_checks"]["CNC-FIX-02"]["status"], "fail")  # deeper than the 18 mm spoilboard
        s = cnc_primitives.fixture_clamp_clearance_spec(workholding_method="tabs", tab_count=1)
        self.assertEqual(s["rule_checks"]["CNC-FIX-03"]["status"], "fail")
        s = cnc_primitives.fixture_clamp_clearance_spec(workholding_method="vise", stock_margin_xy_mm=3.0)
        self.assertEqual(s["rule_checks"]["CNC-FIX-04"]["status"], "fail")
        with self.assertRaises(ValueError):
            cnc_primitives.fixture_clamp_clearance_spec(workholding_method="none")


class FlipFixtureDowelTests(unittest.TestCase):
    def test_asymmetric_layout(self) -> None:
        s = cnc_primitives.flip_fixture_dowel_spec()
        self.assertEqual(s["pin_count"], 3)
        self.assertTrue(s["is_asymmetric"])
        self.assertGreater(s["rotation_mismatch_mm"], 6.0)
        self.assertGreater(s["min_pin_pitch_mm"], 6.0)
        self.assertEqual(s["rule_checks"]["CNC-DOG-03"]["status"], "pass")
        self.assertEqual(s["rule_checks"]["CNC-FIX-05"]["status"], "pass")
        self.assertEqual(s["gate_fields"]["features"]["flip_datum_asymmetric"], True)
        self.assertEqual(s["gate_fields"]["fixture"]["fixture_dowel_pins"], 3)

    def test_two_pin_layout_still_asymmetric(self) -> None:
        s = cnc_primitives.flip_fixture_dowel_spec(third_pin=False)
        self.assertEqual(s["pin_count"], 2)
        self.assertTrue(s["is_asymmetric"])

    def test_symmetric_layout_is_rejected_by_the_same_check(self) -> None:
        """Feed a deliberately symmetric 2-pin set through the identical 180 deg test: mismatch must be 0."""
        w, h = 90.0, 65.0
        pins = [(13.0, 13.0), (w - 13.0, h - 13.0)]
        rotated = [cnc_primitives._rot180(p, w, h) for p in pins]
        mismatch = min(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 for a in rotated for b in pins)
        self.assertEqual(mismatch, 0.0)
        self.assertFalse(mismatch > 6.0)

    def test_invalid_inputs_raise(self) -> None:
        with self.assertRaises(ValueError):
            cnc_primitives.flip_fixture_dowel_spec(pin_dia_mm=0)
        with self.assertRaises(ValueError):
            cnc_primitives.flip_fixture_dowel_spec(part_w_mm=20.0)


class PrimitivesGateRoundTripTests(unittest.TestCase):
    def _merge(self, base: dict, fields: dict) -> None:
        for section, values in fields.items():
            base.setdefault(section, {}).update(values)

    def test_primitive_outputs_pass_the_gate(self) -> None:
        spec = copy.deepcopy(pass_fixture())
        self._merge(spec, cnc_primitives.dogbone_relief_spec()["gate_fields"])
        self._merge(spec, cnc_primitives.pocket_machining_spec()["gate_fields"])
        self._merge(spec, cnc_primitives.fixture_clamp_clearance_spec()["gate_fields"])
        self._merge(spec, cnc_primitives.flip_fixture_dowel_spec()["gate_fields"])
        report = check_cnc_spec(spec)
        self.assertEqual(report["status"], "PASS", json.dumps(report["failures"] + report["warnings"], ensure_ascii=False))
        self.assertEqual(report["metrics"]["rules_passed"], 15)

    def test_primitive_failure_propagates_through_gate(self) -> None:
        spec = copy.deepcopy(pass_fixture())
        self._merge(spec, cnc_primitives.dogbone_relief_spec(outer_wall_distance_mm=1.0)["gate_fields"])
        report = check_cnc_spec(spec)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["rule_checks"]["CNC-DOG-02"]["status"], "FAIL")


if __name__ == "__main__":
    unittest.main(verbosity=2)
