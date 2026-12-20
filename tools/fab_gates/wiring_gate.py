#!/usr/bin/env python3
"""3D Electromechanical Wiring & Collision Gate (`wiring_gate.py`) for ai-digital-fabrication.

Zero-dependency pure-stdlib engineering gate verifying a project's `wiring-manifest.json`:
  1. `WIRING-OVERLAP-01`: 0 pairwise 3D AABB overlaps between placed COTS modules.
  2. `WIRING-COLLISION-01`: 0 wire-through-module 3D AABB penetrations after auto-avoidance routing.
  3. `WIRING-BEND-01`: Wire bend radius >= min_bend_radius_mm (default 2.0 mm) & non-degenerate lengths.
  4. `WIRING-PORT-01`: Every net endpoint references an existing module and (when calibrated `.meta.json`
     is present) a valid calibrated port or alias.

Usage:
  python3 tools/fab_gates/wiring_gate.py <wiring-manifest.json> [--min-bend-mm 2.0] [--json]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from fab_wiring import wiring_3d as w3d  # noqa: E402


def _port_exists_in_meta(meta_ports: dict[str, dict[str, Any]], explicit_ports: Any, pin_id: str) -> bool:
    pid_low = pin_id.lower().strip()
    candidates = [pid_low]
    if "_" in pid_low:
        base = pid_low.split("_", 1)[0]
        if base and base not in candidates:
            candidates.append(base)

    def _check(ports_obj: Any) -> bool:
        for target in candidates:
            if isinstance(ports_obj, dict):
                for k, v in ports_obj.items():
                    if str(k).lower() == target:
                        return True
                    if isinstance(v, dict) and any(str(a).lower() == target for a in (v.get("aliases") or [])):
                        return True
            elif isinstance(ports_obj, list):
                for v in ports_obj:
                    if isinstance(v, dict):
                        if str(v.get("id", "")).lower() == target:
                            return True
                        if any(str(a).lower() == target for a in (v.get("aliases") or [])):
                            return True
        return False

    return _check(explicit_ports) or _check(meta_ports)


def evaluate_wiring_manifest(
    manifest: dict[str, Any],
    *,
    min_bend_mm: float = 2.0,
    min_length_mm: float = 3.0,
) -> dict[str, Any]:
    """Run all 4 electromechanical 3D wiring hard gates and return structured PASS/FAIL report."""
    compiled = w3d.compile_wiring_3d(manifest)
    qa = compiled.get("qa") or {}
    checks: list[dict[str, Any]] = []

    # 1. WIRING-OVERLAP-01: Module-to-module 3D AABB overlap
    overlaps = qa.get("module_overlaps") or []
    checks.append({
        "id": "WIRING-OVERLAP-01",
        "status": "PASS" if not overlaps else "FAIL",
        "message": (
            f"All {compiled['summary']['module_count']} COTS module(s) are 3D non-overlapping."
            if not overlaps
            else "; ".join(
                f"{o['module_a']} overlaps {o['module_b']} by {o['overlap_mm']} mm" for o in overlaps
            )
        ),
        "details": overlaps,
    })

    # 2. WIRING-COLLISION-01: Wire-through-module penetration
    collisions = qa.get("collisions") or []
    reroutes = int(qa.get("avoidance_reroutes", 0))
    checks.append({
        "id": "WIRING-COLLISION-01",
        "status": "PASS" if not collisions else "FAIL",
        "message": (
            f"0 wire-through-module collisions across {compiled['summary']['conductor_count']} conductor(s)"
            + (f" ({reroutes} auto-avoidance reroute(s))" if reroutes else ".")
            if not collisions
            else "; ".join(f"{c['net']} collides with {c['modules']}" for c in collisions)
        ),
        "details": collisions,
    })

    # 3. WIRING-BEND-01: Minimum bend radius & wire length sanity
    bend_errs: list[str] = []
    min_r = float(qa.get("min_bend_radius_mm", 999.0))
    if compiled["wires"] and min_r < min_bend_mm:
        bend_errs.append(f"Minimum wire bend radius {min_r:.2f} mm < {min_bend_mm:.2f} mm threshold.")
    for w in compiled["wires"]:
        if float(w.get("length_mm", 0.0)) < min_length_mm:
            bend_errs.append(f"Wire `{w['net']}` length {w.get('length_mm')} mm < {min_length_mm} mm.")
    checks.append({
        "id": "WIRING-BEND-01",
        "status": "PASS" if not bend_errs else "FAIL",
        "message": (
            f"Minimum bend radius {min_r:.2f} mm (>= {min_bend_mm:.2f} mm) and all wire lengths valid."
            if not bend_errs else "; ".join(bend_errs)
        ),
        "details": bend_errs,
    })

    # 4. WIRING-PORT-01: Module & calibrated port existence
    layout_mods = (manifest.get("layout_3d") or {}).get("modules") or {}
    declared_mods: set[str] = set(layout_mods.keys())
    if manifest.get("mcu") and manifest["mcu"].get("id"):
        declared_mods.add(str(manifest["mcu"]["id"]))
    for grp in ("left_modules", "right_modules"):
        for m in manifest.get(grp) or []:
            if m.get("id"):
                declared_mods.add(str(m["id"]))

    meta_ports_cache: dict[str, dict[str, dict[str, Any]]] = {}
    for mid, ldef in layout_mods.items():
        meta_ports_cache[mid] = w3d._load_catalog_meta_ports(ldef)

    port_errs: list[str] = []
    raw_nets = manifest.get("harnesses_3d") or manifest.get("nets") or []
    for net in raw_nets:
        for side in ("from", "to"):
            ep = str(net.get(side) or "").strip()
            if "." not in ep:
                port_errs.append(f"Malformed net endpoint `{ep}` (expected `module.pin`).")
                continue
            mid, pid = ep.split(".", 1)
            if mid not in declared_mods:
                port_errs.append(f"Net endpoint `{ep}` references unknown module `{mid}`.")
                continue
            mports = meta_ports_cache.get(mid) or {}
            eports = (layout_mods.get(mid) or {}).get("ports") or {}
            if mports and not _port_exists_in_meta(mports, eports, pid):
                port_errs.append(
                    f"Net endpoint `{ep}` pin `{pid}` not found in calibrated ports of `{mid}`."
                )
    checks.append({
        "id": "WIRING-PORT-01",
        "status": "PASS" if not port_errs else "FAIL",
        "message": (
            f"All {len(raw_nets)} net(s) resolve to valid modules and calibrated ports."
            if not port_errs else "; ".join(port_errs)
        ),
        "details": port_errs,
    })

    n_pass = sum(1 for c in checks if c["status"] == "PASS")
    n_fail = sum(1 for c in checks if c["status"] == "FAIL")
    return {
        "status": "PASS" if n_fail == 0 else "FAIL",
        "qa": qa,
        "summary": {"total": len(checks), "pass": n_pass, "fail": n_fail},
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="3D electromechanical wiring & collision gate.")
    parser.add_argument("manifest", type=Path, help="Path to wiring-manifest.json")
    parser.add_argument("--min-bend-mm", type=float, default=2.0, help="Minimum allowed bend radius (mm)")
    parser.add_argument("--json", action="store_true", help="Output JSON report")
    args = parser.parse_args(argv)

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    rep = evaluate_wiring_manifest(manifest, min_bend_mm=args.min_bend_mm)
    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        s = rep["summary"]
        print(f"[FAB-WIRING-GATE] {rep['status']} ({s['pass']}/{s['total']} PASS, {s['fail']} FAIL)")
        for c in rep["checks"]:
            print(f"  - [{c['status']}] {c['id']}: {c['message']}")
    return 0 if rep["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
