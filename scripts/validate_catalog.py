#!/usr/bin/env python3
"""Zero-dependency validator for catalog/seeed-cots/*.yaml (LSN-0018 & PRD v0.2).

Ensures every COTS hardware card has verified official sources, evidence grading,
mechanical envelope, mounting holes, connector keepout, electrical specs, and KiCad footprint.

Usage:
    python3 scripts/validate_catalog.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG_ROOT = ROOT / "catalog"
CATALOG_SUBDIRS = ("seeed-cots", "micro-uav", "power-battery", "laser-enclosure", "desktop-iot", "motion-mechanism", "acoustic-audio", "optics-light", "thermal-highpower", "outdoor-weatherproof", "cnc-milling-fixture")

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
        data = parse_top_level_yaml(yf.read_text(encoding="utf-8"))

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

        # Optional 3D model link verification (catalog/models/...)
        if "model_3d" in data:
            raw_text = yf.read_text(encoding="utf-8")
            m_glb = re.search(r"(?m)^\s+glb:\s*[\"']?([^\"'\n#]+?)[\"']?\s*$", raw_text)
            if not m_glb:
                errors.append(f"[CATALOG] {rel} declares model_3d but is missing model_3d.glb path")
            else:
                glb_rel = m_glb.group(1).strip()
                glb_path = (CATALOG_ROOT / "models" / glb_rel).resolve()
                if not glb_path.is_file():
                    errors.append(f"[CATALOG] {rel} references missing 3D model: catalog/models/{glb_rel}")

    return len(yaml_files), errors, warnings


def main() -> int:
    count, errors, warnings = validate_catalog()
    print(f"Checked {count} COTS hardware catalog YAML file(s).")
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
