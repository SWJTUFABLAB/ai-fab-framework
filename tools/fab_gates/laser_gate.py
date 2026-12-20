#!/usr/bin/env python3
"""Zero-dependency laser-cutting enclosure gate (laser-enclosure, Wave 1-2).

Public rule mapping (15 rules, shared with knowledge/domains/laser-enclosure):
  LASER-KERF-01  Kerf declared, physically plausible and measured (comb coupon)
  LASER-KERF-02  Fit clearance after kerf (press / sliding fit formula)
  LASER-KERF-03  Nominal vs measured sheet-thickness drift lock
  LASER-JOINT-01 Finger-joint finger width, shoulder and inner-corner relief
  LASER-JOINT-02 T-slot (captive square nut) slot sizing and screw engagement
  LASER-JOINT-03 Acrylic anti-interference (no hammer / press assembly)
  LASER-JOINT-04 Living-hinge bridge width, slit pitch and bend radius
  LASER-JOINT-05 Acrylic inner-corner radius >= 1.0 mm (anti-crack)
  LASER-NEST-01  Closed cut paths and zero duplicated lines
  LASER-NEST-02  Layer separation; inner holes cut before the outer outline
  LASER-NEST-03  Nesting spacing >= 2.0 mm between panels
  LASER-NEST-04  >= 10 mm margin inside the usable bed area
  LASER-MAT-01   Never cut PVC / ABS / PC (chlorine and toxic fumes)
  LASER-MAT-02   Grain direction aligned with living-hinge slits
  LASER-MAT-03   Protective film and honeycomb bed / air assist (anti-reflash)

Usage:
    python3 laser_gate.py <laser-spec.json> [--svg <nesting.svg>] [--out report.json]

All lengths are millimetres. ``nesting`` may be declared as numbers; when
``--svg`` is supplied the cut layers are parsed (red = outer cut, blue = inner
cut, green = engrave, 1 user unit = 1 mm) and the declared numbers are
cross-checked against real geometry. Missing or malformed safety-critical
inputs produce explicit FAIL/WARN findings; nothing is silently passed.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterable


RULE_IDS: tuple[str, ...] = (
    "LASER-KERF-01", "LASER-KERF-02", "LASER-KERF-03",
    "LASER-JOINT-01", "LASER-JOINT-02", "LASER-JOINT-03", "LASER-JOINT-04", "LASER-JOINT-05",
    "LASER-NEST-01", "LASER-NEST-02", "LASER-NEST-03", "LASER-NEST-04",
    "LASER-MAT-01", "LASER-MAT-02", "LASER-MAT-03",
)
EXTENDED_RULE_IDS: tuple[str, ...] = (
    "LASER-MAT-04",
    "LASER-POST-01",
    "LASER-OPT-01",
    "LASER-THERM-01",
)
SVG_GEOMETRY_RULE_IDS: tuple[str, ...] = (
    "SVG-CONTAIN-01",
    "SVG-OPEN-SLOT-01",
    "SVG-OVERLAP-01",
    "SVG-LIGAMENT-01",
)
SVG_BOUNDARY_TOL_MM = 0.15

BLUE_DIODE_TOKENS = {"diode", "blue", "450nm", "455nm", "blue_diode", "blue_diode_450nm"}
DIODE_BLOCKED_ACRYLIC_OPACITY = {"clear", "transparent", "translucent", "white", "light_blue", "frosted_clear"}
ACRYLIC_BANNED_ADHESIVES = {"502", "ca", "ca_glue", "super_glue", "superglue", "cyanoacrylate", "acetone"}
ACRYLIC_SOLVENT_ADHESIVES = {"weld_on_3", "weld_on_4", "weldon_3", "weldon_4", "solvent_cement", "dichloromethane", "acrylic_solvent"}
ACRYLIC_BANNED_CLEANERS = {"ipa", "isopropyl", "isopropyl_alcohol", "alcohol", "ethanol", "acetone"}
MAX_CO2_PLYWOOD_MM = 12.0
MIN_HINGE_LIGAMENT_FAIL_MM = 0.5
MIN_HINGE_LIGAMENT_WARN_MM = 1.2
MAX_ACRYLIC_CONTACT_TEMP_C = 82.0
MAX_WOOD_CONTACT_TEMP_C = 100.0
MIN_SMD_DIFFUSER_MM = 15.0
SVG_OVERLAP_TOL_MM = 0.05
SVG_LIGAMENT_FAIL_DEFAULT_MM = 2.0
SVG_LIGAMENT_WARN_DEFAULT_MM = 3.5
LASER_LABEL_MIN_PANELS = 6

MIN_KERF_MM = 0.05
MAX_KERF_MM = 0.40
MAX_KERF_DECLARATION_MISMATCH_MM = 0.05
MEASURED_KERF_SOURCES = {"measured", "test_coupon", "comb", "kerf_comb", "calibrated"}

MIN_FINGER_WIDTH_MM = 5.0
FINGER_WIDTH_THICKNESS_FACTOR = 1.5
MIN_SHOULDER_MM = 6.0
MIN_INNER_RELIEF_R_MM = 0.3
MIN_ACRYLIC_INNER_R_MM = 1.0

TSLOT_MIN_NUT_CLEARANCE_MM = 0.0
TSLOT_MAX_NUT_CLEARANCE_MM = 0.6
TSLOT_MIN_POCKET_OVER_NUT_MM = 0.3

MIN_ACRYLIC_FIT_CLEARANCE_MM = 0.05
PRESS_FIT_MAX_CLEARANCE_MM = 0.10
SLIDE_FIT_MIN_CLEARANCE_MM = 0.05
SLIDE_FIT_MAX_CLEARANCE_MM = 0.40
MAX_TAB_OFFSET_ERROR_MM = 0.05

MAX_THICKNESS_DRIFT_PCT = 10.0
MAX_JOINT_THICKNESS_UNLOCK_MM = 0.10

MIN_HINGE_BRIDGE_MM = 2.0
MIN_HINGE_SLITS = 3
HINGE_BEND_RADIUS_FACTOR = 2.0
MAX_SOLID_WOOD_GRAIN_DEVIATION_DEG = 15.0

MIN_PANEL_SPACING_MM = 2.0
MIN_BED_MARGIN_MM = 10.0

INNER_FIRST_ORDERS = {"inner_first", "inner-first", "inner_then_outer", "holes_first", "inner_before_outer"}
OUTER_FIRST_ORDERS = {"outer_first", "outer-first", "outer_then_inner", "outline_first", "outer_before_inner"}

BANNED_MATERIAL_TOKENS: dict[str, set[str]] = {
    "PVC": {"pvc", "polyvinyl", "vinyl", "expanded_pvc", "foam_pvc", "sintra"},
    "ABS": {"abs", "acrylonitrile"},
    "PC": {"pc", "polycarbonate", "lexan", "makrolon"},
}
ACRYLIC_TOKENS = {"acrylic", "pmma", "plexiglass", "perspex", "acrylite"}
WOOD_TOKENS = {"wood", "plywood", "ply", "birch", "mdf", "bamboo", "timber", "pine", "oak", "beech", "baltic"}
GRAIN_NEUTRAL_TOKENS = {"plywood", "ply", "mdf", "bamboo", "baltic"}

PRESS_FIT_NAMES = {"press", "press_fit", "pressfit", "tight", "interference", "friction"}
SLIDE_FIT_NAMES = {"slide", "sliding", "clearance", "loose", "slip"}

SVG_LAYER_CLASSES: dict[str, str] = {
    "#ff0000": "outer_cut",
    "#0000ff": "inner_cut",
    "#00ff00": "engrave",
}
SVG_NAMED_COLORS = {
    "red": "#ff0000", "blue": "#0000ff", "green": "#00ff00",
    "black": "#000000", "white": "#ffffff", "yellow": "#ffff00",
}
SVG_CONTAINER_TAGS = {"g", "svg", "a", "symbol", "defs", "use", "switch"}
SVG_CUT_TAGS = {"path", "circle", "rect", "line", "polyline", "polygon", "ellipse"}
SVG_STYLE_STROKE_RE = re.compile(r"stroke\s*:\s*([^;]+)", re.IGNORECASE)
SVG_PATH_TOKEN_RE = re.compile(r"[MmLlHhVvZzAaCcSsQqTt]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
SVG_TRANSFORM_RE = re.compile(r"([a-zA-Z]+)\s*\(([^)]*)\)")
RULE_ID_RE = re.compile(r"(?:LASER|SVG)-[A-Z-]+-\d{2}")
EPS = 1e-9


def _fail(failures: list[str], rule: str, message: str, evidence: str = "E2_calc") -> None:
    failures.append(f"{rule} [FAIL] [{evidence}]: {message}")


def _warn(warnings: list[str], rule: str, message: str, evidence: str = "E2_calc") -> None:
    warnings.append(f"{rule} [WARN] [{evidence}]: {message}")


def _value(mapping: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in mapping:
            return mapping[key]
    return None


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _number(
    mapping: dict[str, Any],
    keys: str | Iterable[str],
    label: str,
    rule: str,
    failures: list[str],
    *,
    minimum: float | None = None,
    strictly_positive: bool = False,
) -> float | None:
    key_tuple = (keys,) if isinstance(keys, str) else tuple(keys)
    number = _as_float(_value(mapping, *key_tuple))
    if number is None:
        _fail(failures, rule, f"{label} is missing or is not a finite number.", "E1_datasheet")
        return None
    if strictly_positive and number <= 0.0:
        _fail(failures, rule, f"{label} must be > 0; got {number}.", "E1_datasheet")
        return None
    if minimum is not None and number < minimum - EPS:
        _fail(failures, rule, f"{label} must be >= {minimum}; got {number}.", "E1_datasheet")
        return None
    return number


def _optional_number(mapping: dict[str, Any], keys: Iterable[str]) -> float | None:
    return _as_float(_value(mapping, *keys))


def _boolean(
    mapping: dict[str, Any],
    keys: Iterable[str],
    label: str,
    rule: str,
    failures: list[str],
) -> bool | None:
    value = _value(mapping, *keys)
    if not isinstance(value, bool):
        _fail(failures, rule, f"{label} must be an explicit JSON boolean.", "E1_datasheet")
        return None
    return value


def _section(
    spec: dict[str, Any],
    key: str,
    rule: str,
    failures: list[str],
    *,
    array: bool = False,
) -> Any:
    value = spec.get(key)
    expected = list if array else dict
    if not isinstance(value, expected):
        _fail(failures, rule, f"Top-level '{key}' must be a JSON {'array' if array else 'object'}.", "E1_datasheet")
        return None
    return value


def _tokens(*values: Any) -> set[str]:
    joined = " ".join(str(value) for value in values if isinstance(value, str))
    return {token for token in re.split(r"[^a-z0-9]+", joined.lower()) if token}


def _joint_label(index: int, joint: dict[str, Any], prefix: str) -> str:
    name = joint.get("name", joint.get("id"))
    return f"{prefix}[{index}] ({name})" if isinstance(name, str) and name.strip() else f"{prefix}[{index}]"


# --------------------------------------------------------------------------
# Material and kerf
# --------------------------------------------------------------------------

def _check_material_and_kerf(
    material: dict[str, Any] | None,
    machine: dict[str, Any],
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
) -> tuple[dict[str, Any], float | None, float | None]:
    """LASER-MAT-01, LASER-KERF-01, LASER-KERF-03 (sheet level), LASER-MAT-03."""
    report: dict[str, Any] = {}
    mat = material if isinstance(material, dict) else {}
    evaluated.update({"LASER-MAT-01", "LASER-KERF-01", "LASER-KERF-03", "LASER-MAT-03"})

    tokens = _tokens(*(_value(mat, key) for key in ("name", "family", "type", "material", "grade", "spec")))
    tokens.discard("none")
    report["tokens"] = sorted(tokens)
    banned = sorted(alias for alias, names in BANNED_MATERIAL_TOKENS.items() if names & tokens)
    report["banned_matches"] = banned
    if not tokens:
        _fail(failures, "LASER-MAT-01", "material has no name/family/type; the sheet cannot be screened against PVC/ABS/PC.", "E1_datasheet")
    elif banned:
        _fail(
            failures,
            "LASER-MAT-01",
            f"Material {banned} must never be laser cut: PVC releases chlorine/hydrogen chloride gas and ABS/PC release "
            "toxic fumes that corrode the optics and endanger the room. Use plywood, MDF or cast acrylic.",
            "E1_datasheet",
        )

    is_acrylic = bool(ACRYLIC_TOKENS & tokens)
    is_wood = bool(WOOD_TOKENS & tokens)
    grain_neutral = bool(GRAIN_NEUTRAL_TOKENS & tokens)
    report["is_acrylic"] = is_acrylic
    report["is_wood"] = is_wood

    kerf = _number(mat, ("kerf_mm", "kerf", "cut_width_mm"), "material.kerf_mm", "LASER-KERF-01", failures, strictly_positive=True)
    report["kerf_mm"] = kerf
    if kerf is not None and not (MIN_KERF_MM - EPS <= kerf <= MAX_KERF_MM + EPS):
        _fail(
            failures,
            "LASER-KERF-01",
            f"material.kerf_mm {kerf:.3f} is outside the plausible CO2 laser range {MIN_KERF_MM:.2f}-{MAX_KERF_MM:.2f} mm; "
            "the cut width is mis-declared or confused with slit pitch.",
            "E1_datasheet",
        )
    source_raw = _value(mat, "kerf_source", "kerf_basis", "kerf_origin")
    source = source_raw.strip().lower() if isinstance(source_raw, str) else ""
    report["kerf_source"] = source or None
    if kerf is not None and source not in MEASURED_KERF_SOURCES:
        _warn(
            warnings,
            "LASER-KERF-01",
            "material.kerf_source is not 'measured'/'test_coupon'; cut a kerf comb coupon first and lock kerf to the measured value.",
            "E3_measured",
        )
    machine_kerf = _optional_number(machine, ("kerf_mm", "kerf", "cut_width_mm"))
    if machine_kerf is not None:
        report["machine_kerf_mm"] = machine_kerf
        if kerf is not None and abs(machine_kerf - kerf) > MAX_KERF_DECLARATION_MISMATCH_MM + EPS:
            _warn(
                warnings,
                "LASER-KERF-01",
                f"machine.kerf_mm {machine_kerf:.3f} disagrees with material.kerf_mm {kerf:.3f}; joint offsets use one value only.",
            )

    nominal = _number(
        mat, ("thickness_nominal_mm", "thickness_mm", "nominal_thickness_mm"), "material nominal thickness", "LASER-KERF-03", failures, strictly_positive=True
    )
    measured = _optional_number(mat, ("thickness_measured_mm", "measured_thickness_mm", "thickness_actual_mm"))
    report["thickness_nominal_mm"] = nominal
    report["thickness_measured_mm"] = measured
    reference = nominal
    if nominal is not None:
        if measured is None:
            _warn(
                warnings,
                "LASER-KERF-03",
                "No measured sheet thickness (caliper, several points); slots sized on nominal thickness drift loose or too tight.",
                "E3_measured",
            )
        else:
            drift_pct = 100.0 * (measured - nominal) / nominal
            report["thickness_drift_pct"] = round(drift_pct, 6)
            reference = measured
            if abs(drift_pct) > MAX_THICKNESS_DRIFT_PCT + EPS:
                _fail(
                    failures,
                    "LASER-KERF-03",
                    f"Measured thickness {measured:.3f} mm drifts {drift_pct:+.1f}% from nominal {nominal:.3f} mm (> {MAX_THICKNESS_DRIFT_PCT:.0f}%); "
                    "joint slots must be locked to the measured value, not the label.",
                    "E3_measured",
                )
    report["thickness_reference_mm"] = reference

    film_raw = _value(mat, "protective_film", "film_left_on", "masking", "masked")
    film = film_raw is True or (isinstance(film_raw, str) and film_raw.strip().lower() in {"true", "yes", "on", "left_on"})
    report["protective_film"] = film if film_raw is not None else None
    if not film:
        _warn(
            warnings,
            "LASER-MAT-03",
            "material.protective_film is not declared true; keep the paper/poly masking on to stop smoke stains and re-flash.",
            "E1_datasheet",
        )
    bed_raw = _value(machine, "bed_type", "bed", "table_type")
    bed_type = bed_raw.strip().lower().replace("-", "_").replace(" ", "_") if isinstance(bed_raw, str) else ""
    air_assist_raw = _value(machine, "air_assist", "air_assist_on")
    air_assist = air_assist_raw is True
    report["machine_bed_type"] = bed_type or None
    report["machine_air_assist"] = air_assist
    if "honeycomb" not in bed_type and not air_assist:
        _warn(
            warnings,
            "LASER-MAT-03",
            "machine declares neither a honeycomb bed nor air assist; cut-through re-flash marks the sheet back.",
            "E1_datasheet",
        )

    grain = _optional_number(mat, ("grain_angle_deg", "grain_deg"))
    report["grain_angle_deg"] = grain
    report["grain_neutral"] = grain_neutral
    return report, reference, grain


# --------------------------------------------------------------------------
# Joints
# --------------------------------------------------------------------------

JOINT_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("finger", ("finger", "fingers", "finger_joint", "finger_joints")),
    ("tslot", ("tslot", "t_slot", "t_slots", "tslots")),
    ("living_hinge", ("living_hinge", "living_hinges", "hinge", "hinges")),
)


def _joint_groups(joints: Any, failures: list[str], warnings: list[str]) -> dict[str, list[dict[str, Any]]]:
    groups: dict[str, list[dict[str, Any]]] = {name: [] for name, _ in JOINT_GROUPS}
    alias_to_group = {alias: name for name, aliases in JOINT_GROUPS for alias in aliases}
    if isinstance(joints, dict):
        for name, aliases in JOINT_GROUPS:
            for alias in aliases:
                if alias in joints:
                    value = joints[alias]
                    items = value if isinstance(value, list) else [value]
                    for item in items:
                        if isinstance(item, dict):
                            groups[name].append(item)
                        else:
                            _fail(failures, "LASER-JOINT-01" if name == "finger" else "LASER-JOINT-02" if name == "tslot" else "LASER-JOINT-04",
                                  f"joints.{alias} entries must be objects.", "E1_datasheet")
                    break
    elif isinstance(joints, list):
        for index, item in enumerate(joints):
            if not isinstance(item, dict):
                _fail(failures, "LASER-JOINT-01", f"joints[{index}] must be an object.", "E1_datasheet")
                continue
            kind = str(item.get("type", item.get("joint_type", ""))).strip().lower().replace("-", "_")
            group = alias_to_group.get(kind)
            if group is None:
                _fail(failures, "LASER-JOINT-01", f"joints[{index}] has unknown joint type '{kind}'; expected finger / tslot / living_hinge.", "E1_datasheet")
                continue
            groups[group].append(item)
    return groups


def _fit_kind(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    text = raw.strip().lower().replace("-", "_").replace(" ", "_")
    if text in PRESS_FIT_NAMES:
        return "press"
    if text in SLIDE_FIT_NAMES:
        return "slide"
    return None


def _check_finger_joints(
    joints: list[dict[str, Any]],
    reference_thickness: float | None,
    kerf: float | None,
    is_acrylic: bool,
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
) -> list[dict[str, Any]]:
    evaluated.update({"LASER-JOINT-01", "LASER-KERF-02", "LASER-JOINT-03", "LASER-JOINT-05"})
    reports: list[dict[str, Any]] = []
    for index, joint in enumerate(joints):
        label = _joint_label(index, joint, "finger")
        report: dict[str, Any] = {"index": index, "name": joint.get("name")}
        thickness = _number(
            joint, ("thickness_mm", "sheet_thickness_mm", "panel_thickness_mm"), f"{label} thickness", "LASER-KERF-03", failures, strictly_positive=True
        )
        report["thickness_mm"] = thickness
        if thickness is not None and reference_thickness is not None and abs(thickness - reference_thickness) > MAX_JOINT_THICKNESS_UNLOCK_MM + EPS:
            _fail(
                failures,
                "LASER-KERF-03",
                f"{label} thickness {thickness:.3f} mm is not locked to the sheet reference {reference_thickness:.3f} mm "
                f"(difference > {MAX_JOINT_THICKNESS_UNLOCK_MM:.1f} mm); the joint was sized on another thickness.",
                "E3_measured",
            )

        # LASER-JOINT-01: finger width scales with sheet thickness; shoulders carry the load.
        finger = _number(joint, ("finger_w_mm", "finger_width_mm", "tab_w_mm"), f"{label} finger width", "LASER-JOINT-01", failures, strictly_positive=True)
        report["finger_w_mm"] = finger
        min_finger = MIN_FINGER_WIDTH_MM
        if thickness is not None:
            min_finger = max(MIN_FINGER_WIDTH_MM, FINGER_WIDTH_THICKNESS_FACTOR * thickness)
        report["min_finger_w_mm"] = round(min_finger, 6)
        if finger is not None and finger < min_finger - EPS:
            _fail(
                failures,
                "LASER-JOINT-01",
                f"{label} finger width {finger:.2f} mm < {min_finger:.2f} mm (>= {FINGER_WIDTH_THICKNESS_FACTOR:.1f}x thickness, "
                f"minimum {MIN_FINGER_WIDTH_MM:.1f} mm); narrow fingers snap out of the plywood.",
                "E2_calc",
            )
        shoulder = _number(joint, ("shoulder_w_mm", "shoulder_mm", "min_shoulder_w_mm"), f"{label} shoulder width", "LASER-JOINT-01", failures, strictly_positive=True)
        report["shoulder_w_mm"] = shoulder
        if shoulder is not None and shoulder < MIN_SHOULDER_MM - EPS:
            _fail(
                failures,
                "LASER-JOINT-01",
                f"{label} shoulder {shoulder:.2f} mm < {MIN_SHOULDER_MM:.1f} mm; corners without a solid shoulder tear out under load.",
                "E2_calc",
            )
        radius = _optional_number(joint, ("inner_corner_r_mm", "inner_r_mm", "corner_r_mm", "relief_r_mm", "dogbone_r_mm"))
        report["inner_corner_r_mm"] = radius
        if is_acrylic:
            if radius is None:
                _fail(failures, "LASER-JOINT-05", f"{label} has no inner_corner_r_mm; the acrylic anti-crack radius R >= {MIN_ACRYLIC_INNER_R_MM:.1f} mm is unverified.", "E1_datasheet")
            elif radius < MIN_ACRYLIC_INNER_R_MM - EPS:
                _fail(
                    failures,
                    "LASER-JOINT-05",
                    f"{label} inner corner R{radius:.2f} mm < R{MIN_ACRYLIC_INNER_R_MM:.1f} mm; sharp internal corners in cast acrylic start cracks at the first assembly.",
                    "E2_calc",
                )
        elif radius is not None and radius < MIN_INNER_RELIEF_R_MM - EPS:
            _warn(warnings, "LASER-JOINT-01", f"{label} inner corner R{radius:.2f} mm has no relief; tabs may not seat fully in slot corners.", "E2_calc")

        # LASER-KERF-02: clearance is what remains after both kerfs; tab offset = 2*kerf - clearance.
        clearance = _number(joint, ("fit_clearance_mm", "clearance_mm", "fit_gap_mm"), f"{label} fit clearance", "LASER-KERF-02", failures)
        report["fit_clearance_mm"] = clearance
        fit = _fit_kind(_value(joint, "fit", "fit_type", "assembly"))
        report["fit"] = fit
        if _value(joint, "fit", "fit_type", "assembly") is not None and fit is None:
            _warn(warnings, "LASER-KERF-02", f"{label} fit '{joint.get('fit', joint.get('fit_type'))}' is neither 'press' nor 'slide'; clearance intent is unverified.", "E1_datasheet")
        compensated = _boolean(joint, ("kerf_compensated", "kerf_compensation", "kerf_applied", "kerf_adjusted"), f"{label} kerf_compensated", "LASER-KERF-02", failures)
        report["kerf_compensated"] = compensated
        if compensated is False:
            _fail(
                failures,
                "LASER-KERF-02",
                f"{label} is drawn at nominal width without kerf compensation; slot grows and tab shrinks by one kerf each, leaving a ~2x kerf rattle.",
                "E1_datasheet",
            )
        if clearance is not None:
            if is_acrylic and clearance < MIN_ACRYLIC_FIT_CLEARANCE_MM - EPS:
                _fail(
                    failures,
                    "LASER-JOINT-03",
                    f"{label} fit clearance {clearance:+.3f} mm < {MIN_ACRYLIC_FIT_CLEARANCE_MM:.2f} mm on cast acrylic; "
                    "an interference fit must never be hammered in (it cracks) - size a sliding clearance.",
                    "E2_calc",
                )
            elif clearance < -EPS:
                _warn(warnings, "LASER-KERF-02", f"{label} declares an interference of {-clearance:.3f} mm; wood joints rely on glue, not on forcing tabs.", "E2_calc")
            if fit == "press":
                if clearance > PRESS_FIT_MAX_CLEARANCE_MM + EPS:
                    _warn(warnings, "LASER-KERF-02", f"{label} is declared 'press' but has {clearance:.3f} mm clearance (> {PRESS_FIT_MAX_CLEARANCE_MM:.2f} mm); it will not hold by friction.", "E2_calc")
            elif fit == "slide":
                if clearance < SLIDE_FIT_MIN_CLEARANCE_MM - EPS:
                    _warn(warnings, "LASER-KERF-02", f"{label} is declared 'slide' but has only {clearance:.3f} mm clearance (< {SLIDE_FIT_MIN_CLEARANCE_MM:.2f} mm); it will jam.", "E2_calc")
                elif clearance > SLIDE_FIT_MAX_CLEARANCE_MM + EPS:
                    _warn(warnings, "LASER-KERF-02", f"{label} sliding clearance {clearance:.3f} mm > {SLIDE_FIT_MAX_CLEARANCE_MM:.2f} mm; the joint will be sloppy.", "E2_calc")
        if is_acrylic and fit == "press":
            _fail(failures, "LASER-JOINT-03", f"{label} declares a press/interference fit on cast acrylic; acrylic needs a clearance fit plus adhesive or fasteners.", "E1_datasheet")
        offset = _optional_number(joint, ("tab_offset_mm", "tab_w_adjust_mm", "kerf_offset_mm"))
        if offset is not None:
            report["tab_offset_mm"] = offset
            if kerf is not None and clearance is not None:
                expected = 2.0 * kerf - clearance
                report["expected_tab_offset_mm"] = round(expected, 6)
                if abs(offset - expected) > MAX_TAB_OFFSET_ERROR_MM + EPS:
                    _fail(
                        failures,
                        "LASER-KERF-02",
                        f"{label} tab offset {offset:.3f} mm disagrees with 2*kerf - clearance = {expected:.3f} mm; "
                        "the fit formula is not applied consistently.",
                        "E2_calc",
                    )
        reports.append(report)
    return reports


def _check_tslot_joints(
    joints: list[dict[str, Any]],
    reference_thickness: float | None,
    is_acrylic: bool,
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
) -> list[dict[str, Any]]:
    evaluated.update({"LASER-JOINT-02", "LASER-JOINT-05"})
    reports: list[dict[str, Any]] = []
    for index, joint in enumerate(joints):
        label = _joint_label(index, joint, "tslot")
        report: dict[str, Any] = {"index": index, "name": joint.get("name")}
        thickness = _number(joint, ("thickness_mm", "sheet_thickness_mm", "panel_thickness_mm"), f"{label} thickness", "LASER-KERF-03", failures, strictly_positive=True)
        report["thickness_mm"] = thickness
        if thickness is not None and reference_thickness is not None and abs(thickness - reference_thickness) > MAX_JOINT_THICKNESS_UNLOCK_MM + EPS:
            _fail(
                failures,
                "LASER-KERF-03",
                f"{label} thickness {thickness:.3f} mm is not locked to the sheet reference {reference_thickness:.3f} mm.",
                "E3_measured",
            )
        nut_w = _number(joint, ("nut_w_mm", "nut_width_mm", "nut_across_flats_mm"), f"{label} nut width", "LASER-JOINT-02", failures, strictly_positive=True)
        nut_t = _number(joint, ("nut_t_mm", "nut_thickness_mm", "nut_height_mm"), f"{label} nut thickness", "LASER-JOINT-02", failures, strictly_positive=True)
        screw_len = _number(joint, ("screw_len_mm", "screw_length_mm"), f"{label} screw length", "LASER-JOINT-02", failures, strictly_positive=True)
        screw_d = _number(joint, ("screw_d_mm", "screw_shaft_d_mm", "shaft_hole_d_mm"), f"{label} shaft hole diameter", "LASER-JOINT-02", failures, strictly_positive=True)
        report.update({"nut_w_mm": nut_w, "nut_t_mm": nut_t, "screw_len_mm": screw_len, "screw_d_mm": screw_d})
        slot_w = _number(joint, ("slot_w_mm", "nut_slot_w_mm", "slot_width_mm"), f"{label} nut slot width", "LASER-JOINT-02", failures, strictly_positive=True)
        slot_d = _number(joint, ("slot_depth_mm", "nut_slot_depth_mm", "pocket_depth_mm"), f"{label} nut slot depth", "LASER-JOINT-02", failures, strictly_positive=True)
        report.update({"slot_w_mm": slot_w, "slot_depth_mm": slot_d})
        if slot_w is not None and nut_w is not None:
            slack = slot_w - nut_w
            report["nut_side_clearance_mm"] = round(slack, 6)
            if slack < TSLOT_MIN_NUT_CLEARANCE_MM - EPS or slack > TSLOT_MAX_NUT_CLEARANCE_MM + EPS:
                _fail(
                    failures,
                    "LASER-JOINT-02",
                    f"{label} nut slot {slot_w:.2f} mm gives {slack:+.2f} mm over the {nut_w:.2f} mm nut "
                    f"(allowed {TSLOT_MIN_NUT_CLEARANCE_MM:.1f} to +{TSLOT_MAX_NUT_CLEARANCE_MM:.1f} mm); the nut jams or tilts.",
                    "E2_calc",
                )
        if slot_d is not None and nut_t is not None and slot_d < nut_t + TSLOT_MIN_POCKET_OVER_NUT_MM - EPS:
            _fail(
                failures,
                "LASER-JOINT-02",
                f"{label} nut slot depth {slot_d:.2f} mm < nut {nut_t:.2f} mm + {TSLOT_MIN_POCKET_OVER_NUT_MM:.1f} mm; the nut cannot sit flush.",
                "E2_calc",
            )
        if slot_d is not None and thickness is not None and slot_d > thickness - 0.5 + EPS:
            _fail(failures, "LASER-JOINT-02", f"{label} nut slot depth {slot_d:.2f} mm leaves < 0.5 mm of the {thickness:.2f} mm panel; the slot wall burns through.", "E2_calc")
        if screw_len is not None and thickness is not None and nut_t is not None:
            reach = screw_len - thickness
            report["screw_beyond_panel_mm"] = round(reach, 6)
            if reach < nut_t - EPS:
                _fail(
                    failures,
                    "LASER-JOINT-02",
                    f"{label} screw M{diameter_text(screw_d)} x {screw_len:.1f} mm protrudes only {reach:.2f} mm past the {thickness:.2f} mm panel "
                    f"and cannot engage the {nut_t:.2f} mm nut.",
                    "E2_calc",
                )
        radius = _optional_number(joint, ("inner_corner_r_mm", "inner_r_mm", "corner_r_mm", "relief_r_mm"))
        report["inner_corner_r_mm"] = radius
        if is_acrylic:
            if radius is None:
                _fail(failures, "LASER-JOINT-05", f"{label} has no inner_corner_r_mm; the acrylic anti-crack radius is unverified.", "E1_datasheet")
            elif radius < MIN_ACRYLIC_INNER_R_MM - EPS:
                _fail(failures, "LASER-JOINT-05", f"{label} inner corner R{radius:.2f} mm < R{MIN_ACRYLIC_INNER_R_MM:.1f} mm on cast acrylic.", "E2_calc")
        reports.append(report)
    return reports


def diameter_text(value: float | None) -> str:
    return f"{value:g}" if value is not None else "?"


def _check_living_hinges(
    joints: list[dict[str, Any]],
    reference_thickness: float | None,
    kerf: float | None,
    grain_angle: float | None,
    is_acrylic: bool,
    is_wood: bool,
    grain_neutral: bool,
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
) -> list[dict[str, Any]]:
    evaluated.update({"LASER-JOINT-04"})
    reports: list[dict[str, Any]] = []
    for index, joint in enumerate(joints):
        label = _joint_label(index, joint, "living_hinge")
        report: dict[str, Any] = {"index": index, "name": joint.get("name")}
        thickness = _optional_number(joint, ("thickness_mm", "sheet_thickness_mm"))
        if thickness is None:
            thickness = reference_thickness
            if thickness is None:
                _fail(failures, "LASER-JOINT-04", f"{label} thickness is unknown (joint and material both unset); bend radius cannot be checked.", "E1_datasheet")
        report["thickness_mm"] = thickness
        if is_acrylic:
            _fail(
                failures,
                "LASER-JOINT-04",
                f"{label} is a cut-through living hinge in cast acrylic; acrylic does not form a living hinge and cracks at the first fold. "
                "Use plywood or a mechanical hinge.",
                "E1_datasheet",
            )
        bend_len = _number(joint, ("bend_len_mm", "bend_length_mm", "hinge_len_mm"), f"{label} bend length", "LASER-JOINT-04", failures, strictly_positive=True)
        width = _number(joint, ("width_mm", "hinge_width_mm"), f"{label} width", "LASER-JOINT-04", failures, strictly_positive=True)
        pitch = _number(joint, ("slit_pitch_mm", "pitch_mm", "kerf_pitch_mm"), f"{label} slit pitch", "LASER-JOINT-04", failures, strictly_positive=True)
        bridge = _number(joint, ("bridge_mm", "bridge_w_mm", "ligament_mm"), f"{label} bridge width", "LASER-JOINT-04", failures, strictly_positive=True)
        report.update({"bend_len_mm": bend_len, "width_mm": width, "slit_pitch_mm": pitch, "bridge_mm": bridge})
        if bridge is not None and bridge < MIN_HINGE_BRIDGE_MM - EPS:
            _fail(
                failures,
                "LASER-JOINT-04",
                f"{label} bridge {bridge:.2f} mm < {MIN_HINGE_BRIDGE_MM:.1f} mm; the alternating bridges carry the whole hinge load and snap on the first fold.",
                "E2_calc",
            )
        if pitch is not None and kerf is not None:
            ligament_mm = pitch - kerf
            report["ligament_between_slits_mm"] = round(ligament_mm, 6)
            if pitch <= kerf + EPS:
                _fail(failures, "LASER-JOINT-04", f"{label} slit pitch {pitch:.2f} mm <= kerf {kerf:.2f} mm; adjacent slits merge and the hinge falls apart.", "E2_calc")
            elif ligament_mm < MIN_HINGE_LIGAMENT_FAIL_MM - EPS:
                _fail(
                    failures,
                    "LASER-JOINT-04",
                    f"{label} remaining ligament (pitch {pitch:.2f} - kerf {kerf:.2f} = {ligament_mm:.2f} mm) < {MIN_HINGE_LIGAMENT_FAIL_MM:.1f} mm; "
                    "slit strips char through or snap immediately.",
                    "E2_calc",
                )
            elif ligament_mm < MIN_HINGE_LIGAMENT_WARN_MM - EPS:
                _warn(
                    warnings,
                    "LASER-JOINT-04",
                    f"{label} remaining ligament {ligament_mm:.2f} mm < recommended {MIN_HINGE_LIGAMENT_WARN_MM:.1f} mm; "
                    "widen slit pitch or verify on a bend coupon to prevent charring/cracking.",
                    "E2_calc",
                )
        if bend_len is not None and pitch is not None and pitch > 0.0:
            slits = int(math.floor(bend_len / pitch))
            report["slit_count"] = slits
            report["slit_pitch_actual_mm"] = round(bend_len / slits, 6) if slits else None
            if slits < MIN_HINGE_SLITS:
                _fail(failures, "LASER-JOINT-04", f"{label} has only {slits} slits along {bend_len:.1f} mm at pitch {pitch:.2f} mm (< {MIN_HINGE_SLITS}); it is not a hinge.", "E2_calc")
        if width is not None and bridge is not None and width - bridge < 1.0:
            _fail(failures, "LASER-JOINT-04", f"{label} slit length width - bridge = {width - bridge:.2f} mm < 1.0 mm; nothing is left to cut.", "E2_calc")
        radius = _optional_number(joint, ("bend_radius_mm", "min_bend_radius_mm", "bend_r_mm"))
        report["bend_radius_mm"] = radius
        if radius is None:
            _warn(warnings, "LASER-JOINT-04", f"{label} declares no bend radius; the hinge geometry is not tied to a target curvature.", "E1_datasheet")
        elif thickness is not None and radius < HINGE_BEND_RADIUS_FACTOR * thickness - EPS:
            _fail(
                failures,
                "LASER-JOINT-04",
                f"{label} bend radius R{radius:.2f} mm < {HINGE_BEND_RADIUS_FACTOR:.1f}x thickness ({HINGE_BEND_RADIUS_FACTOR * thickness:.2f} mm); "
                "the ligaments are over-strained and break.",
                "E2_calc",
            )

        # LASER-MAT-02: slit direction relative to the face-grain.
        if is_wood:
            evaluated.add("LASER-MAT-02")
            deviation = None
            explicit = _optional_number(joint, ("slit_to_grain_angle_deg", "slit_grain_angle_deg", "grain_alignment_deg"))
            slit_angle = _optional_number(joint, ("slit_angle_deg", "slit_orientation_deg"))
            if explicit is not None:
                deviation = abs(explicit) % 180.0
            elif slit_angle is not None and grain_angle is not None:
                deviation = abs(slit_angle - grain_angle) % 180.0
            else:
                _warn(warnings, "LASER-MAT-02", f"{label} does not declare its slit-to-grain angle; grain alignment is unverified.", "E1_datasheet")
            if deviation is not None:
                deviation = min(deviation, 180.0 - deviation)
                report["slit_to_grain_deviation_deg"] = round(deviation, 6)
                if not grain_neutral and deviation > MAX_SOLID_WOOD_GRAIN_DEVIATION_DEG + EPS:
                    _warn(
                        warnings,
                        "LASER-MAT-02",
                        f"{label} slits run {deviation:.0f} deg across the solid-wood grain; across-grain kerfing loses flexibility and cracks. "
                        "Rotate the part or use plywood.",
                        "E1_datasheet",
                    )
        reports.append(report)
    return reports


# --------------------------------------------------------------------------
# Nesting
# --------------------------------------------------------------------------

def _panel_geometry(panel: Any, label: str, warnings: list[str]) -> tuple[float, float, float, float] | None:
    if not isinstance(panel, dict):
        _warn(warnings, "LASER-NEST-03", f"{label} is not an object and is skipped.", "E1_datasheet")
        return None
    x = _optional_number(panel, ("x_mm", "x", "x0_mm"))
    y = _optional_number(panel, ("y_mm", "y", "y0_mm"))
    w = _optional_number(panel, ("w_mm", "width_mm", "w"))
    h = _optional_number(panel, ("h_mm", "height_mm", "h"))
    if x is None or y is None or w is None or h is None:
        _warn(warnings, "LASER-NEST-03", f"{label} lacks x_mm/y_mm/w_mm/h_mm; its spacing and margin cannot be verified.", "E1_datasheet")
        return None
    return x, y, w, h


def _panel_name(panel: Any, index: int) -> str:
    if isinstance(panel, dict):
        name = panel.get("name", panel.get("id"))
        if isinstance(name, str) and name.strip():
            return name.strip()
    return f"panel[{index}]"


def rect_gap_mm(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    """Clearance between two axis-aligned [x, y, w, h] rectangles (0 when overlapping)."""
    dx = max(a[0] - (b[0] + b[2]), b[0] - (a[0] + a[2]), 0.0)
    dy = max(a[1] - (b[1] + b[3]), b[1] - (a[1] + a[3]), 0.0)
    return math.hypot(dx, dy)


def _check_panel_spacing(
    panels: list[tuple[str, tuple[float, float, float, float]]],
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
    *, 
    panel_polys: dict[str, list[tuple[float, float]]] | None = None,
) -> dict[str, Any]:
    evaluated.add("LASER-NEST-03")
    gaps: list[dict[str, Any]] = []
    for i in range(len(panels)):
        name_a, rect_a = panels[i]
        for j in range(i + 1, len(panels)):
            name_b, rect_b = panels[j]
            gap = rect_gap_mm(rect_a, rect_b)
            if gap < MIN_PANEL_SPACING_MM - EPS and panel_polys and name_a in panel_polys and name_b in panel_polys:
                poly_a = panel_polys[name_a]
                poly_b = panel_polys[name_b]
                box_a = [rect_a[0], rect_a[1], rect_a[0] + rect_a[2], rect_a[1] + rect_a[3]]
                box_b = [rect_b[0], rect_b[1], rect_b[0] + rect_b[2], rect_b[1] + rect_b[3]]
                if (
                    _polygons_overlap(poly_a, box_a, poly_b, box_b, tol=SVG_OVERLAP_TOL_MM)
                    or _point_in_polygon_ray(poly_a[0], poly_b)
                    or _point_in_polygon_ray(poly_b[0], poly_a)
                ):
                    gap = 0.0
                else:
                    gap = _polygon_min_boundary_dist(poly_a, poly_b)
            gaps.append({"a": name_a, "b": name_b, "gap_mm": round(gap, 6)})
    below = [item for item in gaps if item["gap_mm"] < MIN_PANEL_SPACING_MM - EPS]
    worst = min((item["gap_mm"] for item in gaps), default=None)
    if len(panels) < 2:
        _warn(warnings, "LASER-NEST-03", "Fewer than two panels with geometry; panel-to-panel spacing is unverified.", "E1_datasheet")
    elif below:
        pair_summary = ", ".join(f"{item['a']}|{item['b']}" for item in below[:4])
        _fail(
            failures,
            "LASER-NEST-03",
            f"{len(below)} panel pair(s) are closer than {MIN_PANEL_SPACING_MM:.1f} mm "
            f"(worst {worst:.3f} mm: {pair_summary}); "
            "shared or touching outlines double-cut, burn and drop parts.",
            "E2_calc",
        )
    return {"panel_count": len(panels), "min_panel_gap_mm": worst, "pairs_below_min": below}


def _check_bed_margin(
    panels: list[tuple[str, tuple[float, float, float, float]]],
    bed: tuple[float, float] | None,
    margin_declared: float | None,
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
    evidence: str,
) -> dict[str, Any]:
    evaluated.add("LASER-NEST-04")
    report: dict[str, Any] = {"bed_mm": list(bed) if bed else None, "margin_mm": margin_declared}
    if margin_declared is not None and margin_declared < MIN_BED_MARGIN_MM - EPS:
        _fail(
            failures,
            "LASER-NEST-04",
            f"Declared bed margin {margin_declared:.2f} mm < {MIN_BED_MARGIN_MM:.1f} mm; the usable area excludes rails, clamps and the honeycomb edge.",
            "E1_datasheet",
        )
    elif margin_declared is None:
        _warn(warnings, "LASER-NEST-04", f"nesting.margin_mm is not declared; geometry is checked against the default {MIN_BED_MARGIN_MM:.1f} mm.", "E1_datasheet")
    if bed is None:
        _warn(warnings, "LASER-NEST-04", "No bed size (nesting.bed_mm or machine.bed_mm); the margin cannot be verified.", "E1_datasheet")
        return report
    margin = max(margin_declared or 0.0, MIN_BED_MARGIN_MM)
    outside: list[dict[str, Any]] = []
    for name, (x, y, w, h) in panels:
        violations = []
        if x < margin - EPS:
            violations.append(f"left {x:.2f} mm")
        if y < margin - EPS:
            violations.append(f"bottom {y:.2f} mm")
        if x + w > bed[0] - margin + EPS:
            violations.append(f"right {bed[0] - x - w:.2f} mm")
        if y + h > bed[1] - margin + EPS:
            violations.append(f"top {bed[1] - y - h:.2f} mm")
        if violations:
            outside.append({"panel": name, "margins": violations})
    report["panels_outside_usable_area"] = outside
    if outside:
        outside_summary = "; ".join(
            f"{item['panel']}: {', '.join(item['margins'])}" for item in outside[:4]
        )
        _fail(
            failures,
            "LASER-NEST-04",
            f"{len(outside)} panel(s) leave < {margin:.1f} mm to the bed edge "
            f"({outside_summary}).",
            evidence,
        )
    return report


# --------------------------------------------------------------------------
# SVG parsing & 2D geometric audit (pure Python stdlib)
# --------------------------------------------------------------------------

def _normalize_color(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    text = raw.strip().lower()
    if not text or text == "none":
        return None
    if text in SVG_NAMED_COLORS:
        return SVG_NAMED_COLORS[text]
    if re.fullmatch(r"#[0-9a-f]{3}", text):
        return "#" + "".join(ch * 2 for ch in text[1:])
    if re.fullmatch(r"#[0-9a-f]{6}", text):
        return text
    return None


Affine2D = tuple[float, float, float, float, float, float]  # (a, b, c, d, e, f)
IDENTITY_2D: Affine2D = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _mul_affine(m1: Affine2D, m2: Affine2D) -> Affine2D:
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    )


def _apply_affine(m: Affine2D, pt: tuple[float, float]) -> tuple[float, float]:
    a, b, c, d, e, f = m
    x, y = pt
    return (a * x + c * y + e, b * x + d * y + f)


def _parse_svg_transform(raw: str | None) -> Affine2D:
    if not raw or not raw.strip():
        return IDENTITY_2D
    mat = IDENTITY_2D
    for name, arg_str in SVG_TRANSFORM_RE.findall(raw):
        nums = [float(v) for v in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", arg_str)]
        op = name.lower()
        step: Affine2D = IDENTITY_2D
        if op == "translate" and len(nums) >= 1:
            tx = nums[0]
            ty = nums[1] if len(nums) >= 2 else 0.0
            step = (1.0, 0.0, 0.0, 1.0, tx, ty)
        elif op == "scale" and len(nums) >= 1:
            sx = nums[0]
            sy = nums[1] if len(nums) >= 2 else sx
            step = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif op == "rotate" and len(nums) >= 1:
            rad = math.radians(nums[0])
            ca, sa = math.cos(rad), math.sin(rad)
            if len(nums) >= 3:
                cx, cy = nums[1], nums[2]
                step = _mul_affine(
                    (1.0, 0.0, 0.0, 1.0, cx, cy),
                    _mul_affine((ca, sa, -sa, ca, 0.0, 0.0), (1.0, 0.0, 0.0, 1.0, -cx, -cy)),
                )
            else:
                step = (ca, sa, -sa, ca, 0.0, 0.0)
        elif op == "matrix" and len(nums) == 6:
            step = (nums[0], nums[1], nums[2], nums[3], nums[4], nums[5])
        mat = _mul_affine(mat, step)
    return mat


def _sample_cubic(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    steps: int = 8,
) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in range(1, steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = (mt**3) * p0[0] + 3 * (mt**2) * t * p1[0] + 3 * mt * (t**2) * p2[0] + (t**3) * p3[0]
        y = (mt**3) * p0[1] + 3 * (mt**2) * t * p1[1] + 3 * mt * (t**2) * p2[1] + (t**3) * p3[1]
        pts.append((x, y))
    return pts


def parse_path_d(d: str) -> tuple[list[tuple[float, float]], bool, bool]:
    """Parse an SVG path into ordered points, closed flag and parsed flag (M/L/H/V/Z/A/C/Q)."""
    tokens = SVG_PATH_TOKEN_RE.findall(d)
    points: list[tuple[float, float]] = []
    closed = False
    parsed = True
    index = 0
    command: str | None = None
    x = y = 0.0
    start = (0.0, 0.0)
    arity = {"M": 2, "L": 2, "H": 1, "V": 1, "A": 7, "C": 6, "Q": 4, "Z": 0}

    def take(count: int) -> list[float] | None:
        nonlocal index
        values = []
        for _ in range(count):
            if index >= len(tokens) or not _is_number_token(tokens[index]):
                return None
            values.append(float(tokens[index]))
            index += 1
        return values

    while index < len(tokens):
        token = tokens[index]
        if _is_number_token(token):
            if command is None:
                parsed = False
                break
            command = {"M": "L", "m": "l"}.get(command, command)
        else:
            command = token
            index += 1
            if command in ("Z", "z"):
                closed = True
                x, y = start
                continue
        upper = command.upper()
        if upper not in arity:
            parsed = False
            break
        values = take(arity[upper])
        if values is None:
            parsed = False
            break
        relative = command.islower()
        if upper == "H":
            x = values[0] + (x if relative else 0.0)
            points.append((x, y))
        elif upper == "V":
            y = values[0] + (y if relative else 0.0)
            points.append((x, y))
        elif upper in ("M", "L"):
            nx = values[0] + (x if relative else 0.0)
            ny = values[1] + (y if relative else 0.0)
            x, y = nx, ny
            if upper == "M":
                start = (x, y)
            points.append((x, y))
        elif upper == "A":
            ex = values[5] + (x if relative else 0.0)
            ey = values[6] + (y if relative else 0.0)
            points.append(((x + ex) * 0.5, (y + ey) * 0.5))
            x, y = ex, ey
            points.append((x, y))
        elif upper == "Q":
            base_x, base_y = (x, y) if relative else (0.0, 0.0)
            cx1, cy1 = values[0] + base_x, values[1] + base_y
            ex, ey = values[2] + base_x, values[3] + base_y
            for i in range(1, 7):
                t = i / 6.0
                mt = 1.0 - t
                points.append((mt * mt * x + 2 * mt * t * cx1 + t * t * ex, mt * mt * y + 2 * mt * t * cy1 + t * t * ey))
            x, y = ex, ey
        else:  # C: sample cubic Bezier curve
            base_x, base_y = (x, y) if relative else (0.0, 0.0)
            p1 = (values[0] + base_x, values[1] + base_y)
            p2 = (values[2] + base_x, values[3] + base_y)
            p3 = (values[4] + base_x, values[5] + base_y)
            points.extend(_sample_cubic((x, y), p1, p2, p3, steps=8))
            x, y = p3
    return points, closed, parsed


def _is_number_token(token: str) -> bool:
    return bool(re.fullmatch(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", token))


def _attr_float(element: ET.Element, *names: str) -> float | None:
    for name in names:
        raw = element.get(name)
        if raw is not None:
            value = _as_float(raw.strip())
            if value is not None:
                return value
    return None


def _discretize_ellipse(cx: float, cy: float, rx: float, ry: float, segments: int = 32) -> list[tuple[float, float]]:
    return [
        (cx + rx * math.cos(2.0 * math.pi * i / segments), cy + ry * math.sin(2.0 * math.pi * i / segments))
        for i in range(segments)
    ]


def _element_geometry(element: ET.Element, tag: str) -> tuple[list[tuple[float, float]], bool, bool] | None:
    """Return (ordered_points, closed, parsed) for a drawable SVG element."""
    if tag == "path":
        d = element.get("d", "")
        return parse_path_d(d)
    if tag == "circle":
        cx = _attr_float(element, "cx") or 0.0
        cy = _attr_float(element, "cy") or 0.0
        r = _attr_float(element, "r")
        if r is None or r <= 0.0:
            return [], True, False
        return _discretize_ellipse(cx, cy, r, r, 32), True, True
    if tag == "ellipse":
        cx = _attr_float(element, "cx") or 0.0
        cy = _attr_float(element, "cy") or 0.0
        rx = _attr_float(element, "rx")
        ry = _attr_float(element, "ry")
        if rx is None or ry is None or rx <= 0.0 or ry <= 0.0:
            return [], True, False
        return _discretize_ellipse(cx, cy, rx, ry, 32), True, True
    if tag == "rect":
        x = _attr_float(element, "x") or 0.0
        y = _attr_float(element, "y") or 0.0
        w = _attr_float(element, "width")
        h = _attr_float(element, "height")
        if w is None or h is None or w < 0.0 or h < 0.0:
            return [], True, False
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], True, True
    if tag == "line":
        pts = [(_attr_float(element, "x1") or 0.0, _attr_float(element, "y1") or 0.0), (_attr_float(element, "x2") or 0.0, _attr_float(element, "y2") or 0.0)]
        return pts, False, True
    raw_points = element.get("points")
    if tag in ("polyline", "polygon") and raw_points:
        numbers = [float(item) for item in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", raw_points)]
        pts = list(zip(numbers[0::2], numbers[1::2]))
        if tag == "polygon":
            return pts, True, True
        return pts, False, True
    return None


def _stroke_of(element: ET.Element) -> str | None:
    color = _normalize_color(element.get("stroke"))
    if color is None:
        style = element.get("style", "")
        match = SVG_STYLE_STROKE_RE.search(style)
        if match:
            color = _normalize_color(match.group(1))
    return color


def _walk_svg(
    element: ET.Element,
    stroke: str | None,
    panel: str | None,
    output: list[dict[str, Any]],
    hinge_zone: bool = False,
    transform: Affine2D = IDENTITY_2D,
) -> None:
    tag = element.tag.rsplit("}", 1)[-1].lower()
    stroke = _stroke_of(element) or stroke
    panel = element.get("data-panel") or panel
    local_tf = _parse_svg_transform(element.get("transform"))
    cur_tf = _mul_affine(transform, local_tf)
    is_hinge = hinge_zone or (
        str(element.get("data-hinge-zone", "")).strip().lower() in {"true", "1", "yes"}
        or str(element.get("data-layer", "")).strip().lower() == "hinge_zone"
    )
    element_id = element.get("id")
    if panel is None and element_id:
        for prefix in ("panel-", "inner-", "outer-", "engrave-", "hinge-"):
            if element_id.startswith(prefix):
                panel = element_id[len(prefix):]
                break
    if tag in SVG_CUT_TAGS:
        geometry = _element_geometry(element, tag)
        if geometry is not None:
            pts, closed, parsed = geometry
            if cur_tf != IDENTITY_2D and pts:
                pts = [_apply_affine(cur_tf, p) for p in pts]
            geometry = (pts, closed, parsed)
        output.append({
            "tag": tag,
            "stroke": stroke,
            "panel": panel,
            "hinge_zone": is_hinge,
            "geometry": geometry,
            "order": len(output),
            "id": element_id,
        })
    elif tag == "text":
        text_color = _normalize_color(element.get("fill")) or stroke
        if SVG_LAYER_CLASSES.get(text_color or "", None) == "engrave":
            output.append({
                "tag": "text",
                "stroke": text_color,
                "panel": panel,
                "hinge_zone": False,
                "geometry": None,
                "order": len(output),
                "id": element_id,
            })
    for child in element:
        _walk_svg(child, stroke, panel, output, hinge_zone=is_hinge, transform=cur_tf)


# --- 2D Computational Geometry Helpers (pure stdlib) ---

def _clean_polygon(pts: list[tuple[float, float]], tol: float = 1e-6) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for p in pts:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > tol:
            out.append(p)
    if len(out) > 1 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) <= tol:
        out.pop()
    return out


def _bbox_disjoint(b1: list[float], b2: list[float], pad: float = 0.0) -> bool:
    return (
        b1[2] < b2[0] - pad
        or b2[2] < b1[0] - pad
        or b1[3] < b2[1] - pad
        or b2[3] < b1[1] - pad
    )


def _point_to_segment_dist(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    px, py = p
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    len2 = dx * dx + dy * dy
    if len2 <= 1e-18:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / len2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _point_to_polygon_boundary_dist(p: tuple[float, float], poly: list[tuple[float, float]]) -> float:
    n = len(poly)
    if n < 2:
        return float("inf")
    best = float("inf")
    for i in range(n):
        d = _point_to_segment_dist(p, poly[i], poly[(i + 1) % n])
        if d < best:
            best = d
    return best


def _point_in_polygon_ray(p: tuple[float, float], poly: list[tuple[float, float]]) -> bool:
    x, y = p
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-30) + xi):
            inside = not inside
        j = i
    return inside


def _point_in_polygon_status(p: tuple[float, float], poly: list[tuple[float, float]], tol: float = SVG_BOUNDARY_TOL_MM) -> str:
    """Return 'on_boundary', 'inside', or 'outside' relative to closed polygon."""
    if len(poly) < 3:
        return "outside"
    if _point_to_polygon_boundary_dist(p, poly) <= tol:
        return "on_boundary"
    return "inside" if _point_in_polygon_ray(p, poly) else "outside"


def _segments_properly_cross(
    a1: tuple[float, float],
    a2: tuple[float, float],
    b1: tuple[float, float],
    b2: tuple[float, float],
    tol: float = 1e-4,
) -> bool:
    """True when open segments (a1, a2) and (b1, b2) cross strictly in their interiors."""
    ax, ay = a2[0] - a1[0], a2[1] - a1[1]
    bx, by = b2[0] - b1[0], b2[1] - b1[1]
    denom = ax * by - ay * bx
    if abs(denom) <= 1e-12:
        return False
    cx, cy = b1[0] - a1[0], b1[1] - a1[1]
    t = (cx * by - cy * bx) / denom
    u = (cx * ay - cy * ax) / denom
    if not (0.0 < t < 1.0 and 0.0 < u < 1.0):
        return False
    len_a = math.hypot(ax, ay)
    len_b = math.hypot(bx, by)
    if min(t, 1.0 - t) * len_a <= tol or min(u, 1.0 - u) * len_b <= tol:
        return False
    return True


def _sample_shape_points(pts: list[tuple[float, float]], closed: bool) -> list[tuple[float, float]]:
    """Vertices plus edge midpoints (and centroid for closed shapes) for robust containment/overlap tests."""
    if not pts:
        return []
    samples = list(pts)
    n = len(pts)
    edge_count = n if closed else max(0, n - 1)
    for i in range(edge_count):
        p0, p1 = pts[i], pts[(i + 1) % n]
        samples.append(((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5))
    if closed and n >= 3:
        samples.append((sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n))
    return samples


def _polygons_overlap(
    poly_a: list[tuple[float, float]],
    bbox_a: list[float],
    poly_b: list[tuple[float, float]],
    bbox_b: list[float],
    tol: float = SVG_OVERLAP_TOL_MM,
) -> bool:
    """True when two closed polygons destructively intersect (boundary crossing).

    Strictly concentric / nested cutouts with zero boundary crossing (e.g. a washer
    ring or a sub-coupon cut inside a calibration card) are allowed.
    """
    if len(poly_a) < 3 or len(poly_b) < 3:
        return False
    if _bbox_disjoint(bbox_a, bbox_b, pad=-tol):
        return False
    na, nb = len(poly_a), len(poly_b)
    for i in range(na):
        a1, a2 = poly_a[i], poly_a[(i + 1) % na]
        for j in range(nb):
            b1, b2 = poly_b[j], poly_b[(j + 1) % nb]
            if _segments_properly_cross(a1, a2, b1, b2, tol=tol):
                return True
    # Check boundary points (vertices + edge midpoints, NOT interior centroid) so concentric rings pass
    def _boundary_pts(poly: list[tuple[float, float]]) -> list[tuple[float, float]]:
        n = len(poly)
        pts = list(poly)
        for k in range(n):
            p0, p1 = poly[k], poly[(k + 1) % n]
            pts.append(((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5))
        return pts

    statuses_a = [_point_in_polygon_status(pt, poly_b, tol=tol) for pt in _boundary_pts(poly_a)]
    if "inside" in statuses_a and "outside" in statuses_a:
        return True
    statuses_b = [_point_in_polygon_status(pt, poly_a, tol=tol) for pt in _boundary_pts(poly_b)]
    if "inside" in statuses_b and "outside" in statuses_b:
        return True
    return False


def _polyline_overlaps_polygon(
    line_pts: list[tuple[float, float]],
    bbox_l: list[float],
    poly: list[tuple[float, float]],
    bbox_p: list[float],
    tol: float = SVG_OVERLAP_TOL_MM,
) -> bool:
    """True when an open slit/polyline crosses the boundary of a closed cutout."""
    if len(line_pts) < 2 or len(poly) < 3:
        return False
    if _bbox_disjoint(bbox_l, bbox_p, pad=-tol):
        return False
    np = len(poly)
    for i in range(len(line_pts) - 1):
        a1, a2 = line_pts[i], line_pts[i + 1]
        for j in range(np):
            if _segments_properly_cross(a1, a2, poly[j], poly[(j + 1) % np], tol=tol):
                return True
    return False


def _polygon_area_mm2(poly: list[tuple[float, float]]) -> float:
    """Shoelace area of a 2D closed polygon in mm^2."""
    n = len(poly)
    if n < 3:
        return 0.0
    acc = 0.0
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        acc += x1 * y2 - x2 * y1
    return abs(acc) * 0.5


def _path_length_mm(poly: list[tuple[float, float]], closed: bool) -> float:
    """Total polyline/polygon perimeter length in mm."""
    n = len(poly)
    if n < 2:
        return 0.0
    total = 0.0
    edge_count = n if closed else n - 1
    for i in range(edge_count):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        total += math.hypot(x2 - x1, y2 - y1)
    return total


def _parse_svg_length_mm(raw: str | None) -> float | None:
    if not raw:
        return None
    text = raw.strip().lower()
    if text.endswith("mm"):
        return _as_float(text[:-2].strip())
    if text.endswith("cm"):
        val = _as_float(text[:-2].strip())
        return val * 10.0 if val is not None else None
    if text.endswith("in"):
        val = _as_float(text[:-2].strip())
        return val * 25.4 if val is not None else None
    return _as_float(text)


def _parse_svg_bed_mm(root: ET.Element) -> list[float] | None:
    """Extract [width_mm, height_mm] from SVG viewBox or width/height attributes."""
    w = _parse_svg_length_mm(root.get("width"))
    h = _parse_svg_length_mm(root.get("height"))
    if w is not None and h is not None and w > 0.0 and h > 0.0:
        return [round(w, 3), round(h, 3)]
    vb = root.get("viewBox")
    if vb:
        nums = [float(v) for v in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", vb)]
        if len(nums) == 4 and nums[2] > 0.0 and nums[3] > 0.0:
            return [round(nums[2], 3), round(nums[3], 3)]
    return None


def _polygon_min_boundary_dist(
    poly_a: list[tuple[float, float]],
    poly_b: list[tuple[float, float]],
) -> float:
    """Minimum Euclidean distance between the boundaries of two closed polygons."""
    best = float("inf")
    na, nb = len(poly_a), len(poly_b)
    if na < 2 or nb < 2:
        return best
    for i in range(na):
        p = poly_a[i]
        mid = ((p[0] + poly_a[(i + 1) % na][0]) * 0.5, (p[1] + poly_a[(i + 1) % na][1]) * 0.5)
        for sample in (p, mid):
            d = _point_to_polygon_boundary_dist(sample, poly_b)
            if d < best:
                best = d
    for j in range(nb):
        q = poly_b[j]
        mid = ((q[0] + poly_b[(j + 1) % nb][0]) * 0.5, (q[1] + poly_b[(j + 1) % nb][1]) * 0.5)
        for sample in (q, mid):
            d = _point_to_polygon_boundary_dist(sample, poly_a)
            if d < best:
                best = d
    return best


def _evaluate_svg_geometry_rules(
    elements: list[dict[str, Any]],
    *,
    thickness_mm: float | None = None,
) -> dict[str, Any]:
    """Run true 2D geometric checks: SVG-CONTAIN-01, SVG-OPEN-SLOT-01, SVG-OVERLAP-01, SVG-LIGAMENT-01."""
    outers = [item for item in elements if item["layer"] == "outer_cut" and item["closed"] and len(item["poly"]) >= 3]
    inners = [item for item in elements if item["layer"] == "inner_cut" and len(item["poly"]) >= 2]

    contain_violations: list[dict[str, Any]] = []
    open_slot_violations: list[dict[str, Any]] = []
    overlap_violations: list[dict[str, Any]] = []
    ligament_violations: list[dict[str, Any]] = []
    ligament_warnings: list[dict[str, Any]] = []

    lig_fail_mm = (
        max(float(thickness_mm), SVG_LIGAMENT_FAIL_DEFAULT_MM)
        if thickness_mm is not None and thickness_mm > 0.0
        else SVG_LIGAMENT_FAIL_DEFAULT_MM
    )
    lig_warn_mm = (
        max(1.5 * float(thickness_mm), SVG_LIGAMENT_WARN_DEFAULT_MM)
        if thickness_mm is not None and thickness_mm > 0.0
        else SVG_LIGAMENT_WARN_DEFAULT_MM
    )

    if outers and inners:
        outers_by_panel: dict[str, list[dict[str, Any]]] = {}
        for o in outers:
            if o["panel"]:
                outers_by_panel.setdefault(o["panel"], []).append(o)

        for inner in inners:
            panel = inner["panel"]
            candidates = outers_by_panel.get(panel, []) if panel else []
            if not candidates:
                candidates = [o for o in outers if not _bbox_disjoint(inner["bbox"], o["bbox"], pad=1.0)]
                if not candidates:
                    candidates = outers

            samples = _sample_shape_points(inner["poly"], closed=inner["closed"])
            best_outer = None
            best_inside_ratio = -1.0
            best_statuses: list[str] = []
            best_crosses = False

            for outer in candidates:
                opoly = outer["poly"]
                statuses = [_point_in_polygon_status(pt, opoly, tol=SVG_BOUNDARY_TOL_MM) for pt in samples]
                inside_or_on = sum(1 for s in statuses if s in ("inside", "on_boundary"))
                ratio = inside_or_on / max(1, len(statuses))
                crosses = False
                if not _bbox_disjoint(inner["bbox"], outer["bbox"], pad=SVG_BOUNDARY_TOL_MM):
                    ipoly = inner["poly"]
                    ni = len(ipoly) if inner["closed"] else len(ipoly) - 1
                    no = len(opoly)
                    for i in range(ni):
                        a1, a2 = ipoly[i], ipoly[(i + 1) % len(ipoly)]
                        for j in range(no):
                            if _segments_properly_cross(a1, a2, opoly[j], opoly[(j + 1) % no], tol=SVG_BOUNDARY_TOL_MM):
                                crosses = True
                                break
                        if crosses:
                            break
                if ratio > best_inside_ratio or (ratio == best_inside_ratio and crosses and not best_crosses):
                    best_inside_ratio = ratio
                    best_outer = outer
                    best_statuses = statuses
                    best_crosses = crosses

            outside_pts = [pt for pt, st in zip(samples, best_statuses) if st == "outside"]
            inside_pts = [pt for pt, st in zip(samples, best_statuses) if st == "inside"]

            if inner["closed"]:
                if best_crosses or (outside_pts and inside_pts):
                    open_slot_violations.append(
                        {
                            "rule": "SVG-OPEN-SLOT-01",
                            "panel": panel or (best_outer["panel"] if best_outer else None),
                            "inner_order": inner["order"],
                            "outer_order": best_outer["order"] if best_outer else None,
                            "bbox": [round(v, 3) for v in inner["bbox"]],
                            "outside_point_count": len(outside_pts),
                            "detail": "Closed inner cut crosses/pierces outer perimeter edge; merge as an open notch in the outer outline.",
                        }
                    )
                elif outside_pts:
                    contain_violations.append(
                        {
                            "rule": "SVG-CONTAIN-01",
                            "panel": panel,
                            "inner_order": inner["order"],
                            "bbox": [round(v, 3) for v in inner["bbox"]],
                            "outside_point_count": len(outside_pts),
                            "detail": "Closed inner cut floats outside all outer panel outlines.",
                        }
                    )
                elif best_outer is not None and not inner["hinge_zone"]:
                    min_lig = _polygon_min_boundary_dist(inner["poly"], best_outer["poly"])
                    if min_lig > SVG_BOUNDARY_TOL_MM:
                        if min_lig < lig_fail_mm - EPS:
                            ligament_violations.append(
                                {
                                    "rule": "SVG-LIGAMENT-01",
                                    "panel": panel or best_outer["panel"],
                                    "inner_order": inner["order"],
                                    "outer_order": best_outer["order"],
                                    "min_ligament_mm": round(min_lig, 3),
                                    "threshold_mm": round(lig_fail_mm, 3),
                                    "bbox": [round(v, 3) for v in inner["bbox"]],
                                    "detail": (
                                        f"Minimum web/ligament {min_lig:.2f} mm between inner cutout and outer edge "
                                        f"< {lig_fail_mm:.2f} mm; thin wood/acrylic strip will char or snap during cutting/assembly."
                                    ),
                                }
                            )
                        elif min_lig < lig_warn_mm - EPS:
                            ligament_warnings.append(
                                {
                                    "rule": "SVG-LIGAMENT-01",
                                    "panel": panel or best_outer["panel"],
                                    "inner_order": inner["order"],
                                    "outer_order": best_outer["order"],
                                    "min_ligament_mm": round(min_lig, 3),
                                    "threshold_mm": round(lig_warn_mm, 3),
                                    "bbox": [round(v, 3) for v in inner["bbox"]],
                                    "detail": (
                                        f"Narrow web/ligament {min_lig:.2f} mm between inner cutout and outer edge "
                                        f"(< recommended {lig_warn_mm:.2f} mm); consider widening the border or opening the slot to the edge."
                                    ),
                                }
                            )
            else:
                if outside_pts:
                    contain_violations.append(
                        {
                            "rule": "SVG-CONTAIN-01",
                            "panel": panel,
                            "inner_order": inner["order"],
                            "hinge_zone": inner["hinge_zone"],
                            "bbox": [round(v, 3) for v in inner["bbox"]],
                            "outside_point_count": len(outside_pts),
                            "detail": "Open inner cut / living-hinge slit extends outside its owning outer outline.",
                        }
                    )

    closed_inners = [item for item in inners if item["closed"] and len(item["poly"]) >= 3]
    open_inners = [item for item in inners if not item["closed"] and len(item["poly"]) >= 2]

    for i in range(len(closed_inners)):
        a = closed_inners[i]
        for j in range(i + 1, len(closed_inners)):
            b = closed_inners[j]
            if a["panel"] and b["panel"] and a["panel"] != b["panel"]:
                continue
            if a["key"] == b["key"]:
                continue
            if _polygons_overlap(a["poly"], a["bbox"], b["poly"], b["bbox"], tol=SVG_OVERLAP_TOL_MM):
                overlap_violations.append(
                    {
                        "rule": "SVG-OVERLAP-01",
                        "kind": "closed_vs_closed",
                        "panel": a["panel"] or b["panel"],
                        "a_order": a["order"],
                        "b_order": b["order"],
                        "a_bbox": [round(v, 3) for v in a["bbox"]],
                        "b_bbox": [round(v, 3) for v in b["bbox"]],
                    }
                )

    for slit in open_inners:
        for closed_cut in closed_inners:
            if slit["panel"] and closed_cut["panel"] and slit["panel"] != closed_cut["panel"]:
                continue
            if _polyline_overlaps_polygon(slit["poly"], slit["bbox"], closed_cut["poly"], closed_cut["bbox"], tol=SVG_OVERLAP_TOL_MM):
                overlap_violations.append(
                    {
                        "rule": "SVG-OVERLAP-01",
                        "kind": "hinge_slit_vs_closed",
                        "panel": slit["panel"] or closed_cut["panel"],
                        "a_order": slit["order"],
                        "b_order": closed_cut["order"],
                        "a_bbox": [round(v, 3) for v in slit["bbox"]],
                        "b_bbox": [round(v, 3) for v in closed_cut["bbox"]],
                    }
                )

    lig_status = (
        "FAIL"
        if ligament_violations
        else ("WARN" if ligament_warnings else ("PASS" if outers and closed_inners else "NOT_EVALUATED"))
    )

    return {
        "contain_violations": contain_violations,
        "open_slot_violations": open_slot_violations,
        "overlap_violations": overlap_violations,
        "ligament_violations": ligament_violations,
        "ligament_warnings": ligament_warnings,
        "contain_violation_count": len(contain_violations),
        "open_slot_violation_count": len(open_slot_violations),
        "overlap_violation_count": len(overlap_violations),
        "ligament_violation_count": len(ligament_violations),
        "ligament_warning_count": len(ligament_warnings),
        "ligament_thresholds_mm": {"fail_mm": round(lig_fail_mm, 3), "warn_mm": round(lig_warn_mm, 3)},
        "geometry_rule_coverage": {
            "SVG-CONTAIN-01": "FAIL" if contain_violations else ("PASS" if outers and inners else "NOT_EVALUATED"),
            "SVG-OPEN-SLOT-01": "FAIL" if open_slot_violations else ("PASS" if outers and closed_inners else "NOT_EVALUATED"),
            "SVG-OVERLAP-01": "FAIL" if overlap_violations else ("PASS" if len(inners) >= 2 else "NOT_EVALUATED"),
            "SVG-LIGAMENT-01": lig_status,
        },
    }


def analyze_nesting_svg(svg_path: Path, *, thickness_mm: float | None = None) -> dict[str, Any]:
    """Parse a nesting SVG and return classified cut elements, geometry audit, and derived facts.

    Returns ``{"ok", "error", "elements", ...}``; it never raises for bad input.
    """
    result: dict[str, Any] = {"path": str(svg_path), "ok": False, "error": None, "elements": []}
    try:
        root = ET.parse(svg_path).getroot()
    except (OSError, ET.ParseError, ValueError) as exc:
        result["error"] = str(exc)
        return result
    svg_bed_mm = _parse_svg_bed_mm(root)
    raw: list[dict[str, Any]] = []
    _walk_svg(root, None, None, raw)

    elements: list[dict[str, Any]] = []
    unclassified = 0
    unparsed = 0
    for item in raw:
        geometry = item["geometry"]
        if geometry is None:
            continue
        points, closed, parsed = geometry
        layer = SVG_LAYER_CLASSES.get(item["stroke"] or "", None)
        if layer is None:
            unclassified += 1
        if not parsed or not points:
            unparsed += 1
            continue
        poly = _clean_polygon(points) if closed else list(points)
        if not poly:
            unparsed += 1
            continue
        xs = [point[0] for point in poly]
        ys = [point[1] for point in poly]
        key: tuple[Any, ...]
        if item["tag"] in ("circle", "ellipse"):
            key = (item["tag"], round((min(xs) + max(xs)) / 2, 3), round((min(ys) + max(ys)) / 2, 3), round(max(xs) - min(xs), 3), round(max(ys) - min(ys), 3))
        else:
            key = (item["tag"], tuple(sorted((round(px, 3), round(py, 3)) for px, py in poly)))
        elements.append(
            {
                "order": item["order"],
                "tag": item["tag"],
                "layer": layer,
                "stroke": item["stroke"],
                "panel": item["panel"],
                "hinge_zone": bool(item.get("hinge_zone")),
                "closed": closed,
                "poly": poly,
                "bbox": [min(xs), min(ys), max(xs), max(ys)],
                "key": key,
            }
        )

    cuts = [item for item in elements if item["layer"] in ("inner_cut", "outer_cut")]
    inner = [item for item in cuts if item["layer"] == "inner_cut"]
    outer = [item for item in cuts if item["layer"] == "outer_cut"]
    hinge_open_slits = [item for item in inner if not item["closed"] and item["hinge_zone"]]
    open_cuts = [item for item in cuts if not item["closed"] and not (item["hinge_zone"] and item["layer"] == "inner_cut")]

    seen: dict[tuple[Any, ...], int] = {}
    duplicates = 0
    for item in cuts:
        if item["key"] in seen:
            duplicates += 1
        else:
            seen[item["key"]] = item["order"]

    order_ok: bool | None = None
    if inner and outer:
        order_ok = max(item["order"] for item in inner) < min(item["order"] for item in outer)

    panel_boxes: dict[str, list[float]] = {}
    for item in cuts:
        name = item["panel"]
        if not name:
            continue
        box = item["bbox"]
        current = panel_boxes.get(name)
        panel_boxes[name] = box if current is None else [min(current[0], box[0]), min(current[1], box[1]), max(current[2], box[2]), max(current[3], box[3])]

    overall: list[float] | None = None
    for item in cuts:
        box = item["bbox"]
        overall = list(box) if overall is None else [min(overall[0], box[0]), min(overall[1], box[1]), max(overall[2], box[2]), max(overall[3], box[3])]

    parts_area_mm2 = sum(_polygon_area_mm2(item["poly"]) for item in outer if item["closed"] and len(item["poly"]) >= 3)
    sheet_area_mm2: float | None = None
    if svg_bed_mm is not None:
        sheet_area_mm2 = svg_bed_mm[0] * svg_bed_mm[1]
    elif overall is not None:
        sheet_area_mm2 = max(0.0, (overall[2] - overall[0]) * (overall[3] - overall[1]))
    utilization_pct = (
        round(100.0 * parts_area_mm2 / sheet_area_mm2, 2)
        if sheet_area_mm2 is not None and sheet_area_mm2 > 0.0
        else None
    )
    cut_length_mm = round(sum(_path_length_mm(item["poly"], item["closed"]) for item in cuts), 2)
    panel_names = sorted(panel_boxes.keys())
    panel_count = len(panel_names) if panel_names else len(outer)

    geom_audit = _evaluate_svg_geometry_rules(elements, thickness_mm=thickness_mm)

    result.update(
        {
            "ok": True,
            "elements": elements,
            "svg_bed_mm": svg_bed_mm,
            "panel_count": panel_count,
            "panel_names": panel_names,
            "parts_area_mm2": round(parts_area_mm2, 2),
            "sheet_area_mm2": round(sheet_area_mm2, 2) if sheet_area_mm2 is not None else None,
            "utilization_pct": utilization_pct,
            "cut_length_mm": cut_length_mm,
            "counts": {
                "inner_cut": len(inner),
                "outer_cut": len(outer),
                "hinge_slit": len(hinge_open_slits),
                "engrave": (
                    sum(1 for item in elements if item["layer"] == "engrave")
                    + sum(1 for item in raw if item["tag"] == "text" and SVG_LAYER_CLASSES.get(item["stroke"] or "", None) == "engrave")
                ),
                "unclassified": unclassified,
                "unparsed": unparsed,
            },
            "open_cut_count": len(open_cuts),
            "hinge_open_slit_count": len(hinge_open_slits),
            "duplicate_cut_count": duplicates,
            "inner_before_outer": order_ok,
            "panel_boxes": {name: [round(v, 6) for v in box] for name, box in panel_boxes.items()},
            "cut_bbox": [round(v, 6) for v in overall] if overall else None,
            "layers_classified": sorted({item["layer"] for item in elements if item["layer"]}),
            "geometry_audit": geom_audit,
        }
    )
    return result


def _render_svg_qa_preview(analysis: dict[str, Any], out_png: Path) -> tuple[bool, str | None]:
    """Optional visual QA PNG renderer (uses matplotlib if available, no hard dependency)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import Rectangle
    except Exception as exc:  # pragma: no cover
        return False, f"matplotlib unavailable for --render: {exc}"

    elements = analysis.get("elements", [])
    bbox = analysis.get("cut_bbox")
    if not elements or not bbox:
        return False, "No cut elements to render."

    pad = 8.0
    x0, y0, x1, y1 = bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad
    w_mm, h_mm = max(x1 - x0, 10.0), max(y1 - y0, 10.0)
    aspect = h_mm / w_mm
    fig_w = 10.0
    fig_h = max(3.5, min(10.0, fig_w * aspect))
    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=160)
    ax.set_facecolor("#fafafa")

    layer_colors = {"outer_cut": "#e53935", "inner_cut": "#1e88e5", "engrave": "#43a047"}
    for el in elements:
        poly = el.get("poly") or []
        if len(poly) < 2:
            continue
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        if el["closed"]:
            xs.append(poly[0][0])
            ys.append(poly[0][1])
        color = layer_colors.get(el["layer"] or "", "#888888")
        lw = 1.2 if el["layer"] == "outer_cut" else 0.9
        ax.plot(xs, ys, color=color, linewidth=lw)

    geom = analysis.get("geometry_audit", {})
    highlight_styles = [
        ("contain_violations", "#ff6d00"),
        ("open_slot_violations", "#d500f9"),
        ("overlap_violations", "#ff1744"),
        ("ligament_violations", "#f59e0b"),
    ]
    for key, color in highlight_styles:
        for item in geom.get(key, []):
            b = item.get("bbox") or item.get("a_bbox")
            if not b:
                continue
            rect = Rectangle(
                (b[0] - 0.8, b[1] - 0.8),
                max(b[2] - b[0] + 1.6, 2.0),
                max(b[3] - b[1] + 1.6, 2.0),
                linewidth=1.5,
                edgecolor=color,
                facecolor=color,
                alpha=0.18,
            )
            ax.add_patch(rect)

    ax.set_xlim(x0, x1)
    ax.set_ylim(y1, y0)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("X (mm)")
    ax.set_ylabel("Y (mm)")
    n_err = (
        geom.get("contain_violation_count", 0)
        + geom.get("open_slot_violation_count", 0)
        + geom.get("overlap_violation_count", 0)
        + geom.get("ligament_violation_count", 0)
    )
    ax.set_title(
        f"Laser Gate SVG QA: {Path(analysis['path']).name} | "
        f"CONTAIN={geom.get('contain_violation_count', 0)} "
        f"OPEN-SLOT={geom.get('open_slot_violation_count', 0)} "
        f"OVERLAP={geom.get('overlap_violation_count', 0)} "
        f"LIGAMENT={geom.get('ligament_violation_count', 0)} "
        f"({'FAIL' if n_err else 'CLEAN'})",
        fontsize=10,
    )
    ax.grid(True, linestyle=":", alpha=0.35)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, bbox_inches="tight")
    plt.close(fig)
    return True, None


def _check_svg(
    svg_path: Path,
    bed: tuple[float, float] | None,
    margin_declared: float | None,
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
    *,
    render_path: Path | None = None,
    thickness_mm: float | None = None,
) -> dict[str, Any]:
    evaluated.update({"LASER-NEST-01", "LASER-NEST-02"})
    report: dict[str, Any] = {"path": str(svg_path)}
    analysis = analyze_nesting_svg(svg_path, thickness_mm=thickness_mm)
    if not analysis["ok"]:
        _fail(failures, "LASER-NEST-01", f"Cannot read/parse nesting SVG '{svg_path}': {analysis['error']}", "E4_layout")
        return report
    counts = analysis["counts"]
    report.update({key: value for key, value in analysis.items() if key not in {"elements", "ok"}})
    total_cut = counts["inner_cut"] + counts["outer_cut"]
    if total_cut == 0:
        _warn(warnings, "LASER-NEST-01", "The SVG contains no red (outer cut) or blue (inner cut) geometry; nothing to verify.", "E4_layout")
        return report
    if counts["unparsed"]:
        _warn(warnings, "LASER-NEST-01", f"{counts['unparsed']} SVG element(s) use unsupported path commands and were skipped.", "E4_layout")
    if counts["unclassified"]:
        _warn(warnings, "LASER-NEST-02", f"{counts['unclassified']} SVG element(s) have no red/blue/green stroke; they may be cut on the wrong layer.", "E4_layout")
    if analysis["open_cut_count"]:
        _fail(
            failures,
            "LASER-NEST-01",
            f"{analysis['open_cut_count']} cut path(s) are not closed (no Z / open polyline); an open contour is not a part.",
            "E4_layout",
        )
    if analysis["duplicate_cut_count"]:
        _fail(
            failures,
            "LASER-NEST-01",
            f"{analysis['duplicate_cut_count']} duplicated cut path(s) share the same geometry; shared edges double-cut, burn and drop parts.",
            "E4_layout",
        )
    if analysis["inner_before_outer"] is False:
        _fail(
            failures,
            "LASER-NEST-02",
            "Outer outlines (red) appear before inner holes (blue) in cut order; the part shifts or drops once the outline is severed.",
            "E4_layout",
        )
    elif counts["outer_cut"] and counts["inner_cut"]:
        report["cut_order_verified"] = "inner_first"
    if counts["inner_cut"] == 0 and counts["outer_cut"]:
        _warn(warnings, "LASER-NEST-02", "The SVG has no blue inner-cut geometry; inner-first ordering is vacuous.", "E4_layout")

    geom = analysis["geometry_audit"]
    if geom["contain_violation_count"]:
        panels_hit = sorted({str(v.get("panel") or "<unnamed>") for v in geom["contain_violations"]})
        _fail(
            failures,
            "SVG-CONTAIN-01",
            f"{geom['contain_violation_count']} inner cut(s) lie outside their owning outer cut outline "
            f"(panels: {', '.join(panels_hit[:6])}); cuts in waste air or poking past panel edges ruin the sheet.",
            "E4_layout",
        )
    if geom["open_slot_violation_count"]:
        panels_hit = sorted({str(v.get("panel") or "<unnamed>") for v in geom["open_slot_violations"]})
        _fail(
            failures,
            "SVG-OPEN-SLOT-01",
            f"{geom['open_slot_violation_count']} closed inner cut(s) pierce/straddle an outer perimeter edge "
            f"(panels: {', '.join(panels_hit[:6])}); edge-entry slots must be merged as open notches in the red outer outline.",
            "E4_layout",
        )
    if geom["overlap_violation_count"]:
        panels_hit = sorted({str(v.get("panel") or "<unnamed>") for v in geom["overlap_violations"]})
        _fail(
            failures,
            "SVG-OVERLAP-01",
            f"{geom['overlap_violation_count']} inner cut pair(s) intersect/overlap each other "
            f"(panels: {', '.join(panels_hit[:6])}); overlapping cuts destroy mounting holes, detach islands, or sever hinge bridges.",
            "E4_layout",
        )
    if geom["ligament_violation_count"]:
        panels_hit = sorted({str(v.get("panel") or "<unnamed>") for v in geom["ligament_violations"]})
        worst_lig = min(v["min_ligament_mm"] for v in geom["ligament_violations"])
        fail_thr = geom["ligament_thresholds_mm"]["fail_mm"]
        _fail(
            failures,
            "SVG-LIGAMENT-01",
            f"{geom['ligament_violation_count']} inner cutout(s) leave < {fail_thr:.2f} mm web/ligament to the outer edge "
            f"(worst {worst_lig:.2f} mm on {', '.join(panels_hit[:6])}); narrow wood/acrylic bridges char or snap during cutting.",
            "E4_layout",
        )
    if geom["ligament_warning_count"]:
        panels_hit = sorted({str(v.get("panel") or "<unnamed>") for v in geom["ligament_warnings"]})
        worst_lig = min(v["min_ligament_mm"] for v in geom["ligament_warnings"])
        warn_thr = geom["ligament_thresholds_mm"]["warn_mm"]
        _warn(
            warnings,
            "SVG-LIGAMENT-01",
            f"{geom['ligament_warning_count']} inner cutout(s) leave a narrow web/ligament < {warn_thr:.2f} mm to the outer edge "
            f"(worst {worst_lig:.2f} mm on {', '.join(panels_hit[:6])}); widen the border or convert to an open notch.",
            "E4_layout",
        )
    if analysis["panel_count"] >= LASER_LABEL_MIN_PANELS and counts["engrave"] == 0:
        _warn(
            warnings,
            "LASER-LABEL-01",
            f"Sheet contains {analysis['panel_count']} panels but 0 green (#00FF00) engrave labels; "
            "add green part-ID / orientation engravings so similar laser-cut ribs or layers are not mixed up during assembly.",
            "E4_layout",
        )

    boxes = analysis["panel_boxes"]
    outer_polys_by_panel: dict[str, list[tuple[float, float]]] = {}
    for item in analysis["elements"]:
        if item["layer"] == "outer_cut" and item["closed"] and item["panel"] and len(item["poly"]) >= 3:
            outer_polys_by_panel[item["panel"]] = item["poly"]
    panels = [(name, (box[0], box[1], box[2] - box[0], box[3] - box[1])) for name, box in boxes.items()]
    if len(panels) >= 2:
        report["spacing"] = _check_panel_spacing(
            panels, failures, warnings, evaluated, panel_polys=outer_polys_by_panel
        )
    if bed is not None and analysis["cut_bbox"] is not None:
        box = analysis["cut_bbox"]
        report["margin"] = _check_bed_margin(
            [("__svg_cut_bbox__", (box[0], box[1], box[2] - box[0], box[3] - box[1]))],
            bed,
            margin_declared,
            failures,
            warnings,
            evaluated,
            "E4_layout",
        )
    if render_path is not None:
        ok, err = _render_svg_qa_preview(analysis, render_path)
        report["render_preview"] = {"path": str(render_path), "ok": ok, "error": err}
        if not ok and err:
            _warn(warnings, "LASER-NEST-01", f"SVG QA preview skipped: {err}", "E4_layout")
    return report


def check_svg_only(
    svg_path: str | Path,
    *,
    bed_mm: tuple[float, float] | None = None,
    margin_mm: float | None = None,
    render_path: str | Path | None = None,
    thickness_mm: float | None = None,
) -> dict[str, Any]:
    """Audit a standalone nesting SVG without requiring a laser-spec.json."""
    failures: list[str] = []
    warnings: list[str] = []
    evaluated: set[str] = set()
    svg_report = _check_svg(
        Path(svg_path),
        bed_mm,
        margin_mm,
        failures,
        warnings,
        evaluated,
        render_path=Path(render_path) if render_path is not None else None,
        thickness_mm=thickness_mm,
    )
    return {
        "status": "FAIL" if failures else ("WARN" if warnings else "PASS"),
        "failure_count": len(failures),
        "warning_count": len(warnings),
        "failures": failures,
        "warnings": warnings,
        "metrics": {
            "svg": svg_report,
            "svg_geometry_rule_coverage": svg_report.get("geometry_audit", {}).get("geometry_rule_coverage", {}),
        },
    }


def _resolve_sibling_svg(spec_path: Path) -> Path | None:
    """Auto-discover a sibling .svg for '<name>-spec.json' or '<name>.json'."""
    candidates: list[Path] = []
    stem = spec_path.stem
    if stem.endswith("-spec"):
        candidates.append(spec_path.with_name(stem[:-5] + ".svg"))
    candidates.append(spec_path.with_suffix(".svg"))
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _check_nesting(
    nesting: dict[str, Any] | None,
    machine: dict[str, Any],
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
    svg_supplied: bool,
    svg_layers_classified: bool,
) -> tuple[dict[str, Any], tuple[float, float] | None]:
    report: dict[str, Any] = {}
    if nesting is None:
        if not svg_supplied:
            _warn(warnings, "LASER-NEST-01", "Top-level 'nesting' is missing and no --svg was given; closed paths, spacing and margins are unverified.", "E1_datasheet")
        return report, None
    bed_raw = nesting.get("bed_mm", machine.get("bed_mm"))
    bed: tuple[float, float] | None = None
    if isinstance(bed_raw, (list, tuple)) and len(bed_raw) == 2:
        values = [_as_float(item) for item in bed_raw]
        if all(value is not None and value > 0 for value in values):
            bed = (float(values[0]), float(values[1]))  # type: ignore[arg-type]
    if bed is None:
        _warn(warnings, "LASER-NEST-04", "nesting.bed_mm / machine.bed_mm must be a positive [width, height] pair.", "E1_datasheet")
    report["bed_mm"] = list(bed) if bed else None

    # LASER-NEST-01: declared path state.
    evaluated.add("LASER-NEST-01")
    open_paths = _optional_number(nesting, ("open_path_count", "open_paths", "unclosed_paths"))
    duplicates = _optional_number(nesting, ("duplicate_line_count", "duplicate_lines", "overlapping_lines", "shared_edges"))
    report["declared_open_paths"] = open_paths
    report["declared_duplicate_lines"] = duplicates
    if open_paths is None:
        _warn(warnings, "LASER-NEST-01", "nesting.open_path_count is not declared; closed contours are unverified.", "E1_datasheet")
    elif open_paths > EPS:
        _fail(failures, "LASER-NEST-01", f"nesting declares {open_paths:g} open (unclosed) cut path(s); every part contour must close.", "E1_datasheet")
    if duplicates is None:
        _warn(warnings, "LASER-NEST-01", "nesting.duplicate_line_count is not declared; shared edges are unverified.", "E1_datasheet")
    elif duplicates > EPS:
        _fail(
            failures,
            "LASER-NEST-01",
            f"nesting declares {duplicates:g} duplicated/shared cut line(s); overlapping outlines are cut twice, burn and can ignite.",
            "E1_datasheet",
        )

    # LASER-NEST-02: declared cut order and layer separation.
    evaluated.add("LASER-NEST-02")
    order_raw = nesting.get("cut_order", nesting.get("cut_sequence", nesting.get("order")))
    order = order_raw.strip().lower().replace("-", "_").replace(" ", "_") if isinstance(order_raw, str) else ""
    report["cut_order"] = order or None
    if order_raw is None:
        _warn(warnings, "LASER-NEST-02", "nesting.cut_order is not declared; inner-before-outer cutting is unverified.", "E1_datasheet")
    elif order not in INNER_FIRST_ORDERS:
        if order in OUTER_FIRST_ORDERS:
            _fail(failures, "LASER-NEST-02", f"nesting.cut_order '{order_raw}' cuts the outer outline first; the part shifts or drops before its holes are cut.", "E1_datasheet")
        else:
            _fail(failures, "LASER-NEST-02", f"nesting.cut_order '{order_raw}' is not a recognised order; expected 'inner_first'.", "E1_datasheet")
    layers = nesting.get("layers", nesting.get("layer_colors"))
    if layers is None:
        if not svg_layers_classified:
            _warn(warnings, "LASER-NEST-02", "nesting.layers is not declared; cut/engrave layer separation is unverified.", "E1_datasheet")
    elif not isinstance(layers, dict) or not layers:
        _fail(failures, "LASER-NEST-02", "nesting.layers must be a non-empty object mapping layer names to stroke colours.", "E1_datasheet")
    else:
        colors = {str(name): _normalize_color(value) for name, value in layers.items()}
        report["layers"] = colors
        unknown = sorted(name for name, color in colors.items() if color is None)
        if unknown:
            _fail(failures, "LASER-NEST-02", f"nesting.layers has unparseable colours for {unknown}; the operator cannot map layers to power settings.", "E1_datasheet")
        seen: dict[str, str] = {}
        for name, color in colors.items():
            if color is None:
                continue
            if color in seen:
                _fail(
                    failures,
                    "LASER-NEST-02",
                    f"nesting.layers '{name}' and '{seen[color]}' share stroke {color}; cut and engrave must be visually distinct layers.",
                    "E1_datasheet",
                )
            else:
                seen[color] = name
        report["distinct_layer_colors"] = len(seen)

    # LASER-NEST-03: declared spacing policy and declared panel rectangles.
    declared_spacing = _optional_number(nesting, ("min_spacing_mm", "spacing_mm", "panel_spacing_mm"))
    report["declared_min_spacing_mm"] = declared_spacing
    if declared_spacing is not None and declared_spacing < MIN_PANEL_SPACING_MM - EPS:
        _fail(
            failures,
            "LASER-NEST-03",
            f"nesting.min_spacing_mm {declared_spacing:.2f} mm < {MIN_PANEL_SPACING_MM:.1f} mm; parts share heat and shift when the skeleton is cut.",
            "E1_datasheet",
        )
    panels: list[tuple[str, tuple[float, float, float, float]]] = []
    raw_panels = nesting.get("panels", nesting.get("parts"))
    if raw_panels is not None and not isinstance(raw_panels, list):
        _fail(failures, "LASER-NEST-03", "nesting.panels must be a JSON array.", "E1_datasheet")
        raw_panels = None
    if raw_panels:
        for index, panel in enumerate(raw_panels):  # type: ignore[union-attr]
            geometry = _panel_geometry(panel, _panel_name(panel, index), warnings)
            if geometry is not None:
                panels.append((_panel_name(panel, index), geometry))
        report["spacing"] = _check_panel_spacing(panels, failures, warnings, evaluated)
    elif not svg_supplied:
        _warn(warnings, "LASER-NEST-03", "nesting.panels is empty and no --svg was given; panel spacing is unverified.", "E1_datasheet")

    margin = _optional_number(nesting, ("margin_mm", "bed_margin_mm"))
    report["margin"] = _check_bed_margin(panels, bed, margin, failures, warnings, evaluated, "E1_datasheet")
    return report, bed


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

def _norm_token(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def _check_extended_process_rules(
    spec: dict[str, Any],
    material: dict[str, Any],
    machine: dict[str, Any],
    material_report: dict[str, Any],
    reference_thickness: float | None,
    finger_reports: list[dict[str, Any]],
    failures: list[str],
    warnings: list[str],
    evaluated: set[str],
) -> dict[str, Any]:
    """Evaluate extended domain rules: double-kerf guard, LASER-MAT-04, LASER-POST-01, LASER-OPT-01, LASER-THERM-01."""
    report: dict[str, Any] = {}
    process = spec.get("process") if isinstance(spec.get("process"), dict) else {}
    product = spec.get("product") if isinstance(spec.get("product"), dict) else {}
    optics = spec.get("optics") if isinstance(spec.get("optics"), dict) else {}
    thermal = spec.get("thermal") if isinstance(spec.get("thermal"), dict) else {}

    is_acrylic = bool(material_report.get("is_acrylic"))
    is_wood = bool(material_report.get("is_wood"))
    mat_tokens = set(material_report.get("tokens", []))

    # Double-kerf protection (LASER-KERF-01 / LASER-PIT-010)
    kerf_owner = _norm_token(_value(process, "kerf_compensation_owner", "kerf_owner") or _value(material, "kerf_compensation_owner"))
    cam_offset = _optional_number(machine, ("cam_kerf_offset_mm", "software_kerf_offset_mm"))
    if cam_offset is None:
        cam_offset = _optional_number(process, ("cam_kerf_offset_mm", "software_kerf_offset_mm"))
    any_cad_compensated = kerf_owner in {"cad_baked", "cad", "svg_baked"} or any(
        j.get("kerf_compensated") is True for j in finger_reports
    )
    if cam_offset is not None and cam_offset > EPS and any_cad_compensated:
        _fail(
            failures,
            "LASER-KERF-01",
            f"Double kerf compensation detected: CAD/joint geometry already bakes kerf compensation while "
            f"CAM/machine cam_kerf_offset_mm={cam_offset:.3f} mm > 0; pick ONE owner (CAD baked OR CAM offset) "
            "so joints are not over-compensated by 2x kerf.",
            "E2_calc",
        )
        report["double_kerf_detected"] = True

    # LASER-MAT-04: laser source wavelength & material compatibility
    source_raw = _value(machine, "laser_source", "source_type", "laser_type")
    wavelength_nm = _optional_number(machine, ("wavelength_nm", "laser_wavelength_nm"))
    color_opacity = _norm_token(_value(material, "color_opacity", "opacity", "color"))
    source_tokens = _tokens(source_raw)
    is_blue_diode = bool(BLUE_DIODE_TOKENS & source_tokens) or (
        wavelength_nm is not None and 400.0 - EPS <= wavelength_nm <= 480.0 + EPS
    )
    is_co2 = ("co2" in source_tokens) or (wavelength_nm is not None and wavelength_nm >= 9000.0 - EPS)
    mat04_active = bool(source_raw or wavelength_nm is not None or color_opacity or (is_wood and reference_thickness is not None and reference_thickness > MAX_CO2_PLYWOOD_MM + EPS))
    if mat04_active:
        evaluated.add("LASER-MAT-04")
        report["laser_source"] = source_raw or (f"{wavelength_nm:g}nm" if wavelength_nm is not None else None)
        report["color_opacity"] = color_opacity or None
        if is_blue_diode:
            if is_acrylic and color_opacity in DIODE_BLOCKED_ACRYLIC_OPACITY:
                _fail(
                    failures,
                    "LASER-MAT-04",
                    f"Blue diode laser (450 nm) cannot cut '{color_opacity}' acrylic because the beam transmits "
                    "straight through transparent/white/light-blue PMMA; switch to a 10.6 um CO2 laser or opaque dark acrylic.",
                    "E1_datasheet",
                )
            kerf_x = _optional_number(machine, ("kerf_x_mm", "kerf_x"))
            kerf_y = _optional_number(machine, ("kerf_y_mm", "kerf_y"))
            if kerf_x is None or kerf_y is None:
                _warn(
                    warnings,
                    "LASER-MAT-04",
                    "Blue diode laser has a rectangular spot with anisotropic X/Y kerf; declare and calibrate "
                    "machine.kerf_x_mm and machine.kerf_y_mm separately.",
                    "E3_measured",
                )
        if (is_co2 or not is_blue_diode) and ("plywood" in mat_tokens or "ply" in mat_tokens) and reference_thickness is not None and reference_thickness > MAX_CO2_PLYWOOD_MM + EPS:
            _warn(
                warnings,
                "LASER-MAT-04",
                f"Plywood thickness {reference_thickness:.2f} mm exceeds {MAX_CO2_PLYWOOD_MM:.0f} mm practical CO2 laser cut limit; "
                "consider CNC routing or laminating thinner 3-6 mm plies.",
                "E1_datasheet",
            )

    # LASER-POST-01: acrylic bonding & cleaning chemical redlines
    adhesive = _norm_token(_value(process, "adhesive", "glue") or _value(material, "adhesive", "glue"))
    cleaner = _norm_token(_value(process, "cleaner", "cleaning_agent", "solvent_cleaner") or _value(material, "cleaner"))
    annealed = _value(process, "annealed_80c", "annealed")
    if annealed is None:
        annealed = _value(material, "annealed_80c", "annealed")
    if adhesive or cleaner or annealed is not None:
        evaluated.add("LASER-POST-01")
        report["adhesive"] = adhesive or None
        report["cleaner"] = cleaner or None
        report["annealed_80c"] = annealed
        if is_acrylic:
            if adhesive in ACRYLIC_BANNED_ADHESIVES:
                _fail(
                    failures,
                    "LASER-POST-01",
                    f"Adhesive '{adhesive}' (CA/502/acetone) causes white blooming and stress crazing on acrylic; "
                    "use capillary acrylic solvent cement (Weld-On #3/#4) or optical UV adhesive.",
                    "E1_datasheet",
                )
            if cleaner in ACRYLIC_BANNED_CLEANERS:
                _fail(
                    failures,
                    "LASER-POST-01",
                    f"Cleaner '{cleaner}' (alcohol/IPA/acetone) triggers immediate micro-crazing on laser-cut acrylic edges; "
                    "clean with mild soapy water only.",
                    "E1_datasheet",
                )
            if adhesive in ACRYLIC_SOLVENT_ADHESIVES and annealed is not True:
                _warn(
                    warnings,
                    "LASER-POST-01",
                    f"Solvent cement '{adhesive}' used on laser-cut acrylic without annealed_80c=true; "
                    "anneal cut edges at ~80 C before capillary bonding to prevent stress crazing.",
                    "E1_datasheet",
                )

    # LASER-OPT-01: edge-lit acrylic & LED diffusion cavity
    has_edge_lit = _value(optics, "has_edge_lit_panel")
    if has_edge_lit is None:
        has_edge_lit = _value(product, "has_edge_lit_panel")
    has_diffuser = _value(optics, "has_led_diffuser")
    if has_diffuser is None:
        has_diffuser = _value(product, "has_led_diffuser")
    led_dist = _optional_number(optics, ("led_to_diffuser_mm", "diffuser_distance_mm"))
    if led_dist is None:
        led_dist = _optional_number(product, ("led_to_diffuser_mm", "diffuser_distance_mm"))
    is_cob = _value(optics, "high_density_cob_led")
    if is_cob is None:
        is_cob = _value(product, "high_density_cob_led")
    if has_edge_lit is not None or has_diffuser is not None or led_dist is not None:
        evaluated.add("LASER-OPT-01")
        if has_edge_lit is True:
            is_cast = "cast" in mat_tokens
            is_clear = (color_opacity in {"clear", "transparent"} or "clear" in mat_tokens)
            t_ok = reference_thickness is not None and (3.0 - EPS <= reference_thickness <= 6.0 + EPS)
            if not (is_acrylic and is_cast and is_clear and t_ok):
                _fail(
                    failures,
                    "LASER-OPT-01",
                    "Edge-lit optical panel requires 3-6 mm clear cast acrylic (extruded or opaque acrylic degrades "
                    "frosting contrast and internal light guidance).",
                    "E1_datasheet",
                )
        if has_diffuser is True and led_dist is not None and led_dist < MIN_SMD_DIFFUSER_MM - EPS and is_cob is not True:
            _warn(
                warnings,
                "LASER-OPT-01",
                f"LED-to-diffuser spacing {led_dist:.1f} mm < {MIN_SMD_DIFFUSER_MM:.0f} mm without high_density_cob_led=true; "
                "individual SMD LED hot spots will be visible through the diffuser.",
                "E2_calc",
            )

    # LASER-THERM-01: thermal deflection & LiPo puncture safety
    max_temp = _optional_number(thermal, ("max_contact_temp_c", "max_temp_c"))
    if max_temp is None:
        max_temp = _optional_number(product, ("max_contact_temp_c", "max_temp_c"))
    high_power_led = _value(thermal, "has_high_power_led_strip")
    if high_power_led is None:
        high_power_led = _value(product, "has_high_power_led_strip")
    alu_channel = _value(thermal, "aluminum_heatsink_channel")
    if alu_channel is None:
        alu_channel = _value(product, "aluminum_heatsink_channel")
    has_lipo = _value(thermal, "has_lipo_pouch")
    if has_lipo is None:
        has_lipo = _value(product, "has_lipo_pouch")
    lipo_foam = _value(thermal, "lipo_foam_padding")
    if lipo_foam is None:
        lipo_foam = _value(product, "lipo_foam_padding")
    if max_temp is not None or high_power_led is not None or has_lipo is not None:
        evaluated.add("LASER-THERM-01")
        if is_acrylic:
            if max_temp is not None and max_temp > MAX_ACRYLIC_CONTACT_TEMP_C + EPS:
                _fail(
                    failures,
                    "LASER-THERM-01",
                    f"Contact temperature {max_temp:.1f} C exceeds cast acrylic softening limit ({MAX_ACRYLIC_CONTACT_TEMP_C:.0f} C).",
                    "E1_datasheet",
                )
            if high_power_led is True and alu_channel is not True:
                _fail(
                    failures,
                    "LASER-THERM-01",
                    "High-power LED strip mounted against acrylic requires aluminum_heatsink_channel=true to prevent thermal warping.",
                    "E1_datasheet",
                )
        if is_wood and max_temp is not None and max_temp > MAX_WOOD_CONTACT_TEMP_C + EPS:
            _fail(
                failures,
                "LASER-THERM-01",
                f"Contact temperature {max_temp:.1f} C exceeds wood/MDF safe continuous limit ({MAX_WOOD_CONTACT_TEMP_C:.0f} C).",
                "E1_datasheet",
            )
        if has_lipo is True and lipo_foam is not True:
            _fail(
                failures,
                "LASER-THERM-01",
                "LiPo pouch cell inside a laser-cut enclosure requires lipo_foam_padding=true (EVA/silicone buffer) "
                "so sharp laser-cut tabs/edges cannot puncture the pouch.",
                "E1_datasheet",
            )
    return report


def _rule_coverage(
    evaluated: set[str],
    failures: list[str],
    warnings: list[str],
    rule_ids: Iterable[str] = RULE_IDS,
) -> dict[str, str]:
    failed_rules = {match.group(0) for finding in failures if (match := RULE_ID_RE.search(finding))}
    warned_rules = {match.group(0) for finding in warnings if (match := RULE_ID_RE.search(finding))}
    coverage: dict[str, str] = {}
    for rule in rule_ids:
        if rule in failed_rules:
            coverage[rule] = "FAIL"
        elif rule in warned_rules:
            coverage[rule] = "WARN"
        elif rule in evaluated:
            coverage[rule] = "PASS"
        else:
            coverage[rule] = "NOT_EVALUATED"
    return coverage


def check_laser_spec(
    spec: dict[str, Any],
    svg_path: str | Path | None = None,
    *,
    render_path: str | Path | None = None,
) -> dict[str, Any]:
    """Evaluate a laser specification (and optional nesting SVG); return the standard JSON report."""
    failures: list[str] = []
    warnings: list[str] = []
    evaluated: set[str] = set()
    metrics: dict[str, Any] = {
        "thresholds": {
            "kerf_range_mm": [MIN_KERF_MM, MAX_KERF_MM],
            "min_finger_w_mm": MIN_FINGER_WIDTH_MM,
            "finger_w_thickness_factor": FINGER_WIDTH_THICKNESS_FACTOR,
            "min_shoulder_mm": MIN_SHOULDER_MM,
            "min_acrylic_inner_r_mm": MIN_ACRYLIC_INNER_R_MM,
            "min_acrylic_fit_clearance_mm": MIN_ACRYLIC_FIT_CLEARANCE_MM,
            "tslot_nut_clearance_mm": [TSLOT_MIN_NUT_CLEARANCE_MM, TSLOT_MAX_NUT_CLEARANCE_MM],
            "max_thickness_drift_pct": MAX_THICKNESS_DRIFT_PCT,
            "min_hinge_bridge_mm": MIN_HINGE_BRIDGE_MM,
            "hinge_bend_radius_factor": HINGE_BEND_RADIUS_FACTOR,
            "min_panel_spacing_mm": MIN_PANEL_SPACING_MM,
            "min_bed_margin_mm": MIN_BED_MARGIN_MM,
            "banned_materials": sorted(BANNED_MATERIAL_TOKENS),
        }
    }
    if not isinstance(spec, dict):
        _fail(failures, "LASER-MAT-01", "Laser specification root must be a JSON object.", "E1_datasheet")
        return {
            "status": "FAIL",
            "failure_count": len(failures),
            "warning_count": 0,
            "failures": failures,
            "warnings": warnings,
            "metrics": metrics,
        }

    material = _section(spec, "material", "LASER-MAT-01", failures)
    machine = _section(spec, "machine", "LASER-KERF-01", failures)
    joints = spec.get("joints")
    nesting = spec.get("nesting")
    if nesting is not None and not isinstance(nesting, dict):
        _fail(failures, "LASER-NEST-01", "Top-level 'nesting' must be a JSON object.", "E1_datasheet")
        nesting = None

    material_report, reference_thickness, grain_angle = _check_material_and_kerf(
        material, machine if isinstance(machine, dict) else {}, failures, warnings, evaluated
    )
    if not isinstance(machine, dict):
        machine = {}

    groups = _joint_groups(joints, failures, warnings) if joints is not None else {name: [] for name, _ in JOINT_GROUPS}
    is_acrylic = material_report["is_acrylic"]
    finger_reports = _check_finger_joints(groups["finger"], reference_thickness, material_report["kerf_mm"], is_acrylic, failures, warnings, evaluated)
    tslot_reports = _check_tslot_joints(groups["tslot"], reference_thickness, is_acrylic, failures, warnings, evaluated)
    hinge_reports = _check_living_hinges(
        groups["living_hinge"],
        reference_thickness,
        material_report["kerf_mm"],
        grain_angle,
        is_acrylic,
        material_report["is_wood"],
        material_report["grain_neutral"],
        failures,
        warnings,
        evaluated,
    )
    if not any(groups.values()):
        _warn(warnings, "LASER-JOINT-01", "No joints declared; enclosure assembly (finger / T-slot / living hinge) is unverified.", "E1_datasheet")

    extended_report = _check_extended_process_rules(
        spec,
        material if isinstance(material, dict) else {},
        machine,
        material_report,
        reference_thickness,
        finger_reports,
        failures,
        warnings,
        evaluated,
    )

    svg_report: dict[str, Any] = {}
    if svg_path is not None:
        bed_raw = nesting.get("bed_mm", machine.get("bed_mm")) if isinstance(nesting, dict) else machine.get("bed_mm")
        bed_values = [_as_float(item) for item in bed_raw] if isinstance(bed_raw, (list, tuple)) and len(bed_raw) == 2 else []
        bed_for_svg = (float(bed_values[0]), float(bed_values[1])) if all(value is not None and value > 0 for value in bed_values) else None
        margin_for_svg = _optional_number(nesting, ("margin_mm", "bed_margin_mm")) if isinstance(nesting, dict) else None
        svg_report = _check_svg(
            Path(svg_path),
            bed_for_svg,
            margin_for_svg,
            failures,
            warnings,
            evaluated,
            render_path=Path(render_path) if render_path is not None else None,
            thickness_mm=reference_thickness,
        )

    nesting_report, _ = _check_nesting(
        nesting,
        machine,
        failures,
        warnings,
        evaluated,
        svg_supplied=svg_path is not None,
        svg_layers_classified=bool(svg_report.get("layers_classified")),
    )

    coverage = _rule_coverage(evaluated, failures, warnings, RULE_IDS)
    extended_coverage = _rule_coverage(evaluated, failures, warnings, EXTENDED_RULE_IDS)
    metrics.update(
        {
            "material": material_report,
            "machine": {"bed_mm": machine.get("bed_mm"), "kerf_mm": material_report.get("machine_kerf_mm")},
            "joints": {"finger": finger_reports, "tslot": tslot_reports, "living_hinge": hinge_reports},
            "nesting": nesting_report,
            "svg": svg_report,
            "extended_process": extended_report,
            "rule_coverage": coverage,
            "extended_rule_coverage": extended_coverage,
            "rules_evaluated": sum(1 for value in coverage.values() if value != "NOT_EVALUATED"),
        }
    )
    return {
        "status": "FAIL" if failures else ("WARN" if warnings else "PASS"),
        "failure_count": len(failures),
        "warning_count": len(warnings),
        "failures": failures,
        "warnings": warnings,
        "metrics": metrics,
    }


# Friendly aliases for repository callers and third-party gate runners.
run_laser_gate = check_laser_spec
evaluate_spec = check_laser_spec


def _input_error_report(message: str) -> dict[str, Any]:
    return {
        "status": "FAIL",
        "failure_count": 1,
        "warning_count": 0,
        "failures": [f"LASER-KERF-01 [FAIL] [E1_datasheet]: {message}"],
        "warnings": [],
        "metrics": {},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-dependency laser-cutting enclosure gate (laser-enclosure)")
    parser.add_argument("spec", type=Path, help="Path to laser-spec.json or a standalone nesting .svg")
    parser.add_argument("--svg", type=Path, default=None, help="Nesting SVG to verify (red outer / blue inner / green engrave, 1 unit = 1 mm)")
    parser.add_argument("--no-auto-svg", action="store_true", help="Disable automatic sibling .svg lookup when checking a JSON spec")
    parser.add_argument("--render", type=Path, default=None, help="Optional PNG path for a color-coded SVG QA preview with violation highlights")
    parser.add_argument("--thickness", type=float, default=None, help="Optional sheet thickness in mm for standalone SVG ligament checks")
    parser.add_argument("--out", type=Path, default=None, help="Also write the standard JSON report to this path")
    args = parser.parse_args(argv)

    if args.spec.suffix.lower() == ".svg":
        try:
            report = check_svg_only(args.spec, render_path=args.render, thickness_mm=args.thickness)
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
            report = _input_error_report(f"SVG gate evaluation aborted: {type(exc).__name__}: {exc}")
    else:
        try:
            spec = json.loads(args.spec.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            report = _input_error_report(f"Cannot read/parse laser specification '{args.spec}': {exc}")
        else:
            svg_target = args.svg
            if svg_target is None and not args.no_auto_svg:
                svg_target = _resolve_sibling_svg(args.spec)
            try:
                report = check_laser_spec(spec, svg_path=svg_target, render_path=args.render)
            except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:  # defensive: never crash into a silent pass
                report = _input_error_report(f"Gate evaluation aborted on malformed input: {type(exc).__name__}: {exc}")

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
