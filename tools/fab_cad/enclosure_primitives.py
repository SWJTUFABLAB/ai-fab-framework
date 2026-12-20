#!/usr/bin/env python3
"""Zero-dependency FDM Enclosure & Fast-Assembly Primitives (pure Python 3.9+ stdlib).

Bridges desktop-iot / power-battery / acoustic-audio enclosure rules with
strictly watertight, single-shell, 2-manifold binary STL generation:
  - Fastener & heat-set boss specs synced to catalog/tolerances.yaml (M2, M2.5, M3)
  - Lip-and-groove (子母止口) mating retention specs & STL builders
  - Cantilever snap-fit clip spec (IOT-ENCL-04: L/t >= 5, undercut 0.6..1.2 mm) & STL
  - Standardized COTS wall/top cutouts (USB-C IOT-ENCL-01, OLED 0.96" IOT-HMI-01, buttons)
  - Exact non-uniform rectilinear CSG surface mesher (zero T-junctions, 0 open edges)
  - Single-shell printable enclosure tolerance test coupon (enclosure_tolerance_coupon.stl)
"""

from __future__ import annotations

import math
import struct
from pathlib import Path
from typing import Any, Iterable, Sequence

Vec3 = tuple[float, float, float]
Tri = tuple[Vec3, Vec3, Vec3]

# Synced with catalog/tolerances.yaml (Bambu Lab A1, 0.4 mm nozzle, PLA/PETG, E2_calc)
FASTENER_TABLE: dict[str, dict[str, float]] = {
    "M2": {
        "nominal_d_mm": 2.0,
        "through_hole_mm": 2.4,
        "self_tap_mm": 1.75,
        "heatset_od_mm": 3.2,
        "heatset_bore_mm": 3.0,
        "head_cbore_d_mm": 4.4,
        "head_cbore_h_mm": 2.2,
    },
    "M2.5": {
        "nominal_d_mm": 2.5,
        "through_hole_mm": 2.9,
        "self_tap_mm": 2.20,
        "heatset_od_mm": 3.8,
        "heatset_bore_mm": 3.5,
        "head_cbore_d_mm": 5.2,
        "head_cbore_h_mm": 2.7,
    },
    "M3": {
        "nominal_d_mm": 3.0,
        "through_hole_mm": 3.4,
        "self_tap_mm": 2.70,
        "heatset_od_mm": 4.6,
        "heatset_bore_mm": 4.2,
        "head_cbore_d_mm": 6.2,
        "head_cbore_h_mm": 3.2,
    },
}

# Allowable bending strain for cantilever snap-fit beams (conservative FDM values)
SNAP_ALLOWABLE_STRAIN: dict[str, float] = {
    "PLA": 0.020,
    "PETG": 0.035,
    "ABS": 0.040,
    "ASA": 0.035,
}

# Standardized COTS cutout presets (mm), aligned with IOT-ENCL-01 & IOT-HMI-01
CUTOUT_PRESETS: dict[str, dict[str, Any]] = {
    "usb_c": {
        "width_mm": 14.4,
        "height_mm": 8.6,
        "rule": "IOT-ENCL-01",
        "note": "USB-C plug shroud clearance >= 14.0 x 8.2 mm; recess wall <= 2.0 mm.",
    },
    "oled_096": {
        "width_mm": 25.0,
        "height_mm": 13.5,
        "rule": "IOT-HMI-01",
        "note": "0.96 inch SSD1306 OLED active window + 0.2 mm/side margin.",
    },
    "oled_130": {
        "width_mm": 31.0,
        "height_mm": 16.5,
        "rule": "IOT-HMI-01",
        "note": "1.30 inch SH1106 OLED active window + 0.2 mm/side margin.",
    },
    "tact_6x6": {
        "width_mm": 4.4,
        "height_mm": 4.4,
        "rule": "IOT-HMI-03",
        "note": "6x6 tact switch cap clearance (0.3 mm/side around 3.8 mm plunger).",
    },
    "ec11_encoder": {
        "width_mm": 7.6,
        "height_mm": 7.6,
        "rule": "IOT-HMI-03",
        "note": "EC11 M7 threaded bushing clearance bore.",
    },
}


# ---------------------------------------------------------------------------
# Spec calculators (E2_calc)
# ---------------------------------------------------------------------------


def enclosure_fastener_spec(
    size: str = "M3",
    boss_wall_mm: float = 2.0,
    boss_height_mm: float = 6.0,
    insert_length_mm: float = 4.0,
) -> dict[str, Any]:
    """Compute FDM heat-set boss & mating lid counterbore specs from tolerances.yaml."""
    key = size.strip().upper().replace("_", ".")
    if key not in FASTENER_TABLE:
        raise ValueError(f"Unsupported fastener size '{size}'; expected one of {sorted(FASTENER_TABLE)}")
    if boss_wall_mm < 1.6:
        raise ValueError(f"boss_wall_mm ({boss_wall_mm}) must be >= 1.6 mm for FDM heat-set retention.")
    if boss_height_mm < insert_length_mm + 1.0:
        raise ValueError(
            f"boss_height_mm ({boss_height_mm}) must be >= insert_length_mm + 1.0 ({insert_length_mm + 1.0} mm)."
        )
    row = FASTENER_TABLE[key]
    boss_od = round(row["heatset_bore_mm"] + 2.0 * boss_wall_mm, 3)
    return {
        "size": key,
        "evidence": "E2_calc",
        "source": "catalog/tolerances.yaml",
        "heatset_bore_mm": row["heatset_bore_mm"],
        "heatset_od_mm": row["heatset_od_mm"],
        "boss_wall_mm": round(boss_wall_mm, 3),
        "boss_od_mm": boss_od,
        "boss_height_mm": round(boss_height_mm, 3),
        "insert_length_mm": round(insert_length_mm, 3),
        "lid_through_hole_mm": row["through_hole_mm"],
        "lid_cbore_d_mm": row["head_cbore_d_mm"],
        "lid_cbore_h_mm": row["head_cbore_h_mm"],
        "self_tap_pilot_mm": row["self_tap_mm"],
        "rule_iot_encl_04_ok": key in ("M2.5", "M3") and boss_wall_mm >= 2.0,
    }


def lip_and_groove_spec(
    outer_w_mm: float,
    outer_d_mm: float,
    wall_mm: float = 2.4,
    lip_height_mm: float = 2.0,
    clearance_mm: float = 0.25,
) -> dict[str, Any]:
    """Compute stepped inner lip-and-groove mating dimensions for box + lid."""
    if outer_w_mm < 20.0 or outer_d_mm < 20.0:
        raise ValueError("outer_w_mm and outer_d_mm must be >= 20.0 mm.")
    if wall_mm < 1.6:
        raise ValueError(f"wall_mm ({wall_mm}) < 1.6 mm FDM minimum.")
    if lip_height_mm < 1.0:
        raise ValueError(f"lip_height_mm ({lip_height_mm}) must be >= 1.0 mm for reliable alignment.")
    if not (0.10 <= clearance_mm <= 0.50):
        raise ValueError(f"clearance_mm ({clearance_mm}) outside practical FDM range [0.10, 0.50] mm.")

    cavity_w = round(outer_w_mm - 2.0 * wall_mm, 3)
    cavity_d = round(outer_d_mm - 2.0 * wall_mm, 3)
    lip_wall = round(max(1.2, wall_mm * 0.5), 3)
    lid_lip_outer_w = round(cavity_w - 2.0 * clearance_mm, 3)
    lid_lip_outer_d = round(cavity_d - 2.0 * clearance_mm, 3)
    lid_lip_inner_w = round(lid_lip_outer_w - 2.0 * lip_wall, 3)
    lid_lip_inner_d = round(lid_lip_outer_d - 2.0 * lip_wall, 3)
    if lid_lip_inner_w <= 4.0 or lid_lip_inner_d <= 4.0:
        raise ValueError("Enclosure footprint too small for lip-and-groove cavity.")
    return {
        "evidence": "E2_calc",
        "outer_w_mm": round(outer_w_mm, 3),
        "outer_d_mm": round(outer_d_mm, 3),
        "wall_mm": round(wall_mm, 3),
        "cavity_w_mm": cavity_w,
        "cavity_d_mm": cavity_d,
        "lip_height_mm": round(lip_height_mm, 3),
        "lip_wall_mm": lip_wall,
        "clearance_per_side_mm": round(clearance_mm, 3),
        "lid_lip_outer_w_mm": lid_lip_outer_w,
        "lid_lip_outer_d_mm": lid_lip_outer_d,
        "lid_lip_inner_w_mm": lid_lip_inner_w,
        "lid_lip_inner_d_mm": lid_lip_inner_d,
    }


def snap_fit_clip_spec(
    length_mm: float = 12.0,
    thickness_mm: float = 1.8,
    width_mm: float = 6.0,
    undercut_mm: float = 0.9,
    material: str = "PLA",
) -> dict[str, Any]:
    """Validate and size a rectangular cantilever snap-fit clip (IOT-ENCL-04).

    Max root bending strain for a constant-section cantilever:
        eps_max = 1.5 * thickness * undercut / length^2
    """
    if length_mm <= 0 or thickness_mm <= 0 or width_mm <= 0 or undercut_mm <= 0:
        raise ValueError("All snap-fit dimensions must be strictly positive.")
    mat = material.strip().upper()
    allowable = SNAP_ALLOWABLE_STRAIN.get(mat, 0.020)
    l_over_t = length_mm / thickness_mm
    eps_max = 1.5 * thickness_mm * undercut_mm / (length_mm * length_mm)
    rule_ok = (l_over_t >= 5.0) and (0.6 <= undercut_mm <= 1.2) and (eps_max <= allowable)
    warnings: list[str] = []
    if l_over_t < 5.0:
        warnings.append(f"L/t = {l_over_t:.2f} < 5.0 (IOT-ENCL-04 requires L/t >= 5).")
    if not (0.6 <= undercut_mm <= 1.2):
        warnings.append(f"undercut {undercut_mm:.2f} mm outside IOT-ENCL-04 [0.6, 1.2] mm.")
    if eps_max > allowable:
        warnings.append(f"Max strain {eps_max * 100:.2f}% exceeds {mat} allowable {allowable * 100:.2f}%.")
    return {
        "evidence": "E2_calc",
        "material": mat,
        "length_mm": round(length_mm, 3),
        "thickness_mm": round(thickness_mm, 3),
        "width_mm": round(width_mm, 3),
        "undercut_mm": round(undercut_mm, 3),
        "l_over_t": round(l_over_t, 3),
        "max_strain_pct": round(eps_max * 100.0, 3),
        "allowable_strain_pct": round(allowable * 100.0, 3),
        "iot_encl_04_pass": rule_ok,
        "warnings": warnings,
    }


def wall_cutout_spec(
    kind: str,
    width_mm: float | None = None,
    height_mm: float | None = None,
    wall_mm: float = 2.0,
) -> dict[str, Any]:
    """Return validated cutout dimensions for standard COTS interfaces or custom openings."""
    k = kind.strip().lower()
    if k in CUTOUT_PRESETS:
        preset = CUTOUT_PRESETS[k]
        w = float(width_mm if width_mm is not None else preset["width_mm"])
        h = float(height_mm if height_mm is not None else preset["height_mm"])
        rule = preset["rule"]
        note = preset["note"]
    elif k == "custom_rect":
        if width_mm is None or height_mm is None or width_mm <= 0 or height_mm <= 0:
            raise ValueError("custom_rect requires positive width_mm and height_mm.")
        w, h = float(width_mm), float(height_mm)
        rule = "DFM-CUTOUT"
        note = "Custom rectangular panel cutout."
    else:
        raise ValueError(f"Unknown cutout kind '{kind}'; choose from {sorted(CUTOUT_PRESETS) + ['custom_rect']}.")

    warnings: list[str] = []
    if k == "usb_c":
        if w < 14.0 or h < 8.2:
            warnings.append(f"IOT-ENCL-01: USB-C opening {w:.1f}x{h:.1f} mm < 14.0x8.2 mm minimum.")
        if wall_mm > 2.0:
            warnings.append(f"IOT-ENCL-01: local wall thickness {wall_mm:.2f} mm > 2.0 mm may block short plugs.")
    return {
        "kind": k,
        "evidence": "E2_calc",
        "width_mm": round(w, 3),
        "height_mm": round(h, 3),
        "wall_mm": round(wall_mm, 3),
        "rule": rule,
        "note": note,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Exact non-uniform rectilinear CSG mesher (100% watertight 2-manifold)
# ---------------------------------------------------------------------------


def _unique_sorted(coords: Iterable[float], tol: float = 1e-4) -> list[float]:
    raw = sorted(float(c) for c in coords)
    out: list[float] = []
    for c in raw:
        if not out or abs(c - out[-1]) > tol:
            out.append(round(c, 5))
    return out


def _rectilinear_csg_to_tris(
    xs: list[float],
    ys: list[float],
    zs: list[float],
    is_solid_fn,
) -> list[Tri]:
    """Emit outward-oriented watertight triangles for an exact rectilinear voxel grid.

    Every coordinate plane in xs/ys/zs is an exact CAD dimension (zero staircasing,
    zero T-junctions). Adjacent faces between solid and empty cells are emitted once.
    """
    nx = len(xs) - 1
    ny = len(ys) - 1
    nz = len(zs) - 1
    occ = [
        [
            [
                bool(
                    is_solid_fn(
                        0.5 * (xs[ix] + xs[ix + 1]),
                        0.5 * (ys[iy] + ys[iy + 1]),
                        0.5 * (zs[iz] + zs[iz + 1]),
                    )
                )
                for iz in range(nz)
            ]
            for iy in range(ny)
        ]
        for ix in range(nx)
    ]

    tris: list[Tri] = []
    for ix in range(nx):
        x0, x1 = xs[ix], xs[ix + 1]
        for iy in range(ny):
            y0, y1 = ys[iy], ys[iy + 1]
            for iz in range(nz):
                if not occ[ix][iy][iz]:
                    continue
                z0, z1 = zs[iz], zs[iz + 1]
                # -X face (outward normal -X)
                if ix == 0 or not occ[ix - 1][iy][iz]:
                    p00, p10, p11, p01 = (x0, y0, z0), (x0, y1, z0), (x0, y1, z1), (x0, y0, z1)
                    tris.append((p00, p01, p11))
                    tris.append((p00, p11, p10))
                # +X face (outward normal +X)
                if ix == nx - 1 or not occ[ix + 1][iy][iz]:
                    p00, p10, p11, p01 = (x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)
                    tris.append((p00, p10, p11))
                    tris.append((p00, p11, p01))
                # -Y face (outward normal -Y)
                if iy == 0 or not occ[ix][iy - 1][iz]:
                    p00, p10, p11, p01 = (x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)
                    tris.append((p00, p10, p11))
                    tris.append((p00, p11, p01))
                # +Y face (outward normal +Y)
                if iy == ny - 1 or not occ[ix][iy + 1][iz]:
                    p00, p10, p11, p01 = (x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)
                    tris.append((p00, p01, p11))
                    tris.append((p00, p11, p10))
                # -Z face (outward normal -Z)
                if iz == 0 or not occ[ix][iy][iz - 1]:
                    p00, p10, p11, p01 = (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)
                    tris.append((p00, p01, p11))
                    tris.append((p00, p11, p10))
                # +Z face (outward normal +Z)
                if iz == nz - 1 or not occ[ix][iy][iz + 1]:
                    p00, p10, p11, p01 = (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)
                    tris.append((p00, p10, p11))
                    tris.append((p00, p11, p01))
    return tris


def _write_binary_stl(path: Path, tris: Sequence[Tri], header: str = "fab_cad.enclosure_primitives") -> dict[str, Any]:
    buf = bytearray(80)
    hb = header.encode("ascii", errors="ignore")[:79]
    buf[: len(hb)] = hb
    buf += struct.pack("<I", len(tris))
    vol_mm3 = 0.0
    for a, b, c in tris:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        mag = math.sqrt(nx * nx + ny * ny + nz * nz)
        if mag > 1e-12:
            nx, ny, nz = nx / mag, ny / mag, nz / mag
        else:
            nx, ny, nz = 0.0, 0.0, 0.0
        buf += struct.pack("<3f", nx, ny, nz)
        buf += struct.pack("<3f", *a)
        buf += struct.pack("<3f", *b)
        buf += struct.pack("<3f", *c)
        buf += struct.pack("<H", 0)
        vol_mm3 += (
            a[0] * (b[1] * c[2] - c[1] * b[2])
            + a[1] * (b[2] * c[0] - c[2] * b[0])
            + a[2] * (b[0] * c[1] - c[0] * b[1])
        ) / 6.0
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(buf))
    return {
        "path": str(path),
        "triangles": len(tris),
        "volume_cm3": round(abs(vol_mm3) / 1000.0, 3),
    }


# ---------------------------------------------------------------------------
# Watertight Single-Shell Enclosure STL Builders
# ---------------------------------------------------------------------------


def build_enclosure_body_stl(
    out_path: str | Path,
    outer_w_mm: float = 80.0,
    outer_d_mm: float = 60.0,
    outer_h_mm: float = 28.0,
    wall_mm: float = 2.4,
    floor_mm: float = 2.4,
    side_cutouts: Sequence[dict[str, Any]] | None = None,
    corner_bosses: bool = True,
    boss_size: str = "M3",
    boss_height_mm: float | None = None,
) -> dict[str, Any]:
    """Build a strictly watertight, single-shell hollow enclosure body STL.

    Supports:
      - Optional side_cutouts: list of dicts with keys:
          face: "front" (-Y) | "back" (+Y) | "left" (-X) | "right" (+X)
          center_u_mm: offset along wall width (centered at 0)
          z0_mm, z1_mm: vertical span (must stay within [floor_mm, outer_h_mm] —
                        for zero-overhang FDM printing, extend z1_mm == outer_h_mm
                        as an open-top U-slot or keep width <= 16 mm bridge)
          width_mm: opening width along wall
      - Optional 4 corner heat-set screw bosses integrated monolithically with the walls.
    """
    hw = outer_w_mm * 0.5
    hd = outer_d_mm * 0.5
    iw = hw - wall_mm
    id_ = hd - wall_mm
    if iw <= 4.0 or id_ <= 4.0 or outer_h_mm <= floor_mm + 4.0:
        raise ValueError("Enclosure dimensions too small for requested wall/floor thickness.")

    xs = [-hw, -iw, iw, hw]
    ys = [-hd, -id_, id_, hd]
    zs = [0.0, floor_mm, outer_h_mm]

    boss_spec = enclosure_fastener_spec(boss_size) if corner_bosses else None
    boss_box = 0.0
    bore_half = 0.0
    bh = 0.0
    if boss_spec is not None:
        boss_box = round(boss_spec["boss_od_mm"], 3)
        bore_half = round(boss_spec["heatset_bore_mm"] * 0.5, 3)
        bh = float(boss_height_mm if boss_height_mm is not None else min(outer_h_mm - 2.0, 8.0))
        if bh > floor_mm + 2.0:
            zs.append(bh)
            # Corner boss outer boundaries & square-pocket bore centers inset from inner walls
            bx = iw - boss_box
            by = id_ - boss_box
            bcx = iw - boss_box * 0.5
            bcy = id_ - boss_box * 0.5
            if bx > 2.0 and by > 2.0:
                xs.extend([-bx, bx, -bcx - bore_half, -bcx + bore_half, bcx - bore_half, bcx + bore_half])
                ys.extend([-by, by, -bcy - bore_half, -bcy + bore_half, bcy - bore_half, bcy + bore_half])
            else:
                boss_spec = None

    norm_cutouts: list[dict[str, Any]] = []
    for c in side_cutouts or []:
        face = str(c.get("face", "back")).lower()
        cu = float(c.get("center_u_mm", 0.0))
        w = float(c.get("width_mm", 14.4))
        z0 = max(floor_mm, float(c.get("z0_mm", floor_mm + 2.0)))
        z1 = min(outer_h_mm, float(c.get("z1_mm", outer_h_mm)))
        if w <= 0 or z1 <= z0:
            continue
        u0, u1 = cu - w * 0.5, cu + w * 0.5
        if face in ("front", "back"):
            u0 = max(-iw + 1.0, u0)
            u1 = min(iw - 1.0, u1)
            xs.extend([u0, u1])
        elif face in ("left", "right"):
            u0 = max(-id_ + 1.0, u0)
            u1 = min(id_ - 1.0, u1)
            ys.extend([u0, u1])
        else:
            continue
        zs.extend([z0, z1])
        norm_cutouts.append({"face": face, "u0": u0, "u1": u1, "z0": z0, "z1": z1})

    xs = _unique_sorted(xs)
    ys = _unique_sorted(ys)
    zs = _unique_sorted(zs)

    def _solid(x: float, y: float, z: float) -> bool:
        if z < floor_mm:
            return True
        in_wall = (abs(x) > iw) or (abs(y) > id_)
        if in_wall:
            for c in norm_cutouts:
                if c["z0"] < z < c["z1"]:
                    if c["face"] == "front" and y < -id_ and c["u0"] < x < c["u1"]:
                        return False
                    if c["face"] == "back" and y > id_ and c["u0"] < x < c["u1"]:
                        return False
                    if c["face"] == "left" and x < -iw and c["u0"] < y < c["u1"]:
                        return False
                    if c["face"] == "right" and x > iw and c["u0"] < y < c["u1"]:
                        return False
            return True
        # Integrated corner heat-set bosses (connected to both adjacent walls + floor)
        if boss_spec is not None and z < bh:
            ax, ay = abs(x), abs(y)
            if ax > iw - boss_box and ay > id_ - boss_box:
                bcx = iw - boss_box * 0.5
                bcy = id_ - boss_box * 0.5
                # Blind bore from top of boss down to floor_mm + 1.0 (open at top z=bh)
                if abs(ax - bcx) < bore_half and abs(ay - bcy) < bore_half:
                    return False
                return True
        return False

    tris = _rectilinear_csg_to_tris(xs, ys, zs, _solid)
    meta = _write_binary_stl(Path(out_path), tris, header="fab_cad.enclosure_primitives body")
    meta.update({
        "outer_mm": [round(outer_w_mm, 3), round(outer_d_mm, 3), round(outer_h_mm, 3)],
        "wall_mm": round(wall_mm, 3),
        "floor_mm": round(floor_mm, 3),
        "cutout_count": len(norm_cutouts),
        "corner_boss_size": boss_spec["size"] if boss_spec else None,
    })
    return meta


def build_enclosure_lid_stl(
    out_path: str | Path,
    outer_w_mm: float = 80.0,
    outer_d_mm: float = 60.0,
    lid_thickness_mm: float = 2.4,
    wall_mm: float = 2.4,
    lip_height_mm: float = 2.0,
    lip_clearance_mm: float = 0.25,
    top_cutouts: Sequence[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a strictly watertight, single-shell mating lid with stepped inner lip.

    Printed upside-down (outer flat face on build plate at z=0, lip pointing +Z)
    for 0% overhang and clean bed surface finish.
    """
    lip = lip_and_groove_spec(outer_w_mm, outer_d_mm, wall_mm=wall_mm, lip_height_mm=lip_height_mm, clearance_mm=lip_clearance_mm)
    hw = outer_w_mm * 0.5
    hd = outer_d_mm * 0.5
    lo_x = lip["lid_lip_outer_w_mm"] * 0.5
    lo_y = lip["lid_lip_outer_d_mm"] * 0.5
    li_x = lip["lid_lip_inner_w_mm"] * 0.5
    li_y = lip["lid_lip_inner_d_mm"] * 0.5

    xs = [-hw, -lo_x, -li_x, li_x, lo_x, hw]
    ys = [-hd, -lo_y, -li_y, li_y, lo_y, hd]
    zs = [0.0, lid_thickness_mm, lid_thickness_mm + lip_height_mm]

    norm_cutouts: list[dict[str, float]] = []
    for c in top_cutouts or []:
        cx = float(c.get("center_x_mm", 0.0))
        cy = float(c.get("center_y_mm", 0.0))
        w = float(c.get("width_mm", 25.0))
        h = float(c.get("height_mm", 13.5))
        x0 = max(-li_x + 1.5, cx - w * 0.5)
        x1 = min(li_x - 1.5, cx + w * 0.5)
        y0 = max(-li_y + 1.5, cy - h * 0.5)
        y1 = min(li_y - 1.5, cy + h * 0.5)
        if x1 > x0 and y1 > y0:
            xs.extend([x0, x1])
            ys.extend([y0, y1])
            norm_cutouts.append({"x0": x0, "x1": x1, "y0": y0, "y1": y1})

    xs = _unique_sorted(xs)
    ys = _unique_sorted(ys)
    zs = _unique_sorted(zs)

    def _solid(x: float, y: float, z: float) -> bool:
        if z < lid_thickness_mm:
            for c in norm_cutouts:
                if c["x0"] < x < c["x1"] and c["y0"] < y < c["y1"]:
                    return False
            return True
        # Stepped inner centering lip ring
        in_outer = abs(x) < lo_x and abs(y) < lo_y
        in_inner = abs(x) < li_x and abs(y) < li_y
        return in_outer and not in_inner

    tris = _rectilinear_csg_to_tris(xs, ys, zs, _solid)
    meta = _write_binary_stl(Path(out_path), tris, header="fab_cad.enclosure_primitives lid")
    meta.update({
        "outer_mm": [round(outer_w_mm, 3), round(outer_d_mm, 3), round(lid_thickness_mm + lip_height_mm, 3)],
        "lip_spec": lip,
        "top_cutout_count": len(norm_cutouts),
    })
    return meta


def build_snap_fit_clip_stl(
    out_path: str | Path,
    length_mm: float = 12.0,
    thickness_mm: float = 1.8,
    width_mm: float = 6.0,
    undercut_mm: float = 0.9,
    base_mm: float = 4.0,
    material: str = "PLA",
) -> dict[str, Any]:
    """Build a single-shell watertight cantilever snap-fit clip (printed flat on XY for 0 overhang).

    The 2D side profile lies in the XY plane (X = beam length, Y = beam thickness + hook)
    and is extruded along Z = [0, width_mm], so layer lines run along the bending stress
    axis (maximum FDM flexural strength, zero overhangs).
    """
    spec = snap_fit_clip_spec(length_mm, thickness_mm, width_mm, undercut_mm, material=material)
    # Closed CCW polygon in XY (base block + cantilever arm + 45-deg lead-in barb)
    lead = max(1.5, undercut_mm * 1.5)
    tip_x = base_mm + length_mm
    pts = [
        (0.0, 0.0),
        (tip_x + lead, 0.0),
        (tip_x + lead, thickness_mm * 0.5),
        (tip_x, thickness_mm + undercut_mm),
        (tip_x - 1.2, thickness_mm + undercut_mm),
        (tip_x - 1.2, thickness_mm),
        (base_mm, thickness_mm),
        (base_mm, thickness_mm + 3.0),
        (0.0, thickness_mm + 3.0),
    ]
    # Triangulate cleanly via exact ear decomposition into 4 non-overlapping monotone strips:
    # Actually simplest 100% manifold triangulation: split at x = base_mm, tip_x - 1.2, tip_x
    # using shared vertices so every internal edge matches 1-to-1!
    v = [
        (0.0, 0.0),                            # 0
        (base_mm, 0.0),                        # 1
        (tip_x - 1.2, 0.0),                    # 2
        (tip_x, 0.0),                          # 3
        (tip_x + lead, 0.0),                   # 4
        (tip_x + lead, thickness_mm * 0.5),    # 5
        (tip_x, thickness_mm + undercut_mm),   # 6
        (tip_x - 1.2, thickness_mm + undercut_mm),  # 7
        (tip_x - 1.2, thickness_mm),           # 8
        (base_mm, thickness_mm),               # 9
        (base_mm, thickness_mm + 3.0),         # 10
        (0.0, thickness_mm + 3.0),             # 11
    ]
    # Perimeter in CCW order: 0->1->2->3->4->5->6->7->8->9->10->11->0
    # Top face (+Z outward, CCW in XY):
    face_tris = [
        (0, 1, 9), (0, 9, 10), (0, 10, 11),    # base block
        (1, 2, 8), (1, 8, 9),                  # beam shank
        (2, 3, 6), (2, 6, 7), (2, 7, 8),       # hook body
        (3, 4, 5), (3, 5, 6),                  # 45-deg lead-in nose
    ]
    tris: list[Tri] = []
    z0, z1 = 0.0, width_mm
    for a, b, c in face_tris:
        # Top (+Z)
        tris.append(((v[a][0], v[a][1], z1), (v[b][0], v[b][1], z1), (v[c][0], v[c][1], z1)))
        # Bottom (-Z, reversed winding)
        tris.append(((v[a][0], v[a][1], z0), (v[c][0], v[c][1], z0), (v[b][0], v[b][1], z0)))
    n = len(v)
    for i in range(n):
        j = (i + 1) % n
        p0b, p1b = (v[i][0], v[i][1], z0), (v[j][0], v[j][1], z0)
        p0t, p1t = (v[i][0], v[i][1], z1), (v[j][0], v[j][1], z1)
        tris.append((p0b, p1b, p1t))
        tris.append((p0b, p1t, p0t))

    meta = _write_binary_stl(Path(out_path), tris, header="fab_cad.enclosure_primitives snap_clip")
    meta["spec"] = spec
    return meta


def generate_enclosure_test_coupon_stl(out_dir: str | Path) -> dict[str, Any]:
    """Generate a single-shell watertight FDM enclosure tolerance test coupon.

    Includes on one 66 x 30 x 4.5 mm monolithic plate (0 overhangs, 1 shell):
      - USB-C shroud clearance test slot (14.4 x 8.6 mm, IOT-ENCL-01)
      - M2, M2.5, M3 heat-set bore test pockets (3.0, 3.5, 4.2 mm)
      - M3 through-hole clearance slot (3.4 mm)
      - Stepped 2.0 mm alignment lip tab along one edge for mating-fit feel
    """
    out_path = Path(out_dir) / "enclosure_tolerance_coupon.stl"
    # Plate spans X in [0, 66], Y in [0, 30], Z in [0, 4.5]; lip step on X in [0, 66], Y in [0, 2.4], Z in [4.5, 6.5]
    # Through-slots (all cleanly interior with >= 3 mm solid margin):
    #   1) USB-C: X [6.0, 20.4] (14.4 mm), Y [10.7, 19.3] (8.6 mm)
    #   2) M2 heat-set square bore:   X [26.0, 29.0] (3.0 mm), Y [13.5, 16.5]
    #   3) M2.5 heat-set square bore: X [35.0, 38.5] (3.5 mm), Y [13.25, 16.75]
    #   4) M3 heat-set square bore:   X [44.5, 48.7] (4.2 mm), Y [12.9, 17.1]
    #   5) M3 through clearance:      X [55.0, 58.4] (3.4 mm), Y [13.3, 16.7]
    slots = [
        ("usb_c_14p4x8p6", 6.0, 20.4, 10.7, 19.3),
        ("m2_heatset_3p0", 26.0, 29.0, 13.5, 16.5),
        ("m2p5_heatset_3p5", 35.0, 38.5, 13.25, 16.75),
        ("m3_heatset_4p2", 44.5, 48.7, 12.9, 17.1),
        ("m3_through_3p4", 55.0, 58.4, 13.3, 16.7),
    ]
    xs = [0.0, 66.0]
    ys = [0.0, 2.4, 30.0]
    zs = [0.0, 4.5, 6.5]
    for _name, x0, x1, y0, y1 in slots:
        xs.extend([x0, x1])
        ys.extend([y0, y1])
    xs = _unique_sorted(xs)
    ys = _unique_sorted(ys)
    zs = _unique_sorted(zs)

    def _solid(x: float, y: float, z: float) -> bool:
        if z > 4.5:
            return y < 2.4
        for _name, x0, x1, y0, y1 in slots:
            if x0 < x < x1 and y0 < y < y1:
                return False
        return True

    tris = _rectilinear_csg_to_tris(xs, ys, zs, _solid)
    meta = _write_binary_stl(out_path, tris, header="fab_cad.enclosure_primitives tolerance_coupon")
    meta["features"] = [name for name, *_ in slots] + ["alignment_lip_2p4x2p0"]
    meta["evidence"] = "E2_calc"
    return meta
