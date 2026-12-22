#!/usr/bin/env python3
"""Offline 3D Cockpit Regression Gate (`cockpit_gate.py`) for ai-digital-fabrication.

Zero-dependency pure-stdlib regression gate verifying compiled offline cockpit HTML
deliverables (`guide/index.html` or `showcase/*/index.html`):
  1. `COCKPIT-CDN-01`: Zero external HTTP(S) `<script>`, `<link>`, or `@import` CDN dependencies.
  2. `COCKPIT-LINKS-01`: Every local relative companion `.html` / asset link resolves on disk.
  3. `COCKPIT-PAYLOAD-01`: Valid WebGL `<canvas>` mount, zero SVG `NaN` bugs, zero unresolved `{{...}}` placeholders.
  4. `COCKPIT-WIRING3D-01`: When 3D wiring payload is embedded, verifies 0 collisions and valid conductors.
  5. `COCKPIT-KINEMATICS-01`: When `design/mech-spec.json` declares `kinematics.joints` (or `KINEMATICS` is embedded), verifies embedded motion simulator payload and that every joint part resolves in `PARTS`.
  6. `COCKPIT-STEPS-01`: Verifies multi-part cockpits include valid monotonic `assembly_steps`, 100% part step coverage (0 orphan STLs), non-empty descriptions, and resolvable step part references.

Usage:
  python3 tools/fab_gates/cockpit_gate.py <path/to/index.html> [--json]
  python3 tools/fab_gates/cockpit_gate.py --audit-showcases [--json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]


def _extract_js_json_literal(html: str, marker: str, open_ch: str, close_ch: str) -> Any:
    """Extract a JSON object or array assigned after a JS marker like `const PARTS = `."""
    idx = html.find(marker)
    if idx < 0:
        return None
    start = html.find(open_ch, idx + len(marker))
    if start < 0:
        return None
    depth = 0
    in_str = False
    esc = False
    for pos in range(start, len(html)):
        ch = html[pos]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(html[start : pos + 1])
                    except Exception:
                        return None
    return None


def _extract_js_json_object(html: str, marker: str) -> dict[str, Any] | None:
    """Extract a JSON object assigned after a JS marker like `const WIRING_3D = `."""
    val = _extract_js_json_literal(html, marker, "{", "}")
    return val if isinstance(val, dict) else None


def _extract_js_json_array(html: str, marker: str) -> list[Any] | None:
    """Extract a JSON array assigned after a JS marker like `const PARTS = `."""
    val = _extract_js_json_literal(html, marker, "[", "]")
    return val if isinstance(val, list) else None


def _norm_part_token(token: str) -> str:
    """Normalize a part filename/stem/name token for cross-matching."""
    s = str(token or "").strip().lower()
    if s.endswith(".stl"):
        s = s[:-4]
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def audit_cockpit_html(html_path: Path, *, allow_parent_links: bool = False) -> dict[str, Any]:
    """Run all 6 offline cockpit regression checks on a compiled `index.html`."""
    p = html_path.resolve()
    if not p.is_file():
        return {
            "status": "FAIL",
            "path": str(p),
            "checks": [{"id": "COCKPIT-EXISTS-01", "status": "FAIL", "message": f"File not found: {p}"}],
            "summary": {"total": 1, "pass": 0, "fail": 1},
        }

    html = p.read_text(encoding="utf-8", errors="ignore")
    checks: list[dict[str, Any]] = []

    # 1. COCKPIT-CDN-01: Zero external CDN script / stylesheet / @import
    cdn_hits: list[str] = []
    for m in re.finditer(r'<script\b[^>]*\bsrc=["\'](https?://[^"\']+)["\']', html, re.IGNORECASE):
        cdn_hits.append(f"<script src={m.group(1)}>")
    for m in re.finditer(r'<link\b[^>]*\bhref=["\'](https?://[^"\']+)["\']', html, re.IGNORECASE):
        tag = m.group(0).lower()
        if "stylesheet" in tag or "preload" in tag or "modulepreload" in tag:
            cdn_hits.append(f"<link href={m.group(1)}>")
    for m in re.finditer(r'@import\s+(?:url\()?["\']?(https?://[^"\'\)\s]+)', html, re.IGNORECASE):
        cdn_hits.append(f"@import {m.group(1)}")
    checks.append({
        "id": "COCKPIT-CDN-01",
        "status": "PASS" if not cdn_hits else "FAIL",
        "message": (
            "Zero external CDN dependencies (100% offline-capable)."
            if not cdn_hits else f"Found {len(cdn_hits)} external CDN reference(s): {cdn_hits[:3]}"
        ),
        "details": cdn_hits,
    })

    # 2. COCKPIT-LINKS-01: Companion links resolve & zero leaked absolute local paths
    dom_only = re.sub(r"<script\b[^>]*>.*?</script>", "", html, flags=re.IGNORECASE | re.DOTALL)
    dom_only = re.sub(r"<style\b[^>]*>.*?</style>", "", dom_only, flags=re.IGNORECASE | re.DOTALL)
    broken_links: list[str] = []
    checked_links = 0
    skipped_parent_links = 0
    for m in re.finditer(r'\b(?:href|src)=["\']([^"\']+)["\']', dom_only, re.IGNORECASE):
        ref = m.group(1).strip()
        if not ref or ref.startswith(("#", "http://", "https://", "data:", "mailto:", "javascript:", "tel:", "blob:")):
            continue
        if ref.startswith("/") or ref.startswith("file://") or re.match(r"^[A-Za-z]:\\", ref):
            checked_links += 1
            broken_links.append(f"leaked_absolute_path:{ref}")
            continue
        clean_ref = ref.split("#", 1)[0].split("?", 1)[0]
        if not clean_ref:
            continue
        if allow_parent_links and (clean_ref.startswith("../") or not clean_ref.lower().endswith((".html", ".htm", ".png", ".jpg", ".jpeg", ".webp"))):
            skipped_parent_links += 1
            continue
        checked_links += 1
        try:
            target = (p.parent / clean_ref).resolve()
            if not target.exists():
                broken_links.append(ref)
        except OSError:
            broken_links.append(f"inaccessible:{ref}")
    checks.append({
        "id": "COCKPIT-LINKS-01",
        "status": "PASS" if not broken_links else "FAIL",
        "message": (
            f"All {checked_links} local link(s) valid, 0 leaked absolute paths"
            + (f" ({skipped_parent_links} workspace-relative download link(s) outside showcase)." if skipped_parent_links else ".")
            if not broken_links else f"{len(broken_links)} broken/leaked link(s): {broken_links[:5]}"
        ),
        "details": broken_links,
    })

    # 3. COCKPIT-PAYLOAD-01: WebGL 3D canvas + zero SVG NaN + zero raw template placeholders
    payload_errs: list[str] = []
    if not re.search(r"<canvas\b", dom_only, re.IGNORECASE):
        payload_errs.append("Missing <canvas> 3D viewport element.")
    nan_svgs = re.findall(r'\b(?:x|y|x1|y1|x2|y2|cx|cy|width|height|d)=["\'][^"\']*\bNaN\b', dom_only)
    if nan_svgs:
        payload_errs.append(f"Found {len(nan_svgs)} SVG attribute(s) containing NaN.")
    if re.search(r"\{\{[A-Z0-9_]{3,}\}\}", dom_only):
        payload_errs.append("Found unresolved {{TEMPLATE}} placeholder in HTML.")
    checks.append({
        "id": "COCKPIT-PAYLOAD-01",
        "status": "PASS" if not payload_errs else "FAIL",
        "message": (
            "WebGL <canvas> present, 0 SVG NaN bugs, 0 unresolved placeholders."
            if not payload_errs else "; ".join(payload_errs)
        ),
        "details": payload_errs,
    })

    # 4. COCKPIT-WIRING3D-01: Optional embedded 3D wiring QA validation
    w3d_obj = _extract_js_json_object(html, "const WIRING_3D =") or _extract_js_json_object(html, "WIRING_3D=")
    w3d_errs: list[str] = []
    if isinstance(w3d_obj, dict) and w3d_obj:
        qa = w3d_obj.get("qa") or {}
        if int(qa.get("collision_count", 0)) > 0:
            w3d_errs.append(f"Embedded WIRING_3D reports {qa['collision_count']} wire collision(s).")
        if int(qa.get("module_overlap_count", 0)) > 0:
            w3d_errs.append(f"Embedded WIRING_3D reports {qa['module_overlap_count']} module overlap(s).")
        w3d_msg = (
            f"Embedded 3D wiring valid ({len(w3d_obj.get('wires') or [])} conductor(s), 0 collisions)."
            if not w3d_errs else "; ".join(w3d_errs)
        )
    else:
        w3d_msg = "No embedded WIRING_3D payload (2D/PCB mode)."
    checks.append({
        "id": "COCKPIT-WIRING3D-01",
        "status": "PASS" if not w3d_errs else "FAIL",
        "message": w3d_msg,
        "details": w3d_errs,
    })

    # 5. COCKPIT-KINEMATICS-01: Mechanical motion simulator coverage & joint part resolution
    parts_list = _extract_js_json_array(html, "const PARTS =")
    ctx_list = _extract_js_json_array(html, "const CTX_VOLS =") or []
    hw_list = _extract_js_json_array(html, "const HW_ITEMS =") or []
    steps_list = _extract_js_json_array(html, "const STEPS =")
    kin_obj = _extract_js_json_object(html, "const KINEMATICS =")

    part_files: set[str] = set()
    part_norms: set[str] = set()
    for item in (parts_list or []):
        if isinstance(item, dict):
            f = str(item.get("file") or "").strip()
            n = str(item.get("name") or "").strip()
            if f:
                part_files.add(f)
                part_files.add(Path(f).name)
                part_norms.add(_norm_part_token(f))
            if n:
                part_norms.add(_norm_part_token(n))

    spec_joints: list[Any] = []
    if not allow_parent_links:
        for cand in (p.parent.parent / "design" / "mech-spec.json", p.parent.parent / "mech-spec.json"):
            if cand.is_file():
                try:
                    spec_data = json.loads(cand.read_text(encoding="utf-8"))
                    j = (spec_data.get("kinematics") or {}).get("joints") or []
                    if isinstance(j, list) and j:
                        spec_joints = j
                except Exception:
                    pass
                break

    kin_errs: list[str] = []
    embedded_joints = (kin_obj.get("joints") or []) if isinstance(kin_obj, dict) else []
    if spec_joints and not embedded_joints:
        kin_errs.append(
            f"design/mech-spec.json declares {len(spec_joints)} kinematic joint(s), "
            "but cockpit HTML has no embedded KINEMATICS simulator."
        )
    if embedded_joints:
        for j in embedded_joints:
            if not isinstance(j, dict):
                continue
            jid = str(j.get("id") or "?")
            jparts = j.get("parts") or []
            if not jparts:
                kin_errs.append(f"Kinematic joint '{jid}' has no bound STL parts.")
                continue
            for jp in jparts:
                jp_str = str(jp or "").strip()
                if jp_str and jp_str not in part_files and Path(jp_str).name not in part_files:
                    kin_errs.append(f"Kinematic joint '{jid}' references unknown STL '{jp_str}' not in PARTS.")
        kin_msg = (
            f"Embedded KINEMATICS valid ({len(embedded_joints)} joint(s), all bound STLs resolved in PARTS)."
            if not kin_errs else "; ".join(kin_errs)
        )
    elif spec_joints:
        kin_msg = "; ".join(kin_errs)
    else:
        kin_msg = "No kinematic joints declared (static enclosure)."
    checks.append({
        "id": "COCKPIT-KINEMATICS-01",
        "status": "PASS" if not kin_errs else "FAIL",
        "message": kin_msg,
        "details": kin_errs,
    })

    # 6. COCKPIT-STEPS-01: Assembly steps completeness & part coverage
    step_errs: list[str] = []
    dict_parts = [x for x in (parts_list or []) if isinstance(x, dict)]
    if len(dict_parts) >= 2:
        if not steps_list:
            if allow_parent_links:
                step_msg = "Legacy showcase snapshot without assembly_steps (skipped)."
            else:
                step_errs.append(
                    f"Multi-part cockpit ({len(dict_parts)} parts) is missing assembly_steps (const STEPS is empty)."
                )
                step_msg = "; ".join(step_errs)
        else:
            valid_step_nums: list[int] = []
            seen_nums: set[int] = set()
            referenced_norms: set[str] = set()
            known_norms = set(part_norms)
            for item in ctx_list:
                if isinstance(item, dict):
                    for k in ("file", "id", "name"):
                        if item.get(k):
                            known_norms.add(_norm_part_token(str(item[k])))
            for item in hw_list:
                if isinstance(item, dict):
                    for k in ("id", "name"):
                        if item.get(k):
                            known_norms.add(_norm_part_token(str(item[k])))

            for idx_s, s in enumerate(steps_list):
                if not isinstance(s, dict):
                    step_errs.append(f"STEPS[{idx_s}] is not an object.")
                    continue
                snum = s.get("step")
                if not isinstance(snum, int) or snum < 1:
                    step_errs.append(f"STEPS[{idx_s}] has invalid step number: {snum!r}.")
                else:
                    if snum in seen_nums:
                        step_errs.append(f"Duplicate assembly step number: {snum}.")
                    seen_nums.add(snum)
                    valid_step_nums.append(snum)
                if not (str(s.get("desc") or "").strip() or str(s.get("title") or "").strip()):
                    step_errs.append(f"Step {snum} is missing both title and description.")
                for tok in (s.get("parts") or []):
                    nt = _norm_part_token(str(tok))
                    if nt:
                        referenced_norms.add(nt)
                        if not allow_parent_links and known_norms and nt not in known_norms:
                            step_errs.append(f"Step {snum} references unknown part '{tok}' not in PARTS/CTX_VOLS.")

            if valid_step_nums and valid_step_nums != sorted(valid_step_nums):
                step_errs.append(f"Assembly step numbers are not monotonically increasing: {valid_step_nums}.")

            orphan_parts: list[str] = []
            for pt in dict_parts:
                p_step = pt.get("step")
                has_step = isinstance(p_step, int) and p_step in seen_nums
                p_tokens = {
                    _norm_part_token(str(pt.get("file") or "")),
                    _norm_part_token(str(pt.get("name") or "")),
                } - {""}
                if not has_step and not (p_tokens & referenced_norms):
                    orphan_parts.append(str(pt.get("file") or pt.get("name") or "?"))
            if orphan_parts:
                step_errs.append(f"{len(orphan_parts)} part(s) not assigned to any assembly step: {orphan_parts[:5]}.")

            step_msg = (
                f"Assembly steps valid ({len(steps_list)} step(s), {len(dict_parts)}/{len(dict_parts)} parts covered)."
                if not step_errs else "; ".join(step_errs)
            )
    else:
        step_msg = "Single-part or minimal cockpit (assembly_steps check not required)."
    checks.append({
        "id": "COCKPIT-STEPS-01",
        "status": "PASS" if not step_errs else "FAIL",
        "message": step_msg,
        "details": step_errs,
    })

    n_pass = sum(1 for c in checks if c["status"] == "PASS")
    n_fail = sum(1 for c in checks if c["status"] == "FAIL")
    return {
        "status": "PASS" if n_fail == 0 else "FAIL",
        "path": str(p),
        "size_kb": round(p.stat().st_size / 1024.0, 1),
        "summary": {"total": len(checks), "pass": n_pass, "fail": n_fail},
        "checks": checks,
    }


def audit_all_showcases(showcase_dir: Path | None = None) -> dict[str, Any]:
    """Batch-audit all showcase cockpits under `showcase/*/index.html`."""
    root = showcase_dir or (REPO_ROOT / "showcase")
    targets = sorted(root.glob("*/index.html"))
    results = [audit_cockpit_html(t, allow_parent_links=True) for t in targets]
    n_pass = sum(1 for r in results if r["status"] == "PASS")
    n_fail = sum(1 for r in results if r["status"] == "FAIL")
    return {
        "status": "PASS" if n_fail == 0 else "FAIL",
        "summary": {"total": len(results), "pass": n_pass, "fail": n_fail},
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline 3D cockpit HTML & viewport regression gate.")
    parser.add_argument("html", nargs="?", type=Path, default=None, help="Path to cockpit index.html")
    parser.add_argument("--audit-showcases", action="store_true", help="Audit all showcase/*/index.html")
    parser.add_argument("--json", action="store_true", help="Output JSON report")
    args = parser.parse_args(argv)

    if args.audit_showcases:
        rep = audit_all_showcases()
        if args.json:
            print(json.dumps(rep, indent=2, ensure_ascii=False))
        else:
            s = rep["summary"]
            print(f"[FAB-COCKPIT-GATE] {rep['status']} ({s['pass']}/{s['total']} showcase(s) PASS, {s['fail']} FAIL)")
            for r in rep["results"]:
                name = Path(r["path"]).parent.name
                print(f"  - [{r['status']}] {name} ({r['size_kb']} KB)")
                if r["status"] != "PASS":
                    for c in r["checks"]:
                        if c["status"] != "PASS":
                            print(f"      * {c['id']}: {c['message']}")
        return 0 if rep["status"] == "PASS" else 1

    if args.html is None:
        parser.print_help()
        return 2

    rep = audit_cockpit_html(args.html)
    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        s = rep["summary"]
        print(f"[FAB-COCKPIT-GATE] {rep['status']} ({s['pass']}/{s['total']} PASS, {s['fail']} FAIL) — {args.html}")
        for c in rep["checks"]:
            print(f"  - [{c['status']}] {c['id']}: {c['message']}")
    return 0 if rep["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
