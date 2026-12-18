#!/usr/bin/env python3
"""Lightweight repository validator for ai-digital-fabrication.

Checks:
1. Broken relative Markdown links across all .md files.
2. Required YAML frontmatter keys and allowed enum values in structured directories.
3. Evidence gate: items claiming E2/E3 must contain at least one local evidence link.
4. File naming conventions in structured directories.

Usage:
    python3 scripts/validate_repo.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

VALID_MATURITY = {"M0", "M1", "M2", "M3", "M4"}
VALID_EVIDENCE = {"E0", "E1", "E2", "E3"}
VALID_SKILL_STATUS = {"draft", "researching", "experimented", "project-verified", "blocked"}
VALID_RESOURCE_LIFECYCLE = {
    "inbox",
    "triaged",
    "queued",
    "testing",
    "validated",
    "distilled",
    "watch",
    "rejected",
    "deprecated",
}
VALID_LESSON_LIFECYCLE = {"draft", "validated_pattern", "deprecated"}
VALID_LESSON_TYPE = {"lesson", "pattern", "anti-pattern"}
VALID_EXP_STATUS = {"planned", "in-progress", "passed", "partial", "failed", "blocked"}

DIR_RULES = {
    "skills/nodes": {
        "required": {"id", "title", "maturity", "evidence", "status", "last_verified"},
        "prefix": re.compile(r"^(FA|AI)-\d{2}-[a-z0-9-]+\.md$"),
    },
    "research": {
        "required": {"id", "title", "type", "url", "lifecycle", "evidence", "last_verified"},
        "prefix": re.compile(r"^RES-\d{4}-[a-z0-9-]+\.md$"),
    },
    "experiments": {
        "required": {"id", "title", "skills", "status", "date", "evidence_before", "evidence_after"},
        "prefix": re.compile(r"^EXP-\d{4}-[a-z0-9-]+\.md$"),
    },
    "knowledge/lessons": {
        "required": {"id", "title", "type", "lifecycle", "evidence", "created"},
        "prefix": re.compile(r"^LSN-\d{4}-[a-z0-9-]+\.md$"),
    },
    "knowledge/reviews": {
        "required": {"id", "title", "period", "scope", "created"},
        "prefix": re.compile(r"^REVIEW-\d{4}-[a-z0-9-]+\.md$"),
    },
}

LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Parse flat YAML frontmatter without external dependencies."""
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    raw = text[4:end]
    body = text[end + 5 :]
    data: dict[str, str] = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, val = line.split(":", 1)
        data[key.strip()] = val.strip().strip('"').strip("'")
    return data, body


def strip_code_blocks(text: str) -> str:
    return re.sub(r"```.*?```", "", text, flags=re.DOTALL)


def check_links(md_path: Path, text: str, errors: list[str]) -> None:
    cleaned = strip_code_blocks(text)
    for match in LINK_RE.finditer(cleaned):
        target = match.group(1).strip()
        if not target or target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        target_path = target.split("#", 1)[0]
        if not target_path:
            continue
        resolved = (md_path.parent / target_path).resolve()
        if not resolved.exists():
            rel = md_path.relative_to(ROOT)
            errors.append(f"[BROKEN LINK] {rel} -> {target}")


def check_structured_file(md_path: Path, rel_dir: str, text: str, errors: list[str], warnings: list[str]) -> None:
    rel = md_path.relative_to(ROOT)
    rules = DIR_RULES[rel_dir]

    if not rules["prefix"].match(md_path.name):
        warnings.append(f"[NAMING] {rel} does not match expected pattern {rules['prefix'].pattern}")

    fm, body = parse_frontmatter(text)
    if not fm:
        errors.append(f"[FRONTMATTER] {rel} is missing YAML frontmatter")
        return

    missing = rules["required"] - set(fm.keys())
    if missing:
        errors.append(f"[FRONTMATTER] {rel} missing keys: {', '.join(sorted(missing))}")

    if "maturity" in fm and fm["maturity"] not in VALID_MATURITY:
        errors.append(f"[ENUM] {rel} invalid maturity: {fm['maturity']}")
    if "evidence" in fm and fm["evidence"] not in VALID_EVIDENCE:
        errors.append(f"[ENUM] {rel} invalid evidence: {fm['evidence']}")
    if "evidence_before" in fm and fm["evidence_before"] not in VALID_EVIDENCE:
        errors.append(f"[ENUM] {rel} invalid evidence_before: {fm['evidence_before']}")
    if "evidence_after" in fm and fm["evidence_after"] not in VALID_EVIDENCE:
        errors.append(f"[ENUM] {rel} invalid evidence_after: {fm['evidence_after']}")

    if rel_dir == "skills/nodes" and "status" in fm and fm["status"] not in VALID_SKILL_STATUS:
        errors.append(f"[ENUM] {rel} invalid skill status: {fm['status']}")
    if rel_dir == "research" and "lifecycle" in fm and fm["lifecycle"] not in VALID_RESOURCE_LIFECYCLE:
        errors.append(f"[ENUM] {rel} invalid resource lifecycle: {fm['lifecycle']}")
    if rel_dir == "knowledge/lessons":
        if "lifecycle" in fm and fm["lifecycle"] not in VALID_LESSON_LIFECYCLE:
            errors.append(f"[ENUM] {rel} invalid lesson lifecycle: {fm['lifecycle']}")
        if "type" in fm and fm["type"] not in VALID_LESSON_TYPE:
            errors.append(f"[ENUM] {rel} invalid lesson type: {fm['type']}")
    if rel_dir == "experiments" and "status" in fm and fm["status"] not in VALID_EXP_STATUS:
        errors.append(f"[ENUM] {rel} invalid experiment status: {fm['status']}")

    # Evidence gate: E2/E3 requires at least one relative markdown link to local evidence
    ev = fm.get("evidence") or fm.get("evidence_after")
    if ev in {"E2", "E3"}:
        local_links = [
            m.group(1)
            for m in LINK_RE.finditer(strip_code_blocks(body))
            if not m.group(1).strip().startswith(("http://", "https://", "mailto:", "#"))
        ]
        if not local_links:
            errors.append(f"[EVIDENCE GATE] {rel} claims {ev} without any local evidence link")


def main() -> int:
    errors: list[str] = []
    warnings: list[str] = []

    md_files = sorted(
        p for p in ROOT.rglob("*.md") if ".git" not in p.parts and "tmp" not in p.parts
    )

    for md_path in md_files:
        text = md_path.read_text(encoding="utf-8")
        check_links(md_path, text, errors)

        rel_parent = md_path.parent.relative_to(ROOT).as_posix()
        if rel_parent in DIR_RULES:
            check_structured_file(md_path, rel_parent, text, errors, warnings)

    # Also run COTS hardware catalog & 3D model library validator
    try:
        from validate_catalog import validate_catalog, validate_models_catalog
        cat_cnt, cat_errs, cat_warns = validate_catalog()
        errors.extend(cat_errs)
        warnings.extend(cat_warns)
        print(f"Checked {cat_cnt} COTS hardware catalog YAML file(s).")

        mod_cnt, cal_cnt, mod_errs, mod_warns = validate_models_catalog()
        errors.extend(mod_errs)
        warnings.extend(mod_warns)
        print(f"Checked {mod_cnt} COTS 3D GLB model(s) ({cal_cnt} with calibrated ports).")
    except Exception as exc:
        warnings.append(f"[CATALOG] Skipped catalog validation: {exc}")

    print(f"Checked {len(md_files)} markdown files.")
    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")

    if errors:
        print(f"\nValidation FAILED with {len(errors)} error(s) and {len(warnings)} warning(s).")
        return 1
    print(f"Validation PASSED with 0 errors and {len(warnings)} warning(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
