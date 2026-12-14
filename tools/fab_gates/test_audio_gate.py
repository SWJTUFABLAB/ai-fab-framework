#!/usr/bin/env python3
"""Standard-library unit tests and deterministic fixtures for audio_gate.py."""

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

from audio_gate import RULE_IDS, check_audio_spec  # noqa: E402


def _load_audio_primitives():
    candidates = [
        HERE / "audio_primitives.py",  # staging hand-off directory
        HERE.parent / "fab_cad" / "audio_primitives.py",  # merged tools/fab_gates layout
    ]
    for candidate in candidates:
        if candidate.is_file():
            spec = importlib.util.spec_from_file_location("audio_primitives", candidate)
            if spec is None or spec.loader is None:
                break
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise RuntimeError("Cannot locate audio_primitives.py in staging or merged repository layout")


audio_primitives = _load_audio_primitives()
GATE_PATH = HERE / "audio_gate.py"
RULE_RE = re.compile(r"AUDIO-[A-Z]+-\d{2}")


def pass_fixture() -> dict:
    """Return a fresh, fully green offline voice-assistant box fixture (no shared state).

    XIAO ESP32S3 + MAX98357A (BTL, 5 V) + Ø40 mm 4 Ohm 3 W driver in a sealed
    55 cm3 cavity + 2 x INMP441 bottom-port I2S mics 36 mm apart.
    """
    return {
        "speakers": [
            {
                "name": "SPK_40MM",
                "diameter_mm": 40.0,
                "rated_ohm": 4,
                "rated_w": 3.0,
                "xmax_mm": 1.0,
                "has_integrated_enclosure": False,
                "acoustic_short_circuit_sealed": True,
                "gasket_present": True,
                "cavity_volume_cm3": 55.0,
                "wall_thickness_mm": 2.8,
                "max_unsupported_span_mm": 52.0,
                "internal_ribs": False,
                "cone_clearance_mm": 3.5,
                "grille_open_area_ratio": 0.51,
                "grille_hole_min_mm": 2.4,
                "grille_thickness_mm": 2.0,
            }
        ],
        "microphones": [
            {
                "name": "MIC_L",
                "port_type": "bottom_port",
                "port_offset_mm": 0.2,
                "port_gasket_sealed": True,
                "port_dia_mm": 2.0,
                "duct_length_mm": 3.8,
                "mic_to_speaker_dist_mm": 53.1,
                "aec_enabled": True,
                "shared_rigid_baffle_without_isolation": False,
                "acoustic_fov_clear": True,
                "mesh_or_foam_declared": True,
                "bottom_port_pcb_hole_verified": True,
                "pos_xy_mm": [-18.0, 0.0],
            },
            {
                "name": "MIC_R",
                "port_type": "bottom_port",
                "port_offset_mm": 0.2,
                "port_gasket_sealed": True,
                "port_dia_mm": 2.0,
                "duct_length_mm": 3.8,
                "mic_to_speaker_dist_mm": 53.1,
                "aec_enabled": True,
                "shared_rigid_baffle_without_isolation": False,
                "acoustic_fov_clear": True,
                "mesh_or_foam_declared": True,
                "bottom_port_pcb_hole_verified": True,
                "pos_xy_mm": [18.0, 0.0],
            },
        ],
        "power_and_amp": {
            "amp_model": "MAX98357A",
            "topology": "btl",
            "amp_min_ohm": 4,
            "amp_output_w": 3.0,
            "software_gain_limit_db": 0,
            "supply_v": 5.0,
            "supply_max_a": 2.0,
            "mcu_peak_a": 0.35,
            "amp_peak_current_a": 1.0,
            "amp_on_mcu_3v3_ldo": False,
            "bulk_cap_uf": 470,
            "decoupling_cap_uf": 0.1,
            "btl_output_grounded_or_shared": False,
            "star_ground_or_separated_return": True,
            "pop_suppression": "sd_mode_soft_start",
        },
        "i2s_bus": {
            "board": "xiao-esp32s3",
            "buses": [
                {"bus_id": "I2S0", "role": "mic_array", "bclk_gpio": 4, "lrclk_gpio": 5, "data_gpio": 6},
                {"bus_id": "I2S0", "role": "mic_array", "bclk_gpio": 4, "lrclk_gpio": 5, "data_gpio": 7},
                {"bus_id": "I2S1", "role": "amp", "bclk_gpio": 9, "lrclk_gpio": 10, "data_gpio": 11},
            ],
            "shared_clock_declared": True,
            "strapping_conflict": False,
            "debug_port_conflict": False,
        },
    }


def failure_rule_ids(report: dict) -> set[str]:
    ids: set[str] = set()
    for item in report["failures"]:
        match = RULE_RE.match(item)
        assert match, f"malformed failure string: {item}"
        ids.add(match.group(0))
    return ids


def warning_rule_ids(report: dict) -> set[str]:
    ids: set[str] = set()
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


class AudioGatePassTests(unittest.TestCase):
    def setUp(self) -> None:
        self.report = check_audio_spec(pass_fixture())

    def test_status_is_pass_and_exit_semantics(self) -> None:
        self.assertEqual(self.report["status"], "PASS")
        self.assertEqual(self.report["failure_count"], 0)
        self.assertEqual(self.report["warnings"], [])
        self.assertEqual(self.report["failure_count"], len(self.report["failures"]))
        self.assertEqual(self.report["warning_count"], 0)
        self.assertEqual(set(self.report), {"status", "failure_count", "warning_count", "failures", "warnings", "metrics"})

    def test_all_15_rules_evaluated(self) -> None:
        self.assertEqual(len(RULE_IDS), 15)
        self.assertEqual(self.report["metrics"]["rules_evaluated"], sorted(RULE_IDS))
        self.assertEqual(self.report["metrics"]["rules_not_evaluated"], [])

    def test_inclusive_boundaries_stay_green(self) -> None:
        fixture = pass_fixture()
        spk = fixture["speakers"][0]
        spk["grille_open_area_ratio"] = 0.45
        spk["wall_thickness_mm"] = 2.4
        spk["max_unsupported_span_mm"] = 60.0
        spk["cone_clearance_mm"] = 2.5
        spk["cavity_volume_cm3"] = 40.0
        for mic in fixture["microphones"]:
            mic["port_offset_mm"] = 0.5
            mic["mic_to_speaker_dist_mm"] = 40.0
        fixture["microphones"][0]["pos_xy_mm"] = [-10.0, 0.0]
        fixture["microphones"][1]["pos_xy_mm"] = [10.0, 0.0]
        fixture["power_and_amp"]["amp_peak_current_a"] = 1.25  # 1.25 + 0.35 = 0.8 * 2.0 A
        report = check_audio_spec(fixture)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])

    def test_integrated_enclosure_exempts_rear_cavity(self) -> None:
        fixture = pass_fixture()
        spk = fixture["speakers"][0]
        spk["has_integrated_enclosure"] = True
        spk["cavity_volume_cm3"] = 5.0
        report = check_audio_spec(fixture)
        self.assertEqual(report["status"], "PASS", report["failures"])
        self.assertEqual(report["metrics"]["speakers"][0]["cavity_volume_rule"], "exempt_integrated_enclosure")

    def test_warn_bands_do_not_fail(self) -> None:
        fixture = pass_fixture()
        spk = fixture["speakers"][0]
        spk["grille_open_area_ratio"] = 0.40
        spk["wall_thickness_mm"] = 2.2
        spk["cone_clearance_mm"] = 2.2
        for mic in fixture["microphones"]:
            mic["duct_length_mm"] = 4.2  # L/D = 3.5
            mic["port_dia_mm"] = 1.2
        report = check_audio_spec(fixture)
        self.assertEqual(report["failure_count"], 0, report["failures"])
        self.assertEqual(report["status"], "WARN")
        self.assertEqual(
            warning_rule_ids(report),
            {"AUDIO-CAV-03", "AUDIO-CAV-04", "AUDIO-CAV-05", "AUDIO-MIC-02"},
        )

    def test_metrics_capture_key_calculations(self) -> None:
        power = self.report["metrics"]["power_and_amp"]
        self.assertAlmostEqual(power["effective_amp_w_per_speaker"][0], 3.0)
        self.assertAlmostEqual(power["peak_current_limit_a"], 1.6)
        self.assertAlmostEqual(power["total_peak_a"], 1.35)
        self.assertAlmostEqual(self.report["metrics"]["mic_array"]["min_spacing_mm"], 36.0)
        self.assertEqual(self.report["metrics"]["i2s_bus"]["roles"], ["amp", "mic"])


class AudioGateFailTests(unittest.TestCase):
    CASES = [
        ("unsealed acoustic short circuit", ("speakers", 0, "acoustic_short_circuit_sealed"), False, "AUDIO-CAV-01"),
        ("no driver gasket", ("speakers", 0, "gasket_present"), False, "AUDIO-CAV-01"),
        ("rear cavity too small", ("speakers", 0, "cavity_volume_cm3"), 20.0, "AUDIO-CAV-02"),
        ("grille open area below 0.35", ("speakers", 0, "grille_open_area_ratio"), 0.30, "AUDIO-CAV-03"),
        ("grille holes below 1.8 mm", ("speakers", 0, "grille_hole_min_mm"), 1.2, "AUDIO-CAV-03"),
        ("grille thicker than 2.5 mm", ("speakers", 0, "grille_thickness_mm"), 3.0, "AUDIO-CAV-03"),
        ("thin resonating wall", ("speakers", 0, "wall_thickness_mm"), 1.6, "AUDIO-CAV-04"),
        ("long unsupported span without ribs", ("speakers", 0, "max_unsupported_span_mm"), 80.0, "AUDIO-CAV-04"),
        ("cone bottoming clearance", ("speakers", 0, "cone_clearance_mm"), 1.5, "AUDIO-CAV-05"),
        ("off-axis mic port", ("microphones", 0, "port_offset_mm"), 0.8, "AUDIO-MIC-01"),
        ("unsealed mic port", ("microphones", 0, "port_gasket_sealed"), False, "AUDIO-MIC-01"),
        ("duct L/D above 4", ("microphones", 0, "duct_length_mm"), 9.0, "AUDIO-MIC-02"),
        ("mic port below 1 mm", ("microphones", 0, "port_dia_mm"), 0.8, "AUDIO-MIC-02"),
        ("shared un-isolated rigid baffle", ("microphones", 0, "shared_rigid_baffle_without_isolation"), True, "AUDIO-MIC-03"),
        ("blocked acoustic field of view", ("microphones", 0, "acoustic_fov_clear"), False, "AUDIO-MIC-04"),
        ("no dust/wind mesh", ("microphones", 0, "mesh_or_foam_declared"), False, "AUDIO-MIC-05"),
        ("bottom port without PCB hole", ("microphones", 0, "bottom_port_pcb_hole_verified"), False, "AUDIO-MIC-05"),
        ("low-impedance driver overload", ("speakers", 0, "rated_ohm"), 2, "AUDIO-PWR-01"),
        ("under-rated driver without limiter", ("speakers", 0, "rated_w"), 1.0, "AUDIO-PWR-01"),
        ("3 W amplifier on MCU 3.3 V LDO", ("power_and_amp", "amp_on_mcu_3v3_ldo"), True, "AUDIO-PWR-02"),
        ("peak current above 80 % supply", ("power_and_amp", "amp_peak_current_a"), 1.8, "AUDIO-PWR-02"),
        ("bulk capacitor below 220 uF", ("power_and_amp", "bulk_cap_uf"), 100, "AUDIO-PWR-02"),
        ("ceramic decoupling below 0.1 uF", ("power_and_amp", "decoupling_cap_uf"), 0.01, "AUDIO-PWR-02"),
        ("BTL negative terminal grounded", ("power_and_amp", "btl_output_grounded_or_shared"), True, "AUDIO-PWR-03"),
        ("I2S data pin reused across buses", ("i2s_bus", "buses", 2, "bclk_gpio"), 4, "AUDIO-PWR-04"),
        ("I2S on strapping pin", ("i2s_bus", "strapping_conflict"), True, "AUDIO-PWR-04"),
        ("I2S on debug port", ("i2s_bus", "debug_port_conflict"), True, "AUDIO-PWR-04"),
        ("no star ground return", ("power_and_amp", "star_ground_or_separated_return"), False, "AUDIO-PWR-05"),
        ("no pop suppression", ("power_and_amp", "pop_suppression"), "none", "AUDIO-PWR-05"),
    ]

    def test_targeted_failures(self) -> None:
        for name, path, value, rule in self.CASES:
            with self.subTest(case=name):
                report = check_audio_spec(mutate(pass_fixture(), path, value))
                self.assertEqual(report["status"], "FAIL", report["failures"] + report["warnings"])
                self.assertGreaterEqual(report["failure_count"], 1)
                self.assertIn(rule, failure_rule_ids(report))

    def test_mic_close_to_speaker_without_aec_fails(self) -> None:
        fixture = mutate(pass_fixture(), ("microphones", 0, "mic_to_speaker_dist_mm"), 25.0)
        fixture["microphones"][0]["aec_enabled"] = False
        report = check_audio_spec(fixture)
        self.assertIn("AUDIO-MIC-03", failure_rule_ids(report))
        self.assertEqual(report["status"], "FAIL")
        # Distance below 40 mm with AEC but without an isolated mount also fails.
        fixture["microphones"][0]["aec_enabled"] = True
        del fixture["microphones"][0]["shared_rigid_baffle_without_isolation"]
        report = check_audio_spec(fixture)
        self.assertIn("AUDIO-MIC-03", failure_rule_ids(report))
        # AEC plus isolated mount is accepted (WARN-free) below 40 mm.
        fixture["microphones"][0]["shared_rigid_baffle_without_isolation"] = False
        report = check_audio_spec(fixture)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])

    def test_mic_spacing_below_20_mm_fails(self) -> None:
        fixture = pass_fixture()
        fixture["microphones"][0]["pos_xy_mm"] = [-8.0, 0.0]
        fixture["microphones"][1]["pos_xy_mm"] = [8.0, 0.0]
        report = check_audio_spec(fixture)
        self.assertIn("AUDIO-MIC-04", failure_rule_ids(report))
        self.assertEqual(report["status"], "FAIL")

    def test_mic_and_amp_single_bus_without_shared_clock(self) -> None:
        fixture = pass_fixture()
        fixture["i2s_bus"]["buses"] = [
            {"bus_id": "I2S0", "role": "mic_array", "bclk_gpio": 4, "lrclk_gpio": 5, "data_gpio": 6},
            {"bus_id": "I2S0", "role": "amp", "bclk_gpio": 4, "lrclk_gpio": 5, "data_gpio": 7},
        ]
        fixture["i2s_bus"]["shared_clock_declared"] = False
        report = check_audio_spec(fixture)
        self.assertIn("AUDIO-PWR-04", failure_rule_ids(report))
        self.assertEqual(report["status"], "FAIL")

    def test_independent_i2s_buses_need_no_shared_clock_declaration(self) -> None:
        fixture = drop(pass_fixture(), ("i2s_bus", "shared_clock_declared"))
        report = check_audio_spec(fixture)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])

    def test_board_keepout_gives_warning(self) -> None:
        fixture = mutate(pass_fixture(), ("i2s_bus", "buses", 2, "bclk_gpio"), 0)
        report = check_audio_spec(fixture)
        self.assertEqual(report["failure_count"], 0)
        self.assertIn("AUDIO-PWR-04", warning_rule_ids(report))
        self.assertEqual(report["status"], "WARN")

    def test_under_rated_driver_passes_with_software_limiter(self) -> None:
        fixture = mutate(pass_fixture(), ("speakers", 0, "rated_w"), 1.5)
        fixture["power_and_amp"]["software_gain_limit_db"] = -6
        report = check_audio_spec(fixture)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])

    MISSING = [
        ("has_integrated_enclosure", ("speakers", 0, "has_integrated_enclosure"), "AUDIO-CAV-01"),
        ("cavity_volume_cm3", ("speakers", 0, "cavity_volume_cm3"), "AUDIO-CAV-02"),
        ("grille_open_area_ratio", ("speakers", 0, "grille_open_area_ratio"), "AUDIO-CAV-03"),
        ("internal_ribs", ("speakers", 0, "internal_ribs"), "AUDIO-CAV-04"),
        ("cone_clearance_mm", ("speakers", 0, "cone_clearance_mm"), "AUDIO-CAV-05"),
        ("port_gasket_sealed", ("microphones", 0, "port_gasket_sealed"), "AUDIO-MIC-01"),
        ("duct_length_mm", ("microphones", 0, "duct_length_mm"), "AUDIO-MIC-02"),
        ("mic_to_speaker_dist_mm", ("microphones", 0, "mic_to_speaker_dist_mm"), "AUDIO-MIC-03"),
        ("acoustic_fov_clear", ("microphones", 0, "acoustic_fov_clear"), "AUDIO-MIC-04"),
        ("mesh_or_foam_declared", ("microphones", 0, "mesh_or_foam_declared"), "AUDIO-MIC-05"),
        ("amp_min_ohm", ("power_and_amp", "amp_min_ohm"), "AUDIO-PWR-01"),
        ("amp_on_mcu_3v3_ldo", ("power_and_amp", "amp_on_mcu_3v3_ldo"), "AUDIO-PWR-02"),
        ("btl_output_grounded_or_shared", ("power_and_amp", "btl_output_grounded_or_shared"), "AUDIO-PWR-03"),
        ("strapping_conflict", ("i2s_bus", "strapping_conflict"), "AUDIO-PWR-04"),
        ("debug_port_conflict", ("i2s_bus", "debug_port_conflict"), "AUDIO-PWR-04"),
        ("pop_suppression", ("power_and_amp", "pop_suppression"), "AUDIO-PWR-05"),
        ("star_ground_or_separated_return", ("power_and_amp", "star_ground_or_separated_return"), "AUDIO-PWR-05"),
    ]

    def test_missing_key_fields_never_pass_silently(self) -> None:
        for name, path, rule in self.MISSING:
            with self.subTest(field=name):
                report = check_audio_spec(drop(pass_fixture(), path))
                self.assertEqual(report["status"], "FAIL", report["failures"])
                self.assertIn(rule, failure_rule_ids(report))
                self.assertIn("[FAIL] [E1_datasheet]", " ".join(report["failures"]))

    def test_missing_sections_fail(self) -> None:
        for key, rule in (("speakers", "AUDIO-CAV-01"), ("power_and_amp", "AUDIO-PWR-01"), ("i2s_bus", "AUDIO-PWR-04")):
            with self.subTest(section=key):
                report = check_audio_spec(drop(pass_fixture(), (key,)))
                self.assertIn(rule, failure_rule_ids(report))
        report = check_audio_spec({"speakers": "SPK", "microphones": [], "power_and_amp": {}, "i2s_bus": {}})
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(check_audio_spec([])["status"], "FAIL")
        self.assertEqual(check_audio_spec("nope")["status"], "FAIL")

    def test_missing_mic_position_fails_spacing_verification(self) -> None:
        report = check_audio_spec(drop(pass_fixture(), ("microphones", 1, "pos_xy_mm")))
        self.assertIn("AUDIO-MIC-04", failure_rule_ids(report))

    def test_missing_amp_peak_current_is_estimated_with_warning(self) -> None:
        report = check_audio_spec(drop(pass_fixture(), ("power_and_amp", "amp_peak_current_a")))
        self.assertEqual(report["failure_count"], 0, report["failures"])
        self.assertEqual(report["status"], "WARN")
        self.assertTrue(report["metrics"]["power_and_amp"]["amp_peak_estimated"])
        self.assertAlmostEqual(report["metrics"]["power_and_amp"]["amp_peak_current_a"], 3.0 / (5.0 * 0.9), places=5)


class AudioGateCliTests(unittest.TestCase):
    def _run(self, args: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(GATE_PATH)] + args, capture_output=True, text=True)

    def test_cli_pass_writes_report_and_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "audio-spec.json"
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
            spec_path = Path(tmp) / "audio-spec.json"
            spec_path.write_text(json.dumps(mutate(pass_fixture(), ("speakers", 0, "gasket_present"), False)), encoding="utf-8")
            proc = self._run([str(spec_path)])
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(json.loads(proc.stdout)["status"], "FAIL")

    def test_cli_malformed_and_missing_input_exit_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            self.assertEqual(self._run([str(bad)]).returncode, 1)
            self.assertEqual(self._run([str(Path(tmp) / "missing.json")]).returncode, 1)


class AudioPrimitivesTests(unittest.TestCase):
    def test_sealed_cavity_default_meets_cav_02_and_04(self) -> None:
        spec = audio_primitives.sealed_speaker_cavity_spec()
        self.assertGreaterEqual(spec["cavity_volume_cm3"], 40.0)
        self.assertEqual(spec["min_cavity_volume_cm3"], 40.0)
        self.assertEqual(spec["rule_checks"]["AUDIO-CAV-02"]["status"], "PASS")
        self.assertEqual(spec["rule_checks"]["AUDIO-CAV-04"]["status"], "PASS")
        self.assertFalse(spec["ribs"]["required"])
        self.assertEqual(spec["outer_envelope_mm"], {"w": 57.6, "h": 57.6, "d": 20.4})
        self.assertAlmostEqual(spec["inner_mm"]["w"] * spec["inner_mm"]["h"] * spec["inner_mm"]["d"] / 1000.0, spec["cavity_volume_cm3"], places=2)
        for key in ("cavity_volume_cm3", "wall_thickness_mm", "max_unsupported_span_mm", "internal_ribs"):
            self.assertIn(key, spec["gate_fields"])

    def test_sealed_cavity_target_and_ribs(self) -> None:
        spec = audio_primitives.sealed_speaker_cavity_spec(speaker_dia_mm=50.0, target_volume_cm3=120.0, inner_w_mm=70.0, inner_h_mm=60.0)
        self.assertGreaterEqual(spec["cavity_volume_cm3"], 120.0)
        self.assertEqual(spec["min_cavity_volume_cm3"], 62.5)
        self.assertTrue(spec["ribs"]["required"])
        self.assertEqual(spec["rule_checks"]["AUDIO-CAV-04"]["internal_ribs"], True)
        thin = audio_primitives.sealed_speaker_cavity_spec(wall_mm=2.2)
        self.assertEqual(thin["rule_checks"]["AUDIO-CAV-04"]["status"], "WARN")

    def test_sealed_cavity_rejects_invalid_inputs(self) -> None:
        with self.assertRaises(ValueError):
            audio_primitives.sealed_speaker_cavity_spec(target_volume_cm3=20.0)
        with self.assertRaises(ValueError):
            audio_primitives.sealed_speaker_cavity_spec(wall_mm=1.5)
        with self.assertRaises(ValueError):
            audio_primitives.sealed_speaker_cavity_spec(inner_w_mm=30.0)
        with self.assertRaises(ValueError):
            audio_primitives.sealed_speaker_cavity_spec(speaker_dia_mm=-1)

    def test_hex_grille_open_area_and_rule(self) -> None:
        spec = audio_primitives.speaker_grille_pattern_spec()
        self.assertGreaterEqual(spec["open_area_ratio"], 0.45)
        self.assertLess(spec["open_area_ratio"], 1.0)
        self.assertGreater(spec["opening_count"], 50)
        radius = spec["aperture_dia_mm"] / 2.0
        for hole in spec["holes"]:
            self.assertLess(math.hypot(hole["x"], hole["y"]), radius)
        expected = sum(hole["open_area_mm2"] for hole in spec["holes"]) / spec["aperture_area_mm2"]
        self.assertAlmostEqual(spec["open_area_ratio"], expected, places=3)
        self.assertTrue(any(hole["clipped_by_rim"] for hole in spec["holes"]))
        interior = [hole for hole in spec["holes"] if not hole["clipped_by_rim"]]
        self.assertAlmostEqual(interior[0]["open_area_mm2"], math.pi * 2.4 ** 2 / 4.0, places=3)
        self.assertEqual(spec["rule_checks"]["AUDIO-CAV-03"]["status"], "PASS")
        self.assertEqual(spec["gate_fields"]["grille_open_area_ratio"], spec["open_area_ratio"])

    def test_dense_grille_fails_and_slots_pass(self) -> None:
        dense = audio_primitives.speaker_grille_pattern_spec(hole_dia_mm=1.2, pitch_mm=2.0)
        self.assertLess(dense["open_area_ratio"], 0.35)
        self.assertEqual(dense["rule_checks"]["AUDIO-CAV-03"]["status"], "FAIL")
        slots = audio_primitives.speaker_grille_pattern_spec(pattern="parallel_slots", hole_dia_mm=2.4, pitch_mm=3.2)
        self.assertGreaterEqual(slots["open_area_ratio"], 0.45)
        self.assertEqual(slots["rule_checks"]["AUDIO-CAV-03"]["status"], "PASS")
        self.assertEqual(slots["holes"], [])
        with self.assertRaises(ValueError):
            audio_primitives.speaker_grille_pattern_spec(pitch_mm=2.0, hole_dia_mm=2.4)
        with self.assertRaises(ValueError):
            audio_primitives.speaker_grille_pattern_spec(pattern="dots")

    def test_mic_duct_ratio_and_resonance(self) -> None:
        spec = audio_primitives.mic_acoustic_duct_spec()
        self.assertAlmostEqual(spec["duct_length_mm"], 3.8)
        self.assertAlmostEqual(spec["duct_ratio"], 1.9)
        self.assertAlmostEqual(spec["f_res_hz"], 343000.0 / (4.0 * 3.8), places=0)
        self.assertEqual(spec["rule_checks"]["AUDIO-MIC-01"]["status"], "PASS")
        self.assertEqual(spec["rule_checks"]["AUDIO-MIC-02"]["status"], "PASS")
        self.assertEqual(spec["max_duct_length_mm"], 6.0)
        long = audio_primitives.mic_acoustic_duct_spec(wall_mm=8.0)
        self.assertAlmostEqual(long["duct_ratio"], 9.4 / 2.0)
        self.assertEqual(long["rule_checks"]["AUDIO-MIC-02"]["status"], "FAIL")
        narrow = audio_primitives.mic_acoustic_duct_spec(port_dia_mm=1.2)
        self.assertEqual(narrow["rule_checks"]["AUDIO-MIC-02"]["status"], "WARN")
        with self.assertRaises(ValueError):
            audio_primitives.mic_acoustic_duct_spec(port_dia_mm=0.8)
        helm = audio_primitives.mic_acoustic_duct_spec(cavity_volume_mm3=10.0)
        self.assertIsNotNone(helm["f_helmholtz_hz"])
        self.assertGreater(helm["f_helmholtz_hz"], 0.0)

    def test_dual_mic_array_geometry_and_rules(self) -> None:
        spec = audio_primitives.dual_mic_array_spec()
        self.assertEqual([mic["pos_xy_mm"] for mic in spec["microphones"]], [[-18.0, 0.0], [18.0, 0.0]])
        self.assertAlmostEqual(spec["min_dist_to_speaker_mm"], math.hypot(18.0, 50.0), places=3)
        self.assertAlmostEqual(spec["f_alias_hz"], 343000.0 / 72.0, places=1)
        self.assertEqual(spec["rule_checks"]["AUDIO-MIC-03"]["status"], "PASS")
        self.assertEqual(spec["rule_checks"]["AUDIO-MIC-04"]["status"], "PASS")
        tight = audio_primitives.dual_mic_array_spec(spacing_mm=15.0, speaker_xy=(0.0, -20.0))
        self.assertEqual(tight["rule_checks"]["AUDIO-MIC-04"]["status"], "FAIL")
        self.assertEqual(tight["rule_checks"]["AUDIO-MIC-03"]["status"], "WARN")
        shifted = audio_primitives.dual_mic_array_spec(center_xy=(10.0, 5.0))
        self.assertEqual(shifted["microphones"][0]["pos_xy_mm"], [-8.0, 5.0])
        with self.assertRaises(ValueError):
            audio_primitives.dual_mic_array_spec(speaker_xy=(-18.0, 0.0))
        with self.assertRaises(ValueError):
            audio_primitives.dual_mic_array_spec(center_xy=(1.0, 2.0, 3.0))

    def test_primitives_round_trip_into_gate(self) -> None:
        cavity = audio_primitives.sealed_speaker_cavity_spec(target_volume_cm3=55.0)
        grille = audio_primitives.speaker_grille_pattern_spec()
        duct = audio_primitives.mic_acoustic_duct_spec()
        array = audio_primitives.dual_mic_array_spec()
        fixture = pass_fixture()
        fixture["speakers"][0].update(cavity["gate_fields"])
        fixture["speakers"][0].update(grille["gate_fields"])
        for mic, fields in zip(fixture["microphones"], array["gate_fields_per_mic"]):
            mic.update(duct["gate_fields"])
            mic.update(fields)
        report = check_audio_spec(fixture)
        self.assertEqual(report["status"], "PASS", report["failures"] + report["warnings"])
        self.assertEqual(report["metrics"]["rules_evaluated"], sorted(RULE_IDS))
        self.assertGreaterEqual(report["metrics"]["speakers"][0]["grille"]["open_area_ratio"], 0.45)

    def test_dual_mic_array_3d_z_offset(self) -> None:
        spec = audio_primitives.dual_mic_array_spec(
            spacing_mm=36.0,
            center_xy=(30.0, 45.0),
            speaker_xy=(30.0, 0.0),
            mic_z_mm=60.0,
            speaker_z_mm=30.0,
        )
        self.assertAlmostEqual(spec["min_dist_to_speaker_2d_mm"], math.hypot(18.0, 45.0), places=3)
        self.assertAlmostEqual(spec["min_dist_to_speaker_mm"], math.sqrt(18.0 ** 2 + 45.0 ** 2 + 30.0 ** 2), places=3)
        self.assertEqual(spec["rule_checks"]["AUDIO-MIC-03"]["status"], "PASS")


if __name__ == "__main__":
    unittest.main(verbosity=2)
