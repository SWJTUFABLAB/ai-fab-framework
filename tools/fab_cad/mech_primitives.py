#!/usr/bin/env python3
"""Parametric motion-mechanism primitives (motion-mechanism Wave 2-1, Track B).

Pure Python standard library, compatible with Python 3.9. Every function
returns a plain dict "spec" that can drive 2D/3D generation and be fed back
into mech_gate.py for deterministic re-checking.

Provided primitives:
  involute_spur_gear_spec          closed 2D involute spur-gear outline
  gear_pair_center_distance_spec   nominal/FDM-compensated center distance
  four_bar_kinematics_spec         analytic four-bar sweep + transmission angle
  servo_mount_pocket_spec          MG90S / MG996R / ES08A mount pocket
  bearing_housing_spec             608ZZ / MR105ZZ press-fit housing
  rack_and_pinion_spec             20-deg trapezoidal rack + backlash & travel margin
  planetary_gearset_spec           sun/planet/ring ratios + 3 assembly conditions
  disk_cam_spec                    harmonic / cycloidal disk cam + pressure angle
  gt2_pulley_spec                  2GT (2 mm pitch) timing pulley profile & flanges
  verify_watertight_edges          half-edge manifoldness & open-edge check
  extrude_star_outline_to_stl      closed star-shaped 2D outline -> watertight STL
  rack_to_watertight_stl           rack_and_pinion_spec -> watertight STL
  generate_mech_test_coupon_stl    1:1 30-min FDM tolerance coupon STL

Units: mm, deg, kg*cm. Servo/bearing envelopes are nominal datasheet values
(E1_wiki_only); caliper-verify a physical sample before final printing.
"""

from __future__ import annotations

import math
from typing import Any

EPS = 1e-9

# ---------------------------------------------------------------------------
# Shared four-bar analytic geometry (kept identical to mech_gate.py sampling)
# ---------------------------------------------------------------------------


def _four_bar_sample(
    ground_mm: float,
    crank_mm: float,
    coupler_mm: float,
    rocker_mm: float,
    theta_deg: float,
) -> dict[str, Any] | None:
    """Solve one crank pose. Returns None when the loop cannot close.

    Frame: crank pivot O2 at (0, 0), rocker pivot O4 at (ground, 0).
    Assembly branch: elbow-up (rocker joint on the +gamma side of O4->A).
    """
    th = math.radians(theta_deg)
    ax = crank_mm * math.cos(th)
    ay = crank_mm * math.sin(th)
    vx = ax - ground_mm
    vy = ay
    s = math.hypot(vx, vy)
    if s <= EPS:
        return None
    if s > coupler_mm + rocker_mm + 1e-7 or s < abs(coupler_mm - rocker_mm) - 1e-7:
        return None
    cos_mu = (coupler_mm * coupler_mm + rocker_mm * rocker_mm - s * s) / (
        2.0 * coupler_mm * rocker_mm
    )
    cos_mu = max(-1.0, min(1.0, cos_mu))
    mu = math.degrees(math.acos(cos_mu))
    mu_eff = min(mu, 180.0 - mu)
    beta = math.atan2(vy, vx)
    cos_gamma = (rocker_mm * rocker_mm + s * s - coupler_mm * coupler_mm) / (
        2.0 * rocker_mm * s
    )
    cos_gamma = max(-1.0, min(1.0, cos_gamma))
    gamma = math.acos(cos_gamma)
    phi = beta + gamma
    bx = ground_mm + rocker_mm * math.cos(phi)
    by = rocker_mm * math.sin(phi)
    return {
        "crank_deg": round(theta_deg, 4),
        "crank_joint_mm": [round(ax, 4), round(ay, 4)],
        "rocker_joint_mm": [round(bx, 4), round(by, 4)],
        "rocker_angle_deg": round(math.degrees(phi), 4),
        "diagonal_mm": round(s, 4),
        "transmission_angle_deg": round(mu_eff, 4),
        "closure_ok": True,
    }


def _require_positive(name: str, value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(name + " must be a finite number")
    if not math.isfinite(number) or number <= 0.0:
        raise ValueError(name + " must be > 0")
    return number


# ---------------------------------------------------------------------------
# 1. Involute spur gear
# ---------------------------------------------------------------------------


def involute_spur_gear_spec(
    module_mm: float,
    teeth: int,
    pressure_angle_deg: float = 20.0,
    face_width_mm: float = 6.0,
    backlash_mm: float = 0.15,
    bore_d_mm: float = 5.0,
    points_per_flank: int = 6,
) -> dict[str, Any]:
    """Closed CCW 2D outline of a standard (non-profile-shifted) spur gear.

    Backlash is applied as circumferential tooth thinning at the pitch
    circle (split evenly over both flanks). Root below the base circle is a
    radial approximation (no trochoid fillet). Raises ValueError on
    impossible geometry (pointed tips, bore into the root circle, ...).
    """
    m = _require_positive("module_mm", module_mm)
    z = int(teeth)
    if z != teeth or z < 4:
        raise ValueError("teeth must be an integer >= 4")
    alpha = _require_positive("pressure_angle_deg", pressure_angle_deg)
    if not 10.0 <= alpha <= 45.0:
        raise ValueError("pressure_angle_deg must be within [10, 45]")
    fw = _require_positive("face_width_mm", face_width_mm)
    bore = _require_positive("bore_d_mm", bore_d_mm)
    try:
        backlash = float(backlash_mm)
    except (TypeError, ValueError):
        raise ValueError("backlash_mm must be a finite number")
    if not math.isfinite(backlash) or backlash < 0.0:
        raise ValueError("backlash_mm must be >= 0")
    ppf = int(points_per_flank)
    if ppf != points_per_flank or ppf < 2:
        raise ValueError("points_per_flank must be an integer >= 2")

    alpha_rad = math.radians(alpha)
    r_pitch = m * z / 2.0
    r_base = r_pitch * math.cos(alpha_rad)
    r_add = r_pitch + m
    r_ded = r_pitch - 1.25 * m
    if r_ded <= bore / 2.0:
        raise ValueError("bore_d_mm intrudes into the dedendum circle; reduce bore or increase teeth")
    r_start = max(r_base, r_ded)

    def inv(a: float) -> float:
        return math.tan(a) - a

    # Half tooth angle at pitch circle after backlash thinning.
    psi_pitch = math.pi / (2.0 * z) - backlash / (2.0 * r_pitch)
    if psi_pitch <= EPS:
        raise ValueError("backlash_mm removes the whole tooth at the pitch circle")
    inv_alpha = inv(alpha_rad)

    def psi(r: float) -> float:
        a_r = math.acos(max(-1.0, min(1.0, r_base / r)))
        return psi_pitch + inv_alpha - inv(a_r)

    psi_top = psi(r_add)
    if psi_top <= 1e-4:
        raise ValueError("tooth tip becomes pointed (backlash too large or too few teeth)")
    psi_start = psi(r_start)

    outline: list[list[float]] = []

    def push(r: float, ang: float) -> None:
        pt = [round(r * math.cos(ang), 5), round(r * math.sin(ang), 5)]
        if not outline or outline[-1] != pt:
            outline.append(pt)

    for k in range(z):
        phi = 2.0 * math.pi * k / z
        # Left flank, root -> tip (angle increasing, CCW).
        if r_base > r_ded + EPS:
            push(r_ded, phi - psi_start)
        for i in range(ppf):
            r = r_start + (r_add - r_start) * i / (ppf - 1)
            push(r, phi - psi(r))
        # Tip land arc.
        push(r_add, phi)
        # Right flank, tip -> root.
        for i in range(ppf):
            r = r_add - (r_add - r_start) * i / (ppf - 1)
            push(r, phi + psi(r))
        if r_base > r_ded + EPS:
            push(r_ded, phi + psi_start)
        # Root arc to the next tooth's left corner.
        next_left = 2.0 * math.pi * (k + 1) / z - psi_start
        a0 = phi + psi_start
        for i in (1, 2):
            push(r_ded, a0 + (next_left - a0) * i / 3.0)
    outline.append(list(outline[0]))  # explicit closure

    warnings: list[str] = []
    if m < 1.0:
        warnings.append("MECH-GEAR-01: module < 1.0 mm is below the 0.4 mm-nozzle FDM red line")
    if z < 12:
        warnings.append("MECH-GEAR-01: z < 12 at 20 deg pressure angle severely undercuts")
    elif z < 17:
        warnings.append("MECH-GEAR-01: 12 <= z < 17 has mild undercut; prefer z >= 17")
    if fw < max(4.0, 3.0 * m):
        warnings.append("MECH-GEAR-03: face width below max(4.0, 3.0 * module)")

    return {
        "kind": "involute_spur_gear",
        "evidence_level": "E2_calc",
        "module_mm": m,
        "teeth": z,
        "pressure_angle_deg": alpha,
        "face_width_mm": fw,
        "backlash_mm": backlash,
        "bore_d_mm": bore,
        "pitch_d_mm": round(2.0 * r_pitch, 5),
        "base_d_mm": round(2.0 * r_base, 5),
        "addendum_d_mm": round(2.0 * r_add, 5),
        "dedendum_d_mm": round(2.0 * r_ded, 5),
        "circular_tooth_thickness_mm": round(math.pi * m / 2.0 - backlash, 5),
        "points_per_flank": ppf,
        "outline_closed": True,
        "outline_ccw": True,
        "outline": outline,
        "outline_point_count": len(outline),
        "root_model": "radial approximation below base circle (no trochoid fillet)",
        "undercut_risk": z < 17,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# 2. Gear pair center distance
# ---------------------------------------------------------------------------


def gear_pair_center_distance_spec(
    module_mm: float,
    z1: int,
    z2: int,
    backlash_clearance_mm: float = 0.25,
    mesh_type: str = "external",
) -> dict[str, Any]:
    """Nominal center distance plus FDM backlash compensation and checks.

    delta_a band per MECH-GEAR-02: [0.10, 0.40] mm recommended,
    < 0.08 mm jam FAIL, > 0.50 mm tooth-skip FAIL.
    """
    m = _require_positive("module_mm", module_mm)
    za, zb = int(z1), int(z2)
    if za != z1 or zb != z2 or za < 4 or zb < 4:
        raise ValueError("z1/z2 must be integers >= 4")
    mesh = str(mesh_type).lower()
    if mesh not in ("external", "internal"):
        raise ValueError("mesh_type must be 'external' or 'internal'")
    if mesh == "internal" and zb <= za:
        raise ValueError("internal mesh requires ring gear z2 > pinion z1")
    try:
        clearance = float(backlash_clearance_mm)
    except (TypeError, ValueError):
        raise ValueError("backlash_clearance_mm must be a finite number")
    if not math.isfinite(clearance):
        raise ValueError("backlash_clearance_mm must be a finite number")

    if mesh == "external":
        a_nom = m * (za + zb) / 2.0
    else:
        a_nom = m * abs(zb - za) / 2.0
    a_actual = a_nom + clearance
    ratio = zb / za
    ratio_mag = max(za, zb) / min(za, zb)

    warnings: list[str] = []
    if m < 1.0:
        warnings.append("MECH-GEAR-01: module < 1.0 mm below FDM red line")
    for label, z in (("z1", za), ("z2", zb)):
        if z < 12:
            warnings.append("MECH-GEAR-01: " + label + " < 12 teeth (severe undercut)")
        elif z < 17:
            warnings.append("MECH-GEAR-01: " + label + " in 12..16 (mild undercut; prefer >= 17)")
    if ratio_mag > 6.0:
        warnings.append("MECH-GEAR-05: single-stage ratio > 6.0; use two stages or a worm")
    if clearance < 0.08:
        warnings.append("MECH-GEAR-02: delta_a < 0.08 mm will jam FDM gears")
    elif clearance < 0.10:
        warnings.append("MECH-GEAR-02: delta_a below the recommended [0.10, 0.40] band")
    elif clearance > 0.50:
        warnings.append("MECH-GEAR-02: delta_a > 0.50 mm risks tooth skipping")
    elif clearance > 0.40:
        warnings.append("MECH-GEAR-02: delta_a above the recommended [0.10, 0.40] band")

    return {
        "kind": "gear_pair_center_distance",
        "evidence_level": "E2_calc",
        "mesh_type": mesh,
        "module_mm": m,
        "z1": za,
        "z2": zb,
        "a_nom_mm": round(a_nom, 5),
        "backlash_clearance_mm": round(clearance, 5),
        "a_actual_mm": round(a_actual, 5),
        "ratio": round(ratio, 5),
        "ratio_magnitude": round(ratio_mag, 5),
        "delta_a_band_mm": [0.10, 0.40],
        "in_recommended_band": 0.10 - EPS <= clearance <= 0.40 + EPS,
        "interference_free": clearance >= 0.08 - EPS,
        "tooth_skip_risk": clearance > 0.50 + EPS,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# 3. Four-bar kinematics
# ---------------------------------------------------------------------------


def four_bar_kinematics_spec(
    ground_mm: float,
    crank_mm: float,
    coupler_mm: float,
    rocker_mm: float,
    angle_min_deg: float,
    angle_max_deg: float,
    steps: int = 36,
) -> dict[str, Any]:
    """Analytic four-bar sweep: closure, rocker range, transmission angles.

    Raises ValueError on malformed input; unreachable poses are reported in
    the returned spec (closure_ok False) instead of raising, so the gate can
    turn them into explicit FAIL findings.
    """
    d = _require_positive("ground_mm", ground_mm)
    a = _require_positive("crank_mm", crank_mm)
    b = _require_positive("coupler_mm", coupler_mm)
    c = _require_positive("rocker_mm", rocker_mm)
    try:
        lo = float(angle_min_deg)
        hi = float(angle_max_deg)
    except (TypeError, ValueError):
        raise ValueError("angle_min_deg/angle_max_deg must be finite numbers")
    if not (math.isfinite(lo) and math.isfinite(hi)) or hi <= lo:
        raise ValueError("angle_max_deg must be > angle_min_deg")
    n = int(steps)
    if n != steps or n < 2:
        raise ValueError("steps must be an integer >= 2")

    samples: list[dict[str, Any]] = []
    unreachable: list[float] = []
    mu_values: list[float] = []
    rocker_angles: list[float] = []
    for i in range(n + 1):
        theta = lo + (hi - lo) * i / n
        sample = _four_bar_sample(d, a, b, c, theta)
        if sample is None:
            unreachable.append(round(theta, 4))
            samples.append({"crank_deg": round(theta, 4), "closure_ok": False})
        else:
            samples.append(sample)
            mu_values.append(sample["transmission_angle_deg"])
            rocker_angles.append(sample["rocker_angle_deg"])

    links = sorted([d, a, b, c])
    grashof = links[0] + links[3] <= links[1] + links[2] + EPS
    full_rotation = grashof and abs(a - links[0]) <= EPS

    min_mu = min(mu_values) if mu_values else None
    max_mu = max(mu_values) if mu_values else None
    warnings: list[str] = []
    if unreachable:
        warnings.append("MECH-SWEEP-03: loop cannot close at " + str(len(unreachable)) + " sampled crank angles")
    if min_mu is not None and min_mu < 25.0:
        warnings.append("MECH-SWEEP-03: min transmission angle < 25 deg (dead-point lock)")
    elif min_mu is not None and min_mu < 30.0:
        warnings.append("MECH-SWEEP-03: min transmission angle below the 30 deg red line")

    return {
        "kind": "four_bar_kinematics",
        "evidence_level": "E2_calc",
        "ground_mm": d,
        "crank_mm": a,
        "coupler_mm": b,
        "rocker_mm": c,
        "crank_range_deg": [lo, hi],
        "steps": n,
        "samples": samples,
        "closure_ok": not unreachable,
        "unreachable_crank_deg": unreachable,
        "rocker_angle_min_deg": min(rocker_angles) if rocker_angles else None,
        "rocker_angle_max_deg": max(rocker_angles) if rocker_angles else None,
        "min_transmission_angle_deg": min_mu,
        "max_transmission_angle_deg": max_mu,
        "transmission_angle_ok": min_mu is not None and min_mu >= 30.0 - EPS,
        "dead_point_risk": min_mu is not None and min_mu < 25.0,
        "grashof_condition": grashof,
        "crank_full_rotation_possible": full_rotation,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# 4. Servo mount pocket
# ---------------------------------------------------------------------------

# Nominal datasheet envelopes (E1_wiki_only). Verify with calipers before
# committing a final print; hobby servos vary by batch.
SERVO_TABLE: dict[str, dict[str, Any]] = {
    "mg90s": {
        "body_l_mm": 22.8, "body_w_mm": 12.2, "body_h_mm": 28.5,
        "tab_span_mm": 32.4, "hole_spacing_mm": 27.6, "mount_hole_d_mm": 2.2,
        "screw": "M2", "spline_teeth": 21, "shaft_offset_from_end_mm": 6.0,
    },
    "mg996r": {
        "body_l_mm": 40.7, "body_w_mm": 19.7, "body_h_mm": 42.9,
        "tab_span_mm": 54.5, "hole_spacing_mm": 49.5, "mount_hole_d_mm": 3.4,
        "screw": "M3", "spline_teeth": 25, "shaft_offset_from_end_mm": 10.0,
    },
    "es08a": {
        "body_l_mm": 23.0, "body_w_mm": 11.5, "body_h_mm": 24.0,
        "tab_span_mm": 32.0, "hole_spacing_mm": 27.0, "mount_hole_d_mm": 2.2,
        "screw": "M2", "spline_teeth": 21, "shaft_offset_from_end_mm": 6.0,
    },
}


def servo_mount_pocket_spec(
    servo_type: str = "mg90s",
    clearance_mm: float = 0.3,
    wall_mm: float = 2.5,
    wire_slot_w_mm: float = 4.5,
    orientation: str = "vertical_z",
) -> dict[str, Any]:
    """Drop-in servo pocket: window, screw-ear holes, shaft axis & wire exit slot.

    Supported orientations:
      - 'vertical_z': standard upright drop-in, output spline points +Z.
      - 'horizontal_x': side-mounted servo, output spline points +X (pocket X holds body_h!).
      - 'horizontal_y': side-mounted servo, output spline points +Y (pocket Y holds body_h!).
    """
    key = str(servo_type).lower()
    if key not in SERVO_TABLE:
        raise ValueError("servo_type must be one of: " + ", ".join(sorted(SERVO_TABLE)))
    ori = str(orientation).strip().lower()
    if ori not in ("vertical_z", "horizontal_x", "horizontal_y"):
        raise ValueError("orientation must be 'vertical_z', 'horizontal_x', or 'horizontal_y'")
    try:
        clearance = float(clearance_mm)
    except (TypeError, ValueError):
        raise ValueError("clearance_mm must be a finite number")
    if not math.isfinite(clearance) or clearance < 0.0 or clearance > 2.0:
        raise ValueError("clearance_mm must be within [0, 2]")
    wall = _require_positive("wall_mm", wall_mm)
    slot_w = _require_positive("wire_slot_w_mm", wire_slot_w_mm)

    t = SERVO_TABLE[key]
    pocket_l = t["body_l_mm"] + 2.0 * clearance
    pocket_w = t["body_w_mm"] + 2.0 * clearance
    pocket_depth = t["body_h_mm"] + clearance
    base = 2.0
    hs = t["hole_spacing_mm"]
    shaft_x = t["body_l_mm"] / 2.0 - t["shaft_offset_from_end_mm"]

    if ori == "vertical_z":
        shaft_axis = [0.0, 0.0, 1.0]
        pocket_xyz = [round(pocket_l, 4), round(pocket_w, 4), round(pocket_depth, 4)]
    elif ori == "horizontal_x":
        shaft_axis = [1.0, 0.0, 0.0]
        pocket_xyz = [round(pocket_depth, 4), round(pocket_l, 4), round(pocket_w, 4)]
    else:
        shaft_axis = [0.0, 1.0, 0.0]
        pocket_xyz = [round(pocket_l, 4), round(pocket_depth, 4), round(pocket_w, 4)]

    spline_protrusion_mm = 4.0 if key in ("mg90s", "es08a") else 6.0

    warnings: list[str] = []
    if wall < 2.0:
        warnings.append("MECH-TORQ-05: mount wall < 2.0 mm fails the FDM mount-ear red line")
    if slot_w < 4.0:
        warnings.append("wire slot narrower than 4.0 mm may chafe a 3-wire servo lead")
    if ori != "vertical_z" and wall >= spline_protrusion_mm - 0.5:
        warnings.append(
            f"MECH-COUPLE-01: side-mounted shaft protrusion (~{spline_protrusion_mm:.1f} mm) is tight against wall={wall:.1f} mm; "
            "recess the servo gearcase flush with the outer wall or use a servo horn recess."
        )

    return {
        "kind": "servo_mount_pocket",
        "evidence_level": "E1_wiki_only",
        "servo_type": key,
        "orientation": ori,
        "shaft_axis": shaft_axis,
        "body_mm": [t["body_l_mm"], t["body_w_mm"], t["body_h_mm"]],
        "clearance_mm": clearance,
        "wall_mm": wall,
        "pocket": {
            "length_mm": round(pocket_l, 4),
            "width_mm": round(pocket_w, 4),
            "depth_mm": round(pocket_depth, 4),
            "xyz_mm": pocket_xyz,
            "corner_radius_mm": 0.6,
        },
        "outer_block_mm": [
            round(pocket_l + 2.0 * wall, 4),
            round(pocket_w + 2.0 * wall, 4),
            round(pocket_depth + base, 4),
        ],
        "base_thickness_mm": base,
        "tab_span_mm": t["tab_span_mm"],
        "screw_holes": [
            {"x_mm": round(-hs / 2.0, 4), "y_mm": 0.0, "d_mm": t["mount_hole_d_mm"]},
            {"x_mm": round(hs / 2.0, 4), "y_mm": 0.0, "d_mm": t["mount_hole_d_mm"]},
        ],
        "screw_size": t["screw"],
        "min_screw_count": 2,
        "shaft_center_mm": [round(shaft_x, 4), 0.0],
        "spline_teeth": t["spline_teeth"],
        "spline_protrusion_mm": spline_protrusion_mm,
        "wire_slot": {
            "width_mm": slot_w,
            "depth_mm": round(wall + 1.5, 4),
            "side": "-x end wall (opposite the output shaft)",
            "edge_fillet_mm": 1.0,
        },
        "gate_hints": {"rule": "MECH-TORQ-05", "wall_ok": wall >= 2.0 - EPS},
        "warnings": warnings,
    }


SERVO_HORN_TABLE: dict[str, dict[str, float]] = {
    "mg90s": {
        "spline_od_mm": 4.9,
        "hub_od_mm": 7.2,
        "arm_length_mm": 14.5,
        "arm_root_w_mm": 5.6,
        "arm_tip_w_mm": 3.8,
        "horn_thickness_mm": 1.8,
        "center_screw_bore_mm": 2.4,
        "pin_hole_d_mm": 1.75,
        "pin_radii_mm_1": 7.0,
        "pin_radii_mm_2": 11.0,
    },
    "es08a": {
        "spline_od_mm": 4.9,
        "hub_od_mm": 7.0,
        "arm_length_mm": 14.0,
        "arm_root_w_mm": 5.4,
        "arm_tip_w_mm": 3.6,
        "horn_thickness_mm": 1.7,
        "center_screw_bore_mm": 2.4,
        "pin_hole_d_mm": 1.75,
        "pin_radii_mm_1": 6.5,
        "pin_radii_mm_2": 10.5,
    },
    "mg996r": {
        "spline_od_mm": 5.9,
        "hub_od_mm": 9.2,
        "arm_length_mm": 20.0,
        "arm_root_w_mm": 7.6,
        "arm_tip_w_mm": 5.2,
        "horn_thickness_mm": 2.4,
        "center_screw_bore_mm": 3.4,
        "pin_hole_d_mm": 2.2,
        "pin_radii_mm_1": 10.0,
        "pin_radii_mm_2": 15.0,
    },
}


def servo_horn_pocket_spec(
    servo_type: str = "mg90s",
    horn_style: str = "single_arm",
    clearance_mm: float = 0.25,
    depth_mm: float | None = None,
) -> dict[str, Any]:
    """Recessed factory servo-horn pocket for FDM gears/arms (replaces slipping round bores).

    Drops the factory plastic horn flush into the gear/arm hub and locks torque with
    the center spline screw + 2 self-tapping pin screws along the horn arm(s).
    """
    key = str(servo_type).lower()
    if key not in SERVO_HORN_TABLE:
        raise ValueError("servo_type must be one of: " + ", ".join(sorted(SERVO_HORN_TABLE)))
    style = str(horn_style).strip().lower()
    if style not in ("single_arm", "double_arm"):
        raise ValueError("horn_style must be 'single_arm' or 'double_arm'")
    clr = float(clearance_mm)
    if not math.isfinite(clr) or clr < 0.0 or clr > 1.0:
        raise ValueError("clearance_mm must be within [0, 1.0]")

    h = SERVO_HORN_TABLE[key]
    pocket_depth = float(depth_mm) if depth_mm is not None else round(h["horn_thickness_mm"] + 0.3, 3)
    if pocket_depth < h["horn_thickness_mm"]:
        raise ValueError("depth_mm must be >= horn_thickness_mm so the horn seats flush")

    pin_holes: list[dict[str, float]] = [
        {"x_mm": round(h["pin_radii_mm_1"], 3), "y_mm": 0.0, "d_mm": h["pin_hole_d_mm"]},
        {"x_mm": round(h["pin_radii_mm_2"], 3), "y_mm": 0.0, "d_mm": h["pin_hole_d_mm"]},
    ]
    if style == "double_arm":
        pin_holes.extend([
            {"x_mm": round(-h["pin_radii_mm_1"], 3), "y_mm": 0.0, "d_mm": h["pin_hole_d_mm"]},
            {"x_mm": round(-h["pin_radii_mm_2"], 3), "y_mm": 0.0, "d_mm": h["pin_hole_d_mm"]},
        ])

    return {
        "kind": "servo_horn_pocket",
        "evidence_level": "E1_wiki_only",
        "servo_type": key,
        "horn_style": style,
        "torque_coupling": "horn_pocket",
        "spline_od_mm": h["spline_od_mm"],
        "pocket_hub_d_mm": round(h["hub_od_mm"] + 2.0 * clr, 3),
        "pocket_arm_length_mm": round(h["arm_length_mm"] + clr, 3),
        "pocket_arm_root_w_mm": round(h["arm_root_w_mm"] + 2.0 * clr, 3),
        "pocket_arm_tip_w_mm": round(h["arm_tip_w_mm"] + 2.0 * clr, 3),
        "pocket_depth_mm": round(pocket_depth, 3),
        "center_screw_clearance_d_mm": h["center_screw_bore_mm"],
        "pin_screw_holes": pin_holes,
        "min_gear_hub_thickness_mm": round(pocket_depth + 2.0, 3),
        "gate_hints": {
            "rule": "MECH-COUPLE-01",
            "torque_coupling": "horn_pocket",
            "note": "Embed the factory servo horn into this recess and lock with center screw + 2 pin screws.",
        },
    }


# ---------------------------------------------------------------------------
# 5. Bearing housing
# ---------------------------------------------------------------------------

BEARING_TABLE: dict[str, dict[str, float]] = {
    "608zz": {"id_mm": 8.0, "od_mm": 22.0, "width_mm": 7.0},
    "mr105zz": {"id_mm": 5.0, "od_mm": 10.0, "width_mm": 4.0},
}


def bearing_housing_spec(
    bearing_type: str = "608zz",
    press_clearance_mm: float = 0.15,
    wall_mm: float = 3.0,
    retention_lip_mm: float = 1.2,
) -> dict[str, Any]:
    """FDM press-fit bearing seat with retention lip (MECH-GEAR-04).

    press_clearance_mm is the diametral interference: bore = OD - press.
    Recommended band [0.05, 0.25] mm; outer-ring wall >= 2.4 mm.
    """
    key = str(bearing_type).lower()
    if key not in BEARING_TABLE:
        raise ValueError("bearing_type must be one of: " + ", ".join(sorted(BEARING_TABLE)))
    try:
        press = float(press_clearance_mm)
    except (TypeError, ValueError):
        raise ValueError("press_clearance_mm must be a finite number")
    if not math.isfinite(press):
        raise ValueError("press_clearance_mm must be a finite number")
    wall = _require_positive("wall_mm", wall_mm)
    lip = _require_positive("retention_lip_mm", retention_lip_mm)

    t = BEARING_TABLE[key]
    bore = t["od_mm"] - press
    lip_bore = t["od_mm"] - 2.0 * lip
    if lip_bore <= t["id_mm"] + 0.4:
        raise ValueError("retention lip would rub the inner ring; reduce retention_lip_mm")
    if bore <= lip_bore:
        raise ValueError("press bore must be larger than the lip bore")

    warnings: list[str] = []
    if press < 0.05 - EPS or press > 0.25 + EPS:
        warnings.append("MECH-GEAR-04: press allowance outside the [0.05, 0.25] mm band")
    if wall < 2.4:
        warnings.append("MECH-GEAR-04: outer-ring wall < 2.4 mm risks splitting the FDM seat")

    return {
        "kind": "bearing_housing",
        "evidence_level": "E2_calc",
        "bearing_type": key,
        "bearing_id_mm": t["id_mm"],
        "bearing_od_mm": t["od_mm"],
        "bearing_width_mm": t["width_mm"],
        "press_clearance_mm": round(press, 4),
        "bore_d_mm": round(bore, 4),
        "seat_depth_mm": t["width_mm"],
        "outer_d_mm": round(t["od_mm"] + 2.0 * wall, 4),
        "wall_mm": wall,
        "retention_lip": {
            "radial_overhang_mm": lip,
            "lip_bore_d_mm": round(lip_bore, 4),
            "lip_thickness_mm": 1.5,
        },
        "insertion": "press from the lip-opposite face; chamfer 0.4 mm at the open bore mouth",
        "gate_hints": {
            "rule": "MECH-GEAR-04",
            "wall_ok": wall >= 2.4 - EPS,
            "press_in_band": 0.05 - EPS <= press <= 0.25 + EPS,
        },
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# 6. Rack and pinion
# ---------------------------------------------------------------------------


def rack_and_pinion_spec(
    module_mm: float,
    pinion_teeth: int = 16,
    rack_teeth: int = 18,
    pressure_angle_deg: float = 20.0,
    face_width_mm: float = 8.0,
    backing_height_mm: float = 6.0,
    backlash_mm: float = 0.20,
    end_margin_teeth: int = 2,
) -> dict[str, Any]:
    """20-deg standard trapezoidal linear rack + mating pinion spec.

    Pitch p = pi * m, addendum ha = m, dedendum hf = 1.25 * m.
    Center distance increase delta_a = backlash / (2 * tan(alpha)).
    Returns a closed CCW 2D side profile (x along travel, y upward from base)
    plus travel range and FDM warnings.
    """
    m = _require_positive("module_mm", module_mm)
    zp = int(pinion_teeth)
    zr = int(rack_teeth)
    if zp != pinion_teeth or zp < 4:
        raise ValueError("pinion_teeth must be an integer >= 4")
    if zr != rack_teeth or zr < 4:
        raise ValueError("rack_teeth must be an integer >= 4")
    alpha = _require_positive("pressure_angle_deg", pressure_angle_deg)
    if not 10.0 <= alpha <= 35.0:
        raise ValueError("pressure_angle_deg must be within [10, 35]")
    fw = _require_positive("face_width_mm", face_width_mm)
    backing = _require_positive("backing_height_mm", backing_height_mm)
    margin = int(end_margin_teeth)
    if margin != end_margin_teeth or margin < 0:
        raise ValueError("end_margin_teeth must be an integer >= 0")
    try:
        jt = float(backlash_mm)
    except (TypeError, ValueError):
        raise ValueError("backlash_mm must be a finite number")
    if not math.isfinite(jt) or jt < 0.0:
        raise ValueError("backlash_mm must be >= 0")

    alpha_rad = math.radians(alpha)
    tan_a = math.tan(alpha_rad)
    pitch = math.pi * m
    ha = m
    hf = 1.25 * m
    delta_a = jt / (2.0 * tan_a) if tan_a > EPS else 0.0
    total_height = backing + hf + ha
    length = zr * pitch

    y_root = backing
    y_pitch = backing + hf
    y_tip = backing + hf + ha
    dx_pitch_half = (pitch / 4.0) - (jt / 4.0)
    dx_tip_half = dx_pitch_half - ha * tan_a
    dx_root_half = dx_pitch_half + hf * tan_a
    if dx_tip_half <= 0.05:
        raise ValueError("rack tooth tip becomes pointed; reduce pressure_angle_deg or backlash_mm")

    profile: list[list[float]] = [[0.0, 0.0], [round(length, 5), 0.0], [round(length, 5), round(y_root, 5)]]
    for k in range(zr - 1, -1, -1):
        xc = (k + 0.5) * pitch
        x_rr = min(length, xc + dx_root_half)
        x_tr = xc + dx_tip_half
        x_tl = xc - dx_tip_half
        x_rl = max(0.0, xc - dx_root_half)
        for px, py in ((x_rr, y_root), (x_tr, y_tip), (x_tl, y_tip), (x_rl, y_root)):
            pt = [round(px, 5), round(py, 5)]
            if profile[-1] != pt:
                profile.append(pt)
    if profile[-1] != [0.0, round(y_root, 5)]:
        profile.append([0.0, round(y_root, 5)])
    profile.append([0.0, 0.0])

    usable_teeth = max(0, zr - 2 * margin)
    usable_travel = usable_teeth * pitch
    pinion_pitch_d = m * zp
    nominal_center_h = y_pitch + pinion_pitch_d / 2.0
    actual_center_h = nominal_center_h + delta_a

    warnings: list[str] = []
    if m < 1.0:
        warnings.append("MECH-GEAR-01: module < 1.0 mm is below the 0.4 mm-nozzle FDM red line")
    if zp < 12:
        warnings.append("MECH-GEAR-01: pinion z < 12 severely undercuts")
    elif zp < 17:
        warnings.append("MECH-GEAR-01: pinion 12 <= z < 17 has mild undercut; prefer z >= 17")
    if fw < max(4.0, 3.0 * m):
        warnings.append("MECH-GEAR-03: face width below max(4.0, 3.0 * module)")
    if backing < max(3.0, 2.0 * m):
        warnings.append("rack backing height below max(3.0, 2.0 * module) may warp or flex")
    if margin < 2:
        warnings.append("end_margin_teeth < 2 risks running the pinion off the rack end")

    return {
        "kind": "rack_and_pinion",
        "evidence_level": "E2_calc",
        "module_mm": m,
        "pinion_teeth": zp,
        "rack_teeth": zr,
        "pressure_angle_deg": alpha,
        "face_width_mm": fw,
        "backing_height_mm": backing,
        "backlash_mm": round(jt, 5),
        "pitch_mm": round(pitch, 5),
        "addendum_mm": round(ha, 5),
        "dedendum_mm": round(hf, 5),
        "rack_length_mm": round(length, 5),
        "rack_total_height_mm": round(total_height, 5),
        "pinion_pitch_d_mm": round(pinion_pitch_d, 5),
        "center_distance_offset_mm": round(delta_a, 5),
        "pinion_center_y_nominal_mm": round(nominal_center_h, 5),
        "pinion_center_y_actual_mm": round(actual_center_h, 5),
        "end_margin_teeth": margin,
        "usable_travel_mm": round(usable_travel, 5),
        "profile_2d": profile,
        "profile_point_count": len(profile),
        "profile_closed": True,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# 7. Planetary gearset
# ---------------------------------------------------------------------------


def planetary_gearset_spec(
    module_mm: float,
    z_sun: int,
    z_planet: int,
    num_planets: int = 3,
    backlash_clearance_mm: float = 0.20,
    face_width_mm: float = 8.0,
) -> dict[str, Any]:
    """Planetary gearset sizing + 3 classic assembly conditions (SDP/SI, KHK).

    Checks:
      1. Concentricity: z_ring = z_sun + 2 * z_planet
      2. Equal spacing: (z_sun + z_ring) % num_planets == 0
      3. Adjacency clearance: 2 * a_sp * sin(pi / N_p) - d_a_planet >= 0.8 mm
    Fixed-ring transmission ratio (sun input, carrier output): 1 + z_ring / z_sun.
    """
    m = _require_positive("module_mm", module_mm)
    zs = int(z_sun)
    zp = int(z_planet)
    np_ = int(num_planets)
    if zs != z_sun or zs < 6:
        raise ValueError("z_sun must be an integer >= 6")
    if zp != z_planet or zp < 6:
        raise ValueError("z_planet must be an integer >= 6")
    if np_ != num_planets or np_ < 2:
        raise ValueError("num_planets must be an integer >= 2")
    fw = _require_positive("face_width_mm", face_width_mm)
    try:
        clearance = float(backlash_clearance_mm)
    except (TypeError, ValueError):
        raise ValueError("backlash_clearance_mm must be a finite number")
    if not math.isfinite(clearance) or clearance < 0.0:
        raise ValueError("backlash_clearance_mm must be >= 0")

    zr = zs + 2 * zp
    concentric_ok = zr == zs + 2 * zp
    equal_spacing_ok = ((zs + zr) % np_) == 0

    a_sp_nom = m * (zs + zp) / 2.0
    a_sp_actual = a_sp_nom + clearance
    d_a_planet = m * (zp + 2.0)
    planet_chord = 2.0 * a_sp_actual * math.sin(math.pi / np_)
    adjacency_clearance = planet_chord - d_a_planet
    adjacency_ok = adjacency_clearance >= 0.8 - EPS

    ratio_ring_fixed = 1.0 + zr / zs
    ratio_carrier_fixed = -zr / zs
    ratio_sun_fixed = 1.0 + zs / zr

    planet_angles_deg = [round(360.0 * i / np_, 4) for i in range(np_)]
    planet_centers_mm = [
        [round(a_sp_actual * math.cos(math.radians(a)), 4), round(a_sp_actual * math.sin(math.radians(a)), 4)]
        for a in planet_angles_deg
    ]

    warnings: list[str] = []
    if m < 1.0:
        warnings.append("MECH-GEAR-01: module < 1.0 mm is below the 0.4 mm-nozzle FDM red line")
    if not equal_spacing_ok:
        warnings.append(
            f"assembly condition 2 FAIL: (z_sun + z_ring) = {zs + zr} is not divisible by num_planets = {np_}"
        )
    if not adjacency_ok:
        warnings.append(
            f"assembly condition 3 FAIL: planet tip clearance {adjacency_clearance:.2f} mm < 0.80 mm"
        )
    if zs < 12 or zp < 12:
        warnings.append("MECH-GEAR-01: sun or planet z < 12 severely undercuts")
    if fw < max(4.0, 3.0 * m):
        warnings.append("MECH-GEAR-03: face width below max(4.0, 3.0 * module)")

    return {
        "kind": "planetary_gearset",
        "evidence_level": "E2_calc",
        "module_mm": m,
        "z_sun": zs,
        "z_planet": zp,
        "z_ring": zr,
        "num_planets": np_,
        "face_width_mm": fw,
        "backlash_clearance_mm": round(clearance, 5),
        "pitch_d_sun_mm": round(m * zs, 5),
        "pitch_d_planet_mm": round(m * zp, 5),
        "pitch_d_ring_mm": round(m * zr, 5),
        "carrier_radius_nominal_mm": round(a_sp_nom, 5),
        "carrier_radius_actual_mm": round(a_sp_actual, 5),
        "planet_tip_d_mm": round(d_a_planet, 5),
        "planet_adjacency_clearance_mm": round(adjacency_clearance, 5),
        "assembly_conditions": {
            "concentric_ok": concentric_ok,
            "equal_spacing_ok": equal_spacing_ok,
            "adjacency_ok": adjacency_ok,
            "all_ok": concentric_ok and equal_spacing_ok and adjacency_ok,
        },
        "ratios": {
            "ring_fixed_sun_in_carrier_out": round(ratio_ring_fixed, 5),
            "carrier_fixed_sun_in_ring_out": round(ratio_carrier_fixed, 5),
            "sun_fixed_ring_in_carrier_out": round(ratio_sun_fixed, 5),
        },
        "planet_angles_deg": planet_angles_deg,
        "planet_centers_mm": planet_centers_mm,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# 8. Disk cam
# ---------------------------------------------------------------------------


def disk_cam_spec(
    base_radius_mm: float = 16.0,
    lift_mm: float = 8.0,
    rise_deg: float = 120.0,
    dwell_high_deg: float = 60.0,
    return_deg: float = 120.0,
    profile: str = "cycloidal",
    thickness_mm: float = 6.0,
    bore_d_mm: float = 5.0,
    steps: int = 120,
) -> dict[str, Any]:
    """Closed CCW 2D disk cam outline (translating roller/flat follower).

    Supported profiles: 'harmonic' (simple harmonic) and 'cycloidal' (zero
    acceleration at endpoints). Checks max pressure angle <= 30 deg
    (jam risk > 35 deg).
    """
    rb = _require_positive("base_radius_mm", base_radius_mm)
    h = _require_positive("lift_mm", lift_mm)
    beta_rise = _require_positive("rise_deg", rise_deg)
    beta_dwell_hi = float(dwell_high_deg)
    beta_ret = _require_positive("return_deg", return_deg)
    if not math.isfinite(beta_dwell_hi) or beta_dwell_hi < 0.0:
        raise ValueError("dwell_high_deg must be >= 0")
    beta_dwell_lo = 360.0 - (beta_rise + beta_dwell_hi + beta_ret)
    if beta_dwell_lo < -EPS:
        raise ValueError("rise_deg + dwell_high_deg + return_deg must be <= 360")
    beta_dwell_lo = max(0.0, beta_dwell_lo)
    prof = str(profile).lower()
    if prof not in ("harmonic", "cycloidal"):
        raise ValueError("profile must be 'harmonic' or 'cycloidal'")
    thick = _require_positive("thickness_mm", thickness_mm)
    bore = _require_positive("bore_d_mm", bore_d_mm)
    if bore >= 2.0 * rb - 2.0:
        raise ValueError("bore_d_mm leaves less than 1.0 mm wall around base_radius_mm")
    n = int(steps)
    if n != steps or n < 36:
        raise ValueError("steps must be an integer >= 36")

    def _motion(u: float) -> tuple[float, float]:
        if prof == "harmonic":
            s = 0.5 * (1.0 - math.cos(math.pi * u))
            ds = 0.5 * math.pi * math.sin(math.pi * u)
            return s, ds
        s = u - math.sin(2.0 * math.pi * u) / (2.0 * math.pi)
        ds = 1.0 - math.cos(2.0 * math.pi * u)
        return s, ds

    t1 = beta_rise
    t2 = t1 + beta_dwell_hi
    t3 = t2 + beta_ret
    outline: list[list[float]] = []
    max_pa = 0.0
    max_r = rb

    for i in range(n):
        ang_deg = 360.0 * i / n
        if ang_deg < t1:
            u = ang_deg / beta_rise
            s_norm, ds_du = _motion(u)
            s = h * s_norm
            ds_dtheta = h * ds_du / math.radians(beta_rise)
        elif ang_deg < t2:
            s = h
            ds_dtheta = 0.0
        elif ang_deg < t3:
            u = (ang_deg - t2) / beta_ret
            s_norm, ds_du = _motion(u)
            s = h * (1.0 - s_norm)
            ds_dtheta = -h * ds_du / math.radians(beta_ret)
        else:
            s = 0.0
            ds_dtheta = 0.0
        r = rb + s
        max_r = max(max_r, r)
        pa_deg = math.degrees(math.atan2(abs(ds_dtheta), r))
        if pa_deg > max_pa:
            max_pa = pa_deg
        rad = math.radians(ang_deg)
        outline.append([round(r * math.cos(rad), 5), round(r * math.sin(rad), 5)])
    outline.append(list(outline[0]))

    warnings: list[str] = []
    if max_pa > 35.0:
        warnings.append(f"max pressure angle {max_pa:.1f} deg > 35 deg (follower jam risk)")
    elif max_pa > 30.0:
        warnings.append(f"max pressure angle {max_pa:.1f} deg > 30 deg (increase base_radius_mm or rise_deg)")

    return {
        "kind": "disk_cam",
        "evidence_level": "E2_calc",
        "profile": prof,
        "base_radius_mm": rb,
        "lift_mm": h,
        "max_radius_mm": round(max_r, 5),
        "rise_deg": beta_rise,
        "dwell_high_deg": beta_dwell_hi,
        "return_deg": beta_ret,
        "dwell_low_deg": round(beta_dwell_lo, 4),
        "thickness_mm": thick,
        "bore_d_mm": bore,
        "max_pressure_angle_deg": round(max_pa, 4),
        "pressure_angle_ok": max_pa <= 30.0 + EPS,
        "outline_closed": True,
        "outline_ccw": True,
        "outline": outline,
        "outline_point_count": len(outline),
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# 9. GT2 (2GT) timing pulley
# ---------------------------------------------------------------------------


def gt2_pulley_spec(
    teeth: int = 20,
    belt_width_mm: float = 6.0,
    bore_d_mm: float = 5.0,
    flange_thickness_mm: float = 1.6,
    flange_radial_margin_mm: float = 2.0,
    segments_per_tooth: int = 4,
) -> dict[str, Any]:
    """2GT (GT2, 2.0 mm pitch) timing pulley dimensions and toothed 2D outline.

    Standard GT2 constants:
      pitch P = 2.0 mm, pitch-line offset U = 0.254 mm, tooth depth = 0.75 mm.
      D_p = P * Z / pi, D_o = D_p - 2 * U, groove width = belt_width + 0.8 mm.
    """
    z = int(teeth)
    if z != teeth or z < 10:
        raise ValueError("teeth must be an integer >= 10")
    bw = _require_positive("belt_width_mm", belt_width_mm)
    bore = _require_positive("bore_d_mm", bore_d_mm)
    flange_t = _require_positive("flange_thickness_mm", flange_thickness_mm)
    flange_m = _require_positive("flange_radial_margin_mm", flange_radial_margin_mm)
    spt = int(segments_per_tooth)
    if spt != segments_per_tooth or spt < 2:
        raise ValueError("segments_per_tooth must be an integer >= 2")

    pitch = 2.0
    u_offset = 0.254
    tooth_depth = 0.75
    d_pitch = pitch * z / math.pi
    d_outer = d_pitch - 2.0 * u_offset
    d_root = d_outer - 2.0 * tooth_depth
    d_flange = d_outer + 2.0 * flange_m
    groove_w = bw + 0.8
    total_w = groove_w + 2.0 * flange_t
    if bore >= d_root - 1.6:
        raise ValueError("bore_d_mm leaves less than 0.8 mm wall under pulley root circle")

    r_out = d_outer / 2.0
    n_pts = z * spt
    outline: list[list[float]] = []
    for i in range(n_pts):
        ang = 2.0 * math.pi * i / n_pts
        phase = (i % spt) / float(spt)
        groove = 0.5 * (1.0 - math.cos(2.0 * math.pi * phase))
        r = r_out - tooth_depth * groove
        outline.append([round(r * math.cos(ang), 5), round(r * math.sin(ang), 5)])
    outline.append(list(outline[0]))

    warnings: list[str] = []
    if z < 20:
        warnings.append("FDM GT2 pulley with z < 20 loses rounded tooth resolution; prefer z >= 20 or metal COTS")

    return {
        "kind": "gt2_pulley",
        "evidence_level": "E2_calc",
        "pitch_mm": pitch,
        "teeth": z,
        "belt_width_mm": bw,
        "groove_width_mm": round(groove_w, 4),
        "flange_thickness_mm": flange_t,
        "total_width_mm": round(total_w, 4),
        "pitch_line_offset_u_mm": u_offset,
        "tooth_depth_mm": tooth_depth,
        "pitch_d_mm": round(d_pitch, 4),
        "outer_d_mm": round(d_outer, 4),
        "root_d_mm": round(d_root, 4),
        "flange_d_mm": round(d_flange, 4),
        "bore_d_mm": bore,
        "outline_closed": True,
        "outline_ccw": True,
        "outline": outline,
        "outline_point_count": len(outline),
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# 10. Watertight STL helpers & 30-min FDM tolerance coupon
# ---------------------------------------------------------------------------


def verify_watertight_edges(
    tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]],
) -> dict[str, Any]:
    """Check half-edge manifoldness & open edges on a triangle soup (pure stdlib)."""
    from collections import defaultdict

    def q(pt: tuple[float, float, float]) -> tuple[int, int, int]:
        return (round(pt[0] * 10000), round(pt[1] * 10000), round(pt[2] * 10000))

    undirected: dict[tuple[tuple[int, int, int], tuple[int, int, int]], int] = defaultdict(int)
    directed: dict[tuple[tuple[int, int, int], tuple[int, int, int]], int] = defaultdict(int)
    for v0, v1, v2 in tris:
        a, b, c = q(v0), q(v1), q(v2)
        if a == b or b == c or c == a:
            continue
        for u, v in ((a, b), (b, c), (c, a)):
            directed[(u, v)] += 1
            key = (u, v) if u < v else (v, u)
            undirected[key] += 1

    open_edges = sum(1 for c in undirected.values() if c == 1)
    non_manifold_edges = sum(1 for c in undirected.values() if c > 2)
    winding_mismatches = sum(1 for c in directed.values() if c > 1)
    return {
        "triangles": len(tris),
        "open_edges": open_edges,
        "non_manifold_edges": non_manifold_edges,
        "winding_mismatches": winding_mismatches,
        "watertight": open_edges == 0 and non_manifold_edges == 0 and winding_mismatches == 0,
    }


def _dedupe_closed_outline(outline_2d: list[list[float]]) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for p in outline_2d:
        pt = (float(p[0]), float(p[1]))
        if not pts or math.hypot(pt[0] - pts[-1][0], pt[1] - pts[-1][1]) > 1e-6:
            pts.append(pt)
    if len(pts) > 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 1e-6:
        pts.pop()
    if len(pts) < 3:
        raise ValueError("outline_2d must contain at least 3 distinct points")
    return pts


def _scale_ring(pts: list[tuple[float, float]], inset_mm: float) -> list[tuple[float, float]]:
    if inset_mm <= 1e-9:
        return list(pts)
    out: list[tuple[float, float]] = []
    for x, y in pts:
        r = math.hypot(x, y)
        if r <= inset_mm + 0.05:
            raise ValueError("bottom_chamfer_mm exceeds local outline radius")
        s = (r - inset_mm) / r
        out.append((x * s, y * s))
    return out


def extrude_star_outline_to_stl(
    outline_2d: list[list[float]],
    height_mm: float,
    bore_d_mm: float = 0.0,
    bottom_chamfer_mm: float = 0.4,
    out_path: str | Any | None = None,
) -> dict[str, Any]:
    """Extrude a closed CCW star-shaped 2D outline (gear, cam, pulley) to watertight STL.

    Applies MECH-GEAR-06 bottom elephant's-foot chamfer (default 0.4 mm x 45 deg).
    """
    from pathlib import Path
    from fab_cad.primitives import write_binary_stl

    h = _require_positive("height_mm", height_mm)
    ch = float(bottom_chamfer_mm)
    if ch < 0.0 or ch >= h * 0.45:
        raise ValueError("bottom_chamfer_mm must be within [0, 0.45 * height_mm)")
    outer_pts = _dedupe_closed_outline(outline_2d)
    n = len(outer_pts)
    bore_r = float(bore_d_mm) / 2.0

    z_levels: list[tuple[float, list[tuple[float, float]], list[tuple[float, float]] | None]] = []
    if bore_r > 0.0:
        inner_top: list[tuple[float, float]] = []
        for x, y in outer_pts:
            ang = math.atan2(y, x)
            inner_top.append((bore_r * math.cos(ang), bore_r * math.sin(ang)))
        if ch > 1e-6:
            outer_bot = _scale_ring(outer_pts, ch)
            inner_bot = [(x * (bore_r + ch) / bore_r, y * (bore_r + ch) / bore_r) for x, y in inner_top]
            z_levels.append((0.0, outer_bot, inner_bot))
            z_levels.append((ch, outer_pts, inner_top))
        else:
            z_levels.append((0.0, outer_pts, inner_top))
        z_levels.append((h, outer_pts, inner_top))
    else:
        if ch > 1e-6:
            z_levels.append((0.0, _scale_ring(outer_pts, ch), None))
            z_levels.append((ch, outer_pts, None))
        else:
            z_levels.append((0.0, outer_pts, None))
        z_levels.append((h, outer_pts, None))

    tris = []
    for k in range(len(z_levels) - 1):
        z0, ob0, ib0 = z_levels[k]
        z1, ob1, ib1 = z_levels[k + 1]
        for i in range(n):
            j = (i + 1) % n
            p00 = (ob0[i][0], ob0[i][1], z0)
            p10 = (ob0[j][0], ob0[j][1], z0)
            p11 = (ob1[j][0], ob1[j][1], z1)
            p01 = (ob1[i][0], ob1[i][1], z1)
            tris.append((p00, p10, p11))
            tris.append((p00, p11, p01))
            if ib0 is not None and ib1 is not None:
                q00 = (ib0[i][0], ib0[i][1], z0)
                q10 = (ib0[j][0], ib0[j][1], z0)
                q11 = (ib1[j][0], ib1[j][1], z1)
                q01 = (ib1[i][0], ib1[i][1], z1)
                tris.append((q10, q00, q01))
                tris.append((q10, q01, q11))

    zb, ob_b, ib_b = z_levels[0]
    zt, ob_t, ib_t = z_levels[-1]
    if ib_b is not None and ib_t is not None:
        for i in range(n):
            j = (i + 1) % n
            tris.append(((ob_b[j][0], ob_b[j][1], zb), (ob_b[i][0], ob_b[i][1], zb), (ib_b[i][0], ib_b[i][1], zb)))
            tris.append(((ob_b[j][0], ob_b[j][1], zb), (ib_b[i][0], ib_b[i][1], zb), (ib_b[j][0], ib_b[j][1], zb)))
            tris.append(((ob_t[i][0], ob_t[i][1], zt), (ob_t[j][0], ob_t[j][1], zt), (ib_t[j][0], ib_t[j][1], zt)))
            tris.append(((ob_t[i][0], ob_t[i][1], zt), (ib_t[j][0], ib_t[j][1], zt), (ib_t[i][0], ib_t[i][1], zt)))
    else:
        cb = (0.0, 0.0, zb)
        ct = (0.0, 0.0, zt)
        for i in range(n):
            j = (i + 1) % n
            tris.append((cb, (ob_b[j][0], ob_b[j][1], zb), (ob_b[i][0], ob_b[i][1], zb)))
            tris.append((ct, (ob_t[i][0], ob_t[i][1], zt), (ob_t[j][0], ob_t[j][1], zt)))

    check = verify_watertight_edges(tris)
    result: dict[str, Any] = {
        "kind": "extruded_star_mesh",
        "height_mm": h,
        "bore_d_mm": float(bore_d_mm),
        "bottom_chamfer_mm": ch,
        "watertight_check": check,
    }
    if out_path is not None:
        p = write_binary_stl(Path(out_path), tris, header="fab_cad.mech_primitives star STL")
        result["stl_path"] = str(p)
    result["tris"] = tris
    return result


def rack_to_watertight_stl(
    rack_spec: dict[str, Any],
    out_path: str | Any | None = None,
) -> dict[str, Any]:
    """Convert a rack_and_pinion_spec dict into a watertight binary STL (pure stdlib).

    Uses X-monotone vertical slice extrusion along the rack length to avoid
    T-junctions and third-party ear-clipping dependencies.
    """
    from pathlib import Path
    from fab_cad.primitives import make_box, write_binary_stl

    m = float(rack_spec["module_mm"])
    zr = int(rack_spec["rack_teeth"])
    fw = float(rack_spec["face_width_mm"])
    backing = float(rack_spec["backing_height_mm"])
    length = float(rack_spec["rack_length_mm"])

    prof = _dedupe_closed_outline(rack_spec["profile_2d"])
    upper_pts = [(x, y) for (x, y) in prof if y > 1e-6]
    upper_pts.sort(key=lambda p: (p[0], -p[1]))
    stations: list[tuple[float, float]] = []
    for x, z_top in upper_pts:
        if not stations or abs(x - stations[-1][0]) > 1e-6:
            stations.append((x, z_top))
        else:
            stations[-1] = (stations[-1][0], max(stations[-1][1], z_top))

    if len(stations) < 2:
        tris = make_box(length / 2.0, fw / 2.0, 0.0, length, fw, backing)
    else:
        y0, y1 = -fw / 2.0, fw / 2.0
        tris = []
        for i in range(len(stations) - 1):
            x0, zt0 = stations[i]
            x1, zt1 = stations[i + 1]
            # Front (-Y)
            tris.append(((x0, y0, 0.0), (x1, y0, 0.0), (x1, y0, zt1)))
            tris.append(((x0, y0, 0.0), (x1, y0, zt1), (x0, y0, zt0)))
            # Back (+Y)
            tris.append(((x1, y1, 0.0), (x0, y1, 0.0), (x0, y1, zt0)))
            tris.append(((x1, y1, 0.0), (x0, y1, zt0), (x1, y1, zt1)))
            # Top slope
            tris.append(((x0, y0, zt0), (x1, y0, zt1), (x1, y1, zt1)))
            tris.append(((x0, y0, zt0), (x1, y1, zt1), (x0, y1, zt0)))
            # Bottom (-Z)
            tris.append(((x0, y1, 0.0), (x1, y1, 0.0), (x1, y0, 0.0)))
            tris.append(((x0, y1, 0.0), (x1, y0, 0.0), (x0, y0, 0.0)))
        xl, ztl = stations[0]
        tris.append(((xl, y1, 0.0), (xl, y0, 0.0), (xl, y0, ztl)))
        tris.append(((xl, y1, 0.0), (xl, y0, ztl), (xl, y1, ztl)))
        xr, ztr = stations[-1]
        tris.append(((xr, y0, 0.0), (xr, y1, 0.0), (xr, y1, ztr)))
        tris.append(((xr, y0, 0.0), (xr, y1, ztr), (xr, y0, ztr)))

    check = verify_watertight_edges(tris)
    result: dict[str, Any] = {
        "kind": "rack_mesh",
        "module_mm": m,
        "rack_teeth": zr,
        "length_mm": length,
        "face_width_mm": fw,
        "watertight_check": check,
    }
    if out_path is not None:
        p = write_binary_stl(Path(out_path), tris, header="fab_cad.mech_primitives rack STL")
        result["stl_path"] = str(p)
    result["tris"] = tris
    return result


def generate_mech_test_coupon_spec(
    *,
    module_mm: float = 1.5,
    pinion_teeth: int = 14,
    backlash_mm: float = 0.20,
    face_width_mm: float = 6.0,
    bore_d_mm: float = 5.2,
    rack_spec: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """1:1 ~30-min FDM tolerance coupon covering shaft bores, 608ZZ/MR105ZZ seats, and project-matched gear/rack."""
    m = _require_positive("module_mm", module_mm)
    z = int(pinion_teeth)
    if z != pinion_teeth or z < 4:
        raise ValueError("pinion_teeth must be an integer >= 4")
    fw = _require_positive("face_width_mm", face_width_mm)
    bore = _require_positive("bore_d_mm", bore_d_mm)
    bl = float(backlash_mm)
    if not math.isfinite(bl) or bl < 0.0:
        raise ValueError("backlash_mm must be >= 0")

    features: dict[str, Any] = {
        "d5_shaft_bores_mm": [5.1, 5.2, 5.3, 5.4],
        "m3_clearance_bores_mm": [3.2, 3.3, 3.4],
        "bearing_608zz_seat_d_mm": 21.85,
        "bearing_mr105zz_seat_d_mm": 9.85,
        "gear_pair_module_mm": m,
        "gear_pair_z": [z, z],
        "gear_pair_backlash_mm": bl,
        "gear_pair_face_width_mm": fw,
        "gear_pair_bore_d_mm": bore,
        "bottom_chamfer_mm": 0.40,
    }
    caliper_fields = [
        "actual_608zz_fit",
        "actual_mr105zz_fit",
        "best_d5_bore_mm",
        "gear_mesh_feel",
        "filament_material",
        "printer_nozzle_mm",
    ]
    if rack_spec is not None:
        features["rack_coupon"] = {
            "module_mm": float(rack_spec["module_mm"]),
            "rack_teeth": int(rack_spec["rack_teeth"]),
            "face_width_mm": float(rack_spec["face_width_mm"]),
            "backlash_mm": float(rack_spec.get("backlash_mm", bl)),
        }
        caliper_fields.append("rack_mesh_feel")

    return {
        "kind": "mech_tolerance_coupon",
        "evidence_level": "E2_calc",
        "target_print_time_min": 30,
        "plate_mm": [96.0, 44.0, 5.0],
        "features": features,
        "caliper_record_fields": caliper_fields,
    }


def generate_mech_test_coupon_stl(
    out_dir: str | Any,
    *,
    module_mm: float = 1.5,
    pinion_teeth: int = 14,
    backlash_mm: float = 0.20,
    face_width_mm: float = 6.0,
    bore_d_mm: float = 5.2,
    rack_spec: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate watertight 1:1 FDM tolerance coupon STLs into `out_dir`."""
    from pathlib import Path
    from fab_cad.primitives import make_square_flange_with_round_hole, translate, write_binary_stl

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    spec = generate_mech_test_coupon_spec(
        module_mm=module_mm,
        pinion_teeth=pinion_teeth,
        backlash_mm=backlash_mm,
        face_width_mm=face_width_mm,
        bore_d_mm=bore_d_mm,
        rack_spec=rack_spec,
    )
    m = spec["features"]["gear_pair_module_mm"]
    z = spec["features"]["gear_pair_z"][0]
    bl = spec["features"]["gear_pair_backlash_mm"]
    fw = spec["features"]["gear_pair_face_width_mm"]
    bore = spec["features"]["gear_pair_bore_d_mm"]

    tris = []
    for idx, d in enumerate(spec["features"]["d5_shaft_bores_mm"]):
        cx = 8.0 + idx * 18.0
        tris.extend(make_square_flange_with_round_hole(cx, 11.0, 0.0, 16.0, 22.0, 5.0, d / 2.0, segments=36))
    tris.extend(make_square_flange_with_round_hole(87.0, 15.0, 0.0, 30.0, 30.0, 7.0, 21.85 / 2.0, segments=48))
    tris.extend(make_square_flange_with_round_hole(9.0, 35.0, 0.0, 18.0, 18.0, 4.5, 9.85 / 2.0, segments=40))

    plate_path = out / "mech_tolerance_coupon_plate.stl"
    write_binary_stl(plate_path, tris, header="mech tolerance coupon plate")
    plate_check = verify_watertight_edges(tris)

    m_tag = f"{m:g}".replace(".", "p")
    gear = involute_spur_gear_spec(module_mm=m, teeth=z, face_width_mm=fw, backlash_mm=bl, bore_d_mm=bore)
    gear_res = extrude_star_outline_to_stl(
        gear["outline"],
        height_mm=fw,
        bore_d_mm=bore,
        bottom_chamfer_mm=0.40,
        out_path=out / f"mech_tolerance_coupon_gear_m{m_tag}_z{z}.stl",
    )
    pair_dx = m * z + max(0.25, bl)
    pair_tris = gear_res["tris"] + translate(gear_res["tris"], dx=pair_dx, dy=0.0, dz=0.0)
    pair_path = out / "mech_tolerance_coupon_gear_pair.stl"
    write_binary_stl(pair_path, pair_tris, header="mech tolerance coupon gear pair")

    files: dict[str, str] = {
        "coupon_plate_stl": str(plate_path),
        "gear_single_stl": gear_res["stl_path"],
        "gear_pair_stl": str(pair_path),
    }
    checks: dict[str, Any] = {
        "coupon_plate": plate_check,
        "gear_single": gear_res["watertight_check"],
        "gear_pair": verify_watertight_edges(pair_tris),
    }
    if rack_spec is not None:
        rm_tag = f"{float(rack_spec['module_mm']):g}".replace(".", "p")
        rz = int(rack_spec["rack_teeth"])
        rack_res = rack_to_watertight_stl(
            rack_spec,
            out_path=out / f"mech_tolerance_coupon_rack_m{rm_tag}_z{rz}.stl",
        )
        files["rack_stl"] = rack_res["stl_path"]
        checks["rack"] = rack_res["watertight_check"]

    return {
        "spec": spec,
        "files": files,
        "watertight_checks": checks,
    }


# ============================================================================
# 11. 28BYJ-48 Double-D Shaft Bore & 608ZZ PETG/PLA Bearing Seat Primitives
#     (LSN-0039: test24 DoseDial 6 post-mortem)
# ============================================================================

def stepper_28byj48_double_d_bore_spec(
    *,
    clearance_mm: float = 0.25,
    hub_od_mm: float = 11.0,
    bore_length_mm: float = 7.0,
    set_screw_pilot_d_mm: float = 2.5,
) -> dict[str, Any]:
    """Return parametric Double-D bore geometry for a 28BYJ-48 5V stepper shaft.

    A real 28BYJ-48 output shaft is Ø5.0 mm with TWO symmetric parallel flats
    spaced 3.0 mm across flats (±1.50 mm from center). Modeling a single-D flat
    at y≈2.15 mm leaves a 0.65 mm radial gap and slips under load (LSN-0039).
    """
    if clearance_mm < 0.10 or clearance_mm > 0.50:
        raise ValueError(f"clearance_mm={clearance_mm} out of safe FDM range [0.10, 0.50]")
    shaft_od_mm = 5.0
    shaft_across_flats_mm = 3.0
    bore_od_mm = round(shaft_od_mm + clearance_mm, 3)
    bore_r_mm = round(bore_od_mm / 2.0, 4)
    across_flats_mm = round(shaft_across_flats_mm + clearance_mm, 3)
    flat_half_mm = round(across_flats_mm / 2.0, 4)
    min_wall_mm = round((hub_od_mm - bore_od_mm) / 2.0, 3)
    if min_wall_mm < 1.8:
        raise ValueError(f"hub_od_mm={hub_od_mm} leaves thin hub wall {min_wall_mm} mm (< 1.8 mm)")
    return {
        "shaft_type": "28byj48_double_d",
        "flat_count": 2,
        "shaft_nominal_od_mm": shaft_od_mm,
        "shaft_nominal_across_flats_mm": shaft_across_flats_mm,
        "clearance_mm": clearance_mm,
        "bore_od_mm": bore_od_mm,
        "bore_r_mm": bore_r_mm,
        "across_flats_mm": across_flats_mm,
        "flat_half_mm": flat_half_mm,
        "hub_od_mm": float(hub_od_mm),
        "min_wall_mm": min_wall_mm,
        "bore_length_mm": float(bore_length_mm),
        "set_screw_pilot_d_mm": float(set_screw_pilot_d_mm),
        "notes": (
            f"Double-D bore Ø{bore_od_mm:.2f} mm clipped at |y| <= {flat_half_mm:.3f} mm "
            f"({across_flats_mm:.2f} mm across flats) for 28BYJ-48 Ø5.0/3.0 mm shaft."
        ),
    }


def bearing_608zz_seat_spec(
    *,
    material: str = "petg",
    fit: str = "snug_press",
    min_wall_mm: float = 2.4,
) -> dict[str, Any]:
    """Return FDM-safe 608ZZ (8×22×7 mm) hub socket & inner-ring pin dimensions.

    Avoids cracking thin PETG/PLA hubs from negative-clearance Ø21.8 mm sockets
    while maintaining a positive concentric seat and inner-ring shoulder (LSN-0039).
    """
    mat = material.strip().lower()
    fit_norm = fit.strip().lower()
    if fit_norm == "snug_press":
        outer_clearance_mm = 0.16 if mat in ("petg", "asa", "abs") else 0.12
    elif fit_norm == "slip":
        outer_clearance_mm = 0.25
    else:
        raise ValueError(f"Unsupported fit '{fit}'; expected 'snug_press' or 'slip'")
    if min_wall_mm < 2.4:
        raise ValueError(f"min_wall_mm={min_wall_mm} violates MECH-GEAR-04 >= 2.4 mm floor")

    bearing_od_mm = 22.0
    bearing_id_mm = 8.0
    bearing_width_mm = 7.0
    bore_od_mm = round(bearing_od_mm + outer_clearance_mm, 3)
    bore_r_mm = round(bore_od_mm / 2.0, 4)
    min_hub_od_mm = round(bore_od_mm + 2.0 * min_wall_mm, 3)
    recommended_hub_od_mm = round(max(min_hub_od_mm, bore_od_mm + 5.04), 2)
    pin_od_mm = 7.80
    pin_r_mm = 3.90
    shoulder_od_mm = 11.40
    shoulder_r_mm = 5.70
    return {
        "bearing": "608ZZ",
        "material": mat,
        "fit": fit_norm,
        "bearing_nominal_mm": {"id": bearing_id_mm, "od": bearing_od_mm, "width": bearing_width_mm},
        "outer_clearance_mm": outer_clearance_mm,
        "bore_od_mm": bore_od_mm,
        "bore_r_mm": bore_r_mm,
        "bore_depth_mm": bearing_width_mm,
        "min_wall_mm": float(min_wall_mm),
        "min_hub_od_mm": min_hub_od_mm,
        "recommended_hub_od_mm": recommended_hub_od_mm,
        "recommended_hub_r_mm": round(recommended_hub_od_mm / 2.0, 3),
        "pin_od_mm": pin_od_mm,
        "pin_r_mm": pin_r_mm,
        "shoulder_od_mm": shoulder_od_mm,
        "shoulder_r_mm": shoulder_r_mm,
    }