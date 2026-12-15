#!/usr/bin/env python3
"""Zero-Dependency Cross-File Engineering Budget & BOM Consistency Gate (v0.9.0).

Prevents silent single-source-of-truth drift across:
  1. Real binary STL volumes (`design/exports/*.stl`) vs `design/genome.json`
  2. `bom.csv` row math (`qty * unit_price == subtotal`) & total cost
  3. Referenced COTS `*.yaml` catalog cards exist in `catalog/`

Usage:
    python3 tools/fab_gates/budget_gate.py <project_dir> [--density 1.24]
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import struct
import sys
from pathlib import Path
from typing import Any


def _stl_volume_cm3(path: Path) -> float:
    data = path.read_bytes()
    if len(data) < 84:
        return 0.0
    n_tris = struct.unpack_from("<I", data, 80)[0]
    if len(data) != 84 + n_tris * 50:
        return 0.0
    vol = 0.0
    off = 84
    for _ in range(n_tris):
        vals = struct.unpack_from("<12fH", data, off)
        off += 50
        x0, y0, z0 = vals[3], vals[4], vals[5]
        x1, y1, z1 = vals[6], vals[7], vals[8]
        x2, y2, z2 = vals[9], vals[10], vals[11]
        vol += (
            x0 * (y1 * z2 - z1 * y2)
            + y0 * (z1 * x2 - x1 * z2)
            + z0 * (x1 * y2 - y1 * x2)
        ) / 6.0
    return round(abs(vol) / 1000.0, 3)


def _find_catalog_dir(project_dir: Path) -> Path | None:
    cur = project_dir.resolve()
    for _ in range(5):
        cand = cur / "catalog"
        if cand.is_dir():
            return cand
        cur = cur.parent
    return None


def _parse_num(raw: Any) -> float | None:
    if raw is None:
        return None
    s = re.sub(r"[^\d.\-]", "", str(raw).strip())
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def run_budget_gate(
    project_dir: Path,
    density_g_cm3: float = 1.24,
    catalog_dir: Path | None = None,
) -> dict[str, Any]:
    project_dir = project_dir.resolve()
    fails: list[str] = []
    warnings: list[str] = []
    checks: dict[str, Any] = {}

    # 1. Real STL volumes vs genome.json
    stl_dir = project_dir / "design" / "exports"
    stl_vols: dict[str, float] = {}
    if stl_dir.is_dir():
        for p in sorted(stl_dir.glob("*.stl")):
            stl_vols[p.stem] = _stl_volume_cm3(p)
    total_vol_cm3 = round(sum(stl_vols.values()), 3)
    checks["stl_count"] = len(stl_vols)
    checks["stl_total_volume_cm3"] = total_vol_cm3
    checks["estimated_printed_mass_g"] = round(total_vol_cm3 * density_g_cm3, 2)

    genome_path = project_dir / "design" / "genome.json"
    if genome_path.exists() and stl_vols:
        try:
            gdata = json.loads(genome_path.read_text(encoding="utf-8"))
            gparts = gdata.get("parts") if isinstance(gdata, dict) else None
            if isinstance(gparts, dict):
                drifts = []
                for name, meta in gparts.items():
                    if not isinstance(meta, dict):
                        continue
                    gvol = _parse_num(meta.get("volume_cm3"))
                    if gvol is not None and name in stl_vols:
                        if abs(gvol - stl_vols[name]) > 0.25:
                            drifts.append(f"{name}: genome={gvol} cm3 vs stl={stl_vols[name]} cm3")
                if drifts:
                    fails.append("GENOME_STL_VOLUME_DRIFT: " + "; ".join(drifts))
        except Exception as exc:
            warnings.append(f"Could not parse genome.json: {exc}")

    # 2. BOM row math & catalog card existence
    bom_candidates = [
        project_dir / "electronics" / "pcb" / "bom.csv",
        project_dir / "bom.csv",
    ]
    bom_path = next((p for p in bom_candidates if p.exists()), None)
    if bom_path is not None:
        with bom_path.open("r", encoding="utf-8", errors="ignore", newline="") as f:
            rows = list(csv.DictReader(f))
        checks["bom_rows"] = len(rows)
        bom_total = 0.0
        has_price = False
        cat_dir = catalog_dir.resolve() if catalog_dir is not None else _find_catalog_dir(project_dir)
        all_cat_names = {p.name for p in cat_dir.rglob("*.yaml")} if (cat_dir and cat_dir.is_dir()) else set()
        if catalog_dir is not None and not all_cat_names:
            fails.append(f"CATALOG_DIR_EMPTY: --catalog-dir '{catalog_dir}' has no *.yaml files.")
        skipped_yaml_refs: set[str] = set()

        catalog_ref_cols = [
            k
            for k in (rows[0].keys() if rows else [])
            if k and k.strip().lower() in {"catalog_ref", "catalog_card", "catalog", "cots_ref", "cots_card"}
        ]
        for idx, r in enumerate(rows, start=2):
            qty = _parse_num(r.get("qty") or r.get("Qty") or r.get("quantity"))
            unit = _parse_num(r.get("unit_price_cny") or r.get("unit_price_usd") or r.get("unit_price"))
            sub = _parse_num(r.get("subtotal_cny") or r.get("subtotal_usd") or r.get("subtotal"))
            if sub is not None:
                bom_total += sub
                has_price = True
                if qty is not None and unit is not None and abs(qty * unit - sub) > max(0.5, 0.02 * sub):
                    fails.append(
                        f"BOM_ROW_MATH ({bom_path.name}:{idx}): qty({qty}) * unit({unit}) != subtotal({sub})"
                    )
            if catalog_ref_cols:
                blob = " ".join(str(r.get(c) or "") for c in catalog_ref_cols)
            else:
                blob = " ".join(str(v or "") for v in r.values())
            yaml_refs = [
                tok
                for tok in re.findall(r"(?<![a-z0-9._-])([a-z0-9][a-z0-9._-]*\.yaml)", blob)
                if tok != "constraints.yaml"
            ]
            if all_cat_names:
                for tok in yaml_refs:
                    if tok not in all_cat_names:
                        fails.append(f"BOM_MISSING_CATALOG ({bom_path.name}:{idx}): '{tok}' not found in catalog/")
            elif yaml_refs:
                skipped_yaml_refs.update(yaml_refs)
        if skipped_yaml_refs:
            warnings.append(
                f"BOM_CATALOG_SKIPPED: catalog/ not found above '{project_dir}'; "
                f"{len(skipped_yaml_refs)} referenced *.yaml card(s) unverified (pass --catalog-dir to verify)."
            )
        if has_price:
            checks["bom_subtotal_sum"] = round(bom_total, 2)

    status = "FAIL" if fails else "PASS"
    return {
        "status": status,
        "project": str(project_dir),
        "density_g_cm3": density_g_cm3,
        "checks": checks,
        "warnings": warnings,
        "failures": fails,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Cross-File Engineering Budget & BOM Consistency Gate (v0.9.0)")
    ap.add_argument("project_dir", help="Path to project directory (e.g. projects/my-device)")
    ap.add_argument("--density", type=float, default=1.24, help="Filament density in g/cm3 (PLA=1.24, PETG=1.27)")
    ap.add_argument("--catalog-dir", type=Path, default=None, help="Explicit path to repo catalog/ dir for cross-repo blind tests")
    args = ap.parse_args()
    res = run_budget_gate(Path(args.project_dir), density_g_cm3=args.density, catalog_dir=args.catalog_dir)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
