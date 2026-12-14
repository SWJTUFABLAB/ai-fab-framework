#!/usr/bin/env python3
"""Zero-dependency optics gate for diffuser columns, light pipes, sensor
windows and programmable-LED electrical safety (optics-light Wave 2-3, Track B).

Public rule mapping (15 rules, shared contract):

  OPT-DIFF-01  Mix-distance ratio (anti pixelation / zebra stripes)
  OPT-DIFF-02  Diffuser wall thickness vs. material band
  OPT-DIFF-03  Multi-zone light-baffle isolation (crosstalk)
  OPT-DIFF-04  Light-pipe geometry and TIR bend radius
  OPT-DIFF-05  Enclosure seam light-trap declaration
  OPT-FOV-01   Sensor FOV cone zero-vignetting window aperture
  OPT-FOV-02   ToF cover-glass TX/RX crosstalk isolation
  OPT-FOV-03   Camera / ambient-light stray-light shielding
  OPT-FOV-04   24 GHz mmWave radome (no metal, wall band, clearance)
  OPT-FOV-05   Window coaxial alignment and dust protection
  OPT-LED-01   Full-white peak current vs. supply 80% budget + software clamp
  OPT-LED-02   3.3 V MCU -> 5 V LED logic-level matching (V_IH = 0.7 * VDD)
  OPT-LED-03   Data series damping resistor and bulk capacitor
  OPT-LED-04   Power injection and MCU 3.3 V LDO isolation
  OPT-LED-05   Diffuser cavity thermal load vs. PLA softening

Usage:
    python3 optics_gate.py <optics-spec.json> [--out report.json]

Units: mm, deg, V, A, mA, W, Ohm, uF.  Pure Python 3.9 standard library.
Every missing safety-critical field yields an explicit FAIL (or WARN when the
field is only informational); no absent input is silently converted to PASS.

Interpretation notes (deterministic, documented on purpose):
  * OPT-DIFF-01 tiers: multi-LED arrays need mix >= 0.8 * pitch (PASS),
    0.5..0.8 * pitch is WARN, < 0.5 * pitch is hard FAIL.  Single-LED / point
    sources need mix >= 6.0 mm (PASS), 3.0..6.0 mm WARN, < 3.0 mm hard FAIL.
  * OPT-DIFF-02 PMMA bands: the contract fixes the PASS band [1.5, 5.0] mm;
    < 1.0 mm (fragile / light-leaking) or > 6.0 mm (severe absorption) are the
    hard-FAIL outer bounds, mirroring the PLA/PETG 0.6 / 3.0 mm pattern.
  * OPT-DIFF-04: ``bend_radius_mm == 0`` is an explicit straight-pipe
    declaration (no bend, TIR not challenged) and passes the bend sub-check;
    any positive bend must satisfy >= 2.0 * dia (PASS) / >= 1.5 * dia (WARN).
  * OPT-FOV-01: ``align_margin_mm`` defaults to 0.5 mm per contract when the
    key is absent; the default is recorded in the metrics.
  * OPT-FOV-03 applies to ``camera`` and ``ambient_light`` windows (the
    contract's stray-light-sensitive classes); ToF cover optics are covered by
    OPT-FOV-02 instead.
  * OPT-LED-01/04: "LED peak current" is the software-brightness-scaled
    full-white current led_count * per_led_ma / 1000 * brightness / 100,
    consistent between the supply-budget and power-injection triggers.
  * OPT-LED-04: led_on_mcu_3v3_ldo=true with <= 5 LEDs is a WARN (5 V pixels
    cannot run from a 3.3 V rail, but the contract hard-fails only > 5).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

RULE_IDS = (
    "OPT-DIFF-01",
    "OPT-DIFF-02",
    "OPT-DIFF-03",
    "OPT-DIFF-04",
    "OPT-DIFF-05",
    "OPT-FOV-01",
    "OPT-FOV-02",
    "OPT-FOV-03",
    "OPT-FOV-04",
    "OPT-FOV-05",
    "OPT-LED-01",
    "OPT-LED-02",
    "OPT-LED-03",
    "OPT-LED-04",
    "OPT-LED-05",
)

EPS = 1e-9

# OPT-DIFF-*
MIX_RATIO_PASS = 0.8
MIX_RATIO_HARD_FAIL = 0.5
SINGLE_MIX_PASS_MM = 6.0
SINGLE_MIX_HARD_FAIL_MM = 3.0
# material -> (pass_min, pass_max, hard_fail_below, hard_fail_above) in mm
DIFFUSER_WALL_BANDS = {
    "translucent_pla": (0.8, 2.4, 0.6, 3.0),
    "translucent_petg": (0.8, 2.4, 0.6, 3.0),
    "frosted_pmma": (1.5, 5.0, 1.0, 6.0),
    "opal_pmma": (1.5, 5.0, 1.0, 6.0),
}
OPAQUE_MATERIALS = {"opaque", "opaque_pla", "opaque_petg", "opaque_abs"}
BAFFLE_MIN_WALL_MM = 1.2
BAFFLE_GAP_PASS_MM = 0.3
BAFFLE_GAP_HARD_FAIL_MM = 0.8
PIPE_MIN_DIA_MM = 2.0
BEND_RATIO_PASS = 2.0
BEND_RATIO_HARD_FAIL = 1.5
PIPE_MAX_GAP_MM = 1.5
PIPE_MAX_OFFSET_MM = 0.5

# OPT-FOV-*
DEFAULT_ALIGN_MARGIN_MM = 0.5
SENSOR_TYPES = {"tof", "camera", "ambient_light", "pir", "mmwave_radar"}
STRAY_LIGHT_TYPES = {"camera", "ambient_light"}
COVER_GAP_MAX_MM = 2.0
COVER_GAP_RECOMMENDED_MM = 1.0
RADOME_WALL_MIN_MM = 1.0
RADOME_WALL_MAX_MM = 2.5
RADOME_CLEARANCE_MIN_MM = 3.0
MAX_WINDOW_OFFSET_MM = 0.5

# OPT-LED-*
PER_LED_MA_BY_TYPE = {"ws2812b": 60.0, "sk6812_rgbw": 80.0}
SUPPLY_PEAK_FRACTION = 0.80
VIH_FRACTION = 0.7
VALID_LEVEL_SHIFTERS = {
    "74ahct125",
    "74hct1g125",
    "sacrificial_diode_pixel",
    "led_vdd_4v5",
    "mosfet_fast_shifter",
}
RESISTOR_MIN_OHM = 220.0
RESISTOR_MAX_OHM = 470.0
BULK_CAP_LARGE_UF = 470.0  # led_count > 8
BULK_CAP_SMALL_UF = 220.0  # led_count <= 8
BULK_CAP_LARGE_THRESHOLD = 8
LDO_PROHIBITED_ABOVE_LEDS = 5
INJECTION_LED_COUNT = 30
INJECTION_PEAK_A = 1.5
PLA_THERMAL_W = 2.0


class _Findings:
    """Accumulates rule-tagged FAIL / WARN strings."""

    def __init__(self) -> None:
        self.failures: list[str] = []
        self.warnings: list[str] = []
        self.evaluated: set[str] = set()

    def fail(self, rule: str, message: str, evidence: str = "E2_calc") -> None:
        self.failures.append(f"{rule} [FAIL] [{evidence}]: {message}")

    def warn(self, rule: str, message: str, evidence: str = "E2_calc") -> None:
        self.warnings.append(f"{rule} [WARN] [{evidence}]: {message}")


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
    mapping: dict[str, Any],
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
        f.fail(rule, f"{label} '{key}' must be > 0; got {value}.", "E1_datasheet")
        return None
    if minimum is not None and value < minimum - EPS:
        f.fail(rule, f"{label} '{key}' must be >= {minimum}; got {value}.", "E1_datasheet")
        return None
    return value


def _boolean(
    mapping: dict[str, Any],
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


def _text(
    mapping: dict[str, Any],
    key: str,
    label: str,
    rule: str,
    f: _Findings,
    *,
    missing: str = "FAIL",
) -> str | None:
    value = mapping.get(key) if isinstance(mapping, dict) else None
    if not isinstance(value, str) or not value.strip():
        message = f"{label} '{key}' is missing or empty."
        if missing == "FAIL":
            f.fail(rule, message, "E1_datasheet")
        elif missing == "WARN":
            f.warn(rule, message, "E1_datasheet")
        return None
    return value.strip()


def _section(spec: dict[str, Any], key: str, rule: str, f: _Findings, *, array: bool = False) -> Any:
    value = spec.get(key)
    expected = list if array else dict
    if not isinstance(value, expected):
        kind = "array" if array else "object"
        f.fail(rule, f"Specification section '{key}' must be a JSON {kind}.", "E1_datasheet")
        return None
    return value


def _label(item: Any, index: int, prefix: str) -> str:
    if isinstance(item, dict):
        name = item.get("name")
        if isinstance(name, str) and name.strip():
            return name.strip()
    return f"{prefix}[{index}]"


# ---------------------------------------------------------------------------
# OPT-DIFF-01..03 / 05: diffuser entries
# ---------------------------------------------------------------------------


def _check_diffuser(item: Any, index: int, f: _Findings) -> dict[str, Any]:
    label = _label(item, index, "diffuser")
    report: dict[str, Any] = {"name": label}
    if not isinstance(item, dict):
        f.fail("OPT-DIFF-01", f"{label}: diffuser entry must be a JSON object.", "E1_datasheet")
        return report

    # OPT-DIFF-01 -- mix distance vs. LED pitch (or point-source minimum).
    led_count = _number(item, "led_count_in_zone", label, "OPT-DIFF-01", f, strictly_positive=True)
    mix = _number(item, "mix_distance_mm", label, "OPT-DIFF-01", f, minimum=0.0)
    pitch = None
    if led_count is not None and led_count >= 2:
        pitch = _number(item, "led_pitch_mm", label, "OPT-DIFF-01", f, strictly_positive=True)
        if pitch is not None and mix is not None:
            f.evaluated.add("OPT-DIFF-01")
            required = MIX_RATIO_PASS * pitch
            report["mix_required_mm"] = round(required, 4)
            report["mix_ratio"] = round(mix / pitch, 4)
            if mix < MIX_RATIO_HARD_FAIL * pitch - EPS:
                f.fail(
                    "OPT-DIFF-01",
                    f"{label}: mix_distance_mm {mix} < {MIX_RATIO_HARD_FAIL} * led_pitch_mm {pitch}"
                    f" (= {MIX_RATIO_HARD_FAIL * pitch:.3f} mm); visible pixel hotspots / zebra stripes.",
                )
            elif mix < required - EPS:
                f.warn(
                    "OPT-DIFF-01",
                    f"{label}: mix_distance_mm {mix} is between {MIX_RATIO_HARD_FAIL}x and {MIX_RATIO_PASS}x"
                    f" pitch {pitch}; residual pixel graininess likely, target >= {required:.3f} mm.",
                )
    elif led_count is not None:
        if mix is not None:
            f.evaluated.add("OPT-DIFF-01")
            report["mix_required_mm"] = SINGLE_MIX_PASS_MM
            if mix < SINGLE_MIX_HARD_FAIL_MM - EPS:
                f.fail(
                    "OPT-DIFF-01",
                    f"{label}: single-LED point source mix_distance_mm {mix} < {SINGLE_MIX_HARD_FAIL_MM} mm;"
                    " harsh hotspot, no mixing volume.",
                )
            elif mix < SINGLE_MIX_PASS_MM - EPS:
                f.warn(
                    "OPT-DIFF-01",
                    f"{label}: single-LED mix_distance_mm {mix} < {SINGLE_MIX_PASS_MM} mm;"
                    " hotspot gradient likely.",
                )

    # OPT-DIFF-02 -- wall thickness vs. material band.
    material = _text(item, "diffuser_material", label, "OPT-DIFF-02", f)
    wall = _number(item, "diffuser_wall_mm", label, "OPT-DIFF-02", f, strictly_positive=True)
    if material is not None:
        material = material.lower()
        report["diffuser_material"] = material
        if material in OPAQUE_MATERIALS:
            f.evaluated.add("OPT-DIFF-02")
            f.fail(
                "OPT-DIFF-02",
                f"{label}: opaque material '{material}' must not be used as a diffuser;"
                " no declared translucency, the column will not emit.",
            )
        elif material not in DIFFUSER_WALL_BANDS:
            f.evaluated.add("OPT-DIFF-02")
            f.fail(
                "OPT-DIFF-02",
                f"{label}: diffuser_material '{material}' has no declared translucency class;"
                f" use one of {sorted(DIFFUSER_WALL_BANDS)}.",
                "E1_datasheet",
            )
        elif wall is not None:
            f.evaluated.add("OPT-DIFF-02")
            lo, hi, hard_lo, hard_hi = DIFFUSER_WALL_BANDS[material]
            report["wall_band_mm"] = [lo, hi]
            if wall < hard_lo - EPS:
                f.fail(
                    "OPT-DIFF-02",
                    f"{label}: {material} wall {wall} mm < {hard_lo} mm; fragile and light-leaking.",
                )
            elif wall > hard_hi + EPS:
                f.fail(
                    "OPT-DIFF-02",
                    f"{label}: {material} wall {wall} mm > {hard_hi} mm; severe absorption, dim output.",
                )
            elif wall < lo - EPS or wall > hi + EPS:
                f.warn(
                    "OPT-DIFF-02",
                    f"{label}: {material} wall {wall} mm outside the recommended [{lo}, {hi}] mm band.",
                )

    # OPT-DIFF-03 -- multi-zone baffle isolation.
    zones = _number(item, "zone_count", label, "OPT-DIFF-03", f, minimum=1.0)
    if zones is not None:
        report["zone_count"] = int(zones)
        if zones >= 2:
            baffle = _boolean(item, "light_baffle_present", label, "OPT-DIFF-03", f)
            if baffle is not None:
                f.evaluated.add("OPT-DIFF-03")
                if not baffle:
                    f.fail(
                        "OPT-DIFF-03",
                        f"{label}: zone_count {int(zones)} >= 2 without an opaque light baffle;"
                        " adjacent zones will bleed into each other.",
                    )
                else:
                    bwall = _number(item, "baffle_wall_mm", label, "OPT-DIFF-03", f, strictly_positive=True)
                    gap = _number(item, "baffle_to_diffuser_gap_mm", label, "OPT-DIFF-03", f, minimum=0.0)
                    if bwall is not None:
                        report["baffle_wall_mm"] = bwall
                        if bwall < BAFFLE_MIN_WALL_MM - EPS:
                            f.fail(
                                "OPT-DIFF-03",
                                f"{label}: baffle_wall_mm {bwall} < {BAFFLE_MIN_WALL_MM} mm;"
                                " thin printed walls transmit light.",
                            )
                    if gap is not None:
                        report["baffle_to_diffuser_gap_mm"] = gap
                        if gap > BAFFLE_GAP_HARD_FAIL_MM + EPS:
                            f.fail(
                                "OPT-DIFF-03",
                                f"{label}: baffle_to_diffuser_gap_mm {gap} > {BAFFLE_GAP_HARD_FAIL_MM} mm;"
                                " severe inter-zone crosstalk through the open slot.",
                            )
                        elif gap > BAFFLE_GAP_PASS_MM + EPS:
                            f.warn(
                                "OPT-DIFF-03",
                                f"{label}: baffle_to_diffuser_gap_mm {gap} > {BAFFLE_GAP_PASS_MM} mm;"
                                " minor light bleed, tighten the fit.",
                            )
        else:
            f.evaluated.add("OPT-DIFF-03")

    # OPT-DIFF-05 -- seam light trap.
    trap = _boolean(item, "light_trap_seam_declared", label, "OPT-DIFF-05", f)
    if trap is not None:
        f.evaluated.add("OPT-DIFF-05")
        if not trap:
            f.fail(
                "OPT-DIFF-05",
                f"{label}: light_trap_seam_declared=false; indicator / backside LED light will leak"
                " through enclosure seams and button gaps (declare a stepped lap or black baffle).",
            )
    return report


# ---------------------------------------------------------------------------
# OPT-DIFF-04: light pipes
# ---------------------------------------------------------------------------


def _check_light_pipe(item: Any, index: int, f: _Findings) -> dict[str, Any]:
    label = _label(item, index, "light_pipe")
    report: dict[str, Any] = {"name": label}
    if not isinstance(item, dict):
        f.fail("OPT-DIFF-04", f"{label}: light_pipe entry must be a JSON object.", "E1_datasheet")
        return report

    dia = _number(item, "pipe_dia_mm", label, "OPT-DIFF-04", f, strictly_positive=True)
    bend = _number(item, "bend_radius_mm", label, "OPT-DIFF-04", f, minimum=0.0)
    gap = _number(item, "led_to_pipe_gap_mm", label, "OPT-DIFF-04", f, minimum=0.0)
    offset = _number(item, "pipe_offset_mm", label, "OPT-DIFF-04", f, minimum=0.0)

    if dia is not None:
        report["pipe_dia_mm"] = dia
        if dia < PIPE_MIN_DIA_MM - EPS:
            f.evaluated.add("OPT-DIFF-04")
            f.fail(
                "OPT-DIFF-04",
                f"{label}: pipe_dia_mm {dia} < {PIPE_MIN_DIA_MM} mm; too thin to couple and print/cast reliably.",
            )
    if dia is not None and bend is not None and dia >= PIPE_MIN_DIA_MM - EPS:
        f.evaluated.add("OPT-DIFF-04")
        report["bend_radius_mm"] = bend
        if bend <= EPS:
            report["straight_pipe"] = True  # explicit no-bend declaration
        else:
            report["bend_ratio"] = round(bend / dia, 4)
            if bend < BEND_RATIO_HARD_FAIL * dia - EPS:
                f.fail(
                    "OPT-DIFF-04",
                    f"{label}: bend_radius_mm {bend} < {BEND_RATIO_HARD_FAIL} * pipe_dia_mm {dia}"
                    f" (= {BEND_RATIO_HARD_FAIL * dia:.3f} mm); TIR broken, light leaks at the bend.",
                )
            elif bend < BEND_RATIO_PASS * dia - EPS:
                f.warn(
                    "OPT-DIFF-04",
                    f"{label}: bend_radius_mm {bend} below {BEND_RATIO_PASS}x dia"
                    f" (= {BEND_RATIO_PASS * dia:.3f} mm); partial TIR loss, prefer a larger radius.",
                )
    if gap is not None:
        f.evaluated.add("OPT-DIFF-04")
        report["led_to_pipe_gap_mm"] = gap
        if gap > PIPE_MAX_GAP_MM + EPS:
            f.fail(
                "OPT-DIFF-04",
                f"{label}: led_to_pipe_gap_mm {gap} > {PIPE_MAX_GAP_MM} mm; poor end-face coupling efficiency.",
            )
    if offset is not None:
        f.evaluated.add("OPT-DIFF-04")
        report["pipe_offset_mm"] = offset
        if offset > PIPE_MAX_OFFSET_MM + EPS:
            f.fail(
                "OPT-DIFF-04",
                f"{label}: pipe_offset_mm {offset} > {PIPE_MAX_OFFSET_MM} mm; LED emitter misaligned with pipe axis.",
            )
    return report


# ---------------------------------------------------------------------------
# OPT-FOV-01..05: optical windows
# ---------------------------------------------------------------------------


def _check_window(item: Any, index: int, f: _Findings) -> dict[str, Any]:
    label = _label(item, index, "window")
    report: dict[str, Any] = {"name": label}
    if not isinstance(item, dict):
        f.fail("OPT-FOV-01", f"{label}: optical_window entry must be a JSON object.", "E1_datasheet")
        return report

    sensor_type = _text(item, "sensor_type", label, "OPT-FOV-01", f)
    if sensor_type is not None:
        sensor_type = sensor_type.lower()
        report["sensor_type"] = sensor_type
        if sensor_type not in SENSOR_TYPES:
            f.fail(
                "OPT-FOV-01",
                f"{label}: unknown sensor_type '{sensor_type}'; expected one of {sorted(SENSOR_TYPES)}.",
                "E1_datasheet",
            )
            sensor_type = None

    # OPT-FOV-01 -- zero-vignetting aperture from the FOV cone.
    fov_h = _number(item, "fov_h_deg", label, "OPT-FOV-01", f, strictly_positive=True)
    fov_v = _number(item, "fov_v_deg", label, "OPT-FOV-01", f, strictly_positive=True)
    aperture = _number(item, "sensor_aperture_mm", label, "OPT-FOV-01", f, minimum=0.0)
    standoff = _number(item, "window_standoff_mm", label, "OPT-FOV-01", f, minimum=0.0)
    panel = _number(item, "panel_thickness_mm", label, "OPT-FOV-01", f, strictly_positive=True)
    win_w = _number(item, "window_w_mm", label, "OPT-FOV-01", f, strictly_positive=True)
    win_h = _number(item, "window_h_mm", label, "OPT-FOV-01", f, strictly_positive=True)
    margin = _as_float(item.get("align_margin_mm"))
    if margin is None or margin < 0.0:
        margin = DEFAULT_ALIGN_MARGIN_MM
        report["align_margin_defaulted"] = True
    report["align_margin_mm"] = margin

    if fov_h is not None and not (0.0 < fov_h < 180.0):
        f.fail("OPT-FOV-01", f"{label}: fov_h_deg {fov_h} outside (0, 180).", "E1_datasheet")
        fov_h = None
    if fov_v is not None and not (0.0 < fov_v < 180.0):
        f.fail("OPT-FOV-01", f"{label}: fov_v_deg {fov_v} outside (0, 180).", "E1_datasheet")
        fov_v = None

    if None not in (fov_h, fov_v, aperture, standoff, panel):
        depth = standoff + panel
        req_w = 2.0 * depth * math.tan(math.radians(fov_h / 2.0)) + aperture + 2.0 * margin
        req_h = 2.0 * depth * math.tan(math.radians(fov_v / 2.0)) + aperture + 2.0 * margin
        report["required_window_w_mm"] = round(req_w, 4)
        report["required_window_h_mm"] = round(req_h, 4)
        if win_w is not None and win_h is not None:
            f.evaluated.add("OPT-FOV-01")
            if win_w < req_w - EPS:
                f.fail(
                    "OPT-FOV-01",
                    f"{label}: window_w_mm {win_w} < required {req_w:.3f} mm"
                    f" (2*({standoff}+{panel})*tan({fov_h}/2) + {aperture} + 2*{margin}); horizontal vignetting.",
                )
            if win_h < req_h - EPS:
                f.fail(
                    "OPT-FOV-01",
                    f"{label}: window_h_mm {win_h} < required {req_h:.3f} mm"
                    f" (2*({standoff}+{panel})*tan({fov_v}/2) + {aperture} + 2*{margin}); vertical vignetting.",
                )

    # OPT-FOV-02 -- ToF cover-glass crosstalk.
    if sensor_type == "tof":
        cover = _boolean(item, "has_cover_glass", label, "OPT-FOV-02", f)
        if cover is not None:
            f.evaluated.add("OPT-FOV-02")
            report["has_cover_glass"] = cover
            if cover:
                gap = _number(item, "cover_gap_mm", label, "OPT-FOV-02", f, minimum=0.0)
                divider = _boolean(item, "tx_rx_optical_divider", label, "OPT-FOV-02", f)
                ir_ok = _boolean(item, "ir_transmissive_cover", label, "OPT-FOV-02", f)
                if gap is not None:
                    report["cover_gap_mm"] = gap
                    if gap > COVER_GAP_MAX_MM + EPS:
                        f.fail(
                            "OPT-FOV-02",
                            f"{label}: cover_gap_mm {gap} > {COVER_GAP_MAX_MM} mm; TX light reflects off the"
                            " cover into the RX aperture (false near readings).",
                        )
                    elif gap > COVER_GAP_RECOMMENDED_MM + EPS:
                        f.warn(
                            "OPT-FOV-02",
                            f"{label}: cover_gap_mm {gap} > recommended {COVER_GAP_RECOMMENDED_MM} mm;"
                            " crosstalk margin reduced.",
                        )
                if divider is False:
                    f.fail(
                        "OPT-FOV-02",
                        f"{label}: tx_rx_optical_divider=false; ToF TX/RX cavities need an opaque optical"
                        " divider gasket under the cover glass.",
                    )
                if ir_ok is False:
                    f.fail(
                        "OPT-FOV-02",
                        f"{label}: ir_transmissive_cover=false; frosted/opal diffusers scatter 940 nm TX"
                        " light straight into RX (permanent ~20 mm false distance).",
                    )

    # OPT-FOV-03 -- stray-light shielding for cameras / ambient-light sensors.
    if sensor_type in STRAY_LIGHT_TYPES:
        shielded = _boolean(item, "stray_light_shielded", label, "OPT-FOV-03", f)
        if shielded is not None:
            f.evaluated.add("OPT-FOV-03")
            if not shielded:
                f.fail(
                    "OPT-FOV-03",
                    f"{label}: stray_light_shielded=false; internal LED / ambient lighting reaches the"
                    " sensor window (use a black matte shroud or stepped extinction wall).",
                )

    # OPT-FOV-04 -- mmWave radome.
    if sensor_type == "mmwave_radar":
        metal = _boolean(item, "metal_in_radar_fov", label, "OPT-FOV-04", f)
        rwall = _number(item, "radome_wall_mm", label, "OPT-FOV-04", f, strictly_positive=True)
        clear = _number(item, "radome_clearance_mm", label, "OPT-FOV-04", f, minimum=0.0)
        if metal is not None:
            f.evaluated.add("OPT-FOV-04")
            if metal:
                f.fail(
                    "OPT-FOV-04",
                    f"{label}: metal_in_radar_fov=true; metal / carbon-fibre / plating inside the +/-60 deg"
                    " cone reflects 24 GHz energy and blinds the radar.",
                )
        if rwall is not None:
            f.evaluated.add("OPT-FOV-04")
            report["radome_wall_mm"] = rwall
            if rwall < RADOME_WALL_MIN_MM - EPS or rwall > RADOME_WALL_MAX_MM + EPS:
                f.fail(
                    "OPT-FOV-04",
                    f"{label}: radome_wall_mm {rwall} outside [{RADOME_WALL_MIN_MM}, {RADOME_WALL_MAX_MM}] mm;"
                    " wrong dielectric thickness detunes / attenuates the antenna.",
                )
        if clear is not None:
            f.evaluated.add("OPT-FOV-04")
            report["radome_clearance_mm"] = clear
            if clear < RADOME_CLEARANCE_MIN_MM - EPS:
                f.fail(
                    "OPT-FOV-04",
                    f"{label}: radome_clearance_mm {clear} < {RADOME_CLEARANCE_MIN_MM} mm; antenna near-field"
                    " loaded by the enclosure wall.",
                )

    # OPT-FOV-05 -- coaxial alignment and dust protection.
    offset = _number(item, "window_offset_mm", label, "OPT-FOV-05", f, minimum=0.0)
    protection = _boolean(item, "window_protection_declared", label, "OPT-FOV-05", f)
    if offset is not None:
        f.evaluated.add("OPT-FOV-05")
        report["window_offset_mm"] = offset
        if offset > MAX_WINDOW_OFFSET_MM + EPS:
            f.fail(
                "OPT-FOV-05",
                f"{label}: window_offset_mm {offset} > {MAX_WINDOW_OFFSET_MM} mm; optical axis decentred,"
                " asymmetric vignetting.",
            )
    if protection is not None:
        f.evaluated.add("OPT-FOV-05")
        if not protection:
            f.fail(
                "OPT-FOV-05",
                f"{label}: window_protection_declared=false; declare a dust / cleanable protection strategy.",
            )
    return report


# ---------------------------------------------------------------------------
# OPT-LED-01..05: programmable LED electrical / thermal system
# ---------------------------------------------------------------------------


def _check_led_system(spec: dict[str, Any], f: _Findings) -> dict[str, Any]:
    report: dict[str, Any] = {}
    led = _section(spec, "led_system", "OPT-LED-01", f)
    if led is None:
        return report
    label = "led_system"

    led_type = _text(led, "led_type", label, "OPT-LED-01", f)
    if led_type is not None:
        led_type = led_type.lower()
        report["led_type"] = led_type
    count = _number(led, "led_count", label, "OPT-LED-01", f, strictly_positive=True)
    brightness = _number(led, "max_brightness_pct", label, "OPT-LED-01", f, strictly_positive=True)
    if brightness is not None and brightness > 100.0 + EPS:
        f.fail("OPT-LED-01", f"{label}: max_brightness_pct {brightness} > 100.", "E1_datasheet")
        brightness = None
    sw_limit = _number(led, "software_current_limit_ma", label, "OPT-LED-01", f, strictly_positive=True)
    supply_v = _number(led, "supply_v", label, "OPT-LED-01", f, strictly_positive=True, missing="WARN")
    supply_a = _number(led, "supply_max_a", label, "OPT-LED-01", f, strictly_positive=True)
    mcu_a = _number(led, "mcu_peak_a", label, "OPT-LED-01", f, minimum=0.0)

    per_led_declared = _number(led, "per_led_max_ma", label, "OPT-LED-01", f, strictly_positive=True, missing="WARN")
    per_led = None
    standard = PER_LED_MA_BY_TYPE.get(led_type) if led_type is not None else None
    if standard is not None:
        per_led = standard
        if per_led_declared is not None and per_led_declared < standard - EPS:
            f.warn(
                "OPT-LED-01",
                f"{label}: per_led_max_ma {per_led_declared} understates the {led_type} datasheet peak"
                f" {standard} mA; budget computed with {standard} mA.",
            )
    elif per_led_declared is not None:
        per_led = per_led_declared
        if led_type is not None:
            f.warn(
                "OPT-LED-01",
                f"{label}: unknown led_type '{led_type}'; using declared per_led_max_ma {per_led_declared} mA.",
                "E1_datasheet",
            )
    elif led_type is not None:
        f.fail(
            "OPT-LED-01",
            f"{label}: led_type '{led_type}' has no built-in peak-current table entry and per_led_max_ma"
            " is missing; cannot budget the rail.",
            "E1_datasheet",
        )

    effective_a = None
    if None not in (count, per_led, brightness):
        effective_a = count * per_led / 1000.0 * brightness / 100.0
        report["full_white_a"] = round(count * per_led / 1000.0, 4)
        report["effective_led_peak_a"] = round(effective_a, 4)
    if None not in (effective_a, mcu_a, supply_a):
        f.evaluated.add("OPT-LED-01")
        total = effective_a + mcu_a
        budget = SUPPLY_PEAK_FRACTION * supply_a
        report["total_peak_a"] = round(total, 4)
        report["supply_budget_a"] = round(budget, 4)
        if total > budget + EPS:
            f.fail(
                "OPT-LED-01",
                f"{label}: LED peak {effective_a:.3f} A + MCU {mcu_a:.3f} A = {total:.3f} A exceeds"
                f" {SUPPLY_PEAK_FRACTION:.0%} of supply_max_a {supply_a} A (= {budget:.3f} A).",
            )
        if sw_limit is not None and sw_limit / 1000.0 + mcu_a > budget + EPS:
            f.warn(
                "OPT-LED-01",
                f"{label}: software_current_limit_ma {sw_limit} itself allows more than the 80% supply"
                f" budget ({budget:.3f} A incl. MCU); clamp lower so firmware bugs cannot brown out the rail.",
            )

    # OPT-LED-02 -- logic level matching.
    mcu_v = _number(led, "mcu_logic_v", label, "OPT-LED-02", f, strictly_positive=True)
    vdd = _number(led, "led_vdd_v", label, "OPT-LED-02", f, strictly_positive=True)
    if mcu_v is not None and vdd is not None:
        f.evaluated.add("OPT-LED-02")
        vih = VIH_FRACTION * vdd
        report["vih_required_v"] = round(vih, 4)
        if mcu_v < vih - EPS:
            shifter = _text(led, "level_shifter", label, "OPT-LED-02", f)
            if shifter is not None:
                shifter = shifter.lower()
                report["level_shifter"] = shifter
                if shifter not in VALID_LEVEL_SHIFTERS:
                    f.fail(
                        "OPT-LED-02",
                        f"{label}: mcu_logic_v {mcu_v} < V_IH {vih:.2f} V and level_shifter '{shifter}' is not"
                        f" a valid scheme {sorted(VALID_LEVEL_SHIFTERS)}; data line will misread randomly.",
                    )
        else:
            report["level_shifter_needed"] = False

    # OPT-LED-03 -- series resistor and bulk cap.
    resistor = _number(led, "data_series_resistor_ohm", label, "OPT-LED-03", f, strictly_positive=True)
    if resistor is not None:
        f.evaluated.add("OPT-LED-03")
        report["data_series_resistor_ohm"] = resistor
        if resistor < RESISTOR_MIN_OHM - EPS or resistor > RESISTOR_MAX_OHM + EPS:
            f.fail(
                "OPT-LED-03",
                f"{label}: data_series_resistor_ohm {resistor} outside [{RESISTOR_MIN_OHM}, {RESISTOR_MAX_OHM}] Ohm;"
                " ringing / first-pixel corruption on the 800 kHz data line.",
            )
    cap = _number(led, "bulk_cap_uf", label, "OPT-LED-03", f, strictly_positive=True)
    if cap is not None and count is not None:
        f.evaluated.add("OPT-LED-03")
        required_cap = BULK_CAP_LARGE_UF if count > BULK_CAP_LARGE_THRESHOLD else BULK_CAP_SMALL_UF
        report["bulk_cap_required_uf"] = required_cap
        if cap < required_cap - EPS:
            f.fail(
                "OPT-LED-03",
                f"{label}: bulk_cap_uf {cap} < required {required_cap} uF for led_count {int(count)};"
                " inrush / transient dips corrupt pixels.",
            )

    # OPT-LED-04 -- LDO isolation and power injection.
    on_ldo = _boolean(led, "led_on_mcu_3v3_ldo", label, "OPT-LED-04", f)
    if on_ldo is not None and count is not None:
        f.evaluated.add("OPT-LED-04")
        if on_ldo:
            if count > LDO_PROHIBITED_ABOVE_LEDS:
                f.fail(
                    "OPT-LED-04",
                    f"{label}: {int(count)} LEDs (> {LDO_PROHIBITED_ABOVE_LEDS}) hung on the MCU 3.3 V LDO;"
                    " the LDO collapses and the MCU brown-out-loops.",
                )
            else:
                f.warn(
                    "OPT-LED-04",
                    f"{label}: LEDs on the MCU 3.3 V LDO even with {int(count)} pixels; 5 V pixels need the"
                    " 5 V rail, not the logic LDO.",
                )
    needs_injection = (count is not None and count > INJECTION_LED_COUNT) or (
        effective_a is not None and effective_a > INJECTION_PEAK_A + EPS
    )
    if needs_injection:
        injection = _boolean(led, "power_injection_declared", label, "OPT-LED-04", f)
        if injection is not None:
            f.evaluated.add("OPT-LED-04")
            if not injection:
                f.fail(
                    "OPT-LED-04",
                    f"{label}: led_count {count} / LED peak {effective_a} A triggers multi-point power"
                    " injection (> 30 pixels or > 1.5 A) but power_injection_declared=false; copper-trace"
                    " voltage drop will pink the far end.",
                )
    elif count is not None and effective_a is not None:
        f.evaluated.add("OPT-LED-04")

    # OPT-LED-05 -- continuous thermal load vs. PLA.
    continuous_w = _number(led, "led_continuous_w", label, "OPT-LED-05", f, minimum=0.0)
    enclosure = _text(led, "enclosure_material", label, "OPT-LED-05", f, missing="WARN")
    if enclosure is not None:
        enclosure = enclosure.lower()
        report["enclosure_material"] = enclosure
    if continuous_w is not None and enclosure is not None:
        f.evaluated.add("OPT-LED-05")
        report["led_continuous_w"] = continuous_w
        if continuous_w > PLA_THERMAL_W + EPS and enclosure == "pla":
            mitigation = _boolean(led, "thermal_mitigation_declared", label, "OPT-LED-05", f)
            if mitigation is False:
                f.fail(
                    "OPT-LED-05",
                    f"{label}: led_continuous_w {continuous_w} > {PLA_THERMAL_W} W inside a PLA enclosure"
                    " without thermal_mitigation_declared=true; PLA (Tg ~55-60 C) will soften and sag."
                    " Add convection vents or switch to PETG/PC/PMMA.",
                )
    return report


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def check_optics_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """Evaluate an optics-light specification and return the standard JSON report."""
    f = _Findings()
    metrics: dict[str, Any] = {
        "thresholds": {
            "mix_ratio_pass": MIX_RATIO_PASS,
            "mix_ratio_hard_fail": MIX_RATIO_HARD_FAIL,
            "single_mix_pass_mm": SINGLE_MIX_PASS_MM,
            "single_mix_hard_fail_mm": SINGLE_MIX_HARD_FAIL_MM,
            "diffuser_wall_bands_mm": {k: list(v) for k, v in DIFFUSER_WALL_BANDS.items()},
            "baffle_min_wall_mm": BAFFLE_MIN_WALL_MM,
            "baffle_gap_pass_mm": BAFFLE_GAP_PASS_MM,
            "baffle_gap_hard_fail_mm": BAFFLE_GAP_HARD_FAIL_MM,
            "pipe_min_dia_mm": PIPE_MIN_DIA_MM,
            "bend_ratio_pass": BEND_RATIO_PASS,
            "bend_ratio_hard_fail": BEND_RATIO_HARD_FAIL,
            "pipe_max_gap_mm": PIPE_MAX_GAP_MM,
            "pipe_max_offset_mm": PIPE_MAX_OFFSET_MM,
            "default_align_margin_mm": DEFAULT_ALIGN_MARGIN_MM,
            "cover_gap_max_mm": COVER_GAP_MAX_MM,
            "cover_gap_recommended_mm": COVER_GAP_RECOMMENDED_MM,
            "radome_wall_band_mm": [RADOME_WALL_MIN_MM, RADOME_WALL_MAX_MM],
            "radome_clearance_min_mm": RADOME_CLEARANCE_MIN_MM,
            "max_window_offset_mm": MAX_WINDOW_OFFSET_MM,
            "per_led_ma_by_type": dict(PER_LED_MA_BY_TYPE),
            "supply_peak_fraction": SUPPLY_PEAK_FRACTION,
            "vih_fraction": VIH_FRACTION,
            "valid_level_shifters": sorted(VALID_LEVEL_SHIFTERS),
            "resistor_band_ohm": [RESISTOR_MIN_OHM, RESISTOR_MAX_OHM],
            "bulk_cap_large_uf": BULK_CAP_LARGE_UF,
            "bulk_cap_small_uf": BULK_CAP_SMALL_UF,
            "ldo_prohibited_above_leds": LDO_PROHIBITED_ABOVE_LEDS,
            "injection_led_count": INJECTION_LED_COUNT,
            "injection_peak_a": INJECTION_PEAK_A,
            "pla_thermal_w": PLA_THERMAL_W,
        }
    }
    if not isinstance(spec, dict):
        f.fail("OPT-DIFF-01", "Optics specification root must be a JSON object.", "E1_datasheet")
        return _report(f, metrics)

    diffusers = _section(spec, "diffusers", "OPT-DIFF-01", f, array=True)
    if diffusers is not None and not diffusers:
        f.warn(
            "OPT-DIFF-01",
            "No diffusers declared; OPT-DIFF-01/02/03/05 have nothing to check.",
            "E1_datasheet",
        )

    pipes_raw = spec.get("light_pipes")
    if pipes_raw is None:
        pipes = []
        metrics["light_pipes_absent"] = True  # optional section, contract allows omission
    elif isinstance(pipes_raw, list):
        pipes = pipes_raw
    else:
        f.fail("OPT-DIFF-04", "Specification section 'light_pipes' must be a JSON array when present.", "E1_datasheet")
        pipes = []
    if not pipes:
        f.warn(
            "OPT-DIFF-04",
            "No light pipes declared; OPT-DIFF-04 is not evaluated.",
            "E1_datasheet",
        )

    windows = _section(spec, "optical_windows", "OPT-FOV-01", f, array=True)
    if windows is not None and not windows:
        f.warn(
            "OPT-FOV-01",
            "No optical windows declared; OPT-FOV-01..05 have nothing to check.",
            "E1_datasheet",
        )

    diffuser_reports = [_check_diffuser(item, index, f) for index, item in enumerate(diffusers or [])]
    pipe_reports = [_check_light_pipe(item, index, f) for index, item in enumerate(pipes)]
    window_reports = [_check_window(item, index, f) for index, item in enumerate(windows or [])]
    led_report = _check_led_system(spec, f)

    metrics.update(
        {
            "diffusers": diffuser_reports,
            "light_pipes": pipe_reports,
            "optical_windows": window_reports,
            "led_system": led_report,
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
run_optics_gate = check_optics_spec
evaluate_spec = check_optics_spec


def _input_error_report(message: str) -> dict[str, Any]:
    return {
        "status": "FAIL",
        "failure_count": 1,
        "warning_count": 0,
        "failures": [f"OPT-DIFF-01 [FAIL] [E1_datasheet]: {message}"],
        "warnings": [],
        "metrics": {},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Zero-dependency diffuser / light-pipe / sensor-window / LED electrical optics gate"
    )
    parser.add_argument("spec", type=Path, help="Path to optics-spec.json")
    parser.add_argument("--out", type=Path, default=None, help="Also write the standard JSON report to this path")
    args = parser.parse_args(argv)

    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        report = _input_error_report(f"Cannot read/parse optics specification '{args.spec}': {exc}")
    else:
        report = check_optics_spec(spec)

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