#!/usr/bin/env python3
"""Parametric acoustic geometry specifications for speaker cavities, grilles,
microphone ducts and dual-mic arrays (pure Python stdlib).

The functions return plain ``dict`` recipes with millimetre coordinates that
can drive a CAD kernel and, through the ``gate_fields`` sub-dictionary, be
merged directly into an ``audio-spec.json`` consumed by ``audio_gate.py``.
Every recipe also carries a ``rule_checks`` block that re-evaluates the
relevant public rule IDs with the same thresholds as the gate.

Rule IDs re-checked here (shared acoustic-audio contract):
  AUDIO-CAV-02  rear-cavity volume        AUDIO-CAV-03  grille open-area ratio
  AUDIO-CAV-04  wall thickness / ribs     AUDIO-MIC-01  sealed coaxial path
  AUDIO-MIC-02  duct L/D ratio            AUDIO-MIC-03  mic-speaker distance
  AUDIO-MIC-04  array spacing

Coordinates are right-handed, Z-up, millimetres.  Acoustic faces lie in the
XY plane at z = 0 and extrude towards -Z (into the enclosure).  No
third-party CAD or numeric package is required.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

CAVITY_VOLUME_FACTOR = 0.025  # cm3 per mm^2 of speaker diameter (AUDIO-CAV-02)
WALL_PASS_MM = 2.4  # AUDIO-CAV-04
WALL_HARD_FAIL_MM = 2.0  # AUDIO-CAV-04
MAX_UNSUPPORTED_SPAN_MM = 60.0  # AUDIO-CAV-04
GRILLE_RATIO_PASS = 0.45  # AUDIO-CAV-03
GRILLE_RATIO_HARD_FAIL = 0.35  # AUDIO-CAV-03
MIN_GRILLE_HOLE_MM = 1.8  # AUDIO-CAV-03
MAX_GRILLE_THICKNESS_MM = 2.5  # AUDIO-CAV-03
MIN_WEB_MM = 0.8  # printable ligament between adjacent grille openings (FDM)
MIN_CONE_CLEARANCE_MM = 2.5  # AUDIO-CAV-05
DUCT_RATIO_PASS = 3.0  # AUDIO-MIC-02
PORT_DIA_PASS_MM = 1.5  # AUDIO-MIC-02
MAX_PORT_OFFSET_MM = 0.5  # AUDIO-MIC-01
MIN_MIC_SPEAKER_DIST_MM = 40.0  # AUDIO-MIC-03
MIN_MIC_SPACING_MM = 20.0  # AUDIO-MIC-04
SPEED_OF_SOUND_MM_S = 343000.0  # 20 C dry air
SPEAKER_FIT_CLEARANCE_MM = 0.5  # radial, driver basket to cavity wall
BAFFLE_LIP_MM = 1.0  # baffle material retained around the driver cut-out
GASKET_RING_WIDTH_MM = 3.0
GASKET_GROOVE_DEPTH_FRACTION = 0.25  # gasket protrudes 75 % of its thickness
GASKET_COMPRESSED_FRACTION = 0.75
GRILLE_PATTERNS = {"hex_circles", "parallel_slots"}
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


def _xy(value: Sequence[Any], label: str) -> tuple[float, float]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or len(value) != 2:
        raise ValueError(f"{label} must be a two-element [X, Y] sequence")
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} entries must be finite numbers") from exc
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError(f"{label} entries must be finite numbers")
    return (x, y)


def _round(value: float, digits: int = 4) -> float:
    return round(value + 0.0, digits)


def _circle_overlap_area(r_small: float, r_big: float, distance: float) -> float:
    """Exact area of the overlap between two circles (hole clipped by the aperture rim)."""
    if distance >= r_small + r_big - EPS:
        return 0.0
    if distance <= abs(r_big - r_small):
        return math.pi * r_small * r_small
    d2 = distance * distance
    a1 = r_small * r_small * math.acos(max(-1.0, min(1.0, (d2 + r_small * r_small - r_big * r_big) / (2.0 * distance * r_small))))
    a2 = r_big * r_big * math.acos(max(-1.0, min(1.0, (d2 + r_big * r_big - r_small * r_small) / (2.0 * distance * r_big))))
    a3 = 0.5 * math.sqrt(max(0.0, (-distance + r_small + r_big) * (distance + r_small - r_big) * (distance - r_small + r_big) * (distance + r_small + r_big)))
    return a1 + a2 - a3


def _grille_rule_check(open_area_ratio: float, opening_min_mm: float, thickness_mm: float) -> dict[str, Any]:
    """Evaluate AUDIO-CAV-03 with the same bands as ``audio_gate.py``."""
    status = "PASS"
    notes: list[str] = []
    if open_area_ratio < GRILLE_RATIO_HARD_FAIL - EPS:
        status = "FAIL"
        notes.append(f"open_area_ratio {open_area_ratio:.3f} < {GRILLE_RATIO_HARD_FAIL}")
    elif open_area_ratio < GRILLE_RATIO_PASS - EPS:
        status = "WARN"
        notes.append(f"open_area_ratio {open_area_ratio:.3f} is below {GRILLE_RATIO_PASS}")
    if opening_min_mm < MIN_GRILLE_HOLE_MM - EPS:
        status = "FAIL"
        notes.append(f"smallest opening {opening_min_mm:.2f} mm < {MIN_GRILLE_HOLE_MM} mm")
    if thickness_mm > MAX_GRILLE_THICKNESS_MM + EPS:
        status = "FAIL"
        notes.append(f"grille thickness {thickness_mm:.2f} mm > {MAX_GRILLE_THICKNESS_MM} mm")
    return {
        "status": status,
        "open_area_ratio": _round(open_area_ratio, 4),
        "min_opening_mm": _round(opening_min_mm, 4),
        "thickness_mm": _round(thickness_mm, 4),
        "notes": notes,
    }


def sealed_speaker_cavity_spec(
    speaker_dia_mm: float = 40.0,
    target_volume_cm3: float | None = None,
    inner_w_mm: float = 52.0,
    inner_h_mm: float = 52.0,
    wall_mm: float = 2.8,
    gasket_t_mm: float = 2.0,
) -> dict[str, Any]:
    """Return a sealed rear-cavity recipe satisfying AUDIO-CAV-02/04.

    ``inner_w_mm`` x ``inner_h_mm`` is the cavity cross-section behind the
    baffle; the inner depth is solved from ``target_volume_cm3`` (never below
    the AUDIO-CAV-02 minimum ``0.025 * D^2``), rounded up to 0.1 mm so the
    printed volume is never under target.  ``wall_mm`` must already satisfy
    AUDIO-CAV-04 (>= 2.0 mm, >= 2.4 mm recommended) and ``inner_*`` must house
    the driver basket with clearance.
    """
    dia = _positive(speaker_dia_mm, "speaker_dia_mm")
    wall = _positive(wall_mm, "wall_mm")
    gasket_t = _positive(gasket_t_mm, "gasket_t_mm")
    inner_w = _positive(inner_w_mm, "inner_w_mm")
    inner_h = _positive(inner_h_mm, "inner_h_mm")
    if wall < WALL_HARD_FAIL_MM - EPS:
        raise ValueError(f"wall_mm must be >= {WALL_HARD_FAIL_MM} (AUDIO-CAV-04 hard limit); got {wall}")
    if inner_w < dia + SPEAKER_FIT_CLEARANCE_MM or inner_h < dia + SPEAKER_FIT_CLEARANCE_MM:
        raise ValueError(
            f"inner_w_mm/inner_h_mm must be >= speaker_dia_mm + {SPEAKER_FIT_CLEARANCE_MM} ({dia + SPEAKER_FIT_CLEARANCE_MM} mm); got {inner_w} x {inner_h}"
        )

    min_volume_cm3 = CAVITY_VOLUME_FACTOR * dia * dia
    if target_volume_cm3 is None:
        target = min_volume_cm3
    else:
        target = _positive(target_volume_cm3, "target_volume_cm3")
        if target < min_volume_cm3 - EPS:
            raise ValueError(f"target_volume_cm3 {target} is below the AUDIO-CAV-02 minimum {min_volume_cm3:.2f} cm3 for a {dia} mm driver")
    area_mm2 = inner_w * inner_h
    depth_raw_mm = target * 1000.0 / area_mm2
    inner_d = math.ceil(depth_raw_mm * 10.0 - EPS) / 10.0
    volume_cm3 = area_mm2 * inner_d / 1000.0

    outer_w = _round(inner_w + 2.0 * wall)
    outer_h = _round(inner_h + 2.0 * wall)
    outer_d = _round(inner_d + 2.0 * wall)
    span = max(inner_w, inner_h, inner_d)
    ribs_required = span > MAX_UNSUPPORTED_SPAN_MM + EPS
    # Ribs run across the largest face, spaced so no unsupported panel exceeds
    # MAX_UNSUPPORTED_SPAN_MM; thickness equals the wall thickness.
    rib_axis = "z" if inner_d >= max(inner_w, inner_h) else ("y" if inner_w >= inner_h else "x")
    rib_count = max(0, math.ceil(span / MAX_UNSUPPORTED_SPAN_MM) - 1) if ribs_required else 0

    gasket_compressed = _round(gasket_t * GASKET_COMPRESSED_FRACTION)
    cutout_dia = _round(dia - 2.0 * BAFFLE_LIP_MM)
    pocket_dia = _round(dia + 2.0 * SPEAKER_FIT_CLEARANCE_MM)

    cavity_status = "PASS" if volume_cm3 >= min_volume_cm3 - EPS else "FAIL"
    wall_status = "PASS" if wall >= WALL_PASS_MM - EPS else "WARN"
    return {
        "type": "sealed_speaker_cavity",
        "units": "mm",
        "speaker_dia_mm": dia,
        "inner_mm": {"w": _round(inner_w), "h": _round(inner_h), "d": _round(inner_d, 2)},
        "outer_envelope_mm": {"w": outer_w, "h": outer_h, "d": outer_d},
        "wall_mm": _round(wall),
        "coordinate_frame": "origin at the outer back-centre; +Z towards the baffle, cavity spans z = wall .. wall + inner_d",
        "cavity_volume_cm3": _round(volume_cm3, 3),
        "min_cavity_volume_cm3": _round(min_volume_cm3, 3),
        "front_baffle": {
            "thickness_mm": _round(wall),
            "driver_cutout_dia_mm": cutout_dia,
            "driver_pocket_dia_mm": pocket_dia,
            "driver_pocket_depth_mm": gasket_compressed,
            "gasket": {
                "type": "closed_cell_eva_ring",
                "free_thickness_mm": _round(gasket_t),
                "compressed_thickness_mm": gasket_compressed,
                "ring_inner_dia_mm": _round(pocket_dia),
                "ring_width_mm": GASKET_RING_WIDTH_MM,
                "groove_depth_mm": _round(gasket_t * GASKET_GROOVE_DEPTH_FRACTION),
                "compression_note": "20-35 % squeeze; seals the flange so front and rear waves never meet (AUDIO-CAV-01)",
            },
            "min_grille_standoff_mm": MIN_CONE_CLEARANCE_MM,
        },
        "ribs": {
            "required": ribs_required,
            "count": rib_count,
            "thickness_mm": _round(wall),
            "axis_normal": rib_axis,
            "max_spacing_mm": MAX_UNSUPPORTED_SPAN_MM,
        },
        "max_unsupported_span_mm": _round(span, 2),
        "rule_checks": {
            "AUDIO-CAV-02": {
                "status": cavity_status,
                "min_volume_cm3": _round(min_volume_cm3, 3),
                "volume_cm3": _round(volume_cm3, 3),
            },
            "AUDIO-CAV-04": {
                "status": wall_status,
                "wall_mm": _round(wall),
                "max_unsupported_span_mm": _round(span, 2),
                "internal_ribs": ribs_required,
                "notes": [] if wall_status == "PASS" else [f"wall_mm {wall} is below the {WALL_PASS_MM} mm recommendation"],
            },
        },
        "gate_fields": {
            "cavity_volume_cm3": _round(volume_cm3, 3),
            "wall_thickness_mm": _round(wall),
            "max_unsupported_span_mm": _round(span, 2),
            "internal_ribs": ribs_required,
            "acoustic_short_circuit_sealed": True,
            "gasket_present": True,
        },
    }


def speaker_grille_pattern_spec(
    aperture_dia_mm: float = 38.0,
    pattern: str = "hex_circles",
    hole_dia_mm: float = 2.4,
    pitch_mm: float = 3.2,
    thickness_mm: float = 2.0,
) -> dict[str, Any]:
    """Return a grille opening layout and its true open-area ratio (AUDIO-CAV-03).

    ``hex_circles``: staggered rows, row pitch ``pitch * sqrt(3) / 2``; a hole
    is emitted when its centre lies inside the aperture circle, and the exact
    lens area of the rim-clipped holes is counted.  ``parallel_slots``: slots
    of width ``hole_dia_mm`` on ``pitch_mm`` centres, clipped to the chord of
    the aperture.  Holes/slots are at z = 0 and extrude to ``-thickness_mm``.
    The CAD kernel boolean-intersects the pattern with the aperture circle.
    """
    aperture = _positive(aperture_dia_mm, "aperture_dia_mm")
    hole = _positive(hole_dia_mm, "hole_dia_mm")
    pitch = _positive(pitch_mm, "pitch_mm")
    thickness = _positive(thickness_mm, "thickness_mm")
    if not isinstance(pattern, str) or pattern not in GRILLE_PATTERNS:
        raise ValueError(f"pattern must be one of {sorted(GRILLE_PATTERNS)}; got {pattern!r}")
    if pitch <= hole + EPS:
        raise ValueError(f"pitch_mm must be > hole_dia_mm so that a printable web remains; got pitch {pitch}, hole {hole}")
    if aperture < hole:
        raise ValueError(f"aperture_dia_mm must be >= hole_dia_mm; got {aperture} < {hole}")
    radius = aperture / 2.0
    aperture_area = math.pi * radius * radius

    holes: list[dict[str, Any]] = []
    slots: list[dict[str, float]] = []
    if pattern == "hex_circles":
        hole_radius = hole / 2.0
        row_pitch = pitch * math.sqrt(3.0) / 2.0
        rows = int(math.floor(radius / row_pitch)) + 1
        cols = int(math.floor(radius / pitch)) + 2
        open_area = 0.0
        for row in range(-rows, rows + 1):
            y = row * row_pitch
            x_offset = pitch / 2.0 if row % 2 else 0.0
            for col in range(-cols, cols + 1):
                x = col * pitch + x_offset
                distance = math.hypot(x, y)
                if distance < radius - EPS:
                    area = _circle_overlap_area(hole_radius, radius, distance)
                    holes.append({"x": _round(x), "y": _round(y), "dia_mm": _round(hole), "clipped_by_rim": distance + hole_radius > radius + EPS, "open_area_mm2": _round(area, 4)})
                    open_area += area
        web_mm = pitch - hole
        min_opening = hole
    else:
        half_w = hole / 2.0
        count = int(math.floor(radius / pitch)) + 1
        for k in range(-count, count + 1):
            y = k * pitch
            edge = abs(y) + half_w
            if edge > radius - EPS:
                continue
            chord = 2.0 * math.sqrt(radius * radius - edge * edge)
            if chord <= EPS:
                continue
            slots.append({"y": _round(y), "x_min": _round(-chord / 2.0), "x_max": _round(chord / 2.0), "length": _round(chord), "width": _round(hole)})
        open_area = sum(slot["length"] * hole for slot in slots)
        web_mm = pitch - hole
        min_opening = hole
    open_area_ratio = open_area / aperture_area

    check = _grille_rule_check(open_area_ratio, min_opening, thickness)
    web_warning = web_mm < MIN_WEB_MM - EPS
    if web_warning and check["status"] == "PASS":
        check["status"] = "WARN"
    if web_warning:
        check["notes"].append(f"web between openings {web_mm:.2f} mm < {MIN_WEB_MM} mm; FDM may merge adjacent holes")

    return {
        "type": "speaker_grille",
        "pattern": pattern,
        "units": "mm",
        "aperture_dia_mm": _round(aperture),
        "thickness_mm": _round(thickness),
        "extrude": {"z_from": 0.0, "z_to": _round(-thickness)},
        "hole_dia_mm": _round(hole),
        "pitch_mm": _round(pitch),
        "holes": holes,
        "slots": slots,
        "opening_count": len(holes) + len(slots),
        "aperture_area_mm2": _round(aperture_area, 3),
        "open_area_mm2": _round(open_area, 3),
        "open_area_ratio": _round(open_area_ratio, 4),
        "min_web_mm": _round(web_mm),
        "rule_checks": {"AUDIO-CAV-03": check},
        "gate_fields": {
            "grille_open_area_ratio": _round(open_area_ratio, 4),
            "grille_hole_min_mm": _round(min_opening),
            "grille_thickness_mm": _round(thickness),
        },
    }


def mic_acoustic_duct_spec(
    port_dia_mm: float = 2.0,
    wall_mm: float = 2.4,
    gasket_compressed_t_mm: float = 1.4,
    mic_port_dia_mm: float = 1.0,
    cavity_volume_mm3: float | None = None,
) -> dict[str, Any]:
    """Return the mic acoustic duct recipe and re-check AUDIO-MIC-01/02.

    The duct runs from the housing outer face through the wall plus the
    compressed gasket to the MEMS port, so ``L = wall_mm + gasket_compressed_t_mm``.
    ``duct_ratio`` is L / port_dia_mm.  ``f_res_hz`` is the closed-open pipe
    quarter-wave estimate ``c / (4 L)``; ``f_helmholtz_hz`` (optional) adds the
    lumped cavity in front of the MEMS with flanged end correction
    ``L_eff = L + 0.85 * D``.
    """
    port_dia = _positive(port_dia_mm, "port_dia_mm")
    wall = _positive(wall_mm, "wall_mm")
    gasket = _positive(gasket_compressed_t_mm, "gasket_compressed_t_mm")
    mic_port = _positive(mic_port_dia_mm, "mic_port_dia_mm")
    if port_dia < mic_port - EPS:
        raise ValueError(f"port_dia_mm must be >= mic_port_dia_mm so the housing port does not choke the MEMS port; got {port_dia} < {mic_port}")

    length = wall + gasket
    ratio = length / port_dia
    f_res = SPEED_OF_SOUND_MM_S / (4.0 * length)
    f_helmholtz = None
    if cavity_volume_mm3 is not None:
        volume = _positive(cavity_volume_mm3, "cavity_volume_mm3") * 1e-9  # mm3 -> m3
        area = math.pi * (port_dia * 1e-3) ** 2 / 4.0
        length_eff = (length + 0.85 * port_dia) * 1e-3
        f_helmholtz = (SPEED_OF_SOUND_MM_S / 1000.0) / (2.0 * math.pi) * math.sqrt(area / (length_eff * volume))

    levels: list[str] = ["PASS"]
    notes: list[str] = []
    if ratio > DUCT_RATIO_PASS + EPS:
        levels.append("WARN" if ratio <= 4.0 + EPS else "FAIL")
        notes.append(f"duct L/D {ratio:.2f} exceeds {DUCT_RATIO_PASS}")
    if port_dia < PORT_DIA_PASS_MM - EPS:
        levels.append("WARN" if port_dia >= 1.0 - EPS else "FAIL")
        notes.append(f"port diameter {port_dia:.2f} mm is below {PORT_DIA_PASS_MM} mm")
    status = "FAIL" if "FAIL" in levels else ("WARN" if "WARN" in levels else "PASS")
    max_length = DUCT_RATIO_PASS * port_dia
    return {
        "type": "mic_acoustic_duct",
        "units": "mm",
        "port_dia_mm": _round(port_dia),
        "mic_port_dia_mm": _round(mic_port),
        "wall_mm": _round(wall),
        "gasket_compressed_t_mm": _round(gasket),
        "duct_length_mm": _round(length, 3),
        "duct_ratio": _round(ratio, 4),
        "max_duct_length_mm": _round(max_length, 3),
        "port_offset_mm": 0.0,
        "f_res_hz": _round(f_res, 1),
        "f_helmholtz_hz": None if f_helmholtz is None else _round(f_helmholtz, 1),
        "resonance_model": "quarter-wave closed-open pipe f = c / (4 L), c = 343 m/s",
        "rule_checks": {
            "AUDIO-MIC-01": {
                "status": "PASS",
                "port_offset_mm": 0.0,
                "port_gasket_sealed": gasket > 0.0,
                "max_port_offset_mm": MAX_PORT_OFFSET_MM,
            },
            "AUDIO-MIC-02": {
                "status": status,
                "duct_ratio": _round(ratio, 4),
                "port_dia_mm": _round(port_dia),
                "notes": notes,
            },
        },
        "gate_fields": {
            "port_dia_mm": _round(port_dia),
            "duct_length_mm": _round(length, 3),
            "port_offset_mm": 0.0,
            "port_gasket_sealed": True,
        },
    }


def dual_mic_array_spec(
    spacing_mm: float = 36.0,
    center_xy: Sequence[float] = (0.0, 0.0),
    speaker_xy: Sequence[float] = (0.0, -50.0),
    mic_z_mm: float = 0.0,
    speaker_z_mm: float = 0.0,
) -> dict[str, Any]:
    """Return a symmetric two-mic array on the X axis and re-check AUDIO-MIC-03/04.

    ``f_alias_hz`` is the worst-case (end-fire) spatial Nyquist limit
    ``c / (2 * spacing)``; above it the array cannot resolve direction.
    Optional ``mic_z_mm`` and ``speaker_z_mm`` compute true 3D Euclidean
    separation alongside the conservative 2D XY projection.
    """
    spacing = _positive(spacing_mm, "spacing_mm")
    cx, cy = _xy(center_xy, "center_xy")
    sx, sy = _xy(speaker_xy, "speaker_xy")
    try:
        mz = float(mic_z_mm)
        sz = float(speaker_z_mm)
    except (TypeError, ValueError) as exc:
        raise ValueError("mic_z_mm and speaker_z_mm must be finite numbers") from exc
    if isinstance(mic_z_mm, bool) or isinstance(speaker_z_mm, bool) or not (math.isfinite(mz) and math.isfinite(sz)):
        raise ValueError("mic_z_mm and speaker_z_mm must be finite numbers")
    dz = mz - sz
    half = spacing / 2.0
    mics = [
        {"name": "MIC_L", "pos_xy_mm": [_round(cx - half), _round(cy)]},
        {"name": "MIC_R", "pos_xy_mm": [_round(cx + half), _round(cy)]},
    ]
    for mic in mics:
        mx, my = mic["pos_xy_mm"]
        d2 = math.hypot(mx - sx, my - sy)
        d3 = math.sqrt(d2 * d2 + dz * dz)
        if d3 < EPS:
            raise ValueError("speaker position coincides with a microphone position; mic_to_speaker_dist_mm would be 0")
        mic["dist_to_speaker_2d_mm"] = _round(d2, 3)
        mic["dist_to_speaker_3d_mm"] = _round(d3, 3)
        mic["dist_to_speaker_mm"] = _round(d3, 3)
    distances = [mic["dist_to_speaker_mm"] for mic in mics]
    min_distance = min(distances)
    min_distance_2d = min(mic["dist_to_speaker_2d_mm"] for mic in mics)
    f_alias = SPEED_OF_SOUND_MM_S / (2.0 * spacing)

    dist_status = "PASS" if min_distance >= MIN_MIC_SPEAKER_DIST_MM - EPS else "WARN"
    spacing_status = "PASS" if spacing >= MIN_MIC_SPACING_MM - EPS else "FAIL"
    return {
        "type": "dual_mic_array",
        "units": "mm",
        "axis": "x",
        "center_xy_mm": [_round(cx), _round(cy)],
        "speaker_xy_mm": [_round(sx), _round(sy)],
        "mic_z_mm": _round(mz),
        "speaker_z_mm": _round(sz),
        "spacing_mm": _round(spacing),
        "microphones": mics,
        "min_dist_to_speaker_mm": min_distance,
        "min_dist_to_speaker_2d_mm": min_distance_2d,
        "f_alias_hz": _round(f_alias, 1),
        "aliasing_model": "worst-case end-fire spatial Nyquist f = c / (2 * d), c = 343 m/s",
        "rule_checks": {
            "AUDIO-MIC-03": {
                "status": dist_status,
                "min_dist_to_speaker_mm": min_distance,
                "min_dist_to_speaker_2d_mm": min_distance_2d,
                "min_required_mm": MIN_MIC_SPEAKER_DIST_MM,
                "notes": [] if dist_status == "PASS" else ["below 40 mm: requires aec_enabled and an isolated mount in audio_gate.py"],
            },
            "AUDIO-MIC-04": {
                "status": spacing_status,
                "mic_spacing_mm": _round(spacing),
                "min_required_mm": MIN_MIC_SPACING_MM,
            },
        },
        "gate_fields_per_mic": [
            {"name": mic["name"], "pos_xy_mm": list(mic["pos_xy_mm"]), "mic_to_speaker_dist_mm": mic["dist_to_speaker_mm"]}
            for mic in mics
        ],
    }
