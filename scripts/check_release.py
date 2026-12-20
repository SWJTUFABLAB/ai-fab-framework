#!/usr/bin/env python3
"""Deterministic Release Pre-Flight Gate for ai-digital-fabrication.

Prevents version-bump loose ends before committing or pushing by checking:
  1. Version parity across VERSION, CHANGELOG.md, README.md, and README.en.md
  2. Knowledge index parity (latest RES-XXXX & LSN-XXXX present in READMEs & knowledge/README.md)
  3. Optional adapter manifest integrity (tools/adapters/registry.py)
  4. Full repo & catalog validation (validate_repo.py + validate_catalog.py)
  5. Full unit test discovery across tools/**/test_*.py
  6. Git working tree & remote push hygiene

Usage:
    python3 scripts/check_release.py                 # strict post-commit / pre-push check
    python3 scripts/check_release.py --allow-dirty   # pre-commit check while edits are staged/unstaged
    python3 scripts/check_release.py --json          # machine-readable output
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _check_version_parity() -> dict[str, Any]:
    errors: list[str] = []
    ver_path = REPO_ROOT / "VERSION"
    if not ver_path.is_file():
        return {"name": "version_parity", "status": "FAIL", "errors": ["Missing root VERSION file."]}

    version = ver_path.read_text(encoding="utf-8").strip()
    if not re.match(r"^\d+\.\d+\.\d+$", version):
        errors.append(f"VERSION '{version}' is not valid X.Y.Z semver.")

    changelog_path = REPO_ROOT / "CHANGELOG.md"
    if not changelog_path.is_file():
        errors.append("Missing CHANGELOG.md.")
    else:
        cl_text = changelog_path.read_text(encoding="utf-8")
        m = re.search(r"^## \[([^\]]+)\]\s*-\s*(\d{4}-\d{2}-\d{2})", cl_text, re.MULTILINE)
        if not m:
            errors.append("CHANGELOG.md has no valid '## [X.Y.Z] - YYYY-MM-DD' heading.")
        elif m.group(1) != version:
            errors.append(f"CHANGELOG.md top version is [{m.group(1)}], expected [{version}].")

    for fname, tagline_pat in (
        ("README.md", f"（v{version}）"),
        ("README.en.md", f"(v{version})"),
    ):
        p = REPO_ROOT / fname
        if not p.is_file():
            errors.append(f"Missing {fname}.")
            continue
        txt = p.read_text(encoding="utf-8")
        badge_token = f"version-v{version}-"
        if badge_token not in txt:
            errors.append(f"{fname} version badge missing '{badge_token}'.")
        if tagline_pat not in txt:
            errors.append(f"{fname} tagline missing '{tagline_pat}'.")

    return {
        "name": "version_parity",
        "version": version,
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
    }


def _highest_numbered_id(directory: Path, prefix: str) -> tuple[int, str | None]:
    pat = re.compile(rf"^{re.escape(prefix)}-(\d{{4}})-.*\.md$")
    nums: list[int] = []
    if directory.is_dir():
        for f in directory.iterdir():
            m = pat.match(f.name)
            if m:
                nums.append(int(m.group(1)))
    if not nums:
        return 0, None
    top = max(nums)
    return len(nums), f"{prefix}-{top:04d}"


def _check_knowledge_parity() -> dict[str, Any]:
    errors: list[str] = []
    res_count, max_res = _highest_numbered_id(REPO_ROOT / "research", "RES")
    lsn_count, max_lsn = _highest_numbered_id(REPO_ROOT / "knowledge" / "lessons", "LSN")

    targets = ["README.md", "README.en.md", "knowledge/README.md"]
    for rel in targets:
        p = REPO_ROOT / rel
        if not p.is_file():
            errors.append(f"Missing {rel}.")
            continue
        txt = p.read_text(encoding="utf-8")
        if max_res and max_res not in txt:
            short_res = max_res.split("-")[1]
            if f"RES-0001~{short_res}" not in txt:
                errors.append(f"{rel} does not reference latest research card {max_res} (total {res_count}).")
        if max_lsn and max_lsn not in txt:
            short_lsn = max_lsn.split("-")[1]
            if f"LSN-0001~{short_lsn}" not in txt:
                errors.append(f"{rel} does not reference latest lesson card {max_lsn} (total {lsn_count}).")

    return {
        "name": "knowledge_parity",
        "research_cards": res_count,
        "latest_res": max_res,
        "lesson_cards": lsn_count,
        "latest_lsn": max_lsn,
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
    }


def _check_adapters() -> dict[str, Any]:
    try:
        from tools.adapters.registry import discover_adapters, validate_adapter_manifest
    except Exception as exc:
        return {"name": "adapters", "status": "FAIL", "errors": [f"Cannot import adapter registry: {exc}"]}

    adapters = discover_adapters()
    errors: list[str] = []
    for ad in adapters:
        errs = validate_adapter_manifest(ad, folder_name=ad.get("_folder"))
        for e in errs:
            errors.append(f"{ad.get('_folder', '?')}: {e}")

    return {
        "name": "adapters",
        "adapter_count": len(adapters),
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
    }


def _run_cmd(
    cmd: list[str],
    name: str,
    timeout: int = 120,
    extra_pythonpaths: list[Path] | None = None,
) -> dict[str, Any]:
    env = dict(os.environ)
    if extra_pythonpaths:
        existing = env.get("PYTHONPATH", "")
        parts = [str(p) for p in extra_pythonpaths]
        if existing:
            parts.append(existing)
        env["PYTHONPATH"] = os.pathsep.join(parts)
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, timeout=timeout)
    combined = (proc.stdout + "\n" + proc.stderr).strip()
    out_tail = combined.splitlines()[-5:]
    res: dict[str, Any] = {
        "name": name,
        "status": "PASS" if proc.returncode == 0 else "FAIL",
        "exit_code": proc.returncode,
        "tail": out_tail,
    }
    m = re.search(r"Ran (\d+) tests? in ([0-9.]+s)", combined)
    if m:
        res["tests_run"] = int(m.group(1))
        res["duration"] = m.group(2)
    return res


def _check_git_hygiene(allow_dirty: bool) -> dict[str, Any]:
    warnings: list[str] = []
    errors: list[str] = []

    st = subprocess.run(["git", "status", "--short"], cwd=str(REPO_ROOT), capture_output=True, text=True)
    dirty_lines = [ln for ln in st.stdout.splitlines() if ln.strip()]
    if dirty_lines:
        msg = f"Working tree has {len(dirty_lines)} uncommitted change(s)."
        if allow_dirty:
            warnings.append(msg)
        else:
            errors.append(msg)

    ab = subprocess.run(
        ["git", "rev-list", "--left-right", "--count", "HEAD...@{u}"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    ahead, behind = 0, 0
    if ab.returncode == 0 and len(ab.stdout.strip().split()) == 2:
        ahead, behind = (int(x) for x in ab.stdout.strip().split())
        if ahead > 0:
            warnings.append(f"Branch is ahead of upstream by {ahead} commit(s) — remember to `git push`.")
        if behind > 0:
            warnings.append(f"Branch is behind upstream by {behind} commit(s) — consider pulling first.")

    return {
        "name": "git_hygiene",
        "dirty_files": len(dirty_lines),
        "ahead": ahead,
        "behind": behind,
        "status": "PASS" if not errors else "FAIL",
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Release pre-flight gate for ai-digital-fabrication")
    parser.add_argument("--allow-dirty", action="store_true", help="Warn instead of failing on uncommitted git edits")
    parser.add_argument("--skip-tests", action="store_true", help="Skip unittest discovery across tools/")
    parser.add_argument("--json", action="store_true", help="Print JSON report")
    args = parser.parse_args()

    checks: list[dict[str, Any]] = [
        _check_version_parity(),
        _check_knowledge_parity(),
        _check_adapters(),
        _run_cmd([sys.executable, "scripts/validate_repo.py"], "validate_repo"),
        _run_cmd([sys.executable, "scripts/validate_catalog.py"], "validate_catalog"),
        _run_cmd([sys.executable, "tools/fab_wiring/calibrate_ports.py", "--audit-all"], "calibrate_ports"),
        _run_cmd([sys.executable, "tools/fab_gates/cockpit_gate.py", "--audit-showcases"], "cockpit_gate"),
    ]
    if not args.skip_tests:
        test_dirs = sorted({p.parent for p in (REPO_ROOT / "tools").rglob("test_*.py")})
        checks.append(
            _run_cmd(
                [sys.executable, "-m", "unittest", "discover", "-s", "tools", "-p", "test_*.py"],
                "unit_tests",
                extra_pythonpaths=[REPO_ROOT, *test_dirs],
            )
        )
    checks.append(_check_git_hygiene(allow_dirty=args.allow_dirty))

    overall_pass = all(c["status"] == "PASS" for c in checks)
    report = {
        "status": "PASS" if overall_pass else "FAIL",
        "checks": checks,
    }

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"=== Release Pre-Flight Check: {report['status']} ===")
        for c in checks:
            tag = "[PASS]" if c["status"] == "PASS" else "[FAIL]"
            extra = ""
            if c["name"] == "version_parity" and c.get("version"):
                extra = f" (v{c['version']})"
            elif c["name"] == "knowledge_parity":
                extra = f" ({c.get('latest_res')}, {c.get('latest_lsn')})"
            elif c["name"] == "adapters":
                extra = f" ({c.get('adapter_count')} adapters)"
            elif c["name"] == "unit_tests" and c.get("tests_run") is not None:
                extra = f" ({c['tests_run']} tests in {c.get('duration', '?')})"
            print(f"  {tag} {c['name']}{extra}")
            for err in c.get("errors", []):
                print(f"         ✗ {err}")
            for warn in c.get("warnings", []):
                print(f"         ! {warn}")
            if c["status"] != "PASS" and c.get("tail"):
                for ln in c["tail"]:
                    print(f"         | {ln}")

    return 0 if overall_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
