#!/usr/bin/env python3
"""
Deterministic Mechanical Assembly & Swept-Path Gate (assembly_gate.py).

Pure Python 3.9+ standard library tool that catches concentric zoning conflicts,
rotational/bayonet/helical swept-path collisions against stationary bosses or
obstacles, and dual-lock over-constraints before CAD export or FDM printing.

Rules implemented:
  - ASM-ZONE-01 : Concentric radial ring zoning clearance (>= 0.5 mm default)
                  between Z-overlapping zones and against rotational channel rings.
  - ASM-SWEEP-01: Rotational / helical / bayonet swept-path collision check
                  across [entry_angle_deg, lock_angle_deg] against stationary
                  cylindrical obstacles (screw bosses, standoffs, cradles).
  - ASM-LOCK-01 : Conflicting lock mechanism check when twist/bayonet/thread
                  locks and axial screw bosses overlap in Z on the same pair.

Usage:
  python3 tools/fab_gates/assembly_gate.py path/to/assembly-spec.json [--out report.json]
"""

import argparse
import json
import math
import os
import sys
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_MIN_CLEARANCE_MM = 0.5
ROTATIONAL_LOCK_METHODS = {
    "bayonet",
    "twist_lock",
    "twist",
    "helical_thread",
    "helical",
    "thread",
    "threaded",
}
AXIAL_LOCK_METHODS = {
    "axial_screw",
    "screw_boss",
    "heat_set_boss",
    "heat_set",
    "bolt",
    "m3_boss",
    "m2_boss",
    "fastener_boss",
}
CHANNEL_ZONE_ROLES = {
    "twist_channel",
    "bayonet_channel",
    "thread_channel",
    "helical_channel",
    "moving_path",
    "rotational_channel",
}


def _z_overlap(z1_min: float, z1_max: float, z2_min: float, z2_max: float) -> Tuple[bool, float]:
    lo = max(z1_min, z2_min)
    hi = min(z1_max, z2_max)
    overlap = hi - lo
    return overlap > 1e-6, max(0.0, overlap)


def _interval_gap(a_min: float, a_max: float, b_min: float, b_max: float) -> float:
    """Positive if separated, 0 if touching, negative if overlapping."""
    if a_max < b_min:
        return b_min - a_max
    if b_max < a_min:
        return a_min - b_max
    # Overlapping: return negative overlap depth
    return -(min(a_max, b_max) - max(a_min, b_min))


def _normalize_angle_deg(deg: float) -> float:
    return deg % 360.0


def _angle_in_ccw_arc(angle_deg: float, start_deg: float, span_deg: float) -> bool:
    if span_deg >= 360.0 - 1e-9:
        return True
    if span_deg <= 0.0:
        return False
    delta = (angle_deg - start_deg) % 360.0
    return delta <= span_deg + 1e-9


def _point_to_segment_distance(
    px: float, py: float, x1: float, y1: float, x2: float, y2: float
) -> float:
    dx = x2 - x1
    dy = y2 - y1
    seg_len_sq = dx * dx + dy * dy
    if seg_len_sq <= 1e-12:
        return math.hypot(px - x1, py - y1)
    t = ((px - x1) * dx + (py - y1) * dy) / seg_len_sq
    t = max(0.0, min(1.0, t))
    proj_x = x1 + t * dx
    proj_y = y1 + t * dy
    return math.hypot(px - proj_x, py - proj_y)


def _point_to_annular_sector_distance(
    px: float,
    py: float,
    r_min: float,
    r_max: float,
    center_angle_deg: float,
    width_deg: float,
) -> float:
    """Exact minimum Euclidean distance from (px, py) to an annular sector."""
    r_c = math.hypot(px, py)
    if width_deg >= 360.0 - 1e-9:
        if r_min <= r_c <= r_max:
            return 0.0
        return r_min - r_c if r_c < r_min else r_c - r_max

    half_w = width_deg / 2.0
    start_deg = _normalize_angle_deg(center_angle_deg - half_w)
    end_deg = _normalize_angle_deg(center_angle_deg + half_w)

    if r_c > 1e-9:
        theta_c = _normalize_angle_deg(math.degrees(math.atan2(py, px)))
        if _angle_in_ccw_arc(theta_c, start_deg, width_deg):
            if r_min <= r_c <= r_max:
                return 0.0
            return r_min - r_c if r_c < r_min else r_c - r_max

    # Nearest point must lie on one of the two radial edges of the sector.
    rad_start = math.radians(start_deg)
    rad_end = math.radians(end_deg)

    d_start = _point_to_segment_distance(
        px,
        py,
        r_min * math.cos(rad_start),
        r_min * math.sin(rad_start),
        r_max * math.cos(rad_start),
        r_max * math.sin(rad_start),
    )
    d_end = _point_to_segment_distance(
        px,
        py,
        r_min * math.cos(rad_end),
        r_min * math.sin(rad_end),
        r_max * math.cos(rad_end),
        r_max * math.sin(rad_end),
    )
    return min(d_start, d_end)


def _resolve_obstacle_xy(obs: Dict[str, Any]) -> Tuple[float, float]:
    if "x_mm" in obs and "y_mm" in obs:
        return float(obs["x_mm"]), float(obs["y_mm"])
    if "pitch_radius_mm" in obs and "angle_deg" in obs:
        pr = float(obs["pitch_radius_mm"])
        rad = math.radians(float(obs["angle_deg"]))
        return pr * math.cos(rad), pr * math.sin(rad)
    raise ValueError(
        "Obstacle '%s' must specify either (x_mm, y_mm) or (pitch_radius_mm, angle_deg)."
        % obs.get("name", "<unnamed>")
    )


def _check_zone_clearances(spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    checks: List[Dict[str, Any]] = []
    zones = spec.get("zones", [])
    obstacles = spec.get("obstacles", [])
    default_min_clr = float(spec.get("min_clearance_mm", DEFAULT_MIN_CLEARANCE_MM))

    # 1. Pairwise concentric zone clearance check
    for i in range(len(zones)):
        za = zones[i]
        for j in range(i + 1, len(zones)):
            zb = zones[j]
            mg_a = za.get("mating_group")
            mg_b = zb.get("mating_group")
            if mg_a and mg_b and mg_a == mg_b:
                continue

            overlaps_z, z_ov = _z_overlap(
                float(za["z_min_mm"]),
                float(za["z_max_mm"]),
                float(zb["z_min_mm"]),
                float(zb["z_max_mm"]),
            )
            if not overlaps_z:
                continue

            req_clr = float(
                max(
                    za.get("min_clearance_mm", default_min_clr),
                    zb.get("min_clearance_mm", default_min_clr),
                )
            )
            gap = _interval_gap(
                float(za["r_min_mm"]),
                float(za["r_max_mm"]),
                float(zb["r_min_mm"]),
                float(zb["r_max_mm"]),
            )
            passed = gap >= req_clr - 1e-6
            checks.append(
                {
                    "id": "ASM-ZONE-01",
                    "target": "%s vs %s" % (za["name"], zb["name"]),
                    "status": "PASS" if passed else "FAIL",
                    "measured_mm": round(gap, 3),
                    "required_mm": round(req_clr, 3),
                    "z_overlap_mm": round(z_ov, 3),
                    "detail": (
                        "Radial ring gap %.3f mm >= %.3f mm (Z overlap %.2f mm)."
                        % (gap, req_clr, z_ov)
                        if passed
                        else "Concentric radial zoning conflict: gap %.3f mm < %.3f mm "
                        "(Z overlap %.2f mm). Separate radial rings or stagger Z."
                        % (gap, req_clr, z_ov)
                    ),
                }
            )

    # 2. Stationary obstacle vs rotational/keepout channel zone ring check
    for zone in zones:
        role = str(zone.get("role", "")).strip().lower()
        if role not in CHANNEL_ZONE_ROLES:
            continue
        z_mg = zone.get("mating_group")
        req_clr = float(zone.get("min_clearance_mm", default_min_clr))
        for obs in obstacles:
            o_mg = obs.get("mating_group")
            if z_mg and o_mg and z_mg == o_mg:
                continue
            overlaps_z, z_ov = _z_overlap(
                float(zone["z_min_mm"]),
                float(zone["z_max_mm"]),
                float(obs["z_min_mm"]),
                float(obs["z_max_mm"]),
            )
            if not overlaps_z:
                continue

            ox, oy = _resolve_obstacle_xy(obs)
            r_center = math.hypot(ox, oy)
            o_rad = float(obs["radius_mm"])
            obs_r_min = max(0.0, r_center - o_rad)
            obs_r_max = r_center + o_rad

            gap = _interval_gap(
                float(zone["r_min_mm"]),
                float(zone["r_max_mm"]),
                obs_r_min,
                obs_r_max,
            )
            passed = gap >= req_clr - 1e-6
            checks.append(
                {
                    "id": "ASM-ZONE-01",
                    "target": "%s vs %s" % (obs["name"], zone["name"]),
                    "status": "PASS" if passed else "FAIL",
                    "measured_mm": round(gap, 3),
                    "required_mm": round(req_clr, 3),
                    "z_overlap_mm": round(z_ov, 3),
                    "detail": (
                        "Obstacle '%s' radial envelope [%.2f, %.2f] mm clears channel '%s' "
                        "[%.2f, %.2f] mm by %.3f mm."
                        % (
                            obs["name"],
                            obs_r_min,
                            obs_r_max,
                            zone["name"],
                            float(zone["r_min_mm"]),
                            float(zone["r_max_mm"]),
                            gap,
                        )
                        if passed
                        else "Obstacle '%s' radial envelope [%.2f, %.2f] mm encroaches on "
                        "channel zone '%s' [%.2f, %.2f] mm (gap %.3f mm < %.3f mm, Z overlap %.2f mm)."
                        % (
                            obs["name"],
                            obs_r_min,
                            obs_r_max,
                            zone["name"],
                            float(zone["r_min_mm"]),
                            float(zone["r_max_mm"]),
                            gap,
                            req_clr,
                            z_ov,
                        )
                    ),
                }
            )

    return checks


def _sample_angles(start_deg: float, end_deg: float, step_deg: float = 2.0) -> List[float]:
    span = end_deg - start_deg
    if abs(span) < 1e-9:
        return [start_deg]
    steps = max(1, int(math.ceil(abs(span) / step_deg)))
    return [start_deg + span * (k / float(steps)) for k in range(steps + 1)]


def _check_swept_paths(spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    checks: List[Dict[str, Any]] = []
    sweeps = spec.get("sweeps", [])
    obstacles = spec.get("obstacles", [])
    default_min_clr = float(spec.get("min_clearance_mm", DEFAULT_MIN_CLEARANCE_MM))

    for sw in sweeps:
        r_min = float(sw["r_min_mm"])
        r_max = float(sw["r_max_mm"])
        z_min = float(sw["z_min_mm"])
        z_max = float(sw["z_max_mm"])
        entry_deg = float(sw.get("entry_angle_deg", 0.0))
        lock_deg = float(sw.get("lock_angle_deg", 30.0))
        lug_width_deg = float(sw.get("lug_width_deg", 15.0))
        lug_count = int(sw.get("lug_count", 3))
        step_deg = float(sw.get("step_deg", 2.0))
        req_clr = float(sw.get("min_clearance_mm", default_min_clr))
        sw_mg = sw.get("mating_group")

        angles = _sample_angles(entry_deg, lock_deg, step_deg=step_deg)

        for obs in obstacles:
            o_mg = obs.get("mating_group")
            if sw_mg and o_mg and sw_mg == o_mg:
                continue

            overlaps_z, z_ov = _z_overlap(
                z_min, z_max, float(obs["z_min_mm"]), float(obs["z_max_mm"])
            )
            if not overlaps_z:
                checks.append(
                    {
                        "id": "ASM-SWEEP-01",
                        "target": "%s vs %s" % (sw["name"], obs["name"]),
                        "status": "PASS",
                        "measured_mm": None,
                        "required_mm": round(req_clr, 3),
                        "z_overlap_mm": 0.0,
                        "detail": "Z-separated (no vertical overlap between sweep and obstacle).",
                    }
                )
                continue

            ox, oy = _resolve_obstacle_xy(obs)
            o_rad = float(obs["radius_mm"])
            min_clearance = float("inf")
            worst_theta = entry_deg
            worst_lug = 0

            for theta in angles:
                for lug_idx in range(lug_count):
                    lug_center = theta + (360.0 / float(lug_count)) * lug_idx
                    dist = _point_to_annular_sector_distance(
                        ox, oy, r_min, r_max, lug_center, lug_width_deg
                    )
                    clr = dist - o_rad
                    if clr < min_clearance:
                        min_clearance = clr
                        worst_theta = theta
                        worst_lug = lug_idx

            passed = min_clearance >= req_clr - 1e-6
            if min_clearance < 0.0:
                msg = (
                    "Swept-path COLLISION: '%s' (lug #%d) penetrates '%s' by %.3f mm "
                    "at rotation %.1f deg (Z overlap %.2f mm)."
                    % (sw["name"], worst_lug, obs["name"], abs(min_clearance), worst_theta, z_ov)
                )
            elif not passed:
                msg = (
                    "Swept-path clearance violation: '%s' (lug #%d) passes within %.3f mm "
                    "of '%s' at %.1f deg (< %.3f mm required)."
                    % (sw["name"], worst_lug, min_clearance, obs["name"], worst_theta, req_clr)
                )
            else:
                msg = (
                    "Swept-path clear: min clearance %.3f mm >= %.3f mm across [%.1f, %.1f] deg."
                    % (min_clearance, req_clr, entry_deg, lock_deg)
                )

            checks.append(
                {
                    "id": "ASM-SWEEP-01",
                    "target": "%s vs %s" % (sw["name"], obs["name"]),
                    "status": "PASS" if passed else "FAIL",
                    "measured_mm": round(min_clearance, 3),
                    "required_mm": round(req_clr, 3),
                    "worst_angle_deg": round(worst_theta, 2),
                    "z_overlap_mm": round(z_ov, 3),
                    "detail": msg,
                }
            )

    return checks


def _check_lock_mechanisms(spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    checks: List[Dict[str, Any]] = []
    for pair in spec.get("lock_pairs", []):
        name = str(pair.get("pair_name", "<unnamed-pair>"))
        methods = [str(m).strip().lower() for m in pair.get("methods", [])]
        has_rotational = any(m in ROTATIONAL_LOCK_METHODS for m in methods)
        has_axial = any(m in AXIAL_LOCK_METHODS for m in methods)

        if not (has_rotational and has_axial):
            checks.append(
                {
                    "id": "ASM-LOCK-01",
                    "target": name,
                    "status": "PASS",
                    "detail": "Single coherent lock family (%s)." % (", ".join(methods) or "none"),
                }
            )
            continue

        twist_z = pair.get("twist_z_range_mm")
        boss_z = pair.get("axial_boss_z_range_mm")
        boss_z_max = pair.get("boss_z_max_mm")

        if twist_z and (boss_z or boss_z_max is not None):
            tz_min, tz_max = float(twist_z[0]), float(twist_z[1])
            if boss_z:
                bz_min, bz_max = float(boss_z[0]), float(boss_z[1])
            else:
                bz_min, bz_max = 0.0, float(boss_z_max)
            overlaps_z, z_ov = _z_overlap(tz_min, tz_max, bz_min, bz_max)
            if not overlaps_z:
                checks.append(
                    {
                        "id": "ASM-LOCK-01",
                        "target": name,
                        "status": "PASS",
                        "z_overlap_mm": 0.0,
                        "detail": (
                            "Rotational lock Z[%.1f, %.1f] and axial bosses Z[%.1f, %.1f] "
                            "are axially separated."
                            % (tz_min, tz_max, bz_min, bz_max)
                        ),
                    }
                )
            else:
                checks.append(
                    {
                        "id": "ASM-LOCK-01",
                        "target": name,
                        "status": "FAIL",
                        "z_overlap_mm": round(z_ov, 3),
                        "detail": (
                            "Conflicting dual-lock on '%s': rotational lock Z[%.1f, %.1f] "
                            "overlaps axial screw bosses Z[%.1f, %.1f] by %.2f mm. "
                            "Choose ONE primary lock (e.g., smooth 360-deg stepped lip + axial M3 bosses) "
                            "or separate their Z envelopes."
                            % (name, tz_min, tz_max, bz_min, bz_max, z_ov)
                        ),
                    }
                )
        else:
            checks.append(
                {
                    "id": "ASM-LOCK-01",
                    "target": name,
                    "status": "FAIL",
                    "detail": (
                        "Conflicting dual-lock declared on '%s' (%s) without Z-separation proof."
                        % (name, ", ".join(methods))
                    ),
                }
            )

    return checks


def run_assembly_gate(spec: Dict[str, Any]) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    checks.extend(_check_zone_clearances(spec))
    checks.extend(_check_swept_paths(spec))
    checks.extend(_check_lock_mechanisms(spec))

    fail_count = sum(1 for c in checks if c["status"] == "FAIL")
    pass_count = sum(1 for c in checks if c["status"] == "PASS")
    overall = "PASS" if fail_count == 0 else "FAIL"

    return {
        "gate": "assembly_gate",
        "project": spec.get("project", "unknown"),
        "overall": overall,
        "summary": {
            "total": len(checks),
            "passed": pass_count,
            "failed": fail_count,
        },
        "checks": checks,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic mechanical assembly zoning & swept-path collision gate."
    )
    parser.add_argument("spec_path", help="Path to assembly-spec.json")
    parser.add_argument("--out", help="Optional path to write JSON report")
    args = parser.parse_args(argv)

    if not os.path.isfile(args.spec_path):
        sys.stderr.write("Error: spec file not found: %s\n" % args.spec_path)
        return 2

    try:
        with open(args.spec_path, "r", encoding="utf-8") as fh:
            spec = json.load(fh)
        report = run_assembly_gate(spec)
    except Exception as exc:
        sys.stderr.write("Error running assembly_gate: %s\n" % exc)
        return 2

    if args.out:
        out_dir = os.path.dirname(os.path.abspath(args.out))
        if out_dir and not os.path.exists(out_dir):
            os.makedirs(out_dir, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, ensure_ascii=False)

    summary = report["summary"]
    print(
        "[assembly_gate] %s: %s (%d/%d PASS, %d FAIL)"
        % (
            report["project"],
            report["overall"],
            summary["passed"],
            summary["total"],
            summary["failed"],
        )
    )
    for chk in report["checks"]:
        if chk["status"] == "FAIL":
            print("  FAIL [%s] %s -> %s" % (chk["id"], chk["target"], chk["detail"]))

    return 0 if report["overall"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
