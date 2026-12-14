#!/usr/bin/env python3
"""Zero-dependency desktop CNC milling + workholding fixture gate (cnc-milling-fixture, Wave 3-3).

Public rule mapping (15 rules, shared with knowledge/domains/cnc-milling-fixture):
  CNC-TOOL-01  Minimum internal corner radius vs. tool radius (with relief WARN band)
  CNC-TOOL-02  Minimum slot width vs. tool diameter
  CNC-TOOL-03  Pocket depth vs. flute length and depth-to-diameter ratio
  CNC-TOOL-04  Thin wall / thin floor limits per material family
  CNC-TOOL-05  Step-down (DOC) and stepover ratio limits per material family
  CNC-DOG-01   Rectangular mating pocket must declare dogbone / T-bone / chamfer relief
  CNC-DOG-02   Remaining wall next to the corner relief
  CNC-DOG-03   No undercut on 3-axis; flip setups need >= 2 asymmetric datum pins
  CNC-DOG-04   Clearance-hole delta, dowel-pin fit declaration, blind-tap relief
  CNC-DOG-05   Edge deburr and datum-edge flatness declarations
  CNC-FIX-01   Clamp XY clearance and safe Z above clamps
  CNC-FIX-02   Spoilboard and through-cut overtravel
  CNC-FIX-03   Workholding method declared; tab sizing when using tabs
  CNC-FIX-04   Stock clamping margin and clamp-point count
  CNC-FIX-05   WCS origin, Z touch-off and fixture-plate dowel pins

Usage:
    python3 cnc_gate.py <cnc-spec.json> [--out report.json]

All lengths are millimetres. Missing or malformed safety-critical inputs produce
explicit FAIL findings; nothing is silently passed. Exit code 1 on FAIL, 0 otherwise.
Python 3.9+ standard library only.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


RULE_IDS: tuple = (
    "CNC-TOOL-01", "CNC-TOOL-02", "CNC-TOOL-03", "CNC-TOOL-04", "CNC-TOOL-05",
    "CNC-DOG-01", "CNC-DOG-02", "CNC-DOG-03", "CNC-DOG-04", "CNC-DOG-05",
    "CNC-FIX-01", "CNC-FIX-02", "CNC-FIX-03", "CNC-FIX-04", "CNC-FIX-05",
)
INPUT_RULE_ID = "CNC-INPUT"

MATERIALS = ("aluminum_6061", "hardwood", "pom", "acrylic")
METAL_MATERIALS = ("aluminum_6061",)
RELIEF_TYPES = ("dogbone", "t_bone", "mating_part_chamfer")
WORKHOLDING_METHODS = ("tabs", "tape_and_ca", "fixture_bolts", "vise", "vacuum")

# CNC-TOOL-01
CORNER_RADIUS_HARD_FACTOR = 0.5      # < 0.5 * D  -> physically impossible
CORNER_RADIUS_WARN_FACTOR = 0.55     # [0.5 D, 0.55 D) without relief -> WARN
CORNER_RADIUS_MARGIN_MM = 0.1        # recommended >= 0.5 D + 0.1

# CNC-TOOL-02
SLOT_HARD_FACTOR = 1.0               # < D -> tool cannot enter
SLOT_MIN_FACTOR = 1.05               # red line >= 1.05 D
SLOT_WARN_FACTOR = 1.15              # < 1.15 D -> WARN (leave finishing stock)

# CNC-TOOL-03
DEPTH_RATIO_WARN = 4.0
DEPTH_RATIO_FAIL = 5.0

# CNC-TOOL-04  (wall, floor) -> (fail_below, warn_below)
METAL_WALL = (1.0, 1.5)
METAL_FLOOR = (1.0, 1.5)
NONMETAL_WALL = (1.5, 2.5)
NONMETAL_FLOOR = (1.2, 2.0)

# CNC-TOOL-05
METAL_DOC_FACTOR = 0.35
METAL_DOC_CAP_MM = 1.0
METAL_DOC_FAIL_FACTOR = 0.6
NONMETAL_DOC_FACTOR = 0.6
NONMETAL_DOC_FAIL_FACTOR = 1.0
STEPOVER_MIN = 0.25
STEPOVER_MAX = 0.50
STEPOVER_FAIL = 0.70

# CNC-DOG-01 / 02
RELIEF_RADIUS_MARGIN_MM = 0.05
RELIEF_WALL_FAIL_MM = 1.2
RELIEF_WALL_MIN_MM = 2.0

# CNC-DOG-04
CLEARANCE_HOLE_FAIL_MM = 0.1
CLEARANCE_HOLE_MIN_MM = 0.2
CLEARANCE_HOLE_MAX_MM = 0.6
BLIND_TAP_FAIL_MM = 1.0
BLIND_TAP_MIN_MM = 2.0

# CNC-FIX-01
CLAMP_XY_FAIL_MM = 4.0
CLAMP_XY_MIN_MM = 8.0
SAFE_Z_MARGIN_MM = 5.0

# CNC-FIX-02
OVERTRAVEL_WARN_LOW_MM = 0.1
OVERTRAVEL_MIN_MM = 0.3
OVERTRAVEL_MAX_MM = 1.5
OVERTRAVEL_FAIL_MM = 3.0

# CNC-FIX-03
TAB_MIN_COUNT = 2
TAB_MIN_WIDTH_MM = 3.0
TAB_MIN_THICKNESS_MM = 1.0

# CNC-FIX-04
STOCK_MARGIN_MIN_MM = 5.0
STOCK_MARGIN_BOLTS_MIN_MM = 2.0
CLAMP_POINTS_MIN = 2
LONG_PART_LENGTH_MM = 120.0
LONG_PART_CLAMP_POINTS = 4

# CNC-FIX-05
FIXTURE_PLATE_MIN_PINS = 2

EVIDENCE_LEVEL = "E1_wiki_only"


# # --------------------------------------------------------------------------- #
# Finding collector
# --------------------------------------------------------------------------- #
class _Report:
    """Accumulates deterministic FAIL / WARN findings and derived metrics."""

    def __init__(self) -> None:
        self.failures: List[Dict[str, Any]] = []
        self.warnings: List[Dict[str, Any]] = []
        self.metrics: Dict[str, Any] = {}
        self.rule_checks: Dict[str, Dict[str, Any]] = {
            rule: {"status": "not_applicable", "failures": 0, "warnings": 0} for rule in RULE_IDS
        }
        self._input_errors = 0
        self._not_applicable = set()

    def mark_not_applicable(self, rule_id: str) -> None:
        """Record that a rule was evaluated and found irrelevant to this configuration (explicit, not a silent pass)."""
        self._not_applicable.add(rule_id)

    def _finding(self, rule_id: str, field: Optional[str], message: str,
                 value: Any, threshold: Any) -> Dict[str, Any]:
        return {
            "rule_id": rule_id,
            "field": field,
            "message": message,
            "value": value,
            "threshold": threshold,
            "evidence_level": EVIDENCE_LEVEL,
        }

    def fail(self, rule_id: str, field: Optional[str], message: str,
             value: Any = None, threshold: Any = None) -> None:
        self.failures.append(self._finding(rule_id, field, message, value, threshold))
        if rule_id in self.rule_checks:
            self.rule_checks[rule_id]["failures"] += 1
        elif rule_id == INPUT_RULE_ID:
            self._input_errors += 1

    def warn(self, rule_id: str, field: Optional[str], message: str,
             value: Any = None, threshold: Any = None) -> None:
        self.warnings.append(self._finding(rule_id, field, message, value, threshold))
        if rule_id in self.rule_checks:
            self.rule_checks[rule_id]["warnings"] += 1

    def as_dict(self) -> Dict[str, Any]:
        for rule, counts in self.rule_checks.items():
            if counts["failures"]:
                counts["status"] = "FAIL"
            elif counts["warnings"]:
                counts["status"] = "WARN"
            elif rule in self._not_applicable:
                counts["status"] = "NOT_APPLICABLE"
            else:
                counts["status"] = "PASS"
        status = "FAIL" if self.failures else ("WARN" if self.warnings else "PASS")
        metrics = dict(self.metrics)
        metrics.update(
            {
                "rules_total": len(RULE_IDS),
                "rules_passed": sum(1 for c in self.rule_checks.values() if c["status"] == "PASS"),
                "rules_warned": sum(1 for c in self.rule_checks.values() if c["status"] == "WARN"),
                "rules_failed": sum(1 for c in self.rule_checks.values() if c["status"] == "FAIL"),
                "rules_not_applicable": sum(1 for c in self.rule_checks.values() if c["status"] == "NOT_APPLICABLE"),
                "input_errors": self._input_errors,
            }
        )
        return {
            "status": status,
            "failure_count": len(self.failures),
            "warning_count": len(self.warnings),
            "failures": self.failures,
            "warnings": self.warnings,
            "metrics": metrics,
            "rule_checks": self.rule_checks,
        }


# --------------------------------------------------------------------------- #
# Typed field access (never silently defaults a missing safety field)
# --------------------------------------------------------------------------- #
def _num(spec: Dict[str, Any], section: str, key: str, rule: str, rep: _Report, required: bool = True) -> Optional[float]:
    data = spec.get(section)
    field = section + "." + key
    if not isinstance(data, dict) or key not in data:
        if required:
            rep.fail(rule, field, "missing required numeric input field (no silent pass)")
        else:
            rep.warn(rule, field, "optional field not declared (not required by the current configuration, but keep the spec explicit)")
        return None
    value = data[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        rep.fail(rule, field, "input must be a finite number", value, "number")
        return None
    value = float(value)
    if math.isnan(value) or math.isinf(value):
        rep.fail(rule, field, "input must be a finite number", value, "finite number")
        return None
    return value


def _flag(spec: Dict[str, Any], section: str, key: str, rule: str, rep: _Report, required: bool = True) -> Optional[bool]:
    data = spec.get(section)
    field = section + "." + key
    if not isinstance(data, dict) or key not in data:
        if required:
            rep.fail(rule, field, "missing required boolean declaration (no silent pass)")
        else:
            rep.warn(rule, field, "optional declaration not present (not required by the current configuration, but keep the spec explicit)")
        return None
    value = data[key]
    if not isinstance(value, bool):
        rep.fail(rule, field, "input must be a JSON boolean (true/false)", value, "boolean")
        return None
    return value


def _text(spec: Dict[str, Any], section: str, key: str, rule: str, rep: _Report) -> Optional[str]:
    data = spec.get(section)
    field = section + "." + key
    if not isinstance(data, dict) or key not in data:
        rep.fail(rule, field, "missing required text declaration (no silent pass)")
        return None
    value = data[key]
    if not isinstance(value, str):
        rep.fail(rule, field, "input must be a string", value, "string")
        return None
    return value


def _raw_int(spec: Dict[str, Any], section: str, key: str) -> int:
    """Best-effort integer read used only to decide applicability (missing fields are reported by the owning rule)."""
    data = spec.get(section)
    if not isinstance(data, dict):
        return 0
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return int(value)


def _run_rule(rule: str, func: Callable[[_Report], None], spec: Dict[str, Any], rep: _Report) -> None:
    counts = rep.rule_checks[rule]
    before_fail, before_warn = counts["failures"], counts["warnings"]
    rep.rule_checks[rule]["status"] = "PASS"  # evaluated; downgraded below if findings appear
    func(spec, rep)
    if counts["failures"] > before_fail:
        counts["status"] = "FAIL"
    elif counts["warnings"] > before_warn:
        counts["status"] = "WARN"


def _check_band(rep: _Report, rule: str, field: str, value: float, fail_below: float,
                warn_below: float, label: str) -> None:
    """value < fail_below -> FAIL; value < warn_below -> WARN."""
    if value < fail_below:
        rep.fail(rule, field, label + " below hard limit", round(value, 4), ">= " + str(fail_below))
    elif value < warn_below:
        rep.warn(rule, field, label + " below recommended minimum", round(value, 4), ">= " + str(warn_below))


# --------------------------------------------------------------------------- #
# Rule implementations
# --------------------------------------------------------------------------- #
def _rule_tool_01(spec: Dict[str, Any], rep: _Report) -> None:
    rule = "CNC-TOOL-01"
    d = _num(spec, "stock_and_tool", "tool_diameter_mm", rule, rep)
    r = _num(spec, "stock_and_tool", "min_internal_corner_radius_mm", rule, rep)
    if d is None or r is None:
        return
    if d <= 0:
        rep.fail(rule, "stock_and_tool.tool_diameter_mm", "tool diameter must be positive", d, "> 0")
        return
    rep.metrics["min_internal_corner_radius_mm"] = r
    rep.metrics["min_internal_corner_radius_for_tool_mm"] = round(d / 2.0, 4)
    if r < CORNER_RADIUS_HARD_FACTOR * d:
        rep.fail(rule, "stock_and_tool.min_internal_corner_radius_mm",
                 "internal corner radius smaller than tool radius: a rotating tool physically cannot cut it",
                 round(r, 4), ">= " + str(round(d / 2.0, 4)))
        return
    if r < CORNER_RADIUS_WARN_FACTOR * d or r < CORNER_RADIUS_HARD_FACTOR * d + CORNER_RADIUS_MARGIN_MM:
        features = spec.get("features")
        relief = features.get("corner_relief_type") if isinstance(features, dict) else None
        if relief in RELIEF_TYPES:
            rep.metrics["corner_radius_relies_on_relief"] = True
            return  # a declared corner relief compensates the sub-nominal radius
        band = "[0.5D, 0.55D)" if r < CORNER_RADIUS_WARN_FACTOR * d else "below D/2 + 0.1 mm"
        rep.warn(rule, "stock_and_tool.min_internal_corner_radius_mm",
                 "corner radius " + band + " without corner relief: risk of full-engagement corner chatter",
                 round(r, 4), ">= " + str(round(d / 2.0 + CORNER_RADIUS_MARGIN_MM, 4)) + " or declare corner relief")


def _rule_tool_02(spec: Dict[str, Any], rep: _Report) -> None:
    rule = "CNC-TOOL-02"
    d = _num(spec, "stock_and_tool", "tool_diameter_mm", rule, rep)
    w = _num(spec, "stock_and_tool", "min_slot_width_mm", rule, rep)
    if d is None or w is None or d <= 0:
        return
    rep.metrics["min_slot_width_mm"] = w
    if w < SLOT_HARD_FACTOR * d:
        rep.fail(rule, "stock_and_tool.min_slot_width_mm", "slot narrower than tool diameter: tool cannot enter",
                 round(w, 4), ">= " + str(round(d, 4)))
    elif w < SLOT_WARN_FACTOR * d:
        rep.warn(rule, "stock_and_tool.min_slot_width_mm",
                 "slot width close to tool diameter: leave finishing allowance / use a smaller tool",
                 round(w, 4), ">= " + str(round(SLOT_MIN_FACTOR * d, 4)))


def _rule_tool_03(spec: Dict[str, Any], rep: _Report) -> None:
    rule = "CNC-TOOL-03"
    d = _num(spec, "stock_and_tool", "tool_diameter_mm", rule, rep)
    flute = _num(spec, "stock_and_tool", "tool_flute_length_mm", rule, rep)
    depth = _num(spec, "stock_and_tool", "max_pocket_depth_mm", rule, rep)
    if d is None or flute is None or depth is None or d <= 0:
        return
    ratio = depth / d
    rep.metrics["max_pocket_depth_mm"] = depth
    rep.metrics["depth_to_diameter_ratio"] = round(ratio, 3)
    if depth > flute:
        rep.fail(rule, "stock_and_tool.max_pocket_depth_mm",
                 "pocket deeper than effective flute length: the shank/collar collides with the stock",
                 round(depth, 4), "<= " + str(flute))
    if ratio > DEPTH_RATIO_FAIL:
        rep.fail(rule, "stock_and_tool.max_pocket_depth_mm",
                 "depth-to-diameter ratio above 5.0: tool breakage / excessive deflection",
                 round(ratio, 3), "<= " + str(DEPTH_RATIO_FAIL))
    elif ratio > DEPTH_RATIO_WARN:
        rep.warn(rule, "stock_and_tool.max_pocket_depth_mm",
                 "depth-to-diameter ratio in 4.0-5.0 band: high deflection, add intermediate finishing passes",
                 round(ratio, 3), "<= " + str(DEPTH_RATIO_WARN))


def _material(spec: Dict[str, Any], rep: _Report, rule: str) -> Optional[str]:
    material = _text(spec, "stock_and_tool", "material", rule, rep)
    if material is None:
        return None
    if material not in MATERIALS:
        rep.fail(rule, "stock_and_tool.material", "unsupported material (not in contract enum)",
                 material, "one of " + ", ".join(MATERIALS))
        return None
    return material


def _rule_tool_04(spec: Dict[str, Any], rep: _Report) -> None:
    rule = "CNC-TOOL-04"
    material = _material(spec, rep, rule)
    wall = _num(spec, "stock_and_tool", "min_wall_thickness_mm", rule, rep)
    floor = _num(spec, "stock_and_tool", "min_floor_thickness_mm", rule, rep)
    if material is None or wall is None or floor is None:
        return
    wall_fail, wall_min = (METAL_WALL if material in METAL_MATERIALS else NONMETAL_WALL)
    floor_fail, floor_min = (METAL_FLOOR if material in METAL_MATERIALS else NONMETAL_FLOOR)
    rep.metrics["material"] = material
    rep.metrics["min_wall_thickness_mm"] = wall
    rep.metrics["min_floor_thickness_mm"] = floor
    _check_band(rep, rule, "stock_and_tool.min_wall_thickness_mm", wall, wall_fail, wall_min, "wall thickness")
    _check_band(rep, rule, "stock_and_tool.min_floor_thickness_mm", floor, floor_fail, floor_min, "floor thickness")


def _rule_tool_05(spec: Dict[str, Any], rep: _Report) -> None:
    rule = "CNC-TOOL-05"
    material = _material(spec, rep, rule)  # the DOC limit is material-specific: an unknown material cannot be passed
    d = _num(spec, "stock_and_tool", "tool_diameter_mm", rule, rep)
    doc = _num(spec, "stock_and_tool", "stepdown_doc_mm", rule, rep)
    stepover = _num(spec, "stock_and_tool", "stepover_ratio", rule, rep)
    if material is None or d is None or doc is None or stepover is None or d <= 0:
        return
    if material in METAL_MATERIALS:
        doc_limit = min(METAL_DOC_FACTOR * d, METAL_DOC_CAP_MM)
        doc_fail = METAL_DOC_FAIL_FACTOR * d
    else:
        doc_limit = NONMETAL_DOC_FACTOR * d
        doc_fail = NONMETAL_DOC_FAIL_FACTOR * d
    rep.metrics["stepdown_doc_mm"] = doc
    rep.metrics["recommended_stepdown_doc_mm"] = round(doc_limit, 4)
    rep.metrics["stepover_ratio"] = stepover
    if doc > doc_fail:
        rep.fail(rule, "stock_and_tool.stepdown_doc_mm",
                 "step-down above hard limit for " + material + " (tool breakage / chip welding)",
                 round(doc, 4), "<= " + str(round(doc_fail, 4)))
    elif doc > doc_limit:
        rep.warn(rule, "stock_and_tool.stepdown_doc_mm",
                 "step-down above conservative desktop-CNC limit for " + material,
                 round(doc, 4), "<= " + str(round(doc_limit, 4)))
    if stepover > STEPOVER_FAIL:
        rep.fail(rule, "stock_and_tool.stepover_ratio", "stepover ratio above 0.70: overload and poor surface finish",
                 stepover, "<= " + str(STEPOVER_FAIL))
    elif stepover > STEPOVER_MAX:
        rep.warn(rule, "stock_and_tool.stepover_ratio", "stepover ratio above 0.50 recommended band",
                 stepover, "[" + str(STEPOVER_MIN) + ", " + str(STEPOVER_MAX) + "]")
    elif stepover < STEPOVER_MIN:
        rep.warn(rule, "stock_and_tool.stepover_ratio", "stepover ratio below 0.25: unnecessarily long cycle time",
                 stepover, "[" + str(STEPOVER_MIN) + ", " + str(STEPOVER_MAX) + "]")


def _rule_dog_01(spec: Dict[str, Any], rep: _Report) -> None:
    rule = "CNC-DOG-01"
    pocket = _flag(spec, "features", "has_rectangular_mating_pocket", rule, rep)
    if pocket is None:
        return
    if not pocket:
        rep.mark_not_applicable(rule)   # no rectangular mating pocket -> no corner relief needed
        return
    relief = _text(spec, "features", "corner_relief_type", rule, rep)
    d = _num(spec, "stock_and_tool", "tool_diameter_mm", rule, rep)
    radius = _num(spec, "features", "relief_radius_mm", rule, rep)
    if relief is None or d is None or radius is None or d <= 0:
        return
    rep.metrics["corner_relief_type"] = relief
    rep.metrics["relief_radius_mm"] = radius
    if relief not in RELIEF_TYPES:
        rep.fail(rule, "features.corner_relief_type",
                 "rectangular mating pocket without a valid corner relief strategy (square PCB/module will not seat)",
                 relief, "one of " + ", ".join(RELIEF_TYPES))
        return
    if radius < d / 2.0:
        rep.fail(rule, "features.relief_radius_mm", "relief radius smaller than tool radius",
                 round(radius, 4), ">= " + str(round(d / 2.0 + RELIEF_RADIUS_MARGIN_MM, 4)))
    elif radius < d / 2.0 + RELIEF_RADIUS_MARGIN_MM:
        rep.warn(rule, "features.relief_radius_mm", "relief radius has no clearance over the tool radius",
                 round(radius, 4), ">= " + str(round(d / 2.0 + RELIEF_RADIUS_MARGIN_MM, 4)))


def _rule_dog_02(spec: Dict[str, Any], rep: _Report) -> None:
    rule = "CNC-DOG-02"
    pocket = _flag(spec, "features", "has_rectangular_mating_pocket", rule, rep)
    if pocket is None:
        return
    if not pocket:
        rep.mark_not_applicable(rule)   # no relief -> no remaining-wall question
        return
    remaining = _num(spec, "features", "relief_remaining_wall_mm", rule, rep)
    if remaining is None:
        return
    rep.metrics["relief_remaining_wall_mm"] = remaining
    _check_band(rep, rule, "features.relief_remaining_wall_mm", remaining,
                RELIEF_WALL_FAIL_MM, RELIEF_WALL_MIN_MM, "remaining wall next to corner relief")


def _rule_dog_03(spec: Dict[str, Any], rep: _Report) -> None:
    rule = "CNC-DOG-03"
    undercut = _flag(spec, "features", "has_undercut", rule, rep)
    setups = _num(spec, "features", "setup_count", rule, rep)
    if undercut is None or setups is None:
        return
    if undercut:
        tooling = _flag(spec, "features", "undercut_tooling_declared", rule, rep)
        if tooling is False:
            rep.fail(rule, "features.undercut_tooling_declared",
                     "undercut feature on a 3-axis machine without declared undercut tooling (T-slot cutter / lollipop)",
                     tooling, "true")
        elif tooling is None:
            return
    else:
        _flag(spec, "features", "undercut_tooling_declared", rule, rep, required=False)
    if setups < 1 or setups != int(setups):
        rep.fail(rule, "features.setup_count", "setup count must be a positive integer", setups, ">= 1")
        return
    if setups >= 2:
        pins = _num(spec, "features", "flip_datum_pins_count", rule, rep)
        asymmetric = _flag(spec, "features", "flip_datum_asymmetric", rule, rep)
        if pins is None or asymmetric is None:
            return
        rep.metrics["flip_datum_pins_count"] = int(pins)
        if pins < 2 or pins != int(pins):
            rep.fail(rule, "features.flip_datum_pins_count",
                     "multi-setup flip machining needs at least 2 datum pins (3-2-1 locating)",
                     pins, ">= 2")
        if not asymmetric:
            rep.fail(rule, "features.flip_datum_asymmetric",
                     "symmetric datum pins allow the part to be flipped 180 degrees: front/back features misalign",
                     asymmetric, "true")
    else:
        rep.metrics["flip_datum_pins_count"] = int(_raw_int(spec, "features", "flip_datum_pins_count"))


def _rule_dog_04(spec: Dict[str, Any], rep: _Report) -> None:
    rule = "CNC-DOG-04"
    delta = _num(spec, "features", "clearance_hole_delta_mm", rule, rep)
    if delta is None:
        return
    rep.metrics["clearance_hole_delta_mm"] = delta
    if delta < CLEARANCE_HOLE_FAIL_MM:
        rep.fail(rule, "features.clearance_hole_delta_mm", "screw clearance hole interferes with the screw", delta,
                 "[" + str(CLEARANCE_HOLE_MIN_MM) + ", " + str(CLEARANCE_HOLE_MAX_MM) + "]")
    elif delta < CLEARANCE_HOLE_MIN_MM:
        rep.warn(rule, "features.clearance_hole_delta_mm", "clearance hole margin below 0.2 mm", delta,
                 ">=" + str(CLEARANCE_HOLE_MIN_MM))
    elif delta > CLEARANCE_HOLE_MAX_MM:
        rep.warn(rule, "features.clearance_hole_delta_mm", "clearance hole margin above 0.6 mm (sloppy location)", delta,
                 "<=" + str(CLEARANCE_HOLE_MAX_MM))
    has_dowels = (_raw_int(spec, "features", "flip_datum_pins_count") >= 1
                  or _raw_int(spec, "fixture", "fixture_dowel_pins") >= 1)
    if has_dowels:
        fit = _flag(spec, "features", "dowel_pin_fit_declared", rule, rep)
        if fit is False:
            rep.fail(rule, "features.dowel_pin_fit_declared",
                     "dowel-pin holes present but no fit class declared (H7/h6 press vs. sliding)", fit, "true")
    tapped = _flag(spec, "features", "has_tapped_holes", rule, rep)
    if tapped is None:
        return
    if tapped:
        relief = _num(spec, "features", "blind_tap_relief_mm", rule, rep)
        if relief is None:
            return
        rep.metrics["blind_tap_relief_mm"] = relief
        _check_band(rep, rule, "features.blind_tap_relief_mm", relief,
                    BLIND_TAP_FAIL_MM, BLIND_TAP_MIN_MM, "blind-hole tap drill relief")


def _rule_dog_05(spec: Dict[str, Any], rep: _Report) -> None:
    rule = "CNC-DOG-05"
    deburr = _flag(spec, "features", "edge_deburr_declared", rule, rep)
    flatness = _flag(spec, "features", "datum_edge_flatness_declared", rule, rep)
    if deburr is False:
        rep.fail(rule, "features.edge_deburr_declared",
                 "no deburr / edge chamfer step declared: burrs break mating fits and cut fingers", deburr, "true")
    if flatness is False:
        rep.fail(rule, "features.datum_edge_flatness_declared",
                 "datum-edge flatness / corner-round interference not declared", flatness, "true")


def _rule_fix_01(spec: Dict[str, Any], rep: _Report) -> None:
    rule = "CNC-FIX-01"
    clamp_xy = _num(spec, "fixture", "clamp_xy_clearance_mm", rule, rep)
    clamp_h = _num(spec, "fixture", "max_clamp_height_mm", rule, rep)
    safe_z = _num(spec, "fixture", "safe_z_mm", rule, rep)
    if clamp_xy is None or clamp_h is None or safe_z is None:
        return
    rep.metrics["clamp_xy_clearance_mm"] = clamp_xy
    rep.metrics["min_safe_z_mm"] = round(clamp_h + SAFE_Z_MARGIN_MM, 4)
    rep.metrics["safe_z_mm"] = safe_z
    _check_band(rep, rule, "fixture.clamp_xy_clearance_mm", clamp_xy, CLAMP_XY_FAIL_MM, CLAMP_XY_MIN_MM,
                "clamp-to-toolpath XY clearance")
    if safe_z <= clamp_h:
        rep.fail(rule, "fixture.safe_z_mm", "safe Z not above the clamps: rapid traverse will hit the clamp",
                 safe_z, "> " + str(clamp_h))
    elif safe_z < clamp_h + SAFE_Z_MARGIN_MM:
        rep.warn(rule, "fixture.safe_z_mm", "safe Z less than clamp height + 5 mm", safe_z,
                 ">= " + str(clamp_h + SAFE_Z_MARGIN_MM))


def _rule_fix_02(spec: Dict[str, Any], rep: _Report) -> None:
    rule = "CNC-FIX-02"
    through = _flag(spec, "fixture", "has_through_cuts", rule, rep)
    if through is None:
        return
    overtravel = _num(spec, "fixture", "through_cut_overtravel_mm", rule, rep)
    if overtravel is None:
        return
    rep.metrics["through_cut_overtravel_mm"] = overtravel
    if through:
        spoilboard = _flag(spec, "fixture", "spoilboard_present", rule, rep)
        if spoilboard is False:
            rep.fail(rule, "fixture.spoilboard_present",
                     "through cuts without a spoilboard: the end mill machines the machine table / T-slots",
                     spoilboard, "true")
    if overtravel > OVERTRAVEL_FAIL_MM:
        rep.fail(rule, "fixture.through_cut_overtravel_mm", "through-cut overtravel above 3.0 mm: cuts into table/T-slots",
                 overtravel, "<= " + str(OVERTRAVEL_FAIL_MM))
    elif overtravel > OVERTRAVEL_MAX_MM:
        rep.warn(rule, "fixture.through_cut_overtravel_mm", "through-cut overtravel above 1.5 mm", overtravel,
                 "[" + str(OVERTRAVEL_MIN_MM) + ", " + str(OVERTRAVEL_MAX_MM) + "]")
    elif overtravel < OVERTRAVEL_WARN_LOW_MM:
        if through:
            rep.warn(rule, "fixture.through_cut_overtravel_mm", "through-cut overtravel below 0.1 mm: material skin left",
                     overtravel, "[" + str(OVERTRAVEL_MIN_MM) + ", " + str(OVERTRAVEL_MAX_MM) + "]")
    elif overtravel < OVERTRAVEL_MIN_MM:
        if through:
            rep.warn(rule, "fixture.through_cut_overtravel_mm", "through-cut overtravel below 0.3 mm", overtravel,
                     "[" + str(OVERTRAVEL_MIN_MM) + ", " + str(OVERTRAVEL_MAX_MM) + "]")


def _rule_fix_03(spec: Dict[str, Any], rep: _Report) -> None:
    rule = "CNC-FIX-03"
    method = _text(spec, "fixture", "workholding_method", rule, rep)
    if method is None:
        return
    rep.metrics["workholding_method"] = method
    if method not in WORKHOLDING_METHODS:
        rep.fail(rule, "fixture.workholding_method", "no valid workholding method declared: small parts fly out",
                 method, "one of " + ", ".join(WORKHOLDING_METHODS))
        return
    required = method == "tabs"
    count = _num(spec, "fixture", "tab_count", rule, rep, required=required)
    width = _num(spec, "fixture", "tab_width_mm", rule, rep, required=required)
    thick = _num(spec, "fixture", "tab_thickness_mm", rule, rep, required=required)
    if not required or count is None or width is None or thick is None:
        return
    if count < TAB_MIN_COUNT or count != int(count):
        rep.fail(rule, "fixture.tab_count", "tabs workholding needs at least 2 tabs", count, ">= " + str(TAB_MIN_COUNT))
    if width < TAB_MIN_WIDTH_MM:
        rep.fail(rule, "fixture.tab_width_mm", "tab too narrow: breaks before the part is secured", width,
                 ">= " + str(TAB_MIN_WIDTH_MM))
    if thick < TAB_MIN_THICKNESS_MM:
        rep.fail(rule, "fixture.tab_thickness_mm", "tab too thin: breaks before the part is secured", thick,
                 ">= " + str(TAB_MIN_THICKNESS_MM))


def _rule_fix_04(spec: Dict[str, Any], rep: _Report) -> None:
    rule = "CNC-FIX-04"
    margin = _num(spec, "fixture", "stock_margin_xy_mm", rule, rep)
    points = _num(spec, "fixture", "clamp_points_count", rule, rep)
    length = _num(spec, "stock_and_tool", "part_length_mm", rule, rep)
    if margin is None or points is None or length is None:
        return
    method = (spec.get("fixture") or {}).get("workholding_method")
    min_margin = STOCK_MARGIN_BOLTS_MIN_MM if method == "fixture_bolts" else STOCK_MARGIN_MIN_MM
    rep.metrics["stock_margin_xy_mm"] = margin
    rep.metrics["clamp_points_count"] = int(points) if points == int(points) else points
    if margin < min_margin:
        rep.fail(rule, "fixture.stock_margin_xy_mm",
                 "stock clamping margin too small" + (" (fixture_bolts allowance applied)" if method == "fixture_bolts" else ""),
                 margin, ">= " + str(min_margin))
    required = LONG_PART_CLAMP_POINTS if length >= LONG_PART_LENGTH_MM else CLAMP_POINTS_MIN
    if points < required or points != int(points):
        rep.fail(rule, "fixture.clamp_points_count",
                 "too few clamp points" + (" for a part >= 120 mm long (lift / chatter)" if length >= LONG_PART_LENGTH_MM else ""),
                 points, ">= " + str(required))


def _rule_fix_05(spec: Dict[str, Any], rep: _Report) -> None:
    rule = "CNC-FIX-05"
    wcs = _flag(spec, "fixture", "wcs_origin_declared", rule, rep)
    probe = _flag(spec, "fixture", "z_probe_or_touch_off_declared", rule, rep)
    plate = _flag(spec, "fixture", "uses_fixture_plate", rule, rep)
    if wcs is False:
        rep.fail(rule, "fixture.wcs_origin_declared", "WCS origin not declared", wcs, "true")
    if probe is False:
        rep.fail(rule, "fixture.z_probe_or_touch_off_declared",
                 "no Z probe / touch-off declared: every part starts at a random depth", probe, "true")
    if plate:
        pins = _num(spec, "fixture", "fixture_dowel_pins", rule, rep)
        if pins is None:
            return
        rep.metrics["fixture_dowel_pins"] = int(pins)
        if pins < FIXTURE_PLATE_MIN_PINS or pins != int(pins):
            rep.fail(rule, "fixture.fixture_dowel_pins",
                     "reusable fixture plate needs at least 2 dowel pins for repeatable location", pins,
                     ">= " + str(FIXTURE_PLATE_MIN_PINS))


_RULE_FUNCS = {
    "CNC-TOOL-01": _rule_tool_01,
    "CNC-TOOL-02": _rule_tool_02,
    "CNC-TOOL-03": _rule_tool_03,
    "CNC-TOOL-04": _rule_tool_04,
    "CNC-TOOL-05": _rule_tool_05,
    "CNC-DOG-01": _rule_dog_01,
    "CNC-DOG-02": _rule_dog_02,
    "CNC-DOG-03": _rule_dog_03,
    "CNC-DOG-04": _rule_dog_04,
    "CNC-DOG-05": _rule_dog_05,
    "CNC-FIX-01": _rule_fix_01,
    "CNC-FIX-02": _rule_fix_02,
    "CNC-FIX-03": _rule_fix_03,
    "CNC-FIX-04": _rule_fix_04,
    "CNC-FIX-05": _rule_fix_05,
}


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def check_cnc_spec(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Evaluate a cnc-spec dictionary against all 15 CNC-* rules and return the standard report."""
    rep = _Report()
    if not isinstance(spec, dict):
        rep.fail(INPUT_RULE_ID, None, "cnc-spec must be a JSON object with stock_and_tool / features / fixture sections",
                 type(spec).__name__, "object")
        return rep.as_dict()
    for section in ("stock_and_tool", "features", "fixture"):
        if not isinstance(spec.get(section), dict):
            rep.fail(INPUT_RULE_ID, section, "missing or malformed top-level section", None, "object")
    rep.metrics["rule_coverage_target"] = 15
    for rule in RULE_IDS:
        _run_rule(rule, _RULE_FUNCS[rule], spec, rep)
    return rep.as_dict()


def _input_error_report(message: str) -> Dict[str, Any]:
    return {
        "status": "FAIL",
        "failure_count": 1,
        "warning_count": 0,
        "failures": [{
            "rule_id": INPUT_RULE_ID, "field": None, "message": message,
            "value": None, "threshold": None, "evidence_level": EVIDENCE_LEVEL,
        }],
        "warnings": [],
        "metrics": {},
        "rule_checks": {rule: {"status": "NOT_EVALUATED", "failures": 0, "warnings": 0} for rule in RULE_IDS},
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-dependency desktop CNC milling / fixture gate (cnc-milling-fixture)")
    parser.add_argument("spec", type=Path, help="Path to cnc-spec.json")
    parser.add_argument("--out", type=Path, default=None, help="Also write the standard JSON report to this path")
    args = parser.parse_args(argv)

    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        report = _input_error_report("Cannot read/parse CNC specification '" + str(args.spec) + "': " + str(exc))
    else:
        try:
            report = check_cnc_spec(spec)
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, ZeroDivisionError) as exc:  # never crash into a silent pass
            report = _input_error_report("Gate evaluation aborted on malformed input: " + type(exc).__name__ + ": " + str(exc))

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
