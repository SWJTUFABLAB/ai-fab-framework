#!/usr/bin/env python3
"""Offline 3D Cockpit Regression Gate (`cockpit_gate.py`) for ai-digital-fabrication.

Zero-dependency pure-stdlib regression gate verifying compiled offline cockpit HTML
deliverables (`guide/index.html` or `showcase/*/index.html`):
  1. `COCKPIT-CDN-01`: Zero external HTTP(S) `<script>`, `<link>`, or `@import` CDN dependencies.
  2. `COCKPIT-LINKS-01`: Every local relative companion `.html` / asset link resolves on disk.
  3. `COCKPIT-PAYLOAD-01`: Valid WebGL `<canvas>` mount, zero SVG `NaN` bugs, zero unresolved `{{...}}` placeholders.
  4. `COCKPIT-WIRING3D-01`: When 3D wiring payload is embedded, verifies 0 collisions and valid conductors.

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


def _extract_js_json_object(html: str, marker: str) -> dict[str, Any] | None:
    """Extract a JSON object assigned after a JS marker like `const WIRING_3D = `."""
    idx = html.find(marker)
    if idx < 0:
        return None
    start = html.find("{", idx + len(marker))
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
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(html[start : pos + 1])
                    except Exception:
                        return None
    return None


def audit_cockpit_html(html_path: Path, *, allow_parent_links: bool = False) -> dict[str, Any]:
    """Run all 4 offline cockpit regression checks on a compiled `index.html`."""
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
