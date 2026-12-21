#!/usr/bin/env python3
"""Firmware Compile, SIL Host Unit-Test, Static Sanity & Mech/Pinmap Gate (ARCH v0.15).

Audits `firmware/` inside a project or shadow-eval workspace:
1. Detects `.ino`, `platformio.ini`, and `src/*.cpp`/`*.h` source files.
2. Runs lightweight static sanity checks (entry points, non-empty implementation).
3. Executes real C++ host Software-in-the-Loop (SIL) unit tests (`*test*.cpp`)
   using the system C++ compiler (`clang++` / `g++` / `c++`) and captures pass/fail.
4. If `pio`/`platformio` or `arduino-cli` is available locally, executes real MCU
   compilation; otherwise degrades gracefully to `SKIPPED_NO_TOOLCHAIN` for MCU
   while still grading real SIL host test execution.
5. Cross-checks firmware source against `mech-spec.json` (`FW-MECH-01` servo/actuator
   angle limits against `phys_min_deg`/`phys_max_deg` & `work_min_deg`/`work_max_deg`,
   `FW-MECH-02` declared `stall_protection` implementation parity) and optional
   `pinmap.yaml` / `wiring-manifest.json` (`FW-PIN-01` undeclared GPIO pins).

Usage:
    python3 tools/fab_gates/firmware_gate.py <workspace_dir> [--mech-spec design/mech-spec.json] [--pinmap pinmap.yaml]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


def _strip_c_comments(src: str) -> str:
    """Remove C/C++ /* ... */ and // ... comments while preserving line structure."""
    no_block = re.sub(r"/\*.*?\*/", " ", src, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", no_block)


def _extract_tokens(name: str) -> set[str]:
    """Extract lowercase identifier tokens (len >= 3) from an actuator name like 'lift_mg90s'."""
    raw = re.split(r"[^a-zA-Z0-9]+", name.lower())
    stop = {"servo", "motor", "stepper", "actuator", "mg90s", "sg90", "mg996r", "n20", "dc"}
    return {tok for tok in raw if len(tok) >= 3 and tok not in stop}


def check_mech_firmware_consistency(joined_src: str, mech_spec: dict[str, Any]) -> dict[str, Any]:
    """Cross-check firmware source against mech-spec.json actuator angle limits & stall protections.

    Rules:
      - FW-MECH-01 (FAIL): Servo `.write(angle)` or explicit angle constant exceeds
        `[phys_min_deg, phys_max_deg]` (risk of slamming physical end-stops).
      - FW-MECH-01W (WARN): Angle command inside physical limits but outside
        `[work_min_deg, work_max_deg]`.
      - FW-MECH-02 (FAIL/WARN): Declared `stall_protection` (`soft_limit`, `limit_switch`,
        `current_sense`, `timeout`) must have corresponding logic in firmware.
    """
    actuators = mech_spec.get("actuators") or []
    if not isinstance(actuators, list) or not actuators:
        return {
            "status": "SKIPPED",
            "errors": [],
            "warnings": [],
            "actuators_checked": 0,
            "commands_checked": 0,
        }

    code = _strip_c_comments(joined_src)
    errors: list[str] = []
    warnings: list[str] = []

    servo_acts: list[dict[str, Any]] = []
    for act in actuators:
        if not isinstance(act, dict):
            continue
        if act.get("phys_min_deg") is not None and act.get("phys_max_deg") is not None:
            servo_acts.append(act)

    commands_checked = 0
    if servo_acts:
        global_phys_min = min(float(a["phys_min_deg"]) for a in servo_acts)
        global_phys_max = max(float(a["phys_max_deg"]) for a in servo_acts)
        work_mins = [float(a["work_min_deg"]) for a in servo_acts if a.get("work_min_deg") is not None]
        work_maxs = [float(a["work_max_deg"]) for a in servo_acts if a.get("work_max_deg") is not None]
        global_work_min = min(work_mins) if work_mins else None
        global_work_max = max(work_maxs) if work_maxs else None

        def _match_actuator(identifier: str) -> dict[str, Any] | None:
            ident_low = identifier.lower()
            best: dict[str, Any] | None = None
            best_hits = 0
            for act in servo_acts:
                toks = _extract_tokens(str(act.get("name", "")))
                hits = sum(1 for t in toks if t in ident_low)
                if hits > best_hits:
                    best_hits = hits
                    best = act
            return best

        def _check_angle(label: str, angle: float, ident: str) -> None:
            nonlocal commands_checked
            commands_checked += 1
            matched = _match_actuator(ident)
            if matched is not None:
                pmin = float(matched["phys_min_deg"])
                pmax = float(matched["phys_max_deg"])
                wmin = float(matched["work_min_deg"]) if matched.get("work_min_deg") is not None else None
                wmax = float(matched["work_max_deg"]) if matched.get("work_max_deg") is not None else None
                scope = str(matched.get("name", "actuator"))
            else:
                pmin, pmax = global_phys_min, global_phys_max
                wmin, wmax = global_work_min, global_work_max
                scope = "servo envelope"

            if angle < pmin - 1e-6 or angle > pmax + 1e-6:
                errors.append(
                    f"[FW-MECH-01] {label}={angle:g}° exceeds {scope} physical limit [{pmin:g}°, {pmax:g}°]."
                )
            elif (wmin is not None and angle < wmin - 1e-6) or (wmax is not None and angle > wmax + 1e-6):
                warnings.append(
                    f"[FW-MECH-01W] {label}={angle:g}° is outside {scope} working range [{wmin:g}°, {wmax:g}°] "
                    f"(within physical [{pmin:g}°, {pmax:g}°])."
                )

        # 1) Direct servo.write(literal) calls
        for m in re.finditer(r"\b([A-Za-z_]\w*servo\w*)\s*\.\s*write\s*\(\s*(-?\d+(?:\.\d+)?)\s*\)", code, re.IGNORECASE):
            _check_angle(f"{m.group(1)}.write", float(m.group(2)), m.group(1))

        # 2) Explicit #define / const angle macros referencing *_DEG or *_ANGLE
        for m in re.finditer(
            r"#\s*define\s+([A-Za-z_]\w*(?:DEG|ANGLE)\w*)\s+\(?(-?\d+(?:\.\d+)?)\)?",
            code,
            re.IGNORECASE,
        ):
            name = m.group(1)
            # Skip pressure angle / step angle / gear geometry constants
            if any(skip in name.upper() for skip in ("PRESSURE", "STEP_ANGLE", "BAUD", "PWM", "FREQ")):
                continue
            _check_angle(f"#define {name}", float(m.group(2)), name)

        for m in re.finditer(
            r"\b(?:constexpr|const)\s+(?:int|float|double|int16_t|uint16_t|int32_t)\s+"
            r"([A-Za-z_]\w*(?:deg|angle)\w*)\s*=\s*(-?\d+(?:\.\d+)?)\s*;",
            code,
            re.IGNORECASE,
        ):
            name = m.group(1)
            if any(skip in name.upper() for skip in ("PRESSURE", "STEP_ANGLE", "BAUD", "PWM", "FREQ")):
                continue
            _check_angle(f"const {name}", float(m.group(2)), name)

    # FW-MECH-02: Stall protection parity
    declared_protections: set[str] = set()
    for act in actuators:
        if not isinstance(act, dict):
            continue
        sp = act.get("stall_protection")
        if isinstance(sp, str) and sp.strip():
            declared_protections.add(sp.strip().lower())
        elif isinstance(sp, list):
            for item in sp:
                if isinstance(item, str) and item.strip():
                    declared_protections.add(item.strip().lower())

    has_soft_limit = bool(
        re.search(r"\bconstrain\s*\(|\bstd::clamp\s*\(|\bclamp\s*\(", code)
        or (
            re.search(r"\b(?:min|max)\s*\(", code, re.IGNORECASE)
            and re.search(r"(?:MIN|MAX|LIMIT).*(?:DEG|ANGLE|POS|PULSE)", code, re.IGNORECASE)
        )
        or re.search(r"(?:<|<=|>|>=)\s*[A-Za-z_]\w*(?:MIN|MAX|LIMIT)", code, re.IGNORECASE)
    )
    has_limit_switch = bool(
        re.search(
            r"\b(?:digitalRead|attachInterrupt|INPUT_PULLUP)\b.*\b(?:LIMIT|ENDSTOP|HOME|SW)\w*|"
            r"\b(?:LIMIT|ENDSTOP|HOME_SW|HOMING)\w*\b",
            code,
            re.IGNORECASE,
        )
    )
    has_current_sense = bool(
        re.search(
            r"\b(?:INA219|INA226|INA3221|ACS712|getCurrent|current_mA|CURRENT_PIN|SENSE_PIN|STALL_CURRENT)\b|"
            r"\banalogRead\s*\([^)]*(?:CURR|SENSE|SHUNT|INA|ACS)",
            code,
            re.IGNORECASE,
        )
    )
    has_timeout = bool(
        re.search(r"\b(?:millis|micros|esp_task_wdt|wdt_enable|wdt_reset|TIMEOUT)\b", code, re.IGNORECASE)
    )

    if "soft_limit" in declared_protections and not has_soft_limit:
        errors.append(
            "[FW-MECH-02] mech-spec declares stall_protection='soft_limit', "
            "but firmware lacks angle/position clamping (constrain / std::clamp / MIN-MAX bounds)."
        )
    if any(p in declared_protections for p in ("limit_switch", "endstop")) and not has_limit_switch:
        errors.append(
            "[FW-MECH-02] mech-spec declares stall_protection='limit_switch'/'endstop', "
            "but firmware lacks limit-switch input/interrupt handling."
        )
    if "current_sense" in declared_protections and not has_current_sense:
        errors.append(
            "[FW-MECH-02] mech-spec declares stall_protection='current_sense', "
            "but firmware lacks INA219/ACS712/ADC current sensing logic."
        )
    if any(p in declared_protections for p in ("timeout", "watchdog")) and not has_timeout:
        warnings.append(
            "[FW-MECH-02W] mech-spec declares stall_protection='timeout'/'watchdog', "
            "but firmware does not reference millis()/micros()/watchdog."
        )

    # FW-MECH-03: Firmware servo stroke x gear ratio vs driven joint travel
    kin = mech_spec.get("kinematics")
    if isinstance(kin, dict):
        joints_map = {
            str(j["id"]): j
            for j in (kin.get("joints") or [])
            if isinstance(j, dict) and j.get("id")
        }
        fw_min_m = re.search(
            r"(?:#\s*define\s+SERVO_MIN_DEG\s+\(?(-?\d+(?:\.\d+)?)\)?|"
            r"\bkServoAt\w*Closed\w*\s*=\s*(-?\d+(?:\.\d+)?))",
            code,
            re.IGNORECASE,
        )
        fw_max_m = re.search(
            r"(?:#\s*define\s+SERVO_MAX_DEG\s+\(?(-?\d+(?:\.\d+)?)\)?|"
            r"\bkServoAt\w*Open\w*\s*=\s*(-?\d+(?:\.\d+)?))",
            code,
            re.IGNORECASE,
        )
        if fw_min_m and fw_max_m:
            fw_lo = float(fw_min_m.group(1) or fw_min_m.group(2))
            fw_hi = float(fw_max_m.group(1) or fw_max_m.group(2))
            fw_span = abs(fw_hi - fw_lo)
            for cpl in kin.get("couplings") or []:
                if not isinstance(cpl, dict):
                    continue
                drn = joints_map.get(str(cpl.get("driven_joint", "")))
                ratio = cpl.get("ratio")
                if drn is None or ratio is None:
                    continue
                rng = drn.get("range")
                if isinstance(rng, list) and len(rng) == 2:
                    req_span = abs(float(rng[1]) - float(rng[0]))
                    achievable = fw_span * abs(float(ratio))
                    if achievable + 0.5 < req_span:
                        errors.append(
                            f"[FW-MECH-03] Firmware servo stroke {fw_span:g}° ({fw_lo:g}°..{fw_hi:g}°) "
                            f"x coupling ratio {float(ratio):.4g} = {achievable:.1f}°, "
                            f"short of driven joint '{drn['id']}' required travel {req_span:g}°."
                        )

    if errors:
        status = "FAIL"
    elif warnings:
        status = "WARN"
    else:
        status = "PASS"

    return {
        "status": status,
        "errors": errors,
        "warnings": warnings,
        "actuators_checked": len(actuators),
        "commands_checked": commands_checked,
        "declared_stall_protections": sorted(declared_protections),
    }


def check_firmware_static_bugs(joined_src: str) -> dict[str, Any]:
    """Static checks for common Arduino/ESP32 .ino bugs missed by host-only C++ SIL tests.

    Rules:
      - FW-LIB-01 (FAIL): `#include <ESP32Servo.h>` paired with `ESP32Servo <var>`
        (the library class name is `Servo`, not `ESP32Servo`).
      - FW-BTN-01 (FAIL): Active-low button tracker double-inversion (helper negates
        raw pin level `pressed_ = !rawLevel` while caller passes `digitalRead(...) == LOW`).
    """
    code = _strip_c_comments(joined_src)
    errors: list[str] = []
    warnings: list[str] = []

    # FW-LIB-01: ESP32Servo class name typo
    if re.search(r"#\s*include\s*[<\"](?:ESP32Servo\.h)[>\"]", code):
        bad_decl = re.search(r"\bESP32Servo\s+[A-Za-z_]\w*\s*[;=(\[]", code)
        if bad_decl:
            errors.append(
                "[FW-LIB-01] '#include <ESP32Servo.h>' exposes class 'Servo', not 'ESP32Servo' "
                f"(found '{bad_decl.group(0).strip()}'); sketch will fail to compile on Arduino/PlatformIO."
            )

    # FW-BTN-01: Active-low button double-inversion between helper and .ino caller
    helper_inverts_raw = bool(
        re.search(
            r"\bpressed_\s*=\s*!\s*(?:raw\w*|stable_)\b|\b(?:isPressed|pressed)\s*=\s*!\s*raw\w*\b",
            code,
        )
    )
    caller_passes_eq_low = bool(
        re.search(
            r"\.\s*(?:begin|poll|update)\s*\(\s*digitalRead\s*\([^)]*\)\s*==\s*LOW",
            code,
        )
        or (
            re.search(r"\b(?:bool|auto)\s+(pressed|btnPressed|isPressed)\s*=\s*\(?\s*digitalRead\s*\([^)]*\)\s*==\s*LOW", code)
            and re.search(r"\.\s*(?:begin|poll)\s*\(\s*(?:pressed|btnPressed|isPressed)\b", code)
        )
    )
    if helper_inverts_raw and caller_passes_eq_low:
        errors.append(
            "[FW-BTN-01] Active-low button double-inversion detected: helper already inverts raw pin level "
            "(`pressed = !rawLevel`), while caller passes `digitalRead(...) == LOW`; an unpressed "
            "INPUT_PULLUP button will falsely register as held pressed."
        )

    return {
        "status": "FAIL" if errors else ("WARN" if warnings else "PASS"),
        "errors": errors,
        "warnings": warnings,
    }


def _extract_declared_pins(pinmap_path: Path) -> set[int]:
    """Extract declared integer GPIO pin numbers from pinmap.yaml or wiring-manifest.json."""
    text = pinmap_path.read_text(encoding="utf-8", errors="ignore")
    pins: set[int] = set()
    if pinmap_path.suffix.lower() == ".json":
        try:
            data = json.loads(text)
            raw_json = json.dumps(data)
        except Exception:
            raw_json = text
        for m in re.finditer(r'(?:"(?:gpio|pin|mcu_pin|pin_num)"\s*:\s*"?(?:GPIO|IO|D)?(\d{1,2})"?|\bGPIO(\d{1,2})\b)', raw_json, re.IGNORECASE):
            val = m.group(1) or m.group(2)
            if val is not None:
                pins.add(int(val))
    else:
        for m in re.finditer(r"(?:\b(?:gpio|pin|mcu_pin)\s*:\s*['\"]?(?:GPIO|IO|D)?(\d{1,2})\b|\bGPIO(\d{1,2})\b)", text, re.IGNORECASE):
            val = m.group(1) or m.group(2)
            if val is not None:
                pins.add(int(val))
    return pins


def check_pinmap_firmware_consistency(joined_src: str, pinmap_path: Path) -> dict[str, Any]:
    """Cross-check literal GPIO pin numbers in firmware against pinmap.yaml / wiring-manifest.json."""
    declared = _extract_declared_pins(pinmap_path)
    if not declared:
        return {
            "status": "SKIPPED",
            "warnings": [],
            "declared_pins": [],
            "firmware_literal_pins": [],
            "undeclared_pins": [],
        }

    code = _strip_c_comments(joined_src)
    used_pins: set[int] = set()
    for m in re.finditer(
        r"\b(?:pinMode|digitalWrite|digitalRead|analogRead|analogWrite)\s*\(\s*(\d{1,2})\b|"
        r"\.\s*attach\s*\(\s*(\d{1,2})\b",
        code,
    ):
        val = m.group(1) or m.group(2)
        if val is not None:
            used_pins.add(int(val))

    undeclared = sorted(used_pins - declared)
    warnings: list[str] = []
    if undeclared:
        warnings.append(
            f"[FW-PIN-01] Firmware uses literal GPIO pin(s) {undeclared} not declared in {pinmap_path.name} "
            f"(declared: {sorted(declared)})."
        )

    return {
        "status": "WARN" if warnings else "PASS",
        "warnings": warnings,
        "declared_pins": sorted(declared),
        "firmware_literal_pins": sorted(used_pins),
        "undeclared_pins": undeclared,
    }


def _find_executable(names: tuple[str, ...], fallback_paths: tuple[Path, ...]) -> str | None:
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    for cand in fallback_paths:
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand)
    return None


def _find_toolchains() -> dict[str, str | None]:
    home = Path.home()
    return {
        "pio": _find_executable(
            ("pio", "platformio"),
            (
                home / ".platformio" / "penv" / "bin" / "pio",
                home / ".platformio" / "penv" / "bin" / "platformio",
                Path("/opt/homebrew/bin/pio"),
                Path("/usr/local/bin/pio"),
                home / ".local" / "bin" / "pio",
            ),
        ),
        "arduino_cli": _find_executable(
            ("arduino-cli",),
            (
                Path("/opt/homebrew/bin/arduino-cli"),
                Path("/usr/local/bin/arduino-cli"),
                home / ".local" / "bin" / "arduino-cli",
            ),
        ),
        "cxx": shutil.which("clang++") or shutil.which("g++") or shutil.which("c++"),
    }


def _check_pio_artifact_freshness(fw_dir: Path, watched_files: list[Path]) -> dict[str, Any]:
    """Verify `.pio/build/*/firmware.bin` (or .elf/.hex) exists, is non-empty, and is not older than sources."""
    build_root = fw_dir / ".pio" / "build"
    if not build_root.is_dir():
        return {"found": False, "is_fresh": False, "path": None, "size_bytes": 0}
    candidates: list[Path] = []
    for ext in ("firmware.bin", "firmware.hex", "firmware.elf"):
        candidates.extend(sorted(build_root.glob(f"*/{ext}")))
    if not candidates:
        return {"found": False, "is_fresh": False, "path": None, "size_bytes": 0}
    newest = max(candidates, key=lambda p: p.stat().st_mtime)
    size_bytes = newest.stat().st_size
    latest_src_mtime = max((p.stat().st_mtime for p in watched_files if p.exists()), default=0.0)
    is_fresh = size_bytes > 0 and (newest.stat().st_mtime + 2.0 >= latest_src_mtime)
    return {
        "found": True,
        "is_fresh": is_fresh,
        "path": str(newest.relative_to(fw_dir)),
        "size_bytes": size_bytes,
    }


def _run_host_sil_tests(fw_dir: Path, cpp_files: list[Path], cxx: str | None) -> dict[str, Any]:
    """Compile and execute C++ host unit tests (*test*.cpp with int main) using local C++ compiler."""
    test_files = [
        p for p in cpp_files
        if "test" in p.name.lower() and re.search(r"\bint\s+main\s*\(", p.read_text(encoding="utf-8", errors="ignore"))
    ]
    if not test_files:
        return {"status": "NO_HOST_TESTS", "test_file": None, "output_tail": ""}
    if not cxx:
        return {"status": "SKIPPED_NO_CXX", "test_file": test_files[0].name, "output_tail": ""}

    tf = test_files[0]
    tf_text = tf.read_text(encoding="utf-8", errors="ignore")
    included_cpp_names = {
        Path(m).name for m in re.findall(r'#include\s*["<]([^">]+\.cpp)[">]', tf_text)
    }
    inc_dirs: list[Path] = [fw_dir, tf.parent]
    for sub in ("src", "include", "test"):
        d = fw_dir / sub
        if d.is_dir():
            inc_dirs.append(d)
    lib_root = fw_dir / "lib"
    lib_cpps: list[Path] = []
    if lib_root.is_dir():
        for d in sorted(lib_root.rglob("*")):
            if d.is_dir() and d.name in ("src", "include"):
                inc_dirs.append(d)
            elif d.is_file() and d.suffix == ".cpp" and d.name not in included_cpp_names:
                txt = d.read_text(encoding="utf-8", errors="ignore")
                if not re.search(r"#include\s*<Arduino\.h>", txt):
                    lib_cpps.append(d)

    seen: set[Path] = set()
    inc_flags: list[str] = []
    for d in inc_dirs:
        rd = d.resolve()
        if rd not in seen:
            seen.add(rd)
            inc_flags.extend(["-I", str(rd)])

    with tempfile.TemporaryDirectory() as td:
        bin_path = Path(td) / "host_test_runner"
        cmd = [cxx, "-std=c++17", "-Wall", *inc_flags, str(tf), *[str(p) for p in lib_cpps], "-o", str(bin_path)]
        comp = subprocess.run(cmd, capture_output=True, text=True)
        if comp.returncode != 0:
            return {
                "status": "COMPILE_FAIL",
                "test_file": str(tf.relative_to(fw_dir)),
                "output_tail": (comp.stdout + "\n" + comp.stderr).strip()[-500:],
            }
        try:
            run = subprocess.run([str(bin_path)], capture_output=True, text=True, timeout=10)
            out = (run.stdout + "\n" + run.stderr).strip()[-500:]
            return {
                "status": "PASS" if run.returncode == 0 else "FAIL",
                "test_file": str(tf.relative_to(fw_dir)),
                "output_tail": out,
            }
        except subprocess.TimeoutExpired:
            return {"status": "TIMEOUT", "test_file": str(tf.relative_to(fw_dir)), "output_tail": "Test timed out (>10s)"}


def run_firmware_gate(
    workspace_dir: Path,
    fqbn: str = "esp32:esp32:XIAO_ESP32S3",
    mech_spec_path: Path | None = None,
    pinmap_path: Path | None = None,
) -> dict[str, Any]:
    """Audit firmware sources, run real C++ SIL host tests, run MCU compilation, and check mech/pinmap consistency."""
    ws = workspace_dir.resolve()
    fw_dir = ws / "firmware"
    if not fw_dir.exists():
        return {"status": "EMPTY", "source_files": [], "error": "Missing firmware/ directory"}

    def _not_pio_internal(p: Path) -> bool:
        return ".pio" not in p.relative_to(fw_dir).parts

    ino_files = [p for p in sorted(fw_dir.rglob("*.ino")) if _not_pio_internal(p)]
    cpp_files = [p for p in sorted(fw_dir.rglob("*.cpp")) if _not_pio_internal(p)]
    h_files = [p for p in sorted(fw_dir.rglob("*.h")) + sorted(fw_dir.rglob("*.hpp")) if _not_pio_internal(p)]
    pio_ini = fw_dir / "platformio.ini"
    all_src = ino_files + cpp_files + h_files

    if not all_src:
        return {"status": "EMPTY", "source_files": [], "error": "No C/C++/Arduino source files in firmware/"}

    joined = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in all_src)
    has_arduino_entry = bool(re.search(r"\bvoid\s+setup\s*\(", joined) and re.search(r"\bvoid\s+loop\s*\(", joined))
    has_cpp_main = bool(re.search(r"\bint\s+main\s*\(", joined))
    has_host_tests = any("test" in p.name.lower() for p in cpp_files)

    static_ok = (has_arduino_entry or has_cpp_main) and len(joined.strip()) > 200
    toolchains = _find_toolchains()

    # 1. Real SIL host C++ test compilation & execution
    sil_res = _run_host_sil_tests(fw_dir, cpp_files, toolchains["cxx"])

    # 2. Real MCU compilation if PlatformIO / arduino-cli is installed
    compile_status = "SKIPPED_NO_TOOLCHAIN"
    compiler_used = None
    compiler_path = None
    compile_log = ""
    artifact_info: dict[str, Any] | None = None

    if pio_ini.exists() and toolchains["pio"]:
        compiler_used = "platformio"
        compiler_path = toolchains["pio"]
        res = subprocess.run([toolchains["pio"], "run", "-d", str(fw_dir)], capture_output=True, text=True)
        compile_log = (res.stdout + "\n" + res.stderr).strip()[-600:]
        if res.returncode == 0:
            artifact_info = _check_pio_artifact_freshness(fw_dir, all_src + [pio_ini])
            compile_status = "PASS" if artifact_info["is_fresh"] else "FAIL_STALE_ARTIFACT"
        else:
            compile_status = "FAIL"
    elif ino_files and toolchains["arduino_cli"]:
        compiler_used = "arduino-cli"
        compiler_path = toolchains["arduino_cli"]
        sketch_dir = ino_files[0].parent
        res = subprocess.run(
            [toolchains["arduino_cli"], "compile", "--fqbn", fqbn, str(sketch_dir)],
            capture_output=True,
            text=True,
        )
        compile_status = "PASS" if res.returncode == 0 else "FAIL"
        compile_log = (res.stdout + "\n" + res.stderr).strip()[-600:]

    # 3. Cross-domain mechanical consistency check (auto-discover if not passed)
    resolved_mech = mech_spec_path
    if resolved_mech is None:
        for cand in (ws / "design" / "mech-spec.json", ws / "mech-spec.json"):
            if cand.is_file():
                resolved_mech = cand
                break

    mech_consistency: dict[str, Any] = {"status": "SKIPPED", "errors": [], "warnings": []}
    if resolved_mech is not None and resolved_mech.is_file():
        try:
            mech_data = json.loads(resolved_mech.read_text(encoding="utf-8"))
            mech_consistency = check_mech_firmware_consistency(joined, mech_data)
            mech_consistency["mech_spec"] = str(resolved_mech)
        except Exception as exc:
            mech_consistency = {
                "status": "FAIL",
                "errors": [f"Failed to parse mech-spec {resolved_mech}: {exc}"],
                "warnings": [],
            }

    # 4. Cross-domain pinmap consistency check (auto-discover if not passed)
    resolved_pinmap = pinmap_path
    if resolved_pinmap is None:
        for cand in (
            ws / "pinmap.yaml",
            ws / "design" / "pinmap.yaml",
            ws / "wiring-manifest.json",
            ws / "design" / "wiring-manifest.json",
        ):
            if cand.is_file():
                resolved_pinmap = cand
                break

    pinmap_consistency: dict[str, Any] = {"status": "SKIPPED", "warnings": []}
    if resolved_pinmap is not None and resolved_pinmap.is_file():
        pinmap_consistency = check_pinmap_firmware_consistency(joined, resolved_pinmap)
        pinmap_consistency["pinmap"] = str(resolved_pinmap)

    # 5. Arduino/ESP32 .ino static bug checks (FW-LIB-01, FW-BTN-01)
    static_checks = check_firmware_static_bugs(joined)

    if (
        compile_status in ("FAIL", "FAIL_STALE_ARTIFACT")
        or sil_res["status"] in ("FAIL", "COMPILE_FAIL", "TIMEOUT")
        or mech_consistency["status"] == "FAIL"
        or static_checks["status"] == "FAIL"
    ):
        overall = "FAIL"
    elif compile_status == "PASS":
        overall = "PASS"
    elif sil_res["status"] == "PASS" and static_ok:
        overall = "PASS_SIL_HOST"
    else:
        overall = "SKIPPED_NO_TOOLCHAIN" if static_ok else "FAIL_STATIC"

    return {
        "status": overall,
        "static_sanity_ok": static_ok,
        "static_checks": static_checks,
        "has_arduino_entry": has_arduino_entry,
        "has_cpp_main": has_cpp_main,
        "has_host_tests": has_host_tests,
        "has_platformio_ini": pio_ini.exists(),
        "host_sil_tests": sil_res,
        "mech_consistency": mech_consistency,
        "pinmap_consistency": pinmap_consistency,
        "source_count": len(all_src),
        "source_files": [str(p.relative_to(ws)) for p in all_src[:12]],
        "compiler_used": compiler_used,
        "compiler_path": compiler_path,
        "compile_status": compile_status,
        "firmware_artifact": artifact_info,
        "compile_log_tail": compile_log,
        "install_hint": "Install `brew install arduino-cli` (and `arduino-cli core install esp32:esp32`) or `pip install platformio` to enable real MCU compilation.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Firmware Compile, SIL Host Unit-Test, Static Sanity & Mech/Pinmap Consistency Gate"
    )
    parser.add_argument("workspace_dir", help="Project workspace directory containing firmware/")
    parser.add_argument("--fqbn", default="esp32:esp32:XIAO_ESP32S3", help="Arduino CLI FQBN (when compiling .ino)")
    parser.add_argument("--mech-spec", default=None, help="Optional path to mech-spec.json for FW-MECH-01/02 checks")
    parser.add_argument("--pinmap", default=None, help="Optional path to pinmap.yaml or wiring-manifest.json for FW-PIN-01")
    parser.add_argument(
        "--require-compile",
        action="store_true",
        help="Require real MCU compilation (exit 1 on PASS_SIL_HOST or SKIPPED_NO_TOOLCHAIN)",
    )
    parser.add_argument(
        "--allow-no-toolchain",
        action="store_true",
        help="Allow SKIPPED_NO_TOOLCHAIN without SIL tests to exit 0 (not recommended for release)",
    )
    args = parser.parse_args()

    res = run_firmware_gate(
        Path(args.workspace_dir),
        fqbn=args.fqbn,
        mech_spec_path=Path(args.mech_spec) if args.mech_spec else None,
        pinmap_path=Path(args.pinmap) if args.pinmap else None,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    status = res["status"]
    if args.require_compile:
        return 0 if status == "PASS" else 1
    if status in ("PASS", "PASS_SIL_HOST"):
        return 0
    if status == "SKIPPED_NO_TOOLCHAIN" and args.allow_no_toolchain:
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
