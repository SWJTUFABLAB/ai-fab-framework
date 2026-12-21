#!/usr/bin/env python3
"""Zero-Dependency Environment Diagnostics for AI Digital Fabrication.

Checks local Python, 3D CAD/DFM, KiCad 9 EDA, C++/MCU firmware compilers,
and Visual QA tools, then prints a Gate Readiness Matrix with OS-specific
installation hints.

Usage:
    python3 scripts/doctor.py
    python3 scripts/doctor.py --json
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def _run_ver(cmd: list[str]) -> str | None:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=6)
        out = (r.stdout.strip() or r.stderr.strip()).splitlines()
        return out[0][:120] if out else f"exit={r.returncode}"
    except Exception:
        return None


def _find_binary(names: list[str], extra_paths: list[str] | None = None) -> str | None:
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    for ep in extra_paths or []:
        if os.path.exists(ep):
            return ep
    return None


def _has_py_module(mod: str) -> bool:
    return importlib.util.find_spec(mod) is not None


def _install_hint(tool_id: str, sys_name: str) -> str:
    is_mac = sys_name == "Darwin"
    is_win = sys_name == "Windows"
    hints = {
        "kicad_cli": (
            "brew install --cask kicad  (或官网下载 KiCad 9: https://www.kicad.org/download/)"
            if is_mac
            else "winget install KiCad.KiCad  (或官网下载 KiCad 9: https://www.kicad.org/download/)"
            if is_win
            else "sudo apt install kicad  (推荐 KiCad 9 PPA: https://www.kicad.org/download/linux/)"
        ),
        "cpp_compiler": (
            "xcode-select --install"
            if is_mac
            else "winget install LLVM.LLVM  (或安装 MSYS2 MinGW g++)"
            if is_win
            else "sudo apt install build-essential"
        ),
        "mcu_compiler": "pip install platformio  (或安装 arduino-cli: https://arduino.github.io/arduino-cli/)",
        "manifold3d": "pip install manifold3d",
        "build123d": "pip install build123d  (可选，仅导出 ISO STEP 需要)",
        "sculta": "下载原生二进制 https://github.com/wrong-nebula/sculta/releases 至 ~/.local/bin/sculta，或使用 npx -y sculta-3d@0.4.7（GPL-3.0 仅外部子进程调用）",
        "playwright": "pip install playwright && python3 -m playwright install chromium",
    }
    return hints.get(tool_id, "")


def run_diagnostics(profile: str | None = None) -> dict[str, Any]:
    sys_name = platform.system()
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    py_ok = sys.version_info >= (3, 9)

    git_bin = _find_binary(["git"])
    git_ver = _run_ver([git_bin, "--version"]) if git_bin else None

    kicad_cli = _find_binary(
        ["kicad-cli"],
        [
            "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli",
            r"C:\Program Files\KiCad\9.0\bin\kicad-cli.exe",
            r"C:\Program Files\KiCad\8.0\bin\kicad-cli.exe",
            "/usr/bin/kicad-cli",
            "/usr/local/bin/kicad-cli",
        ],
    )
    kicad_ver = _run_ver([kicad_cli, "--version"]) if kicad_cli else None

    kicad_py = _find_binary(
        [],
        [
            "/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3",
            r"C:\Program Files\KiCad\9.0\bin\python.exe",
        ],
    )
    if not kicad_py and _has_py_module("pcbnew"):
        kicad_py = sys.executable

    cpp_bin = _find_binary(["clang++", "g++"])
    cpp_ver = _run_ver([cpp_bin, "--version"]) if cpp_bin else None

    pio_bin = _find_binary(["pio", "platformio"], [str(Path.home() / ".platformio/penv/bin/pio")])
    pio_ver = _run_ver([pio_bin, "--version"]) if pio_bin else None

    arduino_bin = _find_binary(["arduino-cli"])
    arduino_ver = _run_ver([arduino_bin, "version"]) if arduino_bin else None

    has_manifold = _has_py_module("manifold3d")
    has_build123d = _has_py_module("build123d")
    has_playwright = _has_py_module("playwright")
    has_trimesh = _has_py_module("trimesh")

    # Stage 1 concept image-generation capability probe (v0.12.0)
    render_cap: dict[str, Any] = {
        "available": False,
        "mode": "clay_fallback",
        "provider": None,
        "model": None,
        "reason": "未检测到生图 API Key，自动降级为 1:1 工业灰模（clay_fallback）",
        "setup_hint": "配置 GEMINI_API_KEY / OPENAI_API_KEY 后可启用 guided_i2i 材质写实效果图",
    }
    try:
        tools_dir = str(Path(__file__).resolve().parent.parent / "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        from fab_render.concept_render import detect_image_capability  # type: ignore
        render_cap = detect_image_capability()
    except Exception:
        pass

    repo_root = Path(__file__).resolve().parent.parent
    models_manifest = repo_root / "catalog" / "models" / "manifest.json"
    cots_3d_count = 0
    cots_3d_calibrated = 0
    if models_manifest.is_file():
        try:
            mdata = json.loads(models_manifest.read_text(encoding="utf-8"))
            mlist = mdata.get("models") or []
            cots_3d_count = len(mlist)
            for item in mlist:
                mp = repo_root / "catalog" / "models" / str(item.get("meta") or "")
                if mp.is_file():
                    if json.loads(mp.read_text(encoding="utf-8")).get("ports"):
                        cots_3d_calibrated += 1
        except Exception:
            pass

    sculta_env = os.environ.get("SCULTA_BIN")
    sculta_extra = [str(Path.home() / ".local/bin/sculta")]
    if sculta_env:
        sculta_extra.insert(0, sculta_env)
    sculta_bin = _find_binary(["sculta"], sculta_extra)
    sculta_ver = _run_ver([sculta_bin, "--version"]) if sculta_bin else None
    npx_bin = _find_binary(["npx"])

    checks = [
        {
            "id": "python",
            "name": "Python (>=3.9)",
            "tier": "required",
            "ok": py_ok,
            "path": sys.executable,
            "version": py_ver,
            "hint": "" if py_ok else "请升级至 Python 3.9+",
        },
        {
            "id": "git",
            "name": "Git",
            "tier": "required",
            "ok": bool(git_bin),
            "path": git_bin or "",
            "version": git_ver or "",
            "hint": "" if git_bin else "请安装 Git",
        },
        {
            "id": "cots_3d_library",
            "name": "COTS 3D Model Library (catalog/models/manifest.json)",
            "tier": "required",
            "ok": cots_3d_count > 0,
            "path": str(models_manifest) if cots_3d_count > 0 else "",
            "version": f"{cots_3d_count} GLB models ({cots_3d_calibrated} calibrated ports)" if cots_3d_count > 0 else "",
            "hint": "" if cots_3d_count > 0 else "请检查 catalog/models/manifest.json",
        },
        {
            "id": "kicad_cli",
            "name": "KiCad 9 CLI (ERC/DRC/Gerber/SVG)",
            "tier": "recommended",
            "ok": bool(kicad_cli),
            "path": kicad_cli or "",
            "version": kicad_ver or "",
            "hint": "" if kicad_cli else _install_hint("kicad_cli", sys_name),
        },
        {
            "id": "kicad_python",
            "name": "KiCad Python pcbnew (ZONE_FILLER)",
            "tier": "recommended",
            "ok": bool(kicad_py),
            "path": kicad_py or "",
            "version": "pcbnew available" if kicad_py else "",
            "hint": "" if kicad_py else _install_hint("kicad_cli", sys_name),
        },
        {
            "id": "cpp_compiler",
            "name": "C++ Compiler (clang++/g++ SIL)",
            "tier": "recommended",
            "ok": bool(cpp_bin),
            "path": cpp_bin or "",
            "version": cpp_ver or "",
            "hint": "" if cpp_bin else _install_hint("cpp_compiler", sys_name),
        },
        {
            "id": "mcu_compiler",
            "name": "MCU Compiler (PlatformIO / arduino-cli)",
            "tier": "recommended",
            "ok": bool(pio_bin or arduino_bin),
            "path": pio_bin or arduino_bin or "",
            "version": pio_ver or arduino_ver or "",
            "hint": "" if (pio_bin or arduino_bin) else _install_hint("mcu_compiler", sys_name),
        },
        {
            "id": "manifold3d",
            "name": "manifold3d (3D CSG Booleans)",
            "tier": "optional",
            "ok": has_manifold,
            "path": "python-module" if has_manifold else "",
            "version": "installed" if has_manifold else "",
            "hint": "" if has_manifold else _install_hint("manifold3d", sys_name),
        },
        {
            "id": "build123d",
            "name": "build123d (ISO STEP Export)",
            "tier": "optional",
            "ok": has_build123d,
            "path": "python-module" if has_build123d else "",
            "version": "installed" if has_build123d else "",
            "hint": "" if has_build123d else _install_hint("build123d", sys_name),
        },
        {
            "id": "trimesh",
            "name": "trimesh (Optional 3D Model Ingestion via fab_models/ingest_model.py)",
            "tier": "optional",
            "ok": has_trimesh,
            "path": "python-module" if has_trimesh else "",
            "version": "installed" if has_trimesh else "",
            "hint": "" if has_trimesh else "pip install trimesh  (仅自行导入新 STEP/STL 模型时需要)",
        },
        {
            "id": "sculta",
            "name": "Sculta CLI (Optional External B-Rep STEP/3MF, GPL-3.0 Isolated)",
            "tier": "optional",
            "ok": bool(sculta_bin),
            "path": sculta_bin or "",
            "version": sculta_ver or ("npx available (use --allow-npx)" if npx_bin else ""),
            "hint": "" if sculta_bin else _install_hint("sculta", sys_name),
        },
        {
            "id": "playwright",
            "name": "Playwright (visual_gate.py Screenshots)",
            "tier": "optional",
            "ok": has_playwright,
            "path": "python-module" if has_playwright else "",
            "version": "installed" if has_playwright else "",
            "hint": "" if has_playwright else _install_hint("playwright", sys_name),
        },
        {
            "id": "concept_image_gen",
            "name": "Concept Image Gen API (Stage 1 guided_i2i / clay_fallback)",
            "tier": "optional",
            "ok": bool(render_cap.get("available")),
            "path": str(render_cap.get("env_var") or ""),
            "version": (
                f"guided_i2i ({render_cap.get('provider')}: {render_cap.get('model')})"
                if render_cap.get("available")
                else "clay_fallback (1:1 CAD 灰模，不阻塞制造流程)"
            ),
            "hint": "" if render_cap.get("available") else str(render_cap.get("setup_hint") or ""),
        },
    ]

    gates = {
        "validate_repo & validate_catalog (+3D models)": "READY" if (py_ok and cots_3d_count > 0) else "BLOCKED",
        "fab_render (Stage 1 Massing-First Concept Render)": (
            f"READY (guided_i2i via {render_cap.get('provider')})"
            if render_cap.get("available")
            else "READY_CLAY_FALLBACK (1:1 灰模直出，配置 API Key 可原地升级)"
        ),
        "fab_cockpit (v2.1 WebGL + COTS 3D + 2D/3D Wiring)": "READY" if py_ok else "BLOCKED",
        "fab_wiring (Single-Source 2D SVG + 3D Harness)": "READY" if py_ok else "BLOCKED",
        "fab_models (Custom STEP/STL -> GLB Ingestion)": (
            "READY (runtime stdlib + trimesh ingestion)" if has_trimesh
            else "RUNTIME_READY (install trimesh/cadquery for new STEP ingestion)"
        ),
        "dfm_gate (2-Manifold STL, Print Orientations & Z-Buffer PNG)": "READY" if py_ok else "BLOCKED",
        "fab_cad (enclosure_primitives + mech_primitives + laser_primitives)": "READY" if py_ok else "BLOCKED",
        "fab_check (Unified 18-Gate Orchestrator & E3 Caliper Writeback)": "READY" if py_ok else "BLOCKED",
        "cots_clearance_gate (Real-Mesh GLB Collision, Port Corridor & Insertion)": (
            "READY" if (py_ok and cots_3d_count > 0) else "BLOCKED"
        ),
        "sculta_bridge (Optional External B-Rep STEP/3MF)": (
            "READY (native CLI)" if sculta_bin
            else "AVAILABLE (via npx sculta-3d)" if npx_bin
            else "OPTIONAL (fallback: manifold3d)"
        ),
        "fab_pcb (2-Layer PCB Compiler)": (
            "READY" if (py_ok and kicad_cli and kicad_py)
            else "DEGRADED (--skip-kicad only)" if py_ok
            else "BLOCKED"
        ),
        "kicad_gate (Native ERC / ZONE_FILLER / DRC)": "READY" if kicad_cli else "MISSING (install KiCad 9)",
        "firmware_gate (Host C++ SIL + MCU Compile)": (
            "READY" if (cpp_bin and (pio_bin or arduino_bin))
            else "PARTIAL (Host SIL only)" if cpp_bin
            else "PARTIAL (MCU only)" if (pio_bin or arduino_bin)
            else "STATIC_ONLY"
        ),
        "visual_gate (Headless Cockpit QA)": "READY" if has_playwright else "OPTIONAL (manual browser QA)",
    }

    # Optional Capability Adapters & Workshop Profiles (v0.13.0)
    adapter_report: dict[str, Any] = {
        "selected_profile": profile or "all",
        "profiles": {},
        "adapters": [],
        "all_adapters_count": 0,
        "available_adapters_count": 0,
    }
    try:
        tools_dir = str(repo_root / "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        from adapters.registry import probe_all_adapters  # type: ignore

        adapter_report = probe_all_adapters(profile=profile)
    except Exception:
        pass

    overall = "READY_FULL" if (py_ok and kicad_cli and cpp_bin) else ("READY_LIGHTWEIGHT" if py_ok else "BLOCKED")
    return {
        "os": f"{sys_name} ({platform.machine()})",
        "overall": overall,
        "checks": checks,
        "gates": gates,
        "workshop_profiles": adapter_report.get("profiles", {}),
        "adapters": adapter_report.get("adapters", []),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="AI Digital Fabrication environment diagnostics")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON output")
    parser.add_argument(
        "--profile",
        choices=["starter", "maker-pro", "fablab-full"],
        default=None,
        help="Optional Workshop Profile filter for capability adapters",
    )
    args = parser.parse_args()

    report = run_diagnostics(profile=args.profile)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if report["overall"] != "BLOCKED" else 1

    print(f"=== AI Digital Fabrication Doctor ({report['os']}) ===")
    print(f"Overall Status: {report['overall']}\n")

    print("[1] Toolchain Checks")
    for c in report["checks"]:
        mark = "OK  " if c["ok"] else ("MISS" if c["tier"] == "required" else "OPT ")
        ver = f" — {c['version']}" if c["version"] else ""
        print(f"  [{mark}] {c['name']}{ver}")
        if not c["ok"] and c["hint"]:
            print(f"         ↳ Install: {c['hint']}")

    print("\n[2] Hard-Gate Readiness")
    for gname, status in report["gates"].items():
        print(f"  - {gname}: {status}")

    if report.get("workshop_profiles"):
        print("\n[3] Workshop Profiles & Optional Capability Adapters (tools/adapters/)")
        for pid, pinfo in report["workshop_profiles"].items():
            count_str = (
                "core pure-Python"
                if pinfo.get("total_count", 0) == 0
                else f"{pinfo.get('ready_count', 0)}/{pinfo.get('total_count', 0)} adapters installed"
            )
            print(f"  - {pid:11s} | {pinfo['status']:16s} | {pinfo['title']} ({count_str})")
        for a in report.get("adapters", []):
            mark = "OK  " if a["available"] else "OPT "
            ver = f" — {a['detected_version']}" if a["detected_version"] else ""
            print(f"  [{mark}] {a['id']} [{a['license']} / {a['isolation']}]{ver}")
            if a["available"]:
                print(f"         ↳ Path: {a['detected_path']}")
            else:
                print(f"         ↳ Fallback: {a['fallback_to']}")

    return 0 if report["overall"] != "BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
