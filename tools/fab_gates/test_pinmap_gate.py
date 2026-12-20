#!/usr/bin/env python3
"""Unit tests for `tools/fab_gates/pinmap_gate.py`."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pinmap_gate as pg


class TestPinmapGate(unittest.TestCase):
    def _build_fixture(self, tmp: Path) -> dict[str, Path]:
        pinmap = tmp / "pinmap.yaml"
        pinmap.write_text(
            """schema_version: "1.0"
project: "Test Lamp"
mcu:
  id: xiao
  model: xiao-esp32c3
signals:
  - name: VCC_5V
    mcu_pin: 5V
    net_from: xiao.vbus
    net_to: led.vcc
    kind: 5v
  - name: GND_LED
    mcu_pin: GND
    net_from: xiao.gnd_led
    net_to: led.gnd
    kind: gnd
  - name: LED_DIN
    mcu_pin: D0
    gpio: GPIO2
    net_from: xiao.d0
    net_to: led.din
    kind: gpio
    firmware_symbols:
      - PIN_LED
  - name: BTN_MODE
    mcu_pin: D1
    gpio: GPIO3
    net_from: xiao.d1
    net_to: btn.sig
    kind: gpio
    firmware_symbols: [PIN_BTN]
""",
            encoding="utf-8",
        )
        wiring = tmp / "wiring-manifest.json"
        wiring.write_text(
            json.dumps({
                "mcu": {"id": "xiao"},
                "nets": [
                    {"from": "xiao.vbus", "to": "led.vcc", "kind": "5v"},
                    {"from": "xiao.gnd_led", "to": "led.gnd", "kind": "gnd"},
                    {"from": "xiao.d0", "to": "led.din", "kind": "gpio"},
                    {"from": "xiao.d1", "to": "btn.sig", "kind": "gpio"},
                ],
            }),
            encoding="utf-8",
        )
        fw = tmp / "main.cpp"
        fw.write_text(
            """#include <Arduino.h>
constexpr uint8_t PIN_LED = D0;
#define PIN_BTN GPIO3
void setup() {}
""",
            encoding="utf-8",
        )
        cockpit = tmp / "cockpit-manifest.json"
        cockpit.write_text(
            json.dumps({
                "pins": [
                    {"pin": "5V (VBUS)", "signal": "VCC_5V"},
                    {"pin": "GND", "signal": "GND"},
                    {"pin": "D0 (GPIO2)", "signal": "LED_DIN"},
                    {"pin": "D1 (GPIO3)", "signal": "BTN_MODE"},
                ]
            }),
            encoding="utf-8",
        )
        return {"pinmap": pinmap, "wiring": wiring, "fw": fw, "cockpit": cockpit}

    def test_full_pass(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fx = self._build_fixture(Path(td))
            rep = pg.evaluate_pinmap(
                fx["pinmap"],
                wiring_path=fx["wiring"],
                firmware_paths=[fx["fw"]],
                cockpit_path=fx["cockpit"],
            )
            self.assertEqual(rep["status"], "PASS", rep)
            self.assertEqual(rep["summary"]["fail"], 0)
            self.assertEqual(rep["summary"]["pass"], 5)

    def test_firmware_pin_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fx = self._build_fixture(Path(td))
            fx["fw"].write_text("constexpr uint8_t PIN_LED = D5;\n#define PIN_BTN D1\n", encoding="utf-8")
            rep = pg.evaluate_pinmap(
                fx["pinmap"],
                wiring_path=fx["wiring"],
                firmware_paths=[fx["fw"]],
                cockpit_path=fx["cockpit"],
            )
            self.assertEqual(rep["status"], "FAIL")
            fw_chk = next(c for c in rep["checks"] if c["id"] == "PINMAP-FW-01")
            self.assertEqual(fw_chk["status"], "FAIL")
            self.assertIn("D5", fw_chk["message"])

    def test_duplicate_mcu_pin_conflict_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fx = self._build_fixture(Path(td))
            fx["pinmap"].write_text(
                fx["pinmap"].read_text(encoding="utf-8").replace("mcu_pin: D1", "mcu_pin: D0"),
                encoding="utf-8",
            )
            rep = pg.evaluate_pinmap(fx["pinmap"])
            self.assertEqual(rep["status"], "FAIL")
            chk = next(c for c in rep["checks"] if c["id"] == "PINMAP-CONFLICT-01")
            self.assertEqual(chk["status"], "FAIL")

    def test_uncalibrated_board_pin_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fx = self._build_fixture(Path(td))
            fx["pinmap"].write_text(
                fx["pinmap"].read_text(encoding="utf-8").replace("mcu_pin: D1\n    gpio: GPIO3", "mcu_pin: D99\n    gpio: GPIO99"),
                encoding="utf-8",
            )
            rep = pg.evaluate_pinmap(fx["pinmap"])
            self.assertEqual(rep["status"], "FAIL")
            chk = next(c for c in rep["checks"] if c["id"] == "PINMAP-BOARD-01")
            self.assertEqual(chk["status"], "FAIL")

    def test_missing_wiring_net_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fx = self._build_fixture(Path(td))
            fx["wiring"].write_text(json.dumps({"mcu": {"id": "xiao"}, "nets": []}), encoding="utf-8")
            rep = pg.evaluate_pinmap(fx["pinmap"], wiring_path=fx["wiring"])
            self.assertEqual(rep["status"], "FAIL")
            chk = next(c for c in rep["checks"] if c["id"] == "PINMAP-WIRING-01")
            self.assertEqual(chk["status"], "FAIL")

    def test_cockpit_pin_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fx = self._build_fixture(Path(td))
            fx["cockpit"].write_text(
                json.dumps({
                    "pins": [
                        {"pin": "5V (VBUS)", "signal": "VCC_5V"},
                        {"pin": "GND", "signal": "GND"},
                        {"pin": "D7 (GPIO20)", "signal": "LED_DIN"},
                        {"pin": "D1 (GPIO3)", "signal": "BTN_MODE"},
                    ]
                }),
                encoding="utf-8",
            )
            rep = pg.evaluate_pinmap(fx["pinmap"], cockpit_path=fx["cockpit"])
            self.assertEqual(rep["status"], "FAIL")
            chk = next(c for c in rep["checks"] if c["id"] == "PINMAP-COCKPIT-01")
            self.assertEqual(chk["status"], "FAIL")


if __name__ == "__main__":
    unittest.main()
