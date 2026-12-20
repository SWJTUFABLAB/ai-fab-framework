#!/usr/bin/env python3
"""Parametric 2D sheet, finger-joint and fastener-cutout recipes (pure Python stdlib).

The functions return deterministic geometry (millimetres, right-handed, Z-up
sheet in the XY plane) that ``tools/fab_gates/laser_gate.py`` can verify and
``export_panels_to_svg`` can write as a 1:1 mm nesting SVG. No third-party
CAD package is required.

Kerf model used throughout: a laser cut removes ``kerf`` centred on the drawn
line, so a drawn slot comes out ``kerf`` wider and a drawn tab ``kerf``
narrower. The clearance of a mating tab/slot pair is therefore
``clearance = slot_drawn - tab_drawn + 2 * kerf`` (one kerf per part). To hit
a target clearance the tab is drawn ``2 * kerf - clearance`` wider than the
slot; both parts keep the same shoulder and finger count.
"""

from __future__ import annotations

import math
import struct
from pathlib import Path
from typing import Any, Sequence


EDGE_ORDER: tuple[str, ...] = ("top", "right", "bottom", "left")
TAB_NAMES = {"tab", "tabs", "finger", "male", "tab_first"}
SLOT_NAMES = {"slot", "slots", "female", "cutout", "slot_first"}
FLAT_NAMES = {"flat", "none", "plain", "shoulder", "straight", "solid"}
DEFAULT_EDGES: tuple[str, ...] = ("tab", "slot", "tab", "slot")

MIN_EDGE_FINGER_MM = 1.0
MIN_TSLOT_LIGAMENT_MM = 0.5
MIN_HINGE_BRIDGE_MM = 1.0
MIN_HINGE_SLITS = 2
DEFAULT_SHAFT_CLEARANCE_MM = 0.2
DEFAULT_NUT_CLEARANCE_MM = 0.3

LAYER_INNER_CUT = "#0000FF"
LAYER_OUTER_CUT = "#FF0000"
LAYER_ENGRAVE = "#00FF00"


def _positive(value: Any, label: str, *, allow_zero: bool = False) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a finite number{' >= 0' if allow_zero else ' > 0'}")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be a finite number{' >= 0' if allow_zero else ' > 0'}") from exc
    if not math.isfinite(result) or (result < 0.0 if allow_zero else result <= 0.0):
        raise ValueError(f"{label} must be a finite number{' >= 0' if allow_zero else ' > 0'}; got {value!r}")
    return result


def _round(values: Sequence[float]) -> list[float]:
    return [round(float(value), 6) for value in values]


def _dedupe(points: list[tuple[float, float]], tolerance: float = 1e-7) -> list[list[float]]:
    result: list[list[float]] = []
    for x, y in points:
        if result and abs(result[-1][0] - x) <= tolerance and abs(result[-1][1] - y) <= tolerance:
            continue
        result.append([round(x, 6), round(y, 6)])
    if len(result) > 1 and abs(result[0][0] - result[-1][0]) <= tolerance and abs(result[0][1] - result[-1][1]) <= tolerance:
        result.pop()
    return result


# --------------------------------------------------------------------------
# Finger joints
# --------------------------------------------------------------------------

def _is_closed(points: Sequence[tuple[float, float]], tolerance: float = 1e-6) -> bool:
    """True when the raw outline walks back to its first vertex (before de-duplication)."""
    return len(points) >= 3 and abs(points[0][0] - points[-1][0]) <= tolerance and abs(points[0][1] - points[-1][1]) <= tolerance


def _pattern_name(value: Any) -> str:
    text = str(value).strip().lower().replace("-", "_")
    if text in TAB_NAMES:
        return "tab"
    if text in SLOT_NAMES:
        return "slot"
    if text in FLAT_NAMES:
        return "flat"
    raise ValueError(f"Unknown edge pattern {value!r}; expected 'tab', 'slot' or 'flat'")


def _normalize_edges(edges: Any) -> dict[str, str]:
    """Accept a dict, a 4-sequence in (top, right, bottom, left) order or one name for all edges."""
    if edges is None:
        return dict(zip(EDGE_ORDER, DEFAULT_EDGES))
    if isinstance(edges, str):
        return {edge: _pattern_name(edges) for edge in EDGE_ORDER}
    if isinstance(edges, dict):
        result = {edge: "flat" for edge in EDGE_ORDER}
        for key, value in edges.items():
            name = str(key).strip().lower()
            if name not in EDGE_ORDER:
                raise ValueError(f"Unknown edge {key!r}; expected one of {EDGE_ORDER}")
            result[name] = _pattern_name(value)
        return result
    if isinstance(edges, Sequence) and len(edges) == 4:
        return {edge: _pattern_name(value) for edge, value in zip(EDGE_ORDER, edges)}
    raise ValueError("edges must be a dict, a 4-item sequence (top, right, bottom, left) or a pattern name")


def _edge_segments(
    length: float,
    pattern: str,
    finger_w: float,
    shoulder: float,
    tab_extra: float,
    *,
    asymmetric_shift_mm: float = 0.0,
) -> tuple[list[dict[str, Any]], int, float, float]:
    """Lay out one edge: start shoulder, alternating tab/slot, end shoulder.

    When ``asymmetric_shift_mm != 0`` (FoolProofJoint poka-yoke), the extra shift
    is added to the start shoulder (for positive shift) or end shoulder (for
    negative shift) so neither shoulder ever drops below ``shoulder`` and mating
    opposite-traversal edges with ``+s`` and ``-s`` share identical usable spans
    and finger counts while physically blocking 180-degree flipped assembly.
    """
    if pattern == "flat":
        return [{"kind": "flat", "start_mm": 0.0, "length_mm": length}], 0, 0.0, 0.0
    shift = float(asymmetric_shift_mm)
    if not math.isfinite(shift):
        raise ValueError(f"asymmetric_shift_mm must be finite; got {asymmetric_shift_mm!r}")
    start_shoulder = shoulder + max(0.0, shift)
    end_shoulder = shoulder + max(0.0, -shift)
    usable = length - start_shoulder - end_shoulder
    if usable <= 0.0:
        raise ValueError(
            f"Edge length {length:.3f} mm cannot hold shoulders {start_shoulder:.3f} + {end_shoulder:.3f} mm"
        )
    # An odd finger count makes the edge start and end on the same kind, so a
    # 'tab' edge and its mating 'slot' edge share one segmentation.
    count = max(1, int(math.floor(usable / finger_w + 0.5)))
    if count % 2 == 0:
        count -= 1
    tab_count = (count + 1) // 2 if pattern == "tab" else count // 2
    base = (usable - tab_count * tab_extra) / count
    if base < MIN_EDGE_FINGER_MM:
        raise ValueError(
            f"Edge length {length:.3f} mm cannot hold {count} fingers of {finger_w:.3f} mm with shoulders "
            f"{start_shoulder:.3f}/{end_shoulder:.3f} mm (only {base:.3f} mm per finger would remain)"
        )
    segments: list[dict[str, Any]] = [{"kind": "shoulder", "start_mm": 0.0, "length_mm": start_shoulder}]
    kinds = ("tab", "slot") if pattern == "tab" else ("slot", "tab")
    cursor = start_shoulder
    for index in range(count):
        kind = kinds[index % 2]
        width = base + (tab_extra if kind == "tab" else 0.0)
        segments.append({"kind": kind, "start_mm": cursor, "length_mm": width})
        cursor += width
    segments.append({"kind": "shoulder", "start_mm": cursor, "length_mm": end_shoulder})
    return segments, count, start_shoulder, end_shoulder


def _normalize_edge_shifts(
    asymmetric_shift_mm: float | dict[str, float],
    patterns: dict[str, str],
    foolproof: bool,
) -> dict[str, float]:
    if isinstance(asymmetric_shift_mm, dict):
        shifts = {edge: 0.0 for edge in EDGE_ORDER}
        for key, value in asymmetric_shift_mm.items():
            name = str(key).strip().lower()
            if name not in EDGE_ORDER:
                raise ValueError(f"Unknown edge {key!r} in asymmetric_shift_mm; expected one of {EDGE_ORDER}")
            val = float(value)
            if not math.isfinite(val):
                raise ValueError(f"asymmetric_shift_mm[{key!r}] must be finite; got {value!r}")
            shifts[name] = val if patterns[name] != "flat" else 0.0
        return shifts
    base_shift = float(asymmetric_shift_mm)
    if not math.isfinite(base_shift):
        raise ValueError(f"asymmetric_shift_mm must be finite; got {asymmetric_shift_mm!r}")
    if foolproof and abs(base_shift) < 1e-9:
        base_shift = 2.0
    if abs(base_shift) < 1e-9:
        return {edge: 0.0 for edge in EDGE_ORDER}
    # When foolproof is enabled with a scalar shift, apply +shift on tab edges and -shift on slot edges
    # so mating panels (tab vs slot traversed in opposite directions) lock into a single valid orientation.
    return {
        edge: (0.0 if patterns[edge] == "flat" else (base_shift if (not foolproof or patterns[edge] == "tab") else -base_shift))
        for edge in EDGE_ORDER
    }


def finger_joint_panel_spec(
    w_mm: float,
    h_mm: float,
    thickness_mm: float,
    kerf_mm: float = 0.15,
    finger_w_mm: float = 8.0,
    edges: Any = None,
    *,
    shoulder_w_mm: float = 6.0,
    fit_clearance_mm: float = 0.1,
    asymmetric_shift_mm: float | dict[str, float] = 0.0,
    foolproof: bool = False,
) -> dict[str, Any]:
    """Return a rectangular panel whose four edges carry tab/slot finger patterns.

    ``edges`` selects the pattern per edge: a dict ``{"top": "tab", ...}``, a
    4-item sequence in (top, right, bottom, left) order, or one name for all
    edges. ``tab`` edges start and end with a tab, ``slot`` edges with a slot;
    both share the same finger count so they mate. Tabs protrude outward and
    slots cut inward by ``thickness_mm``; the nominal ``w_mm x h_mm`` is the
    shoulder line rectangle and ``bbox_mm`` reports the true extents.

    Tab width is widened by ``2 * kerf - fit_clearance`` so the assembled
    clearance equals ``fit_clearance_mm`` after both parts are cut. Setting
    ``foolproof=True`` or non-zero ``asymmetric_shift_mm`` shifts the finger
    array asymmetrically (FoolProofJoint poka-yoke) so mating panels cannot be
    assembled flipped 180 degrees.
    """
    width = _positive(w_mm, "w_mm")
    height = _positive(h_mm, "h_mm")
    thickness = _positive(thickness_mm, "thickness_mm")
    kerf = _positive(kerf_mm, "kerf_mm", allow_zero=True)
    finger = _positive(finger_w_mm, "finger_w_mm")
    shoulder = _positive(shoulder_w_mm, "shoulder_w_mm")
    clearance = float(fit_clearance_mm)
    if not math.isfinite(clearance) or abs(clearance) >= finger / 2.0:
        raise ValueError(f"fit_clearance_mm must be finite and smaller than half the finger width; got {fit_clearance_mm!r}")
    patterns = _normalize_edges(edges)
    edge_shifts = _normalize_edge_shifts(asymmetric_shift_mm, patterns, foolproof)
    tab_extra = 2.0 * kerf - clearance

    frames: dict[str, tuple[tuple[float, float], tuple[float, float], tuple[float, float]]] = {
        # edge: (start point, clockwise direction, outward normal)
        "top": ((0.0, height), (1.0, 0.0), (0.0, 1.0)),
        "right": ((width, height), (0.0, -1.0), (1.0, 0.0)),
        "bottom": ((width, 0.0), (-1.0, 0.0), (0.0, -1.0)),
        "left": ((0.0, 0.0), (0.0, 1.0), (-1.0, 0.0)),
    }
    lengths = {"top": width, "right": height, "bottom": width, "left": height}

    edge_reports: dict[str, Any] = {}
    outline: list[tuple[float, float]] = []
    for edge in EDGE_ORDER:
        (sx, sy), (dx, dy), (nx, ny) = frames[edge]
        segments, count, start_sh, end_sh = _edge_segments(
            lengths[edge], patterns[edge], finger, shoulder, tab_extra, asymmetric_shift_mm=edge_shifts[edge]
        )
        tabs = [segment for segment in segments if segment["kind"] == "tab"]
        slots = [segment for segment in segments if segment["kind"] == "slot"]
        residual = lengths[edge] - sum(segment["length_mm"] for segment in segments)
        for segment in segments:
            start = (sx + dx * segment["start_mm"], sy + dy * segment["start_mm"])
            end = (start[0] + dx * segment["length_mm"], start[1] + dy * segment["length_mm"])
            if segment["kind"] in ("tab", "slot"):
                offset = thickness if segment["kind"] == "tab" else -thickness
                outline.extend(
                    [
                        start,
                        (start[0] + nx * offset, start[1] + ny * offset),
                        (end[0] + nx * offset, end[1] + ny * offset),
                        end,
                    ]
                )
            else:
                outline.append(start)
        edge_reports[edge] = {
            "pattern": patterns[edge],
            "finger_count": count,
            "tab_count": len(tabs),
            "slot_count": len(slots),
            "finger_w_mm": round(tabs[0]["length_mm"] - tab_extra, 6) if tabs else None,
            "tab_w_mm": round(tabs[0]["length_mm"], 6) if tabs else None,
            "slot_w_mm": round(slots[0]["length_mm"], 6) if slots else None,
            "shoulder_w_mm": shoulder,
            "start_shoulder_w_mm": round(start_sh, 6) if patterns[edge] != "flat" else 0.0,
            "end_shoulder_w_mm": round(end_sh, 6) if patterns[edge] != "flat" else 0.0,
            "asymmetric_shift_mm": round(edge_shifts[edge], 6),
            "edge_length_residual_mm": round(residual, 6),
            "start_xy": [sx, sy],
            "direction": [dx, dy],
            "outward_normal": [nx, ny],
            "segments": [
                {"kind": segment["kind"], "start_mm": round(segment["start_mm"], 6), "length_mm": round(segment["length_mm"], 6)}
                for segment in segments
            ],
        }

    if outline:
        outline.append(outline[0])  # walk back to the first vertex so closure is testable
    closed_outline = _dedupe(outline)
    xs = [point[0] for point in closed_outline]
    ys = [point[1] for point in closed_outline]
    is_foolproof = any(abs(v) >= 1e-6 for v in edge_shifts.values())
    return {
        "panel_mm": {"w": width, "h": height},
        "bbox_mm": [round(min(xs), 6), round(min(ys), 6), round(max(xs), 6), round(max(ys), 6)],
        "thickness_mm": thickness,
        "kerf_mm": kerf,
        "fit_clearance_mm": clearance,
        "shoulder_w_mm": shoulder,
        "tab_extra_mm": round(tab_extra, 6),
        "foolproof_asymmetric": is_foolproof,
        "kerf_rule": "clearance_after_cut = slot_drawn - tab_drawn + 2*kerf; tab_w = finger_w + 2*kerf - fit_clearance",
        "edges": edge_reports,
        "outline_mm": closed_outline,
        "topology_contract": {
            "closed_outline": _is_closed(outline),
            "outline_vertices": len(closed_outline),
            "open_edges": 0,
            "foolproof_asymmetric": is_foolproof,
            "tab_edges": [edge for edge in EDGE_ORDER if edge_reports[edge]["pattern"] == "tab"],
            "slot_edges": [edge for edge in EDGE_ORDER if edge_reports[edge]["pattern"] == "slot"],
        },
    }


# --------------------------------------------------------------------------
# T-slot (captive square nut)
# --------------------------------------------------------------------------

def _rounded_slot(cx: float, cy: float, length: float, width: float, arc_segments: int = 12) -> list[list[float]]:
    """Closed outline of a slot along Y with semicircular ends."""
    radius = width / 2.0
    half = max(length / 2.0 - radius, 0.0)
    points: list[tuple[float, float]] = []
    for index in range(arc_segments + 1):
        angle = math.pi * index / arc_segments
        points.append((cx + radius * math.cos(angle), cy + half + radius * math.sin(angle)))
    for index in range(arc_segments + 1):
        angle = math.pi + math.pi * index / arc_segments
        points.append((cx + radius * math.cos(angle), cy - half + radius * math.sin(angle)))
    return _dedupe(points)


def _rectangle(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return _dedupe([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def tslot_cutout_spec(
    screw_d_mm: float = 3.2,
    nut_w_mm: float = 5.6,
    nut_t_mm: float = 2.0,
    screw_len_mm: float = 12.0,
    thickness_mm: float = 3.0,
    *,
    shaft_clearance_mm: float = DEFAULT_SHAFT_CLEARANCE_MM,
    nut_clearance_mm: float = DEFAULT_NUT_CLEARANCE_MM,
    pocket_over_nut_mm: float = 0.3,
    slot_len_mm: float | None = None,
) -> dict[str, Any]:
    """Return a captive-nut T-slot: a through shaft slot plus a wider blind nut pocket.

    ``screw_d_mm`` is the shaft hole (e.g. 3.2 for M3); the through slot is
    widened by ``shaft_clearance_mm`` so the screw head can travel. The nut
    pocket is ``nut_w + nut_clearance`` wide and ``nut_t + pocket_over_nut``
    deep, cut from the back face, leaving a ligament of
    ``thickness - pocket_depth`` on the entry face. The screw must pass that
    ligament and engage the full nut, otherwise ``ValueError`` is raised.
    """
    screw_d = _positive(screw_d_mm, "screw_d_mm")
    nut_w = _positive(nut_w_mm, "nut_w_mm")
    nut_t = _positive(nut_t_mm, "nut_t_mm")
    screw_len = _positive(screw_len_mm, "screw_len_mm")
    thickness = _positive(thickness_mm, "thickness_mm")
    shaft_clearance = _positive(shaft_clearance_mm, "shaft_clearance_mm", allow_zero=True)
    nut_clearance = _positive(nut_clearance_mm, "nut_clearance_mm", allow_zero=True)
    over_nut = _positive(pocket_over_nut_mm, "pocket_over_nut_mm", allow_zero=True)
    slot_len = _positive(slot_len_mm, "slot_len_mm") if slot_len_mm is not None else max(10.0, nut_w + 4.0)

    shaft_w = screw_d + shaft_clearance
    pocket_w = nut_w + nut_clearance
    pocket_depth = nut_t + over_nut
    ligament = thickness - pocket_depth
    if ligament < MIN_TSLOT_LIGAMENT_MM - 1e-9:
        raise ValueError(
            f"Panel {thickness:.2f} mm leaves only {ligament:.2f} mm above the {pocket_depth:.2f} mm nut pocket "
            f"(< {MIN_TSLOT_LIGAMENT_MM:.1f} mm); use a thinner nut or a thicker panel"
        )
    required_screw = ligament + nut_t
    if screw_len < required_screw - 1e-9:
        raise ValueError(
            f"Screw {screw_len:.1f} mm is shorter than ligament {ligament:.2f} mm + nut {nut_t:.2f} mm = {required_screw:.2f} mm; it cannot engage the nut"
        )
    if slot_len < pocket_w:
        raise ValueError(f"slot_len_mm {slot_len:.2f} must be at least the pocket width {pocket_w:.2f}")

    y0 = -slot_len / 2.0
    return {
        "screw_d_mm": screw_d,
        "nut_w_mm": nut_w,
        "nut_t_mm": nut_t,
        "screw_len_mm": screw_len,
        "thickness_mm": thickness,
        "shaft_slot_w_mm": shaft_w,
        "shaft_slot_len_mm": slot_len,
        "nut_slot_w_mm": pocket_w,
        "nut_slot_depth_mm": pocket_depth,
        "entry_ligament_mm": round(ligament, 6),
        "screw_engagement_min_mm": round(required_screw, 6),
        "screw_beyond_nut_mm": round(screw_len - thickness - nut_t, 6),
        "nut_clearance_per_side_mm": round(nut_clearance / 2.0, 6),
        # Plan view (XY, slot axis along Y, entry face at Z=0): both are inner cuts.
        "through_outline_mm": _rounded_slot(0.0, 0.0, slot_len, shaft_w),
        "nut_pocket_outline_mm": _rectangle(-pocket_w / 2.0, y0, pocket_w / 2.0, y0 + pocket_w),
        # Cross-section (u across the slot, v through the thickness from the entry face).
        "cross_section_mm": {
            "through_channel_uv_mm": [-shaft_w / 2.0, 0.0, shaft_w / 2.0, thickness],
            "nut_pocket_uv_mm": [-pocket_w / 2.0, thickness - pocket_depth, pocket_w / 2.0, thickness],
        },
        "cut_layers": {"through_outline": "inner_cut", "nut_pocket": "inner_cut"},
        "topology_contract": {"closed_outlines": True, "nut_captive": True, "screw_reaches_nut": True},
    }


# --------------------------------------------------------------------------
# Living hinge (alternating bridge kerf hinge)
# --------------------------------------------------------------------------

def living_hinge_pattern_spec(
    bend_len_mm: float,
    width_mm: float,
    slit_pitch_mm: float = 1.8,
    bridge_mm: float = 2.0,
    *,
    kerf_mm: float = 0.15,
    thickness_mm: float = 3.0,
) -> dict[str, Any]:
    """Return the slit list of an alternating-bridge living hinge.

    The hinge occupies ``bend_len_mm`` along X (the bend axis) and
    ``width_mm`` along Y. Slits run across the width, one every
    ``slit_pitch_mm``; even slits start at Y=0 and stop ``bridge_mm`` short of
    the far edge, odd slits mirror that. The uncut bridges alternate sides and
    carry the hinge, so ``bridge_mm`` below 1.0 mm is rejected outright.
    ``strip_closure_radius_mm`` is the geometric radius at which neighbouring
    strips close the kerf gap if they rotated rigidly; real bridges stretch
    further, so it is an estimate that needs a physical coupon test.
    """
    bend_len = _positive(bend_len_mm, "bend_len_mm")
    width = _positive(width_mm, "width_mm")
    pitch = _positive(slit_pitch_mm, "slit_pitch_mm")
    bridge = _positive(bridge_mm, "bridge_mm")
    kerf = _positive(kerf_mm, "kerf_mm", allow_zero=True)
    thickness = _positive(thickness_mm, "thickness_mm")
    if bridge < MIN_HINGE_BRIDGE_MM - 1e-9:
        raise ValueError(f"bridge_mm {bridge:.2f} < {MIN_HINGE_BRIDGE_MM:.1f} mm; the bridges snap on the first fold")
    if pitch <= kerf + 1e-9:
        raise ValueError(f"slit_pitch_mm {pitch:.2f} must exceed kerf_mm {kerf:.2f} or the slits merge")
    slit_len = width - bridge
    if slit_len < 1.0:
        raise ValueError(f"width_mm {width:.2f} - bridge_mm {bridge:.2f} leaves {slit_len:.2f} mm of slit (< 1.0 mm)")
    count = int(math.floor(bend_len / pitch + 1e-9))
    if count < MIN_HINGE_SLITS:
        raise ValueError(f"bend_len_mm {bend_len:.2f} at pitch {pitch:.2f} gives only {count} slit(s) (< {MIN_HINGE_SLITS})")
    actual_pitch = bend_len / count
    slits: list[dict[str, Any]] = []
    for index in range(count):
        from_edge = index % 2 == 0
        slits.append(
            {
                "index": index,
                "x_mm": round((index + 0.5) * actual_pitch, 6),
                "y_start_mm": 0.0 if from_edge else bridge,
                "y_end_mm": slit_len if from_edge else width,
                "length_mm": round(slit_len, 6),
                "bridge_side": "far" if from_edge else "near",
            }
        )
    return {
        "bend_len_mm": bend_len,
        "width_mm": width,
        "slit_pitch_mm": pitch,
        "slit_pitch_actual_mm": round(actual_pitch, 6),
        "bridge_mm": bridge,
        "kerf_mm": kerf,
        "thickness_mm": thickness,
        "slit_count": count,
        "slit_length_mm": round(slit_len, 6),
        "ligament_between_slits_mm": round(actual_pitch - kerf, 6),
        "cut_length_total_mm": round(count * slit_len, 6),
        "slit_orientation": "across_width",
        "bend_axis": "x",
        "grain_requirement": "slits_parallel_to_grain_for_solid_wood",
        "strip_closure_radius_mm": round(actual_pitch * thickness / kerf, 6) if kerf > 0.0 else None,
        "strip_closure_radius_basis": "R ~ pitch * thickness / kerf (rigid strips closing the kerf gap); estimate only, verify with a coupon",
        "slits": slits,
        "topology_contract": {"open_slit_count": count, "bridges_alternating": True},
    }


# --------------------------------------------------------------------------
# Beyond-box maker primitives: waffle rib, laminated layer, cantilever snap
# --------------------------------------------------------------------------

def _rounded_rect_points(x0: float, y0: float, x1: float, y1: float, r: float, arc_steps: int = 6) -> list[list[float]]:
    if r <= 1e-9:
        return _dedupe([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    r = min(r, (x1 - x0) * 0.5, (y1 - y0) * 0.5)
    pts: list[tuple[float, float]] = []
    corners = [
        (x1 - r, y0 + r, -math.pi / 2.0, 0.0),
        (x1 - r, y1 - r, 0.0, math.pi / 2.0),
        (x0 + r, y1 - r, math.pi / 2.0, math.pi),
        (x0 + r, y0 + r, math.pi, 1.5 * math.pi),
    ]
    for cx, cy, a0, a1 in corners:
        for k in range(arc_steps + 1):
            ang = a0 + (a1 - a0) * (k / arc_steps)
            pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    return _dedupe(pts)


def waffle_rib_panel_spec(
    w_mm: float,
    h_mm: float,
    thickness_mm: float,
    slots: Sequence[dict[str, Any]],
    *,
    kerf_mm: float = 0.15,
    fit_clearance_mm: float = 0.0,
    lead_in_chamfer_mm: float = 0.8,
    min_ligament_mm: float | None = None,
    wavy_edge: dict[str, Any] | None = None,
    oblique_slot_model: str = "cofifab",
) -> dict[str, Any]:
    """Return a waffle / egg-crate rib panel with true open cross-lap notches in the outer polygon.

    Each slot dict specifies ``edge`` ('top'|'bottom'|'left'|'right'), ``pos_mm``
    (center coordinate along that edge), ``depth_mm`` (cut depth into panel), and
    optional ``angle_deg`` (default 90.0; angled ribs default to the exact
    CofiFab SIGGRAPH 2016 formula ``t * (|cos(a)| + 1) / sin(a)``, or
    ``t / sin(a)`` when ``oblique_slot_model='projected'``). Drawn slot width is
    kerf-compensated: ``slot_drawn = t_eff - kerf_mm + fit_clearance_mm`` so the
    finished cut width equals ``t_eff + fit_clearance_mm``. Optional ``wavy_edge``
    adds a sinusoidal profile to an unslotted 'top' or 'bottom' edge.
    """
    width = _positive(w_mm, "w_mm")
    height = _positive(h_mm, "h_mm")
    thickness = _positive(thickness_mm, "thickness_mm")
    kerf = _positive(kerf_mm, "kerf_mm", allow_zero=True)
    chamfer = _positive(lead_in_chamfer_mm, "lead_in_chamfer_mm", allow_zero=True)
    clearance = float(fit_clearance_mm)
    if not math.isfinite(clearance):
        raise ValueError(f"fit_clearance_mm must be finite; got {fit_clearance_mm!r}")
    model_norm = str(oblique_slot_model).strip().lower()
    if model_norm not in ("cofifab", "projected"):
        raise ValueError(f"oblique_slot_model must be 'cofifab' or 'projected'; got {oblique_slot_model!r}")
    min_lig = _positive(min_ligament_mm, "min_ligament_mm") if min_ligament_mm is not None else max(1.5 * thickness, 5.0)
    min_web = max(1.5 * thickness, 4.0)

    if not isinstance(slots, Sequence) or isinstance(slots, (str, bytes, dict)):
        raise ValueError("slots must be a sequence of slot objects")

    edge_len = {"top": width, "bottom": width, "left": height, "right": height}
    cross_len = {"top": height, "bottom": height, "left": width, "right": width}
    by_edge: dict[str, list[dict[str, Any]]] = {edge: [] for edge in EDGE_ORDER}
    resolved_slots: list[dict[str, Any]] = []

    for idx, raw in enumerate(slots):
        if not isinstance(raw, dict):
            raise ValueError(f"slots[{idx}] must be a dict")
        edge = str(raw.get("edge", "")).strip().lower()
        if edge not in EDGE_ORDER:
            raise ValueError(f"slots[{idx}].edge must be one of {EDGE_ORDER}; got {edge!r}")
        pos = _positive(raw.get("pos_mm"), f"slots[{idx}].pos_mm")
        depth = _positive(raw.get("depth_mm"), f"slots[{idx}].depth_mm")
        angle = _positive(raw.get("angle_deg", 90.0), f"slots[{idx}].angle_deg")
        if angle < 30.0 - 1e-9 or angle > 150.0 + 1e-9:
            raise ValueError(f"slots[{idx}].angle_deg must be within [30, 150]; got {angle}")
        slot_calc = cofifab_oblique_slot_width_mm(
            thickness, angle, kerf_mm=kerf, fit_clearance_mm=clearance, model=model_norm
        )
        t_eff = slot_calc["effective_slot_w_mm"]
        slot_w = slot_calc["drawn_slot_w_mm"]
        if slot_w <= 0.5:
            raise ValueError(f"slots[{idx}] drawn slot width {slot_w:.3f} mm is too narrow")
        ligament = cross_len[edge] - depth
        if ligament < min_lig - 1e-9:
            raise ValueError(
                f"slots[{idx}] depth {depth:.2f} mm leaves only {ligament:.2f} mm ligament (< {min_lig:.2f} mm)"
            )
        half_mouth = slot_w * 0.5 + chamfer
        if pos - half_mouth < min_web - 1e-9 or pos + half_mouth > edge_len[edge] - min_web + 1e-9:
            raise ValueError(
                f"slots[{idx}] at pos_mm={pos:.2f} on {edge} leaves < {min_web:.2f} mm corner shoulder"
            )
        if chamfer > depth * 0.5:
            raise ValueError(f"slots[{idx}] lead_in_chamfer_mm {chamfer:.2f} exceeds half of depth {depth:.2f}")
        entry = {
            "index": idx,
            "edge": edge,
            "pos_mm": round(pos, 6),
            "depth_mm": round(depth, 6),
            "angle_deg": round(angle, 6),
            "oblique_slot_model": model_norm,
            "effective_thickness_mm": round(t_eff, 6),
            "drawn_slot_w_mm": round(slot_w, 6),
            "lead_in_chamfer_mm": round(chamfer, 6),
            "remaining_ligament_mm": round(ligament, 6),
        }
        by_edge[edge].append(entry)
        resolved_slots.append(entry)

    # Check spacing between adjacent slots on the same edge
    min_observed_ligament = min((s["remaining_ligament_mm"] for s in resolved_slots), default=min(width, height))
    for edge, items in by_edge.items():
        items.sort(key=lambda s: s["pos_mm"])
        for a, b in zip(items, items[1:]):
            gap = (b["pos_mm"] - b["drawn_slot_w_mm"] * 0.5 - chamfer) - (a["pos_mm"] + a["drawn_slot_w_mm"] * 0.5 + chamfer)
            if gap < min_web - 1e-9:
                raise ValueError(f"Adjacent slots on {edge} leave only {gap:.2f} mm web (< {min_web:.2f} mm)")
            min_observed_ligament = min(min_observed_ligament, gap)

    # Check opposing top/bottom and left/right slots do not pierce through each other
    for a_edge, b_edge, span in (("top", "bottom", height), ("left", "right", width)):
        for sa in by_edge[a_edge]:
            for sb in by_edge[b_edge]:
                if abs(sa["pos_mm"] - sb["pos_mm"]) < (sa["drawn_slot_w_mm"] + sb["drawn_slot_w_mm"]) * 0.5 + min_web:
                    rem = span - sa["depth_mm"] - sb["depth_mm"]
                    if rem < min_lig - 1e-9:
                        raise ValueError(
                            f"Opposing slots on {a_edge}/{b_edge} near {sa['pos_mm']:.1f} mm leave only {rem:.2f} mm ligament (< {min_lig:.2f} mm)"
                        )
                    min_observed_ligament = min(min_observed_ligament, rem)

    wave_edge_name: str | None = None
    wave_amp = 0.0
    wave_cycles = 1.0
    wave_phase = 0.0
    wave_samples = 24
    if wavy_edge is not None:
        if not isinstance(wavy_edge, dict):
            raise ValueError("wavy_edge must be a dict")
        wave_edge_name = str(wavy_edge.get("edge", "bottom")).strip().lower()
        if wave_edge_name not in ("top", "bottom"):
            raise ValueError("wavy_edge.edge must be 'top' or 'bottom'")
        if by_edge[wave_edge_name]:
            raise ValueError(f"wavy_edge on '{wave_edge_name}' cannot be combined with slots on the same edge")
        wave_amp = _positive(wavy_edge.get("amplitude_mm", 6.0), "wavy_edge.amplitude_mm")
        if wave_amp >= height * 0.35:
            raise ValueError(f"wavy_edge.amplitude_mm {wave_amp:.2f} is too large for panel height {height:.2f}")
        wave_cycles = _positive(wavy_edge.get("cycles", 1.5), "wavy_edge.cycles")
        wave_phase = float(wavy_edge.get("phase_rad", 0.0))
        wave_samples = max(8, int(wavy_edge.get("samples", 24)))

    def _walk_slotted_edge(
        start: tuple[float, float],
        direction: tuple[float, float],
        inward: tuple[float, float],
        length: float,
        items: list[dict[str, Any]],
        reverse_pos: bool,
    ) -> list[tuple[float, float]]:
        pts: list[tuple[float, float]] = [start]
        ordered = sorted(items, key=lambda s: (length - s["pos_mm"]) if reverse_pos else s["pos_mm"])
        for s in ordered:
            dist = (length - s["pos_mm"]) if reverse_pos else s["pos_mm"]
            hw = s["drawn_slot_w_mm"] * 0.5
            d = s["depth_mm"]
            c = s["lead_in_chamfer_mm"]
            def pt(u: float, v: float) -> tuple[float, float]:
                return (start[0] + direction[0] * u + inward[0] * v, start[1] + direction[1] * u + inward[1] * v)
            if c > 1e-9:
                pts.extend([pt(dist - hw - c, 0.0), pt(dist - hw, c), pt(dist - hw, d), pt(dist + hw, d), pt(dist + hw, c), pt(dist + hw + c, 0.0)])
            else:
                pts.extend([pt(dist - hw, 0.0), pt(dist - hw, d), pt(dist + hw, d), pt(dist + hw, 0.0)])
        pts.append((start[0] + direction[0] * length, start[1] + direction[1] * length))
        return pts

    outline: list[tuple[float, float]] = []
    # Top edge: (0, h) -> (w, h), inward (0, -1)
    if wave_edge_name == "top":
        for k in range(wave_samples + 1):
            t = k / wave_samples
            x = width * t
            y = height + wave_amp * math.sin(2.0 * math.pi * wave_cycles * t + wave_phase)
            outline.append((x, y))
    else:
        outline.extend(_walk_slotted_edge((0.0, height), (1.0, 0.0), (0.0, -1.0), width, by_edge["top"], reverse_pos=False))

    # Right edge: (w, h) -> (w, 0), inward (-1, 0)
    outline.extend(_walk_slotted_edge((width, height), (0.0, -1.0), (-1.0, 0.0), height, by_edge["right"], reverse_pos=True))

    # Bottom edge: (w, 0) -> (0, 0), inward (0, 1)
    if wave_edge_name == "bottom":
        for k in range(wave_samples + 1):
            t = k / wave_samples
            x = width * (1.0 - t)
            y = -wave_amp * (1.0 - math.cos(2.0 * math.pi * wave_cycles * (x / width) + wave_phase)) * 0.5
            outline.append((x, y))
    else:
        outline.extend(_walk_slotted_edge((width, 0.0), (-1.0, 0.0), (0.0, 1.0), width, by_edge["bottom"], reverse_pos=True))

    # Left edge: (0, 0) -> (0, h), inward (1, 0)
    outline.extend(_walk_slotted_edge((0.0, 0.0), (0.0, 1.0), (1.0, 0.0), height, by_edge["left"], reverse_pos=False))

    if outline:
        outline.append(outline[0])
    closed_outline = _dedupe(outline)
    xs = [p[0] for p in closed_outline]
    ys = [p[1] for p in closed_outline]
    return {
        "primitive": "waffle_rib",
        "panel_mm": {"w": width, "h": height},
        "bbox_mm": [round(min(xs), 6), round(min(ys), 6), round(max(xs), 6), round(max(ys), 6)],
        "thickness_mm": thickness,
        "kerf_mm": kerf,
        "fit_clearance_mm": clearance,
        "min_ligament_mm": round(min_observed_ligament, 6),
        "slots": resolved_slots,
        "wavy_edge": wave_edge_name,
        "outline_mm": closed_outline,
        "holes": [],
        "topology_contract": {
            "closed_outline": _is_closed(outline),
            "outline_vertices": len(closed_outline),
            "open_notches_merged": True,
            "floating_slot_rects": 0,
        },
    }


def laminated_layer_panel_spec(
    w_mm: float,
    h_mm: float,
    thickness_mm: float,
    *,
    corner_r_mm: float = 0.0,
    dowel_d_mm: float = 3.0,
    dowel_positions_mm: Sequence[Sequence[float]] | None = None,
    bolt_holes: Sequence[dict[str, Any]] | None = None,
    cavity_mm: dict[str, float] | None = None,
    kerf_mm: float = 0.15,
    dowel_clearance_mm: float = 0.0,
    min_wall_mm: float | None = None,
) -> dict[str, Any]:
    """Return a stacked/laminated layer panel with poka-yoke registration dowels and clearance checks.

    Enforces >= ``min_wall_mm`` (default ``max(1.5*t, 3.0)`` mm) between every
    hole and the outer boundary, between any two holes, and between every hole
    and an optional inner rectangular ``cavity_mm`` (``{x_mm, y_mm, w_mm, h_mm, corner_r_mm?}``).
    """
    width = _positive(w_mm, "w_mm")
    height = _positive(h_mm, "h_mm")
    thickness = _positive(thickness_mm, "thickness_mm")
    corner_r = _positive(corner_r_mm, "corner_r_mm", allow_zero=True)
    dowel_d = _positive(dowel_d_mm, "dowel_d_mm")
    kerf = _positive(kerf_mm, "kerf_mm", allow_zero=True)
    clearance = float(dowel_clearance_mm)
    if not math.isfinite(clearance):
        raise ValueError(f"dowel_clearance_mm must be finite; got {dowel_clearance_mm!r}")
    min_wall = _positive(min_wall_mm, "min_wall_mm") if min_wall_mm is not None else max(1.5 * thickness, 3.0)

    dowel_drawn_d = dowel_d - kerf + clearance
    if dowel_drawn_d <= 0.5:
        raise ValueError(f"Drawn dowel hole diameter {dowel_drawn_d:.3f} mm is too small")
    dowel_r = dowel_drawn_d * 0.5

    if dowel_positions_mm is None:
        inset = min_wall + dowel_r + 2.0
        if 2.0 * inset + 6.0 >= min(width, height):
            raise ValueError(f"Panel {width:.1f}x{height:.1f} mm is too small for default asymmetric registration dowels")
        # Asymmetric by 6 mm on Y so 180-deg flip is physically impossible (poka-yoke)
        dowels = [(inset, inset), (width - inset, height - inset - 6.0)]
    else:
        if len(dowel_positions_mm) < 2:
            raise ValueError("laminated_layer_panel_spec requires at least 2 registration dowel holes")
        dowels = [(float(p[0]), float(p[1])) for p in dowel_positions_mm]

    # Check 180-deg rotational asymmetry (poka-yoke)
    rotated = [(width - x, height - y) for x, y in dowels]
    max_rot_diff = max(min(math.hypot(rx - dx, ry - dy) for dx, dy in dowels) for rx, ry in rotated)
    poka_yoke_asymmetric = max_rot_diff > 1.0

    all_circles: list[dict[str, Any]] = []
    for idx, (cx, cy) in enumerate(dowels):
        all_circles.append({"kind": "dowel", "label": f"dowel[{idx}]", "cx_mm": round(cx, 6), "cy_mm": round(cy, 6), "d_mm": round(dowel_drawn_d, 6), "r": dowel_r})
    for idx, hole in enumerate(bolt_holes or []):
        if not isinstance(hole, dict):
            raise ValueError(f"bolt_holes[{idx}] must be a dict")
        cx = _positive(hole.get("cx_mm", hole.get("x_mm")), f"bolt_holes[{idx}].cx_mm", allow_zero=True)
        cy = _positive(hole.get("cy_mm", hole.get("y_mm")), f"bolt_holes[{idx}].cy_mm", allow_zero=True)
        d = _positive(hole.get("d_mm", hole.get("diameter_mm")), f"bolt_holes[{idx}].d_mm")
        all_circles.append({"kind": "bolt", "label": f"bolt[{idx}]", "cx_mm": round(cx, 6), "cy_mm": round(cy, 6), "d_mm": round(d, 6), "r": d * 0.5})

    min_observed = float("inf")
    for c in all_circles:
        edge_clear = min(c["cx_mm"] - c["r"], width - c["cx_mm"] - c["r"], c["cy_mm"] - c["r"], height - c["cy_mm"] - c["r"])
        if edge_clear < min_wall - 1e-9:
            raise ValueError(f"{c['label']} leaves only {edge_clear:.2f} mm to panel edge (< {min_wall:.2f} mm)")
        min_observed = min(min_observed, edge_clear)

    for i in range(len(all_circles)):
        for j in range(i + 1, len(all_circles)):
            a, b = all_circles[i], all_circles[j]
            gap = math.hypot(a["cx_mm"] - b["cx_mm"], a["cy_mm"] - b["cy_mm"]) - a["r"] - b["r"]
            if gap < min_wall - 1e-9:
                raise ValueError(f"{a['label']} and {b['label']} are only {gap:.2f} mm apart (< {min_wall:.2f} mm)")
            min_observed = min(min_observed, gap)

    holes_out: list[dict[str, Any]] = [{"cx_mm": c["cx_mm"], "cy_mm": c["cy_mm"], "d_mm": c["d_mm"]} for c in all_circles]
    cavity_report: dict[str, Any] | None = None
    if cavity_mm is not None:
        if not isinstance(cavity_mm, dict):
            raise ValueError("cavity_mm must be a dict")
        cx0 = _positive(cavity_mm.get("x_mm"), "cavity_mm.x_mm", allow_zero=True)
        cy0 = _positive(cavity_mm.get("y_mm"), "cavity_mm.y_mm", allow_zero=True)
        cw = _positive(cavity_mm.get("w_mm"), "cavity_mm.w_mm")
        ch = _positive(cavity_mm.get("h_mm"), "cavity_mm.h_mm")
        cr = _positive(cavity_mm.get("corner_r_mm", 1.5), "cavity_mm.corner_r_mm", allow_zero=True)
        cav_wall = min(cx0, cy0, width - (cx0 + cw), height - (cy0 + ch))
        if cav_wall < min_wall - 1e-9:
            raise ValueError(f"cavity_mm leaves only {cav_wall:.2f} mm outer wall (< {min_wall:.2f} mm)")
        min_observed = min(min_observed, cav_wall)
        for c in all_circles:
            # Distance from circle center to cavity rectangle
            dx = max(cx0 - c["cx_mm"], 0.0, c["cx_mm"] - (cx0 + cw))
            dy = max(cy0 - c["cy_mm"], 0.0, c["cy_mm"] - (cy0 + ch))
            if dx == 0.0 and dy == 0.0:
                raise ValueError(f"{c['label']} falls inside cavity_mm")
            dist_to_cav = math.hypot(dx, dy) - c["r"]
            if dist_to_cav < min_wall - 1e-9:
                raise ValueError(f"{c['label']} leaves only {dist_to_cav:.2f} mm to cavity_mm (< {min_wall:.2f} mm)")
            min_observed = min(min_observed, dist_to_cav)
        holes_out.append({"outline_mm": _rounded_rect_points(cx0, cy0, cx0 + cw, cy0 + ch, cr)})
        cavity_report = {"x_mm": cx0, "y_mm": cy0, "w_mm": cw, "h_mm": ch, "corner_r_mm": cr}

    outline = _rounded_rect_points(0.0, 0.0, width, height, corner_r)
    return {
        "primitive": "laminated_layer",
        "panel_mm": {"w": width, "h": height},
        "bbox_mm": [0.0, 0.0, round(width, 6), round(height, 6)],
        "thickness_mm": thickness,
        "kerf_mm": kerf,
        "dowel_drawn_d_mm": round(dowel_drawn_d, 6),
        "dowel_count": len(dowels),
        "bolt_count": len(bolt_holes or []),
        "cavity_mm": cavity_report,
        "min_ligament_mm": round(min_observed, 6),
        "poka_yoke_asymmetric": poka_yoke_asymmetric,
        "outline_mm": outline,
        "holes": holes_out,
        "topology_contract": {
            "closed_outline": True,
            "hole_collisions": 0,
            "poka_yoke_asymmetric": poka_yoke_asymmetric,
        },
    }


def cantilever_snap_panel_spec(
    w_mm: float,
    h_mm: float,
    thickness_mm: float,
    *,
    edge: str = "top",
    snap_pos_mm: float | None = None,
    arm_len_mm: float = 22.0,
    root_w_mm: float = 4.5,
    tip_w_mm: float = 3.0,
    hook_overhang_mm: float = 1.8,
    entrance_angle_deg: float = 30.0,
    relief_slot_w_mm: float = 2.0,
    root_radius_mm: float = 1.2,
    kerf_mm: float = 0.15,
    max_allowable_strain: float = 0.025,
) -> dict[str, Any]:
    """Return a panel with a true cantilever snap-fit latch integrated into the outer outline.

    The latch consists of two stress-relieved slots (with circular root fillets
    >= 1.0 mm) cut into the specified edge, framing a tapered cantilever arm with
    an angled entry barb protruding outward. Validates slenderness (L >= 4*root_w)
    and approximate root bending strain (``1.5 * root_w * deflection / L^2 <= max_allowable_strain``).
    """
    width = _positive(w_mm, "w_mm")
    height = _positive(h_mm, "h_mm")
    thickness = _positive(thickness_mm, "thickness_mm")
    arm_len = _positive(arm_len_mm, "arm_len_mm")
    root_w = _positive(root_w_mm, "root_w_mm")
    tip_w = _positive(tip_w_mm, "tip_w_mm")
    overhang = _positive(hook_overhang_mm, "hook_overhang_mm")
    entry_deg = _positive(entrance_angle_deg, "entrance_angle_deg")
    relief_w = _positive(relief_slot_w_mm, "relief_slot_w_mm")
    root_r = _positive(root_radius_mm, "root_radius_mm")
    kerf = _positive(kerf_mm, "kerf_mm", allow_zero=True)
    max_strain = _positive(max_allowable_strain, "max_allowable_strain")

    edge_norm = str(edge).strip().lower()
    if edge_norm not in ("top", "bottom", "left", "right"):
        raise ValueError(f"edge must be one of {EDGE_ORDER}; got {edge!r}")
    if root_r < 1.0 - 1e-9:
        raise ValueError(f"root_radius_mm {root_r:.2f} < 1.0 mm; sharp cantilever roots crack on first deflection")
    if tip_w < 2.0 - 1e-9 or root_w < tip_w - 1e-9:
        raise ValueError(f"Require root_w_mm ({root_w:.2f}) >= tip_w_mm ({tip_w:.2f}) >= 2.0 mm")
    if arm_len < 4.0 * root_w - 1e-9:
        raise ValueError(f"arm_len_mm {arm_len:.2f} < 4 * root_w_mm ({4.0 * root_w:.2f}); cantilever is too stiff and will snap")
    if not (15.0 - 1e-9 <= entry_deg <= 45.0 + 1e-9):
        raise ValueError(f"entrance_angle_deg must be in [15, 45]; got {entry_deg:.1f}")
    if relief_w < 2.0 * root_r - 1e-9:
        relief_w = 2.0 * root_r

    # Tapered cantilever root strain estimate: eps ~ 1.5 * h_root * y / L^2
    est_strain = 1.5 * root_w * overhang / (arm_len * arm_len)
    if est_strain > max_strain + 1e-9:
        raise ValueError(
            f"Estimated cantilever root strain {est_strain:.4f} exceeds max_allowable_strain {max_strain:.4f}; "
            "lengthen arm_len_mm or reduce hook_overhang_mm / root_w_mm"
        )

    edge_span = width if edge_norm in ("top", "bottom") else height
    depth_span = height if edge_norm in ("top", "bottom") else width
    pos = edge_span * 0.5 if snap_pos_mm is None else _positive(snap_pos_mm, "snap_pos_mm")
    min_shoulder = max(2.0 * thickness, 5.0)
    total_cut_w = root_w + 2.0 * relief_w
    if pos - total_cut_w * 0.5 < min_shoulder - 1e-9 or pos + total_cut_w * 0.5 > edge_span - min_shoulder + 1e-9:
        raise ValueError(f"Snap-fit latch at pos_mm={pos:.2f} leaves < {min_shoulder:.2f} mm shoulder on {edge_norm}")
    # Recess root inside panel so arm protrudes cleanly; keep >= min_shoulder back wall
    recess = arm_len * 0.65
    protrude = arm_len - recess
    if depth_span - recess < min_shoulder - 1e-9:
        raise ValueError(f"Panel depth {depth_span:.2f} mm cannot hold recessed cantilever ({recess:.2f} mm + {min_shoulder:.2f} mm wall)")

    # Build local 2D profile along the edge: u along edge (centered at pos), v outward (+v outside, -v inward)
    ramp_len = overhang / math.tan(math.radians(entry_deg))
    hook_back_v = protrude - min(ramp_len, protrude * 0.65)
    r = relief_w * 0.5
    arc_steps = 6

    def _semicircle(cu: float, cv: float, rad: float, a0: float, a1: float) -> list[tuple[float, float]]:
        return [(cu + rad * math.cos(a0 + (a1 - a0) * k / arc_steps), cv + rad * math.sin(a0 + (a1 - a0) * k / arc_steps)) for k in range(arc_steps + 1)]

    # Left relief slot goes inward to -(recess - r), semicircular root, then up left side of tapered arm
    left_outer_u = pos - root_w * 0.5 - relief_w
    left_root_cu = pos - root_w * 0.5 - r
    right_root_cu = pos + root_w * 0.5 + r
    right_outer_u = pos + root_w * 0.5 + relief_w
    root_cv = -(recess - r)

    local_latch: list[tuple[float, float]] = [(left_outer_u, 0.0)]
    local_latch.extend(_semicircle(left_root_cu, root_cv, r, math.pi, 2.0 * math.pi))
    # Tapered arm left edge -> hook tip -> barb overhang on +u side -> right arm edge
    local_latch.append((pos - tip_w * 0.5, protrude))
    local_latch.append((pos + tip_w * 0.5, protrude))
    local_latch.append((pos + tip_w * 0.5 + overhang, hook_back_v))
    local_latch.append((pos + tip_w * 0.5, hook_back_v))
    local_latch.extend(_semicircle(right_root_cu, root_cv, r, math.pi, 2.0 * math.pi))
    local_latch.append((right_outer_u, 0.0))

    # Map (u, v) into panel coordinates for the chosen edge (clockwise traversal)
    def _map_edge(e_name: str, u: float, v: float) -> tuple[float, float]:
        if e_name == "top":
            return (u, height + v)
        if e_name == "right":
            return (width + v, height - u)
        if e_name == "bottom":
            return (width - u, -v)
        return (-v, u)  # left

    corners_cw = {
        "top": ((0.0, height), (width, height)),
        "right": ((width, height), (width, 0.0)),
        "bottom": ((width, 0.0), (0.0, 0.0)),
        "left": ((0.0, 0.0), (0.0, height)),
    }
    outline: list[tuple[float, float]] = []
    for e_name in EDGE_ORDER:
        c0, c1 = corners_cw[e_name]
        outline.append(c0)
        if e_name == edge_norm:
            outline.extend(_map_edge(e_name, u, v) for u, v in local_latch)
        outline.append(c1)
    if outline:
        outline.append(outline[0])
    closed_outline = _dedupe(outline)
    xs = [p[0] for p in closed_outline]
    ys = [p[1] for p in closed_outline]
    return {
        "primitive": "cantilever_snap",
        "panel_mm": {"w": width, "h": height},
        "bbox_mm": [round(min(xs), 6), round(min(ys), 6), round(max(xs), 6), round(max(ys), 6)],
        "thickness_mm": thickness,
        "kerf_mm": kerf,
        "edge": edge_norm,
        "snap_metrics": {
            "snap_pos_mm": round(pos, 6),
            "arm_len_mm": round(arm_len, 6),
            "root_w_mm": round(root_w, 6),
            "tip_w_mm": round(tip_w, 6),
            "hook_overhang_mm": round(overhang, 6),
            "entrance_angle_deg": round(entry_deg, 6),
            "root_radius_mm": round(root_r, 6),
            "slenderness_ratio": round(arm_len / root_w, 4),
            "estimated_root_strain": round(est_strain, 6),
            "max_allowable_strain": round(max_strain, 6),
        },
        "outline_mm": closed_outline,
        "holes": [],
        "topology_contract": {
            "closed_outline": _is_closed(outline),
            "outline_vertices": len(closed_outline),
            "integrated_cantilever_latch": True,
        },
    }


def springfit_slot_panel_spec(
    w_mm: float,
    h_mm: float,
    thickness_mm: float,
    *,
    edge: str = "top",
    slot_pos_mm: float | None = None,
    slot_depth_mm: float = 18.0,
    beam_w_mm: float = 2.5,
    bump_mm: float = 0.45,
    relief_w_mm: float = 2.2,
    root_radius_mm: float = 1.1,
    lead_in_chamfer_mm: float = 0.6,
    kerf_mm: float = 0.15,
    max_deflection_mm: float = 1.2,
    max_allowable_strain: float = 0.025,
) -> dict[str, Any]:
    """Return a panel with a kerf-tolerant SpringFit cantilever-spring slot (HPI UIST 2019).

    Replaces one rigid slot wall with a slender bending cantilever beam backed by
    a stress-relieved relief pocket (circular root fillet >= 1.0 mm) and an inward
    contact bump. Bending stiffness scales as ``(beam_w / slot_depth)^3``, allowing
    consistent hand-assembly holding force across +/- 0.5-1.5 mm sheet-thickness
    and kerf drift without cracking acrylic or jamming plywood.
    """
    width = _positive(w_mm, "w_mm")
    height = _positive(h_mm, "h_mm")
    thickness = _positive(thickness_mm, "thickness_mm")
    depth = _positive(slot_depth_mm, "slot_depth_mm")
    beam_w = _positive(beam_w_mm, "beam_w_mm")
    bump = _positive(bump_mm, "bump_mm")
    relief_w = _positive(relief_w_mm, "relief_w_mm")
    root_r = _positive(root_radius_mm, "root_radius_mm")
    chamfer = _positive(lead_in_chamfer_mm, "lead_in_chamfer_mm", allow_zero=True)
    kerf = _positive(kerf_mm, "kerf_mm", allow_zero=True)
    max_defl = _positive(max_deflection_mm, "max_deflection_mm")
    max_strain = _positive(max_allowable_strain, "max_allowable_strain")

    edge_norm = str(edge).strip().lower()
    if edge_norm not in EDGE_ORDER:
        raise ValueError(f"edge must be one of {EDGE_ORDER}; got {edge!r}")
    if root_r < 1.0 - 1e-9:
        raise ValueError(f"root_radius_mm {root_r:.2f} < 1.0 mm; sharp SpringFit roots crack under cyclic deflection")
    if beam_w < 2.0 - 1e-9:
        raise ValueError(f"beam_w_mm {beam_w:.2f} < 2.0 mm; spring beam is too fragile for laser cutting")
    if depth < 4.0 * beam_w - 1e-9:
        raise ValueError(
            f"slot_depth_mm {depth:.2f} < 4 * beam_w_mm ({4.0 * beam_w:.2f}); cantilever spring is too stiff"
        )
    if max_defl > 1.5 + 1e-9:
        raise ValueError(f"max_deflection_mm {max_defl:.2f} > 1.5 mm exceeds SpringFit elastic design envelope")
    if relief_w < 2.0 * root_r - 1e-9:
        relief_w = 2.0 * root_r
    if relief_w < max_defl + 0.4 - 1e-9:
        raise ValueError(
            f"relief_w_mm {relief_w:.2f} is too narrow for max_deflection_mm {max_defl:.2f} (+ 0.4 mm clearance)"
        )

    drawn_slot_w = thickness - kerf + bump
    contact_gap = drawn_slot_w - bump + kerf
    if drawn_slot_w - bump < 0.8 - 1e-9:
        raise ValueError(f"SpringFit contact bump {bump:.2f} mm leaves < 0.8 mm open throat in {drawn_slot_w:.2f} mm slot")
    if chamfer > depth * 0.25:
        raise ValueError(f"lead_in_chamfer_mm {chamfer:.2f} exceeds 25% of slot_depth_mm {depth:.2f}")

    est_strain = 1.5 * beam_w * max_defl / (depth * depth)
    if est_strain > max_strain + 1e-9:
        raise ValueError(
            f"Estimated SpringFit root strain {est_strain:.4f} exceeds max_allowable_strain {max_strain:.4f}; "
            "increase slot_depth_mm or narrow beam_w_mm"
        )

    edge_span = width if edge_norm in ("top", "bottom") else height
    depth_span = height if edge_norm in ("top", "bottom") else width
    min_shoulder = max(2.0 * thickness, 5.0)
    min_ligament = max(1.5 * thickness, 5.0)
    pos = edge_span * 0.5 if slot_pos_mm is None else _positive(slot_pos_mm, "slot_pos_mm")
    hw = drawn_slot_w * 0.5
    left_extent = hw + chamfer
    right_extent = hw + beam_w + relief_w
    if pos - left_extent < min_shoulder - 1e-9 or pos + right_extent > edge_span - min_shoulder + 1e-9:
        raise ValueError(
            f"SpringFit slot at pos_mm={pos:.2f} leaves < {min_shoulder:.2f} mm shoulder on {edge_norm}"
        )
    if depth_span - depth < min_ligament - 1e-9:
        raise ValueError(
            f"slot_depth_mm {depth:.2f} leaves only {depth_span - depth:.2f} mm ligament (< {min_ligament:.2f} mm)"
        )

    r = relief_w * 0.5
    arc_steps = 6
    root_cv = -(depth - r)
    root_cu = pos + hw + beam_w + r

    # Local (u along edge, v outward; v < 0 goes inward into panel)
    local_pts: list[tuple[float, float]] = []
    if chamfer > 1e-9:
        local_pts.extend([(pos - hw - chamfer, 0.0), (pos - hw, -chamfer)])
    else:
        local_pts.append((pos - hw, 0.0))
    # Rigid left wall -> slot floor -> compliant right wall with inward contact bump
    local_pts.extend([
        (pos - hw, -depth),
        (pos + hw, -depth),
        (pos + hw, -depth * 0.45),
        (pos + hw - bump, -depth * 0.22),
        (pos + hw, -max(chamfer, 0.5)),
        (pos + hw, 0.0),
        (pos + hw + beam_w, 0.0),
    ])
    # Semicircular stress-relieved pocket behind the spring beam
    for k in range(arc_steps + 1):
        ang = math.pi + math.pi * (k / arc_steps)
        local_pts.append((root_cu + r * math.cos(ang), root_cv + r * math.sin(ang)))
    local_pts.append((pos + hw + beam_w + relief_w, 0.0))

    def _map_edge(e_name: str, u: float, v: float) -> tuple[float, float]:
        if e_name == "top":
            return (u, height + v)
        if e_name == "right":
            return (width + v, height - u)
        if e_name == "bottom":
            return (width - u, -v)
        return (-v, u)

    corners_cw = {
        "top": ((0.0, height), (width, height)),
        "right": ((width, height), (width, 0.0)),
        "bottom": ((width, 0.0), (0.0, 0.0)),
        "left": ((0.0, 0.0), (0.0, height)),
    }
    outline: list[tuple[float, float]] = []
    for e_name in EDGE_ORDER:
        c0, c1 = corners_cw[e_name]
        outline.append(c0)
        if e_name == edge_norm:
            outline.extend(_map_edge(e_name, u, v) for u, v in local_pts)
        outline.append(c1)
    if outline:
        outline.append(outline[0])
    closed_outline = _dedupe(outline)
    xs = [p[0] for p in closed_outline]
    ys = [p[1] for p in closed_outline]
    return {
        "primitive": "springfit_slot",
        "panel_mm": {"w": width, "h": height},
        "bbox_mm": [round(min(xs), 6), round(min(ys), 6), round(max(xs), 6), round(max(ys), 6)],
        "thickness_mm": thickness,
        "kerf_mm": kerf,
        "edge": edge_norm,
        "springfit_metrics": {
            "slot_pos_mm": round(pos, 6),
            "slot_depth_mm": round(depth, 6),
            "beam_w_mm": round(beam_w, 6),
            "bump_mm": round(bump, 6),
            "relief_w_mm": round(relief_w, 6),
            "root_radius_mm": round(root_r, 6),
            "drawn_slot_w_mm": round(drawn_slot_w, 6),
            "nominal_contact_gap_mm": round(contact_gap - bump, 6),
            "slenderness_ratio": round(depth / beam_w, 4),
            "stiffness_index_t_over_L_cubed": round((beam_w / depth) ** 3, 6),
            "max_deflection_mm": round(max_defl, 6),
            "estimated_root_strain": round(est_strain, 6),
            "max_allowable_strain": round(max_strain, 6),
            "remaining_ligament_mm": round(depth_span - depth, 6),
        },
        "outline_mm": closed_outline,
        "holes": [],
        "topology_contract": {
            "closed_outline": _is_closed(outline),
            "outline_vertices": len(closed_outline),
            "open_notches_merged": True,
            "springfit_compliant": True,
        },
    }


# --------------------------------------------------------------------------
# SVG export
# --------------------------------------------------------------------------

def _fmt(value: float) -> str:
    text = f"{float(value):.4f}".rstrip("0").rstrip(".")
    return "0" if text in {"-0", ""} else text


def _polygon_path(points: Sequence[Sequence[float]], dx: float = 0.0, dy: float = 0.0) -> str:
    closed = list(points)
    if len(closed) < 3:
        raise ValueError("A cut outline needs at least three points")
    commands = [f"M {_fmt(closed[0][0] + dx)} {_fmt(closed[0][1] + dy)}"]
    commands.extend(f"L {_fmt(x + dx)} {_fmt(y + dy)}" for x, y in closed[1:])
    commands.append("Z")
    return " ".join(commands)


def _xml_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def export_panels_to_svg(
    panels: Sequence[dict[str, Any]],
    bed_mm: Sequence[float],
    out_svg_path: str | Path,
    *,
    auto_label: bool = False,
) -> dict[str, Any]:
    """Write a 1:1 mm nesting SVG: inner cuts blue, outer outlines red, engraving green.

    Each panel is ``{"name", "x_mm", "y_mm", "w_mm", "h_mm", "outline_mm"?,
    "holes"?, "engraving"?, "part_id"?, "subassembly"?}``. Holes are circles
    (``d_mm``/``r_mm`` plus ``cx_mm``/``cy_mm``) or closed polygons
    (``outline_mm``), both in panel coordinates. All inner cuts of every panel
    are written before any outer outline, so a cutter that follows document
    order cuts holes first. Set ``auto_label=True`` to engrave centered part IDs
    on panels that do not already declare explicit ``engraving`` items.
    """
    if isinstance(bed_mm, (str, bytes)) or not isinstance(bed_mm, Sequence) or len(bed_mm) != 2:
        raise ValueError("bed_mm must be a [width, height] pair")
    bed_w = _positive(bed_mm[0], "bed_mm[0]")
    bed_h = _positive(bed_mm[1], "bed_mm[1]")
    if not isinstance(panels, Sequence) or isinstance(panels, (str, bytes, dict)) or not panels:
        raise ValueError("panels must be a non-empty sequence of panel objects")

    inner_chunks: list[str] = []
    outer_chunks: list[str] = []
    engrave_chunks: list[str] = []
    counts = {"inner_cut": 0, "outer_cut": 0, "engrave": 0}
    boxes: dict[str, list[float]] = {}
    names: set[str] = set()
    for index, panel in enumerate(panels):
        if not isinstance(panel, dict):
            raise ValueError(f"panels[{index}] must be an object")
        name = str(panel.get("name", panel.get("id", f"panel{index}"))).strip() or f"panel{index}"
        if name in names:
            raise ValueError(f"Duplicate panel name {name!r}")
        names.add(name)
        part_id = str(panel.get("part_id") or panel.get("id") or name).strip() or name
        subassembly = str(panel.get("subassembly") or panel.get("group") or "").strip()
        panel_attrs = f'data-panel="{_xml_escape(name)}" data-part-id="{_xml_escape(part_id)}"'
        if subassembly:
            panel_attrs += f' data-subassembly="{_xml_escape(subassembly)}"'
        x = _positive(panel.get("x_mm", panel.get("x", 0.0)), f"{name}.x_mm", allow_zero=True)
        y = _positive(panel.get("y_mm", panel.get("y", 0.0)), f"{name}.y_mm", allow_zero=True)
        w = _positive(panel.get("w_mm", panel.get("width_mm")), f"{name}.w_mm")
        h = _positive(panel.get("h_mm", panel.get("height_mm")), f"{name}.h_mm")
        outline = panel.get("outline_mm")
        outline_points = list(outline) if outline else [[0.0, 0.0], [w, 0.0], [w, h], [0.0, h]]
        if len(outline_points) < 3:
            raise ValueError(f"{name}.outline_mm needs at least three points")

        hole_chunks: list[str] = []
        for hole_index, hole in enumerate(panel.get("holes", []) or []):
            if not isinstance(hole, dict):
                raise ValueError(f"{name}.holes[{hole_index}] must be an object")
            label = f"{name}.holes[{hole_index}]"
            if hole.get("outline_mm") or hole.get("points_mm"):
                points = hole.get("outline_mm", hole.get("points_mm"))
                hole_chunks.append(f'<path d="{_polygon_path(points, x, y)}"/>')
            else:
                d = _optional(hole, ("d_mm", "diameter_mm"))
                r = _optional(hole, ("r_mm", "radius_mm"))
                if (d is None) == (r is None):
                    raise ValueError(f"{label} needs exactly one of d_mm or r_mm")
                radius = float(d) / 2.0 if d is not None else float(r)  # type: ignore[arg-type]
                _positive(radius, f"{label} diameter/radius")
                cx = _positive(hole.get("cx_mm", hole.get("x_mm", w / 2.0)), f"{label}.cx_mm", allow_zero=True)
                cy = _positive(hole.get("cy_mm", hole.get("y_mm", h / 2.0)), f"{label}.cy_mm", allow_zero=True)
                hole_chunks.append(f'<circle cx="{_fmt(cx + x)}" cy="{_fmt(cy + y)}" r="{_fmt(radius)}"/>')
        if hole_chunks:
            inner_chunks.append(f'    <g id="inner-{_xml_escape(name)}" {panel_attrs}>')
            inner_chunks.extend(f"      {chunk}" for chunk in hole_chunks)
            inner_chunks.append("    </g>")
            counts["inner_cut"] += len(hole_chunks)

        slit_chunks: list[str] = []
        for slit_index, slit in enumerate(panel.get("hinge_slits", []) or []):
            if not isinstance(slit, dict):
                raise ValueError(f"{name}.hinge_slits[{slit_index}] must be an object")
            label = f"{name}.hinge_slits[{slit_index}]"
            if "x1_mm" in slit and "y1_mm" in slit and "x2_mm" in slit and "y2_mm" in slit:
                sx1 = _positive(slit["x1_mm"], f"{label}.x1_mm", allow_zero=True)
                sy1 = _positive(slit["y1_mm"], f"{label}.y1_mm", allow_zero=True)
                sx2 = _positive(slit["x2_mm"], f"{label}.x2_mm", allow_zero=True)
                sy2 = _positive(slit["y2_mm"], f"{label}.y2_mm", allow_zero=True)
            elif "x_mm" in slit and "y_start_mm" in slit and "y_end_mm" in slit:
                ox = float(slit.get("offset_x_mm", 0.0))
                oy = float(slit.get("offset_y_mm", 0.0))
                sx1 = _positive(float(slit["x_mm"]) + ox, f"{label}.x_mm", allow_zero=True)
                sy1 = _positive(float(slit["y_start_mm"]) + oy, f"{label}.y_start_mm", allow_zero=True)
                sx2 = sx1
                sy2 = _positive(float(slit["y_end_mm"]) + oy, f"{label}.y_end_mm", allow_zero=True)
            else:
                raise ValueError(f"{label} needs (x1_mm, y1_mm, x2_mm, y2_mm) or (x_mm, y_start_mm, y_end_mm)")
            slit_chunks.append(
                f'<line x1="{_fmt(sx1 + x)}" y1="{_fmt(sy1 + y)}" x2="{_fmt(sx2 + x)}" y2="{_fmt(sy2 + y)}"/>'
            )
        if slit_chunks:
            inner_chunks.append(
                f'    <g id="hinge-{_xml_escape(name)}" {panel_attrs} data-hinge-zone="true" data-kerf-offset="0">'
            )
            inner_chunks.extend(f"      {chunk}" for chunk in slit_chunks)
            inner_chunks.append("    </g>")
            counts["inner_cut"] += len(slit_chunks)
            counts["hinge_slit"] = counts.get("hinge_slit", 0) + len(slit_chunks)

        outer_chunks.append(f'    <g id="outer-{_xml_escape(name)}" {panel_attrs}>')
        outer_chunks.append(f'      <path d="{_polygon_path(outline_points, x, y)}"/>')
        outer_chunks.append("    </g>")
        counts["outer_cut"] += 1
        xs = [float(point[0]) for point in outline_points]
        ys = [float(point[1]) for point in outline_points]
        boxes[name] = [round(min(xs) + x, 6), round(min(ys) + y, 6), round(max(xs) + x, 6), round(max(ys) + y, 6)]

        text_chunks: list[str] = []
        for item_index, item in enumerate(panel.get("engraving", []) or []):
            if not isinstance(item, dict):
                raise ValueError(f"{name}.engraving[{item_index}] must be an object")
            tx = _positive(item.get("x_mm", item.get("x", 0.0)), f"engraving x", allow_zero=True)
            ty = _positive(item.get("y_mm", item.get("y", 0.0)), f"engraving y", allow_zero=True)
            if item.get("points_mm"):
                text_chunks.append(f'      <path fill="none" d="{_polygon_path(item["points_mm"], x, y)}"/>')
            elif isinstance(item.get("text"), str) and item["text"]:
                size = _positive(item.get("size_mm", 4.0), "engraving size_mm")
                text_chunks.append(
                    f'      <text x="{_fmt(tx + x)}" y="{_fmt(ty + y)}" font-size="{_fmt(size)}" '
                    f'font-family="sans-serif" fill="{LAYER_ENGRAVE}" stroke="none">{_xml_escape(item["text"])}</text>'
                )
            else:
                raise ValueError(f"{name}.engraving[{item_index}] needs 'text' or 'points_mm'")
        if auto_label and not text_chunks:
            box = boxes[name]
            cx = (box[0] + box[2]) * 0.5
            cy = (box[1] + box[3]) * 0.5
            label_size = max(2.2, min(4.5, min(box[2] - box[0], box[3] - box[1]) * 0.16))
            label_txt = f"{subassembly}:{name}" if subassembly else name
            text_chunks.append(
                f'      <text x="{_fmt(cx)}" y="{_fmt(cy)}" font-size="{_fmt(label_size)}" '
                f'text-anchor="middle" dominant-baseline="central" '
                f'font-family="sans-serif" fill="{LAYER_ENGRAVE}" stroke="none">{_xml_escape(label_txt)}</text>'
            )
        if text_chunks:
            engrave_chunks.append(f'    <g id="engrave-{_xml_escape(name)}" {panel_attrs}>')
            engrave_chunks.extend(text_chunks)
            engrave_chunks.append("    </g>")
            counts["engrave"] += len(text_chunks)

    outside = [name for name, box in boxes.items() if box[0] < 0.0 or box[1] < 0.0 or box[2] > bed_w or box[3] > bed_h]
    document = "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            "<!-- laser-enclosure nesting: 1 SVG user unit = 1 mm; blue = inner cut (first), red = outer cut, green = engrave -->",
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{_fmt(bed_w)}mm" height="{_fmt(bed_h)}mm" '
            f'viewBox="0 0 {_fmt(bed_w)} {_fmt(bed_h)}">',
            "  <title>laser-enclosure nesting</title>",
            f'  <g id="layer-inner-cut" data-layer="inner_cut" fill="none" stroke="{LAYER_INNER_CUT}" stroke-width="0.1">',
            *inner_chunks,
            "  </g>",
            f'  <g id="layer-outer-cut" data-layer="outer_cut" fill="none" stroke="{LAYER_OUTER_CUT}" stroke-width="0.1">',
            *outer_chunks,
            "  </g>",
            f'  <g id="layer-engrave" data-layer="engrave" fill="none" stroke="{LAYER_ENGRAVE}" stroke-width="0.1">',
            *engrave_chunks,
            "  </g>",
            "</svg>",
            "",
        ]
    )
    path = Path(out_svg_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(document, encoding="utf-8")
    return {
        "out_svg_path": str(path),
        "units": "mm",
        "bed_mm": [bed_w, bed_h],
        "panel_count": len(panels),
        "layer_counts": counts,
        "layer_colors": {"inner_cut": LAYER_INNER_CUT, "outer_cut": LAYER_OUTER_CUT, "engrave": LAYER_ENGRAVE},
        "panel_boxes_mm": boxes,
        "panels_outside_bed": outside,
    }


def _optional(mapping: dict[str, Any], keys: tuple[str, ...]) -> float | None:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return float(mapping[key])  # type: ignore[arg-type]
    return None


# --------------------------------------------------------------------------
# 2D -> 3D SSOT extrusion (pure-stdlib watertight binary STL)
# --------------------------------------------------------------------------

def _signed_area_2d(poly: Sequence[tuple[float, float]]) -> float:
    n = len(poly)
    if n < 3:
        return 0.0
    acc = 0.0
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        acc += x1 * y2 - x2 * y1
    return acc * 0.5


def _clean_ring_2d(points: Sequence[Sequence[float]], tol: float = 1e-6) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for p in points:
        pt = (float(p[0]), float(p[1]))
        if not out or math.hypot(pt[0] - out[-1][0], pt[1] - out[-1][1]) > tol:
            out.append(pt)
    if len(out) > 1 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) <= tol:
        out.pop()
    return out


def _orient_ring(poly: list[tuple[float, float]], *, ccw: bool) -> list[tuple[float, float]]:
    area = _signed_area_2d(poly)
    if (ccw and area < 0.0) or (not ccw and area > 0.0):
        return list(reversed(poly))
    return list(poly)


def _cross_2d(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _point_in_tri_2d(
    p: tuple[float, float],
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
    eps: float = 1e-9,
) -> bool:
    c1 = _cross_2d(a, b, p)
    c2 = _cross_2d(b, c, p)
    c3 = _cross_2d(c, a, p)
    return c1 >= -eps and c2 >= -eps and c3 >= -eps


def _in_cone_2d(
    prev_pt: tuple[float, float],
    curr_pt: tuple[float, float],
    next_pt: tuple[float, float],
    target: tuple[float, float],
    eps: float = 1e-9,
) -> bool:
    """True when ray curr_pt -> target enters the strict interior of corner prev_pt->curr_pt->next_pt.

    Works identically for CCW outer polygons and CW holes (solid interior is always on the left).
    """
    c = _cross_2d(prev_pt, curr_pt, next_pt)
    if c > eps:
        return _cross_2d(prev_pt, curr_pt, target) > eps and _cross_2d(curr_pt, next_pt, target) > eps
    if c < -eps:
        return _cross_2d(prev_pt, curr_pt, target) > eps or _cross_2d(curr_pt, next_pt, target) > eps
    # Collinear corner: distinguish 180-deg straight edge vs 360-deg bridge spike (prev == next)
    dot = (prev_pt[0] - curr_pt[0]) * (next_pt[0] - curr_pt[0]) + (prev_pt[1] - curr_pt[1]) * (next_pt[1] - curr_pt[1])
    if dot < 0.0:
        return _cross_2d(prev_pt, curr_pt, target) > eps
    # Bridge spike (interior spans full circle except along curr_pt -> prev_pt)
    dx, dy = prev_pt[0] - curr_pt[0], prev_pt[1] - curr_pt[1]
    tx, ty = target[0] - curr_pt[0], target[1] - curr_pt[1]
    if abs(dx * ty - dy * tx) <= eps and (dx * tx + dy * ty) > 0.0:
        return False
    return True


def _on_open_segment_2d(
    a: tuple[float, float],
    b: tuple[float, float],
    p: tuple[float, float],
    eps: float = 1e-9,
) -> bool:
    if math.hypot(p[0] - a[0], p[1] - a[1]) <= eps or math.hypot(p[0] - b[0], p[1] - b[1]) <= eps:
        return False
    if abs(_cross_2d(a, b, p)) > eps * max(1.0, math.hypot(b[0] - a[0], b[1] - a[1])):
        return False
    return (
        min(a[0], b[0]) - eps <= p[0] <= max(a[0], b[0]) + eps
        and min(a[1], b[1]) - eps <= p[1] <= max(a[1], b[1]) + eps
    )


def _segments_intersect_open_2d(
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    p4: tuple[float, float],
    eps: float = 1e-9,
) -> bool:
    """True if open segment (p1, p2) crosses or touches closed segment [p3, p4] away from shared endpoints."""
    if (
        max(p1[0], p2[0]) < min(p3[0], p4[0]) - eps
        or max(p3[0], p4[0]) < min(p1[0], p2[0]) - eps
        or max(p1[1], p2[1]) < min(p3[1], p4[1]) - eps
        or max(p3[1], p4[1]) < min(p1[1], p2[1]) - eps
    ):
        return False
    d1 = _cross_2d(p3, p4, p1)
    d2 = _cross_2d(p3, p4, p2)
    d3 = _cross_2d(p1, p2, p3)
    d4 = _cross_2d(p1, p2, p4)
    if ((d1 > eps and d2 < -eps) or (d1 < -eps and d2 > eps)) and (
        (d3 > eps and d4 < -eps) or (d3 < -eps and d4 > eps)
    ):
        return True
    if (
        _on_open_segment_2d(p1, p2, p3, eps)
        or _on_open_segment_2d(p1, p2, p4, eps)
        or _on_open_segment_2d(p3, p4, p1, eps)
        or _on_open_segment_2d(p3, p4, p2, eps)
    ):
        return True
    return False


def _bridge_hole_into_outer(
    outer: list[tuple[float, float]],
    hole: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    """Merge one CW hole into a CCW outer polygon via a cone-valid, non-crossing visibility bridge."""
    n_hole = len(hole)
    n_out = len(outer)
    m_idx = max(range(n_hole), key=lambda i: (hole[i][0], -hole[i][1]))
    m_pt = hole[m_idx]
    m_prev = hole[(m_idx - 1) % n_hole]
    m_next = hole[(m_idx + 1) % n_hole]
    mx, my = m_pt

    def _is_valid_bridge(idx: int) -> bool:
        target = outer[idx]
        if math.hypot(target[0] - mx, target[1] - my) <= 1e-9:
            return False
        if not _in_cone_2d(m_prev, m_pt, m_next, target):
            return False
        if not _in_cone_2d(outer[(idx - 1) % n_out], target, outer[(idx + 1) % n_out], m_pt):
            return False
        for k in range(n_out):
            if _segments_intersect_open_2d(m_pt, target, outer[k], outer[(k + 1) % n_out]):
                return False
        for k in range(n_hole):
            if _segments_intersect_open_2d(m_pt, target, hole[k], hole[(k + 1) % n_hole]):
                return False
        return True

    # Prefer vertices to the right (x >= mx) ordered by distance; fall back to any visible vertex.
    candidates = sorted(
        range(n_out),
        key=lambda i: (0 if outer[i][0] >= mx - 1e-9 else 1, math.hypot(outer[i][0] - mx, outer[i][1] - my)),
    )
    p_idx = -1
    for i in candidates:
        if _is_valid_bridge(i):
            p_idx = i
            break

    if p_idx < 0:
        for i in candidates:
            if _in_cone_2d(outer[(i - 1) % n_out], outer[i], outer[(i + 1) % n_out], m_pt):
                p_idx = i
                break
    if p_idx < 0:
        p_idx = candidates[0]

    reordered_hole = hole[m_idx:] + hole[:m_idx] + [hole[m_idx]]
    return outer[: p_idx + 1] + reordered_hole + outer[p_idx:]


def _triangulate_polygon_with_holes(
    outer_pts: Sequence[Sequence[float]],
    holes_pts: Sequence[Sequence[Sequence[float]]] = (),
) -> tuple[list[tuple[float, float]], list[tuple[int, int, int]]]:
    """Pure-stdlib ear-clipping triangulation for a 2D polygon with optional holes."""
    outer = _orient_ring(_clean_ring_2d(outer_pts), ccw=True)
    if len(outer) < 3:
        raise ValueError("Outer outline must have at least 3 distinct vertices")
    holes: list[list[tuple[float, float]]] = []
    for h in holes_pts:
        ring = _orient_ring(_clean_ring_2d(h), ccw=False)
        if len(ring) >= 3 and abs(_signed_area_2d(ring)) > 1e-9:
            holes.append(ring)
    holes.sort(key=lambda r: max(p[0] for p in r), reverse=True)
    merged = list(outer)
    for hole in holes:
        merged = _bridge_hole_into_outer(merged, hole)

    verts = list(merged)
    indices = list(range(len(verts)))
    triangles: list[tuple[int, int, int]] = []
    max_iters = max(len(indices) * len(indices), 64)
    iters = 0

    while len(indices) > 3 and iters < max_iters:
        iters += 1
        ear_found = False
        n = len(indices)
        # First collapse any zero-width bridge spikes (a -> b -> a) safely (bridge edges cancel).
        for i in range(n):
            i_prev = indices[(i - 1) % n]
            i_next = indices[(i + 1) % n]
            if verts[i_prev] == verts[i_next]:
                indices.pop(i)
                ear_found = True
                break
        if ear_found:
            continue

        for i in range(n):
            i_prev = indices[(i - 1) % n]
            i_curr = indices[i]
            i_next = indices[(i + 1) % n]
            a, b, c = verts[i_prev], verts[i_curr], verts[i_next]
            if _cross_2d(a, b, c) <= 1e-10:
                continue
            blocked = False
            for j in range(n):
                ij = indices[j]
                if ij in (i_prev, i_curr, i_next):
                    continue
                p = verts[ij]
                if p == a or p == b or p == c:
                    continue
                if _point_in_tri_2d(p, a, b, c, eps=1e-9):
                    blocked = True
                    break
            if not blocked:
                # Guard against edges (including from duplicate bridge vertices) crossing diagonal (a, c)
                for j in range(n):
                    u_idx = indices[j]
                    v_idx = indices[(j + 1) % n]
                    if u_idx in (i_prev, i_curr, i_next) and v_idx in (i_prev, i_curr, i_next):
                        continue
                    u_pt, v_pt = verts[u_idx], verts[v_idx]
                    if _segments_intersect_open_2d(a, c, u_pt, v_pt):
                        blocked = True
                        break
                    if (u_pt == b or v_pt == b) and _point_in_tri_2d(
                        ((u_pt[0] + v_pt[0]) * 0.5, (u_pt[1] + v_pt[1]) * 0.5), a, b, c, eps=-1e-9
                    ):
                        blocked = True
                        break
            if not blocked:
                triangles.append((i_prev, i_curr, i_next))
                indices.pop(i)
                ear_found = True
                break
        if not ear_found:
            # Fallback: pick the largest positive-area ear (never silently drop a boundary vertex -> avoids T-junctions)
            best_i = max(
                range(n),
                key=lambda k: _cross_2d(verts[indices[(k - 1) % n]], verts[indices[k]], verts[indices[(k + 1) % n]]),
            )
            a = verts[indices[(best_i - 1) % n]]
            b = verts[indices[best_i]]
            c = verts[indices[(best_i + 1) % n]]
            if _cross_2d(a, b, c) > 1e-10:
                triangles.append((indices[(best_i - 1) % n], indices[best_i], indices[(best_i + 1) % n]))
                indices.pop(best_i)
            else:
                break

    if len(indices) == 3:
        a, b, c = verts[indices[0]], verts[indices[1]], verts[indices[2]]
        if abs(_cross_2d(a, b, c)) > 1e-10:
            triangles.append((indices[0], indices[1], indices[2]))
    return verts, triangles


def _panel_2d_rings(
    panel: dict[str, Any],
    circle_segments: int = 24,
) -> tuple[list[tuple[float, float]], list[list[tuple[float, float]]]]:
    """Extract CCW outer ring and CW hole rings from a laser_primitives panel dict."""
    w = _positive(panel.get("w_mm", panel.get("width_mm", 1.0)), "panel.w_mm")
    h = _positive(panel.get("h_mm", panel.get("height_mm", 1.0)), "panel.h_mm")
    outline = panel.get("outline_mm")
    outer_raw = list(outline) if outline else [[0.0, 0.0], [w, 0.0], [w, h], [0.0, h]]
    outer = _orient_ring(_clean_ring_2d(outer_raw), ccw=True)
    holes: list[list[tuple[float, float]]] = []
    for hole in panel.get("holes", []) or []:
        if not isinstance(hole, dict):
            continue
        if hole.get("outline_mm") or hole.get("points_mm"):
            pts = hole.get("outline_mm", hole.get("points_mm"))
            ring = _orient_ring(_clean_ring_2d(pts), ccw=False)
            if len(ring) >= 3:
                holes.append(ring)
        else:
            d = _optional(hole, ("d_mm", "diameter_mm"))
            r = _optional(hole, ("r_mm", "radius_mm"))
            rad = float(d) * 0.5 if d is not None else (float(r) if r is not None else 0.0)
            if rad > 0.0:
                cx = float(hole.get("cx_mm", hole.get("x_mm", w * 0.5)))
                cy = float(hole.get("cy_mm", hole.get("y_mm", h * 0.5)))
                ring = [
                    (
                        cx + rad * math.cos(-2.0 * math.pi * k / circle_segments),
                        cy + rad * math.sin(-2.0 * math.pi * k / circle_segments),
                    )
                    for k in range(circle_segments)
                ]
                holes.append(ring)
    return outer, holes


def _transform_pt_3d(
    pt: tuple[float, float, float],
    pos_mm: Sequence[float] = (0.0, 0.0, 0.0),
    rot_deg: Sequence[float] = (0.0, 0.0, 0.0),
) -> tuple[float, float, float]:
    x, y, z = pt
    rx, ry, rz = (
        math.radians(float(rot_deg[0])),
        math.radians(float(rot_deg[1])),
        math.radians(float(rot_deg[2])),
    )
    if rx:
        cy, sy = math.cos(rx), math.sin(rx)
        y, z = y * cy - z * sy, y * sy + z * cy
    if ry:
        cx, sx = math.cos(ry), math.sin(ry)
        x, z = x * cx + z * sx, -x * sx + z * cx
    if rz:
        cz, sz = math.cos(rz), math.sin(rz)
        x, y = x * cz - y * sz, x * sz + y * cz
    return (x + float(pos_mm[0]), y + float(pos_mm[1]), z + float(pos_mm[2]))


def _panel_extrusion_triangles(
    panel: dict[str, Any],
    thickness_mm: float,
    *,
    pos_mm: Sequence[float] = (0.0, 0.0, 0.0),
    rot_deg: Sequence[float] = (0.0, 0.0, 0.0),
    circle_segments: int = 24,
) -> tuple[list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]], float]:
    """Extrude a 2D panel (outline + holes) to 3D triangles in [0, thickness_mm] + optional transform."""
    t = _positive(thickness_mm, "thickness_mm")
    outer, holes = _panel_2d_rings(panel, circle_segments=circle_segments)
    verts2d, tris2d = _triangulate_polygon_with_holes(outer, holes)
    net_area = abs(_signed_area_2d(outer)) - sum(abs(_signed_area_2d(h)) for h in holes)
    tris3d: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []

    def tf(p3: tuple[float, float, float]) -> tuple[float, float, float]:
        return _transform_pt_3d(p3, pos_mm=pos_mm, rot_deg=rot_deg)

    for i0, i1, i2 in tris2d:
        x0, y0 = verts2d[i0]
        x1, y1 = verts2d[i1]
        x2, y2 = verts2d[i2]
        tris3d.append((tf((x0, y0, t)), tf((x1, y1, t)), tf((x2, y2, t))))
        tris3d.append((tf((x0, y0, 0.0)), tf((x2, y2, 0.0)), tf((x1, y1, 0.0))))

    for ring in [outer, *holes]:
        n = len(ring)
        for i in range(n):
            x0, y0 = ring[i]
            x1, y1 = ring[(i + 1) % n]
            b0 = tf((x0, y0, 0.0))
            b1 = tf((x1, y1, 0.0))
            t0 = tf((x0, y0, t))
            t1 = tf((x1, y1, t))
            tris3d.append((b0, b1, t1))
            tris3d.append((b0, t1, t0))

    return tris3d, max(0.0, net_area) * t


def _write_binary_stl(
    triangles: Sequence[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]],
    out_stl_path: str | Path,
    header_text: str = "laser_primitives 2D->3D SSOT",
) -> dict[str, Any]:
    path = Path(out_stl_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = header_text.encode("ascii", errors="replace")[:80].ljust(80, b" ")
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []
    buf = bytearray(header)
    buf.extend(struct.pack("<I", len(triangles)))
    for v0, v1, v2 in triangles:
        ux, uy, uz = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
        vx, vy, vz = v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        nlen = math.hypot(nx, ny, nz)
        if nlen > 1e-12:
            nx, ny, nz = nx / nlen, ny / nlen, nz / nlen
        else:
            nx, ny, nz = 0.0, 0.0, 0.0
        buf.extend(struct.pack("<12fH", nx, ny, nz, v0[0], v0[1], v0[2], v1[0], v1[1], v1[2], v2[0], v2[1], v2[2], 0))
        for v in (v0, v1, v2):
            xs.append(v[0])
            ys.append(v[1])
            zs.append(v[2])
    path.write_bytes(bytes(buf))
    bbox = (
        [round(min(xs), 4), round(min(ys), 4), round(min(zs), 4), round(max(xs), 4), round(max(ys), 4), round(max(zs), 4)]
        if xs
        else [0.0] * 6
    )
    return {
        "out_stl_path": str(path),
        "triangle_count": len(triangles),
        "bbox_mm": bbox,
        "size_bytes": len(buf),
    }


def extrude_panel_to_stl(
    panel: dict[str, Any],
    thickness_mm: float,
    out_stl_path: str | Path,
    *,
    pos_mm: Sequence[float] = (0.0, 0.0, 0.0),
    rot_deg: Sequence[float] = (0.0, 0.0, 0.0),
    circle_segments: int = 24,
) -> dict[str, Any]:
    """Extrude a single 2D laser panel dict into a watertight binary STL (2D -> 3D SSOT)."""
    tris, vol = _panel_extrusion_triangles(
        panel,
        thickness_mm,
        pos_mm=pos_mm,
        rot_deg=rot_deg,
        circle_segments=circle_segments,
    )
    meta = _write_binary_stl(tris, out_stl_path, header_text=f"SSOT panel: {panel.get('name', 'panel')}")
    meta["thickness_mm"] = float(thickness_mm)
    meta["volume_mm3"] = round(vol, 3)
    meta["ssot_source"] = "2d_laser_panel"
    return meta


def export_panels_to_stl_ssot(
    panels: Sequence[dict[str, Any]],
    thickness_mm: float,
    out_stl_path: str | Path,
    *,
    circle_segments: int = 24,
) -> dict[str, Any]:
    """Extrude a list of 2D laser panels into one assembled binary STL (each panel may carry pos_mm/rot_deg)."""
    if not panels:
        raise ValueError("panels must be non-empty")
    all_tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []
    total_vol = 0.0
    for panel in panels:
        t = float(panel.get("thickness_mm", thickness_mm))
        pos = panel.get("pos_mm", (0.0, 0.0, 0.0))
        rot = panel.get("rot_deg", (0.0, 0.0, 0.0))
        tris, vol = _panel_extrusion_triangles(panel, t, pos_mm=pos, rot_deg=rot, circle_segments=circle_segments)
        all_tris.extend(tris)
        total_vol += vol
    meta = _write_binary_stl(all_tris, out_stl_path, header_text=f"SSOT assembly ({len(panels)} panels)")
    meta["panel_count"] = len(panels)
    meta["thickness_mm"] = float(thickness_mm)
    meta["volume_mm3"] = round(total_vol, 3)
    meta["ssot_source"] = "2d_laser_panels"
    return meta


# --------------------------------------------------------------------------
# Multi-bed nesting planner (pure-stdlib FFDH shelf packer)
# --------------------------------------------------------------------------

def compute_sheet_nesting_plan(
    panels: Sequence[dict[str, Any]],
    *,
    beds: Sequence[Sequence[float]] = ((300.0, 200.0), (600.0, 400.0)),
    margin_mm: float = 10.0,
    spacing_mm: float = 2.5,
    allow_rotate: bool = True,
    group_by_subassembly: bool = True,
    packer: str = "shelf",
) -> list[dict[str, Any]]:
    """Compute multi-bed sheet counts, utilization %, and shelf-packed placement plans.

    When ``group_by_subassembly=True`` and at least one panel carries a
    ``subassembly`` (or ``group``) tag, applies Roadkill-style subassembly-grouped
    nesting (HPI CHI 2023): panels belonging to the same subassembly are packed
    contiguously on dedicated shelves / sheets so post-cut picking and assembly
    stay physically co-located. Otherwise falls back to standard height-sorted FFDH.
    """
    margin = _positive(margin_mm, "margin_mm", allow_zero=True)
    spacing = _positive(spacing_mm, "spacing_mm", allow_zero=True)

    items: list[dict[str, Any]] = []
    for idx, panel in enumerate(panels):
        if not isinstance(panel, dict):
            continue
        name = str(panel.get("name", panel.get("id", f"panel-{idx + 1}"))).strip() or f"panel-{idx + 1}"
        subassembly = str(panel.get("subassembly") or panel.get("group") or "").strip()
        outline = panel.get("outline_mm")
        if outline and len(outline) >= 3:
            xs = [float(p[0]) for p in outline]
            ys = [float(p[1]) for p in outline]
            w = max(xs) - min(xs)
            h = max(ys) - min(ys)
            area = abs(_signed_area_2d([(float(p[0]), float(p[1])) for p in outline]))
        else:
            w = _positive(panel.get("w_mm", panel.get("width_mm", 10.0)), f"{name}.w_mm")
            h = _positive(panel.get("h_mm", panel.get("height_mm", 10.0)), f"{name}.h_mm")
            area = w * h
        grain_locked = bool(panel.get("grain_locked", False)) or bool(panel.get("hinge_slits"))
        qty = max(1, int(panel.get("qty", 1)))
        for q in range(qty):
            label = name if qty == 1 else f"{name}#{q + 1}"
            items.append({
                "name": label,
                "w": w,
                "h": h,
                "area": area,
                "subassembly": subassembly,
                "grain_locked": grain_locked,
                "outline_mm": outline if (outline and len(outline) >= 3) else None,
            })

    use_subassembly_grouping = bool(group_by_subassembly and any(it["subassembly"] for it in items))

    def _make_placement(it: dict[str, Any], px: float, py: float) -> dict[str, Any]:
        rot_deg = int(it.get("rotation_deg", 90 if it.get("rotated") else 0)) % 360
        pl: dict[str, Any] = {
            "name": it["name"],
            "x_mm": round(px, 2),
            "y_mm": round(py, 2),
            "w_mm": round(it["w"], 2),
            "h_mm": round(it["h"], 2),
            "rotated": bool(it["rotated"]),
            "rotation_deg": rot_deg,
        }
        if it.get("grain_locked"):
            pl["grain_locked"] = True
        if it["subassembly"]:
            pl["subassembly"] = it["subassembly"]
        return pl

    def _record_subassembly(sheet: dict[str, Any], sa: str) -> None:
        if sa and sa not in sheet["subassemblies"]:
            sheet["subassemblies"].append(sa)

    plans: list[dict[str, Any]] = []
    for bed in beds:
        bed_w = _positive(bed[0], "bed[0]")
        bed_h = _positive(bed[1], "bed[1]")
        usable_w = max(0.0, bed_w - 2.0 * margin)
        usable_h = max(0.0, bed_h - 2.0 * margin)
        sheet_area = bed_w * bed_h

        oversized: list[str] = []
        packable: list[dict[str, Any]] = []
        for it in items:
            can_rotate = allow_rotate and not it["grain_locked"]
            fits_normal = it["w"] <= usable_w + 1e-6 and it["h"] <= usable_h + 1e-6
            fits_rot = can_rotate and it["h"] <= usable_w + 1e-6 and it["w"] <= usable_h + 1e-6
            if not fits_normal and not fits_rot:
                oversized.append(it["name"])
                continue
            if packer in ("maxrects", "trueshape"):
                packable.append({
                    "name": it["name"],
                    "w": it["w"],
                    "h": it["h"],
                    "area": it["area"],
                    "rotated": False,
                    "can_rotate": can_rotate,
                    "allow_180": True,
                    "subassembly": it["subassembly"],
                    "grain_locked": it["grain_locked"],
                    "outline_mm": it["outline_mm"],
                })
            elif fits_rot and (not fits_normal or (it["h"] > it["w"] and it["h"] <= usable_w)):
                packable.append({"name": it["name"], "w": it["h"], "h": it["w"], "area": it["area"], "rotated": True, "subassembly": it["subassembly"], "grain_locked": it["grain_locked"]})
            else:
                packable.append({"name": it["name"], "w": it["w"], "h": it["h"], "area": it["area"], "rotated": False, "subassembly": it["subassembly"], "grain_locked": it["grain_locked"]})

        sheets: list[dict[str, Any]] = []
        if packer == "trueshape":
            sheets = _pack_true_shape_bitmask(
                packable,
                usable_w=usable_w,
                usable_h=usable_h,
                margin=margin,
                spacing=spacing,
                make_placement=_make_placement,
                record_subassembly=_record_subassembly,
            )
        elif packer == "maxrects":
            sheets = _pack_maxrects_bssf(
                packable,
                usable_w=usable_w,
                usable_h=usable_h,
                margin=margin,
                spacing=spacing,
                make_placement=_make_placement,
                record_subassembly=_record_subassembly,
            )
        elif use_subassembly_grouping:
            grouped: list[tuple[str, list[dict[str, Any]]]] = []
            group_index: dict[str, int] = {}
            for it in packable:
                gkey = it["subassembly"] or "_ungrouped"
                if gkey not in group_index:
                    group_index[gkey] = len(grouped)
                    grouped.append((gkey, []))
                grouped[group_index[gkey]][1].append(it)

            for gkey, grp_items in grouped:
                grp_items.sort(key=lambda r: (r["h"], r["w"]), reverse=True)
                group_sheet_indices: list[int] = []
                for it in grp_items:
                    placed = False
                    # 1. Prefer an existing shelf belonging to the same subassembly on its active sheet(s)
                    for s_idx in group_sheet_indices:
                        sheet = sheets[s_idx]
                        for shelf in sheet["shelves"]:
                            if shelf.get("subassembly") == gkey and it["h"] <= shelf["h"] + 1e-6 and shelf["cursor_x"] + it["w"] <= margin + usable_w + 1e-6:
                                sheet["placements"].append(_make_placement(it, shelf["cursor_x"], shelf["y"]))
                                sheet["parts_area_mm2"] += it["area"]
                                _record_subassembly(sheet, it["subassembly"])
                                shelf["cursor_x"] += it["w"] + spacing
                                placed = True
                                break
                        if placed:
                            break
                    # 2. Open a new shelf for this subassembly on one of its active sheet(s)
                    if not placed:
                        for s_idx in group_sheet_indices:
                            sheet = sheets[s_idx]
                            if sheet["next_y"] + it["h"] <= margin + usable_h + 1e-6:
                                shelf = {"y": sheet["next_y"], "h": it["h"], "cursor_x": margin + it["w"] + spacing, "subassembly": gkey}
                                sheet["shelves"].append(shelf)
                                sheet["placements"].append(_make_placement(it, margin, shelf["y"]))
                                sheet["parts_area_mm2"] += it["area"]
                                _record_subassembly(sheet, it["subassembly"])
                                sheet["next_y"] += it["h"] + spacing
                                placed = True
                                break
                    # 3. Open a dedicated shelf on an existing sheet that still has vertical room
                    if not placed:
                        for s_idx, sheet in enumerate(sheets):
                            if sheet["next_y"] + it["h"] <= margin + usable_h + 1e-6:
                                shelf = {"y": sheet["next_y"], "h": it["h"], "cursor_x": margin + it["w"] + spacing, "subassembly": gkey}
                                sheet["shelves"].append(shelf)
                                sheet["placements"].append(_make_placement(it, margin, shelf["y"]))
                                sheet["parts_area_mm2"] += it["area"]
                                _record_subassembly(sheet, it["subassembly"])
                                sheet["next_y"] += it["h"] + spacing
                                if s_idx not in group_sheet_indices:
                                    group_sheet_indices.append(s_idx)
                                placed = True
                                break
                    # 4. Allocate a fresh sheet for this subassembly
                    if not placed:
                        new_sheet: dict[str, Any] = {
                            "shelves": [{"y": margin, "h": it["h"], "cursor_x": margin + it["w"] + spacing, "subassembly": gkey}],
                            "next_y": margin + it["h"] + spacing,
                            "parts_area_mm2": it["area"],
                            "subassemblies": [it["subassembly"]] if it["subassembly"] else [],
                            "placements": [_make_placement(it, margin, margin)],
                        }
                        sheets.append(new_sheet)
                        group_sheet_indices.append(len(sheets) - 1)
        else:
            packable.sort(key=lambda r: (r["h"], r["w"]), reverse=True)
            for it in packable:
                placed = False
                for sheet in sheets:
                    for shelf in sheet["shelves"]:
                        if it["h"] <= shelf["h"] + 1e-6 and shelf["cursor_x"] + it["w"] <= margin + usable_w + 1e-6:
                            sheet["placements"].append(_make_placement(it, shelf["cursor_x"], shelf["y"]))
                            sheet["parts_area_mm2"] += it["area"]
                            _record_subassembly(sheet, it["subassembly"])
                            shelf["cursor_x"] += it["w"] + spacing
                            placed = True
                            break
                    if placed:
                        break
                    if sheet["next_y"] + it["h"] <= margin + usable_h + 1e-6:
                        shelf = {"y": sheet["next_y"], "h": it["h"], "cursor_x": margin + it["w"] + spacing}
                        sheet["shelves"].append(shelf)
                        sheet["placements"].append(_make_placement(it, margin, shelf["y"]))
                        sheet["parts_area_mm2"] += it["area"]
                        _record_subassembly(sheet, it["subassembly"])
                        sheet["next_y"] += it["h"] + spacing
                        placed = True
                        break
                if not placed:
                    new_sheet = {
                        "shelves": [{"y": margin, "h": it["h"], "cursor_x": margin + it["w"] + spacing}],
                        "next_y": margin + it["h"] + spacing,
                        "parts_area_mm2": it["area"],
                        "subassemblies": [it["subassembly"]] if it["subassembly"] else [],
                        "placements": [_make_placement(it, margin, margin)],
                    }
                    sheets.append(new_sheet)

        subassembly_summary: dict[str, dict[str, Any]] = {}
        if use_subassembly_grouping:
            for s_idx, sh in enumerate(sheets):
                for pl in sh["placements"]:
                    sa = pl.get("subassembly")
                    if not sa:
                        continue
                    entry = subassembly_summary.setdefault(sa, {"panel_count": 0, "sheets": []})
                    entry["panel_count"] += 1
                    if (s_idx + 1) not in entry["sheets"]:
                        entry["sheets"].append(s_idx + 1)
            for entry in subassembly_summary.values():
                entry["colocated"] = len(entry["sheets"]) == 1

        total_parts_area = sum(s["parts_area_mm2"] for s in sheets)
        total_sheet_area = len(sheets) * sheet_area
        plans.append({
            "bed_mm": [round(bed_w, 1), round(bed_h, 1)],
            "usable_mm": [round(usable_w, 1), round(usable_h, 1)],
            "margin_mm": round(margin, 2),
            "spacing_mm": round(spacing, 2),
            "grouping_mode": "subassembly" if use_subassembly_grouping else "area_height",
            "subassembly_summary": subassembly_summary,
            "sheet_count": len(sheets),
            "panel_count": sum(len(s["placements"]) for s in sheets),
            "fits_all": len(oversized) == 0,
            "oversized_panels": oversized,
            "parts_area_mm2": round(total_parts_area, 2),
            "total_sheet_area_mm2": round(total_sheet_area, 2),
            "utilization_pct": round(100.0 * total_parts_area / total_sheet_area, 2) if total_sheet_area > 0 else 0.0,
            "packer": packer,
            "sheets": [
                {
                    "sheet_index": idx + 1,
                    "panel_count": len(s["placements"]),
                    "parts_area_mm2": round(s["parts_area_mm2"], 2),
                    "utilization_pct": round(100.0 * s["parts_area_mm2"] / sheet_area, 2) if sheet_area > 0 else 0.0,
                    "used_width_mm": round(
                        max((pl["x_mm"] + pl["w_mm"] - margin for pl in s["placements"]), default=0.0),
                        2,
                    ),
                    "subassemblies": list(s.get("subassemblies") or []),
                    "placements": s["placements"],
                }
                for idx, s in enumerate(sheets)
            ],
        })
    return plans


def _pack_maxrects_bssf(
    items: Sequence[dict[str, Any]],
    *,
    usable_w: float,
    usable_h: float,
    margin: float,
    spacing: float,
    make_placement: Any,
    record_subassembly: Any,
) -> list[dict[str, Any]]:
    """Pure-stdlib MaxRects Best-Short-Side-Fit 2D bin packer with per-panel rotation."""
    pad_w = usable_w + spacing
    pad_h = usable_h + spacing

    def _split_and_prune(
        free_rects: list[tuple[float, float, float, float]],
        ux: float,
        uy: float,
        uw: float,
        uh: float,
    ) -> list[tuple[float, float, float, float]]:
        next_free: list[tuple[float, float, float, float]] = []
        eps = 1e-6
        for fx, fy, fw, fh in free_rects:
            if ux >= fx + fw - eps or ux + uw <= fx + eps or uy >= fy + fh - eps or uy + uh <= fy + eps:
                next_free.append((fx, fy, fw, fh))
                continue
            if ux > fx + eps:
                next_free.append((fx, fy, ux - fx, fh))
            if ux + uw < fx + fw - eps:
                next_free.append((ux + uw, fy, (fx + fw) - (ux + uw), fh))
            if uy > fy + eps:
                next_free.append((fx, fy, fw, uy - fy))
            if uy + uh < fy + fh - eps:
                next_free.append((fx, uy + uh, fw, (fy + fh) - (uy + uh)))
        pruned: list[tuple[float, float, float, float]] = []
        for i, a in enumerate(next_free):
            ax0, ay0, aw, ah = a
            ax1, ay1 = ax0 + aw, ay0 + ah
            contained = False
            for j, b in enumerate(next_free):
                if i == j:
                    continue
                bx0, by0, bw, bh = b
                if bx0 <= ax0 + eps and by0 <= ay0 + eps and bx0 + bw >= ax1 - eps and by0 + bh >= ay1 - eps:
                    if not (
                        abs(bx0 - ax0) <= eps and abs(by0 - ay0) <= eps
                        and abs(bw - aw) <= eps and abs(bh - ah) <= eps
                        and j > i
                    ):
                        contained = True
                        break
            if not contained:
                pruned.append(a)
        return pruned

    def _run_order(
        ordered: list[dict[str, Any]],
        *,
        heuristic: str = "bssf",
        prefer_portrait_seed: bool = False,
    ) -> list[dict[str, Any]]:
        sheets: list[dict[str, Any]] = []
        for it in ordered:
            orientations = [(it["w"], it["h"], False)]
            if it.get("can_rotate") and abs(it["w"] - it["h"]) > 1e-6:
                orientations.append((it["h"], it["w"], True))

            best_choice: tuple[tuple[int, float, float, float, float], int, float, float, float, float, bool] | None = None
            for s_idx, sh in enumerate(sheets):
                for fx, fy, fw, fh in sh["free_rects"]:
                    for ow, oh, is_rot in orientations:
                        pw, ph = ow + spacing, oh + spacing
                        if pw <= fw + 1e-6 and ph <= fh + 1e-6:
                            rem_x = fw - pw
                            rem_y = fh - ph
                            if heuristic == "bl":
                                score = (s_idx, fy + oh, fx, min(rem_x, rem_y), max(rem_x, rem_y))
                            elif heuristic == "baf":
                                score = (s_idx, fw * fh - pw * ph, min(rem_x, rem_y), fy, fx)
                            else:
                                score = (s_idx, min(rem_x, rem_y), max(rem_x, rem_y), fy, fx)
                            if best_choice is None or score < best_choice[0]:
                                best_choice = (score, s_idx, fx, fy, ow, oh, is_rot)

            if best_choice is None:
                valid_o = [
                    o for o in orientations
                    if o[0] + spacing <= pad_w + 1e-6 and o[1] + spacing <= pad_h + 1e-6
                ]
                if not valid_o:
                    valid_o = orientations
                chosen_o = (
                    min(valid_o, key=lambda o: o[0])
                    if prefer_portrait_seed
                    else min(valid_o, key=lambda o: o[1])
                )
                ow, oh, is_rot = chosen_o
                new_free = _split_and_prune([(0.0, 0.0, pad_w, pad_h)], 0.0, 0.0, ow + spacing, oh + spacing)
                placed_item = dict(it, w=ow, h=oh, rotated=is_rot)
                sheets.append({
                    "free_rects": new_free,
                    "parts_area_mm2": it["area"],
                    "subassemblies": [it["subassembly"]] if it["subassembly"] else [],
                    "placements": [make_placement(placed_item, margin, margin)],
                })
            else:
                _, s_idx, fx, fy, ow, oh, is_rot = best_choice
                sh = sheets[s_idx]
                sh["free_rects"] = _split_and_prune(sh["free_rects"], fx, fy, ow + spacing, oh + spacing)
                placed_item = dict(it, w=ow, h=oh, rotated=is_rot)
                sh["placements"].append(make_placement(placed_item, margin + fx, margin + fy))
                sh["parts_area_mm2"] += it["area"]
                record_subassembly(sh, it["subassembly"])
        return sheets

    orderings = [
        sorted(items, key=lambda r: (r["w"] * r["h"], max(r["w"], r["h"])), reverse=True),
        sorted(items, key=lambda r: (max(r["w"], r["h"]), min(r["w"], r["h"])), reverse=True),
    ]
    candidates = [
        _run_order(ord_items, heuristic=h_name, prefer_portrait_seed=p_seed)
        for ord_items in orderings
        for h_name in ("bssf", "bl", "baf")
        for p_seed in (False, True)
    ]
    return min(candidates, key=lambda shs: (len(shs), max((len(s["placements"]) for s in shs), default=0)))


def _transform_panel_2d(
    panel: dict[str, Any],
    map_pt: Any,
    new_w: float,
    new_h: float,
    *,
    rotated: bool,
) -> dict[str, Any]:
    out = dict(panel)
    out["w_mm"] = round(new_w, 6)
    out["h_mm"] = round(new_h, 6)
    if "width_mm" in out:
        out["width_mm"] = out["w_mm"]
    if "height_mm" in out:
        out["height_mm"] = out["h_mm"]
    if rotated:
        out["rotated"] = True

    outline = panel.get("outline_mm")
    if outline:
        out["outline_mm"] = [list(map_pt(float(p[0]), float(p[1]))) for p in outline]

    holes_in = panel.get("holes")
    if holes_in:
        holes_out: list[dict[str, Any]] = []
        w_orig = float(panel.get("w_mm", panel.get("width_mm", new_h if rotated else new_w)))
        h_orig = float(panel.get("h_mm", panel.get("height_mm", new_w if rotated else new_h)))
        for hole in holes_in:
            if not isinstance(hole, dict):
                continue
            h_copy = dict(hole)
            if hole.get("outline_mm"):
                h_copy["outline_mm"] = [list(map_pt(float(p[0]), float(p[1]))) for p in hole["outline_mm"]]
            elif hole.get("points_mm"):
                h_copy["points_mm"] = [list(map_pt(float(p[0]), float(p[1]))) for p in hole["points_mm"]]
            else:
                cx = float(hole.get("cx_mm", hole.get("x_mm", w_orig * 0.5)))
                cy = float(hole.get("cy_mm", hole.get("y_mm", h_orig * 0.5)))
                ncx, ncy = map_pt(cx, cy)
                h_copy["cx_mm"] = ncx
                h_copy["cy_mm"] = ncy
                h_copy.pop("x_mm", None)
                h_copy.pop("y_mm", None)
            holes_out.append(h_copy)
        out["holes"] = holes_out

    slits_in = panel.get("hinge_slits")
    if slits_in:
        slits_out: list[dict[str, Any]] = []
        for slit in slits_in:
            if not isinstance(slit, dict):
                continue
            if "x1_mm" in slit and "y1_mm" in slit and "x2_mm" in slit and "y2_mm" in slit:
                sx1, sy1 = float(slit["x1_mm"]), float(slit["y1_mm"])
                sx2, sy2 = float(slit["x2_mm"]), float(slit["y2_mm"])
            elif "x_mm" in slit and "y_start_mm" in slit and "y_end_mm" in slit:
                ox = float(slit.get("offset_x_mm", 0.0))
                oy = float(slit.get("offset_y_mm", 0.0))
                sx1 = float(slit["x_mm"]) + ox
                sy1 = float(slit["y_start_mm"]) + oy
                sx2 = sx1
                sy2 = float(slit["y_end_mm"]) + oy
            else:
                slits_out.append(dict(slit))
                continue
            nx1, ny1 = map_pt(sx1, sy1)
            nx2, ny2 = map_pt(sx2, sy2)
            slits_out.append({"x1_mm": nx1, "y1_mm": ny1, "x2_mm": nx2, "y2_mm": ny2})
        out["hinge_slits"] = slits_out

    eng_in = panel.get("engraving")
    if eng_in:
        eng_out: list[dict[str, Any]] = []
        for item in eng_in:
            if not isinstance(item, dict):
                continue
            e_copy = dict(item)
            if item.get("points_mm"):
                e_copy["points_mm"] = [list(map_pt(float(p[0]), float(p[1]))) for p in item["points_mm"]]
            if "x_mm" in item or "y_mm" in item or "x" in item or "y" in item:
                tx = float(item.get("x_mm", item.get("x", 0.0)))
                ty = float(item.get("y_mm", item.get("y", 0.0)))
                ntx, nty = map_pt(tx, ty)
                e_copy["x_mm"] = ntx
                e_copy["y_mm"] = nty
                e_copy.pop("x", None)
                e_copy.pop("y", None)
            eng_out.append(e_copy)
        out["engraving"] = eng_out

    return out


def _panel_local_bbox(panel: dict[str, Any]) -> tuple[float, float, float, float]:
    outline = panel.get("outline_mm")
    if outline and len(outline) >= 3:
        xs = [float(p[0]) for p in outline]
        ys = [float(p[1]) for p in outline]
        return (min(xs), min(ys), max(xs), max(ys))
    w = _positive(panel.get("w_mm", panel.get("width_mm", 10.0)), "panel.w_mm")
    h = _positive(panel.get("h_mm", panel.get("height_mm", 10.0)), "panel.h_mm")
    return (0.0, 0.0, w, h)


def _rotate_polygon_pts_deg(
    pts: Sequence[Sequence[float]],
    angle_deg: int,
) -> tuple[list[tuple[float, float]], float, float]:
    """Rigidly rotate 2D polygon points by 0/90/180/270 deg (det = +1) into [0..w, 0..h]."""
    deg = int(angle_deg) % 360
    if deg not in (0, 90, 180, 270):
        raise ValueError(f"angle_deg must be one of (0, 90, 180, 270); got {angle_deg!r}")
    xs = [float(p[0]) for p in pts]
    ys = [float(p[1]) for p in pts]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    w, h = x1 - x0, y1 - y0
    if deg == 0:
        return [(float(p[0]) - x0, float(p[1]) - y0) for p in pts], w, h
    if deg == 90:
        return [(float(p[1]) - y0, x1 - float(p[0])) for p in pts], h, w
    if deg == 180:
        return [(x1 - float(p[0]), y1 - float(p[1])) for p in pts], w, h
    return [(y1 - float(p[1]), float(p[0]) - x0) for p in pts], h, w


def _rasterize_polygon_bitmask(
    pts: Sequence[tuple[float, float]],
    w_mm: float,
    h_mm: float,
    res: float = 1.0,
) -> tuple[list[int], int, int]:
    """Rasterize a closed 2D polygon into a conservative row-bitmask grid (pure Python int)."""
    gw = max(1, int(math.ceil(w_mm / res)))
    gh = max(1, int(math.ceil(h_mm / res)))
    rows = [0] * gh
    n = len(pts)
    if n < 3:
        return rows, gw, gh

    for r in range(gh):
        yc = (r + 0.5) * res
        xs_inter: list[float] = []
        for i in range(n):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % n]
            if (y0 <= yc < y1) or (y1 <= yc < y0):
                t = (yc - y0) / (y1 - y0)
                xs_inter.append(x0 + t * (x1 - x0))
        if len(xs_inter) >= 2:
            xs_inter.sort()
            row_mask = 0
            for k in range(0, len(xs_inter) - 1, 2):
                c0 = max(0, int(math.floor(xs_inter[k] / res)))
                c1 = min(gw - 1, int(math.floor(xs_inter[k + 1] / res)))
                if c1 >= c0:
                    row_mask |= ((1 << (c1 - c0 + 1)) - 1) << c0
            rows[r] |= row_mask

    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        steps = max(1, int(math.ceil(math.hypot(x1 - x0, y1 - y0) / (res * 0.5))))
        for s in range(steps + 1):
            t = s / steps
            cx = min(gw - 1, max(0, int(math.floor((x0 + t * (x1 - x0)) / res))))
            cy = min(gh - 1, max(0, int(math.floor((y0 + t * (y1 - y0)) / res))))
            rows[cy] |= 1 << cx

    return rows, gw, gh


def _dilate_bitmask_disk(
    rows: Sequence[int],
    gw: int,
    gh: int,
    pad_cells: int,
) -> tuple[list[int], int, int]:
    """Dilate a row-bitmask by a circular disk of radius ``pad_cells``."""
    if pad_cells <= 0:
        return list(rows), gw, gh
    out_w = gw + 2 * pad_cells
    out_h = gh + 2 * pad_cells
    out = [0] * out_h
    r2 = pad_cells * pad_cells
    disk_spans: list[tuple[int, int]] = []
    for dy in range(-pad_cells, pad_cells + 1):
        dx = int(math.floor(math.sqrt(max(0, r2 - dy * dy))))
        disk_spans.append((dy, dx))

    horiz_cache: dict[int, list[int]] = {}
    for _dy, dx in disk_spans:
        if dx in horiz_cache:
            continue
        h_rows: list[int] = []
        for m in rows:
            if m == 0:
                h_rows.append(0)
            else:
                shifted = m << pad_cells
                acc = shifted
                for step in range(1, dx + 1):
                    acc |= (shifted << step) | (shifted >> step)
                h_rows.append(acc)
        horiz_cache[dx] = h_rows

    for dy, dx in disk_spans:
        src = horiz_cache[dx]
        y_off = pad_cells + dy
        for r, m in enumerate(src):
            if m:
                out[r + y_off] |= m
    return out, out_w, out_h


def _pack_true_shape_bitmask(
    items: Sequence[dict[str, Any]],
    *,
    usable_w: float,
    usable_h: float,
    margin: float,
    spacing: float,
    make_placement: Any,
    record_subassembly: Any,
    resolution_mm: float = 1.0,
) -> list[dict[str, Any]]:
    """Pure-stdlib true-shape multi-orientation (0/90/180/270 deg) bitmask polygon packer.

    Interlocks concave silhouettes (e.g. Waffle ribs, organic profiles, L-brackets)
    head-to-foot while strictly guaranteeing >= ``spacing`` mm true polygon-to-polygon
    clearance. Grain-locked parts only test 0/180 deg to preserve wood grain direction.
    """
    res = max(0.5, float(resolution_mm))
    bed_gw = max(1, int(math.floor(usable_w / res)))
    bed_gh = max(1, int(math.floor(usable_h / res)))
    pad_cells = max(1, int(math.ceil((spacing + 0.5) / res)))

    prepped: list[dict[str, Any]] = []
    for it in items:
        outline = it.get("outline_mm")
        if outline and len(outline) >= 3:
            base_pts = [(float(p[0]), float(p[1])) for p in outline]
        else:
            w, h = float(it["w"]), float(it["h"])
            base_pts = [(0.0, 0.0), (w, 0.0), (w, h), (0.0, h)]

        if it.get("can_rotate"):
            angles = (0, 90, 180, 270)
        elif it.get("allow_180", True):
            angles = (0, 180)
        else:
            angles = (0,)

        orients: list[dict[str, Any]] = []
        seen_masks: set[tuple[int, int, tuple[int, ...]]] = set()
        for deg in angles:
            rpts, rw, rh = _rotate_polygon_pts_deg(base_pts, deg)
            if rw > usable_w + 1e-6 or rh > usable_h + 1e-6:
                continue
            raw_rows, gw, gh = _rasterize_polygon_bitmask(rpts, rw, rh, res=res)
            if gw > bed_gw or gh > bed_gh:
                continue
            sig = (gw, gh, tuple(raw_rows))
            if sig in seen_masks:
                continue
            seen_masks.add(sig)
            dil_rows, _dw, _dh = _dilate_bitmask_disk(raw_rows, gw, gh, pad_cells)
            dil_nz = [(r, m) for r, m in enumerate(dil_rows) if m]
            orients.append({
                "deg": deg,
                "w": rw,
                "h": rh,
                "gw": gw,
                "gh": gh,
                "raw_rows": raw_rows,
                "dil_nz": dil_nz,
            })
        prepped.append({"item": it, "orients": orients})

    def _run_sequence(
        ordered_prepped: Sequence[dict[str, Any]],
        *,
        prefer_portrait_seed: bool = True,
    ) -> list[dict[str, Any]]:
        sheets: list[dict[str, Any]] = []
        for entry in ordered_prepped:
            it = entry["item"]
            orients = entry["orients"]
            if not orients:
                continue

            best: tuple[tuple[int, int, int, int], int, int, int, dict[str, Any]] | None = None
            for s_idx, sh in enumerate(sheets):
                grid = sh["grid"]
                cur_max_x = sh["max_x"]
                for ori in orients:
                    gw, gh = ori["gw"], ori["gh"]
                    max_gx = bed_gw - gw
                    max_gy = bed_gh - gh
                    if max_gx < 0 or max_gy < 0:
                        continue
                    dil_nz = ori["dil_nz"]
                    for gx in range(0, max_gx + 1):
                        cand_max_x = cur_max_x if cur_max_x >= gx + gw else gx + gw
                        if best is not None and (s_idx, cand_max_x, 0, gx) >= best[0]:
                            break
                        shift_left = gx - pad_cells
                        for gy in range(0, max_gy + 1):
                            if best is not None and (s_idx, cand_max_x, gy, gx) >= best[0]:
                                break
                            collides = False
                            for dr, dm in dil_nz:
                                sy = gy + dr - pad_cells
                                if 0 <= sy < bed_gh:
                                    shifted = (dm << shift_left) if shift_left >= 0 else (dm >> (-shift_left))
                                    if grid[sy] & shifted:
                                        collides = True
                                        break
                            if not collides:
                                score = (s_idx, cand_max_x, gy, gx)
                                if best is None or score < best[0]:
                                    best = (score, s_idx, gx, gy, ori)
                                break
                if best is not None and best[1] == s_idx:
                    break

            if best is None:
                chosen_ori = (
                    min(orients, key=lambda o: (o["gw"], o["gh"]))
                    if prefer_portrait_seed
                    else min(orients, key=lambda o: (o["gh"], o["gw"]))
                )
                new_grid = [0] * bed_gh
                for r, m in enumerate(chosen_ori["raw_rows"]):
                    if m:
                        new_grid[r] |= m
                placed_item = dict(
                    it,
                    w=chosen_ori["w"],
                    h=chosen_ori["h"],
                    rotated=(chosen_ori["deg"] != 0),
                    rotation_deg=chosen_ori["deg"],
                )
                sheets.append({
                    "grid": new_grid,
                    "max_x": chosen_ori["gw"],
                    "parts_area_mm2": it["area"],
                    "subassemblies": [it["subassembly"]] if it["subassembly"] else [],
                    "placements": [make_placement(placed_item, margin, margin)],
                })
            else:
                _, s_idx, gx, gy, ori = best
                sh = sheets[s_idx]
                grid = sh["grid"]
                for r, m in enumerate(ori["raw_rows"]):
                    if m:
                        grid[gy + r] |= m << gx
                if gx + ori["gw"] > sh["max_x"]:
                    sh["max_x"] = gx + ori["gw"]
                placed_item = dict(
                    it,
                    w=ori["w"],
                    h=ori["h"],
                    rotated=(ori["deg"] != 0),
                    rotation_deg=ori["deg"],
                )
                sh["placements"].append(make_placement(placed_item, margin + gx * res, margin + gy * res))
                sh["parts_area_mm2"] += it["area"]
                record_subassembly(sh, it["subassembly"])
        return sheets

    orderings = [
        sorted(prepped, key=lambda e: (e["item"]["area"], max(e["item"]["w"], e["item"]["h"])), reverse=True),
        sorted(prepped, key=lambda e: (max(e["item"]["w"], e["item"]["h"]), e["item"]["area"]), reverse=True),
    ]
    candidates = [
        _run_sequence(seq, prefer_portrait_seed=p_seed)
        for seq in orderings
        for p_seed in (True, False)
    ]
    return min(
        candidates,
        key=lambda shs: (len(shs), shs[-1]["max_x"] if shs else 0),
    )


def rotate_panel_deg(panel: dict[str, Any], angle_deg: int) -> dict[str, Any]:
    """Rigidly rotate a 2D laser panel dict by 0/90/180/270 degrees into [0..new_w, 0..new_h].

    Applies a proper rigid rotation (det = +1, preserving handedness for
    poka-yoke dowels and asymmetric finger joints) across ``outline_mm``,
    ``holes``, ``hinge_slits``, and ``engraving``.
    """
    if not isinstance(panel, dict):
        raise ValueError("panel must be a dict")
    deg = int(angle_deg) % 360
    if deg not in (0, 90, 180, 270):
        raise ValueError(f"angle_deg must be one of (0, 90, 180, 270); got {angle_deg!r}")
    x0, y0, x1, y1 = _panel_local_bbox(panel)
    w, h = x1 - x0, y1 - y0
    if deg == 0:
        if abs(x0) <= 1e-6 and abs(y0) <= 1e-6:
            return dict(panel)
        return _transform_panel_2d(
            panel,
            lambda px, py: (round(px - x0, 6), round(py - y0, 6)),
            w,
            h,
            rotated=False,
        )
    if deg == 90:
        return _transform_panel_2d(
            panel,
            lambda px, py: (round(py - y0, 6), round(x1 - px, 6)),
            h,
            w,
            rotated=True,
        )
    if deg == 180:
        return _transform_panel_2d(
            panel,
            lambda px, py: (round(x1 - px, 6), round(y1 - py, 6)),
            w,
            h,
            rotated=True,
        )
    return _transform_panel_2d(
        panel,
        lambda px, py: (round(y1 - py, 6), round(px - x0, 6)),
        h,
        w,
        rotated=True,
    )


def rotate_panel_90_cw(panel: dict[str, Any]) -> dict[str, Any]:
    """Rigidly rotate a 2D laser panel dict by 90 degrees into [0..h, 0..w]."""
    return rotate_panel_deg(panel, 90)


def export_nested_sheets_to_svg(
    panels: Sequence[dict[str, Any]],
    out_dir: str | Path,
    prefix: str,
    *,
    bed_mm: Sequence[float] = (300.0, 200.0),
    margin_mm: float = 10.0,
    spacing_mm: float = 3.0,
    allow_rotate: bool = True,
    group_by_subassembly: bool = True,
    optimize_material: bool = True,
    auto_label: bool = True,
) -> dict[str, Any]:
    """Nest panels with grain-safe multi-orientation rotation and export 1:1 mm multi-sheet SVGs.

    When ``optimize_material=True``, evaluates Roadkill subassembly-grouped shelf
    nesting, compact MaxRects packing, and true-shape multi-orientation (0/90/180/270 deg)
    polygon interlocking: picks the fewest sheets, and on a sheet-count tie prefers
    true-shape interlocking when it reduces the last sheet's used width by >= 15%
    (yielding a larger clean reusable offcut) or packs strictly more parts on Sheet 1.
    Panels with ``grain_locked=True`` or ``hinge_slits`` only use 0/180 deg.
    """
    if not isinstance(panels, Sequence) or isinstance(panels, (str, bytes, dict)) or not panels:
        raise ValueError("panels must be a non-empty sequence of panel objects")
    if isinstance(bed_mm, (str, bytes)) or not isinstance(bed_mm, Sequence) or len(bed_mm) != 2:
        raise ValueError("bed_mm must be a [width, height] pair")

    primary_plan = compute_sheet_nesting_plan(
        panels,
        beds=(bed_mm,),
        margin_mm=margin_mm,
        spacing_mm=spacing_mm,
        allow_rotate=allow_rotate,
        group_by_subassembly=group_by_subassembly,
    )[0]

    chosen_plan = primary_plan
    switched_to_compact = False
    sheets_saved = 0
    if optimize_material:
        maxrects_plan = compute_sheet_nesting_plan(
            panels,
            beds=(bed_mm,),
            margin_mm=margin_mm,
            spacing_mm=spacing_mm,
            allow_rotate=allow_rotate,
            group_by_subassembly=False,
            packer="maxrects",
        )[0]
        trueshape_plan = compute_sheet_nesting_plan(
            panels,
            beds=(bed_mm,),
            margin_mm=margin_mm,
            spacing_mm=spacing_mm,
            allow_rotate=allow_rotate,
            group_by_subassembly=False,
            packer="trueshape",
        )[0]
        if maxrects_plan["fits_all"] and (
            not chosen_plan["fits_all"] or maxrects_plan["sheet_count"] < chosen_plan["sheet_count"]
        ):
            chosen_plan = maxrects_plan
            switched_to_compact = True
        if trueshape_plan["fits_all"]:
            if not chosen_plan["fits_all"] or trueshape_plan["sheet_count"] < chosen_plan["sheet_count"]:
                chosen_plan = trueshape_plan
                switched_to_compact = True
            elif trueshape_plan["sheet_count"] == chosen_plan["sheet_count"] and trueshape_plan["sheets"]:
                ts_last_w = trueshape_plan["sheets"][-1].get("used_width_mm", float("inf"))
                cur_last_w = chosen_plan["sheets"][-1].get("used_width_mm", float("inf"))
                ts_s1_cnt = trueshape_plan["sheets"][0]["panel_count"]
                cur_s1_cnt = chosen_plan["sheets"][0]["panel_count"]
                if (cur_last_w > 0 and ts_last_w <= cur_last_w * 0.85) or (ts_s1_cnt > cur_s1_cnt and ts_last_w <= cur_last_w):
                    chosen_plan = trueshape_plan
                    switched_to_compact = True
        if primary_plan["fits_all"] and chosen_plan["fits_all"]:
            sheets_saved = max(0, primary_plan["sheet_count"] - chosen_plan["sheet_count"])

    if not chosen_plan["fits_all"]:
        raise ValueError(f"Panels exceed bed {list(bed_mm)}: {chosen_plan['oversized_panels']}")

    panel_lookup: dict[str, dict[str, Any]] = {}
    grain_locked_panels: list[str] = []
    for idx, panel in enumerate(panels):
        if not isinstance(panel, dict):
            continue
        name = str(panel.get("name", panel.get("id", f"panel-{idx + 1}"))).strip() or f"panel-{idx + 1}"
        is_locked = bool(panel.get("grain_locked", False)) or bool(panel.get("hinge_slits"))
        qty = max(1, int(panel.get("qty", 1)))
        for q in range(qty):
            label = name if qty == 1 else f"{name}#{q + 1}"
            panel_lookup[label] = panel
            if is_locked:
                grain_locked_panels.append(label)

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    svg_paths: list[str] = []
    sheet_reports: list[dict[str, Any]] = []
    rotated_panels: list[str] = []

    for sh in chosen_plan["sheets"]:
        sheet_panels: list[dict[str, Any]] = []
        for pl in sh["placements"]:
            base = panel_lookup[pl["name"]]
            rec = dict(base)
            rec["name"] = pl["name"]
            rot_deg = int(pl.get("rotation_deg", 90 if pl.get("rotated") else 0)) % 360
            rec = rotate_panel_deg(rec, rot_deg)
            if rot_deg != 0:
                rotated_panels.append(pl["name"])
            rec["x_mm"] = pl["x_mm"]
            rec["y_mm"] = pl["y_mm"]
            sheet_panels.append(rec)
        svg_file = out_path / f"{prefix}-sheet{sh['sheet_index']}.svg"
        rep = export_panels_to_svg(sheet_panels, bed_mm, svg_file, auto_label=auto_label)
        svg_paths.append(str(svg_file))
        sheet_reports.append(rep)

    return {
        "plan": chosen_plan,
        "svg_paths": svg_paths,
        "sheet_reports": sheet_reports,
        "sheet_count": chosen_plan["sheet_count"],
        "utilization_pct": chosen_plan["utilization_pct"],
        "grouping_mode": chosen_plan["grouping_mode"],
        "packer_used": chosen_plan.get("packer", "shelf"),
        "rotated_panels": rotated_panels,
        "grain_locked_panels": grain_locked_panels,
        "optimization_switched_to_compact": switched_to_compact,
        "sheets_saved": sheets_saved,
    }


# --------------------------------------------------------------------------
# Organic spline contours, CofiFab oblique slots, and Waffle structural audit
# (RES-0023 / LSN-0036: pure Python stdlib)
# --------------------------------------------------------------------------

def cofifab_oblique_slot_width_mm(
    thickness_mm: float,
    angle_deg: float = 90.0,
    *,
    kerf_mm: float = 0.0,
    fit_clearance_mm: float = 0.0,
    model: str = "cofifab",
) -> dict[str, Any]:
    """Compute exact oblique cross-lap slot width per CofiFab (SIGGRAPH 2016).

    For two planar sheets of thickness ``t`` intersecting at dihedral angle
    ``alpha``, the simplified projection ``t / sin(alpha)`` undercuts the outer
    corner sweep of the angled board. CofiFab's exact clearance formula is:

        s = t * (|cos(alpha)| + 1) / sin(alpha)

    At ``alpha = 90 deg`` both models collapse identically to ``t``. Dihedral
    angles outside ``[35, 145] deg`` are flagged as outside the structural
    safety window (excessive slot widening weakens the remaining ligament).
    """
    t = _positive(thickness_mm, "thickness_mm")
    angle = _positive(angle_deg, "angle_deg")
    if angle <= 0.0 or angle >= 180.0:
        raise ValueError(f"angle_deg must be strictly within (0, 180); got {angle}")
    kerf = _positive(kerf_mm, "kerf_mm", allow_zero=True)
    clearance = float(fit_clearance_mm)
    if not math.isfinite(clearance):
        raise ValueError(f"fit_clearance_mm must be finite; got {fit_clearance_mm!r}")
    model_norm = str(model).strip().lower()
    if model_norm not in ("cofifab", "projected"):
        raise ValueError(f"model must be 'cofifab' or 'projected'; got {model!r}")
    rad = math.radians(angle)
    sin_a = math.sin(rad)
    cos_a = abs(math.cos(rad))
    projected_w = t / sin_a
    exact_w = t * (cos_a + 1.0) / sin_a
    eff_w = exact_w if model_norm == "cofifab" else projected_w
    drawn_w = eff_w - kerf + clearance
    return {
        "thickness_mm": round(t, 6),
        "angle_deg": round(angle, 6),
        "model": model_norm,
        "effective_slot_w_mm": round(eff_w, 6),
        "cofifab_exact_w_mm": round(exact_w, 6),
        "projected_w_mm": round(projected_w, 6),
        "drawn_slot_w_mm": round(drawn_w, 6),
        "kerf_mm": round(kerf, 6),
        "fit_clearance_mm": round(clearance, 6),
        "angle_within_safe_window": 35.0 - 1e-9 <= angle <= 145.0 + 1e-9,
    }


def sample_catmull_rom_spline(
    control_points: Sequence[Sequence[float]],
    *,
    samples_per_segment: int = 8,
    closed: bool = True,
    alpha: float = 0.5,
) -> list[list[float]]:
    """Sample a smooth 2D centripetal Catmull-Rom spline through control points.

    Uses centripetal parameterization (``alpha=0.5``) by default to eliminate
    cusps and self-intersections on uneven control-point spacing, preventing
    jagged low-vertex polygonal silhouettes on laser-cut organic ribs.
    """
    if isinstance(control_points, (str, bytes, dict)) or not isinstance(control_points, Sequence):
        raise ValueError("control_points must be a sequence of [x, y] pairs")
    if samples_per_segment < 2:
        raise ValueError(f"samples_per_segment must be >= 2; got {samples_per_segment}")
    if not (0.0 <= float(alpha) <= 1.0):
        raise ValueError(f"alpha must be in [0.0, 1.0]; got {alpha}")

    pts = _clean_ring_2d(control_points)
    min_pts = 3 if closed else 2
    if len(pts) < min_pts:
        raise ValueError(f"Need at least {min_pts} distinct control points for closed={closed}; got {len(pts)}")

    def _lerp(a: tuple[float, float], b: tuple[float, float], t0: float, t1: float, t: float) -> tuple[float, float]:
        if abs(t1 - t0) <= 1e-12:
            return a
        w = (t - t0) / (t1 - t0)
        return ((1.0 - w) * a[0] + w * b[0], (1.0 - w) * a[1] + w * b[1])

    def _eval_seg(
        p0: tuple[float, float],
        p1: tuple[float, float],
        p2: tuple[float, float],
        p3: tuple[float, float],
        n_steps: int,
    ) -> list[tuple[float, float]]:
        d01 = max(math.hypot(p1[0] - p0[0], p1[1] - p0[1]), 1e-9)
        d12 = max(math.hypot(p2[0] - p1[0], p2[1] - p1[1]), 1e-9)
        d23 = max(math.hypot(p3[0] - p2[0], p3[1] - p2[1]), 1e-9)
        t0 = 0.0
        t1 = t0 + d01 ** alpha
        t2 = t1 + d12 ** alpha
        t3 = t2 + d23 ** alpha
        seg_out: list[tuple[float, float]] = []
        for k in range(n_steps):
            t = t1 + (t2 - t1) * (k / n_steps)
            a1 = _lerp(p0, p1, t0, t1, t)
            a2 = _lerp(p1, p2, t1, t2, t)
            a3 = _lerp(p2, p3, t2, t3, t)
            b1 = _lerp(a1, a2, t0, t2, t)
            b2 = _lerp(a2, a3, t1, t3, t)
            seg_out.append(_lerp(b1, b2, t1, t2, t))
        return seg_out

    raw_out: list[tuple[float, float]] = []
    n = len(pts)
    if closed:
        for i in range(n):
            p0 = pts[(i - 1) % n]
            p1 = pts[i]
            p2 = pts[(i + 1) % n]
            p3 = pts[(i + 2) % n]
            raw_out.extend(_eval_seg(p0, p1, p2, p3, samples_per_segment))
    else:
        p_start = (2.0 * pts[0][0] - pts[1][0], 2.0 * pts[0][1] - pts[1][1])
        p_end = (2.0 * pts[-1][0] - pts[-2][0], 2.0 * pts[-1][1] - pts[-2][1])
        ext = [p_start, *pts, p_end]
        for i in range(n - 1):
            raw_out.extend(_eval_seg(ext[i], ext[i + 1], ext[i + 2], ext[i + 3], samples_per_segment))
        raw_out.append(pts[-1])
    return _dedupe(raw_out)


def _canonical_normal_key(slice_obj: dict[str, Any]) -> tuple[float, float, float] | None:
    raw = slice_obj.get("normal")
    if raw is None:
        axis = str(slice_obj.get("axis", "")).strip().lower()
        axis_map = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}
        if axis in axis_map:
            raw = axis_map[axis]
        else:
            return None
    nx, ny, nz = float(raw[0]), float(raw[1]), float(raw[2])
    mag = math.sqrt(nx * nx + ny * ny + nz * nz)
    if mag <= 1e-12:
        return None
    nx, ny, nz = nx / mag, ny / mag, nz / mag
    for comp in (nx, ny, nz):
        if abs(comp) > 1e-6:
            if comp < 0.0:
                nx, ny, nz = -nx, -ny, -nz
            break
    return (round(nx, 2), round(ny, 2), round(nz, 2))


def _convex_hull_2d(points: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """Andrew's monotone chain 2D convex hull in CCW order."""
    pts = sorted(set((round(float(p[0]), 6), round(float(p[1]), 6)) for p in points))
    if len(pts) <= 2:
        return pts
    lower: list[tuple[float, float]] = []
    for p in pts:
        while len(lower) >= 2 and _cross_2d(lower[-2], lower[-1], p) <= 1e-9:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(pts):
        while len(upper) >= 2 and _cross_2d(upper[-2], upper[-1], p) <= 1e-9:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _point_to_convex_hull_margin_mm(pt: tuple[float, float], hull: Sequence[tuple[float, float]]) -> float:
    """Signed minimum distance from ``pt`` to CCW convex hull edges (>0 inside, <0 outside)."""
    n = len(hull)
    if n < 3:
        return -1.0
    min_signed = float("inf")
    for i in range(n):
        a = hull[i]
        b = hull[(i + 1) % n]
        elen = math.hypot(b[0] - a[0], b[1] - a[1])
        if elen <= 1e-12:
            continue
        # For CCW hull, cross(a, b, pt) / |b-a| > 0 means pt is on the interior left side.
        signed_d = _cross_2d(a, b, pt) / elen
        if signed_d < min_signed:
            min_signed = signed_d
    return min_signed if math.isfinite(min_signed) else -1.0


def audit_waffle_assembly(
    slices: Sequence[dict[str, Any]],
    joints: Sequence[dict[str, Any]],
    *,
    support_z_tol_mm: float = 1.0,
    min_ligament_ratio: float = 3.0,
) -> dict[str, Any]:
    """Audit a Waffle / intersecting-planar-slice assembly for structural & assembly viability.

    Implements pure-Python checks distilled from FlatFitFab (UIST 2014) and
    crdbrd (Eurographics 2012) as documented in ``RES-0023``:
      1. Slice graph connectivity (detects floating/unlinked slices).
      2. Non-parallel cycle detection (flags cycles spanning >= 3 distinct plane
         normals that cause rigid slide-assembly deadlock; standard 2-axis X/Y
         waffle grids pass).
      3. Inter-slot ligament web check (warns below ``min_ligament_ratio * t``,
         fails below ``1.5 * t``).
      4. Center-of-Mass over base support convex hull tipping check.
    """
    if not slices:
        raise ValueError("slices must be a non-empty sequence")
    z_tol = _positive(support_z_tol_mm, "support_z_tol_mm", allow_zero=True)
    lig_ratio = _positive(min_ligament_ratio, "min_ligament_ratio")

    slice_by_id: dict[str, dict[str, Any]] = {}
    normals: dict[str, tuple[float, float, float] | None] = {}
    for idx, sl in enumerate(slices):
        sid = str(sl.get("id", sl.get("name", f"slice-{idx}"))).strip() or f"slice-{idx}"
        if sid in slice_by_id:
            raise ValueError(f"Duplicate slice id {sid!r}")
        slice_by_id[sid] = sl
        normals[sid] = _canonical_normal_key(sl)

    adj: dict[str, set[str]] = {sid: set() for sid in slice_by_id}
    unknown_refs: list[str] = []
    for j in joints or []:
        a = str(j.get("a", j.get("slice_a", ""))).strip()
        b = str(j.get("b", j.get("slice_b", ""))).strip()
        if a not in slice_by_id or b not in slice_by_id:
            unknown_refs.append(f"{a}<->{b}")
            continue
        if a != b:
            adj[a].add(b)
            adj[b].add(a)

    failures: list[str] = []
    warnings: list[str] = []
    if unknown_refs:
        failures.append(f"WAFFLE-CONN-01: joint references unknown slice(s): {', '.join(unknown_refs)}")

    # 1. BFS connectivity
    visited: set[str] = set()
    components: list[list[str]] = []
    for sid in slice_by_id:
        if sid in visited:
            continue
        comp: list[str] = []
        queue = [sid]
        visited.add(sid)
        while queue:
            cur = queue.pop(0)
            comp.append(cur)
            for nxt in sorted(adj[cur]):
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append(nxt)
        components.append(comp)
    components.sort(key=len, reverse=True)
    disconnected = [sid for comp in components[1:] for sid in comp]
    if len(components) > 1:
        failures.append(
            f"WAFFLE-CONN-01: assembly splits into {len(components)} disconnected component(s); "
            f"unlinked slices: {', '.join(disconnected)}"
        )

    # 2. Fundamental cycle basis -> check for >= 3 distinct plane normals in any cycle
    non_parallel_cycles: list[list[str]] = []
    seen_tree: set[str] = set()
    for root in slice_by_id:
        if root in seen_tree:
            continue
        parent: dict[str, str | None] = {root: None}
        depth: dict[str, int] = {root: 0}
        queue = [root]
        seen_tree.add(root)
        tree_edges: set[tuple[str, str]] = set()
        while queue:
            u = queue.pop(0)
            for v in sorted(adj[u]):
                if v not in parent:
                    parent[v] = u
                    depth[v] = depth[u] + 1
                    seen_tree.add(v)
                    tree_edges.add((min(u, v), max(u, v)))
                    queue.append(v)
                elif (min(u, v), max(u, v)) not in tree_edges:
                    # Reconstruct fundamental cycle for non-tree edge (u, v)
                    path_u: list[str] = []
                    path_v: list[str] = []
                    cu: str | None = u
                    cv: str | None = v
                    while cu is not None and cv is not None and depth[cu] > depth[cv]:
                        path_u.append(cu)
                        cu = parent[cu]
                    while cu is not None and cv is not None and depth[cv] > depth[cu]:
                        path_v.append(cv)
                        cv = parent[cv]
                    while cu != cv and cu is not None and cv is not None:
                        path_u.append(cu)
                        path_v.append(cv)
                        cu = parent[cu]
                        cv = parent[cv]
                    if cu is not None:
                        cyc = path_u + [cu] + list(reversed(path_v))
                        cyc_normals = {normals[n] for n in cyc if normals[n] is not None}
                        if len(cyc_normals) >= 3:
                            non_parallel_cycles.append(cyc)
    if non_parallel_cycles:
        failures.append(
            f"WAFFLE-CYCLE-01: detected {len(non_parallel_cycles)} non-parallel cycle(s) spanning >=3 plane normals "
            f"(slide-assembly deadlock), e.g. {' -> '.join(non_parallel_cycles[0])}"
        )

    # 3. Inter-slot ligament check
    ligament_violations: list[dict[str, Any]] = []
    for sid, sl in slice_by_id.items():
        positions = sl.get("slot_positions_mm")
        if not positions or len(positions) < 2:
            continue
        t = float(sl.get("thickness_mm", 3.0))
        widths = sl.get("slot_widths_mm")
        pairs = [
            (float(positions[i]), float(widths[i]) if widths and i < len(widths) else t)
            for i in range(len(positions))
        ]
        pairs.sort(key=lambda item: item[0])
        for (p0, w0), (p1, w1) in zip(pairs, pairs[1:]):
            web = (p1 - w1 * 0.5) - (p0 + w0 * 0.5)
            if web < 1.5 * t - 1e-9:
                ligament_violations.append({"slice": sid, "web_mm": round(web, 3), "min_mm": round(lig_ratio * t, 3), "severity": "FAIL"})
                failures.append(f"WAFFLE-LIG-01: slice '{sid}' inter-slot web {web:.2f} mm < 1.5*t ({1.5 * t:.2f} mm)")
            elif web < lig_ratio * t - 1e-9:
                ligament_violations.append({"slice": sid, "web_mm": round(web, 3), "min_mm": round(lig_ratio * t, 3), "severity": "WARN"})
                warnings.append(f"WAFFLE-LIG-01: slice '{sid}' inter-slot web {web:.2f} mm < {lig_ratio:.1f}*t ({lig_ratio * t:.2f} mm recommended)")

    # 4. CoM over base support convex hull tipping check
    total_w = 0.0
    com_x = 0.0
    com_y = 0.0
    support_pts: list[tuple[float, float]] = []
    z_mins: list[float] = []
    for sl in slices:
        bbox = sl.get("bbox_3d_mm")
        if bbox and len(bbox) == 6:
            z_mins.append(float(bbox[2]))
    global_z_min = min(z_mins) if z_mins else 0.0

    for sl in slices:
        w = float(sl.get("mass_g", sl.get("area_mm2", 1.0)))
        if w <= 0.0:
            w = 1.0
        com = sl.get("com_mm")
        bbox = sl.get("bbox_3d_mm")
        if com is not None and len(com) >= 2:
            com_x += w * float(com[0])
            com_y += w * float(com[1])
            total_w += w
        elif bbox and len(bbox) == 6:
            com_x += w * 0.5 * (float(bbox[0]) + float(bbox[3]))
            com_y += w * 0.5 * (float(bbox[1]) + float(bbox[4]))
            total_w += w
        fp = sl.get("footprint_xy_mm")
        if fp:
            for p in fp:
                support_pts.append((float(p[0]), float(p[1])))
        elif bbox and len(bbox) == 6 and float(bbox[2]) <= global_z_min + z_tol:
            x0, y0, _, x1, y1, _ = [float(v) for v in bbox]
            support_pts.extend([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])

    com_xy: list[float] | None = None
    hull_pts: list[list[float]] = []
    com_margin: float | None = None
    tipping_stable: bool | None = None
    if total_w > 0.0 and support_pts:
        cx, cy = com_x / total_w, com_y / total_w
        com_xy = [round(cx, 4), round(cy, 4)]
        hull = _convex_hull_2d(support_pts)
        hull_pts = [[round(p[0], 4), round(p[1], 4)] for p in hull]
        if len(hull) >= 3:
            com_margin = round(_point_to_convex_hull_margin_mm((cx, cy), hull), 4)
            tipping_stable = com_margin >= 0.0
            if not tipping_stable:
                failures.append(
                    f"WAFFLE-TIP-01: assembly CoM {com_xy} falls outside base support convex hull "
                    f"(margin {com_margin:.2f} mm); widen base footprint or add bottom plinth"
                )
            elif com_margin < 3.0:
                warnings.append(
                    f"WAFFLE-TIP-01: low tipping stability margin ({com_margin:.2f} mm < 3.0 mm) near support hull edge"
                )

    status = "FAIL" if failures else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "slice_count": len(slice_by_id),
        "joint_count": len(joints or []),
        "connected_components": len(components),
        "disconnected_slices": disconnected,
        "has_non_parallel_cycle": bool(non_parallel_cycles),
        "non_parallel_cycles": non_parallel_cycles,
        "ligament_violations": ligament_violations,
        "tipping_stable": tipping_stable,
        "com_xy_mm": com_xy,
        "com_margin_mm": com_margin,
        "support_hull_xy_mm": hull_pts,
        "failures": failures,
        "warnings": warnings,
    }


__all__ = [
    "finger_joint_panel_spec",
    "tslot_cutout_spec",
    "living_hinge_pattern_spec",
    "waffle_rib_panel_spec",
    "laminated_layer_panel_spec",
    "cantilever_snap_panel_spec",
    "springfit_slot_panel_spec",
    "cofifab_oblique_slot_width_mm",
    "sample_catmull_rom_spline",
    "audit_waffle_assembly",
    "export_panels_to_svg",
    "extrude_panel_to_stl",
    "export_panels_to_stl_ssot",
    "compute_sheet_nesting_plan",
    "rotate_panel_deg",
    "rotate_panel_90_cw",
    "export_nested_sheets_to_svg",
]
