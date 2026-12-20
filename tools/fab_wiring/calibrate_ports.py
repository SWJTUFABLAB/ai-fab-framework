#!/usr/bin/env python3
"""3D COTS Model Port Calibration & Audit Tool (`calibrate_ports.py`).

Inspects `.glb` actual vertex bounds (via pure-stdlib `fab_models.glb_io`) and validates
that `.meta.json` `bbox_zup_mm` and every calibrated `ports[].pos_mm` lie on/within the
actual physical 3D mesh envelope without floating or swapped-axis coordinates.

Usage:
  python3 tools/fab_wiring/calibrate_ports.py --audit-all
  python3 tools/fab_wiring/calibrate_ports.py --check catalog/models/generic/ws2812b-3led-strip/ws2812b-3led-strip.meta.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from fab_models.glb_io import inspect_glb_summary  # noqa: E402

VALID_AXES = {"+x", "-x", "+y", "-y", "+z", "-z", "x", "y", "z"}


def audit_model_ports(
    meta_path: Path,
    glb_path: Path | None = None,
    *,
    bbox_tol_mm: float = 0.6,
    port_margin_mm: float = 1.5,
) -> dict[str, Any]:
    """Audit one `.meta.json` + `.glb` pair for bbox accuracy and port coordinate calibration."""
    if not meta_path.is_file():
        return {"id": meta_path.stem, "status": "FAIL", "errors": [f"Missing meta: {meta_path}"], "warnings": []}

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    mid = str(meta.get("id") or meta_path.stem.replace(".meta", ""))
    if glb_path is None:
        glb_path = meta_path.with_name(meta_path.name.replace(".meta.json", ".glb"))
    if not glb_path.is_file():
        return {"id": mid, "status": "FAIL", "errors": [f"Missing glb: {glb_path}"], "warnings": []}

    summary = inspect_glb_summary(glb_path)
    actual_bbox = summary["bbox_zup_mm"]
    bmin = summary["bounds_zup_min_mm"]
    bmax = summary["bounds_zup_max_mm"]

    errors: list[str] = []
    warnings: list[str] = []

    if summary["tris"] <= 0:
        errors.append("GLB contains 0 triangles.")

    meta_bbox = meta.get("bbox_zup_mm")
    if isinstance(meta_bbox, list) and len(meta_bbox) == 3:
        diffs = [round(abs(float(meta_bbox[i]) - float(actual_bbox[i])), 2) for i in range(3)]
        if any(d > bbox_tol_mm for d in diffs):
            errors.append(
                f"meta bbox_zup_mm {meta_bbox} deviates from actual GLB bbox {actual_bbox} by {diffs} mm (tol {bbox_tol_mm} mm)."
            )

    raw_ports = meta.get("ports") or []
    ports_list: list[dict[str, Any]] = []
    if isinstance(raw_ports, list):
        ports_list = [p for p in raw_ports if isinstance(p, dict)]
    elif isinstance(raw_ports, dict):
        for k, v in raw_ports.items():
            if isinstance(v, dict):
                item = dict(v)
                item.setdefault("id", k)
                ports_list.append(item)

    seen_ids: set[str] = set()
    for idx, p in enumerate(ports_list):
        pid = str(p.get("id") or "").strip()
        if not pid:
            errors.append(f"ports[{idx}] missing non-empty id.")
            continue
        if pid.lower() in seen_ids:
            errors.append(f"Duplicate port id `{pid}`.")
        seen_ids.add(pid.lower())

        axis = str(p.get("axis") or "").lower()
        if axis not in VALID_AXES:
            errors.append(f"Port `{pid}` has invalid axis `{p.get('axis')}`.")

        pos = p.get("pos_mm")
        if not (isinstance(pos, list) and len(pos) == 3 and all(isinstance(v, (int, float)) for v in pos)):
            errors.append(f"Port `{pid}` has invalid pos_mm `{pos}`.")
            continue
        for axis_i, axis_name in enumerate(("x", "y", "z")):
            v = float(pos[axis_i])
            if v < bmin[axis_i] - port_margin_mm or v > bmax[axis_i] + port_margin_mm:
                errors.append(
                    f"Port `{pid}` {axis_name}={v} mm is outside GLB bounds "
                    f"[{bmin[axis_i]}, {bmax[axis_i]}] mm (±{port_margin_mm} mm margin)."
                )

    status = "FAIL" if errors else ("WARN" if warnings else "PASS")
    return {
        "id": mid,
        "status": status,
        "port_count": len(ports_list),
        "actual_bbox_zup_mm": actual_bbox,
        "bounds_zup_min_mm": bmin,
        "bounds_zup_max_mm": bmax,
        "tris": summary["tris"],
        "errors": errors,
        "warnings": warnings,
    }


def audit_catalog_manifest(
    manifest_path: Path,
    *,
    only_with_ports: bool = False,
) -> dict[str, Any]:
    """Batch-audit all models registered in `catalog/models/manifest.json`."""
    mf = json.loads(manifest_path.read_text(encoding="utf-8"))
    base = manifest_path.parent
    results: list[dict[str, Any]] = []
    for entry in mf.get("models", []):
        meta_p = base / entry["meta"]
        glb_p = base / entry["glb"]
        res = audit_model_ports(meta_p, glb_p)
        if only_with_ports and res.get("port_count", 0) == 0:
            continue
        results.append(res)

    n_pass = sum(1 for r in results if r["status"] == "PASS")
    n_fail = sum(1 for r in results if r["status"] == "FAIL")
    n_calibrated = sum(1 for r in results if r.get("port_count", 0) > 0)
    return {
        "status": "PASS" if n_fail == 0 else "FAIL",
        "manifest": str(manifest_path),
        "summary": {
            "total_audited": len(results),
            "calibrated_models": n_calibrated,
            "total_calibrated_ports": sum(r.get("port_count", 0) for r in results),
            "pass": n_pass,
            "fail": n_fail,
        },
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit 3D COTS model GLB bounding boxes & calibrated port coordinates.")
    parser.add_argument("--audit-all", action="store_true", help="Audit all models in catalog/models/manifest.json")
    parser.add_argument("--only-with-ports", action="store_true", help="Only report models with calibrated ports")
    parser.add_argument("--check", type=Path, default=None, help="Check a single .meta.json file")
    parser.add_argument(
        "--manifest",
        type=Path,
        default=REPO_ROOT / "catalog" / "models" / "manifest.json",
        help="Path to catalog/models/manifest.json",
    )
    parser.add_argument("--json", action="store_true", help="Output JSON report")
    args = parser.parse_args(argv)

    if args.check is not None:
        rep = audit_model_ports(args.check)
        if args.json:
            print(json.dumps(rep, indent=2, ensure_ascii=False))
        else:
            print(
                f"[CALIBRATE-PORTS] {rep['status']} {rep['id']} "
                f"(bbox={rep.get('actual_bbox_zup_mm')}, ports={rep.get('port_count', 0)}, tris={rep.get('tris', 0)})"
            )
            for e in rep["errors"]:
                print(f"  - ERROR: {e}")
        return 0 if rep["status"] != "FAIL" else 1

    if args.audit_all:
        rep = audit_catalog_manifest(args.manifest, only_with_ports=args.only_with_ports)
        if args.json:
            print(json.dumps(rep, indent=2, ensure_ascii=False))
        else:
            s = rep["summary"]
            print(
                f"[CALIBRATE-PORTS] {rep['status']} "
                f"({s['pass']}/{s['total_audited']} PASS, {s['fail']} FAIL; "
                f"{s['calibrated_models']} calibrated model(s), {s['total_calibrated_ports']} port(s))"
            )
            for r in rep["results"]:
                if r["status"] != "PASS":
                    print(f"  - [FAIL] {r['id']}: {'; '.join(r['errors'])}")
        return 0 if rep["status"] != "FAIL" else 1

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
