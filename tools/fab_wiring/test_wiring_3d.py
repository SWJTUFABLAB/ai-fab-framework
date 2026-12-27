#!/usr/bin/env python3
"""Zero-dependency unit tests for tools/fab_wiring/wiring_3d.py."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from fab_wiring.wiring_3d import (
    GROVE_4PIN_COLORS,
    _tube_tris_along_polyline,
    compile_wiring_3d,
)


class TestWiring3D(unittest.TestCase):
    def test_compile_single_source_grove_and_single_wires(self) -> None:
        manifest = {
            "title": "XIAO + Grove Test",
            "mcu": {"id": "mcu", "name": "XIAO ESP32-S3"},
            "right_modules": [{"id": "vision", "name": "Grove Vision AI V2"}],
            "nets": [
                {
                    "from": "mcu.grove_i2c",
                    "to": "vision.grove",
                    "kind": "grove",
                    "cable_type": "grove_4pin",
                    "label": "I2C Grove",
                },
                {
                    "from": "mcu.5v",
                    "to": "vision.pwr",
                    "kind": "5v",
                    "cable_type": "single",
                    "label": "5V Aux",
                },
            ],
            "layout_3d": {
                "cable_lift_mm": 16.0,
                "modules": {
                    "mcu": {
                        "model": "xiao-esp32s3",
                        "position_mm": [0, 0, 0],
                        "rotation_deg": [0, 0, 0],
                        "ports": {
                            "grove_i2c": {"pos_mm": [10.0, 0.0, 4.0], "axis": "+x"},
                            "5v": {"pos_mm": [10.0, 5.0, 4.0], "axis": "+z"},
                        },
                    },
                    "vision": {
                        "model": "grove-vision-ai-module-v2",
                        "position_mm": [60, 0, 0],
                        "rotation_deg": [0, 0, 180],
                        "ports": {
                            "grove": {"pos_mm": [15.0, 0.0, 5.0], "axis": "+x"},
                            "pwr": {"pos_mm": [15.0, -5.0, 5.0], "axis": "+z"},
                        },
                    },
                },
            },
        }
        res = compile_wiring_3d(manifest)
        self.assertEqual(res["summary"]["module_count"], 2)
        self.assertEqual(res["summary"]["conductor_count"], 5)
        self.assertGreater(res["summary"]["total_wire_length_mm"], 150.0)

        grove_wires = [w for w in res["wires"] if w["cable_type"] == "grove_4pin"]
        self.assertEqual(len(grove_wires), 4)
        self.assertEqual([w["color"] for w in grove_wires], GROVE_4PIN_COLORS)

        tris = _tube_tris_along_polyline(grove_wires[0]["points_mm"], radius_mm=0.58, sides=6)
        self.assertEqual(len(tris), (len(grove_wires[0]["points_mm"]) - 1) * 6 * 2)

    def test_auto_layout_without_layout_3d(self) -> None:
        manifest = {
            "title": "Auto Layout Fallback",
            "mcu": {"id": "mcu", "name": "MCU"},
            "left_modules": [{"id": "btn", "name": "Button"}],
            "nets": [{"from": "mcu.d0", "to": "btn.sig", "kind": "gpio"}],
        }
        res = compile_wiring_3d(manifest)
        self.assertEqual(res["summary"]["module_count"], 2)
        self.assertEqual(res["summary"]["conductor_count"], 1)
        self.assertGreater(res["wires"][0]["length_mm"], 20.0)

    def test_autoload_catalog_meta_ports_and_pin_axis(self) -> None:
        manifest = {
            "title": "Shield Calibrated Ports Test",
            "mcu": {"id": "shield", "name": "Grove Shield for XIAO"},
            "right_modules": [{"id": "btn", "name": "Grove Button"}],
            "nets": [
                {
                    "from": "shield.D0",
                    "to": "btn.grove",
                    "kind": "gpio",
                    "cable_type": "grove_4pin",
                    "label": "D0 -> Button",
                }
            ],
            "layout_3d": {
                "modules": {
                    "shield": {"model": "grove-shield-xiao", "position_mm": [0, 0, 0]},
                    "btn": {"model": "grove-button", "position_mm": [0, -45, 0], "rotation_deg": [0, 0, 90]},
                }
            },
        }
        res = compile_wiring_3d(manifest)
        self.assertEqual(res["summary"]["conductor_count"], 4)
        start_xs = [w["points_mm"][0][0] for w in res["wires"]]
        start_ys = [w["points_mm"][0][1] for w in res["wires"]]
        for sx in start_xs:
            self.assertAlmostEqual(sx, 1.61, places=1)
        self.assertAlmostEqual(sum(start_ys) / 4.0, -6.97, places=1)
        self.assertGreater(max(start_ys) - min(start_ys), 4.5)

    def test_cards_legend_and_cots_sec03_promotion(self) -> None:
        import json
        import tempfile
        from fab_cockpit.build_cockpit import compile_cockpit

        manifest = {
            "title": "Route A COTS Wiring Cards Test",
            "mcu": {
                "id": "xiao",
                "name": "Seeed XIAO ESP32-C3",
                "right_pins": [
                    {"id": "vbus", "label": "5V (VBUS)"},
                    {"id": "d0", "label": "D0 (GPIO2) · DIN"},
                ],
            },
            "right_modules": [
                {"id": "led", "name": "3×WS2812B 暖光灯条", "sku": "COTS-LED3"}
            ],
            "nets": [
                {"from": "xiao.vbus", "to": "led.vcc", "kind": "5v", "label": "5V"},
                {"from": "xiao.d0", "to": "led.din", "kind": "gpio", "label": "DIN"},
            ],
        }
        w3d = compile_wiring_3d(manifest)
        self.assertEqual(len(w3d["cards"]), 1)
        self.assertEqual(w3d["cards"][0]["voltage"], "5V")
        self.assertEqual(w3d["cards"][0]["sku"], "COTS-LED3")
        self.assertIn("5V", w3d["cards"][0]["port_label"])
        self.assertIn("5V", w3d["power_warning"])

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "schematic").mkdir()
            (root / "guide").mkdir()
            (root / "schematic" / "wiring-manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
            )
            cm = {
                "title": "COTS Route A Demo",
                "stage": 5,
                "pcb": {"mode": "cots_reference", "title": "纯 COTS 免打板电路"},
                "wiring_manifest": "../schematic/wiring-manifest.json",
            }
            cm_path = root / "guide" / "cockpit-manifest.json"
            cm_path.write_text(json.dumps(cm, ensure_ascii=False), encoding="utf-8")
            out_html = compile_cockpit(cm_path)
            html_txt = out_html.read_text(encoding="utf-8")
            self.assertNotIn("等待 Stage 3–4 点亮", html_txt)
            self.assertIn("COTS 3D 实物接线图与端口卡片", html_txt)
            self.assertIn("data-w3d-card=\"led\"", html_txt)
            self.assertIn("COTS-LED3", html_txt)

    def test_xiao_esp32c3_calibrated_pin_inheritance_and_aliases(self) -> None:
        manifest = {
            "title": "XIAO ESP32-C3 Real Pinout Mapping Test",
            "mcu": {"id": "xiao", "name": "Seeed XIAO ESP32-C3"},
            "left_modules": [{"id": "btn", "name": "Button"}],
            "right_modules": [{"id": "led", "name": "LED Strip"}],
            "nets": [
                {"from": "xiao.d0", "to": "led.din", "kind": "gpio"},
                {"from": "xiao.d1", "to": "btn.sig", "kind": "gpio"},
                {"from": "xiao.vbus", "to": "led.vcc", "kind": "5v"},
                {"from": "xiao.gnd_btn", "to": "btn.gnd", "kind": "gnd"},
                {"from": "xiao.gnd_led", "to": "led.gnd", "kind": "gnd"},
            ],
            "layout_3d": {
                "modules": {
                    "xiao": {"model": "xiao-esp32c3", "position_mm": [0, 0, 0]},
                    "led": {"position_mm": [48, -6, 0]},
                    "btn": {"position_mm": [-42, 10, 0]},
                }
            },
        }
        w3d = compile_wiring_3d(manifest)
        by_net = {w["net"]: w["points_mm"][0] for w in w3d["wires"]}
        # +Y row: D0 at (6.82, +8.0, 1.15), D1 at (4.28, +8.0, 1.15)
        self.assertEqual(by_net["xiao.d0->led.din"], (6.82, 8.0, 1.15))
        self.assertEqual(by_net["xiao.d1->btn.sig"], (4.28, 8.0, 1.15))
        # -Y row: vbus -> 5V at (6.82, -8.0, 1.15); gnd_btn & gnd_led -> GND at (4.28, -8.0, 1.15)
        self.assertEqual(by_net["xiao.vbus->led.vcc"], (6.82, -8.0, 1.15))
        self.assertEqual(by_net["xiao.gnd_btn->btn.gnd"], (4.28, -8.0, 1.15))
        self.assertEqual(by_net["xiao.gnd_led->led.gnd"], (4.28, -8.0, 1.15))

    def test_all_catalog_xiao_boards_have_14_calibrated_header_pins(self) -> None:
        import json

        required = {"USB_C", "D0", "D1", "D2", "D3", "D4", "D5", "D6", "5V", "GND", "3V3", "D10", "D9", "D8", "D7"}
        xiao_count = 0
        for mp in sorted((REPO_ROOT / "catalog" / "models" / "seeed").rglob("*.meta.json")):
            meta = json.loads(mp.read_text(encoding="utf-8"))
            if meta.get("category") != "xiao":
                continue
            xiao_count += 1
            port_ids = {str(p.get("id")) for p in (meta.get("ports") or []) if isinstance(p, dict)}
            missing = required - port_ids
            self.assertFalse(missing, f"{meta.get('id')} missing calibrated ports: {sorted(missing)}")
        self.assertGreaterEqual(xiao_count, 20)

    def test_grove_shield_aliases_stacked_xiao_radial_layout_and_port_conflicts(self) -> None:
        import json
        import tempfile
        from fab_cockpit.build_cockpit import compile_cockpit

        # 1) Clean XIAO + Grove Shield radial layout with stacked XIAO daughterboard & port aliases
        clean_manifest = {
            "title": "Vibe Desk Buddy Grove Shield 3D Wiring",
            "mcu": {
                "id": "shield",
                "name": "Grove Shield for XIAO",
                "model": "grove-shield-xiao",
                "xiao_model": "xiao-esp32c3",
                "xiao_name": "Seeed XIAO ESP32-C3",
            },
            "right_modules": [
                {"id": "oled", "name": "Grove OLED 0.96\"", "model": "oled-ssd1306-096", "sku": "104020208"},
                {"id": "servo", "name": "Grove Servo ES08A", "model": "servo-sg90", "sku": "316010005", "voltage": "5V"},
                {"id": "light", "name": "Grove Light Sensor", "sku": "101020132"},
            ],
            "nets": [
                {"from": "shield.I2C", "to": "oled.grove", "kind": "i2c", "cable_type": "grove_4pin", "label": "I2C -> OLED"},
                {"from": "shield.A0", "to": "light.grove", "kind": "gpio", "cable_type": "grove_4pin", "label": "A0 -> Light"},
                {"from": "shield.D1", "to": "servo.grove", "kind": "pwm", "cable_type": "grove_4pin", "label": "D1 -> Servo"},
            ],
        }
        w3d = compile_wiring_3d(clean_manifest)
        self.assertEqual(w3d["qa"]["port_conflict_count"], 0)
        self.assertEqual(w3d["qa"]["module_overlap_count"], 0)
        self.assertEqual(len(w3d["cards"]), 3)
        daughter = [m for m in w3d["modules"] if m["role"] == "mcu_daughter"]
        self.assertEqual(len(daughter), 1)
        self.assertEqual(daughter[0]["model"], "xiao-esp32c3")
        self.assertAlmostEqual(daughter[0]["position_mm"][0], 18.58, places=2)
        self.assertAlmostEqual(daughter[0]["position_mm"][2], 7.45, places=2)
        # Verify radial auto-layout placed peripherals around the shield
        oled_mod = next(m for m in w3d["modules"] if m["id"] == "oled")
        self.assertEqual(oled_mod["position_mm"], [-64.0, 36.0, 0.0])

        # 2) Alias-aware physical port conflict (shield.D0 vs shield.A0) + shared I2C warning
        conflict_manifest = {
            "title": "Port Conflict Detection Test",
            "mcu": {"id": "shield", "name": "Grove Shield for XIAO", "model": "grove-shield-xiao"},
            "right_modules": [
                {"id": "btn1", "name": "Button 1"},
                {"id": "btn2", "name": "Button 2"},
                {"id": "oled1", "name": "OLED 1"},
                {"id": "oled2", "name": "OLED 2"},
            ],
            "nets": [
                {"from": "shield.D0", "to": "btn1.grove", "kind": "gpio", "cable_type": "grove_4pin"},
                {"from": "shield.A0", "to": "btn2.grove", "kind": "gpio", "cable_type": "grove_4pin"},
                {"from": "shield.I2C", "to": "oled1.grove", "kind": "i2c", "cable_type": "grove_4pin"},
                {"from": "shield.I2C_1", "to": "oled2.grove", "kind": "i2c", "cable_type": "grove_4pin"},
            ],
        }
        w3d_c = compile_wiring_3d(conflict_manifest)
        self.assertEqual(w3d_c["qa"]["port_conflict_count"], 2)
        by_port = {c["port"]: c for c in w3d_c["qa"]["port_conflicts"]}
        self.assertIn("D0", by_port)
        self.assertEqual(by_port["D0"]["severity"], "error")
        self.assertIn("I2C_1", by_port)
        self.assertEqual(by_port["I2C_1"]["severity"], "warning")

        # 3) Cockpit HTML renders clean QA badge and conflict badge accurately
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "schematic").mkdir()
            (root / "guide").mkdir()
            (root / "schematic" / "wiring-manifest.json").write_text(
                json.dumps(clean_manifest, ensure_ascii=False), encoding="utf-8"
            )
            cm_path = root / "guide" / "cockpit-manifest.json"
            cm_path.write_text(
                json.dumps({
                    "title": "Grove Shield 3D Cockpit Verification",
                    "stage": 5,
                    "pcb": {"mode": "cots_reference", "title": "XIAO + Grove Shield 纯 COTS 免打板"},
                    "wiring_manifest": "../schematic/wiring-manifest.json",
                }, ensure_ascii=False),
                encoding="utf-8",
            )
            html_clean = compile_cockpit(cm_path).read_text(encoding="utf-8")
            self.assertIn('data-w3d-qa="clean"', html_clean)
            self.assertIn("0 端口冲突", html_clean)

            (root / "schematic" / "wiring-manifest.json").write_text(
                json.dumps(conflict_manifest, ensure_ascii=False), encoding="utf-8"
            )
            html_err = compile_cockpit(cm_path).read_text(encoding="utf-8")
            self.assertIn('data-w3d-qa="conflict"', html_err)
            self.assertIn("1 处端口冲突", html_err)

    def test_tethered_multi_part_auto_expansion_harness_reach_and_single_sku_bom(self) -> None:
        # 1) Auto-expand SCS0009 companion JST board & route internal harness within 150mm limit
        manifest = {
            "title": "SCS0009 Multi-Part Servo Test",
            "mcu": {"id": "mcu", "name": "XIAO ESP32-C3", "model": "xiao-esp32c3"},
            "right_modules": [
                {"id": "servo1", "name": "SCS0009 Servo", "model": "scs0009-servo", "sku": "100067882"}
            ],
            "nets": [
                {"from": "mcu.d6", "to": "servo1__jst_board.BUS_A", "kind": "uart", "label": "TTL Bus"}
            ],
            "layout_3d": {
                "modules": {
                    "mcu": {"model": "xiao-esp32c3", "position_mm": [0, 0, 0]},
                    "servo1": {"model": "scs0009-servo", "position_mm": [50, 0, 0]},
                }
            },
        }
        w3d = compile_wiring_3d(manifest)
        comp_mods = [m for m in w3d["modules"] if m["role"] == "companion_part"]
        self.assertEqual(len(comp_mods), 1)
        self.assertEqual(comp_mods[0]["id"], "servo1__jst_board")
        self.assertEqual(comp_mods[0]["model"], "scs0009-servo__jst-board")
        # BOM cards must NOT double-count the companion board (1x procurement SKU)
        self.assertEqual(len(w3d["cards"]), 1)
        self.assertEqual(w3d["cards"][0]["sku"], "100067882")
        # Internal harness between servo1.SERVO_BUS and servo1__jst_board.JST_IN must be routed
        internal_wires = [w for w in w3d["wires"] if w.get("included_in_sku")]
        self.assertEqual(len(internal_wires), 1)
        self.assertEqual(w3d["qa"]["harness_reach_warning_count"], 0)

        # 2) Place companion board 220mm away (>150mm max_length_mm) -> HARNESS-REACH-01 warning
        manifest["layout_3d"]["modules"]["servo1__jst_board"] = {
            "model": "scs0009-servo__jst-board",
            "position_mm": [270, 0, 0],
        }
        w3d_far = compile_wiring_3d(manifest)
        self.assertEqual(w3d_far["qa"]["harness_reach_warning_count"], 1)


    def test_all_companion_multi_body_skus_expand_and_respect_omit_companions(self) -> None:
        for slug, comp_slug, max_len in (
            ("grove-speaker-plus", "grove-speaker-plus__speaker-box", 150.0),
            ("grove-125khz-rfid", "grove-125khz-rfid__coil", 150.0),
            ("grove-gps-air530", "grove-gps-air530__antenna", 120.0),
        ):
            manifest = {
                "title": f"{slug} Multi-Part Test",
                "mcu": {"id": "mcu", "name": "XIAO ESP32-C6", "model": "xiao-esp32c6"},
                "right_modules": [{"id": "mod1", "name": slug, "model": slug}],
                "nets": [],
                "layout_3d": {
                    "modules": {
                        "mcu": {"model": "xiao-esp32c6", "position_mm": [0, 0, 0]},
                        "mod1": {"model": slug, "position_mm": [50, 0, 0]},
                    }
                },
            }
            w3d = compile_wiring_3d(manifest)
            comps = [m for m in w3d["modules"] if m["role"] == "companion_part"]
            self.assertEqual(len(comps), 1, f"{slug} should auto-expand 1 companion")
            self.assertEqual(comps[0]["model"], comp_slug)
            internal_wires = [w for w in w3d["wires"] if w.get("included_in_sku")]
            self.assertEqual(len(internal_wires), 1, f"{slug} should route 1 internal harness")
            self.assertEqual(internal_wires[0]["max_length_mm"], max_len)

        # omit_companions suppresses auto-expansion & internal harness
        omit_manifest = {
            "title": "SCS0009 Omit Companion Test",
            "mcu": {"id": "mcu", "name": "XIAO ESP32-C6", "model": "xiao-esp32c6"},
            "right_modules": [{"id": "servo1", "name": "SCS0009", "model": "scs0009-servo"}],
            "nets": [],
            "layout_3d": {
                "modules": {
                    "mcu": {"model": "xiao-esp32c6", "position_mm": [0, 0, 0]},
                    "servo1": {
                        "model": "scs0009-servo",
                        "position_mm": [50, 0, 0],
                        "omit_companions": ["scs0009-servo__jst-board"],
                    },
                }
            },
        }
        w3d_omit = compile_wiring_3d(omit_manifest)
        self.assertEqual([m for m in w3d_omit["modules"] if m["role"] == "companion_part"], [])
        self.assertEqual([w for w in w3d_omit["wires"] if w.get("included_in_sku")], [])

if __name__ == "__main__":
    unittest.main()
