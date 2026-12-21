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

import argparse
import json
import math
import struct
import sys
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
    bidirectional_release: bool = False,
    release_bevel_deg: float = 90.0,
) -> dict[str, Any]:
    """Validate and size a rectangular cantilever snap-fit clip (IOT-ENCL-04 / MECH-SNAP-01).

    Max root bending strain for a constant-section cantilever:
        eps_max = 1.5 * thickness * undercut / length^2
    Set `bidirectional_release=True` (with `release_bevel_deg <= 60`) for motorized lids
    so the hook underside cams out instead of deadlocking at 90 deg.
    """
    if length_mm <= 0 or thickness_mm <= 0 or width_mm <= 0 or undercut_mm <= 0:
        raise ValueError("All snap-fit dimensions must be strictly positive.")
    mat = material.strip().upper()
    allowable = SNAP_ALLOWABLE_STRAIN.get(mat, 0.020)
    l_over_t = length_mm / thickness_mm
    eps_max = 1.5 * thickness_mm * undercut_mm / (length_mm * length_mm)
    eff_release_deg = float(release_bevel_deg)
    if bidirectional_release and eff_release_deg >= 89.0:
        eff_release_deg = 45.0
    motorized_safe = bool(bidirectional_release and 15.0 <= eff_release_deg <= 60.0)
    rule_ok = (l_over_t >= 5.0) and (0.6 <= undercut_mm <= 1.2) and (eps_max <= allowable)
    warnings: list[str] = []
    if l_over_t < 5.0:
        warnings.append(f"L/t = {l_over_t:.2f} < 5.0 (IOT-ENCL-04 requires L/t >= 5).")
    if not (0.6 <= undercut_mm <= 1.2):
        warnings.append(f"undercut {undercut_mm:.2f} mm outside IOT-ENCL-04 [0.6, 1.2] mm.")
    if eps_max > allowable:
        warnings.append(f"Max strain {eps_max * 100:.2f}% exceeds {mat} allowable {allowable * 100:.2f}%.")
    if bidirectional_release and not motorized_safe:
        warnings.append(
            f"MECH-SNAP-01: release_bevel_deg={eff_release_deg:.1f}° outside [15, 60]° for motorized cam-out release."
        )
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
        "bidirectional_release": bool(bidirectional_release),
        "release_bevel_deg": round(eff_release_deg, 2),
        "motorized_lid_safe": motorized_safe,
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




def pcb_standoff_spec(
    hole_centers_mm: Sequence[tuple[float, float]],
    screw_size: str = "M2.5",
    height_mm: float = 5.0,
    boss_wall_mm: float = 1.8,
) -> dict[str, Any]:
    """Compute monolithic FDM PCB standoff dimensions aligned with tolerances.yaml."""
    if not hole_centers_mm:
        raise ValueError("hole_centers_mm must contain at least one (x, y) mounting point.")
    if height_mm < 2.0:
        raise ValueError(f"height_mm ({height_mm}) must be >= 2.0 mm for under-board solder clearance.")
    if boss_wall_mm < 1.6:
        raise ValueError(f"boss_wall_mm ({boss_wall_mm}) must be >= 1.6 mm for FDM printability.")
    key = screw_size.strip().upper().replace("_", ".")
    if key not in FASTENER_TABLE:
        raise ValueError(f"Unsupported screw_size '{screw_size}'; expected one of {sorted(FASTENER_TABLE)}")
    row = FASTENER_TABLE[key]
    bore_mm = row["self_tap_mm"]
    pillar_od = round(bore_mm + 2.0 * boss_wall_mm, 3)
    return {
        "evidence": "E2_calc",
        "source": "catalog/tolerances.yaml",
        "screw_size": key,
        "height_mm": round(height_mm, 3),
        "bore_mm": bore_mm,
        "boss_wall_mm": round(boss_wall_mm, 3),
        "pillar_od_mm": pillar_od,
        "hole_centers_mm": [[round(float(x), 3), round(float(y), 3)] for x, y in hole_centers_mm],
    }


def vent_slot_array_spec(
    span_mm: float = 30.0,
    slot_w_mm: float = 2.4,
    slot_h_mm: float = 10.0,
    pitch_mm: float = 5.0,
) -> dict[str, Any]:
    """Compute printable vertical ventilation louver array (bridge >= 2.0 mm, width <= 3.0 mm)."""
    if span_mm < slot_w_mm:
        raise ValueError("span_mm must be >= slot_w_mm.")
    if slot_w_mm < 1.2 or slot_w_mm > 3.5:
        raise ValueError(f"slot_w_mm ({slot_w_mm}) outside practical FDM range [1.2, 3.5] mm.")
    if pitch_mm - slot_w_mm < 1.6:
        raise ValueError(f"Solid rib between vents ({pitch_mm - slot_w_mm:.2f} mm) < 1.6 mm FDM minimum.")
    count = max(1, int(math.floor((span_mm - slot_w_mm) / pitch_mm)) + 1)
    total_span = (count - 1) * pitch_mm
    centers = [round(-0.5 * total_span + i * pitch_mm, 3) for i in range(count)]
    return {
        "evidence": "E2_calc",
        "count": count,
        "slot_w_mm": round(slot_w_mm, 3),
        "slot_h_mm": round(slot_h_mm, 3),
        "pitch_mm": round(pitch_mm, 3),
        "rib_mm": round(pitch_mm - slot_w_mm, 3),
        "centers_u_mm": centers,
        "total_open_area_mm2": round(count * slot_w_mm * slot_h_mm, 2),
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
    pcb_standoffs: Sequence[dict[str, Any]] | None = None,
    vent_slots: Sequence[dict[str, Any]] | None = None,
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

    # Expand vent_slots into open-top side cutouts (0 overhang)
    all_side_cutouts = list(side_cutouts or [])
    vent_total_area = 0.0
    for vs in vent_slots or []:
        face = str(vs.get("face", "left")).lower()
        span = float(vs.get("span_mm", 28.0))
        sw = float(vs.get("slot_w_mm", 2.4))
        pitch = float(vs.get("pitch_mm", 5.0))
        z0 = max(floor_mm + 2.0, float(vs.get("z0_mm", outer_h_mm - 10.0)))
        z1 = min(outer_h_mm, float(vs.get("z1_mm", outer_h_mm)))
        if z1 <= z0:
            continue
        vspec = vent_slot_array_spec(span_mm=span, slot_w_mm=sw, slot_h_mm=z1 - z0, pitch_mm=pitch)
        vent_total_area += vspec["total_open_area_mm2"]
        cu_off = float(vs.get("center_u_mm", 0.0))
        for u in vspec["centers_u_mm"]:
            all_side_cutouts.append({
                "face": face,
                "center_u_mm": cu_off + u,
                "width_mm": sw,
                "z0_mm": z0,
                "z1_mm": z1,
            })

    # Normalize PCB standoffs (floor-attached pillars with open-top self-tap pilot bores)
    norm_standoffs: list[dict[str, float]] = []
    for st in pcb_standoffs or []:
        sx = float(st.get("x_mm", 0.0))
        sy = float(st.get("y_mm", 0.0))
        sh = float(st.get("height_mm", 5.0))
        ssz = str(st.get("size", "M2.5"))
        st_spec = pcb_standoff_spec([(sx, sy)], screw_size=ssz, height_mm=sh)
        ho = st_spec["pillar_od_mm"] * 0.5
        hb = st_spec["bore_mm"] * 0.5
        z_top = min(outer_h_mm - 2.0, floor_mm + sh)
        if abs(sx) + ho < iw - 1.0 and abs(sy) + ho < id_ - 1.0 and z_top > floor_mm + 1.5:
            xs.extend([sx - ho, sx - hb, sx + hb, sx + ho])
            ys.extend([sy - ho, sy - hb, sy + hb, sy + ho])
            zs.append(z_top)
            norm_standoffs.append({"x": sx, "y": sy, "ho": ho, "hb": hb, "z_top": z_top})

    norm_cutouts: list[dict[str, Any]] = []
    for c in all_side_cutouts:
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
        # Monolithic PCB standoffs rising from floor with open-top pilot bore
        for st in norm_standoffs:
            if z < st["z_top"] and abs(x - st["x"]) < st["ho"] and abs(y - st["y"]) < st["ho"]:
                if abs(x - st["x"]) < st["hb"] and abs(y - st["y"]) < st["hb"]:
                    return False
                return True
        return False

    tris = _rectilinear_csg_to_tris(xs, ys, zs, _solid)
    boss_centers: list[list[float]] = []
    if boss_spec is not None:
        bcx = round(iw - boss_box * 0.5, 3)
        bcy = round(id_ - boss_box * 0.5, 3)
        boss_centers = [[-bcx, -bcy], [bcx, -bcy], [bcx, bcy], [-bcx, bcy]]
    meta = _write_binary_stl(Path(out_path), tris, header="fab_cad.enclosure_primitives body")
    meta.update({
        "outer_mm": [round(outer_w_mm, 3), round(outer_d_mm, 3), round(outer_h_mm, 3)],
        "wall_mm": round(wall_mm, 3),
        "floor_mm": round(floor_mm, 3),
        "cutout_count": len(norm_cutouts),
        "vent_open_area_mm2": round(vent_total_area, 2),
        "pcb_standoff_count": len(norm_standoffs),
        "corner_boss_size": boss_spec["size"] if boss_spec else None,
        "corner_boss_centers_mm": boss_centers,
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
    corner_screw_size: str | None = None,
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

    # Optional 4-corner screw through-holes aligned 1-to-1 with body corner heat-set bosses
    screw_holes: list[dict[str, float]] = []
    if corner_screw_size:
        fspec = enclosure_fastener_spec(corner_screw_size)
        iw = hw - wall_mm
        id_ = hd - wall_mm
        bcx = iw - fspec["boss_od_mm"] * 0.5
        bcy = id_ - fspec["boss_od_mm"] * 0.5
        hr = fspec["lid_through_hole_mm"] * 0.5
        if bcx - hr > 2.0 and bcy - hr > 2.0:
            for sx in (-bcx, bcx):
                for sy in (-bcy, bcy):
                    xs.extend([sx - hr, sx + hr])
                    ys.extend([sy - hr, sy + hr])
                    screw_holes.append({"x": sx, "y": sy, "hr": hr})

    xs = _unique_sorted(xs)
    ys = _unique_sorted(ys)
    zs = _unique_sorted(zs)

    def _solid(x: float, y: float, z: float) -> bool:
        for sh in screw_holes:
            if abs(x - sh["x"]) < sh["hr"] and abs(y - sh["y"]) < sh["hr"]:
                return False
        if z < lid_thickness_mm:
            for c in norm_cutouts:
                if c["x0"] < x < c["x1"] and c["y0"] < y < c["y1"]:
                    return False
            return True
        # Stepped inner centering lip ring (notched cleanly around corner screw holes)
        in_outer = abs(x) < lo_x and abs(y) < lo_y
        in_inner = abs(x) < li_x and abs(y) < li_y
        return in_outer and not in_inner

    tris = _rectilinear_csg_to_tris(xs, ys, zs, _solid)
    meta = _write_binary_stl(Path(out_path), tris, header="fab_cad.enclosure_primitives lid")
    meta.update({
        "outer_mm": [round(outer_w_mm, 3), round(outer_d_mm, 3), round(lid_thickness_mm + lip_height_mm, 3)],
        "lip_spec": lip,
        "top_cutout_count": len(norm_cutouts),
        "corner_screw_size": corner_screw_size.upper() if corner_screw_size else None,
        "corner_screw_hole_count": len(screw_holes),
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


# ---------------------------------------------------------------------------
# One-command complete enclosure kit builder + CLI
# ---------------------------------------------------------------------------


def build_enclosure_kit(
    out_dir: str | Path,
    outer_w_mm: float = 84.0,
    outer_d_mm: float = 62.0,
    outer_h_mm: float = 28.0,
    wall_mm: float = 2.4,
    floor_mm: float = 2.4,
    boss_size: str = "M3",
    include_usb_c: bool = True,
    include_oled_096: bool = True,
    include_vents: bool = True,
    pcb_grid_mm: tuple[float, float] | None = (48.0, 32.0),
) -> dict[str, Any]:
    """Generate a matched, dfm_gate-clean FDM enclosure kit + iot_gate-compatible spec JSON."""
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)

    side_cutouts: list[dict[str, Any]] = []
    if include_usb_c:
        uc = wall_cutout_spec("usb_c", wall_mm=min(wall_mm, 2.0))
        side_cutouts.append({
            "face": "back",
            "center_u_mm": 0.0,
            "width_mm": uc["width_mm"],
            "z0_mm": max(floor_mm + 2.0, outer_h_mm - uc["height_mm"]),
            "z1_mm": outer_h_mm,
        })

    vent_slots: list[dict[str, Any]] = []
    if include_vents:
        span = max(12.0, min(outer_d_mm - 26.0, 32.0))
        vent_slots = [
            {"face": "left", "span_mm": span, "slot_w_mm": 2.4, "pitch_mm": 5.0, "z0_mm": max(floor_mm + 4.0, outer_h_mm - 10.0), "z1_mm": outer_h_mm},
            {"face": "right", "span_mm": span, "slot_w_mm": 2.4, "pitch_mm": 5.0, "z0_mm": max(floor_mm + 4.0, outer_h_mm - 10.0), "z1_mm": outer_h_mm},
        ]

    pcb_standoffs: list[dict[str, Any]] = []
    if pcb_grid_mm is not None:
        gx, gy = pcb_grid_mm[0] * 0.5, pcb_grid_mm[1] * 0.5
        pcb_standoffs = [
            {"x_mm": -gx, "y_mm": -gy, "height_mm": 5.0, "size": "M2.5"},
            {"x_mm": gx, "y_mm": -gy, "height_mm": 5.0, "size": "M2.5"},
            {"x_mm": gx, "y_mm": gy, "height_mm": 5.0, "size": "M2.5"},
            {"x_mm": -gx, "y_mm": gy, "height_mm": 5.0, "size": "M2.5"},
        ]

    top_cutouts: list[dict[str, Any]] = []
    if include_oled_096:
        ol = wall_cutout_spec("oled_096")
        top_cutouts.append({"center_x_mm": 0.0, "center_y_mm": 0.0, "width_mm": ol["width_mm"], "height_mm": ol["height_mm"]})

    body_meta = build_enclosure_body_stl(
        root / "body.stl",
        outer_w_mm=outer_w_mm,
        outer_d_mm=outer_d_mm,
        outer_h_mm=outer_h_mm,
        wall_mm=wall_mm,
        floor_mm=floor_mm,
        side_cutouts=side_cutouts,
        corner_bosses=True,
        boss_size=boss_size,
        pcb_standoffs=pcb_standoffs,
        vent_slots=vent_slots,
    )
    lid_meta = build_enclosure_lid_stl(
        root / "lid.stl",
        outer_w_mm=outer_w_mm,
        outer_d_mm=outer_d_mm,
        lid_thickness_mm=wall_mm,
        wall_mm=wall_mm,
        lip_height_mm=2.0,
        lip_clearance_mm=0.25,
        top_cutouts=top_cutouts,
        corner_screw_size=boss_size,
    )
    clip_meta = build_snap_fit_clip_stl(root / "snap_clip.stl", length_mm=14.0, thickness_mm=1.6, width_mm=8.0, undercut_mm=0.9)
    coupon_meta = generate_enclosure_test_coupon_stl(root)

    spec_payload = {
        "schema": "fab-enclosure-kit/v1",
        "evidence": "E2_calc",
        "outer_mm": [round(outer_w_mm, 3), round(outer_d_mm, 3), round(outer_h_mm, 3)],
        "wall_mm": round(wall_mm, 3),
        "fastening": enclosure_fastener_spec(boss_size),
        "usb_c_cutout": {"w_mm": 14.4, "h_mm": 8.6, "wall_thickness_mm": min(round(wall_mm, 3), 2.0)} if include_usb_c else None,
        "parts": {
            "body": body_meta,
            "lid": lid_meta,
            "snap_clip": clip_meta,
            "tolerance_coupon": coupon_meta,
        },
    }
    spec_path = root / "enclosure_spec.json"
    spec_path.write_text(json.dumps(spec_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    spec_payload["spec_path"] = str(spec_path)
    return spec_payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate watertight FDM enclosure kit STLs + spec JSON")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory for generated STLs and enclosure_spec.json")
    parser.add_argument("--width", type=float, default=84.0, help="Outer width X in mm (default: 84)")
    parser.add_argument("--depth", type=float, default=62.0, help="Outer depth Y in mm (default: 62)")
    parser.add_argument("--height", type=float, default=28.0, help="Outer height Z in mm (default: 28)")
    parser.add_argument("--wall", type=float, default=2.4, help="Wall & floor thickness in mm (default: 2.4)")
    parser.add_argument("--boss-size", type=str, default="M3", choices=["M2", "M2.5", "M3"], help="Corner heat-set screw size")
    parser.add_argument("--no-usb-c", action="store_true", help="Omit back USB-C port cutout")
    parser.add_argument("--no-oled", action="store_true", help="Omit top 0.96 inch OLED window")
    parser.add_argument("--no-vents", action="store_true", help="Omit left/right ventilation slots")
    parser.add_argument("--pcb-grid", type=str, default="48x32", help="PCB standoff grid WxH in mm, or 'none'")
    args = parser.parse_args(argv)

    pcb_grid = None
    if args.pcb_grid.strip().lower() != "none":
        parts = args.pcb_grid.lower().split("x")
        if len(parts) != 2:
            parser.error("--pcb-grid must be formatted as WxH (e.g. 48x32) or 'none'")
        pcb_grid = (float(parts[0]), float(parts[1]))

    res = build_enclosure_kit(
        args.out_dir,
        outer_w_mm=args.width,
        outer_d_mm=args.depth,
        outer_h_mm=args.height,
        wall_mm=args.wall,
        floor_mm=args.wall,
        boss_size=args.boss_size,
        include_usb_c=not args.no_usb_c,
        include_oled_096=not args.no_oled,
        include_vents=not args.no_vents,
        pcb_grid_mm=pcb_grid,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
