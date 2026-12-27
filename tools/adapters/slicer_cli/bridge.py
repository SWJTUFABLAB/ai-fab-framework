#!/usr/bin/env python3
"""Zero-Dependency Subprocess Bridge for Headless FDM Slicers (OrcaSlicer / Bambu Studio / PrusaSlicer).

Implements the second concrete executable adapter under `tools/adapters/`
following `research/RES-0019-agent-toolbox-ecosystem-and-adapter-architecture.md`:
  - Strict subprocess isolation (MIT code; never imports or vendors AGPL-3.0 slicer code)
  - Auto-probes OrcaSlicer, Bambu Studio, and PrusaSlicer binaries via `adapter.json`
  - Extracts real filament mass (g), length (mm), volume (cm^3), print time, layer count,
    and slicer-level support toolpath detection from generated `.gcode` or `.gcode.3mf`
  - Read-only default guard: slicing estimates run in an isolated temp directory unless
    explicit `allow_write=True` is passed for `.3mf` export to a user workspace
  - JSONL audit trail for every subprocess invocation
  - Honest graceful fallback to pure-Python STL geometry volume estimation (`E2_calc`
    fallback) + `tools/fab_gates/dfm_gate.py` when no desktop slicer is installed

Usage:
    python3 tools/adapters/slicer_cli/bridge.py --probe --json
    python3 tools/adapters/slicer_cli/bridge.py --estimate design/exports/base.stl --material petg --json
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import struct
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

_THIS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _THIS_DIR.parent.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tools.adapters.registry import probe_adapter

MIN_VERSION = "2.0.0"
FALLBACK_TOOL = "tools/fab_gates/dfm_gate.py"

# Approximate solid filament densities (g/cm^3) for geometry fallback estimation
MATERIAL_DENSITY_G_CM3: dict[str, float] = {
    "pla": 1.24,
    "petg": 1.27,
    "abs": 1.04,
    "asa": 1.07,
    "tpu": 1.21,
    "pa": 1.14,
}

_SEMVER_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")
_TIME_TOKEN_RE = re.compile(r"(\d+)\s*([dhms])", re.IGNORECASE)
_FILAMENT_G_RE = re.compile(
    r";\s*(?:total\s+)?filament\s+(?:used|weight)\s*\[g\]\s*[:=]\s*([0-9.,\s]+)",
    re.IGNORECASE,
)
_FILAMENT_MM_RE = re.compile(
    r";\s*(?:total\s+)?filament\s+(?:used|length)\s*\[mm\]\s*[:=]\s*([0-9.,\s]+)",
    re.IGNORECASE,
)
_FILAMENT_CM3_RE = re.compile(
    r";\s*(?:total\s+)?filament\s+(?:used|volume)\s*\[cm\^?3\]\s*([:=])\s*([0-9.,\s]+)",
    re.IGNORECASE,
)
_PRINT_TIME_RE = re.compile(
    r";\s*(?:estimated\s+printing\s+time(?:\s*\([^)]*\))?|total\s+estimated\s+time|model\s+printing\s+time)\s*[:=]\s*([^\n;]+)",
    re.IGNORECASE,
)
_LAYER_COUNT_RE = re.compile(
    r";\s*(?:total\s+layer\s+number|total\s+layers?\s+count)\s*[:=]\s*(\d+)",
    re.IGNORECASE,
)
_LAYER_HEIGHT_RE = re.compile(
    r";\s*layer_height\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)",
    re.IGNORECASE,
)
_SUPPORT_TYPE_RE = re.compile(
    r"^;TYPE:\s*Support\b",
    re.IGNORECASE | re.MULTILINE,
)


def _parse_semver(raw: str | None) -> tuple[int, int, int] | None:
    if not raw:
        return None
    m = _SEMVER_RE.search(str(raw))
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def _detect_flavor(binary: str | None) -> str:
    if not binary:
        return "unknown"
    low = Path(binary).name.lower()
    if "orca" in low:
        return "orca"
    if "bambu" in low:
        return "bambu"
    if "prusa" in low:
        return "prusa"
    return "unknown"


def parse_duration_seconds(raw: str | None) -> int | None:
    """Parse slicer time strings such as '1h 23m 45s', '2d 3h 10m', or '45m 12s'."""
    if not raw:
        return None
    matches = _TIME_TOKEN_RE.findall(raw)
    if not matches:
        return None
    unit_sec = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    total = 0
    for val, unit in matches:
        total += int(val) * unit_sec[unit.lower()]
    return total


@dataclass
class SlicerProbe:
    available: bool
    binary: str | None
    flavor: str
    version: str | None
    meets_min_version: bool
    warnings: list[str] = field(default_factory=list)
    fallback_to: str = FALLBACK_TOOL
    install_hint: str = ""


@dataclass
class SliceMetrics:
    filament_used_g: float | None = None
    filament_used_mm: float | None = None
    filament_used_cm3: float | None = None
    estimated_time_str: str | None = None
    estimated_time_sec: int | None = None
    layer_count: int | None = None
    layer_height_mm: float | None = None
    support_detected: bool = False
    support_toolpath_blocks: int = 0
    slicer_header: str | None = None


@dataclass
class SliceResult:
    ok: bool
    source: str  # "slicer_cli" | "geometry_fallback_e2" | "error"
    stl_path: str
    flavor: str
    exit_code: int
    duration_ms: int
    metrics: SliceMetrics | None = None
    output_file: str | None = None
    fallback_used: bool = False
    fallback_to: str = FALLBACK_TOOL
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


def probe_slicer_cli(manifest_path: Path | None = None) -> SlicerProbe:
    """Probe local OrcaSlicer / Bambu Studio / PrusaSlicer CLI installation."""
    mpath = manifest_path or (_THIS_DIR / "adapter.json")
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    status = probe_adapter(manifest)

    binary = status.get("binary")
    flavor = _detect_flavor(binary)
    ver = status.get("version")
    min_v = manifest.get("min_version", MIN_VERSION)
    warnings: list[str] = []

    meets_min = False
    if status.get("installed"):
        if ver:
            v_cur = _parse_semver(ver)
            v_min = _parse_semver(min_v)
            meets_min = v_cur is not None and v_min is not None and v_cur >= v_min
            if not meets_min:
                warnings.append(
                    f"Detected {flavor} slicer v{ver} < minimum recommended v{min_v}."
                )
        else:
            # Slicer binaries on macOS often skip `--version` probing in manifest
            meets_min = True
    else:
        warnings.append(
            f"No headless FDM slicer (OrcaSlicer / Bambu Studio / PrusaSlicer) found. "
            f"Falling back to {FALLBACK_TOOL} + geometry volume estimate."
        )

    return SlicerProbe(
        available=bool(status.get("installed")) and meets_min,
        binary=binary,
        flavor=flavor,
        version=ver,
        meets_min_version=meets_min,
        warnings=warnings,
        fallback_to=str(manifest.get("fallback_to", FALLBACK_TOOL)),
        install_hint=str(manifest.get("install_hints", {}).get("default", "")),
    )


def _sum_csv_floats(raw: str) -> float | None:
    vals: list[float] = []
    for tok in raw.split(","):
        tok = tok.strip()
        if not tok:
            continue
        try:
            vals.append(float(tok))
        except ValueError:
            continue
    return round(sum(vals), 3) if vals else None


def parse_gcode_metadata(gcode_text: str) -> SliceMetrics:
    """Parse filament mass, print time, layer count, and support presence from G-code.

    Handles both PrusaSlicer `=` scalar lines and Bambu/Orca `:` comma-separated
    multi-filament totals, including Bambu's mislabelled `total filament volume [cm^3] :`
    header (values are actually mm^3 and divided by 1000.0; RES-0028 §5.1).
    """
    header: str | None = None
    for line in gcode_text.splitlines()[:15]:
        s = line.strip()
        if s.startswith(";") and "generated by" in s.lower():
            header = s.lstrip(";").strip()
            break

    def _last_csv_sum(pattern: re.Pattern[str]) -> float | None:
        matches = pattern.findall(gcode_text)
        return _sum_csv_floats(matches[-1]) if matches else None

    fil_g = _last_csv_sum(_FILAMENT_G_RE)
    fil_mm = _last_csv_sum(_FILAMENT_MM_RE)

    fil_cm3: float | None = None
    cm3_matches = _FILAMENT_CM3_RE.findall(gcode_text)
    if cm3_matches:
        sep, raw_vals = cm3_matches[-1]
        val = _sum_csv_floats(raw_vals)
        if val is not None:
            if sep == ":" and "volume [cm^3]" in gcode_text.lower():
                val = round(val / 1000.0, 3)
            fil_cm3 = val

    time_matches = _PRINT_TIME_RE.findall(gcode_text)
    time_str = time_matches[-1].strip() if time_matches else None
    time_sec = parse_duration_seconds(time_str)

    layer_matches = _LAYER_COUNT_RE.findall(gcode_text)
    layer_count = int(layer_matches[-1]) if layer_matches else None

    lh_matches = _LAYER_HEIGHT_RE.findall(gcode_text)
    lh_val = round(float(lh_matches[-1]), 3) if lh_matches else None

    support_blocks = len(_SUPPORT_TYPE_RE.findall(gcode_text))

    return SliceMetrics(
        filament_used_g=fil_g,
        filament_used_mm=fil_mm,
        filament_used_cm3=fil_cm3,
        estimated_time_str=time_str,
        estimated_time_sec=time_sec,
        layer_count=layer_count,
        layer_height_mm=lh_val,
        support_detected=(support_blocks > 0),
        support_toolpath_blocks=support_blocks,
        slicer_header=header,
    )


def parse_3mf_slice_info(three_mf_path: Path | str) -> dict[str, Any]:
    """Parse `Metadata/slice_info.config` from a sliced Bambu/Orca `.gcode.3mf` (RES-0028 §5.1)."""
    zpath = Path(three_mf_path)
    with zipfile.ZipFile(zpath, "r") as zf:
        if "Metadata/slice_info.config" not in zf.namelist():
            return {"ok": False, "error": "Metadata/slice_info.config not found (unsliced .3mf?)"}
        raw_xml = zf.read("Metadata/slice_info.config")

    root = ET.fromstring(raw_xml)
    plates: list[dict[str, Any]] = []
    total_time_sec = 0.0
    total_weight_g = 0.0
    any_outside_bed = False

    for plate_el in root.findall("./plate"):
        meta = {
            m.attrib.get("key", ""): m.attrib.get("value", "")
            for m in plate_el.findall("./metadata")
        }
        pred_sec = float(meta["prediction"]) if meta.get("prediction") else 0.0
        weight_g = float(meta["weight"]) if meta.get("weight") else 0.0
        outside = meta.get("outside", "").lower() in ("true", "1")
        support_used = meta.get("support_used", "").lower() in ("true", "1")

        filaments: list[dict[str, Any]] = []
        for fel in plate_el.findall("./filament"):
            filaments.append({
                "slot_1based": int(fel.attrib.get("id", "0") or 0),
                "type": fel.attrib.get("type", ""),
                "color": fel.attrib.get("color", ""),
                "used_g": float(fel.attrib.get("used_g", "0") or 0.0),
                "used_m": float(fel.attrib.get("used_m", "0") or 0.0),
                "used_for_object": fel.attrib.get("used_for_object", "").lower() in ("true", "1"),
                "used_for_support": fel.attrib.get("used_for_support", "").lower() in ("true", "1"),
            })

        total_time_sec += pred_sec
        total_weight_g += weight_g
        any_outside_bed = any_outside_bed or outside
        plates.append({
            "index": int(meta.get("index", str(len(plates) + 1)) or (len(plates) + 1)),
            "prediction_sec": round(pred_sec, 1),
            "weight_g": round(weight_g, 2),
            "outside_bed": outside,
            "support_used": support_used,
            "printer_model_id": meta.get("printer_model_id", ""),
            "filaments": filaments,
        })

    return {
        "ok": True,
        "plate_count": len(plates),
        "total_prediction_sec": round(total_time_sec, 1),
        "total_weight_g": round(total_weight_g, 2),
        "any_outside_bed": any_outside_bed,
        "plates": plates,
    }


def _extract_gcode_from_output(output_dir: Path) -> tuple[str | None, Path | None]:
    """Read raw `.gcode` or embedded `Metadata/plate_*.gcode` inside `.gcode.3mf`."""
    gcodes = sorted(output_dir.glob("*.gcode"))
    if gcodes:
        return gcodes[0].read_text(encoding="utf-8", errors="ignore"), gcodes[0]

    for zpath in sorted(output_dir.glob("*.3mf")):
        try:
            with zipfile.ZipFile(zpath, "r") as zf:
                gcode_names = [n for n in zf.namelist() if n.lower().endswith(".gcode")]
                if gcode_names:
                    raw = zf.read(gcode_names[0]).decode("utf-8", errors="ignore")
                    return raw, zpath
        except Exception:
            continue
    return None, None


def estimate_stl_geometry_fallback(
    stl_path: Path,
    *,
    material: str = "petg",
    infill_pct: int = 15,
    layer_height_mm: float = 0.2,
) -> SliceMetrics:
    """Pure-Python signed-volume fallback when no desktop slicer binary is installed.

    Uses a conservative shell+infill effective fill factor (0.35 + 0.65 * infill)
    and typical 8 cm^3/h volumetric extrusion rate for rough E2_calc budgeting.
    """
    data = stl_path.read_bytes()
    vol_mm3 = 0.0
    z_min = float("inf")
    z_max = -float("inf")

    if len(data) >= 84 and 84 + struct.unpack("<I", data[80:84])[0] * 50 == len(data):
        tri_count = struct.unpack("<I", data[80:84])[0]
        offset = 84
        for _ in range(tri_count):
            v = struct.unpack_from("<12fH", data, offset)
            offset += 50
            ax, ay, az = v[3], v[4], v[5]
            bx, by, bz = v[6], v[7], v[8]
            cx, cy, cz = v[9], v[10], v[11]
            vol_mm3 += (
                ax * (by * cz - bz * cy)
                + ay * (bz * cx - bx * cz)
                + az * (bx * cy - by * cx)
            ) / 6.0
            z_min = min(z_min, az, bz, cz)
            z_max = max(z_max, az, bz, cz)
    else:
        text = data.decode("utf-8", errors="ignore")
        verts: list[tuple[float, float, float]] = []
        for line in text.splitlines():
            parts = line.strip().split()
            if len(parts) == 4 and parts[0].lower() == "vertex":
                p = (float(parts[1]), float(parts[2]), float(parts[3]))
                verts.append(p)
                z_min = min(z_min, p[2])
                z_max = max(z_max, p[2])
                if len(verts) == 3:
                    (ax, ay, az), (bx, by, bz), (cx, cy, cz) = verts
                    vol_mm3 += (
                        ax * (by * cz - bz * cy)
                        + ay * (bz * cx - bx * cz)
                        + az * (bx * cy - by * cx)
                    ) / 6.0
                    verts = []

    solid_cm3 = abs(vol_mm3) / 1000.0
    infill_frac = max(0.0, min(1.0, infill_pct / 100.0))
    # Approximate wall + top/bottom + sparse infill ratio
    eff_cm3 = solid_cm3 * (0.35 + 0.65 * infill_frac)
    density = MATERIAL_DENSITY_G_CM3.get(material.lower(), 1.24)
    grams = round(eff_cm3 * density, 2)
    # 1.75 mm filament cross-section area = 2.4053 mm^2
    length_mm = round((eff_cm3 * 1000.0) / 2.4053, 1)
    height_mm = max(0.0, z_max - z_min) if z_max >= z_min else 0.0
    layers = max(1, int(round(height_mm / max(0.05, layer_height_mm)))) if height_mm > 0 else 0
    # Conservative ~8 cm^3/h effective print throughput (walls + travel + retractions)
    est_sec = max(60, int(round((eff_cm3 / 8.0) * 3600.0))) if eff_cm3 > 0 else 0
    hrs, rem = divmod(est_sec, 3600)
    mins = rem // 60
    time_str = f"{hrs}h {mins}m" if hrs else f"{mins}m"

    return SliceMetrics(
        filament_used_g=grams,
        filament_used_mm=length_mm,
        filament_used_cm3=round(eff_cm3, 3),
        estimated_time_str=time_str,
        estimated_time_sec=est_sec,
        layer_count=layers,
        layer_height_mm=layer_height_mm,
        support_detected=False,
        support_toolpath_blocks=0,
        slicer_header="geometry_fallback_e2 (no headless slicer binary installed)",
    )


class SlicerBridge:
    """Subprocess bridge for headless OrcaSlicer / Bambu Studio / PrusaSlicer."""

    def __init__(
        self,
        binary: str | None = None,
        flavor: str | None = None,
        audit_log_path: Path | None = None,
        runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
        read_only_default: bool = True,
    ) -> None:
        self.binary = binary
        self.flavor = flavor or _detect_flavor(binary)
        self.audit_log_path = audit_log_path
        self._runner = runner or subprocess.run
        self.read_only_default = read_only_default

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

    def build_slice_cmd(
        self,
        stl_path: Path,
        output_dir: Path,
        *,
        binary: str,
        flavor: str,
        layer_height_mm: float = 0.2,
        infill_pct: int = 15,
        enable_supports: bool = False,
        profile_path: Path | None = None,
        export_3mf_path: Path | None = None,
    ) -> list[str]:
        if flavor == "prusa":
            cmd = [binary]
            if profile_path:
                cmd.extend(["--load", str(profile_path)])
            if export_3mf_path:
                cmd.extend(["--export-3mf", "--output", str(export_3mf_path)])
            else:
                out_gcode = output_dir / f"{stl_path.stem}.gcode"
                cmd.extend(
                    [
                        "--export-gcode",
                        "--layer-height",
                        f"{layer_height_mm:.2f}",
                        "--fill-density",
                        f"{infill_pct}%",
                        "--output",
                        str(out_gcode),
                    ]
                )
                if enable_supports:
                    cmd.append("--support-material")
            cmd.append(str(stl_path))
            return cmd

        # OrcaSlicer / Bambu Studio CLI convention
        cmd = [binary, "--slice", "0", "--outputdir", str(output_dir)]
        if profile_path:
            cmd.extend(["--load-settings", str(profile_path)])
        if export_3mf_path:
            cmd.extend(["--export-3mf", str(export_3mf_path)])
        cmd.append(str(stl_path))
        return cmd

    def slice_estimate(
        self,
        stl_path: Path | str,
        *,
        material: str = "petg",
        layer_height_mm: float = 0.2,
        infill_pct: int = 15,
        enable_supports: bool = False,
        profile_path: Path | str | None = None,
        export_3mf_path: Path | str | None = None,
        allow_write: bool = False,
        allow_geometry_fallback: bool = True,
        timeout: int = 120,
    ) -> SliceResult:
        stl = Path(stl_path).resolve()
        if not stl.is_file():
            return SliceResult(
                ok=False,
                source="error",
                stl_path=str(stl),
                flavor=self.flavor,
                exit_code=2,
                duration_ms=0,
                error=f"STL file not found: {stl}",
            )

        out_3mf = Path(export_3mf_path).resolve() if export_3mf_path else None
        if out_3mf is not None and self.read_only_default and not allow_write:
            self._audit({"action": "slice.blocked_write", "stl": str(stl), "target": str(out_3mf), "ok": False})
            return SliceResult(
                ok=False,
                source="error",
                stl_path=str(stl),
                flavor=self.flavor,
                exit_code=2,
                duration_ms=0,
                error=(
                    "Blocked by read_only_default policy: exporting .3mf to workspace "
                    "requires explicit `allow_write=True`."
                ),
            )

        binary = self.binary
        flavor = self.flavor
        if not binary:
            p = probe_slicer_cli()
            if p.available and p.binary:
                binary = p.binary
                flavor = p.flavor

        if not binary:
            if allow_geometry_fallback:
                metrics = estimate_stl_geometry_fallback(
                    stl,
                    material=material,
                    infill_pct=infill_pct,
                    layer_height_mm=layer_height_mm,
                )
                return SliceResult(
                    ok=True,
                    source="geometry_fallback_e2",
                    stl_path=str(stl),
                    flavor="none",
                    exit_code=0,
                    duration_ms=0,
                    metrics=metrics,
                    fallback_used=True,
                    warnings=[
                        "No headless slicer binary installed; returned pure-Python STL "
                        "geometry fallback estimate (not slicer-verified toolpaths)."
                    ],
                )
            return SliceResult(
                ok=False,
                source="error",
                stl_path=str(stl),
                flavor="none",
                exit_code=127,
                duration_ms=0,
                fallback_used=True,
                error=f"No headless slicer CLI available. Fallback: {FALLBACK_TOOL}",
            )

        prof = Path(profile_path).resolve() if profile_path else None
        t0 = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="fab_slicer_") as tmpdir:
            out_dir = Path(tmpdir)
            cmd = self.build_slice_cmd(
                stl,
                out_dir,
                binary=binary,
                flavor=flavor,
                layer_height_mm=layer_height_mm,
                infill_pct=infill_pct,
                enable_supports=enable_supports,
                profile_path=prof,
                export_3mf_path=out_3mf,
            )
            try:
                proc = self._runner(cmd, capture_output=True, text=True, timeout=timeout)
                dur_ms = int((time.monotonic() - t0) * 1000)
                if proc.returncode != 0:
                    err = (proc.stderr or proc.stdout or f"Exit code {proc.returncode}").strip()
                    self._audit({
                        "action": "slice_estimate",
                        "cmd": cmd,
                        "ok": False,
                        "exit_code": proc.returncode,
                        "duration_ms": dur_ms,
                    })
                    return SliceResult(
                        ok=False,
                        source="slicer_cli",
                        stl_path=str(stl),
                        flavor=flavor,
                        exit_code=proc.returncode,
                        duration_ms=dur_ms,
                        error=err,
                    )

                gcode_text, out_file = _extract_gcode_from_output(out_dir)
                metrics = parse_gcode_metadata(gcode_text) if gcode_text else SliceMetrics()
                warnings: list[str] = []
                if gcode_text is None and out_3mf is None:
                    warnings.append("Slicer exited 0 but no .gcode or .gcode.3mf output was found.")
                self._audit({
                    "action": "slice_estimate",
                    "cmd": cmd,
                    "ok": True,
                    "exit_code": 0,
                    "duration_ms": dur_ms,
                    "filament_used_g": metrics.filament_used_g,
                    "estimated_time_sec": metrics.estimated_time_sec,
                    "support_detected": metrics.support_detected,
                })
                return SliceResult(
                    ok=True,
                    source="slicer_cli",
                    stl_path=str(stl),
                    flavor=flavor,
                    exit_code=0,
                    duration_ms=dur_ms,
                    metrics=metrics,
                    output_file=str(out_3mf or out_file) if (out_3mf or out_file) else None,
                    warnings=warnings,
                )
            except subprocess.TimeoutExpired:
                dur_ms = int((time.monotonic() - t0) * 1000)
                self._audit({
                    "action": "slice_estimate",
                    "cmd": cmd,
                    "ok": False,
                    "exit_code": 124,
                    "duration_ms": dur_ms,
                    "timed_out": True,
                })
                return SliceResult(
                    ok=False,
                    source="slicer_cli",
                    stl_path=str(stl),
                    flavor=flavor,
                    exit_code=124,
                    duration_ms=dur_ms,
                    error=f"Slicer subprocess timed out after {timeout}s.",
                )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Headless FDM Slicer CLI Bridge (Orca/Bambu/Prusa)")
    parser.add_argument("--probe", action="store_true", help="Probe local slicer binary and fallback status")
    parser.add_argument("--estimate", default=None, help="Path to STL file to slice/estimate")
    parser.add_argument("--material", default="petg", help="Filament material for geometry fallback (default: petg)")
    parser.add_argument("--layer-height", type=float, default=0.2, help="Layer height in mm (default: 0.2)")
    parser.add_argument("--infill", type=int, default=15, help="Infill percentage (default: 15)")
    parser.add_argument("--supports", action="store_true", help="Enable slicer support generation")
    parser.add_argument("--no-fallback", action="store_true", help="Fail instead of using geometry fallback if no slicer is installed")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    probe = probe_slicer_cli()
    payload: dict[str, Any] = {"probe": asdict(probe)}

    if args.estimate:
        bridge = SlicerBridge(binary=probe.binary if probe.available else None, flavor=probe.flavor)
        res = bridge.slice_estimate(
            args.estimate,
            material=args.material,
            layer_height_mm=args.layer_height,
            infill_pct=args.infill,
            enable_supports=args.supports,
            allow_geometry_fallback=not args.no_fallback,
        )
        payload["estimate"] = asdict(res)
        exit_code = 0 if res.ok else 1
    else:
        exit_code = 0

    if args.json or not (args.probe or args.estimate):
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        status = f"AVAILABLE ({probe.flavor})" if probe.available else "UNAVAILABLE (FALLBACK)"
        print(f"Headless Slicer CLI: {status}")
        if probe.binary:
            print(f"  Binary: {probe.binary}")
        for w in probe.warnings:
            print(f"  Note:   {w}")
        if "estimate" in payload:
            est = payload["estimate"]
            m = est.get("metrics") or {}
            print(
                f"  Estimate [{est['source']}]: {m.get('filament_used_g')} g, "
                f"{m.get('estimated_time_str')}, layers={m.get('layer_count')}, "
                f"supports={m.get('support_detected')}"
            )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
