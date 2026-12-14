#!/usr/bin/env python3
"""Standard-library unit tests and deterministic fixtures for thermal_gate.py."""

from __future__ import annotations

import copy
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

from thermal_gate import RULE_IDS, check_thermal_spec  # noqa: E402


def _load_thermal_primitives():
    candidates = [
        HERE / "thermal_primitives.py",  # staging hand-off directory
        HERE.parent / "fab_cad" / "thermal_primitives.py",  # merged tools/fab_gates layout
    ]
    for candidate in candidates:
        if candidate.is_file():
            spec = importlib.util.spec_from_file_location("thermal_primitives", candidate)
            if spec is None or spec.loader is None:
                break
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise RuntimeError("Cannot locate thermal_primitives.py in staging or merged repository layout")


thermal_primitives = _load_thermal_primitives()
GATE_PATH = HERE / "thermal_gate.py"
RULE_RE = re.compile(r"THM-[A-Z]+-\d{2}")

# 20 W COB on a 50x50x20 heat sink, 4010 fan (blade OD 40 mm, hub 18 mm) in a PETG shell
FAN_SWEPT_AREA_MM2 = math.pi / 4.0 * (40.0 ** 2 - 18.0 ** 2)


def pass_fixture() -> dict:
    """Return a fresh, fully green 20 W COB video-light fixture (no shared state).

    XIAO ESP32S3 + 20 W COB aluminium PCB (15 W heat) + 1 mm silicone pad +
    50x50x20 mm extruded heat sink (R_sa 2.2 C/W, M3 clamp) + 4010 fan with a
    finger-safe honeycomb vent + PETG enclosure on brass stand-offs.
    """
    return {
        "ambient_temp_c": 30.0,
        "heat_sources": [
            {
                "name": "COB_20W",
                "power_diss_w": 15.0,
                "t_j_max_c": 125.0,
                "t_case_max_c": 85.0,
                "r_theta_jc_c_per_w": 1.0,
                "r_theta_cs_c_per_w": 0.5,
                "heatsink_present": True,
                "heatsink_r_sa_c_per_w": 2.2,
                "tim_type": "silicone_pad",
                "mechanical_clamp_declared": True,
                "heatsink_length_mm": 50.0,
                "thermal_expansion_clearance_mm": 0.6,
            }
        ],
        "airflow": {
            "cooling_mode": "active_fan",
            "fan_swept_area_mm2": FAN_SWEPT_AREA_MM2,
            "fan_airflow_cfm": 6.0,
            "airflow_derating": 0.6,
            "intake_net_area_mm2": 1350.0,
            "exhaust_net_area_mm2": 1350.0,
            "fan_clearance_mm": 4.0,
            "airflow_path_direct": True,
            "recirculation_short_circuit": False,
            "fin_aligned_with_airflow": True,
            "fin_vertical_for_passive": False,
            "grille_hole_max_mm": 4.5,
            "grille_open_area_ratio": 0.58,
            "fan_on_mcu_3v3_ldo": False,
        },
        "enclosure_and_safety": {
            "enclosure_material": "petg",
            "local_max_temp_c": 52.0,
            "surface_temp_c": 48.0,
            "surface_is_metal": False,
            "burn_guard_declared": False,
            "overtemp_protection": "ntc_mcu_cutoff",
            "temp_sensor_on_heatsink": True,
            "thermal_standoff_declared": True,
            "air_gap_to_plastic_mm": 5.0,
            "sensitive_clearance_mm": 25.0,
            "temp_sensitive_in_exhaust": False,
            "max_continuous_current_a": 1.5,
            "wire_temp_rating_c": 200,
            "dupont_in_high_power": False,
            "input_fuse_or_current_limit": True,
        },
    }


def passive_fixture() -> dict:
    """Same box cooled by natural convection (vertical fins, 1350 mm2 top and bottom vents)."""
    fixture = pass_fixture()
    fixture["airflow"].update({"cooling_mode": "passive", "fin_vertical_for_passive": True, "fin_aligned_with_airflow": False})
    return fixture


def failure_rule_ids(report: dict) -> set:
    ids = set()
    for item in report["failures"]:
        match = RULE_RE.match(item)
        assert match, f"malformed failure string: {item}"
        ids.add(match.group(0))
    return ids


def warning_rule_ids(report: dict) -> set:
    ids = set()
    for item in report["warnings"]:
        match = RULE_RE.match(item)
        assert match, f"malformed warning string: {item}"
        ids.add(match.group(0))
    return ids


def mutate(fixture: dict, path: tuple, value) -> dict:
    """Return a deep copy of ``fixture`` with ``fixture[path[:-1]][path[-1]] = value``."""
    result = copy.deepcopy(fixture)
    target = result
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return result


def drop(fixture: dict, path: tuple) -> dict:
    result = copy.deepcopy(fixture)
    target = result
    for key in path[:-1]:
        target = target[key]
    del target[path[-1]]
    return result


class ThermalGatePassTests(unittest.TestCase):
    def setUp(self) -> None:
        self.report = check_thermal_spec(pass_fixture())

    def test_status_is_pass_and_report_shape(self) -> None:
        self.assertEqual(self.report["status"], "PASS")
        self.assertEqual(self.report["failure_count"], 0, self.report["failures"])
        self.assertEqual(self.report["warnings"], [])
        self.assertEqual(self.report["warning_count"], 0)
        self.assertEqual(set(self.report), {"status", "failure_count", "warning_count", "failures", "warnings", "metrics"})

    def test_all_15_rules_evaluated(self) -> None:
        self.assertEqual(len(RULE_IDS), 15)
        self.assertEqual(
            RULE_IDS,
            (
                "THM-TEMP-01", "THM-TEMP-02", "THM-TEMP-03", "THM-TEMP-04", "THM-TEMP-05",
                "THM-FLOW-01", "THM-FLOW-02", "THM-FLOW-03", "THM-FLOW-04", "THM-FLOW-05",
                "THM-MAT-01", "THM-MAT-02", "THM-MAT-03", "THM-MAT-04", "THM-MAT-05",
            ),
        )
        self.assertEqual(self.report["metrics"]["rules_evaluated"], sorted(RULE_IDS))
        self.assertEqual(self.report["metrics"]["rules_not_evaluated"], [])

    def test_metrics_capture_key_calculations(self) -> None:
        metrics = self.report["metrics"]
        source = metrics["heat_sources"][0]
        self.assertAlmostEqual(metrics["total_heat_w"], 15.0)
        self.assertAlmostEqual(source["r_theta_total_c_per_w"], 3.7)
        self.assertAlmostEqual(source["t_j_c"], 85.5)
        self.assertAlmostEqual(source["t_case_c"], 70.5)
        self.assertAlmostEqual(source["t_j_ratio"], 85.5 / 125.0)
        self.assertAlmostEqual(source["heatsink_r_sa_max_c_per_w"], 55.0 / 15.0 - 0.5, places=4)
        airflow = metrics["airflow"]
        self.assertAlmostEqual(airflow["effective_cfm"], 3.6)
        self.assertAlmostEqual(airflow["delta_t_air_c"], 15.0 / (0.566 * 3.6), places=3)
        self.assertAlmostEqual(airflow["intake_ratio_of_swept"], 1350.0 / FAN_SWEPT_AREA_MM2, places=4)
        enclosure = metrics["enclosure_and_safety"]
        self.assertEqual(enclosure["t_hdt_c"], 70.0)
        self.assertAlmostEqual(enclosure["hdt_margin_c"], 18.0)
        self.assertTrue(enclosure["standoff_rule_applicable"])
        self.assertAlmostEqual(enclosure["heat_source_working_temp_c"], 70.5)

    def test_inclusive_boundaries_stay_green(self) -> None:
        fixture = pass_fixture()
        source = fixture["heat_sources"][0]
        source["heatsink_r_sa_c_per_w"] = 55.0 / 15.0 - 0.5  # T_j = 100 C = 0.80 * T_j_max exactly
        fixture["airflow"].update(
            {
                "intake_net_area_mm2": FAN_SWEPT_AREA_MM2,
                "exhaust_net_area_mm2": FAN_SWEPT_AREA_MM2,
                "fan_clearance_mm": 3.0,
                "grille_hole_max_mm": 6.0,
                "grille_open_area_ratio": 0.55,
            }
        )
        fixture["airflow"]["fan_airflow_cfm"] = 15.0 / (0.566 * 0.6 * 20.0)  # delta_t = 20 C exactly
        fixture["enclosure_and_safety"].update(
            {
                "local_max_temp_c": 55.0,  # HDT margin 15 C
                "surface_temp_c": 60.0,
                "air_gap_to_plastic_mm": 3.0,
                "sensitive_clearance_mm": 20.0,
            }
        )
        source["thermal_expansion_clearance_mm"] = 0.4
        report = check_thermal_spec(fixture)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])

    def test_passive_convection_fixture_is_green(self) -> None:
        report = check_thermal_spec(passive_fixture())
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])
        self.assertEqual(report["metrics"]["rules_evaluated"], sorted(RULE_IDS))
        self.assertAlmostEqual(report["metrics"]["airflow"]["passive_mm2_per_w"], 1350.0 / 15.0)
        self.assertEqual(report["metrics"]["airflow"]["delta_t_air_rule"], "not_applicable_passive")

    def test_warn_bands_do_not_fail(self) -> None:
        fixture = pass_fixture()
        fixture["heat_sources"][0]["t_j_max_c"] = 105.0  # 85.5 / 105 = 0.814
        fixture["airflow"].update(
            {
                "intake_net_area_mm2": 900.0,  # 0.90x swept
                "fan_airflow_cfm": 2.0,  # delta_t = 23.5 C
                "fan_clearance_mm": 2.0,
                "grille_hole_max_mm": 7.0,
                "grille_open_area_ratio": 0.50,
            }
        )
        fixture["enclosure_and_safety"].update({"local_max_temp_c": 58.0, "air_gap_to_plastic_mm": 2.0})
        report = check_thermal_spec(fixture)
        self.assertEqual(report["failure_count"], 0, report["failures"])
        self.assertEqual(report["status"], "WARN")
        self.assertEqual(
            warning_rule_ids(report),
            {"THM-TEMP-01", "THM-FLOW-01", "THM-FLOW-02", "THM-FLOW-03", "THM-FLOW-05", "THM-MAT-01", "THM-MAT-02"},
        )

    def test_burn_guard_downgrades_but_never_silences_hot_surface(self) -> None:
        guarded = mutate(pass_fixture(), ("enclosure_and_safety", "surface_temp_c"), 70.0)
        guarded["enclosure_and_safety"]["burn_guard_declared"] = True
        report = check_thermal_spec(guarded)
        self.assertEqual(report["failure_count"], 0, report["failures"])
        self.assertEqual(report["status"], "WARN")
        self.assertEqual(warning_rule_ids(report), {"THM-TEMP-04"})
        band = mutate(pass_fixture(), ("enclosure_and_safety", "surface_temp_c"), 63.0)
        report = check_thermal_spec(band)
        self.assertEqual(report["status"], "WARN")
        self.assertIn("THM-TEMP-04", warning_rule_ids(report))

    def test_low_power_box_does_not_need_otp_but_is_told(self) -> None:
        fixture = pass_fixture()
        fixture["heat_sources"][0]["power_diss_w"] = 8.0
        fixture["enclosure_and_safety"]["overtemp_protection"] = "none"
        fixture["airflow"]["cooling_mode"] = "passive"
        fixture["airflow"]["fin_vertical_for_passive"] = True
        report = check_thermal_spec(fixture)
        self.assertEqual(report["failure_count"], 0, report["failures"])
        self.assertEqual(report["status"], "WARN")
        self.assertIn("THM-TEMP-05", warning_rule_ids(report))
        self.assertFalse(report["metrics"]["enclosure_and_safety"]["otp_required"])
        fixture["enclosure_and_safety"]["overtemp_protection"] = "thermal_fuse"
        report = check_thermal_spec(fixture)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])

    def test_metal_enclosure_skips_standoff_and_expansion_rules(self) -> None:
        fixture = pass_fixture()
        enclosure = fixture["enclosure_and_safety"]
        enclosure.update({"enclosure_material": "aluminum", "surface_is_metal": True, "surface_temp_c": 48.0})
        del enclosure["thermal_standoff_declared"]
        del enclosure["air_gap_to_plastic_mm"]
        del fixture["heat_sources"][0]["thermal_expansion_clearance_mm"]
        report = check_thermal_spec(fixture)
        self.assertEqual(report["failure_count"], 0, report["failures"])
        self.assertFalse(report["metrics"]["enclosure_and_safety"]["standoff_rule_applicable"])
        self.assertEqual(warning_rule_ids(report), {"THM-MAT-02", "THM-MAT-05"})

    def test_no_heatsink_source_needs_effective_case_to_ambient_resistance(self) -> None:
        fixture = pass_fixture()
        small = {
            "name": "LDO_3V3",
            "power_diss_w": 0.8,
            "t_j_max_c": 125.0,
            "r_theta_jc_c_per_w": 3.0,
            "t_case_max_c": 125.0,
            "heatsink_present": False,
            "heatsink_r_sa_c_per_w": 40.0,
            "tim_type": "none",
            "mechanical_clamp_declared": False,
        }
        fixture["heat_sources"].append(small)
        report = check_thermal_spec(fixture)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])
        self.assertAlmostEqual(report["metrics"]["total_heat_w"], 15.8)
        self.assertAlmostEqual(report["metrics"]["heat_sources"][1]["t_j_c"], 30.0 + 0.8 * 43.0)
        del fixture["heat_sources"][1]["heatsink_r_sa_c_per_w"]
        report = check_thermal_spec(fixture)
        self.assertIn("THM-TEMP-01", failure_rule_ids(report))

    def test_missing_derating_applies_contract_default_with_warning(self) -> None:
        report = check_thermal_spec(drop(pass_fixture(), ("airflow", "airflow_derating")))
        self.assertEqual(report["failure_count"], 0, report["failures"])
        self.assertEqual(report["status"], "WARN")
        self.assertIn("THM-FLOW-02", warning_rule_ids(report))
        self.assertAlmostEqual(report["metrics"]["airflow"]["delta_t_air_c"], 15.0 / (0.566 * 3.6), places=3)


class ThermalGateFailTests(unittest.TestCase):
    CASES = [
        # THM-TEMP-01..05
        ("junction above 85 % derating", ("heat_sources", 0, "t_j_max_c"), 100.0, "THM-TEMP-01"),
        ("heat sink omitted above 2 W", ("heat_sources", 0, "heatsink_present"), False, "THM-TEMP-02"),
        ("heat sink resistance too high", ("heat_sources", 0, "heatsink_r_sa_c_per_w"), 3.5, "THM-TEMP-02"),
        ("dry contact without TIM", ("heat_sources", 0, "tim_type"), "none", "THM-TEMP-03"),
        ("tape-mounted heat sink above 5 W", ("heat_sources", 0, "mechanical_clamp_declared"), False, "THM-TEMP-03"),
        ("plastic surface above 65 C", ("enclosure_and_safety", "surface_temp_c"), 70.0, "THM-TEMP-04"),
        ("no over-temperature protection above 10 W", ("enclosure_and_safety", "overtemp_protection"), "none", "THM-TEMP-05"),
        ("sensor not on heat sink", ("enclosure_and_safety", "temp_sensor_on_heatsink"), False, "THM-TEMP-05"),
        # THM-FLOW-01..05
        ("intake choked below 0.8x", ("airflow", "intake_net_area_mm2"), 800.0, "THM-FLOW-01"),
        ("exhaust choked below 0.8x", ("airflow", "exhaust_net_area_mm2"), 700.0, "THM-FLOW-01"),
        ("exhaust air rise above 30 C", ("airflow", "fan_airflow_cfm"), 1.0, "THM-FLOW-02"),
        ("fan impeller clearance below 1.5 mm", ("airflow", "fan_clearance_mm"), 1.2, "THM-FLOW-03"),
        ("no direct airflow path", ("airflow", "airflow_path_direct"), False, "THM-FLOW-03"),
        ("hot air recirculation short circuit", ("airflow", "recirculation_short_circuit"), True, "THM-FLOW-03"),
        ("fins across the airflow", ("airflow", "fin_aligned_with_airflow"), False, "THM-FLOW-04"),
        ("grille holes above 8 mm", ("airflow", "grille_hole_max_mm"), 9.0, "THM-FLOW-05"),
        ("grille open area below 45 %", ("airflow", "grille_open_area_ratio"), 0.40, "THM-FLOW-05"),
        ("fan on MCU 3.3 V LDO", ("airflow", "fan_on_mcu_3v3_ldo"), True, "THM-FLOW-05"),
        # THM-MAT-01..05
        ("PLA enclosure near the heat source", ("enclosure_and_safety", "enclosure_material"), "pla", "THM-MAT-01"),
        ("enclosure local temperature too close to HDT", ("enclosure_and_safety", "local_max_temp_c"), 62.0, "THM-MAT-01"),
        ("unknown enclosure material", ("enclosure_and_safety", "enclosure_material"), "nylon", "THM-MAT-01"),
        ("hot source fixed directly to plastic", ("enclosure_and_safety", "thermal_standoff_declared"), False, "THM-MAT-02"),
        ("air gap to plastic below 1.5 mm", ("enclosure_and_safety", "air_gap_to_plastic_mm"), 1.2, "THM-MAT-02"),
        ("sensitive part too close to heat source", ("enclosure_and_safety", "sensitive_clearance_mm"), 15.0, "THM-MAT-03"),
        ("battery in the exhaust stream", ("enclosure_and_safety", "temp_sensitive_in_exhaust"), True, "THM-MAT-03"),
        ("80 C wire in the high-power path", ("enclosure_and_safety", "wire_temp_rating_c"), 80, "THM-MAT-04"),
        ("Dupont jumper in the high-power path", ("enclosure_and_safety", "dupont_in_high_power"), True, "THM-MAT-04"),
        ("no expansion clearance for 50 mm heat sink", ("heat_sources", 0, "thermal_expansion_clearance_mm"), 0.2, "THM-MAT-05"),
        ("no input fuse or current limit", ("enclosure_and_safety", "input_fuse_or_current_limit"), False, "THM-MAT-05"),
    ]

    def test_targeted_failures(self) -> None:
        covered = set()
        for name, path, value, rule in self.CASES:
            with self.subTest(case=name):
                report = check_thermal_spec(mutate(pass_fixture(), path, value))
                self.assertEqual(report["status"], "FAIL", report["failures"] + report["warnings"])
                self.assertGreaterEqual(report["failure_count"], 1)
                self.assertEqual(report["failure_count"], len(report["failures"]))
                self.assertIn(rule, failure_rule_ids(report))
                self.assertIn("[FAIL]", " ".join(report["failures"]))
                covered.add(rule)
        self.assertEqual(covered, set(RULE_IDS))

    def test_metal_surface_uses_the_stricter_50_c_touch_limit(self) -> None:
        fixture = pass_fixture()
        fixture["enclosure_and_safety"].update({"surface_is_metal": True, "surface_temp_c": 56.0})
        report = check_thermal_spec(fixture)
        self.assertEqual(report["status"], "FAIL")
        self.assertIn("THM-TEMP-04", failure_rule_ids(report))
        fixture["enclosure_and_safety"]["surface_temp_c"] = 52.0
        report = check_thermal_spec(fixture)
        self.assertEqual(report["failure_count"], 0, report["failures"])
        self.assertIn("THM-TEMP-04", warning_rule_ids(report))
        self.assertEqual(report["metrics"]["enclosure_and_safety"]["surface_limit_c"], 50.0)

    def test_passive_specific_failures(self) -> None:
        choked = passive_fixture()
        choked["airflow"].update({"intake_net_area_mm2": 200.0, "exhaust_net_area_mm2": 200.0})  # 13.3 mm2/W
        report = check_thermal_spec(choked)
        self.assertIn("THM-FLOW-01", failure_rule_ids(report))
        self.assertEqual(report["status"], "FAIL")
        horizontal = mutate(passive_fixture(), ("airflow", "fin_vertical_for_passive"), False)
        report = check_thermal_spec(horizontal)
        self.assertIn("THM-FLOW-04", failure_rule_ids(report))
        self.assertEqual(report["status"], "FAIL")

    def test_wire_rating_mandatory_above_2_a_even_in_a_cool_box(self) -> None:
        fixture = pass_fixture()
        fixture["enclosure_and_safety"].update({"local_max_temp_c": 40.0, "max_continuous_current_a": 3.0, "wire_temp_rating_c": 80})
        report = check_thermal_spec(fixture)
        self.assertIn("THM-MAT-04", failure_rule_ids(report))
        fixture["enclosure_and_safety"].update({"max_continuous_current_a": 1.0})  # cool box, low current -> WARN only
        report = check_thermal_spec(fixture)
        self.assertEqual(report["failure_count"], 0, report["failures"])
        self.assertIn("THM-MAT-04", warning_rule_ids(report))

    MISSING = [
        ("ambient_temp_c", ("ambient_temp_c",), "THM-TEMP-01"),
        ("power_diss_w", ("heat_sources", 0, "power_diss_w"), "THM-TEMP-01"),
        ("t_j_max_c", ("heat_sources", 0, "t_j_max_c"), "THM-TEMP-01"),
        ("r_theta_jc_c_per_w", ("heat_sources", 0, "r_theta_jc_c_per_w"), "THM-TEMP-01"),
        ("heatsink_present", ("heat_sources", 0, "heatsink_present"), "THM-TEMP-02"),
        ("heatsink_r_sa_c_per_w", ("heat_sources", 0, "heatsink_r_sa_c_per_w"), "THM-TEMP-02"),
        ("t_case_max_c", ("heat_sources", 0, "t_case_max_c"), "THM-TEMP-02"),
        ("tim_type", ("heat_sources", 0, "tim_type"), "THM-TEMP-03"),
        ("mechanical_clamp_declared", ("heat_sources", 0, "mechanical_clamp_declared"), "THM-TEMP-03"),
        ("surface_temp_c", ("enclosure_and_safety", "surface_temp_c"), "THM-TEMP-04"),
        ("surface_is_metal", ("enclosure_and_safety", "surface_is_metal"), "THM-TEMP-04"),
        ("overtemp_protection", ("enclosure_and_safety", "overtemp_protection"), "THM-TEMP-05"),
        ("temp_sensor_on_heatsink", ("enclosure_and_safety", "temp_sensor_on_heatsink"), "THM-TEMP-05"),
        ("cooling_mode", ("airflow", "cooling_mode"), "THM-FLOW-01"),
        ("fan_swept_area_mm2", ("airflow", "fan_swept_area_mm2"), "THM-FLOW-01"),
        ("intake_net_area_mm2", ("airflow", "intake_net_area_mm2"), "THM-FLOW-01"),
        ("exhaust_net_area_mm2", ("airflow", "exhaust_net_area_mm2"), "THM-FLOW-01"),
        ("fan_airflow_cfm", ("airflow", "fan_airflow_cfm"), "THM-FLOW-02"),
        ("fan_clearance_mm", ("airflow", "fan_clearance_mm"), "THM-FLOW-03"),
        ("airflow_path_direct", ("airflow", "airflow_path_direct"), "THM-FLOW-03"),
        ("recirculation_short_circuit", ("airflow", "recirculation_short_circuit"), "THM-FLOW-03"),
        ("fin_aligned_with_airflow", ("airflow", "fin_aligned_with_airflow"), "THM-FLOW-04"),
        ("grille_hole_max_mm", ("airflow", "grille_hole_max_mm"), "THM-FLOW-05"),
        ("grille_open_area_ratio", ("airflow", "grille_open_area_ratio"), "THM-FLOW-05"),
        ("fan_on_mcu_3v3_ldo", ("airflow", "fan_on_mcu_3v3_ldo"), "THM-FLOW-05"),
        ("enclosure_material", ("enclosure_and_safety", "enclosure_material"), "THM-MAT-01"),
        ("local_max_temp_c", ("enclosure_and_safety", "local_max_temp_c"), "THM-MAT-01"),
        ("thermal_standoff_declared", ("enclosure_and_safety", "thermal_standoff_declared"), "THM-MAT-02"),
        ("air_gap_to_plastic_mm", ("enclosure_and_safety", "air_gap_to_plastic_mm"), "THM-MAT-02"),
        ("sensitive_clearance_mm", ("enclosure_and_safety", "sensitive_clearance_mm"), "THM-MAT-03"),
        ("temp_sensitive_in_exhaust", ("enclosure_and_safety", "temp_sensitive_in_exhaust"), "THM-MAT-03"),
        ("max_continuous_current_a", ("enclosure_and_safety", "max_continuous_current_a"), "THM-MAT-04"),
        ("wire_temp_rating_c", ("enclosure_and_safety", "wire_temp_rating_c"), "THM-MAT-04"),
        ("dupont_in_high_power", ("enclosure_and_safety", "dupont_in_high_power"), "THM-MAT-04"),
        ("heatsink_length_mm", ("heat_sources", 0, "heatsink_length_mm"), "THM-MAT-05"),
        ("thermal_expansion_clearance_mm", ("heat_sources", 0, "thermal_expansion_clearance_mm"), "THM-MAT-05"),
        ("input_fuse_or_current_limit", ("enclosure_and_safety", "input_fuse_or_current_limit"), "THM-MAT-05"),
    ]

    def test_missing_key_fields_never_pass_silently(self) -> None:
        covered = set()
        for name, path, rule in self.MISSING:
            with self.subTest(field=name):
                report = check_thermal_spec(drop(pass_fixture(), path))
                self.assertEqual(report["status"], "FAIL", report["failures"])
                self.assertIn(rule, failure_rule_ids(report))
                self.assertIn("[FAIL] [E1_datasheet]", " ".join(report["failures"]))
                covered.add(rule)
        self.assertEqual(covered, set(RULE_IDS))

    def test_missing_sections_and_wrong_types_fail(self) -> None:
        for key, rule in (("heat_sources", "THM-TEMP-01"), ("airflow", "THM-FLOW-01"), ("enclosure_and_safety", "THM-MAT-01")):
            with self.subTest(section=key):
                report = check_thermal_spec(drop(pass_fixture(), (key,)))
                self.assertIn(rule, failure_rule_ids(report))
                self.assertEqual(report["status"], "FAIL")
        empty = pass_fixture()
        empty["heat_sources"] = []
        self.assertIn("THM-TEMP-01", failure_rule_ids(check_thermal_spec(empty)))
        self.assertEqual(check_thermal_spec([])["status"], "FAIL")
        self.assertEqual(check_thermal_spec("nope")["status"], "FAIL")
        self.assertEqual(check_thermal_spec({})["status"], "FAIL")
        self.assertIn("THM-TEMP-01", failure_rule_ids(check_thermal_spec({"heat_sources": ["COB"]})))

    def test_non_numeric_and_non_boolean_values_fail(self) -> None:
        for name, path, value, rule in (
            ("string power", ("heat_sources", 0, "power_diss_w"), "15 W", "THM-TEMP-01"),
            ("string boolean", ("airflow", "airflow_path_direct"), "yes", "THM-FLOW-03"),
            ("infinite temperature", ("enclosure_and_safety", "surface_temp_c"), float("inf"), "THM-TEMP-04"),
            ("negative clearance", ("airflow", "fan_clearance_mm"), -1.0, "THM-FLOW-03"),
            ("derating above 1", ("airflow", "airflow_derating"), 1.5, "THM-FLOW-02"),
            ("open area ratio above 1", ("airflow", "grille_open_area_ratio"), 1.2, "THM-FLOW-05"),
        ):
            with self.subTest(case=name):
                report = check_thermal_spec(mutate(pass_fixture(), path, value))
                self.assertIn(rule, failure_rule_ids(report))


class ThermalGateCliTests(unittest.TestCase):
    def _run(self, args: list) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(GATE_PATH)] + args, capture_output=True, text=True)

    def test_cli_pass_writes_report_and_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "thermal-spec.json"
            out_path = Path(tmp) / "report.json"
            spec_path.write_text(json.dumps(pass_fixture()), encoding="utf-8")
            proc = self._run([str(spec_path), "--out", str(out_path)])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["status"], "PASS")
            on_disk = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(on_disk["status"], "PASS")
            self.assertEqual(on_disk["failure_count"], 0)

    def test_cli_fail_exits_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "thermal-spec.json"
            spec_path.write_text(json.dumps(mutate(pass_fixture(), ("heat_sources", 0, "tim_type"), "none")), encoding="utf-8")
            proc = self._run([str(spec_path)])
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(json.loads(proc.stdout)["status"], "FAIL")

    def test_cli_warn_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "thermal-spec.json"
            spec_path.write_text(json.dumps(drop(pass_fixture(), ("airflow", "airflow_derating"))), encoding="utf-8")
            proc = self._run([str(spec_path)])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["status"], "WARN")

    def test_cli_malformed_and_missing_input_exit_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            self.assertEqual(self._run([str(bad)]).returncode, 1)
            self.assertEqual(self._run([str(Path(tmp) / "missing.json")]).returncode, 1)


class ThermalPrimitivesTests(unittest.TestCase):
    def test_heatsink_budget_defaults_meet_temp_01_and_02(self) -> None:
        spec = thermal_primitives.heatsink_thermal_budget_spec()
        self.assertAlmostEqual(spec["t_j_c"], 85.5)
        self.assertAlmostEqual(spec["t_case_c"], 70.5)
        self.assertAlmostEqual(spec["heatsink_r_sa_max_c_per_w"], 55.0 / 15.0 - 0.5, places=3)
        self.assertAlmostEqual(spec["max_power_at_80pct_tj_w"], 70.0 / 3.7, places=3)
        self.assertEqual(spec["rule_checks"]["THM-TEMP-01"]["status"], "PASS")
        self.assertEqual(spec["rule_checks"]["THM-TEMP-02"]["status"], "PASS")
        self.assertEqual(spec["status"], "PASS")
        source = spec["gate_fields"]["heat_sources"][0]
        for key in ("power_diss_w", "t_j_max_c", "t_case_max_c", "r_theta_jc_c_per_w", "r_theta_cs_c_per_w", "heatsink_present", "heatsink_r_sa_c_per_w", "tim_type", "mechanical_clamp_declared"):
            self.assertIn(key, source)
        self.assertAlmostEqual(spec["gate_fields"]["ambient_temp_c"], 30.0)

    def test_heatsink_budget_bands(self) -> None:
        hot = thermal_primitives.heatsink_thermal_budget_spec(heatsink_r_sa=4.0)
        self.assertEqual(hot["rule_checks"]["THM-TEMP-01"]["status"], "FAIL")
        self.assertEqual(hot["rule_checks"]["THM-TEMP-02"]["status"], "FAIL")
        self.assertEqual(hot["status"], "FAIL")
        warn = thermal_primitives.heatsink_thermal_budget_spec(t_j_max_c=103.0)  # 85.5 / 103 = 0.830
        self.assertEqual(warn["rule_checks"]["THM-TEMP-01"]["status"], "WARN")
        self.assertEqual(warn["rule_checks"]["THM-TEMP-02"]["status"], "PASS")
        small = thermal_primitives.heatsink_thermal_budget_spec(power_diss_w=1.5, heatsink_r_sa=12.0)
        self.assertEqual(small["rule_checks"]["THM-TEMP-02"]["status"], "PASS")
        self.assertTrue(small["rule_checks"]["THM-TEMP-02"]["notes"])
        with self.assertRaises(ValueError):
            thermal_primitives.heatsink_thermal_budget_spec(power_diss_w=0.0)
        with self.assertRaises(ValueError):
            thermal_primitives.heatsink_thermal_budget_spec(t_case_max_c=20.0)

    def test_fan_duct_vent_default_meets_flow_01_and_05(self) -> None:
        spec = thermal_primitives.fan_duct_vent_spec()
        self.assertAlmostEqual(spec["swept_area_mm2"], math.pi / 4.0 * (40.0 ** 2 - 18.0 ** 2))
        self.assertGreaterEqual(spec["net_open_area_mm2"], spec["required_net_area_mm2"])
        self.assertAlmostEqual(spec["required_net_area_mm2"], spec["swept_area_mm2"] * 1.2, places=3)
        self.assertGreaterEqual(spec["open_area_ratio"], 0.55)
        self.assertLessEqual(spec["hole_dia_mm"], 6.0)
        self.assertEqual(spec["rule_checks"]["THM-FLOW-01"]["status"], "PASS")
        self.assertEqual(spec["rule_checks"]["THM-FLOW-05"]["status"], "PASS")
        self.assertEqual(spec["status"], "PASS")
        self.assertAlmostEqual(spec["web_mm"], 1.1)
        self.assertAlmostEqual(spec["fan_cutout_mm"], 40.3)
        self.assertAlmostEqual(spec["panel_side_mm"], spec["aperture_side_mm"] + 3.0)
        self.assertLessEqual(spec["panel_side_mm"], 2.0 * spec["fan_size_mm"])

    def test_fan_duct_vent_geometry_is_consistent(self) -> None:
        spec = thermal_primitives.fan_duct_vent_spec()
        half = spec["aperture_side_mm"] / 2.0
        radius = spec["hole_dia_mm"] / 2.0
        full_area = math.pi * radius * radius
        self.assertEqual(spec["hole_count"], len(spec["hole_positions_mm"]))
        self.assertAlmostEqual(spec["net_open_area_mm2"], sum(hole["open_area_mm2"] for hole in spec["hole_positions_mm"]), places=2)
        self.assertAlmostEqual(spec["open_area_ratio"], spec["net_open_area_mm2"] / spec["aperture_side_mm"] ** 2, places=3)
        for hole in spec["hole_positions_mm"]:
            self.assertLessEqual(abs(hole["x"]), half + 1e-9)
            self.assertLessEqual(abs(hole["y"]), half + 1e-9)
            self.assertLessEqual(hole["open_area_mm2"], full_area + 1e-6)
            if not hole["clipped_by_rim"]:
                self.assertLessEqual(abs(hole["x"]) + radius, half + 1e-6)
                self.assertAlmostEqual(hole["open_area_mm2"], full_area, places=2)
        # Clipped holes always sit on the aperture boundary.
        self.assertTrue(all(abs(hole["x"]) + radius > half - 1e-6 or abs(hole["y"]) + radius > half - 1e-6 for hole in spec["hole_positions_mm"] if hole["clipped_by_rim"]))
        self.assertAlmostEqual(spec["ideal_open_area_ratio"], full_area / (spec["pitch_mm"] * spec["row_pitch_mm"]), places=4)
        self.assertGreater(spec["open_area_ratio"], 0.0)
        self.assertLess(spec["open_area_ratio"], spec["ideal_open_area_ratio"])

    def test_fan_duct_vent_rejects_finger_traps_and_dense_grilles(self) -> None:
        wide = thermal_primitives.fan_duct_vent_spec(hole_dia_mm=9.0, pitch_mm=10.5)
        self.assertEqual(wide["rule_checks"]["THM-FLOW-05"]["status"], "FAIL")
        self.assertEqual(wide["status"], "FAIL")
        dense = thermal_primitives.fan_duct_vent_spec(hole_dia_mm=4.5, pitch_mm=9.0)
        self.assertLess(dense["ideal_open_area_ratio"], 0.45)
        self.assertEqual(dense["rule_checks"]["THM-FLOW-05"]["status"], "FAIL")
        band = thermal_primitives.fan_duct_vent_spec(hole_dia_mm=7.0, pitch_mm=8.2)
        self.assertEqual(band["rule_checks"]["THM-FLOW-05"]["status"], "WARN")
        small = thermal_primitives.fan_duct_vent_spec(fan_size_mm=30.0, hub_dia_mm=12.0)
        self.assertAlmostEqual(small["swept_area_mm2"], math.pi / 4.0 * (900.0 - 144.0))
        self.assertEqual(small["rule_checks"]["THM-FLOW-01"]["status"], "PASS")
        with self.assertRaises(ValueError):
            thermal_primitives.fan_duct_vent_spec(pitch_mm=4.0, hole_dia_mm=4.5)
        with self.assertRaises(ValueError):
            thermal_primitives.fan_duct_vent_spec(hub_dia_mm=40.0)
        with self.assertRaises(ValueError):
            thermal_primitives.fan_duct_vent_spec(fan_size_mm=-1)

    def test_forced_airflow_rise(self) -> None:
        spec = thermal_primitives.forced_airflow_rise_spec()
        self.assertAlmostEqual(spec["effective_cfm"], 3.6)
        self.assertAlmostEqual(spec["delta_t_air_c"], 16.0 / (0.566 * 3.6), places=3)
        self.assertAlmostEqual(spec["min_rated_cfm_for_20c_rise"], 16.0 / (0.566 * 20.0 * 0.6), places=3)
        self.assertEqual(spec["rule_checks"]["THM-FLOW-02"]["status"], "PASS")
        self.assertEqual(spec["gate_fields"]["airflow"], {"fan_airflow_cfm": 6.0, "airflow_derating": 0.6})
        weak = thermal_primitives.forced_airflow_rise_spec(fan_airflow_cfm=1.0)
        self.assertEqual(weak["rule_checks"]["THM-FLOW-02"]["status"], "FAIL")
        band = thermal_primitives.forced_airflow_rise_spec(fan_airflow_cfm=2.0)
        self.assertEqual(band["rule_checks"]["THM-FLOW-02"]["status"], "WARN")
        self.assertEqual(band["status"], "WARN")
        with self.assertRaises(ValueError):
            thermal_primitives.forced_airflow_rise_spec(airflow_derating=1.5)
        with self.assertRaises(ValueError):
            thermal_primitives.forced_airflow_rise_spec(fan_airflow_cfm=0.0)

    def test_thermal_standoff_default_and_material_bands(self) -> None:
        spec = thermal_primitives.thermal_standoff_spec()
        self.assertEqual(spec["t_hdt_c"], 70.0)
        self.assertAlmostEqual(spec["plastic_temp_c"], 30.0 + 45.0 * 5.2 / 15.2, places=3)
        self.assertAlmostEqual(spec["hdt_margin_c"], 70.0 - spec["plastic_temp_c"])
        self.assertEqual(spec["rule_checks"]["THM-MAT-01"]["status"], "PASS")
        self.assertEqual(spec["rule_checks"]["THM-MAT-02"]["status"], "PASS")
        self.assertEqual(spec["rule_checks"]["THM-MAT-05"]["status"], "PASS")
        self.assertEqual(spec["status"], "PASS")
        self.assertAlmostEqual(spec["recommended_standoff_height_mm"], 3.0)
        self.assertAlmostEqual(spec["heatsink_expansion_mm"], 23e-6 * 50.0 * 45.0, places=4)
        self.assertAlmostEqual(spec["recommended_expansion_clearance_mm"], 0.4)
        pla = thermal_primitives.thermal_standoff_spec(enclosure_material="pla")
        self.assertEqual(pla["rule_checks"]["THM-MAT-01"]["status"], "FAIL")
        self.assertAlmostEqual(pla["recommended_standoff_height_mm"], 9.1)
        self.assertEqual(pla["status"], "FAIL")
        short = thermal_primitives.thermal_standoff_spec(standoff_height_mm=2.0)
        self.assertEqual(short["rule_checks"]["THM-MAT-01"]["status"], "WARN")
        self.assertEqual(short["rule_checks"]["THM-MAT-02"]["status"], "WARN")
        self.assertEqual(short["status"], "WARN")
        direct = thermal_primitives.thermal_standoff_spec(standoff_height_mm=0.0)
        self.assertEqual(direct["rule_checks"]["THM-MAT-02"]["status"], "FAIL")
        self.assertAlmostEqual(direct["plastic_temp_c"], 75.0)
        tall = thermal_primitives.thermal_standoff_spec(standoff_height_mm=12.0)
        self.assertEqual(tall["status"], "PASS")
        self.assertLess(tall["plastic_temp_c"], spec["plastic_temp_c"])

    def test_thermal_standoff_exemptions_and_expansion(self) -> None:
        metal = thermal_primitives.thermal_standoff_spec(enclosure_material="aluminum")
        self.assertFalse(metal["rule_checks"]["THM-MAT-02"]["applicable"])
        self.assertFalse(metal["rule_checks"]["THM-MAT-05"]["applicable"])
        self.assertEqual(metal["status"], "PASS")
        cool = thermal_primitives.thermal_standoff_spec(heat_source_temp_c=55.0)
        self.assertFalse(cool["rule_checks"]["THM-MAT-02"]["applicable"])
        short_sink = thermal_primitives.thermal_standoff_spec(heatsink_length_mm=30.0)
        self.assertFalse(short_sink["rule_checks"]["THM-MAT-05"]["applicable"])
        long_sink = thermal_primitives.thermal_standoff_spec(heatsink_length_mm=200.0, heat_source_temp_c=95.0)
        self.assertAlmostEqual(long_sink["heatsink_expansion_mm"], 23e-6 * 200.0 * 65.0, places=4)
        self.assertAlmostEqual(long_sink["recommended_expansion_clearance_mm"], 0.9)
        self.assertGreaterEqual(long_sink["recommended_expansion_clearance_mm"], long_sink["heatsink_expansion_mm"] * 3.0)
        with self.assertRaises(ValueError):
            thermal_primitives.thermal_standoff_spec(enclosure_material="nylon")
        with self.assertRaises(ValueError):
            thermal_primitives.thermal_standoff_spec(standoff_height_mm=-1.0)
        with self.assertRaises(ValueError):
            thermal_primitives.thermal_standoff_spec(heat_source_temp_c=20.0)

    def test_primitives_round_trip_into_gate(self) -> None:
        budget = thermal_primitives.heatsink_thermal_budget_spec()
        vent = thermal_primitives.fan_duct_vent_spec()
        rise = thermal_primitives.forced_airflow_rise_spec()
        standoff = thermal_primitives.thermal_standoff_spec()
        fixture = pass_fixture()
        fixture["ambient_temp_c"] = budget["gate_fields"]["ambient_temp_c"]
        fixture["heat_sources"] = copy.deepcopy(budget["gate_fields"]["heat_sources"])
        fixture["airflow"].update(vent["gate_fields"]["airflow"])
        fixture["airflow"].update(rise["gate_fields"]["airflow"])
        fixture["enclosure_and_safety"].update(standoff["gate_fields"]["enclosure_and_safety"])
        fixture["heat_sources"][0].update(standoff["gate_fields"]["heat_sources"][0])
        report = check_thermal_spec(fixture)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])
        self.assertEqual(report["metrics"]["rules_evaluated"], sorted(RULE_IDS))
        self.assertAlmostEqual(report["metrics"]["airflow"]["delta_t_air_c"], 15.0 / (0.566 * rise["effective_cfm"]), places=3)
        self.assertAlmostEqual(report["metrics"]["airflow"]["intake_ratio_of_swept"], vent["net_open_area_mm2"] / vent["swept_area_mm2"], places=4)
        self.assertAlmostEqual(report["metrics"]["enclosure_and_safety"]["hdt_margin_c"], standoff["hdt_margin_c"], places=3)
        # A budget that fails its own rule check also fails inside the gate.
        hot = thermal_primitives.heatsink_thermal_budget_spec(heatsink_r_sa=4.0)
        fixture["heat_sources"] = copy.deepcopy(hot["gate_fields"]["heat_sources"])
        report = check_thermal_spec(fixture)
        self.assertIn("THM-TEMP-01", failure_rule_ids(report))
        self.assertIn("THM-TEMP-02", failure_rule_ids(report))
        # PLA stand-off recipe carries its HDT failure into the gate.
        pla = thermal_primitives.thermal_standoff_spec(enclosure_material="pla")
        fixture["enclosure_and_safety"].update(pla["gate_fields"]["enclosure_and_safety"])
        report = check_thermal_spec(fixture)
        self.assertIn("THM-MAT-01", failure_rule_ids(report))


if __name__ == "__main__":
    unittest.main(verbosity=2)
