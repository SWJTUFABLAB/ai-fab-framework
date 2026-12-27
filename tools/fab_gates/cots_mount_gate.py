#!/usr/bin/env python3
"""Deterministic COTS M2 Mounting Boss, PCB Contact & Grove HY2.0-4P Connector Keepout Gate.

Bridges `tools/fab_cad/cots_mount_boss.py` into `tools/fab_gates/fab_check.py` so every
Seeed Grove / XIAO project is automatically audited for:
  - COTS-M2-BORE-01           : Metal M2 self-tap bore in [1.75, 1.95] mm (E3 Bambu A1 default 1.85 mm);
                                nylon M2 direct self-tap is rejected.
  - COTS-M2-FLOOR-01          : Blind M2 bore leaves >= 1.0 mm remaining enclosure wall/floor.
  - COTS-M2-CONTACT-01        : Boss tips sit flush & coaxial on COTS PCB mounting ears
                                (normal gap <= 0.25 mm, radial offset <= 0.25 mm; catches
                                floating PCBs and 90-degree rotated Grove 20x20 ears).
  - COTS-CONN-KEEPOUT-01      : Grove HY2.0-4P (or vertical) connector has >= 18.0 mm plug & bend
                                clearance OR a >= 10x14 mm pass-through window.
  - COTS-M2-BLIND-NUT-01      : On-board `smd_blind_nut` modules (e.g. Round Display for XIAO) forbid
                                `m2_self_tap` bosses and cap `screw_engagement_mm <= max_screw_depth_mm`.
  - COTS-SHIELD-CANTILEVER-01 : `grove-shield-xiao` includes physical under-support for the 21.1 mm
                                unsupported XIAO cantilevered end.
  - COTS-MOUNT-SPEC-01        : Advisory WARN if `cockpit-manifest.json` uses Grove / XIAO Shield
                                modules without a `design/cots-mount-spec.json` verification record.
  - COTS-FASTENER-01          : Forbids 90-deg countersunk screws on bare COTS PCB holes (use pan/flat
                                washer heads) and audits fastener size/head-type parity against
                                `bom.csv` and `cockpit-manifest.json`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import numpy as np

from tools.fab_cad.cots_mount_boss import (
    build_cots_mount_bosses,
    load_cots_mounting_holes,
    verify_boss_floor_thickness,
    verify_boss_pcb_contact,
    verify_connector_keepout,
)
from tools.fab_cad.functional_islands import compose_transform_4x4

COTS_CATALOG_DIR = REPO_ROOT / "catalog" / "seeed-cots"

_GROVE_MODEL_PREFIXES = ("grove-",)


def _is_grove_or_shield(slug: str) -> bool:
    s = slug.strip().lower()
    return s == "grove-shield-xiao" or any(s.startswith(p) for p in _GROVE_MODEL_PREFIXES)


def _resolve_cots_yaml(cots_id: str) -> Path | None:
    cand = COTS_CATALOG_DIR / f"{cots_id}.yaml"
    if cand.is_file():
        return cand
    return None


_COUNTERSUNK_RE = re.compile(r"(countersunk|countersink|csunk|沉头)", re.IGNORECASE)
_FASTENER_SIZE_RE = re.compile(r"m(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+(?:\.\d+)?)", re.IGNORECASE)


def _norm_fastener_token(dia: str, length: str) -> str:
    d_f = float(dia)
    l_f = float(length)
    d_s = str(int(d_f)) if d_f.is_integer() else f"{d_f:g}"
    l_s = str(int(l_f)) if l_f.is_integer() else f"{l_f:g}"
    return f"m{d_s}x{l_s}"


def check_cots_mount_spec(
    spec: dict[str, Any],
    *,
    cockpit_manifest: dict[str, Any] | None = None,
    bom_csv_path: Path | None = None,
) -> dict[str, Any]:
    """Evaluate a declarative `design/cots-mount-spec.json` against all COTS M2 & connector hard gates."""
    errors: list[str] = []
    warnings: list[str] = []
    checks: list[dict[str, Any]] = []

    modules = spec.get("modules") or []
    if not isinstance(modules, list):
        errors.append("[COTS-MOUNT-SCHEMA] 'modules' must be a list.")
        return {"status": "FAIL", "errors": errors, "warnings": warnings, "checks": checks}

    for idx, mod in enumerate(modules):
        if not isinstance(mod, dict):
            continue
        inst_id = str(mod.get("instance_id") or mod.get("id") or f"module_{idx+1}")
        cots_id = str(mod.get("cots_id") or "")
        mode = str(mod.get("mode") or "m2_self_tap").strip()
        screw_mat = str(mod.get("screw_material") or "metal").strip().lower()
        yaml_path = _resolve_cots_yaml(cots_id) if cots_id else None
        yaml_info: dict[str, Any] = {}
        if yaml_path is not None:
            try:
                yaml_info = load_cots_mounting_holes(yaml_path)
            except Exception:
                yaml_info = {}

        # 0. COTS-M2-BLIND-NUT-01: Board-mounted SMD blind nut (e.g. M2*3.5*1.2 on Round Display)
        mtype = str(mod.get("mounting_type") or yaml_info.get("mounting_type") or "through_hole").strip().lower()
        max_depth = mod.get("max_screw_depth_mm")
        if max_depth is None:
            max_depth = yaml_info.get("max_screw_depth_mm")
        if mtype == "smd_blind_nut":
            bn_fail = False
            if mode == "m2_self_tap":
                msg = (
                    f"[COTS-M2-BLIND-NUT-01] {inst_id}: '{cots_id}' uses on-board smd_blind_nut M2 copper nuts; "
                    "do NOT use m2_self_tap bosses — use enclosure through-clearance holes + M2 machine screws."
                )
                errors.append(msg)
                checks.append({"rule_id": "COTS-M2-BLIND-NUT-01", "instance_id": inst_id, "status": "FAIL", "detail": msg})
                bn_fail = True
            eng = mod.get("screw_engagement_mm")
            if max_depth is not None and eng is not None and float(eng) > float(max_depth) + 1e-6:
                msg = (
                    f"[COTS-M2-BLIND-NUT-01] {inst_id}: screw_engagement_mm={float(eng):.2f} mm exceeds "
                    f"smd_blind_nut max_screw_depth_mm={float(max_depth):.2f} mm (risk of cracking front display glass)."
                )
                errors.append(msg)
                checks.append({"rule_id": "COTS-M2-BLIND-NUT-01", "instance_id": inst_id, "status": "FAIL", "detail": msg})
                bn_fail = True
            if not bn_fail:
                checks.append({
                    "rule_id": "COTS-M2-BLIND-NUT-01",
                    "instance_id": inst_id,
                    "status": "PASS",
                    "detail": f"smd_blind_nut mode={mode}, engagement={eng} <= max_depth={max_depth} mm",
                })

        # 0b. COTS-RETENTION-01: Slide-slot / non-screw modules must declare axial retainer
        mode_low = mode.lower()
        is_slide_slot = mode_low in ("slide_slot", "slide_slot_with_retainer", "slot")
        if is_slide_slot:
            retainer_part = str(mod.get("retainer_part") or "").strip()
            pos_ret = mod.get("positive_retention")
            has_pos_ret = (isinstance(pos_ret, bool) and pos_ret) or (isinstance(pos_ret, str) and bool(pos_ret.strip()))
            if not retainer_part and not has_pos_ret:
                msg = (
                    f"[COTS-RETENTION-01] {inst_id}: mode='{mode}' relies on an open slide slot without "
                    "declaring `retainer_part` (axial stop/retainer STL) or `positive_retention`; module can slide out when inverted or shaken."
                )
                errors.append(msg)
                checks.append({"rule_id": "COTS-RETENTION-01", "instance_id": inst_id, "status": "FAIL", "detail": msg})
            elif retainer_part and isinstance(cockpit_manifest, dict):
                manifest_parts = cockpit_manifest.get("parts") or []
                want = retainer_part.lower()
                matched_part = None
                for mp in manifest_parts:
                    if not isinstance(mp, dict):
                        continue
                    mp_id = str(mp.get("id") or "").strip().lower()
                    mp_name = str(mp.get("name") or "").strip().lower()
                    mp_stl = Path(str(mp.get("stl") or "")).name.lower() if mp.get("stl") else ""
                    mp_stem = Path(mp_stl).stem.lower() if mp_stl else ""
                    if want in (mp_id, mp_name, mp_stl, mp_stem):
                        matched_part = mp
                        break
                if matched_part is None:
                    msg = (
                        f"[COTS-RETENTION-01] {inst_id}: declared retainer_part='{retainer_part}' was not found "
                        "in cockpit-manifest.json parts[]."
                    )
                    errors.append(msg)
                    checks.append({"rule_id": "COTS-RETENTION-01", "instance_id": inst_id, "status": "FAIL", "detail": msg})
                else:
                    checks.append({
                        "rule_id": "COTS-RETENTION-01",
                        "instance_id": inst_id,
                        "status": "PASS",
                        "detail": f"slide_slot axial retainer '{retainer_part}' verified in cockpit parts",
                    })
            else:
                checks.append({
                    "rule_id": "COTS-RETENTION-01",
                    "instance_id": inst_id,
                    "status": "PASS",
                    "detail": f"slide_slot retention declared ({retainer_part or pos_ret})",
                })

            # Optional quantitative clamping-gap & front-support check for slide_slot modules
            raw_gap = mod.get("clamping_gap_mm", mod.get("axial_play_mm"))
            if raw_gap is not None:
                gap_val = float(raw_gap)
                max_gap = float(mod.get("max_clamping_gap_mm", 1.0))
                if gap_val > max_gap + 1e-6:
                    msg = (
                        f"[COTS-RETENTION-01] {inst_id}: slide_slot clamping_gap_mm={gap_val:.2f} mm exceeds "
                        f"limit {max_gap:.2f} mm; add cover clamping ribs or inner retention stops to prevent PCB rattle."
                    )
                    errors.append(msg)
                    checks.append({"rule_id": "COTS-RETENTION-01", "instance_id": inst_id, "status": "FAIL", "detail": msg})
                else:
                    checks.append({
                        "rule_id": "COTS-RETENTION-01",
                        "instance_id": inst_id,
                        "status": "PASS",
                        "detail": f"slide_slot clamping_gap_mm={gap_val:.2f} mm <= {max_gap:.2f} mm",
                    })
            if mod.get("has_front_support") is False:
                msg = (
                    f"[COTS-RETENTION-01] {inst_id}: slide_slot declares has_front_support=false; "
                    "add front/bottom support ledges or inter-LED bridges so the strip cannot sag or fall through the window."
                )
                errors.append(msg)
                checks.append({"rule_id": "COTS-RETENTION-01", "instance_id": inst_id, "status": "FAIL", "detail": msg})

        # 1. COTS-M2-BORE-01: E3 Bambu A1 metal M2 self-tap bore & nylon ban
        if mode == "m2_self_tap":
            if screw_mat == "nylon":
                msg = (
                    f"[COTS-M2-BORE-01] {inst_id}: nylon M2 screws cannot self-tap into PLA bosses; "
                    "use metal flat-head M2 screws (Ø1.85 mm bore) or through-hole + nut."
                )
                errors.append(msg)
                checks.append({"rule_id": "COTS-M2-BORE-01", "instance_id": inst_id, "status": "FAIL", "detail": msg})
            bore_d = float(mod.get("bore_diameter_mm", 1.85))
            if not (1.75 <= bore_d <= 1.95):
                msg = (
                    f"[COTS-M2-BORE-01] {inst_id}: m2_self_tap bore_diameter_mm={bore_d:.2f} mm out of "
                    "Bambu A1 E3 verified window [1.75, 1.95] mm (recommended 1.85 mm)."
                )
                errors.append(msg)
                checks.append({"rule_id": "COTS-M2-BORE-01", "instance_id": inst_id, "status": "FAIL", "detail": msg})
            else:
                checks.append({
                    "rule_id": "COTS-M2-BORE-01",
                    "instance_id": inst_id,
                    "status": "PASS",
                    "detail": f"bore_diameter_mm={bore_d:.2f} mm ({screw_mat} M2)",
                })

        # 1b. COTS-M2-SCREW-LEN-01: Fastener length vs available blind-hole depth
        if mod.get("screw_length_mm") is not None:
            screw_len = float(mod["screw_length_mm"])
            avail_depth: float | None = None
            if mod.get("effective_depth_mm") is not None:
                avail_depth = float(mod["effective_depth_mm"])
            elif mod.get("bore_depth_mm") is not None:
                clamped_t = float(mod.get("clamped_thickness_mm", mod.get("pcb_thickness_mm", 1.6)))
                avail_depth = clamped_t + float(mod["bore_depth_mm"])
            if avail_depth is not None:
                if screw_len > avail_depth + 1e-6:
                    msg = (
                        f"[COTS-M2-SCREW-LEN-01] {inst_id}: screw_length_mm={screw_len:.2f} mm exceeds "
                        f"available blind depth {avail_depth:.2f} mm (screw will bottom out or crack boss)."
                    )
                    errors.append(msg)
                    checks.append({"rule_id": "COTS-M2-SCREW-LEN-01", "instance_id": inst_id, "status": "FAIL", "detail": msg})
                else:
                    checks.append({
                        "rule_id": "COTS-M2-SCREW-LEN-01",
                        "instance_id": inst_id,
                        "status": "PASS",
                        "detail": f"screw_length_mm={screw_len:.2f} mm <= available {avail_depth:.2f} mm",
                    })

        # 1c. COTS-FASTENER-01: Forbid countersunk screws on bare COTS PCB holes
        fastener_str = str(mod.get("fastener") or "").strip()
        if not is_slide_slot and fastener_str:
            if _COUNTERSUNK_RE.search(fastener_str):
                msg = (
                    f"[COTS-FASTENER-01] {inst_id}: fastener='{fastener_str}' specifies a countersunk "
                    "screw on a COTS PCB mounting hole (90-deg cone cracks FR-4 pads/holes); use pan-head "
                    "(盘头) screws for PCBs and reserve countersunk screws for printed covers."
                )
                errors.append(msg)
                checks.append({"rule_id": "COTS-FASTENER-01", "instance_id": inst_id, "status": "FAIL", "detail": msg})
            else:
                checks.append({
                    "rule_id": "COTS-FASTENER-01",
                    "instance_id": inst_id,
                    "status": "PASS",
                    "detail": f"PCB fastener head type OK ({fastener_str})",
                })

        # Build MountBossAssembly from YAML card or explicit coords (skip standoff bosses for smd_blind_nut clearance & slide_slot modes)
        raw_coords = mod.get("coords_mm")
        coords = [(float(p[0]), float(p[1])) for p in raw_coords] if isinstance(raw_coords, list) and raw_coords else None

        t_mat: np.ndarray | None = None
        if isinstance(mod.get("transform_4x4"), list) and len(mod["transform_4x4"]) == 4:
            t_mat = np.asarray(mod["transform_4x4"], dtype=np.float64)
        else:
            tr = mod.get("translation_mm") or [0.0, 0.0, 0.0]
            rot = mod.get("rotation_deg") or [0.0, 0.0, 0.0]
            t_mat = compose_transform_4x4(
                translation_mm=(float(tr[0]), float(tr[1]), float(tr[2])),
                rotation_deg=(float(rot[0]), float(rot[1]), float(rot[2])),
            )

        asm = None
        if (
            (yaml_path is not None or coords is not None)
            and not is_slide_slot
            and not (mtype == "smd_blind_nut" and mode not in ("m2_self_tap", "m2_locating_pin", "m2_heat_insert"))
        ):
            try:
                asm = build_cots_mount_bosses(
                    inst_id,
                    cots_id=cots_id or inst_id,
                    coords_mm=coords,
                    cots_yaml=yaml_path if coords is None else None,
                    T_world_board=t_mat,
                    mode=mode if mode in ("m2_self_tap", "m2_locating_pin", "m2_heat_insert") else "m2_self_tap",
                    standoff_height_mm=float(mod["standoff_height_mm"]) if mod.get("standoff_height_mm") is not None else None,
                    bore_diameter_mm=float(mod["bore_diameter_mm"]) if mod.get("bore_diameter_mm") is not None else None,
                    bore_depth_mm=float(mod["bore_depth_mm"]) if mod.get("bore_depth_mm") is not None else None,
                )
            except Exception as exc:
                msg = f"[COTS-M2-BUILD] {inst_id}: failed to construct mount bosses ({exc})."
                errors.append(msg)
                checks.append({"rule_id": "COTS-M2-BUILD", "instance_id": inst_id, "status": "FAIL", "detail": msg})

        # 2. COTS-M2-FLOOR-01: Floor/wall remaining thickness check
        if asm is not None and mod.get("floor_thickness_mm") is not None:
            chk_fl = verify_boss_floor_thickness(
                asm,
                float(mod["floor_thickness_mm"]),
                min_remaining_wall_mm=float(mod.get("min_remaining_wall_mm", 1.0)),
            )
            if chk_fl["status"] != "PASS":
                msg = (
                    f"[COTS-M2-FLOOR-01] {inst_id}: blind bore leaves only "
                    f"{chk_fl['min_remaining_wall_mm']} mm wall (< {chk_fl['required_min_mm']} mm)."
                )
                errors.append(msg)
                checks.append({"rule_id": "COTS-M2-FLOOR-01", "instance_id": inst_id, "status": "FAIL", "detail": msg})
            else:
                checks.append({
                    "rule_id": "COTS-M2-FLOOR-01",
                    "instance_id": inst_id,
                    "status": "PASS",
                    "detail": f"min_remaining_wall_mm={chk_fl['min_remaining_wall_mm']} mm",
                })

        # 3. COTS-M2-CONTACT-01: Boss-to-PCB flush & coaxial contact gate
        if asm is not None and isinstance(mod.get("pcb_hole_world_xyz"), list) and mod["pcb_hole_world_xyz"]:
            pcb_holes = [(float(p[0]), float(p[1]), float(p[2])) for p in mod["pcb_hole_world_xyz"]]
            chk_ct = verify_boss_pcb_contact(
                asm,
                pcb_holes,
                max_gap_mm=float(mod.get("max_gap_mm", 0.25)),
                max_radial_offset_mm=float(mod.get("max_radial_offset_mm", 0.25)),
            )
            if chk_ct["status"] != "PASS":
                msg = (
                    f"[COTS-M2-CONTACT-01] {inst_id}: PCB ear contact failed "
                    f"(max_normal_gap={chk_ct['max_normal_gap_mm']} mm, "
                    f"max_radial_offset={chk_ct['max_radial_offset_mm']} mm)."
                )
                errors.append(msg)
                checks.append({"rule_id": "COTS-M2-CONTACT-01", "instance_id": inst_id, "status": "FAIL", "detail": msg})
            else:
                checks.append({
                    "rule_id": "COTS-M2-CONTACT-01",
                    "instance_id": inst_id,
                    "status": "PASS",
                    "detail": f"gap={chk_ct['max_normal_gap_mm']} mm, radial={chk_ct['max_radial_offset_mm']} mm",
                })

        # 4. COTS-CONN-KEEPOUT-01: HY2.0-4P connector plug & bend clearance gate
        conn = mod.get("connector")
        if isinstance(conn, dict):
            yaml_req = 18.0
            yaml_face = ""
            if yaml_path is not None:
                try:
                    info = load_cots_mounting_holes(yaml_path)
                    ck = info.get("connector_keepout") or {}
                    yaml_req = float(ck.get("plug_and_bend_clearance_mm", 18.0))
                    yaml_face = str(ck.get("face") or "")
                except Exception:
                    pass
            ap = conn.get("aperture_size_mm")
            ap_tuple = (float(ap[0]), float(ap[1])) if isinstance(ap, list) and len(ap) >= 2 else None
            chk_ck = verify_connector_keepout(
                inst_id,
                socket_face=str(conn.get("socket_face") or yaml_face or "front"),
                available_clearance_mm=float(conn.get("available_clearance_mm", 0.0)),
                required_clearance_mm=float(conn.get("required_clearance_mm", yaml_req)),
                has_passthrough_aperture=bool(conn.get("has_passthrough_aperture", False)),
                aperture_size_mm=ap_tuple,
            )
            if chk_ck["status"] != "PASS":
                msg = (
                    f"[COTS-CONN-KEEPOUT-01] {inst_id}: {chk_ck['socket_face']} HY2.0-4P socket "
                    f"has only {chk_ck['available_clearance_mm']} mm clearance (< {chk_ck['required_clearance_mm']} mm) "
                    "with no >=10x14 mm pass-through aperture."
                )
                errors.append(msg)
                checks.append({"rule_id": "COTS-CONN-KEEPOUT-01", "instance_id": inst_id, "status": "FAIL", "detail": msg})
            else:
                checks.append({
                    "rule_id": "COTS-CONN-KEEPOUT-01",
                    "instance_id": inst_id,
                    "status": "PASS",
                    "detail": (
                        f"face={chk_ck['socket_face']}, clearance={chk_ck['available_clearance_mm']} mm, "
                        f"aperture_ok={chk_ck['aperture_ok']}"
                    ),
                })

        # 5. COTS-SHIELD-CANTILEVER-01: Grove Shield for XIAO cantilevered right end support
        if cots_id == "grove-shield-xiao":
            has_sup = bool(mod.get("has_xiao_cantilever_support", False))
            if not has_sup:
                msg = (
                    f"[COTS-SHIELD-CANTILEVER-01] {inst_id}: grove-shield-xiao has a 21.1 mm unsupported "
                    "cantilever under the XIAO header; add a chassis support ledge and set "
                    "`has_xiao_cantilever_support: true`."
                )
                errors.append(msg)
                checks.append({"rule_id": "COTS-SHIELD-CANTILEVER-01", "instance_id": inst_id, "status": "FAIL", "detail": msg})
            else:
                checks.append({
                    "rule_id": "COTS-SHIELD-CANTILEVER-01",
                    "instance_id": inst_id,
                    "status": "PASS",
                    "detail": "XIAO cantilever support ledge declared",
                })

    # 6. COTS-RETENTION-01 (coverage): warn if cockpit Grove/Shield COTS modules are omitted from cots-mount-spec.json
    if isinstance(cockpit_manifest, dict):
        covered_ids: set[str] = set()
        for mod in modules:
            if not isinstance(mod, dict):
                continue
            for key in ("cots_id", "instance_id", "id"):
                val = str(mod.get(key) or "").strip().lower()
                if val:
                    covered_ids.add(val)
        uncovered: list[str] = []
        for vol in cockpit_manifest.get("context_volumes") or []:
            if not isinstance(vol, dict):
                continue
            model = str(vol.get("model") or "").strip().lower()
            vid = str(vol.get("id") or "").strip().lower()
            if not model or not _is_grove_or_shield(model):
                continue
            if model not in covered_ids and (not vid or vid not in covered_ids):
                uncovered.append(model)
        for umod in sorted(set(uncovered)):
            warn_msg = (
                f"[COTS-RETENTION-01] Cockpit references Grove/Shield module '{umod}' that is not declared "
                "in design/cots-mount-spec.json; declare its mounting/retention mode (e.g. m2_self_tap, "
                "smd_blind_nut, or slide_slot + retainer_part) so axial retention is verified."
            )
            warnings.append(warn_msg)
            checks.append({"rule_id": "COTS-RETENTION-01", "instance_id": umod, "status": "WARN", "detail": warn_msg})

    # 7. COTS-FASTENER-01 (cross-file parity): check BOM coverage & cockpit hardware_items head-type parity
    if bom_csv_path is not None and bom_csv_path.is_file():
        try:
            bom_raw = bom_csv_path.read_text(encoding="utf-8", errors="replace")
            bom_tokens = {
                _norm_fastener_token(m.group(1), m.group(2))
                for m in _FASTENER_SIZE_RE.finditer(bom_raw)
            }
        except Exception:
            bom_tokens = set()
        if bom_tokens:
            for idx, mod in enumerate(modules):
                if not isinstance(mod, dict):
                    continue
                inst_id = str(mod.get("instance_id") or mod.get("id") or f"module_{idx+1}")
                req_tokens: set[str] = set()
                f_str = str(mod.get("fastener") or "")
                for m in _FASTENER_SIZE_RE.finditer(f_str):
                    req_tokens.add(_norm_fastener_token(m.group(1), m.group(2)))
                if not req_tokens and mod.get("screw_length_mm") is not None:
                    req_tokens.add(_norm_fastener_token("2", str(mod["screw_length_mm"])))
                for tok in sorted(req_tokens):
                    if tok not in bom_tokens:
                        warn_msg = (
                            f"[COTS-FASTENER-01] {inst_id}: fastener size '{tok.upper()}' declared in "
                            f"cots-mount-spec.json is not listed in {bom_csv_path.name}."
                        )
                        warnings.append(warn_msg)
                        checks.append({"rule_id": "COTS-FASTENER-01", "instance_id": inst_id, "status": "WARN", "detail": warn_msg})

    if isinstance(cockpit_manifest, dict):
        hw_items = cockpit_manifest.get("hardware_items") or []
        for idx, mod in enumerate(modules):
            if not isinstance(mod, dict):
                continue
            f_str = str(mod.get("fastener") or "").lower()
            if not f_str or _COUNTERSUNK_RE.search(f_str):
                continue
            if not any(k in f_str for k in ("pan", "盘头", "round", "圆头")):
                continue
            inst_id = str(mod.get("instance_id") or mod.get("id") or f"module_{idx+1}")
            cots_id = str(mod.get("cots_id") or "").lower()
            id_tokens = {
                t for t in re.split(r"[^a-z0-9]+", f"{inst_id.lower()} {cots_id}")
                if len(t) >= 5 and t not in ("grove", "module", "accel", "sensor", "board", "xiao")
            }
            if not id_tokens:
                continue
            for hw in hw_items:
                if not isinstance(hw, dict):
                    continue
                hw_blob = f"{hw.get('name', '')} {hw.get('spec', '')} {hw.get('note', '')}"
                if _COUNTERSUNK_RE.search(hw_blob) and any(tok in hw_blob.lower() for tok in id_tokens):
                    warn_msg = (
                        f"[COTS-FASTENER-01] {inst_id}: cots-mount-spec.json specifies pan-head fastener "
                        f"('{mod.get('fastener')}') but cockpit-manifest.json hardware_items lists countersunk "
                        f"for '{hw.get('name', '')}' ({hw.get('spec', '')}); unify to pan-head for PCB mounts."
                    )
                    warnings.append(warn_msg)
                    checks.append({"rule_id": "COTS-FASTENER-01", "instance_id": inst_id, "status": "WARN", "detail": warn_msg})
                    break

    status = "FAIL" if errors else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
        "modules_checked": len(modules),
    }


def audit_cockpit_for_missing_mount_spec(cockpit_manifest: dict[str, Any]) -> dict[str, Any] | None:
    """Advisory audit when a project uses Grove / XIAO Shield models without `design/cots-mount-spec.json`."""
    found_grove: list[str] = []
    for vol in cockpit_manifest.get("context_volumes") or []:
        if not isinstance(vol, dict):
            continue
        model = str(vol.get("model") or "").strip()
        if model and _is_grove_or_shield(model):
            found_grove.append(model)
    if not found_grove:
        return None
    unique = sorted(set(found_grove))
    warn_msg = (
        f"[COTS-MOUNT-SPEC-01] Project references Seeed Grove/Shield 3D model(s) {unique} "
        "in cockpit-manifest.json, but `design/cots-mount-spec.json` is missing. "
        "Add `design/cots-mount-spec.json` so fab_check.py enforces M2 boss contact (Ø1.85 mm) "
        "and >=18 mm HY2.0-4P connector keepout automatically."
    )
    return {
        "status": "WARN",
        "errors": [],
        "warnings": [warn_msg],
        "checks": [{"rule_id": "COTS-MOUNT-SPEC-01", "status": "WARN", "detail": warn_msg}],
        "modules_checked": 0,
        "detected_models": unique,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="COTS M2 Boss Contact & Grove HY2.0-4P Keepout Gate")
    parser.add_argument("spec_path", help="Path to design/cots-mount-spec.json")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    args = parser.parse_args()
    p = Path(args.spec_path)
    data = json.loads(p.read_text(encoding="utf-8"))
    res = check_cots_mount_spec(data)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"COTS Mount Gate: {res['status']} (errors={len(res['errors'])}, warnings={len(res['warnings'])})")
        for e in res["errors"]:
            print(f"  ✗ {e}")
        for w in res["warnings"]:
            print(f"  ! {w}")
    return 0 if res["status"] in ("PASS", "WARN") else 1


if __name__ == "__main__":
    raise SystemExit(main())
