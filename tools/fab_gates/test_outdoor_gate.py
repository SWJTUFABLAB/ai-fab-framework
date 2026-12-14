#!/usr/bin/env python3
"""Standard-library unit tests and deterministic fixtures for outdoor_gate.py."""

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

import outdoor_gate  # noqa: E402
from outdoor_gate import RULE_IDS, check_outdoor_spec  # noqa: E402


def _load_primitives():
    candidates = [
        HERE / "outdoor_primitives.py",  # staging hand-off directory
        HERE.parent / "fab_cad" / "outdoor_primitives.py",  # merged tools/fab_gates layout
    ]
    for candidate in candidates:
        if candidate.is_file():
            spec = importlib.util.spec_from_file_location("outdoor_primitives", candidate)
            if spec is None or spec.loader is None:
                break
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise RuntimeError("Cannot locate outdoor_primitives.py in staging or merged repository layout")


P = _load_primitives()
GATE_PATH = HERE / "outdoor_gate.py"
RULE_RE = re.compile(r"ENV-(?:SEAL|DRIP|MAT)-\d{2}")


def pass_fixture() -> dict:
    """Fresh, fully green solar outdoor weather node (XIAO ESP32C3 + SHT40).

    ASA 250 cm3 box, 2.0 mm silicone O-ring in a 1.50 x 2.79 mm groove, 6x M3
    SS304 screws at 40 mm, M12 ePTFE vent, PG7 gland for a 4.8 mm round UV-rated
    cable entering from the bottom through a 25 mm drip loop, 45 deg Stevenson
    louver shield with a 4 mm drained / meshed floor, 25 deg 6V panel on a
    200 mm mast with Li-ion charge protection.  Sections are built from the
    primitives' gate_fields so the fixture and the CAD helpers stay in sync.
    """
    seal = P.oring_groove_spec()["gate_fields"]
    gland = P.cable_gland_and_drip_spec()["gate_fields"]
    louver = P.stevenson_louver_spec()["gate_fields"]
    mount = P.solar_tilt_mount_spec()["gate_fields"]
    return {
        "seals": [dict(seal, name="lid_oring_2mm")],
        "enclosure": {
            "enclosure_volume_cm3": 250.0,
            "breather_vent_present": True,
            "enclosure_material": "asa",
            "enclosure_color_tone": "light",
            "solar_exposed_max_c": 70.0,
            "dark_color_solar_heating_mitigated": True,
            "fastener_material": "ss304",
            "galvanic_isolation_declared": True,
            "cable_uv_rated": True,
            **gland,
            "ground_clearance_mm": mount["ground_clearance_mm"],
        },
        "weather_shield": {
            **louver,
            "drain_hole_present": True,
            "drain_hole_dia_mm": 4.0,
            "insect_mesh_declared": True,
            "sensor_in_radiation_shield": True,
            "conformal_coating_or_potting": True,
        },
        "solar_power": {
            "has_solar_panel": True,
            "solar_tilt_deg": mount["solar_tilt_deg"],
            "has_battery": True,
            "reverse_current_blocking": True,
            "temp_charge_protection_declared": True,
        },
    }


def _mutate(section: str, key: str, value) -> callable:
    def apply(spec: dict) -> None:
        spec[section][key] = value
    return apply


def _mutate_seal(key: str, value) -> callable:
    def apply(spec: dict) -> None:
        spec["seals"][0][key] = value
    return apply


def _remove(section: str, key: str) -> callable:
    def apply(spec: dict) -> None:
        spec[section].pop(key, None)
    return apply


def _remove_seal(key: str) -> callable:
    def apply(spec: dict) -> None:
        spec["seals"][0].pop(key, None)
    return apply


def _unset_color_tone_and_mitigation(spec: dict) -> None:
    spec["enclosure"].pop("enclosure_color_tone", None)
    spec["enclosure"]["dark_color_solar_heating_mitigated"] = False


def _remove_section(section: str) -> callable:
    def apply(spec: dict) -> None:
        spec.pop(section, None)
    return apply


# (rule id, mutation, expected worst status)
TARGETED_FAILURES = [
    ("ENV-SEAL-01", _mutate_seal("groove_depth_mm", 1.9), "FAIL"),      # 5 % compression
    ("ENV-SEAL-02", _mutate_seal("groove_width_mm", 1.7), "FAIL"),      # fill > 90 %
    ("ENV-SEAL-03", _mutate_seal("bolt_spacing_mm", 65.0), "FAIL"),     # flange bows
    ("ENV-SEAL-03", _mutate_seal("flange_wall_mm", 2.0), "FAIL"),       # flange deforms
    ("ENV-SEAL-04", _mutate("enclosure", "cable_gland_present", False), "FAIL"),
    ("ENV-SEAL-04", _mutate("enclosure", "cable_od_mm", 7.2), "FAIL"),  # outside gland range
    ("ENV-SEAL-04", _mutate("enclosure", "round_jacket_cable", False), "FAIL"),
    ("ENV-SEAL-05", _mutate("enclosure", "breather_vent_present", False), "FAIL"),
    ("ENV-DRIP-01", _mutate("weather_shield", "louver_angle_deg", 25.0), "FAIL"),
    ("ENV-DRIP-01", _mutate("weather_shield", "louver_overlap_mm", -1.0), "FAIL"),
    ("ENV-DRIP-02", _mutate("weather_shield", "drain_hole_present", False), "FAIL"),
    ("ENV-DRIP-02", _mutate("weather_shield", "drain_hole_dia_mm", 1.5), "FAIL"),
    ("ENV-DRIP-02", _mutate("weather_shield", "insect_mesh_declared", False), "FAIL"),
    ("ENV-DRIP-03", _mutate("enclosure", "cable_entry_orientation", "top"), "FAIL"),
    ("ENV-DRIP-03", _mutate("enclosure", "drip_loop_declared", False), "FAIL"),
    ("ENV-DRIP-03", _mutate("enclosure", "drip_loop_drop_mm", 12.0), "FAIL"),
    ("ENV-DRIP-04", _mutate("enclosure", "ground_clearance_mm", 30.0), "FAIL"),
    ("ENV-DRIP-04", _mutate("solar_power", "solar_tilt_deg", 5.0), "FAIL"),
    ("ENV-DRIP-05", _mutate("weather_shield", "sensor_in_radiation_shield", False), "FAIL"),
    ("ENV-DRIP-05", _mutate("weather_shield", "conformal_coating_or_potting", False), "FAIL"),
    ("ENV-MAT-01", _mutate("enclosure", "enclosure_material", "pla"), "FAIL"),
    ("ENV-MAT-02", _mutate("enclosure", "solar_exposed_max_c", 88.0), "FAIL"),  # ASA margin 7 C
    ("ENV-MAT-02", _unset_color_tone_and_mitigation, "FAIL"),
    ("ENV-MAT-03", _mutate("enclosure", "fastener_material", "carbon_steel"), "FAIL"),
    ("ENV-MAT-03", _mutate("enclosure", "galvanic_isolation_declared", False), "FAIL"),
    ("ENV-MAT-04", _mutate("enclosure", "cable_uv_rated", False), "FAIL"),
    ("ENV-MAT-04", _mutate_seal("seal_material", "natural_rubber"), "FAIL"),
    ("ENV-MAT-05", _mutate("solar_power", "reverse_current_blocking", False), "FAIL"),
    ("ENV-MAT-05", _mutate("solar_power", "temp_charge_protection_declared", False), "FAIL"),
]

MISSING_KEY_FIELDS = [
    _remove_section("seals"), _remove_section("enclosure"), _remove_section("weather_shield"), _remove_section("solar_power"),
    _remove_seal("cord_dia_mm"), _remove_seal("groove_depth_mm"), _remove_seal("groove_width_mm"),
    _remove_seal("seal_material"), _remove_seal("bolt_spacing_mm"), _remove_seal("flange_wall_mm"),
    _remove("enclosure", "enclosure_volume_cm3"), _remove("enclosure", "breather_vent_present"),
    _remove("enclosure", "enclosure_material"), _remove("enclosure", "solar_exposed_max_c"),
    _remove("enclosure", "dark_color_solar_heating_mitigated"), _remove("enclosure", "cable_gland_present"),
    _remove("enclosure", "cable_od_mm"), _remove("enclosure", "gland_min_od_mm"), _remove("enclosure", "gland_max_od_mm"),
    _remove("enclosure", "round_jacket_cable"), _remove("enclosure", "cable_uv_rated"),
    _remove("enclosure", "cable_entry_orientation"), _remove("enclosure", "drip_loop_declared"),
    _remove("enclosure", "drip_loop_drop_mm"), _remove("enclosure", "ground_clearance_mm"),
    _remove("enclosure", "fastener_material"), _remove("enclosure", "galvanic_isolation_declared"),
    _remove("weather_shield", "louver_angle_deg"), _remove("weather_shield", "louver_overlap_mm"),
    _remove("weather_shield", "drain_hole_present"), _remove("weather_shield", "drain_hole_dia_mm"),
    _remove("weather_shield", "insect_mesh_declared"), _remove("weather_shield", "sensor_in_radiation_shield"),
    _remove("weather_shield", "conformal_coating_or_potting"),
    _remove("solar_power", "has_solar_panel"), _remove("solar_power", "solar_tilt_deg"),
    _remove("solar_power", "has_battery"), _remove("solar_power", "reverse_current_blocking"),
    _remove("solar_power", "temp_charge_protection_declared"),
]


def _rule_lines(report: dict, rule: str, kind: str = "failures") -> list:
    return [line for line in report[kind] if line.startswith(rule + " ")]


class PassFixtureTests(unittest.TestCase):
    def test_status_is_pass_and_report_shape(self) -> None:
        report = check_outdoor_spec(pass_fixture())
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["failure_count"], 0)
        self.assertEqual(report["warning_count"], 0)
        self.assertEqual(set(report), {"status", "failure_count", "warning_count", "failures", "warnings", "metrics"})
        json.dumps(report)  # must be plain JSON

    def test_all_15_rules_evaluated_green(self) -> None:
        report = check_outdoor_spec(pass_fixture())
        self.assertEqual(set(report["metrics"]["rules_evaluated"]), set(RULE_IDS))
        self.assertEqual(report["metrics"]["rules_not_evaluated"], [])
        self.assertEqual(set(report["metrics"]["rule_status"]), set(RULE_IDS))
        self.assertEqual(set(report["metrics"]["rule_status"].values()), {"PASS"})

    def test_metrics_capture_key_calculations(self) -> None:
        metrics = check_outdoor_spec(pass_fixture())["metrics"]
        seal = metrics["seals"][0]
        self.assertAlmostEqual(seal["compression_pct"], 25.0, places=2)
        self.assertTrue(60.0 <= seal["fill_pct"] <= 85.0)
        self.assertEqual(metrics["enclosure"]["t_hdt_c"], 95.0)
        self.assertAlmostEqual(metrics["enclosure"]["hdt_margin_c"], 25.0, places=3)
        self.assertTrue(metrics["enclosure"]["breather_vent_required"])
        self.assertGreaterEqual(metrics["enclosure"]["cable_clamp_margin_mm"], 0.0)

    def test_inclusive_boundaries_stay_green(self) -> None:
        spec = pass_fixture()
        spec["seals"][0].update({"groove_depth_mm": 1.7, "groove_width_mm": 3.6960 / 1.7})  # 15 % / 85 % fill
        spec["enclosure"].update({"enclosure_volume_cm3": 100.0, "solar_exposed_max_c": 80.0, "ground_clearance_mm": 150.0})
        spec["weather_shield"].update({"louver_angle_deg": 35.0, "louver_overlap_mm": 2.0, "drain_hole_dia_mm": 3.0})
        spec["solar_power"]["solar_tilt_deg"] = 15.0
        report = check_outdoor_spec(spec)
        self.assertEqual(report["status"], "PASS", report["warnings"] + report["failures"])
        spec["seals"][0].update({"groove_depth_mm": 1.4, "groove_width_mm": 3.6960 / 1.4})  # 30 % / 85 %
        spec["weather_shield"].update({"louver_angle_deg": 55.0, "drain_hole_dia_mm": 6.0})
        spec["enclosure"]["solar_exposed_max_c"] = 80.0
        report = check_outdoor_spec(spec)
        self.assertEqual(report["status"], "PASS", report["warnings"] + report["failures"])

    def test_seal_matches_track_a_reference_groove(self) -> None:
        """Track A card: 2.0 mm cord, groove 1.50 x 2.60 mm -> 25 % / ~80.6 % fill."""
        spec = pass_fixture()
        spec["seals"][0].update({"groove_depth_mm": 1.50, "groove_width_mm": 2.60})
        report = check_outdoor_spec(spec)
        self.assertEqual(report["status"], "PASS")
        self.assertAlmostEqual(report["metrics"]["seals"][0]["fill_pct"], math.pi / 3.9 * 100.0, places=2)

    def test_dark_shell_without_mitigation_fails_unless_declared_light(self) -> None:
        spec = pass_fixture()
        spec["enclosure"].pop("enclosure_color_tone")
        spec["enclosure"]["dark_color_solar_heating_mitigated"] = False
        report = check_outdoor_spec(spec)
        self.assertTrue(_rule_lines(report, "ENV-MAT-02"))
        spec["enclosure"]["enclosure_color_tone"] = "LIGHT"
        report = check_outdoor_spec(spec)
        self.assertEqual(report["status"], "PASS", report["failures"])

    def test_small_sealed_box_does_not_need_vent(self) -> None:
        spec = pass_fixture()
        spec["enclosure"].update({"enclosure_volume_cm3": 45.0, "breather_vent_present": False})
        report = check_outdoor_spec(spec)
        self.assertEqual(report["status"], "PASS", report["warnings"] + report["failures"])
        self.assertFalse(report["metrics"]["enclosure"]["breather_vent_required"])

    def test_no_solar_tilt_or_battery_protections_not_applicable(self) -> None:
        spec = pass_fixture()
        spec["solar_power"] = {"has_solar_panel": False, "has_battery": False}
        report = check_outdoor_spec(spec)
        self.assertEqual(report["status"], "PASS", report["warnings"] + report["failures"])
        self.assertEqual(report["metrics"]["rule_status"]["ENV-MAT-05"], "PASS")


class WarnBandTests(unittest.TestCase):
    def test_warn_bands_do_not_fail_but_are_visible(self) -> None:
        spec = pass_fixture()
        spec["seals"][0].update({"groove_depth_mm": 1.75})   # 12.5 %
        report = check_outdoor_spec(spec)
        self.assertEqual(report["status"], "WARN")
        self.assertEqual(report["failure_count"], 0)
        self.assertTrue(_rule_lines(report, "ENV-SEAL-01", "warnings"))

        spec = pass_fixture()
        spec["seals"][0].update({"groove_depth_mm": 1.3})    # 35 % compression, fill ok
        spec["seals"][0].update({"groove_width_mm": math.pi / (1.3 * 0.75)})  # keep fill at 75 %
        report = check_outdoor_spec(spec)
        self.assertEqual(report["status"], "WARN", report["failures"])
        spec["seals"][0]["groove_depth_mm"] = 1.2            # 40 %
        report = check_outdoor_spec(spec)
        self.assertTrue(_rule_lines(report, "ENV-SEAL-01"))

    def test_fill_warn_bands(self) -> None:
        spec = pass_fixture()
        spec["seals"][0].update({"groove_width_mm": 2.3})    # 91 % -> FAIL
        report = check_outdoor_spec(spec)
        self.assertTrue(_rule_lines(report, "ENV-SEAL-02"))
        spec["seals"][0].update({"groove_width_mm": 2.45})   # 85.5 % -> WARN
        report = check_outdoor_spec(spec)
        self.assertFalse(_rule_lines(report, "ENV-SEAL-02"))
        self.assertTrue(_rule_lines(report, "ENV-SEAL-02", "warnings"))
        spec["seals"][0].update({"groove_width_mm": 3.6})    # 58 % -> WARN (loose cord)
        report = check_outdoor_spec(spec)
        self.assertEqual(report["status"], "WARN")
        spec["seals"][0].update({"groove_width_mm": 5.0})    # 42 % -> FAIL
        report = check_outdoor_spec(spec)
        self.assertTrue(_rule_lines(report, "ENV-SEAL-02"))

    def test_drip_and_clearance_warn_bands(self) -> None:
        spec = pass_fixture()
        spec["enclosure"].update({"ground_clearance_mm": 120.0, "cable_entry_orientation": "side_downward"})
        spec["weather_shield"].update({"louver_angle_deg": 32.0, "louver_overlap_mm": 1.0, "drain_hole_dia_mm": 7.0})
        spec["solar_power"]["solar_tilt_deg"] = 12.0
        spec["seals"][0]["bolt_spacing_mm"] = 50.0
        spec["seals"][0]["flange_wall_mm"] = 2.6
        report = check_outdoor_spec(spec)
        self.assertEqual(report["status"], "WARN", report["failures"])
        for rule in ("ENV-SEAL-03", "ENV-DRIP-01", "ENV-DRIP-02", "ENV-DRIP-04"):
            self.assertTrue(_rule_lines(report, rule, "warnings"), rule)
        self.assertFalse(_rule_lines(report, "ENV-DRIP-03"))


class TargetedFailureTests(unittest.TestCase):
    def test_targeted_failures(self) -> None:
        for rule, mutate, expected in TARGETED_FAILURES:
            with self.subTest(rule=rule):
                spec = pass_fixture()
                mutate(spec)
                report = check_outdoor_spec(spec)
                self.assertEqual(report["status"], expected)
                self.assertTrue(_rule_lines(report, rule), (rule, report["failures"]))
                self.assertEqual(report["metrics"]["rule_status"][rule], expected)

    def test_every_rule_has_a_hard_fail_counterexample(self) -> None:
        covered = {rule for rule, _, _ in TARGETED_FAILURES}
        self.assertEqual(covered, set(RULE_IDS))
        self.assertGreaterEqual(len(TARGETED_FAILURES), 15)

    def test_invalid_enum_values_fail(self) -> None:
        for section, key, value, rule in [
            ("enclosure", "enclosure_material", "ABS", "ENV-MAT-01"),
            ("enclosure", "fastener_material", "zinc_plated_steel", "ENV-MAT-03"),
            ("enclosure", "cable_entry_orientation", "side", "ENV-DRIP-03"),
        ]:
            with self.subTest(key=key):
                spec = pass_fixture()
                spec[section][key] = value
                report = check_outdoor_spec(spec)
                self.assertTrue(_rule_lines(report, rule), report["failures"])
        spec = pass_fixture()
        spec["seals"][0]["seal_material"] = "nitrile"
        report = check_outdoor_spec(spec)
        self.assertTrue(_rule_lines(report, "ENV-MAT-04"))

    def test_petg_hot_shell_fails_mat_02_while_asa_passes(self) -> None:
        spec = pass_fixture()
        spec["enclosure"].update({"enclosure_material": "petg", "solar_exposed_max_c": 62.0})  # margin 8 C
        report = check_outdoor_spec(spec)
        self.assertTrue(_rule_lines(report, "ENV-MAT-02"))
        self.assertFalse(_rule_lines(report, "ENV-MAT-01"))

    def test_gland_range_inverted_fails(self) -> None:
        spec = pass_fixture()
        spec["enclosure"].update({"gland_min_od_mm": 6.5, "gland_max_od_mm": 3.5})
        report = check_outdoor_spec(spec)
        self.assertTrue(_rule_lines(report, "ENV-SEAL-04"))

    def test_second_bad_seal_is_reported_by_index(self) -> None:
        spec = pass_fixture()
        spec["seals"].append(dict(spec["seals"][0], name="bad", groove_depth_mm=0.5, seal_material="natural_rubber"))
        report = check_outdoor_spec(spec)
        self.assertEqual(report["metrics"]["seals"][1]["status"], "FAIL")
        self.assertEqual(report["metrics"]["seals"][0]["status"], "PASS")
        self.assertTrue(any("'bad'" in line for line in report["failures"]))


class NoSilentPassTests(unittest.TestCase):
    def test_missing_key_fields_never_pass_silently(self) -> None:
        for mutate in MISSING_KEY_FIELDS:
            with self.subTest(mutation=mutate):
                spec = pass_fixture()
                mutate(spec)
                report = check_outdoor_spec(spec)
                self.assertEqual(report["status"], "FAIL", report["warnings"])
                self.assertTrue(report["failures"])

    def test_missing_sections_and_wrong_types_fail(self) -> None:
        cases = [
            ("seals", "not a list"), ("seals", []), ("seals", [42]),
            ("enclosure", []), ("weather_shield", "x"), ("solar_power", 3),
        ]
        for section, value in cases:
            with self.subTest(section=section, value=value):
                spec = pass_fixture()
                spec[section] = value
                report = check_outdoor_spec(spec)
                self.assertEqual(report["status"], "FAIL")
                self.assertTrue(report["failures"])
        self.assertEqual(check_outdoor_spec([])["status"], "FAIL")
        self.assertEqual(check_outdoor_spec({})["status"], "FAIL")
        self.assertEqual(check_outdoor_spec({})["metrics"]["rules_not_evaluated"],
                         sorted(set(RULE_IDS) - {"ENV-SEAL-01", "ENV-SEAL-04", "ENV-DRIP-01", "ENV-DRIP-04"}))

    def test_non_numeric_and_non_boolean_values_fail(self) -> None:
        for section, key, value in [
            ("enclosure", "enclosure_volume_cm3", "250"), ("enclosure", "breather_vent_present", "true"),
            ("enclosure", "cable_od_mm", True), ("enclosure", "ground_clearance_mm", None),
            ("weather_shield", "louver_angle_deg", "45"),
            ("solar_power", "has_solar_panel", 1), ("enclosure", "dark_color_solar_heating_mitigated", "yes"),
        ]:
            with self.subTest(key=key, value=value):
                spec = pass_fixture()
                spec[section][key] = value
                report = check_outdoor_spec(spec)
                self.assertEqual(report["status"], "FAIL", (key, report["warnings"]))

    def test_negative_and_zero_geometry_fail(self) -> None:
        for key, value in [("cord_dia_mm", 0.0), ("groove_width_mm", -1.0), ("bolt_spacing_mm", 0.0)]:
            with self.subTest(key=key):
                spec = pass_fixture()
                spec["seals"][0][key] = value
                self.assertEqual(check_outdoor_spec(spec)["status"], "FAIL")
        spec = pass_fixture()
        spec["enclosure"]["enclosure_volume_cm3"] = -5.0
        self.assertEqual(check_outdoor_spec(spec)["status"], "FAIL")


class CliTests(unittest.TestCase):
    def _run(self, args: list) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(GATE_PATH)] + args, capture_output=True, text=True)

    def test_cli_pass_writes_report_and_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "spec.json"
            out_path = Path(tmp) / "sub" / "report.json"
            spec_path.write_text(json.dumps(pass_fixture()), encoding="utf-8")
            proc = self._run([str(spec_path), "--out", str(out_path)])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads(proc.stdout)
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(json.loads(out_path.read_text(encoding="utf-8")), report)

    def test_cli_fail_exits_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "spec.json"
            spec = pass_fixture()
            spec["enclosure"]["enclosure_material"] = "pla"
            spec_path.write_text(json.dumps(spec), encoding="utf-8")
            proc = self._run([str(spec_path)])
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(json.loads(proc.stdout)["status"], "FAIL")

    def test_cli_warn_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "spec.json"
            spec = pass_fixture()
            spec["enclosure"]["ground_clearance_mm"] = 100.0
            spec_path.write_text(json.dumps(spec), encoding="utf-8")
            proc = self._run([str(spec_path)])
            self.assertEqual(proc.returncode, 0, proc.stdout)
            self.assertEqual(json.loads(proc.stdout)["status"], "WARN")

    def test_cli_malformed_and_missing_input_exit_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            self.assertEqual(self._run([str(bad)]).returncode, 1)
            self.assertEqual(self._run([str(Path(tmp) / "missing.json")]).returncode, 1)
            proc = self._run([str(bad)])
            self.assertEqual(json.loads(proc.stdout)["failure_count"], 1)


class PrimitiveTests(unittest.TestCase):
    def test_defaults_are_green_and_round_trip_into_gate(self) -> None:
        for spec in (P.oring_groove_spec(), P.stevenson_louver_spec(),
                     P.cable_gland_and_drip_spec(), P.solar_tilt_mount_spec()):
            for rule, check in spec["rule_checks"].items():
                self.assertEqual(check["status"], "PASS", (spec["kind"], rule, check))
        report = check_outdoor_spec(pass_fixture())
        self.assertEqual(report["status"], "PASS", report["warnings"] + report["failures"])

    def test_oring_groove_math(self) -> None:
        spec = P.oring_groove_spec()
        self.assertEqual(spec["groove_depth_mm"], 1.5)
        cord_area = math.pi
        self.assertAlmostEqual(spec["groove_area_mm2"], cord_area / 0.75, places=2)
        self.assertAlmostEqual(spec["compression_pct"], 25.0, places=3)
        self.assertAlmostEqual(spec["fill_pct"], 75.0, delta=0.2)
        self.assertGreater(spec["min_flange_width_mm"], spec["groove_width_mm"])
        self.assertGreaterEqual(spec["groove_width_mm"], spec["cord_dia_mm"])
        self.assertEqual(spec["gate_fields"]["seal_material"], "silicone")
        for cord in (1.5, 2.5, 3.0):
            out = P.oring_groove_spec(cord_dia_mm=cord)
            self.assertEqual(out["rule_checks"]["ENV-SEAL-01"]["status"], "PASS")
            self.assertEqual(out["rule_checks"]["ENV-SEAL-02"]["status"], "PASS")
            self.assertAlmostEqual(out["compression_pct"], 25.0, delta=0.5)

    def test_oring_rejects_out_of_band_targets(self) -> None:
        for kwargs in ({"target_compression_pct": 9.0}, {"target_compression_pct": 40.0},
                       {"target_fill_pct": 95.0}, {"target_fill_pct": 30.0},
                       {"cord_dia_mm": 0.0}, {"cord_dia_mm": -1.0}, {"cord_dia_mm": "x"}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    P.oring_groove_spec(**kwargs)
        self.assertEqual(P.oring_groove_spec(bolt_spacing_mm=70.0)["rule_checks"]["ENV-SEAL-03"]["status"], "FAIL")
        self.assertEqual(P.oring_groove_spec(flange_wall_mm=2.0)["rule_checks"]["ENV-SEAL-03"]["status"], "FAIL")
        self.assertEqual(P.oring_groove_spec(bolt_spacing_mm=50.0)["rule_checks"]["ENV-SEAL-03"]["status"], "WARN")

    def test_louver_geometry(self) -> None:
        spec = P.stevenson_louver_spec()
        theta = math.radians(45.0)
        blade = 14.0 / math.cos(theta)
        self.assertAlmostEqual(spec["blade_width_mm"], blade, places=3)
        self.assertAlmostEqual(spec["blade_horizontal_projection_mm"], 14.0 + 2.0 * math.sin(theta), places=3)
        self.assertAlmostEqual(spec["blade_vertical_projection_mm"], 14.0 + 2.0 * math.cos(theta), places=3)
        self.assertAlmostEqual(spec["louver_overlap_mm"], 14.0 + 2.0 * math.cos(theta) - 10.0, places=3)
        self.assertGreaterEqual(spec["louver_overlap_mm"], 2.0)
        self.assertLess(spec["vertical_sight_gap_mm"], 0.0)
        self.assertAlmostEqual(spec["max_pitch_for_2mm_overlap_mm"], spec["louver_overlap_mm"] + 10.0 - 2.0, places=3)
        self.assertAlmostEqual(spec["inner_circumference_mm"], math.pi * 65.0, places=3)

    def test_louver_bands_and_validation(self) -> None:
        self.assertEqual(P.stevenson_louver_spec(louver_angle_deg=25.0)["rule_checks"]["ENV-DRIP-01"]["status"], "FAIL")
        self.assertEqual(P.stevenson_louver_spec(louver_angle_deg=33.0)["rule_checks"]["ENV-DRIP-01"]["status"], "WARN")
        self.assertEqual(P.stevenson_louver_spec(vertical_pitch_mm=16.0)["rule_checks"]["ENV-DRIP-01"]["status"], "FAIL")
        self.assertEqual(P.stevenson_louver_spec(vertical_pitch_mm=14.5)["rule_checks"]["ENV-DRIP-01"]["status"], "WARN")
        self.assertEqual(P.stevenson_louver_spec(vertical_pitch_mm=13.0)["rule_checks"]["ENV-DRIP-01"]["status"], "PASS")
        for kwargs in ({"louver_angle_deg": 0.0}, {"louver_angle_deg": 90.0}, {"vertical_pitch_mm": 0.0},
                       {"ring_width_mm": -2.0}, {"inner_dia_mm": 0.0}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    P.stevenson_louver_spec(**kwargs)

    def test_gland_and_drip_spec(self) -> None:
        spec = P.cable_gland_and_drip_spec()
        self.assertAlmostEqual(spec["gland_clamp_margin_mm"], 1.3, places=6)
        self.assertTrue(spec["gland_fit"])
        self.assertTrue(spec["mounting_hole_is_pg7"])
        self.assertEqual(spec["bend_radius_min_mm"], 19.2)
        self.assertAlmostEqual(spec["extra_cable_length_mm"], 50.0 + math.pi * 19.2, places=2)
        self.assertEqual(spec["gate_fields"]["cable_entry_orientation"], "bottom")
        self.assertEqual(P.cable_gland_and_drip_spec(cable_od_mm=7.0)["rule_checks"]["ENV-SEAL-04"]["status"], "FAIL")
        self.assertEqual(P.cable_gland_and_drip_spec(drip_drop_mm=15.0)["rule_checks"]["ENV-DRIP-03"]["status"], "FAIL")
        self.assertEqual(P.cable_gland_and_drip_spec(drip_drop_mm=20.0)["rule_checks"]["ENV-DRIP-03"]["status"], "PASS")
        with self.assertRaises(ValueError):
            P.cable_gland_and_drip_spec(gland_min_od_mm=7.0, gland_max_od_mm=5.0)

    def test_solar_tilt_mount_spec(self) -> None:
        spec = P.solar_tilt_mount_spec()
        self.assertAlmostEqual(spec["footprint_mm"]["depth"], 110.0 * math.cos(math.radians(25.0)), places=3)
        self.assertAlmostEqual(spec["front_back_leg_height_diff_mm"], 110.0 * math.sin(math.radians(25.0)), places=3)
        self.assertAlmostEqual(spec["top_edge_height_mm"], 200.0 + 110.0 * math.sin(math.radians(25.0)), places=3)
        self.assertTrue(spec["snow_slide_tilt_ok"])
        self.assertEqual(P.solar_tilt_mount_spec(tilt_deg=8.0)["rule_checks"]["ENV-DRIP-04"]["status"], "FAIL")
        self.assertEqual(P.solar_tilt_mount_spec(tilt_deg=12.0)["rule_checks"]["ENV-DRIP-04"]["status"], "WARN")
        self.assertEqual(P.solar_tilt_mount_spec(ground_clearance_mm=40.0)["rule_checks"]["ENV-DRIP-04"]["status"], "FAIL")
        self.assertEqual(P.solar_tilt_mount_spec(tilt_deg=0.0)["snow_slide_tilt_ok"], False)
        with self.assertRaises(ValueError):
            P.solar_tilt_mount_spec(tilt_deg=-5.0)

    def test_primitive_thresholds_match_gate(self) -> None:
        for name in dir(P):
            if name.isupper() and hasattr(outdoor_gate, name):
                self.assertEqual(getattr(P, name), getattr(outdoor_gate, name), name)

    def test_source_stays_python39_safe(self) -> None:
        """No PEP 701 same-quote nested f-strings; gate rule ids match the contract."""
        for path in (GATE_PATH, Path(P.__file__).resolve()):
            source = path.read_text(encoding="utf-8")
            for line in source.splitlines():
                for outer in re.findall(r"""f(['"])(.*?)\1""", line):
                    self.assertNotIn(outer[0], outer[1], (path, line))
        self.assertEqual(RULE_IDS, tuple("ENV-%s-%02d" % (g, i) for g in ("SEAL", "DRIP", "MAT") for i in range(1, 6)))
        self.assertEqual(len(set(RULE_RE.findall(GATE_PATH.read_text(encoding="utf-8")))), 15)


if __name__ == "__main__":
    unittest.main(verbosity=2)
