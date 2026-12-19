#!/usr/bin/env python3
"""Zero-Dependency JLCPCB SMT BOM & Pick-and-Place (CPL) Exporter.

Generates manufacturing-ready JLCPCB PCBA files directly from `fab_pcb`
placement data, even when local KiCad binaries are unavailable (`--skip-kicad`):
  - `<board>-jlcpcb-bom.csv`  (`Comment,Designator,Footprint,LCSC Part #`)
  - `<board>-jlcpcb-cpl.csv`  (`Designator,Mid X,Mid Y,Layer,Rotation`)

Coordinate & Orientation Conventions:
  - KiCad PCB files use Y-down coordinates; JLCPCB CPL expects standard
    Gerber Cartesian Y-up coordinates, so `Mid Y = -y`.
  - Default rotation offsets compensate for differences between `FabPCB:*`
    footprint local orientations and JLCPCB's tape-and-reel 0-degree reference.
  - Any component may override its rotation offset via `jlcpcb_rot_offset` in
    `pcb-manifest.json`. Always verify polarized ICs/LEDs in JLCPCB's 3D
    assembly preview before confirming an SMT order.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

# Default rotation offset (degrees, added CCW to KiCad rot) from FabPCB:*
# local footprint orientation to JLCPCB standard 0-degree orientation.
JLCPCB_ROTATION_OFFSETS: dict[str, float] = {
    "SMD_0603": 0.0,
    "SMD_0805": 0.0,
    "SMD_1206": 0.0,
    "SOD_123": 0.0,
    "SOT23_3": 0.0,
    "WS2812B_5050": 180.0,
}

# Footprint keys that are polarized and warrant a 3D preview check reminder.
POLARIZED_FOOTPRINTS: set[str] = {
    "SOD_123",
    "SOT23_3",
    "WS2812B_5050",
}

_LCSC_PATTERN = re.compile(r"^C\d{4,}$")
_NATURAL_REF_PATTERN = re.compile(r"^([A-Za-z_]+)(\d+)(.*)$")


def _canonical_type(fp_type: str) -> str:
    key = fp_type.strip().upper().replace("-", "_")
    alias_map = {
        "0603": "SMD_0603",
        "R_0603": "SMD_0603",
        "C_0603": "SMD_0603",
        "0805": "SMD_0805",
        "R_0805": "SMD_0805",
        "C_0805": "SMD_0805",
        "1206": "SMD_1206",
        "R_1206": "SMD_1206",
        "C_1206": "SMD_1206",
        "SOD123": "SOD_123",
        "SOT23": "SOT23_3",
        "SOT_23": "SOT23_3",
        "WS2812B": "WS2812B_5050",
        "LED_5050": "WS2812B_5050",
        "TP": "TEST_POINT",
    }
    return alias_map.get(key, key)


def _natural_ref_key(ref: str) -> tuple[str, int, str]:
    m = _NATURAL_REF_PATTERN.match(ref.strip())
    if m:
        return (m.group(1).upper(), int(m.group(2)), m.group(3))
    return (ref.upper(), 0, "")


def normalize_angle(deg: float) -> float:
    """Normalize rotation angle to [0.0, 360.0) rounded to 2 decimal places."""
    val = round(deg % 360.0, 2)
    return 0.0 if val >= 360.0 or abs(val) < 1e-9 else val


def normalize_layer(layer: str | None) -> str:
    """Map KiCad or human layer names to JLCPCB 'Top' or 'Bottom'."""
    if not layer:
        return "Top"
    low = str(layer).strip().lower()
    if low in ("b.cu", "bottom", "bot", "back"):
        return "Bottom"
    return "Top"


def classify_component(item: dict[str, Any]) -> str:
    """Classify a placed component as 'dnp', 'mechanical', 'smd', or 'tht'."""
    if bool(item.get("dnp", False)):
        return "dnp"

    canon = _canonical_type(str(item.get("type", "")))
    if canon.startswith("MOUNT_") or canon == "TEST_POINT":
        return "mechanical"

    fp_def = item.get("fp_def")
    pads = getattr(fp_def, "pads", None) if fp_def is not None else None
    if pads is not None:
        electrical_pads = [p for p in pads if getattr(p, "pad_type", "") != "np_thru_hole"]
        if not electrical_pads:
            return "mechanical"
        if item.get("smt") is True:
            return "smd"
        if item.get("smt") is False:
            return "tht"
        if all(getattr(p, "pad_type", "") == "smd" for p in electrical_pads):
            return "smd"
        return "tht"

    # Fallback if called without FootprintDef
    if item.get("smt") is True or canon in JLCPCB_ROTATION_OFFSETS:
        return "smd"
    return "tht"


def _short_footprint_name(item: dict[str, Any]) -> str:
    fp_def = item.get("fp_def")
    if fp_def is not None and getattr(fp_def, "fp_id", ""):
        fp_id = str(fp_def.fp_id)
        return fp_id.split(":", 1)[1] if ":" in fp_id else fp_id
    return str(item.get("type", "UNKNOWN"))


def export_jlcpcb_smt(
    placed: list[dict[str, Any]],
    out_dir: Path,
    board_name: str,
    include_tht_in_cpl: bool = False,
) -> dict[str, Any]:
    """Export JLCPCB-compatible BOM and CPL CSV files and return readiness summary."""
    out_dir.mkdir(parents=True, exist_ok=True)
    bom_path = out_dir / f"{board_name}-jlcpcb-bom.csv"
    cpl_path = out_dir / f"{board_name}-jlcpcb-cpl.csv"

    smd_items: list[dict[str, Any]] = []
    tht_items: list[dict[str, Any]] = []
    mechanical_excluded: list[str] = []
    dnp_excluded: list[str] = []
    missing_lcsc_refs: list[str] = []
    invalid_lcsc_refs: list[str] = []
    polarized_refs: list[str] = []

    for item in placed:
        ref = str(item["ref"])
        kind = classify_component(item)
        if kind == "dnp":
            dnp_excluded.append(ref)
        elif kind == "mechanical":
            mechanical_excluded.append(ref)
        elif kind == "smd":
            smd_items.append(item)
            canon = _canonical_type(str(item.get("type", "")))
            if canon in POLARIZED_FOOTPRINTS:
                polarized_refs.append(ref)
        else:
            tht_items.append(item)

    # Validate LCSC part numbers on SMD components (and any THT with lcsc supplied)
    for item in smd_items:
        ref = str(item["ref"])
        lcsc = str(item.get("lcsc", "") or "").strip().upper()
        if not lcsc:
            missing_lcsc_refs.append(ref)
        elif not _LCSC_PATTERN.match(lcsc):
            invalid_lcsc_refs.append(f"{ref} ({lcsc})")

    for item in tht_items:
        ref = str(item["ref"])
        lcsc = str(item.get("lcsc", "") or "").strip().upper()
        if lcsc and not _LCSC_PATTERN.match(lcsc):
            invalid_lcsc_refs.append(f"{ref} ({lcsc})")

    # 1. Build grouped BOM rows (all populated SMD + THT components)
    bom_groups: dict[tuple[str, str, str], list[str]] = {}
    for item in smd_items + tht_items:
        comment = str(item.get("value", item.get("type", ""))).strip()
        footprint = _short_footprint_name(item)
        lcsc = str(item.get("lcsc", "") or "").strip().upper()
        key = (comment, footprint, lcsc)
        bom_groups.setdefault(key, []).append(str(item["ref"]))

    bom_rows: list[list[str]] = []
    for (comment, footprint, lcsc), refs in sorted(
        bom_groups.items(),
        key=lambda kv: _natural_ref_key(sorted(kv[1], key=_natural_ref_key)[0]),
    ):
        sorted_refs = sorted(refs, key=_natural_ref_key)
        bom_rows.append([comment, ",".join(sorted_refs), footprint, lcsc])

    with bom_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        writer.writerows(bom_rows)

    # 2. Build CPL rows (SMD by default; optionally include THT)
    cpl_candidates = list(smd_items) + (list(tht_items) if include_tht_in_cpl else [])
    cpl_candidates.sort(key=lambda it: _natural_ref_key(str(it["ref"])))

    cpl_rows: list[list[str]] = []
    for item in cpl_candidates:
        ref = str(item["ref"])
        canon = _canonical_type(str(item.get("type", "")))
        x = float(item["x"])
        y = float(item["y"])
        rot = float(item.get("rot", 0.0))
        if "jlcpcb_rot_offset" in item and item["jlcpcb_rot_offset"] is not None:
            offset = float(item["jlcpcb_rot_offset"])
        else:
            offset = JLCPCB_ROTATION_OFFSETS.get(canon, 0.0)
        layer = normalize_layer(item.get("layer"))
        final_rot = normalize_angle(rot + offset)
        mid_x = f"{x:.4f}mm"
        mid_y = f"{-y:.4f}mm"  # KiCad Y-down -> Gerber/JLCPCB Cartesian Y-up
        cpl_rows.append([ref, mid_x, mid_y, layer, f"{final_rot:.2f}"])

    with cpl_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        writer.writerows(cpl_rows)

    warnings: list[str] = []
    if missing_lcsc_refs:
        warnings.append(
            f"SMT BOM missing `lcsc` part numbers for {len(missing_lcsc_refs)} SMD component(s): "
            f"{', '.join(sorted(missing_lcsc_refs, key=_natural_ref_key))}. "
            "Add `\"lcsc\": \"Cxxxxx\"` in pcb-manifest.json before JLCPCB PCBA upload."
        )
    if invalid_lcsc_refs:
        warnings.append(
            f"Invalid LCSC part number format (expected C followed by digits): {', '.join(invalid_lcsc_refs)}."
        )
    if polarized_refs:
        warnings.append(
            f"Verify polarized SMD orientation in JLCPCB 3D assembly preview for: "
            f"{', '.join(sorted(polarized_refs, key=_natural_ref_key))} "
            "(override per-part with `jlcpcb_rot_offset` if needed)."
        )
    if tht_items and not include_tht_in_cpl:
        warnings.append(
            f"{len(tht_items)} through-hole component(s) excluded from SMT CPL (hand-solder or select JLCPCB THT assembly)."
        )

    ready = (len(smd_items) > 0) and (not missing_lcsc_refs) and (not invalid_lcsc_refs)

    return {
        "bom_csv": str(bom_path),
        "cpl_csv": str(cpl_path),
        "smd_count": len(smd_items),
        "tht_count": len(tht_items),
        "mechanical_excluded": sorted(mechanical_excluded, key=_natural_ref_key),
        "dnp_excluded": sorted(dnp_excluded, key=_natural_ref_key),
        "bom_rows": len(bom_rows),
        "cpl_rows": len(cpl_rows),
        "missing_lcsc_refs": sorted(missing_lcsc_refs, key=_natural_ref_key),
        "invalid_lcsc_refs": invalid_lcsc_refs,
        "ready_for_jlcpcb_smt": ready,
        "warnings": warnings,
    }
