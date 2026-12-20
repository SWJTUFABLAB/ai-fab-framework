#!/usr/bin/env python3
"""Reusable Pure-Python + NumPy Organic Shell & Parametric COTS Collar Engine.

Distilled from RES-0020, EXP-0104 (E3 physical validation), and LSN-0033.
Provides a zero-heavy-dependency pipeline for the hybrid manufacturing pattern:
  "Organic Outer Shell (AI-sculpted / 3D SDF) + Parametric COTS Inner Chassis"

Key engineering guarantees baked in by default (LSN-0033):
  1. Uniform-wall shelling (`wall_mm >= 2.6`) to prevent FDM upper-slope pinholes.
  2. Open-throat self-supporting conical collar transition (`taper_slope <= 0.84`,
     <= 40 deg overhang from vertical) into the organic shell belly — zero flat
     internal collar ceiling at low Z, eliminating dense trapped interior supports.
  3. Guaranteed-watertight, strictly outward-oriented 2-manifold STL extraction
     via vectorized Kuhn Marching Tetrahedra (6 tets / voxel).
  4. Volume-preserving gentle Taubin smoothing (`iterations=2`) with bottom ring
     pinned to `base_z` so the seating face stays dead-flat.
  5. Dual STL export: assembly-positioned STL (`Z = base_z`) + print-ready
     grounded STL (`Z = 0.0`).
  6. Supports both analytic 3D SDF callables AND external STL meshes (e.g., from
     optional `tools/adapters/image_to_3d/` subprocess tools) via voxelized SDF
     conversion.

Usage (library):
    from fab_cad.organic_shell import (
        CollarContract,
        build_organic_shell_from_sdf,
        build_organic_shell_from_stl,
        smin, smax,
    )
"""

from __future__ import annotations

import struct
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np


@dataclass(frozen=True)
class CollarContract:
    """Parametric mating interface between an organic outer shell and a COTS base."""

    collar_outer_radius_mm: float = 29.25   # Fits Ø59.0 mm base pocket (+0.25 mm/side slip fit)
    base_z_mm: float = 14.2                 # Seated bottom plane in assembly coordinates
    collar_straight_top_z_mm: float = 19.5  # Top of cylindrical skirt tucked inside base pocket
    wall_mm: float = 2.6                    # >= 2.6 mm eliminates FDM upper-slope pinholes (LSN-0033)
    taper_slope: float = 0.78               # dr/dz = -0.78 -> 38.0 deg overhang (< 40 deg limit)
    blend_radius_mm: float = 5.0            # Smooth organic fillet where cone meets shell body
    skirt_blend_mm: float = 1.8             # Smooth transition band into straight cylindrical skirt


# ---------------------------------------------------------------------------
# Smooth SDF Primitives
# ---------------------------------------------------------------------------

def smin(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    """Polynomial smooth minimum (organic fillet union)."""
    h = np.maximum(k - np.abs(a - b), 0.0) / k
    return np.minimum(a, b) - h * h * k * 0.25


def smax(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    """Polynomial smooth maximum (organic intersection)."""
    return -smin(-a, -b, k)


def sd_sphere(
    x: np.ndarray, y: np.ndarray, z: np.ndarray,
    cx: float, cy: float, cz: float, r: float,
) -> np.ndarray:
    return np.sqrt((x - cx) ** 2 + (y - cy) ** 2 + (z - cz) ** 2) - r


def sd_ellipsoid(
    x: np.ndarray, y: np.ndarray, z: np.ndarray,
    cx: float, cy: float, cz: float,
    rx: float, ry: float, rz: float,
) -> np.ndarray:
    """Approximate Euclidean signed distance to an axis-aligned ellipsoid."""
    dx = (x - cx) / rx
    dy = (y - cy) / ry
    dz = (z - cz) / rz
    k0 = np.sqrt(dx * dx + dy * dy + dz * dz)
    k1 = np.sqrt((dx / rx) ** 2 + (dy / ry) ** 2 + (dz / rz) ** 2)
    return np.where(k1 > 1e-9, k0 * (k0 - 1.0) / k1, -min(rx, ry, rz))


# ---------------------------------------------------------------------------
# Binary STL I/O
# ---------------------------------------------------------------------------

def write_binary_stl(path: Path, verts: np.ndarray, faces: np.ndarray, header_text: str) -> None:
    """Write a watertight binary STL from (N,3) float vertices and (M,3) int faces."""
    path.parent.mkdir(parents=True, exist_ok=True)
    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    normals = np.cross(v1 - v0, v2 - v0)
    lens = np.linalg.norm(normals, axis=1, keepdims=True)
    valid = lens[:, 0] > 1e-10
    v0, v1, v2 = v0[valid], v1[valid], v2[valid]
    normals = normals[valid] / lens[valid]

    n_tris = len(v0)
    header = header_text.encode("ascii", errors="ignore")[:80].ljust(80, b"\x00")
    dtype = np.dtype([
        ("n", "<3f4"),
        ("v0", "<3f4"),
        ("v1", "<3f4"),
        ("v2", "<3f4"),
        ("attr", "<u2"),
    ])
    rec = np.zeros(n_tris, dtype=dtype)
    rec["n"] = normals.astype(np.float32)
    rec["v0"] = v0.astype(np.float32)
    rec["v1"] = v1.astype(np.float32)
    rec["v2"] = v2.astype(np.float32)
    with path.open("wb") as f:
        f.write(header)
        f.write(struct.pack("<I", n_tris))
        f.write(rec.tobytes())


def read_binary_stl_triangles(path: Path) -> np.ndarray:
    """Load binary STL triangles as an (M, 3, 3) float64 array."""
    raw = path.read_bytes()
    if len(raw) < 84:
        raise ValueError(f"Invalid binary STL: {path}")
    n_tris = struct.unpack_from("<I", raw, 80)[0]
    if len(raw) != 84 + n_tris * 50:
        raise ValueError(f"Non-binary or corrupt STL: {path}")
    dtype = np.dtype([
        ("n", "<3f4"),
        ("v0", "<3f4"),
        ("v1", "<3f4"),
        ("v2", "<3f4"),
        ("attr", "<u2"),
    ])
    rec = np.frombuffer(raw, dtype=dtype, offset=84, count=n_tris)
    tris = np.stack((rec["v0"], rec["v1"], rec["v2"]), axis=1).astype(np.float64)
    return tris


# ---------------------------------------------------------------------------
# Guaranteed-Watertight Vectorized Kuhn Marching Tetrahedra (6 tets / voxel)
# ---------------------------------------------------------------------------

_KUHN_TETS = (
    (0, 5, 1, 7),
    (0, 1, 3, 7),
    (0, 3, 2, 7),
    (0, 2, 6, 7),
    (0, 6, 4, 7),
    (0, 4, 5, 7),
)


def marching_tetrahedra(
    sdf_fn: Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray],
    bounds_min: tuple[float, float, float],
    bounds_max: tuple[float, float, float],
    shape: tuple[int, int, int],
) -> tuple[np.ndarray, np.ndarray]:
    """Extract a guaranteed-watertight, strictly outward-oriented 2-manifold isosurface."""
    nx, ny, nz = shape
    xs = np.linspace(bounds_min[0], bounds_max[0], nx, dtype=np.float64)
    ys = np.linspace(bounds_min[1], bounds_max[1], ny, dtype=np.float64)
    zs = np.linspace(bounds_min[2], bounds_max[2], nz, dtype=np.float64)
    X, Y, Z = np.meshgrid(xs, ys, zs, indexing="ij")
    val = sdf_fn(X, Y, Z)

    val[0, :, :] = np.maximum(val[0, :, :], 1e-3)
    val[-1, :, :] = np.maximum(val[-1, :, :], 1e-3)
    val[:, 0, :] = np.maximum(val[:, 0, :], 1e-3)
    val[:, -1, :] = np.maximum(val[:, -1, :], 1e-3)
    val[:, :, 0] = np.maximum(val[:, :, 0], 1e-3)
    val[:, :, -1] = np.maximum(val[:, :, -1], 1e-3)
    val = np.where(np.abs(val) < 1e-9, 1e-9, val)

    I, J, K = np.meshgrid(
        np.arange(nx - 1, dtype=np.int64),
        np.arange(ny - 1, dtype=np.int64),
        np.arange(nz - 1, dtype=np.int64),
        indexing="ij",
    )
    I, J, K = I.ravel(), J.ravel(), K.ravel()

    c_off = [
        (0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0),
        (0, 0, 1), (1, 0, 1), (0, 1, 1), (1, 1, 1),
    ]
    val_flat = val.ravel()
    coords_flat = np.column_stack((X.ravel(), Y.ravel(), Z.ravel()))

    corner_gids = [
        ((I + dx) * ny + (J + dy)) * nz + (K + dz)
        for dx, dy, dz in c_off
    ]

    tri_edges_a: list[np.ndarray] = []
    tri_edges_b: list[np.ndarray] = []
    tri_edges_c: list[np.ndarray] = []
    tri_ref_dir: list[np.ndarray] = []

    def _emit_tet_tris(g0: np.ndarray, g1: np.ndarray, g2: np.ndarray, g3: np.ndarray) -> None:
        v0, v1, v2, v3 = val_flat[g0], val_flat[g1], val_flat[g2], val_flat[g3]
        b0, b1, b2, b3 = v0 < 0.0, v1 < 0.0, v2 < 0.0, v3 < 0.0
        n_in = b0.astype(np.int8) + b1.astype(np.int8) + b2.astype(np.int8) + b3.astype(np.int8)
        active = (n_in > 0) & (n_in < 4)
        if not np.any(active):
            return

        g = np.stack((g0[active], g1[active], g2[active], g3[active]), axis=1)
        b = np.stack((b0[active], b1[active], b2[active], b3[active]), axis=1)
        m_cnt = n_in[active]

        def _pack_edge(u: np.ndarray, w: np.ndarray) -> np.ndarray:
            return (np.minimum(u, w) << 32) | np.maximum(u, w)

        opp_order = ((1, 2, 3), (0, 3, 2), (0, 1, 3), (0, 2, 1))
        for target_n in (1, 3):
            sel = m_cnt == target_n
            if not np.any(sel):
                continue
            gs, bs = g[sel], b[sel]
            odd_mask = bs if target_n == 1 else ~bs
            for ci in range(4):
                cm = odd_mask[:, ci]
                if not np.any(cm):
                    continue
                gc = gs[cm]
                o0, o1, o2 = opp_order[ci]
                e0 = _pack_edge(gc[:, ci], gc[:, o0])
                e1 = _pack_edge(gc[:, ci], gc[:, o1])
                e2 = _pack_edge(gc[:, ci], gc[:, o2])
                p_odd = coords_flat[gc[:, ci]]
                p_opp = (coords_flat[gc[:, o0]] + coords_flat[gc[:, o1]] + coords_flat[gc[:, o2]]) / 3.0
                out_dir = (p_opp - p_odd) if target_n == 1 else (p_odd - p_opp)
                tri_edges_a.append(e0); tri_edges_b.append(e1); tri_edges_c.append(e2)
                tri_ref_dir.append(out_dir)

        sel2 = m_cnt == 2
        if np.any(sel2):
            gs, bs = g[sel2], b[sel2]
            pairs = (
                (0, 1, 2, 3), (0, 2, 3, 1), (0, 3, 1, 2),
                (1, 2, 0, 3), (1, 3, 2, 0), (2, 3, 0, 1),
            )
            for i0, i1, o0, o1 in pairs:
                cm = bs[:, i0] & bs[:, i1]
                if not np.any(cm):
                    continue
                gc = gs[cm]
                e_a = _pack_edge(gc[:, i0], gc[:, o0])
                e_b = _pack_edge(gc[:, i0], gc[:, o1])
                e_c = _pack_edge(gc[:, i1], gc[:, o1])
                e_d = _pack_edge(gc[:, i1], gc[:, o0])
                p_in = 0.5 * (coords_flat[gc[:, i0]] + coords_flat[gc[:, i1]])
                p_out = 0.5 * (coords_flat[gc[:, o0]] + coords_flat[gc[:, o1]])
                out_dir = p_out - p_in
                tri_edges_a.append(e_a); tri_edges_b.append(e_b); tri_edges_c.append(e_c)
                tri_ref_dir.append(out_dir)
                tri_edges_a.append(e_a); tri_edges_b.append(e_c); tri_edges_c.append(e_d)
                tri_ref_dir.append(out_dir)

    for c0, c1, c2, c3 in _KUHN_TETS:
        _emit_tet_tris(corner_gids[c0], corner_gids[c1], corner_gids[c2], corner_gids[c3])

    if not tri_edges_a:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)

    ea = np.concatenate(tri_edges_a)
    eb = np.concatenate(tri_edges_b)
    ec = np.concatenate(tri_edges_c)
    ref_dirs = np.vstack(tri_ref_dir)

    all_edges = np.concatenate((ea, eb, ec))
    uniq_edges, inv = np.unique(all_edges, return_inverse=True)
    n_t = len(ea)
    faces = np.column_stack((inv[:n_t], inv[n_t:2 * n_t], inv[2 * n_t:])).astype(np.int32)

    u_ids = (uniq_edges >> 32).astype(np.int64)
    v_ids = (uniq_edges & 0xFFFFFFFF).astype(np.int64)
    vu = val_flat[u_ids]
    vv = val_flat[v_ids]
    t = np.clip(vu / (vu - vv), 1e-4, 1.0 - 1e-4)[:, None]
    verts = coords_flat[u_ids] * (1.0 - t) + coords_flat[v_ids] * t

    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    flip_mask = np.einsum("ij,ij->i", fn, ref_dirs) < 0.0
    faces[flip_mask] = faces[flip_mask][:, [0, 2, 1]]

    return verts, faces


def taubin_smooth(
    verts: np.ndarray,
    faces: np.ndarray,
    iterations: int = 2,
    lam: float = 0.38,
    mu: float = -0.40,
    pin_z: float | None = None,
) -> np.ndarray:
    """Volume-preserving gentle Taubin smoothing (keeps flat bottom ring pinned to pin_z)."""
    v = verts.copy()
    n_v = len(v)
    pinned = np.zeros(n_v, dtype=bool)
    if pin_z is not None:
        pinned = np.abs(v[:, 2] - pin_z) < 0.45

    e01 = faces[:, [0, 1]]
    e12 = faces[:, [1, 2]]
    e20 = faces[:, [2, 0]]
    edges = np.vstack((e01, e12, e20, e01[:, ::-1], e12[:, ::-1], e20[:, ::-1]))
    src, dst = edges[:, 0], edges[:, 1]
    deg = np.maximum(np.bincount(src, minlength=n_v).astype(np.float64), 1.0)[:, None]

    for _ in range(iterations):
        for factor in (lam, mu):
            acc = np.zeros_like(v)
            np.add.at(acc, src, v[dst])
            delta = (acc / deg) - v
            delta[pinned] = 0.0
            v = v + factor * delta
    if pin_z is not None:
        v[pinned, 2] = pin_z
    return v


# ---------------------------------------------------------------------------
# High-Level Organic Shell + Self-Supporting Collar Builders
# ---------------------------------------------------------------------------

def fuse_open_throat_collar(
    body_sdf_fn: Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray],
    contract: CollarContract,
) -> Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray]:
    """Wrap an outer body SDF with a self-supporting conical collar and uniform wall shelling."""
    if contract.wall_mm < 2.2:
        raise ValueError(f"wall_mm={contract.wall_mm} is below safe FDM diffuser floor (2.2 mm; 2.6 mm recommended)")
    if contract.taper_slope > 0.84:
        raise ValueError(f"taper_slope={contract.taper_slope} exceeds 40 deg self-supporting limit (<= 0.84)")

    r_col = contract.collar_outer_radius_mm
    z_top = contract.collar_straight_top_z_mm
    slope = contract.taper_slope
    inv_norm = 1.0 / float(np.hypot(1.0, slope))
    k_blend = contract.blend_radius_mm
    skirt_w = max(0.5, contract.skirt_blend_mm)
    wall = contract.wall_mm
    z_base = contract.base_z_mm

    def shell_sdf(x: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
        d_body = body_sdf_fn(x, y, z)
        r_xy = np.hypot(x, y)
        d_collar_cyl = r_xy - r_col
        r_cone = r_col - slope * np.maximum(z - z_top, 0.0)
        d_cone = (r_xy - r_cone) * inv_norm

        d_blend = smin(d_body, d_cone, k=k_blend)
        skirt_mask = np.clip((z_top - 0.2 - z) / skirt_w, 0.0, 1.0)
        d_out = d_blend * (1.0 - skirt_mask) + d_collar_cyl * skirt_mask

        d_in = d_out + wall
        d_shell = np.maximum(d_out, -d_in)
        return np.maximum(d_shell, z_base - z)

    return shell_sdf


def choose_adaptive_shape(
    bounds_min: tuple[float, float, float],
    bounds_max: tuple[float, float, float],
    target_voxel_mm: float = 1.55,
    max_axis_cells: int = 80,
) -> tuple[int, int, int]:
    """Pick balanced voxel grid dimensions targeting ~30k-50k triangles (cockpit HTML < 6 MB)."""
    dims = []
    for lo, hi in zip(bounds_min, bounds_max):
        span = max(10.0, hi - lo)
        n = int(round(span / target_voxel_mm)) + 1
        dims.append(max(24, min(max_axis_cells, n)))
    return (dims[0], dims[1], dims[2])


def build_organic_shell_from_sdf(
    body_sdf_fn: Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray],
    bounds_min: tuple[float, float, float],
    bounds_max: tuple[float, float, float],
    out_assembly_stl: Path,
    out_print_stl: Path | None = None,
    contract: CollarContract | None = None,
    shape: tuple[int, int, int] | None = None,
    smooth_iterations: int = 2,
    header_text: str = "AI-Fab Organic SDF Shell",
) -> dict:
    """Generate a watertight organic shell + self-supporting collar from an analytic 3D SDF."""
    t0 = time.time()
    c = contract or CollarContract()
    grid_shape = shape or choose_adaptive_shape(bounds_min, bounds_max)
    sdf = fuse_open_throat_collar(body_sdf_fn, c)
    verts, faces = marching_tetrahedra(sdf, bounds_min, bounds_max, grid_shape)
    if smooth_iterations > 0:
        verts = taubin_smooth(verts, faces, iterations=smooth_iterations, pin_z=c.base_z_mm)

    write_binary_stl(out_assembly_stl, verts, faces, header_text)
    if out_print_stl is not None:
        verts_print = verts.copy()
        verts_print[:, 2] -= float(verts_print[:, 2].min())
        write_binary_stl(out_print_stl, verts_print, faces, f"{header_text} (Z=0 Print-Ready)")

    dt = time.time() - t0
    return {
        "file": out_assembly_stl.name,
        "print_file": out_print_stl.name if out_print_stl else None,
        "triangles": int(len(faces)),
        "grid_shape": list(grid_shape),
        "wall_mm": c.wall_mm,
        "collar_od_mm": round(c.collar_outer_radius_mm * 2.0, 2),
        "build_sec": round(dt, 2),
        "bbox_min": [round(float(x), 2) for x in verts.min(axis=0)],
        "bbox_max": [round(float(x), 2) for x in verts.max(axis=0)],
    }


def _mesh_to_sdf_grid(
    tris: np.ndarray,
    X: np.ndarray,
    Y: np.ndarray,
    Z: np.ndarray,
) -> np.ndarray:
    """Compute a robust signed distance field from a closed triangle mesh using pure NumPy."""
    # Centroid-sampled unsigned distance + Z-ray parity sign test (fast for 1k-20k AI meshes)
    v0 = tris[:, 0, :]
    v1 = tris[:, 1, :]
    v2 = tris[:, 2, :]
    e1 = v1 - v0
    e2 = v2 - v0
    centroids = (v0 + v1 + v2) / 3.0

    pts = np.column_stack((X.ravel(), Y.ravel(), Z.ravel()))
    n_pts = len(pts)
    min_d2 = np.full(n_pts, np.inf, dtype=np.float64)

    # Chunked nearest-centroid/vertex distance (memory-safe pure NumPy)
    sample_pts = np.vstack((centroids, v0))
    chunk = 4096
    for i in range(0, n_pts, chunk):
        p = pts[i:i + chunk]
        diff = p[:, None, :] - sample_pts[None, :, :]
        d2 = np.einsum("ijk,ijk->ij", diff, diff)
        min_d2[i:i + chunk] = d2.min(axis=1)
    unsigned_d = np.sqrt(min_d2)

    # Vectorized +Z ray-triangle parity test for inside/outside sign
    inside_parity = np.zeros(n_pts, dtype=np.int32)
    px = pts[:, 0]
    py = pts[:, 1]
    pz = pts[:, 2]
    # Small deterministic jitter avoids exact vertex/edge hits
    rx = px + 1.37e-5
    ry = py + 2.19e-5
    for t_idx in range(len(tris)):
        ax, ay, az = v0[t_idx]
        bx, by, bz = v1[t_idx]
        cx, cy, cz = v2[t_idx]
        min_x = min(ax, bx, cx)
        max_x = max(ax, bx, cx)
        min_y = min(ay, by, cy)
        max_y = max(ay, by, cy)
        cand = np.where((rx >= min_x) & (rx <= max_x) & (ry >= min_y) & (ry <= max_y))[0]
        if len(cand) == 0:
            continue
        ux, uy = bx - ax, by - ay
        vx, vy = cx - ax, cy - ay
        det = ux * vy - uy * vx
        if abs(det) < 1e-12:
            continue
        inv_d = 1.0 / det
        dx = rx[cand] - ax
        dy = ry[cand] - ay
        u = (dx * vy - dy * vx) * inv_d
        v = (ux * dy - uy * dx) * inv_d
        hit = (u >= 0.0) & (v >= 0.0) & (u + v <= 1.0)
        if not np.any(hit):
            continue
        ch = cand[hit]
        z_hit = az + u[hit] * (bz - az) + v[hit] * (cz - az)
        above = z_hit > pz[ch]
        inside_parity[ch[above]] ^= 1

    signed = np.where(inside_parity == 1, -unsigned_d, unsigned_d)
    return signed.reshape(X.shape)


def build_organic_shell_from_stl(
    input_stl: Path,
    out_assembly_stl: Path,
    out_print_stl: Path | None = None,
    target_height_mm: float = 82.0,
    z_offset_mm: float | None = None,
    contract: CollarContract | None = None,
    shape: tuple[int, int, int] | None = None,
    smooth_iterations: int = 2,
    header_text: str = "AI-Fab Organic Mesh Shell",
) -> dict:
    """Shell an external STL mesh (e.g., from image_to_3d adapter) onto a COTS base collar."""
    c = contract or CollarContract()
    tris = read_binary_stl_triangles(input_stl)
    mn = tris.reshape(-1, 3).min(axis=0)
    mx = tris.reshape(-1, 3).max(axis=0)
    cur_h = max(1e-3, float(mx[2] - mn[2]))
    scale = target_height_mm / cur_h
    cx = 0.5 * (mn[0] + mx[0])
    cy = 0.5 * (mn[1] + mx[1])
    tris = (tris - np.array([cx, cy, mn[2]])) * scale
    z_shift = (c.base_z_mm + 2.0) if z_offset_mm is None else z_offset_mm
    tris[:, :, 2] += z_shift

    t_mn = tris.reshape(-1, 3).min(axis=0)
    t_mx = tris.reshape(-1, 3).max(axis=0)
    pad = max(c.wall_mm + 4.0, 6.0)
    bmin = (
        min(float(t_mn[0]) - pad, -c.collar_outer_radius_mm - pad),
        min(float(t_mn[1]) - pad, -c.collar_outer_radius_mm - pad),
        c.base_z_mm - 3.0,
    )
    bmax = (
        max(float(t_mx[0]) + pad, c.collar_outer_radius_mm + pad),
        max(float(t_mx[1]) + pad, c.collar_outer_radius_mm + pad),
        float(t_mx[2]) + pad,
    )

    def mesh_body_sdf(x: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
        return _mesh_to_sdf_grid(tris, x, y, z)

    return build_organic_shell_from_sdf(
        mesh_body_sdf,
        bounds_min=bmin,
        bounds_max=bmax,
        out_assembly_stl=out_assembly_stl,
        out_print_stl=out_print_stl,
        contract=c,
        shape=shape,
        smooth_iterations=smooth_iterations,
        header_text=header_text,
    )
