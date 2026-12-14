#!/usr/bin/env python3
"""Reusable Cockpit Link, Interactivity Tier & 6-Folder Manufacturing ZIP Gate (ARCH v0.3)."""

from __future__ import annotations

import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any


def _is_external_or_virtual(ref: str) -> bool:
    s = ref.strip()
    if not s or s.startswith(("#", "http://", "https://", "mailto:", "tel:", "data:", "javascript:", "blob:", "//")):
        return True
    if "${" in s or "{{" in s:
        return True
    return False


def check_html_links(
    html_path: Path,
    check_all_relative: bool = True,
    audit_subpages: bool = True,
) -> dict[str, Any]:
    """Verify relative links (including sibling subpages) and classify cockpit interactivity tier."""
    if not html_path.exists():
        return {"status": "FAIL", "error": f"Missing HTML file: {html_path}"}
    html = html_path.read_text(encoding="utf-8")
    broken: list[str] = []
    raw_md: list[str] = []
    linked_subpages: list[Path] = []
    seen_subpages: set[Path] = {html_path.resolve()}
    total = 0
    pattern = r'(?:href|src)="([^"]+)"' if check_all_relative else r'(?:href|src)="(\.\./[^"]+)"'
    for m in re.finditer(pattern, html):
        rel = m.group(1).strip()
        if _is_external_or_virtual(rel):
            continue
        clean_rel = rel.split("#", 1)[0].split("?", 1)[0]
        if not clean_rel:
            continue
        total += 1
        if clean_rel.lower().endswith(".md"):
            raw_md.append(rel)
        tgt = (html_path.parent / clean_rel).resolve()
        if not tgt.exists():
            broken.append(rel)
        elif (
            audit_subpages
            and clean_rel.lower().endswith(".html")
            and tgt.parent == html_path.parent.resolve()
            and tgt not in seen_subpages
        ):
            seen_subpages.add(tgt)
            linked_subpages.append(tgt)

    subpage_audits: list[dict[str, Any]] = []
    subpage_ok = True
    if audit_subpages and linked_subpages:
        for sp in sorted(linked_subpages):
            sp_res = check_html_links(sp, check_all_relative=True, audit_subpages=False)
            sp_res["subpage"] = sp.name
            subpage_audits.append(sp_res)
            if sp_res["status"] != "PASS":
                subpage_ok = False

    has_3d = bool(re.search(r"THREE\.|WebGL|<canvas\b", html, re.IGNORECASE))
    has_pcb = bool(re.search(r"board-view|F\.Cu|B\.Cu|pcbCanvas|pcb-svg|routing\.svg|blueprint-top|blueprint-fcu", html, re.IGNORECASE))
    uses_std_builder = "fab-cockpit-builder:" in html
    if has_3d and has_pcb:
        tier = "interactive_3d_pcb"
    elif has_3d or has_pcb:
        tier = "interactive_partial"
    else:
        tier = "static_index"

    warnings: list[str] = []
    if uses_std_builder and "const CTX_VOLS = [];" in html and "const PARTS = [];" not in html:
        warnings.append(
            "empty_context_volumes: 3D viewport has STL parts but CTX_VOLS is empty; "
            "add internal PCB, key COTS modules, and screw/standoff volumes to cockpit-manifest.json."
        )

    result: dict[str, Any] = {
        "status": "PASS" if (not broken and not raw_md and subpage_ok) else "FAIL",
        "checked_links": total,
        "broken_links": broken,
        "raw_md_links": raw_md,
        "warnings": warnings,
        "size_bytes": html_path.stat().st_size,
        "uses_standard_cockpit_builder": uses_std_builder,
        "has_3d_viewer": has_3d,
        "has_pcb_viewer": has_pcb,
        "cockpit_tier": tier,
    }
    if subpage_audits:
        result["subpages_checked"] = len(subpage_audits)
        result["subpage_audits"] = subpage_audits
    return result


def check_zip_bundle(zip_path: Path) -> dict[str, Any]:
    """Extract a delivery ZIP to a temp dir and audit every bundled HTML's relative links (PIT-038)."""
    if not zip_path.exists():
        return {"status": "FAIL", "error": f"Missing ZIP file: {zip_path}"}
    if not zipfile.is_zipfile(zip_path):
        return {"status": "FAIL", "error": f"Not a valid ZIP archive: {zip_path}"}

    with tempfile.TemporaryDirectory(prefix="fab_pkg_gate_") as tmp:
        tmp_root = Path(tmp)
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
            zf.extractall(tmp_root)

        html_files = sorted(
            p for p in tmp_root.rglob("*.html")
            if "__MACOSX" not in p.parts
        )
        if not html_files:
            return {
                "status": "FAIL",
                "zip": str(zip_path),
                "file_count": len(names),
                "error": "No HTML cockpit/guide file found inside delivery ZIP.",
            }

        audits: list[dict[str, Any]] = []
        all_pass = True
        total_broken = 0
        for hp in html_files:
            rel_html = hp.relative_to(tmp_root).as_posix()
            res = check_html_links(hp, check_all_relative=True)
            res["html_in_zip"] = rel_html
            audits.append(res)
            if res["status"] != "PASS":
                all_pass = False
            total_broken += len(res.get("broken_links", []))

        return {
            "status": "PASS" if all_pass else "FAIL",
            "mode": "zip_bundle",
            "zip": str(zip_path),
            "file_count": len(names),
            "size_kb": round(zip_path.stat().st_size / 1024.0, 1),
            "html_files_checked": len(html_files),
            "total_broken_links": total_broken,
            "html_audits": audits,
        }


def build_6folder_zip(
    zip_path: Path,
    project_dir: Path,
    file_map: list[tuple[str, str]],
    readme_text: str,
    preserve_relative_paths: bool = False,
) -> dict[str, Any]:
    """Package project deliverables into a manufacturing ZIP.

    When ``preserve_relative_paths`` is True, files are stored under their
    ``src_rel`` path (ignoring ``dst_folder``) so relative links from
    ``guide/index.html`` (e.g. ``../design/exports/*.stl``) remain intact
    for ``check_zip_bundle``.
    """
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    count = 0
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("README.txt", readme_text.encode("utf-8"))
        count += 1
        for src_rel, dst_folder in file_map:
            src = project_dir / src_rel
            if not src.exists():
                raise FileNotFoundError(f"Missing delivery file: {src}")
            if preserve_relative_paths:
                arcname = Path(src_rel).as_posix().lstrip("/")
            else:
                arcname = f"{dst_folder}/{src.name}"
            if arcname in seen:
                continue
            seen.add(arcname)
            zf.write(src, arcname=arcname)
            count += 1
    return {
        "status": "PASS",
        "zip": str(zip_path),
        "file_count": count,
        "size_kb": round(zip_path.stat().st_size / 1024.0, 1),
    }


def build_project_zip(
    zip_path: Path,
    project_dir: Path,
    file_rels: list[str],
    readme_text: str,
) -> dict[str, Any]:
    """Package project deliverables preserving project-relative paths so guide/ links stay valid."""
    return build_6folder_zip(
        zip_path=zip_path,
        project_dir=project_dir,
        file_map=[(rel, "") for rel in file_rels],
        readme_text=readme_text,
        preserve_relative_paths=True,
    )


def main() -> int:
    if len(sys.argv) < 2:
        print(
            "Usage: python3 tools/fab_gates/package_gate.py <guide/index.html | delivery.zip>",
            file=sys.stderr,
        )
        return 2
    target = Path(sys.argv[1])
    if target.suffix.lower() == ".zip":
        res = check_zip_bundle(target)
    else:
        res = check_html_links(target)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
