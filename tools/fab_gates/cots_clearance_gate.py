#!/usr/bin/env python3
"""COTS 3D Real-Mesh Clearance, Port Access Corridor & Insertion-Path Hard Gate.

Verifies that every COTS 3D hardware module (`.glb` referenced in `context_volumes`
of `cockpit-manifest.json` or a standalone spec) physically fits inside the printed
STL enclosure without:
  - COTS-COLL-01: Real-mesh penetration or insufficient assembly clearance (< 0.3 mm)
  - COTS-PORT-01: Blocked calibrated external port / plug corridor (e.g. USB-C, Grove)
  - COTS-INS-01:  Assembly insertion-path undercut (fits statically but cannot drop in)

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

    if "usb" in kind or "usb" in pid:
        w, h, length = 11.0, 6.5, 18.0
    elif "grove" in kind or pid.startswith(("d0", "d1", "d2", "d3", "d4", "d5", "d6", "d7", "d8", "d9", "i2c", "uart")):
        w, h, length = 9.5, 6.0, 12.0
    elif "button" in kind or "switch" in kind or "btn" in pid:
        w, h, length = 4.0, 4.0, 8.0
    else:
        w, h, length = 6.0, 6.0, 12.0

    if isinstance(plug, list) and len(plug) == 2:
        w, h = float(plug[0]), float(plug[1])
    if isinstance(corridor, (int, float)):
        length = float(corridor)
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

    ax_key = str(port.get("axis") or "+x").lower()
    local_ax = AXIS_MAP.get(ax_key, (1.0, 0.0, 0.0))
    world_ax = _norm(_mat_vec(rot_m, local_ax))

    pax_key = str(port.get("pin_axis") or "").lower()
    if pax_key in AXIS_MAP:
        local_u = AXIS_MAP[pax_key]
    else:
        # Pick any vector orthogonal to local_ax
        local_u = (0.0, 1.0, 0.0) if abs(local_ax[0]) > 0.5 else (1.0, 0.0, 0.0)
    world_u = _norm(_mat_vec(rot_m, local_u))
    world_v = _norm(_cross(world_ax, world_u))
    # Re-orthogonalize world_u in case of near-collinearity
    world_u = _norm(_cross(world_v, world_ax))

    w, h, corridor_mm = _default_port_corridor(port)
    # Use 85% of nominal plug envelope for ray bundle to avoid grazing chamfer edges
    hw = (w * 0.5) * 0.9
    hh = (h * 0.5) * 0.9
    offsets = [
        (0.0, 0.0),
        (-hw, -hh), (0.0, -hh), (hw, -hh),
        (-hw, 0.0), (hw, 0.0),
        (-hw, hh), (0.0, hh), (hw, hh),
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
            meta_ports: list[dict[str, Any]] = []
            if meta_path.is_file():
                try:
                    meta_ports = json.loads(meta_path.read_text(encoding="utf-8")).get("ports") or []
                except Exception:
                    meta_ports = []

            selected_ports = _select_ports_for_check(meta_ports, vol.get("port_checks", True))
            rot_m = _rot_matrix_deg(rot)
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
