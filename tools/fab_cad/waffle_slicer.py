#!/usr/bin/env python3
"""Pure-Python 3D Volumetric Waffle Slicer (SDF + External Tripo/Meshy STL/OBJ Mesh).

Promoted from RES-0023 / LSN-0036 and validated on 03-laserwave-nightlight (Seated Bear v2.0).
Zero third-party dependencies (Python stdlib + internal tools/fab_cad, tools/fab_gates,
tools/fab_cockpit). Strictly MIT / 100% original — zero AGPL code.

Core capabilities:
  1. External 3D Mesh ingestion (`load_mesh_triangles`): Binary STL, ASCII STL, Wavefront OBJ
     (including quad / n-gon fan triangulation), ready for Tripo / Meshy / Hunyuan3D outputs.
  2. Mesh normalization (`normalize_mesh_triangles`): Y-up to Z-up swap, Z rotation, uniform
     scaling to target height/footprint, XY centering, and flat-bottom trim for plinth tenons.
  3. Exact triangle-plane slicing (`slice_triangles_on_plane`) + Marching Squares 3D SDF slicing
     (`marching_squares_largest_loop`) + Sutherland-Hodgman floor clipping & Laplacian smoothing.
  4. Unified 2-normal orthogonal Cross-Lap Waffle generator (`build_waffle_from_contours`):
     - Exact vertical cross-lap slotting with chamfer guard & 0.007 mm anti-collinearity stagger
     - Optional 3-layer laminated plinth with kerf-compensated mortise-tenon locking
     - Multi-sheet A4 (300x200 mm) & 600x400 mm subassembly-grouped SVG nesting
     - 2D -> 3D SSOT watertight STL export + 4 Hard Gates (3D mating, audit_waffle_assembly,
       laser_gate, stl_gate) + optional offline WebGL 3D Cockpit.
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
from pathlib import Path
from typing import Any, Callable, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.fab_cad.laser_primitives import (  # noqa: E402
    audit_waffle_assembly,
    compute_sheet_nesting_plan,
    export_panels_to_stl_ssot,
    export_panels_to_svg,
    extrude_panel_to_stl,
    laminated_layer_panel_spec,
)
from tools.fab_gates.laser_gate import check_svg_only  # noqa: E402
from tools.fab_gates.stl_gate import check_stl_watertight  # noqa: E402

Point2D = tuple[float, float]
Point3D = tuple[float, float, float]
Triangle3D = tuple[Point3D, Point3D, Point3D]

DEFAULT_BED_A4_MM = (300.0, 200.0)
DEFAULT_BED_6040_MM = (600.0, 400.0)


# ---------------------------------------------------------------------------
# 1. Pure-Python 3D Mesh Loader (Binary STL, ASCII STL, Wavefront OBJ)
# ---------------------------------------------------------------------------

def _load_binary_stl(raw: bytes) -> list[Triangle3D]:
    if len(raw) < 84:
        raise ValueError("Binary STL too short (< 84 bytes).")
    n_tris = struct.unpack_from("<I", raw, 80)[0]
    expected_len = 84 + 50 * n_tris
    if expected_len != len(raw):
        raise ValueError(f"Binary STL size mismatch: expected {expected_len}, got {len(raw)}.")
    tris: list[Triangle3D] = []
    offset = 84
    unpack_tri = struct.Struct("<12fH").unpack_from
    for _ in range(n_tris):
        vals = unpack_tri(raw, offset)
        offset += 50
        p0 = (vals[3], vals[4], vals[5])
        p1 = (vals[6], vals[7], vals[8])
        p2 = (vals[9], vals[10], vals[11])
        tris.append((p0, p1, p2))
    return tris


def _load_ascii_stl(text: str) -> list[Triangle3D]:
    tris: list[Triangle3D] = []
    verts: list[Point3D] = []
    for line in text.splitlines():
        s = line.strip()
        if s.lower().startswith("vertex "):
            parts = s.split()
            if len(parts) >= 4:
                verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
                if len(verts) == 3:
                    tris.append((verts[0], verts[1], verts[2]))
                    verts.clear()
    return tris


def _load_obj(text: str) -> list[Triangle3D]:
    vertices: list[Point3D] = []
    tris: list[Triangle3D] = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("v "):
            parts = s.split()
            if len(parts) >= 4:
                vertices.append((float(parts[1]), float(parts[2]), float(parts[3])))
        elif s.startswith("f "):
            parts = s.split()[1:]
            idxs: list[int] = []
            for tok in parts:
                v_str = tok.split("/")[0]
                if not v_str:
                    continue
                vi = int(v_str)
                idxs.append(vi - 1 if vi > 0 else len(vertices) + vi)
            if len(idxs) >= 3:
                v0 = vertices[idxs[0]]
                for k in range(1, len(idxs) - 1):
                    tris.append((v0, vertices[idxs[k]], vertices[idxs[k + 1]]))
    return tris


def load_mesh_triangles(mesh_path: str | Path) -> list[Triangle3D]:
    """Load triangles from Binary STL, ASCII STL, or Wavefront OBJ in pure Python stdlib."""
    p = Path(mesh_path)
    if not p.exists():
        raise FileNotFoundError(f"Mesh file not found: {p}")
    ext = p.suffix.lower()
    if ext == ".obj":
        tris = _load_obj(p.read_text(encoding="utf-8", errors="replace"))
        if not tris:
            raise ValueError(f"No triangles parsed from OBJ: {p}")
        return tris

    raw = p.read_bytes()
    if len(raw) >= 84:
        n_tris = struct.unpack_from("<I", raw, 80)[0]
        if 84 + 50 * n_tris == len(raw) and n_tris > 0:
            return _load_binary_stl(raw)
    text = raw.decode("utf-8", errors="replace")
    tris = _load_ascii_stl(text)
    if not tris:
        raise ValueError(f"Unable to parse STL triangles from: {p}")
    return tris


def mesh_bbox(triangles: Sequence[Triangle3D]) -> tuple[float, float, float, float, float, float]:
    """Return (x_min, y_min, z_min, x_max, y_max, z_max) of a triangle soup."""
    if not triangles:
        raise ValueError("Empty triangle list.")
    xs = [p[0] for tri in triangles for p in tri]
    ys = [p[1] for tri in triangles for p in tri]
    zs = [p[2] for tri in triangles for p in tri]
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))


def normalize_mesh_triangles(
    triangles: Sequence[Triangle3D],
    *,
    target_height_mm: float = 80.0,
    max_xy_mm: tuple[float, float] | None = None,
    center_xy_mm: tuple[float, float] = (0.0, 0.0),
    z_floor_mm: float = 0.0,
    swap_yz: bool = False,
    rot_z_deg: float = 0.0,
    trim_bottom_mm: float = 0.0,
) -> tuple[list[Triangle3D], dict[str, Any]]:
    """Orient, uniformly scale, center XY, and seat a Tripo/Meshy mesh onto z_floor_mm.

    `trim_bottom_mm > 0` shifts the scaled mesh downward by that amount so curved/rounded
    bottoms are sliced cleanly flat at `z = z_floor_mm` during 2D contour clipping.
    """
    if not triangles:
        raise ValueError("Cannot normalize empty triangle list.")
    rad = math.radians(rot_z_deg)
    ca, sa = math.cos(rad), math.sin(rad)

    def _xform_pt(p: Point3D) -> Point3D:
        x, y, z = (p[0], -p[2], p[1]) if swap_yz else p
        if abs(rot_z_deg) > 1e-9:
            x, y = x * ca - y * sa, x * sa + y * ca
        return (x, y, z)

    oriented: list[Triangle3D] = [(_xform_pt(a), _xform_pt(b), _xform_pt(c)) for a, b, c in triangles]
    x0, y0, z0, x1, y1, z1 = mesh_bbox(oriented)
    dx, dy, dz = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6), max(z1 - z0, 1e-6)

    scale = target_height_mm / dz
    if max_xy_mm is not None:
        mx, my = max_xy_mm
        scale = min(scale, mx / dx, my / dy)

    cx_raw = 0.5 * (x0 + x1)
    cy_raw = 0.5 * (y0 + y1)
    cx_dst, cy_dst = center_xy_mm

    def _scale_pt(p: Point3D) -> Point3D:
        return (
            (p[0] - cx_raw) * scale + cx_dst,
            (p[1] - cy_raw) * scale + cy_dst,
            (p[2] - z0) * scale + z_floor_mm - trim_bottom_mm,
        )

    out: list[Triangle3D] = [(_scale_pt(a), _scale_pt(b), _scale_pt(c)) for a, b, c in oriented]
    bb = mesh_bbox(out)
    meta = {
        "triangle_count": len(out),
        "scale_factor": round(scale, 6),
        "bbox_mm": [round(v, 4) for v in bb],
        "size_mm": [round(bb[3] - bb[0], 3), round(bb[4] - bb[1], 3), round(max(0.0, bb[5] - z_floor_mm), 3)],
        "trim_bottom_mm": trim_bottom_mm,
        "swap_yz": swap_yz,
        "rot_z_deg": rot_z_deg,
    }
    return out, meta


# ---------------------------------------------------------------------------
# 2. 2D Contour Extraction (Exact Triangle-Plane Slicing & Marching Squares)
# ---------------------------------------------------------------------------

def _poly_signed_area(pts: Sequence[Point2D]) -> float:
    acc = 0.0
    n = len(pts)
    for k in range(n):
        x0, y0 = pts[k]
        x1, y1 = pts[(k + 1) % n]
        acc += x0 * y1 - x1 * y0
    return acc * 0.5


def _clip_polygon_min_v(poly: Sequence[Point2D], v_min: float) -> list[Point2D]:
    """Sutherland-Hodgman clip of a closed 2D polygon against half-plane v >= v_min."""
    if not poly:
        return []
    out: list[Point2D] = []
    n = len(poly)
    for i in range(n):
        a = poly[i]
        b = poly[(i + 1) % n]
        a_in = a[1] >= v_min
        b_in = b[1] >= v_min
        if a_in and b_in:
            out.append(b)
        elif a_in and not b_in:
            denom = b[1] - a[1]
            t = 0.0 if abs(denom) < 1e-12 else (v_min - a[1]) / denom
            out.append((a[0] + t * (b[0] - a[0]), v_min))
        elif (not a_in) and b_in:
            denom = b[1] - a[1]
            t = 0.0 if abs(denom) < 1e-12 else (v_min - a[1]) / denom
            out.append((a[0] + t * (b[0] - a[0]), v_min))
            out.append(b)
    clean: list[Point2D] = []
    for p in out:
        if not clean or math.hypot(p[0] - clean[-1][0], p[1] - clean[-1][1]) > 1e-5:
            clean.append(p)
    if len(clean) > 1 and math.hypot(clean[0][0] - clean[-1][0], clean[0][1] - clean[-1][1]) <= 1e-5:
        clean.pop()
    return clean


def _chain_segments_to_largest_ccw_loop(
    segments: Sequence[tuple[Point2D, Point2D]],
    *,
    quant_scale: float = 1000.0,
    close_tol_mm: float = 0.25,
) -> list[Point2D]:
    if not segments:
        return []

    def key(pt: Point2D) -> tuple[int, int]:
        return (int(round(pt[0] * quant_scale)), int(round(pt[1] * quant_scale)))

    adj: dict[tuple[int, int], list[int]] = {}
    for idx, (p0, p1) in enumerate(segments):
        adj.setdefault(key(p0), []).append(idx)
        adj.setdefault(key(p1), []).append(idx)

    used = [False] * len(segments)
    loops: list[list[Point2D]] = []
    for start_idx in range(len(segments)):
        if used[start_idx]:
            continue
        used[start_idx] = True
        p0, p1 = segments[start_idx]
        chain = [p0, p1]
        while True:
            cur = chain[-1]
            cur_k = key(cur)
            nxt_idx = None
            for cand in adj.get(cur_k, ()):
                if not used[cand]:
                    nxt_idx = cand
                    break
            if nxt_idx is None:
                # Fallback tolerance stitch for slightly non-watertight AI meshes
                best_d = close_tol_mm
                best_cand = None
                best_rev = False
                for cand_i, (ca, cb) in enumerate(segments):
                    if used[cand_i]:
                        continue
                    da = math.hypot(ca[0] - cur[0], ca[1] - cur[1])
                    if da < best_d:
                        best_d, best_cand, best_rev = da, cand_i, False
                    db = math.hypot(cb[0] - cur[0], cb[1] - cur[1])
                    if db < best_d:
                        best_d, best_cand, best_rev = db, cand_i, True
                if best_cand is None:
                    break
                used[best_cand] = True
                ca, cb = segments[best_cand]
                chain.append(ca if best_rev else cb)
                continue
            used[nxt_idx] = True
            a, b = segments[nxt_idx]
            chain.append(b if key(a) == cur_k else a)

        if len(chain) >= 4 and math.hypot(chain[0][0] - chain[-1][0], chain[0][1] - chain[-1][1]) <= close_tol_mm:
            chain.pop()
            if len(chain) >= 3:
                loops.append(chain)

    if not loops:
        return []
    best = max(loops, key=lambda pts: abs(_poly_signed_area(pts)))
    if _poly_signed_area(best) < 0.0:
        best.reverse()
    return best


def simplify_and_smooth_loop(
    loop: Sequence[Point2D],
    *,
    v_floor: float = 0.0,
    min_seg_mm: float = 1.35,
    smooth_passes: int = 1,
) -> list[Point2D]:
    """Snap floor edge, decimate micro-segments for laser cutting, and lightly smooth."""
    if not loop:
        return []
    snapped: list[Point2D] = [
        (u, v_floor if v <= v_floor + 0.35 else v) for u, v in loop
    ]
    decimated: list[Point2D] = []
    n = len(snapped)
    for i in range(n):
        pt = snapped[i]
        prev_pt = snapped[(i - 1) % n]
        next_pt = snapped[(i + 1) % n]
        is_floor_corner = (pt[1] == v_floor) != (prev_pt[1] == v_floor) or (pt[1] == v_floor) != (next_pt[1] == v_floor)
        if not decimated or is_floor_corner or math.hypot(pt[0] - decimated[-1][0], pt[1] - decimated[-1][1]) >= min_seg_mm:
            decimated.append(pt)
    if len(decimated) < 4:
        return [(round(u, 4), round(v, 4)) for u, v in decimated]

    cur = decimated
    for _ in range(max(0, smooth_passes)):
        nxt: list[Point2D] = []
        m = len(cur)
        for i in range(m):
            u, v = cur[i]
            if v <= v_floor + 1e-6:
                nxt.append((round(u, 4), v_floor))
            else:
                pu, pv = cur[(i - 1) % m]
                nu, nv = cur[(i + 1) % m]
                su = 0.25 * pu + 0.5 * u + 0.25 * nu
                sv = 0.25 * pv + 0.5 * v + 0.25 * nv
                nxt.append((round(su, 4), round(max(v_floor, sv), 4)))
        cur = nxt

    if _poly_signed_area(cur) < 0.0:
        cur.reverse()
    return cur


def slice_triangles_on_plane(
    triangles: Sequence[Triangle3D],
    axis: str,
    coord: float,
    *,
    v_floor: float = 0.0,
    min_seg_mm: float = 1.35,
    smooth_passes: int = 1,
) -> list[Point2D]:
    """Exact triangle-plane intersection yielding the largest CCW 2D contour.

    - `axis="y"`: slices plane `Y = coord`, returning `(x, z)` contour.
    - `axis="x"`: slices plane `X = coord`, returning `(y, z)` contour.
    """
    ax = axis.lower()
    if ax not in ("x", "y"):
        raise ValueError(f"axis must be 'x' or 'y', got {axis!r}")
    ax_idx = 1 if ax == "y" else 0
    u_idx = 0 if ax == "y" else 1

    # Tiny deterministic plane perturbation avoids coplanar vertex degeneracies
    c_val = coord + 1.37e-5
    segments: list[tuple[Point2D, Point2D]] = []
    for p0, p1, p2 in triangles:
        d0 = p0[ax_idx] - c_val
        d1 = p1[ax_idx] - c_val
        d2 = p2[ax_idx] - c_val
        s0 = d0 >= 0.0
        s1 = d1 >= 0.0
        s2 = d2 >= 0.0
        if s0 == s1 == s2:
            continue
        pts_tri = (p0, p1, p2)
        ds = (d0, d1, d2)
        ss = (s0, s1, s2)
        crossings: list[Point2D] = []
        for e0, e1 in ((0, 1), (1, 2), (2, 0)):
            if ss[e0] != ss[e1]:
                denom = ds[e1] - ds[e0]
                t = 0.5 if abs(denom) < 1e-12 else -ds[e0] / denom
                a, b = pts_tri[e0], pts_tri[e1]
                u = a[u_idx] + t * (b[u_idx] - a[u_idx])
                v = a[2] + t * (b[2] - a[2])
                crossings.append((round(u, 5), round(v, 5)))
        if len(crossings) == 2:
            q0, q1 = crossings[0], crossings[1]
            if math.hypot(q1[0] - q0[0], q1[1] - q0[1]) > 1e-6:
                segments.append((q0, q1))

    loop = _chain_segments_to_largest_ccw_loop(segments)
    if not loop:
        return []
    clipped = _clip_polygon_min_v(loop, v_floor)
    if len(clipped) < 3:
        return []
    if _poly_signed_area(clipped) < 0.0:
        clipped.reverse()
    return simplify_and_smooth_loop(clipped, v_floor=v_floor, min_seg_mm=min_seg_mm, smooth_passes=smooth_passes)


def marching_squares_largest_loop(
    field_fn: Callable[[float, float], float],
    u_min: float,
    u_max: float,
    v_min: float,
    v_max: float,
    *,
    step: float = 0.75,
    v_floor: float = 0.0,
    min_seg_mm: float = 1.35,
    smooth_passes: int = 1,
) -> list[Point2D]:
    """Pure-Python Marching Squares extraction of the largest CCW zero-isosurface loop."""
    nu = int(math.ceil((u_max - u_min) / step))
    nv = int(math.ceil((v_max - v_min) / step))
    us = [u_min + i * step for i in range(nu + 1)]
    vs = [v_min + j * step for j in range(nv + 1)]
    grid = [[field_fn(us[i], vs[j]) for j in range(nv + 1)] for i in range(nu + 1)]

    def interp(u0: float, v0: float, f0: float, u1: float, v1: float, f1: float) -> Point2D:
        denom = f1 - f0
        t = 0.5 if abs(denom) < 1e-12 else max(0.0, min(1.0, -f0 / denom))
        return (round(u0 + t * (u1 - u0), 5), round(v0 + t * (v1 - v0), 5))

    edge_pairs: dict[int, list[tuple[int, int]]] = {
        1: [(3, 0)], 2: [(0, 1)], 3: [(3, 1)], 4: [(1, 2)],
        5: [(3, 2), (0, 1)], 6: [(0, 2)], 7: [(3, 2)], 8: [(2, 3)],
        9: [(2, 0)], 10: [(0, 3), (1, 2)], 11: [(2, 1)], 12: [(1, 3)],
        13: [(1, 0)], 14: [(0, 3)],
    }

    segments: list[tuple[Point2D, Point2D]] = []
    for i in range(nu):
        u0, u1 = us[i], us[i + 1]
        for j in range(nv):
            v0, v1 = vs[j], vs[j + 1]
            f0, f1, f2, f3 = grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]
            code = (
                (1 if f0 <= 0.0 else 0)
                | (2 if f1 <= 0.0 else 0)
                | (4 if f2 <= 0.0 else 0)
                | (8 if f3 <= 0.0 else 0)
            )
            if code == 0 or code == 15:
                continue
            pts = {
                0: interp(u0, v0, f0, u1, v0, f1),
                1: interp(u1, v0, f1, u1, v1, f2),
                2: interp(u1, v1, f2, u0, v1, f3),
                3: interp(u0, v1, f3, u0, v0, f0),
            }
            for e0, e1 in edge_pairs[code]:
                p0, p1 = pts[e0], pts[e1]
                if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) > 1e-6:
                    segments.append((p0, p1))

    loop = _chain_segments_to_largest_ccw_loop(segments)
    if not loop:
        return []
    clipped = _clip_polygon_min_v(loop, v_floor)
    if len(clipped) < 3:
        return []
    return simplify_and_smooth_loop(clipped, v_floor=v_floor, min_seg_mm=min_seg_mm, smooth_passes=smooth_passes)


# ---------------------------------------------------------------------------
# 3. Cross-Lap Slotting, Bottom Tenons & 3D Mating Audit
# ---------------------------------------------------------------------------

def _vertical_span_of_poly(poly: Sequence[Point2D], u_target: float) -> tuple[float, float] | None:
    vs: list[float] = []
    n = len(poly)
    for i in range(n):
        u0, v0 = poly[i]
        u1, v1 = poly[(i + 1) % n]
        if (u0 <= u_target <= u1) or (u1 <= u_target <= u0):
            if abs(u1 - u0) < 1e-9:
                continue
            t = (u_target - u0) / (u1 - u0)
            if 0.0 <= t <= 1.0:
                vs.append(v0 + t * (v1 - v0))
    if len(vs) < 2:
        return None
    return (min(vs), max(vs))


def insert_vertical_notches_and_tenons(
    ccw_poly: Sequence[Point2D],
    *,
    bottom_slots: Sequence[tuple[float, float, float]] = (),
    top_slots: Sequence[tuple[float, float, float]] = (),
    bottom_tenons: Sequence[tuple[float, float, float]] = (),
    chamfer: float = 0.45,
) -> list[list[float]]:
    """Splice exact vertical cross-lap slots and bottom tenons into a CCW 2D rib contour."""
    poly = list(ccw_poly)

    def _find_edge_crossing(
        pts: list[Point2D], u_val: float, want_bottom: bool
    ) -> tuple[int, Point2D] | None:
        cands: list[tuple[float, int, Point2D]] = []
        n = len(pts)
        for i in range(n):
            u0, v0 = pts[i]
            u1, v1 = pts[(i + 1) % n]
            if (u0 <= u_val <= u1) or (u1 <= u_val <= u0):
                if abs(u1 - u0) < 1e-9:
                    continue
                t = (u_val - u0) / (u1 - u0)
                if 0.0 <= t <= 1.0:
                    v = v0 + t * (v1 - v0)
                    if want_bottom and u1 > u0:
                        cands.append((v, i, (round(u_val, 5), round(v, 5))))
                    elif (not want_bottom) and u1 < u0:
                        cands.append((v, i, (round(u_val, 5), round(v, 5))))
        if not cands:
            return None
        chosen = min(cands, key=lambda c: c[0]) if want_bottom else max(cands, key=lambda c: c[0])
        return (chosen[1], chosen[2])

    def _splice_ccw(
        pts: list[Point2D],
        u_start: float,
        u_end: float,
        want_bottom: bool,
        interior_builder: Callable[[Point2D, Point2D], list[Point2D]],
    ) -> list[Point2D]:
        c0 = _find_edge_crossing(pts, u_start, want_bottom)
        c1 = _find_edge_crossing(pts, u_end, want_bottom)
        if c0 is None or c1 is None:
            return pts
        i0, p0 = c0
        i1, p1 = c1
        n = len(pts)
        inner = interior_builder(p0, p1)
        out: list[Point2D] = [p0, *inner, p1]
        k = (i0 + 1) % n if i0 == i1 else (i1 + 1) % n
        while True:
            out.append(pts[k])
            if k == i0:
                break
            k = (k + 1) % n
        clean: list[Point2D] = []
        for p in out:
            if not clean or math.hypot(p[0] - clean[-1][0], p[1] - clean[-1][1]) > 1e-5:
                clean.append(p)
        if len(clean) > 1 and math.hypot(clean[0][0] - clean[-1][0], clean[0][1] - clean[-1][1]) <= 1e-5:
            clean.pop()
        return clean

    for uc, hw, v_slot_top in bottom_slots:
        def build_bslot(p0: Point2D, p1: Point2D, _uc=uc, _hw=hw, _vt=v_slot_top) -> list[Point2D]:
            v_mouth = max(p0[1], p1[1])
            if _vt <= v_mouth + 0.8:
                return [(round(_uc - _hw, 5), round(_vt, 5)), (round(_uc + _hw, 5), round(_vt, 5))]
            vc = min(_vt - 0.5, v_mouth + chamfer)
            return [
                (round(_uc - _hw, 5), round(vc, 5)),
                (round(_uc - _hw, 5), round(_vt, 5)),
                (round(_uc + _hw, 5), round(_vt, 5)),
                (round(_uc + _hw, 5), round(vc, 5)),
            ]
        poly = _splice_ccw(poly, uc - hw - chamfer, uc + hw + chamfer, want_bottom=True, interior_builder=build_bslot)

    for uc, hw, v_slot_bot in top_slots:
        def build_tslot(p0: Point2D, p1: Point2D, _uc=uc, _hw=hw, _vb=v_slot_bot) -> list[Point2D]:
            v_mouth = min(p0[1], p1[1])
            if v_mouth <= _vb + 0.8:
                return [(round(_uc + _hw, 5), round(_vb, 5)), (round(_uc - _hw, 5), round(_vb, 5))]
            vc = max(_vb + 0.5, v_mouth - chamfer)
            return [
                (round(_uc + _hw, 5), round(vc, 5)),
                (round(_uc + _hw, 5), round(_vb, 5)),
                (round(_uc - _hw, 5), round(_vb, 5)),
                (round(_uc - _hw, 5), round(vc, 5)),
            ]
        poly = _splice_ccw(poly, uc + hw + chamfer, uc - hw - chamfer, want_bottom=False, interior_builder=build_tslot)

    for uc, hw, depth in bottom_tenons:
        def build_tenon(p0: Point2D, p1: Point2D, _uc=uc, _hw=hw, _d=depth) -> list[Point2D]:
            return [
                (round(_uc - _hw, 5), round(-_d, 5)),
                (round(_uc + _hw, 5), round(-_d, 5)),
            ]
        poly = _splice_ccw(poly, uc - hw, uc + hw, want_bottom=True, interior_builder=build_tenon)

    return [[round(u, 4), round(v, 4)] for u, v in poly]


def _shift_panel_to_origin(outline: Sequence[Sequence[float]]) -> tuple[list[list[float]], float, float, float, float]:
    xs = [p[0] for p in outline]
    ys = [p[1] for p in outline]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    shifted = [[round(p[0] - x0, 4), round(p[1] - y0, 4)] for p in outline]
    return shifted, round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4)


def _rect_hole(x0: float, y0: float, w: float, h: float) -> dict[str, Any]:
    return {
        "outline_mm": [
            [round(x0, 4), round(y0, 4)],
            [round(x0 + w, 4), round(y0, 4)],
            [round(x0 + w, 4), round(y0 + h, 4)],
            [round(x0, 4), round(y0 + h, 4)],
        ]
    }


def audit_waffle_3d_mating(
    part_bboxes: dict[str, Sequence[float]],
    rib_y_centers: dict[str, float],
    rib_x_centers: dict[str, float],
    *,
    plinth_xy_bounds: tuple[float, float, float, float] | None = None,
    plinth_mortises: Sequence[dict[str, Any]] = (),
    tol_mm: float = 0.05,
) -> dict[str, Any]:
    """Verify 3D rib centerline alignment, plinth XY containment, and mortise ownership."""
    failures: list[str] = []
    for pname, yc in rib_y_centers.items():
        if pname not in part_bboxes:
            failures.append(f"Missing bbox for {pname}")
            continue
        bb = part_bboxes[pname]
        if abs(0.5 * (bb[1] + bb[4]) - yc) > tol_mm:
            failures.append(f"{pname} Y-center mismatch: expected {yc:.3f}, got {0.5 * (bb[1] + bb[4]):.3f}")
    for pname, xc in rib_x_centers.items():
        if pname not in part_bboxes:
            failures.append(f"Missing bbox for {pname}")
            continue
        bb = part_bboxes[pname]
        if abs(0.5 * (bb[0] + bb[3]) - xc) > tol_mm:
            failures.append(f"{pname} X-center mismatch: expected {xc:.3f}, got {0.5 * (bb[0] + bb[3]):.3f}")
    if plinth_xy_bounds is not None:
        px0, py0, px1, py1 = plinth_xy_bounds
        for pname, bb in part_bboxes.items():
            if bb[0] < px0 - 0.15 or bb[3] > px1 + 0.15 or bb[1] < py0 - 0.15 or bb[4] > py1 + 0.15:
                failures.append(f"{pname} overhangs plinth XY [{px0:.1f}..{px1:.1f}, {py0:.1f}..{py1:.1f}]: {bb}")
    for m in plinth_mortises:
        owner = m.get("owner")
        if owner not in part_bboxes:
            failures.append(f"Mortise references unknown rib owner: {owner}")
    return {
        "status": "PASS" if not failures else "FAIL",
        "failure_count": len(failures),
        "failures": failures,
        "xz_ribs_checked": len(rib_y_centers),
        "yz_ribs_checked": len(rib_x_centers),
        "mortise_pairs_checked": len(plinth_mortises),
    }


# ---------------------------------------------------------------------------
# 4. Unified Waffle Assembly Builder (SVG + SSOT STL + 4 Gates + Cockpit)
# ---------------------------------------------------------------------------

def build_waffle_from_contours(
    xz_contours: dict[int, list[Point2D]],
    yz_contours: dict[int, list[Point2D]],
    rib_y_centers: Sequence[float],
    rib_x_centers: Sequence[float],
    out_dir: str | Path,
    *,
    project_name: str = "waffle-sculpture",
    thickness_mm: float = 3.0,
    kerf_mm: float = 0.15,
    fit_clearance_mm: float = 0.05,
    min_crossing_height_mm: float | None = None,
    include_plinth: bool = True,
    plinth_margin_mm: float = 12.0,
    tenon_w_mm: float = 6.0,
    bed_sizes_mm: Sequence[tuple[float, float]] = (DEFAULT_BED_A4_MM, DEFAULT_BED_6040_MM),
    build_cockpit: bool = False,
) -> dict[str, Any]:
    """Turn 2 orthogonal sets of 2D rib contours into laser SVGs, watertight STLs, and gate reports."""
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    slot_w_mm = thickness_mm - kerf_mm + fit_clearance_mm
    hw_slot = slot_w_mm * 0.5
    min_cross_h = min_crossing_height_mm if min_crossing_height_mm is not None else max(10.0, 3.5 * thickness_mm)
    z_base_mm = 3.0 * thickness_mm if include_plinth else 0.0

    # 1. Exact cross-lap crossings
    xz_bottom_slots: dict[int, list[tuple[float, float, float]]] = {i: [] for i in xz_contours}
    yz_top_slots: dict[int, list[tuple[float, float, float]]] = {j: [] for j in yz_contours}
    crossing_records: list[dict[str, Any]] = []

    for i, poly_xz in xz_contours.items():
        yc = rib_y_centers[i]
        for j, poly_yz in yz_contours.items():
            xc = rib_x_centers[j]
            sp_xz_l = _vertical_span_of_poly(poly_xz, xc - hw_slot - 0.5)
            sp_xz_r = _vertical_span_of_poly(poly_xz, xc + hw_slot + 0.5)
            sp_yz_l = _vertical_span_of_poly(poly_yz, yc - hw_slot - 0.5)
            sp_yz_r = _vertical_span_of_poly(poly_yz, yc + hw_slot + 0.5)
            if not (sp_xz_l and sp_xz_r and sp_yz_l and sp_yz_r):
                continue
            v_lo = max(sp_xz_l[0], sp_xz_r[0], sp_yz_l[0], sp_yz_r[0])
            v_hi = min(sp_xz_l[1], sp_xz_r[1], sp_yz_l[1], sp_yz_r[1])
            if v_hi - v_lo < min_cross_h:
                continue
            # Tiny 0.007 mm per-slot stagger prevents 4-point horizontal collinearity in ear-clipping
            v_mid = round(0.5 * (v_lo + v_hi) + (i * 0.007) - (j * 0.003), 4)
            xz_bottom_slots[i].append((xc, hw_slot, v_mid))
            yz_top_slots[j].append((yc, hw_slot, v_mid))
            crossing_records.append({
                "rib_xz": f"rib_xz_{i + 1}",
                "rib_yz": f"rib_yz_{j + 1}",
                "x_mm": round(xc, 4),
                "y_mm": round(yc, 4),
                "z_lo_mm": round(v_lo + z_base_mm, 3),
                "z_mid_mm": round(v_mid + z_base_mm, 3),
                "z_hi_mm": round(v_hi + z_base_mm, 3),
            })

    # Compute overall sculpture XY extents in world coordinates
    all_x = [p[0] for poly in xz_contours.values() for p in poly] + [rib_x_centers[j] - thickness_mm * 0.5 for j in yz_contours] + [rib_x_centers[j] + thickness_mm * 0.5 for j in yz_contours]
    all_y = [p[0] for poly in yz_contours.values() for p in poly] + [rib_y_centers[i] - thickness_mm * 0.5 for i in xz_contours] + [rib_y_centers[i] + thickness_mm * 0.5 for i in xz_contours]
    sc_x0, sc_x1 = min(all_x), max(all_x)
    sc_y0, sc_y1 = min(all_y), max(all_y)

    # 2. Optional 3-layer laminated plinth + auto-placed bottom tenons
    xz_tenons: dict[int, list[tuple[float, float, float]]] = {i: [] for i in xz_contours}
    yz_tenons: dict[int, list[tuple[float, float, float]]] = {j: [] for j in yz_contours}
    plinth_mortises: list[dict[str, Any]] = []
    plinth_xy_bounds: tuple[float, float, float, float] | None = None

    raw_panels: list[dict[str, Any]] = []
    placements_3d: dict[str, tuple[Point3D, Point3D]] = {}
    part_colors: dict[str, str] = {}

    if include_plinth:
        px0 = math.floor(sc_x0 - plinth_margin_mm)
        py0 = math.floor(sc_y0 - plinth_margin_mm)
        pw = math.ceil((sc_x1 + plinth_margin_mm) - px0)
        pd = math.ceil((sc_y1 + plinth_margin_mm) - py0)
        plinth_xy_bounds = (float(px0), float(py0), float(px0 + pw), float(py0 + pd))

        def _clear_of_mortises(x0: float, y0: float, x1: float, y1: float, pad: float = 5.0) -> bool:
            for m in plinth_mortises:
                mx0, mx1 = m["x_c"] - m["w"] * 0.5 - pad, m["x_c"] + m["w"] * 0.5 + pad
                my0, my1 = m["y_c"] - m["h"] * 0.5 - pad, m["y_c"] + m["h"] * 0.5 + pad
                if not (x1 <= mx0 or x0 >= mx1 or y1 <= my0 or y0 >= my1):
                    return False
            return True

        # Place up to 2 tenons per X-Z rib along flat v=0 spans clear of slots
        for i, poly_xz in xz_contours.items():
            yc = rib_y_centers[i]
            slot_xs = [s[0] for s in xz_bottom_slots[i]]
            u_lo = min(p[0] for p in poly_xz) + tenon_w_mm
            u_hi = max(p[0] for p in poly_xz) - tenon_w_mm
            if u_hi <= u_lo:
                continue
            placed_x: list[float] = []
            steps = max(3, int((u_hi - u_lo) / 5.0))
            for k in range(steps + 1):
                if len(placed_x) >= 2:
                    break
                tx = u_lo + (u_hi - u_lo) * (k / steps)
                if any(abs(tx - sx) < max(5.0, tenon_w_mm) for sx in slot_xs) or any(abs(tx - px) < 14.0 for px in placed_x):
                    continue
                sp_l = _vertical_span_of_poly(poly_xz, tx - tenon_w_mm * 0.5)
                sp_r = _vertical_span_of_poly(poly_xz, tx + tenon_w_mm * 0.5)
                if sp_l and sp_r and sp_l[0] <= 0.15 and sp_r[0] <= 0.15 and min(sp_l[1], sp_r[1]) >= 8.0:
                    mw = tenon_w_mm - kerf_mm + fit_clearance_mm
                    mh = thickness_mm - kerf_mm + fit_clearance_mm
                    if _clear_of_mortises(tx - mw * 0.5, yc - mh * 0.5, tx + mw * 0.5, yc + mh * 0.5):
                        xz_tenons[i].append((tx, tenon_w_mm * 0.5, thickness_mm))
                        plinth_mortises.append({"owner": f"rib_xz_{i + 1}", "x_c": tx, "y_c": yc, "w": mw, "h": mh})
                        placed_x.append(tx)

        bolt_inset = min(8.0, plinth_margin_mm * 0.65)
        bolt_holes = [
            {"cx_mm": bolt_inset, "cy_mm": bolt_inset, "d_mm": 3.2},
            {"cx_mm": pw - bolt_inset, "cy_mm": bolt_inset, "d_mm": 3.2},
            {"cx_mm": bolt_inset, "cy_mm": pd - bolt_inset, "d_mm": 3.2},
            {"cx_mm": pw - bolt_inset, "cy_mm": pd - bolt_inset, "d_mm": 3.2},
        ]
        dowel_positions = [
            (bolt_inset, round(pd * 0.32, 3)),
            (pw - bolt_inset, round(pd * 0.64, 3)),
        ]
        corner_r = min(5.0, bolt_inset * 0.7)

        plinth_bot_spec = laminated_layer_panel_spec(
            pw, pd, thickness_mm, corner_r_mm=corner_r, dowel_positions_mm=dowel_positions, bolt_holes=bolt_holes, kerf_mm=kerf_mm,
        )
        plinth_mid_spec = laminated_layer_panel_spec(
            pw, pd, thickness_mm, corner_r_mm=corner_r, dowel_positions_mm=dowel_positions, bolt_holes=bolt_holes, kerf_mm=kerf_mm,
        )
        plinth_top_spec = laminated_layer_panel_spec(
            pw, pd, thickness_mm, corner_r_mm=corner_r, dowel_positions_mm=dowel_positions, bolt_holes=bolt_holes, kerf_mm=kerf_mm,
        )
        top_holes = list(plinth_top_spec["holes"])
        for idx_m, m in enumerate(plinth_mortises):
            # Convert world mortise coordinates into plinth local [0..pw, 0..pd] with anti-bridge Y-stagger
            eps_y = (idx_m + 1) * 0.017
            top_holes.append(_rect_hole((m["x_c"] - px0) - m["w"] * 0.5, (m["y_c"] - py0) - m["h"] * 0.5 + eps_y, m["w"], m["h"]))

        raw_panels.extend([
            {"name": "plinth_bottom", "part_id": "plinth_bottom", "subassembly": "plinth", "w_mm": pw, "h_mm": pd, "outline_mm": plinth_bot_spec["outline_mm"], "holes": plinth_bot_spec["holes"]},
            {"name": "plinth_mid", "part_id": "plinth_mid", "subassembly": "plinth", "w_mm": pw, "h_mm": pd, "outline_mm": plinth_mid_spec["outline_mm"], "holes": plinth_mid_spec["holes"]},
            {"name": "plinth_top", "part_id": "plinth_top", "subassembly": "plinth", "w_mm": pw, "h_mm": pd, "outline_mm": plinth_top_spec["outline_mm"], "holes": top_holes},
        ])
        placements_3d["plinth_bottom"] = ((float(px0), float(py0), 0.0), (0.0, 0.0, 0.0))
        placements_3d["plinth_mid"] = ((float(px0), float(py0), thickness_mm), (0.0, 0.0, 0.0))
        placements_3d["plinth_top"] = ((float(px0), float(py0), 2.0 * thickness_mm), (0.0, 0.0, 0.0))
        part_colors["plinth_bottom"] = "#9a6b41"
        part_colors["plinth_mid"] = "#b07d4f"
        part_colors["plinth_top"] = "#c89563"

    # 3. Build slotted X-Z and Y-Z rib panels
    rib_y_map: dict[str, float] = {}
    rib_x_map: dict[str, float] = {}

    for i, poly_xz in xz_contours.items():
        pname = f"rib_xz_{i + 1}"
        yc = rib_y_centers[i]
        outline_uv = insert_vertical_notches_and_tenons(
            poly_xz, bottom_slots=xz_bottom_slots[i], bottom_tenons=xz_tenons[i],
        )
        shifted, u0, v0, pw_r, ph_r = _shift_panel_to_origin(outline_uv)
        raw_panels.append({
            "name": pname, "part_id": pname, "subassembly": "waffle_xz",
            "w_mm": pw_r, "h_mm": ph_r, "outline_mm": shifted, "holes": [],
            "slot_positions_mm": [s[0] for s in xz_bottom_slots[i]],
        })
        placements_3d[pname] = ((u0, yc + thickness_mm * 0.5, z_base_mm + v0), (90.0, 0.0, 0.0))
        part_colors[pname] = "#e6c196"
        rib_y_map[pname] = yc

    for j, poly_yz in yz_contours.items():
        pname = f"rib_yz_{j + 1}"
        xc = rib_x_centers[j]
        outline_uv = insert_vertical_notches_and_tenons(
            poly_yz, top_slots=yz_top_slots[j], bottom_tenons=yz_tenons[j],
        )
        shifted, u0, v0, pw_r, ph_r = _shift_panel_to_origin(outline_uv)
        raw_panels.append({
            "name": pname, "part_id": pname, "subassembly": "waffle_yz",
            "w_mm": pw_r, "h_mm": ph_r, "outline_mm": shifted, "holes": [],
            "slot_positions_mm": [s[0] for s in yz_top_slots[j]],
        })
        placements_3d[pname] = ((xc - thickness_mm * 0.5, u0, z_base_mm + v0), (90.0, 0.0, 90.0))
        part_colors[pname] = "#d8ab79"
        rib_x_map[pname] = xc

    # 4. Multi-sheet SVG nesting + laser_gate
    plans = compute_sheet_nesting_plan(
        raw_panels, beds=tuple(bed_sizes_mm), margin_mm=10.0, spacing_mm=3.0,
        allow_rotate=False, group_by_subassembly=True,
    )
    primary_plan = plans[0]
    primary_bed = bed_sizes_mm[0]
    if not primary_plan["fits_all"]:
        raise ValueError(f"Panels exceed primary bed {primary_bed}: {primary_plan['oversized_panels']}")

    panel_by_name = {p["name"]: p for p in raw_panels}
    svg_paths: list[Path] = []
    laser_reports: list[dict[str, Any]] = []
    for sh in primary_plan["sheets"]:
        sheet_panels: list[dict[str, Any]] = []
        for pl in sh["placements"]:
            rec = dict(panel_by_name[pl["name"]])
            rec["x_mm"] = pl["x_mm"]
            rec["y_mm"] = pl["y_mm"]
            sheet_panels.append(rec)
        svg_p = out_path / f"{project_name}-sheet{sh['sheet_index']}.svg"
        export_panels_to_svg(sheet_panels, primary_bed, svg_p, auto_label=True)
        rep = check_svg_only(svg_p, bed_mm=primary_bed, margin_mm=10.0, thickness_mm=thickness_mm)
        svg_paths.append(svg_p)
        laser_reports.append(rep)

    # 5. 2D -> 3D SSOT Watertight STL export
    ssot_panels: list[dict[str, Any]] = []
    part_stls: list[Path] = []
    part_bboxes: dict[str, list[float]] = {}
    for p in raw_panels:
        pos3, rot3 = placements_3d[p["name"]]
        p_stl = out_path / f"{p['name']}.stl"
        meta = extrude_panel_to_stl(p, thickness_mm, p_stl, pos_mm=pos3, rot_deg=rot3)
        part_bboxes[p["name"]] = meta["bbox_mm"]
        part_stls.append(p_stl)
        ssot_panels.append(dict(p, pos_mm=pos3, rot_deg=rot3))

    asm_stl = out_path / f"{project_name}-assembly.stl"
    stl_meta = export_panels_to_stl_ssot(ssot_panels, thickness_mm, asm_stl)

    # 6. Hard Gate 0 (3D Mating), Gate 1 (audit_waffle_assembly), Gate 3 (stl_gate)
    mating_audit = audit_waffle_3d_mating(
        part_bboxes, rib_y_map, rib_x_map, plinth_xy_bounds=plinth_xy_bounds, plinth_mortises=plinth_mortises,
    )

    waffle_slices: list[dict[str, Any]] = []
    if include_plinth and plinth_xy_bounds is not None:
        px0, py0, px1, py1 = plinth_xy_bounds
        waffle_slices.append({
            "id": "plinth", "axis": "z", "mass_g": 45.0,
            "com_mm": [0.5 * (px0 + px1), 0.5 * (py0 + py1), 0.5 * z_base_mm],
            "footprint_xy_mm": [[px0, py0], [px1, py0], [px1, py1], [px0, py1]],
        })
    for p in raw_panels:
        if p["name"].startswith("rib_xz_"):
            bb = part_bboxes[p["name"]]
            waffle_slices.append({
                "id": p["name"], "axis": "y", "thickness_mm": thickness_mm,
                "slot_positions_mm": p["slot_positions_mm"], "mass_g": 6.0,
                "com_mm": [0.5 * (bb[0] + bb[3]), 0.5 * (bb[1] + bb[4]), 0.5 * (bb[2] + bb[5])],
            })
        elif p["name"].startswith("rib_yz_"):
            bb = part_bboxes[p["name"]]
            waffle_slices.append({
                "id": p["name"], "axis": "x", "thickness_mm": thickness_mm,
                "slot_positions_mm": p["slot_positions_mm"], "mass_g": 6.0,
                "com_mm": [0.5 * (bb[0] + bb[3]), 0.5 * (bb[1] + bb[4]), 0.5 * (bb[2] + bb[5])],
            })
    waffle_joints = [{"a": c["rib_xz"], "b": c["rib_yz"]} for c in crossing_records]
    if include_plinth and plinth_mortises:
        waffle_joints.append({"a": "plinth", "b": plinth_mortises[0]["owner"]})
    elif include_plinth and rib_y_map:
        waffle_joints.append({"a": "plinth", "b": next(iter(rib_y_map))})
    waffle_audit = audit_waffle_assembly(waffle_slices, waffle_joints)

    stl_rep = check_stl_watertight([*part_stls, asm_stl])

    # 7. Optional Offline WebGL 3D Cockpit
    cockpit_html_str: str | None = None
    if build_cockpit:
        from tools.fab_cockpit.build_cockpit import compile_cockpit  # noqa: E402
        cockpit_dir = out_path / "cockpit"
        cockpit_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = cockpit_dir / "cockpit-manifest.json"
        manifest = {
            "title": f"{project_name}｜3D Waffle 激光切片装配",
            "version": "v1.0-waffle",
            "stage": 5,
            "parts": [
                {
                    "id": p["name"], "name": p["name"], "stl": f"../{p['name']}.stl",
                    "category": "laser", "process": f"{thickness_mm:.1f} mm 激光切割 Waffle",
                    "color": part_colors[p["name"]],
                }
                for p in raw_panels
            ],
            "downloads": [
                {"label": f"分色切割图 Sheet {i + 1}", "href": f"../{p.name}", "kind": "img"}
                for i, p in enumerate(svg_paths)
            ] + [
                {"label": "2D→3D 同源完整装配 STL", "href": f"../{asm_stl.name}", "kind": "stl"},
            ],
        }
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        cockpit_html_str = str(compile_cockpit(manifest_path))

    summary = {
        "project_name": project_name,
        "envelope_mm": {
            "x": round(stl_meta["bbox_mm"][3] - stl_meta["bbox_mm"][0], 2),
            "y": round(stl_meta["bbox_mm"][4] - stl_meta["bbox_mm"][1], 2),
            "z": round(stl_meta["bbox_mm"][5] - stl_meta["bbox_mm"][2], 2),
        },
        "part_count": len(raw_panels),
        "xz_rib_count": len(xz_contours),
        "yz_rib_count": len(yz_contours),
        "crossings_verified": len(crossing_records),
        "plinth_mortise_tenon_pairs": len(plinth_mortises),
        "sheet_plans": [
            {"bed_mm": list(bed_sizes_mm[k]), "sheet_count": plans[k]["sheet_count"], "utilization_pct": plans[k]["utilization_pct"]}
            for k in range(len(plans))
        ],
        "mating_audit": mating_audit,
        "waffle_audit_status": waffle_audit["status"],
        "waffle_audit_failures": waffle_audit["failures"],
        "waffle_audit_warnings": waffle_audit["warnings"],
        "waffle_com_margin_mm": waffle_audit["com_margin_mm"],
        "laser_gate_statuses": [r["status"] for r in laser_reports],
        "laser_gate_total_failures": sum(r["failure_count"] for r in laser_reports),
        "stl_gate_status": stl_rep["status"],
        "stl_open_edges": stl_rep["open_edges"],
        "assembly_triangles": stl_meta["triangle_count"],
        "svg_files": [str(p) for p in svg_paths],
        "assembly_stl": str(asm_stl),
        "cockpit_html": cockpit_html_str,
    }
    (out_path / "waffle-summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


# ---------------------------------------------------------------------------
# 5. High-Level Pipelines: External Mesh (Tripo/Meshy) & 3D Analytic SDF
# ---------------------------------------------------------------------------

def _auto_slice_positions(lo: float, hi: float, count: int, inset_ratio: float = 0.14) -> list[float]:
    span = hi - lo
    if count <= 1:
        return [round(0.5 * (lo + hi), 4)]
    a = lo + span * inset_ratio
    b = hi - span * inset_ratio
    return [round(a + (b - a) * (k / (count - 1)), 4) for k in range(count)]


def slice_mesh_to_waffle(
    mesh_path: str | Path,
    out_dir: str | Path,
    *,
    project_name: str | None = None,
    target_height_mm: float = 80.0,
    max_xy_mm: tuple[float, float] | None = None,
    swap_yz: bool = False,
    rot_z_deg: float = 0.0,
    trim_bottom_mm: float = 2.0,
    nx: int = 5,
    ny: int = 4,
    thickness_mm: float = 3.0,
    kerf_mm: float = 0.15,
    fit_clearance_mm: float = 0.05,
    min_seg_mm: float = 1.35,
    include_plinth: bool = True,
    plinth_margin_mm: float = 12.0,
    bed_sizes_mm: Sequence[tuple[float, float]] = (DEFAULT_BED_A4_MM, DEFAULT_BED_6040_MM),
    build_cockpit: bool = False,
) -> dict[str, Any]:
    """Slice an external Tripo / Meshy / Hunyuan3D `.stl` or `.obj` mesh into a complete Waffle kit.

    - `nx`: number of X-Z longitudinal ribs (distributed along Y).
    - `ny`: number of Y-Z transverse ribs (distributed along X).
    """
    p = Path(mesh_path)
    slug = project_name or p.stem
    raw_tris = load_mesh_triangles(p)
    norm_tris, mesh_meta = normalize_mesh_triangles(
        raw_tris,
        target_height_mm=target_height_mm,
        max_xy_mm=max_xy_mm,
        center_xy_mm=(0.0, 0.0),
        z_floor_mm=0.0,
        swap_yz=swap_yz,
        rot_z_deg=rot_z_deg,
        trim_bottom_mm=trim_bottom_mm,
    )
    x0, y0, _z0, x1, y1, _z1 = mesh_bbox(norm_tris)
    rib_y_centers = _auto_slice_positions(y0, y1, nx)
    rib_x_centers = _auto_slice_positions(x0, x1, ny)

    xz_contours: dict[int, list[Point2D]] = {}
    for i, yc in enumerate(rib_y_centers):
        loop = slice_triangles_on_plane(norm_tris, "y", yc, v_floor=0.0, min_seg_mm=min_seg_mm)
        if len(loop) >= 3:
            xz_contours[i] = loop

    yz_contours: dict[int, list[Point2D]] = {}
    for j, xc in enumerate(rib_x_centers):
        loop = slice_triangles_on_plane(norm_tris, "x", xc, v_floor=0.0, min_seg_mm=min_seg_mm)
        if len(loop) >= 3:
            yz_contours[j] = loop

    if not xz_contours or not yz_contours:
        raise ValueError(f"Mesh slicing yielded empty ribs (xz={len(xz_contours)}, yz={len(yz_contours)}).")

    summary = build_waffle_from_contours(
        xz_contours,
        yz_contours,
        rib_y_centers,
        rib_x_centers,
        out_dir,
        project_name=slug,
        thickness_mm=thickness_mm,
        kerf_mm=kerf_mm,
        fit_clearance_mm=fit_clearance_mm,
        include_plinth=include_plinth,
        plinth_margin_mm=plinth_margin_mm,
        bed_sizes_mm=bed_sizes_mm,
        build_cockpit=build_cockpit,
    )
    summary["source_mesh"] = str(p)
    summary["mesh_normalization"] = mesh_meta
    (Path(out_dir) / "waffle-summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def slice_sdf_to_waffle(
    sdf_fn: Callable[[float, float, float], float],
    out_dir: str | Path,
    *,
    rib_y_centers: Sequence[float],
    rib_x_centers: Sequence[float],
    x_bounds: tuple[float, float],
    y_bounds: tuple[float, float],
    z_bounds: tuple[float, float],
    project_name: str = "sdf-waffle",
    step_mm: float = 0.75,
    min_seg_mm: float = 1.35,
    thickness_mm: float = 3.0,
    kerf_mm: float = 0.15,
    fit_clearance_mm: float = 0.05,
    include_plinth: bool = True,
    plinth_margin_mm: float = 12.0,
    bed_sizes_mm: Sequence[tuple[float, float]] = (DEFAULT_BED_A4_MM, DEFAULT_BED_6040_MM),
    build_cockpit: bool = False,
) -> dict[str, Any]:
    """Slice a 3D analytic SDF `f(x, y, z) <= 0` into a complete Waffle kit."""
    xz_contours: dict[int, list[Point2D]] = {}
    for i, yc in enumerate(rib_y_centers):
        loop = marching_squares_largest_loop(
            lambda u, v, _y=yc: sdf_fn(u, _y, v),
            x_bounds[0], x_bounds[1], z_bounds[0], z_bounds[1],
            step=step_mm, v_floor=0.0, min_seg_mm=min_seg_mm,
        )
        if len(loop) >= 3:
            xz_contours[i] = loop

    yz_contours: dict[int, list[Point2D]] = {}
    for j, xc in enumerate(rib_x_centers):
        loop = marching_squares_largest_loop(
            lambda u, v, _x=xc: sdf_fn(_x, u, v),
            y_bounds[0], y_bounds[1], z_bounds[0], z_bounds[1],
            step=step_mm, v_floor=0.0, min_seg_mm=min_seg_mm,
        )
        if len(loop) >= 3:
            yz_contours[j] = loop

    if not xz_contours or not yz_contours:
        raise ValueError(f"SDF slicing yielded empty ribs (xz={len(xz_contours)}, yz={len(yz_contours)}).")

    return build_waffle_from_contours(
        xz_contours,
        yz_contours,
        rib_y_centers,
        rib_x_centers,
        out_dir,
        project_name=project_name,
        thickness_mm=thickness_mm,
        kerf_mm=kerf_mm,
        fit_clearance_mm=fit_clearance_mm,
        include_plinth=include_plinth,
        plinth_margin_mm=plinth_margin_mm,
        bed_sizes_mm=bed_sizes_mm,
        build_cockpit=build_cockpit,
    )


# ---------------------------------------------------------------------------
# 6. CLI Entry Point
# ---------------------------------------------------------------------------

def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Slice a Tripo/Meshy/Hunyuan3D STL or OBJ mesh into laser-cuttable Waffle SVGs + SSOT watertight STLs."
    )
    parser.add_argument("--mesh", required=True, help="Input .stl (binary/ASCII) or .obj mesh file")
    parser.add_argument("--out-dir", required=True, help="Output directory for SVGs, STLs, and waffle-summary.json")
    parser.add_argument("--name", default=None, help="Project slug for output filenames (defaults to mesh stem)")
    parser.add_argument("--target-height-mm", type=float, default=80.0, help="Target sculpture height in mm (default: 80)")
    parser.add_argument("--thickness-mm", type=float, default=3.0, help="Sheet thickness in mm (default: 3.0)")
    parser.add_argument("--kerf-mm", type=float, default=0.15, help="Laser kerf in mm (default: 0.15)")
    parser.add_argument("--fit-clearance-mm", type=float, default=0.05, help="Hand-press slip fit clearance in mm (default: 0.05)")
    parser.add_argument("--nx", type=int, default=5, help="Number of X-Z longitudinal ribs (default: 5)")
    parser.add_argument("--ny", type=int, default=4, help="Number of Y-Z transverse ribs (default: 4)")
    parser.add_argument("--trim-bottom-mm", type=float, default=2.0, help="Flat-bottom trim in mm for plinth seating (default: 2.0)")
    parser.add_argument("--swap-yz", action="store_true", help="Convert Y-up mesh (common in OBJ/GLB exports) to Z-up")
    parser.add_argument("--rot-z-deg", type=float, default=0.0, help="Rotate mesh around Z axis in degrees before slicing")
    parser.add_argument("--no-plinth", action="store_true", help="Disable 3-layer laminated plinth & bottom tenons")
    parser.add_argument("--cockpit", action="store_true", help="Also compile an offline WebGL 3D Cockpit in <out-dir>/cockpit/")
    args = parser.parse_args(argv)

    summary = slice_mesh_to_waffle(
        args.mesh,
        args.out_dir,
        project_name=args.name,
        target_height_mm=args.target_height_mm,
        swap_yz=args.swap_yz,
        rot_z_deg=args.rot_z_deg,
        trim_bottom_mm=args.trim_bottom_mm,
        nx=args.nx,
        ny=args.ny,
        thickness_mm=args.thickness_mm,
        kerf_mm=args.kerf_mm,
        fit_clearance_mm=args.fit_clearance_mm,
        include_plinth=not args.no_plinth,
        build_cockpit=args.cockpit,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if summary["mating_audit"]["status"] != "PASS":
        return 1
    if summary["laser_gate_total_failures"] != 0:
        return 1
    if summary["stl_gate_status"] != "PASS":
        return 1
    if summary["waffle_audit_status"] == "FAIL":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
