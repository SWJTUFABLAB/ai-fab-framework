#!/usr/bin/env python3
"""Zero-dependency thermal gate for high-power heat sinks, forced-air ducts,
printed enclosures and their burn / fire safety (thermal-highpower Wave 3-1, Track B).

Public rule mapping (15 rules, shared contract):

  THM-TEMP-01  Junction temperature derating (T_j <= 0.80 * T_j_max)
  THM-TEMP-02  Heat sink thermal resistance vs. T_case_max (P_diss > 2 W)
  THM-TEMP-03  TIM required; rigid clamp when P_diss > 5 W
  THM-TEMP-04  Touch-temperature limit, plastic 60 C / metal 50 C (IEC 62368-1)
  THM-TEMP-05  Over-temperature protection + sensor on heat sink (> 10 W)
  THM-FLOW-01  Intake / exhaust net open area (active >= 1.0x swept, passive >= 25 mm2/W)
  THM-FLOW-02  Forced-air exhaust temperature rise (<= 20 C)
  THM-FLOW-03  Fan impeller clearance + unidirectional duct (no recirculation)
  THM-FLOW-04  Fin orientation vs. airflow direction
  THM-FLOW-05  Finger-safe grille (<= 6 mm, >= 55 % open) + fan not on MCU 3.3 V LDO
  THM-MAT-01   Enclosure material HDT margin (>= 15 C, no PLA on heat sources)
  THM-MAT-02   Thermal stand-off + air gap between heat source and plastic
  THM-MAT-03   Temperature-sensitive parts clearance / not in exhaust stream
  THM-MAT-04   Wire temperature rating (>= 105 C above 2 A or 50 C), no Dupont
  THM-MAT-05   Thermal expansion clearance (>= 0.4 mm) + input fuse / current limit

Usage:
    python3 thermal_gate.py <thermal-spec.json> [--out report.json]

Units: mm, mm2, C, W, C/W, CFM, A.  Every missing safety-critical field yields an
explicit FAIL (or WARN when the field is only informational or the rule is not
applicable); no absent input is silently converted into a PASS.

Interpretation notes (deterministic, documented on purpose):
  * Thermal network: T_j = T_amb + P * (R_jc + R_cs + R_sa),
    T_case = T_amb + P * (R_cs + R_sa).  When ``heatsink_present`` is false the
    declared ``heatsink_r_sa_c_per_w`` is interpreted as the effective
    case-to-ambient resistance (PCB copper, metal chassis); without it T_j
    cannot be bounded and THM-TEMP-01 fails.
  * ``airflow_derating`` defaults to 0.6 (contract default) and the default is
    announced with a WARN so the assumption is never silent.
  * Passive convection (THM-FLOW-01) is rated on the *smaller* of the intake and
    exhaust net areas per watt, because the chimney flow is limited by the
    tightest opening.
  * ``THM-MAT-02`` uses the hottest computed case temperature of the heat
    sources (falling back to ``local_max_temp_c``) as the heat-source working
    temperature.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

RULE_IDS = (
    "THM-TEMP-01",
    "THM-TEMP-02",
    "THM-TEMP-03",
    "THM-TEMP-04",
    "THM-TEMP-05",
    "THM-FLOW-01",
    "THM-FLOW-02",
    "THM-FLOW-03",
    "THM-FLOW-04",
    "THM-FLOW-05",
    "THM-MAT-01",
    "THM-MAT-02",
    "THM-MAT-03",
    "THM-MAT-04",
    "THM-MAT-05",
)

EPS = 1e-9

# THM-TEMP-*
TJ_WARN_FRACTION = 0.80
TJ_FAIL_FRACTION = 0.85
HEATSINK_REQUIRED_ABOVE_W = 2.0
CLAMP_REQUIRED_ABOVE_W = 5.0
TIM_TYPES = {"thermal_paste", "silicone_pad", "thermal_epoxy", "soldered_mcpcb"}
SURFACE_PLASTIC_LIMIT_C = 60.0
SURFACE_PLASTIC_HARD_FAIL_C = 65.0
SURFACE_METAL_LIMIT_C = 50.0
SURFACE_METAL_HARD_FAIL_C = 55.0
OTP_REQUIRED_ABOVE_W = 10.0
OTP_TYPES = {"ntc_mcu_cutoff", "thermal_fuse", "bimetallic_klixon", "driver_otp"}

# THM-FLOW-*
COOLING_MODES = {"active_fan", "passive"}
VENT_RATIO_WARN = 0.80
PASSIVE_RULE_MIN_W = 3.0
PASSIVE_MM2_PER_W_PASS = 25.0
PASSIVE_MM2_PER_W_HARD_FAIL = 15.0
AIR_WATT_PER_CFM_PER_C = 0.566  # W carried per CFM per degree C of air rise
DELTA_T_AIR_PASS_C = 20.0
DELTA_T_AIR_HARD_FAIL_C = 30.0
DEFAULT_AIRFLOW_DERATING = 0.6
FAN_CLEARANCE_PASS_MM = 3.0
FAN_CLEARANCE_HARD_FAIL_MM = 1.5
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
SENSITIVE_CLEARANCE_MM = 20.0
WIRE_RULE_CURRENT_A = 2.0
WIRE_RULE_TEMP_C = 50.0
WIRE_RATING_MIN_C = 105.0
EXPANSION_RULE_LENGTH_MM = 50.0
EXPANSION_CLEARANCE_MIN_MM = 0.4


class _Findings:
    """Accumulates rule-tagged FAIL / WARN strings and the set of evaluated rules."""

    def __init__(self) -> None:
        self.failures: list[str] = []
        self.warnings: list[str] = []
        self.evaluated: set[str] = set()

    def fail(self, rule: str, message: str, evidence: str = "E2_calc") -> None:
        self.failures.append(f"{rule} [FAIL] [{evidence}]: {message}")

    def warn(self, rule: str, message: str, evidence: str = "E2_calc") -> None:
        self.warnings.append(f"{rule} [WARN] [{evidence}]: {message}")


def _fmt(value: float) -> str:
    return f"{value:.4g}"


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _number(
    mapping: dict[str, Any] | None,
    key: str,
    label: str,
    rule: str,
    f: _Findings,
    *,
    minimum: float | None = None,
    strictly_positive: bool = False,
    missing: str = "FAIL",
) -> float | None:
    value = _as_float(mapping.get(key)) if isinstance(mapping, dict) else None
    if value is None:
        message = f"{label} '{key}' is missing or is not a finite number."
        if missing == "FAIL":
            f.fail(rule, message, "E1_datasheet")
        elif missing == "WARN":
            f.warn(rule, message, "E1_datasheet")
        return None
    if strictly_positive and value <= 0.0:
        f.fail(rule, f"{label} '{key}' must be > 0; got {_fmt(value)}.", "E1_datasheet")
        return None
    if minimum is not None and value < minimum - EPS:
        f.fail(rule, f"{label} '{key}' must be >= {_fmt(minimum)}; got {_fmt(value)}.", "E1_datasheet")
        return None
    return value


def _boolean(
    mapping: dict[str, Any] | None,
    key: str,
    label: str,
    rule: str,
    f: _Findings,
    *,
    missing: str = "FAIL",
) -> bool | None:
    value = mapping.get(key) if isinstance(mapping, dict) else None
    if not isinstance(value, bool):
        message = f"{label} '{key}' must be an explicit JSON boolean (true/false)."
        if missing == "FAIL":
            f.fail(rule, message, "E1_datasheet")
        elif missing == "WARN":
            f.warn(rule, message, "E1_datasheet")
        return None
    return value


def _choice(
    mapping: dict[str, Any] | None,
    key: str,
    allowed: set[str],
    label: str,
    rule: str,
    f: _Findings,
    *,
    missing: str = "FAIL",
) -> str | None:
    value = mapping.get(key) if isinstance(mapping, dict) else None
    if not isinstance(value, str) or not value.strip():
        message = f"{label} '{key}' is missing or empty; expected one of {sorted(allowed)}."
        if missing == "FAIL":
            f.fail(rule, message, "E1_datasheet")
        elif missing == "WARN":
            f.warn(rule, message, "E1_datasheet")
        return None
    value = value.strip().lower()
    if value not in allowed:
        f.fail(rule, f"{label} '{key}' has unsupported value '{value}'; expected one of {sorted(allowed)}.", "E1_datasheet")
        return None
    return value


def _section(spec: dict[str, Any], key: str, rule: str, f: _Findings, *, array: bool = False) -> Any:
    value = spec.get(key)
    expected = list if array else dict
    if not isinstance(value, expected):
        f.fail(rule, f"Top-level '{key}' must be a JSON {'array' if array else 'object'}.", "E1_datasheet")
        return None
    return value


def _round(value: float | None, digits: int = 6) -> float | None:
    return None if value is None else round(value, digits)


# ---------------------------------------------------------------------------
# Heat sources: THM-TEMP-01/02/03 and the per-source part of THM-MAT-05
# ---------------------------------------------------------------------------


def _check_heat_source(
    item: Any,
    index: int,
    t_amb: float | None,
    plastic_enclosure: bool,
    f: _Findings,
) -> dict[str, Any]:
    tag = f"heat_sources[{index}]"
    f.evaluated.update({"THM-TEMP-01", "THM-TEMP-02", "THM-TEMP-03", "THM-MAT-05"})
    if not isinstance(item, dict):
        f.fail("THM-TEMP-01", f"{tag} must be a JSON object.", "E1_datasheet")
        return {"index": index, "name": None, "status": "FAIL"}
    failures_before = len(f.failures)
    raw_name = item.get("name")
    name = raw_name if isinstance(raw_name, str) and raw_name.strip() else None
    if name is None:
        f.warn("THM-TEMP-01", f"{tag} has no 'name'; report labels use the array index.", "E1_datasheet")
    label = f"{tag} {name!r}" if name else tag

    power = _number(item, "power_diss_w", label, "THM-TEMP-01", f, minimum=0.0)
    t_j_max = _number(item, "t_j_max_c", label, "THM-TEMP-01", f, strictly_positive=True)
    r_jc = _number(item, "r_theta_jc_c_per_w", label, "THM-TEMP-01", f, minimum=0.0)
    heatsink = _boolean(item, "heatsink_present", label, "THM-TEMP-02", f)

    if heatsink is True:
        t_case_max = _number(item, "t_case_max_c", label, "THM-TEMP-02", f, strictly_positive=True)
        r_cs = _number(item, "r_theta_cs_c_per_w", label, "THM-TEMP-02", f, minimum=0.0)
        r_sa = _number(item, "heatsink_r_sa_c_per_w", label, "THM-TEMP-02", f, strictly_positive=True)
    else:
        # Without a heat sink the TIM resistance is meaningless (no interface)
        # and 'heatsink_r_sa_c_per_w' becomes the effective case-to-ambient path.
        t_case_max = _number(item, "t_case_max_c", label, "THM-TEMP-02", f, strictly_positive=True, missing="WARN")
        r_cs = _as_float(item.get("r_theta_cs_c_per_w"))
        r_cs = 0.0 if r_cs is None or r_cs < 0.0 else r_cs
        r_sa = _number(item, "heatsink_r_sa_c_per_w", label, "THM-TEMP-01", f, strictly_positive=True, missing="WARN")
        if heatsink is False and r_sa is None:
            f.fail(
                "THM-TEMP-01",
                f"{label} declares no heat sink and no effective case-to-ambient resistance "
                "'heatsink_r_sa_c_per_w'; the junction temperature cannot be bounded.",
            )

    # Thermal network (THM-TEMP-01 / THM-TEMP-02).
    r_total = t_j = t_case = r_sa_max = None
    if t_amb is not None and power is not None and r_jc is not None and r_sa is not None and r_cs is not None:
        r_total = r_jc + r_cs + r_sa
        t_j = t_amb + power * r_total
        t_case = t_amb + power * (r_cs + r_sa)
    if t_case_max is not None and t_amb is not None and power is not None and power > 0.0 and r_cs is not None:
        r_sa_max = (t_case_max - t_amb) / power - r_cs

    t_j_ratio = None
    if t_j is not None and t_j_max is not None and t_j_max > 0.0:
        t_j_ratio = t_j / t_j_max
        if t_j_ratio > TJ_FAIL_FRACTION + EPS:
            f.fail(
                "THM-TEMP-01",
                f"{label} junction temperature T_j = {_fmt(t_j)} C is {_fmt(t_j_ratio * 100.0)} % of T_j_max "
                f"{_fmt(t_j_max)} C (> 85 % derating red line); R_theta_total = {_fmt(r_total)} C/W.",
            )
        elif t_j_ratio > TJ_WARN_FRACTION + EPS:
            f.warn(
                "THM-TEMP-01",
                f"{label} junction temperature T_j = {_fmt(t_j)} C is {_fmt(t_j_ratio * 100.0)} % of T_j_max "
                f"{_fmt(t_j_max)} C (80-85 % derating band); enlarge the heat sink or add airflow.",
            )

    # THM-TEMP-02: heat sink required above 2 W and sized for T_case_max.
    if power is not None and power > HEATSINK_REQUIRED_ABOVE_W + EPS:
        if heatsink is not True:
            f.fail(
                "THM-TEMP-02",
                f"{label} dissipates {_fmt(power)} W > 2.0 W but no heat sink / aluminium PCB is declared "
                "(heatsink_present must be true).",
            )
        elif r_sa is not None and r_sa_max is not None and r_sa > r_sa_max + EPS:
            f.fail(
                "THM-TEMP-02",
                f"{label} heat sink thermal resistance {_fmt(r_sa)} C/W exceeds the maximum {_fmt(r_sa_max)} C/W "
                f"allowed by T_case_max {_fmt(t_case_max)} C at {_fmt(power)} W (estimated T_case = {_fmt(t_case)} C).",
            )
    elif heatsink is True and r_sa is not None and r_sa_max is not None and r_sa > r_sa_max + EPS:
        f.warn(
            "THM-TEMP-02",
            f"{label} heat sink thermal resistance {_fmt(r_sa)} C/W exceeds {_fmt(r_sa_max)} C/W "
            f"derived from T_case_max {_fmt(t_case_max)} C (not mandatory below 2.0 W).",
        )

    # THM-TEMP-03: TIM and rigid clamp.  The TIM rule governs the heat-source /
    # heat-sink interface, so it is only enforced when a heat sink exists.
    if heatsink is False:
        tim = None
    else:
        tim = _choice(item, "tim_type", TIM_TYPES | {"none"}, label, "THM-TEMP-03", f)
        if tim == "none":
            f.fail("THM-TEMP-03", f"{label} tim_type is 'none': dry contact between heat source and heat sink is prohibited.")
    high_power = power is not None and power > CLAMP_REQUIRED_ABOVE_W + EPS
    clamp = _boolean(
        item,
        "mechanical_clamp_declared",
        label,
        "THM-TEMP-03",
        f,
        missing="FAIL" if high_power else "WARN",
    )
    if high_power and clamp is False:
        f.fail(
            "THM-TEMP-03",
            f"{label} dissipates {_fmt(power)} W > 5.0 W but mechanical_clamp_declared is false; "
            "a rigid clamp is required (no tape / adhesive-only heat sink mounting).",
        )

    # THM-MAT-05 (per source): expansion clearance for long metal heat sinks in plastic.
    expansion_required = False
    length = clearance = None
    if heatsink is not False:
        length = _number(
            item,
            "heatsink_length_mm",
            label,
            "THM-MAT-05",
            f,
            minimum=0.0,
            missing="FAIL" if (plastic_enclosure and heatsink is True) else "WARN",
        )
        expansion_required = plastic_enclosure and length is not None and length >= EXPANSION_RULE_LENGTH_MM - EPS
        clearance = _number(
            item,
            "thermal_expansion_clearance_mm",
            label,
            "THM-MAT-05",
            f,
            minimum=0.0,
            missing="FAIL" if expansion_required else "WARN",
        )
        if expansion_required and clearance is not None and clearance < EXPANSION_CLEARANCE_MIN_MM - EPS:
            f.fail(
                "THM-MAT-05",
                f"{label} heat sink length {_fmt(length)} mm >= 50 mm in a plastic enclosure but "
                f"thermal_expansion_clearance_mm = {_fmt(clearance)} mm < 0.4 mm.",
            )
        elif length is not None and length >= EXPANSION_RULE_LENGTH_MM - EPS and clearance is not None and clearance < EXPANSION_CLEARANCE_MIN_MM - EPS:
            f.warn(
                "THM-MAT-05",
                f"{label} metal heat sink {_fmt(length)} mm long has only {_fmt(clearance)} mm expansion clearance "
                "(>= 0.4 mm recommended inside an enclosure).",
            )

    return {
        "index": index,
        "name": name,
        "power_diss_w": power,
        "r_theta_total_c_per_w": _round(r_total),
        "t_j_c": _round(t_j),
        "t_case_c": _round(t_case),
        "t_j_limit_c": _round(TJ_WARN_FRACTION * t_j_max) if t_j_max is not None else None,
        "t_j_ratio": _round(t_j_ratio, 4),
        "heatsink_r_sa_max_c_per_w": _round(r_sa_max),
        "heatsink_r_sa_c_per_w": r_sa,
        "tim_type": tim,
        "heatsink_length_mm": length,
        "thermal_expansion_clearance_mm": clearance,
        "status": "FAIL" if len(f.failures) > failures_before else "OK",
    }


# ---------------------------------------------------------------------------
# Airflow: THM-FLOW-01..05
# ---------------------------------------------------------------------------


def _check_airflow(air: dict[str, Any] | None, total_heat: float | None, f: _Findings) -> dict[str, Any]:
    report: dict[str, Any] = {}
    if air is None:
        return report
    mode = _choice(air, "cooling_mode", COOLING_MODES, "airflow", "THM-FLOW-01", f)
    active = mode == "active_fan"
    heat = total_heat if total_heat is not None else 0.0
    report["cooling_mode"] = mode

    # THM-FLOW-01: open area.
    f.evaluated.add("THM-FLOW-01")
    swept = _number(
        air, "fan_swept_area_mm2", "airflow", "THM-FLOW-01", f,
        strictly_positive=True, missing="FAIL" if active else "WARN",
    )
    areas_required = active or heat > PASSIVE_RULE_MIN_W + EPS
    intake = _number(air, "intake_net_area_mm2", "airflow", "THM-FLOW-01", f, minimum=0.0, missing="FAIL" if areas_required else "WARN")
    exhaust = _number(air, "exhaust_net_area_mm2", "airflow", "THM-FLOW-01", f, minimum=0.0, missing="FAIL" if areas_required else "WARN")
    intake_ratio = exhaust_ratio = mm2_per_w = None
    if active:
        for vent_name, area in (("intake", intake), ("exhaust", exhaust)):
            if area is None or swept is None:
                continue
            ratio = area / swept
            if vent_name == "intake":
                intake_ratio = ratio
            else:
                exhaust_ratio = ratio
            if ratio < VENT_RATIO_WARN - EPS:
                f.fail(
                    "THM-FLOW-01",
                    f"airflow {vent_name} net open area {_fmt(area)} mm2 is only {_fmt(ratio)}x the fan swept area "
                    f"{_fmt(swept)} mm2 (< 0.80x); the duct is choked.",
                )
            elif ratio < 1.0 - EPS:
                f.warn(
                    "THM-FLOW-01",
                    f"airflow {vent_name} net open area {_fmt(area)} mm2 is {_fmt(ratio)}x the fan swept area "
                    f"{_fmt(swept)} mm2 (0.80-1.0x); enlarge the vent to >= 1.0x.",
                )
    elif heat > PASSIVE_RULE_MIN_W + EPS:
        if intake is not None and exhaust is not None and heat > 0.0:
            mm2_per_w = min(intake, exhaust) / heat
            if mm2_per_w < PASSIVE_MM2_PER_W_HARD_FAIL - EPS:
                f.fail(
                    "THM-FLOW-01",
                    f"passive convection net area is {_fmt(mm2_per_w)} mm2/W (< 15 mm2/W) for {_fmt(heat)} W; "
                    "the chimney is choked.",
                )
            elif mm2_per_w < PASSIVE_MM2_PER_W_PASS - EPS:
                f.warn(
                    "THM-FLOW-01",
                    f"passive convection net area is {_fmt(mm2_per_w)} mm2/W (15-25 mm2/W) for {_fmt(heat)} W.",
                )
    report.update(
        {
            "fan_swept_area_mm2": swept,
            "intake_net_area_mm2": intake,
            "exhaust_net_area_mm2": exhaust,
            "intake_ratio_of_swept": _round(intake_ratio, 4),
            "exhaust_ratio_of_swept": _round(exhaust_ratio, 4),
            "passive_mm2_per_w": _round(mm2_per_w, 4),
        }
    )

    # THM-FLOW-02: exhaust air rise.
    f.evaluated.add("THM-FLOW-02")
    effective_cfm = delta_t = min_cfm = None
    if not active:
        report["delta_t_air_rule"] = "not_applicable_passive"
    else:
        cfm = _number(air, "fan_airflow_cfm", "airflow", "THM-FLOW-02", f, strictly_positive=True)
        derating = _number(air, "airflow_derating", "airflow", "THM-FLOW-02", f, missing="WARN")
        if derating is None:
            derating = DEFAULT_AIRFLOW_DERATING
            f.warn("THM-FLOW-02", f"airflow 'airflow_derating' missing; contract default {DEFAULT_AIRFLOW_DERATING} applied.")
        elif derating > 1.0 + EPS or derating <= 0.0:
            f.fail("THM-FLOW-02", f"airflow 'airflow_derating' must be in (0, 1]; got {_fmt(derating)}.", "E1_datasheet")
            derating = None
        if cfm is not None and derating is not None:
            effective_cfm = cfm * derating
            min_cfm = heat / (AIR_WATT_PER_CFM_PER_C * DELTA_T_AIR_PASS_C * derating) if derating > 0.0 else None
            if total_heat is not None:
                delta_t = heat / (AIR_WATT_PER_CFM_PER_C * effective_cfm)
                if delta_t > DELTA_T_AIR_HARD_FAIL_C + EPS:
                    f.fail(
                        "THM-FLOW-02",
                        f"exhaust air rise delta_t_air = {_fmt(delta_t)} C (> 30 C) for {_fmt(heat)} W at "
                        f"{_fmt(effective_cfm)} CFM effective airflow.",
                    )
                elif delta_t > DELTA_T_AIR_PASS_C + EPS:
                    f.warn(
                        "THM-FLOW-02",
                        f"exhaust air rise delta_t_air = {_fmt(delta_t)} C (20-30 C) for {_fmt(heat)} W at "
                        f"{_fmt(effective_cfm)} CFM effective airflow.",
                    )
    report.update(
        {
            "fan_airflow_cfm": _as_float(air.get("fan_airflow_cfm")),
            "airflow_derating": _as_float(air.get("airflow_derating")) if active else None,
            "effective_cfm": _round(effective_cfm, 4),
            "delta_t_air_c": _round(delta_t, 4),
            "min_rated_cfm_for_20c_rise": _round(min_cfm, 4),
        }
    )

    # THM-FLOW-03: fan clearance and unidirectional path.
    f.evaluated.add("THM-FLOW-03")
    clearance = None
    if active:
        clearance = _number(air, "fan_clearance_mm", "airflow", "THM-FLOW-03", f, minimum=0.0)
        if clearance is not None:
            if clearance < FAN_CLEARANCE_HARD_FAIL_MM - EPS:
                f.fail("THM-FLOW-03", f"fan_clearance_mm = {_fmt(clearance)} mm < 1.5 mm; impeller touches or starves.")
            elif clearance < FAN_CLEARANCE_PASS_MM - EPS:
                f.warn("THM-FLOW-03", f"fan_clearance_mm = {_fmt(clearance)} mm (1.5-3.0 mm); keep >= 3.0 mm.")
    direct = _boolean(air, "airflow_path_direct", "airflow", "THM-FLOW-03", f)
    if direct is False:
        f.fail("THM-FLOW-03", "airflow_path_direct is false; intake-to-exhaust path must be a straight-through duct.")
    recirc = _boolean(air, "recirculation_short_circuit", "airflow", "THM-FLOW-03", f)
    if recirc is True:
        f.fail("THM-FLOW-03", "recirculation_short_circuit is true; hot exhaust air is short-circuited back into the intake.")
    report.update({"fan_clearance_mm": clearance, "airflow_path_direct": direct, "recirculation_short_circuit": recirc})

    # THM-FLOW-04: fin orientation.
    f.evaluated.add("THM-FLOW-04")
    if active:
        aligned = _boolean(air, "fin_aligned_with_airflow", "airflow", "THM-FLOW-04", f)
        if aligned is False:
            f.fail("THM-FLOW-04", "fin_aligned_with_airflow is false; heat sink fins must run parallel to the forced airflow.")
        report["fin_aligned_with_airflow"] = aligned
    else:
        vertical = _boolean(air, "fin_vertical_for_passive", "airflow", "THM-FLOW-04", f)
        if vertical is False:
            f.fail("THM-FLOW-04", "fin_vertical_for_passive is false; horizontal fins block the natural-convection chimney.")
        report["fin_vertical_for_passive"] = vertical

    # THM-FLOW-05: finger-safe grille and fan supply.
    f.evaluated.add("THM-FLOW-05")
    hole = _number(air, "grille_hole_max_mm", "airflow", "THM-FLOW-05", f, minimum=0.0)
    if hole is not None:
        if hole > GRILLE_HOLE_HARD_FAIL_MM + EPS:
            f.fail("THM-FLOW-05", f"grille_hole_max_mm = {_fmt(hole)} mm > 8.0 mm; fingers can reach the impeller.")
        elif hole > GRILLE_HOLE_PASS_MM + EPS:
            f.warn("THM-FLOW-05", f"grille_hole_max_mm = {_fmt(hole)} mm (6-8 mm); keep <= 6.0 mm.")
    ratio = _number(air, "grille_open_area_ratio", "airflow", "THM-FLOW-05", f, minimum=0.0)
    if ratio is not None:
        if ratio > 1.0 + EPS:
            f.fail("THM-FLOW-05", f"grille_open_area_ratio = {_fmt(ratio)} is not a physical ratio (0..1).", "E1_datasheet")
        elif ratio < GRILLE_RATIO_HARD_FAIL - EPS:
            f.fail("THM-FLOW-05", f"grille_open_area_ratio = {_fmt(ratio)} < 0.45; the grille suffocates the fan.")
        elif ratio < GRILLE_RATIO_PASS - EPS:
            f.warn("THM-FLOW-05", f"grille_open_area_ratio = {_fmt(ratio)} (0.45-0.55); raise it to >= 0.55.")
    ldo = _boolean(air, "fan_on_mcu_3v3_ldo", "airflow", "THM-FLOW-05", f)
    if ldo is True:
        f.fail("THM-FLOW-05", "fan_on_mcu_3v3_ldo is true; the fan must be supplied from the main rail, never the MCU 3.3 V LDO.")
    report.update({"grille_hole_max_mm": hole, "grille_open_area_ratio": ratio, "fan_on_mcu_3v3_ldo": ldo})
    return report


# ---------------------------------------------------------------------------
# Enclosure and safety: THM-TEMP-04/05 and THM-MAT-01..05
# ---------------------------------------------------------------------------


def _check_enclosure(
    es: dict[str, Any] | None,
    hot_case_c: float | None,
    total_heat: float | None,
    f: _Findings,
) -> dict[str, Any]:
    report: dict[str, Any] = {}
    if es is None:
        return report
    material = _choice(es, "enclosure_material", set(HDT_C), "enclosure_and_safety", "THM-MAT-01", f)
    plastic = material != "aluminum"
    local_max = _number(es, "local_max_temp_c", "enclosure_and_safety", "THM-MAT-01", f)

    # THM-TEMP-04: touch temperature.
    f.evaluated.add("THM-TEMP-04")
    surface = _number(es, "surface_temp_c", "enclosure_and_safety", "THM-TEMP-04", f)
    metal = _boolean(es, "surface_is_metal", "enclosure_and_safety", "THM-TEMP-04", f)
    limit = hard = None
    if metal is not None:
        limit = SURFACE_METAL_LIMIT_C if metal else SURFACE_PLASTIC_LIMIT_C
        hard = SURFACE_METAL_HARD_FAIL_C if metal else SURFACE_PLASTIC_HARD_FAIL_C
    guard = None
    if surface is not None and limit is not None:
        if surface > limit + EPS:
            guard = _boolean(es, "burn_guard_declared", "enclosure_and_safety", "THM-TEMP-04", f)
            severity = "FAIL" if surface > hard + EPS else "WARN"
            message = (
                f"touchable {'metal' if metal else 'plastic'} surface temperature {_fmt(surface)} C exceeds the "
                f"{'50' if metal else '60'} C limit"
            )
            if guard is True:
                f.warn("THM-TEMP-04", message + "; burn_guard_declared is true, verify the guard really prevents contact.")
            elif severity == "FAIL":
                f.fail("THM-TEMP-04", message + f" (> {'55' if metal else '65'} C) without a burn guard.")
            else:
                f.warn("THM-TEMP-04", message + " without a declared burn guard.")
    report.update({"surface_temp_c": surface, "surface_is_metal": metal, "surface_limit_c": limit, "burn_guard_declared": guard})

    # THM-TEMP-05: over-temperature protection.
    f.evaluated.add("THM-TEMP-05")
    otp_required = total_heat is not None and total_heat > OTP_REQUIRED_ABOVE_W + EPS
    otp = _choice(es, "overtemp_protection", OTP_TYPES | {"none"}, "enclosure_and_safety", "THM-TEMP-05", f, missing="FAIL" if otp_required else "WARN")
    if otp == "none":
        message = "overtemp_protection is 'none': no hardware / active over-temperature cutoff."
        if otp_required:
            f.fail("THM-TEMP-05", message + f" Required above {OTP_REQUIRED_ABOVE_W} W total heat.")
        else:
            f.warn("THM-TEMP-05", message)
    sensor = _boolean(es, "temp_sensor_on_heatsink", "enclosure_and_safety", "THM-TEMP-05", f, missing="FAIL" if otp_required else "WARN")
    if otp_required and sensor is False:
        f.fail("THM-TEMP-05", "temp_sensor_on_heatsink is false; the temperature sensor must sit on the main heat source / heat sink.")
    report.update({"overtemp_protection": otp, "temp_sensor_on_heatsink": sensor, "otp_required": otp_required})

    # THM-MAT-01: HDT margin.
    f.evaluated.add("THM-MAT-01")
    hdt = HDT_C.get(material) if material else None
    margin = None
    if hdt is not None and local_max is not None:
        margin = hdt - local_max
        if margin < HDT_MARGIN_HARD_FAIL_C - EPS:
            f.fail(
                "THM-MAT-01",
                f"enclosure {material} HDT {_fmt(hdt)} C minus local maximum {_fmt(local_max)} C leaves {_fmt(margin)} C "
                "(< 10 C); PLA-type softening is imminent.",
            )
        elif margin < HDT_MARGIN_PASS_C - EPS:
            f.warn(
                "THM-MAT-01",
                f"enclosure {material} HDT margin is {_fmt(margin)} C (10-15 C); move heat away or use a higher-HDT material.",
            )
    report.update({"enclosure_material": material, "t_hdt_c": hdt, "local_max_temp_c": local_max, "hdt_margin_c": _round(margin)})

    # THM-MAT-02: stand-off and air gap to plastic.
    f.evaluated.add("THM-MAT-02")
    hot_c = hot_case_c if hot_case_c is not None else local_max
    applicable = plastic and hot_c is not None and hot_c > STANDOFF_RULE_TEMP_C + EPS
    standoff = _boolean(es, "thermal_standoff_declared", "enclosure_and_safety", "THM-MAT-02", f, missing="FAIL" if applicable else "WARN")
    gap = _number(es, "air_gap_to_plastic_mm", "enclosure_and_safety", "THM-MAT-02", f, minimum=0.0, missing="FAIL" if applicable else "WARN")
    if applicable:
        if standoff is False:
            f.fail("THM-MAT-02", f"heat source at {_fmt(hot_c)} C (> 60 C) fixed to plastic without a thermal stand-off (thermal_standoff_declared false).")
        if gap is not None:
            if gap < AIR_GAP_HARD_FAIL_MM - EPS:
                f.fail("THM-MAT-02", f"air_gap_to_plastic_mm = {_fmt(gap)} mm < 1.5 mm next to a {_fmt(hot_c)} C heat source.")
            elif gap < AIR_GAP_PASS_MM - EPS:
                f.warn("THM-MAT-02", f"air_gap_to_plastic_mm = {_fmt(gap)} mm (1.5-3.0 mm); keep >= 3.0 mm.")
    report.update({"thermal_standoff_declared": standoff, "air_gap_to_plastic_mm": gap, "standoff_rule_applicable": applicable, "heat_source_working_temp_c": _round(hot_c)})

    # THM-MAT-03: sensitive parts.
    f.evaluated.add("THM-MAT-03")
    sensitive = _number(es, "sensitive_clearance_mm", "enclosure_and_safety", "THM-MAT-03", f, minimum=0.0)
    if sensitive is not None and sensitive < SENSITIVE_CLEARANCE_MM - EPS:
        f.fail("THM-MAT-03", f"sensitive_clearance_mm = {_fmt(sensitive)} mm < 20 mm between heat source and battery / electrolytic capacitor / sensor.")
    in_exhaust = _boolean(es, "temp_sensitive_in_exhaust", "enclosure_and_safety", "THM-MAT-03", f)
    if in_exhaust is True:
        f.fail("THM-MAT-03", "temp_sensitive_in_exhaust is true; temperature-sensitive parts must not sit in the hot exhaust stream.")
    report.update({"sensitive_clearance_mm": sensitive, "temp_sensitive_in_exhaust": in_exhaust})

    # THM-MAT-04: wire rating.
    f.evaluated.add("THM-MAT-04")
    current = _number(es, "max_continuous_current_a", "enclosure_and_safety", "THM-MAT-04", f, minimum=0.0)
    hot_env = local_max is not None and local_max > WIRE_RULE_TEMP_C + EPS
    wire_rule = (current is not None and current > WIRE_RULE_CURRENT_A + EPS) or hot_env
    rating = _number(es, "wire_temp_rating_c", "enclosure_and_safety", "THM-MAT-04", f, missing="FAIL" if wire_rule else "WARN")
    if rating is not None and rating < WIRE_RATING_MIN_C - EPS:
        message = f"wire_temp_rating_c = {_fmt(rating)} C < 105 C (silicone wire required, plain 80 C PVC is not)."
        if wire_rule:
            f.fail("THM-MAT-04", message + f" Applies above {WIRE_RULE_CURRENT_A} A or {WIRE_RULE_TEMP_C} C local temperature.")
        else:
            f.warn("THM-MAT-04", message)
    dupont = _boolean(es, "dupont_in_high_power", "enclosure_and_safety", "THM-MAT-04", f)
    if dupont is True:
        f.fail("THM-MAT-04", "dupont_in_high_power is true; Dupont jumpers are prohibited in the high-power path.")
    report.update({"max_continuous_current_a": current, "wire_temp_rating_c": rating, "wire_rule_applicable": wire_rule, "dupont_in_high_power": dupont})

    # THM-MAT-05 (system part): input protection.
    f.evaluated.add("THM-MAT-05")
    fuse = _boolean(es, "input_fuse_or_current_limit", "enclosure_and_safety", "THM-MAT-05", f)
    if fuse is False:
        f.fail("THM-MAT-05", "input_fuse_or_current_limit is false; the high-power input needs a fuse or current limit.")
    report["input_fuse_or_current_limit"] = fuse
    return report


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def check_thermal_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """Evaluate a thermal-highpower specification and return the standard JSON report."""
    f = _Findings()
    metrics: dict[str, Any] = {
        "thresholds": {
            "t_j_warn_fraction": TJ_WARN_FRACTION,
            "t_j_fail_fraction": TJ_FAIL_FRACTION,
            "heatsink_required_above_w": HEATSINK_REQUIRED_ABOVE_W,
            "clamp_required_above_w": CLAMP_REQUIRED_ABOVE_W,
            "surface_plastic_limit_c": SURFACE_PLASTIC_LIMIT_C,
            "surface_metal_limit_c": SURFACE_METAL_LIMIT_C,
            "otp_required_above_w": OTP_REQUIRED_ABOVE_W,
            "vent_ratio_warn": VENT_RATIO_WARN,
            "passive_mm2_per_w_pass": PASSIVE_MM2_PER_W_PASS,
            "passive_mm2_per_w_hard_fail": PASSIVE_MM2_PER_W_HARD_FAIL,
            "air_watt_per_cfm_per_c": AIR_WATT_PER_CFM_PER_C,
            "delta_t_air_pass_c": DELTA_T_AIR_PASS_C,
            "delta_t_air_hard_fail_c": DELTA_T_AIR_HARD_FAIL_C,
            "default_airflow_derating": DEFAULT_AIRFLOW_DERATING,
            "fan_clearance_pass_mm": FAN_CLEARANCE_PASS_MM,
            "fan_clearance_hard_fail_mm": FAN_CLEARANCE_HARD_FAIL_MM,
            "grille_hole_pass_mm": GRILLE_HOLE_PASS_MM,
            "grille_hole_hard_fail_mm": GRILLE_HOLE_HARD_FAIL_MM,
            "grille_open_area_ratio_pass": GRILLE_RATIO_PASS,
            "grille_open_area_ratio_hard_fail": GRILLE_RATIO_HARD_FAIL,
            "hdt_c": dict(HDT_C),
            "hdt_margin_pass_c": HDT_MARGIN_PASS_C,
            "hdt_margin_hard_fail_c": HDT_MARGIN_HARD_FAIL_C,
            "air_gap_pass_mm": AIR_GAP_PASS_MM,
            "air_gap_hard_fail_mm": AIR_GAP_HARD_FAIL_MM,
            "sensitive_clearance_mm": SENSITIVE_CLEARANCE_MM,
            "wire_rule_current_a": WIRE_RULE_CURRENT_A,
            "wire_rule_temp_c": WIRE_RULE_TEMP_C,
            "wire_rating_min_c": WIRE_RATING_MIN_C,
            "expansion_rule_length_mm": EXPANSION_RULE_LENGTH_MM,
            "expansion_clearance_min_mm": EXPANSION_CLEARANCE_MIN_MM,
        }
    }
    if not isinstance(spec, dict):
        f.fail("THM-TEMP-01", "Thermal specification root must be a JSON object.", "E1_datasheet")
        return _report(f, metrics)

    f.evaluated.add("THM-TEMP-01")
    t_amb = _number(spec, "ambient_temp_c", "spec", "THM-TEMP-01", f)

    sources = _section(spec, "heat_sources", "THM-TEMP-01", f, array=True)
    if sources is not None and not sources:
        f.fail("THM-TEMP-01", "heat_sources is empty; there is no heat source to verify.", "E1_datasheet")
        sources = None
    air_raw = _section(spec, "airflow", "THM-FLOW-01", f)
    air = air_raw if isinstance(air_raw, dict) else None
    es_raw = _section(spec, "enclosure_and_safety", "THM-MAT-01", f)
    es = es_raw if isinstance(es_raw, dict) else None

    material_raw = es.get("enclosure_material") if es else None
    material = material_raw.strip().lower() if isinstance(material_raw, str) else None
    plastic_enclosure = material != "aluminum"

    source_reports = [_check_heat_source(item, index, t_amb, plastic_enclosure, f) for index, item in enumerate(sources or [])]
    powers = [s.get("power_diss_w") for s in source_reports if s.get("power_diss_w") is not None]
    total_heat = sum(powers) if powers else None
    if total_heat is not None:
        metrics["total_heat_w"] = _round(total_heat)
    else:
        metrics["total_heat_w"] = None
    cases = [s.get("t_case_c") for s in source_reports if s.get("t_case_c") is not None]
    hot_case = max(cases) if cases else None

    airflow_report = _check_airflow(air, total_heat, f)
    enclosure_report = _check_enclosure(es, hot_case, total_heat, f)

    metrics.update(
        {
            "ambient_temp_c": t_amb,
            "heat_sources": source_reports,
            "airflow": airflow_report,
            "enclosure_and_safety": enclosure_report,
            "rules_evaluated": sorted(f.evaluated),
            "rules_not_evaluated": sorted(set(RULE_IDS) - f.evaluated),
        }
    )
    return _report(f, metrics)


def _report(f: _Findings, metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": "FAIL" if f.failures else ("WARN" if f.warnings else "PASS"),
        "failure_count": len(f.failures),
        "warning_count": len(f.warnings),
        "failures": list(f.failures),
        "warnings": list(f.warnings),
        "metrics": metrics,
    }


# Friendly aliases for repository callers and third-party gate runners.
run_thermal_gate = check_thermal_spec
evaluate_spec = check_thermal_spec


def _input_error_report(message: str) -> dict[str, Any]:
    return {
        "status": "FAIL",
        "failure_count": 1,
        "warning_count": 0,
        "failures": [f"THM-TEMP-01 [FAIL] [E1_datasheet]: {message}"],
        "warnings": [],
        "metrics": {},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-dependency heat sink / forced-air duct / enclosure thermal gate (thermal-highpower)")
    parser.add_argument("spec", type=Path, help="Path to thermal-spec.json")
    parser.add_argument("--out", type=Path, default=None, help="Also write the standard JSON report to this path")
    args = parser.parse_args(argv)

    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        report = _input_error_report(f"Cannot read/parse thermal specification '{args.spec}': {exc}")
    else:
        report = check_thermal_spec(spec)

    if args.out is not None:
        try:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError as exc:
            report = _input_error_report(f"Cannot write report '{args.out}': {exc}")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["failure_count"] else 0


if __name__ == "__main__":
    sys.exit(main())
