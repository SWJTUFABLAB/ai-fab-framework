#!/usr/bin/env python3
"""Zero-dependency weatherproof gate for outdoor enclosures, O-ring seals,
louvered radiation shields, cable glands and solar power (outdoor-weatherproof
Wave 3-2, Track B).

Public rule mapping (15 rules, shared contract):

  ENV-SEAL-01  O-ring static compression 15-30 % (< 10 % leaks, > 35 % crush)
  ENV-SEAL-02  Groove fill ratio 60-85 % (> 90 % no swelling room -> cracks shell)
  ENV-SEAL-03  Flange screw spacing <= 45 mm, flange wall >= 3.0 mm
  ENV-SEAL-04  Waterproof cable gland clamping range + round jacket cable
  ENV-SEAL-05  ePTFE breather vent when sealed volume >= 100 cm3
  ENV-DRIP-01  Louver angle 35-55 deg, projected overlap >= 2 mm
  ENV-DRIP-02  Condensation drain hole 3-6 mm at lowest point + insect mesh
  ENV-DRIP-03  Bottom / downward cable entry with drip loop >= 20 mm
  ENV-DRIP-04  Ground clearance >= 150 mm, solar tilt >= 15 deg
  ENV-DRIP-05  Temperature/humidity sensor in radiation shield + conformal coating
  ENV-MAT-01   Outdoor / UV rated enclosure material (no PLA)
  ENV-MAT-02   HDT margin >= 15 C at solar-exposed temperature, dark shells mitigated
  ENV-MAT-03   Stainless / nylon fasteners + galvanic isolation
  ENV-MAT-04   UV rated cable + weatherproof elastomer seal (no natural rubber)
  ENV-MAT-05   Solar + battery: reverse-current blocking + temperature charge protection

Usage:
    python3 outdoor_gate.py <outdoor-spec.json> [--out report.json]

Units: mm, cm3, deg, %, C.  Every missing safety-critical field yields an explicit
FAIL (or WARN when the field is only informational); no absent input is silently
converted into a PASS.  Exit code 1 on FAIL, 0 on PASS or WARN.

Interpretation notes (deterministic, documented on purpose):
  * ENV-SEAL-01  compression_pct = (cord_dia_mm - groove_depth_mm) / cord_dia_mm * 100.
                 15-30 % PASS, 10-15 % or 30-35 % WARN, < 10 % or > 35 % FAIL.
  * ENV-SEAL-02  fill_pct = cord_section_area / (groove_width_mm * groove_depth_mm) * 100
                 where cord_section_area = pi * (cord_dia_mm / 2)^2.  60-85 % PASS,
                 50-60 % (cord may tumble) or 85-90 % WARN, < 50 % or > 90 % FAIL.
  * ENV-SEAL-04  a gland is mandatory for every design with an external cable; a
                 potted (灌封) entry must still be declared through
                 'cable_gland_present' = true by the integrator.
  * ENV-SEAL-05  the vent is only mandatory at >= 100 cm3; smaller sealed volumes
                 are reported as not applicable in metrics (no WARN).
  * ENV-DRIP-04  solar tilt is only evaluated when solar_power.has_solar_panel is
                 true; 'has_solar_panel' itself must always be an explicit boolean.
  * ENV-MAT-02   the dark-shell mitigation is required unless the spec declares the
                 optional 'enclosure_color_tone' = "light".
  * ENV-MAT-05   only applicable when both has_solar_panel and has_battery are true.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

RULE_IDS = (
    "ENV-SEAL-01",
    "ENV-SEAL-02",
    "ENV-SEAL-03",
    "ENV-SEAL-04",
    "ENV-SEAL-05",
    "ENV-DRIP-01",
    "ENV-DRIP-02",
    "ENV-DRIP-03",
    "ENV-DRIP-04",
    "ENV-DRIP-05",
    "ENV-MAT-01",
    "ENV-MAT-02",
    "ENV-MAT-03",
    "ENV-MAT-04",
    "ENV-MAT-05",
)

EPS = 1e-9
PASS, WARN, FAIL = "PASS", "WARN", "FAIL"
_SEVERITY = {PASS: 0, WARN: 1, FAIL: 2}

# ENV-SEAL-*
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
BREATHER_REQUIRED_ABOVE_CM3 = 100.0

# ENV-DRIP-*
LOUVER_ANGLE_PASS_MIN_DEG = 35.0
LOUVER_ANGLE_PASS_MAX_DEG = 55.0
LOUVER_ANGLE_HARD_FAIL_LOW_DEG = 30.0
LOUVER_ANGLE_WARN_HIGH_DEG = 60.0
LOUVER_OVERLAP_PASS_MM = 2.0
LOUVER_OVERLAP_HARD_FAIL_MM = 0.0
DRAIN_HOLE_PASS_MIN_MM = 3.0
DRAIN_HOLE_PASS_MAX_MM = 6.0
DRAIN_HOLE_HARD_FAIL_MM = 2.0
CABLE_ENTRY_OK = ("bottom", "side_downward")
DRIP_LOOP_DROP_MIN_MM = 20.0
GROUND_CLEARANCE_PASS_MM = 150.0
GROUND_CLEARANCE_HARD_FAIL_MM = 50.0
SOLAR_TILT_PASS_DEG = 15.0
SOLAR_TILT_HARD_FAIL_DEG = 10.0

# ENV-MAT-*
OUTDOOR_MATERIALS = ("asa", "petg", "pc", "abs_uv", "aluminum")
HDT_C = {"asa": 95.0, "petg": 70.0, "pc": 120.0, "abs_uv": 95.0, "aluminum": 200.0}
HDT_MARGIN_PASS_C = 15.0
HDT_MARGIN_HARD_FAIL_C = 10.0
FASTENER_MATERIALS = ("ss304", "ss316", "nylon")
SEAL_MATERIALS = ("silicone", "epdm", "viton")
COLOR_TONES = ("dark", "light")


class _Findings:
    """Accumulates rule-tagged FAIL / WARN strings and the per-rule worst status."""

    def __init__(self) -> None:
        self.failures: list[str] = []
        self.warnings: list[str] = []
        self.evaluated: set[str] = set()
        self.rule_status: dict[str, str] = {}

    def add(self, rule: str, status: str, message: str, evidence: str = "E2_calc") -> None:
        self.evaluated.add(rule)
        if rule not in self.rule_status or _SEVERITY[status] > _SEVERITY[self.rule_status[rule]]:
            self.rule_status[rule] = status
        line = "%s [%s] [%s]: %s" % (rule, status, evidence, message)
        if status == FAIL:
            self.failures.append(line)
        elif status == WARN:
            self.warnings.append(line)

    def fail(self, rule: str, message: str, evidence: str = "E1_datasheet") -> None:
        self.add(rule, FAIL, message, evidence)

    def warn(self, rule: str, message: str, evidence: str = "E1_datasheet") -> None:
        self.add(rule, WARN, message, evidence)


def _fmt(value: float) -> str:
    return "%.4g" % value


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
    missing: str = FAIL,
) -> float | None:
    value = _as_float(mapping.get(key)) if isinstance(mapping, dict) else None
    if value is None:
        message = "%s '%s' is missing or is not a finite number." % (label, key)
        if missing == FAIL:
            f.fail(rule, message)
        elif missing == WARN:
            f.warn(rule, message)
        return None
    if strictly_positive and value <= 0.0:
        f.fail(rule, "%s '%s' must be > 0; got %s." % (label, key, _fmt(value)))
        return None
    if minimum is not None and value < minimum - EPS:
        f.fail(rule, "%s '%s' must be >= %s; got %s." % (label, key, _fmt(minimum), _fmt(value)))
        return None
    return value


def _boolean(
    mapping: dict[str, Any] | None,
    key: str,
    label: str,
    rule: str,
    f: _Findings,
    *,
    missing: str = FAIL,
) -> bool | None:
    value = mapping.get(key) if isinstance(mapping, dict) else None
    if not isinstance(value, bool):
        message = "%s '%s' must be an explicit JSON boolean (true/false)." % (label, key)
        if missing == FAIL:
            f.fail(rule, message)
        elif missing == WARN:
            f.warn(rule, message)
        return None
    return value


def _choice(
    mapping: dict[str, Any] | None,
    key: str,
    allowed: tuple,
    label: str,
    rule: str,
    f: _Findings,
    *,
    missing: str = FAIL,
) -> str | None:
    value = mapping.get(key) if isinstance(mapping, dict) else None
    if not isinstance(value, str) or not value.strip():
        message = "%s '%s' is missing or empty; expected one of %s." % (label, key, sorted(allowed))
        if missing == FAIL:
            f.fail(rule, message)
        elif missing == WARN:
            f.warn(rule, message)
        return None
    value = value.strip().lower()
    if value not in allowed:
        f.fail(rule, "%s '%s' has unsupported value '%s'; expected one of %s." % (label, key, value, sorted(allowed)))
        return None
    return value


def _section(spec: dict[str, Any], key: str, rule: str, f: _Findings, *, array: bool = False) -> Any:
    value = spec.get(key)
    expected = list if array else dict
    if not isinstance(value, expected):
        f.fail(rule, "Top-level '%s' must be a JSON %s." % (key, "array" if array else "object"))
        return None
    return value


def _round(value: float | None, digits: int = 4) -> float | None:
    return None if value is None else round(value, digits)


def _band(value: float, pass_min: float, pass_max: float, fail_min: float, fail_max: float) -> str:
    """Two-sided band: PASS inside [pass_min, pass_max], FAIL beyond the hard lines, WARN between."""
    if value < fail_min - EPS or value > fail_max + EPS:
        return FAIL
    if value < pass_min - EPS or value > pass_max + EPS:
        return WARN
    return PASS


def _band_min(value: float, pass_min: float, fail_min: float) -> str:
    """One-sided minimum: PASS >= pass_min, FAIL < fail_min, WARN between."""
    if value < fail_min - EPS:
        return FAIL
    return WARN if value < pass_min - EPS else PASS


def _band_max(value: float, pass_max: float, fail_max: float) -> str:
    """One-sided maximum: PASS <= pass_max, FAIL > fail_max, WARN between."""
    if value > fail_max + EPS:
        return FAIL
    return WARN if value > pass_max + EPS else PASS


# ---------------------------------------------------------------------------
# Seals: ENV-SEAL-01 / 02 / 03 and the seal-material part of ENV-MAT-04
# ---------------------------------------------------------------------------


def _check_seal(seal: Any, index: int, f: _Findings) -> dict[str, Any]:
    tag = "seals[%d]" % index
    if not isinstance(seal, dict):
        f.fail("ENV-SEAL-01", "%s must be a JSON object." % tag)
        return {"index": index, "name": None, "status": FAIL}
    f.evaluated.update({"ENV-SEAL-01", "ENV-SEAL-02", "ENV-SEAL-03", "ENV-MAT-04"})
    raw_name = seal.get("name")
    name = raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else None
    if name is None:
        f.warn("ENV-SEAL-01", "%s has no 'name'; report labels use the array index." % tag)
    label = "%s '%s'" % (tag, name) if name else tag
    failures_before, warnings_before = len(f.failures), len(f.warnings)

    cord = _number(seal, "cord_dia_mm", label, "ENV-SEAL-01", f, strictly_positive=True)
    depth = _number(seal, "groove_depth_mm", label, "ENV-SEAL-01", f, minimum=0.0)
    width = _number(seal, "groove_width_mm", label, "ENV-SEAL-02", f, strictly_positive=True)
    bolt = _number(seal, "bolt_spacing_mm", label, "ENV-SEAL-03", f, strictly_positive=True)
    wall = _number(seal, "flange_wall_mm", label, "ENV-SEAL-03", f, strictly_positive=True)
    material = _choice(seal, "seal_material", SEAL_MATERIALS, label, "ENV-MAT-04", f)

    compression = fill = cord_area = groove_area = None
    # ENV-SEAL-01: static compression.
    if cord is not None and depth is not None:
        compression = (cord - depth) / cord * 100.0
        status = _band(compression, COMPRESSION_PASS_MIN_PCT, COMPRESSION_PASS_MAX_PCT,
                       COMPRESSION_HARD_FAIL_LOW_PCT, COMPRESSION_HARD_FAIL_HIGH_PCT)
        message = ("%s O-ring compression = %s %% (cord %s mm, groove depth %s mm); "
                   "PASS band %s-%s %%." % (label, _fmt(compression), _fmt(cord), _fmt(depth),
                                            _fmt(COMPRESSION_PASS_MIN_PCT), _fmt(COMPRESSION_PASS_MAX_PCT)))
        if status == FAIL:
            reason = "leaks / no sealing contact" if compression < COMPRESSION_HARD_FAIL_LOW_PCT else "crushes the cord and the screws cannot lock"
            if compression <= 0.0:
                reason = "groove deeper than the cord: no compression at all"
            f.add("ENV-SEAL-01", FAIL, message + " Hard FAIL: " + reason + ".")
        elif status == WARN:
            f.add("ENV-SEAL-01", WARN, message + " Outside the recommended band.")
        else:
            f.add("ENV-SEAL-01", PASS, message)

    # ENV-SEAL-02: groove fill ratio.
    if cord is not None and depth is not None and width is not None:
        cord_area = math.pi * (cord / 2.0) ** 2
        groove_area = width * depth
        fill = cord_area / groove_area * 100.0 if groove_area > 0.0 else None
    if fill is not None:
        status = _band(fill, FILL_PASS_MIN_PCT, FILL_PASS_MAX_PCT, FILL_WARN_LOW_PCT, FILL_HARD_FAIL_PCT)
        message = ("%s groove fill = %s %% (cord section %s mm2, groove %s mm2); "
                   "PASS band %s-%s %%." % (label, _fmt(fill), _fmt(cord_area), _fmt(groove_area),
                                            _fmt(FILL_PASS_MIN_PCT), _fmt(FILL_PASS_MAX_PCT)))
        if status == FAIL:
            reason = ("no room for thermal swelling -> splits the shell" if fill > FILL_HARD_FAIL_PCT
                      else "cord is loose in the groove and may roll / fall out")
            f.add("ENV-SEAL-02", FAIL, message + " Hard FAIL: " + reason + ".")
        elif status == WARN:
            f.add("ENV-SEAL-02", WARN, message + " Outside the recommended band.")
        else:
            f.add("ENV-SEAL-02", PASS, message)
    elif depth is not None and width is not None and depth * width <= 0.0:
        f.fail("ENV-SEAL-02", "%s groove cross-section must be > 0 (depth %s x width %s mm2)." % (label, _fmt(depth), _fmt(width)))

    # ENV-SEAL-03: screw spacing and flange wall.
    if bolt is not None:
        status = _band_max(bolt, BOLT_SPACING_PASS_MM, BOLT_SPACING_HARD_FAIL_MM)
        message = "%s bolt spacing = %s mm (limit %s mm)." % (label, _fmt(bolt), _fmt(BOLT_SPACING_PASS_MM))
        if status == FAIL:
            f.add("ENV-SEAL-03", FAIL, message + " Hard FAIL: flange bows between screws and leaks (> %s mm)." % _fmt(BOLT_SPACING_HARD_FAIL_MM))
        elif status == WARN:
            f.add("ENV-SEAL-03", WARN, message + " Above the recommended spacing.")
        else:
            f.add("ENV-SEAL-03", PASS, message)
    if wall is not None:
        status = _band_min(wall, FLANGE_WALL_PASS_MM, FLANGE_WALL_HARD_FAIL_MM)
        message = "%s flange wall = %s mm (minimum %s mm)." % (label, _fmt(wall), _fmt(FLANGE_WALL_PASS_MM))
        if status == FAIL:
            f.add("ENV-SEAL-03", FAIL, message + " Hard FAIL: flange deforms under screw torque (< %s mm)." % _fmt(FLANGE_WALL_HARD_FAIL_MM))
        elif status == WARN:
            f.add("ENV-SEAL-03", WARN, message + " Below the recommended thickness.")
        else:
            f.add("ENV-SEAL-03", PASS, message)

    return {
        "index": index,
        "name": name,
        "cord_dia_mm": cord,
        "groove_depth_mm": depth,
        "groove_width_mm": width,
        "seal_material": material,
        "compression_pct": _round(compression),
        "fill_pct": _round(fill),
        "bolt_spacing_mm": bolt,
        "flange_wall_mm": wall,
        "status": (FAIL if len(f.failures) > failures_before
                   else WARN if len(f.warnings) > warnings_before else PASS),
    }


# ---------------------------------------------------------------------------
# Enclosure: ENV-SEAL-04 / 05, ENV-DRIP-03 / 04 (clearance) and ENV-MAT-01..04
# ---------------------------------------------------------------------------


def _check_enclosure(
    enclosure: dict[str, Any] | None,
    f: _Findings,
    has_solar_panel: bool | None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "enclosure_material": None, "t_hdt_c": None, "hdt_margin_c": None,
        "cable_clamp_margin_mm": None,
    }
    if enclosure is None:
        return out  # rules stay in rules_not_evaluated: nothing was checked
    f.evaluated.update({"ENV-SEAL-04", "ENV-SEAL-05", "ENV-DRIP-03", "ENV-DRIP-04",
                        "ENV-MAT-01", "ENV-MAT-02", "ENV-MAT-03", "ENV-MAT-04"})
    label = "enclosure"

    # ENV-SEAL-05: breather vent above 100 cm3.
    volume = _number(enclosure, "enclosure_volume_cm3", label, "ENV-SEAL-05", f, strictly_positive=True)
    breather = _boolean(enclosure, "breather_vent_present", label, "ENV-SEAL-05", f)
    if volume is not None and breather is not None:
        required = volume >= BREATHER_REQUIRED_ABOVE_CM3 - EPS
        out["breather_vent_required"] = required
        if required and breather is not True:
            f.fail("ENV-SEAL-05", "%s volume %s cm3 >= %s cm3 but breather_vent_present is false; "
                                  "day/night pressure cycling sucks moisture through the seal (needs an ePTFE vent)."
                   % (label, _fmt(volume), _fmt(BREATHER_REQUIRED_ABOVE_CM3)))
        elif required:
            f.add("ENV-SEAL-05", PASS, "%s volume %s cm3 >= %s cm3 with an ePTFE breather vent." % (label, _fmt(volume), _fmt(BREATHER_REQUIRED_ABOVE_CM3)))
        else:
            f.add("ENV-SEAL-05", PASS, "%s volume %s cm3 < %s cm3: breather vent not mandatory (declared %s)."
                                    % (label, _fmt(volume), _fmt(BREATHER_REQUIRED_ABOVE_CM3), breather))

    # ENV-SEAL-04: gland clamping range and round jacket.
    gland = _boolean(enclosure, "cable_gland_present", label, "ENV-SEAL-04", f)
    cable_od = _number(enclosure, "cable_od_mm", label, "ENV-SEAL-04", f, strictly_positive=True)
    gland_min = _number(enclosure, "gland_min_od_mm", label, "ENV-SEAL-04", f, strictly_positive=True)
    gland_max = _number(enclosure, "gland_max_od_mm", label, "ENV-SEAL-04", f, strictly_positive=True)
    round_jacket = _boolean(enclosure, "round_jacket_cable", label, "ENV-SEAL-04", f)
    if gland is not True:
        f.fail("ENV-SEAL-04", "%s cable_gland_present is not true; every external cable must pass through a "
                              "waterproof gland (or a potted entry declared as such)." % label)
    if gland_min is not None and gland_max is not None and gland_min > gland_max + EPS:
        f.fail("ENV-SEAL-04", "%s gland range is inverted: min %s mm > max %s mm." % (label, _fmt(gland_min), _fmt(gland_max)))
    elif cable_od is not None and gland_min is not None and gland_max is not None:
        margin = min(cable_od - gland_min, gland_max - cable_od)
        out["cable_clamp_margin_mm"] = _round(margin)
        if cable_od < gland_min - EPS or cable_od > gland_max + EPS:
            f.fail("ENV-SEAL-04", "%s cable OD %s mm is outside the gland clamping range %s-%s mm; "
                                  "the seal cannot clamp." % (label, _fmt(cable_od), _fmt(gland_min), _fmt(gland_max)))
        else:
            f.add("ENV-SEAL-04", PASS, "%s cable OD %s mm inside gland range %s-%s mm (clamp margin %s mm)."
                                      % (label, _fmt(cable_od), _fmt(gland_min), _fmt(gland_max), _fmt(margin)))
    if round_jacket is not True:
        f.fail("ENV-SEAL-04", "%s round_jacket_cable is not true; flat ribbon / loose wires cannot be sealed by a gland." % label)

    # ENV-DRIP-03: entry orientation and drip loop.
    orientation = _choice(enclosure, "cable_entry_orientation", CABLE_ENTRY_OK + ("top",), label, "ENV-DRIP-03", f)
    if orientation == "top":
        f.fail("ENV-DRIP-03", "%s cable_entry_orientation is 'top'; water runs down the cable into the box. Use 'bottom' or 'side_downward'." % label)
    elif orientation is not None:
        f.add("ENV-DRIP-03", PASS, "%s cable_entry_orientation = '%s'." % (label, orientation))
    loop = _boolean(enclosure, "drip_loop_declared", label, "ENV-DRIP-03", f)
    drop = _number(enclosure, "drip_loop_drop_mm", label, "ENV-DRIP-03", f, minimum=0.0)
    if loop is not True:
        f.fail("ENV-DRIP-03", "%s drip_loop_declared is not true; a downward drip loop before the entry is mandatory." % label)
    if drop is not None:
        if drop < DRIP_LOOP_DROP_MIN_MM - EPS:
            f.fail("ENV-DRIP-03", "%s drip_loop_drop_mm = %s < %s mm." % (label, _fmt(drop), _fmt(DRIP_LOOP_DROP_MIN_MM)))
        else:
            f.add("ENV-DRIP-03", PASS, "%s drip loop drop %s mm >= %s mm." % (label, _fmt(drop), _fmt(DRIP_LOOP_DROP_MIN_MM)))

    # ENV-DRIP-04 (clearance part).
    clearance = _number(enclosure, "ground_clearance_mm", label, "ENV-DRIP-04", f, minimum=0.0)
    if clearance is not None:
        status = _band_min(clearance, GROUND_CLEARANCE_PASS_MM, GROUND_CLEARANCE_HARD_FAIL_MM)
        message = "%s ground clearance = %s mm." % (label, _fmt(clearance))
        if status == FAIL:
            f.add("ENV-DRIP-04", FAIL, message + " Hard FAIL: splashes and standing water enter (< %s mm)." % _fmt(GROUND_CLEARANCE_HARD_FAIL_MM))
        elif status == WARN:
            f.add("ENV-DRIP-04", WARN, message + " Below the recommended %s mm splash clearance." % _fmt(GROUND_CLEARANCE_PASS_MM))
        else:
            f.add("ENV-DRIP-04", PASS, message)
    if has_solar_panel is False:
        f.add("ENV-DRIP-04", PASS, "%s no solar panel declared; solar tilt not applicable." % label)

    # ENV-MAT-01 / ENV-MAT-02: material and HDT margin.
    material = _choice(enclosure, "enclosure_material", OUTDOOR_MATERIALS + ("pla",), label, "ENV-MAT-01", f)
    if material == "pla":
        material = None
        f.fail("ENV-MAT-01", "%s enclosure_material is 'pla'; PLA softens and UV-degrades outdoors. Use asa / petg / pc / abs_uv / aluminum." % label)
    elif material is not None:
        f.add("ENV-MAT-01", PASS, "%s enclosure_material = '%s' is outdoor rated." % (label, material))
    out["enclosure_material"] = material

    tone = enclosure.get("enclosure_color_tone")
    if tone is not None and not (isinstance(tone, str) and tone.strip().lower() in COLOR_TONES):
        tone = None
        f.fail("ENV-MAT-02", "%s optional 'enclosure_color_tone' must be one of %s." % (label, sorted(COLOR_TONES)))
    elif isinstance(tone, str):
        tone = tone.strip().lower()
    t_hdt = HDT_C.get(material) if material else None
    exposed = _number(enclosure, "solar_exposed_max_c", label, "ENV-MAT-02", f)
    mitigated = _boolean(enclosure, "dark_color_solar_heating_mitigated", label, "ENV-MAT-02", f)
    if t_hdt is None:
        f.fail("ENV-MAT-02", "%s T_hdt is unknown for enclosure_material %r; cannot verify the HDT margin." % (label, enclosure.get("enclosure_material")))
    elif exposed is not None:
        margin = t_hdt - exposed
        out["t_hdt_c"] = t_hdt
        out["hdt_margin_c"] = _round(margin)
        status = _band_min(margin, HDT_MARGIN_PASS_C, HDT_MARGIN_HARD_FAIL_C)
        message = "%s solar-exposed shell %s C vs T_hdt %s C: margin %s C." % (label, _fmt(exposed), _fmt(t_hdt), _fmt(margin))
        if status == FAIL:
            f.add("ENV-MAT-02", FAIL, message + " Hard FAIL: below the %s C margin." % _fmt(HDT_MARGIN_HARD_FAIL_C))
        elif status == WARN:
            f.add("ENV-MAT-02", WARN, message + " Below the recommended %s C margin." % _fmt(HDT_MARGIN_PASS_C))
        else:
            f.add("ENV-MAT-02", PASS, message)
    if tone != "light":
        if mitigated is not True:
            f.fail("ENV-MAT-02", "%s dark_color_solar_heating_mitigated is not true; a dark shell needs a sun shield / "
                                  "ventilation or a 'enclosure_color_tone' = 'light' declaration." % label)
        else:
            f.add("ENV-MAT-02", PASS, "%s solar heating mitigation declared." % label)

    # ENV-MAT-03: fasteners and galvanic isolation.
    fastener = _choice(enclosure, "fastener_material", FASTENER_MATERIALS + ("carbon_steel",), label, "ENV-MAT-03", f)
    if fastener == "carbon_steel":
        f.fail("ENV-MAT-03", "%s fastener_material is 'carbon_steel'; outdoor screws rust and seize. Use ss304 / ss316 / nylon." % label)
    elif fastener is not None:
        f.add("ENV-MAT-03", PASS, "%s fastener_material = '%s'." % (label, fastener))
    isolation = _boolean(enclosure, "galvanic_isolation_declared", label, "ENV-MAT-03", f)
    if isolation is not True:
        f.fail("ENV-MAT-03", "%s galvanic_isolation_declared is not true; dissimilar metals need insulating washers / nylon spacers." % label)
    else:
        f.add("ENV-MAT-03", PASS, "%s galvanic isolation declared." % label)

    # ENV-MAT-04 (cable part).
    uv = _boolean(enclosure, "cable_uv_rated", label, "ENV-MAT-04", f)
    if uv is not True:
        f.fail("ENV-MAT-04", "%s cable_uv_rated is not true; indoor insulation powders and cracks in sunlight." % label)
    else:
        f.add("ENV-MAT-04", PASS, "%s cable is UV rated." % label)

    out["enclosure_volume_cm3"] = volume
    out["ground_clearance_mm"] = clearance
    out["cable_od_mm"] = cable_od
    out["fastener_material"] = fastener
    return out


# ---------------------------------------------------------------------------
# Weather shield: ENV-DRIP-01 / 02 / 05
# ---------------------------------------------------------------------------


def _check_weather_shield(shield: dict[str, Any] | None, f: _Findings) -> dict[str, Any]:
    out: dict[str, Any] = {"louver_angle_deg": None, "louver_overlap_mm": None, "drain_hole_dia_mm": None}
    if shield is None:
        return out  # rules stay in rules_not_evaluated: nothing was checked
    f.evaluated.update({"ENV-DRIP-01", "ENV-DRIP-02", "ENV-DRIP-05"})
    label = "weather_shield"

    # ENV-DRIP-01: louver angle and overlap.
    angle = _number(shield, "louver_angle_deg", label, "ENV-DRIP-01", f, minimum=0.0)
    overlap = _number(shield, "louver_overlap_mm", label, "ENV-DRIP-01", f)
    if angle is not None:
        out["louver_angle_deg"] = angle
        if angle < LOUVER_ANGLE_HARD_FAIL_LOW_DEG - EPS:
            f.fail("ENV-DRIP-01", "%s louver_angle_deg = %s < %s; wind-driven rain pours straight in."
                                  % (label, _fmt(angle), _fmt(LOUVER_ANGLE_HARD_FAIL_LOW_DEG)))
        elif angle < LOUVER_ANGLE_PASS_MIN_DEG - EPS:
            f.warn("ENV-DRIP-01", "%s louver_angle_deg = %s is below the recommended %s-%s band."
                                  % (label, _fmt(angle), _fmt(LOUVER_ANGLE_PASS_MIN_DEG), _fmt(LOUVER_ANGLE_PASS_MAX_DEG)))
        elif angle > LOUVER_ANGLE_WARN_HIGH_DEG + EPS:
            f.warn("ENV-DRIP-01", "%s louver_angle_deg = %s is steeper than %s; sky becomes visible between blades."
                                  % (label, _fmt(angle), _fmt(LOUVER_ANGLE_WARN_HIGH_DEG)))
        elif angle > LOUVER_ANGLE_PASS_MAX_DEG + EPS:
            f.warn("ENV-DRIP-01", "%s louver_angle_deg = %s is above the recommended %s-%s band."
                                  % (label, _fmt(angle), _fmt(LOUVER_ANGLE_PASS_MIN_DEG), _fmt(LOUVER_ANGLE_PASS_MAX_DEG)))
        else:
            f.add("ENV-DRIP-01", PASS, "%s louver_angle_deg = %s." % (label, _fmt(angle)))
    if overlap is not None:
        out["louver_overlap_mm"] = overlap
        if overlap < LOUVER_OVERLAP_HARD_FAIL_MM - EPS:
            f.fail("ENV-DRIP-01", "%s louver_overlap_mm = %s < %s; open sky line through the blades." % (label, _fmt(overlap), _fmt(LOUVER_OVERLAP_HARD_FAIL_MM)))
        elif overlap < LOUVER_OVERLAP_PASS_MM - EPS:
            f.warn("ENV-DRIP-01", "%s louver_overlap_mm = %s is below the recommended %s mm." % (label, _fmt(overlap), _fmt(LOUVER_OVERLAP_PASS_MM)))
        else:
            f.add("ENV-DRIP-01", PASS, "%s louver_overlap_mm = %s >= %s mm." % (label, _fmt(overlap), _fmt(LOUVER_OVERLAP_PASS_MM)))

    # ENV-DRIP-02: drain hole + insect mesh.
    drain = _boolean(shield, "drain_hole_present", label, "ENV-DRIP-02", f)
    dia = _number(shield, "drain_hole_dia_mm", label, "ENV-DRIP-02", f, missing=FAIL if drain is True else WARN)
    mesh = _boolean(shield, "insect_mesh_declared", label, "ENV-DRIP-02", f)
    if drain is not True:
        f.fail("ENV-DRIP-02", "%s drain_hole_present is not true; condensation collects at the lowest point." % label)
    if dia is not None:
        out["drain_hole_dia_mm"] = dia
        if dia < DRAIN_HOLE_HARD_FAIL_MM - EPS:
            f.fail("ENV-DRIP-02", "%s drain_hole_dia_mm = %s < %s; surface tension blocks the drip." % (label, _fmt(dia), _fmt(DRAIN_HOLE_HARD_FAIL_MM)))
        elif dia < DRAIN_HOLE_PASS_MIN_MM - EPS:
            f.warn("ENV-DRIP-02", "%s drain_hole_dia_mm = %s is below the recommended %s-%s mm." % (label, _fmt(dia), _fmt(DRAIN_HOLE_PASS_MIN_MM), _fmt(DRAIN_HOLE_PASS_MAX_MM)))
        elif dia > DRAIN_HOLE_PASS_MAX_MM + EPS:
            f.warn("ENV-DRIP-02", "%s drain_hole_dia_mm = %s is above the recommended %s-%s mm (insects / debris)." % (label, _fmt(dia), _fmt(DRAIN_HOLE_PASS_MIN_MM), _fmt(DRAIN_HOLE_PASS_MAX_MM)))
        elif drain is True:
            f.add("ENV-DRIP-02", PASS, "%s drain hole %s mm." % (label, _fmt(dia)))
    if mesh is not True:
        f.fail("ENV-DRIP-02", "%s insect_mesh_declared is not true; drain and louver openings need insect mesh." % label)

    # ENV-DRIP-05: radiation shield + conformal coating.
    sensor_shielded = _boolean(shield, "sensor_in_radiation_shield", label, "ENV-DRIP-05", f)
    coated = _boolean(shield, "conformal_coating_or_potting", label, "ENV-DRIP-05", f)
    if sensor_shielded is not True:
        f.fail("ENV-DRIP-05", "%s sensor_in_radiation_shield is not true; sun-loaded readings run hot and dry." % label)
    else:
        f.add("ENV-DRIP-05", PASS, "%s temperature/humidity sensor sits in the radiation shield." % label)
    if coated is not True:
        f.fail("ENV-DRIP-05", "%s conformal_coating_or_potting is not true; outdoor PCBs need conformal coating or potting." % label)
    else:
        f.add("ENV-DRIP-05", PASS, "%s PCB conformal coating / potting declared." % label)
    return out


# ---------------------------------------------------------------------------
# Solar power: ENV-DRIP-04 (tilt) and ENV-MAT-05
# ---------------------------------------------------------------------------


def _check_solar_power(solar: dict[str, Any] | None, f: _Findings) -> dict[str, Any]:
    out: dict[str, Any] = {"has_solar_panel": None, "has_battery": None, "solar_tilt_deg": None}
    if solar is None:
        return None  # rules stay in rules_not_evaluated: nothing was checked
    f.evaluated.update({"ENV-DRIP-04", "ENV-MAT-05"})
    label = "solar_power"
    # 'has_solar_panel' and 'has_battery' decide whether the other fields apply, so
    # they are mandatory booleans for every spec.
    panel = _boolean(solar, "has_solar_panel", label, "ENV-DRIP-04", f)
    battery = _boolean(solar, "has_battery", label, "ENV-MAT-05", f)
    out["has_solar_panel"] = panel
    out["has_battery"] = battery

    # ENV-DRIP-04 (tilt part) - only when a panel is present.
    if panel is True:
        tilt = _number(solar, "solar_tilt_deg", label, "ENV-DRIP-04", f, minimum=0.0)
        out["solar_tilt_deg"] = tilt
        if tilt is not None:
            if tilt < SOLAR_TILT_HARD_FAIL_DEG - EPS:
                f.fail("ENV-DRIP-04", "%s solar_tilt_deg = %s < %s; dust and standing water stay on the glass." % (label, _fmt(tilt), _fmt(SOLAR_TILT_HARD_FAIL_DEG)))
            elif tilt < SOLAR_TILT_PASS_DEG - EPS:
                f.warn("ENV-DRIP-04", "%s solar_tilt_deg = %s is below the recommended %s deg." % (label, _fmt(tilt), _fmt(SOLAR_TILT_PASS_DEG)))
            else:
                f.add("ENV-DRIP-04", PASS, "%s solar_tilt_deg = %s >= %s." % (label, _fmt(tilt), _fmt(SOLAR_TILT_PASS_DEG)))
    elif panel is False:
        f.add("ENV-DRIP-04", PASS, "%s has_solar_panel = false; solar tilt not applicable." % label)

    # ENV-MAT-05 - only for the solar + Li-battery combination.
    if panel is True and battery is True:
        reverse = _boolean(solar, "reverse_current_blocking", label, "ENV-MAT-05", f)
        temp_prot = _boolean(solar, "temp_charge_protection_declared", label, "ENV-MAT-05", f)
        out["reverse_current_blocking"] = reverse
        out["temp_charge_protection_declared"] = temp_prot
        if reverse is not True:
            f.fail("ENV-MAT-05", "%s reverse_current_blocking is not true; the panel drains the battery every night." % label)
        if temp_prot is not True:
            f.fail("ENV-MAT-05", "%s temp_charge_protection_declared is not true; Li-ion must not charge below 0 C or above 45 C." % label)
        if reverse is True and temp_prot is True:
            f.add("ENV-MAT-05", PASS, "%s reverse-current blocking and temperature charge protection declared." % label)
    elif panel is not None and battery is not None:
        f.add("ENV-MAT-05", PASS, "%s solar + Li-battery combination not present (panel %s, battery %s); charge protections not applicable." % (label, panel, battery))
    return out


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def check_outdoor_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """Evaluate an outdoor-weatherproof specification and return the standard JSON report."""
    f = _Findings()
    metrics: dict[str, Any] = {
        "domain_id": "outdoor-weatherproof",
        "thresholds": {
            "compression_pass_pct": [COMPRESSION_PASS_MIN_PCT, COMPRESSION_PASS_MAX_PCT],
            "compression_hard_fail_pct": [COMPRESSION_HARD_FAIL_LOW_PCT, COMPRESSION_HARD_FAIL_HIGH_PCT],
            "fill_pass_pct": [FILL_PASS_MIN_PCT, FILL_PASS_MAX_PCT],
            "fill_hard_fail_pct": FILL_HARD_FAIL_PCT,
            "bolt_spacing_pass_mm": BOLT_SPACING_PASS_MM,
            "bolt_spacing_hard_fail_mm": BOLT_SPACING_HARD_FAIL_MM,
            "flange_wall_pass_mm": FLANGE_WALL_PASS_MM,
            "flange_wall_hard_fail_mm": FLANGE_WALL_HARD_FAIL_MM,
            "breather_required_above_cm3": BREATHER_REQUIRED_ABOVE_CM3,
            "louver_angle_pass_deg": [LOUVER_ANGLE_PASS_MIN_DEG, LOUVER_ANGLE_PASS_MAX_DEG],
            "louver_overlap_pass_mm": LOUVER_OVERLAP_PASS_MM,
            "drain_hole_pass_mm": [DRAIN_HOLE_PASS_MIN_MM, DRAIN_HOLE_PASS_MAX_MM],
            "cable_entry_ok": list(CABLE_ENTRY_OK),
            "drip_loop_drop_min_mm": DRIP_LOOP_DROP_MIN_MM,
            "ground_clearance_pass_mm": GROUND_CLEARANCE_PASS_MM,
            "ground_clearance_hard_fail_mm": GROUND_CLEARANCE_HARD_FAIL_MM,
            "solar_tilt_pass_deg": SOLAR_TILT_PASS_DEG,
            "solar_tilt_hard_fail_deg": SOLAR_TILT_HARD_FAIL_DEG,
            "hdt_c": dict(HDT_C),
            "hdt_margin_pass_c": HDT_MARGIN_PASS_C,
            "hdt_margin_hard_fail_c": HDT_MARGIN_HARD_FAIL_C,
            "outdoor_materials": list(OUTDOOR_MATERIALS),
            "fastener_materials": list(FASTENER_MATERIALS),
            "seal_materials": list(SEAL_MATERIALS),
        }
    }
    if not isinstance(spec, dict):
        f.fail("ENV-SEAL-01", "Outdoor specification root must be a JSON object.")
        return _report(f, metrics)

    seals = _section(spec, "seals", "ENV-SEAL-01", f, array=True)
    if seals is not None and not seals:
        f.fail("ENV-SEAL-01", "seals is empty; there is no O-ring / gasket to verify.")
        f.fail("ENV-MAT-04", "seals is empty; there is no seal material to verify.")
        seals = None
    solar_raw = _section(spec, "solar_power", "ENV-DRIP-04", f)
    solar = solar_raw if isinstance(solar_raw, dict) else None
    enclosure_raw = _section(spec, "enclosure", "ENV-SEAL-04", f)
    enclosure = enclosure_raw if isinstance(enclosure_raw, dict) else None
    shield_raw = _section(spec, "weather_shield", "ENV-DRIP-01", f)
    shield = shield_raw if isinstance(shield_raw, dict) else None

    solar_report = _check_solar_power(solar, f)
    panel = solar_report.get("has_solar_panel") if solar_report else None
    seal_reports = [_check_seal(seal, index, f) for index, seal in enumerate(seals or [])]
    enclosure_report = _check_enclosure(enclosure, f, panel)
    shield_report = _check_weather_shield(shield, f)

    metrics.update(
        {
            "seals": seal_reports,
            "enclosure": enclosure_report,
            "weather_shield": shield_report,
            "solar_power": solar_report,
            "rule_status": {rule: f.rule_status[rule] for rule in RULE_IDS if rule in f.rule_status},
            "rules_evaluated": sorted(f.evaluated),
            "rules_not_evaluated": sorted(set(RULE_IDS) - f.evaluated),
        }
    )
    return _report(f, metrics)


def _report(f: _Findings, metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": FAIL if f.failures else (WARN if f.warnings else PASS),
        "failure_count": len(f.failures),
        "warning_count": len(f.warnings),
        "failures": list(f.failures),
        "warnings": list(f.warnings),
        "metrics": metrics,
    }


# Friendly aliases for repository callers and third-party gate runners.
run_outdoor_gate = check_outdoor_spec
evaluate_spec = check_outdoor_spec


def _input_error_report(message: str) -> dict[str, Any]:
    return {
        "status": FAIL,
        "failure_count": 1,
        "warning_count": 0,
        "failures": ["ENV-SEAL-01 [FAIL] [E1_datasheet]: " + message],
        "warnings": [],
        "metrics": {},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-dependency outdoor weatherproof gate (O-ring seals, cable glands, louvers, materials, solar)")
    parser.add_argument("spec", type=Path, help="Path to outdoor-spec.json")
    parser.add_argument("--out", type=Path, default=None, help="Also write the standard JSON report to this path")
    args = parser.parse_args(argv)

    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        report = _input_error_report("Cannot read/parse outdoor specification '%s': %s" % (args.spec, exc))
    else:
        report = check_outdoor_spec(spec)

    if args.out is not None:
        try:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError as exc:
            report = _input_error_report("Cannot write report '%s': %s" % (args.out, exc))

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["failure_count"] else 0


if __name__ == "__main__":
    sys.exit(main())
