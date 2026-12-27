#!/usr/bin/env python3
"""COTS 3D Real-Mesh Clearance, Port Access Corridor & Insertion-Path Hard Gate.

Verifies that every COTS 3D hardware module (`.glb` referenced in `context_volumes`
of `cockpit-manifest.json` or a standalone spec) physically fits inside the printed
STL enclosure without:
  - COTS-COLL-01:      Real-mesh penetration or insufficient assembly clearance (< 0.3 mm)
  - COTS-PORT-01:      Blocked calibrated external port / plug corridor (e.g. USB-C, Grove)
  - COTS-INS-01:       Assembly insertion-path undercut (fits statically but cannot drop in)
  - COTS-COMPANION-01: Multi-body SKU (tethered_multi_part) companion rigid-body completeness
  - COTS-HARNESS-01:   Factory internal_harnesses straight-line reachability (<= max_length_mm)

Zero heavy CAD dependencies: uses pure Python + NumPy (if available) with
`tools/fab_models/glb_io.py` so it runs offline on any macOS/Linux/Windows host.

Usage:
    python3 tools/fab_gates/cots_clearance_gate.py projects/<slug>/guide/cockpit-manifest.json
    python3 tools/fab_gates/cots_clearance_gate.py manifest.json --min-clearance 0.3 --out report.json

Exit codes:
    0 — All COTS checks PASS (or no COTS 3D models declared)
    1 — One or more COTS checks FAIL
    2 — Invalid CLI input or unreadable manifest/mesh
"""

from __future__ import annotations

import argparse
import json
import math
import re
import struct
import sys
from pathlib import Path
from typing import Any

try:
    import numpy as np  # type: ignore

    HAS_NUMPY = True
except Exception:
    np = None  # type: ignore
    HAS_NUMPY = False

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.fab_models.glb_io import (  # noqa: E402
    parse_glb_to_zup_submeshes,
    resolve_model_glb,
)

# Port kinds/IDs skipped by default unless explicitly listed in `port_checks`
INTERNAL_PORT_IDS = {"xiao_header", "pin_header", "solder_pads", "test_pads"}
INTERNAL_PIN_KINDS = {
    "internal_header",
    "header_pin",
    "solder_pad",
    "gpio",
    "5v",
    "3v3",
    "gnd",
    "i2c",
    "spi",
    "uart",
    "pwm",
    "i2s",
}

AXIS_MAP: dict[str, tuple[float, float, float]] = {
    "+x": (1.0, 0.0, 0.0),
    "x": (1.0, 0.0, 0.0),
    "-x": (-1.0, 0.0, 0.0),
    "+y": (0.0, 1.0, 0.0),
    "y": (0.0, 1.0, 0.0),
    "-y": (0.0, -1.0, 0.0),
    "+z": (0.0, 0.0, 1.0),
    "z": (0.0, 0.0, 1.0),
    "-z": (0.0, 0.0, -1.0),
}


def _parse_axis_vec(raw: Any, default: tuple[float, float, float] = (1.0, 0.0, 0.0)) -> tuple[float, float, float]:
    if isinstance(raw, (list, tuple)) and len(raw) == 3 and all(isinstance(v, (int, float)) for v in raw):
        mag = math.sqrt(float(raw[0]) ** 2 + float(raw[1]) ** 2 + float(raw[2]) ** 2)
        if mag > 1e-12:
            return (float(raw[0]) / mag, float(raw[1]) / mag, float(raw[2]) / mag)
        return default
    return AXIS_MAP.get(str(raw or "").strip().lower(), default)


# ---------------------------------------------------------------------------
# STL Loader (Binary + ASCII)
# ---------------------------------------------------------------------------

def load_stl_triangles(stl_path: Path) -> list[tuple[tuple[float, float, float], ...]]:
    """Read binary or ASCII STL into a list of ((x0,y0,z0),(x1,y1,z1),(x2,y2,z2))."""
    data = stl_path.read_bytes()
    if len(data) >= 84:
        tri_count = struct.unpack("<I", data[80:84])[0]
        if 84 + tri_count * 50 == len(data):
            tris: list[tuple[tuple[float, float, float], ...]] = []
            offset = 84
            for _ in range(tri_count):
                vals = struct.unpack_from("<12fH", data, offset)
                offset += 50
                tris.append(
                    (
                        (vals[3], vals[4], vals[5]),
                        (vals[6], vals[7], vals[8]),
                        (vals[9], vals[10], vals[11]),
                    )
                )
            return tris

    # Fallback ASCII STL
    text = data.decode("utf-8", errors="ignore")
    verts: list[tuple[float, float, float]] = []
    tris = []
    for line in text.splitlines():
        s = line.strip().split()
        if len(s) == 4 and s[0].lower() == "vertex":
            verts.append((float(s[1]), float(s[2]), float(s[3])))
            if len(verts) == 3:
                tris.append((verts[0], verts[1], verts[2]))
                verts = []
    return tris


# ---------------------------------------------------------------------------
# Rotation & Vector Math (matches tools/fab_models/glb_io.py Rz @ Ry @ Rx)
# ---------------------------------------------------------------------------

def _rot_matrix_deg(rotation_deg: tuple[float, float, float]) -> list[list[float]]:
    rx, ry, rz = [math.radians(float(a)) for a in rotation_deg]
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    return [
        [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx],
        [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx],
        [-sy, cy * sx, cy * cx],
    ]


def _mat_vec(m: list[list[float]], v: tuple[float, float, float]) -> tuple[float, float, float]:
    return (
        m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
        m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
        m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2],
    )


def _norm(v: tuple[float, float, float]) -> tuple[float, float, float]:
    mag = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if mag < 1e-12:
        return (0.0, 0.0, 1.0)
    return (v[0] / mag, v[1] / mag, v[2] / mag)


def _cross(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _sub(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale_v(a: tuple[float, float, float], s: float) -> tuple[float, float, float]:
    return (a[0] * s, a[1] * s, a[2] * s)


def _tris_bbox(tris: list[tuple[tuple[float, float, float], ...]]) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    if HAS_NUMPY and tris:
        arr = np.asarray(tris, dtype=np.float64).reshape(-1, 3)
        mn = arr.min(axis=0)
        mx = arr.max(axis=0)
        return (float(mn[0]), float(mn[1]), float(mn[2])), (float(mx[0]), float(mx[1]), float(mx[2]))
    xs = [p[0] for t in tris for p in t]
    ys = [p[1] for t in tris for p in t]
    zs = [p[2] for t in tris for p in t]
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def _aabb_overlap(
    mn1: tuple[float, float, float],
    mx1: tuple[float, float, float],
    mn2: tuple[float, float, float],
    mx2: tuple[float, float, float],
    margin: float = 0.0,
) -> bool:
    return (
        mn1[0] - margin <= mx2[0]
        and mx1[0] + margin >= mn2[0]
        and mn1[1] - margin <= mx2[1]
        and mx1[1] + margin >= mn2[1]
        and mn1[2] - margin <= mx2[2]
        and mx1[2] + margin >= mn2[2]
    )


# ---------------------------------------------------------------------------
# Ray-Triangle Intersection (Möller–Trumbore, NumPy-accelerated)
# ---------------------------------------------------------------------------

def _ray_hits_mesh(
    origin: tuple[float, float, float],
    direction: tuple[float, float, float],
    tris_np: Any,
    t_min: float,
    t_max: float,
) -> float | None:
    """Return smallest hit distance t in [t_min, t_max], or None."""
    if HAS_NUMPY and tris_np is not None and len(tris_np) > 0:
        v0 = tris_np[:, 0, :]
        v1 = tris_np[:, 1, :]
        v2 = tris_np[:, 2, :]
        e1 = v1 - v0
        e2 = v2 - v0
        d = np.array(direction, dtype=np.float64)
        o = np.array(origin, dtype=np.float64)
        pvec = np.cross(d, e2)
        det = np.einsum("ij,ij->i", e1, pvec)
        mask = np.abs(det) > 1e-9
        if not np.any(mask):
            return None
        inv_det = np.zeros_like(det)
        inv_det[mask] = 1.0 / det[mask]
        tvec = o - v0
        u = np.einsum("ij,ij->i", tvec, pvec) * inv_det
        mask &= (u >= -1e-7) & (u <= 1.0 + 1e-7)
        if not np.any(mask):
            return None
        qvec = np.cross(tvec, e1)
        v = np.einsum("ij,j->i", qvec, d) * inv_det
        mask &= (v >= -1e-7) & (u + v <= 1.0 + 1e-7)
        if not np.any(mask):
            return None
        t = np.einsum("ij,ij->i", e2, qvec) * inv_det
        mask &= (t >= t_min) & (t <= t_max)
        if not np.any(mask):
            return None
        return float(np.min(t[mask]))

    # Pure Python fallback
    best: float | None = None
    for v0, v1, v2 in tris_np:
        e1 = _sub(v1, v0)
        e2 = _sub(v2, v0)
        pvec = _cross(direction, e2)
        det = _dot(e1, pvec)
        if abs(det) < 1e-9:
            continue
        inv_det = 1.0 / det
        tvec = _sub(origin, v0)
        u = _dot(tvec, pvec) * inv_det
        if u < -1e-7 or u > 1.0 + 1e-7:
            continue
        qvec = _cross(tvec, e1)
        v = _dot(direction, qvec) * inv_det
        if v < -1e-7 or u + v > 1.0 + 1e-7:
            continue
        t = _dot(e2, qvec) * inv_det
        if t_min <= t <= t_max:
            if best is None or t < best:
                best = t
    return best


def _ray_hit_count(
    origin: tuple[float, float, float],
    direction: tuple[float, float, float],
    tris_np: Any,
) -> int:
    """Count total forward intersections (t > 1e-6) for point-in-solid parity."""
    if HAS_NUMPY and tris_np is not None and len(tris_np) > 0:
        v0 = tris_np[:, 0, :]
        e1 = tris_np[:, 1, :] - v0
        e2 = tris_np[:, 2, :] - v0
        d = np.array(direction, dtype=np.float64)
        o = np.array(origin, dtype=np.float64)
        pvec = np.cross(d, e2)
        det = np.einsum("ij,ij->i", e1, pvec)
        mask = np.abs(det) > 1e-9
        if not np.any(mask):
            return 0
        inv_det = np.zeros_like(det)
        inv_det[mask] = 1.0 / det[mask]
        tvec = o - v0
        u = np.einsum("ij,ij->i", tvec, pvec) * inv_det
        mask &= (u >= 0.0) & (u <= 1.0)
        qvec = np.cross(tvec, e1)
        v = np.einsum("ij,j->i", qvec, d) * inv_det
        mask &= (v >= 0.0) & (u + v <= 1.0)
        t = np.einsum("ij,ij->i", e2, qvec) * inv_det
        mask &= t > 1e-6
        return int(np.sum(mask))

    count = 0
    for v0, v1, v2 in tris_np:
        e1 = _sub(v1, v0)
        e2 = _sub(v2, v0)
        pvec = _cross(direction, e2)
        det = _dot(e1, pvec)
        if abs(det) < 1e-9:
            continue
        inv_det = 1.0 / det
        tvec = _sub(origin, v0)
        u = _dot(tvec, pvec) * inv_det
        if u < 0.0 or u > 1.0:
            continue
        qvec = _cross(tvec, e1)
        v = _dot(direction, qvec) * inv_det
        if v < 0.0 or u + v > 1.0:
            continue
        t = _dot(e2, qvec) * inv_det
        if t > 1e-6:
            count += 1
    return count


# ---------------------------------------------------------------------------
# Exact Triangle-Triangle Intersection & Distance (on spatial-grid candidates)
# ---------------------------------------------------------------------------

def _seg_tri_intersect(
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    v0: tuple[float, float, float],
    v1: tuple[float, float, float],
    v2: tuple[float, float, float],
) -> bool:
    d = _sub(p1, p0)
    e1 = _sub(v1, v0)
    e2 = _sub(v2, v0)
    pvec = _cross(d, e2)
    det = _dot(e1, pvec)
    if abs(det) < 1e-11:
        return False
    inv_det = 1.0 / det
    tvec = _sub(p0, v0)
    u = _dot(tvec, pvec) * inv_det
    if u < -1e-7 or u > 1.0 + 1e-7:
        return False
    qvec = _cross(tvec, e1)
    v = _dot(d, qvec) * inv_det
    if v < -1e-7 or u + v > 1.0 + 1e-7:
        return False
    t = _dot(e2, qvec) * inv_det
    return -1e-7 <= t <= 1.0 + 1e-7


def _tri_tri_intersect(
    t1: tuple[tuple[float, float, float], ...],
    t2: tuple[tuple[float, float, float], ...],
) -> bool:
    a0, a1, a2 = t1
    b0, b1, b2 = t2
    # Quick AABB reject
    if (
        max(a0[0], a1[0], a2[0]) < min(b0[0], b1[0], b2[0]) - 1e-7
        or min(a0[0], a1[0], a2[0]) > max(b0[0], b1[0], b2[0]) + 1e-7
        or max(a0[1], a1[1], a2[1]) < min(b0[1], b1[1], b2[1]) - 1e-7
        or min(a0[1], a1[1], a2[1]) > max(b0[1], b1[1], b2[1]) + 1e-7
        or max(a0[2], a1[2], a2[2]) < min(b0[2], b1[2], b2[2]) - 1e-7
        or min(a0[2], a1[2], a2[2]) > max(b0[2], b1[2], b2[2]) + 1e-7
    ):
        return False
    for p, q in ((a0, a1), (a1, a2), (a2, a0)):
        if _seg_tri_intersect(p, q, b0, b1, b2):
            return True
    for p, q in ((b0, b1), (b1, b2), (b2, b0)):
        if _seg_tri_intersect(p, q, a0, a1, a2):
            return True
    return False


def _point_tri_dist_sq(
    p: tuple[float, float, float],
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    c: tuple[float, float, float],
) -> float:
    """Ericson Real-Time Collision Detection exact closest point on triangle."""
    ab = _sub(b, a)
    ac = _sub(c, a)
    ap = _sub(p, a)
    d1 = _dot(ab, ap)
    d2 = _dot(ac, ap)
    if d1 <= 0.0 and d2 <= 0.0:
        return _dot(ap, ap)

    bp = _sub(p, b)
    d3 = _dot(ab, bp)
    d4 = _dot(ac, bp)
    if d3 >= 0.0 and d4 <= d3:
        return _dot(bp, bp)

    vc = d1 * d4 - d3 * d2
    if vc <= 0.0 and d1 >= 0.0 and d3 <= 0.0:
        v = d1 / (d1 - d3) if (d1 - d3) != 0.0 else 0.0
        q = _add(a, _scale_v(ab, v))
        dp = _sub(p, q)
        return _dot(dp, dp)

    cp = _sub(p, c)
    d5 = _dot(ab, cp)
    d6 = _dot(ac, cp)
    if d6 >= 0.0 and d5 <= d6:
        return _dot(cp, cp)

    vb = d5 * d2 - d1 * d6
    if vb <= 0.0 and d2 >= 0.0 and d6 <= 0.0:
        w = d2 / (d2 - d6) if (d2 - d6) != 0.0 else 0.0
        q = _add(a, _scale_v(ac, w))
        dp = _sub(p, q)
        return _dot(dp, dp)

    va = d3 * d6 - d5 * d4
    if va <= 0.0 and (d4 - d3) >= 0.0 and (d5 - d6) >= 0.0:
        denom = (d4 - d3) + (d5 - d6)
        w = (d4 - d3) / denom if denom != 0.0 else 0.0
        q = _add(b, _scale_v(_sub(c, b), w))
        dp = _sub(p, q)
        return _dot(dp, dp)

    denom = 1.0 / (va + vb + vc) if (va + vb + vc) != 0.0 else 0.0
    v = vb * denom
    w = vc * denom
    q = _add(a, _add(_scale_v(ab, v), _scale_v(ac, w)))
    dp = _sub(p, q)
    return _dot(dp, dp)


def _seg_seg_dist_sq(
    p1: tuple[float, float, float],
    q1: tuple[float, float, float],
    p2: tuple[float, float, float],
    q2: tuple[float, float, float],
) -> float:
    d1 = _sub(q1, p1)
    d2 = _sub(q2, p2)
    r = _sub(p1, p2)
    a = _dot(d1, d1)
    e = _dot(d2, d2)
    f = _dot(d2, r)
    eps = 1e-12
    if a <= eps and e <= eps:
        return _dot(r, r)
    if a <= eps:
        s = 0.0
        t = max(0.0, min(1.0, f / e))
    else:
        c = _dot(d1, r)
        if e <= eps:
            t = 0.0
            s = max(0.0, min(1.0, -c / a))
        else:
            b = _dot(d1, d2)
            denom = a * e - b * b
            s = max(0.0, min(1.0, (b * f - c * e) / denom)) if denom != 0.0 else 0.0
            t = (b * s + f) / e
            if t < 0.0:
                t = 0.0
                s = max(0.0, min(1.0, -c / a))
            elif t > 1.0:
                t = 1.0
                s = max(0.0, min(1.0, (b - c) / a))
    c1 = _add(p1, _scale_v(d1, s))
    c2 = _add(p2, _scale_v(d2, t))
    diff = _sub(c1, c2)
    return _dot(diff, diff)


def _tri_tri_dist_sq(
    t1: tuple[tuple[float, float, float], ...],
    t2: tuple[tuple[float, float, float], ...],
) -> float:
    a0, a1, a2 = t1
    b0, b1, b2 = t2
    best = min(
        _point_tri_dist_sq(a0, b0, b1, b2),
        _point_tri_dist_sq(a1, b0, b1, b2),
        _point_tri_dist_sq(a2, b0, b1, b2),
        _point_tri_dist_sq(b0, a0, a1, a2),
        _point_tri_dist_sq(b1, a0, a1, a2),
        _point_tri_dist_sq(b2, a0, a1, a2),
    )
    if best <= 1e-12:
        return 0.0
    for e1a, e1b in ((a0, a1), (a1, a2), (a2, a0)):
        for e2a, e2b in ((b0, b1), (b1, b2), (b2, b0)):
            d = _seg_seg_dist_sq(e1a, e1b, e2a, e2b)
            if d < best:
                best = d
    return best


def _check_mesh_pair_clearance(
    cots_tris: list[tuple[tuple[float, float, float], ...]],
    cots_mn: tuple[float, float, float],
    cots_mx: tuple[float, float, float],
    part_tris: list[tuple[tuple[float, float, float], ...]],
    part_tris_np: Any,
    part_mn: tuple[float, float, float],
    part_mx: tuple[float, float, float],
    min_clearance: float,
) -> tuple[bool, float, tuple[float, float, float] | None]:
    """Return (penetrating, min_dist_mm, witness_point_xyz)."""
    if not _aabb_overlap(cots_mn, cots_mx, part_mn, part_mx, margin=min_clearance + 0.05):
        return False, float("inf"), None

    # Filter triangles of each mesh to the expanded intersection region
    pad = max(min_clearance, 0.2) + 0.05
    reg_mn = (
        max(cots_mn[0], part_mn[0]) - pad,
        max(cots_mn[1], part_mn[1]) - pad,
        max(cots_mn[2], part_mn[2]) - pad,
    )
    reg_mx = (
        min(cots_mx[0], part_mx[0]) + pad,
        min(cots_mx[1], part_mx[1]) + pad,
        min(cots_mx[2], part_mx[2]) + pad,
    )

    def _in_region(t: tuple[tuple[float, float, float], ...]) -> bool:
        a, b, c = t
        return (
            max(a[0], b[0], c[0]) >= reg_mn[0]
            and min(a[0], b[0], c[0]) <= reg_mx[0]
            and max(a[1], b[1], c[1]) >= reg_mn[1]
            and min(a[1], b[1], c[1]) <= reg_mx[1]
            and max(a[2], b[2], c[2]) >= reg_mn[2]
            and min(a[2], b[2], c[2]) <= reg_mx[2]
        )

    cand_part = [t for t in part_tris if _in_region(t)]
    cand_cots = [t for t in cots_tris if _in_region(t)]

    # Build uniform 3D spatial grid over candidate printed triangles
    cell = max(2.0, min_clearance * 4.0)
    grid: dict[tuple[int, int, int], list[int]] = {}
    part_aabbs: list[tuple[float, float, float, float, float, float]] = []
    for idx, t in enumerate(cand_part):
        a, b, c = t
        x0, x1 = min(a[0], b[0], c[0]), max(a[0], b[0], c[0])
        y0, y1 = min(a[1], b[1], c[1]), max(a[1], b[1], c[1])
        z0, z1 = min(a[2], b[2], c[2]), max(a[2], b[2], c[2])
        part_aabbs.append((x0, x1, y0, y1, z0, z1))
        ix0, ix1 = int(math.floor((x0 - pad) / cell)), int(math.floor((x1 + pad) / cell))
        iy0, iy1 = int(math.floor((y0 - pad) / cell)), int(math.floor((y1 + pad) / cell))
        iz0, iz1 = int(math.floor((z0 - pad) / cell)), int(math.floor((z1 + pad) / cell))
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                for iz in range(iz0, iz1 + 1):
                    grid.setdefault((ix, iy, iz), []).append(idx)

    best_sq = float("inf")
    witness: tuple[float, float, float] | None = None
    thresh_sq = (min_clearance + 1e-6) ** 2

    for ct in cand_cots:
        a, b, c = ct
        cx0, cx1 = min(a[0], b[0], c[0]), max(a[0], b[0], c[0])
        cy0, cy1 = min(a[1], b[1], c[1]), max(a[1], b[1], c[1])
        cz0, cz1 = min(a[2], b[2], c[2]), max(a[2], b[2], c[2])
        ix0, ix1 = int(math.floor(cx0 / cell)), int(math.floor(cx1 / cell))
        iy0, iy1 = int(math.floor(cy0 / cell)), int(math.floor(cy1 / cell))
        iz0, iz1 = int(math.floor(cz0 / cell)), int(math.floor(cz1 / cell))
        seen: set[int] = set()
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                for iz in range(iz0, iz1 + 1):
                    bucket = grid.get((ix, iy, iz))
                    if not bucket:
                        continue
                    for pidx in bucket:
                        if pidx in seen:
                            continue
                        seen.add(pidx)
                        px0, px1, py0, py1, pz0, pz1 = part_aabbs[pidx]
                        # Lower bound AABB distance squared
                        dx = max(0.0, px0 - cx1, cx0 - px1)
                        dy = max(0.0, py0 - cy1, cy0 - py1)
                        dz = max(0.0, pz0 - cz1, cz0 - pz1)
                        aabb_d2 = dx * dx + dy * dy + dz * dz
                        if aabb_d2 > best_sq and aabb_d2 > thresh_sq:
                            continue
                        pt = cand_part[pidx]
                        if aabb_d2 <= 1e-12 and _tri_tri_intersect(ct, pt):
                            mid = (
                                (a[0] + b[0] + c[0]) / 3.0,
                                (a[1] + b[1] + c[1]) / 3.0,
                                (a[2] + b[2] + c[2]) / 3.0,
                            )
                            return True, 0.0, mid
                        d2 = _tri_tri_dist_sq(ct, pt)
                        if d2 < best_sq:
                            best_sq = d2
                            witness = (
                                (a[0] + b[0] + c[0]) / 3.0,
                                (a[1] + b[1] + c[1]) / 3.0,
                                (a[2] + b[2] + c[2]) / 3.0,
                            )

    # Containment check: verify sampled COTS vertices aren't completely enclosed inside solid STL
    if _aabb_overlap(cots_mn, cots_mx, part_mn, part_mx, margin=0.0):
        # Sample up to 32 distinct vertices across the COTS mesh
        all_pts = [t[0] for t in cots_tris]
        step = max(1, len(all_pts) // 32)
        ray_dir = _norm((1.0, 0.1371, 0.0713))
        for p in all_pts[::step][:32]:
            if (
                part_mn[0] <= p[0] <= part_mx[0]
                and part_mn[1] <= p[1] <= part_mx[1]
                and part_mn[2] <= p[2] <= part_mx[2]
            ):
                hits = _ray_hit_count(p, ray_dir, part_tris_np)
                if hits % 2 == 1:
                    return True, 0.0, p

    min_dist = math.sqrt(best_sq) if best_sq < float("inf") else float("inf")
    return False, min_dist, witness


# ---------------------------------------------------------------------------
# Port Corridor & Insertion Sweep Checks
# ---------------------------------------------------------------------------

def _default_port_corridor(port: dict[str, Any]) -> tuple[float, float, float]:
    """Return (width_along_pin_axis, height_along_normal, corridor_len_mm)."""
    plug = port.get("plug_size_mm")
    corridor = port.get("corridor_mm")
    kind = str(port.get("kind") or "").lower()
    pid = str(port.get("id") or "").lower()

    is_usb = "usb" in kind or "usb" in pid
    is_grove = "grove" in kind or pid.startswith(("d0", "d1", "d2", "d3", "d4", "d5", "d6", "d7", "d8", "d9", "i2c", "uart"))

    if is_usb:
        # Molded USB-C plug overmold envelope (14.0 x 8.2 mm) x 18.0 mm straight corridor
        w, h, length = 14.0, 8.2, 18.0
    elif "tf_slot" in kind or "microsd" in kind or "tf_slot" in pid or "microsd" in pid:
        # microSD / TF card eject & finger-grip clearance corridor
        w, h, length = 12.0, 2.5, 15.0
    elif "jst_1p25" in kind or "jst_1p25" in pid or "1p25" in pid:
        w, h, length = 5.5, 4.5, 10.0
    elif "jst_xh" in kind or "xh" in pid:
        w, h, length = 10.0, 7.5, 14.0
    elif "jst_ph" in kind or "jst" in kind or "ph" in pid:
        w, h, length = 8.0, 6.0, 12.0
    elif "xt30" in kind or "xt30" in pid:
        w, h, length = 11.0, 6.0, 16.0
    elif is_grove:
        # Grove 4-pin plug + cable bend clearance requires >= 16.0 mm straight corridor
        w, h, length = 9.5, 6.0, 16.0
    elif "button" in kind or "switch" in kind or "btn" in pid:
        w, h, length = 4.0, 4.0, 8.0
    else:
        w, h, length = 6.0, 6.0, 12.0

    if isinstance(plug, list) and len(plug) == 2:
        pw, ph = float(plug[0]), float(plug[1])
        if is_usb and not port.get("allow_slim_plug"):
            # Enforce molded USB-C overmold floor even on legacy 11.0x6.5 meta.json cards
            w, h = max(pw, 14.0), max(ph, 8.2)
        else:
            w, h = pw, ph
    if isinstance(corridor, (int, float)):
        clen = float(corridor)
        if is_grove and not port.get("allow_short_corridor"):
            length = max(clen, 16.0)
        else:
            length = clen
    return w, h, length


def _select_ports_for_check(meta_ports: list[dict[str, Any]], port_checks: Any) -> list[dict[str, Any]]:
    if port_checks is False:
        return []
    if isinstance(port_checks, list):
        wanted = {str(x).lower() for x in port_checks}
        return [p for p in meta_ports if str(p.get("id") or "").lower() in wanted]
    # Default: check external/pluggable ports, skip internal stacking headers & board-edge solder pins
    selected = []
    for p in meta_ports:
        pid = str(p.get("id") or "").lower()
        kind = str(p.get("kind") or "").lower()
        has_plug_spec = bool(p.get("plug_size_mm") or p.get("corridor_mm"))
        if pid in INTERNAL_PORT_IDS or (kind in INTERNAL_PIN_KINDS and not has_plug_spec):
            continue
        selected.append(p)
    return selected


def _check_port_corridor(
    port: dict[str, Any],
    pos: tuple[float, float, float],
    rot_m: list[list[float]],
    scale: float,
    printed_parts: list[dict[str, Any]],
) -> dict[str, Any]:
    local_pos = tuple(float(v) * scale for v in port["pos_mm"])
    world_pos = _add(_mat_vec(rot_m, local_pos), pos)

    local_ax = _parse_axis_vec(port.get("axis"), (1.0, 0.0, 0.0))
    world_ax = _norm(_mat_vec(rot_m, local_ax))

    raw_pax = port.get("pin_axis")
    if raw_pax is not None and (isinstance(raw_pax, (list, tuple)) or str(raw_pax).strip().lower() in AXIS_MAP):
        local_u = _parse_axis_vec(raw_pax, (0.0, 1.0, 0.0))
    else:
        # Pick any vector orthogonal to local_ax
        local_u = (0.0, 1.0, 0.0) if abs(local_ax[0]) > 0.5 else (1.0, 0.0, 0.0)
    world_u = _norm(_mat_vec(rot_m, local_u))
    world_v = _norm(_cross(world_ax, world_u))
    # Re-orthogonalize world_u in case of near-collinearity
    world_u = _norm(_cross(world_v, world_ax))

    w, h, corridor_mm = _default_port_corridor(port)
    # Full plug-body swept corridor probe: inset by only 0.15 mm (<= 10% for tiny ports)
    # so corner-clipping cutouts (e.g. 0.2 mm encroachment on 14.0x8.2 mm USB-C) cannot pass.
    edge_inset = min(0.15, w * 0.1, h * 0.1)
    hw = max(0.05, w * 0.5 - edge_inset)
    hh = max(0.05, h * 0.5 - edge_inset)
    offsets = [
        (0.0, 0.0),
        (-hw, -hh), (0.0, -hh), (hw, -hh),
        (-hw, 0.0), (hw, 0.0),
        (-hw, hh), (0.0, hh), (hw, hh),
        (-hw * 0.5, -hh * 0.5), (hw * 0.5, -hh * 0.5),
        (-hw * 0.5, hh * 0.5), (hw * 0.5, hh * 0.5),
    ]

    t_start = 0.5
    earliest_hit: float | None = None
    blocking_part: str | None = None
    hit_point: tuple[float, float, float] | None = None

    for ou, ov in offsets:
        ray_o = _add(world_pos, _add(_scale_v(world_u, ou), _scale_v(world_v, ov)))
        for part in printed_parts:
            t = _ray_hits_mesh(ray_o, world_ax, part["tris_np"], t_start, corridor_mm)
            if t is not None and (earliest_hit is None or t < earliest_hit):
                earliest_hit = t
                blocking_part = part["name"]
                hit_point = _add(ray_o, _scale_v(world_ax, t))

    if earliest_hit is not None:
        return {
            "status": "FAIL",
            "measured_mm": round(earliest_hit, 3),
            "required_mm": round(corridor_mm, 2),
            "corridor_size_mm": [round(w, 2), round(h, 2), round(corridor_mm, 2)],
            "blocking_part": blocking_part,
            "hit_xyz_mm": [round(v, 2) for v in hit_point] if hit_point else None,
            "world_port_xyz_mm": [round(v, 2) for v in world_pos],
            "world_axis": [round(v, 3) for v in world_ax],
            "detail": (
                f"Port '{port['id']}' ({w:.1f}x{h:.1f}mm plug corridor) blocked by "
                f"'{blocking_part}' at {earliest_hit:.2f} mm (requires >= {corridor_mm:.1f} mm clear)"
            ),
        }
    return {
        "status": "PASS",
        "measured_mm": round(corridor_mm, 2),
        "required_mm": round(corridor_mm, 2),
        "corridor_size_mm": [round(w, 2), round(h, 2), round(corridor_mm, 2)],
        "world_port_xyz_mm": [round(v, 2) for v in world_pos],
        "world_axis": [round(v, 3) for v in world_ax],
        "detail": f"Port '{port['id']}' ({w:.1f}x{h:.1f}mm x {corridor_mm:.1f}mm corridor) unobstructed",
    }


def _check_insertion_sweep(
    cots_tris: list[tuple[tuple[float, float, float], ...]],
    insert_dir: tuple[float, float, float],
    printed_parts: list[dict[str, Any]],
) -> dict[str, Any]:
    """Sweep COTS surface sample points outward along +insert_dir to detect undercuts."""
    d = _norm(insert_dir)
    if not printed_parts:
        return {
            "status": "PASS",
            "measured_mm": None,
            "required_mm": 0.0,
            "detail": "No prior printed parts constrain insertion path",
        }

    # Global max extent along +d across all relevant printed parts
    max_proj = -float("inf")
    min_proj = float("inf")
    for part in printed_parts:
        mn, mx = part["mn"], part["mx"]
        for x in (mn[0], mx[0]):
            for y in (mn[1], mx[1]):
                for z in (mn[2], mx[2]):
                    proj = _dot((x, y, z), d)
                    max_proj = max(max_proj, proj)
                    min_proj = min(min_proj, proj)
    sweep_max = max(20.0, (max_proj - min_proj) + 10.0)

    # Sample unique COTS vertices (grid-quantized to 0.5mm to keep fast & thorough, up to 450 pts)
    seen_cells: set[tuple[int, int, int]] = set()
    sample_pts: list[tuple[float, float, float]] = []
    for tri in cots_tris:
        for p in tri:
            key = (int(round(p[0] * 2.0)), int(round(p[1] * 2.0)), int(round(p[2] * 2.0)))
            if key not in seen_cells:
                seen_cells.add(key)
                sample_pts.append(p)
    if len(sample_pts) > 450:
        stride = len(sample_pts) / 450.0
        sample_pts = [sample_pts[int(i * stride)] for i in range(450)]

    earliest_hit: float | None = None
    blocking_part: str | None = None
    hit_point: tuple[float, float, float] | None = None

    for p in sample_pts:
        for part in printed_parts:
            # Skip parts whose AABB is completely behind the point along d
            t = _ray_hits_mesh(p, d, part["tris_np"], 0.25, sweep_max)
            if t is not None and (earliest_hit is None or t < earliest_hit):
                earliest_hit = t
                blocking_part = part["name"]
                hit_point = _add(p, _scale_v(d, t))

    if earliest_hit is not None:
        return {
            "status": "FAIL",
            "measured_mm": round(earliest_hit, 3),
            "required_mm": round(sweep_max, 2),
            "blocking_part": blocking_part,
            "hit_xyz_mm": [round(v, 2) for v in hit_point] if hit_point else None,
            "insert_dir": [round(v, 3) for v in d],
            "detail": (
                f"Insertion undercut along {[round(v, 2) for v in d]}: blocked by "
                f"'{blocking_part}' at {earliest_hit:.2f} mm above seated module"
            ),
        }

    return {
        "status": "PASS",
        "measured_mm": round(sweep_max, 2),
        "required_mm": 0.0,
        "insert_dir": [round(v, 3) for v in d],
        "detail": f"Insertion path along {[round(v, 2) for v in d]} is unobstructed",
    }


# ---------------------------------------------------------------------------
# Primitive Context Volume Meshes (box / cylinder, inset for flush-contact tolerance)
# ---------------------------------------------------------------------------

def _primitive_box_tris(
    center: tuple[float, float, float],
    size: tuple[float, float, float],
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    inset: float = 0.4,
) -> list[tuple[tuple[float, float, float], ...]]:
    """Build 12 outward triangles for a box shrunk inward by `inset` mm per face."""
    hx = max(0.05, size[0] * 0.5 - min(inset, size[0] * 0.25))
    hy = max(0.05, size[1] * 0.5 - min(inset, size[1] * 0.25))
    hz = max(0.05, size[2] * 0.5 - min(inset, size[2] * 0.25))
    local_v = [
        (-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
        (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz),
    ]
    rot_m = _rot_matrix_deg(rotation_deg)
    v = [_add(_mat_vec(rot_m, p), center) for p in local_v]
    faces = [
        (0, 2, 1), (0, 3, 2),
        (4, 5, 6), (4, 6, 7),
        (0, 1, 5), (0, 5, 4),
        (2, 3, 7), (2, 7, 6),
        (0, 4, 7), (0, 7, 3),
        (1, 2, 6), (1, 6, 5),
    ]
    return [(v[a], v[b], v[c]) for a, b, c in faces]


def _primitive_cylinder_tris(
    center: tuple[float, float, float],
    diameter: float,
    height: float,
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    inset: float = 0.4,
    segments: int = 16,
) -> list[tuple[tuple[float, float, float], ...]]:
    """Build outward triangles for a Z-axis cylinder shrunk inward by `inset` mm."""
    r_nom = diameter * 0.5
    r = max(0.05, r_nom - min(inset, r_nom * 0.25))
    hz = max(0.05, height * 0.5 - min(inset, height * 0.25))
    rot_m = _rot_matrix_deg(rotation_deg)

    def _xform(p: tuple[float, float, float]) -> tuple[float, float, float]:
        return _add(_mat_vec(rot_m, p), center)

    bot_c = _xform((0.0, 0.0, -hz))
    top_c = _xform((0.0, 0.0, hz))
    bot_ring = [
        _xform((r * math.cos(2.0 * math.pi * i / segments), r * math.sin(2.0 * math.pi * i / segments), -hz))
        for i in range(segments)
    ]
    top_ring = [
        _xform((r * math.cos(2.0 * math.pi * i / segments), r * math.sin(2.0 * math.pi * i / segments), hz))
        for i in range(segments)
    ]
    tris: list[tuple[tuple[float, float, float], ...]] = []
    for i in range(segments):
        j = (i + 1) % segments
        tris.append((bot_c, bot_ring[j], bot_ring[i]))
        tris.append((top_c, top_ring[i], top_ring[j]))
        tris.append((bot_ring[i], bot_ring[j], top_ring[j]))
        tris.append((bot_ring[i], top_ring[j], top_ring[i]))
    return tris


# ---------------------------------------------------------------------------
# Catalog Real-GLB Matcher (COTS-PRIM-02: suggest calibrated .glb over raw box)
# ---------------------------------------------------------------------------

_CATALOG_MODEL_IDS_CACHE: set[str] | None = None

_SUBPART_EXCLUDE_TOKENS = (
    "shaft", "horn", "collar", "screw", "bolt", "nut", "rod", "pin",
    "轴", "舵盘", "螺钉", "螺丝", "螺母", "销", "垫片",
)

_CATALOG_ALIAS_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("mg90s",), "servo-mg90s"),
    (("sg90",), "servo-sg90"),
    (("mg996r",), "servo-mg996r"),
    (("28byj48",), "stepper-28byj48"),
    (("28byj",), "stepper-28byj48"),
    (("n20", "motor"), "motor-n20-gear"),
    (("n20", "电机"), "motor-n20-gear"),
    (("xiao", "esp32c3"), "xiao-esp32c3"),
    (("xiao", "esp32-c3"), "xiao-esp32c3"),
    (("xiao", "esp32s3"), "xiao-esp32s3"),
    (("xiao", "esp32-s3"), "xiao-esp32s3"),
    (("xiao", "esp32c6"), "xiao-esp32c6"),
    (("xiao", "esp32-c6"), "xiao-esp32c6"),
    (("xiao", "rp2040"), "xiao-rp2040"),
    (("xiao", "nrf52840"), "xiao-nrf52840"),
    (("608zz",), "bearing-608zz"),
    (("ina219",), "ina219-current-sensor"),
    (("drv8833",), "driver-drv8833"),
    (("mp1584",), "buck-mp1584"),
    (("ec11",), "rotary-encoder-ec11"),
    (("ssd1306",), "oled-ssd1306-096"),
    (("kw12",), "limit-switch-kw12"),
    (("18650", "holder"), "battery-holder-18650"),
    (("18650", "电池"), "battery-holder-18650"),
    (("6x6", "tact"), "tact-switch-6x6"),
    (("6x6", "switch"), "tact-switch-6x6"),
    (("6x6", "开关"), "tact-switch-6x6"),
    (("6x6", "轻触"), "tact-switch-6x6"),
    (("ws2812", "strip"), "ws2812b-3led-strip"),
    (("ws2812", "3led"), "ws2812b-3led-strip"),
)


def _load_catalog_model_ids() -> set[str]:
    global _CATALOG_MODEL_IDS_CACHE
    if _CATALOG_MODEL_IDS_CACHE is not None:
        return _CATALOG_MODEL_IDS_CACHE
    mpath = REPO_ROOT / "catalog" / "models" / "manifest.json"
    ids: set[str] = set()
    if mpath.is_file():
        try:
            data = json.loads(mpath.read_text(encoding="utf-8"))
            for item in data.get("models") or []:
                if isinstance(item, dict) and item.get("id"):
                    ids.add(str(item["id"]).lower())
        except Exception:
            pass
    _CATALOG_MODEL_IDS_CACHE = ids
    return ids


def match_catalog_glb_for_primitive(name: str) -> str | None:
    """Return a matching calibrated catalog .glb slug if `name` refers to a known COTS module."""
    low = name.lower().replace("×", "x").strip()
    if not low:
        return None
    if any(tok in low for tok in _SUBPART_EXCLUDE_TOKENS):
        return None
    catalog_ids = _load_catalog_model_ids()
    if not catalog_ids:
        return None
    slug = re.sub(r"[^a-z0-9]+", "-", low).strip("-")
    if slug in catalog_ids:
        return slug
    compact = re.sub(r"[\s_]+", "", low)
    for tokens, model_id in _CATALOG_ALIAS_RULES:
        if model_id not in catalog_ids:
            continue
        if all((t in low or t in compact) for t in tokens):
            return model_id
    return None


# ---------------------------------------------------------------------------
# Main Gate Runner
# ---------------------------------------------------------------------------

def run_gate(
    manifest_path: Path,
    min_clearance: float = 0.3,
    default_insert_dir: tuple[float, float, float] = (0.0, 0.0, 1.0),
    primitive_penetration_tol: float = 0.4,
) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    base_dir = manifest_path.parent
    project_name = str(manifest.get("title") or manifest.get("case_id") or manifest_path.stem)

    # 1. Load printed STL parts
    printed_parts: list[dict[str, Any]] = []
    for idx, p in enumerate(manifest.get("parts") or []):
        stl_rel = p.get("stl")
        if not stl_rel:
            continue
        cat = str(p.get("category") or "printed").lower()
        if cat in {"reference", "pcb_ref", "context"}:
            continue
        stl_path = (base_dir / stl_rel).resolve()
        if not stl_path.is_file():
            raise FileNotFoundError(f"Printed STL not found: {stl_path}")
        tris = load_stl_triangles(stl_path)
        if not tris:
            continue
        mn, mx = _tris_bbox(tris)
        tris_np = np.asarray(tris, dtype=np.float64) if HAS_NUMPY else tris
        printed_parts.append(
            {
                "id": str(p.get("id") or f"part_{idx}"),
                "name": str(p.get("name") or p.get("id") or stl_path.stem),
                "step": p.get("step"),
                "tris": tris,
                "tris_np": tris_np,
                "mn": mn,
                "mx": mx,
            }
        )

    # 2. Identify COTS 3D models & primitive box/cylinder placeholders in context_volumes
    all_vols = [cv for cv in (manifest.get("context_volumes") or []) if isinstance(cv, dict)]
    cots_vols = [
        cv
        for cv in all_vols
        if str(cv.get("shape") or "").lower() == "cots_model" or cv.get("model") or cv.get("glb")
    ]
    prim_vols = [
        cv
        for cv in all_vols
        if cv not in cots_vols
        and str(cv.get("shape") or "").lower() in {"box", "cylinder"}
        and cv.get("check_clearance", True) is not False
    ]

    checks: list[dict[str, Any]] = []

    if not cots_vols and not prim_vols:
        checks.append(
            {
                "id": "COTS-INFO-01",
                "target": project_name,
                "status": "PASS",
                "measured_mm": None,
                "required_mm": None,
                "detail": "No cots_model or primitive context_volumes declared (0 volumes checked).",
            }
        )
    elif not printed_parts:
        checks.append(
            {
                "id": "COTS-INFO-01",
                "target": project_name,
                "status": "PASS",
                "measured_mm": None,
                "required_mm": None,
                "detail": "No printed STL parts declared in manifest (0 enclosure intersections checked).",
            }
        )
    else:
        placed_cots: list[dict[str, Any]] = []
        for vol in cots_vols:
            vname = str(vol.get("name") or vol.get("model") or vol.get("glb") or "cots_module")
            model_ref = str(vol.get("glb") or vol.get("model") or "")
            glb_path = resolve_model_glb(model_ref, base_dir=base_dir, repo_root=REPO_ROOT)
            if not glb_path or not glb_path.is_file():
                checks.append(
                    {
                        "id": "COTS-LOAD-01",
                        "target": vname,
                        "status": "FAIL",
                        "measured_mm": None,
                        "required_mm": None,
                        "detail": f"Unable to resolve COTS 3D GLB model: '{model_ref}'",
                    }
                )
                continue

            pos_raw = vol.get("position") or vol.get("center") or [0.0, 0.0, 0.0]
            rot_raw = vol.get("rotation_deg") or [0.0, 0.0, 0.0]
            pos = (float(pos_raw[0]), float(pos_raw[1]), float(pos_raw[2]))
            rot = (float(rot_raw[0]), float(rot_raw[1]), float(rot_raw[2]))
            scale = float(vol.get("scale", 1.0))

            submeshes = parse_glb_to_zup_submeshes(
                glb_path,
                position=pos,
                rotation_deg=rot,
                scale=scale,
                yup_to_zup=bool(vol.get("yup_to_zup", True)),
            )
            cots_tris = [tri for sm in submeshes for tri in sm["tris"]]
            if not cots_tris:
                checks.append(
                    {
                        "id": "COTS-LOAD-01",
                        "target": vname,
                        "status": "FAIL",
                        "measured_mm": None,
                        "required_mm": None,
                        "detail": f"GLB model '{glb_path.name}' contains 0 triangles",
                    }
                )
                continue

            cots_mn, cots_mx = _tris_bbox(cots_tris)
            req_clr = float(vol.get("clearance_mm", min_clearance))
            ignore_ids = {str(x) for x in (vol.get("ignore_parts") or [])}

            # --- Check 1: COTS-COLL-01 (Real-Mesh Collision & Clearance) ---
            worst_dist = float("inf")
            penetrating_part: str | None = None
            tight_part: str | None = None
            witness_xyz: tuple[float, float, float] | None = None

            for part in printed_parts:
                if part["id"] in ignore_ids or part["name"] in ignore_ids:
                    continue
                pen, dist, wpt = _check_mesh_pair_clearance(
                    cots_tris,
                    cots_mn,
                    cots_mx,
                    part["tris"],
                    part["tris_np"],
                    part["mn"],
                    part["mx"],
                    req_clr,
                )
                if pen:
                    penetrating_part = part["name"]
                    worst_dist = 0.0
                    witness_xyz = wpt
                    break
                if dist < worst_dist:
                    worst_dist = dist
                    tight_part = part["name"]
                    witness_xyz = wpt

            if penetrating_part is not None:
                checks.append(
                    {
                        "id": "COTS-COLL-01",
                        "target": vname,
                        "status": "FAIL",
                        "measured_mm": 0.0,
                        "required_mm": round(req_clr, 3),
                        "colliding_part": penetrating_part,
                        "witness_xyz_mm": [round(v, 2) for v in witness_xyz] if witness_xyz else None,
                        "detail": (
                            f"Real-mesh penetration between '{vname}' and printed part "
                            f"'{penetrating_part}' (requires >= {req_clr:.2f} mm clearance)"
                        ),
                    }
                )
            elif worst_dist < req_clr - 1e-6:
                checks.append(
                    {
                        "id": "COTS-COLL-01",
                        "target": vname,
                        "status": "FAIL",
                        "measured_mm": round(worst_dist, 3),
                        "required_mm": round(req_clr, 3),
                        "colliding_part": tight_part,
                        "witness_xyz_mm": [round(v, 2) for v in witness_xyz] if witness_xyz else None,
                        "detail": (
                            f"Insufficient clearance between '{vname}' and '{tight_part}': "
                            f"{worst_dist:.3f} mm < {req_clr:.2f} mm"
                        ),
                    }
                )
            else:
                measured = round(worst_dist, 3) if worst_dist < float("inf") else None
                checks.append(
                    {
                        "id": "COTS-COLL-01",
                        "target": vname,
                        "status": "PASS",
                        "measured_mm": measured,
                        "required_mm": round(req_clr, 3),
                        "detail": (
                            f"No penetration; min clearance = {worst_dist:.3f} mm (>= {req_clr:.2f} mm)"
                            if worst_dist < float("inf")
                            else f"No penetration; clear beyond AABB margin (>= {req_clr:.2f} mm)"
                        ),
                    }
                )

            # --- Check 2: COTS-PORT-01 (Calibrated Port Access Corridor) ---
            meta_path = glb_path.with_suffix(".meta.json")
            meta_dict: dict[str, Any] = {}
            meta_ports: list[dict[str, Any]] = []
            if meta_path.is_file():
                try:
                    meta_dict = json.loads(meta_path.read_text(encoding="utf-8"))
                    meta_ports = meta_dict.get("ports") or []
                except Exception:
                    meta_dict = {}
                    meta_ports = []

            selected_ports = _select_ports_for_check(meta_ports, vol.get("port_checks", True))
            rot_m = _rot_matrix_deg(rot)
            placed_cots.append(
                {
                    "vname": vname,
                    "model_id": str(meta_dict.get("id") or vol.get("model") or glb_path.stem).strip(),
                    "meta": meta_dict,
                    "ports": meta_ports,
                    "pos": pos,
                    "rot_m": rot_m,
                    "scale": scale,
                    "vol": vol,
                }
            )
            active_parts = [
                p for p in printed_parts if p["id"] not in ignore_ids and p["name"] not in ignore_ids
            ]
            for port in selected_ports:
                res = _check_port_corridor(port, pos, rot_m, scale, active_parts)
                checks.append(
                    {
                        "id": "COTS-PORT-01",
                        "target": f"{vname}:{port['id']}",
                        **res,
                    }
                )
                # --- Check 2b: COTS-PORT-02 (External User-Facing Port Deep-Recess Advisory WARN) ---
                pkind = str(port.get("kind") or "").lower()
                pid_low = str(port.get("id") or "").lower()
                is_external_io = (
                    "usb" in pkind or "usb" in pid_low
                    or "tf_slot" in pkind or "microsd" in pkind or "tf_slot" in pid_low or "microsd" in pid_low
                    or "barrel" in pkind or "dc_jack" in pkind or "barrel" in pid_low
                )
                if (
                    res["status"] == "PASS"
                    and is_external_io
                    and port.get("allow_deep_recess") is not True
                    and vol.get("allow_deep_recess") is not True
                    and res.get("world_port_xyz_mm")
                    and res.get("world_axis")
                ):
                    wpos = tuple(float(v) for v in res["world_port_xyz_mm"])
                    wax = tuple(float(v) for v in res["world_axis"])
                    ref_u = (0.0, 1.0, 0.0) if abs(wax[0]) > 0.5 else (1.0, 0.0, 0.0)
                    wu = _norm(_cross(wax, ref_u))
                    wv = _norm(_cross(wax, wu))
                    max_recess_limit = float(port.get("max_recess_mm", vol.get("max_recess_mm", 22.0)))
                    max_recess_found = 0.0
                    recess_part: str | None = None
                    for part in active_parts:
                        mn, mx = part["mn"], part["mx"]
                        corners = [
                            (x, y, z)
                            for x in (mn[0], mx[0])
                            for y in (mn[1], mx[1])
                            for z in (mn[2], mx[2])
                        ]
                        u_vals = [_dot(_sub(c, wpos), wu) for c in corners]
                        v_vals = [_dot(_sub(c, wpos), wv) for c in corners]
                        # Only consider enclosure parts that wrap/surround the port cross-section
                        if max(u_vals) < -25.0 or min(u_vals) > 25.0 or max(v_vals) < -25.0 or min(v_vals) > 25.0:
                            continue
                        a_vals = [_dot(_sub(c, wpos), wax) for c in corners]
                        if max(a_vals) > max_recess_found:
                            max_recess_found = max(a_vals)
                            recess_part = part["name"]
                    if max_recess_found > max_recess_limit + 1e-6:
                        checks.append(
                            {
                                "id": "COTS-PORT-02",
                                "target": f"{vname}:{port['id']}",
                                "status": "WARN",
                                "measured_mm": round(max_recess_found, 2),
                                "required_mm": round(max_recess_limit, 2),
                                "enclosing_part": recess_part,
                                "detail": (
                                    f"External port '{port['id']}' is recessed {max_recess_found:.2f} mm behind "
                                    f"outer face of '{recess_part}' along plug axis (> {max_recess_limit:.1f} mm); "
                                    "verify plug/finger reachability or move module closer to shell wall "
                                    "(set allow_deep_recess=true for intentional internal cable tunnels)."
                                ),
                            }
                        )

            # --- Check 3: COTS-INS-01 (Assembly Insertion-Path Sweep) ---
            ins_spec = vol.get("insert_dir", list(default_insert_dir))
            if ins_spec is not None and ins_spec is not False:
                ins_vec = (float(ins_spec[0]), float(ins_spec[1]), float(ins_spec[2]))
                vol_step = vol.get("step")
                ins_ignore = set(ignore_ids) | {str(x) for x in (vol.get("insert_ignore_parts") or [])}
                ins_parts = []
                for p in printed_parts:
                    if p["id"] in ins_ignore or p["name"] in ins_ignore:
                        continue
                    # Automatically exclude later-step parts (e.g., top lid installed after PCB)
                    if vol_step is not None and p.get("step") is not None and p["step"] > vol_step:
                        continue
                    ins_parts.append(p)
                ins_res = _check_insertion_sweep(cots_tris, ins_vec, ins_parts)
                checks.append(
                    {
                        "id": "COTS-INS-01",
                        "target": vname,
                        **ins_res,
                    }
                )

        # --- Check 3b: COTS-COMPANION-01 & COTS-HARNESS-01 (Multi-Body Single-SKU Enforcement) ---
        placed_by_model: dict[str, list[dict[str, Any]]] = {}
        for pc in placed_cots:
            placed_by_model.setdefault(pc["model_id"], []).append(pc)

        def _world_port_xyz(pc_rec: dict[str, Any], port_name: str) -> tuple[float, float, float]:
            want = port_name.strip().lower()
            for pt in pc_rec["ports"]:
                if not isinstance(pt, dict):
                    continue
                pid = str(pt.get("id") or "").strip().lower()
                aliases = [str(a).strip().lower() for a in (pt.get("aliases") or [])]
                if pid == want or want in aliases:
                    lp = pt.get("pos_mm")
                    if isinstance(lp, list) and len(lp) == 3:
                        s = pc_rec["scale"]
                        return _add(_mat_vec(pc_rec["rot_m"], (float(lp[0]) * s, float(lp[1]) * s, float(lp[2]) * s)), pc_rec["pos"])
            return pc_rec["pos"]

        for pc in placed_cots:
            m_meta = pc["meta"]
            if m_meta.get("assembly_type") != "tethered_multi_part":
                continue
            comp_ids = [str(x).strip() for x in (m_meta.get("companion_parts") or []) if str(x).strip()]
            if not comp_ids:
                continue
            omit_set = {str(x).strip() for x in (pc["vol"].get("omit_companions") or []) if str(x).strip()}
            omit_reason = str(pc["vol"].get("omit_reason") or "").strip()

            for comp_id in comp_ids:
                target_lbl = f"{pc['vname']} -> {comp_id}"
                if comp_id in placed_by_model:
                    checks.append(
                        {
                            "id": "COTS-COMPANION-01",
                            "target": target_lbl,
                            "status": "PASS",
                            "measured_mm": None,
                            "required_mm": None,
                            "detail": f"Companion rigid body '{comp_id}' is placed in context_volumes.",
                        }
                    )
                elif comp_id in omit_set:
                    if omit_reason:
                        checks.append(
                            {
                                "id": "COTS-COMPANION-01",
                                "target": target_lbl,
                                "status": "PASS",
                                "measured_mm": None,
                                "required_mm": None,
                                "detail": f"Companion '{comp_id}' explicitly omitted ({omit_reason}).",
                            }
                        )
                    else:
                        checks.append(
                            {
                                "id": "COTS-COMPANION-01",
                                "target": target_lbl,
                                "status": "FAIL",
                                "measured_mm": None,
                                "required_mm": None,
                                "detail": (
                                    f"Companion '{comp_id}' is listed in omit_companions for '{pc['vname']}' "
                                    "but omit_reason is empty; document why the factory companion board/module is omitted."
                                ),
                            }
                        )
                else:
                    checks.append(
                        {
                            "id": "COTS-COMPANION-01",
                            "target": target_lbl,
                            "status": "FAIL",
                            "measured_mm": None,
                            "required_mm": None,
                            "detail": (
                                f"tethered_multi_part SKU '{pc['model_id']}' requires companion rigid body '{comp_id}' "
                                "to be placed in context_volumes (or explicitly exempted via omit_companions + omit_reason)."
                            ),
                        }
                    )

            for h in (m_meta.get("internal_harnesses") or []):
                if not isinstance(h, dict):
                    continue
                max_len = h.get("max_length_mm", h.get("length_mm"))
                if not isinstance(max_len, (int, float)) or float(max_len) <= 0:
                    continue
                h_from = str(h.get("from") or "").strip()
                h_to = str(h.get("to") or "").strip()
                if not h_from and h.get("from_port"):
                    h_from = f"{pc['model_id']}.{str(h['from_port']).strip()}"
                if not h_to and h.get("to_part"):
                    h_to = f"{str(h['to_part']).strip()}.{str(h.get('to_port') or 'CENTER').strip()}"
                if "." not in h_from or "." not in h_to:
                    continue
                f_mod, f_port = h_from.split(".", 1)
                t_mod, t_port = h_to.split(".", 1)
                if f_mod != pc["model_id"] or t_mod in omit_set or t_mod not in placed_by_model:
                    continue
                p_from = _world_port_xyz(pc, f_port)
                candidates = placed_by_model[t_mod]
                best_dist = float("inf")
                best_comp_name = t_mod
                for cand in candidates:
                    p_to = _world_port_xyz(cand, t_port)
                    d_mm = math.dist(p_from, p_to)
                    if d_mm < best_dist:
                        best_dist = d_mm
                        best_comp_name = cand["vname"]
                req_max = float(max_len)
                h_target = f"{pc['vname']}.{f_port} -> {best_comp_name}.{t_port}"
                if best_dist > req_max + 1e-6:
                    checks.append(
                        {
                            "id": "COTS-HARNESS-01",
                            "target": h_target,
                            "status": "FAIL",
                            "measured_mm": round(best_dist, 2),
                            "required_mm": round(req_max, 2),
                            "detail": (
                                f"Factory internal harness straight-line span {best_dist:.2f} mm exceeds "
                                f"max_length_mm ({req_max:.1f} mm); move '{best_comp_name}' closer to '{pc['vname']}'."
                            ),
                        }
                    )
                else:
                    checks.append(
                        {
                            "id": "COTS-HARNESS-01",
                            "target": h_target,
                            "status": "PASS",
                            "measured_mm": round(best_dist, 2),
                            "required_mm": round(req_max, 2),
                            "detail": (
                                f"Factory internal harness straight-line span {best_dist:.2f} mm <= "
                                f"max_length_mm ({req_max:.1f} mm)."
                            ),
                        }
                    )

        # --- Check 4: COTS-PRIM-01 (Primitive box/cylinder placeholder solid penetration) ---
        for vol in prim_vols:
            vname = str(vol.get("name") or vol.get("shape") or "context_volume")
            shape = str(vol.get("shape") or "").lower()
            center_raw = vol.get("center") or vol.get("position")
            if not isinstance(center_raw, list) or len(center_raw) != 3:
                continue
            center = (float(center_raw[0]), float(center_raw[1]), float(center_raw[2]))
            rot_raw = vol.get("rotation_deg") or [0.0, 0.0, 0.0]
            rot = (float(rot_raw[0]), float(rot_raw[1]), float(rot_raw[2]))
            inset = float(vol.get("penetration_tol_mm", primitive_penetration_tol))
            if shape == "box":
                size_raw = vol.get("size")
                if not isinstance(size_raw, list) or len(size_raw) != 3:
                    continue
                prim_tris = _primitive_box_tris(
                    center,
                    (float(size_raw[0]), float(size_raw[1]), float(size_raw[2])),
                    rot,
                    inset=inset,
                )
            else:
                diam = vol.get("diameter_mm")
                if diam is None and vol.get("radius_mm") is not None:
                    diam = float(vol["radius_mm"]) * 2.0
                height = vol.get("height_mm")
                if diam is None or height is None:
                    continue
                prim_tris = _primitive_cylinder_tris(
                    center,
                    float(diam),
                    float(height),
                    rot,
                    inset=inset,
                )

            prim_mn, prim_mx = _tris_bbox(prim_tris)
            ignore_ids = {str(x) for x in (vol.get("ignore_parts") or [])}
            penetrating_part: str | None = None
            witness_xyz: tuple[float, float, float] | None = None
            for part in printed_parts:
                if part["id"] in ignore_ids or part["name"] in ignore_ids:
                    continue
                pen, _dist, wpt = _check_mesh_pair_clearance(
                    prim_tris,
                    prim_mn,
                    prim_mx,
                    part["tris"],
                    part["tris_np"],
                    part["mn"],
                    part["mx"],
                    0.0,
                )
                if pen:
                    penetrating_part = part["name"]
                    witness_xyz = wpt
                    break

            if penetrating_part is not None:
                checks.append(
                    {
                        "id": "COTS-PRIM-01",
                        "target": vname,
                        "status": "FAIL",
                        "measured_mm": 0.0,
                        "required_mm": round(inset, 3),
                        "colliding_part": penetrating_part,
                        "witness_xyz_mm": [round(v, 2) for v in witness_xyz] if witness_xyz else None,
                        "detail": (
                            f"Primitive {shape} '{vname}' penetrates solid printed part "
                            f"'{penetrating_part}' beyond {inset:.2f} mm flush tolerance"
                        ),
                    }
                )
            else:
                checks.append(
                    {
                        "id": "COTS-PRIM-01",
                        "target": vname,
                        "status": "PASS",
                        "measured_mm": None,
                        "required_mm": round(inset, 3),
                        "detail": (
                            f"Primitive {shape} '{vname}' has no solid penetration "
                            f"(flush tolerance {inset:.2f} mm)"
                        ),
                    }
                )

            # --- Check 5: COTS-PRIM-02 (Non-blocking WARN if calibrated .glb exists) ---
            if vol.get("allow_primitive") is not True:
                suggested = match_catalog_glb_for_primitive(vname)
                if suggested is not None:
                    checks.append(
                        {
                            "id": "COTS-PRIM-02",
                            "target": vname,
                            "status": "WARN",
                            "suggested_model": suggested,
                            "measured_mm": None,
                            "required_mm": None,
                            "detail": (
                                f"Primitive {shape} '{vname}' matches calibrated 3D catalog model "
                                f"'{suggested}'; prefer shape='cots_model', model='{suggested}' "
                                "for real-mesh clearance & port-corridor checks "
                                "(or set allow_primitive=true to opt out)."
                            ),
                        }
                    )

    # --- Check 6: COTS-TOOL-01 (Fastener / Screwdriver / Heat-Set Tool Access Corridor) ---
    tool_items = [t for t in (manifest.get("tool_access") or []) if isinstance(t, dict)]
    if tool_items and printed_parts:
        for titem in tool_items:
            tname = str(titem.get("name") or titem.get("id") or "fastener_access")
            tpos_raw = titem.get("pos") or titem.get("position") or titem.get("point")
            if not isinstance(tpos_raw, list) or len(tpos_raw) != 3:
                continue
            tpos = (float(tpos_raw[0]), float(tpos_raw[1]), float(tpos_raw[2]))
            tax_raw = titem.get("axis") or titem.get("direction") or "+z"
            if isinstance(tax_raw, list) and len(tax_raw) == 3:
                tax = _norm((float(tax_raw[0]), float(tax_raw[1]), float(tax_raw[2])))
            else:
                tax = AXIS_MAP.get(str(tax_raw).lower(), (0.0, 0.0, 1.0))
            tool_d = float(titem.get("tool_d_mm", titem.get("diameter_mm", 6.0)))
            reach_mm = float(titem.get("reach_mm", titem.get("depth_mm", 25.0)))
            t_step = titem.get("step")
            t_ignore = {str(x) for x in (titem.get("ignore_parts") or [])}
            t_parts = [
                p for p in printed_parts
                if p["id"] not in t_ignore and p["name"] not in t_ignore
                and not (t_step is not None and p.get("step") is not None and p["step"] > t_step)
            ]
            ref_u = (0.0, 1.0, 0.0) if abs(tax[0]) > 0.5 else (1.0, 0.0, 0.0)
            tu = _norm(_cross(tax, ref_u))
            tv = _norm(_cross(tax, tu))
            tr = (tool_d * 0.5) * 0.85
            t_offsets = [(0.0, 0.0)] + [
                (tr * math.cos(2.0 * math.pi * k / 8.0), tr * math.sin(2.0 * math.pi * k / 8.0))
                for k in range(8)
            ]
            earliest_hit: float | None = None
            blocking_part: str | None = None
            hit_pt: tuple[float, float, float] | None = None
            for ou, ov in t_offsets:
                ro = _add(tpos, _add(_scale_v(tu, ou), _scale_v(tv, ov)))
                for part in t_parts:
                    t = _ray_hits_mesh(ro, tax, part["tris_np"], 0.5, reach_mm)
                    if t is not None and (earliest_hit is None or t < earliest_hit):
                        earliest_hit = t
                        blocking_part = part["name"]
                        hit_pt = _add(ro, _scale_v(tax, t))
            if earliest_hit is not None:
                checks.append(
                    {
                        "id": "COTS-TOOL-01",
                        "target": tname,
                        "status": "FAIL",
                        "measured_mm": round(earliest_hit, 3),
                        "required_mm": round(reach_mm, 2),
                        "blocking_part": blocking_part,
                        "hit_xyz_mm": [round(v, 2) for v in hit_pt] if hit_pt else None,
                        "detail": (
                            f"Tool access '{tname}' (Ø{tool_d:.1f}mm driver corridor) blocked by "
                            f"'{blocking_part}' at {earliest_hit:.2f} mm (requires >= {reach_mm:.1f} mm clear)"
                        ),
                    }
                )
            else:
                checks.append(
                    {
                        "id": "COTS-TOOL-01",
                        "target": tname,
                        "status": "PASS",
                        "measured_mm": round(reach_mm, 2),
                        "required_mm": round(reach_mm, 2),
                        "detail": f"Tool access '{tname}' (Ø{tool_d:.1f}mm x {reach_mm:.1f}mm corridor) unobstructed",
                    }
                )

    passed = sum(1 for c in checks if c["status"] == "PASS")
    warned = sum(1 for c in checks if c["status"] == "WARN")
    failed = sum(1 for c in checks if c["status"] == "FAIL")
    return {
        "gate": "cots_clearance_gate",
        "project": project_name,
        "manifest": str(manifest_path),
        "overall": "PASS" if failed == 0 else "FAIL",
        "summary": {
            "total": len(checks),
            "passed": passed,
            "warned": warned,
            "failed": failed,
        },
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="COTS 3D real-mesh collision, port corridor & insertion-path gate."
    )
    parser.add_argument("manifest", help="Path to cockpit-manifest.json or standalone COTS gate JSON")
    parser.add_argument(
        "--min-clearance",
        type=float,
        default=0.3,
        help="Minimum required clearance (mm) between COTS .glb mesh and printed STLs (default: 0.3)",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Optional output path for machine-readable JSON report",
    )
    args = parser.parse_args(argv)

    mpath = Path(args.manifest).resolve()
    if not mpath.is_file():
        print(f"ERROR: Manifest not found: {mpath}", file=sys.stderr)
        return 2

    try:
        report = run_gate(mpath, min_clearance=args.min_clearance)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    s = report["summary"]
    print(
        f"[COTS-CLEARANCE-GATE] {report['project']} -> {report['overall']} "
        f"({s['passed']}/{s['total']} PASS, {s['warned']} WARN, {s['failed']} FAIL)"
    )
    for c in report["checks"]:
        mark = c["status"]
        print(f"  [{mark}] {c['id']} ({c['target']}): {c['detail']}")

    return 0 if report["overall"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
