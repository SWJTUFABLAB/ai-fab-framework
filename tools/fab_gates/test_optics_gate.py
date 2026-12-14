#!/usr/bin/env python3
"""Standard-library unit tests and deterministic fixtures for optics_gate.py.

Covers: one fully green PASS fixture exercising 15/15 public rules, targeted
FAIL counter-examples for every OPT-* rule, tiered WARN behaviour, missing
critical-field anti-silent-PASS checks, CLI exit codes, and unit tests for the
parametric optics primitives (staging or merged repository layout).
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

from optics_gate import RULE_IDS, check_optics_spec, run_optics_gate  # noqa: E402


def _load_optics_primitives():
    candidates = [
        HERE / "optics_primitives.py",  # staging hand-off directory
        HERE.parent / "fab_cad" / "optics_primitives.py",  # merged tools/fab_gates layout
    ]
    for candidate in candidates:
        if candidate.is_file():
            spec = importlib.util.spec_from_file_location("optics_primitives", candidate)
            if spec is None or spec.loader is None:
                break
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise RuntimeError("Cannot locate optics_primitives.py in staging or merged repository layout")


optics_primitives = _load_optics_primitives()
GATE_PATH = HERE / "optics_gate.py"
RULE_RE = re.compile(r"OPT-[A-Z]+-\d{2}")


def pass_fixture() -> dict:
    """Fresh fully green ambient status lamp fixture (no shared state).

    XIAO ESP32S3 + 24x WS2812B in a translucent-PLA diffuser column (2 zones,
    baffled) + Ø3 mm power light pipe + VL53L0X ToF window with IR cover glass
    + BH1750 ambient-light window + 24 GHz mmWave radome + 5 V / 2 A rail with
    74AHCT125 level shifting, 50% software clamp and PLA thermal mitigation.
    """
    return {
        "diffusers": [
            {
                "name": "STATUS_COLUMN",
                "led_count_in_zone": 24,
                "led_pitch_mm": 8.6,
                "mix_distance_mm": 10.0,
                "diffuser_material": "translucent_pla",
                "diffuser_wall_mm": 1.2,
                "zone_count": 2,
                "light_baffle_present": True,
                "baffle_wall_mm": 1.6,
                "baffle_to_diffuser_gap_mm": 0.2,
                "light_trap_seam_declared": True,
            }
        ],
        "light_pipes": [
            {
                "name": "PWR_PIPE",
                "pipe_dia_mm": 3.0,
                "bend_radius_mm": 8.0,
                "led_to_pipe_gap_mm": 1.0,
                "pipe_offset_mm": 0.2,
            }
        ],
        "optical_windows": [
            {
                "name": "TOF_GESTURE",
                "sensor_type": "tof",
                "fov_h_deg": 25.0,
                "fov_v_deg": 25.0,
                "sensor_aperture_mm": 4.0,
                "window_standoff_mm": 4.0,
                "panel_thickness_mm": 2.0,
                "window_w_mm": 12.0,
                "window_h_mm": 12.0,
                "align_margin_mm": 0.5,
                "window_offset_mm": 0.2,
                "window_protection_declared": True,
                "stray_light_shielded": True,
                "has_cover_glass": True,
                "cover_gap_mm": 1.0,
                "tx_rx_optical_divider": True,
                "ir_transmissive_cover": True,
            },
            {
                "name": "ALS_TOP",
                "sensor_type": "ambient_light",
                "fov_h_deg": 120.0,
                "fov_v_deg": 120.0,
                "sensor_aperture_mm": 2.0,
                "window_standoff_mm": 2.0,
                "panel_thickness_mm": 2.0,
                "window_w_mm": 18.0,
                "window_h_mm": 18.0,
                "align_margin_mm": 0.5,
                "window_offset_mm": 0.3,
                "window_protection_declared": True,
                "stray_light_shielded": True,
            },
            {
                "name": "RADOME_FRONT",
                "sensor_type": "mmwave_radar",
                "fov_h_deg": 120.0,
                "fov_v_deg": 120.0,
                "sensor_aperture_mm": 2.0,
                "window_standoff_mm": 3.0,
                "panel_thickness_mm": 2.0,
                "window_w_mm": 22.0,
                "window_h_mm": 22.0,
                "align_margin_mm": 0.5,
                "window_offset_mm": 0.3,
                "window_protection_declared": True,
                "metal_in_radar_fov": False,
                "radome_wall_mm": 2.0,
                "radome_clearance_mm": 4.0,
            },
        ],
        "led_system": {
            "led_type": "ws2812b",
            "led_count": 24,
            "per_led_max_ma": 60,
            "max_brightness_pct": 50.0,
            "software_current_limit_ma": 720,
            "supply_v": 5.0,
            "supply_max_a": 2.0,
            "mcu_peak_a": 0.35,
            "mcu_logic_v": 3.3,
            "led_vdd_v": 5.0,
            "level_shifter": "74ahct125",
            "data_series_resistor_ohm": 330,
            "bulk_cap_uf": 470,
            "led_on_mcu_3v3_ldo": False,
            "power_injection_declared": False,
            "led_continuous_w": 3.6,
            "enclosure_material": "pla",
            "thermal_mitigation_declared": True,
        },
    }


def failed_rules(report: dict) -> set:
    found = set()
    for line in report["failures"]:
        match = RULE_RE.match(line)
        if match:
            found.add(match.group(0))
    return found


def warned_rules(report: dict) -> set:
    found = set()
    for line in report["warnings"]:
        match = RULE_RE.match(line)
        if match:
            found.add(match.group(0))
    return found


class TestPassFixture(unittest.TestCase):
    def test_fully_green_15_of_15(self):
        report = check_optics_spec(pass_fixture())
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])
        self.assertEqual(report["failure_count"], 0)
        self.assertEqual(report["warning_count"], 0)
        self.assertEqual(report["metrics"]["rules_evaluated"], sorted(RULE_IDS))
        self.assertEqual(report["metrics"]["rules_not_evaluated"], [])

    def test_report_schema(self):
        report = check_optics_spec(pass_fixture())
        for key in ("status", "failure_count", "warning_count", "failures", "warnings", "metrics"):
            self.assertIn(key, report)
        json.dumps(report)  # must be JSON-serialisable

    def test_alias(self):
        self.assertEqual(run_optics_spec_alias()["status"], "PASS")

    def test_fixture_is_fresh(self):
        a = pass_fixture()
        a["led_system"]["led_count"] = 999
        self.assertEqual(pass_fixture()["led_system"]["led_count"], 24)


def run_optics_spec_alias():
    return run_optics_gate(pass_fixture())


class TestTargetedFailures(unittest.TestCase):
    """One (or more) hard counter-example per public rule; each mutation must
    FAIL on the intended rule ID."""

    def _assert_case(self, mutator, rule):
        spec = pass_fixture()
        mutator(spec)
        report = check_optics_spec(spec)
        self.assertEqual(report["status"], "FAIL", f"expected FAIL for {rule}")
        self.assertIn(rule, failed_rules(report), report["failures"])
        return report

    # OPT-DIFF-01
    def test_diff01_array_hotspot(self):
        self._assert_case(lambda s: s["diffusers"][0].update(mix_distance_mm=3.0), "OPT-DIFF-01")

    def test_diff01_single_led_hotspot(self):
        def mutate(s):
            s["diffusers"][0].update(led_count_in_zone=1, mix_distance_mm=2.0)
        self._assert_case(mutate, "OPT-DIFF-01")

    # OPT-DIFF-02
    def test_diff02_thin_wall(self):
        self._assert_case(lambda s: s["diffusers"][0].update(diffuser_wall_mm=0.4), "OPT-DIFF-02")

    def test_diff02_thick_wall(self):
        self._assert_case(lambda s: s["diffusers"][0].update(diffuser_wall_mm=3.5), "OPT-DIFF-02")

    def test_diff02_opaque_material(self):
        self._assert_case(lambda s: s["diffusers"][0].update(diffuser_material="opaque"), "OPT-DIFF-02")

    def test_diff02_pmma_too_thin(self):
        def mutate(s):
            s["diffusers"][0].update(diffuser_material="frosted_pmma", diffuser_wall_mm=0.8)
        self._assert_case(mutate, "OPT-DIFF-02")

    # OPT-DIFF-03
    def test_diff03_no_baffle(self):
        self._assert_case(lambda s: s["diffusers"][0].update(light_baffle_present=False), "OPT-DIFF-03")

    def test_diff03_gap_hard_fail(self):
        self._assert_case(lambda s: s["diffusers"][0].update(baffle_to_diffuser_gap_mm=1.0), "OPT-DIFF-03")

    def test_diff03_thin_baffle(self):
        self._assert_case(lambda s: s["diffusers"][0].update(baffle_wall_mm=0.8), "OPT-DIFF-03")

    # OPT-DIFF-04
    def test_diff04_tight_bend(self):
        self._assert_case(lambda s: s["light_pipes"][0].update(bend_radius_mm=4.0), "OPT-DIFF-04")

    def test_diff04_thin_pipe(self):
        self._assert_case(lambda s: s["light_pipes"][0].update(pipe_dia_mm=1.5), "OPT-DIFF-04")

    def test_diff04_big_coupling_gap(self):
        self._assert_case(lambda s: s["light_pipes"][0].update(led_to_pipe_gap_mm=2.0), "OPT-DIFF-04")

    def test_diff04_axis_offset(self):
        self._assert_case(lambda s: s["light_pipes"][0].update(pipe_offset_mm=0.8), "OPT-DIFF-04")

    # OPT-DIFF-05
    def test_diff05_no_light_trap(self):
        self._assert_case(lambda s: s["diffusers"][0].update(light_trap_seam_declared=False), "OPT-DIFF-05")

    # OPT-FOV-01
    def test_fov01_vignetting(self):
        self._assert_case(lambda s: s["optical_windows"][0].update(window_w_mm=5.0), "OPT-FOV-01")

    def test_fov01_vertical_vignetting(self):
        self._assert_case(lambda s: s["optical_windows"][1].update(window_h_mm=10.0), "OPT-FOV-01")

    # OPT-FOV-02
    def test_fov02_non_ir_cover(self):
        self._assert_case(lambda s: s["optical_windows"][0].update(ir_transmissive_cover=False), "OPT-FOV-02")

    def test_fov02_no_divider(self):
        self._assert_case(lambda s: s["optical_windows"][0].update(tx_rx_optical_divider=False), "OPT-FOV-02")

    def test_fov02_cover_gap(self):
        self._assert_case(lambda s: s["optical_windows"][0].update(cover_gap_mm=3.0), "OPT-FOV-02")

    # OPT-FOV-03
    def test_fov03_stray_light(self):
        self._assert_case(lambda s: s["optical_windows"][1].update(stray_light_shielded=False), "OPT-FOV-03")

    # OPT-FOV-04
    def test_fov04_metal_in_fov(self):
        self._assert_case(lambda s: s["optical_windows"][2].update(metal_in_radar_fov=True), "OPT-FOV-04")

    def test_fov04_radome_wall(self):
        self._assert_case(lambda s: s["optical_windows"][2].update(radome_wall_mm=3.5), "OPT-FOV-04")

    def test_fov04_clearance(self):
        self._assert_case(lambda s: s["optical_windows"][2].update(radome_clearance_mm=2.0), "OPT-FOV-04")

    # OPT-FOV-05
    def test_fov05_offset(self):
        self._assert_case(lambda s: s["optical_windows"][0].update(window_offset_mm=0.9), "OPT-FOV-05")

    def test_fov05_no_protection(self):
        self._assert_case(lambda s: s["optical_windows"][1].update(window_protection_declared=False), "OPT-FOV-05")

    # OPT-LED-01
    def test_led01_over_budget(self):
        self._assert_case(lambda s: s["led_system"].update(max_brightness_pct=100.0), "OPT-LED-01")

    def test_led01_no_software_clamp(self):
        self._assert_case(lambda s: s["led_system"].update(software_current_limit_ma=0), "OPT-LED-01")

    # OPT-LED-02
    def test_led02_no_shifter(self):
        self._assert_case(lambda s: s["led_system"].update(level_shifter="none"), "OPT-LED-02")

    def test_led02_bogus_shifter(self):
        self._assert_case(lambda s: s["led_system"].update(level_shifter="resistor_divider"), "OPT-LED-02")

    # OPT-LED-03
    def test_led03_no_resistor(self):
        self._assert_case(lambda s: s["led_system"].update(data_series_resistor_ohm=0), "OPT-LED-03")

    def test_led03_small_cap(self):
        self._assert_case(lambda s: s["led_system"].update(bulk_cap_uf=220), "OPT-LED-03")

    # OPT-LED-04
    def test_led04_on_mcu_ldo(self):
        self._assert_case(lambda s: s["led_system"].update(led_on_mcu_3v3_ldo=True), "OPT-LED-04")

    def test_led04_long_strip_no_injection(self):
        report = self._assert_case(lambda s: s["led_system"].update(led_count=40), "OPT-LED-04")
        self.assertEqual(failed_rules(report), {"OPT-LED-04"})  # isolated counter-example

    def test_led04_high_current_no_injection(self):
        def mutate(s):
            s["led_system"].update(led_type="sk6812_rgbw", per_led_max_ma=80, max_brightness_pct=100.0,
                                   software_current_limit_ma=1920, supply_max_a=4.0)
        self._assert_case(mutate, "OPT-LED-04")

    # OPT-LED-05
    def test_led05_pla_no_thermal(self):
        self._assert_case(lambda s: s["led_system"].update(thermal_mitigation_declared=False), "OPT-LED-05")

    def test_all_15_rules_covered_by_counterexamples(self):
        covered = set()
        for name in dir(self):
            if not name.startswith("test_") or name == "test_all_15_rules_covered_by_counterexamples":
                continue
            method = getattr(self, name)
            spec_holder = {}

            def capture(mutator, rule):
                spec = pass_fixture()
                mutator(spec)
                spec_holder["report"] = check_optics_spec(spec)
                return spec_holder["report"]

            original = self._assert_case
            self._assert_case = capture
            try:
                method()
            finally:
                self._assert_case = original
            covered |= failed_rules(spec_holder.get("report", {"failures": []}))
        self.assertEqual(covered, set(RULE_IDS))


class TestWarnTiers(unittest.TestCase):
    def _warn_case(self, mutator, rule):
        spec = pass_fixture()
        mutator(spec)
        report = check_optics_spec(spec)
        self.assertEqual(report["status"], "WARN", report["failures"])
        self.assertIn(rule, warned_rules(report))

    def test_diff01_warn_band(self):
        self._warn_case(lambda s: s["diffusers"][0].update(mix_distance_mm=5.0), "OPT-DIFF-01")

    def test_diff01_single_led_warn(self):
        self._warn_case(lambda s: s["diffusers"][0].update(led_count_in_zone=1, mix_distance_mm=4.0), "OPT-DIFF-01")

    def test_diff02_wall_warn(self):
        self._warn_case(lambda s: s["diffusers"][0].update(diffuser_wall_mm=2.8), "OPT-DIFF-02")

    def test_diff03_gap_warn(self):
        self._warn_case(lambda s: s["diffusers"][0].update(baffle_to_diffuser_gap_mm=0.5), "OPT-DIFF-03")

    def test_diff04_bend_warn(self):
        self._warn_case(lambda s: s["light_pipes"][0].update(bend_radius_mm=5.0), "OPT-DIFF-04")

    def test_diff04_straight_pipe_pass(self):
        spec = pass_fixture()
        spec["light_pipes"][0]["bend_radius_mm"] = 0.0
        report = check_optics_spec(spec)
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(report["metrics"]["light_pipes"][0]["straight_pipe"])

    def test_fov02_cover_gap_warn(self):
        self._warn_case(lambda s: s["optical_windows"][0].update(cover_gap_mm=1.5), "OPT-FOV-02")

    def test_led04_small_count_on_ldo_warn(self):
        self._warn_case(lambda s: s["led_system"].update(led_count=3, led_on_mcu_3v3_ldo=True), "OPT-LED-04")


class TestNoSilentPass(unittest.TestCase):
    """Missing safety-critical fields must FAIL (or WARN), never silently PASS."""

    def _drop_case(self, mutator, rule):
        spec = pass_fixture()
        mutator(spec)
        report = check_optics_spec(spec)
        self.assertNotEqual(report["status"], "PASS")
        self.assertEqual(report["status"], "FAIL")
        self.assertIn(rule, failed_rules(report), report["failures"] + report["warnings"])

    def test_missing_mix_distance(self):
        self._drop_case(lambda s: s["diffusers"][0].pop("mix_distance_mm"), "OPT-DIFF-01")

    def test_missing_pitch_for_array(self):
        self._drop_case(lambda s: s["diffusers"][0].pop("led_pitch_mm"), "OPT-DIFF-01")

    def test_missing_material(self):
        self._drop_case(lambda s: s["diffusers"][0].pop("diffuser_material"), "OPT-DIFF-02")

    def test_missing_wall(self):
        self._drop_case(lambda s: s["diffusers"][0].pop("diffuser_wall_mm"), "OPT-DIFF-02")

    def test_missing_baffle_wall(self):
        self._drop_case(lambda s: s["diffusers"][0].pop("baffle_wall_mm"), "OPT-DIFF-03")

    def test_missing_baffle_flag(self):
        self._drop_case(lambda s: s["diffusers"][0].pop("light_baffle_present"), "OPT-DIFF-03")

    def test_missing_light_trap(self):
        self._drop_case(lambda s: s["diffusers"][0].pop("light_trap_seam_declared"), "OPT-DIFF-05")

    def test_missing_pipe_bend(self):
        self._drop_case(lambda s: s["light_pipes"][0].pop("bend_radius_mm"), "OPT-DIFF-04")

    def test_missing_fov(self):
        self._drop_case(lambda s: s["optical_windows"][0].pop("fov_h_deg"), "OPT-FOV-01")

    def test_missing_window_size(self):
        self._drop_case(lambda s: s["optical_windows"][0].pop("window_w_mm"), "OPT-FOV-01")

    def test_missing_cover_flag(self):
        self._drop_case(lambda s: s["optical_windows"][0].pop("has_cover_glass"), "OPT-FOV-02")

    def test_missing_cover_gap(self):
        self._drop_case(lambda s: s["optical_windows"][0].pop("cover_gap_mm"), "OPT-FOV-02")

    def test_missing_stray_flag(self):
        self._drop_case(lambda s: s["optical_windows"][1].pop("stray_light_shielded"), "OPT-FOV-03")

    def test_missing_radome_metal_flag(self):
        self._drop_case(lambda s: s["optical_windows"][2].pop("metal_in_radar_fov"), "OPT-FOV-04")

    def test_missing_protection(self):
        self._drop_case(lambda s: s["optical_windows"][0].pop("window_protection_declared"), "OPT-FOV-05")

    def test_missing_offset(self):
        self._drop_case(lambda s: s["optical_windows"][0].pop("window_offset_mm"), "OPT-FOV-05")

    def test_missing_led_system(self):
        self._drop_case(lambda s: s.pop("led_system"), "OPT-LED-01")

    def test_missing_software_limit(self):
        self._drop_case(lambda s: s["led_system"].pop("software_current_limit_ma"), "OPT-LED-01")

    def test_missing_level_shifter(self):
        self._drop_case(lambda s: s["led_system"].pop("level_shifter"), "OPT-LED-02")

    def test_missing_resistor(self):
        self._drop_case(lambda s: s["led_system"].pop("data_series_resistor_ohm"), "OPT-LED-03")

    def test_missing_cap(self):
        self._drop_case(lambda s: s["led_system"].pop("bulk_cap_uf"), "OPT-LED-03")

    def test_missing_ldo_flag(self):
        self._drop_case(lambda s: s["led_system"].pop("led_on_mcu_3v3_ldo"), "OPT-LED-04")

    def test_missing_continuous_w(self):
        self._drop_case(lambda s: s["led_system"].pop("led_continuous_w"), "OPT-LED-05")

    def test_unknown_type_without_per_led(self):
        def mutate(s):
            s["led_system"]["led_type"] = "mystery_rgb"
            s["led_system"].pop("per_led_max_ma")
        self._drop_case(mutate, "OPT-LED-01")

    def test_empty_spec_fails(self):
        report = check_optics_spec({})
        self.assertEqual(report["status"], "FAIL")
        self.assertGreater(report["failure_count"], 0)

    def test_non_dict_root_fails(self):
        self.assertEqual(check_optics_spec([])["status"], "FAIL")

    def test_boolean_is_not_a_number(self):
        spec = pass_fixture()
        spec["diffusers"][0]["mix_distance_mm"] = True
        report = check_optics_spec(spec)
        self.assertEqual(report["status"], "FAIL")
        self.assertIn("OPT-DIFF-01", failed_rules(report))

    def test_string_number_rejected(self):
        spec = pass_fixture()
        spec["led_system"]["supply_max_a"] = "2.0"
        report = check_optics_spec(spec)
        self.assertEqual(report["status"], "FAIL")

    def test_absent_optional_pipes_is_warn_not_pass(self):
        spec = pass_fixture()
        spec.pop("light_pipes")
        report = check_optics_spec(spec)
        self.assertEqual(report["status"], "WARN")
        self.assertIn("OPT-DIFF-04", report["metrics"]["rules_not_evaluated"])


class TestCli(unittest.TestCase):
    def _run(self, spec, extra=()):
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "optics-spec.json"
            spec_path.write_text(json.dumps(spec), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(GATE_PATH), str(spec_path), *extra],
                capture_output=True, text=True, timeout=60,
            )
            return proc

    def test_pass_exit_zero(self):
        proc = self._run(pass_fixture())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["status"], "PASS")

    def test_fail_exit_one(self):
        spec = pass_fixture()
        spec["led_system"]["level_shifter"] = "none"
        proc = self._run(spec)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(json.loads(proc.stdout)["status"], "FAIL")

    def test_out_report_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "spec.json"
            out_path = Path(tmp) / "nested" / "report.json"
            spec_path.write_text(json.dumps(pass_fixture()), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(GATE_PATH), str(spec_path), "--out", str(out_path)],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(proc.returncode, 0)
            written = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(written, json.loads(proc.stdout))

    def test_bad_json_exit_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "broken.json"
            spec_path.write_text("{not json", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(GATE_PATH), str(spec_path)],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(json.loads(proc.stdout)["status"], "FAIL")


class TestDiffuserCavityPrimitive(unittest.TestCase):
    def test_defaults_pass(self):
        spec = optics_primitives.diffuser_cavity_spec()
        for rule in ("OPT-DIFF-01", "OPT-DIFF-02"):
            self.assertEqual(spec["rule_checks"][rule]["status"], "PASS")
        gf = spec["gate_fields"]
        self.assertGreaterEqual(gf["mix_distance_mm"], 0.8 * gf["led_pitch_mm"])
        self.assertTrue(0.8 <= gf["diffuser_wall_mm"] <= 2.4)
        self.assertGreater(spec["outer_dia_mm"], spec["inner_dia_mm"])

    def test_low_ratio_clamped(self):
        spec = optics_primitives.diffuser_cavity_spec(target_mix_ratio=0.3)
        self.assertGreaterEqual(spec["mix_ratio"], 0.8)
        self.assertTrue(spec["adjustments"])

    def test_wall_clamped_into_band(self):
        spec = optics_primitives.diffuser_cavity_spec(wall_mm=5.0)
        self.assertEqual(spec["gate_fields"]["diffuser_wall_mm"], 2.4)
        spec2 = optics_primitives.diffuser_cavity_spec(diffuser_material="opal_pmma", wall_mm=1.0)
        self.assertEqual(spec2["gate_fields"]["diffuser_wall_mm"], 1.5)

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            optics_primitives.diffuser_cavity_spec(diffuser_material="opaque")
        with self.assertRaises(ValueError):
            optics_primitives.diffuser_cavity_spec(led_pitch_mm=-1.0)
        with self.assertRaises(ValueError):
            optics_primitives.diffuser_cavity_spec(wall_mm=0.0)

    def test_gate_fields_feed_gate(self):
        spec = pass_fixture()
        spec["diffusers"] = [optics_primitives.diffuser_cavity_spec()["gate_fields"]]
        report = check_optics_spec(spec)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])


class TestFovWindowPrimitive(unittest.TestCase):
    def test_exact_formula(self):
        spec = optics_primitives.fov_window_aperture_spec()
        expected = 2.0 * (4.0 + 2.0) * math.tan(math.radians(12.5)) + 4.0 + 1.0
        self.assertAlmostEqual(spec["min_window_w_mm"], expected, places=3)
        self.assertGreaterEqual(spec["window_w_mm"], expected)
        self.assertEqual(spec["rule_checks"]["OPT-FOV-01"]["status"], "PASS")

    def test_rounds_up_to_tenth(self):
        spec = optics_primitives.fov_window_aperture_spec()
        self.assertEqual(spec["window_w_mm"], 7.7)
        self.assertEqual(spec["window_h_mm"], 7.7)

    def test_wide_fov_grows(self):
        narrow = optics_primitives.fov_window_aperture_spec(fov_h_deg=25.0)
        wide = optics_primitives.fov_window_aperture_spec(fov_h_deg=120.0)
        self.assertGreater(wide["window_w_mm"], narrow["window_w_mm"])

    def test_countersink_suggestion(self):
        spec = optics_primitives.fov_window_aperture_spec()
        cs = spec["countersink_suggestion"]
        self.assertAlmostEqual(cs["outer_face_w_mm"], spec["window_w_mm"] + 2.0 * 2.0, places=3)

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            optics_primitives.fov_window_aperture_spec(fov_h_deg=180.0)
        with self.assertRaises(ValueError):
            optics_primitives.fov_window_aperture_spec(panel_thickness_mm=0.0)

    def test_gate_fields_feed_gate(self):
        spec = pass_fixture()
        gf = dict(optics_primitives.fov_window_aperture_spec()["gate_fields"])
        gf.update(
            name="TOF_GESTURE", sensor_type="tof", window_offset_mm=0.2,
            window_protection_declared=True, stray_light_shielded=True,
            has_cover_glass=True, cover_gap_mm=1.0,
            tx_rx_optical_divider=True, ir_transmissive_cover=True,
        )
        spec["optical_windows"][0] = gf
        report = check_optics_spec(spec)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])


class TestLightPipePrimitive(unittest.TestCase):
    def test_defaults_pass(self):
        spec = optics_primitives.light_pipe_spec()
        self.assertEqual(spec["rule_checks"]["OPT-DIFF-04"]["status"], "PASS")
        self.assertFalse(spec["straight_pipe"])
        self.assertGreaterEqual(spec["bend_ratio"], 2.0)

    def test_clamps(self):
        spec = optics_primitives.light_pipe_spec(bend_radius_mm=4.0, led_to_pipe_gap_mm=3.0, pipe_offset_mm=1.0)
        gf = spec["gate_fields"]
        self.assertEqual(gf["bend_radius_mm"], 6.0)
        self.assertEqual(gf["led_to_pipe_gap_mm"], 1.5)
        self.assertEqual(gf["pipe_offset_mm"], 0.5)
        self.assertEqual(len(spec["adjustments"]), 3)
        self.assertEqual(spec["rule_checks"]["OPT-DIFF-04"]["status"], "PASS")

    def test_straight_pipe(self):
        spec = optics_primitives.light_pipe_spec(bend_radius_mm=0.0)
        self.assertTrue(spec["straight_pipe"])
        self.assertEqual(spec["rule_checks"]["OPT-DIFF-04"]["status"], "PASS")

    def test_thin_pipe_raises(self):
        with self.assertRaises(ValueError):
            optics_primitives.light_pipe_spec(pipe_dia_mm=1.0)

    def test_gate_fields_feed_gate(self):
        spec = pass_fixture()
        spec["light_pipes"] = [optics_primitives.light_pipe_spec()["gate_fields"]]
        report = check_optics_spec(spec)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])


class TestPowerBudgetPrimitive(unittest.TestCase):
    def test_default_budget_numbers(self):
        spec = optics_primitives.ws2812_power_budget_spec()
        self.assertAlmostEqual(spec["full_white_a"], 1.44, places=6)
        self.assertAlmostEqual(spec["effective_led_peak_a"], 0.72, places=6)
        self.assertAlmostEqual(spec["total_peak_a"], 1.07, places=6)
        self.assertAlmostEqual(spec["supply_budget_a"], 1.6, places=6)
        self.assertAlmostEqual(spec["headroom_a"], 0.53, places=6)
        self.assertEqual(spec["software_current_limit_ma"], 720)
        self.assertEqual(spec["bulk_cap_uf"], 470)
        self.assertFalse(spec["power_injection_needed"])
        self.assertAlmostEqual(spec["led_continuous_w"], 3.6, places=6)
        self.assertTrue(spec["thermal_mitigation_needed_for_pla"])
        for rule, check in spec["rule_checks"].items():
            self.assertEqual(check["status"], "PASS", (rule, check))

    def test_sk6812_uses_80ma(self):
        spec = optics_primitives.ws2812_power_budget_spec(led_type="sk6812_rgbw")
        self.assertAlmostEqual(spec["full_white_a"], 1.92, places=6)
        self.assertEqual(spec["gate_fields"]["per_led_max_ma"], 80.0)

    def test_sk6812_injection_trigger(self):
        spec = optics_primitives.ws2812_power_budget_spec(led_type="sk6812_rgbw")
        # 24 * 80 mA * 50% = 0.96 A <= 1.5 A and count 24 <= 30 -> no injection
        self.assertFalse(spec["power_injection_needed"])

    def test_long_strip(self):
        spec = optics_primitives.ws2812_power_budget_spec(led_count=40, supply_max_a=4.0)
        self.assertTrue(spec["power_injection_needed"])
        self.assertEqual(spec["bulk_cap_uf"], 1000)
        self.assertTrue(spec["gate_fields"]["power_injection_declared"])

    def test_small_strip_cap(self):
        spec = optics_primitives.ws2812_power_budget_spec(led_count=8)
        self.assertEqual(spec["bulk_cap_uf"], 220)

    def test_over_budget_reports_fail(self):
        spec = optics_primitives.ws2812_power_budget_spec(supply_max_a=1.0)
        self.assertEqual(spec["rule_checks"]["OPT-LED-01"]["status"], "FAIL")
        merged = pass_fixture()
        merged["led_system"] = spec["gate_fields"]
        report = check_optics_spec(merged)
        self.assertEqual(report["status"], "FAIL")
        self.assertIn("OPT-LED-01", failed_rules(report))

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            optics_primitives.ws2812_power_budget_spec(led_type="apa102")
        with self.assertRaises(ValueError):
            optics_primitives.ws2812_power_budget_spec(max_brightness_pct=120.0)
        with self.assertRaises(ValueError):
            optics_primitives.ws2812_power_budget_spec(led_count=0)
        with self.assertRaises(ValueError):
            optics_primitives.ws2812_power_budget_spec(led_count=2.5)

    def test_gate_fields_feed_gate(self):
        spec = pass_fixture()
        spec["led_system"] = optics_primitives.ws2812_power_budget_spec()["gate_fields"]
        report = check_optics_spec(spec)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])


class TestPrimitiveEndToEnd(unittest.TestCase):
    def test_all_primitives_drive_green_gate(self):
        cavity = optics_primitives.diffuser_cavity_spec()
        fov = optics_primitives.fov_window_aperture_spec(fov_h_deg=120.0, fov_v_deg=120.0,
                                                        window_standoff_mm=2.0, sensor_aperture_mm=2.0)
        pipe = optics_primitives.light_pipe_spec()
        budget = optics_primitives.ws2812_power_budget_spec()

        als_window = dict(fov["gate_fields"])
        als_window.update(name="ALS_TOP", sensor_type="ambient_light", window_offset_mm=0.3,
                          window_protection_declared=True, stray_light_shielded=True)
        base = pass_fixture()
        spec = {
            "diffusers": [cavity["gate_fields"]],
            "light_pipes": [pipe["gate_fields"]],
            "optical_windows": [base["optical_windows"][0], als_window, base["optical_windows"][2]],
            "led_system": budget["gate_fields"],
        }
        report = check_optics_spec(spec)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])
        self.assertEqual(report["metrics"]["rules_evaluated"], sorted(RULE_IDS))

    def test_radial_diffuser_mode(self):
        cavity = optics_primitives.diffuser_cavity_spec(
            led_pitch_mm=7.53,
            target_mix_ratio=10.0 / 7.53,
            diffuser_material="translucent_pla",
            wall_mm=1.2,
            ring_dia_mm=57.5,
            geometry_mode="radial",
        )
        self.assertEqual(cavity["geometry_mode"], "radial")
        self.assertAlmostEqual(cavity["inner_dia_mm"], 57.5 + 2.0 * cavity["mix_distance_mm"], places=1)
        self.assertAlmostEqual(cavity["outer_dia_mm"], cavity["inner_dia_mm"] + 2.4, places=3)
        self.assertEqual(cavity["rule_checks"]["OPT-DIFF-01"]["status"], "PASS")
        with self.assertRaises(ValueError):
            optics_primitives.diffuser_cavity_spec(geometry_mode="diagonal")


if __name__ == "__main__":
    unittest.main(verbosity=2)