#!/usr/bin/env python3
"""Unit tests for tools/fab_gates/assembly_gate.py."""

import json
import os
import tempfile
import unittest

from assembly_gate import main, run_assembly_gate


class TestAssemblyGate(unittest.TestCase):
    def test_clean_coaxial_stepped_lip_and_bosses_pass(self) -> None:
        """Recommended test6 v2 fix: smooth 360-deg stepped lip + 3 inward M3 bosses."""
        spec = {
            "project": "03-knob-light-pomodoro-clean",
            "min_clearance_mm": 0.5,
            "zones": [
                {
                    "name": "outer_stepped_lip",
                    "role": "stepped_lip",
                    "r_min_mm": 26.5,
                    "r_max_mm": 30.0,
                    "z_min_mm": 12.0,
                    "z_max_mm": 18.0,
                },
                {
                    "name": "boss_ring",
                    "role": "fastener_ring",
                    "r_min_mm": 17.5,
                    "r_max_mm": 24.5,
                    "z_min_mm": 3.0,
                    "z_max_mm": 17.0,
                },
            ],
            "obstacles": [
                {
                    "name": "m3_boss_0",
                    "pitch_radius_mm": 21.0,
                    "angle_deg": 0.0,
                    "radius_mm": 3.2,
                    "z_min_mm": 3.0,
                    "z_max_mm": 17.0,
                },
                {
                    "name": "m3_boss_1",
                    "pitch_radius_mm": 21.0,
                    "angle_deg": 120.0,
                    "radius_mm": 3.2,
                    "z_min_mm": 3.0,
                    "z_max_mm": 17.0,
                },
                {
                    "name": "m3_boss_2",
                    "pitch_radius_mm": 21.0,
                    "angle_deg": 240.0,
                    "radius_mm": 3.2,
                    "z_min_mm": 3.0,
                    "z_max_mm": 17.0,
                },
            ],
            "sweeps": [],
            "lock_pairs": [
                {
                    "pair_name": "base_to_diffuser",
                    "methods": ["stepped_lip", "axial_screw"],
                }
            ],
        }
        report = run_assembly_gate(spec)
        self.assertEqual(report["overall"], "PASS")
        self.assertEqual(report["summary"]["failed"], 0)

    def test_test6_v2_boss_encroaching_bayonet_channel_fails_all_three_rules(self) -> None:
        """Reproduces test6 v2 screenshot: thick M3 bosses encroaching on outer bayonet channel."""
        spec = {
            "project": "03-knob-light-pomodoro-v2-bug",
            "min_clearance_mm": 0.5,
            "zones": [
                {
                    "name": "outer_bayonet_channel",
                    "role": "bayonet_channel",
                    "r_min_mm": 25.0,
                    "r_max_mm": 28.0,
                    "z_min_mm": 10.0,
                    "z_max_mm": 16.0,
                }
            ],
            "obstacles": [
                {
                    "name": "m3_boss_0",
                    "pitch_radius_mm": 22.5,
                    "angle_deg": 20.0,
                    "radius_mm": 3.5,  # reaches R=26.0 mm -> penetrates R=25.0 channel by 1.0 mm
                    "z_min_mm": 2.0,
                    "z_max_mm": 16.0,
                }
            ],
            "sweeps": [
                {
                    "name": "diffuser_bayonet_lugs",
                    "lock_type": "bayonet",
                    "r_min_mm": 25.2,
                    "r_max_mm": 27.8,
                    "z_min_mm": 11.0,
                    "z_max_mm": 14.5,
                    "entry_angle_deg": 0.0,
                    "lock_angle_deg": 35.0,
                    "lug_width_deg": 18.0,
                    "lug_count": 3,
                }
            ],
            "lock_pairs": [
                {
                    "pair_name": "base_to_diffuser",
                    "methods": ["bayonet", "axial_screw"],
                    "twist_z_range_mm": [10.0, 16.0],
                    "boss_z_max_mm": 16.0,
                }
            ],
        }
        report = run_assembly_gate(spec)
        self.assertEqual(report["overall"], "FAIL")
        failed_ids = {c["id"] for c in report["checks"] if c["status"] == "FAIL"}
        self.assertEqual(failed_ids, {"ASM-ZONE-01", "ASM-SWEEP-01", "ASM-LOCK-01"})

    def test_z_separated_pcb_boss_below_bayonet_channel_passes(self) -> None:
        """Bosses strictly below the bayonet Z envelope do not collide."""
        spec = {
            "project": "z-separated-valid",
            "min_clearance_mm": 0.5,
            "zones": [
                {
                    "name": "outer_bayonet_channel",
                    "role": "bayonet_channel",
                    "r_min_mm": 25.0,
                    "r_max_mm": 28.0,
                    "z_min_mm": 12.0,
                    "z_max_mm": 18.0,
                }
            ],
            "obstacles": [
                {
                    "name": "pcb_standoff_0",
                    "pitch_radius_mm": 22.5,
                    "angle_deg": 15.0,
                    "radius_mm": 3.5,
                    "z_min_mm": 2.0,
                    "z_max_mm": 9.0,  # strictly below Z=12.0
                }
            ],
            "sweeps": [
                {
                    "name": "diffuser_bayonet_lugs",
                    "lock_type": "bayonet",
                    "r_min_mm": 25.2,
                    "r_max_mm": 27.8,
                    "z_min_mm": 13.0,
                    "z_max_mm": 16.0,
                    "entry_angle_deg": 0.0,
                    "lock_angle_deg": 35.0,
                    "lug_width_deg": 18.0,
                    "lug_count": 3,
                }
            ],
            "lock_pairs": [
                {
                    "pair_name": "base_to_diffuser",
                    "methods": ["bayonet", "axial_screw"],
                    "twist_z_range_mm": [12.0, 18.0],
                    "boss_z_max_mm": 9.0,
                }
            ],
        }
        report = run_assembly_gate(spec)
        self.assertEqual(report["overall"], "PASS")
        self.assertEqual(report["summary"]["failed"], 0)

    def test_inward_shifted_boss_clears_channel_and_sweep(self) -> None:
        """Pulling bosses inward so r_max <= r_channel_in - 1.0 mm clears zoning & sweep."""
        spec = {
            "project": "inward-boss-valid",
            "min_clearance_mm": 0.5,
            "zones": [
                {
                    "name": "outer_bayonet_channel",
                    "role": "bayonet_channel",
                    "r_min_mm": 25.0,
                    "r_max_mm": 28.0,
                    "z_min_mm": 10.0,
                    "z_max_mm": 16.0,
                }
            ],
            "obstacles": [
                {
                    "name": "inner_pcb_post",
                    "x_mm": 18.0,
                    "y_mm": 0.0,
                    "radius_mm": 3.2,  # reaches R=21.2 mm -> 3.8 mm clear of R=25.0
                    "z_min_mm": 2.0,
                    "z_max_mm": 15.0,
                }
            ],
            "sweeps": [
                {
                    "name": "diffuser_bayonet_lugs",
                    "lock_type": "bayonet",
                    "r_min_mm": 25.2,
                    "r_max_mm": 27.8,
                    "z_min_mm": 11.0,
                    "z_max_mm": 14.5,
                    "entry_angle_deg": 0.0,
                    "lock_angle_deg": 35.0,
                    "lug_width_deg": 18.0,
                    "lug_count": 3,
                }
            ],
            "lock_pairs": [
                {
                    "pair_name": "base_to_diffuser",
                    "methods": ["bayonet"],
                }
            ],
        }
        report = run_assembly_gate(spec)
        self.assertEqual(report["overall"], "PASS")
        self.assertEqual(report["summary"]["failed"], 0)

    def test_cli_out_and_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            pass_spec = os.path.join(tmpdir, "pass.json")
            fail_spec = os.path.join(tmpdir, "fail.json")
            out_json = os.path.join(tmpdir, "report.json")

            with open(pass_spec, "w", encoding="utf-8") as fh:
                json.dump(
                    {
                        "project": "cli-pass",
                        "zones": [],
                        "obstacles": [],
                        "sweeps": [],
                        "lock_pairs": [{"pair_name": "lid", "methods": ["axial_screw"]}],
                    },
                    fh,
                )
            with open(fail_spec, "w", encoding="utf-8") as fh:
                json.dump(
                    {
                        "project": "cli-fail",
                        "lock_pairs": [
                            {"pair_name": "lid", "methods": ["twist_lock", "screw_boss"]}
                        ],
                    },
                    fh,
                )

            rc_pass = main([pass_spec, "--out", out_json])
            self.assertEqual(rc_pass, 0)
            self.assertTrue(os.path.isfile(out_json))
            with open(out_json, "r", encoding="utf-8") as fh:
                saved = json.load(fh)
            self.assertEqual(saved["overall"], "PASS")

            rc_fail = main([fail_spec])
            self.assertEqual(rc_fail, 1)


if __name__ == "__main__":
    unittest.main()
