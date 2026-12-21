#!/usr/bin/env python3
"""Zero-dependency 3D DFM & Multi-View Visual QA Gate (ARCH v0.6).

Extends basic STL watertightness with engineering DFM checks:
  1. Strict manifoldness: open_edges == 0 AND non_manifold_edges (over2) == 0
  2. Normal orientation: winding_mismatches == 0 AND signed_volume_mm3 > 0
  3. Degenerate triangle audit (area < 1e-6 mm^2)
  4. FDM overhang risk ratio (>45 deg downward faces above build plate)
  5. Optional 2x2 multi-view Z-buffer PNG contact sheet (Iso / Front / Side / Top)

Usage:
    python3 tools/fab_gates/dfm_gate.py <stl_dir_or_file> [--render <out.png>]
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
import zlib
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


def _qpt(pt: tuple[float, float, float], ndigits: int = 4) -> tuple[int, int, int]:
    s = 10 ** ndigits
    return (round(pt[0] * s), round(pt[1] * s), round(pt[2] * s))


def _rotate_pt_deg(pt: tuple[float, float, float], rot_deg: tuple[float, float, float]) -> tuple[float, float, float]:
    """Apply extrinsic XYZ Euler rotation in degrees (Rx -> Ry -> Rz)."""
    x, y, z = pt
    rx, ry, rz = math.radians(rot_deg[0]), math.radians(rot_deg[1]), math.radians(rot_deg[2])
    if rx:
        c, s = math.cos(rx), math.sin(rx)
        y, z = y * c - z * s, y * s + z * c
    if ry:
        c, s = math.cos(ry), math.sin(ry)
        x, z = x * c + z * s, -x * s + z * c
    if rz:
        c, s = math.cos(rz), math.sin(rz)
        x, y = x * c - y * s, x * s + y * c
    return (x, y, z)


def load_print_orientations(path: Path) -> dict[str, tuple[float, float, float]]:
    """Load per-part print rotations (deg) from a manifest.json or {filename: [rx, ry, rz]} map."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, tuple[float, float, float]] = {}
    if not isinstance(raw, dict):
        raise ValueError(f"print orientations file {path} must contain a JSON object")
    if isinstance(raw.get("parts"), list):
        for part in raw["parts"]:
            if not isinstance(part, dict):
                continue
            rot = part.get("print_rotation_deg")
            fname = part.get("file") or part.get("stl") or part.get("name")
            if isinstance(fname, str) and isinstance(rot, list) and len(rot) == 3:
                vec = (float(rot[0]), float(rot[1]), float(rot[2]))
                out[Path(fname).name] = vec
        return out
    for k, v in raw.items():
        if isinstance(v, list) and len(v) == 3:
            vec = (float(v[0]), float(v[1]), float(v[2]))
            out[Path(str(k)).name] = vec
    return out


def analyze_stl_dfm(
    stl_path: Path,
    print_rotation_deg: tuple[float, float, float] | None = None,
) -> dict[str, Any]:
    """Run full topology, normal, volume, and FDM overhang DFM analysis on a binary STL."""
    data = stl_path.read_bytes()
    if len(data) < 84:
        raise ValueError(f"{stl_path.name}: file too small ({len(data)} bytes)")
    n_tris = struct.unpack_from("<I", data, 80)[0]
    if len(data) != 84 + n_tris * 50:
        raise ValueError(f"{stl_path.name}: invalid binary STL length")

    edge_counts: Counter[tuple[tuple[int, int, int], tuple[int, int, int]]] = Counter()
    dir_edges: Counter[tuple[tuple[int, int, int], tuple[int, int, int]]] = Counter()
    vert_ids: dict[tuple[int, int, int], int] = {}
    dsu_parent: list[int] = []

    def _dsu_find(i: int) -> int:
        while dsu_parent[i] != i:
            dsu_parent[i] = dsu_parent[dsu_parent[i]]
            i = dsu_parent[i]
        return i

    def _dsu_union(a: int, b: int) -> None:
        ra, rb = _dsu_find(a), _dsu_find(b)
        if ra != rb:
            dsu_parent[rb] = ra

    def _vid(q: tuple[int, int, int]) -> int:
        idx = vert_ids.get(q)
        if idx is None:
            idx = len(dsu_parent)
            vert_ids[q] = idx
            dsu_parent.append(idx)
        return idx

    signed_vol = 0.0
    degen = 0
    min_x = min_y = min_z = float("inf")
    max_x = max_y = max_z = float("-inf")
    max_r_xy = 0.0
    tri_records: list[tuple[float, float, float]] = []  # (area, nz, tri_min_z)
    flat_down_tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float], float, float]] = []
    flat_up_tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float], float, float]] = []
    vert_adj_min_z: dict[tuple[int, int, int], float] = {}
    vert_adj_max_z: dict[tuple[int, int, int], float] = {}
    non_flat_edge_min_z: dict[tuple[tuple[int, int, int], tuple[int, int, int]], float] = {}
    non_flat_edge_max_z: dict[tuple[tuple[int, int, int], tuple[int, int, int]], float] = {}

    rot = print_rotation_deg if (print_rotation_deg and any(abs(a) > 1e-6 for a in print_rotation_deg)) else None
    off = 84
    for _ in range(n_tris):
        vals = struct.unpack_from("<12fH", data, off)
        off += 50
        v0 = (vals[3], vals[4], vals[5])
        v1 = (vals[6], vals[7], vals[8])
        v2 = (vals[9], vals[10], vals[11])
        if rot is not None:
            v0 = _rotate_pt_deg(v0, rot)
            v1 = _rotate_pt_deg(v1, rot)
            v2 = _rotate_pt_deg(v2, rot)
        for vx, vy, vz in (v0, v1, v2):
            if vx < min_x: min_x = vx
            if vy < min_y: min_y = vy
            if vz < min_z: min_z = vz
            if vx > max_x: max_x = vx
            if vy > max_y: max_y = vy
            if vz > max_z: max_z = vz
            r_xy = math.hypot(vx, vy)
            if r_xy > max_r_xy:
                max_r_xy = r_xy

        signed_vol += (
            v0[0] * (v1[1] * v2[2] - v1[2] * v2[1])
            + v0[1] * (v1[2] * v2[0] - v1[0] * v2[2])
            + v0[2] * (v1[0] * v2[1] - v1[1] * v2[0])
        ) / 6.0

        ux, uy, uz = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
        vx, vy, vz = v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2]
        cx, cy, cz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        clen = math.sqrt(cx * cx + cy * cy + cz * cz)
        area = 0.5 * clen
        if area < 1e-6:
            degen += 1
        else:
            nz = cz / clen
            tmin_z = min(v0[2], v1[2], v2[2])
            tmax_z = max(v0[2], v1[2], v2[2])
            tri_records.append((area, nz, tmin_z))
            if nz < -0.95:
                flat_down_tris.append((v0, v1, v2, area, tmin_z))
            else:
                q100 = (
                    (round(v0[0] * 100), round(v0[1] * 100), round(v0[2] * 100)),
                    (round(v1[0] * 100), round(v1[1] * 100), round(v1[2] * 100)),
                    (round(v2[0] * 100), round(v2[1] * 100), round(v2[2] * 100)),
                )
                for ea, eb in ((q100[0], q100[1]), (q100[1], q100[2]), (q100[2], q100[0])):
                    ek = (ea, eb) if ea <= eb else (eb, ea)
                    if ek not in non_flat_edge_min_z or tmin_z < non_flat_edge_min_z[ek]:
                        non_flat_edge_min_z[ek] = tmin_z
                    if ek not in non_flat_edge_max_z or tmax_z > non_flat_edge_max_z[ek]:
                        non_flat_edge_max_z[ek] = tmax_z
                if nz > 0.95:
                    flat_up_tris.append((v0, v1, v2, area, tmin_z))
                else:
                    for qv in q100:
                        if qv not in vert_adj_min_z or tmin_z < vert_adj_min_z[qv]:
                            vert_adj_min_z[qv] = tmin_z
                        if qv not in vert_adj_max_z or tmax_z > vert_adj_max_z[qv]:
                            vert_adj_max_z[qv] = tmax_z

        q0, q1, q2 = _qpt(v0), _qpt(v1), _qpt(v2)
        i0, i1, i2 = _vid(q0), _vid(q1), _vid(q2)
        _dsu_union(i0, i1)
        _dsu_union(i1, i2)
        for a, b in ((q0, q1), (q1, q2), (q2, q0)):
            key = (a, b) if a <= b else (b, a)
            edge_counts[key] += 1
            dir_edges[(a, b)] += 1

    connected_components = len({_dsu_find(i) for i in range(len(dsu_parent))}) if dsu_parent else 0
    open_edges = sum(1 for c in edge_counts.values() if c == 1)
    non_manifold_edges = sum(1 for c in edge_counts.values() if c > 2)
    winding_mismatches = sum(1 for (a, b), c in dir_edges.items() if dir_edges.get((b, a), 0) != c)

    # FDM >45 deg overhang area ratio (excluding build-plate contact faces within 0.5 mm of min_z)
    non_bed_area = 0.0
    overhang_area = 0.0
    bottom_contact_area = 0.0
    cos45 = 0.70710678
    for area, nz, tmin_z in tri_records:
        if tmin_z <= min_z + 0.5 and nz < -0.95:
            bottom_contact_area += area
            continue
        non_bed_area += area
        if nz < -cos45:
            overhang_area += area
    overhang_pct = round(100.0 * overhang_area / non_bed_area, 1) if non_bed_area > 0 else 0.0
    bbox_xy_area = max(1e-6, (max_x - min_x) * (max_y - min_y))
    bottom_contact_ratio = round(bottom_contact_area / bbox_xy_area, 3)

    # Cluster elevated 90-deg flat downward faces (nz < -0.95, z > min_z + 0.5 mm) into islands
    # to catch local unsupported floating shelves / mushroom-head brackets diluted by global %.
    elev_flat = [t for t in flat_down_tris if t[4] > min_z + 0.5]
    flat_overhang_islands: list[dict[str, Any]] = []
    cantilever_overhang_ribs: list[dict[str, Any]] = []
    if elev_flat:
        fp = list(range(len(elev_flat)))

        def _ffind(i: int) -> int:
            while fp[i] != i:
                fp[i] = fp[fp[i]]
                i = fp[i]
            return i

        def _funion(a: int, b: int) -> None:
            ra, rb = _ffind(a), _ffind(b)
            if ra != rb:
                fp[rb] = ra

        fvmap: dict[tuple[int, int, int], int] = {}
        for idx, (v0, v1, v2, _area, _tz) in enumerate(elev_flat):
            for v in (v0, v1, v2):
                q = (round(v[0] * 100), round(v[1] * 100), round(v[2] * 100))
                prev = fvmap.get(q)
                if prev is not None:
                    _funion(idx, prev)
                else:
                    fvmap[q] = idx

        fgroups: dict[int, list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float], float, float]]] = defaultdict(list)
        for idx in range(len(elev_flat)):
            fgroups[_ffind(idx)].append(elev_flat[idx])

        for grp in fgroups.values():
            i_area = sum(t[3] for t in grp)
            if i_area < 5.0:
                continue
            xs = [v[0] for t in grp for v in t[:3]]
            ys = [v[1] for t in grp for v in t[:3]]
            dx = max(xs) - min(xs)
            dy = max(ys) - min(ys)
            cx = sum(((t[0][0] + t[1][0] + t[2][0]) / 3.0) * t[3] for t in grp) / i_area
            cy = sum(((t[0][1] + t[1][1] + t[2][1]) / 3.0) * t[3] for t in grp) / i_area
            cz = sum(((t[0][2] + t[1][2] + t[2][2]) / 3.0) * t[3] for t in grp) / i_area
            flat_overhang_islands.append({
                "area_mm2": round(i_area, 2),
                "size_xy_mm": [round(dx, 2), round(dy, 2)],
                "min_span_mm": round(min(dx, dy), 2),
                "z_above_bed_mm": round(cz - min_z, 2),
                "centroid_mm": [round(cx, 2), round(cy, 2), round(cz, 2)],
            })

            # Detect small-area (5..25 mm2) wall-attached cantilevered ribs/bosses/lugs while
            # exempting 360-deg counterbore roofs (down_ratio >= 0.55) and 2-end narrow bridges.
            if 5.0 <= i_area < 25.0:
                down_edges: list[tuple[tuple[int, int, int], tuple[int, int, int], tuple[float, float, float], tuple[float, float, float], float]] = []
                up_len = 0.0
                for v0, v1, v2, _a, _tz in grp:
                    for va, vb in ((v0, v1), (v1, v2), (v2, v0)):
                        qa = (round(va[0] * 100), round(va[1] * 100), round(va[2] * 100))
                        qb = (round(vb[0] * 100), round(vb[1] * 100), round(vb[2] * 100))
                        ek = (qa, qb) if qa <= qb else (qb, qa)
                        if ek not in non_flat_edge_min_z:
                            continue
                        elen = math.hypot(vb[0] - va[0], vb[1] - va[1])
                        if non_flat_edge_min_z[ek] < cz - 0.15:
                            down_edges.append((qa, qb, va, vb, elen))
                        elif non_flat_edge_max_z[ek] > cz + 0.15:
                            up_len += elen
                down_len = sum(e[4] for e in down_edges)
                tot_len = down_len + up_len
                down_ratio = (down_len / tot_len) if tot_len > 1e-6 else 0.0
                if down_len > 1e-6 and down_ratio < 0.55:
                    dpar: dict[tuple[int, int, int], tuple[int, int, int]] = {}

                    def _dfind(q: tuple[int, int, int]) -> tuple[int, int, int]:
                        while dpar[q] != q:
                            dpar[q] = dpar[dpar[q]]
                            q = dpar[q]
                        return q

                    for qa, qb, _va, _vb, _el in down_edges:
                        if qa not in dpar:
                            dpar[qa] = qa
                        if qb not in dpar:
                            dpar[qb] = qb
                        ra, rb = _dfind(qa), _dfind(qb)
                        if ra != rb:
                            dpar[rb] = ra
                    down_chains = len({_dfind(q) for q in dpar})

                    pts_xy = [(v[0], v[1]) for t in grp for v in t[:3]]
                    mx = sum(p[0] for p in pts_xy) / len(pts_xy)
                    my = sum(p[1] for p in pts_xy) / len(pts_xy)
                    cxx = sum((p[0] - mx) ** 2 for p in pts_xy) / len(pts_xy)
                    cyy = sum((p[1] - my) ** 2 for p in pts_xy) / len(pts_xy)
                    cxy = sum((p[0] - mx) * (p[1] - my) for p in pts_xy) / len(pts_xy)
                    ang = 0.5 * math.atan2(2.0 * cxy, cxx - cyy)
                    ca, sa = math.cos(ang), math.sin(ang)
                    us = [(p[0] - mx) * ca + (p[1] - my) * sa for p in pts_xy]
                    vs = [-(p[0] - mx) * sa + (p[1] - my) * ca for p in pts_xy]
                    obb_min = min(max(us) - min(us), max(vs) - min(vs))

                    is_narrow_bridge = down_chains >= 2 and obb_min <= 3.0
                    if not is_narrow_bridge:
                        down_pts = [(e[2][0], e[2][1]) for e in down_edges] + [(e[3][0], e[3][1]) for e in down_edges]
                        reach = max(
                            min(math.hypot(px - dxp, py - dyp) for dxp, dyp in down_pts)
                            for px, py in pts_xy
                        )
                        if reach >= 1.2:
                            cantilever_overhang_ribs.append({
                                "area_mm2": round(i_area, 2),
                                "cantilever_reach_mm": round(reach, 2),
                                "down_support_ratio": round(down_ratio, 2),
                                "z_above_bed_mm": round(cz - min_z, 2),
                                "centroid_mm": [round(cx, 2), round(cy, 2), round(cz, 2)],
                            })
        flat_overhang_islands.sort(key=lambda item: -item["area_mm2"])
        cantilever_overhang_ribs.sort(key=lambda item: -item["area_mm2"])

    unsupported_flat_overhangs = [
        isl
        for isl in flat_overhang_islands
        if (isl["area_mm2"] >= 25.0 and isl["min_span_mm"] >= 2.5) or isl["area_mm2"] >= 60.0
    ]

    # Cluster elevated upward flat faces (nz > 0.95) to catch fragile slender vertical pins/posts
    # (e.g., isolated <=4.0 mm wide FDM alignment pins that shear off along Z layer lines).
    elev_up = [t for t in flat_up_tris if t[4] > min_z + 1.0]
    fragile_vertical_pins: list[dict[str, Any]] = []
    if elev_up:
        up_p = list(range(len(elev_up)))

        def _ufind(i: int) -> int:
            while up_p[i] != i:
                up_p[i] = up_p[up_p[i]]
                i = up_p[i]
            return i

        def _uunion(a: int, b: int) -> None:
            ra, rb = _ufind(a), _ufind(b)
            if ra != rb:
                up_p[rb] = ra

        uvmap: dict[tuple[int, int, int], int] = {}
        for idx, (v0, v1, v2, _area, _tz) in enumerate(elev_up):
            for v in (v0, v1, v2):
                q = (round(v[0] * 100), round(v[1] * 100), round(v[2] * 100))
                prev = uvmap.get(q)
                if prev is not None:
                    _uunion(idx, prev)
                else:
                    uvmap[q] = idx

        ugroups: dict[int, list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float], float, float]]] = defaultdict(list)
        for idx in range(len(elev_up)):
            ugroups[_ufind(idx)].append(elev_up[idx])

        for grp in ugroups.values():
            i_area = sum(t[3] for t in grp)
            if not (0.5 <= i_area <= 12.5):
                continue
            xs = [v[0] for t in grp for v in t[:3]]
            ys = [v[1] for t in grp for v in t[:3]]
            dx = max(xs) - min(xs)
            dy = max(ys) - min(ys)
            max_span = max(dx, dy)
            if max_span > 4.0:
                continue
            cx = sum(((t[0][0] + t[1][0] + t[2][0]) / 3.0) * t[3] for t in grp) / i_area
            cy = sum(((t[0][1] + t[1][1] + t[2][1]) / 3.0) * t[3] for t in grp) / i_area
            cz = sum(((t[0][2] + t[1][2] + t[2][2]) / 3.0) * t[3] for t in grp) / i_area
            qverts = {(round(v[0] * 100), round(v[1] * 100), round(v[2] * 100)) for t in grp for v in t[:3]}
            adj_mins = [vert_adj_min_z[q] for q in qverts if q in vert_adj_min_z]
            adj_maxs = [vert_adj_max_z[q] for q in qverts if q in vert_adj_max_z]
            if not adj_mins:
                continue
            drop_mm = cz - min(adj_mins)
            rise_mm = (max(adj_maxs) - cz) if adj_maxs else 0.0
            if drop_mm >= 1.5 and rise_mm < 0.5:
                fragile_vertical_pins.append({
                    "area_mm2": round(i_area, 2),
                    "max_span_mm": round(max_span, 2),
                    "protrusion_height_mm": round(drop_mm, 2),
                    "z_above_bed_mm": round(cz - min_z, 2),
                    "centroid_mm": [round(cx, 2), round(cy, 2), round(cz, 2)],
                })
        fragile_vertical_pins.sort(key=lambda item: item["max_span_mm"])

    return {
        "file": stl_path.name,
        "triangles": n_tris,
        "connected_components": connected_components,
        "open_edges": open_edges,
        "non_manifold_edges": non_manifold_edges,
        "winding_mismatches": winding_mismatches,
        "signed_volume_mm3": round(signed_vol, 2),
        "volume_cm3": round(signed_vol / 1000.0, 2),
        "max_radius_xy_mm": round(max_r_xy, 2),
        "outward_normals": signed_vol > 0 and winding_mismatches == 0,
        "degenerate_tris": degen,
        "overhang_gt45_pct": overhang_pct,
        "flat_overhang_islands": flat_overhang_islands,
        "unsupported_flat_overhangs": unsupported_flat_overhangs,
        "cantilever_overhang_ribs": cantilever_overhang_ribs,
        "fragile_vertical_pins": fragile_vertical_pins,
        "bottom_contact_area_mm2": round(bottom_contact_area, 2),
        "bottom_contact_ratio": bottom_contact_ratio,
        "print_rotation_deg": [round(rot[0], 2), round(rot[1], 2), round(rot[2], 2)] if rot is not None else [0.0, 0.0, 0.0],
        "bbox_min_mm": [round(min_x, 2), round(min_y, 2), round(min_z, 2)],
        "bbox_max_mm": [round(max_x, 2), round(max_y, 2), round(max_z, 2)],
        "size_mm": [round(max_x - min_x, 2), round(max_y - min_y, 2), round(max_z - min_z, 2)],
    }


def _write_png(path: Path, w: int, h: int, buf: bytearray) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw_rows = bytearray()
    stride = w * 3
    for y in range(h):
        raw_rows.append(0)
        raw_rows.extend(buf[y * stride : (y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw_rows), 6)) + chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def render_multiview_png(stl_paths: list[Path], out_png: Path, width: int = 800, height: int = 450) -> Path:
    """Render a zero-dependency 2x2 Z-buffer contact sheet (Iso, Front, Side, Top) of all STLs."""
    palette = [
        (224, 122, 34), (42, 157, 143), (59, 130, 246), (217, 119, 6),
        (99, 102, 241), (8, 145, 178), (220, 38, 38), (22, 163, 74),
    ]
    tris = []
    minx = miny = minz = 1e9
    maxx = maxy = maxz = -1e9
    for idx, p in enumerate(sorted(stl_paths)):
        raw = p.read_bytes()
        n_tris = struct.unpack("<I", raw[80:84])[0]
        cr, cg, cb = palette[idx % len(palette)]
        for i in range(n_tris):
            off = 84 + i * 50
            x0, y0, z0, x1, y1, z1, x2, y2, z2 = struct.unpack_from("<9f", raw, off + 12)
            ux, uy, uz = x1 - x0, y1 - y0, z1 - z0
            vx, vy, vz = x2 - x0, y2 - y0, z2 - z0
            nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
            nl = math.sqrt(nx * nx + ny * ny + nz * nz)
            if nl < 1e-8:
                continue
            nx /= nl; ny /= nl; nz /= nl
            tris.append((x0, y0, z0, x1, y1, z1, x2, y2, z2, nx, ny, nz, cr, cg, cb))
            for x, y, z in ((x0, y0, z0), (x1, y1, z1), (x2, y2, z2)):
                if x < minx: minx = x
                if x > maxx: maxx = x
                if y < miny: miny = y
                if y > maxy: maxy = y
                if z < minz: minz = z
                if z > maxz: maxz = z

    cx, cy, cz = (minx + maxx) / 2.0, (miny + maxy) / 2.0, (minz + maxz) / 2.0
    span = max(10.0, math.sqrt((maxx - minx) ** 2 + (maxy - miny) ** 2 + (maxz - minz) ** 2))
    rgb = bytearray(width * height * 3)
    for y in range(height):
        row = y * width * 3
        for x in range(width):
            o = row + x * 3
            rgb[o] = 244; rgb[o + 1] = 240; rgb[o + 2] = 232

    # Draw 2x2 viewports: (yaw, pitch, ox0, oy0, is_ortho)
    # Front / Side / Top use strict parallel orthographic projection so `ortho_measure.py compare`
    # achieves zero perspective distortion; Iso keeps perspective for natural 3D depth perception.
    vw, vh = width // 2, height // 2
    views = [
        (-0.78, 0.48, 0, 0, False),             # Iso (perspective)
        (-math.pi / 2.0, 0.0, vw, 0, True),     # Front (strict ortho, looking +Y)
        (0.0, 0.0, 0, vh, True),                # Side (strict ortho, looking -X)
        (0.0, math.pi / 2.0, vw, vh, True),     # Top (strict ortho, looking -Z)
    ]
    l1x, l1y, l1z = 0.55, -0.45, 0.72
    l1l = math.sqrt(l1x * l1x + l1y * l1y + l1z * l1z)
    l1x /= l1l; l1y /= l1l; l1z /= l1l
    l2x, l2y, l2z = -0.60, 0.55, 0.35
    l2l = math.sqrt(l2x * l2x + l2y * l2y + l2z * l2z)
    l2x /= l2l; l2y /= l2l; l2z /= l2l

    fov_f = vh / (2.0 * math.tan(0.62 / 2.0))
    dist = span * 1.65
    ortho_scale = min(vw, vh) * 0.78 / max(10.0, span)

    for yaw, pitch, ox0, oy0, is_ortho in views:
        ex = math.cos(pitch) * math.cos(yaw) * dist
        ey = math.cos(pitch) * math.sin(yaw) * dist
        ez = math.sin(pitch) * dist
        el = math.sqrt(ex * ex + ey * ey + ez * ez)
        fx, fy, fz = -ex / el, -ey / el, -ez / el
        if math.hypot(fx, fy) < 1e-4:
            # Top/Bottom view singularity guard: +X right, +Y up
            rx, ry, rz = 1.0, 0.0, 0.0
            ux, uy, uz = 0.0, 1.0, 0.0
        else:
            rx, ry, rz = fy, -fx, 0.0
            rl = math.sqrt(rx * rx + ry * ry) or 1.0
            rx /= rl; ry /= rl
            ux, uy, uz = ry * fz, -rx * fz, rx * fy - ry * fx

        zbuf = [1e9] * (vw * vh)
        for (x0, y0, z0, x1, y1, z1, x2, y2, z2, nx, ny, nz, cr, cg, cb) in tris:
            dx0, dy0, dz0 = x0 - cx - ex, y0 - cy - ey, z0 - cz - ez
            zc0 = dx0 * fx + dy0 * fy + dz0 * fz
            dx1, dy1, dz1 = x1 - cx - ex, y1 - cy - ey, z1 - cz - ez
            zc1 = dx1 * fx + dy1 * fy + dz1 * fz
            dx2, dy2, dz2 = x2 - cx - ex, y2 - cy - ey, z2 - cz - ez
            zc2 = dx2 * fx + dy2 * fy + dz2 * fz
            if zc0 <= 1.0 or zc1 <= 1.0 or zc2 <= 1.0:
                continue
            if is_ortho:
                rx0 = (x0 - cx) * rx + (y0 - cy) * ry + (z0 - cz) * rz
                uy0 = (x0 - cx) * ux + (y0 - cy) * uy + (z0 - cz) * uz
                rx1 = (x1 - cx) * rx + (y1 - cy) * ry + (z1 - cz) * rz
                uy1 = (x1 - cx) * ux + (y1 - cy) * uy + (z1 - cz) * uz
                rx2 = (x2 - cx) * rx + (y2 - cy) * ry + (z2 - cz) * rz
                uy2 = (x2 - cx) * ux + (y2 - cy) * uy + (z2 - cz) * uz
                sx0 = vw * 0.5 + rx0 * ortho_scale
                sy0 = vh * 0.5 - uy0 * ortho_scale
                sx1 = vw * 0.5 + rx1 * ortho_scale
                sy1 = vh * 0.5 - uy1 * ortho_scale
                sx2 = vw * 0.5 + rx2 * ortho_scale
                sy2 = vh * 0.5 - uy2 * ortho_scale
            else:
                sx0 = vw * 0.5 + (dx0 * rx + dy0 * ry + dz0 * rz) / zc0 * fov_f
                sy0 = vh * 0.52 - (dx0 * ux + dy0 * uy + dz0 * uz) / zc0 * fov_f
                sx1 = vw * 0.5 + (dx1 * rx + dy1 * ry + dz1 * rz) / zc1 * fov_f
                sy1 = vh * 0.52 - (dx1 * ux + dy1 * uy + dz1 * uz) / zc1 * fov_f
                sx2 = vw * 0.5 + (dx2 * rx + dy2 * ry + dz2 * rz) / zc2 * fov_f
                sy2 = vh * 0.52 - (dx2 * ux + dy2 * uy + dz2 * uz) / zc2 * fov_f

            bx0 = max(0, int(min(sx0, sx1, sx2)))
            bx1 = min(vw - 1, int(max(sx0, sx1, sx2)) + 1)
            by0 = max(0, int(min(sy0, sy1, sy2)))
            by1 = min(vh - 1, int(max(sy0, sy1, sy2)) + 1)
            if bx0 > bx1 or by0 > by1:
                continue
            denom = (sy1 - sy2) * (sx0 - sx2) + (sx2 - sx1) * (sy0 - sy2)
            if abs(denom) < 1e-6:
                continue
            inv_d = 1.0 / denom
            d1 = abs(nx * l1x + ny * l1y + nz * l1z) * 0.56
            d2 = abs(nx * l2x + ny * l2y + nz * l2z) * 0.24
            hemi = 0.32 + 0.12 * (nz * 0.5 + 0.5)
            lit = min(1.15, hemi + d1 + d2)
            pr = min(255, int(cr * lit))
            pg = min(255, int(cg * lit))
            pb = min(255, int(cb * lit))

            for py in range(by0, by1 + 1):
                pyc = py + 0.5
                zrow = py * vw
                grow = (oy0 + py) * width * 3
                for px in range(bx0, bx1 + 1):
                    pxc = px + 0.5
                    w0 = ((sy1 - sy2) * (pxc - sx2) + (sx2 - sx1) * (pyc - sy2)) * inv_d
                    if w0 < -1e-4:
                        continue
                    w1 = ((sy2 - sy0) * (pxc - sx2) + (sx0 - sx2) * (pyc - sy2)) * inv_d
                    if w1 < -1e-4:
                        continue
                    w2 = 1.0 - w0 - w1
                    if w2 < -1e-4:
                        continue
                    z = w0 * zc0 + w1 * zc1 + w2 * zc2
                    zi = zrow + px
                    if z < zbuf[zi]:
                        zbuf[zi] = z
                        o = grow + (ox0 + px) * 3
                        rgb[o] = pr; rgb[o + 1] = pg; rgb[o + 2] = pb

    # Thin divider lines between the 4 viewports
    for x in range(width):
        o = (vh * width + x) * 3
        rgb[o] = 190; rgb[o + 1] = 185; rgb[o + 2] = 175
    for y in range(height):
        o = (y * width + vw) * 3
        rgb[o] = 190; rgb[o + 1] = 185; rgb[o + 2] = 175

    _write_png(out_png, width, height, rgb)
    return out_png


def run_dfm_gate(
    stl_paths: list[Path],
    render_png_path: Path | None = None,
    max_radius_mm: float | None = None,
    allow_multi_body: bool = False,
    allow_supports: bool = False,
    print_orientations: dict[str, tuple[float, float, float]] | None = None,
) -> dict[str, Any]:
    """Run full v0.9.1 DFM topology/connected-shell/normal/overhang/flat-island/envelope audit."""
    if not stl_paths:
        return {"status": "EMPTY", "stl_count": 0, "files": []}

    orient_map = print_orientations or {}
    applied_orientations: dict[str, list[float]] = {}
    files = []
    for p in sorted(stl_paths):
        rot = orient_map.get(p.name)
        if rot is not None and any(abs(a) > 1e-6 for a in rot):
            applied_orientations[p.name] = [round(rot[0], 2), round(rot[1], 2), round(rot[2], 2)]
        files.append(analyze_stl_dfm(p, print_rotation_deg=rot))
    total_open = sum(f["open_edges"] for f in files)
    total_over2 = sum(f["non_manifold_edges"] for f in files)
    total_wind = sum(f["winding_mismatches"] for f in files)
    bad_normals = [f["file"] for f in files if not f["outward_normals"]]
    high_overhang = [f["file"] for f in files if f["overhang_gt45_pct"] > 25.0]
    unsupported_flat_overhang_parts = [
        {
            "file": f["file"],
            "island_count": len(f["unsupported_flat_overhangs"]),
            "max_island_area_mm2": f["unsupported_flat_overhangs"][0]["area_mm2"],
            "islands": f["unsupported_flat_overhangs"],
        }
        for f in files
        if f["unsupported_flat_overhangs"]
    ]
    low_z_interior_overhang_parts = []
    for f in files:
        low_z = [
            isl
            for isl in f["unsupported_flat_overhangs"]
            if isl["z_above_bed_mm"] < 25.0 and isl["area_mm2"] >= 150.0
        ]
        if low_z:
            low_z_interior_overhang_parts.append({
                "file": f["file"],
                "island_count": len(low_z),
                "max_island_area_mm2": low_z[0]["area_mm2"],
                "min_z_above_bed_mm": min(x["z_above_bed_mm"] for x in low_z),
                "islands": low_z,
            })
    cantilever_overhang_rib_parts = [
        {
            "file": f["file"],
            "rib_count": len(f["cantilever_overhang_ribs"]),
            "max_rib_area_mm2": f["cantilever_overhang_ribs"][0]["area_mm2"],
            "ribs": f["cantilever_overhang_ribs"],
        }
        for f in files
        if f["cantilever_overhang_ribs"]
    ]
    fragile_vertical_pin_parts = [
        {
            "file": f["file"],
            "pin_count": len(f["fragile_vertical_pins"]),
            "min_span_mm": f["fragile_vertical_pins"][0]["max_span_mm"],
            "pins": f["fragile_vertical_pins"],
        }
        for f in files
        if f["fragile_vertical_pins"]
    ]
    disconnected_parts = [
        {"file": f["file"], "connected_components": f["connected_components"]}
        for f in files
        if f["connected_components"] > 1
    ]
    micro_parts = [
        {"file": f["file"], "volume_cm3": f["volume_cm3"]}
        for f in files
        if 0.0 < f["volume_cm3"] < 1.0
    ]
    envelope_violations: list[dict[str, Any]] = []
    if max_radius_mm is not None and max_radius_mm > 0:
        for f in files:
            if f["max_radius_xy_mm"] > max_radius_mm + 0.05:
                envelope_violations.append({
                    "file": f["file"],
                    "max_radius_xy_mm": f["max_radius_xy_mm"],
                    "limit_mm": round(max_radius_mm, 2),
                    "protrusion_mm": round(f["max_radius_xy_mm"] - max_radius_mm, 2),
                })

    extreme_overhang_parts = []
    for p in unsupported_flat_overhang_parts:
        fname_l = p["file"].lower()
        is_gear_part = any(tok in fname_l for tok in ("gear", "pinion", "rack", "sprocket"))
        max_a = p["max_island_area_mm2"]
        if max_a >= 1500.0 or (is_gear_part and max_a >= 500.0):
            extreme_overhang_parts.append({
                "file": p["file"],
                "max_island_area_mm2": max_a,
                "is_gear_part": is_gear_part,
                "reason": "gear_overhang_ge_500mm2" if (is_gear_part and max_a >= 500.0) else "extreme_island_ge_1500mm2",
            })

    if (
        total_open > 0
        or bad_normals
        or envelope_violations
        or (disconnected_parts and not allow_multi_body)
        or (unsupported_flat_overhang_parts and not allow_supports)
        or (cantilever_overhang_rib_parts and not allow_supports)
        or (extreme_overhang_parts and allow_supports)
    ):
        status = "FAIL"
    elif total_over2 > 0:
        status = "WARN_NON_MANIFOLD"
    else:
        status = "PASS"

    hints: list[str] = []
    if extreme_overhang_parts and allow_supports:
        ex_items = [
            f"{p['file']} (max={p['max_island_area_mm2']} mm2, {p['reason']})"
            for p in extreme_overhang_parts
        ]
        hints.append(
            f"EXTREME_FLAT_OVERHANG [FAIL]: {'; '.join(ex_items)}. Even with `--allow-supports`, "
            "giant horizontal overhangs (>=1500 mm2) or gear/pinion flat overhangs (>=500 mm2) ruin "
            "tooth accuracy and trap dense supports; split multi-wall frames or separate gears from long shafts "
            "so they print flat without supports."
        )
    if unsupported_flat_overhang_parts and not allow_supports:
        fo_items = []
        for p in unsupported_flat_overhang_parts:
            top = p["islands"][0]
            fo_items.append(
                f"{p['file']} ({p['island_count']} island(s), max={top['area_mm2']} mm2 "
                f"at z+{top['z_above_bed_mm']}mm, center={top['centroid_mm']})"
            )
        hints.append(
            f"UNSUPPORTED_FLAT_OVERHANG [FAIL]: {'; '.join(fo_items)}. Elevated 90-deg horizontal "
            "downward faces (>=25 mm2 & span>=2.5 mm, or >=60 mm2) will collapse in support-free FDM. "
            "Root internal brackets/cradles directly to the floor (no mushroom-head floating shelves), "
            "add 45-deg self-supporting chamfers under bayonet lugs/ledges, flip/split the part, or "
            "pass `--allow-supports` only if slicer supports are explicitly planned."
        )
    if low_z_interior_overhang_parts and allow_supports:
        lz_items = []
        for p in low_z_interior_overhang_parts:
            top = p["islands"][0]
            lz_items.append(
                f"{p['file']} ({p['island_count']} island(s), max={top['area_mm2']} mm2 "
                f"at z+{top['z_above_bed_mm']}mm, center={top['centroid_mm']})"
            )
        hints.append(
            f"LOW_Z_INTERIOR_OVERHANG [WARN]: {'; '.join(lz_items)}. Even with `--allow-supports`, "
            "large flat downward islands (>=150 mm2) at z < 25 mm above the build plate typically indicate "
            "an unintended internal collar ceiling/step that traps dense tree supports inside a narrow cavity "
            "(LSN-0033). Replace flat internal ceilings with a <=40-deg self-supporting conical transition "
            "into the inner wall."
        )
    if cantilever_overhang_rib_parts and not allow_supports:
        cr_items = []
        for p in cantilever_overhang_rib_parts:
            top = p["ribs"][0]
            cr_items.append(
                f"{p['file']} ({p['rib_count']} rib(s), max={top['area_mm2']} mm2, "
                f"reach={top['cantilever_reach_mm']} mm at z+{top['z_above_bed_mm']}mm, "
                f"center={top['centroid_mm']})"
            )
        hints.append(
            f"CANTILEVER_OVERHANG_RIB [FAIL]: {'; '.join(cr_items)}. Small-area (5..25 mm2) "
            "one-sided cantilevered bosses, internal ribs, or locating lugs start in mid-air "
            "with >=1.2 mm horizontal reach. Extend screw bosses/ribs all the way to the bed floor "
            "(no 1 mm air gap above the plate), add a 45-deg self-supporting gusset/chamfer underneath, "
            "or pass `--allow-supports` if slicer supports are explicitly planned."
        )
    if fragile_vertical_pin_parts:
        fp_items = []
        for p in fragile_vertical_pin_parts:
            top = p["pins"][0]
            fp_items.append(
                f"{p['file']} ({p['pin_count']} pin(s), min_span={top['max_span_mm']} mm, "
                f"height={top['protrusion_height_mm']} mm at center={top['centroid_mm']})"
            )
        hints.append(
            f"FRAGILE_VERTICAL_PIN [WARN]: {'; '.join(fp_items)}. Isolated vertical pins/posts "
            "<=4.0 mm wide and >=1.5 mm tall shear easily along FDM Z layer lines. Replace with "
            "wall-integrated alignment keys (>=4.0 mm wide), non-circular/D-shaped locating lips, "
            "metal fasteners/dowels, or reinforced bosses (>=5.0 mm OD with root fillets)."
        )
    if high_overhang:
        hints.append(
            f"HIGH_OVERHANG_RATIO [WARN]: {', '.join(high_overhang)} has >25% surface area with >45-deg "
            "overhang; review print orientation or add self-supporting chamfers."
        )
    if disconnected_parts and not allow_multi_body:
        dp_desc = ", ".join(
            f"{d['file']} ({d['connected_components']} shells)" for d in disconnected_parts
        )
        hints.append(
            f"DISCONNECTED_SHELLS [FAIL]: {dp_desc}. A single printable STL part must be one "
            "physically connected shell (`connected_components == 1`); floating guards, ducts, or "
            "unjoined sub-bodies will collapse during printing or separate in air (LSN-0031). "
            "Join all sub-bodies with real struts/bridges or pass `--allow-multi-body` only for "
            "intentional multi-part print-in-place/plate assemblies."
        )
    if envelope_violations:
        viol_desc = ", ".join(
            f"{v['file']} (r={v['max_radius_xy_mm']} > {v['limit_mm']} mm)" for v in envelope_violations
        )
        hints.append(
            f"OUTER_ENVELOPE_PROTRUSION [FAIL]: {viol_desc}. Internal bulkheads, brackets, or ribs "
            "must be intersected with the outer revolution/shell envelope so zero vertices poke through "
            "the exterior wall (LSN-0030 / PIT-009)."
        )
    if micro_parts:
        mp_desc = ", ".join(f"{m['file']} ({m['volume_cm3']} cm3)" for m in micro_parts)
        hints.append(
            f"FDM_MICRO_PARTS_LT_1CM3 [WARN]: {mp_desc}. Sub-1.0 cm3 FDM parts are fragile and prone "
            "to bed detachment or layer delamination; consider integrating brackets/clamps into the main "
            "base or bulkhead to cut part count and raise physical robustness."
        )
    if len(files) >= 2:
        hints.append(
            "MATING_RETENTION: Verify every mating shell/lid pair has explicit mechanical retention "
            "(lip+screws, bayonet twist-lock, or cantilever snap-fit — never gravity-only resting)."
        )
    hints.append(
        "WALL_PUNCH_THROUGH: Verify internal alignment notches, key slots, and screw bosses keep >= 1.2 mm "
        "solid wall clearance from the outer shell silhouette (no accidental exterior side cutouts)."
    )
    low_contact_parts = [f["file"] for f in files if f["bottom_contact_ratio"] < 0.35]
    if low_contact_parts:
        hints.append(
            f"BOTTOM_SKIRT_CHECK ({', '.join(low_contact_parts)}): Bottom contact ratio < 0.35; "
            "if this is a tilted/stepped outer shell, verify its outer skirt extends below Z=0 before "
            "flat bottom truncation so inner pedestals/bases are not exposed."
        )
    if render_png_path is None:
        hints.append(
            "VISUAL_QA_RECOMMENDED: Run dfm_gate.py with `--render guide/_qa_shots/dfm-multiview.png` "
            "and visually inspect all 4 orthographic/iso views for silhouette steps or wall punch-through."
        )

    out: dict[str, Any] = {
        "status": status,
        "stl_count": len(files),
        "open_edges": total_open,
        "non_manifold_edges": total_over2,
        "winding_mismatches": total_wind,
        "all_outward_normals": len(bad_normals) == 0,
        "disconnected_parts": disconnected_parts,
        "allow_multi_body": allow_multi_body,
        "allow_supports": allow_supports,
        "print_orientations_applied": applied_orientations,
        "max_radius_limit_mm": max_radius_mm,
        "outer_envelope_violations": envelope_violations,
        "fdm_micro_parts_lt_1cm3": micro_parts,
        "high_overhang_parts": high_overhang,
        "unsupported_flat_overhang_parts": unsupported_flat_overhang_parts,
        "low_z_interior_overhang_parts": low_z_interior_overhang_parts,
        "cantilever_overhang_rib_parts": cantilever_overhang_rib_parts,
        "fragile_vertical_pin_parts": fragile_vertical_pin_parts,
        "low_bottom_contact_parts": low_contact_parts,
        "mechanical_checklist_hints": hints,
        "files": files,
    }
    if render_png_path is not None:
        render_multiview_png(stl_paths, render_png_path)
        out["multiview_png"] = str(render_png_path)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Zero-dependency 3D DFM & Multi-View QA Gate (v0.9.1)")
    ap.add_argument("targets", nargs="+", help="STL file(s) or directory containing *.stl")
    ap.add_argument("--render", default=None, help="Optional output PNG path for 2x2 multi-view contact sheet")
    ap.add_argument(
        "--max-radius",
        type=float,
        default=None,
        help="Optional radial outer-envelope limit in mm (XY distance from Z-axis); fails if any STL vertex exceeds limit + 0.05 mm",
    )
    ap.add_argument(
        "--allow-multi-body",
        action="store_true",
        help="Allow >1 disconnected mesh shells inside a single STL (default: FAIL on disconnected shells)",
    )
    ap.add_argument(
        "--allow-supports",
        action="store_true",
        help="Allow elevated 90-deg flat downward overhangs that require slicer supports (default: FAIL)",
    )
    ap.add_argument(
        "--print-orientations",
        default=None,
        help="Optional JSON file (guide/manifest.json with parts[].print_rotation_deg or {filename: [rx, ry, rz]} map) to rotate parts into print orientation before overhang/bed checks",
    )
    args = ap.parse_args()

    stls: list[Path] = []
    for t in args.targets:
        p = Path(t)
        if p.is_dir():
            stls.extend(sorted(p.glob("*.stl")))
        elif p.is_file():
            stls.append(p)
    orientations = load_print_orientations(Path(args.print_orientations)) if args.print_orientations else None
    res = run_dfm_gate(
        stls,
        Path(args.render) if args.render else None,
        max_radius_mm=args.max_radius,
        allow_multi_body=args.allow_multi_body,
        allow_supports=args.allow_supports,
        print_orientations=orientations,
    )
    summary = {k: v for k, v in res.items() if k != "files"}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if res["status"] in ("PASS", "WARN_NON_MANIFOLD") else 1


if __name__ == "__main__":
    sys.exit(main())
