#!/usr/bin/env python3
"""Unified Cross-Domain Hardware Verification Gate Orchestrator & E3 Caliper Writeback (v0.16).

Auto-discovers project artifacts inside a hardware project workspace and runs all
applicable deterministic gates in a single command (up to 19 gates):
  Core gates:
  - dfm_gate             (design/exports/*.stl + print orientations from guide/manifest.json)
  - mech_gate            (design/mech-spec.json + --stl-dir + --bom)
  - firmware_gate        (firmware/ + cross-check against mech-spec.json & pinmap/wiring)
  - pinmap_gate          (pinmap.yaml + optional wiring/firmware/cockpit cross-checks)
  - wiring_gate          (wiring-manifest.json)
  - laser_gate           (design/laser-spec.json)
  - kicad_gate           (*.kicad_pcb DRC + *.kicad_sch ERC, read-only refill_zones=False)
  - cots_clearance_gate  (guide/cockpit-manifest.json with cots_model context_volumes)
  - assembly_gate        (design/assembly-spec.json)
  - budget_gate          (bom.csv + design/exports/*.stl when budget-spec.json or weight budget present)
  - cockpit_gate         (guide/index.html or cockpit/index.html)
  - package_gate         (guide/index.html relative & subpage link audit)
  Domain-pack gates (auto-triggered when design/<domain>-spec.json exists):
  - power_gate, iot_gate, audio_gate, optics_gate, thermal_gate, outdoor_gate, cnc_gate

Also supports:
  - `--slice-estimate`: estimates per-STL filament weight & print time via slicer_cli
    (or honest `geometry_fallback_e2` when no local slicer CLI is installed).
  - `--record-e3 feature=measured_mm[:nominal_mm]`: writes physical caliper measurements
    into `design/caliper-e3.json` so evidence upgrades from `E2_calc` to `E3_measured`
    only when real measurements are recorded and no gate fails.
  - `--out report.json` and `--md-out report.md`: machine-readable JSON & Markdown summaries.

Usage:
    python3 tools/fab_gates/fab_check.py <project_dir>
    python3 tools/fab_gates/fab_check.py <project_dir> --slice-estimate --out fab-check-report.json --md-out fab-check-report.md
    python3 tools/fab_gates/fab_check.py <project_dir> --record-e3 bore_d5=5.12:5.0 --e3-printer "Bambu Lab A1"
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.adapters.slicer_cli.bridge import SlicerBridge, probe_slicer_cli
from tools.fab_gates.assembly_gate import run_assembly_gate
from tools.fab_gates.audio_gate import check_audio_spec
from tools.fab_gates.budget_gate import run_budget_gate
from tools.fab_gates.cnc_gate import check_cnc_spec
from tools.fab_gates.cockpit_gate import audit_cockpit_html
from tools.fab_gates.cots_clearance_gate import run_gate as run_cots_clearance_gate
from tools.fab_gates.cots_mount_gate import (
    audit_cockpit_for_missing_mount_spec,
    check_cots_mount_spec,
)
from tools.fab_gates.dfm_gate import load_print_orientations, run_dfm_gate
from tools.fab_gates.firmware_gate import run_firmware_gate
from tools.fab_gates.iot_gate import check_iot_spec
from tools.fab_gates.kicad_gate import run_kicad_gate, run_schematic_gate
from tools.fab_gates.laser_gate import check_laser_spec
from tools.fab_gates.mech_gate import check_mech_spec
from tools.fab_gates.optics_gate import check_optics_spec
from tools.fab_gates.outdoor_gate import check_outdoor_spec
from tools.fab_gates.package_gate import check_html_links
from tools.fab_gates.pinmap_gate import evaluate_pinmap
from tools.fab_gates.power_gate import check_power_spec
from tools.fab_gates.thermal_gate import check_thermal_spec
from tools.fab_gates.uav_gate import (
    check_betaflight_dump,
    check_bom_csv as check_uav_bom_csv,
    check_stl_uav_geometry,
    check_uav_physics_spec,
)
from tools.fab_gates.silhouette_gate import run_silhouette_gate
from tools.fab_gates.visual_gate import run_visual_gate
from tools.fab_gates.wiring_gate import evaluate_wiring_manifest

DOMAIN_SPEC_GATES: tuple[tuple[str, str, Callable[[dict[str, Any]], dict[str, Any]]], ...] = (
    ("power_gate", "power-spec.json", check_power_spec),
    ("iot_gate", "iot-spec.json", check_iot_spec),
    ("audio_gate", "audio-spec.json", check_audio_spec),
    ("optics_gate", "optics-spec.json", check_optics_spec),
    ("thermal_gate", "thermal-spec.json", check_thermal_spec),
    ("outdoor_gate", "outdoor-spec.json", check_outdoor_spec),
    ("cnc_gate", "cnc-spec.json", check_cnc_spec),
)


def _first_existing(candidates: list[Path]) -> Path | None:
    for p in candidates:
        if p.is_file():
            return p
    return None


def _manifest_has_context_volumes(manifest_path: Path) -> bool:
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        for vol in data.get("context_volumes") or []:
            if not isinstance(vol, dict):
                continue
            shape = str(vol.get("shape") or "").lower()
            if shape == "cots_model" or vol.get("model") or vol.get("glb"):
                return True
            if shape in {"box", "cylinder"} and vol.get("check_clearance", True) is not False:
                return True
    except Exception:
        return False
    return False


def discover_project_artifacts(project_dir: Path) -> dict[str, Any]:
    """Auto-discover standard hardware project artifacts inside `project_dir`."""
    root = project_dir.resolve()

    stl_dir: Path | None = None
    stl_files: list[Path] = []
    for cand_dir in (root / "design" / "exports", root / "exports", root / "stl", root / "design"):
        if cand_dir.is_dir():
            found = sorted(cand_dir.glob("*.stl"))
            if found:
                stl_dir = cand_dir
                stl_files = found
                break

    cockpit_manifest = _first_existing([
        root / "guide" / "cockpit-manifest.json",
        root / "guide" / "manifest.json",
        root / "cockpit" / "cockpit-manifest.json",
        root / "cockpit" / "manifest.json",
    ])

    print_orientations = _first_existing([
        root / "design" / "print-orientations.json",
        root / "guide" / "manifest.json",
        root / "guide" / "cockpit-manifest.json",
        root / "cockpit" / "manifest.json",
    ])

    mech_spec = _first_existing([
        root / "design" / "mech-spec.json",
        root / "mech-spec.json",
    ])

    massing_spec = _first_existing([
        root / "design" / "massing-spec.json",
        root / "massing-spec.json",
    ])

    assembly_spec = _first_existing([
        root / "design" / "assembly-spec.json",
        root / "assembly-spec.json",
    ])

    cots_mount_spec = _first_existing([
        root / "design" / "cots-mount-spec.json",
        root / "cots-mount-spec.json",
    ])

    bom_csv = _first_existing([
        root / "bom.csv",
        root / "design" / "bom.csv",
        root / "BOM.csv",
    ])

    budget_spec = _first_existing([
        root / "design" / "budget-spec.json",
        root / "budget-spec.json",
    ])

    firmware_dir = root / "firmware" if (root / "firmware").is_dir() else None
    firmware_sources: list[Path] = []
    if firmware_dir is not None:
        for ext in ("*.ino", "*.cpp", "*.h", "*.hpp"):
            firmware_sources.extend(
                p for p in sorted(firmware_dir.rglob(ext))
                if ".pio" not in p.relative_to(firmware_dir).parts
            )

    pinmap = _first_existing([
        root / "pinmap.yaml",
        root / "design" / "pinmap.yaml",
        root / "electronics" / "pinmap.yaml",
    ])

    wiring_manifest = _first_existing([
        root / "wiring-manifest.json",
        root / "design" / "wiring-manifest.json",
        root / "electronics" / "wiring-manifest.json",
    ])

    laser_spec = _first_existing([
        root / "design" / "laser-spec.json",
        root / "laser-spec.json",
    ])

    uav_spec = _first_existing([
        root / "design" / "uav-spec.json",
        root / "uav-spec.json",
    ])

    bf_dump = _first_existing([
        root / "firmware" / "bf_dump.txt",
        root / "firmware" / "betaflight_dump.txt",
        root / "design" / "bf_dump.txt",
    ])

    cockpit_html = _first_existing([
        root / "guide" / "index.html",
        root / "cockpit" / "index.html",
        root / "index.html",
    ])

    caliper_e3 = _first_existing([
        root / "design" / "caliper-e3.json",
        root / "caliper-e3.json",
    ])

    kicad_pcbs: list[Path] = []
    kicad_schs: list[Path] = []
    seen_kicad: set[Path] = set()
    for cand_dir in (
        root / "electronics" / "pcb",
        root / "electronics" / "sch",
        root / "electronics",
        root / "pcb",
        root,
    ):
        if not cand_dir.is_dir():
            continue
        for p in sorted(cand_dir.glob("*.kicad_pcb")):
            rp = p.resolve()
            if "backup" not in str(p).lower() and rp not in seen_kicad:
                seen_kicad.add(rp)
                kicad_pcbs.append(p)
        for p in sorted(cand_dir.glob("*.kicad_sch")):
            rp = p.resolve()
            if "backup" not in str(p).lower() and rp not in seen_kicad:
                seen_kicad.add(rp)
                kicad_schs.append(p)

    domain_specs: dict[str, Path] = {}
    for gate_name, filename, _fn in DOMAIN_SPEC_GATES:
        found = _first_existing([root / "design" / filename, root / filename])
        if found is not None:
            domain_specs[gate_name] = found

    return {
        "project_dir": str(root),
        "stl_dir": stl_dir,
        "stl_files": stl_files,
        "cockpit_manifest": cockpit_manifest,
        "print_orientations": print_orientations,
        "mech_spec": mech_spec,
        "massing_spec": massing_spec,
        "assembly_spec": assembly_spec,
        "cots_mount_spec": cots_mount_spec,
        "bom_csv": bom_csv,
        "budget_spec": budget_spec,
        "firmware_dir": firmware_dir if firmware_sources else None,
        "firmware_sources": firmware_sources,
        "pinmap": pinmap,
        "wiring_manifest": wiring_manifest,
        "laser_spec": laser_spec,
        "uav_spec": uav_spec,
        "bf_dump": bf_dump,
        "kicad_pcbs": kicad_pcbs,
        "kicad_schs": kicad_schs,
        "cockpit_html": cockpit_html,
        "caliper_e3": caliper_e3,
        "domain_specs": domain_specs,
    }


def _parse_e3_entry(raw: str) -> dict[str, Any]:
    """Parse `feature=measured_mm[:nominal_mm]` into a structured measurement record."""
    if "=" not in raw:
        raise ValueError(f"Invalid --record-e3 entry '{raw}'; expected 'feature=measured_mm[:nominal_mm]'.")
    feature, rhs = raw.split("=", 1)
    feature = feature.strip()
    if not feature:
        raise ValueError(f"Empty feature name in '{raw}'.")
    parts = rhs.split(":")
    if len(parts) > 2:
        raise ValueError(f"Too many ':' in '{raw}'; expected 'feature=measured_mm[:nominal_mm]'.")
    measured = float(parts[0].strip())
    nominal = float(parts[1].strip()) if len(parts) == 2 and parts[1].strip() else None
    return {
        "feature": feature,
        "measured_mm": round(measured, 4),
        "nominal_mm": round(nominal, 4) if nominal is not None else None,
        "delta_mm": round(measured - nominal, 4) if nominal is not None else None,
        "recorded_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
    }


def record_e3_measurements(
    project_dir: Path,
    entries: list[str],
    *,
    printer: str | None = None,
    material: str | None = None,
    notes: str | None = None,
) -> Path:
    """Record or update physical caliper measurements in `<project_dir>/design/caliper-e3.json`."""
    root = project_dir.resolve()
    target = root / "design" / "caliper-e3.json"
    target.parent.mkdir(parents=True, exist_ok=True)

    existing: dict[str, Any] = {}
    if target.is_file():
        try:
            existing = json.loads(target.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    meas_by_feature: dict[str, dict[str, Any]] = {}
    for item in existing.get("measurements", []):
        if isinstance(item, dict) and item.get("feature"):
            meas_by_feature[str(item["feature"])] = item

    for raw in entries:
        rec = _parse_e3_entry(raw)
        meas_by_feature[rec["feature"]] = rec

    payload: dict[str, Any] = {
        "schema": "fab-caliper-e3/v1",
        "evidence_level": "E3_measured",
        "project": root.name,
        "updated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "printer": printer if printer is not None else existing.get("printer"),
        "material": material if material is not None else existing.get("material"),
        "notes": notes if notes is not None else existing.get("notes"),
        "measurements": list(meas_by_feature.values()),
    }
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def _normalize_gate_result(raw: dict[str, Any], default_status: str = "PASS") -> tuple[str, list[str], list[str]]:
    """Extract normalized (status, errors, warnings) from varied gate output dicts."""
    raw_status = str(raw.get("status", "")).upper()
    errors: list[str] = []
    warnings: list[str] = []

    for key in ("errors", "failures", "failed_rules", "broken_links"):
        val = raw.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, dict):
                    rid = item.get("rule_id") or item.get("id") or ""
                    msg = item.get("message") or item.get("detail") or json.dumps(item, ensure_ascii=False)
                    errors.append(f"[{rid}] {msg}" if rid else str(msg))
                else:
                    errors.append(str(item))

    for key in ("warnings", "warned_rules"):
        val = raw.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, dict):
                    rid = item.get("rule_id") or item.get("id") or ""
                    msg = item.get("message") or item.get("detail") or json.dumps(item, ensure_ascii=False)
                    warnings.append(f"[{rid}] {msg}" if rid else str(msg))
                else:
                    warnings.append(str(item))

    for list_key in ("results", "checks"):
        results_list = raw.get(list_key)
        if isinstance(results_list, list):
            for r in results_list:
                if not isinstance(r, dict):
                    continue
                st = str(r.get("status", "")).upper()
                rid = r.get("rule_id") or r.get("rule") or r.get("id") or ""
                msg = r.get("message") or r.get("detail") or ""
                line = f"[{rid}] {msg}".strip() if rid else str(msg)
                if st == "FAIL" and line and line not in errors:
                    errors.append(line)
                elif st == "WARN" and line and line not in warnings:
                    warnings.append(line)

    if raw_status in ("FAIL", "ERROR", "FAIL_STATIC", "FAIL_STALE_ARTIFACT"):
        status = "FAIL"
    elif raw_status in ("WARN", "SKIPPED_NO_TOOLCHAIN"):
        status = "WARN"
    elif raw_status in ("PASS", "PASS_SIL_HOST", "OK"):
        status = "WARN" if warnings and not errors else "PASS"
    elif raw.get("passed") is False:
        status = "FAIL"
    elif raw.get("passed") is True:
        status = "WARN" if warnings else "PASS"
    else:
        status = "FAIL" if errors else ("WARN" if warnings else default_status)

    return status, errors, warnings


def run_fab_check(
    project_dir: Path,
    *,
    allow_supports: bool = False,
    print_orientations_path: Path | None = None,
    slice_estimate: bool = False,
    slice_material: str = "petg",
    slice_infill_pct: int = 15,
    slice_layer_height_mm: float = 0.2,
) -> dict[str, Any]:
    """Run all applicable deterministic gates across a hardware project workspace."""
    artifacts = discover_project_artifacts(project_dir)
    gates: dict[str, dict[str, Any]] = {}

    # 1. DFM Gate (3D STLs)
    stl_files: list[Path] = artifacts["stl_files"]
    if stl_files:
        ori_path = print_orientations_path or artifacts["print_orientations"]
        orientations: dict[str, tuple[float, float, float]] | None = None
        if ori_path is not None and ori_path.is_file():
            try:
                loaded = load_print_orientations(ori_path)
                if loaded:
                    orientations = loaded
            except Exception:
                orientations = None
        raw_dfm = run_dfm_gate(
            stl_files,
            allow_supports=allow_supports,
            print_orientations=orientations,
        )
        dfm_errors: list[str] = []
        dfm_warnings: list[str] = []
        if raw_dfm.get("open_edges", 0) > 0:
            dfm_errors.append(f"Watertightness violation: open_edges={raw_dfm['open_edges']}.")
        if raw_dfm.get("non_manifold_edges", 0) > 0:
            dfm_errors.append(f"Topology violation: non_manifold_edges={raw_dfm['non_manifold_edges']}.")
        if raw_dfm.get("winding_mismatches", 0) > 0:
            dfm_errors.append(f"Topology violation: winding_mismatches={raw_dfm['winding_mismatches']}.")
        if raw_dfm.get("all_outward_normals") is False:
            dfm_errors.append("Normal orientation violation: inverted inward-facing normals detected.")
        for hint in raw_dfm.get("mechanical_checklist_hints", []):
            h_str = str(hint)
            if "[FAIL]" in h_str:
                dfm_errors.append(h_str)
            elif "[WARN]" in h_str:
                dfm_warnings.append(h_str)
        st = "PASS" if raw_dfm.get("status") == "PASS" else "FAIL"
        if st == "PASS" and dfm_warnings:
            st = "WARN"
        dfm_hotspots: list[dict[str, Any]] = []
        for fobj in (raw_dfm.get("files") or []):
            if not isinstance(fobj, dict):
                continue
            fname = str(fobj.get("file") or "part")
            wt = fobj.get("wall_thickness") if isinstance(fobj.get("wall_thickness"), dict) else {}
            kept_pts: list[tuple[float, float, float]] = []
            for hs in (wt.get("hotspots") or []):
                if not isinstance(hs, dict):
                    continue
                xyz = hs.get("xyz_mm") or hs.get("point_mm")
                if not (isinstance(xyz, (list, tuple)) and len(xyz) == 3):
                    continue
                pt = (float(xyz[0]), float(xyz[1]), float(xyz[2]))
                # Spatial clustering: keep only distinct defect zones (>= 6.0 mm apart per part)
                if any(
                    ((pt[0] - q[0]) ** 2 + (pt[1] - q[1]) ** 2 + (pt[2] - q[2]) ** 2) < 36.0
                    for q in kept_pts
                ):
                    continue
                kept_pts.append(pt)
                t_mm = hs.get("thickness_mm")
                dfm_hotspots.append({
                    "file": fname,
                    "label": f"{fname}: 薄壁 {t_mm}mm" if t_mm is not None else f"{fname}: 薄壁",
                    "severity": str(hs.get("severity") or "fail").lower(),
                    "xyz_mm": [round(pt[0], 2), round(pt[1], 2), round(pt[2], 2)],
                    "detail": f"{fname} 法向壁厚 {t_mm} mm" if t_mm is not None else fname,
                })
                if len(kept_pts) >= 2:
                    break
        gates["dfm_gate"] = {
            "status": st,
            "errors": dfm_errors,
            "warnings": dfm_warnings,
            "stl_count": len(stl_files),
            "orientations_loaded": len(orientations) if orientations else 0,
            "hotspots": dfm_hotspots[:24],
        }

    # 1b. Stage 1 vs Stage 3 Silhouette IoU Gate (when design/massing-spec.json exists)
    massing_spec_path: Path | None = artifacts.get("massing_spec")
    if massing_spec_path is not None and stl_files:
        ms_data = json.loads(massing_spec_path.read_text(encoding="utf-8"))
        shell_stls = [p for p in stl_files if "shell" in p.stem.lower() or "body" in p.stem.lower()] or stl_files
        raw_sil = run_silhouette_gate(ms_data, shell_stls)
        st_sil, errs_sil, warns_sil = _normalize_gate_result(raw_sil)
        gates["silhouette_gate"] = {
            "status": st_sil,
            "errors": errs_sil,
            "warnings": warns_sil,
            "ious": raw_sil.get("ious", {}),
        }

    # 2. Mech Gate (mech-spec.json + STL kinematics + BOM cross-check)
    mech_spec_path: Path | None = artifacts["mech_spec"]
    if mech_spec_path is not None:
        mech_data = json.loads(mech_spec_path.read_text(encoding="utf-8"))
        track_str = str(mech_data.get("track") or "").lower().strip()
        mech_str = str(mech_data.get("mechanism") or "").lower().strip()
        is_declared_static = (
            mech_str in ("none", "static", "static_enclosure")
            or track_str.startswith("fdm_static")
            or track_str in ("static", "static_enclosure")
        )
        has_motion = bool(
            mech_data.get("actuators")
            or mech_data.get("gear_pairs")
            or mech_data.get("linkages")
            or (isinstance(mech_data.get("kinematics"), dict) and mech_data["kinematics"].get("joints"))
        )
        if is_declared_static and not has_motion:
            gates["mech_gate"] = {
                "status": "PASS",
                "errors": [],
                "warnings": [],
                "bom_checked": artifacts["bom_csv"] is not None,
                "stl_dir_checked": artifacts["stl_dir"] is not None,
                "static_enclosure": True,
                "note": "Static non-motorized enclosure declared; motorized actuator/torque/kinematics checks skipped.",
            }
        else:
            raw_mech = check_mech_spec(
                mech_data,
                stl_dir=artifacts["stl_dir"],
                bom_path=artifacts["bom_csv"],
            )
            st, errs, warns = _normalize_gate_result(raw_mech)
            gates["mech_gate"] = {
                "status": st,
                "errors": errs,
                "warnings": warns,
                "bom_checked": artifacts["bom_csv"] is not None,
                "stl_dir_checked": artifacts["stl_dir"] is not None,
            }

    # 3. Assembly Gate (assembly-spec.json)
    if artifacts["assembly_spec"] is not None:
        asm_data = json.loads(artifacts["assembly_spec"].read_text(encoding="utf-8"))
        raw_asm = run_assembly_gate(asm_data)
        st, errs, warns = _normalize_gate_result(raw_asm)
        gates["assembly_gate"] = {
            "status": st,
            "errors": errs,
            "warnings": warns,
        }

    # 4. COTS 3D Real-Mesh & Primitive Volume Clearance Gate (cockpit-manifest.json)
    cockpit_manifest: Path | None = artifacts["cockpit_manifest"]
    if cockpit_manifest is not None and _manifest_has_context_volumes(cockpit_manifest):
        raw_cots = run_cots_clearance_gate(cockpit_manifest)
        st, errs, warns = _normalize_gate_result(raw_cots)
        cots_hotspots: list[dict[str, Any]] = []
        for chk in (raw_cots.get("checks") or []):
            if isinstance(chk, dict) and str(chk.get("status", "")).upper() in ("FAIL", "WARN"):
                xyz = chk.get("hit_xyz_mm") or chk.get("xyz_mm")
                if xyz:
                    cots_hotspots.append({
                        "id": str(chk.get("id") or "COTS"),
                        "label": str(chk.get("port_id") or chk.get("id") or "接口干涉"),
                        "severity": str(chk.get("status") or "fail").lower(),
                        "xyz_mm": xyz,
                        "detail": str(chk.get("detail") or chk.get("blocking_part") or ""),
                    })
        gates["cots_clearance_gate"] = {
            "status": st,
            "errors": errs,
            "warnings": warns,
            "hotspots": cots_hotspots[:16],
        }

    # 4b. COTS M2 Boss Contact, E3 Bore & Grove HY2.0-4P Connector Keepout Gate
    cots_mount_spec_path: Path | None = artifacts.get("cots_mount_spec")
    ck_json_for_mount: dict[str, Any] | None = None
    if cockpit_manifest is not None:
        try:
            ck_json_for_mount = json.loads(cockpit_manifest.read_text(encoding="utf-8"))
        except Exception:
            ck_json_for_mount = None
    if cots_mount_spec_path is not None:
        cm_data = json.loads(cots_mount_spec_path.read_text(encoding="utf-8"))
        raw_cm = check_cots_mount_spec(
            cm_data,
            cockpit_manifest=ck_json_for_mount,
            bom_csv_path=artifacts.get("bom_csv"),
        )
        st_cm, errs_cm, warns_cm = _normalize_gate_result(raw_cm)
        gates["cots_mount_gate"] = {
            "status": st_cm,
            "errors": errs_cm,
            "warnings": warns_cm,
            "modules_checked": raw_cm.get("modules_checked", 0),
        }
    elif ck_json_for_mount is not None:
        adv = audit_cockpit_for_missing_mount_spec(ck_json_for_mount)
        if adv is not None:
            gates["cots_mount_gate"] = {
                "status": adv["status"],
                "errors": adv["errors"],
                "warnings": adv["warnings"],
                "modules_checked": 0,
                "detected_models": adv.get("detected_models", []),
            }

    # 5. Budget Gate (only when explicit budget-spec.json is present)
    if artifacts["budget_spec"] is not None:
        raw_bud = run_budget_gate(project_dir)
        st, errs, warns = _normalize_gate_result(raw_bud)
        gates["budget_gate"] = {
            "status": st,
            "errors": errs,
            "warnings": warns,
        }

    # 6. Firmware Gate (firmware/ + mech-spec + pinmap cross-check)
    if artifacts["firmware_dir"] is not None:
        raw_fw = run_firmware_gate(
            project_dir,
            mech_spec_path=mech_spec_path,
            pinmap_path=artifacts["pinmap"] or artifacts["wiring_manifest"],
        )
        st, errs, warns = _normalize_gate_result(raw_fw)
        sc = raw_fw.get("static_checks") or {}
        mc = raw_fw.get("mech_consistency") or {}
        pc = raw_fw.get("pinmap_consistency") or {}
        for e in sc.get("errors", []) + mc.get("errors", []):
            if e not in errs:
                errs.append(e)
        for w in sc.get("warnings", []) + mc.get("warnings", []) + pc.get("warnings", []):
            if w not in warns:
                warns.append(w)
        comp_st = str(raw_fw.get("compile_status") or "").upper()
        if comp_st in ("FAIL", "FAIL_STALE_ARTIFACT"):
            compiler = raw_fw.get("compiler_used") or "mcu_compiler"
            tail = str(raw_fw.get("compile_log_tail") or "").strip()
            snippet = " ".join(tail.splitlines()[-3:])[-220:] if tail else "no compiler output captured"
            msg = f"[FW-COMPILE] {compiler} compile_status={comp_st}: {snippet}"
            if msg not in errs:
                errs.append(msg)
        sil_res = raw_fw.get("host_sil_tests") or {}
        sil_st = str(sil_res.get("status") or "").upper()
        if sil_st in ("FAIL", "COMPILE_FAIL", "TIMEOUT"):
            tfile = sil_res.get("test_file") or "host_test"
            stail = str(sil_res.get("output_tail") or "").strip()
            ssnippet = " ".join(stail.splitlines()[-2:])[-200:] if stail else sil_st
            msg = f"[FW-SIL] {tfile} status={sil_st}: {ssnippet}"
            if msg not in errs:
                errs.append(msg)
        if errs:
            st = "FAIL"
        elif st == "FAIL":
            errs.append(f"[FW-GATE] firmware_gate failed (raw_status={raw_fw.get('status')}).")
        elif warns and st == "PASS":
            st = "WARN"
        gates["firmware_gate"] = {
            "status": st,
            "raw_status": raw_fw.get("status"),
            "compile_status": raw_fw.get("compile_status"),
            "errors": errs,
            "warnings": warns,
            "source_count": raw_fw.get("source_count", 0),
        }

    # 7. Pinmap Gate
    if artifacts["pinmap"] is not None:
        raw_pm = evaluate_pinmap(
            artifacts["pinmap"],
            wiring_path=artifacts["wiring_manifest"],
            firmware_paths=artifacts["firmware_sources"] or None,
            cockpit_path=artifacts["cockpit_manifest"],
        )
        st, errs, warns = _normalize_gate_result(raw_pm)
        gates["pinmap_gate"] = {
            "status": st,
            "errors": errs,
            "warnings": warns,
        }

    # 8. Wiring Gate
    if artifacts["wiring_manifest"] is not None:
        wm_data = json.loads(artifacts["wiring_manifest"].read_text(encoding="utf-8"))
        raw_wm = evaluate_wiring_manifest(wm_data)
        st, errs, warns = _normalize_gate_result(raw_wm)
        gates["wiring_gate"] = {
            "status": st,
            "errors": errs,
            "warnings": warns,
        }

    # 9. Laser Gate
    if artifacts["laser_spec"] is not None:
        ls_data = json.loads(artifacts["laser_spec"].read_text(encoding="utf-8"))
        raw_ls = check_laser_spec(ls_data)
        st, errs, warns = _normalize_gate_result(raw_ls)
        gates["laser_gate"] = {
            "status": st,
            "errors": errs,
            "warnings": warns,
        }

    # 10. Domain-Pack Spec Gates (power, iot, audio, optics, thermal, outdoor, cnc)
    domain_fn_map = {name: fn for name, _fname, fn in DOMAIN_SPEC_GATES}
    for gate_name, spec_path in artifacts["domain_specs"].items():
        spec_data = json.loads(spec_path.read_text(encoding="utf-8"))
        raw_dom = domain_fn_map[gate_name](spec_data)
        st, errs, warns = _normalize_gate_result(raw_dom)
        gates[gate_name] = {
            "status": st,
            "errors": errs,
            "warnings": warns,
            "spec_file": spec_path.name,
        }

    # 11. Cockpit & Package Link Gates
    if artifacts["cockpit_html"] is not None:
        raw_ck = audit_cockpit_html(artifacts["cockpit_html"])
        st, errs, warns = _normalize_gate_result(raw_ck)
        gates["cockpit_gate"] = {
            "status": st,
            "errors": errs,
            "warnings": warns,
        }
        raw_pkg = check_html_links(artifacts["cockpit_html"])
        st_p, errs_p, warns_p = _normalize_gate_result(raw_pkg)
        gates["package_gate"] = {
            "status": st_p,
            "errors": errs_p,
            "warnings": warns_p,
        }

    # 11b. UAV Gate (auto-triggered when design/uav-spec.json exists)
    if artifacts["uav_spec"] is not None:
        uav_data = json.loads(artifacts["uav_spec"].read_text(encoding="utf-8"))
        uav_errors: list[str] = []
        uav_warnings: list[str] = []
        _pm, p_fail, p_warn = check_uav_physics_spec(uav_data)
        uav_errors.extend(p_fail)
        uav_warnings.extend(p_warn)
        frame_stl_name = uav_data.get("frame_stl")
        if frame_stl_name and artifacts["stl_dir"] is not None:
            cand_stl = artifacts["stl_dir"] / str(frame_stl_name)
            if cand_stl.is_file() and uav_data.get("motors_xy_mm"):
                geom = check_stl_uav_geometry(
                    cand_stl,
                    motors_xy=[tuple(m) for m in uav_data["motors_xy_mm"]],
                    prop_diameter_mm=float(uav_data.get("prop_diameter_mm", 40.0)),
                    prop_z_mm=float(uav_data.get("prop_z_mm", 28.0)),
                    guard_z_band=tuple(uav_data["guard_z_band_mm"]) if "guard_z_band_mm" in uav_data else None,
                )
                uav_errors.extend(geom.get("failures", []))
                uav_warnings.extend(geom.get("warnings", []))
        if artifacts["bom_csv"] is not None:
            b_fail, b_warn = check_uav_bom_csv(artifacts["bom_csv"])
            uav_errors.extend(b_fail)
            uav_warnings.extend(b_warn)
        if artifacts["bf_dump"] is not None:
            _bfm, bf_fail, bf_warn = check_betaflight_dump(artifacts["bf_dump"])
            uav_errors.extend(bf_fail)
            uav_warnings.extend(bf_warn)
        gates["uav_gate"] = {
            "status": "FAIL" if uav_errors else ("WARN" if uav_warnings else "PASS"),
            "errors": uav_errors,
            "warnings": uav_warnings,
        }

    # 11c. Visual QA Gate (auto-runs when cockpit HTML or STL exports exist)
    if artifacts["cockpit_html"] is not None or stl_files:
        raw_vis = run_visual_gate(project_dir)
        vis_st_raw = str(raw_vis.get("status", "PASS")).upper()
        vis_errors: list[str] = []
        vis_warnings: list[str] = []
        for k, v in (raw_vis.get("shots") or {}).items():
            sst = str(v.get("status", "")).upper()
            if sst.startswith("FAIL"):
                vis_errors.append(f"Visual shot '{k}' failed ({sst}).")
            elif sst == "SKIPPED_NO_RENDERER":
                vis_warnings.append(f"Visual shot '{k}' skipped (no local SVG rasterizer).")
        ca = raw_vis.get("cockpit_audit") or {}
        if ca.get("has_nan_svg_bug"):
            vis_errors.append("Cockpit HTML contains NaN SVG attribute bug.")
        if ca.get("has_kinematics") and not ca.get("has_hud_stack_layout", True):
            vis_warnings.append("Cockpit embeds KINEMATICS without .hud-stack non-overlap layout.")
        if vis_st_raw == "FAIL" and not vis_errors:
            vis_errors.append("Visual gate reported FAIL (missing required visual artifact).")
        vis_status = "FAIL" if vis_errors else ("WARN" if vis_warnings else "PASS")
        gates["visual_gate"] = {
            "status": vis_status,
            "raw_status": vis_st_raw,
            "errors": vis_errors,
            "warnings": vis_warnings,
        }

    # 12. KiCad PCB DRC & Schematic ERC Gate (strictly read-only: refill_zones=False)
    kicad_pcbs: list[Path] = artifacts["kicad_pcbs"]
    kicad_schs: list[Path] = artifacts["kicad_schs"]
    if kicad_pcbs or kicad_schs:
        kc_errors: list[str] = []
        kc_warnings: list[str] = []
        kc_files: list[dict[str, Any]] = []
        for pcb_path in kicad_pcbs:
            raw_pcb = run_kicad_gate(pcb_path, refill_zones=False)
            st_pcb = str(raw_pcb.get("status", "")).upper()
            kc_files.append({
                "file": pcb_path.name,
                "type": "pcb",
                "status": st_pcb,
                "errors": int(raw_pcb.get("errors", 0) or 0),
                "unconnected": int(raw_pcb.get("unconnected", 0) or 0),
                "drill_hazards": int(raw_pcb.get("drill_hazards", 0) or 0),
            })
            if st_pcb == "FAIL":
                if raw_pcb.get("error"):
                    kc_errors.append(f"{pcb_path.name}: {raw_pcb['error']}")
                else:
                    detail_parts: list[str] = []
                    for k in ("errors", "unconnected", "drill_hazards"):
                        v = int(raw_pcb.get(k, 0) or 0)
                        if v > 0:
                            detail_parts.append(f"{k}={v}")
                    ta = raw_pcb.get("trace_angles")
                    if isinstance(ta, dict) and str(ta.get("status", "")).upper() == "FAIL":
                        detail_parts.append(
                            f"trace_angles(non45={ta.get('non_45_count', 0)},zigzags={ta.get('staircase_zigzags', 0)})"
                        )
                    bp = raw_pcb.get("bom_footprint_parity")
                    bp_mismatches = bp.get("mismatches") if isinstance(bp, dict) else []
                    if bp_mismatches:
                        for mm in bp_mismatches:
                            kc_errors.append(f"{pcb_path.name}: {mm}")
                    else:
                        suffix = f" ({', '.join(detail_parts)})" if detail_parts else ""
                        kc_errors.append(f"{pcb_path.name}: PCB DRC failed{suffix}.")
            elif st_pcb == "SKIPPED_NO_KICAD":
                kc_warnings.append(f"{pcb_path.name}: kicad-cli not installed; PCB DRC skipped.")
            if int(raw_pcb.get("silk_overlaps", 0) or 0) > 0:
                kc_warnings.append(f"{pcb_path.name}: silk_overlaps={raw_pcb['silk_overlaps']}")
            if int(raw_pcb.get("silk_over_copper", 0) or 0) > 0:
                kc_warnings.append(f"{pcb_path.name}: silk_over_copper={raw_pcb['silk_over_copper']}")

        for sch_path in kicad_schs:
            raw_sch = run_schematic_gate(sch_path)
            st_sch = str(raw_sch.get("status", "")).upper()
            kc_files.append({
                "file": sch_path.name,
                "type": "sch",
                "status": st_sch,
                "errors": int(raw_sch.get("errors", 0) or 0),
                "warnings": int(raw_sch.get("warnings", 0) or 0),
            })
            if st_sch == "FAIL":
                if raw_sch.get("error"):
                    kc_errors.append(f"{sch_path.name}: {raw_sch['error']}")
                else:
                    kc_errors.append(
                        f"{sch_path.name}: Schematic ERC failed (errors={int(raw_sch.get('errors', 0) or 0)})."
                    )
            elif st_sch == "SKIPPED_NO_KICAD":
                kc_warnings.append(f"{sch_path.name}: kicad-cli not installed; schematic ERC skipped.")
            elif int(raw_sch.get("warnings", 0) or 0) > 0:
                kc_warnings.append(f"{sch_path.name}: Schematic ERC warnings={raw_sch['warnings']}")

        kc_status = "FAIL" if kc_errors else ("WARN" if kc_warnings else "PASS")
        gates["kicad_gate"] = {
            "status": kc_status,
            "errors": kc_errors,
            "warnings": kc_warnings,
            "pcb_count": len(kicad_pcbs),
            "sch_count": len(kicad_schs),
            "files": kc_files,
        }

    # Optional Slicer CLI / E2 geometry fallback estimation
    slice_estimates: dict[str, Any] | None = None
    if slice_estimate and stl_files:
        probe = probe_slicer_cli()
        bridge = SlicerBridge(binary=probe.binary, flavor=probe.flavor)
        parts_est: list[dict[str, Any]] = []
        for stl_path in stl_files:
            sr = bridge.slice_estimate(
                stl_path,
                material=slice_material,
                layer_height_mm=slice_layer_height_mm,
                infill_pct=slice_infill_pct,
                allow_geometry_fallback=True,
            )
            m = sr.metrics
            parts_est.append({
                "file": stl_path.name,
                "source": sr.source,
                "filament_g": round(float(m.filament_used_g or 0.0), 2),
                "time_sec": int(m.estimated_time_sec or 0),
                "time_str": m.estimated_time_str or "n/a",
                "layer_count": int(m.layer_count or 0),
                "support_detected": bool(m.support_detected),
            })
        total_filament_g = round(sum(p["filament_g"] for p in parts_est), 2)
        total_time_sec = sum(p["time_sec"] for p in parts_est)
        hrs, rem = divmod(total_time_sec, 3600)
        mins = rem // 60
        total_time_str = f"{hrs}h {mins}m" if hrs > 0 else f"{mins}m"
        sources = {p["source"] for p in parts_est}
        agg_source = next(iter(sources)) if len(sources) == 1 else "mixed"
        slice_estimates = {
            "source": agg_source,
            "slicer_flavor": probe.flavor,
            "material": slice_material,
            "infill_pct": slice_infill_pct,
            "layer_height_mm": slice_layer_height_mm,
            "total_filament_g": total_filament_g,
            "total_time_sec": total_time_sec,
            "total_time_str": total_time_str,
            "parts": parts_est,
        }

    # Overall aggregation
    passed = sum(1 for g in gates.values() if g["status"] == "PASS")
    warned = sum(1 for g in gates.values() if g["status"] == "WARN")
    failed = sum(1 for g in gates.values() if g["status"] == "FAIL")
    total_errors = sum(len(g["errors"]) for g in gates.values())
    total_warnings = sum(len(g["warnings"]) for g in gates.values())

    if not gates:
        overall = "EMPTY"
    elif failed > 0:
        overall = "FAIL"
    elif warned > 0:
        overall = "WARN"
    else:
        overall = "PASS"

    # Honest E2_calc vs E3_measured evidence determination
    e3_count = 0
    caliper_path: Path | None = artifacts["caliper_e3"]
    if caliper_path is not None and caliper_path.is_file():
        try:
            e3_data = json.loads(caliper_path.read_text(encoding="utf-8"))
            meas = e3_data.get("measurements")
            if isinstance(meas, list):
                e3_count = len([m for m in meas if isinstance(m, dict) and m.get("measured_mm") is not None])
        except Exception:
            e3_count = 0

    evidence_level = "E3_measured" if (e3_count > 0 and overall != "FAIL") else "E2_calc"

    result: dict[str, Any] = {
        "schema": "fab-check-report/v1",
        "project_dir": artifacts["project_dir"],
        "overall_status": overall,
        "evidence_level": evidence_level,
        "e3_measurements_count": e3_count,
        "summary": {
            "gates_run": len(gates),
            "gates_passed": passed,
            "gates_warned": warned,
            "gates_failed": failed,
            "total_errors": total_errors,
            "total_warnings": total_warnings,
        },
        "gates": gates,
    }
    if slice_estimates is not None:
        result["slice_estimates"] = slice_estimates
    return result


def render_markdown_report(report: dict[str, Any]) -> str:
    """Render a compact Markdown verification table suitable for PRs or Cockpit docs."""
    s = report["summary"]
    lines = [
        f"# Fab Check Report — {report['overall_status']} (`{report['evidence_level']}`)",
        "",
        f"- **Project**: `{report['project_dir']}`",
        f"- **Gates Run**: {s['gates_run']} ({s['gates_passed']} PASS / {s['gates_warned']} WARN / {s['gates_failed']} FAIL)",
        f"- **E3 Measurements**: {report['e3_measurements_count']}",
        "",
        "| Gate | Status | Errors | Warnings |",
        "|---|---|---:|---:|",
    ]
    for name, g in report["gates"].items():
        lines.append(f"| `{name}` | **{g['status']}** | {len(g['errors'])} | {len(g['warnings'])} |")

    se = report.get("slice_estimates")
    if isinstance(se, dict) and se.get("parts"):
        lines.append("")
        lines.append(
            f"## Slice Estimates (`{se['source']}` · {str(se['material']).upper()} · "
            f"{se['infill_pct']}% infill · {se['layer_height_mm']}mm)"
        )
        lines.append("")
        lines.append("| Part | Filament (g) | Est. Time | Layers | Source |")
        lines.append("|---|---:|---|---:|---|")
        for p in se["parts"]:
            lines.append(
                f"| `{p['file']}` | {p['filament_g']:.2f} | {p['time_str']} | {p['layer_count']} | `{p['source']}` |"
            )
        lines.append(
            f"| **Total** | **{se['total_filament_g']:.2f}** | **{se['total_time_str']}** | — | `{se['source']}` |"
        )

    issues: list[str] = []
    for name, g in report["gates"].items():
        for e in g["errors"]:
            issues.append(f"- **[FAIL] `{name}`**: {e}")
        for w in g["warnings"]:
            issues.append(f"- **[WARN] `{name}`**: {w}")
    if issues:
        lines.append("")
        lines.append("## Findings")
        lines.extend(issues)
    return "\n".join(lines) + "\n"


def _print_human_report(report: dict[str, Any]) -> None:
    s = report["summary"]
    print(
        f"=== Fab Check: {report['overall_status']} "
        f"[{report['evidence_level']}] "
        f"({s['gates_passed']} PASS, {s['gates_warned']} WARN, {s['gates_failed']} FAIL / {s['gates_run']} gates) ==="
    )
    for name, g in report["gates"].items():
        tag = f"[{g['status']}]"
        print(f"  {tag:6s} {name} (errors={len(g['errors'])}, warnings={len(g['warnings'])})")
        for e in g["errors"][:5]:
            print(f"         ✗ {e}")
        for w in g["warnings"][:5]:
            print(f"         ! {w}")
    se = report.get("slice_estimates")
    if isinstance(se, dict):
        print(
            f"  [SLICE] {se['total_filament_g']:.2f}g, {se['total_time_str']} "
            f"({se['source']}, {se['material']}, {se['infill_pct']}% infill, {len(se.get('parts', []))} parts)"
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Unified Cross-Domain Hardware Verification Gate Orchestrator & E3 Caliper Writeback"
    )
    parser.add_argument("project_dir", help="Path to hardware project workspace directory")
    parser.add_argument("--allow-supports", action="store_true", help="Pass --allow-supports to dfm_gate")
    parser.add_argument("--print-orientations", default=None, help="Explicit JSON file for dfm_gate print orientations")
    parser.add_argument("--slice-estimate", action="store_true", help="Estimate per-STL filament weight & print time via slicer_cli")
    parser.add_argument("--slice-material", default="petg", help="Material for --slice-estimate (default: petg)")
    parser.add_argument("--slice-infill", type=int, default=15, help="Infill percentage for --slice-estimate (default: 15)")
    parser.add_argument("--slice-layer-height", type=float, default=0.2, help="Layer height in mm for --slice-estimate (default: 0.2)")
    parser.add_argument("--out", default=None, help="Optional output path for fab-check-report.json")
    parser.add_argument("--md-out", default=None, help="Optional output path for Markdown summary report")
    parser.add_argument("--json", action="store_true", help="Print JSON report to stdout")
    parser.add_argument(
        "--record-e3",
        action="append",
        default=[],
        help="Record caliper measurement 'feature=measured_mm[:nominal_mm]' into design/caliper-e3.json (repeatable)",
    )
    parser.add_argument("--e3-printer", default=None, help="Printer model for --record-e3 metadata")
    parser.add_argument("--e3-material", default=None, help="Filament/material for --record-e3 metadata")
    parser.add_argument("--e3-notes", default=None, help="Free-text notes for --record-e3 metadata")
    args = parser.parse_args()

    proj = Path(args.project_dir)
    if not proj.is_dir():
        print(f"Error: project_dir '{proj}' does not exist or is not a directory.", file=sys.stderr)
        return 2

    if args.record_e3:
        cal_path = record_e3_measurements(
            proj,
            args.record_e3,
            printer=args.e3_printer,
            material=args.e3_material,
            notes=args.e3_notes,
        )
        if not args.json:
            print(f"Recorded {len(args.record_e3)} E3 measurement(s) -> {cal_path}")

    report = run_fab_check(
        proj,
        allow_supports=args.allow_supports,
        print_orientations_path=Path(args.print_orientations) if args.print_orientations else None,
        slice_estimate=args.slice_estimate,
        slice_material=args.slice_material,
        slice_infill_pct=args.slice_infill,
        slice_layer_height_mm=args.slice_layer_height,
    )

    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.md_out:
        md_p = Path(args.md_out)
        md_p.parent.mkdir(parents=True, exist_ok=True)
        md_p.write_text(render_markdown_report(report), encoding="utf-8")

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_human_report(report)

    return 0 if report["overall_status"] in ("PASS", "WARN") else 1


if __name__ == "__main__":
    raise SystemExit(main())
