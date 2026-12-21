#!/usr/bin/env python3
"""Unit tests for tools/fab_gates/firmware_gate.py."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.fab_gates.firmware_gate import (
    check_firmware_static_bugs,
    check_mech_firmware_consistency,
    check_pinmap_firmware_consistency,
    run_firmware_gate,
)


def _sample_mech_spec() -> dict:
    return {
        "actuators": [
            {
                "name": "lift_mg90s",
                "type": "servo",
                "phys_min_deg": 0.0,
                "phys_max_deg": 180.0,
                "work_min_deg": 10.0,
                "work_max_deg": 170.0,
                "stall_protection": ["soft_limit", "current_sense"],
            },
            {
                "name": "rotate_mg90s",
                "type": "servo",
                "phys_min_deg": 0.0,
                "phys_max_deg": 180.0,
                "work_min_deg": 25.0,
                "work_max_deg": 155.0,
                "stall_protection": ["soft_limit"],
            },
        ]
    }


class TestMechFirmwareConsistency(unittest.TestCase):
    def test_valid_firmware_passes_mech_checks(self) -> None:
        src = """
        #include <ESP32Servo.h>
        #include <Adafruit_INA219.h>
        #define LIFT_MIN_DEG 10
        #define LIFT_MAX_DEG 170
        Adafruit_INA219 ina219;
        Servo liftServo;
        Servo rotateServo;
        void setup() {
            liftServo.attach(5);
            rotateServo.attach(6);
            liftServo.write(90);
            rotateServo.write(90);
        }
        void loop() {
            int target = constrain(120, LIFT_MIN_DEG, LIFT_MAX_DEG);
            if (ina219.getCurrent_mA() > 650.0) { return; }
            liftServo.write(target);
        }
        """
        res = check_mech_firmware_consistency(src, _sample_mech_spec())
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(res["errors"], [])
        self.assertEqual(res["warnings"], [])
        self.assertGreaterEqual(res["commands_checked"], 4)

    def test_angle_exceeding_physical_limit_fails(self) -> None:
        src = """
        #define LIFT_MAX_DEG 195
        void loop() {
            int x = constrain(100, 10, 170);
            float ma = ina219.getCurrent_mA();
            liftServo.write(185);
        }
        """
        res = check_mech_firmware_consistency(src, _sample_mech_spec())
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(any("FW-MECH-01" in e and "185" in e for e in res["errors"]))
        self.assertTrue(any("FW-MECH-01" in e and "195" in e for e in res["errors"]))

    def test_angle_outside_working_range_warns(self) -> None:
        src = """
        void loop() {
            int x = constrain(100, 10, 170);
            float ma = ina219.getCurrent_mA();
            liftServo.write(5);
        }
        """
        res = check_mech_firmware_consistency(src, _sample_mech_spec())
        self.assertEqual(res["status"], "WARN")
        self.assertEqual(res["errors"], [])
        self.assertTrue(any("FW-MECH-01W" in w for w in res["warnings"]))

    def test_missing_stall_protections_fail(self) -> None:
        src = """
        void setup() { liftServo.attach(5); }
        void loop() { liftServo.write(90); }
        """
        res = check_mech_firmware_consistency(src, _sample_mech_spec())
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(any("soft_limit" in e for e in res["errors"]))
        self.assertTrue(any("current_sense" in e for e in res["errors"]))

    def test_comments_do_not_trigger_false_positives(self) -> None:
        src = """
        // liftServo.write(250);  // old comment should be ignored
        /* #define LIFT_MAX_DEG 999 */
        void loop() {
            int t = constrain(90, 10, 170);
            float ma = ina219.getCurrent_mA();
            liftServo.write(90);
        }
        """
        res = check_mech_firmware_consistency(src, _sample_mech_spec())
        self.assertEqual(res["status"], "PASS")

    def test_limit_switch_protection_check(self) -> None:
        spec = {
            "actuators": [
                {
                    "name": "z_axis_stepper",
                    "type": "stepper",
                    "stall_protection": ["limit_switch"],
                }
            ]
        }
        res_fail = check_mech_firmware_consistency("void loop() { step(); }", spec)
        self.assertEqual(res_fail["status"], "FAIL")
        self.assertTrue(any("limit_switch" in e for e in res_fail["errors"]))

        res_pass = check_mech_firmware_consistency(
            "const int LIMIT_SW_PIN = 4; void loop() { if (digitalRead(LIMIT_SW_PIN) == LOW) stop(); }",
            spec,
        )
        self.assertEqual(res_pass["status"], "PASS")


class TestPinmapFirmwareConsistency(unittest.TestCase):
    def test_pinmap_yaml_warns_on_undeclared_pin(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pm = Path(td) / "pinmap.yaml"
            pm.write_text("pins:\n  lift_servo: GPIO5\n  rotate_servo: GPIO6\n", encoding="utf-8")
            src = "void setup() { pinMode(5, OUTPUT); pinMode(12, OUTPUT); liftServo.attach(6); }"
            res = check_pinmap_firmware_consistency(src, pm)
            self.assertEqual(res["status"], "WARN")
            self.assertEqual(res["undeclared_pins"], [12])

    def test_wiring_manifest_json_passes_when_all_declared(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            wm = Path(td) / "wiring-manifest.json"
            wm.write_text(json.dumps({"connections": [{"mcu_pin": "GPIO5"}, {"mcu_pin": "GPIO6"}]}), encoding="utf-8")
            src = "void setup() { pinMode(5, OUTPUT); liftServo.attach(6); }"
            res = check_pinmap_firmware_consistency(src, wm)
            self.assertEqual(res["status"], "PASS")
            self.assertEqual(res["undeclared_pins"], [])


class TestRunFirmwareGateIntegration(unittest.TestCase):
    def test_missing_firmware_dir_returns_empty(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = run_firmware_gate(Path(td))
            self.assertEqual(res["status"], "EMPTY")

    def test_host_sil_test_passes_and_mech_fail_overrides_overall(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            fw = ws / "firmware"
            (fw / "src").mkdir(parents=True)
            (fw / "test").mkdir(parents=True)
            (ws / "design").mkdir(parents=True)

            (fw / "src" / "main.ino").write_text(
                """
                #include <Arduino.h>
                // Minimal sketch body with enough length for static sanity check
                void setup() {
                    Serial.begin(115200);
                    pinMode(5, OUTPUT);
                    liftServo.attach(5);
                }
                void loop() {
                    // Exceeds physical limit 180 and lacks stall protections!
                    liftServo.write(210);
                    delay(50);
                }
                """,
                encoding="utf-8",
            )
            (fw / "test" / "test_logic.cpp").write_text(
                "#include <cassert>\nint main() { assert(1 + 1 == 2); return 0; }\n",
                encoding="utf-8",
            )
            (ws / "design" / "mech-spec.json").write_text(
                json.dumps(_sample_mech_spec()), encoding="utf-8"
            )

            # Stub out MCU toolchains so test is deterministic across machines
            with mock.patch(
                "tools.fab_gates.firmware_gate._find_toolchains",
                return_value={"pio": None, "arduino_cli": None, "cxx": "/usr/bin/clang++"},
            ):
                res = run_firmware_gate(ws)
                self.assertEqual(res["mech_consistency"]["status"], "FAIL")
                self.assertEqual(res["status"], "FAIL")

    def test_host_sil_pass_with_clean_mech_spec(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            fw = ws / "firmware"
            (fw / "src").mkdir(parents=True)
            (fw / "test").mkdir(parents=True)
            (ws / "design").mkdir(parents=True)

            (fw / "src" / "main.ino").write_text(
                """
                #include <Arduino.h>
                #define LIFT_MIN_DEG 10
                #define LIFT_MAX_DEG 170
                void setup() {
                    Serial.begin(115200);
                    pinMode(5, OUTPUT);
                    liftServo.attach(5);
                }
                void loop() {
                    int target = constrain(90, LIFT_MIN_DEG, LIFT_MAX_DEG);
                    if (ina219.getCurrent_mA() < 700.0) {
                        liftServo.write(target);
                    }
                    delay(50);
                }
                """,
                encoding="utf-8",
            )
            (fw / "test" / "test_logic.cpp").write_text(
                "#include <cassert>\nint main() { assert(2 * 3 == 6); return 0; }\n",
                encoding="utf-8",
            )
            (ws / "design" / "mech-spec.json").write_text(
                json.dumps(_sample_mech_spec()), encoding="utf-8"
            )

            import shutil
            cxx = shutil.which("clang++") or shutil.which("g++") or shutil.which("c++")
            with mock.patch(
                "tools.fab_gates.firmware_gate._find_toolchains",
                return_value={"pio": None, "arduino_cli": None, "cxx": cxx},
            ):
                res = run_firmware_gate(ws)
                self.assertEqual(res["mech_consistency"]["status"], "PASS")
                if cxx:
                    self.assertEqual(res["host_sil_tests"]["status"], "PASS")
                    self.assertEqual(res["status"], "PASS_SIL_HOST")
                else:
                    self.assertEqual(res["status"], "SKIPPED_NO_TOOLCHAIN")


class TestFirmwareStaticAndStrokeRules(unittest.TestCase):
    def test_esp32servo_class_typo_fails_fw_lib_01(self) -> None:
        bad = "#include <ESP32Servo.h>\nstatic ESP32Servo lidServo;\nvoid setup(){}\nvoid loop(){}\n"
        res = check_firmware_static_bugs(bad)
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(any("FW-LIB-01" in e for e in res["errors"]))

        good = "#include <ESP32Servo.h>\nstatic Servo lidServo;\nvoid setup(){}\nvoid loop(){}\n"
        self.assertEqual(check_firmware_static_bugs(good)["status"], "PASS")

    def test_button_double_inversion_fails_fw_btn_01(self) -> None:
        bad = """
        class ButtonTracker {
          void begin(bool rawLevel) { pressed_ = !rawLevel; }
        };
        void setup() { button.begin(digitalRead(PIN_BTN) == LOW); }
        """
        res = check_firmware_static_bugs(bad)
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(any("FW-BTN-01" in e for e in res["errors"]))

        good = """
        class ButtonTracker {
          void begin(bool rawLevel) { pressed_ = !rawLevel; }
        };
        void setup() { button.begin(digitalRead(PIN_BTN)); }
        """
        self.assertEqual(check_firmware_static_bugs(good)["status"], "PASS")

    def test_firmware_stroke_ratio_shortfall_fails_fw_mech_03(self) -> None:
        spec = {
            "actuators": [{
                "name": "lid_mg90s",
                "type": "servo",
                "phys_min_deg": 0.0,
                "phys_max_deg": 180.0,
                "work_min_deg": 5.0,
                "work_max_deg": 140.0,
                "stall_protection": "soft_limit",
            }],
            "kinematics": {
                "joints": [{"id": "lid_hinge", "range": [0.0, 90.0]}],
                "couplings": [{"driver_joint": "servo_drive", "driven_joint": "lid_hinge", "ratio": 24.0 / 36.0}],
            },
        }
        short_src = "#define SERVO_MIN_DEG 5\n#define SERVO_MAX_DEG 135\nvoid loop(){ int x = constrain(90, 5, 135); }"
        res = check_mech_firmware_consistency(short_src, spec)
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(any("FW-MECH-03" in e for e in res["errors"]))

        ok_src = "#define SERVO_MIN_DEG 5\n#define SERVO_MAX_DEG 140\nvoid loop(){ int x = constrain(90, 5, 140); }"
        self.assertEqual(check_mech_firmware_consistency(ok_src, spec)["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
