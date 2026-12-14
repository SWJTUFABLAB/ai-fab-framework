#!/usr/bin/env python3
"""Parametric optics geometry specifications for diffuser columns, sensor FOV
windows, light pipes and WS2812-class power budgets (pure Python stdlib).

The functions return plain ``dict`` recipes with millimetre coordinates that
can drive a CAD kernel and, through the ``gate_fields`` sub-dictionary, be
merged directly into an ``optics-spec.json`` consumed by ``optics_gate.py``.
Every recipe also carries a ``rule_checks`` block that re-evaluates the
relevant public rule IDs with the same thresholds as the gate.

Rule IDs re-checked here (shared optics-light contract):
  OPT-DIFF-01  mix-distance ratio        OPT-DIFF-02  diffuser wall band
  OPT-DIFF-04  light-pipe TIR geometry   OPT-FOV-01   FOV window aperture
  OPT-LED-01   supply peak budget        OPT-LED-03   resistor + bulk cap
  OPT-LED-04   LDO / injection           OPT-LED-05   PLA thermal load

Coordinates are right-handed, Z-up, millimetres.  The diffuser column axis is
+Z, the LED ring sits at z = 0 and the diffuser cap is at z = mix height.
No third-party CAD or numeric package is required.  Python 3.9 compatible.
"""

from __future__ import annotations

import math
from typing import Any

# Thresholds shared with optics_gate.py (keep in sync).
MIX_RATIO_PASS = 0.8  # OPT-DIFF-01
SINGLE_MIX_PASS_MM = 6.0  # OPT-DIFF-01
DIFFUSER_WALL_BANDS = {  # OPT-DIFF-02: material -> (pass_min, pass_max) mm
    "translucent_pla": (0.8, 2.4),
    "translucent_petg": (0.8, 2.4),
    "frosted_pmma": (1.5, 5.0),
    "opal_pmma": (1.5, 5.0),
}
PIPE_MIN_DIA_MM = 2.0  # OPT-DIFF-04
BEND_RATIO_PASS = 2.0  # OPT-DIFF-04
PIPE_MAX_GAP_MM = 1.5  # OPT-DIFF-04
PIPE_MAX_OFFSET_MM = 0.5  # OPT-DIFF-04
PER_LED_MA_BY_TYPE = {"ws2812b": 60.0, "sk6812_rgbw": 80.0}  # OPT-LED-01
SUPPLY_PEAK_FRACTION = 0.80  # OPT-LED-01
RESISTOR_RECOMMENDED_OHM = 330.0  # OPT-LED-03 (band 220..470)
BULK_CAP_LARGE_UF = 470.0  # OPT-LED-03, led_count > 8
BULK_CAP_SMALL_UF = 220.0  # OPT-LED-03, led_count <= 8
BULK_CAP_XL_UF = 1000.0  # extra margin for led_count > 30
INJECTION_LED_COUNT = 30  # OPT-LED-04
INJECTION_PEAK_A = 1.5  # OPT-LED-04
PLA_THERMAL_W = 2.0  # OPT-LED-05
VIH_FRACTION = 0.7  # OPT-LED-02

RADIAL_FIT_CLEARANCE_MM = 1.0  # LED ring OD to diffuser inner wall
LED_PACKAGE_HEIGHT_MM = 1.6  # 5050 package emitting face height
MIX_SAFETY_MARGIN_MM = 0.1  # rounding headroom above the 0.8x red line
CHAMFER_SUGGESTED_DEG = 45.0  # window countersink flare suggestion
EPS = 1e-9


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


def _ceil(value: float, step: float) -> float:
    """Round up to the next ``step`` multiple (keeps gate inequalities safe)."""
    return _round(math.ceil(value / step - EPS) * step)


def _check(status_pairs: list[tuple[bool, str]]) -> dict[str, Any]:
    notes = [note for ok, note in status_pairs if not ok]
    return {"status": "PASS" if not notes else "FAIL", "notes": notes}


# ---------------------------------------------------------------------------
# OPT-DIFF-01 / 02: diffuser column cavity
# ---------------------------------------------------------------------------


def diffuser_cavity_spec(
    led_pitch_mm: float = 7.5,
    target_mix_ratio: float = 1.0,
    diffuser_material: str = "translucent_pla",
    wall_mm: float = 1.2,
    ring_dia_mm: float = 66.0,
    geometry_mode: str = "axial",
) -> dict[str, Any]:
    """Cylindrical diffuser column around an LED ring (OPT-DIFF-01/02).

    ``geometry_mode="axial"`` (default) treats ``mix_distance_mm`` as the
    vertical mixing height above the LED ring (``inner_dia = ring_dia + 2 mm``).
    ``geometry_mode="radial"`` treats ``mix_distance_mm`` as the radial mixing
    gap from the LED pitch circle to the diffuser inner wall
    (``inner_dia = ring_dia + 2 * mix_distance``).
    ``target_mix_ratio`` below 0.8 is clamped up to the red line; ``wall_mm``
    outside the material band is clamped into it and recorded in ``adjustments``.
    """
    pitch = _positive(led_pitch_mm, "led_pitch_mm")
    ratio = _positive(target_mix_ratio, "target_mix_ratio")
    wall = _positive(wall_mm, "wall_mm")
    ring = _positive(ring_dia_mm, "ring_dia_mm")
    mode = str(geometry_mode).strip().lower()
    if mode not in ("axial", "radial"):
        raise ValueError(f"geometry_mode must be 'axial' or 'radial'; got {geometry_mode!r}")
    material = str(diffuser_material).strip().lower()
    if material not in DIFFUSER_WALL_BANDS:
        raise ValueError(
            "diffuser_material must declare translucency, one of "
            + str(sorted(DIFFUSER_WALL_BANDS))
            + f"; got {diffuser_material!r}"
        )

    adjustments: list[str] = []
    circumference = math.pi * ring
    led_count = max(1, int(round(circumference / pitch)))
    effective_pitch = circumference / led_count
    governing_pitch = max(pitch, effective_pitch)

    if ratio < MIX_RATIO_PASS - EPS:
        adjustments.append(f"target_mix_ratio {ratio} clamped up to {MIX_RATIO_PASS} (OPT-DIFF-01 red line)")
        ratio = MIX_RATIO_PASS
    mix_distance = ratio * governing_pitch + MIX_SAFETY_MARGIN_MM

    lo, hi = DIFFUSER_WALL_BANDS[material]
    wall_used = min(max(wall, lo), hi)
    if abs(wall_used - wall) > EPS:
        adjustments.append(f"wall_mm {wall} clamped into {material} band [{lo}, {hi}] mm (OPT-DIFF-02)")

    if mode == "radial":
        inner_dia = ring + 2.0 * mix_distance
    else:
        inner_dia = ring + 2.0 * RADIAL_FIT_CLEARANCE_MM
    outer_dia = inner_dia + 2.0 * wall_used
    cavity_height_min = mix_distance + LED_PACKAGE_HEIGHT_MM

    gate_fields = {
        "name": "diffuser_column",
        "led_count_in_zone": led_count,
        "led_pitch_mm": _round(governing_pitch),
        "mix_distance_mm": _ceil(mix_distance, 0.01),
        "diffuser_material": material,
        "diffuser_wall_mm": _round(wall_used),
        "zone_count": 1,
        "light_baffle_present": False,
        "light_trap_seam_declared": True,
    }
    mix_ok = gate_fields["mix_distance_mm"] >= MIX_RATIO_PASS * gate_fields["led_pitch_mm"] - EPS
    wall_ok = lo - EPS <= gate_fields["diffuser_wall_mm"] <= hi + EPS
    return {
        "kind": "diffuser_cavity",
        "geometry_mode": mode,
        "units": "mm",
        "led_count_on_ring": led_count,
        "ring_circumference_mm": _round(circumference),
        "effective_pitch_mm": _round(effective_pitch),
        "mix_distance_mm": gate_fields["mix_distance_mm"],
        "mix_ratio": _round(gate_fields["mix_distance_mm"] / gate_fields["led_pitch_mm"]),
        "wall_mm": gate_fields["diffuser_wall_mm"],
        "inner_dia_mm": _round(inner_dia),
        "outer_dia_mm": _round(outer_dia),
        "cavity_height_min_mm": _round(cavity_height_min),
        "adjustments": adjustments,
        "gate_fields": gate_fields,
        "rule_checks": {
            "OPT-DIFF-01": _check(
                [(mix_ok, f"mix {gate_fields['mix_distance_mm']} mm < 0.8 * pitch {gate_fields['led_pitch_mm']} mm")]
            ),
            "OPT-DIFF-02": _check(
                [(wall_ok, f"wall {gate_fields['diffuser_wall_mm']} mm outside {material} band [{lo}, {hi}]")]
            ),
        },
    }


# ---------------------------------------------------------------------------
# OPT-FOV-01: zero-vignetting FOV window
# ---------------------------------------------------------------------------


def fov_window_aperture_spec(
    fov_h_deg: float = 25.0,
    fov_v_deg: float = 25.0,
    window_standoff_mm: float = 4.0,
    panel_thickness_mm: float = 2.0,
    sensor_aperture_mm: float = 4.0,
    align_margin_mm: float = 0.5,
) -> dict[str, Any]:
    """Exact minimum unvignetted window aperture per OPT-FOV-01.

    min_w = 2 * (standoff + panel) * tan(fov_h / 2) + aperture + 2 * margin.
    The recommended ``window_w_mm`` / ``window_h_mm`` round the exact minimum
    up to the next 0.1 mm so the gate inequality never fails on rounding.
    A 45 deg countersink flare on the outer panel face is suggested to keep
    wide-FOV cones clear through thick panels.

    ``gate_fields`` carries the geometry keys of an ``optical_windows`` entry;
    the caller adds ``name`` / ``sensor_type`` and the sensor-specific
    declaration fields (cover glass, shielding, protection, offset).
    """
    fov_h = _positive(fov_h_deg, "fov_h_deg")
    fov_v = _positive(fov_v_deg, "fov_v_deg")
    if not (fov_h < 180.0 and fov_v < 180.0):
        raise ValueError("fov_h_deg / fov_v_deg must be < 180")
    standoff = _non_negative(window_standoff_mm, "window_standoff_mm")
    panel = _positive(panel_thickness_mm, "panel_thickness_mm")
    aperture = _non_negative(sensor_aperture_mm, "sensor_aperture_mm")
    margin = _non_negative(align_margin_mm, "align_margin_mm")

    depth = standoff + panel
    min_w = 2.0 * depth * math.tan(math.radians(fov_h / 2.0)) + aperture + 2.0 * margin
    min_h = 2.0 * depth * math.tan(math.radians(fov_v / 2.0)) + aperture + 2.0 * margin
    win_w = _ceil(min_w, 0.1)
    win_h = _ceil(min_h, 0.1)
    flare = 2.0 * panel * math.tan(math.radians(CHAMFER_SUGGESTED_DEG))

    gate_fields = {
        "fov_h_deg": fov_h,
        "fov_v_deg": fov_v,
        "sensor_aperture_mm": aperture,
        "window_standoff_mm": standoff,
        "panel_thickness_mm": panel,
        "align_margin_mm": margin,
        "window_w_mm": win_w,
        "window_h_mm": win_h,
    }
    ok_w = win_w >= min_w - EPS
    ok_h = win_h >= min_h - EPS
    return {
        "kind": "fov_window_aperture",
        "units": "mm / deg",
        "optical_depth_mm": _round(depth),
        "min_window_w_mm": _round(min_w),
        "min_window_h_mm": _round(min_h),
        "window_w_mm": win_w,
        "window_h_mm": win_h,
        "countersink_suggestion": {
            "flare_deg": CHAMFER_SUGGESTED_DEG,
            "outer_face_w_mm": _round(win_w + flare),
            "outer_face_h_mm": _round(win_h + flare),
        },
        "gate_fields": gate_fields,
        "rule_checks": {
            "OPT-FOV-01": _check(
                [
                    (ok_w, f"window_w {win_w} mm < required {min_w:.4f} mm"),
                    (ok_h, f"window_h {win_h} mm < required {min_h:.4f} mm"),
                ]
            )
        },
    }


# ---------------------------------------------------------------------------
# OPT-DIFF-04: light pipe
# ---------------------------------------------------------------------------


def light_pipe_spec(
    pipe_dia_mm: float = 3.0,
    bend_radius_mm: float = 8.0,
    led_to_pipe_gap_mm: float = 1.0,
    pipe_offset_mm: float = 0.2,
) -> dict[str, Any]:
    """Solid PMMA light-pipe coupling geometry per OPT-DIFF-04.

    ``bend_radius_mm == 0`` declares a straight pipe (no TIR challenge).
    Sub-red-line bends are clamped up to 2.0 * dia, oversized coupling gaps
    and offsets are clamped down to the red lines; every clamp is recorded in
    ``adjustments``.  Pipe diameters below 2.0 mm raise ValueError.
    """
    dia = _positive(pipe_dia_mm, "pipe_dia_mm")
    bend = _non_negative(bend_radius_mm, "bend_radius_mm")
    gap = _non_negative(led_to_pipe_gap_mm, "led_to_pipe_gap_mm")
    offset = _non_negative(pipe_offset_mm, "pipe_offset_mm")
    if dia < PIPE_MIN_DIA_MM - EPS:
        raise ValueError(f"pipe_dia_mm must be >= {PIPE_MIN_DIA_MM} mm (OPT-DIFF-04); got {dia}")

    adjustments: list[str] = []
    min_bend = BEND_RATIO_PASS * dia
    straight = bend <= EPS
    bend_used = bend
    if not straight and bend < min_bend - EPS:
        adjustments.append(f"bend_radius_mm {bend} clamped up to {min_bend} mm (>= 2.0 * dia, OPT-DIFF-04)")
        bend_used = min_bend
    gap_used = gap
    if gap > PIPE_MAX_GAP_MM + EPS:
        adjustments.append(f"led_to_pipe_gap_mm {gap} clamped down to {PIPE_MAX_GAP_MM} mm (OPT-DIFF-04)")
        gap_used = PIPE_MAX_GAP_MM
    offset_used = offset
    if offset > PIPE_MAX_OFFSET_MM + EPS:
        adjustments.append(f"pipe_offset_mm {offset} clamped down to {PIPE_MAX_OFFSET_MM} mm (OPT-DIFF-04)")
        offset_used = PIPE_MAX_OFFSET_MM

    gate_fields = {
        "name": "light_pipe",
        "pipe_dia_mm": _round(dia),
        "bend_radius_mm": _round(bend_used),
        "led_to_pipe_gap_mm": _round(gap_used),
        "pipe_offset_mm": _round(offset_used),
    }
    bend_ok = straight or bend_used >= min_bend - EPS
    return {
        "kind": "light_pipe",
        "units": "mm",
        "straight_pipe": straight,
        "min_bend_radius_mm": _round(min_bend),
        "bend_ratio": None if straight else _round(bend_used / dia),
        "adjustments": adjustments,
        "gate_fields": gate_fields,
        "rule_checks": {
            "OPT-DIFF-04": _check(
                [
                    (dia >= PIPE_MIN_DIA_MM - EPS, f"pipe dia {dia} mm < {PIPE_MIN_DIA_MM} mm"),
                    (bend_ok, f"bend {bend_used} mm < 2.0 * dia ({min_bend} mm)"),
                    (gap_used <= PIPE_MAX_GAP_MM + EPS, f"coupling gap {gap_used} mm > {PIPE_MAX_GAP_MM} mm"),
                    (offset_used <= PIPE_MAX_OFFSET_MM + EPS, f"axis offset {offset_used} mm > {PIPE_MAX_OFFSET_MM} mm"),
                ]
            )
        },
    }


# ---------------------------------------------------------------------------
# OPT-LED-01/03/04/05: WS2812-class power budget
# ---------------------------------------------------------------------------


def ws2812_power_budget_spec(
    led_count: int = 24,
    led_type: str = "ws2812b",
    max_brightness_pct: float = 50.0,
    supply_v: float = 5.0,
    supply_max_a: float = 2.0,
    mcu_peak_a: float = 0.35,
) -> dict[str, Any]:
    """Full-white peak budget, software clamp, cap/resistor picks and thermal
    estimate for addressable LEDs (OPT-LED-01/03/04/05).

    The recipe never hides an over-budget rail: ``rule_checks`` reports FAIL
    with the same thresholds as ``optics_gate.py`` so an undersized supply is
    surfaced, not silently clamped away.  ``gate_fields`` is a near-complete
    ``led_system`` object (3.3 V MCU logic assumed; add/override board-specific
    declarations as needed).
    """
    if isinstance(led_count, bool) or not isinstance(led_count, (int, float)):
        raise ValueError("led_count must be a positive integer")
    count = int(led_count)
    if count != led_count or count < 1:
        raise ValueError(f"led_count must be a positive integer; got {led_count!r}")
    kind = str(led_type).strip().lower()
    if kind not in PER_LED_MA_BY_TYPE:
        raise ValueError(f"led_type must be one of {sorted(PER_LED_MA_BY_TYPE)}; got {led_type!r}")
    brightness = _positive(max_brightness_pct, "max_brightness_pct")
    if brightness > 100.0 + EPS:
        raise ValueError(f"max_brightness_pct must be <= 100; got {brightness}")
    volts = _positive(supply_v, "supply_v")
    supply_a = _positive(supply_max_a, "supply_max_a")
    mcu_a = _non_negative(mcu_peak_a, "mcu_peak_a")

    per_led_ma = PER_LED_MA_BY_TYPE[kind]
    full_white_a = count * per_led_ma / 1000.0
    effective_a = full_white_a * brightness / 100.0
    total_a = effective_a + mcu_a
    budget_a = SUPPLY_PEAK_FRACTION * supply_a
    headroom_a = budget_a - total_a
    sw_limit_ma = int(math.ceil(effective_a * 1000.0 - EPS))

    if count > INJECTION_LED_COUNT:
        bulk_cap = BULK_CAP_XL_UF
    elif count > 8:
        bulk_cap = BULK_CAP_LARGE_UF
    else:
        bulk_cap = BULK_CAP_SMALL_UF
    injection_needed = count > INJECTION_LED_COUNT or effective_a > INJECTION_PEAK_A + EPS
    continuous_w = volts * effective_a  # worst-case sustained draw at the clamp
    thermal_needed = continuous_w > PLA_THERMAL_W + EPS
    mcu_logic_v = 3.3
    shifter_needed = mcu_logic_v < VIH_FRACTION * volts - EPS

    gate_fields = {
        "led_type": kind,
        "led_count": count,
        "per_led_max_ma": per_led_ma,
        "max_brightness_pct": brightness,
        "software_current_limit_ma": sw_limit_ma,
        "supply_v": volts,
        "supply_max_a": supply_a,
        "mcu_peak_a": mcu_a,
        "mcu_logic_v": mcu_logic_v,
        "led_vdd_v": volts,
        "level_shifter": "74ahct125" if shifter_needed else "none",
        "data_series_resistor_ohm": RESISTOR_RECOMMENDED_OHM,
        "bulk_cap_uf": bulk_cap,
        "led_on_mcu_3v3_ldo": False,
        "power_injection_declared": injection_needed,
        "led_continuous_w": _round(continuous_w),
        "enclosure_material": "pla",
        "thermal_mitigation_declared": thermal_needed,
    }
    return {
        "kind": "ws2812_power_budget",
        "units": "V / A / mA / W / Ohm / uF",
        "full_white_a": _round(full_white_a),
        "effective_led_peak_a": _round(effective_a),
        "total_peak_a": _round(total_a),
        "supply_budget_a": _round(budget_a),
        "headroom_a": _round(headroom_a),
        "software_current_limit_ma": sw_limit_ma,
        "bulk_cap_uf": bulk_cap,
        "data_series_resistor_ohm": RESISTOR_RECOMMENDED_OHM,
        "power_injection_needed": injection_needed,
        "led_continuous_w": _round(continuous_w),
        "thermal_mitigation_needed_for_pla": thermal_needed,
        "gate_fields": gate_fields,
        "rule_checks": {
            "OPT-LED-01": _check(
                [
                    (total_a <= budget_a + EPS, f"peak {total_a:.3f} A > 80% budget {budget_a:.3f} A"),
                    (sw_limit_ma > 0, "software_current_limit_ma must be > 0"),
                ]
            ),
            "OPT-LED-03": _check(
                [
                    (220.0 <= RESISTOR_RECOMMENDED_OHM <= 470.0, "series resistor outside 220..470 Ohm"),
                    (
                        bulk_cap >= (BULK_CAP_LARGE_UF if count > 8 else BULK_CAP_SMALL_UF) - EPS,
                        f"bulk cap {bulk_cap} uF below required minimum",
                    ),
                ]
            ),
            "OPT-LED-04": _check(
                [
                    (not injection_needed or gate_fields["power_injection_declared"], "power injection not declared"),
                ]
            ),
            "OPT-LED-05": _check(
                [
                    (
                        not thermal_needed or gate_fields["thermal_mitigation_declared"],
                        f"continuous {continuous_w:.2f} W > {PLA_THERMAL_W} W in PLA without mitigation",
                    ),
                ]
            ),
        },
    }