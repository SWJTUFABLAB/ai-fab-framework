#!/usr/bin/env python3
"""Zero-dependency motion-mechanism gate (motion-mechanism Wave 2-1, Track B).

Public rule mapping (15 rules, shared A/B/C contract):
  MECH-TORQ-01   Torque safety factor >= 2.0
  MECH-TORQ-02   Concurrent stall current <= 0.80 * supply_max_a
  MECH-TORQ-03   Actuator rail isolation from MCU (common ground + bulk cap)
  MECH-TORQ-04   Stall / hard-limit protection strategy declared
  MECH-TORQ-05   Mount wall >= 2.0 mm, >= 2 screws, positive shaft coupling
  MECH-GEAR-01   FDM min module >= 1.0, min teeth >= 12 (WARN 12..16)
  MECH-GEAR-02   Center-distance backlash band [0.10, 0.40] mm
  MECH-GEAR-03   Face width + axial retention + play in [0.20, 0.60] mm
  MECH-GEAR-04   Shaft slide / bearing press fits + seat wall >= 2.4 mm
  MECH-GEAR-05   Single-stage ratio <= 6.0, metal-on-thin-PLA impact mesh
  MECH-GEAR-06   Continuous 360-deg meshing gear has no >=2 consecutive skipped teeth
  MECH-SWEEP-01  Working range inside physical range with >= 5 deg margins
  MECH-SWEEP-02  Sweep envelope clearance >= 1.5 mm (< 1.0 hard FAIL)
  MECH-SWEEP-03  Four-bar closure + min transmission angle >= 30 deg
  MECH-SWEEP-04  Cantilever > 35 mm or radial > 1.5 N needs dual support
  MECH-SWEEP-05  Cable passage rotation <= 270 deg, slack >= 15, bend >= 8

Usage:
    python3 mech_gate.py <mech-spec.json> [--stl-dir DIR] [--kinematics FILE] [--out report.json]

Units: mm, deg, kg*cm, A, N, uF. Missing or malformed safety-critical
inputs produce explicit FAIL/WARN findings; nothing silently passes.
Pure standard library, Python 3.9 compatible.
"""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import math
import struct
import sys
from pathlib import Path
from typing import Any

EPS = 1e-9

TORQUE_SF_MIN = 2.0
STALL_SUPPLY_DERATE = 0.80
MCU_RAIL_STALL_LIMIT_A = 0.300
BULK_CAP_MIN_UF = 220.0
MOUNT_WALL_MIN_MM = 2.0
MOUNT_SCREW_MIN = 2
FDM_MODULE_MIN_MM = 1.0
TEETH_HARD_MIN = 12
TEETH_WARN_MIN = 17
DELTA_A_BAND = (0.10, 0.40)
DELTA_A_JAM_MM = 0.08
DELTA_A_SKIP_MM = 0.50
FACE_WIDTH_ABS_MIN_MM = 4.0
AXIAL_PLAY_BAND = (0.20, 0.60)
SLIDE_CLEARANCE_BAND = (0.20, 0.40)  # diametral, i.e. 0.10..0.20 per side
PRESS_ALLOWANCE_BAND = (0.05, 0.25)
SEAT_WALL_MIN_MM = 2.4
RATIO_MAX = 6.0
PLA_IMPACT_RIM_MIN_MM = 4.0
WORK_MARGIN_MIN_DEG = 5.0
SWEEP_CLEARANCE_MIN_MM = 1.5
SWEEP_CLEARANCE_FAIL_MM = 1.0
MU_MIN_DEG = 30.0
MU_FAIL_DEG = 25.0
CANTILEVER_SPAN_MAX_MM = 35.0
RADIAL_LOAD_MAX_N = 1.5
CABLE_ROTATION_MAX_DEG = 270.0
CABLE_SLACK_MIN_MM = 15.0
CABLE_BEND_MIN_MM = 8.0
SLIDE_LD_MIN = 1.5
SLIDE_CLEARANCE_MIN_MM = 0.05
SLIDE_CLEARANCE_MAX_MM = 0.40
SLIDE_CANTILEVER_FAIL_RATIO = 1.5

VALID_COUPLINGS = {"spline", "d_shaft_setscrew", "keyed"}
VALID_PROTECTIONS = {"soft_limit", "limit_switch", "current_sense", "self_locking"}
METAL_TOKENS = ("metal", "steel", "stainless", "brass", "bronze", "aluminum", "aluminium", "iron", "copper", "zinc")
CURRENT_SENSE_BOM_TOKENS = (
    "ina219", "ina226", "ina3221", "acs712", "current_sense", "current sensor",
    "shunt", "sense resistor", "tmc2209", "stallguard", "检流", "电流检测", "电流传感器", "采样电阻",
)
SLIP_RING_BOM_TOKENS = ("slip ring", "slip_ring", "slipring", "滑环")
DRIVE_BORE_TOKENS = ("spline", "pinion", "servo", "motor", "driver")
POSITIVE_TORQUE_COUPLINGS = {
    "horn_pocket", "servo_horn", "spline_teeth", "d_flat", "d_shaft",
    "set_screw", "keyway", "keyed", "square_boss", "flange_bolts", "pinned", "integral", "integral_union",
}
LID_KEYWORDS = ("lid", "cover", "door", "flap", "hatch", "上盖", "翻盖")
ALL_RULES = [
    "MECH-TORQ-01", "MECH-TORQ-02", "MECH-TORQ-03", "MECH-TORQ-04", "MECH-TORQ-05",
    "MECH-GEAR-01", "MECH-GEAR-02", "MECH-GEAR-03", "MECH-GEAR-04", "MECH-GEAR-05", "MECH-GEAR-06",
    "MECH-SLIDE-01",
    "MECH-COUPLE-01", "MECH-COUPLE-02", "MECH-COUPLE-03", "MECH-SNAP-01",
    "MECH-SWEEP-01", "MECH-SWEEP-02", "MECH-SWEEP-03", "MECH-SWEEP-04", "MECH-SWEEP-05",
]


def _fail(failures: list[str], rule: str, message: str, evidence: str = "E2_calc") -> None:
    failures.append(rule + " [FAIL] [" + evidence + "]: " + message)


def _warn(warnings: list[str], rule: str, message: str, evidence: str = "E2_calc") -> None:
    warnings.append(rule + " [WARN] [" + evidence + "]: " + message)


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _num(
    item: dict[str, Any],
    key: str,
    label: str,
    rule: str,
    failures: list[str],
    minimum: float | None = None,
    strictly_positive: bool = False,
) -> float | None:
    number = _as_float(item.get(key))
    if number is None:
        _fail(failures, rule, label + "." + key + " is missing or not a finite number.", "E1_datasheet")
        return None
    if strictly_positive and number <= 0.0:
        _fail(failures, rule, label + "." + key + " must be > 0; got " + str(number) + ".", "E1_datasheet")
        return None
    if minimum is not None and number < minimum - EPS:
        _fail(failures, rule, label + "." + key + " must be >= " + str(minimum) + "; got " + str(number) + ".", "E1_datasheet")
        return None
    return number


def _bool(
    item: dict[str, Any],
    key: str,
    label: str,
    rule: str,
    failures: list[str],
) -> bool | None:
    value = item.get(key)
    if isinstance(value, bool):
        return value
    _fail(failures, rule, label + "." + key + " is missing or not a boolean.", "E1_datasheet")
    return None


def _name(item: dict[str, Any], fallback: str) -> str:
    value = item.get("name")
    return value if isinstance(value, str) and value.strip() else fallback


def _fmt(value: float, digits: int = 3) -> str:
    return format(round(value, digits), "." + str(digits) + "f")


# ---------------------------------------------------------------------------
# Four-bar analytic sampling (identical math to mech_primitives.py)
# ---------------------------------------------------------------------------


def _four_bar_sample(d: float, a: float, b: float, c: float, theta_deg: float) -> dict[str, Any] | None:
    th = math.radians(theta_deg)
    ax = a * math.cos(th)
    ay = a * math.sin(th)
    vx = ax - d
    vy = ay
    s = math.hypot(vx, vy)
    if s <= EPS:
        return None
    if s > b + c + 1e-7 or s < abs(b - c) - 1e-7:
        return None
    cos_mu = (b * b + c * c - s * s) / (2.0 * b * c)
    cos_mu = max(-1.0, min(1.0, cos_mu))
    mu = math.degrees(math.acos(cos_mu))
    mu_eff = min(mu, 180.0 - mu)
    return {"theta_deg": theta_deg, "diagonal_mm": s, "mu_deg": mu_eff}


def _four_bar_sweep(d: float, a: float, b: float, c: float, lo: float, hi: float) -> dict[str, Any]:
    """Dense 0.5-degree sampling plus exact toggle angles (0/180 mod 360)."""
    span = hi - lo
    n = max(73, int(math.ceil(span / 0.5)) + 1)
    angles = [lo + span * i / (n - 1) for i in range(n)]
    k_lo = math.ceil(lo / 180.0)
    k_hi = math.floor(hi / 180.0)
    for k in range(k_lo, k_hi + 1):
        angles.append(180.0 * k)
    angles = sorted(set(angles))
    mus: list[float] = []
    unreachable: list[float] = []
    for theta in angles:
        sample = _four_bar_sample(d, a, b, c, theta)
        if sample is None:
            unreachable.append(round(theta, 4))
        else:
            mus.append(sample["mu_deg"])
    return {
        "sample_count": len(angles),
        "closure_ok": not unreachable,
        "unreachable_crank_deg": unreachable[:8],
        "unreachable_count": len(unreachable),
        "min_transmission_angle_deg": round(min(mus), 4) if mus else None,
        "max_transmission_angle_deg": round(max(mus), 4) if mus else None,
    }


# ---------------------------------------------------------------------------
# Rule groups
# ---------------------------------------------------------------------------


def _check_actuators(
    actuators: list[Any],
    power_rail: dict[str, Any],
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
) -> dict[str, Any]:
    reports: list[dict[str, Any]] = []
    stall_currents: list[float] = []
    high_current_count = 0

    for idx, raw in enumerate(actuators):
        rule = "MECH-TORQ-01"
        evaluated.add(rule)
        if not isinstance(raw, dict):
            _fail(failures, rule, "actuators[" + str(idx) + "] is not an object.", "E1_datasheet")
            continue
        act = raw
        label = _name(act, "actuators[" + str(idx) + "]")
        rep: dict[str, Any] = {"name": label}
        reports.append(rep)

        atype = act.get("type")
        if not isinstance(atype, str) or atype.lower() not in ("servo", "stepper", "dc_gear"):
            _fail(failures, rule, label + ".type must be servo/stepper/dc_gear.", "E1_datasheet")
        else:
            rep["type"] = atype.lower()

        # MECH-TORQ-01: torque safety factor (stepper pull-out boundary too).
        rated = _num(act, "rated_torque_kgcm", label, rule, failures, strictly_positive=True)
        load = _num(act, "load_torque_kgcm", label, rule, failures, strictly_positive=True)
        if rated is not None and load is not None:
            sf = rated / load
            rep["torque_safety_factor"] = round(sf, 4)
            if sf < TORQUE_SF_MIN - EPS:
                _fail(
                    failures, rule,
                    label + ": torque safety factor " + _fmt(sf, 2) + " < 2.0 (rated "
                    + _fmt(rated, 2) + " / worst-case load " + _fmt(load, 2)
                    + " kg*cm; gravity load must use the worst horizontal lever arm L_max*m*g).",
                )

        # MECH-TORQ-03: rail isolation.
        rule3 = "MECH-TORQ-03"
        evaluated.add(rule3)
        stall = _num(act, "stall_current_a", label, rule3, failures, minimum=0.0)
        mcu_rail = _bool(act, "powered_from_mcu_rail", label, rule3, failures)
        if stall is not None:
            stall_currents.append(stall)
            if stall > MCU_RAIL_STALL_LIMIT_A + EPS:
                high_current_count += 1
                if mcu_rail is True:
                    _fail(
                        failures, rule3,
                        label + ": stall current " + _fmt(stall) + " A > 0.300 A but powered from the MCU "
                        "onboard 5V/3.3V rail; use an independent supply with common ground.",
                    )
        rep["stall_current_a"] = stall

        # MECH-TORQ-04: stall / hard-limit protection.
        rule4 = "MECH-TORQ-04"
        evaluated.add(rule4)
        protection = act.get("stall_protection")
        tokens: list[str]
        if isinstance(protection, str):
            tokens = [protection.strip().lower()]
        elif isinstance(protection, list):
            tokens = [str(p).strip().lower() for p in protection]
        else:
            tokens = []
        sustained_load = load is not None and load > 0.0
        hard_limits = _as_float(act.get("phys_min_deg")) is not None or _as_float(act.get("phys_max_deg")) is not None
        needs_protection = sustained_load or hard_limits
        valid_tokens = [t for t in tokens if t in VALID_PROTECTIONS]
        unknown_tokens = [t for t in tokens if t not in VALID_PROTECTIONS and t != "none"]
        rep["stall_protection"] = tokens
        if unknown_tokens:
            _fail(
                failures, rule4,
                label + ": unknown stall_protection " + ", ".join(unknown_tokens)
                + "; allowed: soft_limit/limit_switch/current_sense/self_locking/none.",
                "E1_datasheet",
            )
        if needs_protection and not valid_tokens:
            _fail(
                failures, rule4,
                label + ": sustained load or mechanical hard limits present but no explicit protection "
                "(soft_limit/limit_switch/current_sense/self_locking) declared.",
            )

        # MECH-TORQ-05: mount + coupling.
        rule5 = "MECH-TORQ-05"
        evaluated.add(rule5)
        wall = _num(act, "mount_wall_mm", label, rule5, failures, strictly_positive=True)
        if wall is not None and wall < MOUNT_WALL_MIN_MM - EPS:
            _fail(failures, rule5, label + ": mount wall " + _fmt(wall, 2) + " mm < 2.0 mm FDM red line.")
        screws = _num(act, "mount_screw_count", label, rule5, failures, minimum=0.0)
        if screws is not None:
            if abs(screws - round(screws)) > 1e-6:
                _fail(failures, rule5, label + ".mount_screw_count must be an integer.", "E1_datasheet")
            elif screws < MOUNT_SCREW_MIN:
                _fail(failures, rule5, label + ": " + str(int(screws)) + " mount screw(s) < 2; single screw cannot stop rotation.")
        coupling = act.get("shaft_coupling")
        coupling_norm = coupling.strip().lower() if isinstance(coupling, str) else ""
        rep["shaft_coupling"] = coupling_norm or None
        if coupling_norm not in VALID_COUPLINGS:
            detail = "glue-only torque transfer on a plain round shaft is forbidden" if coupling_norm == "glue_only" else "missing or invalid (allowed: spline/d_shaft_setscrew/keyed)"
            _fail(failures, rule5, label + ": shaft_coupling " + detail + ".", "E1_datasheet")

        # MECH-SWEEP-01: working-range margins.
        rule_s1 = "MECH-SWEEP-01"
        evaluated.add(rule_s1)
        pmin = _num(act, "phys_min_deg", label, rule_s1, failures)
        pmax = _num(act, "phys_max_deg", label, rule_s1, failures)
        wmin = _num(act, "work_min_deg", label, rule_s1, failures)
        wmax = _num(act, "work_max_deg", label, rule_s1, failures)
        if pmin is not None and pmax is not None and pmax <= pmin:
            _fail(failures, rule_s1, label + ": phys_max_deg must be > phys_min_deg.", "E1_datasheet")
        if wmin is not None and wmax is not None and wmax <= wmin:
            _fail(failures, rule_s1, label + ": work_max_deg must be > work_min_deg.", "E1_datasheet")
        if None not in (pmin, pmax, wmin, wmax) and pmax > pmin and wmax > wmin:
            margin_lo = wmin - pmin
            margin_hi = pmax - wmax
            rep["work_margin_min_deg"] = round(margin_lo, 4)
            rep["work_margin_max_deg"] = round(margin_hi, 4)
            if margin_lo < WORK_MARGIN_MIN_DEG - EPS or margin_hi < WORK_MARGIN_MIN_DEG - EPS:
                _fail(
                    failures, rule_s1,
                    label + ": working range [" + _fmt(wmin, 1) + ", " + _fmt(wmax, 1)
                    + "] leaves margins (" + _fmt(margin_lo, 1) + ", " + _fmt(margin_hi, 1)
                    + ") deg < 5.0 deg against physical limits [" + _fmt(pmin, 1) + ", " + _fmt(pmax, 1)
                    + "]; zero-point drift can slam the internal end stop.",
                )

        # MECH-SWEEP-04: cantilever dual support.
        rule_s4 = "MECH-SWEEP-04"
        evaluated.add(rule_s4)
        span = _num(act, "cantilever_span_mm", label, rule_s4, failures, minimum=0.0)
        radial = _num(act, "radial_load_n", label, rule_s4, failures, minimum=0.0)
        dual = act.get("dual_support")
        triggered = (span is not None and span > CANTILEVER_SPAN_MAX_MM + EPS) or (
            radial is not None and radial > RADIAL_LOAD_MAX_N + EPS
        )
        rep["cantilever_needs_dual_support"] = triggered
        if triggered:
            if dual is not True:
                _fail(
                    failures, rule_s4,
                    label + ": cantilever span " + (_fmt(span, 1) if span is not None else "?")
                    + " mm / radial load " + (_fmt(radial, 2) if radial is not None else "?")
                    + " N exceeds 35.0 mm / 1.5 N but dual_support is not true; the servo output shaft "
                    "must not carry the whole bending moment.",
                )
        elif not isinstance(dual, bool):
            _warn(warnings, rule_s4, label + ".dual_support not declared (not triggered by span/load).", "E1_datasheet")
        rep["dual_support"] = dual if isinstance(dual, bool) else None

    # MECH-TORQ-02: concurrent stall budget.
    rule2 = "MECH-TORQ-02"
    evaluated.add(rule2)
    supply = _num(power_rail, "supply_max_a", "power_rail", rule2, failures, strictly_positive=True)
    count_raw = _num(power_rail, "concurrent_stall_count", "power_rail", rule2, failures, minimum=1.0)
    stall_budget = None
    concurrent_stall = None
    if count_raw is not None and abs(count_raw - round(count_raw)) > 1e-6:
        _fail(failures, rule2, "power_rail.concurrent_stall_count must be an integer.", "E1_datasheet")
        count_raw = None
    if count_raw is not None and stall_currents:
        count = int(round(count_raw))
        if count > len(stall_currents):
            _warn(
                warnings, rule2,
                "concurrent_stall_count " + str(count) + " exceeds actuator count "
                + str(len(stall_currents)) + "; clamped to actuator count.",
            )
            count = len(stall_currents)
        worst = sorted(stall_currents, reverse=True)[:count]
        concurrent_stall = sum(worst)
        if supply is not None:
            stall_budget = STALL_SUPPLY_DERATE * supply
            if concurrent_stall > stall_budget + EPS:
                _fail(
                    failures, rule2,
                    "worst " + str(count) + " concurrent stall current " + _fmt(concurrent_stall)
                    + " A exceeds 0.80 * supply_max_a = " + _fmt(stall_budget)
                    + " A; servo stall will brown out the rail and reboot the MCU.",
                )
    elif count_raw is not None and not stall_currents:
        _fail(failures, rule2, "no valid actuator stall_current_a values to evaluate the stall budget.", "E1_datasheet")

    # MECH-TORQ-03 rail-level prerequisites.
    rule3 = "MECH-TORQ-03"
    _num(power_rail, "voltage_v", "power_rail", rule3, failures, strictly_positive=True)
    if high_current_count > 0:
        ground = _bool(power_rail, "common_ground", "power_rail", rule3, failures)
        if ground is False:
            _fail(failures, rule3, "power_rail.common_ground is false; independent actuator rail must share ground with the MCU.")
        cap = _num(power_rail, "bulk_cap_uf", "power_rail", rule3, failures, minimum=0.0)
        if cap is not None and cap < BULK_CAP_MIN_UF - EPS:
            _fail(
                failures, rule3,
                "power_rail.bulk_cap_uf " + _fmt(cap, 0) + " uF < 220 uF near the actuator rail "
                "(stall transients will dip the rail).",
            )
    else:
        if not isinstance(power_rail.get("common_ground"), bool):
            _warn(warnings, rule3, "power_rail.common_ground not declared.", "E1_datasheet")
        if _as_float(power_rail.get("bulk_cap_uf")) is None:
            _warn(warnings, rule3, "power_rail.bulk_cap_uf not declared.", "E1_datasheet")

    return {
        "actuators": reports,
        "concurrent_stall_a": round(concurrent_stall, 6) if concurrent_stall is not None else None,
        "stall_budget_a": round(stall_budget, 6) if stall_budget is not None else None,
        "stall_utilization_pct": round(100.0 * concurrent_stall / stall_budget, 2)
        if concurrent_stall is not None and stall_budget else None,
        "high_current_actuator_count": high_current_count,
    }


def _check_gears(
    gear_pairs: list[Any],
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    for idx, raw in enumerate(gear_pairs):
        base_rule = "MECH-GEAR-01"
        for rid in ("MECH-GEAR-01", "MECH-GEAR-02", "MECH-GEAR-03", "MECH-GEAR-05", "MECH-GEAR-06"):
            evaluated.add(rid)
        if not isinstance(raw, dict):
            _fail(failures, base_rule, "gear_pairs[" + str(idx) + "] is not an object.", "E1_datasheet")
            continue
        pair = raw
        label = _name(pair, "gear_pairs[" + str(idx) + "]")
        rep: dict[str, Any] = {"name": label}
        reports.append(rep)

        mesh = str(pair.get("mesh_type", "")).lower()
        if mesh not in ("external", "internal"):
            _fail(failures, "MECH-GEAR-02", label + ".mesh_type must be external/internal.", "E1_datasheet")
            mesh = "external"
        rep["mesh_type"] = mesh

        # MECH-GEAR-01: module + teeth.
        m = _num(pair, "module_mm", label, base_rule, failures, strictly_positive=True)
        if m is not None and m < FDM_MODULE_MIN_MM - EPS:
            _fail(failures, base_rule, label + ": module " + _fmt(m, 2) + " mm < 1.0 mm (0.4 mm nozzle FDM red line).")
        z1 = _num(pair, "z1", label, base_rule, failures, strictly_positive=True)
        z2 = _num(pair, "z2", label, base_rule, failures, strictly_positive=True)
        for zkey, zval in (("z1", z1), ("z2", z2)):
            if zval is None:
                continue
            if abs(zval - round(zval)) > 1e-6:
                _fail(failures, base_rule, label + "." + zkey + " must be an integer tooth count.", "E1_datasheet")
                continue
            zint = int(round(zval))
            if zint < TEETH_HARD_MIN:
                _fail(failures, base_rule, label + ": " + zkey + " = " + str(zint) + " < 12 teeth (severe undercut at 20 deg).")
            elif zint < TEETH_WARN_MIN:
                _warn(warnings, base_rule, label + ": " + zkey + " = " + str(zint) + " in 12..16 has mild undercut; prefer z >= 17.")
        if mesh == "internal" and z1 is not None and z2 is not None and z2 <= z1:
            _fail(failures, "MECH-GEAR-02", label + ": internal mesh requires ring gear z2 > pinion z1.", "E1_datasheet")

        # MECH-GEAR-02: center distance + backlash.
        rule2 = "MECH-GEAR-02"
        actual = _num(pair, "actual_center_dist_mm", label, rule2, failures, strictly_positive=True)
        if None not in (m, z1, z2) and actual is not None:
            if mesh == "external":
                a_nom = m * (z1 + z2) / 2.0
            else:
                a_nom = m * abs(z2 - z1) / 2.0
            delta = actual - a_nom
            rep["a_nom_mm"] = round(a_nom, 5)
            rep["delta_a_mm"] = round(delta, 5)
            if delta < DELTA_A_JAM_MM - EPS:
                _fail(
                    failures, rule2,
                    label + ": delta_a " + _fmt(delta) + " mm < 0.08 mm; zero-backlash FDM gears will jam.",
                )
            elif delta > DELTA_A_SKIP_MM + EPS:
                _fail(
                    failures, rule2,
                    label + ": delta_a " + _fmt(delta) + " mm > 0.50 mm; teeth will skip under load.",
                )
            elif delta < DELTA_A_BAND[0] - EPS:
                _warn(warnings, rule2, label + ": delta_a " + _fmt(delta) + " mm below the recommended [0.10, 0.40] band.")
            elif delta > DELTA_A_BAND[1] + EPS:
                _warn(warnings, rule2, label + ": delta_a " + _fmt(delta) + " mm above the recommended [0.10, 0.40] band.")

        # MECH-GEAR-03: face width + axial retention + play.
        rule3 = "MECH-GEAR-03"
        fw = _num(pair, "face_width_mm", label, rule3, failures, strictly_positive=True)
        if fw is not None and m is not None:
            fw_min = max(FACE_WIDTH_ABS_MIN_MM, 3.0 * m)
            rep["face_width_min_mm"] = round(fw_min, 4)
            if fw < fw_min - EPS:
                _fail(failures, rule3, label + ": face width " + _fmt(fw, 2) + " mm < max(4.0, 3.0*m) = " + _fmt(fw_min, 2) + " mm.")
        retention = pair.get("axial_retention")
        retention_ok = retention is True or (
            isinstance(retention, str) and retention.strip().lower() not in ("", "none", "false", "no")
        )
        rep["axial_retention"] = retention if isinstance(retention, (bool, str)) else None
        if not retention_ok:
            _fail(failures, rule3, label + ": axial_retention not declared; gears will walk off the mesh.", "E1_datasheet")
        play = _num(pair, "axial_play_mm", label, rule3, failures, minimum=0.0)
        if play is not None:
            if play < AXIAL_PLAY_BAND[0] - EPS or play > AXIAL_PLAY_BAND[1] + EPS:
                _fail(
                    failures, rule3,
                    label + ": axial play " + _fmt(play, 2) + " mm outside [0.20, 0.60] mm.",
                )

        # MECH-GEAR-05: ratio + material pairing.
        rule5 = "MECH-GEAR-05"
        if z1 is not None and z2 is not None and min(z1, z2) > 0:
            ratio = max(z1, z2) / min(z1, z2)
            rep["ratio_magnitude"] = round(ratio, 4)
            if ratio > RATIO_MAX + EPS:
                _fail(
                    failures, rule5,
                    label + ": single-stage ratio " + _fmt(ratio, 2) + " > 6.0; use two stages or a worm drive.",
                )
        pinion_mat = pair.get("pinion_material")
        gear_mat = pair.get("gear_material")
        pinion_norm = pinion_mat.strip().lower() if isinstance(pinion_mat, str) else ""
        gear_norm = gear_mat.strip().lower() if isinstance(gear_mat, str) else ""
        rep["pinion_material"] = pinion_norm or None
        rep["gear_material"] = gear_norm or None
        if not pinion_norm or not gear_norm:
            _fail(failures, rule5, label + ": pinion_material/gear_material missing; impact pairing cannot be verified.", "E1_datasheet")
        else:
            metal_pinion = any(tok in pinion_norm for tok in METAL_TOKENS)
            pla_gear = "pla" in gear_norm
            if metal_pinion and pla_gear:
                rim = _as_float(pair.get("gear_rim_wall_mm"))
                if rim is None:
                    _warn(
                        warnings, rule5,
                        label + ": metal pinion meshing a PLA gear without gear_rim_wall_mm declared; "
                        "cannot verify the >= 4.0 mm rim requirement for high-impact mesh.",
                    )
                elif rim < PLA_IMPACT_RIM_MIN_MM - EPS:
                    _fail(
                        failures, rule5,
                        label + ": metal pinion drives a thin-wall PLA gear (rim " + _fmt(rim, 2)
                        + " mm < 4.0 mm); high-impact mesh will strip printed teeth.",
                    )

        # MECH-GEAR-06: Continuous 360-deg gear tooth continuity (prevent skipped-tooth loss of mesh).
        rule6 = "MECH-GEAR-06"
        raw_skipped = pair.get("skipped_teeth")
        raw_max_consec = pair.get("max_consecutive_skipped_teeth")
        if raw_skipped is not None or raw_max_consec is not None:
            evaluated.add(rule6)
            is_sector = bool(pair.get("sector_gear", False))
            cont_rot = bool(pair.get("continuous_rotation", not is_sector))
            max_consec = 0
            if isinstance(raw_max_consec, (int, float)):
                max_consec = int(raw_max_consec)
            elif isinstance(raw_skipped, (int, float)):
                max_consec = int(raw_skipped)
            elif isinstance(raw_skipped, list) and raw_skipped:
                z_ref = int(z2) if (z2 is not None and z2 >= 4) else None
                idxs = sorted({int(x) % z_ref if z_ref else int(x) for x in raw_skipped if isinstance(x, (int, float))})
                if idxs:
                    cur = 1
                    max_consec = 1
                    for k in range(1, len(idxs)):
                        if idxs[k] == idxs[k - 1] + 1:
                            cur += 1
                            max_consec = max(max_consec, cur)
                        else:
                            cur = 1
                    # Wrap-around consecutive check on circular gear
                    if z_ref and len(idxs) < z_ref and idxs[0] == 0 and idxs[-1] == z_ref - 1:
                        lead = 1
                        while lead < len(idxs) and idxs[lead] == lead:
                            lead += 1
                        tail = 1
                        while tail < len(idxs) and idxs[-1 - tail] == z_ref - 1 - tail:
                            tail += 1
                        max_consec = max(max_consec, lead + tail)
            rep["max_consecutive_skipped_teeth"] = max_consec
            if cont_rot and max_consec >= 2:
                _fail(
                    failures, rule6,
                    label + f": continuous 360-deg meshing gear skips {max_consec} consecutive teeth "
                    "(gap exceeds ~1.6-pitch involute contact ratio and will lose mesh / jam); "
                    "use a separate skirt/hub homing notch instead of deleting gear teeth.",
                )
            elif cont_rot and max_consec == 1:
                _warn(
                    warnings, rule6,
                    label + ": continuous 360-deg meshing gear skips 1 tooth; may cause impact/backlash jump at mesh zone.",
                )
    return reports


def _check_bearings(
    bearings: list[Any],
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    rule = "MECH-GEAR-04"
    for idx, raw in enumerate(bearings):
        evaluated.add(rule)
        if not isinstance(raw, dict):
            _fail(failures, rule, "bearings_and_shafts[" + str(idx) + "] is not an object.", "E1_datasheet")
            continue
        item = raw
        label = _name(item, "bearings_and_shafts[" + str(idx) + "]")
        rep: dict[str, Any] = {"name": label}
        reports.append(rep)
        fit = str(item.get("fit_type", "")).lower()
        rep["fit_type"] = fit or None
        nominal = _num(item, "nominal_d_mm", label, rule, failures, strictly_positive=True)
        hole = _num(item, "hole_d_mm", label, rule, failures, strictly_positive=True)
        if fit == "fdm_shaft_slide":
            if nominal is not None and hole is not None:
                clearance = hole - nominal
                rep["diametral_clearance_mm"] = round(clearance, 5)
                if clearance < SLIDE_CLEARANCE_BAND[0] - EPS:
                    _fail(
                        failures, rule,
                        label + ": slide-fit diametral clearance " + _fmt(clearance)
                        + " mm < 0.20 mm (0.10 mm per side); FDM hole will seize on the shaft.",
                    )
                elif clearance > SLIDE_CLEARANCE_BAND[1] + EPS:
                    _fail(
                        failures, rule,
                        label + ": slide-fit diametral clearance " + _fmt(clearance)
                        + " mm > 0.40 mm (0.20 mm per side); shaft will wobble.",
                    )
        elif fit == "fdm_bearing_seat":
            wall = _num(item, "housing_wall_mm", label, rule, failures, strictly_positive=True)
            if wall is not None and wall < SEAT_WALL_MIN_MM - EPS:
                _fail(failures, rule, label + ": bearing seat wall " + _fmt(wall, 2) + " mm < 2.4 mm; FDM seat may crack.")
            if nominal is not None and hole is not None:
                clearance = hole - nominal
                rep["seat_clearance_mm"] = round(clearance, 5)
                if clearance < PRESS_ALLOWANCE_BAND[0] - EPS:
                    _fail(
                        failures, rule,
                        label + ": FDM bearing seat clearance " + _fmt(clearance)
                        + " mm < +0.05 mm (hole " + _fmt(hole, 2) + " vs OD " + _fmt(nominal, 2)
                        + " mm); negative/zero clearance in FDM shrinks tight and cracks PETG/PLA housings "
                        "(use bearing_608zz_seat_spec, e.g. +0.16..+0.20 mm).",
                    )
                elif clearance > PRESS_ALLOWANCE_BAND[1] + EPS:
                    _fail(
                        failures, rule,
                        label + ": FDM bearing seat clearance " + _fmt(clearance)
                        + " mm > +0.25 mm; bearing outer ring will spin loose.",
                    )
        elif fit == "bearing_press":
            wall = _num(item, "housing_wall_mm", label, rule, failures, strictly_positive=True)
            if wall is not None and wall < SEAT_WALL_MIN_MM - EPS:
                _fail(failures, rule, label + ": bearing seat wall " + _fmt(wall, 2) + " mm < 2.4 mm; press fit can split the seat.")
            if nominal is not None and hole is not None:
                allowance = nominal - hole
                rep["press_allowance_mm"] = round(allowance, 5)
                if allowance < PRESS_ALLOWANCE_BAND[0] - EPS:
                    _fail(
                        failures, rule,
                        label + ": press allowance " + _fmt(allowance)
                        + " mm < 0.05 mm; bearing outer ring will spin or fall out.",
                    )
                elif allowance > PRESS_ALLOWANCE_BAND[1] + EPS:
                    _fail(
                        failures, rule,
                        label + ": press allowance " + _fmt(allowance)
                        + " mm > 0.25 mm; insertion will crack the FDM housing.",
                    )
                else:
                    mat_blob = (str(item.get("material", "")) + " " + str(item.get("note", ""))).lower()
                    if any(tok in mat_blob for tok in ("petg", "pla", "abs", "asa", "fdm", "3d")):
                        _warn(
                            warnings, rule,
                            label + ": bearing_press uses negative clearance (" + _fmt(hole, 2) + " < "
                            + _fmt(nominal, 2) + " mm) in FDM plastic; this shrinks tight and risks cracking "
                            "— prefer fit_type='fdm_bearing_seat' (+0.16..+0.20 mm via bearing_608zz_seat_spec).",
                        )
        else:
            _fail(failures, rule, label + ".fit_type must be fdm_shaft_slide/fdm_bearing_seat/bearing_press.", "E1_datasheet")
    return reports


def _check_linkages(
    linkages: list[Any],
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    rule = "MECH-SWEEP-03"
    for idx, raw in enumerate(linkages):
        evaluated.add(rule)
        if not isinstance(raw, dict):
            _fail(failures, rule, "linkages[" + str(idx) + "] is not an object.", "E1_datasheet")
            continue
        link = raw
        label = _name(link, "linkages[" + str(idx) + "]")
        rep: dict[str, Any] = {"name": label}
        reports.append(rep)
        ltype = str(link.get("type", "")).lower()
        if ltype != "four_bar":
            _fail(failures, rule, label + ".type must be four_bar (only analytic type supported).", "E1_datasheet")
            continue
        d = _num(link, "ground_mm", label, rule, failures, strictly_positive=True)
        a = _num(link, "crank_mm", label, rule, failures, strictly_positive=True)
        b = _num(link, "coupler_mm", label, rule, failures, strictly_positive=True)
        c = _num(link, "rocker_mm", label, rule, failures, strictly_positive=True)
        lo = _num(link, "crank_min_deg", label, rule, failures)
        hi = _num(link, "crank_max_deg", label, rule, failures)
        if lo is not None and hi is not None and hi <= lo:
            _fail(failures, rule, label + ": crank_max_deg must be > crank_min_deg.", "E1_datasheet")
            continue
        if None in (d, a, b, c, lo, hi):
            continue
        sweep = _four_bar_sweep(d, a, b, c, lo, hi)
        rep.update(sweep)
        if not sweep["closure_ok"]:
            _fail(
                failures, rule,
                label + ": four-bar loop cannot close at " + str(sweep["unreachable_count"])
                + " sampled crank angle(s), e.g. " + str(sweep["unreachable_crank_deg"][:3])
                + " deg (triangle condition |b-c| <= s <= b+c violated).",
            )
        mu_min = sweep["min_transmission_angle_deg"]
        if mu_min is not None:
            if mu_min < MU_FAIL_DEG - EPS:
                _fail(
                    failures, rule,
                    label + ": min transmission angle " + _fmt(mu_min, 2)
                    + " deg < 25.0 deg; mechanism enters dead-point lock and the servo will snap links.",
                )
            elif mu_min < MU_MIN_DEG - EPS:
                _warn(
                    warnings, rule,
                    label + ": min transmission angle " + _fmt(mu_min, 2) + " deg below the 30.0 deg red line.",
                )
    return reports


def _check_sweeps_and_cables(
    sweeps: dict[str, Any],
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
) -> dict[str, Any]:
    # MECH-SWEEP-02: envelope clearance.
    rule2 = "MECH-SWEEP-02"
    evaluated.add(rule2)
    clearance = _num(sweeps, "min_sweep_clearance_mm", "sweeps_and_cables", rule2, failures)
    if clearance is not None:
        if clearance < SWEEP_CLEARANCE_FAIL_MM - EPS:
            _fail(
                failures, rule2,
                "min sweep clearance " + _fmt(clearance, 2) + " mm < 1.0 mm; moving parts will collide.",
            )
        elif clearance < SWEEP_CLEARANCE_MIN_MM - EPS:
            _warn(
                warnings, rule2,
                "min sweep clearance " + _fmt(clearance, 2) + " mm in [1.0, 1.5); FDM tolerance stack-up may close the gap.",
            )

    # MECH-SWEEP-05: cable passages.
    rule5 = "MECH-SWEEP-05"
    passages = sweeps.get("cable_passages")
    cable_reports: list[dict[str, Any]] = []
    if passages is None:
        _warn(warnings, rule5, "sweeps_and_cables.cable_passages not declared; declare [] if no cable crosses a rotating joint.", "E1_datasheet")
    elif not isinstance(passages, list):
        _fail(failures, rule5, "sweeps_and_cables.cable_passages must be a list.", "E1_datasheet")
    else:
        for idx, raw in enumerate(passages):
            evaluated.add(rule5)
            if not isinstance(raw, dict):
                _fail(failures, rule5, "cable_passages[" + str(idx) + "] is not an object.", "E1_datasheet")
                continue
            cable = raw
            label = _name(cable, "cable_passages[" + str(idx) + "]")
            rep: dict[str, Any] = {"name": label}
            cable_reports.append(rep)
            slip = _bool(cable, "slip_ring", label, rule5, failures)
            rotation = _num(cable, "max_rotation_deg", label, rule5, failures, minimum=0.0)
            slack = _num(cable, "slack_mm", label, rule5, failures, minimum=0.0)
            bend = _num(cable, "min_bend_radius_mm", label, rule5, failures, strictly_positive=True)
            if rotation is not None and slip is False and rotation > CABLE_ROTATION_MAX_DEG + EPS:
                _fail(
                    failures, rule5,
                    label + ": max rotation " + _fmt(rotation, 1)
                    + " deg > 270 deg without a slip ring; the harness will twist off.",
                )
            if slack is not None and slack < CABLE_SLACK_MIN_MM - EPS:
                _fail(failures, rule5, label + ": cable slack " + _fmt(slack, 1) + " mm < 15.0 mm.")
            if bend is not None and bend < CABLE_BEND_MIN_MM - EPS:
                _fail(failures, rule5, label + ": min bend radius " + _fmt(bend, 1) + " mm < 8.0 mm.")
            rep["rotation_ok"] = None if rotation is None or slip is None else (slip is True or rotation <= CABLE_ROTATION_MAX_DEG + EPS)
            rep["slack_ok"] = None if slack is None else slack >= CABLE_SLACK_MIN_MM - EPS
            rep["bend_ok"] = None if bend is None else bend >= CABLE_BEND_MIN_MM - EPS
    return {"min_sweep_clearance_mm": clearance, "cable_passages": cable_reports}


def _check_rack_pinions(
    rack_items: list[Any],
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    for idx, raw in enumerate(rack_items):
        for rid in ("MECH-GEAR-01", "MECH-GEAR-02", "MECH-GEAR-03", "MECH-GEAR-05"):
            evaluated.add(rid)
        if not isinstance(raw, dict):
            _fail(failures, "MECH-GEAR-01", "rack_pinion[" + str(idx) + "] is not an object.", "E1_datasheet")
            continue
        item = raw
        label = _name(item, "rack_pinion[" + str(idx) + "]")
        rep: dict[str, Any] = {"name": label}
        reports.append(rep)

        m = _num(item, "module_mm", label, "MECH-GEAR-01", failures, strictly_positive=True)
        if m is not None and m < FDM_MODULE_MIN_MM - EPS:
            _fail(failures, "MECH-GEAR-01", label + ": module " + _fmt(m, 2) + " mm < 1.0 mm (0.4 mm nozzle FDM red line).")
        zp = _num(item, "pinion_teeth", label, "MECH-GEAR-01", failures, strictly_positive=True)
        zr = _num(item, "rack_teeth", label, "MECH-GEAR-01", failures, strictly_positive=True)
        if zp is not None:
            if abs(zp - round(zp)) > 1e-6:
                _fail(failures, "MECH-GEAR-01", label + ".pinion_teeth must be an integer.", "E1_datasheet")
            else:
                zint = int(round(zp))
                rep["pinion_teeth"] = zint
                if zint < TEETH_HARD_MIN:
                    _fail(failures, "MECH-GEAR-01", label + ": pinion_teeth = " + str(zint) + " < 12 (severe undercut).")
                elif zint < TEETH_WARN_MIN:
                    _warn(warnings, "MECH-GEAR-01", label + ": pinion_teeth = " + str(zint) + " in 12..16 has mild undercut; prefer >= 17.")
        if zr is not None and (abs(zr - round(zr)) > 1e-6 or int(round(zr)) < 4):
            _fail(failures, "MECH-GEAR-01", label + ".rack_teeth must be an integer >= 4.", "E1_datasheet")

        delta = _as_float(item.get("center_distance_offset_mm"))
        if delta is None:
            delta = _as_float(item.get("delta_a_mm"))
        if delta is None:
            _fail(failures, "MECH-GEAR-02", label + ".center_distance_offset_mm is missing.", "E1_datasheet")
        else:
            rep["center_distance_offset_mm"] = round(delta, 5)
            if delta < DELTA_A_JAM_MM - EPS:
                _fail(failures, "MECH-GEAR-02", label + ": center_distance_offset " + _fmt(delta) + " mm < 0.08 mm; rack-pinion will jam.")
            elif delta > DELTA_A_SKIP_MM + EPS:
                _fail(failures, "MECH-GEAR-02", label + ": center_distance_offset " + _fmt(delta) + " mm > 0.50 mm; teeth will skip.")
            elif delta < DELTA_A_BAND[0] - EPS or delta > DELTA_A_BAND[1] + EPS:
                _warn(warnings, "MECH-GEAR-02", label + ": center_distance_offset " + _fmt(delta) + " mm outside [0.10, 0.40] mm band.")

        fw = _num(item, "face_width_mm", label, "MECH-GEAR-03", failures, strictly_positive=True)
        if fw is not None and m is not None:
            fw_min = max(FACE_WIDTH_ABS_MIN_MM, 3.0 * m)
            rep["face_width_min_mm"] = round(fw_min, 4)
            if fw < fw_min - EPS:
                _fail(failures, "MECH-GEAR-03", label + ": face width " + _fmt(fw, 2) + " mm < max(4.0, 3.0*m) = " + _fmt(fw_min, 2) + " mm.")

        usable = _as_float(item.get("usable_travel_mm"))
        req_stroke = _as_float(item.get("stroke_required_mm"))
        if usable is not None and req_stroke is not None:
            rep["travel_margin_mm"] = round(usable - req_stroke, 4)
            if usable < req_stroke - EPS:
                _fail(failures, "MECH-GEAR-03", label + ": usable_travel_mm " + _fmt(usable, 2) + " < stroke_required_mm " + _fmt(req_stroke, 2) + ".")

        pinion_mat = str(item.get("pinion_material", "")).strip().lower()
        rack_mat = str(item.get("rack_material", "")).strip().lower()
        if pinion_mat and rack_mat:
            if any(tok in pinion_mat for tok in METAL_TOKENS) and "pla" in rack_mat:
                backing = _as_float(item.get("backing_height_mm"))
                if backing is not None and backing < PLA_IMPACT_RIM_MIN_MM - EPS:
                    _fail(failures, "MECH-GEAR-05", label + ": metal pinion drives thin-backing PLA rack (" + _fmt(backing, 2) + " mm < 4.0 mm).")
    return reports


def _check_linear_guides(
    guides: list[Any],
    kin_payload: Any,
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    rule = "MECH-SLIDE-01"
    evaluated.add(rule)
    has_prismatic = False
    if isinstance(kin_payload, dict):
        for j in kin_payload.get("joints") or []:
            if isinstance(j, dict) and str(j.get("type", "")).lower() == "prismatic":
                has_prismatic = True
                break

    if not guides:
        if has_prismatic:
            evaluated.add(rule)
            _warn(
                warnings, rule,
                "kinematics declares a prismatic joint but spec.linear_guides is missing/empty; "
                "declare linear_guides (guide_length_mm, guide_width_mm, radial_clearance_mm, guide_count, cantilever_offset_mm) "
                "to verify MECH-SLIDE-01 L/D >= 1.5 and anti-binding clearance.",
                "E1_datasheet",
            )
        return reports

    for idx, raw in enumerate(guides):
        evaluated.add(rule)
        if not isinstance(raw, dict):
            _fail(failures, rule, "linear_guides[" + str(idx) + "] is not an object.", "E1_datasheet")
            continue
        g = raw
        label = _name(g, "linear_guides[" + str(idx) + "]")
        rep: dict[str, Any] = {"name": label}
        reports.append(rep)

        glen = _num(g, "guide_length_mm", label, rule, failures, strictly_positive=True)
        gwid = _as_float(g.get("guide_width_mm"))
        if gwid is None:
            gwid = _as_float(g.get("guide_diameter_mm"))
        if gwid is None or gwid <= 0.0:
            _fail(failures, rule, label + ".guide_width_mm (or guide_diameter_mm) must be > 0.", "E1_datasheet")
            gwid = None

        min_eng = _as_float(g.get("min_engaged_length_mm"))
        eff_len = glen if (glen is not None and min_eng is None) else (
            min(glen, min_eng) if (glen is not None and min_eng is not None) else min_eng
        )
        if eff_len is not None and gwid is not None:
            ld = eff_len / gwid
            rep["effective_length_mm"] = round(eff_len, 4)
            rep["ld_ratio"] = round(ld, 4)
            if ld < SLIDE_LD_MIN - EPS:
                _fail(
                    failures, rule,
                    label + ": worst-case L/D = " + _fmt(ld, 2) + " (" + _fmt(eff_len, 1) + " / " + _fmt(gwid, 1)
                    + " mm) < 1.5; linear slide will bind (drawer-effect jamming).",
                )

        clr = _as_float(g.get("radial_clearance_mm"))
        if clr is not None:
            rep["radial_clearance_mm"] = round(clr, 4)
            if clr < SLIDE_CLEARANCE_MIN_MM - EPS:
                _fail(failures, rule, label + ": radial_clearance_mm " + _fmt(clr, 2) + " mm < 0.05 mm; FDM slide will seize.")
            elif clr > SLIDE_CLEARANCE_MAX_MM + EPS:
                _fail(
                    failures, rule,
                    label + ": radial_clearance_mm " + _fmt(clr, 2) + " mm > 0.40 mm; slot is too loose to constrain "
                    "pitch/roll (use 0.15..0.35 mm sliding clearance or real linear rails).",
                )

        gcount_raw = _as_float(g.get("guide_count"))
        gcount = int(round(gcount_raw)) if gcount_raw is not None and gcount_raw >= 1 else 1
        rep["guide_count"] = gcount
        cantilever = _as_float(g.get("cantilever_offset_mm"))
        if cantilever is not None:
            rep["cantilever_offset_mm"] = round(cantilever, 4)
            if gcount == 1 and eff_len is not None:
                if cantilever > SLIDE_CANTILEVER_FAIL_RATIO * eff_len + EPS:
                    _fail(
                        failures, rule,
                        label + ": single-sided guide carries eccentric load offset " + _fmt(cantilever, 1)
                        + " mm > 1.5 * engaged length (" + _fmt(SLIDE_CANTILEVER_FAIL_RATIO * eff_len, 1)
                        + " mm); carriage will tilt and bind under load. Add an opposing guide rail or center the drive.",
                    )
                elif cantilever > eff_len + EPS:
                    _warn(
                        warnings, rule,
                        label + ": single-sided guide eccentric offset " + _fmt(cantilever, 1)
                        + " mm exceeds engaged length " + _fmt(eff_len, 1) + " mm; consider dual-rail guidance.",
                    )
    return reports


def _check_bom_crosscheck(
    actuators: list[Any],
    sweeps: dict[str, Any],
    bom_path: Path,
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
    *,  # optional CAD fastener & bearing cross-checks (MECH-BOM-01)
    fasteners: list[Any] | None = None,
    bearings: list[Any] | None = None,
) -> dict[str, Any]:
    res: dict[str, Any] = {"bom_path": str(bom_path), "checked": False, "row_count": 0}
    if not bom_path.is_file():
        _fail(failures, "MECH-TORQ-04", "--bom file '" + str(bom_path) + "' not found.", "E1_datasheet")
        return res
    try:
        with bom_path.open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
    except OSError as exc:
        _fail(failures, "MECH-TORQ-04", "Cannot read --bom '" + str(bom_path) + "': " + str(exc), "E1_datasheet")
        return res
    res["checked"] = True
    res["row_count"] = len(rows)
    blob = " ".join(
        str(r.get(k, "")) for r in rows for k in ("item", "catalog_ref", "notes", "part", "name", "description")
    ).lower()

    has_current_sense_hw = any(tok in blob for tok in CURRENT_SENSE_BOM_TOKENS)
    res["has_current_sense_hw"] = has_current_sense_hw
    for idx, raw in enumerate(actuators):
        if not isinstance(raw, dict):
            continue
        prot = raw.get("stall_protection")
        tokens = [prot.strip().lower()] if isinstance(prot, str) else (
            [str(p).strip().lower() for p in prot] if isinstance(prot, list) else []
        )
        if "current_sense" in tokens and not has_current_sense_hw:
            evaluated.add("MECH-TORQ-04")
            _fail(
                failures, "MECH-TORQ-04",
                _name(raw, "actuators[" + str(idx) + "]") + ": declares stall_protection='current_sense' "
                "but bom.csv contains no current-sensing hardware (e.g. INA219/ACS712/shunt/TMC2209).",
                "E1_datasheet",
            )

    has_slip_ring_hw = any(tok in blob for tok in SLIP_RING_BOM_TOKENS)
    res["has_slip_ring_hw"] = has_slip_ring_hw
    for idx, raw in enumerate(sweeps.get("cable_passages") or []):
        if isinstance(raw, dict) and raw.get("slip_ring") is True and not has_slip_ring_hw:
            evaluated.add("MECH-SWEEP-05")
            _fail(
                failures, "MECH-SWEEP-05",
                _name(raw, "cable_passages[" + str(idx) + "]") + ": declares slip_ring=true but bom.csv has no slip ring.",
                "E1_datasheet",
            )

    # MECH-BOM-01: CAD fastener clearance & BOM quantity / set-screw cross-check (LSN-0039)
    import re as _re
    set_screw_tokens = ("set screw", "set-screw", "grub screw", "顶丝", "紧定")
    has_set_screw_bom = any(tok in blob for tok in set_screw_tokens)
    res["has_set_screw_bom"] = has_set_screw_bom

    for idx, raw in enumerate(bearings or []):
        if not isinstance(raw, dict):
            continue
        tc = str(raw.get("torque_coupling", "")).strip().lower()
        if tc == "set_screw" and not has_set_screw_bom:
            evaluated.add("MECH-BOM-01")
            _fail(
                failures, "MECH-BOM-01",
                _name(raw, "bearings_and_shafts[" + str(idx) + "]") + ": declares torque_coupling='set_screw' "
                "but bom.csv lists no set screw / grub screw / 顶丝.",
                "E1_datasheet",
            )

    if isinstance(fasteners, list) and fasteners:
        evaluated.add("MECH-BOM-01")
        # Aggregate BOM quantities by metric thread size (e.g. m2, m2.5, m3, m4, m5)
        bom_qty_by_thread: dict[str, int] = {}
        thread_re = _re.compile(r"\b(m\d+(?:\.\d+)?)(?=\b|[x×\s\-])", _re.IGNORECASE)
        for r in rows:
            row_txt = " ".join(str(r.get(k, "")) for k in ("item", "name", "part", "notes", "description"))
            m_th = thread_re.search(row_txt)
            if not m_th:
                continue
            th_key = m_th.group(1).lower()
            try:
                q_val = int(float(str(r.get("qty", r.get("quantity", "1"))).strip() or "1"))
            except ValueError:
                q_val = 1
            bom_qty_by_thread[th_key] = bom_qty_by_thread.get(th_key, 0) + max(q_val, 0)
        res["bom_fastener_qty_by_thread"] = bom_qty_by_thread

        req_by_thread: dict[str, int] = {}
        for idx, f in enumerate(fasteners):
            if not isinstance(f, dict):
                continue
            flabel = _name(f, "fasteners[" + str(idx) + "]")
            th_raw = str(f.get("thread", "")).strip().lower()
            m_th = thread_re.search(th_raw)
            th_key = m_th.group(1).lower() if m_th else ""
            qty_req = int(f.get("qty", 1) or 1)
            if th_key:
                req_by_thread[th_key] = req_by_thread.get(th_key, 0) + max(qty_req, 0)
                nom_d = float(th_key[1:])
                clr_d = _as_float(f.get("clearance_hole_d_mm"))
                if clr_d is not None and clr_d < nom_d + 0.10 - EPS:
                    _fail(
                        failures, "MECH-BOM-01",
                        flabel + f": clearance_hole_d_mm={_fmt(clr_d, 2)} mm is too small for {th_key.upper()} "
                        f"(nominal Ø{_fmt(nom_d, 1)} mm; require >= {_fmt(nom_d + 0.10, 2)} mm).",
                        "E2_calc",
                    )
            fkind = str(f.get("kind", "")).strip().lower()
            if fkind in ("set_screw", "grub_screw"):
                if not has_set_screw_bom:
                    _fail(
                        failures, "MECH-BOM-01",
                        flabel + ": CAD fastener requires set_screw/grub_screw but bom.csv has no set screw / 顶丝 entry.",
                        "E1_datasheet",
                    )
                hub_t = _as_float(f.get("hub_thickness_mm") or f.get("part_thickness_mm"))
                if th_key and hub_t is not None:
                    nom_d = float(th_key[1:])
                    min_hub_t = nom_d + 1.5
                    if hub_t < min_hub_t - EPS:
                        _fail(
                            failures, "MECH-BOM-01",
                            flabel + f": radial {th_key.upper()} set screw requires hub/part thickness >= "
                            f"{_fmt(min_hub_t, 1)} mm (got {_fmt(hub_t, 2)} mm); screw pilot will punch through walls.",
                            "E2_calc",
                        )
        for th_key, req_q in req_by_thread.items():
            bom_q = bom_qty_by_thread.get(th_key, 0)
            if bom_q < req_q:
                _fail(
                    failures, "MECH-BOM-01",
                    f"CAD fasteners require {req_q}x {th_key.upper()} screw(s) but bom.csv only lists {bom_q}x.",
                    "E1_datasheet",
                )
    return res


# ---------------------------------------------------------------------------
# 3D multi-pose swept collision (fab-kinematics/v1)
# ---------------------------------------------------------------------------

Vec3 = tuple[float, float, float]
Mat3 = tuple[Vec3, Vec3, Vec3]
Tri3 = tuple[Vec3, Vec3, Vec3]
BBox3 = tuple[float, float, float, float, float, float]


def _v_add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _v_sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _v_dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _v_cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _v_norm(a: Vec3) -> Vec3 | None:
    mag = math.sqrt(_v_dot(a, a))
    if mag < EPS:
        return None
    return (a[0] / mag, a[1] / mag, a[2] / mag)


def _mat3_identity() -> Mat3:
    return ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def _mat3_mul(a: Mat3, b: Mat3) -> Mat3:
    return (
        (
            a[0][0] * b[0][0] + a[0][1] * b[1][0] + a[0][2] * b[2][0],
            a[0][0] * b[0][1] + a[0][1] * b[1][1] + a[0][2] * b[2][1],
            a[0][0] * b[0][2] + a[0][1] * b[1][2] + a[0][2] * b[2][2],
        ),
        (
            a[1][0] * b[0][0] + a[1][1] * b[1][0] + a[1][2] * b[2][0],
            a[1][0] * b[0][1] + a[1][1] * b[1][1] + a[1][2] * b[2][1],
            a[1][0] * b[0][2] + a[1][1] * b[1][2] + a[1][2] * b[2][2],
        ),
        (
            a[2][0] * b[0][0] + a[2][1] * b[1][0] + a[2][2] * b[2][0],
            a[2][0] * b[0][1] + a[2][1] * b[1][1] + a[2][2] * b[2][1],
            a[2][0] * b[0][2] + a[2][1] * b[1][2] + a[2][2] * b[2][2],
        ),
    )


def _mat3_vec(m: Mat3, v: Vec3) -> Vec3:
    return (
        m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
        m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
        m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2],
    )


def _rodrigues_mat3(axis: Vec3, angle_rad: float) -> Mat3:
    ux, uy, uz = axis
    c = math.cos(angle_rad)
    s = math.sin(angle_rad)
    omc = 1.0 - c
    return (
        (c + ux * ux * omc, ux * uy * omc - uz * s, ux * uz * omc + uy * s),
        (uy * ux * omc + uz * s, c + uy * uy * omc, uy * uz * omc - ux * s),
        (uz * ux * omc - uy * s, uz * uy * omc + ux * s, c + uz * uz * omc),
    )


def _load_stl_triangles(path: Path) -> list[Tri3]:
    """Load triangles from binary STL (with ASCII STL fallback), pure stdlib."""
    data = path.read_bytes()
    if len(data) >= 84:
        tri_count = struct.unpack_from("<I", data, 80)[0]
        if 84 + tri_count * 50 == len(data):
            tris: list[Tri3] = []
            unpack = struct.Struct("<3f3f3f3fH").unpack_from
            offset = 84
            for _ in range(tri_count):
                vals = unpack(data, offset)
                tris.append(
                    (
                        (vals[3], vals[4], vals[5]),
                        (vals[6], vals[7], vals[8]),
                        (vals[9], vals[10], vals[11]),
                    )
                )
                offset += 50
            return tris
    # ASCII fallback
    text = data.decode("utf-8", errors="ignore")
    verts: list[Vec3] = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("vertex"):
            parts = s.split()
            if len(parts) == 4:
                verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
    return [(verts[i], verts[i + 1], verts[i + 2]) for i in range(0, len(verts) - 2, 3)]


def _transform_tris(tris: list[Tri3], rot: Mat3, trans: Vec3) -> list[Tri3]:
    return [
        (
            _v_add(_mat3_vec(rot, a), trans),
            _v_add(_mat3_vec(rot, b), trans),
            _v_add(_mat3_vec(rot, c), trans),
        )
        for a, b, c in tris
    ]


def _tri_bbox(tri: Tri3) -> BBox3:
    a, b, c = tri
    return (
        min(a[0], b[0], c[0]),
        min(a[1], b[1], c[1]),
        min(a[2], b[2], c[2]),
        max(a[0], b[0], c[0]),
        max(a[1], b[1], c[1]),
        max(a[2], b[2], c[2]),
    )


def _mesh_bbox(tris: list[Tri3]) -> BBox3:
    if not tris:
        return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    xs = [v[0] for t in tris for v in t]
    ys = [v[1] for t in tris for v in t]
    zs = [v[2] for t in tris for v in t]
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))


def _bbox_overlap(a: BBox3, b: BBox3, pad: float = 0.0) -> bool:
    return (
        a[0] <= b[3] + pad and a[3] >= b[0] - pad
        and a[1] <= b[4] + pad and a[4] >= b[1] - pad
        and a[2] <= b[5] + pad and a[5] >= b[2] - pad
    )


def _segment_intersects_tri(p0: Vec3, p1: Vec3, tri: Tri3, tol: float = 1e-4) -> bool:
    """Moller-Trumbore ray-segment vs triangle intersection.

    Uses boundary-inclusive barycentric bounds (u, v) so co-aligned sliding
    solids (e.g. a rack gliding along identical Z/Y planes) still trigger when
    an edge pierces a face strictly between its endpoints (tol < t < 1 - tol).
    """
    a, b, c = tri
    d = _v_sub(p1, p0)
    e1 = _v_sub(b, a)
    e2 = _v_sub(c, a)
    h = _v_cross(d, e2)
    det = _v_dot(e1, h)
    if abs(det) < EPS:
        return False
    inv_det = 1.0 / det
    s = _v_sub(p0, a)
    u = _v_dot(s, h) * inv_det
    if u < -1e-6 or u > 1.0 + 1e-6:
        return False
    q = _v_cross(s, e1)
    v = _v_dot(d, q) * inv_det
    if v < -1e-6 or u + v > 1.0 + 1e-6:
        return False
    t = _v_dot(e2, q) * inv_det
    return tol < t < 1.0 - tol


def _tris_intersect(t1: Tri3, t2: Tri3) -> bool:
    return (
        _segment_intersects_tri(t1[0], t1[1], t2)
        or _segment_intersects_tri(t1[1], t1[2], t2)
        or _segment_intersects_tri(t1[2], t1[0], t2)
        or _segment_intersects_tri(t2[0], t2[1], t1)
        or _segment_intersects_tri(t2[1], t2[2], t1)
        or _segment_intersects_tri(t2[2], t2[0], t1)
    )


def _meshes_intersect(tris_a: list[Tri3], tris_b: list[Tri3]) -> bool:
    """Broadphase AABB overlap + narrowphase triangle-triangle intersection."""
    if not tris_a or not tris_b:
        return False
    ba = _mesh_bbox(tris_a)
    bb = _mesh_bbox(tris_b)
    if not _bbox_overlap(ba, bb, pad=-1e-4):
        return False
    overlap_box = (
        max(ba[0], bb[0]), max(ba[1], bb[1]), max(ba[2], bb[2]),
        min(ba[3], bb[3]), min(ba[4], bb[4]), min(ba[5], bb[5]),
    )
    cand_a = [(t, box) for t in tris_a if _bbox_overlap((box := _tri_bbox(t)), overlap_box)]
    cand_b = [(t, box) for t in tris_b if _bbox_overlap((box := _tri_bbox(t)), overlap_box)]
    for ta, boxa in cand_a:
        for tb, boxb in cand_b:
            if _bbox_overlap(boxa, boxb, pad=1e-6) and _tris_intersect(ta, tb):
                return True
    return False


def _compose_affine(r_parent: Mat3, t_parent: Vec3, r_local: Mat3, t_local: Vec3) -> tuple[Mat3, Vec3]:
    return _mat3_mul(r_parent, r_local), _v_add(_mat3_vec(r_parent, t_local), t_parent)


def _joint_local_transform(joint: dict[str, Any], value: float) -> tuple[Mat3, Vec3]:
    jtype = str(joint.get("type", "")).lower()
    axis_raw = joint.get("axis")
    if not isinstance(axis_raw, list) or len(axis_raw) != 3:
        return _mat3_identity(), (0.0, 0.0, 0.0)
    axis = _v_norm((float(axis_raw[0]), float(axis_raw[1]), float(axis_raw[2])))
    if axis is None:
        return _mat3_identity(), (0.0, 0.0, 0.0)
    if jtype == "prismatic":
        return _mat3_identity(), (axis[0] * value, axis[1] * value, axis[2] * value)
    if jtype in ("revolute", "four_bar"):
        pivot_raw = joint.get("pivot_mm", [0.0, 0.0, 0.0])
        pivot = (float(pivot_raw[0]), float(pivot_raw[1]), float(pivot_raw[2]))
        rot = _rodrigues_mat3(axis, math.radians(value))
        rp = _mat3_vec(rot, pivot)
        return rot, _v_sub(pivot, rp)
    return _mat3_identity(), (0.0, 0.0, 0.0)


def _eval_joint_world_transforms(
    joints_by_id: dict[str, dict[str, Any]],
    values: dict[str, float],
) -> dict[str, tuple[Mat3, Vec3]]:
    cache: dict[str, tuple[Mat3, Vec3]] = {}

    def resolve(jid: str, visiting: set[str]) -> tuple[Mat3, Vec3]:
        if jid in cache:
            return cache[jid]
        if jid in visiting or jid not in joints_by_id:
            return _mat3_identity(), (0.0, 0.0, 0.0)
        visiting.add(jid)
        j = joints_by_id[jid]
        parent = str(j.get("parent", "base") or "base")
        r_loc, t_loc = _joint_local_transform(j, values.get(jid, 0.0))
        if parent == "base" or parent not in joints_by_id:
            res = (r_loc, t_loc)
        else:
            r_p, t_p = resolve(parent, visiting)
            res = _compose_affine(r_p, t_p, r_loc, t_loc)
        visiting.discard(jid)
        cache[jid] = res
        return res

    for jid in joints_by_id:
        resolve(jid, set())
    return cache


def _apply_couplings(
    values: dict[str, float],
    couplings: list[dict[str, Any]],
) -> dict[str, float]:
    out = dict(values)
    for _ in range(max(1, len(couplings))):
        for c in couplings:
            if not isinstance(c, dict):
                continue
            drv = c.get("driver_joint")
            drn = c.get("driven_joint")
            if drv in out and isinstance(drn, str):
                ratio = float(c.get("ratio", 1.0))
                offset = float(c.get("offset", 0.0))
                out[drn] = ratio * out[drv] + offset
    return out


def _sample_poses(
    joints: list[dict[str, Any]],
    couplings: list[dict[str, Any]],
    sample_steps: int,
) -> list[dict[str, float]]:
    driven_ids = {str(c.get("driven_joint")) for c in couplings if isinstance(c, dict) and c.get("driven_joint")}
    defaults: dict[str, float] = {
        str(j["id"]): float(j.get("default", 0.0)) for j in joints if isinstance(j, dict) and j.get("id")
    }
    drivers = [j for j in joints if isinstance(j, dict) and j.get("id") and str(j["id"]) not in driven_ids]
    if not drivers:
        return [_apply_couplings(defaults, couplings)]

    steps = max(5, min(73, int(sample_steps)))
    poses: list[dict[str, float]] = []
    seen: set[tuple[tuple[str, float], ...]] = set()

    def push(raw: dict[str, float]) -> None:
        full = _apply_couplings(raw, couplings)
        key = tuple(sorted((k, round(v, 5)) for k, v in full.items()))
        if key not in seen:
            seen.add(key)
            poses.append(full)

    for drv in drivers:
        rng = drv.get("range", [0.0, 0.0])
        lo, hi = float(rng[0]), float(rng[1])
        for i in range(steps):
            t = i / (steps - 1) if steps > 1 else 0.0
            raw = dict(defaults)
            raw[str(drv["id"])] = lo + (hi - lo) * t
            push(raw)

    if 2 <= len(drivers) <= 4:
        corners = [(float(d["range"][0]), float(d["range"][1])) for d in drivers]
        for combo in itertools.product(*corners):
            raw = dict(defaults)
            for drv, val in zip(drivers, combo):
                raw[str(drv["id"])] = val
            push(raw)

    return poses


def check_kinematics_sweep_3d(
    kinematics: Any,
    stl_dir: Path,
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
) -> dict[str, Any]:
    """Verify 3D multi-pose swept collision for a fab-kinematics/v1 contract."""
    rule = "MECH-SWEEP-02"
    evaluated.add(rule)
    result: dict[str, Any] = {
        "schema": "fab-kinematics/v1",
        "stl_dir": str(stl_dir),
        "poses_checked": 0,
        "part_count": 0,
        "collisions": [],
    }
    if not isinstance(kinematics, dict) or kinematics.get("schema") != "fab-kinematics/v1":
        _fail(failures, rule, "kinematics must be an object with schema='fab-kinematics/v1'.", "E1_datasheet")
        return result
    joints = kinematics.get("joints")
    if not isinstance(joints, list) or not joints:
        _fail(failures, rule, "kinematics.joints must be a non-empty list.", "E1_datasheet")
        return result
    if not stl_dir.is_dir():
        _fail(failures, rule, "--stl-dir '" + str(stl_dir) + "' is not a directory.", "E1_datasheet")
        return result

    joints_by_id: dict[str, dict[str, Any]] = {}
    part_to_joint: dict[str, str] = {}
    for j in joints:
        if not isinstance(j, dict) or not j.get("id"):
            _fail(failures, rule, "Each entry in kinematics.joints must be an object with 'id'.", "E1_datasheet")
            return result
        jid = str(j["id"])
        joints_by_id[jid] = j
        for p in j.get("parts", []) or []:
            part_to_joint[str(p)] = jid

    static_parts = [str(p) for p in (kinematics.get("static_parts") or [])]
    all_parts = sorted(set(part_to_joint.keys()) | set(static_parts))
    loaded_tris: dict[str, list[Tri3]] = {}
    missing: list[str] = []
    for pname in all_parts:
        fpath = stl_dir / pname
        if not fpath.is_file():
            missing.append(pname)
            continue
        loaded_tris[pname] = _load_stl_triangles(fpath)
    result["part_count"] = len(loaded_tris)
    if missing:
        _fail(failures, rule, "Missing STL files for 3D sweep check: " + ", ".join(missing) + ".", "E1_datasheet")
        return result
    if len(all_parts) < 2:
        _warn(warnings, rule, "kinematics lists fewer than 2 STL parts; 3D swept collision check skipped.")
        return result

    ignore_pairs: set[tuple[str, str]] = set()
    for pair in kinematics.get("ignore_pairs") or []:
        if isinstance(pair, list) and len(pair) == 2:
            a, b = sorted((str(pair[0]), str(pair[1])))
            ignore_pairs.add((a, b))

    couplings = kinematics.get("couplings") or []
    sample_steps = kinematics.get("sample_steps", 21)
    poses = _sample_poses(joints, couplings, sample_steps)
    result["poses_checked"] = len(poses)

    collisions: list[dict[str, Any]] = []
    for pose in poses:
        xforms = _eval_joint_world_transforms(joints_by_id, pose)
        transformed: dict[str, list[Tri3]] = {}
        for pname in all_parts:
            if pname in part_to_joint:
                rot, trans = xforms[part_to_joint[pname]]
                transformed[pname] = _transform_tris(loaded_tris[pname], rot, trans)
            else:
                transformed[pname] = loaded_tris[pname]
        for i in range(len(all_parts)):
            pa = all_parts[i]
            for j in range(i + 1, len(all_parts)):
                pb = all_parts[j]
                pair_key = (pa, pb) if pa < pb else (pb, pa)
                if pair_key in ignore_pairs:
                    continue
                if part_to_joint.get(pa) == part_to_joint.get(pb):
                    continue
                if _meshes_intersect(transformed[pa], transformed[pb]):
                    collisions.append({"part_a": pa, "part_b": pb, "pose": {k: round(v, 3) for k, v in pose.items()}})
                    if len(collisions) >= 10:
                        break
            if len(collisions) >= 10:
                break
        if len(collisions) >= 10:
            break

    result["collisions"] = collisions
    if collisions:
        first = collisions[0]
        _fail(
            failures, rule,
            "3D swept collision detected between '" + first["part_a"] + "' and '" + first["part_b"]
            + "' at pose " + json.dumps(first["pose"], ensure_ascii=False)
            + " (" + str(len(collisions)) + " hit(s) across " + str(len(poses)) + " pose(s)).",
            "E2_calc",
        )
    return result


def _check_drivetrain_coupling(
    spec: dict[str, Any],
    actuators: list[Any],
    gear_pairs: list[Any],
    bearings: list[Any],
    kin_payload: Any,
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
) -> dict[str, Any]:
    """Verify positive torque transfer, stroke-ratio consistency, and motorized snap-fit release.

    Rules:
      - MECH-COUPLE-01: Torque-transmitting drive bores (servo spline / pinion / motor shaft)
        must not use a smooth `fdm_shaft_slide` round bore without a positive torque feature
        (servo horn pocket, spline teeth, D-flat + set screw, or keyway).
      - MECH-COUPLE-02: Multi-part co-moving revolute joints (2+ separate STLs rotating
        together, e.g. driven gear + lid) must explicitly declare `part_coupling` (or
        `driven_coupling` on the mating gear pair) so parts cannot spin freely on a round screw.
      - MECH-COUPLE-03: Actuator working stroke * gear coupling ratio must cover the driven
        joint's declared travel range.
      - MECH-SNAP-01: Motorized lids with cantilever snap-fits must declare a bidirectional
        opening release chamfer (`release_bevel_deg <= 60`) or `manual_release_only: true`
        to avoid 90-deg flat-underside mechanical deadlock.
    """
    for rid in ("MECH-COUPLE-01", "MECH-COUPLE-02", "MECH-COUPLE-03", "MECH-SNAP-01"):
        evaluated.add(rid)

    summary: dict[str, Any] = {
        "drive_bores_checked": 0,
        "multi_part_joints_checked": 0,
        "stroke_couplings_checked": 0,
        "motorized_snap_checked": False,
    }

    has_mg90s = any(
        isinstance(a, dict) and any(tok in str(a.get("name", "")).lower() for tok in ("mg90", "sg90"))
        for a in actuators
    )

    # MECH-COUPLE-01: Drive bore positive torque transfer
    for idx, raw in enumerate(bearings):
        if not isinstance(raw, dict):
            continue
        label = _name(raw, "bearings_and_shafts[" + str(idx) + "]")
        text_blob = (label + " " + str(raw.get("note", ""))).lower()
        if not any(tok in text_blob for tok in DRIVE_BORE_TOKENS):
            continue
        evaluated.add("MECH-COUPLE-01")
        summary["drive_bores_checked"] += 1
        fit = str(raw.get("fit_type", "")).strip().lower()
        tc = str(raw.get("torque_coupling", "")).strip().lower()
        has_positive_tc = tc in POSITIVE_TORQUE_COUPLINGS
        if fit == "fdm_shaft_slide" and not has_positive_tc:
            _fail(
                failures,
                "MECH-COUPLE-01",
                label + ": drive/spline bore uses smooth 'fdm_shaft_slide' without a positive torque_coupling "
                "(e.g. horn_pocket/spline_teeth/d_flat/keyway/set_screw); a smooth round bore will slip on the actuator shaft.",
                "E2_calc",
            )
        nom_d = _as_float(raw.get("nominal_d_mm"))
        if (has_mg90s or "mg90" in text_blob or "sg90" in text_blob) and "spline" in text_blob:
            if nom_d is not None and nom_d < 4.6:
                _warn(
                    warnings,
                    "MECH-COUPLE-01",
                    label + ": nominal_d_mm=" + _fmt(nom_d, 2)
                    + " mm is below MG90S/SG90 metal spline OD (~4.8-4.9 mm); prefer a recessed factory servo horn pocket (servo_horn_pocket_spec).",
                    "E1_datasheet",
                )
        # 28BYJ-48 Double-D shaft check (LSN-0039): reject single-D bore on 28BYJ-48.
        shaft_blob = (text_blob + " " + str(raw.get("shaft_type", ""))).lower()
        bore_type = str(raw.get("bore_type", "")).strip().lower()
        flat_cnt = raw.get("flat_count")
        if ("28byj" in shaft_blob or "double_d" in shaft_blob) and (bore_type == "single_d" or flat_cnt == 1):
            _fail(
                failures,
                "MECH-COUPLE-01",
                label + ": 28BYJ-48 stepper shaft is Ø5.0 mm Double-D (3.0 mm across two flats); "
                "a single-D bore leaves ~0.65 mm clearance and slips — use stepper_28byj48_double_d_bore_spec.",
                "E1_datasheet",
            )

    # MECH-COUPLE-02 & MECH-COUPLE-03: Kinematics multi-part coupling & stroke-ratio reachability
    if isinstance(kin_payload, dict):
        joints = [j for j in (kin_payload.get("joints") or []) if isinstance(j, dict)]
        joints_by_id = {str(j["id"]): j for j in joints if j.get("id")}
        gear_has_driven_coupling = any(
            isinstance(gp, dict)
            and str(gp.get("driven_coupling", "")).strip().lower() in POSITIVE_TORQUE_COUPLINGS
            for gp in gear_pairs
        )

        for j in joints:
            jtype = str(j.get("type", "")).strip().lower()
            parts = j.get("parts") or []
            if jtype == "revolute" and isinstance(parts, list) and len(parts) >= 2:
                evaluated.add("MECH-COUPLE-02")
                summary["multi_part_joints_checked"] += 1
                pc = j.get("part_coupling")
                pc_norm = pc.strip().lower() if isinstance(pc, str) else (
                    str(pc.get("type", "")).strip().lower() if isinstance(pc, dict) else ""
                )
                if pc_norm not in POSITIVE_TORQUE_COUPLINGS and not gear_has_driven_coupling:
                    _fail(
                        failures,
                        "MECH-COUPLE-02",
                        "kinematics joint '" + str(j.get("id", "?")) + "' rotates " + str(len(parts))
                        + " separate STL parts (" + ", ".join(str(p) for p in parts)
                        + ") together without declaring part_coupling (e.g. flange_bolts/d_shaft/square_boss/keyway/pinned/integral); "
                        "separate parts with smooth round holes on a shared screw will spin freely without transmitting torque.",
                        "E2_calc",
                    )

        couplings = [c for c in (kin_payload.get("couplings") or []) if isinstance(c, dict)]
        rot_actuators = [
            a for a in actuators
            if isinstance(a, dict)
            and _as_float(a.get("work_min_deg")) is not None
            and _as_float(a.get("work_max_deg")) is not None
        ]
        for cpl in couplings:
            ratio = _as_float(cpl.get("ratio"))
            drn = joints_by_id.get(str(cpl.get("driven_joint", "")))
            if ratio is None or abs(ratio) < EPS or drn is None:
                continue
            drn_rng = drn.get("range")
            if not (isinstance(drn_rng, list) and len(drn_rng) == 2):
                continue
            req_span = abs(float(drn_rng[1]) - float(drn_rng[0]))
            if req_span <= EPS or not rot_actuators:
                continue
            # Match actuator by token overlap or single-actuator fallback
            drv_id = str(cpl.get("driver_joint", "")).lower()
            matched_act = rot_actuators[0] if len(rot_actuators) == 1 else None
            if matched_act is None:
                for a in rot_actuators:
                    aname = str(a.get("name", "")).lower()
                    if any(tok in drv_id for tok in aname.split("_") if len(tok) >= 3):
                        matched_act = a
                        break
            if matched_act is None:
                continue
            evaluated.add("MECH-COUPLE-03")
            summary["stroke_couplings_checked"] += 1
            act_span = float(matched_act["work_max_deg"]) - float(matched_act["work_min_deg"])
            achievable = act_span * abs(ratio)
            if achievable + 0.5 < req_span:
                _fail(
                    failures,
                    "MECH-COUPLE-03",
                    _name(matched_act, "actuator") + " working stroke " + _fmt(act_span, 1)
                    + " deg ([" + _fmt(float(matched_act["work_min_deg"]), 1) + ", "
                    + _fmt(float(matched_act["work_max_deg"]), 1) + "]) x coupling ratio "
                    + _fmt(abs(ratio), 4) + " yields only " + _fmt(achievable, 1)
                    + " deg, short of driven joint '" + str(drn["id"]) + "' travel " + _fmt(req_span, 1) + " deg.",
                    "E2_calc",
                )

    # MECH-SNAP-01: Motorized lid + cantilever snap-fit deadlock check
    encl = spec.get("enclosure")
    snap = encl.get("snap_fit") if isinstance(encl, dict) else None
    if isinstance(snap, dict) and snap:
        lid_blob = " ".join(
            [str(a.get("name", "")) for a in actuators if isinstance(a, dict)]
            + [
                str(j.get("id", "")) + " " + str(j.get("label", "")) + " " + " ".join(str(p) for p in (j.get("parts") or []))
                for j in ((kin_payload.get("joints") or []) if isinstance(kin_payload, dict) else [])
                if isinstance(j, dict)
            ]
        ).lower()
        if any(kw in lid_blob for kw in LID_KEYWORDS):
            evaluated.add("MECH-SNAP-01")
            summary["motorized_snap_checked"] = True
            manual_only = snap.get("manual_release_only") is True
            rel_deg = (
                _as_float(snap.get("release_bevel_deg"))
                or _as_float(snap.get("release_ramp_deg"))
                or _as_float(snap.get("cam_out_angle_deg"))
            )
            if not manual_only:
                if rel_deg is None:
                    _fail(
                        failures,
                        "MECH-SNAP-01",
                        "Motorized lid uses enclosure.snap_fit without declaring a bidirectional opening release chamfer "
                        "(release_bevel_deg <= 60 deg) or manual_release_only=true; a flat 90-deg hook underside will "
                        "mechanically deadlock and stall/strip the actuator.",
                        "E2_calc",
                    )
                elif rel_deg > 60.0 + EPS:
                    _fail(
                        failures,
                        "MECH-SNAP-01",
                        "enclosure.snap_fit release_bevel_deg=" + _fmt(rel_deg, 1)
                        + " deg > 60 deg; steep hook underside risks deadlocking a motorized lid.",
                        "E2_calc",
                    )

    return summary


# ---------------------------------------------------------------------------
# Top-level entry
# ---------------------------------------------------------------------------


def check_mech_spec(
    spec: Any,
    stl_dir: Path | None = None,
    kinematics: Any = None,
    bom_path: Path | None = None,
) -> dict[str, Any]:
    failures: list[str] = []
    warnings: list[str] = []
    evaluated: set[str] = set()
    metrics: dict[str, Any] = {}

    if not isinstance(spec, dict):
        _fail(failures, "MECH-TORQ-01", "mech-spec root must be a JSON object.", "E1_datasheet")
        return _report(failures, warnings, metrics, evaluated)

    power_rail = spec.get("power_rail")
    if not isinstance(power_rail, dict):
        _fail(failures, "MECH-TORQ-02", "power_rail section is missing or not an object.", "E1_datasheet")
        power_rail = {}

    actuators = spec.get("actuators")
    if not isinstance(actuators, list) or not actuators:
        _fail(failures, "MECH-TORQ-01", "actuators section is missing or empty; a motion spec needs at least one actuator.", "E1_datasheet")
        actuators = []
    metrics.update(_check_actuators(actuators, power_rail, failures, warnings, evaluated))

    rack_raw = spec.get("rack_pinions")
    if rack_raw is None and "rack_pinion" in spec:
        rp_single = spec.get("rack_pinion")
        rack_items: list[Any] = [rp_single] if isinstance(rp_single, dict) else (rp_single if isinstance(rp_single, list) else [])
    elif isinstance(rack_raw, list):
        rack_items = rack_raw
    else:
        rack_items = []
    if rack_items:
        metrics["rack_pinions"] = _check_rack_pinions(rack_items, failures, warnings, evaluated)

    gear_pairs = spec.get("gear_pairs")
    if gear_pairs is None:
        if not rack_items:
            _warn(warnings, "MECH-GEAR-01", "gear_pairs not declared; MECH-GEAR-01/02/03/05 not evaluated (declare [] if not applicable).", "E1_datasheet")
        metrics["gear_pairs"] = []
    elif not isinstance(gear_pairs, list):
        _fail(failures, "MECH-GEAR-01", "gear_pairs must be a list.", "E1_datasheet")
        metrics["gear_pairs"] = []
    else:
        metrics["gear_pairs"] = _check_gears(gear_pairs, failures, warnings, evaluated)

    bearings = spec.get("bearings_and_shafts")
    if bearings is None:
        _warn(warnings, "MECH-GEAR-04", "bearings_and_shafts not declared; MECH-GEAR-04 not evaluated (declare [] if not applicable).", "E1_datasheet")
        metrics["bearings_and_shafts"] = []
    elif not isinstance(bearings, list):
        _fail(failures, "MECH-GEAR-04", "bearings_and_shafts must be a list.", "E1_datasheet")
        metrics["bearings_and_shafts"] = []
    else:
        metrics["bearings_and_shafts"] = _check_bearings(bearings, failures, warnings, evaluated)

    linkages = spec.get("linkages")
    if linkages is None:
        _warn(warnings, "MECH-SWEEP-03", "linkages not declared; MECH-SWEEP-03 not evaluated (declare [] if not applicable).", "E1_datasheet")
        metrics["linkages"] = []
    elif not isinstance(linkages, list):
        _fail(failures, "MECH-SWEEP-03", "linkages must be a list.", "E1_datasheet")
        metrics["linkages"] = []
    else:
        metrics["linkages"] = _check_linkages(linkages, failures, warnings, evaluated)

    sweeps = spec.get("sweeps_and_cables")
    if not isinstance(sweeps, dict):
        _fail(failures, "MECH-SWEEP-02", "sweeps_and_cables section is missing or not an object.", "E1_datasheet")
        sweeps = {}
    metrics["sweeps_and_cables"] = _check_sweeps_and_cables(sweeps, failures, warnings, evaluated)

    kin_payload = kinematics if kinematics is not None else spec.get("kinematics")
    guides_raw = spec.get("linear_guides")
    if guides_raw is not None and not isinstance(guides_raw, list):
        _fail(failures, "MECH-SLIDE-01", "linear_guides must be a list.", "E1_datasheet")
        metrics["linear_guides"] = []
    else:
        metrics["linear_guides"] = _check_linear_guides(guides_raw or [], kin_payload, failures, warnings, evaluated)

    metrics["drivetrain_coupling"] = _check_drivetrain_coupling(
        spec, actuators, gear_pairs or [], bearings or [], kin_payload, failures, warnings, evaluated
    )

    if bom_path is not None:
        fasteners_list = spec.get("fasteners") if isinstance(spec.get("fasteners"), list) else []
        metrics["bom_crosscheck"] = _check_bom_crosscheck(
            actuators, sweeps, bom_path, failures, warnings, evaluated,
            fasteners=fasteners_list, bearings=bearings,
        )

    if stl_dir is not None:
        if kin_payload is None:
            _warn(warnings, "MECH-SWEEP-02", "--stl-dir provided without kinematics data; 3D swept collision check skipped.", "E1_datasheet")
        else:
            metrics["kinematics_sweep_3d"] = check_kinematics_sweep_3d(kin_payload, stl_dir, failures, warnings, evaluated)

    return _report(failures, warnings, metrics, evaluated)


def _report(
    failures: list[str],
    warnings: list[str],
    metrics: dict[str, Any],
    evaluated: set[str],
) -> dict[str, Any]:
    metrics["rules_evaluated"] = [rid for rid in ALL_RULES if rid in evaluated]
    metrics["rules_not_evaluated"] = [rid for rid in ALL_RULES if rid not in evaluated]
    return {
        "status": "FAIL" if failures else ("WARN" if warnings else "PASS"),
        "failure_count": len(failures),
        "warning_count": len(warnings),
        "failures": failures,
        "warnings": warnings,
        "metrics": metrics,
    }


# Friendly aliases for repository callers and gate runners.
run_mech_gate = check_mech_spec
evaluate_spec = check_mech_spec


def _input_error_report(message: str) -> dict[str, Any]:
    failure = "MECH-TORQ-01 [FAIL] [E1_datasheet]: " + message
    return {
        "status": "FAIL",
        "failure_count": 1,
        "warning_count": 0,
        "failures": [failure],
        "warnings": [],
        "metrics": {},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-dependency motion-mechanism safety gate")
    parser.add_argument("spec", type=Path, help="Path to mech-spec.json")
    parser.add_argument("--stl-dir", type=Path, default=None, help="Directory containing exported STL files for 3D multi-pose swept collision checking")
    parser.add_argument("--kinematics", type=Path, default=None, help="Optional fab-kinematics/v1 JSON file (overrides spec.kinematics)")
    parser.add_argument("--bom", type=Path, default=None, help="Optional bom.csv path to cross-check declared current_sense / slip_ring hardware")
    parser.add_argument("--out", type=Path, default=None, help="Also write the standard JSON report to this path")
    args = parser.parse_args(argv)

    kin_data: Any = None
    if args.kinematics is not None:
        try:
            kin_data = json.loads(args.kinematics.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            report = _input_error_report("Cannot read/parse kinematics file '" + str(args.kinematics) + "': " + str(exc))
            if args.out is not None:
                try:
                    args.out.parent.mkdir(parents=True, exist_ok=True)
                    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                except OSError as exc2:
                    report = _input_error_report("Cannot write report '" + str(args.out) + "': " + str(exc2))
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 1

    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        report = _input_error_report("Cannot read/parse mech specification '" + str(args.spec) + "': " + str(exc))
    else:
        report = check_mech_spec(spec, stl_dir=args.stl_dir, kinematics=kin_data, bom_path=args.bom)

    if args.out is not None:
        try:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError as exc:
            report = _input_error_report("Cannot write report '" + str(args.out) + "': " + str(exc))

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["failure_count"] else 0


if __name__ == "__main__":
    sys.exit(main())