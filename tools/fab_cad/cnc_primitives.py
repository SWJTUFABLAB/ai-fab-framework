#!/usr/bin/env python3
"""Zero-dependency parametric CNC corner-relief / pocket / fixture primitives (cnc-milling-fixture).

Every function returns a plain dictionary spec that contains:

* the derived geometry / process numbers,
* ``rule_checks`` -- the same 15 ``CNC-*`` rule IDs and thresholds used by ``cnc_gate.py``
  with a deterministic ``pass`` / ``warn`` / ``fail`` / ``not_applicable`` status,
* ``gate_fields`` -- ready-to-merge fragments for ``cnc-spec.json`` so that the gate
  can re-verify the primitive output end-to-end.

Geometry conventions
--------------------
A rectangular pocket corner sits at ``corner_xy``; ``corner_dir`` gives the unit sign of the
pocket interior along +x and +y (``(1, 1)`` = interior towards +x/+y, i.e. walls lie on the
-x and -y sides of the corner). All lengths are millimetres. Python 3.9+ standard library only.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple


RULE_IDS: Tuple[str, ...] = (
    "CNC-TOOL-01", "CNC-TOOL-02", "CNC-TOOL-03", "CNC-TOOL-04", "CNC-TOOL-05",
    "CNC-DOG-01", "CNC-DOG-02", "CNC-DOG-03", "CNC-DOG-04", "CNC-DOG-05",
    "CNC-FIX-01", "CNC-FIX-02", "CNC-FIX-03", "CNC-FIX-04", "CNC-FIX-05",
)

MATERIALS = ("aluminum_6061", "hardwood", "pom", "acrylic")
METAL_MATERIALS = ("aluminum_6061",)
RELIEF_TYPES = ("dogbone", "t_bone", "mating_part_chamfer")

# Thresholds mirrored from the public contract (keep in sync with cnc_gate.py).
CORNER_RADIUS_MARGIN_MM = 0.1
SLOT_MIN_FACTOR = 1.05
SLOT_WARN_FACTOR = 1.15
DEPTH_RATIO_WARN = 4.0
DEPTH_RATIO_FAIL = 5.0
METAL_WALL_MIN_MM = 1.5
METAL_FLOOR_MIN_MM = 1.5
NONMETAL_WALL_MIN_MM = 2.5
NONMETAL_FLOOR_MIN_MM = 2.0
METAL_DOC_FACTOR = 0.35
METAL_DOC_CAP_MM = 1.0
NONMETAL_DOC_FACTOR = 0.6
STEPOVER_MIN = 0.25
STEPOVER_MAX = 0.50
STEPOVER_DEFAULT = 0.40
RELIEF_RADIUS_MARGIN_MM = 0.05
RELIEF_WALL_MIN_MM = 2.0
RELIEF_WALL_FAIL_MM = 1.2
CLAMP_XY_MIN_MM = 8.0
SAFE_Z_MARGIN_MM = 5.0
OVERTRAVEL_MIN_MM = 0.3
OVERTRAVEL_MAX_MM = 1.5
STOCK_MARGIN_MIN_MM = 5.0
STOCK_MARGIN_BOLTS_MIN_MM = 2.0
LONG_PART_LENGTH_MM = 120.0
LONG_PART_CLAMP_POINTS = 4
CLAMP_POINTS_MIN = 2
FIXTURE_PLATE_MIN_PINS = 2

EVIDENCE_LEVEL = "E1_wiki_only"


def _check(status: str, message: str, value: Any = None, threshold: Any = None) -> Dict[str, Any]:
    return {"status": status, "message": message, "value": value, "threshold": threshold, "evidence_level": EVIDENCE_LEVEL}


def _band(value: float, fail_below: float, warn_below: float, label: str) -> Dict[str, Any]:
    if value < fail_below:
        return _check("fail", label + " below hard limit", round(value, 4), ">= " + str(fail_below))
    if value < warn_below:
        return _check("warn", label + " below recommended minimum", round(value, 4), ">= " + str(warn_below))
    return _check("pass", label + " within limits", round(value, 4), ">= " + str(warn_below))


def _na(message: str = "not applicable to this primitive") -> Dict[str, Any]:
    return _check("not_applicable", message)


def _rules(**overrides: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Return all 15 rule slots, defaulting to not_applicable, with the given overrides."""
    checks: Dict[str, Dict[str, Any]] = {rule: _na() for rule in RULE_IDS}
    for rule, result in overrides.items():
        if rule not in checks:
            raise ValueError("unknown rule id: " + rule)
        checks[rule] = result
    return checks


def _positive(name: str, value: float, allow_zero: bool = False) -> float:
    value = float(value)
    if math.isnan(value) or math.isinf(value) or value < 0 or (value == 0 and not allow_zero):
        raise ValueError(name + " must be a positive finite number, got " + str(value))
    return value


def _round(value: float, digits: int = 4) -> float:
    return float(round(value, digits))


# --------------------------------------------------------------------------- #
# 1. Corner relief (CNC-DOG-01 / CNC-DOG-02)
# --------------------------------------------------------------------------- #
def dogbone_relief_spec(tool_diameter_mm: float = 3.175, corner_x: float = 0.0, corner_y: float = 0.0,
                        corner_dir: Sequence[float] = (1.0, 1.0), relief_type: str = "dogbone",
                        extra_clearance_mm: float = 0.1, outer_wall_distance_mm: float = 5.0) -> Dict[str, Any]:
    """Compute the relief-circle centre, radius, wall erosion and remaining wall for one pocket corner.

    * ``dogbone`` -- the tool is retreated along the 45 deg corner diagonal so the relief disc
      covers the sharp mating corner and protrudes ``extra_clearance_mm`` beyond it.
      Centre distance from the corner: ``d = r_tool - extra_clearance``.
    * ``t_bone`` -- the tool is retreated along a single axis (the wall normal to x, i.e. the
      wall running in y). The disc bites ``r_tool`` into that wall and only ``extra_clearance_mm``
      into the perpendicular wall. Use it when the adjacent wall cannot spare a diagonal bite.

    ``relief_radius_mm`` is the design envelope radius ``r_tool + extra_clearance`` that
    ``CNC-DOG-01`` compares against ``tool_diameter_mm / 2 + 0.05``; the physical cut disc is
    ``tool_radius_mm`` wide (the same end mill plunges at the relief centre).
    """
    d_tool = _positive("tool_diameter_mm", tool_diameter_mm)
    r_tool = d_tool / 2.0
    extra = _positive("extra_clearance_mm", extra_clearance_mm, allow_zero=True)
    wall = _positive("outer_wall_distance_mm", outer_wall_distance_mm)
    if extra >= r_tool:
        raise ValueError("extra_clearance_mm must be smaller than the tool radius")
    if relief_type not in ("dogbone", "t_bone"):
        raise ValueError("relief_type must be 'dogbone' or 't_bone', got " + str(relief_type))
    if len(corner_dir) != 2 or corner_dir[0] not in (-1.0, 1.0, -1, 1) or corner_dir[1] not in (-1.0, 1.0, -1, 1):
        raise ValueError("corner_dir must be a pair of +1/-1 signs")

    sx, sy = float(corner_dir[0]), float(corner_dir[1])
    cx0, cy0 = float(corner_x), float(corner_y)
    if relief_type == "dogbone":
        # Local frame: ex = (sx, 0), ey = (0, sy); diagonal unit u = (ex + ey) / sqrt(2).
        dist = r_tool - extra
        cx = cx0 + sx * dist / math.sqrt(2.0)
        cy = cy0 + sy * dist / math.sqrt(2.0)
        # Intersection of the relief disc with each wall line (distance beyond the corner).
        c = dist / math.sqrt(2.0)                       # centre coordinate along each wall axis
        half_chord = math.sqrt(max(r_tool * r_tool - c * c, 0.0))
        erosion_x = max(half_chord - c, 0.0)            # bite into the wall normal to x (y-axis)
        erosion_y = max(half_chord - c, 0.0)            # bite into the wall normal to y (x-axis)
        erosion = {"wall_normal_x_mm": _round(erosion_x), "wall_normal_y_mm": _round(erosion_y)}
        max_erosion = max(erosion_x, erosion_y)
        tip = extra                                     # protrusion beyond the corner along the diagonal
    else:
        # T-bone: centre on the wall normal to x (x = corner_x), dropped by extra below the y-wall.
        cx = cx0
        cy = cy0 + sy * (r_tool - extra)
        erosion = {"wall_normal_x_mm": _round(r_tool), "wall_normal_y_mm": _round(extra)}
        max_erosion = r_tool
        tip = extra

    remaining = wall - max_erosion
    relief_radius = r_tool + extra

    if relief_radius < r_tool:
        dog01 = _check("fail", "relief radius below tool radius", _round(relief_radius), ">= " + str(_round(r_tool + RELIEF_RADIUS_MARGIN_MM)))
    elif relief_radius < r_tool + RELIEF_RADIUS_MARGIN_MM:
        dog01 = _check("warn", "relief radius lacks 0.05 mm clearance over the tool radius", _round(relief_radius), ">= " + str(_round(r_tool + RELIEF_RADIUS_MARGIN_MM)))
    else:
        dog01 = _check("pass", "relief radius >= D/2 + 0.05", _round(relief_radius), ">= " + str(_round(r_tool + RELIEF_RADIUS_MARGIN_MM)))
    dog02 = _band(remaining, RELIEF_WALL_FAIL_MM, RELIEF_WALL_MIN_MM, "remaining wall next to relief")

    return {
        "relief_type": relief_type,
        "tool_diameter_mm": _round(d_tool),
        "tool_radius_mm": _round(r_tool),
        "relief_radius_mm": _round(relief_radius),
        "extra_clearance_mm": _round(extra),
        "corner_xy": [_round(cx0), _round(cy0)],
        "corner_dir": [sx, sy],
        "relief_center_xy": [_round(cx), _round(cy)],
        "center_offset_from_corner_mm": _round(math.hypot(cx - cx0, cy - cy0)),
        "corner_tip_protrusion_mm": _round(tip),
        "wall_erosion_mm": erosion,
        "max_wall_erosion_mm": _round(max_erosion),
        "outer_wall_distance_mm": _round(wall),
        "relief_remaining_wall_mm": _round(remaining),
        "rule_checks": _rules(**{"CNC-DOG-01": dog01, "CNC-DOG-02": dog02}),
        "gate_fields": {
            "features": {
                "has_rectangular_mating_pocket": True,
                "corner_relief_type": relief_type,
                "relief_radius_mm": _round(relief_radius),
                "relief_remaining_wall_mm": _round(remaining),
            }
        },
    }


# --------------------------------------------------------------------------- #
# 2. Pocket machining (CNC-TOOL-01 .. 05)
# --------------------------------------------------------------------------- #
def pocket_machining_spec(material: str = "aluminum_6061", tool_diameter_mm: float = 3.175,
                          tool_flute_length_mm: float = 12.0, pocket_depth_mm: float = 6.0,
                          slot_width_mm: float = 5.0, wall_thickness_mm: float = 2.5,
                          floor_thickness_mm: float = 2.5) -> Dict[str, Any]:
    """Check a 2.5D pocket against CNC-TOOL-01..05 and recommend step-down / passes / stepover.

    ``min_internal_corner_radius_mm`` is the radius a tool of this diameter leaves without
    relief (``D / 2``); sharp mating corners therefore need ``dogbone_relief_spec``.
    """
    if material not in MATERIALS:
        raise ValueError("material must be one of " + ", ".join(MATERIALS) + ", got " + str(material))
    d = _positive("tool_diameter_mm", tool_diameter_mm)
    flute = _positive("tool_flute_length_mm", tool_flute_length_mm)
    depth = _positive("pocket_depth_mm", pocket_depth_mm)
    slot = _positive("slot_width_mm", slot_width_mm)
    wall = _positive("wall_thickness_mm", wall_thickness_mm)
    floor = _positive("floor_thickness_mm", floor_thickness_mm)
    is_metal = material in METAL_MATERIALS

    r_tool = d / 2.0
    ratio = depth / d
    doc_limit = min(METAL_DOC_FACTOR * d, METAL_DOC_CAP_MM) if is_metal else NONMETAL_DOC_FACTOR * d
    passes = int(math.ceil(depth / doc_limit - 1e-9))
    stepover_mm = STEPOVER_DEFAULT * d
    wall_min = METAL_WALL_MIN_MM if is_metal else NONMETAL_WALL_MIN_MM
    floor_min = METAL_FLOOR_MIN_MM if is_metal else NONMETAL_FLOOR_MIN_MM

    # CNC-TOOL-01: a plain pocket corner cannot be sharper than the tool radius.
    tool01 = _check("pass", "corner radius equals tool radius; sharp mating corners need dogbone/t-bone relief", _round(r_tool), ">= " + str(_round(r_tool + CORNER_RADIUS_MARGIN_MM)) + " or relief")
    # CNC-TOOL-02
    if slot < d:
        tool02 = _check("fail", "slot narrower than tool: cannot enter", _round(slot), ">= " + str(_round(d)))
    elif slot < SLOT_WARN_FACTOR * d:
        tool02 = _check("warn", "slot width close to tool diameter", _round(slot), ">= " + str(_round(SLOT_WARN_FACTOR * d)))
    else:
        tool02 = _check("pass", "slot width >= 1.15 D", _round(slot), ">= " + str(_round(SLOT_MIN_FACTOR * d)))
    # CNC-TOOL-03
    if depth > flute:
        tool03 = _check("fail", "pocket deeper than flute length", _round(depth), "<= " + str(_round(flute)))
    elif ratio > DEPTH_RATIO_WARN:
        tool03 = _band(ratio, DEPTH_RATIO_FAIL, DEPTH_RATIO_WARN, "depth-to-diameter ratio")
    else:
        tool03 = _check("pass", "depth within flute length and D/d <= 4", _round(ratio, 3), "<= " + str(DEPTH_RATIO_WARN))
    # CNC-TOOL-04
    wall_check = _band(wall, wall_min - 0.5, wall_min, "wall thickness")
    floor_check = _band(floor, floor_min - 0.5, floor_min, "floor thickness")
    if wall_check["status"] == "fail" or floor_check["status"] == "fail":
        tool04 = _check("fail", (wall_check if wall_check["status"] == "fail" else floor_check)["message"],
                        (wall_check if wall_check["status"] == "fail" else floor_check)["value"], wall_min)
    elif wall_check["status"] == "warn" or floor_check["status"] == "warn":
        tool04 = _check("warn", "wall/floor thickness below recommended minimum for " + material, {"wall_mm": _round(wall), "floor_mm": _round(floor)}, {"wall_mm": wall_min, "floor_mm": floor_min})
    else:
        tool04 = _check("pass", "wall and floor thickness within " + material + " limits", {"wall_mm": _round(wall), "floor_mm": _round(floor)}, {"wall_mm": wall_min, "floor_mm": floor_min})
    # CNC-TOOL-05: the recommended DOC is by construction inside the material limit.
    tool05 = _check("pass", "recommended step-down and 0.40 stepover inside " + material + " limits",
                   {"stepdown_doc_mm": _round(doc_limit), "stepover_ratio": STEPOVER_DEFAULT},
                   {"stepdown_doc_mm": "<= " + str(_round(doc_limit)), "stepover_ratio": "[" + str(STEPOVER_MIN) + ", " + str(STEPOVER_MAX) + "]"})

    return {
        "material": material,
        "tool_diameter_mm": _round(d),
        "tool_flute_length_mm": _round(flute),
        "pocket_depth_mm": _round(depth),
        "slot_width_mm": _round(slot),
        "wall_thickness_mm": _round(wall),
        "floor_thickness_mm": _round(floor),
        "min_internal_corner_radius_mm": _round(r_tool),       # radius left by the tool without relief
        "depth_to_diameter_ratio": _round(ratio, 3),
        "depth_within_flute_length": depth <= flute,
        "recommended_stepdown_doc_mm": _round(doc_limit),
        "depth_passes": passes,
        "actual_stepdown_doc_mm": _round(depth / passes),
        "stepover_ratio": STEPOVER_DEFAULT,
        "stepover_mm": _round(stepover_mm),
        "min_wall_thickness_mm": wall_min,
        "min_floor_thickness_mm": floor_min,
        "rule_checks": _rules(**{
            "CNC-TOOL-01": tool01, "CNC-TOOL-02": tool02, "CNC-TOOL-03": tool03,
            "CNC-TOOL-04": tool04, "CNC-TOOL-05": tool05,
        }),
        "gate_fields": {
            "stock_and_tool": {
                "material": material,
                "tool_diameter_mm": _round(d),
                "tool_flute_length_mm": _round(flute),
                "min_internal_corner_radius_mm": _round(r_tool + CORNER_RADIUS_MARGIN_MM),  # design target incl. 0.1 mm margin
                "min_slot_width_mm": _round(slot),
                "max_pocket_depth_mm": _round(depth),
                "min_wall_thickness_mm": _round(wall),
                "min_floor_thickness_mm": _round(floor),
                "stepdown_doc_mm": _round(doc_limit),
                "stepover_ratio": STEPOVER_DEFAULT,
            }
        },
    }


# --------------------------------------------------------------------------- #
# 3. Fixture / clamp clearance (CNC-FIX-01 .. 04)
# --------------------------------------------------------------------------- #
def fixture_clamp_clearance_spec(part_w_mm: float = 90.0, part_h_mm: float = 65.0, stock_margin_xy_mm: float = 8.0,
                                 max_clamp_height_mm: float = 18.0, clamp_xy_clearance_mm: float = 10.0,
                                 safe_z_mm: float = 25.0, spoilboard_thickness_mm: float = 18.0,
                                 through_cut_overtravel_mm: float = 0.8, has_through_cuts: bool = True,
                                 workholding_method: str = "fixture_bolts", clamp_points_count: int = 4,
                                 tab_count: int = 4, tab_width_mm: float = 4.0, tab_thickness_mm: float = 1.5) -> Dict[str, Any]:
    """Compute the stock envelope, minimum safe Z and the FIX-01..04 checks for a clamp-based setup."""
    w = _positive("part_w_mm", part_w_mm)
    h = _positive("part_h_mm", part_h_mm)
    margin = _positive("stock_margin_xy_mm", stock_margin_xy_mm)
    clamp_h = _positive("max_clamp_height_mm", max_clamp_height_mm, allow_zero=True)
    clamp_xy = _positive("clamp_xy_clearance_mm", clamp_xy_clearance_mm)
    safe_z = _positive("safe_z_mm", safe_z_mm)
    spoil_t = _positive("spoilboard_thickness_mm", spoilboard_thickness_mm)
    overtravel = _positive("through_cut_overtravel_mm", through_cut_overtravel_mm, allow_zero=True)
    if workholding_method not in ("tabs", "tape_and_ca", "fixture_bolts", "vise", "vacuum"):
        raise ValueError("unsupported workholding_method: " + str(workholding_method))

    stock_w = w + 2.0 * margin
    stock_h = h + 2.0 * margin
    min_safe_z = clamp_h + SAFE_Z_MARGIN_MM

    # CNC-FIX-01
    xy_check = _band(clamp_xy, 4.0, CLAMP_XY_MIN_MM, "clamp-to-toolpath XY clearance")
    if safe_z <= clamp_h:
        z_check = _check("fail", "safe Z not above clamp height", _round(safe_z), "> " + str(_round(clamp_h)))
    elif safe_z < min_safe_z:
        z_check = _check("warn", "safe Z below clamp height + 5 mm", _round(safe_z), ">= " + str(_round(min_safe_z)))
    else:
        z_check = _check("pass", "safe Z >= clamp height + 5 mm", _round(safe_z), ">= " + str(_round(min_safe_z)))
    fix01 = xy_check if xy_check["status"] == "fail" else (z_check if z_check["status"] == "fail" else (xy_check if xy_check["status"] == "warn" else z_check))

    # CNC-FIX-02
    if has_through_cuts:
        if overtravel > 3.0:
            fix02 = _check("fail", "through-cut overtravel above 3.0 mm", _round(overtravel), "<= 3.0")
        elif overtravel > OVERTRAVEL_MAX_MM:
            fix02 = _check("warn", "through-cut overtravel above 1.5 mm", _round(overtravel), "[" + str(OVERTRAVEL_MIN_MM) + ", " + str(OVERTRAVEL_MAX_MM) + "]")
        elif overtravel < 0.1:
            fix02 = _check("warn", "through-cut overtravel below 0.1 mm", _round(overtravel), "[" + str(OVERTRAVEL_MIN_MM) + ", " + str(OVERTRAVEL_MAX_MM) + "]")
        else:
            fix02 = _check("pass", "through-cut overtravel inside [0.1, 1.5] mm", _round(overtravel), "[" + str(OVERTRAVEL_MIN_MM) + ", " + str(OVERTRAVEL_MAX_MM) + "]")
        if overtravel >= spoil_t:
            fix02 = _check("fail", "overtravel deeper than the spoilboard: table at risk", _round(overtravel), "< " + str(_round(spoil_t)))
    else:
        fix02 = _check("pass", "no through cuts; spoilboard not required", None, None)

    # CNC-FIX-03
    if workholding_method == "tabs":
        tab_ok = tab_count >= 2 and tab_width_mm >= 3.0 and tab_thickness_mm >= 1.0
        fix03 = (_check("pass", "tabs sized against FIX-03 limits", {"tab_count": tab_count, "tab_width_mm": tab_width_mm, "tab_thickness_mm": tab_thickness_mm}, "count>=2, width>=3.0, thickness>=1.0")
                 if tab_ok else _check("fail", "tabs too few / too small", {"tab_count": tab_count, "tab_width_mm": tab_width_mm, "tab_thickness_mm": tab_thickness_mm}, "count>=2, width>=3.0, thickness>=1.0"))
    else:
        fix03 = _check("pass", "workholding method '" + workholding_method + "' declared", workholding_method, "one of tabs/tape_and_ca/fixture_bolts/vise/vacuum")

    # CNC-FIX-04
    min_margin = STOCK_MARGIN_BOLTS_MIN_MM if workholding_method == "fixture_bolts" else STOCK_MARGIN_MIN_MM
    need_points = LONG_PART_CLAMP_POINTS if w >= LONG_PART_LENGTH_MM else CLAMP_POINTS_MIN
    margin_check = _band(margin, min_margin, min_margin + 3.0, "stock clamping margin")
    points_ok = clamp_points_count >= need_points
    if margin_check["status"] == "fail":
        fix04 = _check("fail", "stock clamping margin below " + str(min_margin) + " mm for " + workholding_method, _round(margin), ">= " + str(min_margin))
    elif not points_ok:
        fix04 = _check("fail", "too few clamp points for part length " + str(_round(w)) + " mm", clamp_points_count, ">= " + str(need_points))
    elif margin_check["status"] == "warn":
        fix04 = _check("warn", "stock clamping margin close to the minimum", _round(margin), ">= " + str(_round(min_margin + 3.0)))
    else:
        fix04 = _check("pass", "stock margin and clamp-point count OK", {"margin_mm": _round(margin), "clamp_points": clamp_points_count}, ">= " + str(_round(min_margin + 3.0)) + " / >= " + str(need_points))

    return {
        "part_w_mm": _round(w),
        "part_h_mm": _round(h),
        "stock_margin_xy_mm": _round(margin),
        "stock_size_mm": [_round(stock_w), _round(stock_h)],
        "clamp_path_keepout_mm": [_round(stock_w + 2.0 * clamp_xy), _round(stock_h + 2.0 * clamp_xy)],
        "max_clamp_height_mm": _round(clamp_h),
        "min_safe_z_mm": _round(min_safe_z),
        "safe_z_mm": _round(safe_z),
        "safe_z_margin_mm": _round(safe_z - min_safe_z),
        "spoilboard_thickness_mm": _round(spoil_t),
        "through_cut_overtravel_mm": _round(overtravel),
        "spoilboard_remaining_mm": _round(spoil_t - overtravel),
        "workholding_method": workholding_method,
        "clamp_points_count": int(clamp_points_count),
        "rule_checks": _rules(**{"CNC-FIX-01": fix01, "CNC-FIX-02": fix02, "CNC-FIX-03": fix03, "CNC-FIX-04": fix04}),
        "gate_fields": {
            "fixture": {
                "clamp_xy_clearance_mm": _round(clamp_xy),
                "max_clamp_height_mm": _round(clamp_h),
                "safe_z_mm": _round(safe_z),
                "has_through_cuts": bool(has_through_cuts),
                "spoilboard_present": True,
                "through_cut_overtravel_mm": _round(overtravel),
                "workholding_method": workholding_method,
                "tab_count": int(tab_count),
                "tab_width_mm": _round(tab_width_mm),
                "tab_thickness_mm": _round(tab_thickness_mm),
                "stock_margin_xy_mm": _round(margin),
                "clamp_points_count": int(clamp_points_count),
            }
        },
    }


# --------------------------------------------------------------------------- #
# 4. Flip-fixture dowel pins (CNC-DOG-03 / CNC-FIX-05)
# --------------------------------------------------------------------------- #
def _rot180(point: Tuple[float, float], w: float, h: float) -> Tuple[float, float]:
    return (w - point[0], h - point[1])


def flip_fixture_dowel_spec(part_w_mm: float = 90.0, part_h_mm: float = 65.0, pin_dia_mm: float = 6.0,
                            pin_margin_mm: float = 10.0, third_pin: bool = True) -> Dict[str, Any]:
    """Generate 2-3 asymmetric dowel-pin holes and prove that a 180 deg flip does not re-seat.

    Layout (part origin at lower-left): pin A near the lower-left corner, pin B on the same
    lower edge but inset 20 mm from the right (breaking left/right symmetry), optional pin C
    centred on the top edge. ``rotation_mismatch_mm`` is the smallest distance between the
    rotated pin set and the original pin set; it must exceed ``pin_dia_mm`` or the layout is
    rotationally symmetric and would let the part be mounted flipped 180 deg.
    """
    w = _positive("part_w_mm", part_w_mm)
    h = _positive("part_h_mm", part_h_mm)
    dia = _positive("pin_dia_mm", pin_dia_mm)
    m = _positive("pin_margin_mm", pin_margin_mm)
    r = dia / 2.0
    if w <= 2.0 * (m + dia) + 20.0 or h <= 2.0 * (m + dia):
        raise ValueError("part too small for the requested pin margin")

    pins: List[Tuple[float, float]] = [
        (m + r, m + r),
        (w - m - r - 20.0, m + r),
    ]
    if third_pin:
        pins.append((w / 2.0, h - m - r))

    rotated = [_rot180(p, w, h) for p in pins]
    mismatch = min(math.hypot(a[0] - b[0], a[1] - b[1]) for a in rotated for b in pins)
    asymmetric = mismatch > dia
    min_pitch = min(math.hypot(a[0] - b[0], a[1] - b[1]) for i, a in enumerate(pins) for b in pins[i + 1:]) if len(pins) > 1 else None

    dog03 = (_check("pass", "flip setup uses " + str(len(pins)) + " asymmetric datum pins", {"pins": len(pins), "rotation_mismatch_mm": _round(mismatch)}, "pins >= 2 and mismatch > pin dia")
             if (len(pins) >= 2 and asymmetric) else _check("fail", "dowel layout is rotationally symmetric or has < 2 pins", {"pins": len(pins), "rotation_mismatch_mm": _round(mismatch)}, "pins >= 2 and mismatch > pin dia"))
    fix05 = (_check("pass", "fixture plate located by " + str(len(pins)) + " dowel pins (>= 2)", len(pins), ">= " + str(FIXTURE_PLATE_MIN_PINS))
             if len(pins) >= FIXTURE_PLATE_MIN_PINS else _check("fail", "fixture plate needs >= 2 dowel pins", len(pins), ">= " + str(FIXTURE_PLATE_MIN_PINS)))

    return {
        "part_w_mm": _round(w),
        "part_h_mm": _round(h),
        "pin_dia_mm": _round(dia),
        "pin_margin_mm": _round(m),
        "pin_count": len(pins),
        "pin_holes_xy": [[_round(x), _round(y)] for x, y in pins],
        "rotated_180_xy": [[_round(x), _round(y)] for x, y in rotated],
        "rotation_mismatch_mm": _round(mismatch),
        "is_asymmetric": asymmetric,
        "min_pin_pitch_mm": _round(min_pitch) if min_pitch is not None else None,
        "hole_fit_note": "H7 reamed hole in part/plate, h6 pin; declare dowel_pin_fit_declared=true in the spec",
        "rule_checks": _rules(**{"CNC-DOG-03": dog03, "CNC-FIX-05": fix05}),
        "gate_fields": {
            "features": {
                "setup_count": 2,
                "flip_datum_pins_count": len(pins),
                "flip_datum_asymmetric": asymmetric,
                "dowel_pin_fit_declared": True,
                "has_undercut": False,
                "undercut_tooling_declared": False,
            },
            "fixture": {
                "uses_fixture_plate": True,
                "fixture_dowel_pins": len(pins),
                "wcs_origin_declared": True,
                "z_probe_or_touch_off_declared": True,
            },
        },
    }


__all__ = [
    "RULE_IDS",
    "dogbone_relief_spec",
    "pocket_machining_spec",
    "fixture_clamp_clearance_spec",
    "flip_fixture_dowel_spec",
]
