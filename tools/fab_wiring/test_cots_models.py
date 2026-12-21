#!/usr/bin/env python3
"""Unit tests for `cots_glb_builder.py`, `calibrate_ports.py`, and generic model port inheritance."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools"))
sys.path.insert(0, str(REPO_ROOT / "tools" / "fab_wiring"))

import calibrate_ports as cp
import cots_glb_builder as cgb
import wiring_3d as w3d
from fab_models.glb_io import inspect_glb_summary, resolve_model_glb


class TestCotsModelsAndCalibration(unittest.TestCase):
    def test_generate_all_in_temp_and_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_root = Path(td)
            entries = cgb.generate_cots_models(out_root, update_manifest=True)
            self.assertEqual(len(entries), 17)
            ids = {e["id"] for e in entries}
            self.assertEqual(
                ids,
                {
                    "ws2812b-3led-strip",
                    "tact-switch-6x6",
                    "oled-ssd1306-096",
                    "servo-sg90",
                    "servo-mg90s",
                    "servo-mg996r",
                    "stepper-28byj48",
                    "motor-n20-gear",
                    "bearing-608zz",
                    "rotary-encoder-ec11",
                    "buzzer-active-12mm",
                    "usb-c-breakout-6pin",
                    "battery-holder-18650",
                    "ina219-current-sensor",
                    "limit-switch-kw12",
                    "driver-drv8833",
                    "buck-mp1584",
                },
            )
            mf_path = out_root / "manifest.json"
            self.assertTrue(mf_path.is_file())
            audit = cp.audit_catalog_manifest(mf_path)
            self.assertEqual(audit["status"], "PASS", audit)
            self.assertEqual(audit["summary"]["total_audited"], 17)
            self.assertEqual(audit["summary"]["fail"], 0)
            self.assertGreaterEqual(audit["summary"]["total_calibrated_ports"], 69)

            # Verify glb_io round-trip Z-up bbox matches meta bbox
            for e in entries:
                glb_p = out_root / e["glb"]
                info = inspect_glb_summary(glb_p)
                self.assertEqual(info["tris"], e["glb_tris"])
                self.assertEqual(info["bbox_zup_mm"], e["bbox_zup_mm"])

    def test_calibrate_ports_detects_floating_port(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_root = Path(td)
            cgb.generate_cots_models(out_root, model_ids=["tact-switch-6x6"], update_manifest=False)
            meta_p = out_root / "generic" / "tact-switch-6x6" / "tact-switch-6x6.meta.json"
            doc = json.loads(meta_p.read_text(encoding="utf-8"))
            doc["ports"][0]["pos_mm"] = [50.0, 0.0, 2.0]  # Way outside 7.4x6x5 mm switch
            meta_p.write_text(json.dumps(doc), encoding="utf-8")

            res = cp.audit_model_ports(meta_p)
            self.assertEqual(res["status"], "FAIL")
            self.assertTrue(any("outside GLB bounds" in e for e in res["errors"]))

    def test_catalog_models_resolve_and_inherit_ports_in_wiring_3d(self) -> None:
        for slug in ("ws2812b-3led-strip", "tact-switch-6x6", "oled-ssd1306-096", "servo-sg90"):
            resolved = resolve_model_glb(slug)
            self.assertIsNotNone(resolved, f"Failed to resolve {slug}")
            assert resolved is not None
            self.assertTrue(resolved.is_file())

        manifest = {
            "title": "Generic COTS 3D Wiring Test",
            "mcu": {"id": "xiao", "name": "XIAO ESP32-C3"},
            "right_modules": [
                {"id": "led", "name": "WS2812B Strip"},
                {"id": "btn", "name": "6x6 Switch"},
            ],
            "layout_3d": {
                "modules": {
                    "xiao": {"model": "xiao-esp32c3", "position_mm": [0, 0, 0]},
                    "led": {"model": "ws2812b-3led-strip", "position_mm": [48, -6, 0]},
                    "btn": {"model": "tact-switch-6x6", "position_mm": [-42, 10, 0]},
                }
            },
            "nets": [
                {"from": "xiao.d0", "to": "led.din", "kind": "gpio"},
                {"from": "xiao.d1", "to": "btn.sig", "kind": "gpio"},
            ],
        }
        compiled = w3d.compile_wiring_3d(manifest)
        self.assertEqual(compiled["summary"]["conductor_count"], 2)
        # Verify led.din snapped to calibrated [-12.0, 0.0, 1.0] + [48, -6, 0] = [36.0, -6.0, 1.0]
        led_wire = compiled["wires"][0]
        self.assertEqual(led_wire["points_mm"][-1], (36.0, -6.0, 1.0))
        # Verify btn.sig snapped to calibrated [3.25, 2.25, 0.8] + [-42, 10, 0] = [-38.75, 12.25, 0.8]
        btn_wire = compiled["wires"][1]
        self.assertEqual(btn_wire["points_mm"][-1], (-38.75, 12.25, 0.8))


if __name__ == "__main__":
    unittest.main()
