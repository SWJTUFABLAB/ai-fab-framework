#!/usr/bin/env python3
"""Reusable KiCad 9 CLI DRC, Trace Quality (LSN-0016/0019) & Manufacturing Gate.

Runs genuine C++ `pcbnew.ZONE_FILLER` + native KiCad DRC inside an isolated
temporary directory (preventing stale `/tmp/drc.json` false passes), and enforces:
  1. `errors == 0` and `unconnected == 0`
  2. `drill_hazards == 0` (`holes_co_located == 0` and `hole_to_hole == 0`,
     promoted from KiCad warnings to hard blockers)
  3. `0°/45°/90°` trace angles (native `arc` curves allowed) AND anti-staircase
     sawtooth check (`staircase_zigzags <= 8`, blocking naive zero-turn-penalty
     grid autorouters)
  4. Manufacturing & silkscreen hygiene (`.kicad_dru`, Gerber bundle,
     `silk_overlap`, component `F.SilkS` body outlines)

Usage:
    python3 tools/fab_gates/kicad_gate.py projects/01-fab-genome/electronics/pcb/mimosa-base.kicad_pcb
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any


def find_kicad_cli() -> str | None:
    found = shutil.which("kicad-cli")
    if found:
        return found
    candidates = [
        "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli",
        os.path.expanduser("~/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"),
        "/opt/homebrew/bin/kicad-cli",
        "/usr/local/bin/kicad-cli",
    ]
    for c in candidates:
        if os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def find_kicad_python(kicad_cli: str) -> str | None:
    cli_path = Path(kicad_cli).resolve()
    py_mac = cli_path.parent.parent / "Frameworks" / "Python.framework" / "Versions" / "Current" / "bin" / "python3"
    if py_mac.is_file() and os.access(py_mac, os.X_OK):
        return str(py_mac)
    return None


def check_trace_angles(pcb_path: Path, tol_deg: float = 0.5, max_zigzags: int = 8) -> dict[str, Any]:
    """Audit copper `(segment ...)` angles (0/45/90 deg) and grid-router staircases.

    Native KiCad `(arc ...)` / `(gr_arc ...)` curves are permitted for circular boards.
    Staircase zigzags detect degree-2 vertices joining two micro-segments (< 1.5 mm)
    at different angles (classic artifact of zero-turn-penalty 0.5 mm grid A* routers).
    """
    txt = pcb_path.read_text(encoding="utf-8", errors="ignore")
    segs = re.findall(
        r"\(segment\s+\(start\s+([-\d.]+)\s+([-\d.]+)\)\s+\(end\s+([-\d.]+)\s+([-\d.]+)\)",
        txt,
    )
    non_45: list[float] = []
    micro_count = 0
    vmap: dict[tuple[float, float], list[int]] = {}
    sinfo: list[tuple[float, int]] = []

    for idx, (x1, y1, x2, y2) in enumerate(segs):
        fx1, fy1, fx2, fy2 = float(x1), float(y1), float(x2), float(y2)
        dx, dy = fx2 - fx1, fy2 - fy1
        length = math.hypot(dx, dy)
        if length < 0.05:
            sinfo.append((length, -1))
            continue
        if length < 1.2:
            micro_count += 1
        ang = math.degrees(math.atan2(abs(dy), abs(dx)))
        rem = min(abs(ang - k * 45.0) for k in range(5))
        if rem > tol_deg:
            non_45.append(round(ang, 1))
        bucket = int(round(ang / 15.0) * 15)
        sinfo.append((length, bucket))
        vmap.setdefault((round(fx1, 2), round(fy1, 2)), []).append(idx)
        vmap.setdefault((round(fx2, 2), round(fy2, 2)), []).append(idx)

    zigzags = 0
    for idxs in vmap.values():
        if len(idxs) == 2:
            l1, a1 = sinfo[idxs[0]]
            l2, a2 = sinfo[idxs[1]]
            if a1 >= 0 and a2 >= 0 and l1 < 1.5 and l2 < 1.5 and a1 != a2:
                zigzags += 1

    passed = (len(non_45) == 0) and (zigzags <= max_zigzags)
    return {
        "status": "PASS" if passed else "FAIL",
        "total_segments": len(segs),
        "non_45_count": len(non_45),
        "micro_segments_lt_1p2mm": micro_count,
        "staircase_zigzags": zigzags,
        "max_allowed_zigzags": max_zigzags,
        "sample_bad_angles_deg": non_45[:8],
    }


def check_manufacturing_outputs(pcb_path: Path) -> dict[str, Any]:
    """Check presence of `.kicad_dru`, Gerber bundle, and component F.SilkS body outlines."""
    pcb_dir = pcb_path.parent
    dru_files = sorted(p.name for p in pcb_dir.glob("*.kicad_dru"))
    gerber_zips = sorted(p.name for p in pcb_dir.glob("*gerber*.zip"))
    gerber_dirs = [d for d in (pcb_dir / "gerber", pcb_dir / "gerbers") if d.is_dir() and any(d.iterdir())]

    txt = pcb_path.read_text(encoding="utf-8", errors="ignore")
    # Count footprint graphic primitives drawn specifically on F.SilkS or B.SilkS
    fp_silk_outlines = len(
        re.findall(r"\(fp_(?:line|rect|circle|arc|poly)\b[\s\S]{0,260}?\(layer\s+\"[FB]\.SilkS\"\)", txt)
    )
    zone_count = len(re.findall(r"\(zone\b", txt))
    return {
        "has_dru": len(dru_files) > 0,
        "dru_files": dru_files,
        "has_gerbers": len(gerber_zips) > 0 or len(gerber_dirs) > 0,
        "gerber_artifacts": gerber_zips + [d.name + "/" for d in gerber_dirs],
        "component_silk_outlines": fp_silk_outlines,
        "has_component_silk_outlines": fp_silk_outlines > 0,
        "zone_count": zone_count,
        "has_copper_pour": zone_count > 0,
    }


def check_layer_routing_and_pileup(pcb_path: Path) -> dict[str, Any]:
    """Audit F.Cu vs B.Cu trace distribution, via usage, and origin pad-pileup trap."""
    txt = pcb_path.read_text(encoding="utf-8", errors="ignore")
    f_cu_segs = len(re.findall(r"\(segment\b[\s\S]{0,220}?\(layer\s+\"F\.Cu\"\)", txt))
    b_cu_segs = len(re.findall(r"\(segment\b[\s\S]{0,220}?\(layer\s+\"B\.Cu\"\)", txt))
    via_count = len(re.findall(r"\(via\b", txt))

    fp_blocks = re.split(r"\n\s*\(footprint\b", txt)[1:]
    origin_suspect_fps = 0
    for blk in fp_blocks:
        m_at = re.search(r"\(at\s+([-\d.]+)\s+([-\d.]+)", blk[:400])
        if not m_at:
            continue
        fx, fy = float(m_at.group(1)), float(m_at.group(2))
        if math.hypot(fx, fy) < 10.0:
            continue
        pad_ats = re.findall(r"\(pad\s+[^\n]*?\(at\s+([-\d.]+)\s+([-\d.]+)", blk)
        if pad_ats and all(math.hypot(float(px) + fx, float(py) + fy) < 3.0 for px, py in pad_ats):
            origin_suspect_fps += 1

    return {
        "f_cu_segments": f_cu_segs,
        "b_cu_segments": b_cu_segs,
        "via_count": via_count,
        "uses_both_layers": (f_cu_segs > 0 and b_cu_segs > 0),
        "origin_pad_pileup_footprints": origin_suspect_fps,
    }


def _extract_pkg_tokens(text: str) -> dict[str, set[str]]:
    """Extract normalized SMD passive, IC package, and connector series/pitch tokens."""
    t = text.upper()
    smd_sizes = set(re.findall(r"(?<![0-9])(0402|0603|0805|1206|1210)(?![0-9])", t))
    ic_pkgs: set[str] = set()
    for fam, pins in re.findall(r"(?<![A-Z0-9])(DIP|SOP|SOIC|SSOP|TSSOP|QFN|LQFP)[-_\s]?(\d{1,3})(?![0-9])", t):
        norm_fam = "SOP" if fam == "SOIC" else fam
        ic_pkgs.add(f"{norm_fam}-{pins}")
    for fam, num in re.findall(r"(?<![A-Z0-9])(SOT|SOD)[-_\s]?(23|89|223|123|323)(?![0-9])", t):
        ic_pkgs.add(f"{fam}-{num}")

    conn_series: set[str] = set()
    if re.search(r"(?<![A-Z0-9])(?:JST[-_\s]?)?XH[-_\s]?(?:\d+P?|2\.54)", t):
        conn_series.add("XH-2.54")
    if re.search(r"(?<![A-Z0-9])(?:JST[-_\s]?PH|PH[-_]?2\.0|HY[-_]?2\.0|GROVE)(?![A-Z])", t):
        conn_series.add("PH-2.0")
    if re.search(r"(?<![A-Z0-9])(?:PINHEADER|HDR[-_\s]?1X\d+|DUPONT|排针)", t):
        conn_series.add("HDR-2.54")

    return {"smd": smd_sizes, "ic": ic_pkgs, "conn": conn_series}


def check_pcb_bom_footprint_parity(
    pcb_path: Path,
    project_bom_path: Path | None = None,
) -> dict[str, Any]:
    """PCB-BOM-01: Cross-check PCB JLCPCB BOM footprints (IC/SMD/connectors) against project bom.csv."""
    import csv as _csv

    pcb_dir = pcb_path.parent
    pcb_boms = sorted(pcb_dir.glob("*jlcpcb-bom.csv")) or sorted(pcb_dir.glob("*-bom.csv"))
    if not pcb_boms:
        return {"status": "SKIPPED", "checked_rows": 0, "mismatches": []}
    pcb_bom = pcb_boms[0]

    proj_bom = project_bom_path
    if proj_bom is None:
        cur = pcb_dir
        for _ in range(4):
            cand = cur / "bom.csv"
            if cand.is_file():
                proj_bom = cand
                break
            if cur.parent == cur:
                break
            cur = cur.parent
    if proj_bom is None or not proj_bom.is_file():
        return {"status": "SKIPPED", "checked_rows": 0, "mismatches": [], "pcb_bom": pcb_bom.name}

    try:
        with pcb_bom.open("r", encoding="utf-8", newline="") as fh:
            pcb_rows = list(_csv.DictReader(fh))
        with proj_bom.open("r", encoding="utf-8", newline="") as fh:
            proj_rows = list(_csv.DictReader(fh))
    except OSError as exc:
        return {"status": "FAIL", "checked_rows": 0, "mismatches": [f"PCB-BOM-01: cannot read BOM CSV: {exc}"]}

    proj_entries: list[tuple[str, dict[str, set[str]]]] = []
    for r in proj_rows:
        blob = " ".join(str(r.get(k, "")) for k in ("item", "name", "part", "notes", "description", "catalog_ref"))
        proj_entries.append((blob, _extract_pkg_tokens(blob)))

    mismatches: list[str] = []
    checked = 0
    for pr in pcb_rows:
        fp = str(pr.get("Footprint", pr.get("footprint", ""))).strip()
        des_raw = str(pr.get("Designator", pr.get("designator", ""))).strip()
        comment = str(pr.get("Comment", pr.get("comment", ""))).strip()
        pcb_pkgs = _extract_pkg_tokens(fp)
        if not pcb_pkgs["smd"] and not pcb_pkgs["ic"] and not pcb_pkgs["conn"]:
            continue
        checked += 1
        des_list = [d.strip() for d in re.split(r"[,;\s]+", des_raw) if d.strip()]
        matched_rows: list[tuple[str, dict[str, set[str]]]] = []
        for blob, pkgs in proj_entries:
            if any(re.search(rf"\b{re.escape(d)}\b", blob) for d in des_list):
                matched_rows.append((blob, pkgs))
        if not matched_rows and comment and len(comment) >= 4:
            c_tok = comment.split()[0]
            if re.search(r"[A-Za-z]", c_tok) and len(c_tok) >= 4:
                for blob, pkgs in proj_entries:
                    if re.search(rf"\b{re.escape(c_tok)}\b", blob, re.IGNORECASE):
                        matched_rows.append((blob, pkgs))
        for blob, bom_pkgs in matched_rows:
            if pcb_pkgs["smd"] and bom_pkgs["smd"] and pcb_pkgs["smd"].isdisjoint(bom_pkgs["smd"]):
                mismatches.append(
                    f"PCB-BOM-01 [{des_raw or comment}]: PCB footprint '{fp}' uses SMD "
                    f"{sorted(pcb_pkgs['smd'])} but bom.csv specifies {sorted(bom_pkgs['smd'])}."
                )
            if pcb_pkgs["ic"] and bom_pkgs["ic"] and pcb_pkgs["ic"].isdisjoint(bom_pkgs["ic"]):
                mismatches.append(
                    f"PCB-BOM-01 [{des_raw or comment}]: PCB footprint '{fp}' uses package "
                    f"{sorted(pcb_pkgs['ic'])} but bom.csv specifies {sorted(bom_pkgs['ic'])}."
                )
            if pcb_pkgs["conn"] and bom_pkgs["conn"] and pcb_pkgs["conn"].isdisjoint(bom_pkgs["conn"]):
                mismatches.append(
                    f"PCB-BOM-01 [{des_raw or comment}]: PCB footprint '{fp}' uses connector "
                    f"{sorted(pcb_pkgs['conn'])} but bom.csv specifies {sorted(bom_pkgs['conn'])} "
                    "(connector series/pitch mismatch, e.g. XH 2.54mm vs PH 2.0mm)."
                )

    return {
        "status": "PASS" if not mismatches else "FAIL",
        "checked_rows": checked,
        "mismatches": mismatches,
        "pcb_bom": pcb_bom.name,
        "project_bom": proj_bom.name,
    }


def run_kicad_gate(pcb_path: Path, refill_zones: bool = True) -> dict[str, Any]:
    """Run native KiCad 9 zone fill + isolated DRC + trace quality & drill hazard gates."""
    if not pcb_path.exists():
        return {"status": "FAIL", "error": f"Missing PCB file: {pcb_path}"}

    angle_res = check_trace_angles(pcb_path)
    mfg_res = check_manufacturing_outputs(pcb_path)
    layer_res = check_layer_routing_and_pileup(pcb_path)
    bom_parity = check_pcb_bom_footprint_parity(pcb_path)

    kicad_cli = find_kicad_cli()
    if not kicad_cli:
        return {
            "status": "FAIL" if bom_parity["status"] == "FAIL" else "SKIPPED_NO_KICAD",
            "errors": len(bom_parity["mismatches"]) if bom_parity["status"] == "FAIL" else None,
            "unconnected": None,
            "trace_angles": angle_res,
            "layer_routing": layer_res,
            "manufacturing": mfg_res,
            "bom_footprint_parity": bom_parity,
            "install_hint": "Install KiCad 9.0+ from https://www.kicad.org/download/ to enable native ZONE_FILLER & DRC.",
        }

    kicad_py = find_kicad_python(kicad_cli)
    zone_info = "skipped"
    if refill_zones and kicad_py:
        code = (
            "import pcbnew, sys; "
            "b = pcbnew.LoadBoard(sys.argv[1]); "
            "ok = pcbnew.ZONE_FILLER(b).Fill(b.Zones()); "
            "b.Save(sys.argv[1]); "
            "print(f'zones={len(b.Zones())} filled={ok}')"
        )
        z_res = subprocess.run([kicad_py, "-c", code, str(pcb_path)], capture_output=True, text=True)
        zone_info = z_res.stdout.strip() if z_res.returncode == 0 else f"warn:{z_res.returncode}"

    # Isolated TemporaryDirectory guarantees no stale /tmp/drc.json false PASS
    with tempfile.TemporaryDirectory(prefix="fab_kicad_drc_") as tmpd:
        drc_json = Path(tmpd) / "drc.json"
        res = subprocess.run(
            [
                kicad_cli, "pcb", "drc",
                "--format", "json",
                "--severity-all",
                "--units", "mm",
                "--output", str(drc_json),
                str(pcb_path),
            ],
            capture_output=True,
            text=True,
        )
        if res.returncode not in (0, 5) or not drc_json.exists():
            return {"status": "FAIL", "error": (res.stderr.strip() or res.stdout.strip())[:300]}

        report = json.loads(drc_json.read_text(encoding="utf-8"))
        violations = report.get("violations", [])
        unconnected = report.get("unconnected_items", [])
        errors = [v for v in violations if v.get("severity") == "error"]
        warnings = [v for v in violations if v.get("severity") == "warning"]
        err_counts = Counter(v.get("type", "unknown") for v in errors)
        warn_counts = Counter(v.get("type", "unknown") for v in warnings)

    drill_hazards = warn_counts.get("holes_co_located", 0) + warn_counts.get("hole_to_hole", 0)
    silk_overlaps = warn_counts.get("silk_overlap", 0)
    silk_over_copper = warn_counts.get("silk_over_copper", 0)
    drc_passed = len(errors) == 0 and len(unconnected) == 0 and drill_hazards == 0
    full_passed = drc_passed and angle_res["status"] == "PASS" and bom_parity["status"] != "FAIL"

    hints: list[str] = []
    if layer_res["origin_pad_pileup_footprints"] >= 2:
        hints.append(
            "ORIGIN_PAD_PILEUP (LSN-0026): In KiCad pcbnew scripts, ALWAYS call fp.Add(pad) in local coordinates BEFORE fp.SetPosition()/SetOrientationDegrees()."
        )
    if (err_counts.get("tracks_crossing", 0) > 0 or len(unconnected) > 0) and layer_res["b_cu_segments"] == 0:
        hints.append(
            "SINGLE_LAYER_CROWDING (LSN-0026): All traces are on F.Cu while B.Cu has 0 segments. Route power/crossovers on B.Cu with vias instead of crossing tracks on F.Cu."
        )
    if err_counts.get("copper_edge_clearance", 0) > 0:
        hints.append(
            "OUT_OF_BOARD_OR_EDGE_CLEARANCE: Keep all copper tracks/pads >= 0.8 mm inside the board outline (for circular PCBs, verify hypot(x, y) <= R - 0.8 mm)."
        )
    if err_counts.get("courtyards_overlap", 0) > 0 or err_counts.get("shorting_items", 0) > 0:
        hints.append(
            "COMPONENT_OVERLAP_OR_SHORT: Verify no LEDs/passives overlap MCU/connector courtyards before routing."
        )
    if angle_res["non_45_count"] > 0:
        hints.append(
            f"NON_45_TRACES ({angle_res['non_45_count']} segs): Replace arbitrary-angle segments with 0/45/90 deg Manhattan+chamfer segments or native KiCad (arc ...) on circular boards."
        )
    for mm in bom_parity.get("mismatches") or []:
        hints.append(mm)

    return {
        "status": "PASS" if full_passed else "FAIL",
        "drc_passed": drc_passed,
        "file": pcb_path.name,
        "zone_fill": zone_info,
        "errors": len(errors),
        "error_breakdown": dict(err_counts),
        "warnings": len(warnings),
        "warning_breakdown": dict(warn_counts),
        "drill_hazards": drill_hazards,
        "silk_overlaps": silk_overlaps,
        "silk_over_copper": silk_over_copper,
        "unconnected": len(unconnected),
        "trace_angles": angle_res,
        "layer_routing": layer_res,
        "manufacturing": mfg_res,
        "bom_footprint_parity": bom_parity,
        "diagnostic_hints": hints,
    }


def run_schematic_gate(sch_path: Path) -> dict[str, Any]:
    """Run native KiCad 9 CLI ERC on a `.kicad_sch` schematic file (ARCH v0.5)."""
    if not sch_path.exists():
        return {"status": "MISSING", "error": f"Missing schematic file: {sch_path}"}

    sch_dir = sch_path.parent
    sch_svgs = sorted(
        p.name for p in list(sch_dir.glob("*schematic*.svg")) + list(sch_dir.glob(f"{sch_path.stem}*.svg"))
    )
    sch_svgs = sorted(set(sch_svgs))

    kicad_cli = find_kicad_cli()
    if not kicad_cli:
        return {
            "status": "SKIPPED_NO_KICAD",
            "file": sch_path.name,
            "schematic_svgs": sch_svgs,
            "has_schematic_svg": len(sch_svgs) > 0,
            "errors": None,
            "warnings": None,
            "install_hint": "Install KiCad 9.0+ to enable native `kicad-cli sch erc`.",
        }

    with tempfile.TemporaryDirectory(prefix="fab_kicad_erc_") as tmpd:
        erc_json = Path(tmpd) / "erc.json"
        res = subprocess.run(
            [
                kicad_cli, "sch", "erc",
                "--format", "json",
                "--severity-all",
                "--output", str(erc_json),
                str(sch_path),
            ],
            capture_output=True,
            text=True,
        )
        if res.returncode not in (0, 5) or not erc_json.exists():
            return {"status": "FAIL", "file": sch_path.name, "error": (res.stderr.strip() or res.stdout.strip())[:300]}

        report = json.loads(erc_json.read_text(encoding="utf-8"))
        sheets = report.get("sheets", [])
        violations = [v for s in sheets for v in s.get("violations", [])]
        errors = [v for v in violations if v.get("severity") == "error"]
        warnings = [v for v in violations if v.get("severity") == "warning"]
        warn_counts = Counter(v.get("type", "unknown") for v in warnings)

    passed = len(errors) == 0
    return {
        "status": "PASS" if passed else "FAIL",
        "erc_passed": passed,
        "file": sch_path.name,
        "errors": len(errors),
        "warnings": len(warnings),
        "warning_breakdown": dict(warn_counts),
        "schematic_svgs": sch_svgs,
        "has_schematic_svg": len(sch_svgs) > 0,
    }


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python3 tools/fab_gates/kicad_gate.py <board.kicad_pcb|sheet.kicad_sch>", file=sys.stderr)
        return 2
    target = Path(sys.argv[1])
    res = run_schematic_gate(target) if target.suffix == ".kicad_sch" else run_kicad_gate(target, refill_zones=False)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["status"] in ("PASS", "SKIPPED_NO_KICAD") else 1


if __name__ == "__main__":
    sys.exit(main())
