#!/usr/bin/env python3
"""Standardized Offline Hardware Cockpit Compiler v1.5 (Chaihuo Makerspace x Seeed Studio).

Compiles a declarative `guide/cockpit-manifest.json` + genuine engineering assets
into a 100% offline, zero-CDN multi-page hardware cockpit (`guide/index.html`,
`guide/manufacturing.html`, and styled sibling `guide/doc-*.html` pages):
  - Native WebGL 1.0 CAD viewport (Blinn-Phong + Fresnel, crease edges, 3D picking, solo, matrix, steps)
  - Separated 3-drawing electronics review (Schematic + Multi-Board Dual-Layer PCB + Wiring)
  - Explicit Manufacturing Readiness Gate (READY / CONDITIONAL GO / NOT READY) + standalone Manufacturing Plan
  - Path-deduplicated 6-group Delivery File Matrix (3D Print STLs vs PCB Ref STLs, Gerber, KiCad, Firmware, Docs)
  - Dedicated formatted HTML subpages for PRD, Firmware & Flashing Guide, and other Markdown docs

Usage:
    python3 tools/fab_cockpit/build_cockpit.py <workspace>/guide/cockpit-manifest.json
"""

from __future__ import annotations

import base64
import csv
import html
import json
import math
import os
import re
import struct
import sys
from pathlib import Path
from typing import Any


def _resolve_asset(guide_dir: Path, rel: str) -> tuple[Path, str]:
    """Resolve manifest path relative to guide_dir, falling back to workspace root (guide_dir.parent)."""
    cand = (guide_dir / rel).resolve()
    if cand.exists():
        return cand, rel
    cand2 = (guide_dir.parent / rel).resolve()
    if cand2.exists():
        return cand2, os.path.relpath(cand2, guide_dir).replace(os.sep, "/")
    return cand, rel


def _encode_tris_to_webgl(
    tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]],
    crease_deg: float = 30.0,
    include_edges: bool = True,
) -> dict[str, Any]:
    """Encode a list of 3D triangles into quantized, indexed WebGL buffers with smooth normals & crease edges.

    Precomputing in Python (zero external dependencies):
      1. Deduplicates vertices & computes crease-angle smooth normals (curved surfaces smooth,
         sharp CAD edges > 30 deg stay crisp).
      2. Quantizes positions to Uint16 relative to per-part bbox (<0.003 mm error on 200 mm parts)
         and normals to Int8, cutting embedded HTML payload by ~60-75%.
      3. Extracts CAD crease & boundary edge index pairs upfront so browser first-paint is instant.
    """
    n_tris = len(tris)
    cos_thresh = math.cos(math.radians(crease_deg))
    min_x = min_y = min_z = 1e9
    max_x = max_y = max_z = -1e9

    tris_data: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float], tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], tuple[float, float, float]]] = []
    pos_faces: dict[tuple[int, int, int], list[tuple[float, float, float]]] = {}

    for (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) in tris:
        ux, uy, uz = x1 - x0, y1 - y0, z1 - z0
        vx, vy, vz = x2 - x0, y2 - y0, z2 - z0
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        n2 = nx * nx + ny * ny + nz * nz
        if n2 < 1e-18:
            continue
        inv_l = 1.0 / math.sqrt(n2)
        fn = (nx * inv_l, ny * inv_l, nz * inv_l)

        p0 = (x0, y0, z0)
        p1 = (x1, y1, z1)
        p2 = (x2, y2, z2)
        k0 = (int(round(x0 * 500.0)), int(round(y0 * 500.0)), int(round(z0 * 500.0)))
        k1 = (int(round(x1 * 500.0)), int(round(y1 * 500.0)), int(round(z1 * 500.0)))
        k2 = (int(round(x2 * 500.0)), int(round(y2 * 500.0)), int(round(z2 * 500.0)))

        tris_data.append((p0, p1, p2, k0, k1, k2, fn))
        pos_faces.setdefault(k0, []).append(fn)
        pos_faces.setdefault(k1, []).append(fn)
        pos_faces.setdefault(k2, []).append(fn)

        for x, y, z in (p0, p1, p2):
            if x < min_x: min_x = x
            if x > max_x: max_x = x
            if y < min_y: min_y = y
            if y > max_y: max_y = y
            if z < min_z: min_z = z
            if z > max_z: max_z = z

    valid_tris = len(tris_data)
    if valid_tris == 0:
        return {
            "n_tris": n_tris,
            "sampled_tris": 0,
            "n_verts": 0,
            "idx_bits": 16,
            "bbox": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
            "qpos_b64": "",
            "qnrm_b64": "",
            "idx_b64": "",
            "edge_idx_b64": "",
            "n_edges": 0,
        }

    sx = max_x - min_x
    sy = max_y - min_y
    sz = max_z - min_z
    inv_sx = (65535.0 / sx) if sx > 1e-9 else 0.0
    inv_sy = (65535.0 / sy) if sy > 1e-9 else 0.0
    inv_sz = (65535.0 / sz) if sz > 1e-9 else 0.0

    vert_map: dict[tuple[tuple[int, int, int], int, int, int], int] = {}
    qpos_buf = bytearray()
    qnrm_buf = bytearray()
    tri_indices: list[int] = []
    edge_map: dict[tuple[tuple[int, int, int], tuple[int, int, int]], list[Any]] = {}
    crease_edges: list[int] = []

    def _get_vert_idx(pt: tuple[float, float, float], pk: tuple[int, int, int], fn: tuple[float, float, float]) -> int:
        fx, fy, fz = fn
        ax = ay = az = 0.0
        for onx, ony, onz in pos_faces[pk]:
            if onx * fx + ony * fy + onz * fz >= cos_thresh:
                ax += onx
                ay += ony
                az += onz
        al = math.sqrt(ax * ax + ay * ay + az * az)
        if al > 1e-9:
            ax /= al; ay /= al; az /= al
        else:
            ax, ay, az = fx, fy, fz
        qnx = max(-127, min(127, int(round(ax * 127.0))))
        qny = max(-127, min(127, int(round(ay * 127.0))))
        qnz = max(-127, min(127, int(round(az * 127.0))))
        vk = (pk, qnx, qny, qnz)
        v_idx = vert_map.get(vk)
        if v_idx is None:
            v_idx = len(vert_map)
            vert_map[vk] = v_idx
            qx = max(0, min(65535, int(round((pt[0] - min_x) * inv_sx))))
            qy = max(0, min(65535, int(round((pt[1] - min_y) * inv_sy))))
            qz = max(0, min(65535, int(round((pt[2] - min_z) * inv_sz))))
            qpos_buf.extend(struct.pack("<3H", qx, qy, qz))
            qnrm_buf.extend(struct.pack("<3b", qnx, qny, qnz))
        return v_idx

    for p0, p1, p2, k0, k1, k2, fn in tris_data:
        i0 = _get_vert_idx(p0, k0, fn)
        i1 = _get_vert_idx(p1, k1, fn)
        i2 = _get_vert_idx(p2, k2, fn)
        tri_indices.extend((i0, i1, i2))

        if include_edges:
            for (ka, ia), (kb, ib) in (((k0, i0), (k1, i1)), ((k1, i1), (k2, i2)), ((k2, i2), (k0, i0))):
                ek = (ka, kb) if ka < kb else (kb, ka)
                prev = edge_map.get(ek)
                if prev is None:
                    edge_map[ek] = [fn[0], fn[1], fn[2], ia, ib, 1]
                else:
                    prev[5] += 1
                    if prev[5] < 99 and (prev[0] * fn[0] + prev[1] * fn[1] + prev[2] * fn[2]) < cos_thresh:
                        crease_edges.extend((ia, ib))
                        prev[5] = 99

    if include_edges:
        for ev in edge_map.values():
            if ev[5] == 1:
                crease_edges.extend((ev[3], ev[4]))

    n_verts = len(vert_map)
    idx_bits = 16 if n_verts <= 65535 else 32
    idx_buf = struct.pack(f"<{len(tri_indices)}{'H' if idx_bits == 16 else 'I'}", *tri_indices)
    edge_buf = struct.pack(f"<{len(crease_edges)}{'H' if idx_bits == 16 else 'I'}", *crease_edges) if crease_edges else b""

    return {
        "n_tris": n_tris,
        "sampled_tris": valid_tris,
        "n_verts": n_verts,
        "idx_bits": idx_bits,
        "bbox": [round(min_x, 4), round(max_x, 4), round(min_y, 4), round(max_y, 4), round(min_z, 4), round(max_z, 4)],
        "qpos_b64": base64.b64encode(bytes(qpos_buf)).decode("ascii"),
        "qnrm_b64": base64.b64encode(bytes(qnrm_buf)).decode("ascii"),
        "idx_b64": base64.b64encode(idx_buf).decode("ascii"),
        "edge_idx_b64": base64.b64encode(edge_buf).decode("ascii"),
        "n_edges": len(crease_edges) // 2,
    }


def _load_binary_stl_webgl(stl_path: Path, crease_deg: float = 30.0) -> dict[str, Any]:
    """Read 100% of binary STL triangles into quantized, indexed WebGL buffers."""
    raw = stl_path.read_bytes()
    if len(raw) < 84:
        raise ValueError(f"Invalid binary STL: {stl_path}")
    n_tris = struct.unpack("<I", raw[80:84])[0]
    if len(raw) != 84 + n_tris * 50:
        raise ValueError(f"Non-binary or corrupt STL ({len(raw)} B vs {n_tris} tris): {stl_path}")
    tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []
    for i in range(n_tris):
        off = 84 + i * 50
        x0, y0, z0, x1, y1, z1, x2, y2, z2 = struct.unpack_from("<9f", raw, off + 12)
        tris.append(((x0, y0, z0), (x1, y1, z1), (x2, y2, z2)))
    return _encode_tris_to_webgl(tris, crease_deg=crease_deg)


def _expand_context_volumes(
    raw_ctx: list[dict[str, Any]],
    guide_dir: Path,
    *,
    max_tris_per_model: int | None = None,
) -> list[dict[str, Any]]:
    """Expand `shape: cots_model` (or `model`/`glb`) entries into quantized multi-material WebGL submeshes.

    When `max_tris_per_model` is set (e.g. Stage 0 workbench = 8000 tris per PRD v0.5 POS-PERF-01),
    any high-poly GLB exceeding the budget falls back cleanly to a 1:1 mm Z-up bounding-box proxy
    before WebGL mesh quantization so single-file offline `index.html` stays lightweight and fast.
    """
    if not raw_ctx:
        return []
    repo_root = Path(__file__).resolve().parents[2]
    tools_dir = str(repo_root / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    parse_glb_to_zup_submeshes = None
    resolve_model_glb = None
    out: list[dict[str, Any]] = []
    for idx, cv in enumerate(raw_ctx):
        if not isinstance(cv, dict):
            continue
        is_cots_model = str(cv.get("shape", "")).lower() == "cots_model" or bool(cv.get("model")) or bool(cv.get("glb"))
        if not is_cots_model:
            out.append(cv)
            continue
        if parse_glb_to_zup_submeshes is None:
            from fab_models.glb_io import parse_glb_to_zup_submeshes as _pglb, resolve_model_glb as _rglb
            parse_glb_to_zup_submeshes = _pglb
            resolve_model_glb = _rglb
        ref = str(cv.get("glb") or cv.get("model") or "")
        glb_p = resolve_model_glb(ref, base_dir=guide_dir, repo_root=repo_root)
        if glb_p is None:
            print(f"[FAB-COCKPIT][WARN] COTS 3D model not found: {ref} (falling back to box)", file=sys.stderr)
            fallback = dict(cv)
            fallback["shape"] = "box"
            out.append(fallback)
            continue
        pos = cv.get("position") or cv.get("position_mm") or [0.0, 0.0, 0.0]
        rot = cv.get("rotation_deg") or [0.0, 0.0, 0.0]
        sc = float(cv.get("scale", 1.0))
        submeshes = parse_glb_to_zup_submeshes(glb_p, position=pos, rotation_deg=rot, scale=sc, yup_to_zup=True)
        raw_total_tris = sum(len(sm["tris"]) for sm in submeshes if sm.get("tris"))
        if max_tris_per_model is not None and raw_total_tris > max_tris_per_model:
            gmin_hp = [1e9, 1e9, 1e9]
            gmax_hp = [-1e9, -1e9, -1e9]
            for sm in submeshes:
                for tri in sm.get("tris") or ():
                    for vx, vy, vz in tri:
                        if vx < gmin_hp[0]: gmin_hp[0] = vx
                        if vx > gmax_hp[0]: gmax_hp[0] = vx
                        if vy < gmin_hp[1]: gmin_hp[1] = vy
                        if vy > gmax_hp[1]: gmax_hp[1] = vy
                        if vz < gmin_hp[2]: gmin_hp[2] = vz
                        if vz > gmax_hp[2]: gmax_hp[2] = vz
            if gmin_hp[0] < gmax_hp[0]:
                base_id = str(cv.get("id") or f"cots-{idx}")
                base_name = str(cv.get("name") or cv.get("model") or glb_p.stem)
                sx = max(1.0, round(gmax_hp[0] - gmin_hp[0], 3))
                sy = max(1.0, round(gmax_hp[1] - gmin_hp[1], 3))
                sz = max(1.0, round(gmax_hp[2] - gmin_hp[2], 3))
                cx = round((gmin_hp[0] + gmax_hp[0]) * 0.5, 3)
                cy = round((gmin_hp[1] + gmax_hp[1]) * 0.5, 3)
                cz = round((gmin_hp[2] + gmax_hp[2]) * 0.5, 3)
                out.append({
                    "id": base_id,
                    "shape": "box",
                    "name": f"{base_name} (包络代理)",
                    "model": str(cv.get("model") or glb_p.stem),
                    "category": str(cv.get("category") or "electronics"),
                    "process": f"高面数包络代理 ({raw_total_tris:,} tris → 1:1 BBox)",
                    "note": str(cv.get("note") or f"原 GLB 共 {raw_total_tris:,} 三角面，Stage 0 自动降级为 1:1 mm 包络盒以保障离线性能"),
                    "qty": cv.get("qty", 1),
                    "color": str(cv.get("color") or "#2563EB"),
                    "alpha": float(cv.get("alpha", 0.72)),
                    "center": [cx, cy, cz],
                    "size": [sx, sy, sz],
                    "high_poly_fallback": True,
                    "raw_tris": raw_total_tris,
                })
                continue
        encoded_subs = []
        gmin = [1e9, 1e9, 1e9]
        gmax = [-1e9, -1e9, -1e9]
        for sm in submeshes:
            if not sm["tris"]:
                continue
            enc = _encode_tris_to_webgl(sm["tris"], crease_deg=35.0, include_edges=False)
            if enc["sampled_tris"] == 0:
                continue
            b = enc["bbox"]
            gmin = [min(gmin[0], b[0]), min(gmin[1], b[2]), min(gmin[2], b[4])]
            gmax = [max(gmax[0], b[1]), max(gmax[1], b[3]), max(gmax[2], b[5])]
            encoded_subs.append((sm, enc))
        if not encoded_subs:
            continue
        base_id = str(cv.get("id") or f"cots-{idx}")
        base_name = str(cv.get("name") or cv.get("model") or glb_p.stem)
        group_bbox = [round(gmin[0], 3), round(gmax[0], 3), round(gmin[1], 3), round(gmax[1], 3), round(gmin[2], 3), round(gmax[2], 3)]
        override_col = str(cv.get("color")) if cv.get("override_color") and cv.get("color") else ""
        base_alpha = float(cv.get("alpha", 1.0))
        for s_i, (sm, enc) in enumerate(encoded_subs):
            sub = {
                "id": base_id if s_i == 0 else f"{base_id}#m{s_i}",
                "group_id": base_id,
                "_submesh": s_i > 0,
                "shape": "cots_model",
                "name": base_name,
                "model": str(cv.get("model") or glb_p.stem),
                "category": str(cv.get("category") or "electronics"),
                "process": str(cv.get("process") or "标准件 3D 实模 (GLB)"),
                "note": str(cv.get("note") or ""),
                "qty": cv.get("qty", 1),
                "color": override_col or sm["color"],
                "alpha": round(min(base_alpha, float(sm.get("alpha", 1.0))), 3),
                "group_bbox": group_bbox,
                "bbox": enc["bbox"],
                "n_tris": enc["n_tris"],
                "sampled_tris": enc["sampled_tris"],
                "n_verts": enc["n_verts"],
                "idx_bits": enc["idx_bits"],
                "n_edges": enc["n_edges"],
                "qpos_b64": enc["qpos_b64"],
                "qnrm_b64": enc["qnrm_b64"],
                "idx_b64": enc["idx_b64"],
                "edge_idx_b64": enc["edge_idx_b64"],
            }
            # Preserve assembly step on every material submesh so progressive
            # reveal treats a multi-material COTS model as one unit.
            if isinstance(cv.get("step"), int):
                sub["step"] = int(cv["step"])
            out.append(sub)
    return out


def _build_stage0_workbench_volumes(
    bom_slots: list[dict[str, Any]],
    hw_comparison: list[dict[str, Any]],
    hardware_mode: str,
    guide_dir: Path,
) -> list[dict[str, Any]]:
    """Auto-populate Stage 0 3D COTS workbench `context_volumes` from `bom_slots` (PRD v0.5 Section 4.2).

    Places ONLY each slot's `selected_model` (never `alternatives[]`) at 1:1 mm scale on Z = 0
    in a clean grid, plus a translucent approximate enclosure envelope box (`stage0-envelope`).
    """
    if not bom_slots:
        return []
    repo_root = Path(__file__).resolve().parents[2]
    tools_dir = str(repo_root / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    from fab_models.glb_io import resolve_model_glb

    items: list[dict[str, Any]] = []
    for idx, slot in enumerate(bom_slots):
        if not isinstance(slot, dict):
            continue
        model_ref = str(slot.get("selected_model") or slot.get("model") or slot.get("glb") or "").strip()
        if not model_ref:
            continue
        glb_p = resolve_model_glb(model_ref, base_dir=guide_dir, repo_root=repo_root)
        w, d, h = 32.0, 24.0, 12.0
        if glb_p is not None:
            meta_p = glb_p.with_suffix(".meta.json")
            if meta_p.is_file():
                try:
                    meta = json.loads(meta_p.read_text(encoding="utf-8"))
                    bb = meta.get("bbox_zup_mm") or meta.get("dimensions_mm")
                    if isinstance(bb, list) and len(bb) >= 3:
                        w, d, h = max(8.0, float(bb[0])), max(8.0, float(bb[1])), max(2.0, float(bb[2]))
                    elif isinstance(bb, dict):
                        w = max(8.0, float(bb.get("x") or bb.get("w") or 32.0))
                        d = max(8.0, float(bb.get("y") or bb.get("d") or 24.0))
                        h = max(2.0, float(bb.get("z") or bb.get("h") or 12.0))
                except Exception:
                    pass
        items.append({
            "idx": idx,
            "slot": str(slot.get("slot") or f"slot-{idx + 1}"),
            "name": str(slot.get("selected_name") or slot.get("name") or model_ref),
            "model": model_ref,
            "sku": str(slot.get("sku") or ""),
            "rationale": str(slot.get("rationale") or ""),
            "w": w,
            "d": d,
            "h": h,
        })
    if not items:
        return []

    gap = 14.0
    cols = min(3, max(1, int(math.ceil(math.sqrt(len(items))))))
    rows_list: list[list[dict[str, Any]]] = [items[i : i + cols] for i in range(0, len(items), cols)]
    row_widths = [sum(it["w"] for it in r) + gap * max(0, len(r) - 1) for r in rows_list]
    row_depths = [max(it["d"] for it in r) for r in rows_list]
    total_w = max(row_widths) if row_widths else 60.0
    total_d = sum(row_depths) + gap * max(0, len(rows_list) - 1)
    max_h = max(it["h"] for it in items)

    vols: list[dict[str, Any]] = []
    cur_y = -total_d * 0.5
    for r_idx, row in enumerate(rows_list):
        rw = row_widths[r_idx]
        rd = row_depths[r_idx]
        cur_x = -rw * 0.5
        cy = cur_y + rd * 0.5
        for it in row:
            cx = cur_x + it["w"] * 0.5
            sku_note = f" · SKU {it['sku']}" if it["sku"] else ""
            note_txt = f"{it['slot']}{sku_note}" + (f" · {it['rationale']}" if it["rationale"] else "")
            vols.append({
                "id": f"s0-slot-{it['idx'] + 1}",
                "shape": "cots_model",
                "model": it["model"],
                "name": f"{it['slot']}｜{it['name']}",
                "category": "electronics",
                "process": "Stage 0 选型实模 (1:1 mm)",
                "note": note_txt,
                "position": [round(cx, 2), round(cy, 2), 0.0],
                "rotation_deg": [0.0, 0.0, 0.0],
                "scale": 1.0,
            })
            cur_x += it["w"] + gap
        cur_y += rd + gap

    # Approximate enclosure envelope from active hardware_path_comparison route (or derived from placed grid)
    env_w, env_d, env_h = round(total_w + 18.0, 1), round(total_d + 18.0, 1), round(max_h + 14.0, 1)
    env_label = "Stage 0 大致外壳包络估算"
    for route in hw_comparison or []:
        if not isinstance(route, dict):
            continue
        rmode = str(route.get("mode") or "").strip().lower()
        if hardware_mode and rmode == hardware_mode:
            ae = route.get("approx_envelope_mm")
            if isinstance(ae, list) and len(ae) >= 3:
                try:
                    env_w, env_d, env_h = max(20.0, float(ae[0])), max(20.0, float(ae[1])), max(10.0, float(ae[2]))
                except Exception:
                    pass
            rlabel = str(route.get("label") or rmode)
            env_label = f"大致包络估算（{rlabel} · ~{int(round(env_w))}×{int(round(env_d))}×{int(round(env_h))}mm）"
            break
    vols.append({
        "id": "stage0-envelope",
        "shape": "box",
        "name": env_label,
        "category": "enclosure",
        "process": "Stage 0 粗估包络参考体",
        "note": "仅供参考体积尺度，尚未进入 Stage 3 参数化外壳建模",
        "color": "#0284C7",
        "alpha": 0.14,
        "center": [0.0, 0.0, round(env_h * 0.5, 2)],
        "size": [env_w, env_d, env_h],
    })
    return vols


def _compile_wiring_3d_payload(m: dict[str, Any], guide_dir: Path) -> dict[str, Any] | None:
    """Compile optional `wiring_manifest` or `wiring_3d` into a self-contained WebGL 3D wiring payload."""
    wm_rel = m.get("wiring_manifest")
    w3d_rel = m.get("wiring_3d")
    if not wm_rel and not w3d_rel:
        return None
    repo_root = Path(__file__).resolve().parents[2]
    tools_dir = str(repo_root / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    from fab_wiring.wiring_3d import compile_wiring_3d, _tube_tris_along_polyline
    from fab_models.glb_io import parse_glb_to_zup_submeshes, resolve_model_glb

    if w3d_rel:
        w3d_p, _ = _resolve_asset(guide_dir, str(w3d_rel))
        if not w3d_p.exists():
            return None
        w3d = json.loads(w3d_p.read_text(encoding="utf-8"))
    else:
        wm_p, _ = _resolve_asset(guide_dir, str(wm_rel))
        if not wm_p.exists():
            return None
        w3d = compile_wiring_3d(json.loads(wm_p.read_text(encoding="utf-8")))

    meshes_out: list[dict[str, Any]] = []
    module_labels: list[dict[str, Any]] = []
    glb_count = 0
    for mod in w3d.get("modules", []):
        ref = str(mod.get("glb") or mod.get("model") or "")
        pos = mod.get("position_mm") or [0.0, 0.0, 0.0]
        rot = mod.get("rotation_deg") or [0.0, 0.0, 0.0]
        glb_p = resolve_model_glb(ref, base_dir=guide_dir, repo_root=repo_root) if ref else None
        m_min = [1e9, 1e9, 1e9]
        m_max = [-1e9, -1e9, -1e9]
        has_glb = False
        if glb_p is not None:
            sub_added = 0
            for sm in parse_glb_to_zup_submeshes(glb_p, position=pos, rotation_deg=rot, scale=1.0, yup_to_zup=True):
                if not sm["tris"]:
                    continue
                enc = _encode_tris_to_webgl(sm["tris"], crease_deg=35.0, include_edges=False)
                if enc["sampled_tris"] > 0:
                    b = enc["bbox"]
                    m_min = [min(m_min[0], b[0]), min(m_min[1], b[2]), min(m_min[2], b[4])]
                    m_max = [max(m_max[0], b[1]), max(m_max[1], b[3]), max(m_max[2], b[5])]
                    sub_added += 1
                    meshes_out.append({
                        "kind": "module",
                        "id": mod["id"],
                        "name": mod.get("name", mod["id"]),
                        "color": sm["color"],
                        "alpha": float(sm.get("alpha", 1.0)),
                        "bbox": enc["bbox"],
                        "n_verts": enc["n_verts"],
                        "idx_bits": enc["idx_bits"],
                        "qpos_b64": enc["qpos_b64"],
                        "qnrm_b64": enc["qnrm_b64"],
                        "idx_b64": enc["idx_b64"],
                        "edge_idx_b64": enc["edge_idx_b64"],
                        "n_edges": enc["n_edges"],
                    })
            if sub_added > 0:
                has_glb = True
                glb_count += 1
        if not has_glb:
            sx, sy, sz = [float(x) for x in (mod.get("size_mm") or [24.0, 20.0, 6.0])]
            cx, cy, cz = float(pos[0]), float(pos[1]), float(pos[2]) + sz / 2.0
            hx, hy, hz = sx / 2.0, sy / 2.0, sz / 2.0
            c = [
                (cx - hx, cy - hy, cz - hz), (cx + hx, cy - hy, cz - hz),
                (cx + hx, cy + hy, cz - hz), (cx - hx, cy + hy, cz - hz),
                (cx - hx, cy - hy, cz + hz), (cx + hx, cy - hy, cz + hz),
                (cx + hx, cy + hy, cz + hz), (cx - hx, cy + hy, cz + hz),
            ]
            box_tris = [
                (c[0], c[2], c[1]), (c[0], c[3], c[2]), (c[4], c[5], c[6]), (c[4], c[6], c[7]),
                (c[0], c[1], c[5]), (c[0], c[5], c[4]), (c[2], c[3], c[7]), (c[2], c[7], c[6]),
                (c[1], c[2], c[6]), (c[1], c[6], c[5]), (c[3], c[0], c[4]), (c[3], c[4], c[7]),
            ]
            enc = _encode_tris_to_webgl(box_tris, crease_deg=30.0)
            b = enc["bbox"]
            m_min = [b[0], b[2], b[4]]
            m_max = [b[1], b[3], b[5]]
            meshes_out.append({
                "kind": "module",
                "id": mod["id"],
                "name": mod.get("name", mod["id"]),
                "color": str(mod.get("color") or "#0F766E"),
                "alpha": 0.92,
                "bbox": enc["bbox"],
                "n_verts": enc["n_verts"],
                "idx_bits": enc["idx_bits"],
                "qpos_b64": enc["qpos_b64"],
                "qnrm_b64": enc["qnrm_b64"],
                "idx_b64": enc["idx_b64"],
                "edge_idx_b64": enc["edge_idx_b64"],
                "n_edges": enc["n_edges"],
            })
        if m_max[0] > m_min[0] and mod.get("role") != "mcu_daughter":
            module_labels.append({
                "id": mod["id"],
                "name": str(mod.get("name", mod["id"])),
                "role": str(mod.get("role", "peripheral")),
                "port_label": str(mod.get("port_label", "")),
                "has_glb": has_glb,
                "anchor_mm": [
                    round((m_min[0] + m_max[0]) * 0.5, 2),
                    round((m_min[1] + m_max[1]) * 0.5, 2),
                    round(m_max[2] + 4.5, 2),
                ],
            })

    wires_legend: list[dict[str, Any]] = []
    for w in w3d.get("wires", []):
        pts = [tuple(float(v) for v in p) for p in w.get("points_mm", [])]
        tris = _tube_tris_along_polyline(pts, radius_mm=float(w.get("radius_mm", 0.58)), sides=6)
        if not tris:
            continue
        enc = _encode_tris_to_webgl(tris, crease_deg=45.0, include_edges=False)
        if enc["sampled_tris"] == 0:
            continue
        meshes_out.append({
            "kind": "wire",
            "id": w["id"],
            "net": w.get("net", ""),
            "name": w.get("label", w["id"]),
            "color": str(w.get("color") or "#18181B"),
            "alpha": 1.0,
            "bbox": enc["bbox"],
            "n_verts": enc["n_verts"],
            "idx_bits": enc["idx_bits"],
            "qpos_b64": enc["qpos_b64"],
            "qnrm_b64": enc["qnrm_b64"],
            "idx_b64": enc["idx_b64"],
            "edge_idx_b64": "",
            "n_edges": 0,
        })
        wires_legend.append({
            "id": w["id"],
            "net": w.get("net", ""),
            "label": w.get("label", w["id"]),
            "color": str(w.get("color") or "#18181B"),
            "length_mm": w.get("length_mm", 0),
            "cable_type": w.get("cable_type", "single"),
        })
    return {
        "title": w3d.get("title", "3D 物理接线图"),
        "is_grove": bool(w3d.get("is_grove", False)),
        "power_warning": str(w3d.get("power_warning", "")),
        "wire_legend": w3d.get("wire_legend", []),
        "cards": w3d.get("cards", []),
        "module_labels": module_labels,
        "glb_count": glb_count,
        "qa": w3d.get("qa", {}),
        "summary": w3d.get("summary", {}),
        "meshes": meshes_out,
        "wires": wires_legend,
    }


def _read_svg_clean(path: Path) -> str:
    if not path.exists():
        return ""
    txt = path.read_text(encoding="utf-8", errors="ignore").strip()
    if txt.startswith("<?xml"):
        end = txt.find("?>")
        if end != -1:
            txt = txt[end + 2 :].strip()
    if txt.startswith("<!DOCTYPE"):
        end = txt.find(">")
        if end != -1:
            txt = txt[end + 1 :].strip()
    return txt


def _embed_image_data_uri(path: Path) -> str:
    """Embed a local PNG/JPG/WEBP/SVG image as an offline data URI for zero-CDN HTML."""
    if not path.exists():
        return ""
    ext = path.suffix.lower()
    mime_map = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".svg": "image/svg+xml",
    }
    mime = mime_map.get(ext)
    if not mime:
        return ""
    raw = path.read_bytes()
    if ext != ".svg" and len(raw) > 400 * 1024:
        print(
            f"[FAB-COCKPIT][WARN] Inline image '{path.name}' is {len(raw) / 1024:.0f} KB (> 400 KB budget). "
            f"Convert cockpit display image to JPG (q85, <=1600px) while keeping original PNG for ortho_measure.py.",
            file=sys.stderr,
        )
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _read_bom_rows(path: Path) -> tuple[list[str], list[list[str]]]:
    if not path.exists():
        return [], []
    with path.open("r", encoding="utf-8", errors="ignore", newline="") as f:
        rows = list(csv.reader(f))
    if not rows:
        return [], []
    return rows[0], rows[1:]


def _load_open_pitfalls(guide_dir: Path) -> list[dict[str, str]]:
    """Auto-surface any `status: open` entries from ../log/pitfalls.yaml as top-banner blockers."""
    pit_path = (guide_dir.parent / "log" / "pitfalls.yaml").resolve()
    if not pit_path.exists():
        return []
    text = pit_path.read_text(encoding="utf-8", errors="ignore")
    entries: list[dict[str, Any]] = []
    try:
        import yaml  # type: ignore
        data = yaml.safe_load(text) or {}
        if isinstance(data, dict):
            raw = data.get("entries") or data.get("pitfalls") or []
            if isinstance(raw, list):
                entries = [x for x in raw if isinstance(x, dict)]
    except Exception:
        cur: dict[str, str] | None = None
        for line in text.splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s.startswith("- id:"):
                if cur:
                    entries.append(cur)
                cur = {"id": s.split(":", 1)[1].strip().strip('"\'')}
            elif cur is not None and ":" in s and not s.startswith("-"):
                k, v = s.split(":", 1)
                cur[k.strip()] = v.strip().strip('"\'')
        if cur:
            entries.append(cur)

    blockers: list[dict[str, str]] = []
    for e in entries:
        if str(e.get("status", "")).strip().lower() != "open":
            continue
        pid = str(e.get("id", "PIT")).strip()
        ttl = " ".join(str(e.get("title") or e.get("symptom") or "").split())
        sym = " ".join(str(e.get("symptom", "")).split())
        stg = str(e.get("stage", "")).strip()
        blockers.append({
            "kind": "blocker",
            "title": f"{pid}｜{ttl}" if ttl else pid,
            "detail": sym,
            "blocks": f"Stage {stg}" if stg else "当前阶段",
            "owner": "账本未闭环 (pitfalls.yaml)",
        })
    return blockers


def _load_fab_check_report(guide_dir: Path, m: dict[str, Any]) -> dict[str, Any] | None:
    """Auto-discover and parse fab-check-report.json if present."""
    ws_dir = guide_dir.parent
    report_cands: list[Path] = []
    if m.get("fab_check_report"):
        report_cands.append(_resolve_asset(guide_dir, str(m["fab_check_report"]))[0])
    report_cands.extend([
        ws_dir / "fab-check-report.json",
        ws_dir / "design" / "fab-check-report.json",
        guide_dir / "fab-check-report.json",
    ])
    for cand in report_cands:
        if cand.is_file():
            try:
                parsed = json.loads(cand.read_text(encoding="utf-8"))
                if isinstance(parsed, dict) and ("gates" in parsed or "overall_status" in parsed or "slice_estimates" in parsed):
                    return parsed
            except Exception:
                pass
    return None


def _format_slice_source_badge(slice_est: dict[str, Any]) -> tuple[str, str]:
    """Return an honest (label, css_class) badge for slice_estimates."""
    src = str(slice_est.get("source", "")).strip().lower()
    flavor = str(slice_est.get("slicer_flavor", "")).strip().lower()
    flavor_map = {"orca": "OrcaSlicer", "bambu": "Bambu Studio", "prusa": "PrusaSlicer"}
    flavor_name = flavor_map.get(flavor, flavor.upper() if flavor and flavor != "none" else "")
    if src == "slicer_cli":
        lbl = f"slicer_cli · {flavor_name} 真实切片" if flavor_name else "slicer_cli 真实切片"
        return lbl, "fc-st-pass"
    if src == "mixed":
        return "混合估算（部分 slicer_cli / 部分 E2 回退）", "fc-ev-e2"
    return "E2 几何回退估算（geometry_fallback_e2）", "fc-ev-e2"


def _load_fab_check_and_e3_html(
    guide_dir: Path,
    m: dict[str, Any],
    report_data: dict[str, Any] | None = None,
) -> str:
    """Auto-discover fab-check-report.json and design/caliper-e3.json and render offline Section 06 card."""
    ws_dir = guide_dir.parent

    if report_data is None:
        report_data = _load_fab_check_report(guide_dir, m)

    e3_data: dict[str, Any] | None = None
    e3_cands: list[Path] = []
    if m.get("caliper_e3"):
        e3_cands.append(_resolve_asset(guide_dir, str(m["caliper_e3"]))[0])
    e3_cands.extend([
        ws_dir / "design" / "caliper-e3.json",
        ws_dir / "caliper-e3.json",
    ])
    for cand in e3_cands:
        if cand.is_file():
            try:
                parsed = json.loads(cand.read_text(encoding="utf-8"))
                if isinstance(parsed, dict) and isinstance(parsed.get("measurements"), list):
                    e3_data = parsed
                    break
            except Exception:
                pass

    if not report_data and not e3_data:
        return ""

    overall = str((report_data or {}).get("overall_status", "E3_ONLY")).upper()
    st_cls_map = {"PASS": "fc-st-pass", "WARN": "fc-st-warn", "FAIL": "fc-st-fail"}
    overall_cls = st_cls_map.get(overall, "fc-st-skip")

    e3_meas = list((e3_data or {}).get("measurements") or [])
    has_e3 = len(e3_meas) > 0 or str((report_data or {}).get("evidence_level", "")) == "E3_measured"
    ev_label = "E3_measured（已录入卡尺实测）" if has_e3 else "E2_calc（软件计算待实物实测）"
    ev_cls = "fc-ev-e3" if has_e3 else "fc-ev-e2"

    body_blocks: list[str] = []
    if report_data:
        summ = report_data.get("summary") if isinstance(report_data.get("summary"), dict) else {}
        g_run = int(summ.get("gates_run", len(report_data.get("gates") or {})))
        g_pass = int(summ.get("gates_passed", 0))
        g_warn = int(summ.get("gates_warned", 0))
        g_fail = int(summ.get("gates_failed", 0))
        t_err = int(summ.get("total_errors", 0))
        t_warn = int(summ.get("total_warnings", 0))
        body_blocks.append(
            '<div class="fc-kpis">'
            f'<div class="fc-kpi"><span>已运行门禁</span><strong>{g_run}</strong></div>'
            f'<div class="fc-kpi"><span>通过 PASS</span><strong>{g_pass}</strong></div>'
            f'<div class="fc-kpi"><span>告警 WARN</span><strong>{g_warn} ({t_warn} 条)</strong></div>'
            f'<div class="fc-kpi"><span>阻断 FAIL</span><strong>{g_fail} ({t_err} 条)</strong></div>'
            '</div>'
        )
        gates = report_data.get("gates") if isinstance(report_data.get("gates"), dict) else {}
        if gates:
            g_rows: list[str] = []
            issue_items: list[str] = []
            for gname, ginfo in gates.items():
                if not isinstance(ginfo, dict):
                    continue
                gst = str(ginfo.get("status", "UNKNOWN")).upper()
                gcls = st_cls_map.get(gst, "fc-st-skip")
                errs = ginfo.get("errors") if isinstance(ginfo.get("errors"), list) else []
                warns = ginfo.get("warnings") if isinstance(ginfo.get("warnings"), list) else []
                note = str(ginfo.get("summary") or ginfo.get("note") or (errs[0] if errs else (warns[0] if warns else "通过")))
                if len(note) > 96:
                    note = note[:95] + "…"
                g_rows.append(
                    f'<tr><td><code>{html.escape(str(gname))}</code></td>'
                    f'<td><span class="fc-pill {gcls}">{html.escape(gst)}</span></td>'
                    f'<td>{len(errs)}</td><td>{len(warns)}</td>'
                    f'<td class="fc-note">{html.escape(note)}</td></tr>'
                )
                for e_msg in errs[:5]:
                    issue_items.append(f'<li class="fc-iss-err"><strong>[{html.escape(str(gname))}]</strong> {html.escape(str(e_msg))}</li>')
                for w_msg in warns[:5]:
                    issue_items.append(f'<li class="fc-iss-warn"><strong>[{html.escape(str(gname))}]</strong> {html.escape(str(w_msg))}</li>')
            body_blocks.append(
                '<div class="table-wrap"><table class="fc-table">'
                '<thead><tr><th>硬门禁</th><th>状态</th><th>错误</th><th>告警</th><th>摘要</th></tr></thead>'
                f'<tbody>{"".join(g_rows)}</tbody></table></div>'
            )
            if issue_items:
                body_blocks.append(
                    '<details class="fc-details" open>'
                    f'<summary>查看门禁明细（{len(issue_items)} 条错误/告警）</summary>'
                    f'<ul class="fc-issue-list">{"".join(issue_items)}</ul></details>'
                )

        slice_est = report_data.get("slice_estimates") if isinstance(report_data.get("slice_estimates"), dict) else None
        if slice_est and (slice_est.get("parts") or slice_est.get("total_filament_g") is not None or slice_est.get("total_time_str")):
            s_badge_lbl, s_badge_cls = _format_slice_source_badge(slice_est)
            s_mat = str(slice_est.get("material", "")).strip().upper() or "—"
            s_infill = slice_est.get("infill_pct")
            s_lh = slice_est.get("layer_height_mm")
            s_tot_g = slice_est.get("total_filament_g")
            s_tot_t = str(slice_est.get("total_time_str") or "—")
            s_tot_g_str = f"{float(s_tot_g):.1f} g" if isinstance(s_tot_g, (int, float)) else "—"
            s_meta_bits = [f"总耗材：{s_tot_g_str}", f"总预计耗时：{html.escape(s_tot_t)}", f"材料：{html.escape(s_mat)}"]
            if isinstance(s_infill, (int, float)):
                s_meta_bits.append(f"填充：{int(s_infill)}%")
            if isinstance(s_lh, (int, float)):
                s_meta_bits.append(f"层高：{float(s_lh):.2f} mm")
            s_parts = [p for p in (slice_est.get("parts") or []) if isinstance(p, dict)]
            s_rows: list[str] = []
            sup_cnt = 0
            for sp in s_parts:
                sp_file = html.escape(str(sp.get("file", "—")))
                sp_src_raw = str(sp.get("source", slice_est.get("source", ""))).strip().lower()
                sp_src_lbl = "slicer_cli" if sp_src_raw == "slicer_cli" else "E2 几何回退"
                sp_src_cls = "fc-st-pass" if sp_src_raw == "slicer_cli" else "fc-ev-e2"
                sp_g = sp.get("filament_g")
                sp_g_s = f"{float(sp_g):.1f}" if isinstance(sp_g, (int, float)) else "—"
                sp_t_s = html.escape(str(sp.get("time_str") or "—"))
                sp_lc = sp.get("layer_count")
                sp_lc_s = str(int(sp_lc)) if isinstance(sp_lc, (int, float)) and int(sp_lc) > 0 else "—"
                sp_sup = bool(sp.get("support_detected"))
                if sp_sup:
                    sup_cnt += 1
                sp_sup_s = '<span class="fc-pill fc-st-warn">⚠️ 需支撑</span>' if sp_sup else '<span class="fc-note">无</span>'
                s_rows.append(
                    f'<tr><td><code>{sp_file}</code></td>'
                    f'<td><span class="fc-pill {sp_src_cls}">{sp_src_lbl}</span></td>'
                    f'<td>{sp_g_s}</td><td>{sp_t_s}</td><td>{sp_lc_s}</td><td>{sp_sup_s}</td></tr>'
                )
            if s_parts:
                tot_sup_s = f'<span class="fc-pill fc-st-warn">⚠️ {sup_cnt} 件需支撑</span>' if sup_cnt > 0 else '<span class="fc-note">无支撑告警</span>'
                s_rows.append(
                    f'<tr style="font-weight:700;"><td>合计（共 {len(s_parts)} 件）</td><td>—</td>'
                    f'<td>{s_tot_g_str}</td><td>{html.escape(s_tot_t)}</td><td>—</td><td>{tot_sup_s}</td></tr>'
                )
            s_table_html = (
                '<div class="table-wrap"><table class="fc-table">'
                '<thead><tr><th>STL 文件</th><th>估算来源</th><th>耗材 (g)</th><th>预计耗时</th><th>层数</th><th>支撑提示</th></tr></thead>'
                f'<tbody>{"".join(s_rows)}</tbody></table></div>'
            ) if s_rows else ""
            body_blocks.append(
                '<div class="fc-e3-wrap">'
                f'<h4 class="fc-e3-title">🧵 切片耗材与打印时长估算 <span class="fc-pill {s_badge_cls}" style="margin-left:8px;vertical-align:middle;">{html.escape(s_badge_lbl)}</span></h4>'
                f'<div class="fc-e3-meta">{" · ".join(s_meta_bits)}</div>'
                f'{s_table_html}'
                '</div>'
            )

    if e3_meas:
        meta_bits: list[str] = []
        if e3_data and e3_data.get("printer"):
            meta_bits.append(f'设备：{html.escape(str(e3_data["printer"]))}')
        if e3_data and e3_data.get("material"):
            meta_bits.append(f'材料：{html.escape(str(e3_data["material"]))}')
        if e3_data and e3_data.get("updated_at"):
            meta_bits.append(f'更新：{html.escape(str(e3_data["updated_at"]))}')
        meta_str = f'<div class="fc-e3-meta">{" · ".join(meta_bits)}</div>' if meta_bits else ""
        m_rows: list[str] = []
        for row in e3_meas:
            if not isinstance(row, dict):
                continue
            feat = html.escape(str(row.get("feature", "")))
            nom = row.get("nominal_mm")
            meas = row.get("measured_mm")
            delta = row.get("delta_mm")
            nom_s = f"{float(nom):.2f}" if isinstance(nom, (int, float)) else "—"
            meas_s = f"{float(meas):.2f}" if isinstance(meas, (int, float)) else "—"
            delta_s = f"{float(delta):+.2f}" if isinstance(delta, (int, float)) else "—"
            rec_at = html.escape(str(row.get("recorded_at", "—")))
            m_rows.append(
                f'<tr><td><strong>{feat}</strong></td><td>{nom_s}</td><td>{meas_s}</td>'
                f'<td><code>{delta_s}</code></td><td class="fc-note">{rec_at}</td></tr>'
            )
        body_blocks.append(
            '<div class="fc-e3-wrap">'
            '<h4 class="fc-e3-title">📏 E3 实物卡尺实测回写记录（design/caliper-e3.json）</h4>'
            f'{meta_str}'
            '<div class="table-wrap"><table class="fc-table">'
            '<thead><tr><th>实测特征</th><th>标称 (mm)</th><th>实测 (mm)</th><th>偏差 Δ (mm)</th><th>记录时间</th></tr></thead>'
            f'<tbody>{"".join(m_rows)}</tbody></table></div></div>'
        )

    return (
        '<div class="fc-panel" aria-label="Automated Hard-Gate and E3 Caliper Report">'
        '<div class="fc-head">'
        '<div class="fc-title">🔬 自动化硬门禁体检报告与 E3 卡尺实测闭环</div>'
        '<div class="fc-badges">'
        f'<span class="fc-pill {overall_cls}">总状态：{html.escape(overall)}</span>'
        f'<span class="fc-pill {ev_cls}">{ev_label}</span>'
        '</div></div>'
        f'{"".join(body_blocks)}'
        '</div>'
    )


def _infer_part_layer(p: dict[str, Any]) -> str:
    """Classify a part into L1 (Core/Electronics), L2 (Functional Island), or L3 (Outer Shell)."""
    explicit = str(p.get("layer", "")).strip().upper()
    if explicit in ("L1", "L2", "L3"):
        return explicit
    cat = str(p.get("category", "")).strip().lower()
    blob = f"{p.get('id', '')} {p.get('name', '')} {p.get('stl', '')} {cat}".lower()
    if cat in ("pcb", "electronics", "cots", "hardware") or any(
        k in blob for k in ("core", "chassis", "sled", "bracket", "tray", "inner", "pcb", "骨架", "内胆", "支架", "托盘")
    ):
        return "L1"
    if any(
        k in blob
        for k in ("island", "bezel", "cap", "knob", "port", "vent", "lightpipe", "button", "switch", "功能岛", "按键", "旋钮", "边框", "导光")
    ):
        return "L2"
    return "L3"


def _load_e3_records(guide_dir: Path, m: dict[str, Any]) -> dict[str, Any] | None:
    """Load optional E3 caliper measurement record from manifest or project root."""
    raw = m.get("e3_record")
    if isinstance(raw, dict):
        return raw
    candidates = []
    if isinstance(raw, str) and raw.strip():
        candidates.append(_resolve_asset(guide_dir, raw.strip())[0])
    candidates.extend([
        guide_dir.parent / "e3-caliper-record.json",
        guide_dir.parent / "design" / "e3-caliper-record.json",
    ])
    for p in candidates:
        if p.exists() and p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
    return None


def _load_printer_profile(guide_dir: Path, m: dict[str, Any]) -> dict[str, Any] | None:
    """Load optional ISO/ASTM 52902 calibrated printer_profile.json."""
    raw = m.get("printer_profile")
    if isinstance(raw, dict):
        return raw
    candidates = []
    if isinstance(raw, str) and raw.strip():
        candidates.append(_resolve_asset(guide_dir, raw.strip())[0])
    candidates.extend([
        guide_dir.parent / "design" / "printer_profile.json",
        guide_dir.parent / "printer_profile.json",
    ])
    for p in candidates:
        if p.exists() and p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
    return None


def compute_evidence_tier(
    cur_stage: int,
    report_data: dict[str, Any] | None,
    e3_data: dict[str, Any] | None,
    has_parts: bool,
    printer_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute the honest 5-tier Evidence Badge (PRD v0.4 Section 3.2).

    Tier 0: 语法就绪 (Stage 0-2, no STL)
    Tier 1: 结构组装 (STLs present or Stage >= 3, no passing gate report yet)
    Tier 2: 几何仿真 (Automated gate report PASS/WARN)
    Tier 3: 公差校准 / 切片验证 (Bound ISO 52902 printer_profile.json or real slicer_cli)
    Tier 4: 实物实证 (Fresh E3 caliper / 7-step physical acceptance record)
    """
    overall = str((report_data or {}).get("overall_status", "")).upper()
    ev_level = str((report_data or {}).get("evidence_level", "")).strip()
    e3_stale = bool((e3_data or {}).get("stale", False))
    e3_explicit_false = isinstance(e3_data, dict) and ("verified" in e3_data) and (e3_data.get("verified") is False)
    has_e3_meas = bool(
        e3_data
        and not e3_stale
        and not e3_explicit_false
        and (e3_data.get("measurements") or e3_data.get("records") or e3_data.get("verified"))
    )
    if has_e3_meas or (ev_level == "E3_measured" and not e3_stale and not e3_explicit_false):
        return {"tier": 4, "label": "Tier 4 · 实物实证", "tone": "ok", "detail": "已完成 E3 实物打印与卡尺/首件装配实测"}
    if isinstance(printer_profile, dict) and printer_profile.get("calibrated") and overall != "FAIL":
        return {"tier": 3, "label": "Tier 3 · 公差校准", "tone": "ok", "detail": "已绑定本机 ISO/ASTM 52902 实测公差档案"}
    se = (report_data or {}).get("slice_estimates")
    if isinstance(se, dict) and str(se.get("source", "")) == "slicer_cli" and overall != "FAIL":
        return {"tier": 3, "label": "Tier 3 · 切片验证", "tone": "ok", "detail": "已通过真实切片机 CLI 生成 G-code 验证"}
    if isinstance(report_data, dict) and overall in ("PASS", "WARN"):
        return {"tier": 2, "label": "Tier 2 · 几何仿真", "tone": "info", "detail": f"已通过自动化几何/DFM 门禁仿真（{overall}）"}
    if has_parts or cur_stage >= 3:
        return {"tier": 1, "label": "Tier 1 · 结构组装", "tone": "warn", "detail": "已生成 3D 装配网格，待运行自动化门禁仿真"}
    return {"tier": 0, "label": "Tier 0 · 语法就绪", "tone": "warn", "detail": "概念与工程约束阶段，尚未生成实体网格"}


def _load_ssot_dag_badge(guide_dir: Path, m: dict[str, Any]) -> str:
    """Render optional SSOT Merkle DAG incremental status pill."""
    dag_data: dict[str, Any] | None = None
    if isinstance(m.get("ssot_dag"), dict):
        dag_data = m["ssot_dag"]
    else:
        cand = guide_dir.parent / "design" / "ssot-dag.json"
        if cand.exists() and cand.is_file():
            try:
                loaded = json.loads(cand.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    dag_data = loaded
            except Exception:
                pass
    if not dag_data:
        return ""
    if dag_data.get("e3_stale"):
        return '<span class="badge badge-warn" data-ssot-status="e3_stale" title="上游几何哈希已变更，历史 E3 实测记录需复测">SSOT DAG · E3 待复测</span>'
    dirty = dag_data.get("dirty_nodes") or []
    if dirty:
        return f'<span class="badge badge-warn" data-ssot-status="dirty" title="待增量重算节点：{html.escape(", ".join(map(str, dirty[:6])))}">SSOT DAG · {len(dirty)} 节点待更新</span>'
    return '<span class="badge badge-info" data-ssot-status="clean" title="所有工程字段哈希已同步">SSOT DAG · 增量同步</span>'


def _extract_diagnostic_hotspots(m: dict[str, Any], report_data: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Collect 3D spatial diagnostic hotspots from manifest and fab-check-report gates."""
    out: list[dict[str, Any]] = []

    def _add(hid: str, label: str, sev: str, xyz: Any, detail: str = "") -> None:
        if not (isinstance(xyz, (list, tuple)) and len(xyz) == 3):
            return
        try:
            pt = [round(float(xyz[0]), 2), round(float(xyz[1]), 2), round(float(xyz[2]), 2)]
        except (TypeError, ValueError):
            return
        s = "fail" if str(sev).lower() in ("fail", "error", "critical") else "warn"
        out.append({"id": hid, "label": label, "severity": s, "xyz_mm": pt, "detail": detail})

    for idx, h in enumerate(m.get("diagnostic_hotspots") or []):
        if isinstance(h, dict):
            _add(
                str(h.get("id") or f"diag-{idx + 1}"),
                str(h.get("label") or h.get("title") or f"诊断点 #{idx + 1}"),
                str(h.get("severity") or "fail"),
                h.get("xyz_mm") or h.get("point_mm"),
                str(h.get("detail") or ""),
            )

    gates = (report_data or {}).get("gates") if isinstance(report_data, dict) else None
    if isinstance(gates, dict):
        dfm = gates.get("dfm_gate")
        if isinstance(dfm, dict):
            for hi, hs in enumerate(dfm.get("hotspots") or []):
                if isinstance(hs, dict):
                    _add(
                        f"dfm-hs-{hi}",
                        str(hs.get("label") or hs.get("file") or "薄壁隐患"),
                        str(hs.get("severity") or "fail"),
                        hs.get("xyz_mm") or hs.get("point_mm"),
                        str(hs.get("detail") or ""),
                    )
            for fobj in (dfm.get("files") or []):
                if not isinstance(fobj, dict):
                    continue
                fname = str(fobj.get("file") or "part")
                wt = fobj.get("wall_thickness") if isinstance(fobj.get("wall_thickness"), dict) else {}
                for hi, hs in enumerate((wt.get("hotspots") or [])[:6]):
                    if isinstance(hs, dict):
                        t_mm = hs.get("thickness_mm")
                        det = f"{fname} 法向壁厚 {t_mm} mm" if t_mm is not None else fname
                        _add(
                            f"dfm-{fname}-{hi}",
                            f"薄壁 {t_mm}mm" if t_mm is not None else f"薄壁 ({fname})",
                            str(hs.get("severity") or "fail"),
                            hs.get("xyz_mm") or hs.get("point_mm"),
                            det,
                        )
        cots = gates.get("cots_clearance_gate")
        if isinstance(cots, dict):
            for ci, hs in enumerate(cots.get("hotspots") or []):
                if isinstance(hs, dict):
                    _add(
                        str(hs.get("id") or f"cots-hs-{ci}"),
                        str(hs.get("label") or "接口干涉"),
                        str(hs.get("severity") or "fail"),
                        hs.get("xyz_mm") or hs.get("hit_xyz_mm"),
                        str(hs.get("detail") or ""),
                    )
            for ci, chk in enumerate(cots.get("checks") or []):
                if isinstance(chk, dict) and str(chk.get("status", "")).upper() in ("FAIL", "WARN"):
                    xyz = chk.get("hit_xyz_mm") or chk.get("xyz_mm")
                    if xyz:
                        _add(
                            str(chk.get("id") or f"cots-{ci}"),
                            str(chk.get("port_id") or chk.get("id") or "接口干涉"),
                            str(chk.get("status") or "fail"),
                            xyz,
                            str(chk.get("detail") or chk.get("blocking_part") or ""),
                        )
    return out[:24]


def compile_cockpit(manifest_path: Path, out_path: Path | None = None) -> Path:
    manifest_path = manifest_path.resolve()
    guide_dir = manifest_path.parent
    m = json.loads(manifest_path.read_text(encoding="utf-8"))

    title = m.get("title", "硬件制造驾驶舱")
    title_en = str(m.get("title_en", "") or "").strip()
    subtitle = m.get("subtitle", "")
    case_id = m.get("case_id", "")
    version = m.get("version", "v1.0")
    badges = m.get("badges", [])
    msum = m.get("maker_summary", {})
    pins = m.get("pins", [])
    checklist = m.get("checklist", [])
    raw_context_volumes = m.get("context_volumes", [])
    hardware_mode = str(m.get("hardware_mode") or "").strip().lower()
    hw_comparison = m.get("hardware_path_comparison") if isinstance(m.get("hardware_path_comparison"), list) else []
    bom_slots = m.get("bom_slots") if isinstance(m.get("bom_slots"), list) else []
    bom_preflight = m.get("bom_preflight") if isinstance(m.get("bom_preflight"), dict) else None
    hardware_items = m.get("hardware_items", [])
    assembly_steps = m.get("assembly_steps", [])

    # Optional assembly transforms
    asm_map: dict[str, list[float]] = {}
    if m.get("assembly_json"):
        asm_p, _ = _resolve_asset(guide_dir, m["assembly_json"])
        if asm_p.exists():
            try:
                asm_raw = json.loads(asm_p.read_text(encoding="utf-8"))
                if isinstance(asm_raw, dict):
                    items = asm_raw.get("parts", asm_raw.get("transforms", []))
                    if isinstance(items, list):
                        for it in items:
                            fn = it.get("file") or it.get("stl") or it.get("name")
                            pos = it.get("pos") or it.get("translate") or [0, 0, 0]
                            if fn and isinstance(pos, list) and len(pos) == 3:
                                asm_map[Path(fn).name] = [float(pos[0]), float(pos[1]), float(pos[2])]
            except Exception:
                pass

    # Load all STL meshes into WebGL Float32 buffers
    parts_payload = []
    palette = ["#E07A22", "#2A9D8F", "#3B82F6", "#D97706", "#6366F1", "#0891B2", "#DC2626", "#16A34A"]
    for idx, p in enumerate(m.get("parts", [])):
        rel = p["stl"]
        stl_p, safe_href = _resolve_asset(guide_dir, rel)
        if not stl_p.exists():
            raise FileNotFoundError(f"Missing STL declared in manifest: {rel}")
        mesh = _load_binary_stl_webgl(stl_p)
        pos = p.get("offset") or asm_map.get(stl_p.name) or [0.0, 0.0, 0.0]
        raw_op = p.get("opacity")
        part_opacity = float(raw_op) if isinstance(raw_op, (int, float)) and 0.05 <= float(raw_op) <= 1.0 else 1.0
        exp_dir = p.get("explode_dir")
        if not (isinstance(exp_dir, list) and len(exp_dir) == 3):
            exp_dir = None
        parts_payload.append({
            "id": p.get("id") or f"part-{idx}",
            "name": p.get("name", stl_p.stem),
            "file": stl_p.name,
            "href": safe_href,
            "color": p.get("color", palette[idx % len(palette)]),
            "opacity": round(part_opacity, 3),
            "category": p.get("category", "printed"),
            "layer": _infer_part_layer(p),
            "step": p.get("step"),
            "process": p.get("process", "FDM 3D 打印"),
            "qty": p.get("qty", 1),
            "note": p.get("note", ""),
            "offset": pos,
            "explode_dir": exp_dir,
            "bbox": mesh["bbox"],
            "n_tris": mesh["n_tris"],
            "sampled_tris": mesh["sampled_tris"],
            "n_verts": mesh["n_verts"],
            "idx_bits": mesh["idx_bits"],
            "n_edges": mesh["n_edges"],
            "qpos_b64": mesh["qpos_b64"],
            "qnrm_b64": mesh["qnrm_b64"],
            "idx_b64": mesh["idx_b64"],
            "edge_idx_b64": mesh["edge_idx_b64"],
        })

    # Load genuine KiCad SVG blueprints + optional schematic SVG (v1.4.5: native multi-board pcb.boards)
    pcb = m.get("pcb", {})
    is_cots_pcb = str(pcb.get("mode", "")).strip().lower() in ("cots_reference", "cots", "reference")
    sch_svg = _read_svg_clean(_resolve_asset(guide_dir, pcb["schematic_svg"])[0]) if pcb.get("schematic_svg") else ""
    fcu_svg = _read_svg_clean(_resolve_asset(guide_dir, pcb["fcu_svg"])[0]) if pcb.get("fcu_svg") else ""
    bcu_svg = _read_svg_clean(_resolve_asset(guide_dir, pcb["bcu_svg"])[0]) if pcb.get("bcu_svg") else ""
    pcb_boards: list[dict[str, Any]] = []
    raw_boards = pcb.get("boards") if isinstance(pcb.get("boards"), list) else []
    if raw_boards:
        for b_idx, b in enumerate(raw_boards):
            if not isinstance(b, dict):
                continue
            bfcu = _read_svg_clean(_resolve_asset(guide_dir, b["fcu_svg"])[0]) if b.get("fcu_svg") else ""
            bbcu = _read_svg_clean(_resolve_asset(guide_dir, b["bcu_svg"])[0]) if b.get("bcu_svg") else ""
            pcb_boards.append({
                "id": str(b.get("id") or f"board-{b_idx}"),
                "name": str(b.get("name") or b.get("title") or f"板卡 {b_idx + 1}"),
                "desc": str(b.get("subtitle") or b.get("desc") or b.get("spec") or ""),
                "fcu_svg": bfcu,
                "bcu_svg": bbcu,
                "raw": b,
            })
    elif fcu_svg or bcu_svg:
        pcb_boards.append({
            "id": "main",
            "name": str(pcb.get("title") or ""),
            "desc": "",
            "fcu_svg": fcu_svg,
            "bcu_svg": bcu_svg,
            "raw": pcb,
        })
    has_pcb = any(b["fcu_svg"] or b["bcu_svg"] for b in pcb_boards)
    # v1.4 Progressive Living Cockpit: allow Stage 0/1/2 manifests without fcu_svg or STLs yet
    concept_options = m.get("concept_options", [])
    concept_render = m.get("concept_render") or {}
    prd_summary = m.get("prd_summary", {})
    if "stage" in m and m["stage"] is not None:
        try:
            cur_stage = max(0, min(5, int(m["stage"])))
        except Exception:
            cur_stage = 5
    else:
        if parts_payload and has_pcb:
            cur_stage = 5
        elif parts_payload:
            cur_stage = 3
        elif concept_options or m.get("concept_svg"):
            cur_stage = 1
        else:
            cur_stage = 0

    is_stage0_workbench = cur_stage == 0 and len(parts_payload) == 0
    if is_stage0_workbench and not raw_context_volumes and bom_slots:
        raw_context_volumes = _build_stage0_workbench_volumes(bom_slots, hw_comparison, hardware_mode, guide_dir)
    context_volumes = _expand_context_volumes(
        raw_context_volumes,
        guide_dir,
        max_tris_per_model=8000 if is_stage0_workbench else None,
    )

    wiring_svg = _read_svg_clean(_resolve_asset(guide_dir, m["wiring_svg"])[0]) if m.get("wiring_svg") else ""
    wiring_3d_payload = _compile_wiring_3d_payload(m, guide_dir)
    kinematics_payload = None
    if isinstance(m.get("kinematics"), dict):
        kinematics_payload = m["kinematics"]
    elif m.get("kinematics_json"):
        kp, _ = _resolve_asset(guide_dir, str(m["kinematics_json"]))
        if kp.is_file():
            try:
                raw_k = json.loads(kp.read_text(encoding="utf-8"))
                if isinstance(raw_k, dict):
                    kinematics_payload = raw_k
            except Exception:
                kinematics_payload = None
    elif m.get("mech_spec"):
        mp, _ = _resolve_asset(guide_dir, str(m["mech_spec"]))
        if mp.is_file():
            try:
                raw_m = json.loads(mp.read_text(encoding="utf-8"))
                if isinstance(raw_m, dict) and isinstance(raw_m.get("kinematics"), dict):
                    kinematics_payload = raw_m["kinematics"]
            except Exception:
                kinematics_payload = None
    if kinematics_payload is None:
        for _auto_mp in (guide_dir.parent / "design" / "mech-spec.json", guide_dir.parent / "mech-spec.json"):
            if _auto_mp.is_file():
                try:
                    raw_m = json.loads(_auto_mp.read_text(encoding="utf-8"))
                    cand_k = raw_m.get("kinematics") if isinstance(raw_m, dict) else None
                    if isinstance(cand_k, dict) and isinstance(cand_k.get("joints"), list) and cand_k["joints"]:
                        kinematics_payload = cand_k
                        break
                except Exception:
                    pass
    concept_svg = _read_svg_clean(_resolve_asset(guide_dir, m["concept_svg"])[0]) if m.get("concept_svg") else ""
    section_svg = _read_svg_clean(_resolve_asset(guide_dir, m["section_svg"])[0]) if m.get("section_svg") else ""
    section_planes: list[dict[str, str]] = []
    raw_secs = m.get("section_svgs")
    if isinstance(raw_secs, list):
        for s_idx, s_it in enumerate(raw_secs):
            if isinstance(s_it, dict) and s_it.get("svg"):
                s_txt = _read_svg_clean(_resolve_asset(guide_dir, str(s_it["svg"]))[0])
                if s_txt:
                    section_planes.append({
                        "id": f"sec-{s_idx}",
                        "label": str(s_it.get("label") or s_it.get("plane") or f"剖面 {s_idx + 1}"),
                        "svg": s_txt,
                    })
    if not section_planes and section_svg:
        section_planes.append({"id": "sec-0", "label": "1:1 工程剖面", "svg": section_svg})
    ortho_uri = _embed_image_data_uri(_resolve_asset(guide_dir, m["ortho_image"])[0]) if m.get("ortho_image") else ""
    bom_hdr, bom_rows = _read_bom_rows(_resolve_asset(guide_dir, m["bom_csv"])[0]) if m.get("bom_csv") else ([], [])

    # Ensure sibling helper modules are importable regardless of cwd
    _tool_dir = str(Path(__file__).resolve().parent)
    if _tool_dir not in sys.path:
        sys.path.insert(0, _tool_dir)
    from cockpit_i18n import inject_html  # local sibling module
    from subpages import (
        _classify_download,
        _is_laser_part,
        _is_pcb_reference_part,
        build_manufacturing_plan_html,
        build_markdown_subpage_html,
        collect_laser_sheets,
        compute_manufacturing_readiness,
        detect_project_process,
        format_file_size,
        render_delivery_matrix_html,
        render_laser_cutting_section_html,
        slugify_doc_filename,
    )

    # Detect primary fabrication process & analyze any 1:1 laser cutting sheet SVGs
    laser_sheets, nesting_plans = collect_laser_sheets(m, guide_dir, _resolve_asset)
    project_process = detect_project_process(m, parts_payload, laser_sheets)
    laser_section_html = render_laser_cutting_section_html(
        laser_sheets,
        nesting_plans,
        m,
        sec_num="02B",
        include_job_card=False,
    )

    # Normalize gerber_zip paths on pcb_boards so manufacturing.html links stay valid
    for b_info in pcb_boards:
        b_raw = dict(b_info.get("raw") or {})
        if b_raw.get("gerber_zip"):
            gp, gsh = _resolve_asset(guide_dir, str(b_raw["gerber_zip"]))
            if gp.exists():
                b_raw["gerber_zip"] = gsh
        b_info["raw"] = b_raw

    out_html = out_path.resolve() if out_path else (guide_dir / "index.html")
    out_html.parent.mkdir(parents=True, exist_ok=True)
    index_href = out_html.name

    # Collect Markdown docs (compiled to standalone sibling HTML pages) & deduplicated delivery files
    delivery_entries: list[dict[str, Any]] = []
    seen_paths: set[Path] = set()
    compiled_docs: list[dict[str, Any]] = []
    used_doc_files: set[str] = {index_href, "manufacturing.html"}
    seen_doc_paths: set[Path] = set()

    def _add_delivery(
        tgt: Path,
        safe_href: str,
        label: str,
        kind: str = "file",
        explicit_group: str = "",
        explicit_role: str = "",
        is_page: bool = False,
    ) -> None:
        rp = tgt.resolve()
        if rp in seen_paths or not tgt.exists():
            return
        seen_paths.add(rp)
        grp, role = _classify_download(
            safe_href,
            label,
            kind,
            explicit_group,
            explicit_role,
            project_process=project_process,
        )
        delivery_entries.append({
            "label": label,
            "href": safe_href,
            "display_path": safe_href,
            "group": grp,
            "role": role,
            "size": format_file_size(tgt),
            "is_page": is_page,
        })

    def _register_md_doc(tgt: Path, safe_href: str, label: str, explicit_role: str = "") -> None:
        rp = tgt.resolve()
        if rp in seen_doc_paths or not tgt.exists():
            return
        seen_doc_paths.add(rp)
        html_name = slugify_doc_filename(label, tgt, used_doc_files)
        compiled_docs.append({
            "label": label,
            "src_path": tgt,
            "src_href": safe_href,
            "html_name": html_name,
            "role": explicit_role,
            "content": tgt.read_text(encoding="utf-8", errors="ignore"),
        })

    for d in list(m.get("docs", [])) + list(m.get("downloads", [])):
        if not isinstance(d, dict):
            continue
        href = str(d.get("href") or d.get("path") or "").strip()
        if not href:
            continue
        tgt, safe_href = _resolve_asset(guide_dir, href)
        if not tgt.exists():
            continue
        lbl = str(d.get("label") or d.get("title") or tgt.name)
        if href.lower().endswith(".md"):
            _register_md_doc(tgt, safe_href, lbl, str(d.get("role", "")))
        else:
            _add_delivery(
                tgt,
                safe_href,
                lbl,
                kind=str(d.get("kind", "file")),
                explicit_group=str(d.get("group", "")),
                explicit_role=str(d.get("role", "")),
            )

    pcb_dl_fields = (
        ("kicad_sch", "KiCad 原理图源文件 (.kicad_sch)", "pcb"),
        ("schematic_svg", "COTS 接口框图 SVG" if is_cots_pcb else "电路原理图 SVG", "pcb"),
        ("kicad_pcb", "KiCad PCB 源文件", "pcb"),
        ("kicad_dru", "KiCad DRU 规则", "pcb"),
        ("gerber_zip", "Gerber 制造包 ZIP", "gerber"),
        ("fcu_svg", "顶面接口参考图 SVG" if is_cots_pcb else "F.Cu 顶层蓝图 SVG", "pcb"),
        ("bcu_svg", "底面接口参考图 SVG" if is_cots_pcb else "B.Cu 底层蓝图 SVG", "pcb"),
    )
    for k, lbl, dk in pcb_dl_fields:
        h = pcb.get(k)
        if h:
            hp, sh = _resolve_asset(guide_dir, h)
            _add_delivery(hp, sh, lbl, kind=dk)
    if raw_boards:
        for b_info in pcb_boards:
            b_raw = b_info["raw"]
            b_lbl = b_info["name"]
            for k, lbl, dk in pcb_dl_fields:
                h = b_raw.get(k)
                if h:
                    hp, sh = _resolve_asset(guide_dir, h)
                    _add_delivery(hp, sh, f"{b_lbl} · {lbl}", kind=dk)
    for sh_info in laser_sheets:
        sp, sh = _resolve_asset(guide_dir, sh_info["href"])
        _add_delivery(sp, sh, str(sh_info["label"]), kind="laser_svg")
    if m.get("bom_csv"):
        bp, sh = _resolve_asset(guide_dir, m["bom_csv"])
        _add_delivery(bp, sh, "1:1 物料清单 BOM (CSV)", kind="bom")
    for p in parts_payload:
        sp, sh = _resolve_asset(guide_dir, p["href"])
        is_ref = _is_pcb_reference_part(p)
        is_laser_p = _is_laser_part(p) or (project_process == "laser_cut" and not is_ref)
        _add_delivery(
            sp,
            sh,
            f"STL · {p['name']} ({p['file']})",
            kind="pcb_ref" if is_ref else ("laser_ref" if is_laser_p else "stl"),
        )

    norm_badges = [
        b if isinstance(b, dict) else {"label": str(b), "tone": "ok"}
        for b in (badges if isinstance(badges, list) else [])
        if (isinstance(b, dict) and b.get("label")) or (isinstance(b, str) and b.strip())
    ]
    badge_html = "".join(
        f'<span class="badge badge-{html.escape(str(b.get("tone","ok")))}">{html.escape(str(b.get("label","")))}</span>'
        for b in norm_badges
    )
    _equip_fallback = (
        "激光切割机（CO₂ / 二极管）"
        if project_process == "laser_cut"
        else ("激光切割机 / FDM 3D 打印" if project_process == "hybrid" else "FDM 3D 打印 / 2 层 PCB 打样")
    )
    equip_html = " · ".join(html.escape(str(x)) for x in msum.get("equipment", [])) or _equip_fallback
    pins_html = "".join(
        f"<tr><td><code>{html.escape(str(r.get('pin','')))}</code></td>"
        f"<td><strong>{html.escape(str(r.get('signal','')))}</strong></td>"
        f"<td>{html.escape(str(r.get('device','')))}</td>"
        f"<td>{html.escape(str(r.get('note','')))}</td></tr>"
        for r in pins
    )
    bom_thead = "".join(f"<th>{html.escape(c)}</th>" for c in bom_hdr)
    bom_tbody = "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in row) + "</tr>" for row in bom_rows)
    chk_html = "".join(
        f'<label class="chk-row"><input type="checkbox" data-chk="{i}">'
        f'<span class="chk-gate">{html.escape(str(c.get("gate", f"G{i+1}")))}</span>'
        f'<span>{html.escape(str(c.get("item", "")))}</span></label>'
        for i, c in enumerate(checklist)
    )
    fab_check_report = _load_fab_check_report(guide_dir, m)
    slice_estimates = (
        fab_check_report.get("slice_estimates")
        if isinstance(fab_check_report, dict) and isinstance(fab_check_report.get("slice_estimates"), dict)
        else None
    )
    fab_check_html = _load_fab_check_and_e3_html(guide_dir, m, report_data=fab_check_report)
    e3_data = _load_e3_records(guide_dir, m)
    printer_profile = _load_printer_profile(guide_dir, m)
    ev_tier = compute_evidence_tier(
        cur_stage,
        fab_check_report,
        e3_data,
        has_parts=bool(parts_payload),
        printer_profile=printer_profile,
    )
    tier_badge_html = (
        f'<span class="badge badge-{ev_tier["tone"]} badge-tier-{ev_tier["tier"]}" '
        f'data-evidence-tier="{ev_tier["tier"]}" title="{html.escape(ev_tier["detail"])}">'
        f'{html.escape(ev_tier["label"])}</span>'
    )
    ssot_badge_html = _load_ssot_dag_badge(guide_dir, m)
    diagnostic_hotspots = _extract_diagnostic_hotspots(m, fab_check_report)

    parts_json = json.dumps(parts_payload, ensure_ascii=False)
    ctx_json = json.dumps(context_volumes, ensure_ascii=False)
    hw_json = json.dumps(hardware_items, ensure_ascii=False)
    steps_json = json.dumps(assembly_steps, ensure_ascii=False)
    wiring3d_json = json.dumps(wiring_3d_payload, ensure_ascii=False)
    kinematics_json = json.dumps(kinematics_payload, ensure_ascii=False)
    hotspots_json = json.dumps(diagnostic_hotspots, ensure_ascii=False)
    storage_key = f"fab_cockpit_chk_{case_id or title}"

    # 6-Stage Progressive Stepper HTML
    stage_defs = [
        (0, "S0 需求 PRD"),
        (1, "S1 外观与方案"),
        (2, "S2 实测与约束"),
        (3, "S3 机电软生成"),
        (4, "S4 硬门禁体检"),
        (5, "S5 交付就绪"),
    ]
    stage_pills = []
    for s_idx, s_lbl in stage_defs:
        cls = "st-done" if s_idx < cur_stage or cur_stage == 5 else ("st-cur" if s_idx == cur_stage else "st-todo")
        icon = "✓" if cls == "st-done" else ("●" if cls == "st-cur" else "○")
        stage_pills.append(f'<span class="stage-pill {cls}"><span>{icon}</span> {html.escape(s_lbl)}</span>')
    stage_bar_html = '<div class="stage-bar" aria-label="Project Stage">' + "".join(stage_pills) + '</div>'

    # Top Action Required / Pending Decisions Banner (manifest pending_actions + auto open pitfalls)
    raw_actions = list(m.get("pending_actions") or m.get("open_decisions") or [])
    seen_act_titles = {str(a.get("title", "")).strip() for a in raw_actions if isinstance(a, dict)}
    for pit_blk in _load_open_pitfalls(guide_dir):
        if pit_blk["title"] not in seen_act_titles:
            raw_actions.append(pit_blk)
            seen_act_titles.add(pit_blk["title"])

    kind_order = {"blocker": 0, "decision": 1, "verify": 2, "procurement": 3}
    kind_meta = {
        "blocker": ("阻塞待修", "act-blocker"),
        "decision": ("待拍板", "act-decision"),
        "verify": ("待实测", "act-verify"),
        "procurement": ("待采购", "act-procure"),
    }
    norm_actions = [a for a in raw_actions if isinstance(a, dict) and str(a.get("title", "")).strip()]
    norm_actions.sort(key=lambda a: kind_order.get(str(a.get("kind", "decision")).lower(), 9))
    action_cards = []
    for a in norm_actions:
        k = str(a.get("kind", "decision")).lower()
        k_lbl, k_cls = kind_meta.get(k, ("待处理", "act-decision"))
        a_title = html.escape(str(a.get("title", "")))
        a_detail = html.escape(str(a.get("detail", "")))
        a_blocks = str(a.get("blocks", "")).strip()
        a_owner = str(a.get("owner", "")).strip()
        meta_bits = []
        if a_blocks:
            meta_bits.append(f"影响：{html.escape(a_blocks)}")
        if a_owner:
            meta_bits.append(f"负责：{html.escape(a_owner)}")
        meta_html = f'<div class="act-meta">{" · ".join(meta_bits)}</div>' if meta_bits else ""
        detail_html = f'<p class="act-detail">{a_detail}</p>' if a_detail else ""
        action_cards.append(
            f'<div class="act-item {k_cls}">'
            f'<div class="act-head"><span class="act-tag {k_cls}">{k_lbl}</span><strong>{a_title}</strong></div>'
            f'{detail_html}{meta_html}</div>'
        )
    action_banner_html = (
        f'<section class="action-banner" aria-label="Pending Decisions and Blockers">'
        f'<div class="action-banner-h">'
        f'<h2 class="action-banner-title">⚡ 重要待办与待拍板决策（Action Required）</h2>'
        f'<span class="badge badge-warn">{len(action_cards)} 项待处理</span>'
        f'</div>'
        f'<div class="action-grid">{"".join(action_cards)}</div>'
        f'</section>'
    ) if action_cards else ""

    # v1.5 Manufacturing Readiness Gate + Standalone Subpages (manufacturing.html + doc-*.html)
    readiness = compute_manufacturing_readiness(
        cur_stage,
        norm_actions,
        parts_payload,
        pcb_boards,
        m,
        project_process=project_process,
        laser_sheets=laser_sheets,
    )
    doc_href_map = {d["src_path"].name.lower(): d["html_name"] for d in compiled_docs}
    firmware_doc_href = next((d["html_name"] for d in compiled_docs if d["html_name"] == "doc-firmware.html"), "")

    def _nav_for(active_file: str) -> list[tuple[str, str, bool]]:
        items: list[tuple[str, str, bool]] = [("制造计划与工艺卡", "manufacturing.html", active_file == "manufacturing.html")]
        for d in compiled_docs:
            short = d["label"].split("（")[0].split("(")[0].strip()
            if len(short) > 18:
                short = short[:17] + "…"
            items.append((short, d["html_name"], active_file == d["html_name"]))
        return items

    generated_subpages: list[Path] = []
    mfg_file = out_html.parent / "manufacturing.html"
    mfg_html = build_manufacturing_plan_html(
        project_title=title,
        version=version,
        manifest=m,
        readiness=readiness,
        parts_payload=parts_payload,
        pcb_boards=pcb_boards,
        bom_hdr=bom_hdr,
        bom_rows=bom_rows,
        hardware_items=hardware_items,
        assembly_steps=assembly_steps,
        checklist=checklist,
        storage_key=storage_key,
        index_href=index_href,
        nav_items=_nav_for("manufacturing.html"),
        firmware_doc_href=firmware_doc_href,
        project_process=project_process,
        laser_sheets=laser_sheets,
        nesting_plans=nesting_plans,
        slice_estimates=slice_estimates,
        lang=str(m.get("language", "zh-CN")),
    )
    mfg_file.write_text(inject_html(mfg_html, title_en=title_en), encoding="utf-8")
    generated_subpages.append(mfg_file)

    for d in compiled_docs:
        sub_file = out_html.parent / d["html_name"]
        sub_html = build_markdown_subpage_html(
            doc_label=d["label"],
            src_display_path=d["src_href"],
            md_text=d["content"],
            project_title=title,
            version=version,
            index_href=index_href,
            nav_items=_nav_for(d["html_name"]),
            doc_href_map=doc_href_map,
            lang=str(m.get("language", "zh-CN")),
        )
        sub_file.write_text(inject_html(sub_html, title_en=title_en), encoding="utf-8")
        generated_subpages.append(sub_file)

    # Add companion subpages into the Delivery Matrix so users see them cleanly indexed
    _mfg_role = (
        "独立页面：是否可制造判定、激光切割工艺卡与拼板方案、采购备料与限流通电指引"
        if project_process == "laser_cut"
        else "独立页面：是否可制造判定、分批计划、工艺卡/PCB 下单与限流通电指引"
    )
    delivery_entries.insert(0, {
        "label": "制造计划与工艺卡（Manufacturing Plan）",
        "href": "manufacturing.html",
        "display_path": "guide/manufacturing.html",
        "group": "docs",
        "role": _mfg_role,
        "size": format_file_size(mfg_file),
        "is_page": True,
    })
    for d in compiled_docs:
        sub_file = out_html.parent / d["html_name"]
        grp, role = _classify_download(
            d["html_name"],
            d["label"],
            "doc",
            "",
            d["role"],
            project_process=project_process,
        )
        delivery_entries.append({
            "label": d["label"],
            "href": d["html_name"],
            "display_path": f"guide/{d['html_name']}（源自 {d['src_href']}）",
            "group": grp,
            "role": role,
            "size": format_file_size(sub_file),
            "is_page": True,
        })

    delivery_matrix_html = render_delivery_matrix_html(delivery_entries, project_process=project_process)
    delivery_sec_note = (
        "PRD、固件烧录指引与制造计划已编译为独立离线子页；1:1 激光切割 SVG 与 3D 装配预览参考模型已分组隔离，避免误 3D 打印。"
        if project_process == "laser_cut"
        else "PRD、固件烧录指引与制造计划已编译为独立离线子页；可制造加工文件与 3D 装配参考模型已分组隔离，避免误打印。"
    )

    # Readiness Gate Banner + Companion Subpage Strip right below Hero
    r_go_html = "".join(f"<li>{html.escape(x)}</li>" for x in readiness["can_start_now"][:3])
    r_wait_html = "".join(f"<li>{html.escape(x)}</li>" for x in readiness["gated_items"][:3])
    r_cols = []
    if r_go_html:
        r_cols.append(f'<div class="rg-col rg-go"><strong>✅ 现在即可启动</strong><ul>{r_go_html}</ul></div>')
    if r_wait_html:
        r_cols.append(f'<div class="rg-col rg-wait"><strong>⏳ 需核验/采买后再定稿</strong><ul>{r_wait_html}</ul></div>')
    r_cols_html = f'<div class="rg-cols">{"".join(r_cols)}</div>' if r_cols else ""

    subpage_links = [
        f'<a class="subpage-link subpage-primary" href="manufacturing.html">📋 打开完整制造计划与工艺卡 →</a>'
    ]
    for d in compiled_docs:
        subpage_links.append(
            f'<a class="subpage-link" href="{html.escape(d["html_name"])}">📄 {html.escape(d["label"])} →</a>'
        )
    readiness_banner_html = (
        f'<section class="readiness-banner rg-{readiness["status"]}" aria-label="Manufacturing Readiness Gate">'
        f'<div class="rg-top">'
        f'<div><span class="rg-badge">{html.escape(readiness["badge"])}</span>'
        f'<h2 class="rg-title">{html.escape(readiness["headline"])}</h2>'
        f'<p class="rg-summary">{html.escape(readiness["summary"])}</p></div>'
        f'<a class="rg-cta" href="manufacturing.html">查看完整制造计划 →</a>'
        f'</div>'
        f'{r_cols_html}'
        f'<div class="subpage-bar"><span class="subpage-bar-lbl">独立工程子页：</span>{"".join(subpage_links)}</div>'
        f'</section>'
    )

    # Optional Stage 0 PRD Summary HTML (Bento Grid + Visual State Machine Flow)
    def _format_scope_li(raw_item: str) -> str:
        s = str(raw_item).strip()
        for sep in ("：", ": "):
            if sep in s:
                head, tail = s.split(sep, 1)
                if 1 <= len(head) <= 28 and tail.strip():
                    return f'<li><strong class="prd-lead">{html.escape(head)}{html.escape(sep.strip())}</strong> {html.escape(tail.strip())}</li>'
        return f"<li>{html.escape(s)}</li>"

    def _render_state_nodes(items: list) -> str:
        nodes = []
        for idx, raw in enumerate(items):
            s = str(raw).strip()
            code, title_part, desc_part = "", "", s
            m_st = re.match(r"^([A-Z][A-Z0-9_-]{1,14})\s+([^：:]+?)(?:[：:]\s*(.*))?$", s)
            if m_st:
                code = m_st.group(1)
                title_part = (m_st.group(2) or "").strip()
                desc_part = (m_st.group(3) or "").strip()
            elif "：" in s:
                head, tail = s.split("：", 1)
                if len(head) <= 24:
                    title_part, desc_part = head.strip(), tail.strip()
            tone_idx = idx % 5
            code_html = f'<span class="state-code st-tone-{tone_idx}">{html.escape(code)}</span>' if code else f'<span class="state-code st-tone-{tone_idx}">S{idx + 1}</span>'
            title_html = f'<span class="state-name">{html.escape(title_part)}</span>' if title_part else ""
            desc_html = f'<div class="state-desc">{html.escape(desc_part)}</div>' if desc_part else ""
            nodes.append(
                f'<div class="state-node">'
                f'<div class="state-head">{code_html}{title_html}</div>'
                f'{desc_html}</div>'
            )
        return '<div class="state-flow">' + "".join(nodes) + "</div>"

    prd_cards = []
    if isinstance(prd_summary, dict) and prd_summary:
        for k_lbl, k_key in (
            ("产品目标", "goal"),
            ("核心状态机", "states"),
            ("本期范围（做）", "in_scope"),
            ("边界排除（不做）", "out_of_scope"),
        ):
            val = prd_summary.get(k_key)
            if not val:
                continue
            if k_key == "goal":
                body = f'<p class="prd-goal-p">{html.escape(str(val))}</p>' if not isinstance(val, list) else '<ul class="prd-list">' + "".join(_format_scope_li(x) for x in val) + "</ul>"
                prd_cards.append(f'<div class="prd-box prd-goal"><div class="prd-h"><h4>{k_lbl}</h4><span class="prd-tag">GOAL</span></div>{body}</div>')
            elif k_key == "states" and isinstance(val, list):
                prd_cards.append(f'<div class="prd-box prd-states"><div class="prd-h"><h4>{k_lbl}</h4><span class="prd-tag">{len(val)} 状态</span></div>{_render_state_nodes(val)}</div>')
            elif k_key == "in_scope":
                items_list = val if isinstance(val, list) else [val]
                body = '<ul class="prd-list">' + "".join(_format_scope_li(x) for x in items_list) + "</ul>"
                prd_cards.append(f'<div class="prd-box prd-scope prd-scope-in"><div class="prd-h"><h4>{k_lbl}</h4><span class="prd-tag prd-tag-ok">{len(items_list)} 项</span></div>{body}</div>')
            elif k_key == "out_of_scope":
                items_list = val if isinstance(val, list) else [val]
                body = '<ul class="prd-list">' + "".join(_format_scope_li(x) for x in items_list) + "</ul>"
                prd_cards.append(f'<div class="prd-box prd-scope prd-scope-out"><div class="prd-h"><h4>{k_lbl}</h4><span class="prd-tag prd-tag-no">{len(items_list)} 项</span></div>{body}</div>')
            else:
                body = '<ul class="prd-list">' + "".join(_format_scope_li(x) for x in val) + "</ul>" if isinstance(val, list) else f"<p>{html.escape(str(val))}</p>"
                prd_cards.append(f'<div class="prd-box"><div class="prd-h"><h4>{k_lbl}</h4></div>{body}</div>')
    elif isinstance(prd_summary, list) and prd_summary:
        for item in prd_summary:
            if isinstance(item, dict) and (item.get("label") or item.get("value")):
                lbl = html.escape(str(item.get("label", "")))
                val = item.get("value", "")
                if isinstance(val, list):
                    body = '<ul class="prd-list">' + "".join(_format_scope_li(x) for x in val) + "</ul>"
                else:
                    body = f"<p>{html.escape(str(val))}</p>"
                prd_cards.append(f'<div class="prd-box prd-scope"><div class="prd-h"><h4>{lbl}</h4></div>{body}</div>')
    # PRD v0.5 Section 00 extensions: hardware_mode, hardware_path_comparison, bom_preflight, bom_slots
    _hw_mode_labels = {
        "cots-modular": ("免焊积木版", "0 焊接 · 免打板 · 即插即用"),
        "hybrid-carrier": ("定制载板版", "核心模块 + 极简 2 层载板"),
        "custom-pcb": ("全自研 PCB 版", "极限尺寸 / 量产一体化 PCB"),
    }
    hw_mode_pill_html = ""
    if hardware_mode:
        lbl_zh, lbl_sub = _hw_mode_labels.get(hardware_mode, (hardware_mode, "硬件实现路线"))
        hw_mode_pill_html = (
            f'<div class="hw-mode-banner" data-hardware-mode="{html.escape(hardware_mode)}">'
            f'<span class="hw-mode-chip">硬件路线 · {html.escape(lbl_zh)} (<code>{html.escape(hardware_mode)}</code>)</span>'
            f'<span class="hw-mode-sub">{html.escape(lbl_sub)}</span>'
            f'</div>'
        )

    hw_cmp_html = ""
    if hw_comparison:
        route_cards = []
        for rt in hw_comparison:
            if not isinstance(rt, dict):
                continue
            rmode = str(rt.get("mode") or "").strip().lower()
            is_act = bool(hardware_mode and rmode == hardware_mode)
            rlabel = str(rt.get("label") or _hw_mode_labels.get(rmode, (rmode, ""))[0] or "路线")
            ae = rt.get("approx_envelope_mm")
            if isinstance(ae, list) and len(ae) >= 3:
                env_txt = f"~{int(round(float(ae[0])))}×{int(round(float(ae[1])))}×{int(round(float(ae[2])))} mm"
            else:
                env_txt = "—"
            bom_usd = rt.get("est_bom_usd")
            bom_txt = f"${bom_usd}" if bom_usd not in (None, "") else "—"
            soldering_txt = str(rt.get("soldering") or "—")
            lead_txt = str(rt.get("lead_time") or "—")
            enote = str(rt.get("envelope_note") or "")
            act_badge = '<span class="hw-route-active-tag">✓ 当前路线</span>' if is_act else ""
            route_cards.append(
                f'<div class="hw-route-card{" active" if is_act else ""}" data-route-mode="{html.escape(rmode)}">'
                f'<div class="hw-route-hdr"><strong>{html.escape(rlabel)}</strong>{act_badge}</div>'
                f'<div class="hw-route-meta">'
                f'<span>📦 {html.escape(env_txt)}</span>'
                f'<span>💰 {html.escape(bom_txt)}</span>'
                f'<span>🔧 {html.escape(soldering_txt)}</span>'
                f'<span>⏱ {html.escape(lead_txt)}</span>'
                f'</div>' +
                (f'<p class="hw-route-note">{html.escape(enote)}</p>' if enote else '') +
                f'</div>'
            )
        if route_cards:
            hw_cmp_html = f'<div class="hw-route-grid">{"".join(route_cards)}</div>'

    pf_html = ""
    if bom_preflight:
        pf_status = str(bom_preflight.get("status") or "PASS").strip().upper()
        pf_issues = bom_preflight.get("issues") if isinstance(bom_preflight.get("issues"), list) else []
        pf_summary = str(bom_preflight.get("summary") or "").strip()
        is_pass = pf_status == "PASS" and not any(
            str(it.get("severity") or "").upper() in ("ERROR", "FAIL", "WARN", "WARNING")
            for it in pf_issues
            if isinstance(it, dict)
        )
        if is_pass:
            sum_lbl = "✓ 电气与空间预检通过（BOM Preflight PASS）" + (f" · {pf_summary}" if pf_summary else "")
            pf_body = (
                f'<div class="pf-body"><p>电压域、通信总线（I2C/SPI/UART）、接口数量与大致空间包络均未发现冲突。</p></div>'
            )
            pf_html = (
                f'<details class="pf-details pf-pass" data-preflight-status="PASS">'
                f'<summary>{html.escape(sum_lbl)}</summary>{pf_body}</details>'
            )
        else:
            pf_cls = "pf-fail" if pf_status == "FAIL" else "pf-warn"
            pf_icon = "⛔" if pf_status == "FAIL" else "⚠️"
            sum_lbl = f"{pf_icon} 电气与空间预检 {pf_status}（{len(pf_issues)} 项提醒）" + (f" · {pf_summary}" if pf_summary else "")
            issue_cards = []
            for it in pf_issues:
                if not isinstance(it, dict):
                    continue
                sev = str(it.get("severity") or pf_status).upper()
                rule = str(it.get("rule") or it.get("code") or "CHECK")
                msg = str(it.get("message") or it.get("detail") or "")
                fix = str(it.get("suggestion") or it.get("fix") or "")
                issue_cards.append(
                    f'<div class="pf-issue pf-sev-{html.escape(sev.lower())}">'
                    f'<span class="pf-rule">{html.escape(sev)} · {html.escape(rule)}</span>'
                    f'<span>{html.escape(msg)}</span>' +
                    (f'<div class="pf-fix">建议：{html.escape(fix)}</div>' if fix else '') +
                    f'</div>'
                )
            pf_html = (
                f'<details class="pf-details {pf_cls}" data-preflight-status="{html.escape(pf_status)}" open>'
                f'<summary>{html.escape(sum_lbl)}</summary>'
                f'<div class="pf-body">{"".join(issue_cards) or "<p>请复核硬件选型预检项。</p>"}</div>'
                f'</details>'
            )

    bom_slots_html = ""
    if bom_slots:
        slot_rows = []
        for sl in bom_slots:
            if not isinstance(sl, dict):
                continue
            s_slot = str(sl.get("slot") or "—")
            s_name = str(sl.get("selected_name") or sl.get("selected_model") or "—")
            s_model = str(sl.get("selected_model") or "")
            s_sku = str(sl.get("sku") or "—")
            s_ev = str(sl.get("evidence_tier") or "—")
            s_rat = str(sl.get("rationale") or "—")
            alts = sl.get("alternatives") if isinstance(sl.get("alternatives"), list) else []
            alt_chips = []
            for a in alts:
                if isinstance(a, dict):
                    aname = str(a.get("name") or a.get("model") or "")
                    anote = str(a.get("note") or a.get("sku") or "")
                    atxt = f"{aname}（{anote}）" if anote else aname
                else:
                    atxt = str(a)
                if atxt.strip():
                    alt_chips.append(f'<span class="alt-chip">{html.escape(atxt.strip())}</span>')
            alts_cell = "".join(alt_chips) if alt_chips else '<span style="color:var(--muted);">—</span>'
            model_sub = f'<div class="slot-model-slug"><code>{html.escape(s_model)}</code></div>' if s_model and s_model != s_name else ""
            slot_rows.append(
                "<tr>"
                f"<td><strong>{html.escape(s_slot)}</strong></td>"
                f"<td>{html.escape(s_name)}{model_sub}</td>"
                f"<td><code>{html.escape(s_sku)}</code></td>"
                f'<td><span class="ev-pill">{html.escape(s_ev)}</span></td>'
                f"<td>{html.escape(s_rat)}</td>"
                f'<td class="alt-cell">{alts_cell}</td>'
                "</tr>"
            )
        if slot_rows:
            bom_slots_html = (
                '<div class="bom-slots-wrap">'
                '<div class="bom-slots-hdr"><strong>核心模块选型清单（BOM Slots）</strong>'
                '<span>3D 视口仅加载已选模块；备选方案以纯文本呈现</span></div>'
                '<div class="table-wrap"><table class="bom-slots-table">'
                '<thead><tr><th>功能槽位</th><th>选定模块</th><th>SKU</th><th>证据</th><th>选型理由</th><th>备选方案（纯文本）</th></tr></thead>'
                f'<tbody>{"".join(slot_rows)}</tbody>'
                '</table></div></div>'
            )

    has_sec00 = bool(prd_cards or hw_mode_pill_html or hw_cmp_html or pf_html or bom_slots_html)
    sec00_blocks = []
    if hw_mode_pill_html:
        sec00_blocks.append(hw_mode_pill_html)
    if hw_cmp_html:
        sec00_blocks.append(hw_cmp_html)
    if pf_html:
        sec00_blocks.append(pf_html)
    if prd_cards:
        sec00_blocks.append(f'<div class="prd-grid">{"".join(prd_cards)}</div>')
    if bom_slots_html:
        sec00_blocks.append(bom_slots_html)
    prd_section_html = (
        f'<section class="sec" id="sec-prd"><div class="sec-h"><h2 class="sec-title"><span class="sec-num">00</span> 需求基线与硬件选型（Stage 0 PRD）</h2>'
        f'<span style="font-size:12px;color:var(--muted);">Gate 0 对齐结果 · 确认路线与模块选型后进入外观与结构</span></div>'
        f'{"".join(sec00_blocks)}</section>'
    ) if has_sec00 else ""

    # Optional Stage 1 Multi-Concept Industrial Design Options Gallery
    concept_cards = []
    for c_idx, opt in enumerate(concept_options):
        c_title = str(opt.get("title") or opt.get("name") or f"方案 {chr(65+c_idx)}")
        c_desc = str(opt.get("summary") or opt.get("tagline") or "")
        img_html = ""
        if opt.get("image"):
            img_p, _ = _resolve_asset(guide_dir, opt["image"])
            uri = _embed_image_data_uri(img_p)
            clay_uri = _embed_image_data_uri(_resolve_asset(guide_dir, opt["clay_image"])[0]) if opt.get("clay_image") else ""
            xray_uri = _embed_image_data_uri(_resolve_asset(guide_dir, opt["xray_image"])[0]) if opt.get("xray_image") else ""
            if uri:
                lens_btns = []
                if clay_uri or xray_uri:
                    lens_btns.append('<button type="button" class="lens-btn active" data-lens="render">概念效果图</button>')
                    if clay_uri:
                        lens_btns.append('<button type="button" class="lens-btn" data-lens="clay">1:1 灰模骨架</button>')
                    if xray_uri:
                        lens_btns.append('<button type="button" class="lens-btn" data-lens="xray">L1+L2 硬件透视</button>')
                lens_bar = f'<div class="concept-lens-bar" role="group" aria-label="三联审图模式">{"".join(lens_btns)}</div>' if lens_btns else ""
                data_attrs = f' data-src-render="{uri}"'
                if clay_uri:
                    data_attrs += f' data-src-clay="{clay_uri}"'
                if xray_uri:
                    data_attrs += f' data-src-xray="{xray_uri}"'
                img_html = f'<div class="concept-img"><img src="{uri}"{data_attrs} alt="{html.escape(c_title)}" loading="lazy" />{lens_bar}</div>'
        style_tag = f'<span class="badge badge-info">{html.escape(str(opt.get("style", "")))}</span>' if opt.get("style") else ""
        rec_tag = '<span class="badge badge-ok">推荐方案</span>' if opt.get("recommended") else ""
        sel_tag = '<span class="badge badge-warn">已选定</span>' if opt.get("selected") else ""
        pros_html = "".join(f'<li class="pro">+ {html.escape(str(x))}</li>' for x in (opt.get("pros") or []))
        cons_html = "".join(f'<li class="con">- {html.escape(str(x))}</li>' for x in (opt.get("cons") or []))
        concept_list_html = f'<ul class="concept-list">{pros_html}{cons_html}</ul>' if (pros_html or cons_html) else ""
        meta_foot = f'<div class="concept-meta">{html.escape(str(opt.get("print_time", "")))}</div>' if opt.get("print_time") else ""
        sel_cls = " selected" if opt.get("selected") else ""
        concept_cards.append(
            f'<article class="concept-card{sel_cls}" data-concept-idx="{c_idx}">'
            f'{img_html}'
            f'<div class="concept-body">'
            f'<div class="badges" style="margin-bottom:8px;">{style_tag}{rec_tag}{sel_tag}</div>'
            f'<h3>{html.escape(c_title)}</h3>'
            f'<p class="concept-desc">{html.escape(c_desc)}</p>'
            f'{concept_list_html}'
            f'{meta_foot}'
            f'</div></article>'
        )
    render_mode = str(concept_render.get("mode", "")).strip().lower()
    render_provider = str(concept_render.get("provider", "")).strip()
    render_upgrade_cmd = str(
        concept_render.get("upgrade_command")
        or f"python3 tools/fab_render/concept_render.py --upgrade-project projects/{guide_dir.parent.name}"
    ).strip()
    render_badge_html = ""
    if render_mode == "clay_fallback":
        render_badge_html = '<span class="badge badge-warn">灰模降级模式 · 1:1 几何无损</span>'
    elif render_mode == "guided_i2i":
        prov_lbl = f" ({render_provider})" if render_provider else ""
        render_badge_html = f'<span class="badge badge-ok">灰模引导写实渲染{html.escape(prov_lbl)}</span>'

    render_fallback_banner = ""
    if render_mode == "clay_fallback":
        render_note = str(
            concept_render.get("note")
            or "当前环境未检测到生图 API Key，已自动启用 1:1 工业设计灰模视图（clay_fallback）。下游正交三视图、尺寸约束与 3D 打印精度完全不受影响。"
        )
        render_fallback_banner = (
            f'<div class="render-fallback-banner" role="note">'
            f'<div class="rfb-title">💡 当前为 1:1 工业灰模预览模式（不影响后续 CAD / PCB 制造精度）</div>'
            f'<p class="rfb-desc">{html.escape(render_note)}</p>'
            f'<div class="rfb-cmd">如需升级为材质级写实效果图，配置 <code>GEMINI_API_KEY</code> 或 <code>OPENAI_API_KEY</code> 后运行：<code>{html.escape(render_upgrade_cmd)}</code></div>'
            f'</div>'
        )

    id_subblocks = []
    if render_fallback_banner:
        id_subblocks.append(render_fallback_banner)
    if concept_cards:
        id_subblocks.append(f'<div class="concept-grid">{"".join(concept_cards)}</div>')
    if ortho_uri:
        sep_style = "margin-top:18px;padding-top:14px;border-top:1px dashed var(--line);" if id_subblocks else ""
        id_subblocks.append(
            f'<div style="{sep_style}">'
            f'<h4 style="margin:0 0 8px;font-size:13.5px;color:var(--muted);">Stage 1B 正交三视图标定卡（FRONT | SIDE | TOP）</h4>'
            f'<div class="svg-stage"><img src="{ortho_uri}" alt="Orthographic 3-View Reference Sheet" style="max-width:100%;height:auto;border-radius:8px;"/></div>'
            f'</div>'
        )
    if concept_svg:
        sep_style = "margin-top:18px;padding-top:14px;border-top:1px dashed var(--line);" if id_subblocks else ""
        id_subblocks.append(
            f'<div style="{sep_style}">'
            f'<h4 style="margin:0 0 8px;font-size:13.5px;color:var(--muted);">多视角概念草图</h4>'
            f'<div class="svg-stage">{concept_svg}</div>'
            f'</div>'
        )
    id_section_html = (
        f'<section class="sec" id="sec-id"><div class="sec-h">'
        f'<h2 class="sec-title"><span class="sec-num">01</span> 外观与工业设计定型（概念方案 + 正交三视图）</h2>'
        f'<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">{render_badge_html}<span style="font-size:12px;color:var(--muted);">Stage 1 单主干灰模优先方案对比与 1:1 正交标定</span></div></div>'
        f'{"".join(id_subblocks)}</section>'
    ) if id_subblocks else ""

    # Warn when 3D parts + PCB/hardware exist without context_volumes (prevents empty-shell 3D viewports)
    if parts_payload and not context_volumes and (pcb or hardware_items):
        print(
            "[FAB-COCKPIT][WARN] Manifest declares 3D parts + PCB/hardware_items but `context_volumes` is empty! "
            "Add cylindrical/box `context_volumes` for internal PCB, key COTS modules, and screw/standoff columns "
            "so the 3D viewport clearly shows internal assembly (see tools/fab_cockpit/manifest-schema.md).",
            file=sys.stderr,
        )

    # Progressive placeholders for 3D Viewport and PCB when not yet built
    has_parts = len(parts_payload) > 0
    has_3d_scene = has_parts or (cur_stage == 0 and len(context_volumes) > 0)
    sec3d_title = (
        "3D 硬件选型工作台与 1:1 模块包络预览（Stage 0 COTS Workbench）"
        if (not has_parts and has_3d_scene)
        else "3D 机械结构装配与 1:1 工程剖面（WebGL 硬件深度缓冲 · 真 STL）"
    )

    # Build multi-board or single-board PCB HTML blocks (v1.4.5)
    is_multi_board = len(pcb_boards) > 1
    pcb_board_bar_html = ""
    if is_multi_board:
        b_pills = [f'<button class="board-btn active" data-board="all" type="button">全部板卡 ({len(pcb_boards)})</button>']
        for b_info in pcb_boards:
            b_pills.append(
                f'<button class="board-btn" data-board="{html.escape(b_info["id"])}" type="button">{html.escape(b_info["name"])}</button>'
            )
        pcb_board_bar_html = '<div class="pcb-board-bar" role="group" aria-label="PCB Boards">' + "".join(b_pills) + '</div>'

    pcb_groups_html_list: list[str] = []
    for b_idx, b_info in enumerate(pcb_boards):
        b_id_esc = html.escape(b_info["id"])
        b_hdr_html = ""
        if is_multi_board:
            b_desc_html = f'<span>{html.escape(b_info["desc"])}</span>' if b_info["desc"] else ""
            b_hdr_html = f'<div class="pcb-board-hdr"><strong>{html.escape(b_info["name"])}</strong>{b_desc_html}</div>'
        fcu_id_attr = ' id="paneFcu"' if b_idx == 0 else ''
        bcu_id_attr = ' id="paneBcu"' if b_idx == 0 else ''
        fcu_empty = "<p style='color:#71717A;'>未提供顶面参考图</p>" if is_cots_pcb else "<p style='color:#71717A;'>未提供 F.Cu 蓝图</p>"
        bcu_empty = "<p style='color:#71717A;'>未提供底面参考图</p>" if is_cots_pcb else "<p style='color:#71717A;'>未提供 B.Cu 蓝图</p>"
        fcu_heading = "顶面接口 / 焊盘参考（非铜层）" if is_cots_pcb else "F.Cu 顶层覆铜 + 丝印 + 板框"
        bcu_heading = "底面接口 / 焊盘参考（非铜层）" if is_cots_pcb else "B.Cu 底层覆铜 + 板框"
        fcu_body = b_info["fcu_svg"] or fcu_empty
        bcu_body = b_info["bcu_svg"] or bcu_empty
        pcb_groups_html_list.append(
            f'<div class="pcb-board-group" data-board-id="{b_id_esc}">'
            f'{b_hdr_html}'
            f'<div class="pcb-board-grid pcb-dual">'
            f'<div class="pcb-pane pane-fcu"{fcu_id_attr}><h4>{fcu_heading}</h4><div class="svg-stage">{fcu_body}</div></div>'
            f'<div class="pcb-pane pane-bcu"{bcu_id_attr}><h4>{bcu_heading}</h4><div class="svg-stage">{bcu_body}</div></div>'
            f'</div></div>'
        )
    pcb_groups_html = "".join(pcb_groups_html_list)

    ctx_btn_html = '<button id="btnContext" type="button" class="on">参考壳/板卡</button>' if context_volumes else '' 
    step_panel_html = """
    <div id="stepPanel" class="step-panel">
      <div class="step-top">
        <div class="step-title">分步细化装配引导（步内点选零件高亮，双击可独显聚焦）</div>
        <div class="step-btns" id="stepBtns"></div>
      </div>
      <div class="step-body">
        <div class="step-desc-wrap">
          <h4 id="stepHead" style="margin:0 0 4px;font-size:15px;"></h4>
          <p id="stepDesc" style="margin:0 0 8px;font-size:13px;color:var(--muted);"></p>
          <div id="stepChips" class="step-chips"></div>
        </div>
        <div class="step-nav">
          <button id="btnStepPrev" type="button">← 上一步</button>
          <button id="btnStepNext" type="button" class="primary">下一步 →</button>
          <button id="btnStepFocus" type="button" title="框选聚焦本步新增零件">🎯 聚焦本步</button>
          <button id="btnStepPlay" type="button">▶ 自动播放</button>
          <button id="btnStepAll" type="button">整机视图</button>
        </div>
      </div>
    </div>
    """ if assembly_steps else ""

    if section_planes:
        sec_tabs_html = ""
        if len(section_planes) > 1:
            sec_tabs_html = '<div class="sec-svg-tabs">' + "".join(
                f'<button type="button" class="sec-tab-btn{" active" if i == 0 else ""}" data-sec-idx="{i}">{html.escape(sp["label"])}</button>'
                for i, sp in enumerate(section_planes)
            ) + '</div>'
        sec_panes_html = "".join(
            f'<div class="sec-svg-pane" data-sec-pane="{i}" style="{"" if i == 0 else "display:none;"}">{sp["svg"]}</div>'
            for i, sp in enumerate(section_planes)
        )
        section_cut_html = (
            '<div class="sec-svg-wrap">'
            '<div class="sec-svg-bar">'
            '<div class="sec-svg-bar-l">'
            '<h4 style="margin:0;font-size:13.5px;color:var(--muted);">1:1 真实 STL 工程剖面（滚轮缩放 · 拖拽平移 · 2D 标尺测距）</h4>'
            f'{sec_tabs_html}'
            '</div>'
            '<div class="sec-svg-tools">'
            '<span id="secClipSync" class="sec-sync-badge" style="display:none;"></span>'
            '<span id="secCoordReadout" class="sec-coord">悬停查看 mm 坐标</span>'
            '<button type="button" id="btnSecCaliper" title="点击两点测量 2D 距离 (mm)">📏 2D 测距</button>'
            '<button type="button" id="btnSecZoomIn" title="放大">+</button>'
            '<button type="button" id="btnSecZoomOut" title="缩小">−</button>'
            '<button type="button" id="btnSecReset" title="重置 1:1 视图">1:1 复位</button>'
            '</div></div>'
            '<div id="secSvgViewport" class="sec-svg-viewport">'
            f'<div id="secSvgCanvas" class="sec-svg-canvas">{sec_panes_html}</div>'
            '<svg id="secMeasureOverlay" class="sec-measure-overlay"></svg>'
            '</div></div>'
        )
    else:
        section_cut_html = ""

    sch_heading = (
        "COTS 板卡电气框图 / 接口示意"
        if is_cots_pcb
        else "KiCad 原生电路原理图（板内电气逻辑 · kicad-cli sch export svg）"
    )
    sch_subblock_html = (
        '<div style="margin-bottom:16px;padding-bottom:14px;border-bottom:1px dashed var(--line);">'
        f'<h4 style="margin:0 0 8px;font-size:13.5px;color:var(--muted);">{sch_heading}</h4>'
        f'<div class="svg-stage">{sch_svg}</div></div>'
    ) if sch_svg else ""

    wiring_subtitle = (
        "板外线束、供电与接插件连接关系，与 COTS 板卡接口参考独立分离"
        if is_cots_pcb
        else "板外线束、供电与接插件连接关系，与板内 KiCad 原理图独立分离"
    )
    has_wiring_2d = bool(wiring_svg)
    has_wiring_3d = bool(wiring_3d_payload and wiring_3d_payload.get("meshes"))
    w3d_summary = (wiring_3d_payload or {}).get("summary", {})
    w3d_is_grove = bool((wiring_3d_payload or {}).get("is_grove", False))
    w3d_power_warn = str((wiring_3d_payload or {}).get("power_warning", ""))
    w3d_wire_legend = (wiring_3d_payload or {}).get("wire_legend") or []
    w3d_cards = (wiring_3d_payload or {}).get("cards") or []
    w3d_glb_count = int((wiring_3d_payload or {}).get("glb_count", 0))
    cots_wiring_promotes_sec03 = bool(is_cots_pcb and not has_pcb and (has_wiring_3d or has_wiring_2d))
    default_wiring_3d = bool(has_wiring_3d and (cots_wiring_promotes_sec03 or not has_wiring_2d))

    wiring_toggle_html = (
        '<div style="display:flex;gap:6px;align-items:center;">'
        f'<button type="button" class="tab-btn{" active" if default_wiring_3d else ""}" data-wview="3d">3D 实物接线图</button>'
        f'<button type="button" class="tab-btn{"" if default_wiring_3d else " active"}" data-wview="2d">2D 工程接线图</button>'
        '</div>'
    ) if (has_wiring_2d and has_wiring_3d) else ""

    w3d_legend_bar_html = "".join(
        f'<span class="w3d-leg-item"><i class="w3d-dot" style="background:{html.escape(str(item.get("color","#18181B")))};"></i>{html.escape(str(item.get("label","")))}</span>'
        for item in w3d_wire_legend
    )
    w3d_qa = (wiring_3d_payload or {}).get("qa") or {}
    w3d_conflicts = w3d_qa.get("port_conflicts") or []
    w3d_err_conflicts = [c for c in w3d_conflicts if isinstance(c, dict) and c.get("severity") == "error"]
    if w3d_err_conflicts:
        c_tip = html.escape("；".join(str(c.get("message", "")) for c in w3d_err_conflicts))
        w3d_qa_badge_html = f'<span class="w3d-warn" style="background:#FEE2E2;color:#991B1B;border-color:#DC2626;" title="{c_tip}" data-w3d-qa="conflict">⚠️ {len(w3d_err_conflicts)} 处端口冲突</span>'
    elif w3d_conflicts:
        c_tip = html.escape("；".join(str(c.get("message", "")) for c in w3d_conflicts))
        w3d_qa_badge_html = f'<span class="w3d-warn" title="{c_tip}" data-w3d-qa="i2c_shared">⚡ {len(w3d_conflicts)} 处 I2C 复用提示</span>'
    else:
        w3d_qa_badge_html = '<span class="w3d-badge" data-w3d-qa="clean">✓ 0 端口冲突</span>'
    w3d_glb_badge = (
        f'WebGL 3D 实物渲染 · 已加载 {w3d_glb_count} 个 .glb 精模'
        if w3d_glb_count > 0
        else f'WebGL 3D 实物渲染 · {w3d_summary.get("module_count", 0)} 个模块 / {w3d_summary.get("conductor_count", 0)} 根导线'
    )
    w3d_cards_title = "防反接端口接线卡片（按颜色直插即可，点击卡片高亮 3D 线束）" if w3d_is_grove else "外设模块引脚接线卡片（点击卡片高亮 3D 线束）"
    w3d_card_items_html = []
    for c in w3d_cards:
        c_nets_attr = html.escape(json.dumps(c.get("nets") or [], ensure_ascii=False))
        c_mode_lbl = "Grove 4-Pin 防反接直插" if c.get("cable_mode") == "grove_4pin" else "COTS 飞线 / 接插件"
        c_port_prefix = "Shield 端口" if c.get("cable_mode") == "grove_4pin" else "主控引脚"
        c_sku_html = f'<div class="w3d-card-meta">SKU: {html.escape(str(c["sku"]))}</div>' if c.get("sku") else (
            f'<div class="w3d-card-meta">{html.escape(str(c["subtitle"]))}</div>' if c.get("subtitle") else f'<div class="w3d-card-meta">{c_mode_lbl}</div>'
        )
        c_bars = "".join(
            f'<i class="w3d-wire-seg" style="background:{html.escape(str(col))};"></i>'
            for col in (c.get("wire_colors") or [])
        )
        w3d_card_items_html.append(
            f'<button type="button" class="w3d-card" data-w3d-card="{html.escape(str(c["id"]))}" data-w3d-nets="{c_nets_attr}">'
            f'<div class="w3d-card-top">'
            f'<div class="w3d-card-name">{html.escape(str(c["name"]))}</div>'
            f'<span class="w3d-volt">{html.escape(str(c.get("voltage", "3.3V")))}</span>'
            f'</div>'
            f'<div class="w3d-card-port">{c_port_prefix}: <strong>{html.escape(str(c.get("port_label", "—")))}</strong></div>'
            f'<div class="w3d-card-foot">{c_sku_html}<span class="w3d-wires-bar">{c_bars}</span></div>'
            f'</button>'
        )
    w3d_cards_block_html = (
        f'<div class="w3d-cards-wrap">'
        f'<div class="w3d-cards-h">{w3d_cards_title}</div>'
        f'<div class="w3d-cards">{ "".join(w3d_card_items_html) }</div>'
        f'</div>'
    ) if w3d_card_items_html else ""

    wiring_3d_pane = f"""
    <div id="wiring3dPane" style="display:{'block' if default_wiring_3d else 'none'};">
      <div id="w3dStage" class="w3d-stage">
        <div class="w3d-topbar">
          <div class="w3d-topbar-l">
            <span class="w3d-badge">{w3d_glb_badge}</span>
            {w3d_qa_badge_html}
            <button type="button" id="btnW3dReset" class="w3d-btn">复位视角</button>
            <button type="button" id="btnW3dExpand" class="w3d-btn">⛶ 全屏查看</button>
          </div>
          <div class="w3d-legend">{w3d_legend_bar_html}</div>
        </div>
        <div class="w3d-canvas-wrap">
          <canvas id="w3dCanvas"></canvas>
          <div id="w3dLabels" class="w3d-labels"></div>
        </div>
      </div>
      {w3d_cards_block_html}
      <details class="w3d-details">
        <summary>📋 查看单根线束长度与高亮筛选（共 {w3d_summary.get('conductor_count', 0)} 根导线 · 总长约 {w3d_summary.get('total_wire_length_mm', 0)} mm）</summary>
        <div id="w3dLegend" style="display:flex;flex-wrap:wrap;gap:6px;margin-top:10px;"></div>
      </details>
    </div>
    """ if has_wiring_3d else ""
    wiring_2d_pane = f'<div id="wiring2dPane" class="svg-stage" style="display:{"none" if default_wiring_3d else "block"};">{wiring_svg}</div>' if has_wiring_2d else ""

    pcb_sec_title = (
        "COTS 主控 / 板卡接口与焊盘参考（非自制 PCB）"
        if is_cots_pcb
        else "电路原理图与双面覆铜 PCB 蓝图（KiCad 9 原生导出）"
    )
    pcb_tab_dual = "顶/底并排" if is_cots_pcb else "双面并排"
    pcb_tab_fcu = "仅顶面" if is_cots_pcb else "仅 F.Cu 顶层"
    pcb_tab_bcu = "仅底面" if is_cots_pcb else "仅 B.Cu 底层"
    pcb_default_sub = (
        "COTS 板卡接口参考（无自制 PCB / 无 Gerber / 无 DRC）"
        if is_cots_pcb
        else "KiCad 9 原生导出覆铜蓝图"
    )
    pcb_pending_html = (
        '<div class="pending-stage"><strong>⏳ 等待 Stage 3–4 点亮 · COTS 板卡接口参考图</strong>完成实测尺寸与接线约束锁定后，顶/底面接口参考图将自动点亮。</div>'
        if is_cots_pcb
        else '<div class="pending-stage"><strong>⏳ 等待 Stage 3–4 点亮 · KiCad 9 双面覆铜 PCB 蓝图</strong>完成原理图 ERC 与 2 层 PCB 布线铺铜（DRC 0 错误）后，F.Cu / B.Cu 蓝图与 Gerber 制造包将自动点亮。</div>'
    )
    w3d_warn_html = f'<span class="w3d-warn">⚡ {html.escape(w3d_power_warn)}</span>' if w3d_power_warn else ""

    if cots_wiring_promotes_sec03:
        cots_sec03_title = (
            "Grove 3D 实物防反接接线图（无自制 PCB · 纯 COTS）"
            if w3d_is_grove
            else "COTS 3D 实物接线图与端口卡片（无自制 PCB · 免打板）"
        )
        pcb_or_cots_sec03_html = f"""
  <section class="sec" id="sec-pcb">
    <div class="sec-h">
      <h2 class="sec-title"><span class="sec-num">03</span> {cots_sec03_title}</h2>
      <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
        {w3d_warn_html}
        {wiring_toggle_html}
      </div>
    </div>
    {sch_subblock_html}
    <p style="margin:0 0 12px;font-size:13px;color:var(--muted);">{html.escape(str(pcb.get("title", pcb_default_sub)))}</p>
    {wiring_3d_pane}
    {wiring_2d_pane}
  </section>
        """
        wiring_section_html = ""
    else:
        pcb_or_cots_sec03_html = f"""
  <section class="sec" id="sec-pcb">
    <div class="sec-h">
      <h2 class="sec-title"><span class="sec-num">03</span> {pcb_sec_title}</h2>
      <div class="tabs">
        <button class="tab-btn active" data-pcb="dual" type="button">{pcb_tab_dual}</button>
        <button class="tab-btn" data-pcb="fcu" type="button">{pcb_tab_fcu}</button>
        <button class="tab-btn" data-pcb="bcu" type="button">{pcb_tab_bcu}</button>
      </div>
    </div>
    {sch_subblock_html}
    <p style="margin:0 0 12px;font-size:13px;color:var(--muted);">{html.escape(str(pcb.get("title", pcb_default_sub)))}</p>
    {"" if has_pcb else pcb_pending_html}
    {pcb_board_bar_html}
    <div id="pcbView" style="{'' if has_pcb else 'display:none;'}">
      {pcb_groups_html}
    </div>
  </section>
        """
        wiring_section_html = f"""
  <section class="sec" id="sec-wiring">
    <div class="sec-h">
      <h2 class="sec-title"><span class="sec-num">04</span> 电子工程标准接线图（板外线束与接插件）</h2>
      <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;">
        {w3d_warn_html}
        <span style="font-size:12px;color:var(--muted);">{wiring_subtitle}</span>
        {wiring_toggle_html}
      </div>
    </div>
    {wiring_2d_pane}
    {wiring_3d_pane}
  </section>
        """ if (has_wiring_2d or has_wiring_3d) else ""

    page_title = title_en or title
    page = f"""<!DOCTYPE html>
<!-- fab-cockpit-builder:v1.5-multipage-cad -->
<html lang="{html.escape(m.get('language', 'zh-CN'))}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title data-zh-title="{html.escape(title)}" data-en-title="{html.escape(page_title)}">{html.escape(page_title)} · 柴火×Seeed 制造驾驶舱</title>
<style>
:root {{
  --bg: #F8F6F1; --card: #FFFFFF; --surface: #FFFFFF; --ink: #18181B; --muted: #52525B;
  --line: #E4E4E7; --border-strong: #D4D4D8; --brand: #0F766E;
  --accent: #D97706; --accent-soft: #FEF3C7;
  --green: #059669; --green-soft: #ECFDF5; --teal: #0F766E;
  --danger: #DC2626; --danger-soft: rgba(220, 38, 38, 0.08);
  --surface-soft: #F4F2EC; --code-bg: #F4F4F5;
  --canvas-bg: radial-gradient(circle at 50% 38%, #FFFFFF 0%, #F1EFEA 72%, #E5E1D8 100%);
  --shadow-ink: #18181B;
  --shadow-sm: 0 1px 2px rgba(24,24,27,0.04), 0 4px 12px rgba(24,24,27,0.03);
  --shadow-md: 0 2px 6px rgba(24,24,27,0.05), 0 12px 28px rgba(24,24,27,0.06);
  --font-mono: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace;
}}
html {{ scroll-behavior: smooth; }}
html[data-theme="dark"] {{
  --bg: #0B0F14; --card: #131922; --surface: #131922; --ink: #E6EDF3; --muted: #8B949E;
  --line: #262E3A; --border-strong: #364152; --brand: #2DD4BF;
  --accent: #F59E0B; --accent-soft: rgba(245, 158, 11, 0.14);
  --green: #34D399; --green-soft: rgba(52, 211, 153, 0.12); --teal: #2DD4BF;
  --danger: #F87171; --danger-soft: rgba(248, 113, 113, 0.13);
  --surface-soft: #1A222D; --code-bg: #1F2733;
  --canvas-bg: radial-gradient(circle at 50% 38%, #1E2633 0%, #131922 72%, #0B0F15 100%);
  --shadow-ink: #010409;
  --shadow-sm: 0 1px 2px rgba(0,0,0,0.28), 0 4px 14px rgba(0,0,0,0.22);
  --shadow-md: 0 4px 16px rgba(0,0,0,0.36), 0 14px 32px rgba(0,0,0,0.28);
}}
#fabThemeBtn {{
  position: fixed; top: 10px; right: 112px; z-index: 9998;
  height: 30px; display: inline-flex; align-items: center; gap: 4px;
  border: 1px solid var(--border-strong); border-radius: 999px;
  background: var(--card); color: var(--ink);
  padding: 0 11px; font-size: 12px; font-weight: 600;
  cursor: pointer; box-shadow: var(--shadow-sm);
  line-height: 1; transition: border-color .15s, color .15s;
}}
#fabThemeBtn:hover {{ border-color: var(--accent); color: var(--accent); }}
.cockpit-topbar {{
  position: sticky; top: 0; z-index: 9000; min-height: 50px;
  display: flex; align-items: center; gap: 12px;
  padding: 8px 214px 8px 20px;
  background: rgba(248, 246, 241, 0.86);
  backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
  border-bottom: 1px solid var(--line);
}}
html[data-theme="dark"] .cockpit-topbar {{ background: rgba(11, 15, 20, 0.84); }}
.topbar-brand {{
  font-size: 13px; font-weight: 800; color: var(--ink); text-decoration: none;
  white-space: nowrap; max-width: 240px; overflow: hidden; text-overflow: ellipsis;
  letter-spacing: -0.01em; flex-shrink: 0;
}}
.topbar-nav {{
  display: flex; align-items: center; gap: 4px; overflow-x: auto; flex: 1; min-width: 0;
  scrollbar-width: none;
}}
.topbar-nav::-webkit-scrollbar {{ display: none; }}
.topbar-link {{
  display: inline-flex; align-items: center; gap: 5px; white-space: nowrap;
  text-decoration: none; font-size: 12px; font-weight: 600; color: var(--muted);
  padding: 4px 10px; border-radius: 999px; border: 1px solid transparent;
  transition: background .15s, color .15s, border-color .15s;
}}
.topbar-link:hover {{ background: var(--surface-soft); color: var(--ink); }}
.topbar-link.active {{ background: var(--card); color: var(--ink); border-color: var(--border-strong); box-shadow: var(--shadow-sm); font-weight: 700; }}
.topbar-link .tb-num {{ font-family: var(--font-mono); font-size: 10.5px; opacity: 0.72; }}
.topbar-cta {{
  flex-shrink: 0; white-space: nowrap; text-decoration: none;
  font-size: 12px; font-weight: 700; padding: 4px 11px; border-radius: 999px;
  background: var(--teal); color: #FFFFFF; border: 1px solid var(--teal);
  transition: opacity .15s;
}}
.topbar-cta:hover {{ opacity: 0.9; }}
html[data-theme="dark"] .topbar-cta {{ color: #0B1117; }}
@media (max-width: 720px) {{
  .cockpit-topbar {{ padding: 8px 14px; padding-right: 196px; }}
  .topbar-brand, .topbar-cta {{ display: none; }}
}}
.stage-bar {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 14px; padding-top: 12px; border-top: 1px dashed var(--line); }}
.action-banner {{ background: var(--card); border: 1.5px solid var(--accent); border-left: 6px solid var(--accent); border-radius: 16px; padding: 18px 22px; margin-bottom: 22px; box-shadow: 0 4px 14px rgba(217, 119, 6, 0.10); }}
.action-banner-h {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 12px; }}
.action-banner-title {{ margin: 0; font-size: 16px; font-weight: 800; color: var(--ink); }}
.action-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 10px; }}
.act-item {{ background: var(--surface-soft); border: 1px solid var(--line); border-left: 4px solid var(--accent); border-radius: 10px; padding: 10px 12px; font-size: 13px; }}
.act-item.act-blocker {{ border-left-color: #DC2626; }}
.act-item.act-decision {{ border-left-color: #D97706; }}
.act-item.act-verify {{ border-left-color: #2563EB; }}
.act-item.act-procure {{ border-left-color: #0F766E; }}
.act-head {{ display: flex; align-items: center; gap: 7px; flex-wrap: wrap; margin-bottom: 4px; }}
.act-tag {{ display: inline-block; font-size: 11px; font-weight: 800; padding: 1px 7px; border-radius: 999px; color: #FFFFFF; }}
.act-tag.act-blocker {{ background: #DC2626; }}
.act-tag.act-decision {{ background: #D97706; }}
.act-tag.act-verify {{ background: #2563EB; }}
.act-tag.act-procure {{ background: #0F766E; }}
.act-detail {{ margin: 0 0 6px; font-size: 12.5px; color: var(--muted); line-height: 1.45; }}
.act-meta {{ font-size: 11.5px; font-weight: 600; color: var(--ink); opacity: 0.78; }}
html[data-theme="dark"] .action-banner {{ background: #1B1813; border-color: var(--accent); box-shadow: 0 6px 20px rgba(0,0,0,0.4); }}
html[data-theme="dark"] .act-item {{ background: var(--surface-soft); border-color: var(--line); }}
.stage-pill {{ display: inline-flex; align-items: center; gap: 5px; padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; border: 1px solid var(--line); background: var(--surface-soft); color: var(--muted); }}
.stage-pill.st-done {{ background: var(--green-soft); color: var(--green); border-color: var(--green); }}
.stage-pill.st-cur {{ background: var(--accent-soft); color: var(--accent); border-color: var(--accent); }}
.prd-grid {{ display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 14px; }}
.prd-box {{
  grid-column: span 6;
  background: var(--surface-soft); border: 1px solid var(--line); border-radius: 14px;
  padding: 16px 18px; font-size: 13.5px; line-height: 1.68;
}}
.prd-box.prd-goal {{
  grid-column: span 12;
  background: var(--card); border-left: 4px solid var(--teal);
  box-shadow: var(--shadow-sm);
}}
.prd-box.prd-states {{ grid-column: span 12; }}
.prd-box.prd-scope-in {{ grid-column: span 7; border-top: 3px solid var(--green); }}
.prd-box.prd-scope-out {{ grid-column: span 5; border-top: 3px solid var(--danger); }}
@media (max-width: 860px) {{
  .prd-box, .prd-box.prd-scope-in, .prd-box.prd-scope-out {{ grid-column: span 12; }}
}}
.prd-h {{
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  margin-bottom: 10px; padding-bottom: 8px; border-bottom: 1px solid var(--line);
}}
.prd-box h4 {{ margin: 0; font-size: 13px; font-weight: 700; color: var(--ink); letter-spacing: 0.02em; }}
.prd-tag {{
  font-family: var(--font-mono); font-size: 11px; font-weight: 700;
  padding: 2px 8px; border-radius: 999px; background: var(--card);
  border: 1px solid var(--line); color: var(--muted);
}}
.prd-tag-ok {{ background: var(--green-soft); color: var(--green); border-color: rgba(5,150,105,0.28); }}
.prd-tag-no {{ background: var(--danger-soft); color: var(--danger); border-color: rgba(220,38,38,0.28); }}
.prd-goal-p {{ margin: 0; font-size: 14px; line-height: 1.75; color: var(--ink); max-width: 96ch; }}
.state-flow {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(195px, 1fr)); gap: 10px; }}
.state-node {{
  background: var(--card); border: 1px solid var(--line); border-radius: 11px;
  padding: 11px 13px; display: flex; flex-direction: column; gap: 6px;
  transition: border-color .15s, transform .15s;
}}
.state-node:hover {{ border-color: var(--border-strong); transform: translateY(-1px); }}
.state-head {{ display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }}
.state-code {{
  font-family: var(--font-mono); font-size: 11px; font-weight: 800;
  padding: 2px 7px; border-radius: 6px; letter-spacing: 0.03em;
}}
.st-tone-0 {{ background: rgba(15,118,110,0.14); color: #0F766E; }}
.st-tone-1 {{ background: rgba(37,99,235,0.13); color: #1D4ED8; }}
.st-tone-2 {{ background: rgba(217,119,6,0.15); color: #B45309; }}
.st-tone-3 {{ background: rgba(124,58,237,0.13); color: #6D28D9; }}
.st-tone-4 {{ background: rgba(100,116,139,0.16); color: #475569; }}
html[data-theme="dark"] .st-tone-0 {{ background: rgba(45,212,191,0.16); color: #5EEAD4; }}
html[data-theme="dark"] .st-tone-1 {{ background: rgba(96,165,250,0.16); color: #93C5FD; }}
html[data-theme="dark"] .st-tone-2 {{ background: rgba(251,191,36,0.18); color: #FCD34D; }}
html[data-theme="dark"] .st-tone-3 {{ background: rgba(167,139,250,0.18); color: #C4B5FD; }}
html[data-theme="dark"] .st-tone-4 {{ background: rgba(148,163,184,0.16); color: #CBD5E1; }}
.state-name {{ font-size: 12.5px; font-weight: 700; color: var(--ink); }}
.state-desc {{ font-size: 12.5px; color: var(--muted); line-height: 1.55; }}
.prd-list {{ list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 9px; }}
.prd-list li {{ position: relative; padding-left: 20px; font-size: 13px; line-height: 1.65; color: var(--ink); }}
.prd-scope-in .prd-list li::before {{
  content: "✓"; position: absolute; left: 0; top: 0; font-weight: 800; color: var(--green);
}}
.prd-scope-out .prd-list li {{ color: var(--muted); }}
.prd-scope-out .prd-list li::before {{
  content: "✕"; position: absolute; left: 0; top: 0; font-weight: 800; color: var(--danger); opacity: 0.85;
}}
.prd-lead {{ color: var(--ink); font-weight: 700; }}
.prd-box p {{ margin: 0; padding-left: 0; }}
.hw-mode-banner {{ display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-bottom: 12px; padding: 9px 14px; border-radius: 10px; background: var(--surface-soft); border: 1px solid var(--line); }}
.hw-mode-chip {{ font-size: 12.5px; font-weight: 700; color: var(--brand); }}
.hw-mode-sub {{ font-size: 12.5px; color: var(--muted); }}
.hw-route-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 12px; margin-bottom: 12px; }}
.hw-route-card {{ background: var(--surface-soft); border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; font-size: 12.5px; }}
.hw-route-card.active {{ border-color: var(--brand); box-shadow: 0 0 0 1px var(--brand); }}
.hw-route-hdr {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 8px; font-size: 13.5px; }}
.hw-route-active-tag {{ font-size: 11px; font-weight: 700; padding: 2px 8px; border-radius: 999px; background: rgba(16,185,129,0.14); color: #059669; }}
.hw-route-meta {{ display: flex; flex-wrap: wrap; gap: 6px 10px; color: var(--muted); font-size: 12px; margin-bottom: 6px; }}
.hw-route-note {{ margin: 4px 0 0; font-size: 12px; color: var(--muted); }}
.pf-details {{ margin-bottom: 12px; border-radius: 10px; border: 1px solid var(--line); background: var(--surface-soft); overflow: hidden; }}
.pf-details summary {{ cursor: pointer; padding: 9px 14px; font-size: 13px; font-weight: 600; list-style: none; }}
.pf-details.pf-pass {{ border-color: rgba(16,185,129,0.35); }}
.pf-details.pf-pass summary {{ color: #059669; }}
.pf-details.pf-warn {{ border-color: rgba(245,158,11,0.45); background: rgba(245,158,11,0.06); }}
.pf-details.pf-warn summary {{ color: #B45309; }}
.pf-details.pf-fail {{ border-color: rgba(239,68,68,0.45); background: rgba(239,68,68,0.06); }}
.pf-details.pf-fail summary {{ color: #DC2626; }}
.pf-body {{ padding: 0 14px 12px; font-size: 12.5px; }}
.pf-body p {{ margin: 0; color: var(--muted); }}
.pf-issue {{ padding: 8px 10px; margin-top: 6px; border-radius: 8px; background: var(--surface); border: 1px solid var(--line); }}
.pf-rule {{ display: inline-block; font-size: 11px; font-weight: 700; margin-right: 8px; padding: 1px 6px; border-radius: 6px; background: rgba(245,158,11,0.16); color: #B45309; }}
.pf-sev-fail .pf-rule, .pf-sev-error .pf-rule {{ background: rgba(239,68,68,0.16); color: #DC2626; }}
.pf-fix {{ margin-top: 4px; font-size: 12px; color: var(--muted); }}
.bom-slots-wrap {{ margin-top: 14px; }}
.bom-slots-hdr {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 8px; margin-bottom: 8px; font-size: 13px; }}
.bom-slots-hdr span {{ font-size: 12px; color: var(--muted); }}
.slot-model-slug {{ font-size: 11px; color: var(--muted); margin-top: 2px; }}
.ev-pill {{ display: inline-block; font-size: 11px; font-weight: 600; padding: 2px 7px; border-radius: 999px; background: rgba(2,132,199,0.12); color: #0284C7; }}
.alt-cell {{ display: flex; flex-wrap: wrap; gap: 4px; }}
.alt-chip {{ display: inline-block; font-size: 11.5px; padding: 2px 7px; border-radius: 6px; background: var(--surface-soft); border: 1px solid var(--line); color: var(--muted); }}
.render-fallback-banner {{ background: var(--accent-soft); border: 1px solid var(--accent); border-left: 4px solid var(--accent); border-radius: 10px; padding: 12px 14px; margin-bottom: 14px; font-size: 13px; }}
.rfb-title {{ font-weight: 800; color: var(--ink); margin-bottom: 4px; }}
.rfb-desc {{ margin: 0 0 6px; color: var(--muted); font-size: 12.5px; line-height: 1.45; }}
.rfb-cmd {{ font-size: 12px; color: var(--ink); line-height: 1.5; word-break: break-all; }}
.concept-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 16px; }}
.concept-card {{ background: var(--card); border: 1.5px solid var(--line); border-radius: 14px; overflow: hidden; display: flex; flex-direction: column; transition: border-color .15s, transform .15s; cursor: pointer; }}
.concept-card:hover {{ transform: translateY(-2px); border-color: var(--accent); }}
.concept-card.selected {{ border: 2px solid var(--teal); box-shadow: 0 0 0 3px rgba(15, 118, 110, 0.14); }}
.concept-img {{ position: relative; aspect-ratio: 4 / 3; background: var(--surface-soft); overflow: hidden; border-bottom: 1px solid var(--line); }}
.concept-img img {{ width: 100%; height: 100%; object-fit: cover; display: block; }}
.concept-lens-bar {{ position: absolute; left: 8px; right: 8px; bottom: 8px; display: flex; gap: 4px; flex-wrap: wrap; background: rgba(15, 23, 42, 0.74); backdrop-filter: blur(6px); padding: 4px; border-radius: 8px; }}
.lens-btn {{ border: 0; background: transparent; color: #E2E8F0; font-size: 11px; font-weight: 600; padding: 4px 8px; border-radius: 6px; cursor: pointer; transition: background .15s, color .15s; }}
.lens-btn:hover {{ background: rgba(255,255,255,0.14); }}
.lens-btn.active {{ background: #F59E0B; color: #111827; }}
.diag-hud {{ background: rgba(127, 29, 29, 0.86) !important; border: 1px solid rgba(248, 113, 113, 0.45); flex-wrap: wrap; gap: 6px; align-items: center; }}
.diag-chip {{ border: 1px solid rgba(254, 202, 202, 0.45); background: rgba(185, 28, 28, 0.55); color: #FEF2F2; font-size: 11px; font-weight: 600; padding: 3px 8px; border-radius: 999px; cursor: pointer; }}
.diag-chip.warn {{ background: rgba(180, 83, 9, 0.55); border-color: rgba(253, 230, 138, 0.45); }}
.diag-chip.active {{ background: #EF4444; color: #fff; box-shadow: 0 0 0 2px rgba(254, 202, 202, 0.7); }}
.concept-body {{ padding: 14px 16px; display: flex; flex-direction: column; flex: 1; }}
.concept-body h3 {{ margin: 0 0 6px; font-size: 16px; }}
.concept-desc {{ margin: 0 0 10px; font-size: 13px; color: var(--muted); }}
.concept-list {{ margin: 0; padding: 0; list-style: none; font-size: 12.5px; display: flex; flex-direction: column; gap: 4px; }}
.concept-list .pro {{ color: var(--green); }}
.concept-list .con {{ color: var(--accent); }}
.concept-meta {{ margin-top: auto; padding-top: 10px; font-size: 12px; color: var(--muted); border-top: 1px dashed var(--line); }}
.pending-stage {{ border: 1.5px dashed var(--line); border-radius: 12px; background: var(--surface-soft); padding: 26px 20px; text-align: center; color: var(--muted); font-size: 13.5px; }}
.pending-stage strong {{ display: block; color: var(--ink); font-size: 15px; margin-bottom: 6px; }}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans SC", "Inter", sans-serif;
  background: var(--bg); color: var(--ink); line-height: 1.65;
  -webkit-font-smoothing: antialiased;
}}
.wrap {{ max-width: 1320px; margin: 0 auto; padding: 22px 22px 72px; }}
.hero {{
  position: relative; overflow: hidden;
  background: var(--card); border: 1px solid var(--line); border-radius: 18px;
  padding: 26px 30px; box-shadow: var(--shadow-md); margin-bottom: 22px;
}}
.hero::before {{
  content: ""; position: absolute; left: 0; right: 0; top: 0; height: 3px;
  background: linear-gradient(90deg, var(--accent), var(--teal));
}}
.kicker {{ font-size: 11.5px; font-weight: 700; letter-spacing: 0.08em; color: var(--accent); text-transform: uppercase; }}
h1 {{ margin: 6px 0 8px; font-size: 27px; line-height: 1.24; letter-spacing: -0.02em; }}
.sub {{ margin: 0 0 16px; color: var(--muted); font-size: 14.5px; line-height: 1.6; max-width: 82ch; }}
.badges {{ display: flex; flex-wrap: wrap; gap: 7px; }}
.badge {{
  display: inline-flex; align-items: center; font-size: 12px; font-weight: 600;
  padding: 4px 11px; border-radius: 999px; border: 1px solid var(--border-strong);
  background: var(--surface-soft); color: var(--ink);
}}
.badge-ok {{ background: var(--green-soft); color: #065F46; border-color: rgba(5,150,105,0.32); }}
.badge-warn {{ background: var(--accent-soft); color: #92400E; border-color: rgba(217,119,6,0.34); }}
html[data-theme="dark"] .badge-ok {{ color: #6EE7B7; }}
html[data-theme="dark"] .badge-warn {{ color: #FCD34D; }}
.meta-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; margin-top: 18px; padding-top: 16px; border-top: 1px solid var(--line); }}
.meta-box {{ background: var(--surface-soft); border: 1px solid var(--line); border-radius: 12px; padding: 11px 14px; }}
.meta-k {{ font-size: 11px; color: var(--muted); font-weight: 600; letter-spacing: 0.03em; }}
.meta-v {{ font-size: 13px; font-weight: 600; margin-top: 3px; font-variant-numeric: tabular-nums; }}
.sec {{
  scroll-margin-top: 66px;
  background: var(--card); border: 1px solid var(--line); border-radius: 18px;
  padding: 24px 28px; margin-bottom: 22px; box-shadow: var(--shadow-sm);
}}
html[data-theme="dark"] .hero, html[data-theme="dark"] .sec {{
  box-shadow: inset 0 1px 0 rgba(255,255,255,0.04), var(--shadow-sm);
}}
.sec-h {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 16px; }}
.sec-title {{ font-size: 18px; font-weight: 800; display: flex; align-items: center; gap: 10px; margin: 0; letter-spacing: -0.01em; }}
.sec-num {{
  background: var(--accent-soft); color: #92400E; border: 1px solid rgba(217,119,6,0.32);
  border-radius: 8px; padding: 2px 8px; font-size: 12px; font-family: var(--font-mono); font-variant-numeric: tabular-nums;
}}
html[data-theme="dark"] .sec-num {{ color: #FCD34D; border-color: rgba(245,158,11,0.38); }}
.viewport-grid {{ display: grid; grid-template-columns: minmax(0, 1fr) 336px; gap: 16px; transition: grid-template-columns 0.18s ease; }}
.viewport-grid.sidebar-collapsed {{ grid-template-columns: minmax(0, 1fr) 0px; gap: 0; }}
.viewport-grid.sidebar-collapsed .part-list-wrap {{ display: none; }}
.viewport-grid.expanded {{ position: fixed; inset: 12px; z-index: 9990; background: var(--card); padding: 12px; border-radius: 14px; border: 2px solid var(--ink); box-shadow: 0 24px 64px rgba(0,0,0,0.45); }}
.viewport-grid.expanded .canvas-box, .viewport-grid.expanded #cad3d {{ height: calc(100vh - 52px); min-height: calc(100vh - 52px); }}
.viewport-grid.expanded .part-list-wrap {{ max-height: calc(100vh - 52px); }}
@media (max-width: 960px) {{ .viewport-grid {{ grid-template-columns: 1fr; }} }}
.canvas-box {{ position: relative; background: var(--canvas-bg); border-radius: 12px; overflow: hidden; border: 1.5px solid var(--ink); min-height: 560px; user-select: none; }}
#cad3d {{ width: 100%; height: 560px; display: block; cursor: grab; touch-action: none; }}
#cad3d:active {{ cursor: grabbing; }}
#cad3d.measure-cursor {{ cursor: crosshair; }}
#cadGizmo {{ position: absolute; right: 14px; bottom: 78px; width: 76px; height: 76px; pointer-events: auto; cursor: pointer; }}
.cam-bar {{ position: absolute; top: 10px; left: 10px; right: 10px; display: flex; gap: 5px; flex-wrap: wrap; align-items: center; pointer-events: none; }}
.cam-bar button {{ pointer-events: auto; background: rgba(255,255,255,0.92); color: var(--ink); border: 1px solid #A1A1AA; border-radius: 7px; padding: 3px 8px; cursor: pointer; font-size: 11.5px; font-weight: 600; backdrop-filter: blur(4px); }}
.cam-bar button:hover {{ background: var(--accent-soft); border-color: var(--ink); }}
.cam-bar button.on {{ background: var(--teal); color: #FFFFFF; border-color: var(--teal); }}
.cam-sep {{ width: 1px; height: 16px; background: rgba(161,161,170,0.55); margin: 0 2px; }}
.cad-hover-tip {{ position: absolute; pointer-events: none; z-index: 25; display: none; background: rgba(24,24,27,0.92); color: #FAFAFA; border: 1px solid rgba(255,255,255,0.18); border-radius: 7px; padding: 4px 8px; font-size: 11.5px; line-height: 1.35; box-shadow: 0 6px 16px rgba(0,0,0,0.28); white-space: nowrap; }}
.cad-measure-bar {{ position: absolute; left: 12px; top: 46px; z-index: 20; display: none; align-items: center; gap: 8px; flex-wrap: wrap; background: rgba(15, 118, 110, 0.94); color: #FFFFFF; border-radius: 8px; padding: 5px 10px; font-size: 12px; font-weight: 700; box-shadow: 0 4px 12px rgba(0,0,0,0.22); }}
.cad-measure-bar.show {{ display: flex; }}
.cad-measure-bar button {{ background: rgba(255,255,255,0.18); color: #FFF; border: 1px solid rgba(255,255,255,0.45); border-radius: 5px; padding: 2px 7px; font-size: 11px; font-weight: 700; cursor: pointer; }}
.clip-panel {{ position: absolute; left: 12px; bottom: 58px; z-index: 18; display: none; align-items: center; gap: 6px; flex-wrap: wrap; background: rgba(24,24,27,0.92); color: #F4F4F5; border: 1px solid #52525B; border-radius: 9px; padding: 6px 10px; font-size: 11.5px; backdrop-filter: blur(6px); }}
.clip-panel.show {{ display: flex; }}
.clip-panel button {{ background: #27272A; color: #FAFAFA; border: 1px solid #52525B; border-radius: 5px; padding: 2px 7px; font-size: 11px; font-weight: 700; cursor: pointer; }}
.clip-panel button.on {{ background: var(--accent); color: #18181B; border-color: var(--accent); }}
.clip-val {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; min-width: 68px; text-align: right; color: #FDE68A; font-weight: 700; }}
.part-inspector {{ position: absolute; left: 12px; top: 46px; right: 12px; display: none; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; background: rgba(255,255,255,0.95); border: 1.5px solid var(--ink); border-radius: 10px; padding: 7px 12px; box-shadow: 0 4px 14px rgba(24,24,27,0.12); font-size: 12px; backdrop-filter: blur(6px); }}
.part-inspector.show {{ display: flex; }}
.pi-main {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
.pi-name {{ font-weight: 800; font-size: 13px; color: var(--ink); }}
.pi-dims {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; background: var(--bg); border: 1px solid var(--line); border-radius: 6px; padding: 1px 6px; color: var(--muted); }}
.pi-actions {{ display: flex; gap: 5px; flex-wrap: wrap; }}
.pi-actions button, .pi-actions a {{ text-decoration: none; background: #FFF; color: var(--ink); border: 1px solid #A1A1AA; border-radius: 6px; padding: 3px 8px; font-size: 11px; font-weight: 700; cursor: pointer; }}
.pi-actions button:hover, .pi-actions a:hover {{ background: var(--accent-soft); border-color: var(--ink); }}
.pi-actions button.on {{ background: var(--teal); color: #FFF; border-color: var(--teal); }}
.hud-stack {{ position: absolute; left: 10px; bottom: 10px; right: 10px; z-index: 15; display: flex; flex-direction: column; gap: 6px; pointer-events: none; }}
.hud {{ display: flex; flex-wrap: wrap; gap: 6px; align-items: center; background: rgba(24,24,27,0.88); color: #F4F4F5; padding: 7px 10px; border-radius: 10px; font-size: 11.5px; backdrop-filter: blur(4px); pointer-events: auto; }}
.kin-hud {{ background: rgba(15, 23, 42, 0.92); border: 1px solid rgba(45, 212, 191, 0.45); }}
.kin-tag {{ font-size: 11px; font-weight: 800; color: #2DD4BF; letter-spacing: 0.02em; }}
.kin-coupled {{ font-size: 11px; color: #FDE68A; font-variant-numeric: tabular-nums; padding: 1px 6px; border-radius: 5px; background: rgba(251, 191, 36, 0.14); }}
.step-chip-ctx {{ border-color: var(--teal); border-style: dashed; }}
.step-chip-hw {{ border-color: var(--line); background: var(--surface-soft); color: var(--muted); cursor: default; font-weight: 600; }}
.hud button {{ background: #27272A; color: #FAFAFA; border: 1px solid #52525B; border-radius: 6px; padding: 3px 8px; cursor: pointer; font-size: 11.5px; }}
.hud button:hover {{ border-color: #D4D4D8; }}
.hud button.on {{ background: var(--accent); color: #18181B; border-color: var(--accent); font-weight: 700; }}
.hud select {{ background: #27272A; color: #FAFAFA; border: 1px solid #52525B; border-radius: 6px; padding: 2px 5px; font-size: 11px; }}
.part-list-wrap {{ display: flex; flex-direction: column; max-height: 560px; }}
.part-search-row {{ display: flex; gap: 6px; margin-bottom: 6px; align-items: center; }}
#partSearch {{ flex: 1; min-width: 0; border: 1px solid var(--line); border-radius: 7px; padding: 5px 8px; font-size: 12px; background: var(--bg); color: var(--ink); }}
#partSearch:focus {{ outline: none; border-color: var(--accent); }}
.part-list-bar {{ display: flex; align-items: center; justify-content: space-between; gap: 6px; margin-bottom: 6px; font-size: 11px; color: var(--muted); }}
.cat-eye {{ background: none; border: none; cursor: pointer; font-size: 11px; color: var(--teal); padding: 0 4px; font-weight: 700; }}
/* Interactive 1:1 Engineering Cross-Section SVG Viewer */
.sec-svg-wrap {{ margin-top: 18px; padding-top: 14px; border-top: 1px dashed var(--line); }}
.sec-svg-bar {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; }}
.sec-svg-bar-l {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
.sec-svg-tabs {{ display: flex; gap: 5px; flex-wrap: wrap; }}
.sec-tab-btn {{ background: var(--surface-soft); color: var(--ink); border: 1px solid var(--line); border-radius: 999px; padding: 3px 10px; font-size: 11.5px; font-weight: 700; cursor: pointer; }}
.sec-tab-btn.active {{ background: var(--teal); color: #FFF; border-color: var(--teal); }}
.sec-svg-tools {{ display: flex; align-items: center; gap: 5px; flex-wrap: wrap; }}
.sec-svg-tools button {{ background: var(--bg); color: var(--ink); border: 1px solid var(--line); border-radius: 6px; padding: 3px 8px; font-size: 11.5px; font-weight: 700; cursor: pointer; }}
.sec-svg-tools button:hover {{ border-color: var(--accent); background: var(--accent-soft); }}
.sec-svg-tools button.on {{ background: var(--teal); color: #FFF; border-color: var(--teal); }}
.sec-coord {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; color: var(--muted); background: var(--surface-soft); border: 1px solid var(--line); border-radius: 6px; padding: 3px 8px; }}
.sec-sync-badge {{ font-size: 11px; font-weight: 700; color: #92400E; background: var(--accent-soft); border: 1px solid var(--accent); border-radius: 999px; padding: 2px 8px; }}
.sec-svg-viewport {{ position: relative; border: 1.5px solid var(--line); border-radius: 12px; background: #FBF8F1; overflow: hidden; height: 420px; cursor: grab; user-select: none; touch-action: none; }}
.sec-svg-viewport:active {{ cursor: grabbing; }}
.sec-svg-viewport.caliper-on {{ cursor: crosshair; }}
.sec-svg-canvas {{ position: absolute; left: 0; top: 0; transform-origin: 0 0; will-change: transform; }}
.sec-svg-pane svg {{ display: block; max-width: none; height: auto; }}
.sec-measure-overlay {{ position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; z-index: 5; }}
.part-list-bar button {{ background: var(--bg); border: 1px solid var(--ink); border-radius: 6px; padding: 2px 8px; font-size: 11px; font-weight: 700; cursor: pointer; color: var(--ink); }}
.part-list-bar button:hover {{ background: var(--accent-soft); }}
.part-list {{ display: flex; flex-direction: column; gap: 6px; overflow-y: auto; padding-right: 2px; flex: 1; }}
.cat-hdr {{ font-size: 11px; font-weight: 800; color: var(--teal); text-transform: uppercase; letter-spacing: 0.04em; margin: 6px 0 2px; display: flex; justify-content: space-between; }}
.part-item {{ border: 1px solid var(--line); border-radius: 10px; padding: 8px 10px; cursor: pointer; transition: 0.15s; background: var(--bg); }}
.part-item:hover {{ border-color: #A1A1AA; }}
.part-item.active {{ border-color: var(--ink); background: var(--accent-soft); box-shadow: 2px 2px 0 var(--ink); }}
.part-item.solo {{ border-color: var(--teal); background: #CCFBF1; box-shadow: 2px 2px 0 var(--teal); }}
.part-item.hidden-part {{ opacity: 0.45; background: #F4F4F5; }}
.part-item.hw-static {{ cursor: default; opacity: 0.92; }}
.part-head {{ display: flex; align-items: center; justify-content: space-between; gap: 6px; font-size: 13px; font-weight: 700; }}
.part-tools {{ display: inline-flex; align-items: center; gap: 4px; flex-shrink: 0; }}
.pt-btn {{ background: #FFF; border: 1px solid #D4D4D8; border-radius: 5px; padding: 1px 5px; font-size: 11px; cursor: pointer; line-height: 1.3; color: var(--ink); }}
.pt-btn:hover {{ border-color: var(--ink); background: var(--accent-soft); }}
.pt-btn.on {{ background: var(--teal); color: #FFF; border-color: var(--teal); }}
.swatch {{ width: 11px; height: 11px; border-radius: 3px; border: 1px solid var(--ink); display: inline-block; margin-right: 6px; flex-shrink: 0; }}
.part-meta {{ font-size: 11px; color: var(--muted); margin-top: 2px; }}
.st-pill {{ font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 999px; border: 1px solid #D4D4D8; background: #FFF; color: #52525B; white-space: nowrap; }}
.st-pill.done {{ background: var(--green-soft); color: #065F46; border-color: #6EE7B7; }}
.st-pill.curr {{ background: var(--teal); color: #FFFFFF; border-color: var(--teal); }}
.step-panel {{ margin-top: 14px; border: 1.5px solid var(--ink); border-radius: 12px; padding: 14px 16px; background: var(--bg); }}
.step-top {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }}
.step-title {{ font-size: 13px; font-weight: 800; color: var(--teal); }}
.step-btns {{ display: flex; gap: 5px; flex-wrap: wrap; }}
.step-btns button {{ min-width: 30px; height: 28px; border-radius: 7px; border: 1px solid #A1A1AA; background: #FFF; color: var(--ink); font-weight: 700; font-size: 12px; cursor: pointer; }}
.step-btns button.active {{ background: var(--teal); color: #FFF; border-color: var(--teal); }}
.step-body {{ display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; }}
.step-desc-wrap {{ flex: 1; min-width: 240px; }}
.step-chips {{ display: flex; flex-wrap: wrap; gap: 6px; }}
.step-chip {{ font-size: 12px; font-weight: 600; padding: 3px 9px; border-radius: 999px; border: 1px solid var(--ink); background: #FFF; color: var(--ink); cursor: pointer; }}
.step-chip.active {{ background: var(--accent-soft); color: var(--ink); box-shadow: 1px 1px 0 var(--ink); }}
.step-nav {{ display: flex; gap: 8px; flex-wrap: wrap; }}
.step-nav button {{ border: 1.5px solid var(--ink); border-radius: 8px; padding: 6px 12px; font-size: 12px; font-weight: 700; background: #FFF; color: var(--ink); cursor: pointer; }}
.step-nav button.primary {{ background: var(--teal); color: #FFF; border-color: var(--teal); }}
.tabs {{ display: flex; gap: 8px; flex-wrap: wrap; }}
.tab-btn {{ background: var(--bg); color: var(--ink); border: 1.5px solid var(--ink); border-radius: 8px; padding: 5px 12px; font-size: 13px; font-weight: 700; cursor: pointer; }}
.tab-btn.active {{ background: var(--ink); color: #FFFFFF; }}
.svg-stage {{ border: 1px solid var(--line); border-radius: 12px; background: #FFFFFF; padding: 14px; overflow: auto; text-align: center; }}
.svg-stage svg {{ max-width: 100%; height: auto; display: inline-block; }}
.pcb-board-bar {{ display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }}
.board-btn {{ background: var(--surface-soft); color: var(--ink); border: 1px solid var(--line); border-radius: 999px; padding: 4px 12px; font-size: 12.5px; font-weight: 700; cursor: pointer; }}
.board-btn:hover {{ border-color: var(--accent); }}
.board-btn.active {{ background: var(--teal); color: #FFFFFF; border-color: var(--teal); }}
.pcb-board-group + .pcb-board-group {{ margin-top: 16px; padding-top: 14px; border-top: 1px dashed var(--line); }}
.pcb-board-hdr {{ display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 8px; margin-bottom: 8px; font-size: 13.5px; }}
.pcb-board-hdr span {{ font-size: 12px; color: var(--muted); }}
.pcb-dual {{ display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }}
@media (max-width: 820px) {{ .pcb-dual {{ grid-template-columns: 1fr; }} }}
.pcb-pane {{ border: 1px solid var(--line); border-radius: 10px; padding: 10px; background: #FFFFFF; }}
.pcb-pane h4 {{ margin: 0 0 8px; font-size: 13px; color: var(--muted); }}
table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
th, td {{ border-bottom: 1px solid var(--line); padding: 8px 10px; text-align: left; }}
th {{ background: var(--bg); font-weight: 700; }}
code {{ background: #F4F4F5; padding: 1px 5px; border-radius: 4px; font-size: 12px; }}
.chk-list {{ display: flex; flex-direction: column; gap: 8px; }}
.chk-row {{ display: flex; align-items: center; gap: 10px; padding: 9px 12px; border: 1px solid var(--line); border-radius: 10px; cursor: pointer; background: var(--bg); font-size: 13px; }}
.chk-gate {{ font-weight: 800; background: var(--ink); color: #FFF; padding: 2px 7px; border-radius: 6px; font-size: 11px; }}
/* v1.5 Manufacturing Readiness Gate & Structured Delivery Matrix */
.readiness-banner {{ border-radius: 16px; padding: 18px 22px; margin-bottom: 22px; border: 2px solid var(--ink); background: var(--card); }}
.readiness-banner.rg-ready {{ background: var(--green-soft); border-color: var(--green); }}
.readiness-banner.rg-conditional {{ background: var(--accent-soft); border-color: var(--accent); }}
.readiness-banner.rg-blocked {{ background: #FEE2E2; border-color: #DC2626; }}
.rg-top {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 14px; flex-wrap: wrap; }}
.rg-badge {{ display: inline-block; font-size: 12.5px; font-weight: 800; padding: 3px 10px; border-radius: 999px; background: var(--card); border: 1.5px solid currentColor; margin-bottom: 6px; }}
.rg-ready .rg-badge {{ color: var(--green); }}
.rg-conditional .rg-badge {{ color: #92400E; }}
.rg-blocked .rg-badge {{ color: #DC2626; }}
.rg-title {{ margin: 2px 0 4px; font-size: 17px; font-weight: 800; color: var(--ink); }}
.rg-summary {{ margin: 0; font-size: 13px; color: var(--ink); opacity: 0.88; }}
.rg-cta {{ text-decoration: none; background: var(--ink); color: #FFFFFF; border-radius: 10px; padding: 9px 15px; font-size: 13px; font-weight: 800; white-space: nowrap; align-self: center; }}
.rg-cta:hover {{ opacity: 0.9; }}
.rg-cols {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 10px; margin-top: 12px; }}
.rg-col {{ background: rgba(255,255,255,0.78); border: 1px solid rgba(24,24,27,0.12); border-radius: 10px; padding: 10px 12px; font-size: 12.5px; }}
.rg-col ul {{ margin: 4px 0 0; padding-left: 18px; }}
.rg-col li {{ margin: 2px 0; }}
.subpage-bar {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 14px; padding-top: 12px; border-top: 1px dashed rgba(24,24,27,0.22); }}
.subpage-bar-lbl {{ font-size: 12px; font-weight: 700; color: var(--ink); opacity: 0.8; }}
.subpage-link {{ text-decoration: none; font-size: 12.5px; font-weight: 700; color: var(--ink); background: var(--card); border: 1.5px solid var(--ink); border-radius: 999px; padding: 4px 12px; }}
.subpage-link:hover {{ background: var(--accent-soft); }}
.subpage-link.subpage-primary {{ background: var(--teal); color: #FFFFFF; border-color: var(--teal); }}
.table-wrap {{ overflow-x: auto; }}
.dl-group {{ margin-top: 14px; border: 1px solid var(--line); border-radius: 12px; overflow: hidden; background: var(--card); }}
.dl-group-h {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; padding: 9px 14px; background: var(--surface-soft); border-bottom: 1px solid var(--line); font-size: 13.5px; }}
.dl-group-h span {{ font-size: 12px; color: var(--muted); }}
.dl-table th {{ font-size: 12px; color: var(--muted); }}
.dl-table td {{ vertical-align: middle; }}
.dl-path {{ margin-top: 3px; }}
.dl-path code {{ font-size: 11.5px; word-break: break-all; }}
.dl-role {{ font-size: 12.5px; color: var(--muted); }}
.dl-role-warn {{ color: #B45309; font-weight: 700; }}
.dl-col-size {{ white-space: nowrap; font-size: 12px; color: var(--muted); font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
.dl-col-act {{ white-space: nowrap; text-align: right; }}
.dl-btn {{ display: inline-block; text-decoration: none; color: var(--ink); background: var(--bg); border: 1.5px solid var(--ink); border-radius: 7px; padding: 4px 10px; font-size: 12px; font-weight: 700; }}
.dl-btn:hover {{ background: var(--accent-soft); }}
.dl-btn-page {{ background: var(--teal); color: #FFFFFF; border-color: var(--teal); }}
.dl-btn-page:hover {{ opacity: 0.92; background: var(--teal); color: #FFFFFF; }}
/* Studio Dark Mode Overrides (v1.4.1 — placed after base rules for guaranteed contrast) */
html[data-theme="dark"] .hero, html[data-theme="dark"] .sec {{ border-color: #30363D; box-shadow: 0 8px 24px rgba(0,0,0,0.35); }}
html[data-theme="dark"] .render-fallback-banner {{ background: #261D0D; border-color: var(--accent); }}
html[data-theme="dark"] .meta-box, html[data-theme="dark"] .part-list-wrap, html[data-theme="dark"] .step-panel, html[data-theme="dark"] .pcb-pane, html[data-theme="dark"] .prd-box, html[data-theme="dark"] .concept-card, html[data-theme="dark"] .pending-stage, html[data-theme="dark"] .doc-fold {{ background: var(--surface-soft); border-color: var(--line); }}
html[data-theme="dark"] .part-item, html[data-theme="dark"] .step-chip, html[data-theme="dark"] .step-nav button, html[data-theme="dark"] .dl-chip, html[data-theme="dark"] .chk-row {{ background: var(--card); color: var(--ink); border-color: var(--line); }}
html[data-theme="dark"] .part-item:hover, html[data-theme="dark"] .dl-chip:hover, html[data-theme="dark"] .step-chip:hover, html[data-theme="dark"] .step-nav button:hover {{ background: #21262D; border-color: var(--accent); }}
html[data-theme="dark"] .part-item.active, html[data-theme="dark"] .step-chip.active {{ background: #1E293B; color: var(--ink); border-color: var(--accent); box-shadow: 2px 2px 0 var(--accent); }}
html[data-theme="dark"] .part-item.solo {{ background: #103230; color: var(--ink); border-color: var(--teal); box-shadow: 2px 2px 0 var(--teal); }}
html[data-theme="dark"] .part-item.hidden-part {{ background: #11161D; opacity: 0.48; }}
html[data-theme="dark"] .cam-bar button {{ background: rgba(22, 27, 34, 0.92); color: var(--ink); border-color: #484F58; }}
html[data-theme="dark"] .cam-bar button:hover {{ background: #26303D; border-color: var(--accent); color: #FFFFFF; }}
html[data-theme="dark"] .cam-bar button.on {{ background: var(--teal); color: #0B1117; border-color: var(--teal); }}
html[data-theme="dark"] .part-inspector {{ background: rgba(22, 27, 34, 0.96); border-color: #484F58; box-shadow: 0 6px 18px rgba(0,0,0,0.45); }}
html[data-theme="dark"] .pi-actions button, html[data-theme="dark"] .pi-actions a {{ background: var(--surface-soft); color: var(--ink); border-color: #484F58; }}
html[data-theme="dark"] .pi-actions button:hover, html[data-theme="dark"] .pi-actions a:hover {{ background: #26303D; border-color: var(--accent); }}
html[data-theme="dark"] .pi-actions button.on {{ background: var(--teal); color: #0B1117; border-color: var(--teal); }}
html[data-theme="dark"] .pt-btn {{ background: var(--surface-soft); color: var(--ink); border-color: #484F58; }}
html[data-theme="dark"] .pt-btn:hover {{ background: #26303D; border-color: var(--accent); }}
html[data-theme="dark"] .pt-btn.on {{ background: var(--teal); color: #0B1117; border-color: var(--teal); }}
html[data-theme="dark"] .part-list-bar button {{ background: var(--card); color: var(--ink); border-color: #484F58; }}
html[data-theme="dark"] .st-pill {{ background: var(--surface-soft); color: #C9D1D9; border-color: #484F58; }}
html[data-theme="dark"] .st-pill.done {{ background: var(--green-soft); color: var(--green); border-color: var(--green); }}
html[data-theme="dark"] .st-pill.curr {{ background: var(--teal); color: #0B1117; border-color: var(--teal); }}
html[data-theme="dark"] .step-btns button {{ background: var(--card); color: var(--ink); border-color: #484F58; }}
html[data-theme="dark"] .step-btns button:hover {{ background: #26303D; border-color: var(--accent); }}
html[data-theme="dark"] .step-btns button.active {{ background: var(--teal); color: #0B1117; border-color: var(--teal); }}
html[data-theme="dark"] .step-nav button.primary {{ background: var(--teal); color: #0B1117; border-color: var(--teal); }}
html[data-theme="dark"] .tab-btn {{ background: var(--card); color: var(--ink); border-color: var(--line); }}
html[data-theme="dark"] .tab-btn.active {{ background: var(--accent); color: #111827; border-color: var(--accent); }}
html[data-theme="dark"] .board-btn {{ background: var(--card); color: var(--ink); border-color: var(--line); }}
html[data-theme="dark"] .board-btn.active {{ background: var(--teal); color: #0B1117; border-color: var(--teal); }}
html[data-theme="dark"] .badge {{ border-color: var(--line); }}
html[data-theme="dark"] .badge-ok {{ background: var(--green-soft); color: var(--green); border-color: var(--green); }}
html[data-theme="dark"] .badge-warn {{ background: var(--accent-soft); color: var(--accent); border-color: var(--accent); }}
html[data-theme="dark"] .sec-num {{ background: var(--accent-soft); color: var(--accent); border-color: var(--accent); }}
html[data-theme="dark"] .chk-gate {{ background: var(--accent); color: #111827; }}
html[data-theme="dark"] code {{ background: var(--code-bg); color: #FDE68A; }}
html[data-theme="dark"] .svg-stage {{ background: #FFFFFF; border-color: #30363D; }}
html[data-theme="dark"] .sec-svg-viewport {{ background: #131922; border-color: #30363D; }}
html[data-theme="dark"] .fab-section-svg .sec-bg {{ fill: #131922; }}
html[data-theme="dark"] .fab-section-svg .sec-title, html[data-theme="dark"] .fab-section-svg .sec-legend {{ fill: #E6EDF3; }}
html[data-theme="dark"] .fab-section-svg .sec-sub, html[data-theme="dark"] .fab-section-svg .sec-tick {{ fill: #8B949E; }}
html[data-theme="dark"] .fab-section-svg .sec-grid {{ stroke: #212A36; }}
html[data-theme="dark"] .fab-section-svg .sec-grid-maj {{ stroke: #2F3C4E; }}
html[data-theme="dark"] .fab-section-svg .sec-axis {{ stroke: #64748B; }}
html[data-theme="dark"] .fab-section-svg .sec-bed {{ stroke: #E6EDF3; }}
html[data-theme="dark"] .fab-section-svg .sec-dim {{ stroke: #2DD4BF; }}
html[data-theme="dark"] .fab-section-svg .sec-dim-txt {{ fill: #2DD4BF; }}
html[data-theme="dark"] .fab-section-svg .sec-cots-txt {{ fill: #E6EDF3; }}
html[data-theme="dark"] .sec-svg-tools button {{ background: var(--card); color: var(--ink); border-color: var(--line); }}
html[data-theme="dark"] .sec-svg-tools button.on {{ background: var(--teal); color: #0B1117; border-color: var(--teal); }}
html[data-theme="dark"] .sec-tab-btn {{ background: var(--card); color: var(--ink); border-color: var(--line); }}
html[data-theme="dark"] .sec-tab-btn.active {{ background: var(--teal); color: #0B1117; border-color: var(--teal); }}
html[data-theme="dark"] .sec-sync-badge {{ color: var(--accent); }}
html[data-theme="dark"] #partSearch {{ background: var(--card); color: var(--ink); border-color: var(--line); }}
html[data-theme="dark"] .readiness-banner.rg-ready {{ background: #0D2A20; border-color: var(--green); }}
html[data-theme="dark"] .readiness-banner.rg-conditional {{ background: #261D0D; border-color: var(--accent); }}
html[data-theme="dark"] .readiness-banner.rg-blocked {{ background: #2E1117; border-color: #F87171; }}
html[data-theme="dark"] .rg-conditional .rg-badge {{ color: var(--accent); }}
html[data-theme="dark"] .rg-blocked .rg-badge {{ color: #F87171; }}
html[data-theme="dark"] .rg-cta {{ background: var(--accent); color: #111827; }}
html[data-theme="dark"] .rg-col {{ background: rgba(22, 27, 34, 0.78); border-color: var(--line); }}
html[data-theme="dark"] .subpage-bar {{ border-top-color: var(--line); }}
html[data-theme="dark"] .subpage-link {{ background: var(--card); color: var(--ink); border-color: var(--line); }}
html[data-theme="dark"] .subpage-link:hover {{ border-color: var(--accent); background: #21262D; }}
html[data-theme="dark"] .subpage-link.subpage-primary {{ background: var(--teal); color: #0B1117; border-color: var(--teal); }}
html[data-theme="dark"] .dl-group {{ background: var(--card); border-color: var(--line); }}
html[data-theme="dark"] .dl-role-warn {{ color: #FBBF24; }}
html[data-theme="dark"] .dl-btn {{ background: var(--surface-soft); color: var(--ink); border-color: var(--line); }}
html[data-theme="dark"] .dl-btn:hover {{ border-color: var(--accent); background: #21262D; }}
html[data-theme="dark"] .dl-btn-page {{ background: var(--teal); color: #0B1117; border-color: var(--teal); }}
.laser-kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 10px; margin-bottom: 12px; }}
.laser-kpi {{ background: var(--surface-soft); border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; }}
.laser-kpi-k {{ font-size: 11px; color: var(--muted); font-weight: 700; }}
.laser-kpi-v {{ font-size: 14.5px; font-weight: 800; margin-top: 2px; color: var(--ink); }}
.laser-legend {{ display: flex; flex-wrap: wrap; align-items: center; gap: 10px 16px; background: var(--surface-soft); border: 1px solid var(--line); border-radius: 10px; padding: 8px 12px; font-size: 12px; margin-bottom: 14px; }}
.laser-legend-lbl {{ font-weight: 800; color: var(--ink); }}
.laser-dot {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; vertical-align: -1px; margin-right: 4px; }}
.laser-sheets-wrap {{ display: flex; flex-direction: column; gap: 14px; }}
.laser-sheet-card {{ border: 1px solid var(--line); border-radius: 12px; overflow: hidden; background: var(--card); }}
.laser-sheet-head {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; padding: 10px 14px; background: var(--surface-soft); border-bottom: 1px solid var(--line); font-size: 13.5px; }}
.laser-sheet-meta {{ font-size: 11.5px; color: var(--muted); margin-top: 2px; }}
.laser-svg-stage {{ background: #FFFFFF; padding: 12px; text-align: center; overflow: auto; }}
.laser-svg-stage svg {{ max-width: 100%; height: auto; display: inline-block; }}
.laser-part-chips {{ display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 9px 14px; border-top: 1px dashed var(--line); background: var(--surface-soft); }}
.laser-chip {{ font-size: 11.5px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; background: var(--card); border: 1px solid var(--line); border-radius: 6px; padding: 2px 8px; color: var(--ink); cursor: pointer; transition: border-color .15s, background .15s, color .15s; }}
.laser-chip:hover {{ border-color: var(--accent); background: var(--accent-soft); }}
.laser-chip.active {{ background: var(--teal); color: #FFFFFF; border-color: var(--teal); font-weight: 700; }}
.laser-hint {{ margin-left: auto; font-size: 11.5px; color: var(--teal); font-weight: 700; }}
.laser-subasm-bar {{ display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-bottom: 10px; }}
.laser-subasm-pill {{ font-size: 11.5px; padding: 2px 9px; border-radius: 999px; border: 1px solid var(--line); background: var(--surface-soft); color: var(--ink); }}
.laser-subasm-pill.ok {{ background: var(--green-soft); border-color: var(--green); color: #065F46; }}
.laser-subasm-pill.split {{ background: var(--accent-soft); border-color: var(--accent); color: #92400E; }}
.laser-svg-stage [data-panel] {{ cursor: pointer; transition: opacity .15s ease; }}
.laser-svg-stage.has-laser-hl [data-panel] {{ opacity: 0.24; }}
.laser-svg-stage [data-panel].laser-hl {{ opacity: 1 !important; filter: drop-shadow(0 0 1.4px rgba(15, 118, 110, 0.95)); }}
.laser-svg-stage [data-panel].laser-hl path, .laser-svg-stage [data-panel].laser-hl circle, .laser-svg-stage [data-panel].laser-hl line, .laser-svg-stage [data-panel].laser-hl rect {{ stroke-width: 0.75 !important; }}
html[data-theme="dark"] .laser-svg-stage {{ background: #FFFFFF; }}
html[data-theme="dark"] .laser-chip.active {{ background: var(--teal); color: #0B1117; border-color: var(--teal); }}
html[data-theme="dark"] .laser-subasm-pill.ok {{ color: var(--green); }}
html[data-theme="dark"] .laser-subasm-pill.split {{ color: var(--accent); }}
/* Upgraded COTS / Grove 3D Physical Wiring Stage & Anti-Reverse Cards */
.w3d-stage {{ position: relative; border: 1.5px solid var(--line); border-radius: 14px; overflow: hidden; background: var(--surface-soft); }}
.w3d-stage.expanded {{ position: fixed; inset: 14px; z-index: 9992; display: flex; flex-direction: column; border-color: var(--teal); box-shadow: 0 24px 64px rgba(0,0,0,0.55); }}
.w3d-stage.expanded .w3d-canvas-wrap {{ flex: 1; height: auto; }}
.w3d-stage.expanded #w3dCanvas {{ height: 100%; }}
.w3d-topbar {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; padding: 10px 14px; border-bottom: 1px solid var(--line); background: var(--card); }}
.w3d-topbar-l {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
.w3d-badge {{ display: inline-flex; align-items: center; gap: 5px; font-size: 12px; font-weight: 700; padding: 3px 10px; border-radius: 999px; background: var(--green-soft); color: #065F46; border: 1px solid var(--green); }}
.w3d-btn {{ background: var(--surface-soft); color: var(--ink); border: 1px solid var(--line); border-radius: 7px; padding: 4px 10px; font-size: 12px; font-weight: 700; cursor: pointer; }}
.w3d-btn:hover {{ border-color: var(--accent); background: var(--accent-soft); }}
.w3d-warn {{ display: inline-flex; align-items: center; gap: 4px; font-size: 12px; font-weight: 700; padding: 4px 11px; border-radius: 999px; background: var(--accent-soft); color: #92400E; border: 1px solid var(--accent); }}
.w3d-legend {{ display: flex; align-items: center; gap: 12px; flex-wrap: wrap; font-size: 12px; color: var(--muted); font-weight: 600; }}
.w3d-leg-item {{ display: inline-flex; align-items: center; gap: 5px; }}
.w3d-dot {{ display: inline-block; width: 10px; height: 10px; border-radius: 3px; border: 1px solid rgba(128,128,128,0.45); }}
.w3d-canvas-wrap {{ position: relative; height: 420px; background: var(--canvas-bg); }}
#w3dCanvas {{ width: 100%; height: 420px; display: block; cursor: grab; }}
#w3dCanvas:active {{ cursor: grabbing; }}
.w3d-labels {{ position: absolute; inset: 0; pointer-events: none; overflow: hidden; }}
.w3d-lbl {{ position: absolute; transform: translate(-50%, -100%); background: rgba(15, 23, 42, 0.88); color: #F8FAFC; border: 1px solid rgba(56, 189, 248, 0.55); border-radius: 7px; padding: 3px 8px; font-size: 11px; line-height: 1.25; white-space: nowrap; text-align: center; box-shadow: 0 4px 12px rgba(0,0,0,0.28); }}
.w3d-lbl.mcu {{ border-color: rgba(245, 158, 11, 0.78); background: rgba(15, 23, 42, 0.94); }}
.w3d-lbl small {{ display: block; font-size: 10px; color: #38BDF8; font-weight: 600; }}
.w3d-lbl.mcu small {{ color: #FBBF24; }}
.w3d-cards-wrap {{ margin-top: 14px; }}
.w3d-cards-h {{ font-size: 13px; font-weight: 800; color: var(--ink); margin-bottom: 10px; }}
.w3d-cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(235px, 1fr)); gap: 10px; }}
.w3d-card {{ text-align: left; background: var(--surface-soft); color: var(--ink); border: 1.5px solid var(--line); border-radius: 12px; padding: 12px 14px; cursor: pointer; display: flex; flex-direction: column; gap: 7px; transition: border-color .15s, box-shadow .15s, transform .15s; }}
.w3d-card:hover {{ border-color: var(--teal); transform: translateY(-1px); }}
.w3d-card.active {{ border-color: var(--teal); box-shadow: 0 0 0 2.5px rgba(15, 118, 110, 0.22); background: var(--card); }}
.w3d-card-top {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }}
.w3d-card-name {{ font-size: 13.5px; font-weight: 800; line-height: 1.3; }}
.w3d-volt {{ flex-shrink: 0; font-size: 11px; font-weight: 800; padding: 2px 8px; border-radius: 999px; background: var(--accent-soft); color: #92400E; border: 1px solid var(--accent); }}
.w3d-card-port {{ font-size: 12px; color: var(--muted); }}
.w3d-card-port strong {{ color: var(--teal); font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
.w3d-card-foot {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-top: auto; padding-top: 4px; }}
.w3d-card-meta {{ font-size: 11.5px; color: var(--muted); font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
.w3d-wires-bar {{ display: inline-flex; gap: 3px; align-items: center; }}
.w3d-wire-seg {{ display: inline-block; width: 12px; height: 4px; border-radius: 999px; border: 0.5px solid rgba(128,128,128,0.4); }}
.w3d-details {{ margin-top: 12px; border: 1px solid var(--line); border-radius: 10px; padding: 9px 13px; background: var(--surface-soft); font-size: 12.5px; }}
.w3d-details summary {{ cursor: pointer; font-weight: 700; color: var(--muted); }}
html[data-theme="dark"] .w3d-badge {{ background: var(--green-soft); color: var(--green); border-color: var(--green); }}
html[data-theme="dark"] .w3d-warn, html[data-theme="dark"] .w3d-volt {{ background: var(--accent-soft); color: var(--accent); border-color: var(--accent); }}
html[data-theme="dark"] .w3d-btn {{ background: var(--surface-soft); color: var(--ink); border-color: var(--line); }}
html[data-theme="dark"] .w3d-btn:hover {{ background: #26303D; border-color: var(--accent); }}
/* Automated Hard-Gate (fab_check) & E3 Caliper Report Panel */
.fc-panel {{ margin-bottom: 16px; padding: 14px 16px; border: 1.5px solid var(--line); border-radius: 12px; background: var(--surface-soft); }}
.fc-head {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 12px; }}
.fc-title {{ font-size: 14.5px; font-weight: 800; color: var(--ink); }}
.fc-badges {{ display: flex; gap: 6px; flex-wrap: wrap; }}
.fc-pill {{ display: inline-flex; align-items: center; font-size: 11.5px; font-weight: 800; padding: 2px 9px; border-radius: 999px; border: 1px solid transparent; }}
.fc-st-pass, .fc-ev-e3 {{ background: var(--green-soft); color: #065F46; border-color: var(--green); }}
.fc-st-warn, .fc-ev-e2 {{ background: var(--accent-soft); color: #92400E; border-color: var(--accent); }}
.fc-st-fail {{ background: #FEE2E2; color: #991B1B; border-color: #DC2626; }}
.fc-st-skip {{ background: var(--code-bg); color: var(--muted); border-color: var(--line); }}
.fc-kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 8px; margin-bottom: 12px; }}
.fc-kpi {{ background: var(--card); border: 1px solid var(--line); border-radius: 9px; padding: 8px 10px; display: flex; flex-direction: column; gap: 2px; }}
.fc-kpi span {{ font-size: 11px; color: var(--muted); font-weight: 700; }}
.fc-kpi strong {{ font-size: 14px; color: var(--ink); }}
.fc-table {{ background: var(--card); border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }}
.fc-table th {{ font-size: 12px; color: var(--muted); }}
.fc-note {{ font-size: 12px; color: var(--muted); }}
.fc-details {{ margin-top: 10px; padding: 8px 12px; border: 1px solid var(--line); border-radius: 9px; background: var(--card); font-size: 12.5px; }}
.fc-details summary {{ cursor: pointer; font-weight: 700; color: var(--ink); }}
.fc-issue-list {{ margin: 8px 0 0; padding-left: 18px; display: flex; flex-direction: column; gap: 4px; }}
.fc-iss-err {{ color: #B91C1C; }}
.fc-iss-warn {{ color: #B45309; }}
.fc-e3-wrap {{ margin-top: 14px; padding-top: 12px; border-top: 1px dashed var(--line); }}
.fc-e3-title {{ margin: 0 0 4px; font-size: 13.5px; font-weight: 800; color: var(--ink); }}
.fc-e3-meta {{ font-size: 12px; color: var(--muted); margin-bottom: 8px; }}
html[data-theme="dark"] .fc-st-pass, html[data-theme="dark"] .fc-ev-e3 {{ background: var(--green-soft); color: var(--green); border-color: var(--green); }}
html[data-theme="dark"] .fc-st-warn, html[data-theme="dark"] .fc-ev-e2 {{ background: var(--accent-soft); color: var(--accent); border-color: var(--accent); }}
html[data-theme="dark"] .fc-st-fail {{ background: #2E1117; color: #F87171; border-color: #F87171; }}
html[data-theme="dark"] .fc-iss-err {{ color: #FCA5A5; }}
html[data-theme="dark"] .fc-iss-warn {{ color: #FCD34D; }}
.cat-hdr {{ cursor: pointer; user-select: none; border-radius: 8px; padding: 6px 8px; transition: background .15s; }}
.cat-hdr:hover {{ background: var(--surface-soft); }}
.cat-chev {{ display: inline-block; width: 14px; font-size: 10px; color: var(--muted); transition: transform .15s; }}
.cat-hdr.collapsed .cat-chev {{ transform: rotate(-90deg); }}
.part-list {{ scrollbar-width: thin; scrollbar-color: var(--border-strong) transparent; }}
.part-list::-webkit-scrollbar {{ width: 6px; }}
.part-list::-webkit-scrollbar-thumb {{ background: var(--border-strong); border-radius: 999px; }}
.table-wrap {{ overflow-x: auto; border: 1px solid var(--line); border-radius: 12px; margin: 10px 0; }}
.table-wrap table {{ margin: 0; border: 0; font-variant-numeric: tabular-nums; }}
.table-wrap th {{ background: var(--surface-soft); font-size: 12px; color: var(--muted); padding: 9px 12px; }}
.table-wrap td {{ padding: 9px 12px; }}
.table-wrap tbody tr:hover {{ background: var(--surface-soft); }}
.table-wrap tbody tr:last-child td {{ border-bottom: 0; }}
.dl-fold {{ border-top: 1px solid var(--line); background: var(--surface-soft); }}
.dl-fold summary {{
  cursor: pointer; padding: 10px 14px; font-size: 12.5px; font-weight: 700;
  color: var(--teal); list-style: none; display: flex; align-items: center; gap: 6px;
}}
.dl-fold summary::before {{ content: "▸"; font-size: 11px; transition: transform .15s; }}
.dl-fold[open] summary::before {{ transform: rotate(90deg); }}
.dl-collapsible > summary.dl-group-h {{ cursor: pointer; list-style: none; }}
.dl-collapsible > summary.dl-group-h::after {{ content: " ▾"; font-size: 11px; color: var(--muted); }}
.dl-collapsible[open] > summary.dl-group-h::after {{ content: " ▴"; }}
.chk-progress {{
  display: flex; align-items: center; gap: 12px; margin-bottom: 12px;
  padding: 10px 14px; border-radius: 12px; background: var(--surface-soft);
  border: 1px solid var(--line); font-size: 12.5px;
}}
.chk-prog-bar {{ flex: 1; height: 7px; border-radius: 999px; background: var(--line); overflow: hidden; }}
.chk-prog-fill {{ height: 100%; width: 0%; background: linear-gradient(90deg, var(--teal), var(--green)); border-radius: 999px; transition: width .22s ease; }}
.chk-prog-txt {{ font-weight: 700; font-variant-numeric: tabular-nums; color: var(--ink); white-space: nowrap; }}
.chk-item {{ transition: border-color .15s, background .15s; }}
.chk-item.is-done {{ border-color: rgba(5,150,105,0.35); background: var(--green-soft); }}
.chk-item.is-done span:last-child {{ color: var(--muted); text-decoration: line-through; }}
</style>
</head>
<body>
<button id="fabThemeBtn" type="button" title="切换浅色图纸 / 深色暗房模式">🌙 暗房</button>
<nav class="cockpit-topbar" id="cockpitTopbar" aria-label="章节导航">
  <a class="topbar-brand" href="#" title="{html.escape(title)}">{html.escape(title)}</a>
  <div class="topbar-nav" id="topbarNav"></div>
  <a class="topbar-cta" href="manufacturing.html">制造计划 ↗</a>
</nav>
<div class="wrap">
  <section class="hero">
    <div class="kicker">柴火创客空间 × Seeed Studio · 数字制造交互驾驶舱 ({html.escape(version)})</div>
    <h1{(' data-en-title="' + html.escape(title_en, quote=True) + '"') if title_en else ''}>{html.escape(title)}</h1>
    <p class="sub">{html.escape(subtitle)}</p>
    <div class="badges">{tier_badge_html}{ssot_badge_html}{badge_html}</div>
    <div class="meta-grid">
      <div class="meta-box"><div class="meta-k">适用场景</div><div class="meta-v">{html.escape(str(msum.get("audience", "创客空间 / 桌面互动")))}</div></div>
      <div class="meta-box"><div class="meta-k">所需制造设备</div><div class="meta-v">{equip_html}</div></div>
      <div class="meta-box"><div class="meta-k">供电与安全预算</div><div class="meta-v">{html.escape(str(msum.get("power", "USB-C 5V")))}</div></div>
      <div class="meta-box"><div class="meta-k">可维护性指标</div><div class="meta-v">{html.escape(str(msum.get("serviceability", "免胶水可拆装配")))}</div></div>
    </div>
    {stage_bar_html}
  </section>

  {readiness_banner_html}
  {action_banner_html}
  {prd_section_html}
  {id_section_html}

  <section class="sec" id="sec-3d">
    <div class="sec-h">
      <h2 class="sec-title"><span class="sec-num">02</span> {sec3d_title}</h2>
      <span style="font-size:12px;color:var(--muted);">左键旋转 · 右键/Shift平移 · 滚轮/双指缩放 · O正交 · X剖切 · M测距</span>
    </div>
    {"" if has_3d_scene else '<div class="pending-stage"><strong>⏳ 等待 Stage 3 点亮 · 3D 参数化结构装配</strong>完成外观方案拍板与实测尺寸锁参后，AI 将生成流形封闭 STL 并自动点亮本交互式 WebGL 3D 视口。</div>'}
    <div id="viewportGrid" class="viewport-grid" style="{'' if has_3d_scene else 'display:none;'}">
      <div class="canvas-box">
        <canvas id="cad3d"></canvas>
        <canvas id="cadGizmo" width="152" height="152" title="点击轴端吸附 6 面视图 · 点击中心重置 (R)"></canvas>
        <div id="cadHoverTip" class="cad-hover-tip"></div>
        <div class="cam-bar">
          <button type="button" data-cam="iso">等轴测</button>
          <button type="button" data-cam="front">正</button>
          <button type="button" data-cam="back">后</button>
          <button type="button" data-cam="right">右</button>
          <button type="button" data-cam="left">左</button>
          <button type="button" data-cam="top">顶</button>
          <button type="button" data-cam="bottom">底</button>
          <span class="cam-sep"></span>
          <button type="button" id="btnOrtho" title="切换正交/透视投影 (O)">透视</button>
          <button type="button" id="btnClip" title="开启实时 3D 剖切面 (X)">✂ 剖切</button>
          <button type="button" id="btnMeasure" title="3D 两点表面测距 (M)">📏 测距</button>
          <button type="button" id="btnResetCam" title="快捷键 R">重置</button>
          <button type="button" id="btnMatrix" style="margin-left:auto;">零件矩阵：关</button>
          <button type="button" id="btnSnap" title="导出当前 3D 视口 PNG 截图">📷</button>
          <button type="button" id="btnSidebar" title="折叠/展开零件栏">◧</button>
          <button type="button" id="btnExpand" title="全屏展开/还原视口">⛶</button>
        </div>
        <div id="cadMeasureBar" class="cad-measure-bar">
          <span id="cadMeasureTxt">点击模型表面选取第 1 点…</span>
          <button type="button" id="btnMeasureClear">清除</button>
          <button type="button" id="btnMeasureClose">退出</button>
        </div>
        <div id="partInspector" class="part-inspector">
          <div class="pi-main">
            <i id="piSwatch" class="swatch"></i>
            <span id="piName" class="pi-name"></span>
            <span id="piDims" class="pi-dims"></span>
          </div>
          <div class="pi-actions">
            <button type="button" id="btnPiFocus" title="快捷键 F">居中聚焦</button>
            <button type="button" id="btnPiSolo" title="快捷键 I">仅看此件</button>
            <button type="button" id="btnPiHide" title="快捷键 H">隐藏此件</button>
            <a id="btnPiDl" href="#" download>下载 STL</a>
            <button type="button" id="btnPiClose" title="快捷键 Esc">✕</button>
          </div>
        </div>
        <div id="clipPanel" class="clip-panel">
          <strong style="color:#FDE68A;">3D 实时剖切</strong>
          <button type="button" data-clip-axis="x">X (YZ面)</button>
          <button type="button" data-clip-axis="y">Y (XZ面)</button>
          <button type="button" data-clip-axis="z" class="on">Z (水平面)</button>
          <button type="button" id="btnClipFlip" title="翻转保留侧">⇄ 反向</button>
          <input id="clipRange" type="range" min="0" max="1000" value="500" style="width:130px;vertical-align:middle;">
          <span id="clipVal" class="clip-val">Z = 0.0 mm</span>
          <button type="button" id="btnClipClose">关闭</button>
        </div>
        <div class="hud-stack">
          <div id="diagHotspotBar" class="hud diag-hud" style="display:none;"></div>
          <div id="kinHud" class="hud kin-hud" style="display:none;flex-wrap:wrap;gap:8px;align-items:center;"></div>
          <div class="hud">
            <label>爆炸 <input id="explodeRange" type="range" min="0" max="100" value="0" style="width:74px;vertical-align:middle;"></label>
            <select id="explodeMode" title="爆炸展开方向"><option value="axial">智能轴向</option><option value="radial">径向</option></select>
            <label title="全局不透明度">透明 <input id="opacityRange" type="range" min="15" max="100" value="100" style="width:52px;vertical-align:middle;"></label>
            <button id="btnEdges" type="button" class="on" title="快捷键 E">棱线</button>
            <button id="btnGhost" type="button">幽灵</button>
            {ctx_btn_html}
            <select id="cmfPreset" title="浏览器实时 CMF 材质预演"><option value="original">CMF: 原设</option><option value="matte_pla">磨砂白 PLA</option><option value="warm_diffuser">半透暖光</option><option value="walnut">胡桃木</option><option value="matte_metal">哑光金属</option></select>
            <button id="btnXray" type="button" title="一键透视外壳查看内部 COTS 实模">透视内胆</button>
            <button id="btnLayerL1" type="button" class="on" data-layer="L1" title="切换 L1 核心骨架/电子层">L1</button>
            <button id="btnLayerL2" type="button" class="on" data-layer="L2" title="切换 L2 功能岛/精密接口层">L2</button>
            <button id="btnLayerL3" type="button" class="on" data-layer="L3" title="切换 L3 外壳美学层">L3</button>
            <button id="btnHotspots" type="button" style="display:none;" title="显示或隐藏 3D 空间诊断热点">🔴 诊断热点</button>
            <span id="hudInfo" style="margin-left:auto;color:#D4D4D8;"></span>
          </div>
        </div>
      </div>
      <div class="part-list-wrap">
        <div class="part-search-row">
          <input id="partSearch" type="search" placeholder="搜索零件/硬件名称…" autocomplete="off">
          <button type="button" id="btnShowAll" style="display:none;">全显</button>
        </div>
        <div class="part-list-bar">
          <span>单击选中 · 双击/🎯独显 · 👁隐藏（含内部参考体）</span>
        </div>
        <div class="part-list" id="partList"></div>
      </div>
    </div>
    {step_panel_html}
    {section_cut_html}
  </section>

  {laser_section_html}

  {pcb_or_cots_sec03_html}

  {wiring_section_html}

  <section class="sec" id="sec-bom">
    <div class="sec-h">
      <h2 class="sec-title"><span class="sec-num">05</span> 引脚映射表与 1:1 物料清单（BOM）</h2>
    </div>
    {f'<div class="table-wrap"><table><thead><tr><th>引脚</th><th>网络信号</th><th>连接器件</th><th>备注</th></tr></thead><tbody>{pins_html}</tbody></table></div>' if pins_html else ""}
    {f"<h4 style='margin:18px 0 8px;font-size:14px;'>物料清单（BOM）</h4><div class='table-wrap'><table><thead><tr>{bom_thead}</tr></thead><tbody>{bom_tbody}</tbody></table></div>" if bom_thead else ""}
  </section>

  <section class="sec" id="sec-delivery">
    <div class="sec-h">
      <h2 class="sec-title"><span class="sec-num">06</span> G1–G5 现场制造验收单与分类交付清单</h2>
      <a class="dl-btn dl-btn-page" href="manufacturing.html">打开完整制造计划 →</a>
    </div>
    {fab_check_html}
    <div class="chk-progress">
      <span class="chk-prog-txt" id="chkProgTxt">验收进度 0 / {len(checklist)} (0%)</span>
      <div class="chk-prog-bar"><div class="chk-prog-fill" id="chkProgFill"></div></div>
    </div>
    <div class="chk-list" id="chkList">{chk_html}</div>
    <h4 style="margin:20px 0 6px;font-size:14.5px;">全部制造与工程文件（按用途分组 · 相对路径本地交付）</h4>
    <p style="margin:0 0 10px;font-size:12.5px;color:var(--muted);">{delivery_sec_note}</p>
    {delivery_matrix_html}
  </section>
</div>

<script>
// Zero-CDN Native WebGL 1.0 Industrial CAD Engine v2.0
// Features: Quantized Indexed Meshes + Smooth Crease Normals, Camera-Relative Studio Shading,
// Real-Time X/Y/Z Clipping Plane, Ortho/Persp Toggle + 6-Face Clickable Gizmo, Offscreen Pick FBO
// + Hover Tooltip, Pickable/Explodable CTX_VOLS, Depth-Sorted Transparency, 3D Two-Point Raycast
// Measurement, BBox Wireframe, Axial/Radial Explode, Pointer/Touch Gestures, PNG Export & 1:1 SVG Caliper
const PARTS = {parts_json};
const CTX_VOLS = {ctx_json};
const HW_ITEMS = {hw_json};
const STEPS = {steps_json};
const WIRING_3D = {wiring3d_json};
const KINEMATICS = {kinematics_json};
const DIAG_HOTSPOTS = {hotspots_json};
const IDENT_ROT = new Float32Array([1,0,0, 0,1,0, 0,0,1]);
const ZERO_VEC = [0,0,0];
const IDENT_XF = {{ R: IDENT_ROT, T: ZERO_VEC }};
const kinJointsById = {{}};
const kinPartToJoint = {{}};
const kinJointVals = {{}};
const kinDrivenIds = new Set();
if (KINEMATICS && Array.isArray(KINEMATICS.joints)) {{
  for (const j of KINEMATICS.joints) {{
    if (!j || !j.id) continue;
    kinJointsById[j.id] = j;
    kinJointVals[j.id] = Number(j.default || 0);
    if (Array.isArray(j.parts)) {{
      for (const pn of j.parts) kinPartToJoint[String(pn)] = j.id;
    }}
  }}
  if (Array.isArray(KINEMATICS.couplings)) {{
    for (const c of KINEMATICS.couplings) {{
      if (c && c.driven_joint) kinDrivenIds.add(String(c.driven_joint));
    }}
  }}
}}
function applyKinCouplings() {{
  if (!KINEMATICS || !Array.isArray(KINEMATICS.couplings)) return;
  for (let pass = 0; pass < Math.max(1, KINEMATICS.couplings.length); pass++) {{
    for (const c of KINEMATICS.couplings) {{
      if (!c || !c.driver_joint || !c.driven_joint) continue;
      if (Object.prototype.hasOwnProperty.call(kinJointVals, c.driver_joint)) {{
        const ratio = Number(c.ratio !== undefined ? c.ratio : 1);
        const offset = Number(c.offset || 0);
        kinJointVals[c.driven_joint] = ratio * kinJointVals[c.driver_joint] + offset;
      }}
    }}
  }}
}}
function rodriguesColMajor(ax, angRad) {{
  const len = Math.hypot(ax[0], ax[1], ax[2]);
  if (len < 1e-9) return IDENT_ROT;
  const x = ax[0] / len, y = ax[1] / len, z = ax[2] / len;
  const c = Math.cos(angRad), s = Math.sin(angRad), omc = 1 - c;
  return new Float32Array([
    c + x*x*omc,     y*x*omc + z*s, z*x*omc - y*s,
    x*y*omc - z*s,   c + y*y*omc,   z*y*omc + x*s,
    x*z*omc + y*s,   y*z*omc - x*s, c + z*z*omc
  ]);
}}
function mulMat3Col(A, B) {{
  const out = new Float32Array(9);
  for (let col = 0; col < 3; col++) {{
    for (let row = 0; row < 3; row++) {{
      out[col*3 + row] =
        A[0*3 + row] * B[col*3 + 0] +
        A[1*3 + row] * B[col*3 + 1] +
        A[2*3 + row] * B[col*3 + 2];
    }}
  }}
  return out;
}}
function mulMat3Vec(M, v) {{
  return [
    M[0]*v[0] + M[3]*v[1] + M[6]*v[2],
    M[1]*v[0] + M[4]*v[1] + M[7]*v[2],
    M[2]*v[0] + M[5]*v[1] + M[8]*v[2]
  ];
}}
function evalKinJointWorld(jid, visiting) {{
  const j = kinJointsById[jid];
  if (!j || visiting.has(jid)) return IDENT_XF;
  visiting.add(jid);
  const val = Number(kinJointVals[jid] || 0);
  const jtype = String(j.type || '').toLowerCase();
  const ax = Array.isArray(j.axis) && j.axis.length === 3 ? j.axis : [0,0,1];
  let Rloc = IDENT_ROT, Tloc = [0,0,0];
  if (jtype === 'prismatic') {{
    const len = Math.hypot(ax[0], ax[1], ax[2]);
    if (len > 1e-9) Tloc = [(ax[0]/len)*val, (ax[1]/len)*val, (ax[2]/len)*val];
  }} else if (jtype === 'revolute' || jtype === 'four_bar') {{
    const pv = Array.isArray(j.pivot_mm) && j.pivot_mm.length === 3 ? j.pivot_mm : [0,0,0];
    Rloc = rodriguesColMajor(ax, val * Math.PI / 180);
    const rp = mulMat3Vec(Rloc, pv);
    Tloc = [pv[0] - rp[0], pv[1] - rp[1], pv[2] - rp[2]];
  }}
  const parent = String(j.parent || 'base');
  let res = {{ R: Rloc, T: Tloc }};
  if (parent !== 'base' && kinJointsById[parent]) {{
    const px = evalKinJointWorld(parent, visiting);
    const rpT = mulMat3Vec(px.R, Tloc);
    res = {{ R: mulMat3Col(px.R, Rloc), T: [rpT[0] + px.T[0], rpT[1] + px.T[1], rpT[2] + px.T[2]] }};
  }}
  visiting.delete(jid);
  return res;
}}
function getItemKinTransform(it) {{
  if (!it || !it.file || !KINEMATICS) return IDENT_XF;
  const jid = kinPartToJoint[it.file];
  if (!jid) return IDENT_XF;
  return evalKinJointWorld(jid, new Set());
}}
const itemGroupId = (it) => (it && it.group_id) ? it.group_id : (it ? it.id : null);
const canvas = document.getElementById('cad3d');
const gizmoCanvas = document.getElementById('cadGizmo');
const gizmoCtx = gizmoCanvas ? gizmoCanvas.getContext('2d') : null;
const gl = canvas ? canvas.getContext('webgl', {{ antialias: true, preserveDrawingBuffer: true, alpha: true }}) : null;
const extUint = gl ? gl.getExtension('OES_element_index_uint') : null;

function b64ToU8(b64) {{
  const bin = atob(b64 || ''), u8 = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
  return u8;
}}
function b64ToF32(b64) {{ return new Float32Array(b64ToU8(b64).buffer); }}
function decodePartMesh(p) {{
  if (p.qpos_b64) {{
    const qpos = new Uint16Array(b64ToU8(p.qpos_b64).buffer);
    const qnrm = new Int8Array(b64ToU8(p.qnrm_b64).buffer);
    const b = p.bbox;
    const sx = (b[1] - b[0]) / 65535.0, sy = (b[3] - b[2]) / 65535.0, sz = (b[5] - b[4]) / 65535.0;
    const pos = new Float32Array(qpos.length);
    const nrm = new Float32Array(qnrm.length);
    for (let i = 0; i < qpos.length; i += 3) {{
      pos[i] = b[0] + qpos[i] * sx;
      pos[i+1] = b[2] + qpos[i+1] * sy;
      pos[i+2] = b[4] + qpos[i+2] * sz;
      nrm[i] = qnrm[i] / 127.0;
      nrm[i+1] = qnrm[i+1] / 127.0;
      nrm[i+2] = qnrm[i+2] / 127.0;
    }}
    const idxU8 = b64ToU8(p.idx_b64);
    const idx = (p.idx_bits === 32) ? new Uint32Array(idxU8.buffer) : new Uint16Array(idxU8.buffer);
    const eU8 = b64ToU8(p.edge_idx_b64);
    const eIdx = eU8.length ? ((p.idx_bits === 32) ? new Uint32Array(eU8.buffer) : new Uint16Array(eU8.buffer)) : new Uint16Array(0);
    if (p.idx_bits === 32 && !extUint) {{
      // Fallback for WebGL 1.0 devices without OES_element_index_uint: unpack to drawArrays
      const upPos = new Float32Array(idx.length * 3), upNrm = new Float32Array(idx.length * 3);
      for (let i = 0; i < idx.length; i++) {{
        const vi = idx[i] * 3;
        upPos[i*3]=pos[vi]; upPos[i*3+1]=pos[vi+1]; upPos[i*3+2]=pos[vi+2];
        upNrm[i*3]=nrm[vi]; upNrm[i*3+1]=nrm[vi+1]; upNrm[i*3+2]=nrm[vi+2];
      }}
      const upEdge = new Float32Array(eIdx.length * 3);
      for (let i = 0; i < eIdx.length; i++) {{
        const vi = eIdx[i] * 3;
        upEdge[i*3]=pos[vi]; upEdge[i*3+1]=pos[vi+1]; upEdge[i*3+2]=pos[vi+2];
      }}
      return {{ indexed: false, pos: upPos, nrm: upNrm, edges: upEdge, count: idx.length, edgeCount: eIdx.length }};
    }}
    return {{ indexed: true, pos, nrm, idx, eIdx, idxType: (p.idx_bits === 32 ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT), count: idx.length, edgeCount: eIdx.length }};
  }}
  // Legacy pos_b64 fallback
  const pos = b64ToF32(p.pos_b64);
  const nrm = new Float32Array(pos.length);
  for (let i = 0; i < pos.length; i += 9) {{
    const ux=pos[i+3]-pos[i], uy=pos[i+4]-pos[i+1], uz=pos[i+5]-pos[i+2];
    const vx=pos[i+6]-pos[i], vy=pos[i+7]-pos[i+1], vz=pos[i+8]-pos[i+2];
    let nx=uy*vz-uz*vy, ny=uz*vx-ux*vz, nz=ux*vy-uy*vx;
    const nl = Math.hypot(nx, ny, nz) || 1;
    nx/=nl; ny/=nl; nz/=nl;
    nrm[i]=nrm[i+3]=nrm[i+6]=nx; nrm[i+1]=nrm[i+4]=nrm[i+7]=ny; nrm[i+2]=nrm[i+5]=nrm[i+8]=nz;
  }}
  return {{ indexed: false, pos, nrm, edges: new Float32Array(0), count: pos.length / 3, edgeCount: 0 }};
}}
function hexRgb(hex) {{
  const c = (hex || '#888888').replace('#','');
  return [(parseInt(c.slice(0,2),16)||136)/255, (parseInt(c.slice(2,4),16)||136)/255, (parseInt(c.slice(4,6),16)||136)/255];
}}
function makeBoxBuffers(cx, cy, cz, sx, sy, sz) {{
  const hx = sx/2, hy = sy/2, hz = sz/2;
  const faces = [
    [[cx-hx,cy-hy,cz+hz],[cx+hx,cy-hy,cz+hz],[cx+hx,cy+hy,cz+hz],[cx-hx,cy+hy,cz+hz],[0,0,1]],
    [[cx-hx,cy+hy,cz-hz],[cx+hx,cy+hy,cz-hz],[cx+hx,cy-hy,cz-hz],[cx-hx,cy-hy,cz-hz],[0,0,-1]],
    [[cx-hx,cy-hy,cz-hz],[cx+hx,cy-hy,cz-hz],[cx+hx,cy-hy,cz+hz],[cx-hx,cy-hy,cz+hz],[0,-1,0]],
    [[cx+hx,cy+hy,cz-hz],[cx-hx,cy+hy,cz-hz],[cx-hx,cy+hy,cz+hz],[cx+hx,cy+hy,cz+hz],[0,1,0]],
    [[cx+hx,cy-hy,cz-hz],[cx+hx,cy+hy,cz-hz],[cx+hx,cy+hy,cz+hz],[cx+hx,cy-hy,cz+hz],[1,0,0]],
    [[cx-hx,cy+hy,cz-hz],[cx-hx,cy-hy,cz-hz],[cx-hx,cy-hy,cz+hz],[cx-hx,cy+hy,cz+hz],[-1,0,0]],
  ];
  const pos = [], nrm = [];
  for (const [a,b,c,d,n] of faces) {{
    pos.push(...a,...b,...c, ...a,...c,...d);
    for (let k=0;k<6;k++) nrm.push(...n);
  }}
  const x0=cx-hx, x1=cx+hx, y0=cy-hy, y1=cy+hy, z0=cz-hz, z1=cz+hz;
  const edges = new Float32Array([
    x0,y0,z0, x1,y0,z0,  x1,y0,z0, x1,y1,z0,  x1,y1,z0, x0,y1,z0,  x0,y1,z0, x0,y0,z0,
    x0,y0,z1, x1,y0,z1,  x1,y0,z1, x1,y1,z1,  x1,y1,z1, x0,y1,z1,  x0,y1,z1, x0,y0,z1,
    x0,y0,z0, x0,y0,z1,  x1,y0,z0, x1,y0,z1,  x1,y1,z0, x1,y1,z1,  x0,y1,z0, x0,y1,z1
  ]);
  return {{ pos: new Float32Array(pos), nrm: new Float32Array(nrm), count: 36, edges, edgeCount: 24 }};
}}
function makeCylinderBuffers(cx, cy, cz, r, h, segs = 40) {{
  const z0 = cz - h/2, z1 = cz + h/2;
  const pos = [], nrm = [], edges = [];
  for (let i = 0; i < segs; i++) {{
    const a0 = (i / segs) * Math.PI * 2, a1 = ((i + 1) / segs) * Math.PI * 2;
    const c0 = Math.cos(a0), s0 = Math.sin(a0), c1 = Math.cos(a1), s1 = Math.sin(a1);
    const x0 = cx + r*c0, y0 = cy + r*s0, x1 = cx + r*c1, y1 = cy + r*s1;
    pos.push(x0,y0,z0, x1,y1,z0, x1,y1,z1, x0,y0,z0, x1,y1,z1, x0,y0,z1);
    nrm.push(c0,s0,0, c1,s1,0, c1,s1,0, c0,s0,0, c1,s1,0, c0,s0,0);
    pos.push(cx,cy,z1, x0,y0,z1, x1,y1,z1);
    for (let k=0;k<3;k++) nrm.push(0, 0, 1);
    pos.push(cx,cy,z0, x1,y1,z0, x0,y0,z0);
    for (let k=0;k<3;k++) nrm.push(0, 0, -1);
    edges.push(x0,y0,z0, x1,y1,z0, x0,y0,z1, x1,y1,z1);
  }}
  return {{ pos: new Float32Array(pos), nrm: new Float32Array(nrm), count: pos.length / 3, edges: new Float32Array(edges), edgeCount: edges.length / 3 }};
}}
function primRotMatrix(rot) {{
  if (!Array.isArray(rot) || rot.length !== 3) return null;
  const rx = (+rot[0] || 0) * Math.PI / 180;
  const ry = (+rot[1] || 0) * Math.PI / 180;
  const rz = (+rot[2] || 0) * Math.PI / 180;
  if (Math.abs(rx) < 1e-6 && Math.abs(ry) < 1e-6 && Math.abs(rz) < 1e-6) return null;
  const cx = Math.cos(rx), sx = Math.sin(rx);
  const cy = Math.cos(ry), sy = Math.sin(ry);
  const cz = Math.cos(rz), sz = Math.sin(rz);
  // R = Rz * Ry * Rx
  return [
    cz*cy, cz*sy*sx - sz*cx, cz*sy*cx + sz*sx,
    sz*cy, sz*sy*sx + cz*cx, sz*sy*cx - cz*sx,
    -sy,   cy*sx,            cy*cx,
  ];
}}
function primBBoxHalf(rot, isCyl, r, sx, sy, sz) {{
  const R = primRotMatrix(rot);
  if (!R) return isCyl ? [r, r, sz / 2] : [sx / 2, sy / 2, sz / 2];
  if (isCyl) {{
    const ax = R[2], ay = R[5], az = R[8];
    const hz0 = sz / 2;
    return [
      r * Math.sqrt(Math.max(0, 1 - ax * ax)) + Math.abs(ax) * hz0,
      r * Math.sqrt(Math.max(0, 1 - ay * ay)) + Math.abs(ay) * hz0,
      r * Math.sqrt(Math.max(0, 1 - az * az)) + Math.abs(az) * hz0,
    ];
  }}
  const hx = sx / 2, hy = sy / 2, hz = sz / 2;
  return [
    Math.abs(R[0])*hx + Math.abs(R[1])*hy + Math.abs(R[2])*hz,
    Math.abs(R[3])*hx + Math.abs(R[4])*hy + Math.abs(R[5])*hz,
    Math.abs(R[6])*hx + Math.abs(R[7])*hy + Math.abs(R[8])*hz,
  ];
}}
function primRotateBuffers(b, cx, cy, cz, rot) {{
  const R = primRotMatrix(rot);
  if (!R) return b;
  const pos = b.pos, nrm = b.nrm, edges = b.edges;
  for (let i = 0; i < pos.length; i += 3) {{
    const x = pos[i] - cx, y = pos[i+1] - cy, z = pos[i+2] - cz;
    pos[i]   = cx + R[0]*x + R[1]*y + R[2]*z;
    pos[i+1] = cy + R[3]*x + R[4]*y + R[5]*z;
    pos[i+2] = cz + R[6]*x + R[7]*y + R[8]*z;
    const nx = nrm[i], ny = nrm[i+1], nz = nrm[i+2];
    const rnx = R[0]*nx + R[1]*ny + R[2]*nz;
    const rny = R[3]*nx + R[4]*ny + R[5]*nz;
    const rnz = R[6]*nx + R[7]*ny + R[8]*nz;
    const l = Math.hypot(rnx, rny, rnz) || 1;
    nrm[i] = rnx / l; nrm[i+1] = rny / l; nrm[i+2] = rnz / l;
  }}
  if (edges) {{
    for (let i = 0; i < edges.length; i += 3) {{
      const x = edges[i] - cx, y = edges[i+1] - cy, z = edges[i+2] - cz;
      edges[i]   = cx + R[0]*x + R[1]*y + R[2]*z;
      edges[i+1] = cy + R[3]*x + R[4]*y + R[5]*z;
      edges[i+2] = cz + R[6]*x + R[7]*y + R[8]*z;
    }}
  }}
  return b;
}}
function ctxVolumeDims(v) {{
  const [cx,cy,cz] = v.center || [0,0,0];
  const rot = Array.isArray(v.rotation_deg) && v.rotation_deg.length === 3 ? v.rotation_deg : [0, 0, 0];
  if ((v.shape || '').toLowerCase() === 'cylinder') {{
    const d = v.diameter_mm ?? (v.radius_mm ? v.radius_mm * 2 : ((v.size && v.size[0]) || 20));
    const h = v.height_mm ?? ((v.size && v.size[2]) || 1.6);
    const r = d / 2;
    const hb = primBBoxHalf(rot, true, r, d, d, h);
    return {{ isCyl: true, cx, cy, cz, r, sx: d, sy: d, sz: h, rot, hx: hb[0], hy: hb[1], hz: hb[2] }};
  }}
  const [sx,sy,sz] = v.size || [10,10,10];
  const hb = primBBoxHalf(rot, false, sx / 2, sx, sy, sz);
  return {{ isCyl: false, cx, cy, cz, r: sx / 2, sx, sy, sz, rot, hx: hb[0], hy: hb[1], hz: hb[2] }};
}}

// Compute assembly bounding box + per-part & CTX_VOLS metadata
let gMin = [1e9,1e9,1e9], gMax = [-1e9,-1e9,-1e9];
PARTS.forEach((p, idx) => {{
  p._idx = idx; p._isCtx = false;
  const [ox, oy, oz] = p.offset; const b = p.bbox;
  p.size = [b[1]-b[0], b[3]-b[2], b[5]-b[4]];
  p.span = Math.max(8, Math.hypot(p.size[0], p.size[1], p.size[2]));
  p.center = [(b[0]+b[1])/2 + ox, (b[2]+b[3])/2 + oy, (b[4]+b[5])/2 + oz];
  gMin[0] = Math.min(gMin[0], b[0]+ox); gMax[0] = Math.max(gMax[0], b[1]+ox);
  gMin[1] = Math.min(gMin[1], b[2]+oy); gMax[1] = Math.max(gMax[1], b[3]+oy);
  gMin[2] = Math.min(gMin[2], b[4]+oz); gMax[2] = Math.max(gMax[2], b[5]+oz);
}});
CTX_VOLS.forEach((v, idx) => {{
  v._idx = idx; v._isCtx = true;
  v.id = v.id || ('ctx-' + idx);
  v.name = v.name || ('参考体 #' + (idx + 1));
  v.color = v.color || '#059669';
  v.category = v.category || 'electronics';
  v.process = v.process || '内部参考体 (COTS/PCB)';
  v.offset = [0, 0, 0];
  if (v.qpos_b64 && v.bbox) {{
    const gb = v.group_bbox || v.bbox;
    v.size = [gb[1] - gb[0], gb[3] - gb[2], gb[5] - gb[4]];
    v.span = Math.max(8, Math.hypot(v.size[0], v.size[1], v.size[2]));
    v.center = [(gb[0] + gb[1]) / 2, (gb[2] + gb[3]) / 2, (gb[4] + gb[5]) / 2];
  }} else {{
    const d = ctxVolumeDims(v);
    v._dims = d;
    v.size = [d.hx * 2, d.hy * 2, d.hz * 2];
    v.span = Math.max(8, Math.hypot(v.size[0], v.size[1], v.size[2]));
    v.center = [d.cx, d.cy, d.cz];
    v.bbox = [d.cx - d.hx, d.cx + d.hx, d.cy - d.hy, d.cy + d.hy, d.cz - d.hz, d.cz + d.hz];
  }}
  gMin[0] = Math.min(gMin[0], v.bbox[0]); gMax[0] = Math.max(gMax[0], v.bbox[1]);
  gMin[1] = Math.min(gMin[1], v.bbox[2]); gMax[1] = Math.max(gMax[1], v.bbox[3]);
  gMin[2] = Math.min(gMin[2], v.bbox[4]); gMax[2] = Math.max(gMax[2], v.bbox[5]);
}});
const ALL_3D = [...PARTS, ...CTX_VOLS];
const gCenter = [(gMin[0]+gMax[0])/2, (gMin[1]+gMax[1])/2, (gMin[2]+gMax[2])/2];
const gSize = [Math.max(1, gMax[0]-gMin[0]), Math.max(1, gMax[1]-gMin[1]), Math.max(1, gMax[2]-gMin[2])];
const gSpan = Math.max(20, Math.hypot(gSize[0], gSize[1], gSize[2]));
const autoExplodeAxis = (gSize[1] < Math.min(gSize[0], gSize[2]) * 0.45) ? 1 : ((gSize[0] < Math.min(gSize[1], gSize[2]) * 0.45) ? 0 : 2);
(function computeExplodeLayerRanks() {{
  const dirGroups = new Map();
  ALL_3D.forEach(it => {{
    if (!it.explode_dir || !Array.isArray(it.explode_dir) || it.explode_dir.length < 3) return;
    const dx = Number(it.explode_dir[0]) || 0, dy = Number(it.explode_dir[1]) || 0, dz = Number(it.explode_dir[2]) || 0;
    const mag = Math.hypot(dx, dy, dz);
    if (mag < 1e-4) return;
    const ux = dx / mag, uy = dy / mag, uz = dz / mag;
    const key = `${{ux.toFixed(2)}},${{uy.toFixed(2)}},${{uz.toFixed(2)}}`;
    if (!dirGroups.has(key)) dirGroups.set(key, {{ u: [ux, uy, uz], items: [] }});
    dirGroups.get(key).items.push({{ it, mag }});
  }});
  dirGroups.forEach(grp => {{
    if (grp.items.length < 2) return;
    const mags = grp.items.map(x => x.mag);
    if (Math.max(...mags) - Math.min(...mags) > 0.05) return; // preserve explicit staggered magnitudes
    const [ux, uy, uz] = grp.u;
    const scored = grp.items.map(({{ it }}) => {{
      const proj = (it.center[0] - gCenter[0]) * ux + (it.center[1] - gCenter[1]) * uy + (it.center[2] - gCenter[2]) * uz;
      return {{ it, proj }};
    }}).sort((a, b) => a.proj - b.proj);
    const layers = [];
    scored.forEach(entry => {{
      if (!layers.length || Math.abs(entry.proj - layers[layers.length - 1].proj) >= 0.5) {{
        layers.push({{ proj: entry.proj, members: [entry.it] }});
      }} else {{
        layers[layers.length - 1].members.push(entry.it);
      }}
    }});
    if (layers.length < 2) return;
    const K = layers.length;
    layers.forEach((layer, r) => {{
      const scale = 0.40 + r * (0.90 / (K - 1));
      layer.members.forEach(it => {{ it._explodeRankScale = scale; }});
    }});
  }});
}})();

let matrixSpan = gSpan;
function recomputeMatrixLayout(includeCtx) {{
  const items = includeCtx ? ALL_3D : PARTS;
  if (!items.length) {{ matrixSpan = gSpan; return; }}
  let cw = 20, cd = 20;
  items.forEach(it => {{ cw = Math.max(cw, it.size[0]); cd = Math.max(cd, it.size[1]); }});
  const mCols = Math.max(1, Math.ceil(Math.sqrt(items.length)));
  const mRows = Math.max(1, Math.ceil(items.length / mCols));
  const cellX = cw + 16, cellY = cd + 16;
  items.forEach((it, idx) => {{
    const col = idx % mCols, row = Math.floor(idx / mCols);
    const tx = gCenter[0] + (col - (mCols - 1) / 2) * cellX;
    const ty = gCenter[1] + ((mRows - 1) / 2 - row) * cellY;
    const b = it.bbox;
    it.matrixShift = [tx - (b[0]+b[1])/2, ty - (b[2]+b[3])/2, gMin[2] - b[4]];
  }});
  matrixSpan = Math.max(gSpan, Math.hypot(mCols * cellX, mRows * cellY) * 0.95);
}}
recomputeMatrixLayout(true);

function partMatchesToken(p, tok) {{
  const t = String(tok || '').toLowerCase();
  return t === p.id.toLowerCase() || t === p.name.toLowerCase() || (p.file && t === p.file.toLowerCase());
}}
if (STEPS.length) {{
  STEPS.forEach((st, idx) => {{
    const sNum = st.step ?? (idx + 1);
    (st.parts || []).forEach(tok => {{
      PARTS.forEach(p => {{ if (partMatchesToken(p, tok) && !p.step) p.step = sNum; }});
      CTX_VOLS.forEach(v => {{ if (partMatchesToken(v, tok) && !v.step) v.step = sNum; }});
    }});
  }});
}}

// Camera, View, Clipping, Measure & Interaction State
let target = [...gCenter];
let yaw = 0.72, pitch = 0.45, dist = gSpan * 1.42, explode = 0.0;
let explodeMode = 'axial'; // 'axial' (Z) | 'radial'
let globalOpacity = 1.0;
PARTS.forEach(p => {{ p.layer = p.layer || 'L3'; }});
CTX_VOLS.forEach(v => {{ v.layer = v.layer || 'L1'; }});
let orthoMode = false;
let ghost = false, showCtx = true, showEdges = true, matrixMode = false;
let cmfPreset = 'original', xrayMode = false;
const layerVis = {{ L1: true, L2: true, L3: true }};
let showHotspots = true, activeHotspotIdx = -1;
const CMF_PRESETS = {{
  original: null,
  matte_pla: {{ rgb: [0.93, 0.92, 0.89], alpha: 1.0, matParams: [0.06, 12.0, 0.0] }},
  warm_diffuser: {{ rgb: [1.0, 0.91, 0.72], alpha: 0.78, matParams: [0.12, 20.0, 0.28] }},
  walnut: {{ rgb: [0.42, 0.27, 0.17], alpha: 1.0, matParams: [0.14, 24.0, 0.0] }},
  matte_metal: {{ rgb: [0.64, 0.67, 0.71], alpha: 1.0, matParams: [0.46, 56.0, 0.0] }},
}};
const DEFAULT_MAT_PARAMS = [0.17, 32.0, 0.0];
let selectedId = null, soloId = null, hoveredId = null;
const hiddenIds = new Set();
let activeStepIdx = -1;
let playTimer = null, animFrame = null;
let pickDirty = true;

// Real-time 3D Clipping Plane State
let clipEnabled = false, clipAxis = 'z', clipFlip = false, clipFrac = 0.5;
function getClipWorldVal() {{
  const ai = clipAxis === 'x' ? 0 : (clipAxis === 'y' ? 1 : 2);
  const pad = Math.max(2, (gMax[ai] - gMin[ai]) * 0.04);
  return (gMin[ai] - pad) + clipFrac * ((gMax[ai] - gMin[ai]) + pad * 2);
}}
function getClipUniform() {{
  const v = getClipWorldVal();
  const s = clipFlip ? -1.0 : 1.0;
  if (clipAxis === 'x') return [s, 0, 0, s * v];
  if (clipAxis === 'y') return [0, s, 0, s * v];
  return [0, 0, s, s * v];
}}
function syncSectionClipBadge() {{
  const badge = document.getElementById('secClipSync');
  if (!badge) return;
  if (!clipEnabled) {{ badge.style.display = 'none'; return; }}
  const v = getClipWorldVal();
  const planeHint = clipAxis === 'x' ? 'YZ 剖面' : (clipAxis === 'y' ? 'XZ 剖面' : 'XY 水平剖切');
  badge.textContent = `3D 剖切同步：${{clipAxis.toUpperCase()}} = ${{v.toFixed(1)}} mm (${{planeHint}})`;
  badge.style.display = 'inline-block';
}}

// 3D Two-Point Measurement State
let measureMode = false;
let measurePts = []; // up to 2 points: [[x,y,z], [x,y,z]]

function find3DItem(id) {{ return ALL_3D.find(x => x.id === id) || null; }}
function getItemShift(it) {{
  if (soloId === it.id) return [it.offset[0], it.offset[1], it.offset[2]];
  if (matrixMode) return it.matrixShift || [0,0,0];
  if (explode <= 1e-4) return [it.offset[0], it.offset[1], it.offset[2]];
  const hasDir = !!(it.explode_dir && Array.isArray(it.explode_dir) && it.explode_dir.length >= 3);
  const rankMult = it._explodeRankScale || 1.0;
  if (explodeMode === 'axial') {{
    if (hasDir) {{
      const s = explode * gSpan * 0.45 * rankMult;
      return [it.offset[0] + it.explode_dir[0]*s, it.offset[1] + it.explode_dir[1]*s, it.offset[2] + it.explode_dir[2]*s];
    }}
    const ax = autoExplodeAxis;
    const sh = [
      it.offset[0] + (it.center[0] - gCenter[0]) * explode * 0.14,
      it.offset[1] + (it.center[1] - gCenter[1]) * explode * 0.14,
      it.offset[2] + (it.center[2] - gCenter[2]) * explode * 0.14
    ];
    const da = (it.center[ax] - gCenter[ax]);
    sh[ax] = it.offset[ax] + da * explode * 1.15 + (it._isCtx ? 0 : (it._idx - PARTS.length / 2) * explode * Math.max(2.5, gSpan * 0.035));
    return sh;
  }}
  // Radial mode: never short-circuited by explode_dir; combines radial spread with thin-axis layer separation
  if (hasDir) {{
    const s = explode * gSpan * 0.36 * rankMult;
    return [
      it.offset[0] + (it.center[0] - gCenter[0]) * explode * 0.35 + it.explode_dir[0]*s,
      it.offset[1] + (it.center[1] - gCenter[1]) * explode * 0.35 + it.explode_dir[1]*s,
      it.offset[2] + (it.center[2] - gCenter[2]) * explode * 0.35 + it.explode_dir[2]*s
    ];
  }}
  const rad = [
    it.offset[0] + (it.center[0] - gCenter[0]) * explode * 0.75,
    it.offset[1] + (it.center[1] - gCenter[1]) * explode * 0.75,
    it.offset[2] + (it.center[2] - gCenter[2]) * explode * 0.75
  ];
  if (gSize[autoExplodeAxis] < gSpan * 0.25) {{
    rad[autoExplodeAxis] += (it.center[autoExplodeAxis] - gCenter[autoExplodeAxis]) * explode * 1.6;
  }}
  return rad;
}}
function getItemWorldCenter(it) {{
  const sh = getItemShift(it), b = it.bbox;
  return [(b[0]+b[1])/2 + sh[0], (b[2]+b[3])/2 + sh[1], (b[4]+b[5])/2 + sh[2]];
}}
function getActiveSpan() {{
  if (soloId) {{ const it = find3DItem(soloId); if (it) return it.span; }}
  if (selectedId) {{ const it = find3DItem(selectedId); if (it) return Math.min(matrixMode ? matrixSpan : gSpan, Math.max(it.span, gSpan * 0.25)); }}
  return matrixMode ? matrixSpan : gSpan;
}}

function animateCamTo(toTarget, toDist, toYaw, toPitch, ms = 240) {{
  if (animFrame) cancelAnimationFrame(animFrame);
  const sT = [...target], sD = dist, sY = yaw, sP = pitch;
  const t0 = performance.now();
  function step(now) {{
    const u = Math.min(1, (now - t0) / ms);
    const e = 1 - Math.pow(1 - u, 3);
    target = [sT[0]+(toTarget[0]-sT[0])*e, sT[1]+(toTarget[1]-sT[1])*e, sT[2]+(toTarget[2]-sT[2])*e];
    dist = sD + (toDist - sD) * e;
    if (toYaw !== null && toYaw !== undefined) yaw = sY + (toYaw - sY) * e;
    if (toPitch !== null && toPitch !== undefined) pitch = sP + (toPitch - sP) * e;
    pickDirty = true;
    render3D();
    if (u < 1) animFrame = requestAnimationFrame(step);
    else animFrame = null;
  }}
  animFrame = requestAnimationFrame(step);
}}

// Shaders: Camera-Relative Blinn-Phong + Fresnel + Real-Time Clipping Plane + Section Backface Tint
const vsSrc = `
  attribute vec3 aPos; attribute vec3 aNrm;
  uniform mat4 uMVP; uniform vec3 uShift; uniform mat3 uRot; uniform vec3 uTrans;
  varying vec3 vNrm; varying vec3 vWorldPos;
  void main() {{
    vec3 wp = uRot * aPos + uTrans + uShift;
    vWorldPos = wp;
    vNrm = uRot * aNrm;
    gl_Position = uMVP * vec4(wp, 1.0);
  }}`;
const fsSrc = `
  precision mediump float;
  uniform vec4 uColor; uniform float uUnlit; uniform vec3 uEye; uniform float uBoost;
  uniform vec3 uLight1; uniform vec3 uLight2;
  uniform vec3 uMatParams;
  uniform vec4 uClipPlane; uniform float uClipEnabled;
  varying vec3 vNrm; varying vec3 vWorldPos;
  void main() {{
    if (uClipEnabled > 0.5 && dot(vWorldPos, uClipPlane.xyz) > uClipPlane.w) discard;
    if (uUnlit > 0.5) {{ gl_FragColor = uColor; return; }}
    vec3 n = normalize(vNrm);
    bool isBack = !gl_FrontFacing;
    if (isBack) n = -n;
    vec3 v = normalize(uEye - vWorldPos);
    float d1 = max(dot(n, uLight1), 0.0) * 0.58 + max(dot(-n, uLight1), 0.0) * 0.12;
    float d2 = max(dot(n, uLight2), 0.0) * 0.28;
    float hemi = 0.28 + 0.12 * (n.z * 0.5 + 0.5);
    vec3 h1 = normalize(uLight1 + v);
    float spec = pow(max(dot(n, h1), 0.0), max(1.0, uMatParams.y)) * uMatParams.x;
    float rim = pow(1.0 - max(dot(n, v), 0.0), 3.0) * 0.11;
    vec3 col = isBack && uClipEnabled > 0.5 ? mix(uColor.rgb * 0.62, vec3(0.95, 0.45, 0.14), 0.26) : uColor.rgb;
    vec3 base = col * min(1.16, hemi + d1 + d2) + vec3(spec) + col * rim + col * uMatParams.z;
    base = mix(base, vec3(1.0, 0.95, 0.80), uBoost * 0.24);
    gl_FragColor = vec4(min(base, vec3(1.0)), uColor.a);
  }}`;

function compileShader(type, src) {{
  const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s;
}}
let prog, aPos, aNrm, uMVP, uShift, uRot, uTrans, uColor, uUnlit, uEye, uBoost, uLight1, uLight2, uMatParams, uClipPlane, uClipEnabled;
let gridMinorBuf, gridMinorCount = 0, gridMajorBuf, gridMajorCount = 0, originAxesBuf, gridStepMm = 10;
let dynLineBuf, dynTriBuf;
let pickFbo = null, pickTex = null, pickDepth = null, pickW = 0, pickH = 0;

function ensurePickFbo(w, h) {{
  const pw = Math.max(1, Math.floor(w * 0.5)), ph = Math.max(1, Math.floor(h * 0.5));
  if (pickFbo && pickW === pw && pickH === ph) return;
  if (pickFbo) {{ gl.deleteFramebuffer(pickFbo); gl.deleteTexture(pickTex); gl.deleteRenderbuffer(pickDepth); }}
  pickW = pw; pickH = ph;
  pickFbo = gl.createFramebuffer();
  gl.bindFramebuffer(gl.FRAMEBUFFER, pickFbo);
  pickTex = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, pickTex);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, pw, ph, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, pickTex, 0);
  pickDepth = gl.createRenderbuffer();
  gl.bindRenderbuffer(gl.RENDERBUFFER, pickDepth);
  gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT16, pw, ph);
  gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, pickDepth);
  gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  pickDirty = true;
}}

if (gl) {{
  prog = gl.createProgram();
  gl.attachShader(prog, compileShader(gl.VERTEX_SHADER, vsSrc));
  gl.attachShader(prog, compileShader(gl.FRAGMENT_SHADER, fsSrc));
  gl.linkProgram(prog);
  gl.useProgram(prog);
  aPos = gl.getAttribLocation(prog, 'aPos');
  aNrm = gl.getAttribLocation(prog, 'aNrm');
  uMVP = gl.getUniformLocation(prog, 'uMVP');
  uShift = gl.getUniformLocation(prog, 'uShift');
  uRot = gl.getUniformLocation(prog, 'uRot');
  uTrans = gl.getUniformLocation(prog, 'uTrans');
  uColor = gl.getUniformLocation(prog, 'uColor');
  uUnlit = gl.getUniformLocation(prog, 'uUnlit');
  uEye = gl.getUniformLocation(prog, 'uEye');
  uBoost = gl.getUniformLocation(prog, 'uBoost');
  uLight1 = gl.getUniformLocation(prog, 'uLight1');
  uLight2 = gl.getUniformLocation(prog, 'uLight2');
  uMatParams = gl.getUniformLocation(prog, 'uMatParams');
  uClipPlane = gl.getUniformLocation(prog, 'uClipPlane');
  uClipEnabled = gl.getUniformLocation(prog, 'uClipEnabled');
  dynLineBuf = gl.createBuffer();
  dynTriBuf = gl.createBuffer();

  PARTS.forEach(p => {{
    const m = decodePartMesh(p);
    p._mesh = m;
    p.vBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, p.vBuf); gl.bufferData(gl.ARRAY_BUFFER, m.pos, gl.STATIC_DRAW);
    p.nBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, p.nBuf); gl.bufferData(gl.ARRAY_BUFFER, m.nrm, gl.STATIC_DRAW);
    if (m.indexed) {{
      p.iBuf = gl.createBuffer(); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, p.iBuf); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, m.idx, gl.STATIC_DRAW);
      p.eiBuf = gl.createBuffer(); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, p.eiBuf); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, m.eIdx, gl.STATIC_DRAW);
      p.idxType = m.idxType;
    }} else {{
      p.eBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, p.eBuf); gl.bufferData(gl.ARRAY_BUFFER, m.edges, gl.STATIC_DRAW);
    }}
    p.vCount = m.count; p.eCount = m.edgeCount; p.indexed = m.indexed;
    p.rgb = hexRgb(p.color);
  }});
  CTX_VOLS.forEach(v => {{
    if (v.qpos_b64) {{
      const m = decodePartMesh(v);
      v._mesh = m;
      v.vBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, v.vBuf); gl.bufferData(gl.ARRAY_BUFFER, m.pos, gl.STATIC_DRAW);
      v.nBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, v.nBuf); gl.bufferData(gl.ARRAY_BUFFER, m.nrm, gl.STATIC_DRAW);
      if (m.indexed) {{
        v.iBuf = gl.createBuffer(); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, v.iBuf); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, m.idx, gl.STATIC_DRAW);
        v.eiBuf = gl.createBuffer(); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, v.eiBuf); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, m.eIdx, gl.STATIC_DRAW);
        v.idxType = m.idxType;
      }} else {{
        v.eBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, v.eBuf); gl.bufferData(gl.ARRAY_BUFFER, m.edges, gl.STATIC_DRAW);
      }}
      v.vCount = m.count; v.eCount = m.edgeCount; v.indexed = m.indexed;
      v.rgb = hexRgb(v.color);
      v.alpha = v.alpha ?? 1.0;
    }} else {{
      const d = v._dims;
      let b = d.isCyl ? makeCylinderBuffers(d.cx,d.cy,d.cz,d.r,d.sz) : makeBoxBuffers(d.cx,d.cy,d.cz,d.sx,d.sy,d.sz);
      b = primRotateBuffers(b, d.cx, d.cy, d.cz, d.rot);
      v._mesh = {{ indexed: false, pos: b.pos, nrm: b.nrm, count: b.count }};
      v.vBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, v.vBuf); gl.bufferData(gl.ARRAY_BUFFER, b.pos, gl.STATIC_DRAW);
      v.nBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, v.nBuf); gl.bufferData(gl.ARRAY_BUFFER, b.nrm, gl.STATIC_DRAW);
      v.eBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, v.eBuf); gl.bufferData(gl.ARRAY_BUFFER, b.edges, gl.STATIC_DRAW);
      v.vCount = b.count; v.eCount = b.edgeCount; v.indexed = false;
      v.rgb = hexRgb(v.color);
      v.alpha = v.alpha ?? 0.42;
    }}
  }});

  // Major + Minor Engineering Grid & RGB Origin Trihedron
  gridStepMm = Math.max(1, Math.pow(10, Math.floor(Math.log10(Math.max(10, matrixSpan / 6)))));
  const half = Math.ceil((matrixSpan * 0.95) / gridStepMm) * gridStepMm;
  const gMinor = [], gMajor = [], zBed = gMin[2] - 0.35;
  for (let i = -Math.round(half / gridStepMm); i <= Math.round(half / gridStepMm); i++) {{
    const t = i * gridStepMm;
    const arr = (i % 5 === 0) ? gMajor : gMinor;
    arr.push(gCenter[0]+t, gCenter[1]-half, zBed, gCenter[0]+t, gCenter[1]+half, zBed);
    arr.push(gCenter[0]-half, gCenter[1]+t, zBed, gCenter[0]+half, gCenter[1]+t, zBed);
  }}
  gridMinorBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, gridMinorBuf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(gMinor), gl.STATIC_DRAW);
  gridMinorCount = gMinor.length / 3;
  gridMajorBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, gridMajorBuf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(gMajor), gl.STATIC_DRAW);
  gridMajorCount = gMajor.length / 3;
  const axLen = Math.max(12, gridStepMm * 2.2);
  originAxesBuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, originAxesBuf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0,0,zBed, axLen,0,zBed, 0,0,zBed, 0,axLen,zBed, 0,0,zBed, 0,0,zBed+axLen]), gl.STATIC_DRAW);
}}

function mul4(a, b) {{
  const o = new Float32Array(16);
  for (let c=0;c<4;c++) for (let r=0;r<4;r++)
    o[c*4+r] = a[r]*b[c*4] + a[4+r]*b[c*4+1] + a[8+r]*b[c*4+2] + a[12+r]*b[c*4+3];
  return o;
}}
function perspective(fov, asp, n, f) {{
  const t = 1 / Math.tan(fov/2), m = new Float32Array(16);
  m[0]=t/asp; m[5]=t; m[10]=(f+n)/(n-f); m[11]=-1; m[14]=(2*f*n)/(n-f); return m;
}}
function ortho(l, r, b, t, n, f) {{
  const m = new Float32Array(16);
  m[0]=2/(r-l); m[5]=2/(t-b); m[10]=-2/(f-n);
  m[12]=-(r+l)/(r-l); m[13]=-(t+b)/(t-b); m[14]=-(f+n)/(f-n); m[15]=1; return m;
}}
function lookAt(eye, ctr, up) {{
  let zx=eye[0]-ctr[0], zy=eye[1]-ctr[1], zz=eye[2]-ctr[2];
  let zl=Math.hypot(zx,zy,zz)||1; zx/=zl; zy/=zl; zz/=zl;
  let xx=up[1]*zz-up[2]*zy, xy=up[2]*zx-up[0]*zz, xz=up[0]*zy-up[1]*zx;
  let xl=Math.hypot(xx,xy,xz)||1; xx/=xl; xy/=xl; xz/=xl;
  let yx=zy*xz-zz*xy, yy=zz*xx-zx*xz, yz=zx*xy-zy*xx;
  return new Float32Array([
    xx,yx,zx,0, xy,yy,zy,0, xz,yz,zz,0,
    -(xx*eye[0]+xy*eye[1]+xz*eye[2]), -(yx*eye[0]+yy*eye[1]+yz*eye[2]), -(zx*eye[0]+zy*eye[1]+zz*eye[2]), 1
  ]);
}}
function getCameraEye() {{
  return [
    target[0] + dist * Math.cos(pitch) * Math.cos(yaw),
    target[1] + dist * Math.cos(pitch) * Math.sin(yaw),
    target[2] + dist * Math.sin(pitch)
  ];
}}
function getProjView(cw, ch) {{
  const curSpan = Math.max(8, getActiveSpan());
  const eye = getCameraEye();
  const asp = cw / Math.max(1, ch);
  const farD = Math.max(gSpan, matrixSpan) * 10 + dist * 4;
  let proj;
  if (orthoMode) {{
    const halfH = dist * Math.tan(0.66 / 2);
    const halfW = halfH * asp;
    proj = ortho(-halfW, halfW, -halfH, halfH, -farD, farD);
  }} else {{
    const nearD = Math.max(0.5, Math.min(dist * 0.05, curSpan * 0.05));
    proj = perspective(0.66, asp, nearD, farD);
  }}
  const view = lookAt(eye, target, [0, 0, 1]);
  return {{ eye, proj, view, mvp: mul4(proj, view) }};
}}

function drawItemSolid(it, shift, rgba, unlit, boost = 0.0, matParams = null) {{
  if (!it.vCount) return;
  gl.bindBuffer(gl.ARRAY_BUFFER, it.vBuf);
  gl.enableVertexAttribArray(aPos);
  gl.vertexAttribPointer(aPos, 3, gl.FLOAT, false, 0, 0);
  if (it.nBuf && !unlit) {{
    gl.bindBuffer(gl.ARRAY_BUFFER, it.nBuf);
    gl.enableVertexAttribArray(aNrm);
    gl.vertexAttribPointer(aNrm, 3, gl.FLOAT, false, 0, 0);
  }} else {{
    gl.disableVertexAttribArray(aNrm);
  }}
  const _kxfS = getItemKinTransform(it);
  gl.uniformMatrix3fv(uRot, false, _kxfS.R);
  gl.uniform3fv(uTrans, _kxfS.T);
  gl.uniform3fv(uShift, shift);
  gl.uniform4fv(uColor, rgba);
  gl.uniform1f(uUnlit, unlit ? 1.0 : 0.0);
  gl.uniform1f(uBoost, boost);
  gl.uniform3fv(uMatParams, matParams || DEFAULT_MAT_PARAMS);
  if (it.indexed) {{
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, it.iBuf);
    gl.drawElements(gl.TRIANGLES, it.vCount, it.idxType, 0);
  }} else {{
    gl.drawArrays(gl.TRIANGLES, 0, it.vCount);
  }}
}}
function drawItemEdges(it, shift, rgba) {{
  if (!it.eCount) return;
  const _kxfE = getItemKinTransform(it);
  gl.uniformMatrix3fv(uRot, false, _kxfE.R);
  gl.uniform3fv(uTrans, _kxfE.T);
  gl.uniform3fv(uShift, shift);
  gl.uniform4fv(uColor, rgba);
  gl.uniform1f(uUnlit, 1.0);
  gl.uniform1f(uBoost, 0.0);
  gl.disableVertexAttribArray(aNrm);
  if (it.indexed) {{
    gl.bindBuffer(gl.ARRAY_BUFFER, it.vBuf);
    gl.enableVertexAttribArray(aPos);
    gl.vertexAttribPointer(aPos, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, it.eiBuf);
    gl.drawElements(gl.LINES, it.eCount, it.idxType, 0);
  }} else {{
    gl.bindBuffer(gl.ARRAY_BUFFER, it.eBuf);
    gl.enableVertexAttribArray(aPos);
    gl.vertexAttribPointer(aPos, 3, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.LINES, 0, it.eCount);
  }}
}}
function drawLines(buf, count, shift, rgba, offset = 0) {{
  if (!count) return;
  gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.enableVertexAttribArray(aPos);
  gl.vertexAttribPointer(aPos, 3, gl.FLOAT, false, 0, 0);
  gl.disableVertexAttribArray(aNrm);
  gl.uniformMatrix3fv(uRot, false, IDENT_ROT);
  gl.uniform3fv(uTrans, ZERO_VEC);
  gl.uniform3fv(uShift, shift);
  gl.uniform4fv(uColor, rgba);
  gl.uniform1f(uUnlit, 1.0);
  gl.uniform1f(uBoost, 0.0);
  gl.drawArrays(gl.LINES, offset, count);
}}
function drawDynLines(arr, rgba) {{
  if (!arr.length) return;
  gl.bindBuffer(gl.ARRAY_BUFFER, dynLineBuf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(arr), gl.DYNAMIC_DRAW);
  drawLines(dynLineBuf, arr.length / 3, [0,0,0], rgba);
}}

// Clickable 6-Face XYZ Gizmo
let gizmoHits = [];
function drawGizmo() {{
  if (!gizmoCtx) return;
  const ctx = gizmoCtx, w = gizmoCanvas.width, h = gizmoCanvas.height;
  const isDk = document.documentElement.dataset.theme === 'dark';
  ctx.clearRect(0, 0, w, h);
  ctx.beginPath();
  ctx.arc(w/2, h/2, 58, 0, Math.PI * 2);
  ctx.fillStyle = isDk ? 'rgba(22,27,34,0.82)' : 'rgba(255,255,255,0.84)';
  ctx.fill();
  ctx.strokeStyle = isDk ? 'rgba(139,148,158,0.32)' : 'rgba(24,24,27,0.18)';
  ctx.lineWidth = 2;
  ctx.stroke();

  const eye = getCameraEye();
  const vm = lookAt(eye, target, [0, 0, 1]);
  const axes = [
    {{ lbl: '+X', v: [1,0,0], col: '#DC2626', cam: 'right', pos: true }},
    {{ lbl: '-X', v: [-1,0,0], col: '#991B1B', cam: 'left', pos: false }},
    {{ lbl: '+Y', v: [0,1,0], col: '#16A34A', cam: 'back', pos: true }},
    {{ lbl: '-Y', v: [0,-1,0], col: '#166534', cam: 'front', pos: false }},
    {{ lbl: '+Z', v: [0,0,1], col: '#2563EB', cam: 'top', pos: true }},
    {{ lbl: '-Z', v: [0,0,-1], col: '#1E40AF', cam: 'bottom', pos: false }},
  ].map(a => {{
    const x = vm[0]*a.v[0] + vm[4]*a.v[1] + vm[8]*a.v[2];
    const y = vm[1]*a.v[0] + vm[5]*a.v[1] + vm[9]*a.v[2];
    const z = vm[2]*a.v[0] + vm[6]*a.v[1] + vm[10]*a.v[2];
    return {{ ...a, sx: w/2 + x*40, sy: h/2 - y*40, z }};
  }}).sort((a, b) => a.z - b.z);
  gizmoHits = axes;

  axes.forEach(a => {{
    if (a.pos) {{
      ctx.beginPath();
      ctx.moveTo(w/2, h/2);
      ctx.lineTo(a.sx, a.sy);
      ctx.strokeStyle = a.col;
      ctx.lineWidth = 3;
      ctx.stroke();
    }}
    const rad = a.pos ? 11 : 7.5;
    ctx.beginPath();
    ctx.arc(a.sx, a.sy, rad, 0, Math.PI*2);
    ctx.fillStyle = a.pos ? a.col : (isDk ? 'rgba(56,64,78,0.85)' : 'rgba(228,228,231,0.92)');
    ctx.fill();
    if (!a.pos) {{ ctx.strokeStyle = a.col; ctx.lineWidth = 1.5; ctx.stroke(); }}
    ctx.fillStyle = a.pos ? '#FFF' : (isDk ? '#C9D1D9' : '#3F3F46');
    ctx.font = a.pos ? 'bold 10px sans-serif' : 'bold 8.5px sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(a.pos ? a.lbl[1] : a.lbl, a.sx, a.sy + 0.5);
  }});
}}

function renderPickBuffer() {{
  if (!gl || !pickDirty) return;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const cw = canvas.clientWidth || 880, ch = canvas.clientHeight || 560;
  ensurePickFbo(cw * dpr, ch * dpr);
  gl.bindFramebuffer(gl.FRAMEBUFFER, pickFbo);
  gl.viewport(0, 0, pickW, pickH);
  gl.clearColor(0, 0, 0, 0);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  gl.enable(gl.DEPTH_TEST);
  gl.disable(gl.BLEND);
  gl.disable(gl.POLYGON_OFFSET_FILL);

  const {{ mvp, eye }} = getProjView(cw, ch);
  gl.uniformMatrix4fv(uMVP, false, mvp);
  gl.uniform3fv(uEye, eye);
  gl.uniform1f(uClipEnabled, clipEnabled ? 1.0 : 0.0);
  gl.uniform4fv(uClipPlane, getClipUniform());

  ALL_3D.forEach((it, idx) => {{
    if (it._isCtx && !showCtx) return;
    if (it.layer && layerVis[it.layer] === false) return;
    const gid = itemGroupId(it);
    if (hiddenIds.has(gid)) return;
    if (soloId && gid !== soloId) return;
    const code = idx + 1;
    const rgba = [(code & 255) / 255, ((code >> 8) & 255) / 255, 0.0, 1.0];
    drawItemSolid(it, getItemShift(it), rgba, true);
  }});
  gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  pickDirty = false;
}}

function pickItemAt(clientX, clientY) {{
  if (!gl) return null;
  const rect = canvas.getBoundingClientRect();
  const nx = (clientX - rect.left) / Math.max(1, rect.width);
  const ny = 1.0 - (clientY - rect.top) / Math.max(1, rect.height);
  if (nx < 0 || ny < 0 || nx > 1 || ny > 1) return null;
  renderPickBuffer();
  const px = Math.min(pickW - 1, Math.max(0, Math.floor(nx * pickW)));
  const py = Math.min(pickH - 1, Math.max(0, Math.floor(ny * pickH)));
  gl.bindFramebuffer(gl.FRAMEBUFFER, pickFbo);
  const pixel = new Uint8Array(4);
  gl.readPixels(px, py, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
  gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  const code = pixel[0] + (pixel[1] << 8);
  if (code < 1 || code > ALL_3D.length) return null;
  const hit = ALL_3D[code - 1];
  return (hit && hit.group_id && hit.group_id !== hit.id) ? (find3DItem(hit.group_id) || hit) : hit;
}}

function render3D() {{
  if (!gl) return;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const cw = canvas.clientWidth || 880, ch = canvas.clientHeight || 560;
  if (canvas.width !== Math.round(cw*dpr) || canvas.height !== Math.round(ch*dpr)) {{
    canvas.width = Math.round(cw*dpr); canvas.height = Math.round(ch*dpr);
    pickDirty = true;
  }}
  gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  gl.viewport(0, 0, canvas.width, canvas.height);
  gl.clearColor(0, 0, 0, 0);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  gl.enable(gl.DEPTH_TEST);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

  const {{ eye, view, mvp }} = getProjView(cw, ch);
  gl.uniformMatrix4fv(uMVP, false, mvp);
  gl.uniform3fv(uEye, eye);

  // Camera-relative studio key & fill lights (no dark backfaces when orbiting)
  const rx = view[0], ry = view[4], rz = view[8];
  const ux = view[1], uy = view[5], uz = view[9];
  const fx = view[2], fy = view[6], fz = view[10];
  let l1x = 0.45*rx + 0.55*ux + 0.70*fx, l1y = 0.45*ry + 0.55*uy + 0.70*fy, l1z = 0.45*rz + 0.55*uz + 0.70*fz;
  const l1l = Math.hypot(l1x, l1y, l1z) || 1;
  let l2x = -0.65*rx + 0.25*ux + 0.45*fx, l2y = -0.65*ry + 0.25*uy + 0.45*fy, l2z = -0.65*rz + 0.25*uz + 0.45*fz;
  const l2l = Math.hypot(l2x, l2y, l2z) || 1;
  gl.uniform3fv(uLight1, [l1x/l1l, l1y/l1l, l1z/l1l]);
  gl.uniform3fv(uLight2, [l2x/l2l, l2y/l2l, l2z/l2l]);

  // Grid & Origin Axes (unclipped)
  gl.uniform1f(uClipEnabled, 0.0);
  if (!soloId) {{
    const isDk = document.documentElement.dataset.theme === 'dark';
    drawLines(gridMinorBuf, gridMinorCount, [0,0,0], isDk ? [0.46, 0.54, 0.66, 0.14] : [0.55, 0.52, 0.47, 0.20]);
    drawLines(gridMajorBuf, gridMajorCount, [0,0,0], isDk ? [0.58, 0.68, 0.82, 0.30] : [0.45, 0.43, 0.39, 0.38]);
    drawLines(originAxesBuf, 2, [0,0,0], [0.86, 0.15, 0.15, 0.78], 0);
    drawLines(originAxesBuf, 2, [0,0,0], [0.09, 0.64, 0.29, 0.78], 2);
    drawLines(originAxesBuf, 2, [0,0,0], [0.15, 0.39, 0.92, 0.78], 4);
  }}

  // Enable clipping plane for solids & edges
  gl.uniform1f(uClipEnabled, clipEnabled ? 1.0 : 0.0);
  gl.uniform4fv(uClipPlane, getClipUniform());

  const curStepObj = (activeStepIdx >= 0 && STEPS[activeStepIdx]) ? STEPS[activeStepIdx] : null;
  const curStepNum = curStepObj ? (curStepObj.step ?? (activeStepIdx + 1)) : null;

  const transparent = [];
  gl.enable(gl.POLYGON_OFFSET_FILL);
  gl.polygonOffset(1.0, 1.0);

  for (const it of ALL_3D) {{
    if (it._isCtx && !showCtx) continue;
    if (it.layer && layerVis[it.layer] === false) continue;
    const gid = itemGroupId(it);
    if (hiddenIds.has(gid)) continue;
    if (soloId && gid !== soloId) continue;
    const shift = getItemShift(it);
    const isSel = selectedId && gid === selectedId;
    const isHov = hoveredId && gid === hoveredId && !isSel;
    const preset = (!it._isCtx && CMF_PRESETS[cmfPreset]) ? CMF_PRESETS[cmfPreset] : null;
    const drawRgb = preset ? preset.rgb : it.rgb;
    const matParams = preset ? preset.matParams : DEFAULT_MAT_PARAMS;
    let baseAlpha = it._isCtx ? (matrixMode ? Math.max(it.alpha, 0.88) : it.alpha) : ((typeof it.opacity === 'number' && it.opacity >= 0.05) ? it.opacity : 1.0);
    if (preset && preset.alpha < 0.99) baseAlpha = Math.min(baseAlpha, preset.alpha);
    if (!it._isCtx && !isSel) baseAlpha = Math.min(baseAlpha, globalOpacity);
    let alpha = baseAlpha;

    if (soloId === gid) {{
      alpha = baseAlpha;
    }} else if (curStepNum !== null && !matrixMode && (!it._isCtx || typeof it.step === 'number')) {{
      const pStep = it.step || 1;
      if (pStep > curStepNum) alpha = 0.04;
      else if (pStep < curStepNum) alpha = selectedId ? (isSel ? baseAlpha : Math.min(0.16, baseAlpha)) : Math.min(0.60, baseAlpha);
      else alpha = (selectedId && !isSel) ? Math.min(0.20, baseAlpha) : baseAlpha;
    }} else {{
      const isDim = (selectedId && !isSel) || (ghost && !isSel);
      if (isDim) alpha = Math.min(0.14, baseAlpha);
    }}
    if (xrayMode && !soloId) {{
      if (!it._isCtx) alpha = Math.min(alpha, 0.30);
      else alpha = Math.max(alpha, 0.96);
    }}

    if (alpha < 0.99) {{
      const wc = getItemWorldCenter(it);
      const d2 = (wc[0]-eye[0])**2 + (wc[1]-eye[1])**2 + (wc[2]-eye[2])**2;
      transparent.push({{ it, shift, alpha, isSel, isHov, d2, drawRgb, matParams }});
    }} else {{
      if (it.shape === 'cots_model') {{
        gl.disable(gl.POLYGON_OFFSET_FILL);
        if (!clipEnabled) {{ gl.enable(gl.CULL_FACE); gl.cullFace(gl.BACK); }} else gl.disable(gl.CULL_FACE);
      }} else {{
        gl.disable(gl.CULL_FACE);
        gl.enable(gl.POLYGON_OFFSET_FILL);
      }}
      drawItemSolid(it, shift, [drawRgb[0], drawRgb[1], drawRgb[2], 1.0], false, isSel ? 1.0 : (isHov ? 0.55 : 0.0), matParams);
      if (showEdges && it.eCount) {{
        drawItemEdges(it, shift, isSel ? [0.06, 0.46, 0.43, 0.72] : (isHov ? [0.85, 0.47, 0.02, 0.70] : [0.09, 0.09, 0.11, 0.34]));
      }}
    }}
  }}
  gl.disable(gl.CULL_FACE);
  gl.disable(gl.POLYGON_OFFSET_FILL);

  // Back-to-front depth-sorted transparency (eliminates alpha order artifacts)
  transparent.sort((a, b) => b.d2 - a.d2);
  gl.depthMask(false);
  for (const {{ it, shift, alpha, isSel, isHov, drawRgb, matParams }} of transparent) {{
    drawItemSolid(it, shift, [drawRgb[0], drawRgb[1], drawRgb[2], alpha], false, isSel ? 0.75 : (isHov ? 0.45 : 0.0), matParams);
    if (showEdges && alpha >= 0.16 && it.eCount) {{
      drawItemEdges(it, shift, isSel ? [0.06, 0.46, 0.43, 0.65] : [drawRgb[0]*0.4, drawRgb[1]*0.4, drawRgb[2]*0.4, Math.min(0.48, alpha * 0.58)]);
    }}
  }}
  gl.depthMask(true);

  // Unclipped CAD Overlays: Selected BBox Wireframe, Clipping Plane Frame & 3D Measurement Line
  gl.uniform1f(uClipEnabled, 0.0);
  if (selectedId) {{
    const sp = find3DItem(selectedId);
    if (sp && !hiddenIds.has(sp.id)) {{
      const sh = getItemShift(sp), b = sp.bbox;
      const x0=b[0]+sh[0], x1=b[1]+sh[0], y0=b[2]+sh[1], y1=b[3]+sh[1], z0=b[4]+sh[2], z1=b[5]+sh[2];
      drawDynLines([
        x0,y0,z0,x1,y0,z0, x1,y0,z0,x1,y1,z0, x1,y1,z0,x0,y1,z0, x0,y1,z0,x0,y0,z0,
        x0,y0,z1,x1,y0,z1, x1,y0,z1,x1,y1,z1, x1,y1,z1,x0,y1,z1, x0,y1,z1,x0,y0,z1,
        x0,y0,z0,x0,y0,z1, x1,y0,z0,x1,y0,z1, x1,y1,z0,x1,y1,z1, x0,y1,z0,x0,y1,z1
      ], [0.06, 0.46, 0.43, 0.55]);
    }}
  }}
  if (clipEnabled) {{
    const v = getClipWorldVal();
    const pad = Math.max(8, gSpan * 0.12);
    const x0=gMin[0]-pad, x1=gMax[0]+pad, y0=gMin[1]-pad, y1=gMax[1]+pad, z0=gMin[2]-pad, z1=gMax[2]+pad;
    let pts;
    if (clipAxis === 'x') pts = [v,y0,z0, v,y1,z0, v,y1,z0, v,y1,z1, v,y1,z1, v,y0,z1, v,y0,z1, v,y0,z0];
    else if (clipAxis === 'y') pts = [x0,v,z0, x1,v,z0, x1,v,z0, x1,v,z1, x1,v,z1, x0,v,z1, x0,v,z1, x0,v,z0];
    else pts = [x0,y0,v, x1,y0,v, x1,y0,v, x1,y1,v, x1,y1,v, x0,y1,v, x0,y1,v, x0,y0,v];
    drawDynLines(pts, [0.96, 0.62, 0.04, 0.85]);
  }}
  if (measurePts.length) {{
    gl.disable(gl.DEPTH_TEST);
    const ms = Math.max(1.2, getActiveSpan() * 0.025);
    measurePts.forEach((pt, idx) => {{
      const col = idx === 0 ? [0.06, 0.72, 0.51, 1.0] : [0.96, 0.45, 0.08, 1.0];
      drawDynLines([
        pt[0]-ms,pt[1],pt[2], pt[0]+ms,pt[1],pt[2],
        pt[0],pt[1]-ms,pt[2], pt[0],pt[1]+ms,pt[2],
        pt[0],pt[1],pt[2]-ms, pt[0],pt[1],pt[2]+ms
      ], col);
    }});
    if (measurePts.length === 2) {{
      const a = measurePts[0], b = measurePts[1];
      drawDynLines([a[0],a[1],a[2], b[0],b[1],b[2]], [0.98, 0.80, 0.08, 1.0]);
      drawDynLines([a[0],a[1],a[2], b[0],a[1],a[2]], [0.94, 0.27, 0.27, 0.70]);
      drawDynLines([b[0],a[1],a[2], b[0],b[1],a[2]], [0.13, 0.77, 0.37, 0.70]);
      drawDynLines([b[0],b[1],a[2], b[0],b[1],b[2]], [0.23, 0.51, 0.96, 0.70]);
    }}
    gl.enable(gl.DEPTH_TEST);
  }}

  if (showHotspots && Array.isArray(DIAG_HOTSPOTS) && DIAG_HOTSPOTS.length) {{
    gl.disable(gl.DEPTH_TEST);
    const hsBase = Math.max(1.8, gSpan * 0.022);
    DIAG_HOTSPOTS.forEach((h, hIdx) => {{
      const pt = h && h.xyz_mm;
      if (!Array.isArray(pt) || pt.length !== 3) return;
      const isAct = hIdx === activeHotspotIdx;
      const r = isAct ? hsBase * 1.6 : hsBase;
      const col = h.severity === 'warn'
        ? (isAct ? [0.99, 0.78, 0.14, 1.0] : [0.96, 0.62, 0.04, 0.92])
        : (isAct ? [1.0, 0.24, 0.24, 1.0] : [0.94, 0.18, 0.18, 0.94]);
      const [x, y, z] = pt;
      drawDynLines([
        x-r,y,z, x+r,y,z, x,y-r,z, x,y+r,z, x,y,z-r, x,y,z+r,
        x-r*0.55,y-r*0.55,z-r*0.55, x+r*0.55,y-r*0.55,z-r*0.55,
        x+r*0.55,y-r*0.55,z-r*0.55, x+r*0.55,y+r*0.55,z-r*0.55,
        x+r*0.55,y+r*0.55,z-r*0.55, x-r*0.55,y+r*0.55,z-r*0.55,
        x-r*0.55,y+r*0.55,z-r*0.55, x-r*0.55,y-r*0.55,z-r*0.55,
        x-r*0.55,y-r*0.55,z+r*0.55, x+r*0.55,y-r*0.55,z+r*0.55,
        x+r*0.55,y-r*0.55,z+r*0.55, x+r*0.55,y+r*0.55,z+r*0.55,
        x+r*0.55,y+r*0.55,z+r*0.55, x-r*0.55,y+r*0.55,z+r*0.55,
        x-r*0.55,y+r*0.55,z+r*0.55, x-r*0.55,y-r*0.55,z+r*0.55
      ], col);
    }});
    gl.enable(gl.DEPTH_TEST);
  }}

  drawGizmo();

  let modeTag = matrixMode ? '矩阵平铺' : (curStepNum !== null ? `第 ${{curStepNum}}/${{STEPS.length}} 步` : (orthoMode ? '正交装配' : '透视装配'));
  let dimStr = `包络 ${{(gMax[0]-gMin[0]).toFixed(0)}}×${{(gMax[1]-gMin[1]).toFixed(0)}}×${{(gMax[2]-gMin[2]).toFixed(0)}} mm · 网格 ${{gridStepMm}} mm`;
  if (soloId) {{
    const sp = find3DItem(soloId);
    if (sp) {{
      modeTag = `独显 · ${{sp.name}}`;
      dimStr = `${{sp.size[0].toFixed(1)}}×${{sp.size[1].toFixed(1)}}×${{sp.size[2].toFixed(1)}} mm${{sp.n_tris ? ' · ' + sp.n_tris + ' tris' : ''}}`;
    }}
  }}
  document.getElementById('hudInfo').textContent = `${{modeTag}} · ${{dimStr}}`;
}}

// Exact CPU Ray-Triangle Intersection for 3D Surface Measurement (respects clipping plane)
function raycastSurface3D(clientX, clientY) {{
  const rect = canvas.getBoundingClientRect();
  const cw = rect.width || 880, ch = rect.height || 560;
  const ndcX = ((clientX - rect.left) / cw) * 2 - 1;
  const ndcY = 1 - ((clientY - rect.top) / ch) * 2;
  const {{ eye, view }} = getProjView(cw, ch);
  const asp = cw / Math.max(1, ch);
  const rx = view[0], ry = view[4], rz = view[8];
  const ux = view[1], uy = view[5], uz = view[9];
  const fx = -view[2], fy = -view[6], fz = -view[10];
  let ro, rd;
  if (orthoMode) {{
    const halfH = dist * Math.tan(0.66 / 2), halfW = halfH * asp;
    ro = [eye[0] + ndcX*halfW*rx + ndcY*halfH*ux, eye[1] + ndcX*halfW*ry + ndcY*halfH*uy, eye[2] + ndcX*halfW*rz + ndcY*halfH*uz];
    rd = [fx, fy, fz];
  }} else {{
    const tanH = Math.tan(0.66 / 2);
    let dx = fx + ndcX*asp*tanH*rx + ndcY*tanH*ux;
    let dy = fy + ndcX*asp*tanH*ry + ndcY*tanH*uy;
    let dz = fz + ndcX*asp*tanH*rz + ndcY*tanH*uz;
    const dl = Math.hypot(dx, dy, dz) || 1;
    ro = eye; rd = [dx/dl, dy/dl, dz/dl];
  }}
  const cp = clipEnabled ? getClipUniform() : null;
  let bestT = 1e18, bestPt = null;
  for (const it of ALL_3D) {{
    if (it._isCtx && !showCtx) continue;
    if (it.layer && layerVis[it.layer] === false) continue;
    const gid = itemGroupId(it);
    if (hiddenIds.has(gid)) continue;
    if (soloId && gid !== soloId) continue;
    const sh = getItemShift(it), m = it._mesh, kxf = getItemKinTransform(it);
    if (!m || !m.pos) continue;
    const pos = m.pos, idx = m.indexed ? m.idx : null;
    const nTri = Math.floor(m.count / 3);
    const kR = kxf.R, kT = kxf.T;
    for (let t = 0; t < nTri; t++) {{
      const i0 = (idx ? idx[t*3] : t*3) * 3, i1 = (idx ? idx[t*3+1] : t*3+1) * 3, i2 = (idx ? idx[t*3+2] : t*3+2) * 3;
      const ax = kR[0]*pos[i0] + kR[3]*pos[i0+1] + kR[6]*pos[i0+2] + kT[0] + sh[0];
      const ay = kR[1]*pos[i0] + kR[4]*pos[i0+1] + kR[7]*pos[i0+2] + kT[1] + sh[1];
      const az = kR[2]*pos[i0] + kR[5]*pos[i0+1] + kR[8]*pos[i0+2] + kT[2] + sh[2];
      const bx = kR[0]*pos[i1] + kR[3]*pos[i1+1] + kR[6]*pos[i1+2] + kT[0] + sh[0];
      const by = kR[1]*pos[i1] + kR[4]*pos[i1+1] + kR[7]*pos[i1+2] + kT[1] + sh[1];
      const bz = kR[2]*pos[i1] + kR[5]*pos[i1+1] + kR[8]*pos[i1+2] + kT[2] + sh[2];
      const cx = kR[0]*pos[i2] + kR[3]*pos[i2+1] + kR[6]*pos[i2+2] + kT[0] + sh[0];
      const cy = kR[1]*pos[i2] + kR[4]*pos[i2+1] + kR[7]*pos[i2+2] + kT[1] + sh[1];
      const cz = kR[2]*pos[i2] + kR[5]*pos[i2+1] + kR[8]*pos[i2+2] + kT[2] + sh[2];
      const e1x=bx-ax, e1y=by-ay, e1z=bz-az;
      const e2x=cx-ax, e2y=cy-ay, e2z=cz-az;
      const px=rd[1]*e2z-rd[2]*e2y, py=rd[2]*e2x-rd[0]*e2z, pz=rd[0]*e2y-rd[1]*e2x;
      const det = e1x*px + e1y*py + e1z*pz;
      if (Math.abs(det) < 1e-8) continue;
      const invD = 1 / det;
      const tx=ro[0]-ax, ty=ro[1]-ay, tz=ro[2]-az;
      const u = (tx*px + ty*py + tz*pz) * invD;
      if (u < 0 || u > 1) continue;
      const qx=ty*e1z-tz*e1y, qy=tz*e1x-tx*e1z, qz=tx*e1y-ty*e1x;
      const v = (rd[0]*qx + rd[1]*qy + rd[2]*qz) * invD;
      if (v < 0 || u + v > 1) continue;
      const hitT = (e2x*qx + e2y*qy + e2z*qz) * invD;
      if (hitT > 0.01 && hitT < bestT) {{
        const hx=ro[0]+rd[0]*hitT, hy=ro[1]+rd[1]*hitT, hz=ro[2]+rd[2]*hitT;
        if (cp && (hx*cp[0] + hy*cp[1] + hz*cp[2] > cp[3] + 1e-3)) continue;
        bestT = hitT; bestPt = [hx, hy, hz];
      }}
    }}
  }}
  return bestPt;
}}

function updateMeasureHud() {{
  const bar = document.getElementById('cadMeasureBar');
  const txt = document.getElementById('cadMeasureTxt');
  bar.classList.toggle('show', measureMode);
  canvas.classList.toggle('measure-cursor', measureMode);
  document.getElementById('btnMeasure').classList.toggle('on', measureMode);
  if (!measureMode) return;
  if (measurePts.length === 0) txt.textContent = '3D 测距：点击模型表面选取第 1 点…';
  else if (measurePts.length === 1) {{
    const a = measurePts[0];
    txt.textContent = `点 A (${{a[0].toFixed(1)}}, ${{a[1].toFixed(1)}}, ${{a[2].toFixed(1)}}) mm → 请点击第 2 点…`;
  }} else {{
    const a = measurePts[0], b = measurePts[1];
    const dx = Math.abs(b[0]-a[0]), dy = Math.abs(b[1]-a[1]), dz = Math.abs(b[2]-a[2]);
    const d = Math.hypot(dx, dy, dz);
    txt.textContent = `距离 ${{d.toFixed(2)}} mm (ΔX ${{dx.toFixed(1)}} · ΔY ${{dy.toFixed(1)}} · ΔZ ${{dz.toFixed(1)}} mm)`;
  }}
}}

// Single-part inspection & camera actions
function updateInspector() {{
  if (typeof syncLaserHighlight === 'function') syncLaserHighlight(soloId || selectedId);
  const bar = document.getElementById('partInspector');
  const it = find3DItem(soloId || selectedId);
  if (!it || measureMode) {{ bar.classList.remove('show'); return; }}
  bar.classList.add('show');
  document.getElementById('piSwatch').style.background = it.color;
  document.getElementById('piName').textContent = it.name;
  document.getElementById('piDims').textContent = `${{it.size[0].toFixed(1)}} × ${{it.size[1].toFixed(1)}} × ${{it.size[2].toFixed(1)}} mm${{it.n_tris ? ' · ' + it.n_tris + ' tris' : ' · 参考体'}}`;
  const btnSolo = document.getElementById('btnPiSolo');
  btnSolo.classList.toggle('on', soloId === it.id);
  btnSolo.textContent = (soloId === it.id) ? '退出独显' : '仅看此件';
  const dl = document.getElementById('btnPiDl');
  if (it.href) {{ dl.style.display = 'inline-block'; dl.href = it.href; }}
  else dl.style.display = 'none';
}}
function focusPart(id, isolate = false) {{
  const it = find3DItem(id);
  if (!it) return;
  hiddenIds.delete(id);
  selectedId = id;
  if (isolate) soloId = id;
  pickDirty = true;
  animateCamTo(getItemWorldCenter(it), Math.max(18, it.span * 1.75), null, null);
  updateInspector(); renderPartList(); renderStepPanel();
}}
function exitSoloAndReset(resetAngles = false) {{
  soloId = null; selectedId = null; pickDirty = true;
  const baseSpan = matrixMode ? matrixSpan : gSpan;
  animateCamTo([...gCenter], baseSpan * 1.42, resetAngles ? 0.72 : null, resetAngles ? 0.45 : null);
  updateInspector(); renderPartList(); renderStepPanel();
}}

// Categorized Part, Reference Volume & Hardware Catalog with Search & Category Eye Toggle
const CAT_LABELS = {{ laser: '激光切割板件（3D 装配预览）', printed: '3D 打印与结构件', pcb: '自制 PCB 板卡', electronics: '外购电子与内部参考体', fasteners: '标准五金紧固件' }};
const partList = document.getElementById('partList');
const partSearch = document.getElementById('partSearch');
const collapsedCats = new Set();
let catCollapseInited = false;

function renderPartList() {{
  partList.innerHTML = '';
  const q = (partSearch ? partSearch.value : '').trim().toLowerCase();
  const btnShowAll = document.getElementById('btnShowAll');
  if (btnShowAll) btnShowAll.style.display = hiddenIds.size ? 'inline-block' : 'none';
  const curStepNum = (activeStepIdx >= 0 && STEPS[activeStepIdx]) ? (STEPS[activeStepIdx].step ?? (activeStepIdx + 1)) : null;
  const groups = {{ laser: [], printed: [], pcb: [], electronics: [], fasteners: [] }};
  PARTS.forEach(p => {{ (groups[p.category] || groups.printed).push({{ ...p, _is3d: true }}); }});
  CTX_VOLS.forEach(v => {{ if (v._submesh) return; (groups[v.category || 'electronics'] || groups.electronics).push({{ ...v, _is3d: true }}); }});
  HW_ITEMS.forEach(h => {{ (groups[h.category || 'fasteners'] || groups.fasteners).push({{ ...h, _is3d: false }}); }});
  if (!catCollapseInited) {{
    catCollapseInited = true;
    for (const [cat, rawItems] of Object.entries(groups)) {{
      if (rawItems.length > 12) collapsedCats.add(cat);
    }}
  }}

  for (const [cat, rawItems] of Object.entries(groups)) {{
    const items = q ? rawItems.filter(it => (it.name || '').toLowerCase().includes(q) || (it.spec || it.note || it.process || '').toLowerCase().includes(q)) : rawItems;
    if (!items.length) continue;
    const cat3d = items.filter(x => x._is3d);
    const allCatHidden = cat3d.length > 0 && cat3d.every(x => hiddenIds.has(x.id));
    const isCollapsed = !q && collapsedCats.has(cat);
    const hdr = document.createElement('div');
    hdr.className = 'cat-hdr' + (isCollapsed ? ' collapsed' : '');
    hdr.title = isCollapsed ? '点击展开该分类零件' : '点击折叠该分类零件';
    hdr.innerHTML = `<span><span class="cat-chev">▾</span>${{CAT_LABELS[cat] || cat}} (${{items.length}})</span>` + (cat3d.length ? `<button type="button" class="cat-eye" title="切换整组显隐">${{allCatHidden ? '🚫 显示组' : '👁 隐藏组'}}</button>` : '');
    hdr.onclick = (ev) => {{
      if (ev.target.closest('.cat-eye')) return;
      if (collapsedCats.has(cat)) collapsedCats.delete(cat);
      else collapsedCats.add(cat);
      renderPartList();
    }};
    if (cat3d.length) {{
      hdr.querySelector('.cat-eye').onclick = (ev) => {{
        ev.stopPropagation();
        if (allCatHidden) cat3d.forEach(x => hiddenIds.delete(x.id));
        else cat3d.forEach(x => {{ hiddenIds.add(x.id); if (soloId === x.id) soloId = null; if (selectedId === x.id) selectedId = null; }});
        pickDirty = true; updateInspector(); renderPartList(); render3D();
      }};
    }}
    partList.appendChild(hdr);
    if (isCollapsed) continue;

    items.forEach(item => {{
      const isHidden = item._is3d && hiddenIds.has(item.id);
      const isSolo = item._is3d && soloId === item.id;
      const isActive = item._is3d && selectedId === item.id;
      const el = document.createElement('div');
      el.className = 'part-item' + (item._is3d ? '' : ' hw-static') + (isSolo ? ' solo' : (isActive ? ' active' : '')) + (isHidden ? ' hidden-part' : '');
      let pillHtml = '';
      if (item._isCtx) pillHtml = '<span class="st-pill">参考体</span>';
      else if (curStepNum !== null && item.step) {{
        if (item.step < curStepNum) pillHtml = '<span class="st-pill done">已装</span>';
        else if (item.step === curStepNum) pillHtml = '<span class="st-pill curr">本步</span>';
        else pillHtml = `<span class="st-pill">第${{item.step}}步</span>`;
      }} else if (item.step) pillHtml = `<span class="st-pill">第${{item.step}}步</span>`;

      const sw = item.color ? `<i class="swatch" style="background:${{item.color}}"></i>` : '';
      const dims = item._is3d ? `${{item.size[0].toFixed(0)}}×${{item.size[1].toFixed(0)}}×${{item.size[2].toFixed(0)}}mm` : '';
      const meta = item._is3d ? `${{dims}} · ${{item.process}}${{item.note ? ' · ' + item.note : ''}}` : `${{item.spec || ''}}`;
      const tools = item._is3d
        ? `<button type="button" class="pt-btn${{isSolo ? ' on' : ''}}" data-act="solo" title="独显并聚焦">🎯</button><button type="button" class="pt-btn" data-act="eye" title="${{isHidden ? '显示' : '隐藏'}}">${{isHidden ? '🚫' : '👁'}}</button>`
        : '';
      el.innerHTML = `<div class="part-head"><span>${{sw}}${{item.name}}</span><span class="part-tools">${{pillHtml}}<span style="font-size:11px;color:#71717A;">×${{item.qty || 1}}</span>${{tools}}</span></div><div class="part-meta">${{meta}}</div>`;

      if (item._is3d) {{
        el.onclick = (ev) => {{
          const actBtn = ev.target.closest('[data-act]');
          if (actBtn) {{
            ev.stopPropagation();
            const act = actBtn.dataset.act;
            if (act === 'solo') {{
              if (soloId === item.id) exitSoloAndReset(false);
              else focusPart(item.id, true);
            }} else if (act === 'eye') {{
              if (hiddenIds.has(item.id)) hiddenIds.delete(item.id);
              else {{
                hiddenIds.add(item.id);
                if (soloId === item.id) soloId = null;
                if (selectedId === item.id) selectedId = null;
              }}
              pickDirty = true; updateInspector(); renderPartList(); render3D();
            }}
            return;
          }}
          if (selectedId === item.id && !soloId) {{
            selectedId = null; updateInspector(); renderPartList(); renderStepPanel(); render3D();
          }} else {{
            if (soloId && soloId !== item.id) soloId = item.id;
            focusPart(item.id, Boolean(soloId));
          }}
        }};
        el.ondblclick = () => {{
          if (soloId === item.id) exitSoloAndReset(false);
          else focusPart(item.id, true);
        }};
      }}
      partList.appendChild(el);
    }});
  }}
}}
if (partSearch) partSearch.oninput = () => renderPartList();

// Step-by-step Assembly Guide controller
function focusCurrentStep() {{
  if (activeStepIdx < 0 || !STEPS[activeStepIdx]) {{
    animateCamTo([...gCenter], gSpan * 1.42, null, null);
    return;
  }}
  const sNum = STEPS[activeStepIdx].step ?? (activeStepIdx + 1);
  const step3d = ALL_3D.filter(it => !it._submesh && it.step === sNum && (!it._isCtx || showCtx));
  if (!step3d.length) {{
    animateCamTo([...gCenter], gSpan * 1.42, null, null);
    return;
  }}
  let mn = [1e9,1e9,1e9], mx = [-1e9,-1e9,-1e9];
  step3d.forEach(it => {{
    const sh = getItemShift(it), b = it.bbox;
    mn[0] = Math.min(mn[0], b[0]+sh[0]); mx[0] = Math.max(mx[0], b[1]+sh[0]);
    mn[1] = Math.min(mn[1], b[2]+sh[1]); mx[1] = Math.max(mx[1], b[3]+sh[1]);
    mn[2] = Math.min(mn[2], b[4]+sh[2]); mx[2] = Math.max(mx[2], b[5]+sh[2]);
  }});
  const ctr = [(mn[0]+mx[0])/2, (mn[1]+mx[1])/2, (mn[2]+mx[2])/2];
  const sp = Math.max(24, Math.hypot(mx[0]-mn[0], mx[1]-mn[1], mx[2]-mn[2]));
  animateCamTo(ctr, Math.min(gSpan * 1.45, sp * 1.65), null, null);
}}
function setStep(idx) {{
  activeStepIdx = idx; soloId = null;
  if (idx >= 0 && matrixMode) {{
    matrixMode = false;
    document.getElementById('btnMatrix').classList.remove('on');
    document.getElementById('btnMatrix').textContent = '零件矩阵：关';
  }}
  selectedId = null; pickDirty = true;
  if (idx < 0) animateCamTo([...gCenter], gSpan * 1.42, null, null);
  else render3D();
  updateInspector(); renderPartList(); renderStepPanel();
}}
function renderStepPanel() {{
  if (!STEPS.length) return;
  const btns = document.getElementById('stepBtns');
  btns.innerHTML = '';
  STEPS.forEach((st, idx) => {{
    const b = document.createElement('button');
    b.type = 'button'; b.textContent = String(st.step ?? (idx + 1));
    if (idx === activeStepIdx) b.className = 'active';
    b.onclick = () => {{ stopPlay(); setStep(idx); }};
    b.ondblclick = () => {{ stopPlay(); setStep(idx); focusCurrentStep(); }};
    btns.appendChild(b);
  }});
  const head = document.getElementById('stepHead'), desc = document.getElementById('stepDesc'), chips = document.getElementById('stepChips');
  chips.innerHTML = '';
  if (activeStepIdx < 0) {{
    head.textContent = `整机装配总览（共 ${{STEPS.length}} 步）`;
    desc.textContent = '点击上方步骤号或「下一步」开始逐层拆解装配；单击零件高亮，双击步骤号或点「聚焦本步」拉近查看。';
  }} else {{
    const st = STEPS[activeStepIdx], sNum = st.step ?? (activeStepIdx + 1);
    head.textContent = `第 ${{sNum}} 步｜${{st.title || ''}}`;
    desc.textContent = st.desc || '';
    const seenIds = new Set();
    const stepParts = PARTS.filter(p => p.step === sNum || (st.parts || []).some(tok => partMatchesToken(p, tok)));
    stepParts.forEach(p => {{
      if (seenIds.has(p.id)) return;
      seenIds.add(p.id);
      const c = document.createElement('button');
      c.type = 'button'; c.className = 'step-chip' + (selectedId === p.id ? ' active' : '');
      c.innerHTML = `<i class="swatch" style="background:${{p.color}};width:9px;height:9px;"></i>${{p.name}} ×${{p.qty}}`;
      c.onclick = () => focusPart(p.id, false);
      c.ondblclick = () => focusPart(p.id, true);
      chips.appendChild(c);
    }});
    CTX_VOLS.filter(v => !v._submesh && (v.step === sNum || (st.parts || []).some(tok => partMatchesToken(v, tok)))).forEach(v => {{
      if (seenIds.has(v.id)) return;
      seenIds.add(v.id);
      const c = document.createElement('button');
      c.type = 'button'; c.className = 'step-chip step-chip-ctx' + (selectedId === v.id ? ' active' : '');
      c.innerHTML = `<i class="swatch" style="background:${{v.color}};width:9px;height:9px;"></i>${{v.name}}`;
      c.onclick = () => focusPart(v.id, false);
      c.ondblclick = () => focusPart(v.id, true);
      chips.appendChild(c);
    }});
    HW_ITEMS.filter(h => h.step === sNum).forEach(h => {{
      const s = document.createElement('span');
      s.className = 'step-chip step-chip-hw';
      s.title = h.spec || '';
      s.textContent = `🔩 ${{h.name}} ×${{h.qty || 1}}`;
      chips.appendChild(s);
    }});
  }}
}}
function stopPlay() {{
  if (playTimer) {{ clearInterval(playTimer); playTimer = null; }}
  const bp = document.getElementById('btnStepPlay');
  if (bp) bp.textContent = '▶ 自动播放';
}}
if (STEPS.length) {{
  document.getElementById('btnStepPrev').onclick = () => {{ stopPlay(); setStep(activeStepIdx <= 0 ? STEPS.length - 1 : activeStepIdx - 1); }};
  document.getElementById('btnStepNext').onclick = () => {{ stopPlay(); setStep((activeStepIdx + 1) % STEPS.length); }};
  const bf = document.getElementById('btnStepFocus');
  if (bf) bf.onclick = () => focusCurrentStep();
  document.getElementById('btnStepAll').onclick = () => {{ stopPlay(); setStep(-1); }};
  document.getElementById('btnStepPlay').onclick = () => {{
    if (playTimer) {{ stopPlay(); return; }}
    document.getElementById('btnStepPlay').textContent = '⏸ 暂停播放';
    if (activeStepIdx < 0) setStep(0);
    playTimer = setInterval(() => setStep((activeStepIdx + 1) % STEPS.length), 2400);
  }};
}}

// Unified PointerEvent Orbit, Pan, Pinch-Zoom, Hover Tooltip & Click-to-Pick / Measure
const hoverTip = document.getElementById('cadHoverTip');
const activePointers = new Map();
let dragMode = null, lx = 0, ly = 0, movedDist = 0, pinchDist = 0, pinchMidX = 0, pinchMidY = 0;

if (canvas) {{
  canvas.addEventListener('contextmenu', e => e.preventDefault());
  canvas.addEventListener('pointerdown', e => {{
    canvas.setPointerCapture(e.pointerId);
    if (animFrame) {{ cancelAnimationFrame(animFrame); animFrame = null; }}
    activePointers.set(e.pointerId, {{ x: e.clientX, y: e.clientY }});
    if (activePointers.size === 1) {{
      dragMode = (e.button === 2 || e.button === 1 || e.shiftKey) ? 'pan' : 'orbit';
      lx = e.clientX; ly = e.clientY; movedDist = 0;
    }} else if (activePointers.size === 2) {{
      dragMode = 'pinch';
      const [p1, p2] = [...activePointers.values()];
      pinchDist = Math.hypot(p2.x - p1.x, p2.y - p1.y);
      pinchMidX = (p1.x + p2.x) * 0.5; pinchMidY = (p1.y + p2.y) * 0.5;
    }}
  }});
  canvas.addEventListener('pointermove', e => {{
    if (activePointers.has(e.pointerId)) {{
      activePointers.set(e.pointerId, {{ x: e.clientX, y: e.clientY }});
      if (hoverTip) hoverTip.style.display = 'none';
      if (dragMode === 'pinch' && activePointers.size === 2) {{
        const [p1, p2] = [...activePointers.values()];
        const nd = Math.hypot(p2.x - p1.x, p2.y - p1.y);
        const mx = (p1.x + p2.x) * 0.5, my = (p1.y + p2.y) * 0.5;
        if (pinchDist > 4) {{
          const s = getActiveSpan(), maxS = Math.max(gSpan, matrixSpan);
          dist = Math.max(s * 0.22, Math.min(maxS * 4.8, dist * (pinchDist / Math.max(4, nd))));
        }}
        const dx = mx - pinchMidX, dy = my - pinchMidY, panScale = dist * 0.0014;
        const rx = -Math.sin(yaw), ry = Math.cos(yaw);
        const ux = -Math.sin(pitch) * Math.cos(yaw), uy = -Math.sin(pitch) * Math.sin(yaw), uz = Math.cos(pitch);
        target[0] += (-dx * rx + dy * ux) * panScale;
        target[1] += (-dx * ry + dy * uy) * panScale;
        target[2] += (dy * uz) * panScale;
        pinchDist = nd; pinchMidX = mx; pinchMidY = my; movedDist += 10; pickDirty = true;
        render3D();
        return;
      }}
      const dx = e.clientX - lx, dy = e.clientY - ly;
      movedDist += Math.hypot(dx, dy);
      if (dragMode === 'orbit') {{
        yaw -= dx * 0.01;
        pitch = Math.max(-1.565, Math.min(1.565, pitch + dy * 0.01));
      }} else if (dragMode === 'pan') {{
        const panScale = dist * 0.0014;
        const rx = -Math.sin(yaw), ry = Math.cos(yaw);
        const ux = -Math.sin(pitch) * Math.cos(yaw), uy = -Math.sin(pitch) * Math.sin(yaw), uz = Math.cos(pitch);
        target[0] += (-dx * rx + dy * ux) * panScale;
        target[1] += (-dx * ry + dy * uy) * panScale;
        target[2] += (dy * uz) * panScale;
      }}
      lx = e.clientX; ly = e.clientY; pickDirty = true;
      render3D();
    }} else if (e.pointerType === 'mouse' && ALL_3D.length) {{
      // Instant Offscreen Pick FBO Hover Feedback
      const hov = pickItemAt(e.clientX, e.clientY);
      const newHovId = hov ? hov.id : null;
      if (newHovId !== hoveredId) {{
        hoveredId = newHovId;
        render3D();
      }}
      if (hoverTip) {{
        if (hov) {{
          const rect = canvas.getBoundingClientRect();
          hoverTip.innerHTML = `<strong>${{hov.name}}</strong> · ${{hov.size[0].toFixed(1)}}×${{hov.size[1].toFixed(1)}}×${{hov.size[2].toFixed(1)}} mm`;
          hoverTip.style.display = 'block';
          const tipW = hoverTip.offsetWidth || 180;
          const rawLeft = e.clientX - rect.left + 14;
          const clampedLeft = (rawLeft + tipW > rect.width - 8) ? Math.max(8, e.clientX - rect.left - tipW - 14) : Math.max(8, rawLeft);
          hoverTip.style.left = Math.min(Math.max(8, rect.width - tipW - 8), clampedLeft) + 'px';
          hoverTip.style.top = Math.max(8, e.clientY - rect.top - 28) + 'px';
        }} else {{
          hoverTip.style.display = 'none';
        }}
      }}
    }}
  }});
  canvas.addEventListener('pointerleave', () => {{
    if (hoverTip) hoverTip.style.display = 'none';
    if (hoveredId) {{ hoveredId = null; render3D(); }}
  }});
  canvas.addEventListener('pointerup', e => {{
    const wasSingleClick = activePointers.size === 1 && movedDist < 5 && e.button === 0;
    activePointers.delete(e.pointerId);
    if (activePointers.size === 0) dragMode = null;
    if (!wasSingleClick) return;
    if (measureMode) {{
      const hit = raycastSurface3D(e.clientX, e.clientY);
      if (hit) {{
        if (measurePts.length >= 2) measurePts = [hit];
        else measurePts.push(hit);
        updateMeasureHud(); render3D();
      }}
      return;
    }}
    const picked = pickItemAt(e.clientX, e.clientY);
    if (picked) {{
      if (selectedId === picked.id && !soloId) {{
        selectedId = null; updateInspector(); renderPartList(); renderStepPanel(); render3D();
      }} else {{
        focusPart(picked.id, Boolean(soloId));
      }}
    }} else if (!soloId && selectedId) {{
      selectedId = null; updateInspector(); renderPartList(); renderStepPanel(); render3D();
    }}
  }});
  canvas.addEventListener('pointercancel', e => {{ activePointers.delete(e.pointerId); if (!activePointers.size) dragMode = null; }});
  canvas.addEventListener('dblclick', e => {{
    if (measureMode) return;
    const picked = pickItemAt(e.clientX, e.clientY);
    if (picked) {{
      if (soloId === picked.id) exitSoloAndReset(false);
      else focusPart(picked.id, true);
    }} else exitSoloAndReset(true);
  }});
  canvas.addEventListener('wheel', e => {{
    e.preventDefault();
    if (animFrame) {{ cancelAnimationFrame(animFrame); animFrame = null; }}
    const s = getActiveSpan(), maxS = Math.max(gSpan, matrixSpan);
    dist = Math.max(s * 0.22, Math.min(maxS * 4.8, dist * (e.deltaY > 0 ? 1.08 : 0.92)));
    pickDirty = true;
    render3D();
  }}, {{ passive: false }});
}}

// Exact 6-Face Camera Presets + Clickable XYZ Gizmo
const presets = {{
  iso: [0.72, 0.45],
  front: [-Math.PI / 2, 0.0],
  back: [Math.PI / 2, 0.0],
  right: [0.0, 0.0],
  left: [Math.PI, 0.0],
  top: [-Math.PI / 2, 1.565],
  bottom: [-Math.PI / 2, -1.565],
}};
function snapCamPreset(name) {{
  const pair = presets[name];
  if (!pair) return;
  const it = soloId ? find3DItem(soloId) : null;
  const ctr = it ? getItemWorldCenter(it) : [...gCenter];
  const d = it ? Math.max(18, it.span * 1.75) : (matrixMode ? matrixSpan : gSpan) * 1.42;
  animateCamTo(ctr, d, pair[0], pair[1]);
}}
document.querySelectorAll('[data-cam]').forEach(b => {{ b.onclick = () => snapCamPreset(b.dataset.cam); }});
if (gizmoCanvas) {{
  gizmoCanvas.onclick = e => {{
    const rect = gizmoCanvas.getBoundingClientRect();
    const gx = (e.clientX - rect.left) * (gizmoCanvas.width / rect.width);
    const gy = (e.clientY - rect.top) * (gizmoCanvas.height / rect.height);
    for (let i = gizmoHits.length - 1; i >= 0; i--) {{
      const a = gizmoHits[i];
      if (Math.hypot(gx - a.sx, gy - a.sy) <= 15) {{ snapCamPreset(a.cam); return; }}
    }}
    exitSoloAndReset(true);
  }};
}}

// Toolbar, Clipping, Measure, Fullscreen, Sidebar & PNG Snapshot Controls
document.getElementById('btnOrtho').onclick = e => {{
  orthoMode = !orthoMode;
  e.target.classList.toggle('on', orthoMode);
  e.target.textContent = orthoMode ? '正交' : '透视';
  pickDirty = true; render3D();
}};
function updateClipUi() {{
  document.getElementById('btnClip').classList.toggle('on', clipEnabled);
  document.getElementById('clipPanel').classList.toggle('show', clipEnabled);
  document.getElementById('btnClipFlip').classList.toggle('on', clipFlip);
  document.querySelectorAll('[data-clip-axis]').forEach(b => b.classList.toggle('on', b.dataset.clipAxis === clipAxis));
  document.getElementById('clipVal').textContent = `${{clipAxis.toUpperCase()}} = ${{getClipWorldVal().toFixed(1)}} mm`;
  syncSectionClipBadge();
}}
document.getElementById('btnClip').onclick = () => {{ clipEnabled = !clipEnabled; pickDirty = true; updateClipUi(); render3D(); }};
document.getElementById('btnClipClose').onclick = () => {{ clipEnabled = false; pickDirty = true; updateClipUi(); render3D(); }};
document.getElementById('btnClipFlip').onclick = () => {{ clipFlip = !clipFlip; pickDirty = true; updateClipUi(); render3D(); }};
document.querySelectorAll('[data-clip-axis]').forEach(b => {{
  b.onclick = () => {{ clipAxis = b.dataset.clipAxis; pickDirty = true; updateClipUi(); render3D(); }};
}});
document.getElementById('clipRange').oninput = e => {{ clipFrac = e.target.value / 1000; pickDirty = true; updateClipUi(); render3D(); }};

document.getElementById('btnMeasure').onclick = () => {{ measureMode = !measureMode; if (!measureMode) measurePts = []; updateMeasureHud(); updateInspector(); render3D(); }};
document.getElementById('btnMeasureClear').onclick = () => {{ measurePts = []; updateMeasureHud(); render3D(); }};
document.getElementById('btnMeasureClose').onclick = () => {{ measureMode = false; measurePts = []; updateMeasureHud(); updateInspector(); render3D(); }};

document.getElementById('btnPiFocus').onclick = () => {{ const id = soloId || selectedId; if (id) focusPart(id, Boolean(soloId)); }};
document.getElementById('btnPiSolo').onclick = () => {{ const id = soloId || selectedId; if (!id) return; if (soloId === id) exitSoloAndReset(false); else focusPart(id, true); }};
document.getElementById('btnPiHide').onclick = () => {{ const id = soloId || selectedId; if (!id) return; hiddenIds.add(id); if (soloId === id) soloId = null; selectedId = null; pickDirty = true; updateInspector(); renderPartList(); render3D(); }};
document.getElementById('btnPiClose').onclick = () => exitSoloAndReset(false);
document.getElementById('btnShowAll').onclick = () => {{ hiddenIds.clear(); pickDirty = true; renderPartList(); render3D(); }};
document.getElementById('btnResetCam').onclick = () => exitSoloAndReset(true);

const kinHudEl = document.getElementById('kinHud');
let kinPlayRaf = null;
if (kinHudEl && KINEMATICS && Array.isArray(KINEMATICS.joints) && KINEMATICS.joints.length) {{
  applyKinCouplings();
  const drivers = KINEMATICS.joints.filter(j => j && j.id && !kinDrivenIds.has(j.id));
  if (drivers.length) {{
    kinHudEl.style.display = 'flex';
    const cpEl = document.getElementById('clipPanel');
    if (cpEl) cpEl.style.bottom = '106px';
    const tag = document.createElement('span');
    tag.className = 'kin-tag';
    tag.textContent = '⚙ 运动模拟';
    kinHudEl.appendChild(tag);
    const sliders = [];
    const coupledReadouts = [];
    const updCoupled = () => {{
      for (const cr of coupledReadouts) {{
        const v = Number(kinJointVals[cr.jid] || 0);
        cr.el.textContent = `→ ${{cr.shortLabel}} ${{v.toFixed(cr.unit === 'mm' ? 1 : 0)}}${{cr.unit}}`;
      }}
    }};
    for (const j of drivers) {{
      const rng = Array.isArray(j.range) && j.range.length === 2 ? j.range : [0, 0];
      const unit = String(j.type || '').toLowerCase() === 'prismatic' ? 'mm' : '°';
      const lbl = document.createElement('label');
      lbl.style.cssText = 'display:inline-flex;align-items:center;gap:5px;font-size:11px;color:#E4E4E7;';
      const title = document.createElement('span');
      const rawLbl = String(j.label || j.id);
      title.textContent = rawLbl.length > 26 ? rawLbl.slice(0, 25) + '…' : rawLbl;
      title.title = rawLbl;
      const inp = document.createElement('input');
      inp.type = 'range';
      inp.min = String(rng[0]);
      inp.max = String(rng[1]);
      inp.step = unit === 'mm' ? '0.5' : '1';
      inp.value = String(kinJointVals[j.id] || 0);
      inp.style.cssText = 'width:110px;vertical-align:middle;';
      const valSpan = document.createElement('span');
      valSpan.style.cssText = 'min-width:44px;font-variant-numeric:tabular-nums;color:#E4E4E7;font-weight:700;';
      const updVal = () => {{ valSpan.textContent = Number(inp.value).toFixed(unit === 'mm' ? 1 : 0) + unit; }};
      updVal();
      inp.oninput = () => {{
        if (kinPlayRaf) {{ cancelAnimationFrame(kinPlayRaf); kinPlayRaf = null; playBtn.classList.remove('on'); playBtn.textContent = '▶ 自动演示'; }}
        kinJointVals[j.id] = Number(inp.value);
        applyKinCouplings();
        updVal();
        updCoupled();
        pickDirty = true;
        render3D();
      }};
      lbl.appendChild(title);
      lbl.appendChild(inp);
      lbl.appendChild(valSpan);
      kinHudEl.appendChild(lbl);
      sliders.push({{ j, inp, updVal, min: Number(rng[0]), max: Number(rng[1]) }});
    }}
    for (const djId of kinDrivenIds) {{
      const dj = kinJointsById[djId];
      if (!dj) continue;
      const unit = String(dj.type || '').toLowerCase() === 'prismatic' ? 'mm' : '°';
      const shortLabel = String(dj.label || dj.id).split('(')[0].trim().slice(0, 18);
      const el = document.createElement('span');
      el.className = 'kin-coupled';
      el.title = String(dj.label || dj.id);
      kinHudEl.appendChild(el);
      coupledReadouts.push({{ jid: djId, shortLabel, unit, el }});
    }}
    updCoupled();
    const playBtn = document.createElement('button');
    playBtn.type = 'button';
    playBtn.textContent = '▶ 自动演示';
    playBtn.onclick = () => {{
      if (kinPlayRaf) {{
        cancelAnimationFrame(kinPlayRaf);
        kinPlayRaf = null;
        playBtn.classList.remove('on');
        playBtn.textContent = '▶ 自动演示';
        return;
      }}
      playBtn.classList.add('on');
      playBtn.textContent = '⏸ 暂停';
      const t0 = performance.now();
      const tick = (now) => {{
        const phase = ((now - t0) / 1000) * (Math.PI * 2 / 6.0);
        const u = 0.5 - 0.5 * Math.cos(phase);
        for (const s of sliders) {{
          const v = s.min + (s.max - s.min) * u;
          kinJointVals[s.j.id] = v;
          s.inp.value = String(v);
          s.updVal();
        }}
        applyKinCouplings();
        updCoupled();
        pickDirty = true;
        render3D();
        kinPlayRaf = requestAnimationFrame(tick);
      }};
      kinPlayRaf = requestAnimationFrame(tick);
    }};
    kinHudEl.appendChild(playBtn);
    const rst = document.createElement('button');
    rst.type = 'button';
    rst.textContent = '复位关节';
    rst.onclick = () => {{
      if (kinPlayRaf) {{ cancelAnimationFrame(kinPlayRaf); kinPlayRaf = null; playBtn.classList.remove('on'); playBtn.textContent = '▶ 自动演示'; }}
      for (const s of sliders) {{
        const dflt = Number(s.j.default || 0);
        kinJointVals[s.j.id] = dflt;
        s.inp.value = String(dflt);
        s.updVal();
      }}
      applyKinCouplings();
      updCoupled();
      pickDirty = true;
      render3D();
    }};
    kinHudEl.appendChild(rst);
  }}
}}
document.getElementById('explodeRange').oninput = e => {{ explode = e.target.value / 100; pickDirty = true; render3D(); }};
document.getElementById('explodeMode').onchange = e => {{ explodeMode = e.target.value; pickDirty = true; render3D(); }};
document.getElementById('opacityRange').oninput = e => {{ globalOpacity = e.target.value / 100; render3D(); }};
document.getElementById('btnEdges').onclick = e => {{ showEdges = !showEdges; e.target.classList.toggle('on', showEdges); render3D(); }};
document.getElementById('btnGhost').onclick = e => {{ ghost = !ghost; e.target.classList.toggle('on', ghost); render3D(); }};
const selCmf = document.getElementById('cmfPreset');
if (selCmf) selCmf.onchange = e => {{ cmfPreset = e.target.value; render3D(); }};
const btnXray = document.getElementById('btnXray');
if (btnXray) btnXray.onclick = e => {{
  xrayMode = !xrayMode;
  e.target.classList.toggle('on', xrayMode);
  if (xrayMode && !showCtx) {{
    showCtx = true;
    const bCtx = document.getElementById('btnContext');
    if (bCtx) bCtx.classList.add('on');
  }}
  render3D();
}};
document.querySelectorAll('button[data-layer]').forEach(btn => {{
  btn.onclick = () => {{
    const ly = btn.dataset.layer;
    if (!ly) return;
    layerVis[ly] = !layerVis[ly];
    btn.classList.toggle('on', layerVis[ly]);
    pickDirty = true;
    render3D();
  }};
}});
const btnHotspots = document.getElementById('btnHotspots');
const diagBar = document.getElementById('diagHotspotBar');
if (Array.isArray(DIAG_HOTSPOTS) && DIAG_HOTSPOTS.length && btnHotspots && diagBar) {{
  btnHotspots.style.display = '';
  btnHotspots.classList.toggle('on', showHotspots);
  diagBar.style.display = 'flex';
  diagBar.innerHTML = '<span style="color:#FECACA;font-size:11px;font-weight:700;">🔴 空间诊断热点</span>' + DIAG_HOTSPOTS.map((h, i) =>
    `<button type="button" class="diag-chip ${{h.severity === 'warn' ? 'warn' : ''}}" data-diag-idx="${{i}}" title="${{String(h.detail || '').replace(/"/g, '&quot;')}}">${{h.label}}</button>`
  ).join('');
  btnHotspots.onclick = () => {{
    showHotspots = !showHotspots;
    btnHotspots.classList.toggle('on', showHotspots);
    diagBar.style.display = showHotspots ? 'flex' : 'none';
    render3D();
  }};
  diagBar.querySelectorAll('.diag-chip').forEach(chip => {{
    chip.onclick = () => {{
      const idx = Number(chip.dataset.diagIdx);
      const h = DIAG_HOTSPOTS[idx];
      if (!h || !Array.isArray(h.xyz_mm)) return;
      activeHotspotIdx = idx;
      showHotspots = true;
      btnHotspots.classList.add('on');
      diagBar.querySelectorAll('.diag-chip').forEach(c => c.classList.toggle('active', c === chip));
      animateCamTo(h.xyz_mm, Math.max(22, gSpan * 0.42), null, null);
    }};
  }});
}}
const btnCtx = document.getElementById('btnContext');
if (btnCtx) btnCtx.onclick = e => {{
  showCtx = !showCtx; e.target.classList.toggle('on', showCtx);
  recomputeMatrixLayout(showCtx); pickDirty = true;
  if (matrixMode) animateCamTo([...gCenter], matrixSpan * 1.42, null, null);
  else render3D();
}};
document.getElementById('btnMatrix').onclick = e => {{
  stopPlay(); soloId = null; matrixMode = !matrixMode; pickDirty = true;
  e.target.classList.toggle('on', matrixMode);
  e.target.textContent = matrixMode ? '零件矩阵：开' : '零件矩阵：关';
  updateInspector(); renderPartList();
  if (matrixMode) animateCamTo([...gCenter], matrixSpan * 1.42, 0.78, 0.88);
  else animateCamTo([...gCenter], gSpan * 1.42, 0.72, 0.45);
}};
document.getElementById('btnSidebar').onclick = e => {{
  const g = document.getElementById('viewportGrid');
  const col = g.classList.toggle('sidebar-collapsed');
  e.target.classList.toggle('on', col);
  setTimeout(() => {{ pickDirty = true; render3D(); }}, 200);
}};
document.getElementById('btnExpand').onclick = e => {{
  const g = document.getElementById('viewportGrid');
  const ex = g.classList.toggle('expanded');
  e.target.classList.toggle('on', ex);
  e.target.textContent = ex ? '🗗' : '⛶';
  setTimeout(() => {{ pickDirty = true; render3D(); }}, 40);
}};
document.getElementById('btnSnap').onclick = () => {{
  render3D();
  const a = document.createElement('a');
  a.download = ({json.dumps(case_id or "assembly")} + '-3d.png');
  a.href = canvas.toDataURL('image/png');
  a.click();
}};

// Keyboard shortcuts (F=Focus, I=Isolate, H=Hide, E=Edges, O=Ortho, X=Clip, M=Measure, R/Esc=Reset)
window.addEventListener('keydown', e => {{
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) return;
  const k = e.key.toLowerCase();
  if (k === 'f') {{
    const id = soloId || selectedId;
    if (id) focusPart(id, Boolean(soloId)); else exitSoloAndReset(false);
  }} else if (k === 'i' && (soloId || selectedId)) {{
    const id = soloId || selectedId;
    if (soloId === id) exitSoloAndReset(false); else focusPart(id, true);
  }} else if (k === 'h' && (soloId || selectedId)) {{
    const id = soloId || selectedId;
    hiddenIds.add(id); if (soloId === id) soloId = null; selectedId = null;
    pickDirty = true; updateInspector(); renderPartList(); render3D();
  }} else if (k === 'e') {{
    showEdges = !showEdges; document.getElementById('btnEdges').classList.toggle('on', showEdges); render3D();
  }} else if (k === 'o') {{
    document.getElementById('btnOrtho').click();
  }} else if (k === 'x') {{
    document.getElementById('btnClip').click();
  }} else if (k === 'm') {{
    document.getElementById('btnMeasure').click();
  }} else if (k === 'r' || e.key === 'Escape') {{
    const g = document.getElementById('viewportGrid');
    if (e.key === 'Escape' && g && g.classList.contains('expanded')) {{ document.getElementById('btnExpand').click(); return; }}
    if (e.key === 'Escape' && measureMode) {{ document.getElementById('btnMeasureClose').click(); return; }}
    exitSoloAndReset(k === 'r');
  }}
}});
window.addEventListener('resize', () => {{ pickDirty = true; render3D(); }});

// Interactive 1:1 Engineering Cross-Section SVG Viewer (Zoom/Pan/Reset + Live mm Readout + 2D Caliper)
(function initSectionViewer() {{
  const vp = document.getElementById('secSvgViewport');
  const cv = document.getElementById('secSvgCanvas');
  const ov = document.getElementById('secMeasureOverlay');
  if (!vp || !cv) return;
  let scale = 1, tx = 0, ty = 0, dragging = false, sx0 = 0, sy0 = 0, moved = 0;
  let calMode = false, calPts = [];

  function activeSvg() {{
    const panes = [...cv.querySelectorAll('.sec-svg-pane')];
    const vis = panes.find(p => p.style.display !== 'none') || panes[0];
    return vis ? vis.querySelector('svg') : null;
  }}
  function applyTransform() {{
    cv.style.transform = `translate(${{tx}}px, ${{ty}}px) scale(${{scale}})`;
    drawCaliper();
  }}
  function svgCssSize(svg) {{
    const wAttr = svg.width && svg.width.baseVal && svg.width.baseVal.value;
    const hAttr = svg.height && svg.height.baseVal && svg.height.baseVal.value;
    if (wAttr > 0 && hAttr > 0) return [wAttr, hAttr];
    const r = svg.getBoundingClientRect();
    if (r.width > 0 && r.height > 0 && scale > 0) return [r.width / scale, r.height / scale];
    const vb = svg.viewBox && svg.viewBox.baseVal;
    return [(vb && vb.width) ? vb.width : 600, (vb && vb.height) ? vb.height : 360];
  }}
  function fitCenter() {{
    const svg = activeSvg();
    if (!svg) return;
    const [sw, sh] = svgCssSize(svg);
    const vw = vp.clientWidth || 800, vh = vp.clientHeight || 420;
    scale = Math.min(2.0, Math.min((vw - 24) / sw, (vh - 20) / sh));
    tx = (vw - sw * scale) * 0.5;
    ty = (vh - sh * scale) * 0.5;
    applyTransform();
  }}
  function clientToSvgMm(clientX, clientY) {{
    const svg = activeSvg();
    if (!svg) return null;
    const rect = vp.getBoundingClientRect();
    const vx = clientX - rect.left, vy = clientY - rect.top;
    const svgX = (vx - tx) / scale, svgY = (vy - ty) / scale;
    const [sw, sh] = svgCssSize(svg);
    const vb = svg.viewBox && svg.viewBox.baseVal;
    const ux = (vb && vb.width > 0 && sw > 0) ? (vb.x + svgX * (vb.width / sw)) : svgX;
    const uy = (vb && vb.height > 0 && sh > 0) ? (vb.y + svgY * (vb.height / sh)) : svgY;
    const vu0 = parseFloat(svg.dataset.vu0), vz1 = parseFloat(svg.dataset.vz1);
    const sc = parseFloat(svg.dataset.scale), hh = parseFloat(svg.dataset.headerH || '54');
    if (Number.isFinite(vu0) && Number.isFinite(vz1) && Number.isFinite(sc) && sc > 0) {{
      return {{
        hasMm: true, axisU: svg.dataset.axisU || 'U',
        u: vu0 + ux / sc, z: vz1 - (uy - hh) / sc,
        svgX, svgY
      }};
    }}
    return {{ hasMm: false, svgX, svgY }};
  }}
  function drawCaliper() {{
    if (!ov) return;
    if (!calPts.length) {{ ov.innerHTML = ''; return; }}
    const toVp = p => [p.svgX * scale + tx, p.svgY * scale + ty];
    let htmlStr = '';
    calPts.forEach((p, idx) => {{
      const [x, y] = toVp(p);
      htmlStr += `<circle cx="${{x.toFixed(1)}}" cy="${{y.toFixed(1)}}" r="4.5" fill="${{idx === 0 ? '#059669' : '#D97706'}}" stroke="#FFF" stroke-width="1.5"/>`;
    }});
    if (calPts.length === 2) {{
      const [x1, y1] = toVp(calPts[0]), [x2, y2] = toVp(calPts[1]);
      htmlStr += `<line x1="${{x1.toFixed(1)}}" y1="${{y1.toFixed(1)}}" x2="${{x2.toFixed(1)}}" y2="${{y2.toFixed(1)}}" stroke="#0F766E" stroke-width="2" stroke-dasharray="5,3"/>`;
      let lbl = '';
      if (calPts[0].hasMm && calPts[1].hasMm) {{
        const du = Math.abs(calPts[1].u - calPts[0].u), dz = Math.abs(calPts[1].z - calPts[0].z);
        lbl = `${{Math.hypot(du, dz).toFixed(2)}} mm (Δ${{calPts[0].axisU}} ${{du.toFixed(1)}} · ΔZ ${{dz.toFixed(1)}})`;
      }} else {{
        lbl = `${{Math.hypot(calPts[1].svgX - calPts[0].svgX, calPts[1].svgY - calPts[0].svgY).toFixed(1)}} px`;
      }}
      const mx = (x1 + x2) * 0.5, my = (y1 + y2) * 0.5 - 10;
      htmlStr += `<rect x="${{(mx - 95).toFixed(1)}}" y="${{(my - 12).toFixed(1)}}" width="190" height="20" rx="5" fill="rgba(15,118,110,0.92)"/>`;
      htmlStr += `<text x="${{mx.toFixed(1)}}" y="${{(my + 2).toFixed(1)}}" text-anchor="middle" fill="#FFF" font-size="11" font-weight="700" font-family="ui-monospace,monospace">${{lbl}}</text>`;
    }}
    ov.innerHTML = htmlStr;
  }}

  vp.addEventListener('wheel', e => {{
    e.preventDefault();
    const rect = vp.getBoundingClientRect();
    const vx = e.clientX - rect.left, vy = e.clientY - rect.top;
    const f = e.deltaY > 0 ? 0.88 : 1.14;
    const ns = Math.max(0.25, Math.min(8.0, scale * f));
    tx = vx - (vx - tx) * (ns / scale);
    ty = vy - (vy - ty) * (ns / scale);
    scale = ns; applyTransform();
  }}, {{ passive: false }});
  vp.addEventListener('pointerdown', e => {{
    vp.setPointerCapture(e.pointerId);
    dragging = true; sx0 = e.clientX; sy0 = e.clientY; moved = 0;
  }});
  vp.addEventListener('pointermove', e => {{
    const readout = document.getElementById('secCoordReadout');
    if (dragging) {{
      const dx = e.clientX - sx0, dy = e.clientY - sy0;
      moved += Math.hypot(dx, dy);
      if (!calMode || moved > 4) {{ tx += dx; ty += dy; applyTransform(); }}
      sx0 = e.clientX; sy0 = e.clientY;
    }}
    if (readout) {{
      const pt = clientToSvgMm(e.clientX, e.clientY);
      if (pt && pt.hasMm) readout.textContent = `${{pt.axisU}}: ${{pt.u.toFixed(1)}} mm · Z: ${{pt.z.toFixed(1)}} mm`;
      else if (pt) readout.textContent = `X: ${{pt.svgX.toFixed(0)}} px · Y: ${{pt.svgY.toFixed(0)}} px`;
    }}
  }});
  vp.addEventListener('pointerup', e => {{
    const wasClick = dragging && moved < 5;
    dragging = false;
    if (wasClick && calMode) {{
      const pt = clientToSvgMm(e.clientX, e.clientY);
      if (pt) {{
        if (calPts.length >= 2) calPts = [pt];
        else calPts.push(pt);
        drawCaliper();
      }}
    }}
  }});
  vp.addEventListener('dblclick', () => fitCenter());

  document.getElementById('btnSecZoomIn').onclick = () => {{
    const cx = vp.clientWidth * 0.5, cy = vp.clientHeight * 0.5;
    const ns = Math.min(8.0, scale * 1.25);
    tx = cx - (cx - tx) * (ns / scale); ty = cy - (cy - ty) * (ns / scale);
    scale = ns; applyTransform();
  }};
  document.getElementById('btnSecZoomOut').onclick = () => {{
    const cx = vp.clientWidth * 0.5, cy = vp.clientHeight * 0.5;
    const ns = Math.max(0.25, scale * 0.8);
    tx = cx - (cx - tx) * (ns / scale); ty = cy - (cy - ty) * (ns / scale);
    scale = ns; applyTransform();
  }};
  document.getElementById('btnSecReset').onclick = () => {{ calPts = []; fitCenter(); }};
  document.getElementById('btnSecCaliper').onclick = e => {{
    calMode = !calMode;
    if (!calMode) calPts = [];
    e.target.classList.toggle('on', calMode);
    vp.classList.toggle('caliper-on', calMode);
    drawCaliper();
  }};
  document.querySelectorAll('.sec-tab-btn').forEach(btn => {{
    btn.onclick = () => {{
      const idx = btn.dataset.secIdx;
      document.querySelectorAll('.sec-tab-btn').forEach(b => b.classList.toggle('active', b === btn));
      cv.querySelectorAll('.sec-svg-pane').forEach(p => {{ p.style.display = (p.dataset.secPane === idx) ? 'block' : 'none'; }});
      calPts = []; fitCenter();
    }};
  }});
  setTimeout(fitCenter, 30);
  window.addEventListener('resize', () => fitCenter());
}})();

// PCB view tabs + multi-board selector (v1.4.5)
let pcbLayerMode = 'dual';
let pcbBoardFilter = 'all';
function applyPcbView() {{
  document.querySelectorAll('.pcb-board-group').forEach(g => {{
    g.style.display = (pcbBoardFilter === 'all' || g.dataset.boardId === pcbBoardFilter) ? 'block' : 'none';
  }});
  document.querySelectorAll('.pcb-board-grid').forEach(grid => {{
    grid.className = (pcbLayerMode === 'dual') ? 'pcb-board-grid pcb-dual' : 'pcb-board-grid';
  }});
  document.querySelectorAll('.pane-fcu').forEach(p => {{ p.style.display = (pcbLayerMode === 'bcu') ? 'none' : 'block'; }});
  document.querySelectorAll('.pane-bcu').forEach(p => {{ p.style.display = (pcbLayerMode === 'fcu') ? 'none' : 'block'; }});
}}
document.querySelectorAll('.tab-btn').forEach(btn => {{
  btn.onclick = () => {{
    document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    pcbLayerMode = btn.dataset.pcb;
    applyPcbView();
  }};
}});
document.querySelectorAll('.board-btn').forEach(btn => {{
  btn.onclick = () => {{
    document.querySelectorAll('.board-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    pcbBoardFilter = btn.dataset.board;
    applyPcbView();
  }};
}});

// Persistent G1-G5 checklist with live progress bar
const saved = JSON.parse(localStorage.getItem({json.dumps(storage_key)}) || '{{}}');
const chkBoxes = Array.from(document.querySelectorAll('[data-chk]'));
function refreshChkProgress() {{
  const done = chkBoxes.filter(b => b.checked).length;
  const total = chkBoxes.length;
  const pct = total ? Math.round((done / total) * 100) : 0;
  const txt = document.getElementById('chkProgTxt');
  const fill = document.getElementById('chkProgFill');
  if (txt) txt.textContent = `验收进度 ${{done}} / ${{total}} (${{pct}}%)`;
  if (fill) fill.style.width = pct + '%';
  chkBoxes.forEach(b => {{
    const row = b.closest('.chk-item');
    if (row) row.classList.toggle('is-done', b.checked);
  }});
}}
chkBoxes.forEach(cb => {{
  const k = cb.dataset.chk;
  if (saved[k]) cb.checked = true;
  cb.onchange = () => {{
    saved[k] = cb.checked;
    localStorage.setItem({json.dumps(storage_key)}, JSON.stringify(saved));
    refreshChkProgress();
  }};
}});
refreshChkProgress();

// Dynamic Sticky Topbar Section Navigation + Scroll-Spy
(function initTopbarNav() {{
  const nav = document.getElementById('topbarNav');
  if (!nav) return;
  const secs = Array.from(document.querySelectorAll('section.sec[id]'));
  const linkMap = new Map();
  secs.forEach(sec => {{
    const numEl = sec.querySelector('.sec-num');
    const titleEl = sec.querySelector('.sec-title');
    if (!titleEl) return;
    const num = numEl ? numEl.textContent.trim() : '';
    let raw = titleEl.textContent.replace(num, '').trim();
    raw = raw.split(/[（(]/)[0].trim();
    if (raw.length > 10) raw = raw.slice(0, 10);
    const a = document.createElement('a');
    a.className = 'topbar-link';
    a.href = '#' + sec.id;
    a.innerHTML = (num ? `<span class="tb-num">${{num}}</span>` : '') + raw;
    nav.appendChild(a);
    linkMap.set(sec.id, a);
  }});
  if (!secs.length) return;
  function setActive(id) {{
    linkMap.forEach((el, k) => el.classList.toggle('active', k === id));
  }}
  setActive(secs[0].id);
  if ('IntersectionObserver' in window) {{
    const obs = new IntersectionObserver(entries => {{
      const vis = entries.filter(e => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
      if (vis.length) setActive(vis[0].target.id);
    }}, {{ rootMargin: '-70px 0px -65% 0px', threshold: 0.01 }});
    secs.forEach(s => obs.observe(s));
  }}
}})();

// Studio Dark / Drafting Light Theme Toggle
(function initTheme() {{
  const btn = document.getElementById('fabThemeBtn');
  if (!btn) return;
  function applyTheme(t) {{
    const isDk = t === 'dark';
    document.documentElement.dataset.theme = isDk ? 'dark' : 'light';
    btn.textContent = isDk ? '☀ 浅色' : '🌙 暗房';
    try {{ localStorage.setItem('fab_theme', t); }} catch (e) {{}}
    if (ALL_3D.length && gl) render3D();
    if (window._w3dRender) window._w3dRender();
  }}
  btn.onclick = () => applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
  const q = new URLSearchParams(window.location.search).get('theme');
  let savedT = null;
  try {{ savedT = localStorage.getItem('fab_theme'); }} catch (e) {{}}
  if (q === 'dark' || (!q && savedT === 'dark')) applyTheme('dark');
}})();

// Interactive Concept Option card highlight + Stage 1 3-way inspection lens
document.querySelectorAll('.concept-card').forEach(card => {{
  card.addEventListener('click', () => {{
    document.querySelectorAll('.concept-card').forEach(c => c.classList.remove('selected'));
    card.classList.add('selected');
  }});
  const img = card.querySelector('.concept-img img');
  card.querySelectorAll('.lens-btn').forEach(btn => {{
    btn.addEventListener('click', ev => {{
      ev.stopPropagation();
      if (!img) return;
      const mode = btn.dataset.lens;
      const key = mode === 'clay' ? 'srcClay' : (mode === 'xray' ? 'srcXray' : 'srcRender');
      if (img.dataset[key]) img.src = img.dataset[key];
      card.querySelectorAll('.lens-btn').forEach(b => b.classList.toggle('active', b === btn));
    }});
  }});
}});

if (ALL_3D.length) {{
  renderPartList();
  renderStepPanel();
  render3D();
}}

// Section 02B: 2D Laser SVG <-> 3D Viewport Bidirectional Highlight Bridge
let _activeLaserKey = null;
function _normLaserKey(s) {{
  return String(s || '').replace(/\\.stl$/i, '').trim().toLowerCase().replace(/[^a-z0-9\\u4e00-\\u9fff]+/g, '-').replace(/^-+|-+$/g, '');
}}
function _match3DPartForLaserKey(rawKey) {{
  const nk = _normLaserKey(rawKey);
  if (!nk || !PARTS.length) return null;
  for (const p of PARTS) {{
    const cands = [p.id, p.name, p.file].map(_normLaserKey).filter(Boolean);
    if (cands.includes(nk)) return p;
  }}
  for (const p of PARTS) {{
    const cands = [p.id, p.name, p.file].map(_normLaserKey).filter(Boolean);
    if (cands.some(c => c.length >= 2 && (c.includes(nk) || nk.includes(c)))) return p;
  }}
  return null;
}}
function _applyLaserDomHighlight(keyNorms) {{
  const keys = Array.isArray(keyNorms) ? keyNorms.filter(Boolean) : (keyNorms ? [keyNorms] : []);
  const stages = document.querySelectorAll('.laser-svg-stage');
  const chips = document.querySelectorAll('.laser-chip[data-laser-part]');
  if (!keys.length) {{
    stages.forEach(st => {{
      st.classList.remove('has-laser-hl');
      st.querySelectorAll('[data-panel].laser-hl').forEach(g => g.classList.remove('laser-hl'));
    }});
    chips.forEach(c => c.classList.remove('active'));
    return;
  }}
  const matchesKey = (raw) => {{
    const n = _normLaserKey(raw);
    if (!n) return false;
    return keys.some(k => n === k || (n.length >= 2 && k.length >= 2 && (n.includes(k) || k.includes(n))));
  }};
  stages.forEach(st => {{
    let anyHit = false;
    st.querySelectorAll('[data-panel]').forEach(g => {{
      const hit = matchesKey(g.getAttribute('data-part-id')) || matchesKey(g.getAttribute('data-panel'));
      g.classList.toggle('laser-hl', hit);
      if (hit) anyHit = true;
    }});
    st.classList.toggle('has-laser-hl', anyHit);
  }});
  chips.forEach(c => c.classList.toggle('active', matchesKey(c.dataset.laserPart)));
}}
function syncLaserHighlight(partIdOrNull) {{
  if (!partIdOrNull) {{
    _activeLaserKey = null;
    _applyLaserDomHighlight([]);
    return;
  }}
  const it = find3DItem(partIdOrNull);
  if (!it) {{
    _applyLaserDomHighlight([_normLaserKey(partIdOrNull)]);
    return;
  }}
  const keys = [it.id, it.name, it.file].map(_normLaserKey).filter(Boolean);
  _activeLaserKey = keys[0] || null;
  _applyLaserDomHighlight(keys);
}}
(function initLaser2D3DBridge() {{
  function handleLaserPick(rawKey) {{
    const nk = _normLaserKey(rawKey);
    if (!nk) return;
    const matched3D = _match3DPartForLaserKey(rawKey);
    if (_activeLaserKey === nk) {{
      _activeLaserKey = null;
      _applyLaserDomHighlight([]);
      if (matched3D && (selectedId === matched3D.id || soloId === matched3D.id)) {{
        selectedId = null; soloId = null; pickDirty = true;
        updateInspector(); renderPartList(); renderStepPanel(); render3D();
      }}
      return;
    }}
    _activeLaserKey = nk;
    if (matched3D) {{
      focusPart(matched3D.id, false);
      _applyLaserDomHighlight([nk, _normLaserKey(matched3D.id), _normLaserKey(matched3D.name), _normLaserKey(matched3D.file)]);
    }} else {{
      _applyLaserDomHighlight([nk]);
    }}
  }}
  document.querySelectorAll('.laser-svg-stage [data-panel]').forEach(g => {{
    g.addEventListener('click', ev => {{
      ev.stopPropagation();
      handleLaserPick(g.getAttribute('data-part-id') || g.getAttribute('data-panel'));
    }});
  }});
  document.querySelectorAll('.laser-chip[data-laser-part]').forEach(btn => {{
    btn.addEventListener('click', () => handleLaserPick(btn.dataset.laserPart));
  }});
}})();

// Section 04: 2D / 3D Physical Wiring Toggle & Lightweight Zero-CDN WebGL 1.0 3D Wiring Viewer
(function initWiring3D() {{
  const btns = document.querySelectorAll('[data-wview]');
  const p2 = document.getElementById('wiring2dPane');
  const p3 = document.getElementById('wiring3dPane');
  let wglInited = false, wRender = null;
  btns.forEach(btn => {{
    btn.onclick = () => {{
      btns.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      const is3d = btn.dataset.wview === '3d';
      if (p2) p2.style.display = is3d ? 'none' : 'block';
      if (p3) p3.style.display = is3d ? 'block' : 'none';
      if (is3d) {{ if (!wglInited) bootW3D(); else if (wRender) wRender(); }}
    }};
  }});
  if (!WIRING_3D || !WIRING_3D.meshes || !WIRING_3D.meshes.length) return;
  if (p3 && p3.style.display !== 'none') bootW3D();

  function bootW3D() {{
    if (wglInited) return;
    wglInited = true;
    const wCanvas = document.getElementById('w3dCanvas');
    const wStage = document.getElementById('w3dStage');
    const wLabelsEl = document.getElementById('w3dLabels');
    if (!wCanvas) return;
    const wgl = wCanvas.getContext('webgl', {{ antialias: true, alpha: true }});
    if (!wgl) return;
    const wExtUint = wgl.getExtension('OES_element_index_uint');
    const vs = 'attribute vec3 aP,aN;uniform mat4 uM;varying vec3 vN;void main(){{vN=aN;gl_Position=uM*vec4(aP,1.0);}}';
    const fs = 'precision mediump float;varying vec3 vN;uniform vec4 uC;uniform float uU;void main(){{if(uU>0.5){{gl_FragColor=uC;return;}}vec3 n=normalize(vN);float l=0.42+0.48*max(dot(n,normalize(vec3(0.45,0.6,0.85))),0.0)+0.18*max(dot(n,normalize(vec3(-0.6,-0.4,0.4))),0.0);gl_FragColor=vec4(uC.rgb*min(l,1.15),uC.a);}}';
    const mkS = (t, s) => {{ const sh = wgl.createShader(t); wgl.shaderSource(sh, s); wgl.compileShader(sh); return sh; }};
    const prog = wgl.createProgram();
    wgl.attachShader(prog, mkS(wgl.VERTEX_SHADER, vs));
    wgl.attachShader(prog, mkS(wgl.FRAGMENT_SHADER, fs));
    wgl.linkProgram(prog); wgl.useProgram(prog);
    const locP = wgl.getAttribLocation(prog, 'aP'), locN = wgl.getAttribLocation(prog, 'aN');
    const uM = wgl.getUniformLocation(prog, 'uM'), uC = wgl.getUniformLocation(prog, 'uC'), uU = wgl.getUniformLocation(prog, 'uU');
    wgl.enableVertexAttribArray(locP); wgl.enableVertexAttribArray(locN);

    let mn = [1e9,1e9,1e9], mx = [-1e9,-1e9,-1e9];
    const items = WIRING_3D.meshes.map(m => {{
      const d = decodePartMesh(m);
      const b = m.bbox;
      mn = [Math.min(mn[0], b[0]), Math.min(mn[1], b[2]), Math.min(mn[2], b[4])];
      mx = [Math.max(mx[0], b[1]), Math.max(mx[1], b[3]), Math.max(mx[2], b[5])];
      const vb = wgl.createBuffer(); wgl.bindBuffer(wgl.ARRAY_BUFFER, vb); wgl.bufferData(wgl.ARRAY_BUFFER, d.pos, wgl.STATIC_DRAW);
      const nb = wgl.createBuffer(); wgl.bindBuffer(wgl.ARRAY_BUFFER, nb); wgl.bufferData(wgl.ARRAY_BUFFER, d.nrm, wgl.STATIC_DRAW);
      const ib = wgl.createBuffer(); wgl.bindBuffer(wgl.ELEMENT_ARRAY_BUFFER, ib); wgl.bufferData(wgl.ELEMENT_ARRAY_BUFFER, d.idx, wgl.STATIC_DRAW);
      const idxType = (m.idx_bits === 32 && wExtUint) ? wgl.UNSIGNED_INT : wgl.UNSIGNED_SHORT;
      return {{ ...m, vb, nb, ib, count: d.count, idxType, rgb: hexRgb(m.color || '#334155') }};
    }});
    const ctr = [(mn[0]+mx[0])/2, (mn[1]+mx[1])/2, (mn[2]+mx[2])/2];
    const span = Math.max(25, Math.hypot(mx[0]-mn[0], mx[1]-mn[1], mx[2]-mn[2]));
    let wYaw = 0.72, wPitch = 0.58, wDist = span * 1.60;
    let hlNets = null, activeCardId = null;

    // Engineering ground grid under COTS modules
    const gStep = Math.max(5, Math.pow(10, Math.floor(Math.log10(Math.max(10, span / 5)))));
    const gHalf = Math.ceil((span * 0.95) / gStep) * gStep;
    const gZ = mn[2] - 0.5, gLines = [];
    for (let i = -Math.round(gHalf / gStep); i <= Math.round(gHalf / gStep); i++) {{
      const t = i * gStep;
      gLines.push(ctr[0]+t, ctr[1]-gHalf, gZ, ctr[0]+t, ctr[1]+gHalf, gZ);
      gLines.push(ctr[0]-gHalf, ctr[1]+t, gZ, ctr[0]+gHalf, ctr[1]+t, gZ);
    }}
    const gridBuf = wgl.createBuffer();
    wgl.bindBuffer(wgl.ARRAY_BUFFER, gridBuf);
    wgl.bufferData(wgl.ARRAY_BUFFER, new Float32Array(gLines), wgl.STATIC_DRAW);
    const gridCount = gLines.length / 3;

    // Floating 3D module callout labels
    const labelNodes = [];
    if (wLabelsEl && Array.isArray(WIRING_3D.module_labels)) {{
      wLabelsEl.innerHTML = '';
      WIRING_3D.module_labels.forEach(ml => {{
        const el = document.createElement('div');
        el.className = 'w3d-lbl' + (ml.role === 'mcu' ? ' mcu' : '');
        const sub = ml.role === 'mcu' ? (ml.has_glb ? '已加载 3D 实物精模' : '主控板卡') : (ml.port_label ? ('→ ' + ml.port_label) : '');
        el.innerHTML = `<div>${{ml.name}}</div>` + (sub ? `<small>${{sub}}</small>` : '');
        wLabelsEl.appendChild(el);
        labelNodes.push({{ el, pt: ml.anchor_mm }});
      }});
    }}

    // Wire chips inside collapsible details drawer
    const leg = document.getElementById('w3dLegend');
    if (leg && WIRING_3D.wires) {{
      WIRING_3D.wires.forEach(w => {{
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'tab-btn';
        chip.style.cssText = 'display:inline-flex;align-items:center;gap:6px;padding:4px 9px;font-size:11.5px;';
        chip.innerHTML = `<i style="width:10px;height:10px;border-radius:50%;background:${{w.color}};border:1px solid rgba(0,0,0,0.25);display:inline-block;"></i><span>${{w.label}} (${{w.length_mm}}mm)</span>`;
        chip.onclick = () => {{
          activeCardId = null;
          document.querySelectorAll('.w3d-card').forEach(c => c.classList.remove('active'));
          const same = hlNets && hlNets.size === 1 && hlNets.has(w.net);
          hlNets = same ? null : new Set([w.net]);
          leg.querySelectorAll('button').forEach(b => b.classList.remove('active'));
          if (hlNets) chip.classList.add('active');
          wRender();
        }};
        leg.appendChild(chip);
      }});
    }}

    // Clickable peripheral wiring cards
    document.querySelectorAll('.w3d-card').forEach(card => {{
      card.onclick = () => {{
        const cid = card.dataset.w3dCard;
        if (leg) leg.querySelectorAll('button').forEach(b => b.classList.remove('active'));
        if (activeCardId === cid) {{
          activeCardId = null; hlNets = null;
          card.classList.remove('active');
        }} else {{
          activeCardId = cid;
          document.querySelectorAll('.w3d-card').forEach(c => c.classList.toggle('active', c === card));
          try {{ hlNets = new Set(JSON.parse(card.dataset.w3dNets || '[]')); }} catch (e) {{ hlNets = null; }}
        }}
        wRender();
      }};
    }});

    const btnReset = document.getElementById('btnW3dReset');
    if (btnReset) btnReset.onclick = () => {{
      wYaw = 0.72; wPitch = 0.58; wDist = span * 1.60;
      hlNets = null; activeCardId = null;
      document.querySelectorAll('.w3d-card').forEach(c => c.classList.remove('active'));
      if (leg) leg.querySelectorAll('button').forEach(b => b.classList.remove('active'));
      wRender();
    }};
    const btnExpand = document.getElementById('btnW3dExpand');
    if (btnExpand && wStage) btnExpand.onclick = () => {{
      const ex = wStage.classList.toggle('expanded');
      btnExpand.textContent = ex ? '🗗 退出全屏' : '⛶ 全屏查看';
      setTimeout(() => wRender(), 40);
    }};

    let drag = false, lx = 0, ly = 0;
    wCanvas.onpointerdown = e => {{ drag = true; lx = e.clientX; ly = e.clientY; wCanvas.setPointerCapture(e.pointerId); }};
    wCanvas.onpointermove = e => {{ if (!drag) return; wYaw -= (e.clientX - lx) * 0.008; wPitch = Math.max(-1.45, Math.min(1.45, wPitch + (e.clientY - ly) * 0.008)); lx = e.clientX; ly = e.clientY; wRender(); }};
    wCanvas.onpointerup = () => {{ drag = false; }};
    wCanvas.onwheel = e => {{ e.preventDefault(); wDist = Math.max(span * 0.45, Math.min(span * 4.5, wDist * (e.deltaY > 0 ? 1.09 : 0.92))); wRender(); }};
    window.addEventListener('resize', () => {{ if (p3 && p3.style.display !== 'none') wRender(); }});

    wRender = function() {{
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const cw = wCanvas.clientWidth || 840, ch = wCanvas.clientHeight || 420;
      if (wCanvas.width !== Math.floor(cw * dpr) || wCanvas.height !== Math.floor(ch * dpr)) {{
        wCanvas.width = Math.floor(cw * dpr); wCanvas.height = Math.floor(ch * dpr);
      }}
      wgl.viewport(0, 0, wCanvas.width, wCanvas.height);
      const isDk = document.documentElement.dataset.theme === 'dark';
      wgl.clearColor(isDk ? 0.047 : 0.968, isDk ? 0.068 : 0.965, isDk ? 0.105 : 0.953, 1.0);
      wgl.clear(wgl.COLOR_BUFFER_BIT | wgl.DEPTH_BUFFER_BIT);
      wgl.enable(wgl.DEPTH_TEST);
      wgl.enable(wgl.BLEND); wgl.blendFunc(wgl.SRC_ALPHA, wgl.ONE_MINUS_SRC_ALPHA);
      const eye = [ctr[0] + wDist * Math.cos(wPitch) * Math.cos(wYaw), ctr[1] + wDist * Math.cos(wPitch) * Math.sin(wYaw), ctr[2] + wDist * Math.sin(wPitch)];
      const mvp = mul4(perspective(0.62, cw / Math.max(1, ch), Math.max(0.5, wDist * 0.05), span * 12 + wDist * 4), lookAt(eye, ctr, [0, 0, 1]));
      wgl.uniformMatrix4fv(uM, false, mvp);

      // Draw subtle ground grid
      wgl.disable(wgl.CULL_FACE);
      wgl.uniform1f(uU, 1.0);
      wgl.uniform4f(uC, isDk ? 0.28 : 0.55, isDk ? 0.36 : 0.52, isDk ? 0.48 : 0.47, isDk ? 0.26 : 0.20);
      wgl.bindBuffer(wgl.ARRAY_BUFFER, gridBuf);
      wgl.vertexAttribPointer(locP, 3, wgl.FLOAT, false, 0, 0);
      wgl.disableVertexAttribArray(locN);
      wgl.drawArrays(wgl.LINES, 0, gridCount);
      wgl.enableVertexAttribArray(locN);

      // Draw COTS modules & wires
      wgl.uniform1f(uU, 0.0);
      for (const it of items) {{
        if (it.kind === 'wire') wgl.disable(wgl.CULL_FACE);
        else {{ wgl.enable(wgl.CULL_FACE); wgl.cullFace(wgl.BACK); }}
        const dim = hlNets && hlNets.size > 0 && it.kind === 'wire' && !hlNets.has(it.net);
        wgl.uniform4f(uC, it.rgb[0], it.rgb[1], it.rgb[2], dim ? 0.14 : (it.alpha ?? 1.0));
        wgl.bindBuffer(wgl.ARRAY_BUFFER, it.vb); wgl.vertexAttribPointer(locP, 3, wgl.FLOAT, false, 0, 0);
        wgl.bindBuffer(wgl.ARRAY_BUFFER, it.nb); wgl.vertexAttribPointer(locN, 3, wgl.FLOAT, false, 0, 0);
        wgl.bindBuffer(wgl.ELEMENT_ARRAY_BUFFER, it.ib);
        wgl.drawElements(wgl.TRIANGLES, it.count, it.idxType, 0);
      }}

      // Project 3D module anchors to floating HTML callout badges
      labelNodes.forEach(({{ el, pt }}) => {{
        const cx = mvp[0]*pt[0] + mvp[4]*pt[1] + mvp[8]*pt[2] + mvp[12];
        const cy = mvp[1]*pt[0] + mvp[5]*pt[1] + mvp[9]*pt[2] + mvp[13];
        const cwClip = mvp[3]*pt[0] + mvp[7]*pt[1] + mvp[11]*pt[2] + mvp[15];
        if (cwClip <= 0.1) {{ el.style.display = 'none'; return; }}
        const sx = (cx / cwClip * 0.5 + 0.5) * cw;
        const sy = (0.5 - cy / cwClip * 0.5) * ch;
        if (sx < -40 || sx > cw + 40 || sy < -20 || sy > ch + 20) {{ el.style.display = 'none'; return; }}
        el.style.display = 'block';
        el.style.left = sx.toFixed(1) + 'px';
        el.style.top = Math.max(36, sy).toFixed(1) + 'px';
      }});
    }};
    window._w3dRender = wRender;
    wRender();
  }}
}})();
</script>
</body>
</html>
"""
    out_html.write_text(inject_html(page, title_en=title_en), encoding="utf-8")
    if out_html.stat().st_size > 6 * 1024 * 1024:
        print(
            f"[FAB-COCKPIT][WARN] Compiled cockpit HTML is {out_html.stat().st_size / (1024 * 1024):.2f} MB (> 6 MB budget). "
            f"Check inline bitmap sizes or STL triangle density.",
            file=sys.stderr,
        )
    sub_names = ", ".join(p.name for p in generated_subpages)
    print(f"[FAB-COCKPIT] Companion subpages ({len(generated_subpages)}): {sub_names}")
    return out_html


def main() -> int:
    args = sys.argv[1:]
    if not args:
        print("Usage: python3 tools/fab_cockpit/build_cockpit.py <guide/cockpit-manifest.json> [-o <out.html>]", file=sys.stderr)
        return 2
    manifest_arg = Path(args[0])
    out_arg: Path | None = None
    if len(args) >= 3 and args[1] in ("-o", "--output"):
        out_arg = Path(args[2])
    out = compile_cockpit(manifest_arg, out_arg)
    print(f"[FAB-COCKPIT] Compiled standardized WebGL v1.5 Multi-Page CAD cockpit: {out} ({out.stat().st_size:,d} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
