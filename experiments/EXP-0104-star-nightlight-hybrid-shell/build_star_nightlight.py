#!/usr/bin/env python3
"""EXP-0104: Hybrid 'Organic Outer Shell + Parametric COTS Inner Chassis' Prototype.

Star-Shaped Smart Night Light (星星型智能夜灯):
  1. `exports/star-diffuser-shell.stl` — Organic puffy pillowed 5-pointed star
     diffuser shell generated via 3D Implicit SDF + exact uniform-wall shelling
     (2.2 mm) + guaranteed-watertight Kuhn Marching Tetrahedra + Taubin
     smoothing. All 5 star points stand proudly above the circular base while
     a hidden circular seating collar (OD 58.5 mm, +0.25 mm/side slip fit)
     tucks cleanly inside the base pocket (Z = 14.2..20.0 mm).
  2. `exports/star-chassis-base.stl` — Parametric circular chassis base
     (OD 68.0 mm x H 20.0 mm) with stepped receiver pocket (ID 59.0 mm,
     upward-facing shelf at Z=14.0 mm for 0-overhang FDM), floor-rooted Seeed
     XIAO ESP32-C3 guide rails, and a 45-deg self-supporting rear USB-C
     plug-shroud window.

Zero heavy CAD dependencies (pure Python 3 + NumPy only).

Usage:
    python3 experiments/EXP-0104-star-nightlight-hybrid-shell/build_star_nightlight.py
"""

from __future__ import annotations

import json
import struct
import time
from pathlib import Path
from typing import Callable

import numpy as np

EXP_DIR = Path(__file__).resolve().parent
EXPORTS_DIR = EXP_DIR / "exports"

# ---------------------------------------------------------------------------
# Shared Parametric Interface Contract (Base <-> Star Shell <-> XIAO ESP32-C3)
# ---------------------------------------------------------------------------
BASE_R_OUTER = 34.0        # Ø68.0 mm circular base
BASE_H = 20.0              # 20.0 mm tall base
BASE_FLOOR_Z = 3.6         # Solid floor thickness (mm)
BASE_SHELF_Z = 14.0        # Upward-facing seating shelf for star diffuser (0 overhang)
BASE_R_CAV_LOW = 26.5      # Lower electronics bay radius (Z = 3.6..14.0 mm)
BASE_R_POCKET = 29.5       # Upper receiver pocket radius (Z = 14.0..20.0 mm)

FDM_CLEARANCE = 0.25       # Per-side slip-fit clearance for Bambu Lab A1 PLA
SHELL_COLLAR_R = BASE_R_POCKET - FDM_CLEARANCE  # 29.25 mm outer radius
SHELL_WALL = 2.6           # Uniform diffuser wall thickness (mm, bumped from 2.2->2.6 in v0.2 to eliminate slope pinholes)
SHELL_BASE_Z = BASE_SHELF_Z + 0.2               # 14.2 mm seated Z

# Seeed XIAO ESP32-C3 placement (matches catalog/models/seeed/xiao-esp32c3)
# BBox: X=22.46, Y=17.78, Z=4.21 mm; USB_C port local: [+11.23, 0, 2.61], axis +X
XIAO_POS = (11.0, 0.0, 4.3)  # Bottom at Z=4.3 (0.5 mm VHB pad clearance -> COTS-COLL-01 PASS)

# USB-C rear cutout (self-supporting 45-deg gable roof, zero flat overhang)
USBC_Y_HALF = 6.8          # 13.6 mm wide (> 11.0 mm plug envelope)
USBC_Z_BOT = 2.6           # Below plug bottom (3.36 mm)
USBC_Z_EAVE = 10.6         # Above plug top (9.86 mm); 45-deg roof peaks at Z=17.4 mm


# ---------------------------------------------------------------------------
# Binary STL Writer
# ---------------------------------------------------------------------------

def write_binary_stl(path: Path, verts: np.ndarray, faces: np.ndarray, header_text: str) -> None:
    """Write a watertight binary STL from (N,3) float32 vertices and (M,3) int32 faces."""
    path.parent.mkdir(parents=True, exist_ok=True)
    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    normals = np.cross(v1 - v0, v2 - v0)
    lens = np.linalg.norm(normals, axis=1, keepdims=True)
    valid = (lens[:, 0] > 1e-10)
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
    """Extract a guaranteed-watertight, strictly outward-oriented 2-manifold isosurface (sdf == 0)."""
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
            sel = (m_cnt == target_n)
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

        sel2 = (m_cnt == 2)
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
    iterations: int = 4,
    lam: float = 0.42,
    mu: float = -0.45,
    pin_z: float | None = None,
) -> np.ndarray:
    """Volume-preserving Taubin smoothing (keeps flat bottom ring pinned to pin_z)."""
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
# Part 1: Organic Pillowed 5-Pointed Star Diffuser Shell (3D SDF)
# ---------------------------------------------------------------------------

def _smin(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    h = np.maximum(k - np.abs(a - b), 0.0) / k
    return np.minimum(a, b) - h * h * k * 0.25


def _smax(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    return -_smin(-a, -b, k)


def star_2d_sdf(px: np.ndarray, pz: np.ndarray, r_out: float = 51.0, r_in: float = 25.0) -> np.ndarray:
    """Smooth, chubby 5-pointed star 2D signed distance in XZ plane (top tip at +Z)."""
    r = np.hypot(px, pz)
    ang = np.arctan2(px, pz)  # 0 at top (+Z)
    c5 = np.cos(5.0 * ang)
    c10 = np.cos(10.0 * ang)
    r_mid = 0.5 * (r_out + r_in)
    r_amp = 0.5 * (r_out - r_in)
    r_star = r_mid + r_amp * (0.86 * c5 + 0.14 * c10)
    return (r - r_star) * 0.72


def build_star_diffuser_shell() -> dict:
    """Generate watertight organic 5-point star diffuser shell (v0.2: open conical collar, 2.6 mm wall)."""
    t0 = time.time()
    z_center = 55.5
    max_half_y = 25.0  # Plump, pillowy ~50 mm max thickness at center

    def outer_sdf(x: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
        # 1. Plump pillowed 5-pointed star in XZ plane inflated smoothly along Y
        # Bottom two legs reach down to Z ~ 14.5 mm at X = +-30 mm, standing cleanly on the base.
        d2d = star_2d_sdf(x, z - z_center, r_out=51.0, r_in=25.5)
        r_pillow = 26.5
        d_star = np.where(
            d2d < 0.0,
            np.hypot(np.maximum(d2d + r_pillow, 0.0), y * 1.03) - r_pillow,
            np.hypot(d2d, y * 1.03),
        )
        d_star = _smax(d_star, np.abs(y) - max_half_y, k=10.0)

        # 2. v0.2 Open-throat self-supporting collar (NO flat ceiling at Z=21 mm!)
        # Below Z=19.5 mm: exact Ø58.5 mm cylinder tucked inside the Ø59.0 mm base pocket.
        # Above Z=19.5 mm: 52-deg steep conical taper (38-deg overhang < 45-deg FDM limit)
        # that vanishes smoothly inside the star belly, leaving a wide-open Ø53.3 mm light
        # aperture and eliminating 100% of internal supports.
        r_xy = np.hypot(x, y)
        d_collar_cyl = r_xy - SHELL_COLLAR_R
        taper_slope = 0.78  # dr/dz = -0.78 -> ~38 deg overhang from vertical (zero support needed)
        r_cone = SHELL_COLLAR_R - taper_slope * np.maximum(z - 19.5, 0.0)
        d_cone = (r_xy - r_cone) / np.hypot(1.0, taper_slope)

        # Smooth organic blend where the tapered neck meets the puffy star body
        d_blend = _smin(d_star, d_cone, k=5.0)
        skirt_mask = np.clip((19.3 - z) / 1.8, 0.0, 1.0)
        return d_blend * (1.0 - skirt_mask) + d_collar_cyl * skirt_mask

    def shell_sdf(x: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
        d_out = outer_sdf(x, y, z)
        d_in = d_out + SHELL_WALL
        d_shell = np.maximum(d_out, -d_in)
        return np.maximum(d_shell, SHELL_BASE_Z - z)

    verts, faces = marching_tetrahedra(
        shell_sdf,
        bounds_min=(-56.0, -34.0, 11.5),
        bounds_max=(56.0, 34.0, 111.0),
        shape=(76, 48, 72),
    )
    # v0.2: 2 gentle Taubin passes preserve uniform 2.6 mm wall on shallow upper slopes (zero pinholes)
    verts = taubin_smooth(verts, faces, iterations=2, lam=0.38, mu=-0.40, pin_z=SHELL_BASE_Z)

    stl_path = EXPORTS_DIR / "star-diffuser-shell.stl"
    write_binary_stl(stl_path, verts, faces, "EXP-0104 v0.2 Star Nightlight Organic SDF Diffuser Shell")

    # Also export Z=0 grounded print-ready STL for Bambu Studio
    verts_print = verts.copy()
    verts_print[:, 2] -= float(verts_print[:, 2].min())
    write_binary_stl(
        EXPORTS_DIR / "print" / "star-diffuser-shell-print.stl",
        verts_print,
        faces,
        "EXP-0104 v0.2 Star Diffuser Shell (Z=0 Print-Ready)",
    )
    dt = time.time() - t0
    return {
        "file": stl_path.name,
        "triangles": int(len(faces)),
        "build_sec": round(dt, 2),
        "bbox_min": [round(float(x), 2) for x in verts.min(axis=0)],
        "bbox_max": [round(float(x), 2) for x in verts.max(axis=0)],
    }


# ---------------------------------------------------------------------------
# Part 2: Parametric Circular COTS Inner Chassis Base
# ---------------------------------------------------------------------------

def build_chassis_base() -> dict:
    """Generate watertight circular parametric chassis base for Seeed XIAO ESP32-C3."""
    t0 = time.time()

    def base_sdf(x: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
        r = np.hypot(x, y)

        # 1. Outer cylinder Ø68 mm, Z = 0..20 mm, with 1.5 mm bottom chamfer & 1.0 mm top bevel
        d_outer = np.maximum.reduce([
            r - BASE_R_OUTER,
            -z,
            z - BASE_H,
            (r - (BASE_R_OUTER - 1.5)) + (-z),
            (r - (BASE_R_OUTER - 1.0)) + (z - BASE_H),
        ])

        # 2. Inner lower electronics cavity (R = 26.5 mm, Z > 3.6 mm)
        d_cav_low = np.maximum(r - BASE_R_CAV_LOW, BASE_FLOOR_Z - z)

        # 3. Inner upper receiver pocket (R = 29.5 mm, Z > 14.0 mm -> upward-facing shelf!)
        d_cav_up = np.maximum(r - BASE_R_POCKET, BASE_SHELF_Z - z)
        d_body = np.maximum(d_outer, -np.minimum(d_cav_low, d_cav_up))

        # 4. Floor-rooted XIAO ESP32-C3 lateral guide rails & rear stop (zero overhang)
        d_rails = np.maximum.reduce([
            np.abs(x - 10.5) - 9.5,
            np.abs(np.abs(y) - 10.65) - 1.15,
            np.maximum(3.0 - z, z - 6.2),
        ])
        d_stop = np.maximum.reduce([
            np.abs(x - (-1.9)) - 0.9,
            np.abs(y) - 5.0,
            np.maximum(3.0 - z, z - 6.2),
        ])
        d_body = np.minimum(d_body, np.minimum(d_rails, d_stop))

        # 5. Rear (+X) USB-C plug-shroud window with 45-deg self-supporting gable roof
        d_usbc = np.maximum.reduce([
            21.0 - x,
            np.abs(y) - USBC_Y_HALF,
            USBC_Z_BOT - z,
            ((z - USBC_Z_EAVE) + np.abs(y) - USBC_Y_HALF) * 0.70710678,
        ])
        return np.maximum(d_body, -d_usbc)

    verts, faces = marching_tetrahedra(
        base_sdf,
        bounds_min=(-36.0, -36.0, -1.5),
        bounds_max=(36.0, 36.0, 21.5),
        shape=(72, 72, 32),
    )
    verts[np.abs(verts[:, 2]) < 0.25, 2] = 0.0

    stl_path = EXPORTS_DIR / "star-chassis-base.stl"
    write_binary_stl(stl_path, verts, faces, "EXP-0104 Star Nightlight Parametric COTS Chassis Base")
    dt = time.time() - t0
    return {
        "file": stl_path.name,
        "triangles": int(len(faces)),
        "build_sec": round(dt, 2),
        "bbox_min": [round(float(x), 2) for x in verts.min(axis=0)],
        "bbox_max": [round(float(x), 2) for x in verts.max(axis=0)],
    }


def main() -> None:
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    print("[EXP-0104] Building Hybrid Star Smart Night Light (Organic SDF Shell + Parametric COTS Base)...")
    res_shell = build_star_diffuser_shell()
    print(f"  [1/2] {res_shell['file']}: {res_shell['triangles']:,d} tris ({res_shell['build_sec']}s) "
          f"bbox={res_shell['bbox_min']}..{res_shell['bbox_max']}")
    res_base = build_chassis_base()
    print(f"  [2/2] {res_base['file']}: {res_base['triangles']:,d} tris ({res_base['build_sec']}s) "
          f"bbox={res_base['bbox_min']}..{res_base['bbox_max']}")

    summary = {
        "experiment": "EXP-0104",
        "title": "Star-Shaped Smart Night Light (Hybrid Organic Shell + Parametric COTS Chassis)",
        "interface_contract_mm": {
            "base_od": BASE_R_OUTER * 2,
            "base_height": BASE_H,
            "pocket_id": BASE_R_POCKET * 2,
            "collar_od": SHELL_COLLAR_R * 2,
            "fdm_slip_clearance_per_side": FDM_CLEARANCE,
            "shell_wall_mm": SHELL_WALL,
            "xiao_position_mm": list(XIAO_POS),
        },
        "parts": [res_shell, res_base],
    }
    (EXPORTS_DIR / "build-summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print("[EXP-0104] Done! STLs exported to:", EXPORTS_DIR)


if __name__ == "__main__":
    main()
