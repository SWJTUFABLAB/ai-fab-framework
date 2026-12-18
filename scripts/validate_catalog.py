#!/usr/bin/env python3
"""Zero-dependency validator for catalog/**/*.yaml and catalog/models/manifest.json.

Ensures:
1. Every COTS hardware card has verified official sources, evidence grading,
   mechanical envelope, mounting holes, connector keepout, electrical specs,
   KiCad footprint, and valid optional `model_3d.glb` references.
2. Every entry in `catalog/models/manifest.json` has existing `.glb` and `.meta.json`
   files, non-FAIL compliance status, and valid calibrated `ports` schema (`pos_mm`,
   `axis`, optional `pin_axis`).

Usage:
    python3 scripts/validate_catalog.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG_ROOT = ROOT / "catalog"
CATALOG_SUBDIRS = (
    "seeed-cots",
    "micro-uav",
    "power-battery",
    "laser-enclosure",
    "desktop-iot",
    "motion-mechanism",
    "acoustic-audio",
    "optics-light",
    "thermal-highpower",
    "outdoor-weatherproof",
    "cnc-milling-fixture",
)

VALID_EVIDENCE = {
    "E0_unverified",
    "E1_wiki_only",
    "E2_cad_verified",
    "E3_physical_verified",
}

REQUIRED_TOP_KEYS = {
    "id",
    "name",
    "sku",
    "source_url",
    "verified_date",
    "evidence_level",
    "envelope_mm",
    "mounting_holes",
    "connector_keepout",
    "electrical",
    "kicad_footprint",
}

VALID_PORT_AXES = {"+x", "-x", "+y", "-y", "+z", "-z", "x", "y", "z"}


def parse_top_level_yaml(text: str) -> dict[str, str]:
    """Minimal zero-dependency parser for top-level YAML keys & scalar values."""
    data: dict[str, str] = {}
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if not raw.startswith(" ") and ":" in raw:
            k, v = raw.split(":", 1)
            data[k.strip()] = v.strip().strip('"').strip("'")
    return data


def validate_catalog() -> tuple[int, list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    if not CATALOG_ROOT.exists():
        return 0, [f"Missing catalog directory: {CATALOG_ROOT}"], []

    yaml_files: list[Path] = []
    for sub in CATALOG_SUBDIRS:
        sub_dir = CATALOG_ROOT / sub
        if sub_dir.exists():
            yaml_files.extend(sorted(sub_dir.glob("*.yaml")))
    if not yaml_files:
        return 0, [f"No COTS YAML files found under {CATALOG_ROOT}"], []

    for yf in yaml_files:
        rel = yf.relative_to(ROOT)
        raw_text = yf.read_text(encoding="utf-8")
        data = parse_top_level_yaml(raw_text)

        missing = REQUIRED_TOP_KEYS - set(data.keys())
        if missing:
            errors.append(f"[CATALOG] {rel} missing required key(s): {', '.join(sorted(missing))}")

        url = data.get("source_url", "")
        if url and not url.startswith(("http://", "https://")):
            errors.append(f"[CATALOG] {rel} invalid source_url: {url}")

        vdate = data.get("verified_date", "")
        if vdate and not re.match(r"^\d{4}-\d{2}-\d{2}$", vdate):
            errors.append(f"[CATALOG] {rel} verified_date must be YYYY-MM-DD, got: {vdate}")

        ev = data.get("evidence_level", "")
        if ev not in VALID_EVIDENCE:
            errors.append(f"[CATALOG] {rel} invalid evidence_level '{ev}' (allowed: {sorted(VALID_EVIDENCE)})")
        elif ev == "E0_unverified":
            warnings.append(f"[CATALOG] {rel} is E0_unverified — tight-fit 3D brackets are blocked until verified.")

        if "model_3d" in data:
            m_glb = re.search(r'(?m)^\s+glb:\s*["\x27]?([^"\x27\n#]+?)["\x27]?\s*$', raw_text)
            if not m_glb:
                errors.append(f"[CATALOG] {rel} declares model_3d but is missing model_3d.glb path")
            else:
                glb_rel = m_glb.group(1).strip()
                glb_path = (CATALOG_ROOT / "models" / glb_rel).resolve()
                if not glb_path.is_file():
                    errors.append(f"[CATALOG] {rel} references missing 3D model: catalog/models/{glb_rel}")

    return len(yaml_files), errors, warnings


def validate_models_catalog() -> tuple[int, int, list[str], list[str]]:
    """Validate `catalog/models/manifest.json`, GLB/meta pairs, compliance & calibrated ports."""
    errors: list[str] = []
    warnings: list[str] = []
    models_root = CATALOG_ROOT / "models"
    manifest_path = models_root / "manifest.json"
    if not manifest_path.is_file():
        return 0, 0, [f"[MODELS] Missing COTS 3D model manifest: {manifest_path.relative_to(ROOT)}"], []

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return 0, 0, [f"[MODELS] Invalid JSON in {manifest_path.relative_to(ROOT)}: {exc}"], []

    entries = manifest.get("models")
    if not isinstance(entries, list):
        return 0, 0, ["[MODELS] manifest.json 'models' must be a list"], []

    calibrated_models = 0
    seen_ids: set[str] = set()
    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append(f"[MODELS] Entry #{idx} is not an object")
            continue
        mid = str(entry.get("id") or "").strip()
        if not mid:
            errors.append(f"[MODELS] Entry #{idx} missing 'id'")
            continue
        if mid in seen_ids:
            errors.append(f"[MODELS] Duplicate model id in manifest.json: {mid}")
        seen_ids.add(mid)

        glb_rel = str(entry.get("glb") or "").strip()
        meta_rel = str(entry.get("meta") or "").strip()
        glb_path = (models_root / glb_rel).resolve() if glb_rel else None
        meta_path = (models_root / meta_rel).resolve() if meta_rel else None

        if not glb_rel or not glb_path or not glb_path.is_file():
            errors.append(f"[MODELS] {mid} missing GLB file: catalog/models/{glb_rel}")
        if not meta_rel or not meta_path or not meta_path.is_file():
            errors.append(f"[MODELS] {mid} missing meta file: catalog/models/{meta_rel}")
            continue

        if str(entry.get("status") or "").upper() == "FAIL":
            errors.append(f"[MODELS] {mid} has FAIL compliance status in manifest.json")

        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"[MODELS] {mid} invalid meta JSON: {exc}")
            continue

        if str((meta.get("compliance") or {}).get("status") or "").upper() == "FAIL":
            errors.append(f"[MODELS] {mid} has FAIL compliance status in {meta_rel}")

        ports = meta.get("ports") or []
        if isinstance(ports, list) and len(ports) > 0:
            calibrated_models += 1
            for p_idx, p in enumerate(ports):
                if not isinstance(p, dict):
                    errors.append(f"[MODELS] {mid} port #{p_idx} must be an object")
                    continue
                if not str(p.get("id") or "").strip():
                    errors.append(f"[MODELS] {mid} port #{p_idx} missing 'id'")
                pos = p.get("pos_mm")
                if not (isinstance(pos, list) and len(pos) == 3 and all(isinstance(v, (int, float)) for v in pos)):
                    errors.append(f"[MODELS] {mid} port '{p.get('id')}' invalid pos_mm (must be 3 numbers)")
                ax = str(p.get("axis") or "").lower()
                if ax not in VALID_PORT_AXES:
                    errors.append(f"[MODELS] {mid} port '{p.get('id')}' invalid axis '{ax}'")
                pax = p.get("pin_axis")
                if pax is not None and str(pax).lower() not in VALID_PORT_AXES:
                    errors.append(f"[MODELS] {mid} port '{p.get('id')}' invalid pin_axis '{pax}'")

    return len(entries), calibrated_models, errors, warnings


def main() -> int:
    count, errors, warnings = validate_catalog()
    m_count, cal_count, m_errs, m_warns = validate_models_catalog()
    errors.extend(m_errs)
    warnings.extend(m_warns)
    print(f"Checked {count} COTS hardware catalog YAML file(s).")
    print(f"Checked {m_count} COTS 3D GLB model(s) ({cal_count} with calibrated ports).")
    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")
    if errors:
        print(f"Catalog validation FAILED with {len(errors)} error(s) and {len(warnings)} warning(s).")
        return 1
    print(f"Catalog validation PASSED with 0 errors and {len(warnings)} warning(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
