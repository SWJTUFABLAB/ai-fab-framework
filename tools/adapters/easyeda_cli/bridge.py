#!/usr/bin/env python3
"""Zero-Dependency Subprocess Bridge for EasyEDA Pro / JLCEDA Pro Built-in CLI.

Implements the first concrete executable adapter under `tools/adapters/`
following `research/RES-0019-agent-toolbox-ecosystem-and-adapter-architecture.md`:
  - Strict subprocess isolation (MIT code; never imports proprietary EasyEDA internals)
  - Version gating: requires >= 4.1.70, warns < 4.1.118 (missing persistence &
    canvas-consistency waits)
  - Safe `--headless true` session lifecycle + JSONL audit trail
  - Read-only default guard (`allow_write=False` unless explicitly authorized)
  - `REQUEST_TIMEOUT` no-blind-retry protection (timeout drops client response
    while script may still execute in EasyEDA Pro; never auto-retry blindly)
  - `PCB_Drc.checkDetailed()` output normalizer for unified gate reporting
  - Graceful fallback guidance to `tools/fab_pcb/build_pcb.py`

Usage:
    python3 tools/adapters/easyeda_cli/bridge.py --probe --json
    python3 tools/adapters/easyeda_cli/bridge.py --doctor --json
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

_THIS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _THIS_DIR.parent.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tools.adapters.registry import probe_adapter

MIN_VERSION = "4.1.70"
RECOMMENDED_VERSION = "4.1.118"
FALLBACK_TOOL = "tools/fab_pcb/build_pcb.py"

_SESSION_ID_RE = re.compile(r"(?:session[_\s-]*id[\"']?\s*[:=]\s*[\"']?)([A-Za-z0-9._-]+)", re.IGNORECASE)
_SEMVER_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def _parse_semver(raw: str | None) -> tuple[int, int, int] | None:
    if not raw:
        return None
    m = _SEMVER_RE.search(str(raw))
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


@dataclass
class BridgeProbe:
    available: bool
    binary: str | None
    version: str | None
    meets_min_version: bool
    meets_recommended_version: bool
    warnings: list[str] = field(default_factory=list)
    fallback_to: str = FALLBACK_TOOL
    install_hint: str = ""


@dataclass
class InvokeResult:
    ok: bool
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int
    parsed_json: Any = None
    timed_out: bool = False
    retry_safe: bool = True
    error: str | None = None


def probe_easyeda_cli(manifest_path: Path | None = None) -> BridgeProbe:
    """Probe local EasyEDA Pro / JLCEDA Pro CLI installation and version."""
    mpath = manifest_path or (_THIS_DIR / "adapter.json")
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    status = probe_adapter(manifest)

    ver = status.get("version")
    min_v = manifest.get("min_version", MIN_VERSION)
    rec_v = manifest.get("recommended_version", RECOMMENDED_VERSION)
    warnings: list[str] = []

    meets_min = False
    meets_rec = False
    if status.get("installed"):
        if ver:
            v_cur = _parse_semver(ver)
            v_min = _parse_semver(min_v)
            v_rec = _parse_semver(rec_v)
            meets_min = (v_cur is not None and v_min is not None and v_cur >= v_min)
            meets_rec = (v_cur is not None and v_rec is not None and v_cur >= v_rec)
            if not meets_min:
                warnings.append(
                    f"Detected EasyEDA Pro CLI v{ver} < minimum required v{min_v}; "
                    f"upgrade client or fall back to {FALLBACK_TOOL}."
                )
            elif not meets_rec:
                warnings.append(
                    f"Detected EasyEDA Pro CLI v{ver} < recommended v{rec_v} "
                    "(missing v4.1.106+ persistence wait & v4.1.118+ canvas-consistency wait)."
                )
        else:
            warnings.append(
                "EasyEDA Pro binary found, but `--version` did not report a semantic version; "
                "verify client is >= v4.1.118."
            )
    else:
        warnings.append(
            f"EasyEDA Pro / JLCEDA Pro CLI not installed. Falling back to {FALLBACK_TOOL} "
            "(zero-dependency 2-layer KiCad 9 + JLCPCB BOM/CPL compiler)."
        )

    return BridgeProbe(
        available=bool(status.get("installed")) and (meets_min or ver is None),
        binary=status.get("binary"),
        version=ver,
        meets_min_version=meets_min,
        meets_recommended_version=meets_rec,
        warnings=warnings,
        fallback_to=str(manifest.get("fallback_to", FALLBACK_TOOL)),
        install_hint=str(manifest.get("install_hints", {}).get("default", "")),
    )


def parse_drc_detailed(raw: str | dict[str, Any]) -> dict[str, Any]:
    """Normalize EasyEDA Pro `PCB_Drc.checkDetailed()` output to fab_gates schema."""
    data: Any = raw
    if isinstance(raw, str):
        data = json.loads(raw)

    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    if isinstance(data, dict):
        # Accept common shapes: {"errors": [...], "warnings": [...]} or {"items": [...]}
        raw_errors = data.get("errors")
        raw_warnings = data.get("warnings")
        if isinstance(raw_errors, list):
            errors.extend(
                item if isinstance(item, dict) else {"message": str(item)}
                for item in raw_errors
            )
        if isinstance(raw_warnings, list):
            warnings.extend(
                item if isinstance(item, dict) else {"message": str(item)}
                for item in raw_warnings
            )
        raw_items = data.get("items") or data.get("violations") or data.get("list")
        if isinstance(raw_items, list):
            for item in raw_items:
                if not isinstance(item, dict):
                    errors.append({"message": str(item)})
                    continue
                sev = str(item.get("severity") or item.get("level") or "error").lower()
                if sev in ("warn", "warning", "info"):
                    warnings.append(item)
                else:
                    errors.append(item)
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                sev = str(item.get("severity") or item.get("level") or "error").lower()
                if sev in ("warn", "warning", "info"):
                    warnings.append(item)
                else:
                    errors.append(item)
            else:
                errors.append({"message": str(item)})

    return {
        "gate": "easyeda_drc_detailed",
        "status": "PASS" if len(errors) == 0 else "FAIL",
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def _try_parse_json(text: str) -> Any:
    stripped = text.strip()
    if not stripped:
        return None
    try:
        return json.loads(stripped)
    except Exception:
        # Try last JSON line in case CLI emitted prefix logs
        for line in reversed(stripped.splitlines()):
            line = line.strip()
            if line.startswith("{") or line.startswith("["):
                try:
                    return json.loads(line)
                except Exception:
                    continue
    return None


class EasyEDABridge:
    """Subprocess bridge for EasyEDA Pro / JLCEDA Pro CLI with audit logging."""

    def __init__(
        self,
        binary: str | None = None,
        audit_log_path: Path | None = None,
        runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
        read_only_default: bool = True,
    ) -> None:
        self.binary = binary
        self.audit_log_path = audit_log_path
        self._runner = runner or subprocess.run
        self.read_only_default = read_only_default

    def _require_binary(self) -> str:
        if self.binary:
            return self.binary
        p = probe_easyeda_cli()
        if not p.available or not p.binary:
            raise RuntimeError(
                f"EasyEDA Pro CLI unavailable ({'; '.join(p.warnings)}). "
                f"Fallback: {p.fallback_to}"
            )
        self.binary = p.binary
        return self.binary

    def _audit(self, record: dict[str, Any]) -> None:
        if not self.audit_log_path:
            return
        self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": _dt.datetime.now(_dt.timezone.utc).isoformat(),
            **record,
        }
        with self.audit_log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def _exec(
        self,
        args: list[str],
        action: str,
        timeout: int = 60,
        allow_write: bool = False,
    ) -> InvokeResult:
        cmd = [self._require_binary(), *args]
        t0 = time.monotonic()
        try:
            proc = self._runner(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            dur_ms = int((time.monotonic() - t0) * 1000)
            stdout = proc.stdout or ""
            stderr = proc.stderr or ""
            combined = f"{stdout}\n{stderr}"
            if "REQUEST_TIMEOUT" in combined:
                res = InvokeResult(
                    ok=False,
                    exit_code=proc.returncode or 124,
                    stdout=stdout,
                    stderr=stderr,
                    duration_ms=dur_ms,
                    parsed_json=_try_parse_json(stdout),
                    timed_out=True,
                    retry_safe=False,
                    error=(
                        "REQUEST_TIMEOUT detected: EasyEDA Pro CLI dropped the response, "
                        "but the script may still be executing inside the editor. "
                        "Inspect session state / exported files before retrying."
                    ),
                )
            else:
                parsed = _try_parse_json(stdout)
                res = InvokeResult(
                    ok=(proc.returncode == 0),
                    exit_code=proc.returncode,
                    stdout=stdout,
                    stderr=stderr,
                    duration_ms=dur_ms,
                    parsed_json=parsed,
                    timed_out=False,
                    retry_safe=True,
                    error=None if proc.returncode == 0 else (stderr.strip() or f"Exit code {proc.returncode}"),
                )
        except subprocess.TimeoutExpired as exc:
            dur_ms = int((time.monotonic() - t0) * 1000)
            res = InvokeResult(
                ok=False,
                exit_code=124,
                stdout=str(exc.stdout or ""),
                stderr=str(exc.stderr or ""),
                duration_ms=dur_ms,
                parsed_json=None,
                timed_out=True,
                retry_safe=False,
                error=(
                    f"Subprocess timed out after {timeout}s (REQUEST_TIMEOUT equivalent): "
                    "do not blindly retry; inspect EasyEDA Pro session/output files first."
                ),
            )

        self._audit({
            "action": action,
            "cmd": cmd,
            "allow_write": allow_write,
            "exit_code": res.exit_code,
            "ok": res.ok,
            "timed_out": res.timed_out,
            "retry_safe": res.retry_safe,
            "duration_ms": res.duration_ms,
        })
        return res

    def doctor(self, timeout: int = 30) -> InvokeResult:
        """Run `lceda-pro doctor` to verify CLI + extension health."""
        return self._exec(["doctor"], action="doctor", timeout=timeout)

    def open_session(
        self,
        project_path: Path | str,
        headless: bool = True,
        timeout: int = 60,
    ) -> tuple[str | None, InvokeResult]:
        """Open a project session (defaults to `--headless true`)."""
        args = [
            "session",
            "open",
            "--path",
            str(project_path),
            "--headless",
            "true" if headless else "false",
        ]
        res = self._exec(args, action="session.open", timeout=timeout)
        session_id: str | None = None
        if isinstance(res.parsed_json, dict):
            sid = res.parsed_json.get("sessionId") or res.parsed_json.get("session_id") or res.parsed_json.get("id")
            if sid:
                session_id = str(sid)
        if not session_id:
            m = _SESSION_ID_RE.search(res.stdout)
            if m:
                session_id = m.group(1)
        return session_id, res

    def close_session(self, session_id: str, timeout: int = 30) -> InvokeResult:
        """Close an open EasyEDA Pro CLI session."""
        return self._exec(
            ["session", "close", "--session", session_id],
            action="session.close",
            timeout=timeout,
        )

    def invoke(
        self,
        session_id: str,
        code_file: Path | str,
        ext_uuid: str = "eda",
        script_args: dict[str, Any] | None = None,
        timeout: int = 60,
        mutates_project: bool = False,
        allow_write: bool = False,
    ) -> InvokeResult:
        """Invoke a JS automation script against an active session.

        Enforces read-only default: if `mutates_project=True` and `allow_write=False`,
        refuses execution without invoking the CLI.
        """
        if mutates_project and self.read_only_default and not allow_write:
            res = InvokeResult(
                ok=False,
                exit_code=2,
                stdout="",
                stderr="",
                duration_ms=0,
                timed_out=False,
                retry_safe=True,
                error=(
                    "Blocked by read_only_default policy: mutating EasyEDA project files "
                    "requires explicit `allow_write=True` after user confirmation."
                ),
            )
            self._audit({
                "action": "invoke.blocked_write",
                "session_id": session_id,
                "code_file": str(code_file),
                "ok": False,
            })
            return res

        args = [
            "invoke",
            "--session",
            session_id,
            "--ext-uuid",
            ext_uuid,
            "--code-file",
            str(code_file),
        ]
        if script_args is not None:
            args.extend(["--args", json.dumps(script_args, ensure_ascii=False)])
        return self._exec(args, action="invoke", timeout=timeout, allow_write=allow_write)


def main() -> int:
    parser = argparse.ArgumentParser(description="EasyEDA Pro / JLCEDA Pro CLI Bridge")
    parser.add_argument("--probe", action="store_true", help="Probe local binary, version, and fallback status")
    parser.add_argument("--doctor", action="store_true", help="Run `<binary> doctor` if installed")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args()

    probe = probe_easyeda_cli()
    payload: dict[str, Any] = {"probe": asdict(probe)}

    if args.doctor:
        if probe.available and probe.binary:
            bridge = EasyEDABridge(binary=probe.binary)
            doc_res = bridge.doctor()
            payload["doctor"] = asdict(doc_res)
        else:
            payload["doctor"] = {
                "ok": False,
                "error": "EasyEDA Pro CLI not available; skipped doctor.",
                "fallback_to": probe.fallback_to,
            }

    if args.json or not (args.probe or args.doctor):
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        status = "AVAILABLE" if probe.available else "UNAVAILABLE (FALLBACK)"
        print(f"EasyEDA Pro CLI: {status}")
        if probe.binary:
            print(f"  Binary:  {probe.binary}")
        if probe.version:
            print(f"  Version: {probe.version} (min {MIN_VERSION}, recommended {RECOMMENDED_VERSION})")
        for w in probe.warnings:
            print(f"  Warning: {w}")
        if not probe.available:
            print(f"  Fallback: {probe.fallback_to}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
