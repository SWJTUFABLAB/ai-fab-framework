#!/usr/bin/env python3
"""Zero-dependency parametric outdoor sealing / louver / gland / solar-mount
helpers (outdoor-weatherproof Wave 3-2, Track B).

Every function returns a plain dictionary with:

  * dimension fields in mm / deg / %,
  * ``gate_fields``      -- values that can be dropped straight into the matching
                            section of an ``outdoor-spec.json`` for
                            ``tools/fab_gates/outdoor_gate.py``,
  * ``rule_checks``      -- ``{rule_id: {"status", "value", "limit", "detail"}}``
                            evaluated with the same thresholds as the gate.

The gate thresholds are mirrored here as constants on purpose so this module
stays importable from ``tools/fab_cad`` without a cross-package import;
``test_outdoor_gate.py`` asserts the two copies stay identical.

Functions:
  oring_groove_spec()          ENV-SEAL-01 / 02 / 03, ENV-MAT-04
  stevenson_louver_spec()      ENV-DRIP-01
  cable_gland_and_drip_spec()  ENV-SEAL-04, ENV-DRIP-03
  solar_tilt_mount_spec()      ENV-DRIP-04
"""

from __future__ import annotations

import math
from typing import Any

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"
EPS = 1e-9

# Mirrors outdoor_gate.py (keep in sync; enforced by test_outdoor_gate.py).
COMPRESSION_PASS_MIN_PCT = 15.0
COMPRESSION_PASS_MAX_PCT = 30.0
COMPRESSION_HARD_FAIL_LOW_PCT = 10.0
COMPRESSION_HARD_FAIL_HIGH_PCT = 35.0
FILL_PASS_MIN_PCT = 60.0
FILL_PASS_MAX_PCT = 85.0
FILL_WARN_LOW_PCT = 50.0
FILL_HARD_FAIL_PCT = 90.0
BOLT_SPACING_PASS_MM = 45.0
BOLT_SPACING_HARD_FAIL_MM = 60.0
FLANGE_WALL_PASS_MM = 3.0
FLANGE_WALL_HARD_FAIL_MM = 2.4
LOUVER_ANGLE_PASS_MIN_DEG = 35.0
LOUVER_ANGLE_PASS_MAX_DEG = 55.0
LOUVER_ANGLE_HARD_FAIL_LOW_DEG = 30.0
LOUVER_OVERLAP_PASS_MM = 2.0
LOUVER_OVERLAP_HARD_FAIL_MM = 0.0
DRIP_LOOP_DROP_MIN_MM = 20.0
GROUND_CLEARANCE_PASS_MM = 150.0
GROUND_CLEARANCE_HARD_FAIL_MM = 50.0
SOLAR_TILT_PASS_DEG = 15.0
SOLAR_TILT_HARD_FAIL_DEG = 10.0

# Primitive-side design constants (not gate red lines).
GROOVE_DEPTH_ROUND_MM = 0.01      # printable / machinable resolution for the groove
LAND_MIN_MM = 1.5                 # material left on each side of the groove
LAND_PER_CORD = 0.75              # ... or 0.75 x cord diameter, whichever is larger
PG7_NOMINAL_HOLE_MM = 12.5        # PG7 panel cut-out
CABLE_BEND_RADIUS_FACTOR = 4.0    # minimum bend radius ~ 4 x cable OD for drip loops
SNOW_SLIDE_TILT_DEG = 15.0        # tilt at which dust / rain water slides off


def _r(value: float, digits: int = 3) -> float:
    return round(value, digits)


def _check(status: str, value: float, limit: str, detail: str) -> dict[str, Any]:
    return {"status": status, "value": _r(value), "limit": limit, "detail": detail}


def _band(value: float, pass_min: float, pass_max: float, fail_min: float, fail_max: float) -> str:
    if value < fail_min - EPS or value > fail_max + EPS:
        return FAIL
    return WARN if (value < pass_min - EPS or value > pass_max + EPS) else PASS


def _min_only(value: float, pass_min: float, fail_min: float) -> str:
    return FAIL if value < fail_min - EPS else (WARN if value < pass_min - EPS else PASS)


def _max_only(value: float, pass_max: float, fail_max: float) -> str:
    return FAIL if value > fail_max + EPS else (WARN if value > pass_max + EPS else PASS)


def _positive(name: str, value: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError("%s must be a positive number; got %r" % (name, value))
    if not math.isfinite(number) or number <= 0.0:
        raise ValueError("%s must be a positive number; got %r" % (name, value))
    return number


def oring_groove_spec(
    cord_dia_mm: float = 2.0,
    target_compression_pct: float = 25.0,
    target_fill_pct: float = 75.0,
    flange_wall_mm: float = 3.2,
    bolt_spacing_mm: float = 40.0,
    seal_material: str = "silicone",
) -> dict[str, Any]:
    """Rectangular O-ring groove for a static face seal (ENV-SEAL-01/02/03).

    groove_depth = cord_dia * (1 - compression)            -> ENV-SEAL-01
    groove_area  = cord_section_area / fill                 -> ENV-SEAL-02
    groove_width = groove_area / groove_depth

    Dimensions are rounded to 0.01 mm and the compression / fill ratios are
    recomputed from the rounded values so ``gate_fields`` always reproduces the
    numbers reported in ``rule_checks``.
    """
    cord = _positive("cord_dia_mm", cord_dia_mm)
    compression = float(target_compression_pct)
    fill = float(target_fill_pct)
    if not (COMPRESSION_PASS_MIN_PCT - EPS <= compression <= COMPRESSION_PASS_MAX_PCT + EPS):
        raise ValueError("target_compression_pct must be within %s-%s %% (ENV-SEAL-01); got %r"
                         % (COMPRESSION_PASS_MIN_PCT, COMPRESSION_PASS_MAX_PCT, target_compression_pct))
    if not (FILL_PASS_MIN_PCT - EPS <= fill <= FILL_PASS_MAX_PCT + EPS):
        raise ValueError("target_fill_pct must be within %s-%s %% (ENV-SEAL-02); got %r"
                         % (FILL_PASS_MIN_PCT, FILL_PASS_MAX_PCT, target_fill_pct))
    wall = _positive("flange_wall_mm", flange_wall_mm)
    bolt = _positive("bolt_spacing_mm", bolt_spacing_mm)
    material = str(seal_material).strip().lower()

    cord_area = math.pi * (cord / 2.0) ** 2
    depth = round(cord * (1.0 - compression / 100.0), 2)
    if depth <= 0.0:
        raise ValueError("groove depth rounds to zero; cord_dia_mm %r is too small for the printer" % cord_dia_mm)
    width = round((cord_area / (fill / 100.0)) / depth, 2)

    # Recompute from the manufacturable (rounded) dimensions.
    compression_real = (cord - depth) / cord * 100.0
    fill_real = cord_area / (width * depth) * 100.0
    land = max(LAND_MIN_MM, LAND_PER_CORD * cord)

    fill_status = FAIL if (fill_real > FILL_HARD_FAIL_PCT + EPS or fill_real < FILL_WARN_LOW_PCT - EPS) else (
        WARN if (fill_real < FILL_PASS_MIN_PCT - EPS or fill_real > FILL_PASS_MAX_PCT + EPS) else PASS)
    checks = {
        "ENV-SEAL-01": _check(_band(compression_real, COMPRESSION_PASS_MIN_PCT, COMPRESSION_PASS_MAX_PCT,
                                    COMPRESSION_HARD_FAIL_LOW_PCT, COMPRESSION_HARD_FAIL_HIGH_PCT),
                              compression_real, "15.0..30.0 %", "static compression from the rounded groove depth"),
        "ENV-SEAL-02": _check(fill_status, fill_real, "60.0..85.0 %", "cord section area / groove area"),
        "ENV-SEAL-03": None,  # filled below (two criteria)
    }
    spacing_status = _max_only(bolt, BOLT_SPACING_PASS_MM, BOLT_SPACING_HARD_FAIL_MM)
    wall_status = _min_only(wall, FLANGE_WALL_PASS_MM, FLANGE_WALL_HARD_FAIL_MM)
    checks["ENV-SEAL-03"] = {
        "status": FAIL if FAIL in (spacing_status, wall_status) else (WARN if WARN in (spacing_status, wall_status) else PASS),
        "value": {"bolt_spacing_mm": _r(bolt), "flange_wall_mm": _r(wall)},
        "limit": "bolt_spacing_mm <= 45.0 mm; flange_wall_mm >= 3.0 mm",
        "detail": {"bolt_spacing": spacing_status, "flange_wall": wall_status},
    }
    fits = width >= cord - EPS
    if not fits:
        checks["ENV-SEAL-02"]["detail"] += " (groove narrower than the cord)"

    return {
        "kind": "oring_rectangular_groove",
        "cord_dia_mm": _r(cord),
        "cord_section_area_mm2": _r(cord_area),
        "groove_depth_mm": depth,
        "groove_width_mm": width,
        "groove_area_mm2": _r(width * depth),
        "compression_pct": _r(compression_real),
        "fill_pct": _r(fill_real),
        "groove_wider_than_cord": fits,
        "flange_wall_mm": _r(wall),
        "min_flange_width_mm": _r(width + 2.0 * land),
        "min_land_each_side_mm": _r(land),
        "bolt_spacing_mm": _r(bolt),
        "max_bolt_spacing_mm": BOLT_SPACING_PASS_MM,
        "seal_material": material,
        "gate_fields": {
            "cord_dia_mm": _r(cord),
            "groove_depth_mm": depth,
            "groove_width_mm": width,
            "seal_material": material,
            "bolt_spacing_mm": _r(bolt),
            "flange_wall_mm": _r(wall),
        },
        "rule_checks": checks,
    }


def stevenson_louver_spec(
    inner_dia_mm: float = 65.0,
    louver_angle_deg: float = 45.0,
    blade_thickness_mm: float = 2.0,
    vertical_pitch_mm: float = 10.0,
    ring_width_mm: float = 14.0,
) -> dict[str, Any]:
    """Stacked inclined blades of a Stevenson-screen radiation shield (ENV-DRIP-01).

    Geometry (angle measured from the horizontal): every blade spans the ring
    width, so its slope length is ring_width / cos(angle).

      blade_width_mm      = ring_width / cos(angle)                 (slope length)
      horizontal_proj     = blade_width * cos(angle) + t * sin(angle)
      vertical_proj       = blade_width * sin(angle) + t * cos(angle)   (single layer height)
      louver_overlap_mm   = vertical_proj - vertical_pitch

    A positive overlap means no straight vertical line of sight between two
    blades; the gate requires >= 2.0 mm.
    """
    inner_dia = _positive("inner_dia_mm", inner_dia_mm)
    angle = float(louver_angle_deg)
    thickness = _positive("blade_thickness_mm", blade_thickness_mm)
    pitch = _positive("vertical_pitch_mm", vertical_pitch_mm)
    ring = _positive("ring_width_mm", ring_width_mm)
    if not (0.0 < angle < 90.0):
        raise ValueError("louver_angle_deg must be between 0 and 90 (exclusive); got %r" % louver_angle_deg)

    theta = math.radians(angle)
    blade_width = ring / math.cos(theta)
    horizontal = blade_width * math.cos(theta) + thickness * math.sin(theta)
    vertical = blade_width * math.sin(theta) + thickness * math.cos(theta)
    overlap = vertical - pitch
    sight_gap = pitch - vertical          # > 0: a vertical rain path exists

    angle_status = _band(angle, LOUVER_ANGLE_PASS_MIN_DEG, LOUVER_ANGLE_PASS_MAX_DEG,
                         LOUVER_ANGLE_HARD_FAIL_LOW_DEG, 90.0)
    if angle > LOUVER_ANGLE_PASS_MAX_DEG + EPS:
        angle_status = WARN
    overlap_status = _min_only(overlap, LOUVER_OVERLAP_PASS_MM, LOUVER_OVERLAP_HARD_FAIL_MM)
    checks = {
        "ENV-DRIP-01": {
            "status": FAIL if FAIL in (angle_status, overlap_status) else (WARN if WARN in (angle_status, overlap_status) else PASS),
            "value": {"louver_angle_deg": _r(angle), "louver_overlap_mm": _r(overlap)},
            "limit": "louver_angle_deg 35.0..55.0; louver_overlap_mm >= 2.0",
            "detail": {"angle": angle_status, "overlap": overlap_status},
        }
    }
    return {
        "kind": "stevenson_louver_stack",
        "inner_dia_mm": _r(inner_dia),
        "inner_circumference_mm": _r(math.pi * inner_dia),
        "louver_angle_deg": _r(angle),
        "blade_thickness_mm": _r(thickness),
        "blade_width_mm": _r(blade_width),
        "blade_horizontal_projection_mm": _r(horizontal),
        "blade_vertical_projection_mm": _r(vertical),
        "vertical_pitch_mm": _r(pitch),
        "louver_overlap_mm": _r(overlap),
        "vertical_sight_gap_mm": _r(sight_gap),
        "blade_layer_height_mm": _r(vertical),
        "max_pitch_for_2mm_overlap_mm": _r(vertical - LOUVER_OVERLAP_PASS_MM),
        "ring_width_mm": _r(ring),
        "gate_fields": {
            "louver_angle_deg": _r(angle),
            "louver_overlap_mm": _r(overlap),
        },
        "rule_checks": checks,
    }


def cable_gland_and_drip_spec(
    cable_od_mm: float = 4.8,
    gland_min_od_mm: float = 3.5,
    gland_max_od_mm: float = 6.5,
    mounting_hole_mm: float = 12.5,
    drip_drop_mm: float = 25.0,
) -> dict[str, Any]:
    """PG7-style cable gland clamping check and drip-loop geometry (ENV-SEAL-04, ENV-DRIP-03).

      clamp_margin_mm        = min(cable_od - gland_min, gland_max - cable_od)   (>= 0 required)
      bend_radius_min_mm     = 4 x cable_od
      extra_cable_length_mm  ~ 2 x drop + pi x bend_radius   (cable needed to form the U)
    """
    cable = _positive("cable_od_mm", cable_od_mm)
    g_min = _positive("gland_min_od_mm", gland_min_od_mm)
    g_max = _positive("gland_max_od_mm", gland_max_od_mm)
    hole = _positive("mounting_hole_mm", mounting_hole_mm)
    drop = float(drip_drop_mm)
    if not math.isfinite(drop) or drop < 0.0:
        raise ValueError("drip_drop_mm must be >= 0; got %r" % drip_drop_mm)
    if g_min > g_max + EPS:
        raise ValueError("gland range inverted: min %r > max %r" % (gland_min_od_mm, gland_max_od_mm))

    margin = min(cable - g_min, g_max - cable)
    gland_status = PASS if margin >= 0.0 - EPS else FAIL
    drop_status = _min_only(drop, DRIP_LOOP_DROP_MIN_MM, DRIP_LOOP_DROP_MIN_MM)
    bend_radius = CABLE_BEND_RADIUS_FACTOR * cable
    checks = {
        "ENV-SEAL-04": _check(gland_status, margin, "gland_min_od_mm <= cable_od_mm <= gland_max_od_mm",
                              "round jacket cable assumed; clamp margin from the nearest range end"),
        "ENV-DRIP-03": _check(drop_status, drop, ">= 20.0 mm", "bottom entry with a downward drip loop"),
    }
    return {
        "kind": "cable_gland_and_drip_loop",
        "cable_od_mm": _r(cable),
        "gland_min_od_mm": _r(g_min),
        "gland_max_od_mm": _r(g_max),
        "gland_clamp_margin_mm": _r(margin),
        "gland_range_mm": _r(g_max - g_min),
        "gland_fit": gland_status == PASS,
        "mounting_hole_mm": _r(hole),
        "nominal_pg7_hole_mm": PG7_NOMINAL_HOLE_MM,
        "mounting_hole_is_pg7": abs(hole - PG7_NOMINAL_HOLE_MM) <= 0.5,
        "drip_loop_drop_mm": _r(drop),
        "bend_radius_min_mm": _r(bend_radius),
        "extra_cable_length_mm": _r(2.0 * drop + math.pi * bend_radius),
        "cable_entry_orientation": "bottom",
        "gate_fields": {
            "cable_gland_present": True,
            "cable_od_mm": _r(cable),
            "gland_min_od_mm": _r(g_min),
            "gland_max_od_mm": _r(g_max),
            "round_jacket_cable": True,
            "cable_entry_orientation": "bottom",
            "drip_loop_declared": True,
            "drip_loop_drop_mm": _r(drop),
        },
        "rule_checks": checks,
    }


def solar_tilt_mount_spec(
    tilt_deg: float = 25.0,
    panel_w_mm: float = 130.0,
    panel_h_mm: float = 110.0,
    ground_clearance_mm: float = 200.0,
) -> dict[str, Any]:
    """Tilted solar panel support envelope (ENV-DRIP-04).

    The panel is hinged on its lower edge; tilt is measured from the horizontal.

      footprint depth  = panel_h * cos(tilt)          (horizontal projection)
      front/back leg height difference = panel_h * sin(tilt)
      top edge height   = ground_clearance + panel_h * sin(tilt)
    """
    tilt = float(tilt_deg)
    width = _positive("panel_w_mm", panel_w_mm)
    height = _positive("panel_h_mm", panel_h_mm)
    clearance = _positive("ground_clearance_mm", ground_clearance_mm)
    if not (0.0 <= tilt <= 90.0):
        raise ValueError("tilt_deg must be within 0..90; got %r" % tilt_deg)

    theta = math.radians(tilt)
    footprint_depth = height * math.cos(theta)
    leg_diff = height * math.sin(theta)
    tilt_status = FAIL if tilt < SOLAR_TILT_HARD_FAIL_DEG - EPS else (WARN if tilt < SOLAR_TILT_PASS_DEG - EPS else PASS)
    clearance_status = _min_only(clearance, GROUND_CLEARANCE_PASS_MM, GROUND_CLEARANCE_HARD_FAIL_MM)
    checks = {
        "ENV-DRIP-04": {
            "status": FAIL if FAIL in (tilt_status, clearance_status) else (WARN if WARN in (tilt_status, clearance_status) else PASS),
            "value": {"solar_tilt_deg": _r(tilt), "ground_clearance_mm": _r(clearance)},
            "limit": "solar_tilt_deg >= 15.0; ground_clearance_mm >= 150.0",
            "detail": {"tilt": tilt_status, "clearance": clearance_status},
        }
    }
    return {
        "kind": "solar_tilt_mount",
        "tilt_deg": _r(tilt),
        "panel_w_mm": _r(width),
        "panel_h_mm": _r(height),
        "panel_slope_length_mm": _r(height),
        "panel_horizontal_projection_mm": _r(footprint_depth),
        "panel_vertical_projection_mm": _r(leg_diff),
        "footprint_mm": {"width": _r(width), "depth": _r(footprint_depth)},
        "front_back_leg_height_diff_mm": _r(leg_diff),
        "top_edge_height_mm": _r(clearance + leg_diff),
        "ground_clearance_mm": _r(clearance),
        "snow_slide_tilt_ok": tilt >= SNOW_SLIDE_TILT_DEG - EPS,
        "gate_fields": {
            "has_solar_panel": True,
            "solar_tilt_deg": _r(tilt),
            "ground_clearance_mm": _r(clearance),
        },
        "rule_checks": checks,
    }
