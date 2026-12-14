#!/usr/bin/env python3
"""Parametric thermal and duct geometry specifications for heat sinks, fan
vents, forced-air rise and thermal stand-offs (pure Python stdlib).

The functions return plain ``dict`` recipes with millimetre / watt / degree
values that can drive a CAD kernel and, through the ``gate_fields``
sub-dictionary (a partial ``thermal-spec.json``), be merged directly into the
input consumed by ``thermal_gate.py``.  Every recipe also carries a
``rule_checks`` block that re-evaluates the relevant public rule IDs with the
same thresholds as the gate.

Rule IDs re-checked here (shared thermal-highpower contract):
  THM-TEMP-01/02  junction derating and heat sink resistance
  THM-FLOW-01/02  vent net area and exhaust air rise
  THM-FLOW-05     finger-safe grille
  THM-MAT-01/02/05 HDT margin, stand-off air gap, expansion clearance

All numbers are E2_calc estimates (lumped thermal network, 1-D air-gap
conduction).  Nothing here is a physical measurement.  Coordinates are
millimetres in the vent panel plane, origin at the fan axis, Z along the
airflow direction.  No third-party CAD or numeric package is required.
"""

from __future__ import annotations

import math
from typing import Any

# THM-TEMP-*
TJ_WARN_FRACTION = 0.80
TJ_FAIL_FRACTION = 0.85
HEATSINK_REQUIRED_ABOVE_W = 2.0
# THM-FLOW-*
VENT_RATIO_WARN = 0.80
AIR_WATT_PER_CFM_PER_C = 0.566  # W carried per CFM per degree C of air rise
DELTA_T_AIR_PASS_C = 20.0
DELTA_T_AIR_HARD_FAIL_C = 30.0
RECOMMENDED_DELTA_T_AIR_C = 15.0
GRILLE_HOLE_PASS_MM = 6.0
GRILLE_HOLE_HARD_FAIL_MM = 8.0
GRILLE_RATIO_PASS = 0.55
GRILLE_RATIO_HARD_FAIL = 0.45
# THM-MAT-*
HDT_C = {"pla": 55.0, "petg": 70.0, "abs": 95.0, "asa": 95.0, "pc": 120.0, "aluminum": 200.0}
HDT_MARGIN_PASS_C = 15.0
HDT_MARGIN_HARD_FAIL_C = 10.0
STANDOFF_RULE_TEMP_C = 60.0
AIR_GAP_PASS_MM = 3.0
AIR_GAP_HARD_FAIL_MM = 1.5
EXPANSION_RULE_LENGTH_MM = 50.0
EXPANSION_CLEARANCE_MIN_MM = 0.4

# Physical constants / modelling assumptions (E2_calc, textbook values)
K_AIR_W_PER_MK = 0.026  # air thermal conductivity at ~40 C
OUTER_CONVECTION_W_M2K = 10.0  # natural convection + radiation from the outer plastic wall
ALPHA_ALUMINUM_PER_K = 23e-6  # linear expansion coefficient of aluminium
EPS = 1e-9

# Layout defaults used when the recipe is merged into a gate spec
DEFAULT_HEATSINK_LENGTH_MM = 50.0
DEFAULT_EXPANSION_CLEARANCE_MM = 0.6
VENT_RIM_MM = 1.5  # solid border between the perforated aperture and the panel edge
FAN_CUTOUT_CLEARANCE_MM = 0.3
GRILLE_THICKNESS_MM = 1.6
CIRCLE_SEGMENTS = 72


def _positive(value: Any, label: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a finite number > 0")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be a finite number > 0") from exc
    if not math.isfinite(result) or result <= 0.0:
        raise ValueError(f"{label} must be a finite number > 0; got {value!r}")
    return result


def _non_negative(value: Any, label: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a finite number >= 0")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be a finite number >= 0") from exc
    if not math.isfinite(result) or result < 0.0:
        raise ValueError(f"{label} must be a finite number >= 0; got {value!r}")
    return result


def _round(value: float, digits: int = 4) -> float:
    return round(value + 0.0, digits)


def _ceil_to(value: float, step: float) -> float:
    return math.ceil(value / step - EPS) * step


def _overall_status(checks: dict[str, Any]) -> str:
    statuses = [check["status"] for check in checks.values()]
    if "FAIL" in statuses:
        return "FAIL"
    if "WARN" in statuses:
        return "WARN"
    return "PASS"


def _check(status: str, **fields: Any) -> dict[str, Any]:
    result: dict[str, Any] = {"status": status}
    result.update(fields)
    return result


# ---------------------------------------------------------------------------
# Heatsink thermal budget: THM-TEMP-01 / THM-TEMP-02
# ---------------------------------------------------------------------------


def heatsink_thermal_budget_spec(
    power_diss_w: float = 15.0,
    ambient_temp_c: float = 30.0,
    t_j_max_c: float = 125.0,
    t_case_max_c: float = 85.0,
    r_theta_jc: float = 1.0,
    r_theta_cs: float = 0.5,
    heatsink_r_sa: float = 2.2,
    name: str = "HEATSINK_BUDGET",
) -> dict[str, Any]:
    """Return the steady-state thermal budget of one clamped heat source.

    T_j = T_amb + P (R_jc + R_cs + R_sa), T_case = T_amb + P (R_cs + R_sa),
    R_sa_max = (T_case_max - T_amb) / P - R_cs.  The result is checked against
    THM-TEMP-01 (80 % / 85 % derating) and THM-TEMP-02 (R_sa <= R_sa_max).
    """
    power = _positive(power_diss_w, "power_diss_w")
    t_amb = _non_negative(ambient_temp_c, "ambient_temp_c")
    t_j_max = _positive(t_j_max_c, "t_j_max_c")
    t_case_max = _positive(t_case_max_c, "t_case_max_c")
    r_jc = _non_negative(r_theta_jc, "r_theta_jc")
    r_cs = _non_negative(r_theta_cs, "r_theta_cs")
    r_sa = _positive(heatsink_r_sa, "heatsink_r_sa")
    if t_j_max <= t_amb + EPS or t_case_max <= t_amb + EPS:
        raise ValueError("t_j_max_c and t_case_max_c must exceed ambient_temp_c")

    r_total = r_jc + r_cs + r_sa
    t_j = t_amb + power * r_total
    t_case = t_amb + power * (r_cs + r_sa)
    t_j_ratio = t_j / t_j_max
    r_sa_max = (t_case_max - t_amb) / power - r_cs

    notes01: list[str] = []
    if t_j_ratio > TJ_FAIL_FRACTION + EPS:
        status01 = "FAIL"
        notes01.append(f"T_j {t_j:.1f} C is {t_j_ratio * 100.0:.1f} % of T_j_max (> 85 %)")
    elif t_j_ratio > TJ_WARN_FRACTION + EPS:
        status01 = "WARN"
        notes01.append(f"T_j {t_j:.1f} C is {t_j_ratio * 100.0:.1f} % of T_j_max (80-85 %)")
    else:
        status01 = "PASS"
    rule_01 = _check(
        status01,
        t_j_c=_round(t_j),
        t_j_max_c=t_j_max,
        t_j_ratio=_round(t_j_ratio),
        t_j_limit_c=_round(TJ_WARN_FRACTION * t_j_max),
        r_theta_total_c_per_w=_round(r_total),
        notes=notes01,
    )

    notes02: list[str] = []
    if power > HEATSINK_REQUIRED_ABOVE_W + EPS:
        if r_sa_max <= 0.0:
            status02 = "FAIL"
            notes02.append(f"R_sa_max {r_sa_max:.2f} C/W is not positive: T_case_max unreachable at {power} W")
        elif r_sa > r_sa_max + EPS:
            status02 = "FAIL"
            notes02.append(f"R_sa {r_sa} C/W exceeds R_sa_max {r_sa_max:.2f} C/W")
        else:
            status02 = "PASS"
    else:
        status02 = "PASS"
        notes02.append("heat sink sizing not mandatory below 2.0 W")
    rule_02 = _check(
        status02,
        heatsink_r_sa_c_per_w=r_sa,
        heatsink_r_sa_max_c_per_w=_round(r_sa_max, 4),
        t_case_c=_round(t_case),
        t_case_max_c=t_case_max,
        notes=notes02,
    )

    checks = {"THM-TEMP-01": rule_01, "THM-TEMP-02": rule_02}
    return {
        "name": name,
        "power_diss_w": power,
        "ambient_temp_c": t_amb,
        "r_theta_jc_c_per_w": r_jc,
        "r_theta_cs_c_per_w": r_cs,
        "heatsink_r_sa_c_per_w": r_sa,
        "r_theta_total_c_per_w": _round(r_total),
        "t_j_c": _round(t_j),
        "t_case_c": _round(t_case),
        "t_j_max_c": t_j_max,
        "t_case_max_c": t_case_max,
        "t_j_ratio": _round(t_j_ratio),
        "heatsink_r_sa_max_c_per_w": _round(r_sa_max),
        "max_power_at_80pct_tj_w": _round((TJ_WARN_FRACTION * t_j_max - t_amb) / r_total) if r_total > 0.0 else None,
        "max_power_at_t_case_max_w": _round((t_case_max - t_amb) / (r_cs + r_sa)) if (r_cs + r_sa) > 0.0 else None,
        "status": _overall_status(checks),
        "rule_checks": checks,
        "gate_fields": {
            "ambient_temp_c": t_amb,
            "heat_sources": [
                {
                    "name": name,
                    "power_diss_w": power,
                    "t_j_max_c": t_j_max,
                    "t_case_max_c": t_case_max,
                    "r_theta_jc_c_per_w": r_jc,
                    "r_theta_cs_c_per_w": r_cs,
                    "heatsink_present": True,
                    "heatsink_r_sa_c_per_w": r_sa,
                    "tim_type": "silicone_pad",
                    "mechanical_clamp_declared": True,
                    "heatsink_length_mm": DEFAULT_HEATSINK_LENGTH_MM,
                    "thermal_expansion_clearance_mm": DEFAULT_EXPANSION_CLEARANCE_MM,
                }
            ],
        },
    }


# ---------------------------------------------------------------------------
# Fan duct vent panel: THM-FLOW-01 / THM-FLOW-05
# ---------------------------------------------------------------------------


def _circle_polygon(cx: float, cy: float, r: float) -> list[tuple[float, float]]:
    return [
        (cx + r * math.cos(2.0 * math.pi * i / CIRCLE_SEGMENTS), cy + r * math.sin(2.0 * math.pi * i / CIRCLE_SEGMENTS))
        for i in range(CIRCLE_SEGMENTS)
    ]


def _clip_axis(poly: list[tuple[float, float]], axis: int, limit: float, keep_greater: bool) -> list[tuple[float, float]]:
    """Sutherland-Hodgman clip of ``poly`` against one axis-aligned half-plane."""
    if not poly:
        return []
    out: list[tuple[float, float]] = []

    def inside(point: tuple[float, float]) -> bool:
        return point[axis] >= limit - 1e-12 if keep_greater else point[axis] <= limit + 1e-12

    def crossing(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
        t = (limit - a[axis]) / (b[axis] - a[axis])
        return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))

    count = len(poly)
    for index in range(count):
        current = poly[index]
        previous = poly[index - 1]
        if inside(current):
            if not inside(previous):
                out.append(crossing(previous, current))
            out.append(current)
        elif inside(previous):
            out.append(crossing(previous, current))
    return out


def _polygon_area(poly: list[tuple[float, float]]) -> float:
    total = 0.0
    count = len(poly)
    for index in range(count):
        x0, y0 = poly[index]
        x1, y1 = poly[(index + 1) % count]
        total += x0 * y1 - x1 * y0
    return abs(total) / 2.0


def _clipped_hole_area(cx: float, cy: float, r: float, half: float) -> float:
    """Open area of one circular hole inside the square aperture [-half, half]^2."""
    if abs(cx) >= half + r - EPS or abs(cy) >= half + r - EPS:
        return 0.0
    if abs(cx) <= half - r + EPS and abs(cy) <= half - r + EPS:
        return math.pi * r * r
    poly = _circle_polygon(cx, cy, r)
    for axis, limit, keep_greater in ((0, -half, True), (0, half, False), (1, -half, True), (1, half, False)):
        poly = _clip_axis(poly, axis, limit, keep_greater)
        if not poly:
            return 0.0
    return _polygon_area(poly)


def _hex_hole_array(aperture_side_mm: float, hole_dia_mm: float, pitch_mm: float) -> list[dict[str, Any]]:
    """Staggered (hexagonal) circle array centred on the aperture, edge holes clipped."""
    radius = hole_dia_mm / 2.0
    half = aperture_side_mm / 2.0
    row_pitch = pitch_mm * math.sqrt(3.0) / 2.0
    full_area = math.pi * radius * radius
    rows = int(aperture_side_mm / row_pitch) + 2
    cols = int(aperture_side_mm / pitch_mm) + 2
    holes: list[dict[str, Any]] = []
    for row in range(-rows, rows + 1):
        y = row * row_pitch
        if abs(y) > half + EPS:
            continue
        x_offset = pitch_mm / 2.0 if row % 2 else 0.0
        for col in range(-cols, cols + 1):
            x = col * pitch_mm + x_offset
            if abs(x) > half + EPS:
                continue
            area = _clipped_hole_area(x, y, radius, half)
            if area <= EPS:
                continue
            holes.append(
                {
                    "x": _round(x),
                    "y": _round(y),
                    "open_area_mm2": _round(area),
                    "clipped_by_rim": area < full_area - 1e-6,
                }
            )
    return holes


def fan_duct_vent_spec(
    fan_size_mm: float = 40.0,
    hub_dia_mm: float = 18.0,
    hole_dia_mm: float = 4.5,
    pitch_mm: float = 5.6,
    target_area_ratio: float = 1.2,
    min_open_area_ratio: float = GRILLE_RATIO_PASS,
) -> dict[str, Any]:
    """Return a square finger-safe vent panel sized for one axial fan.

    Swept area = pi/4 (D_fan^2 - D_hub^2).  The perforated square aperture is
    grown in 1 mm steps from the fan size until the clipped net open area is
    >= ``target_area_ratio`` x swept area (THM-FLOW-01) and the exact open-area
    ratio over the aperture is >= ``min_open_area_ratio`` (THM-FLOW-05).  The
    panel adds a solid ``VENT_RIM_MM`` border around the aperture.
    """
    fan = _positive(fan_size_mm, "fan_size_mm")
    hub = _non_negative(hub_dia_mm, "hub_dia_mm")
    hole = _positive(hole_dia_mm, "hole_dia_mm")
    pitch = _positive(pitch_mm, "pitch_mm")
    target = _positive(target_area_ratio, "target_area_ratio")
    min_ratio = _positive(min_open_area_ratio, "min_open_area_ratio")
    if hub >= fan - EPS:
        raise ValueError("hub_dia_mm must be smaller than fan_size_mm")
    if pitch <= hole + EPS:
        raise ValueError("pitch_mm must exceed hole_dia_mm so that a ligament remains between holes")
    if min_ratio > 1.0:
        raise ValueError("min_open_area_ratio must be <= 1.0")

    swept = math.pi / 4.0 * (fan * fan - hub * hub)
    required = swept * target
    row_pitch = pitch * math.sqrt(3.0) / 2.0
    ideal_ratio = (math.pi / 4.0 * hole * hole) / (pitch * row_pitch)
    web = pitch - hole

    aperture = math.ceil(fan - EPS)
    limit = max(4.0 * fan, aperture + 1.0)
    holes: list[dict[str, Any]] = []
    net = 0.0
    ratio = 0.0
    while True:
        holes = _hex_hole_array(aperture, hole, pitch)
        net = sum(item["open_area_mm2"] for item in holes)
        ratio = net / (aperture * aperture)
        if (net >= required - EPS and ratio >= min_ratio - EPS) or aperture >= limit - EPS:
            break
        aperture += 1.0
    panel = aperture + 2.0 * VENT_RIM_MM
    net_ratio = net / swept

    notes01: list[str] = []
    if net_ratio < VENT_RATIO_WARN - EPS:
        status01 = "FAIL"
        notes01.append(f"net open area is {net_ratio:.2f}x the swept area (< 0.80x)")
    elif net_ratio < 1.0 - EPS:
        status01 = "WARN"
        notes01.append(f"net open area is {net_ratio:.2f}x the swept area (0.80-1.0x)")
    else:
        status01 = "PASS"
    rule_01 = _check(
        status01,
        swept_area_mm2=swept,
        required_net_area_mm2=_round(required),
        net_open_area_mm2=_round(net),
        net_to_swept_ratio=_round(net_ratio),
        notes=notes01,
    )

    notes05: list[str] = []
    status05 = "PASS"
    if hole > GRILLE_HOLE_HARD_FAIL_MM + EPS:
        status05 = "FAIL"
        notes05.append(f"hole {hole} mm > 8.0 mm")
    elif hole > GRILLE_HOLE_PASS_MM + EPS:
        if status05 != "FAIL":
            status05 = "WARN"
        notes05.append(f"hole {hole} mm is in the 6-8 mm band")
    if ratio < GRILLE_RATIO_HARD_FAIL - EPS:
        status05 = "FAIL"
        notes05.append(f"open-area ratio {ratio:.3f} < 0.45")
    elif ratio < GRILLE_RATIO_PASS - EPS:
        if status05 != "FAIL":
            status05 = "WARN"
        notes05.append(f"open-area ratio {ratio:.3f} is in the 0.45-0.55 band")
    rule_05 = _check(
        status05,
        grille_hole_max_mm=hole,
        grille_open_area_ratio=_round(ratio),
        panel_open_area_ratio_incl_rim=_round(net / (panel * panel)),
        notes=notes05,
    )

    checks = {"THM-FLOW-01": rule_01, "THM-FLOW-05": rule_05}
    return {
        "fan_size_mm": fan,
        "hub_dia_mm": hub,
        "fan_cutout_mm": _round(fan + FAN_CUTOUT_CLEARANCE_MM),
        "swept_area_mm2": swept,
        "target_area_ratio": target,
        "required_net_area_mm2": _round(required),
        "pattern": "staggered_circle_array",
        "hole_dia_mm": hole,
        "pitch_mm": pitch,
        "row_pitch_mm": _round(row_pitch),
        "web_mm": _round(web),
        "ideal_open_area_ratio": _round(ideal_ratio),
        "aperture_side_mm": aperture,
        "rim_mm": VENT_RIM_MM,
        "panel_side_mm": panel,
        "panel_area_mm2": _round(panel * panel),
        "grille_thickness_mm": GRILLE_THICKNESS_MM,
        "hole_count": len(holes),
        "full_hole_count": sum(1 for item in holes if not item["clipped_by_rim"]),
        "net_open_area_mm2": _round(net),
        "open_area_ratio": _round(ratio),
        "hole_positions_mm": holes,
        "status": _overall_status(checks),
        "rule_checks": checks,
        "gate_fields": {
            "airflow": {
                "fan_swept_area_mm2": swept,
                "intake_net_area_mm2": _round(net),
                "exhaust_net_area_mm2": _round(net),
                "grille_hole_max_mm": hole,
                "grille_open_area_ratio": _round(ratio),
            }
        },
    }


# ---------------------------------------------------------------------------
# Forced-air temperature rise: THM-FLOW-02
# ---------------------------------------------------------------------------


def forced_airflow_rise_spec(
    total_heat_w: float = 16.0,
    fan_airflow_cfm: float = 6.0,
    airflow_derating: float = 0.6,
) -> dict[str, Any]:
    """Return the exhaust air rise produced by one fan (THM-FLOW-02).

    effective_cfm = rated_cfm * derating, delta_t_air = P / (0.566 * effective_cfm).
    """
    heat = _positive(total_heat_w, "total_heat_w")
    cfm = _positive(fan_airflow_cfm, "fan_airflow_cfm")
    derating = _positive(airflow_derating, "airflow_derating")
    if derating > 1.0 + EPS:
        raise ValueError("airflow_derating must be <= 1.0")

    effective = cfm * derating
    delta_t = heat / (AIR_WATT_PER_CFM_PER_C * effective)
    notes: list[str] = []
    if delta_t > DELTA_T_AIR_HARD_FAIL_C + EPS:
        status = "FAIL"
        notes.append(f"delta_t_air {delta_t:.1f} C > 30 C")
    elif delta_t > DELTA_T_AIR_PASS_C + EPS:
        status = "WARN"
        notes.append(f"delta_t_air {delta_t:.1f} C is in the 20-30 C band")
    else:
        status = "PASS"
    rule_02 = _check(
        status,
        effective_cfm=_round(effective),
        delta_t_air_c=_round(delta_t),
        min_rated_cfm_for_20c_rise=_round(heat / (AIR_WATT_PER_CFM_PER_C * DELTA_T_AIR_PASS_C * derating)),
        recommended_rated_cfm_for_15c_rise=_round(heat / (AIR_WATT_PER_CFM_PER_C * RECOMMENDED_DELTA_T_AIR_C * derating)),
        notes=notes,
    )
    checks = {"THM-FLOW-02": rule_02}
    return {
        "total_heat_w": heat,
        "fan_airflow_cfm": cfm,
        "airflow_derating": derating,
        "effective_cfm": _round(effective),
        "delta_t_air_c": _round(delta_t),
        "min_rated_cfm_for_20c_rise": rule_02["min_rated_cfm_for_20c_rise"],
        "recommended_rated_cfm_for_15c_rise": rule_02["recommended_rated_cfm_for_15c_rise"],
        "status": _overall_status(checks),
        "rule_checks": checks,
        "gate_fields": {"airflow": {"fan_airflow_cfm": cfm, "airflow_derating": derating}},
    }


# ---------------------------------------------------------------------------
# Thermal stand-off: THM-MAT-01 / THM-MAT-02 / THM-MAT-05
# ---------------------------------------------------------------------------


def _plastic_temp_c(ambient: float, source: float, gap_mm: float) -> float:
    """Lumped 1-D estimate of the plastic wall temperature behind an air gap.

    Series path: gap conduction h_gap = k_air / g, then outer natural
    convection h_out.  A zero gap means direct contact (plastic at source temperature).
    """
    if gap_mm <= 0.0:
        return source
    h_gap = K_AIR_W_PER_MK / (gap_mm / 1000.0)
    fraction = h_gap / (h_gap + OUTER_CONVECTION_W_M2K)
    return ambient + (source - ambient) * fraction


def _min_gap_for_margin_mm(ambient: float, source: float, plastic_limit: float) -> float | None:
    """Air gap needed so that the plastic stays below ``plastic_limit``."""
    if source - ambient <= EPS:
        return 0.0
    fraction = (plastic_limit - ambient) / (source - ambient)
    if fraction >= 1.0 - EPS:
        return 0.0
    if fraction <= 0.0:
        return None
    h_gap_max = OUTER_CONVECTION_W_M2K * fraction / (1.0 - fraction)
    return K_AIR_W_PER_MK / h_gap_max * 1000.0


def thermal_standoff_spec(
    enclosure_material: str = "petg",
    heat_source_temp_c: float = 75.0,
    standoff_height_mm: float = 5.0,
    heatsink_length_mm: float = 50.0,
    ambient_temp_c: float = 30.0,
) -> dict[str, Any]:
    """Return a metal stand-off recipe between a hot heat sink and a plastic wall.

    Checks THM-MAT-01 (HDT margin at the estimated plastic temperature),
    THM-MAT-02 (stand-off declared, air gap >= 3 mm when the source is > 60 C)
    and THM-MAT-05 (expansion clearance for heat sinks >= 50 mm long).
    """
    material = enclosure_material.strip().lower() if isinstance(enclosure_material, str) else ""
    if material not in HDT_C:
        raise ValueError(f"enclosure_material must be one of {sorted(HDT_C)}")
    source = _positive(heat_source_temp_c, "heat_source_temp_c")
    gap = _non_negative(standoff_height_mm, "standoff_height_mm")
    length = _non_negative(heatsink_length_mm, "heatsink_length_mm")
    ambient = _non_negative(ambient_temp_c, "ambient_temp_c")
    if source <= ambient + EPS:
        raise ValueError("heat_source_temp_c must exceed ambient_temp_c")

    plastic = material != "aluminum"
    hdt = HDT_C[material]
    plastic_temp = _plastic_temp_c(ambient, source, gap)
    margin = hdt - plastic_temp

    notes01: list[str] = []
    if margin < HDT_MARGIN_HARD_FAIL_C - EPS:
        status01 = "FAIL"
        notes01.append(f"HDT margin {margin:.1f} C < 10 C")
    elif margin < HDT_MARGIN_PASS_C - EPS:
        status01 = "WARN"
        notes01.append(f"HDT margin {margin:.1f} C is in the 10-15 C band")
    else:
        status01 = "PASS"
    rule_01 = _check(status01, t_hdt_c=hdt, plastic_temp_c=_round(plastic_temp), hdt_margin_c=_round(margin), notes=notes01)

    applicable02 = plastic and source > STANDOFF_RULE_TEMP_C + EPS
    notes02: list[str] = []
    if applicable02:
        if gap < AIR_GAP_HARD_FAIL_MM - EPS:
            status02 = "FAIL"
            notes02.append(f"air gap {gap} mm < 1.5 mm")
        elif gap < AIR_GAP_PASS_MM - EPS:
            status02 = "WARN"
            notes02.append(f"air gap {gap} mm is in the 1.5-3.0 mm band")
        else:
            status02 = "PASS"
    else:
        status02 = "PASS"
        notes02.append("not applicable: source <= 60 C or metal enclosure")
    rule_02 = _check(status02, air_gap_to_plastic_mm=gap, thermal_standoff_declared=True, applicable=applicable02, notes=notes02)

    expansion = ALPHA_ALUMINUM_PER_K * length * (source - ambient)
    recommended_clearance = max(EXPANSION_CLEARANCE_MIN_MM, _ceil_to(3.0 * expansion, 0.1))
    applicable05 = plastic and length >= EXPANSION_RULE_LENGTH_MM - EPS
    rule_05 = _check(
        "PASS",
        heatsink_length_mm=length,
        heatsink_expansion_mm=_round(expansion),
        thermal_expansion_clearance_mm=_round(recommended_clearance),
        applicable=applicable05,
        notes=[] if applicable05 else ["not applicable: heat sink shorter than 50 mm or metal enclosure"],
    )

    checks = {"THM-MAT-01": rule_01, "THM-MAT-02": rule_02, "THM-MAT-05": rule_05}
    gap_for_margin = _min_gap_for_margin_mm(ambient, source, hdt - HDT_MARGIN_PASS_C) if plastic else 0.0
    recommended_height = None
    if gap_for_margin is not None:
        recommended_height = max(AIR_GAP_PASS_MM, _ceil_to(gap_for_margin, 0.1))
    return {
        "enclosure_material": material,
        "t_hdt_c": hdt,
        "ambient_temp_c": ambient,
        "heat_source_temp_c": source,
        "standoff_height_mm": gap,
        "standoff_type": "m3_brass_standoff",
        "gap_conductance_w_m2k": _round(K_AIR_W_PER_MK / (gap / 1000.0)) if gap > 0.0 else None,
        "plastic_temp_c": _round(plastic_temp),
        "hdt_margin_c": _round(margin),
        "recommended_standoff_height_mm": _round(recommended_height) if recommended_height is not None else None,
        "heatsink_length_mm": length,
        "heatsink_expansion_mm": _round(expansion),
        "recommended_expansion_clearance_mm": _round(recommended_clearance),
        "status": _overall_status(checks),
        "rule_checks": checks,
        "gate_fields": {
            "heat_sources": [{"heatsink_length_mm": length, "thermal_expansion_clearance_mm": _round(recommended_clearance)}],
            "enclosure_and_safety": {
                "enclosure_material": material,
                "local_max_temp_c": _round(plastic_temp),
                "thermal_standoff_declared": True,
                "air_gap_to_plastic_mm": gap,
            },
        },
    }
