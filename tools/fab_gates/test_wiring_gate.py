#!/usr/bin/env python3
"""Unit tests for `tools/fab_gates/wiring_gate.py` and 3D wire auto-avoidance."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wiring_gate as wg


class TestWiringGate(unittest.TestCase):
    def _base_manifest(self) -> dict:
        return {
            "title": "Test 3D Wiring",
            "mcu": {"id": "xiao", "name": "XIAO ESP32-C3"},
            "right_modules": [
                {"id": "led", "name": "WS2812B Strip"},
                {"id": "btn", "name": "6x6 Switch"},
            ],
            "layout_3d": {
                "cable_lift_mm": 14.0,
                "modules": {
                    "xiao": {"model": "xiao-esp32c3", "position_mm": [0.0, 0.0, 0.0]},
                    "led": {"model": "ws2812b-3led-strip", "position_mm": [48.0, -6.0, 0.0]},
                    "btn": {"model": "tact-switch-6x6", "position_mm": [-42.0, 10.0, 0.0]},
                },
            },
            "nets": [
                {"from": "xiao.vbus", "to": "led.vcc", "kind": "5v"},
                {"from": "xiao.gnd_led", "to": "led.gnd", "kind": "gnd"},
                {"from": "xiao.d0", "to": "led.din", "kind": "gpio"},
                {"from": "xiao.d1", "to": "btn.sig", "kind": "gpio"},
                {"from": "xiao.gnd_btn", "to": "btn.gnd", "kind": "gnd"},
            ],
        }

    def test_clean_layout_passes_all_4_gates(self) -> None:
        rep = wg.evaluate_wiring_manifest(self._base_manifest())
        self.assertEqual(rep["status"], "PASS", rep)
        self.assertEqual(rep["summary"]["pass"], 4)
        self.assertEqual(rep["qa"]["collision_count"], 0)
        self.assertEqual(rep["qa"]["module_overlap_count"], 0)

    def test_overlapping_modules_fail_overlap_gate(self) -> None:
        m = self._base_manifest()
        # Move LED strip directly on top of XIAO
        m["layout_3d"]["modules"]["led"]["position_mm"] = [2.0, 0.0, 0.0]
        rep = wg.evaluate_wiring_manifest(m)
        self.assertEqual(rep["status"], "FAIL")
        chk = next(c for c in rep["checks"] if c["id"] == "WIRING-OVERLAP-01")
        self.assertEqual(chk["status"], "FAIL")
        self.assertIn("xiao", chk["message"])
        self.assertIn("led", chk["message"])

    def test_tall_obstacle_triggers_auto_avoidance_zero_collisions(self) -> None:
        m = self._base_manifest()
        # Place a tall SG90 servo right between XIAO (0,0) and LED (60,0)
        m["layout_3d"]["modules"]["led"]["position_mm"] = [60.0, 0.0, 0.0]
        m["layout_3d"]["modules"]["obstacle_servo"] = {
            "model": "servo-sg90",
            "position_mm": [28.0, 0.0, 0.0],
        }
        rep = wg.evaluate_wiring_manifest(m)
        self.assertEqual(rep["status"], "PASS", rep)
        self.assertEqual(rep["qa"]["collision_count"], 0)

    def test_unknown_calibrated_pin_fails_port_gate(self) -> None:
        m = self._base_manifest()
        m["nets"].append({"from": "xiao.d99", "to": "btn.sig", "kind": "gpio"})
        rep = wg.evaluate_wiring_manifest(m)
        self.assertEqual(rep["status"], "FAIL")
        chk = next(c for c in rep["checks"] if c["id"] == "WIRING-PORT-01")
        self.assertEqual(chk["status"], "FAIL")
        self.assertIn("d99", chk["message"])


if __name__ == "__main__":
    unittest.main()
