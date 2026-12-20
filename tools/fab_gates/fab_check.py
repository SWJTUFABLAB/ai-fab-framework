#!/usr/bin/env python3
"""Unified Cross-Domain Hardware Verification Gate Orchestrator & E3 Caliper Writeback (v0.15).

Auto-discovers project artifacts inside a hardware project workspace and runs all
applicable deterministic gates in a single command:
  - dfm_gate       (design/exports/*.stl + optional print orientations from guide/manifest.json)
  - mech_gate      (design/mech-spec.json + --stl-dir + --bom)
  - firmware_gate  (firmware/ + cross-check against mech-spec.json & pinmap/wiring)
  - pinmap_gate    (pinmap.yaml + optional wiring/firmware/cockpit cross-checks)
  - wiring_gate    (wiring-manifest.json)
  - laser_gate     (design/laser-spec.json)
  - cockpit_gate   (guide/index.html or cockpit/index.html)

Also supports E3 physical caliper measurement writeback (`--record-e3`), storing
measured tolerances in `design/caliper-e3.json` so evidence level upgrades from
`E2_calc` to `E3_measured` only when real physical measurements are recorded.

Usage:
    python3 tools/fab_gates/fab_check.py <project_dir>
    python3 tools/fab_gates/fab_check.py <project_dir> --out fab-check-report.json
    python3 tools/fab_gates/fab_check.py <project_dir> --record-e3 bore_d5=5.12:5.0 --e3-printer "Bambu Lab A1"
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.fab_gates.cockpit_gate import audit_cockpit_html
from tools.fab_gates.dfm_gate import load_print_orientations, run_dfm_gate
from tools.fab_gates.firmware_gate import run_firmware_gate
from tools.fab_gates.laser_gate import check_laser_spec
from tools.fab_gates.mech_gate import check_mech_spec
from tools.fab_gates.pinmap_gate import evaluate_pinmap
from tools.fab_gates.wiring_gate import evaluate_wiring_manifest


def _first_existing(candidates: list[Path]) -> Path | None:
    for p in candidates:
        if p.is_file():
            return p
    return None


def discover_project_artifacts(project_dir: Path) -> dict[str, Any]:
    """Auto-discover standard hardware project artifacts inside `project_dir`."""
    root = project_dir.resolve()

    stl_dir: Path | None = None
    stl_files: list[Path] = []
    for cand_dir in (root / "design" / "exports", root / "exports", root / "stl", root / "design"):
        if cand_dir.is_dir():
            found = sorted(cand_dir.glob("*.stl"))
            if found:
                stl_dir = cand_dir
                stl_files = found
                break

    print_orientations = _first_existing([
        root / "design" / "print-orientations.json",
        root / "guide" / "manifest.json",
        root / "cockpit" / "manifest.json",
    ])

    mech_spec = _first_existing([
        root / "design" / "mech-spec.json",
        root / "mech-spec.json",
    ])

    bom_csv = _first_existing([
        root / "bom.csv",
        root / "design" / "bom.csv",
        root / "BOM.csv",
    ])

    firmware_dir = root / "firmware" if (root / "firmware").is_dir() else None
    firmware_sources: list[Path] = []
    if firmware_dir is not None:
        for ext in ("*.ino", "*.cpp", "*.h", "*.hpp"):
            firmware_sources.extend(
                p for p in sorted(firmware_dir.rglob(ext))
                if ".pio" not in p.relative_to(firmware_dir).parts
            )

    pinmap = _first_existing([
        root / "pinmap.yaml",
        root / "design" / "pinmap.yaml",
        root / "electronics" / "pinmap.yaml",
    ])

    wiring_manifest = _first_existing([
        root / "wiring-manifest.json",
        root / "design" / "wiring-manifest.json",
        root / "electronics" / "wiring-manifest.json",
    ])

    laser_spec = _first_existing([
        root / "design" / "laser-spec.json",
        root / "laser-spec.json",
    ])

    cockpit_html = _first_existing([
        root / "guide" / "index.html",
        root / "cockpit" / "index.html",
        root / "index.html",
    ])

    caliper_e3 = _first_existing([
        root / "design" / "caliper-e3.json",
        root / "caliper-e3.json",
    ])

    return {
        "project_dir": str(root),
        "stl_dir": stl_dir,
        "stl_files": stl_files,
        "print_orientations": print_orientations,
        "mech_spec": mech_spec,
        "bom_csv": bom_csv,
        "firmware_dir": firmware_dir if firmware_sources else None,
        "firmware_sources": firmware_sources,
        "pinmap": pinmap,
        "wiring_manifest": wiring_manifest,
        "laser_spec": laser_spec,
        "cockpit_html": cockpit_html,
        "caliper_e3": caliper_e3,
    }


def _parse_e3_entry(raw: str) -> dict[str, Any]:
    """Parse `feature=measured_mm[:nominal_mm]` into a structured measurement record."""
    if "=" not in raw:
        raise ValueError(f"Invalid --record-e3 entry '{raw}'; expected 'feature=measured_mm[:nominal_mm]'.")
    feature, rhs = raw.split("=", 1)
    feature = feature.strip()
    if not feature:
        raise ValueError(f"Empty feature name in '{raw}'.")
    parts = rhs.split(":")
    if len(parts) > 2:
        raise ValueError(f"Too many ':' in '{raw}'; expected 'feature=measured_mm[:nominal_mm]'.")
    measured = float(parts[0].strip())
    nominal = float(parts[1].strip()) if len(parts) == 2 and parts[1].strip() else None
    rec: dict[str, Any] = {
        "feature": feature,
        "measured_mm": round(measured, 4),
        "nominal_mm": round(nominal, 4) if nominal is not None else None,
        "delta_mm": round(measured - nominal, 4) if nominal is not None else None,
        "recorded_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
    }
    return rec


def record_e3_measurements(
    project_dir: Path,
    entries: list[str],
    *,
    printer: str | None = None,
    material: str | None = None,
    notes: str | None = None,
) -> Path:
    """Record or update physical caliper measurements in `<project_dir>/design/caliper-e3.json`."""
    root = project_dir.resolve()
    target = root / "design" / "caliper-e3.json"
    target.parent.mkdir(parents=True, exist_ok=True)

    existing: dict[str, Any] = {}
    if target.is_file():
        try:
            existing = json.loads(target.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    meas_by_feature: dict[str, dict[str, Any]] = {}
    for item in existing.get("measurements", []):
        if isinstance(item, dict) and item.get("feature"):
            meas_by_feature[str(item["feature"])] = item

    for raw in entries:
        rec = _parse_e3_entry(raw)
        meas_by_feature[rec["feature"]] = rec

    payload: dict[str, Any] = {
        "schema": "fab-caliper-e3/v1",
        "evidence_level": "E3_measured",
        "project": root.name,
        "updated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "printer": printer if printer is not None else existing.get("printer"),
        "material": material if material is not None else existing.get("material"),
        "notes": notes if notes is not None else existing.get("notes"),
        "measurements": list(meas_by_feature.values()),
    }
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def _normalize_gate_result(raw: dict[str, Any], default_status: str = "PASS") -> tuple[str, list[str], list[str]]:
    """Extract normalized (status, errors, warnings) from varied gate output dicts."""
    raw_status = str(raw.get("status", "")).upper()
    errors: list[str] = []
    warnings: list[str] = []

    for key in ("errors", "failures", "failed_rules"):
        val = raw.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, dict):
                    rid = item.get("rule_id") or item.get("id") or ""
                    msg = item.get("message") or item.get("detail") or json.dumps(item, ensure_ascii=False)
                    errors.append(f"[{rid}] {msg}" if rid else str(msg))
                else:
                    errors.append(str(item))

    for key in ("warnings", "warned_rules"):
        val = raw.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, dict):
                    rid = item.get("rule_id") or item.get("id") or ""
                    msg = item.get("message") or item.get("detail") or json.dumps(item, ensure_ascii=False)
                    warnings.append(f"[{rid}] {msg}" if rid else str(msg))
                else:
                    warnings.append(str(item))

    # Handle `results` list (used by mech_gate, laser_gate, etc.)
    results_list = raw.get("results")
    if isinstance(results_list, list):
        for r in results_list:
            if not isinstance(r, dict):
                continue
            st = str(r.get("status", "")).upper()
            rid = r.get("rule_id") or r.get("rule") or ""
            msg = r.get("message") or r.get("detail") or ""
            line = f"[{rid}] {msg}".strip() if rid else str(msg)
            if st == "FAIL" and line and line not in errors:
                errors.append(line)
            elif st == "WARN" and line and line not in warnings:
                warnings.append(line)

    if raw_status in ("FAIL", "ERROR", "FAIL_STATIC", "FAIL_STALE_ARTIFACT"):
        status = "FAIL"
    elif raw_status in ("WARN", "SKIPPED_NO_TOOLCHAIN"):
        status = "WARN"
    elif raw_status in ("PASS", "PASS_SIL_HOST", "OK"):
        status = "WARN" if warnings and not errors else "PASS"
    elif raw.get("passed") is False:
        status = "FAIL"
    elif raw.get("passed") is True:
        status = "WARN" if warnings else "PASS"
    else:
        status = "FAIL" if errors else ("WARN" if warnings else default_status)

    return status, errors, warnings


def run_fab_check(
    project_dir: Path,
    *,
    allow_supports: bool = False,
    print_orientations_path: Path | None = None,
) -> dict[str, Any]:
    """Run all applicable deterministic gates across a hardware project workspace."""
    artifacts = discover_project_artifacts(project_dir)
    gates: dict[str, dict[str, Any]] = {}

    # 1. DFM Gate (3D STLs)
    stl_files: list[Path] = artifacts["stl_files"]
    if stl_files:
        ori_path = print_orientations_path or artifacts["print_orientations"]
        orientations: dict[str, tuple[float, float, float]] | None = None
        if ori_path is not None and ori_path.is_file():
            try:
                loaded = load_print_orientations(ori_path)
                if loaded:
                    orientations = loaded
            except Exception:
                orientations = None
        raw_dfm = run_dfm_gate(
            stl_files,
            allow_supports=allow_supports,
            print_orientations=orientations,
        )
        # Extract per-issue failures/warnings from dfm_gate output
        dfm_errors: list[str] = []
        dfm_warnings: list[str] = []
        if raw_dfm.get("open_edges", 0) > 0:
            dfm_errors.append(f"Watertightness violation: open_edges={raw_dfm['open_edges']}.")
        if raw_dfm.get("non_manifold_edges", 0) > 0:
            dfm_errors.append(f"Topology violation: non_manifold_edges={raw_dfm['non_manifold_edges']}.")
        if raw_dfm.get("winding_mismatches", 0) > 0:
            dfm_errors.append(f"Topology violation: winding_mismatches={raw_dfm['winding_mismatches']}.")
        if raw_dfm.get("all_outward_normals") is False:
            dfm_errors.append("Normal orientation violation: inverted inward-facing normals detected.")
        for hint in raw_dfm.get("mechanical_checklist_hints", []):
            h_str = str(hint)
            if "[FAIL]" in h_str:
                dfm_errors.append(h_str)
            elif "[WARN]" in h_str:
                dfm_warnings.append(h_str)
        st = "PASS" if raw_dfm.get("status") == "PASS" else "FAIL"
        if st == "PASS" and dfm_warnings:
            st = "WARN"
        gates["dfm_gate"] = {
            "status": st,
            "errors": dfm_errors,
            "warnings": dfm_warnings,
            "stl_count": len(stl_files),
            "orientations_loaded": len(orientations) if orientations else 0,
        }

    # 2. Mech Gate (mech-spec.json + STL kinematics + BOM cross-check)
    mech_spec_path: Path | None = artifacts["mech_spec"]
    if mech_spec_path is not None:
        mech_data = json.loads(mech_spec_path.read_text(encoding="utf-8"))
        raw_mech = check_mech_spec(
            mech_data,
            stl_dir=artifacts["stl_dir"],
            bom_path=artifacts["bom_csv"],
        )
        st, errs, warns = _normalize_gate_result(raw_mech)
        gates["mech_gate"] = {
            "status": st,
            "errors": errs,
            "warnings": warns,
            "bom_checked": artifacts["bom_csv"] is not None,
            "stl_dir_checked": artifacts["stl_dir"] is not None,
        }

    # 3. Firmware Gate (firmware/ + mech-spec + pinmap cross-check)
    if artifacts["firmware_dir"] is not None:
        raw_fw = run_firmware_gate(
            project_dir,
            mech_spec_path=mech_spec_path,
            pinmap_path=artifacts["pinmap"] or artifacts["wiring_manifest"],
        )
        st, errs, warns = _normalize_gate_result(raw_fw)
        mc = raw_fw.get("mech_consistency") or {}
        pc = raw_fw.get("pinmap_consistency") or {}
        for e in mc.get("errors", []):
            if e not in errs:
                errs.append(e)
        for w in mc.get("warnings", []) + pc.get("warnings", []):
            if w not in warns:
                warns.append(w)
        if errs:
            st = "FAIL"
        elif warns and st == "PASS":
            st = "WARN"
        gates["firmware_gate"] = {
            "status": st,
            "raw_status": raw_fw.get("status"),
            "errors": errs,
            "warnings": warns,
            "source_count": raw_fw.get("source_count", 0),
        }

    # 4. Pinmap Gate
    if artifacts["pinmap"] is not None:
        raw_pm = evaluate_pinmap(
            artifacts["pinmap"],
            wiring_path=artifacts["wiring_manifest"],
            firmware_paths=artifacts["firmware_sources"] or None,
            cockpit_path=artifacts["cockpit_html"],
        )
        st, errs, warns = _normalize_gate_result(raw_pm)
        gates["pinmap_gate"] = {
            "status": st,
            "errors": errs,
            "warnings": warns,
        }

    # 5. Wiring Gate
    if artifacts["wiring_manifest"] is not None:
        wm_data = json.loads(artifacts["wiring_manifest"].read_text(encoding="utf-8"))
        raw_wm = evaluate_wiring_manifest(wm_data)
        st, errs, warns = _normalize_gate_result(raw_wm)
        gates["wiring_gate"] = {
            "status": st,
            "errors": errs,
            "warnings": warns,
        }

    # 6. Laser Gate
    if artifacts["laser_spec"] is not None:
        ls_data = json.loads(artifacts["laser_spec"].read_text(encoding="utf-8"))
        raw_ls = check_laser_spec(ls_data)
        st, errs, warns = _normalize_gate_result(raw_ls)
        gates["laser_gate"] = {
            "status": st,
            "errors": errs,
            "warnings": warns,
        }

    # 7. Cockpit Gate
    if artifacts["cockpit_html"] is not None:
        raw_ck = audit_cockpit_html(artifacts["cockpit_html"])
        st, errs, warns = _normalize_gate_result(raw_ck)
        gates["cockpit_gate"] = {
            "status": st,
            "errors": errs,
            "warnings": warns,
        }

    # Overall aggregation
    passed = sum(1 for g in gates.values() if g["status"] == "PASS")
    warned = sum(1 for g in gates.values() if g["status"] == "WARN")
    failed = sum(1 for g in gates.values() if g["status"] == "FAIL")
    total_errors = sum(len(g["errors"]) for g in gates.values())
    total_warnings = sum(len(g["warnings"]) for g in gates.values())

    if not gates:
        overall = "EMPTY"
    elif failed > 0:
        overall = "FAIL"
    elif warned > 0:
        overall = "WARN"
    else:
        overall = "PASS"

    # Honest E2_calc vs E3_measured evidence determination
    e3_count = 0
    caliper_path: Path | None = artifacts["caliper_e3"]
    if caliper_path is not None and caliper_path.is_file():
        try:
            e3_data = json.loads(caliper_path.read_text(encoding="utf-8"))
            meas = e3_data.get("measurements")
            if isinstance(meas, list):
                e3_count = len([m for m in meas if isinstance(m, dict) and m.get("measured_mm") is not None])
        except Exception:
            e3_count = 0

    evidence_level = "E3_measured" if (e3_count > 0 and overall != "FAIL") else "E2_calc"

    return {
        "schema": "fab-check-report/v1",
        "project_dir": artifacts["project_dir"],
        "overall_status": overall,
        "evidence_level": evidence_level,
        "e3_measurements_count": e3_count,
        "summary": {
            "gates_run": len(gates),
            "gates_passed": passed,
            "gates_warned": warned,
            "gates_failed": failed,
            "total_errors": total_errors,
            "total_warnings": total_warnings,
        },
        "gates": gates,
    }


def _print_human_report(report: dict[str, Any]) -> None:
    s = report["summary"]
    print(
        f"=== Fab Check: {report['overall_status']} "
        f"[{report['evidence_level']}] "
        f"({s['gates_passed']} PASS, {s['gates_warned']} WARN, {s['gates_failed']} FAIL / {s['gates_run']} gates) ==="
    )
    for name, g in report["gates"].items():
        tag = f"[{g['status']}]"
        print(f"  {tag:6s} {name} (errors={len(g['errors'])}, warnings={len(g['warnings'])})")
        for e in g["errors"][:5]:
            print(f"         ✗ {e}")
        for w in g["warnings"][:5]:
            print(f"         ! {w}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Unified Cross-Domain Hardware Verification Gate Orchestrator & E3 Caliper Writeback"
    )
    parser.add_argument("project_dir", help="Path to hardware project workspace directory")
    parser.add_argument("--allow-supports", action="store_true", help="Pass --allow-supports to dfm_gate")
    parser.add_argument("--print-orientations", default=None, help="Explicit JSON file for dfm_gate print orientations")
    parser.add_argument("--out", default=None, help="Optional output path for fab-check-report.json")
    parser.add_argument("--json", action="store_true", help="Print JSON report to stdout")
    parser.add_argument(
        "--record-e3",
        action="append",
        default=[],
        help="Record caliper measurement 'feature=measured_mm[:nominal_mm]' into design/caliper-e3.json (repeatable)",
    )
    parser.add_argument("--e3-printer", default=None, help="Printer model for --record-e3 metadata")
    parser.add_argument("--e3-material", default=None, help="Filament/material for --record-e3 metadata")
    parser.add_argument("--e3-notes", default=None, help="Free-text notes for --record-e3 metadata")
    args = parser.parse_args()

    proj = Path(args.project_dir)
    if not proj.is_dir():
        print(f"Error: project_dir '{proj}' does not exist or is not a directory.", file=sys.stderr)
        return 2

    if args.record_e3:
        cal_path = record_e3_measurements(
            proj,
            args.record_e3,
            printer=args.e3_printer,
            material=args.e3_material,
            notes=args.e3_notes,
        )
        if not args.json:
            print(f"Recorded {len(args.record_e3)} E3 measurement(s) -> {cal_path}")

    report = run_fab_check(
        proj,
        allow_supports=args.allow_supports,
        print_orientations_path=Path(args.print_orientations) if args.print_orientations else None,
    )

    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_human_report(report)

    return 0 if report["overall_status"] in ("PASS", "WARN") else 1


if __name__ == "__main__":
    raise SystemExit(main())
