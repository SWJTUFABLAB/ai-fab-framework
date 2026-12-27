"""Unit tests for tools/fab_gates/cots_mount_gate.py and its fab_check.py integration."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tools.fab_gates.cots_mount_gate import (
    audit_cockpit_for_missing_mount_spec,
    check_cots_mount_spec,
)
from tools.fab_gates.fab_check import run_fab_check


class TestCotsMountGate(unittest.TestCase):
    def test_valid_grove_mini_pir_and_shield_spec_passes(self) -> None:
        spec = {
            "schema": "fab-cots-mount/v1",
            "modules": [
                {
                    "instance_id": "xiao_shield",
                    "cots_id": "grove-shield-xiao",
                    "mode": "m2_self_tap",
                    "screw_material": "metal",
                    "bore_diameter_mm": 1.85,
                    "standoff_height_mm": 4.5,
                    "bore_depth_mm": 4.5,
                    "floor_thickness_mm": 2.4,
                    "translation_mm": [0.0, 0.0, 2.4],
                    "rotation_deg": [0.0, 0.0, 0.0],
                    "has_xiao_cantilever_support": True,
                    "connector": {
                        "socket_face": "top",
                        "available_clearance_mm": 22.0,
                        "required_clearance_mm": 18.0,
                    },
                },
                {
                    "instance_id": "mini_pir",
                    "cots_id": "grove-mini-pir",
                    "mode": "m2_self_tap",
                    "screw_material": "metal",
                    "bore_diameter_mm": 1.85,
                    "standoff_height_mm": 8.2,
                    "bore_depth_mm": 4.5,
                    "floor_thickness_mm": 2.4,
                    "translation_mm": [0.0, -30.0, 25.0],
                    "rotation_deg": [-90.0, 0.0, 0.0],
                    "pcb_hole_world_xyz": [
                        [0.0, -21.8, 15.0],
                        [0.0, -21.8, 35.0],
                    ],
                    "connector": {
                        "socket_face": "front",
                        "available_clearance_mm": 8.2,
                        "has_passthrough_aperture": True,
                        "aperture_size_mm": [11.0, 15.0],
                    },
                },
            ],
        }
        res = check_cots_mount_spec(spec)
        self.assertEqual(res["status"], "PASS", res)
        self.assertEqual(res["errors"], [])

    def test_catches_nylon_screw_rotated_ears_blocked_socket_and_missing_cantilever(self) -> None:
        spec = {
            "schema": "fab-cots-mount/v1",
            "modules": [
                {
                    "instance_id": "xiao_shield_bad",
                    "cots_id": "grove-shield-xiao",
                    "mode": "m2_self_tap",
                    "screw_material": "nylon",
                    "bore_diameter_mm": 1.60,
                    "standoff_height_mm": 4.0,
                    "has_xiao_cantilever_support": False,
                },
                {
                    "instance_id": "mini_pir_bad",
                    "cots_id": "grove-mini-pir",
                    "mode": "m2_self_tap",
                    "screw_material": "metal",
                    "bore_diameter_mm": 1.85,
                    "standoff_height_mm": 4.0,  # floating vs 8.2mm!
                    "translation_mm": [0.0, -30.0, 25.0],
                    "rotation_deg": [-90.0, 0.0, 0.0],
                    "pcb_hole_world_xyz": [
                        [0.0, -21.8, 15.0],
                        [0.0, -21.8, 35.0],
                    ],
                    "connector": {
                        "socket_face": "front",
                        "available_clearance_mm": 8.2,
                        "has_passthrough_aperture": False,
                    },
                },
            ],
        }
        res = check_cots_mount_spec(spec)
        self.assertEqual(res["status"], "FAIL")
        joined = "\n".join(res["errors"])
        self.assertIn("COTS-M2-BORE-01", joined)
        self.assertIn("COTS-SHIELD-CANTILEVER-01", joined)
        self.assertIn("COTS-M2-CONTACT-01", joined)
        self.assertIn("COTS-CONN-KEEPOUT-01", joined)

    def test_fab_check_auto_discovers_cots_mount_spec_and_warns_when_missing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            (proj / "design").mkdir()
            (proj / "guide").mkdir()

            # 1. Missing cots-mount-spec.json while cockpit references grove-mini-pir -> WARN
            (proj / "guide" / "cockpit-manifest.json").write_text(
                json.dumps({
                    "context_volumes": [
                        {"id": "pir", "shape": "cots_model", "model": "grove-mini-pir"}
                    ]
                }),
                encoding="utf-8",
            )
            adv = audit_cockpit_for_missing_mount_spec(
                json.loads((proj / "guide" / "cockpit-manifest.json").read_text(encoding="utf-8"))
            )
            assert adv is not None
            self.assertEqual(adv["status"], "WARN")

            # 2. Add failing cots-mount-spec.json -> fab_check.py MUST auto-run and FAIL
            (proj / "design" / "cots-mount-spec.json").write_text(
                json.dumps({
                    "modules": [
                        {
                            "instance_id": "pir",
                            "cots_id": "grove-mini-pir",
                            "connector": {
                                "socket_face": "front",
                                "available_clearance_mm": 6.0,
                                "has_passthrough_aperture": False,
                            },
                        }
                    ]
                }),
                encoding="utf-8",
            )
            rep = run_fab_check(proj)
            self.assertIn("cots_mount_gate", rep["gates"])
            self.assertEqual(rep["gates"]["cots_mount_gate"]["status"], "FAIL")
            self.assertEqual(rep["overall_status"], "FAIL")

    def test_smd_blind_nut_gate_enforces_mode_and_max_depth(self) -> None:
        # PASS: clearance hole + machine screw within 1.2 mm max depth
        ok = check_cots_mount_spec({
            "modules": [{
                "instance_id": "round_disp",
                "cots_id": "xiao-round-display",
                "mode": "m2_through_clearance",
                "screw_engagement_mm": 1.0,
            }]
        })
        self.assertEqual(ok["status"], "PASS", ok)

        # FAIL: m2_self_tap boss on smd_blind_nut module
        bad_mode = check_cots_mount_spec({
            "modules": [{
                "instance_id": "round_disp",
                "cots_id": "xiao-round-display",
                "mode": "m2_self_tap",
                "screw_engagement_mm": 1.0,
            }]
        })
        self.assertEqual(bad_mode["status"], "FAIL")
        self.assertTrue(any("COTS-M2-BLIND-NUT-01" in e for e in bad_mode["errors"]))

        # FAIL: screw engagement exceeds 1.2 mm (glass cracking risk)
        bad_depth = check_cots_mount_spec({
            "modules": [{
                "instance_id": "round_disp",
                "cots_id": "xiao-round-display",
                "mode": "m2_through_clearance",
                "screw_engagement_mm": 2.0,
            }]
        })
        self.assertEqual(bad_depth["status"], "FAIL")
        self.assertTrue(any("COTS-M2-BLIND-NUT-01" in e for e in bad_depth["errors"]))

    def test_slide_slot_retention_module_coverage_and_screw_length(self) -> None:
        # 1. slide_slot without retainer_part or positive_retention -> FAIL
        no_ret = check_cots_mount_spec({
            "modules": [{
                "instance_id": "led_stick",
                "cots_id": "grove-rgb-led-stick",
                "mode": "slide_slot",
            }]
        })
        self.assertEqual(no_ret["status"], "FAIL")
        self.assertTrue(any("COTS-RETENTION-01" in e for e in no_ret["errors"]))

        # 2. slide_slot with retainer_part present in cockpit parts -> PASS
        manifest = {
            "parts": [
                {"id": "blade", "name": "Blade", "stl": "blade.stl", "step": 3},
                {"id": "tip-retainer", "name": "Tip Retainer", "stl": "tip-retainer.stl", "step": 4},
            ],
            "context_volumes": [
                {"id": "led_stick", "shape": "cots_model", "model": "grove-rgb-led-stick", "step": 3},
            ],
        }
        with_ret = check_cots_mount_spec({
            "modules": [{
                "instance_id": "led_stick",
                "cots_id": "grove-rgb-led-stick",
                "mode": "slide_slot",
                "retainer_part": "tip-retainer.stl",
            }]
        }, cockpit_manifest=manifest)
        self.assertEqual(with_ret["status"], "PASS", with_ret)

        # 3. slide_slot with missing retainer_part in cockpit -> FAIL
        missing_ret = check_cots_mount_spec({
            "modules": [{
                "instance_id": "led_stick",
                "cots_id": "grove-rgb-led-stick",
                "mode": "slide_slot",
                "retainer_part": "ghost-clip.stl",
            }]
        }, cockpit_manifest=manifest)
        self.assertEqual(missing_ret["status"], "FAIL")
        self.assertTrue(any("COTS-RETENTION-01" in e for e in missing_ret["errors"]))

        # 3b. slide_slot with excessive clamping_gap_mm or missing front support -> FAIL
        rattle_gap = check_cots_mount_spec({
            "modules": [{
                "instance_id": "led_stick",
                "cots_id": "grove-rgb-led-stick",
                "mode": "slide_slot",
                "retainer_part": "tip-retainer.stl",
                "clamping_gap_mm": 12.65,
                "has_front_support": False,
            }]
        }, cockpit_manifest=manifest)
        self.assertEqual(rattle_gap["status"], "FAIL")
        self.assertGreaterEqual(
            sum("COTS-RETENTION-01" in e for e in rattle_gap["errors"]),
            2,
        )

        # 4. Grove module in cockpit_manifest omitted from cots-mount-spec.json -> WARN
        uncovered = check_cots_mount_spec({"modules": []}, cockpit_manifest=manifest)
        self.assertEqual(uncovered["status"], "WARN", uncovered)
        self.assertTrue(any("COTS-RETENTION-01" in w for w in uncovered["warnings"]))

        # 5. Screw length exceeding available blind depth -> FAIL (PIT-005)
        too_long = check_cots_mount_spec({
            "modules": [{
                "instance_id": "grip_joint",
                "cots_id": "grove-mma7660-accel",
                "mode": "m2_self_tap",
                "bore_diameter_mm": 1.85,
                "effective_depth_mm": 12.5,
                "screw_length_mm": 14.0,
            }]
        })
        self.assertEqual(too_long["status"], "FAIL")
        self.assertTrue(any("COTS-M2-SCREW-LEN-01" in e for e in too_long["errors"]))

    def test_fastener_countersunk_ban_and_bom_cockpit_parity(self) -> None:
        # 1. Countersunk screw declared directly on a COTS PCB mount -> FAIL
        csunk_pcb = check_cots_mount_spec({
            "modules": [{
                "instance_id": "mma_sensor",
                "cots_id": "grove-mma7660-accel",
                "mode": "m2_self_tap",
                "bore_diameter_mm": 1.85,
                "fastener": "M2x8 countersunk metal x2",
            }]
        })
        self.assertEqual(csunk_pcb["status"], "FAIL")
        self.assertTrue(any("COTS-FASTENER-01" in e for e in csunk_pcb["errors"]))

        # 2. Missing size in bom.csv + pan-head vs countersunk mismatch in cockpit hardware_items -> WARN
        with tempfile.TemporaryDirectory() as td:
            bom = Path(td) / "bom.csv"
            bom.write_text("item,spec,qty\nScrew,M2x6 pan-head,4\n", encoding="utf-8")
            manifest = {
                "hardware_items": [
                    {"name": "M2×8 金属沉头自攻螺钉", "spec": "护手后盖 4 + MMA7660 2", "qty": 6},
                ],
                "context_volumes": [],
            }
            res = check_cots_mount_spec({
                "modules": [{
                    "instance_id": "grove_mma7660_accel",
                    "cots_id": "grove-mma7660-accel",
                    "mode": "m2_self_tap",
                    "bore_diameter_mm": 1.85,
                    "screw_length_mm": 8.0,
                    "fastener": "M2x8 pan-head metal x2",
                }]
            }, cockpit_manifest=manifest, bom_csv_path=bom)
            self.assertEqual(res["status"], "WARN", res)
            joined_w = "\n".join(res["warnings"])
            self.assertIn("M2X8", joined_w)
            self.assertIn("countersunk", joined_w)


if __name__ == "__main__":
    unittest.main()
