#!/usr/bin/env python3
"""External Subprocess Bridge for Sculta Pure-Rust Headless 3D/B-Rep CLI.

MIT-licensed wrapper that invokes an externally installed `sculta` CLI
(GPL-3.0-or-later) strictly out-of-process via `subprocess.run` — identical to
how `kicad_gate.py` invokes `kicad-cli`. No GPL-3.0 source code or WASM binary
is vendored, linked, or bundled into this repository.

Empirical basis:
  - RES-0018 (Sculta pure-Rust 3D/B-Rep engine evaluation)
  - EXP-0103 (desk-lantern-pomodoro 5-part A/B benchmark: G1-G6 PASS, E2)

Hard guardrails enforced by this bridge:
  1. Always forces `units("mm")` + `--unit mm` (prevents Sculta's default-metre
     1000x scaling pitfall).
  2. Defaults to `--strict` so approximate booleans (exit code 3 /
     `SCULTA_BOOLEAN_APPROXIMATE`) fail fast instead of silently shifting parts.
  3. Warns on `revolve(...)` calls because open profiles in Sculta-Pipe close
     to r=0 as solid discs (use concentric `cone` differences for annular V-grooves).
  4. Never replaces downstream hardware gates: every exported `print/*.stl` MUST
     still pass `tools/fab_gates/dfm_gate.py` and `tools/fab_gates/assembly_gate.py`.

Usage:
  python3 tools/fab_cad/sculta_bridge.py check [--allow-npx]
  python3 tools/fab_cad/sculta_bridge.py eval model.sculta --out model.stl --out model.step
  python3 tools/fab_cad/sculta_bridge.py audit-step path/to/part.step
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class ScultaError(RuntimeError):
    """Base error raised by the Sculta external CLI bridge."""


class ScultaNotFoundError(ScultaError):
    """Raised when no external `sculta` binary or npx fallback is available."""


class ScultaBooleanError(ScultaError):
    """Raised when `--strict` rejects an approximate or non-manifold boolean (exit code 3)."""


@dataclass(frozen=True)
class ScultaBinary:
    cmd: tuple[str, ...]
    version: str
    mode: str  # "env" | "native" | "npx"


def _probe_version(cmd: list[str], timeout: float = 10.0) -> str | None:
    try:
        proc = subprocess.run(cmd + ["--version"], capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0:
            return None
        out = (proc.stdout.strip() or proc.stderr.strip()).splitlines()
        return out[0][:120] if out else f"exit={proc.returncode}"
    except Exception:
        return None


def find_sculta(sculta_bin: str | None = None, allow_npx: bool = False) -> ScultaBinary | None:
    """Locate an externally installed `sculta` CLI without bundling GPL-3.0 assets.

    Search order:
      1. Explicit `sculta_bin` argument or `SCULTA_BIN` environment variable.
      2. `sculta` on `PATH` or `~/.local/bin/sculta`.
      3. Optional `npx -y sculta-3d@0.4.7` fallback when `allow_npx=True`.
    """
    env_bin = sculta_bin or os.environ.get("SCULTA_BIN")
    if env_bin and os.path.exists(env_bin):
        ver = _probe_version([env_bin])
        if ver:
            return ScultaBinary(cmd=(env_bin,), version=ver, mode="env")

    candidates = []
    which_bin = shutil.which("sculta")
    if which_bin:
        candidates.append(which_bin)
    local_bin = str(Path.home() / ".local" / "bin" / "sculta")
    if os.path.exists(local_bin) and local_bin not in candidates:
        candidates.append(local_bin)

    for cand in candidates:
        ver = _probe_version([cand])
        if ver:
            return ScultaBinary(cmd=(cand,), version=ver, mode="native")

    if allow_npx:
        npx = shutil.which("npx")
        if npx:
            ver = _probe_version([npx, "-y", "sculta-3d@0.4.7"], timeout=25.0)
            if ver:
                return ScultaBinary(cmd=(npx, "-y", "sculta-3d@0.4.7"), version=ver, mode="npx")

    return None


def ensure_mm_preamble(script_text: str) -> str:
    """Ensure `units("mm")` is declared at the top of a Sculta-Pipe script."""
    stripped_lines = [
        ln.strip() for ln in script_text.splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]
    has_units = any(re.match(r'^units\(\s*["\']mm["\']\s*\)$', ln) for ln in stripped_lines[:5])
    if has_units:
        return script_text
    return 'units("mm")\n' + script_text.lstrip("\n")


def detect_script_warnings(script_text: str) -> list[str]:
    """Static engineering warnings distilled from EXP-0103 empirical testing."""
    warnings: list[str] = []
    if re.search(r"\brevolve\s*\(", script_text):
        warnings.append(
            "SCULTA_REVOLVE_DISC_CLOSURE: Sculta-Pipe `revolve(...)` closes open profiles to r=0 "
            "as a solid disc (EXP-0103). For annular grooves or V-rabbets, prefer concentric "
            "`cone(...) | cut(cone(...))` or verify the exported print STL with `dfm_gate.py`."
        )
    if re.search(r'units\(\s*["\'](?!mm["\'])', script_text):
        warnings.append(
            "SCULTA_NON_MM_UNIT: Script declares a non-mm unit. Hardware fabrication in this repo "
            "locks all coordinates to millimetres (`units(\"mm\")` + `--unit mm`)."
        )
    return warnings


def audit_step_file(step_path: str | Path) -> dict[str, Any]:
    """Audit an ISO 10303-21 STEP file for mm units, exact vertex bounds, and analytic surfaces."""
    p = Path(step_path)
    if not p.is_file():
        return {"file": str(p), "exists": False, "valid_iso_10303_21": False}

    txt = p.read_text(encoding="utf-8", errors="ignore")
    valid_iso = txt.startswith("ISO-10303-21;") and "END-ISO-10303-21;" in txt
    is_mm = bool(re.search(r"SI_UNIT\(\s*\.MILLI\.\s*,\s*\.METRE\.\s*\)", txt))

    vp_ids = set(re.findall(r"VERTEX_POINT\([^,]*,#(\d+)\);", txt))
    pts: list[tuple[float, float, float]] = []
    for m in re.finditer(
        r"#(\d+)\s*=\s*CARTESIAN_POINT\([^,]*,\(\s*([-0-9.eE+]+)\s*,\s*([-0-9.eE+]+)\s*,\s*([-0-9.eE+]+)\s*\)\);",
        txt,
    ):
        if not vp_ids or m.group(1) in vp_ids:
            pts.append((float(m.group(2)), float(m.group(3)), float(m.group(4))))

    bbox_min: list[float] | None = None
    bbox_max: list[float] | None = None
    if pts:
        xs = [q[0] for q in pts]
        ys = [q[1] for q in pts]
        zs = [q[2] for q in pts]
        bbox_min = [round(min(xs), 3), round(min(ys), 3), round(min(zs), 3)]
        bbox_max = [round(max(xs), 3), round(max(ys), 3), round(max(zs), 3)]

    return {
        "file": str(p),
        "exists": True,
        "bytes": p.stat().st_size,
        "valid_iso_10303_21": valid_iso,
        "unit_mm": is_mm,
        "vertex_points": len(pts),
        "cylindrical_surfaces": txt.count("CYLINDRICAL_SURFACE"),
        "conical_surfaces": txt.count("CONICAL_SURFACE"),
        "toroidal_surfaces": txt.count("TOROIDAL_SURFACE"),
        "planes": txt.count("PLANE("),
        "vertex_bbox_min_mm": bbox_min,
        "vertex_bbox_max_mm": bbox_max,
    }


def eval_script(
    script_text: str,
    *,
    outputs: list[str | Path] | None = None,
    scene: bool = False,
    render_png: str | Path | None = None,
    draw_svg: str | Path | None = None,
    critique: bool = True,
    strict: bool = True,
    unit: str = "mm",
    sculta_bin: str | None = None,
    allow_npx: bool = False,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Evaluate a Sculta-Pipe script via external `sculta` CLI subprocess."""
    binary = find_sculta(sculta_bin=sculta_bin, allow_npx=allow_npx)
    if binary is None:
        raise ScultaNotFoundError(
            "External `sculta` CLI not found. Install native `sculta` to ~/.local/bin/sculta "
            "(https://github.com/wrong-nebula/sculta/releases), set SCULTA_BIN, or pass allow_npx=True."
        )

    normalized_script = ensure_mm_preamble(script_text) if unit == "mm" else script_text
    bridge_warnings = detect_script_warnings(normalized_script)

    cmd = list(binary.cmd) + [
        "eval",
        "--unit", unit,
        "--strict" if strict else "--no-strict",
        "--json",
    ]
    if critique:
        cmd.append("--critique")
    if scene:
        cmd.append("--scene")

    step_paths: list[Path] = []
    for out_path in outputs or []:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        cmd.extend(["--out", str(p)])
        if p.suffix.lower() in {".step", ".stp"}:
            step_paths.append(p)

    if render_png is not None:
        rp = Path(render_png)
        rp.parent.mkdir(parents=True, exist_ok=True)
        cmd.extend(["--render", str(rp)])

    if draw_svg is not None:
        dp = Path(draw_svg)
        dp.parent.mkdir(parents=True, exist_ok=True)
        cmd.extend(["--draw", str(dp)])

    with tempfile.NamedTemporaryFile("w", suffix=".sculta", encoding="utf-8", delete=False) as tf:
        tf.write(normalized_script)
        script_path = Path(tf.name)

    try:
        cmd.append(str(script_path))
        t0 = time.perf_counter()
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        wall_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    finally:
        try:
            script_path.unlink(missing_ok=True)
        except Exception:
            pass

    if proc.returncode == 3:
        raise ScultaBooleanError(
            f"Sculta --strict rejected geometry (exit=3, SCULTA_BOOLEAN_APPROXIMATE or non-manifold):\n"
            f"{proc.stdout.strip() or proc.stderr.strip()}"
        )
    if proc.returncode != 0:
        raise ScultaError(
            f"Sculta exited with code {proc.returncode}:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ScultaError(f"Failed to parse Sculta JSON output: {exc}\nRaw stdout:\n{proc.stdout[:500]}") from exc

    if strict and payload.get("boolean_approximate"):
        raise ScultaBooleanError("Sculta reported boolean_approximate=true under strict mode.")

    step_audits = [audit_step_file(sp) for sp in step_paths]
    return {
        "ok": bool(payload.get("ok", False)),
        "sculta_version": binary.version,
        "sculta_mode": binary.mode,
        "unit": unit,
        "strict": strict,
        "boolean_approximate": bool(payload.get("boolean_approximate", False)),
        "engine_ms": payload.get("elapsed_ms"),
        "wall_ms": wall_ms,
        "parts": payload.get("parts", {}),
        "lint": payload.get("lint"),
        "warnings": list(payload.get("warnings", [])) + bridge_warnings,
        "step_audits": step_audits,
    }


def export_project_parts(
    parts: dict[str, dict[str, Any]],
    out_dir: str | Path,
    *,
    export_step: bool = True,
    export_3mf: bool = True,
    render_assembly: bool = True,
    sculta_bin: str | None = None,
    allow_npx: bool = False,
) -> dict[str, Any]:
    """Export a multi-part hardware enclosure into standard `assembly/`, `print/`, `step/` folders.

    `parts` maps `<part-name>` -> `{"expr": "<sculta-pipe assignment>", "flip_x180": bool}`.
    """
    root = Path(out_dir)
    asm_dir = root / "assembly"
    prt_dir = root / "print"
    step_dir = root / "step"
    for d in (asm_dir, prt_dir, step_dir):
        d.mkdir(parents=True, exist_ok=True)

    # 1. Full assembly scene for contact graph, quad render, blueprint SVG, and assembly STEP/3MF
    asm_script = 'units("mm")\n\n' + "\n\n".join(cfg["expr"] for cfg in parts.values()) + "\n"
    asm_outputs: list[Path] = []
    if export_3mf:
        asm_outputs.append(asm_dir / "assembly.3mf")
    if export_step:
        asm_outputs.append(asm_dir / "assembly.step")

    asm_report = eval_script(
        asm_script,
        outputs=asm_outputs,
        scene=True,
        render_png=(asm_dir / "preview-quad.png") if render_assembly else None,
        draw_svg=(asm_dir / "blueprint.svg") if render_assembly else None,
        critique=True,
        strict=True,
        unit="mm",
        sculta_bin=sculta_bin,
        allow_npx=allow_npx,
    )

    # 2. Per-part assembly STL/STEP and print-oriented STL/3MF
    part_reports: dict[str, Any] = {}
    for name, cfg in parts.items():
        var_name = name.replace("-", "_")
        expr = cfg["expr"]
        flip_x180 = bool(cfg.get("flip_x180", False))

        p_asm_outs: list[Path] = [asm_dir / f"{name}.stl"]
        if export_step:
            p_asm_outs.append(step_dir / f"{name}.step")
        r_asm = eval_script(
            expr,
            outputs=p_asm_outs,
            critique=False,
            strict=True,
            unit="mm",
            sculta_bin=sculta_bin,
            allow_npx=allow_npx,
        )

        flip_op = " | rot(180, 0, 0) | align_z0(0)" if flip_x180 else " | align_z0(0)"
        prt_expr = f"{expr}\n{var_name}_print = {var_name}{flip_op}\n"
        p_prt_outs: list[Path] = [prt_dir / f"{name}.stl"]
        if export_3mf:
            p_prt_outs.append(prt_dir / f"{name}.3mf")
        r_prt = eval_script(
            prt_expr,
            outputs=p_prt_outs,
            critique=False,
            strict=True,
            unit="mm",
            sculta_bin=sculta_bin,
            allow_npx=allow_npx,
        )

        part_reports[name] = {
            "asm_engine_ms": r_asm["engine_ms"],
            "prt_engine_ms": r_prt["engine_ms"],
            "boolean_approximate": r_asm["boolean_approximate"] or r_prt["boolean_approximate"],
            "step_audit": r_asm["step_audits"][0] if r_asm["step_audits"] else None,
            "warnings": sorted(set(r_asm["warnings"] + r_prt["warnings"])),
        }

    return {
        "ok": asm_report["ok"],
        "sculta_version": asm_report["sculta_version"],
        "sculta_mode": asm_report["sculta_mode"],
        "assembly": asm_report,
        "parts": part_reports,
        "reminder": "Run `python3 tools/fab_gates/dfm_gate.py <out_dir>/print` before slicing or release.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="External subprocess bridge for Sculta CLI (mm + --strict)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_chk = sub.add_parser("check", help="Check external sculta CLI availability")
    p_chk.add_argument("--sculta-bin", help="Explicit path to sculta binary")
    p_chk.add_argument("--allow-npx", action="store_true", help="Allow npx sculta-3d@0.4.7 fallback")

    p_ev = sub.add_parser("eval", help="Evaluate a .sculta file with forced --unit mm --strict")
    p_ev.add_argument("script", help="Path to .sculta file")
    p_ev.add_argument("--out", "-o", action="append", default=[], help="Output file (.stl/.3mf/.step/.glb)")
    p_ev.add_argument("--scene", action="store_true", help="Export all named parts together")
    p_ev.add_argument("--render", help="Optional quad-view preview PNG path")
    p_ev.add_argument("--draw", help="Optional 3-view blueprint SVG path")
    p_ev.add_argument("--no-strict", action="store_true", help="Disable --strict boolean rollback")
    p_ev.add_argument("--sculta-bin", help="Explicit path to sculta binary")
    p_ev.add_argument("--allow-npx", action="store_true", help="Allow npx sculta-3d@0.4.7 fallback")

    p_st = sub.add_parser("audit-step", help="Audit an exported ISO 10303-21 STEP file")
    p_st.add_argument("step_file", help="Path to .step file")

    args = parser.parse_args(argv)

    if args.cmd == "check":
        b = find_sculta(sculta_bin=args.sculta_bin, allow_npx=args.allow_npx)
        res = {
            "available": b is not None,
            "mode": b.mode if b else None,
            "cmd": list(b.cmd) if b else [],
            "version": b.version if b else None,
            "license_isolation": "GPL-3.0-or-later external CLI subprocess only (zero vendored code)",
        }
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if b else 1

    if args.cmd == "audit-step":
        res = audit_step_file(args.step_file)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if (res.get("valid_iso_10303_21") and res.get("unit_mm")) else 1

    if args.cmd == "eval":
        script_text = Path(args.script).read_text(encoding="utf-8")
        res = eval_script(
            script_text,
            outputs=args.out,
            scene=args.scene,
            render_png=args.render,
            draw_svg=args.draw,
            strict=not args.no_strict,
            sculta_bin=args.sculta_bin,
            allow_npx=args.allow_npx,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res["ok"] else 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
