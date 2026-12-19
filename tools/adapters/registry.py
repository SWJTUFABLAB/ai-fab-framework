#!/usr/bin/env python3
"""Zero-dependency Optional Capability Adapter Registry & Read-Only Prober.

Discovers `tools/adapters/*/adapter.json` manifests, validates schema and
license-isolation boundaries (GPL/AGPL/Proprietary tools MUST declare
`subprocess` or `container` isolation), performs strictly read-only local
binary detection, and computes Workshop Profile readiness (`starter`,
`maker-pro`, `fablab-full`).

Usage:
    python3 tools/adapters/registry.py
    python3 tools/adapters/registry.py --profile maker-pro
    python3 tools/adapters/registry.py --json
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ADAPTERS_ROOT = Path(__file__).resolve().parent

WORKSHOP_PROFILES: dict[str, dict[str, Any]] = {
    "starter": {
        "title": "Starter (零安装入门包)",
        "description": "仅需 Python 3.9+，离线跑通 3D 灰模、STL/DFM、COTS 3D 防穿模、2 层 PCB 草案与驾驶舱",
        "included_profiles": [],
    },
    "maker-pro": {
        "title": "Maker Pro (创客打样与切片包)",
        "description": "在 Starter 基础上叠加无头切片（Orca/Bambu/Prusa）与嘉立创 EDA 专业版 CLI（4 层/SMT）",
        "included_profiles": ["maker-pro"],
    },
    "fablab-full": {
        "title": "FabLab Full (实验室全能包)",
        "description": "在 Maker Pro 基础上叠加 B-Rep STEP（Sculta）、SPICE 仿真（ngspice）与激光路径优化（vpype）",
        "included_profiles": ["maker-pro", "fablab-full"],
    },
}

REQUIRED_KEYS = {
    "id",
    "name",
    "domain",
    "capabilities",
    "profiles",
    "license",
    "isolation",
    "fallback_to",
    "probe",
}

COPYLEFT_OR_PROPRIETARY_TOKENS = ("gpl", "agpl", "proprietary")
ALLOWED_ISOLATIONS = {"subprocess", "container", "in-process"}


def validate_adapter_manifest(data: dict[str, Any], folder_name: str | None = None) -> list[str]:
    """Validate an adapter.json dict; return list of error strings (empty = valid)."""
    errors: list[str] = []
    missing = REQUIRED_KEYS - set(data.keys())
    if missing:
        errors.append(f"Missing required key(s): {', '.join(sorted(missing))}")
        return errors

    aid = str(data.get("id") or "").strip()
    if not aid:
        errors.append("Empty 'id'")
    elif folder_name and aid != folder_name:
        errors.append(f"Adapter id '{aid}' does not match folder name '{folder_name}'")

    iso = str(data.get("isolation") or "").strip().lower()
    if iso not in ALLOWED_ISOLATIONS:
        errors.append(f"Invalid isolation '{iso}' (allowed: {sorted(ALLOWED_ISOLATIONS)})")

    lic = str(data.get("license") or "").lower()
    if any(tok in lic for tok in COPYLEFT_OR_PROPRIETARY_TOKENS) and iso not in {"subprocess", "container"}:
        errors.append(
            f"License isolation violation: '{aid}' has license '{data.get('license')}' "
            f"and MUST use 'subprocess' or 'container' isolation (got '{iso}')"
        )

    if not isinstance(data.get("capabilities"), list) or not data["capabilities"]:
        errors.append("'capabilities' must be a non-empty list")

    if not isinstance(data.get("profiles"), list):
        errors.append("'profiles' must be a list")

    probe = data.get("probe")
    if not isinstance(probe, dict) or not isinstance(probe.get("binaries"), list):
        errors.append("'probe.binaries' must be a list")

    return errors


def discover_adapters(adapters_root: Path = ADAPTERS_ROOT) -> list[dict[str, Any]]:
    """Load and validate all `*/adapter.json` files under `adapters_root`."""
    results: list[dict[str, Any]] = []
    if not adapters_root.is_dir():
        return results
    for child in sorted(adapters_root.iterdir()):
        if not child.is_dir() or child.name.startswith((".", "_")):
            continue
        manifest_path = child / "adapter.json"
        if not manifest_path.is_file():
            continue
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        errs = validate_adapter_manifest(data, folder_name=child.name)
        data["_path"] = str(manifest_path)
        data["_has_skill_md"] = (child / "SKILL.md").is_file()
        data["_validation_errors"] = errs
        results.append(data)
    return results


def _run_version_probe(binary: str, version_args: list[str]) -> str | None:
    if not version_args:
        return None
    try:
        r = subprocess.run(
            [binary, *version_args],
            capture_output=True,
            text=True,
            timeout=5,
        )
        out = (r.stdout.strip() or r.stderr.strip()).splitlines()
        return out[0][:120] if out else f"exit={r.returncode}"
    except Exception:
        return None


def _expand_path(p: str) -> str:
    return os.path.expanduser(os.path.expandvars(p))


def probe_adapter(adapter: dict[str, Any], sys_name: str | None = None) -> dict[str, Any]:
    """Strictly read-only probe for a single adapter."""
    os_name = sys_name or platform.system()
    probe_cfg = adapter.get("probe") or {}
    binaries: list[str] = list(probe_cfg.get("binaries") or [])
    env_vars: list[str] = list(probe_cfg.get("env_vars") or [])
    extra_by_os: dict[str, list[str]] = probe_cfg.get("extra_paths") or {}
    extra_paths: list[str] = list(extra_by_os.get(os_name) or []) + list(extra_by_os.get("all") or [])

    found_path: str | None = None
    found_bin: str | None = None

    # 1. Explicit env var override
    for ev in env_vars:
        val = os.environ.get(ev)
        if val and os.path.exists(_expand_path(val)):
            found_path = _expand_path(val)
            found_bin = ev
            break

    # 2. PATH lookup
    if not found_path:
        for b in binaries:
            hit = shutil.which(b)
            if hit:
                found_path = hit
                found_bin = b
                break

    # 3. OS-specific standard desktop install paths (read-only stat)
    if not found_path:
        for ep in extra_paths:
            expanded = _expand_path(ep)
            if os.path.exists(expanded):
                found_path = expanded
                found_bin = Path(expanded).name
                break

    version_str: str | None = None
    if found_path:
        v_args = list(probe_cfg.get("version_args") or ["--version"])
        if probe_cfg.get("run_version_probe", True):
            version_str = _run_version_probe(found_path, v_args)

    hints = adapter.get("install_hints") or {}
    hint = str(hints.get(os_name) or hints.get("default") or "")

    return {
        "id": adapter["id"],
        "name": adapter["name"],
        "domain": adapter["domain"],
        "capabilities": adapter["capabilities"],
        "profiles": adapter["profiles"],
        "license": adapter["license"],
        "isolation": adapter["isolation"],
        "read_only_default": bool(adapter.get("read_only_default", True)),
        "min_version": adapter.get("min_version", ""),
        "recommended_version": adapter.get("recommended_version", ""),
        "fallback_to": adapter["fallback_to"],
        "has_skill_md": bool(adapter.get("_has_skill_md", False)),
        "validation_errors": list(adapter.get("_validation_errors") or []),
        "available": bool(found_path),
        "detected_binary": found_bin or "",
        "detected_path": found_path or "",
        "detected_version": version_str or "",
        "install_hint": "" if found_path else hint,
    }


def probe_all_adapters(
    adapters_root: Path = ADAPTERS_ROOT,
    profile: str | None = None,
    sys_name: str | None = None,
) -> dict[str, Any]:
    """Probe all adapters and compute Workshop Profile readiness summary."""
    raw = discover_adapters(adapters_root)
    probed = [probe_adapter(a, sys_name=sys_name) for a in raw]

    profile_summary: dict[str, Any] = {}
    for pid, pmeta in WORKSHOP_PROFILES.items():
        needed_tags = set(pmeta["included_profiles"])
        if not needed_tags:
            profile_summary[pid] = {
                "title": pmeta["title"],
                "description": pmeta["description"],
                "status": "READY",
                "ready_count": 0,
                "total_count": 0,
                "missing_adapters": [],
            }
            continue
        members = [a for a in probed if needed_tags.intersection(a["profiles"])]
        ready = [a for a in members if a["available"]]
        missing = [a["id"] for a in members if not a["available"]]
        status = (
            "READY"
            if len(ready) == len(members)
            else ("PARTIAL_FALLBACK" if ready else "FALLBACK_ONLY")
        )
        profile_summary[pid] = {
            "title": pmeta["title"],
            "description": pmeta["description"],
            "status": status,
            "ready_count": len(ready),
            "total_count": len(members),
            "missing_adapters": missing,
        }

    filtered = probed
    if profile:
        pmeta = WORKSHOP_PROFILES.get(profile)
        if pmeta is None:
            raise ValueError(f"Unknown profile '{profile}'. Allowed: {sorted(WORKSHOP_PROFILES)}")
        needed_tags = set(pmeta["included_profiles"])
        filtered = [a for a in probed if needed_tags.intersection(a["profiles"])] if needed_tags else []

    return {
        "os": f"{sys_name or platform.system()} ({platform.machine()})",
        "selected_profile": profile or "all",
        "profiles": profile_summary,
        "adapters": filtered,
        "all_adapters_count": len(probed),
        "available_adapters_count": sum(1 for a in probed if a["available"]),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Probe optional AI Digital Fabrication capability adapters.")
    parser.add_argument(
        "--profile",
        choices=sorted(WORKSHOP_PROFILES.keys()),
        default=None,
        help="Filter adapters for a specific Workshop Profile",
    )
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON")
    args = parser.parse_args(argv)

    report = probe_all_adapters(profile=args.profile)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    print(f"=== Optional Capability Adapters ({report['os']}) ===")
    print("\n[Workshop Profiles]")
    for pid, pinfo in report["profiles"].items():
        count_str = (
            "core pure-Python"
            if pinfo["total_count"] == 0
            else f"{pinfo['ready_count']}/{pinfo['total_count']} adapters installed"
        )
        print(f"  - {pid:11s} | {pinfo['status']:16s} | {pinfo['title']} ({count_str})")

    print(f"\n[Adapters: {args.profile or 'all'}]")
    if not report["adapters"]:
        print("  (Starter profile requires 0 optional external adapters — pure-Python core is READY)")
    for a in report["adapters"]:
        mark = "OK  " if a["available"] else "OPT "
        ver = f" — {a['detected_version']}" if a["detected_version"] else ""
        print(f"  [{mark}] {a['id']} ({a['name']}) [{a['license']} / {a['isolation']}]{ver}")
        if a["available"]:
            print(f"         ↳ Path: {a['detected_path']}")
        else:
            print(f"         ↳ Fallback: {a['fallback_to']}")
            if a["install_hint"]:
                print(f"         ↳ Upgrade : {a['install_hint']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
