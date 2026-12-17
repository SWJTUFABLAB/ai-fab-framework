#!/usr/bin/env python3
"""Parametric 2D Filleted Profile Revolution, 1:1 Cross-Section SVG & Engagement Assertions (v0.8.3).

Solves the #1 industrial-design-to-CAD fidelity gap for rotational enclosures,
diffuser bowls, and blind-top knobs:
  1. `fillet_polygon_2d()` & `arc_points()`: build smooth 2D `(r, z)` cross-sections
     with true circular-arc fillets (eliminating sharp cylinder/cone stacks and
     inverted `-=` chamfer bugs).
  2. `revolve_profile_manifold()` / `revolve_profile_tris()`: revolve 2D profiles
     360 deg into guaranteed outward-normal watertight 3D solids (manifold3d or
     zero-dependency pure Python triangle fallback).
  3. `export_section_svg()`: render a 1:1 millimeter-calibrated X-Z engineering
     cross-section SVG overlaying revolved shells, real COTS envelopes (PCB,
     LED ring, encoder + true shaft length), and port-clearance rays.
  4. `assert_shaft_engagement()` & `assert_proportion_budget()`: positive-fit
     assertions preventing fake/stretched COTS geometry and H/D drift.
"""

from __future__ import annotations

import html
import math
from pathlib import Path
from typing import Any, Sequence


Point2D = tuple[float, float]


def _signed_area_2d(pts: Sequence[Point2D]) -> float:
    area = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        area += x0 * y1 - x1 * y0
    return 0.5 * area


def arc_points(
    cx: float,
    cz: float,
    radius: float,
    start_deg: float,
    end_deg: float,
    steps: int = 16,
    include_end: bool = True,
) -> list[Point2D]:
    """Sample points along a circular arc in the 2D (r, z) plane."""
    steps = max(2, int(steps))
    out: list[Point2D] = []
    count = steps + 1 if include_end else steps
    for i in range(count):
        t = i / steps
        ang = math.radians(start_deg + (end_deg - start_deg) * t)
        out.append((cx + radius * math.cos(ang), cz + radius * math.sin(ang)))
    return out


def fillet_polygon_2d(
    pts: Sequence[Point2D],
    radii: dict[int, float] | Sequence[float] | float,
    arc_segs: int = 10,
) -> list[Point2D]:
    """Round selected corners of a closed 2D (r, z) polygon with true circular arcs.

    Parameters
    ----------
    pts : sequence of (r, z)
        Closed polygon vertices (without repeating the first vertex at the end).
    radii : dict[int, float] | sequence[float] | float
        Corner fillet radii in mm. Pass a dict `{vertex_index: radius_mm}` to fillet
        specific corners (recommended), a list matching `len(pts)`, or a single float.
        Radii are automatically clamped to `0.45 * min(edge_prev, edge_next)` so
        adjacent fillets never self-intersect.
    arc_segs : int
        Number of line segments per rounded corner (default 10).
    """
    n = len(pts)
    if n < 3:
        return list(pts)

    if isinstance(radii, (int, float)):
        r_map = {i: float(radii) for i in range(n)}
    elif isinstance(radii, dict):
        r_map = {int(k) % n: float(v) for k, v in radii.items()}
    else:
        r_map = {i: float(radii[i]) for i in range(min(n, len(radii)))}

    out: list[Point2D] = []
    segs = max(2, int(arc_segs))

    for i in range(n):
        p_prev = pts[(i - 1) % n]
        p_curr = pts[i]
        p_next = pts[(i + 1) % n]
        req_r = r_map.get(i, 0.0)
        if req_r <= 1e-6:
            out.append((float(p_curr[0]), float(p_curr[1])))
            continue

        v1x, v1y = p_prev[0] - p_curr[0], p_prev[1] - p_curr[1]
        v2x, v2y = p_next[0] - p_curr[0], p_next[1] - p_curr[1]
        l1 = math.hypot(v1x, v1y)
        l2 = math.hypot(v2x, v2y)
        if l1 < 1e-6 or l2 < 1e-6:
            out.append((float(p_curr[0]), float(p_curr[1])))
            continue

        u1x, u1y = v1x / l1, v1y / l1
        u2x, u2y = v2x / l2, v2y / l2
        dot = max(-1.0, min(1.0, u1x * u2x + u1y * u2y))
        theta = math.acos(dot)
        if theta < 1e-3 or abs(math.pi - theta) < 1e-3:
            out.append((float(p_curr[0]), float(p_curr[1])))
            continue

        half_t = theta * 0.5
        tan_half = math.tan(half_t)
        max_dist = 0.45 * min(l1, l2)
        dist = min(req_r / tan_half, max_dist)
        eff_r = dist * tan_half
        if eff_r <= 1e-5:
            out.append((float(p_curr[0]), float(p_curr[1])))
            continue

        t1x, t1y = p_curr[0] + u1x * dist, p_curr[1] + u1y * dist
        t2x, t2y = p_curr[0] + u2x * dist, p_curr[1] + u2y * dist

        bx, by = u1x + u2x, u1y + u2y
        bl = math.hypot(bx, by)
        if bl < 1e-8:
            out.append((float(p_curr[0]), float(p_curr[1])))
            continue
        bx /= bl
        by /= bl
        c_dist = eff_r / math.sin(half_t)
        cx, cz = p_curr[0] + bx * c_dist, p_curr[1] + by * c_dist

        a1 = math.atan2(t1y - cz, t1x - cx)
        a2 = math.atan2(t2y - cz, t2x - cx)
        da = a2 - a1
        while da > math.pi:
            da -= 2.0 * math.pi
        while da < -math.pi:
            da += 2.0 * math.pi

        for s in range(segs + 1):
            ang = a1 + da * (s / segs)
            out.append((cx + eff_r * math.cos(ang), cz + eff_r * math.sin(ang)))

    # Deduplicate consecutive near-identical vertices
    cleaned: list[Point2D] = []
    for p in out:
        if not cleaned or math.hypot(p[0] - cleaned[-1][0], p[1] - cleaned[-1][1]) > 1e-5:
            cleaned.append(p)
    if len(cleaned) > 2 and math.hypot(cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1]) <= 1e-5:
        cleaned.pop()
    return cleaned


def _prepare_ccw_profile(pts_2d: Sequence[Point2D]) -> list[Point2D]:
    pts = [(max(0.0, float(r)), float(z)) for r, z in pts_2d]
    if len(pts) < 3:
        raise ValueError("2D profile must have at least 3 vertices")
    if _signed_area_2d(pts) < 0:
        pts.reverse()
    return pts


def revolve_profile_manifold(pts_2d: Sequence[Point2D], circular_segments: int = 96) -> Any:
    """Revolve a closed 2D `(r, z)` profile (`r >= 0`) 360 deg around Z via `manifold3d`.

    Automatically enforces CCW winding so the resulting Manifold always has
    outward normals and positive signed volume.
    """
    from manifold3d import CrossSection, Manifold  # lazy import so pure-Python callers work without manifold3d

    pts = _prepare_ccw_profile(pts_2d)
    cs = CrossSection([pts])
    return Manifold.revolve(cs, max(16, int(circular_segments)))


def revolve_profile_tris(
    pts_2d: Sequence[Point2D],
    circular_segments: int = 96,
) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    """Zero-dependency pure-Python 360-deg revolution of a closed 2D `(r, z)` profile.

    Returns outward-oriented triangles directly compatible with
    `tools/fab_cad/primitives.write_binary_stl()`.
    """
    pts = _prepare_ccw_profile(pts_2d)
    n_pts = len(pts)
    segs = max(16, int(circular_segments))
    angles = [2.0 * math.pi * k / segs for k in range(segs)]
    cos_a = [math.cos(a) for a in angles]
    sin_a = [math.sin(a) for a in angles]

    tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []
    eps = 1e-6

    for i in range(n_pts):
        r0, z0 = pts[i]
        r1, z1 = pts[(i + 1) % n_pts]
        if r0 <= eps and r1 <= eps:
            continue
        for k in range(segs):
            kn = (k + 1) % segs
            p00 = (r0 * cos_a[k], r0 * sin_a[k], z0)
            p01 = (r0 * cos_a[kn], r0 * sin_a[kn], z0)
            p10 = (r1 * cos_a[k], r1 * sin_a[k], z1)
            p11 = (r1 * cos_a[kn], r1 * sin_a[kn], z1)
            if r0 <= eps:
                tris.append((p00, p11, p10))
            elif r1 <= eps:
                tris.append((p00, p01, p10))
            else:
                tris.append((p00, p01, p11))
                tris.append((p00, p11, p10))
    return tris


def export_section_svg(
    out_path: Path | str,
    parts_2d: Sequence[dict[str, Any]],
    cots_boxes: Sequence[dict[str, Any]] | None = None,
    rays: Sequence[dict[str, Any]] | None = None,
    title: str = "1:1 Engineering Cross-Section (X-Z)",
    scale_px_per_mm: float = 6.0,
) -> Path:
    """Export a millimeter-calibrated 2D X-Z cross-section SVG for instant visual & DFM QA.

    Parameters
    ----------
    out_path : Path | str
        Destination SVG path (e.g. `design/section-xz.svg`).
    parts_2d : sequence of dict
        Each dict describes a 2D section polygon:
          - `name`: label
          - `points`: list of `(r, z)` (if `mirror=True`, default) or full `(x, z)` if `mirror=False`
          - `color`: hex color (default `#8B5E3C`)
          - `alpha`: fill opacity (default `0.38`)
          - `mirror`: bool (default `True` — mirrors `r >= 0` profile across X=0)
    cots_boxes : optional sequence of dict
        Real-dimension internal hardware boxes drawn at exact `(x0, z0, x1, z1)` mm:
          - `name`: label (e.g. `"PCB Ø60×1.6"`, `"EC11 shaft 15mm"`)
          - `rect`: `(x0, z0, x1, z1)` in mm
          - `color`: hex color (default `#059669`)
    rays : optional sequence of dict
        Clearance/insertion rays (e.g. USB-C cable corridor):
          - `name`: label
          - `p0`: `(x0, z0)`, `p1`: `(x1, z1)` in mm
          - `color`: hex color (default `#DC2626`)
    """
    out = Path(out_path)
    cots_boxes = list(cots_boxes or [])
    rays = list(rays or [])

    min_x = float("inf")
    max_x = float("-inf")
    min_z = 0.0
    max_z = float("-inf")

    def _acc(x: float, z: float) -> None:
        nonlocal min_x, max_x, min_z, max_z
        if x < min_x: min_x = x
        if x > max_x: max_x = x
        if z < min_z: min_z = z
        if z > max_z: max_z = z

    for p in parts_2d:
        mirror = p.get("mirror", True)
        for r, z in p.get("points", []):
            _acc(r, z)
            if mirror:
                _acc(-r, z)
    for b in cots_boxes:
        x0, z0, x1, z1 = b["rect"]
        _acc(x0, z0); _acc(x1, z1)
    for ry in rays:
        _acc(*ry["p0"]); _acc(*ry["p1"])

    if not math.isfinite(min_x):
        min_x, max_x, min_z, max_z = -50.0, 50.0, 0.0, 50.0

    span_x = max(10.0, max_x - min_x)
    span_z = max(10.0, max_z - min_z)
    pad_mm = 12.0
    vx0, vx1 = min_x - pad_mm, max_x + pad_mm
    vz0, vz1 = min_z - pad_mm * 0.8, max_z + pad_mm * 1.1

    header_h = 54.0
    legend_h = 34.0
    w = (vx1 - vx0) * scale_px_per_mm
    h = (vz1 - vz0) * scale_px_per_mm + header_h + legend_h

    def sx(x: float) -> float:
        return (x - vx0) * scale_px_per_mm

    def sz(z: float) -> float:
        return header_h + (vz1 - z) * scale_px_per_mm

    hd_ratio = span_z / span_x if span_x > 1e-6 else 0.0
    elems: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{h:.0f}" viewBox="0 0 {w:.1f} {h:.1f}" '
        f'style="background:#FBF8F1;font-family:-apple-system,BlinkMacSystemFont,sans-serif;">',
        f'<text x="16" y="24" font-size="14" font-weight="700" fill="#18181B">{html.escape(title)}</text>',
        f'<text x="16" y="42" font-size="11.5" fill="#52525B">'
        f'Envelope: D={span_x:.1f} mm · H={span_z:.1f} mm · H/D={hd_ratio:.2f} · Grid=10 mm</text>',
    ]

    # 10 mm engineering grid
    gx_start = int(math.floor(vx0 / 10.0) * 10)
    gx_end = int(math.ceil(vx1 / 10.0) * 10)
    gz_start = int(math.floor(vz0 / 10.0) * 10)
    gz_end = int(math.ceil(vz1 / 10.0) * 10)
    for gx in range(gx_start, gx_end + 1, 10):
        px = sx(gx)
        is_axis = gx == 0
        col = "#94A3B8" if is_axis else "#E5E1D8"
        dash = ' stroke-dasharray="4,3"' if is_axis else ""
        elems.append(f'<line x1="{px:.1f}" y1="{header_h:.1f}" x2="{px:.1f}" y2="{h - legend_h:.1f}" stroke="{col}" stroke-width="{1.2 if is_axis else 0.8}"{dash}/>')
    for gz in range(gz_start, gz_end + 1, 10):
        py = sz(gz)
        is_bed = gz == 0
        col = "#18181B" if is_bed else "#E5E1D8"
        elems.append(f'<line x1="0" y1="{py:.1f}" x2="{w:.1f}" y2="{py:.1f}" stroke="{col}" stroke-width="{1.5 if is_bed else 0.8}"/>')
        if is_bed:
            elems.append(f'<text x="8" y="{py - 4:.1f}" font-size="10" font-weight="700" fill="#18181B">Z=0 Build Plate</text>')

    # Revolved / 2D shell polygons
    legend_items: list[tuple[str, str]] = []
    for p in parts_2d:
        pts = p.get("points", [])
        if len(pts) < 3:
            continue
        col = p.get("color", "#8B5E3C")
        alpha = float(p.get("alpha", 0.36))
        name = str(p.get("name", "part"))
        legend_items.append((name, col))
        polys = [pts]
        if p.get("mirror", True):
            polys.append([(-r, z) for r, z in pts])
        for poly in polys:
            d_str = " ".join(f"{sx(x):.1f},{sz(z):.1f}" for x, z in poly)
            elems.append(
                f'<polygon points="{d_str}" fill="{html.escape(col)}" fill-opacity="{alpha:.2f}" '
                f'stroke="{html.escape(col)}" stroke-width="1.6" stroke-linejoin="round"/>'
            )

    # COTS hardware envelopes (PCB, encoder, true shaft, LED ring, screws)
    for b in cots_boxes:
        x0, z0, x1, z1 = b["rect"]
        col = b.get("color", "#059669")
        name = str(b.get("name", "COTS"))
        rx = sx(min(x0, x1))
        ry = sz(max(z0, z1))
        rw = abs(x1 - x0) * scale_px_per_mm
        rh = abs(z1 - z0) * scale_px_per_mm
        elems.append(
            f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rh:.1f}" '
            f'fill="{html.escape(col)}" fill-opacity="0.28" stroke="{html.escape(col)}" stroke-width="1.4"/>'
        )
        elems.append(
            f'<text x="{rx + rw / 2:.1f}" y="{ry + rh / 2 + 3.5:.1f}" text-anchor="middle" '
            f'font-size="9.5" font-weight="700" fill="#0F172A">{html.escape(name)}</text>'
        )

    # Clearance / insertion rays (e.g. USB-C cable)
    for ry in rays:
        x0, z0 = ry["p0"]
        x1, z1 = ry["p1"]
        col = ry.get("color", "#DC2626")
        name = str(ry.get("name", "Ray"))
        elems.append(
            f'<line x1="{sx(x0):.1f}" y1="{sz(z0):.1f}" x2="{sx(x1):.1f}" y2="{sz(z1):.1f}" '
            f'stroke="{html.escape(col)}" stroke-width="2.0" stroke-dasharray="5,3"/>'
        )
        elems.append(
            f'<text x="{(sx(x0)+sx(x1))/2:.1f}" y="{(sz(z0)+sz(z1))/2 - 5:.1f}" text-anchor="middle" '
            f'font-size="9.5" font-weight="700" fill="{html.escape(col)}">{html.escape(name)}</text>'
        )

    # Compact legend footer
    lx = 16.0
    ly = h - 12.0
    for name, col in legend_items[:6]:
        elems.append(f'<rect x="{lx:.1f}" y="{ly - 9:.1f}" width="10" height="10" rx="2" fill="{html.escape(col)}" fill-opacity="0.65" stroke="{html.escape(col)}"/>')
        elems.append(f'<text x="{lx + 14:.1f}" y="{ly:.1f}" font-size="10.5" fill="#18181B">{html.escape(name)}</text>')
        lx += 18.0 + len(name) * 9.5

    elems.append("</svg>")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(elems), encoding="utf-8")
    return out


def assert_shaft_engagement(
    encoder_top_w: float,
    shaft_len_mm: float,
    knob_bore_bottom_w: float,
    knob_top_w: float,
    min_engagement_mm: float = 5.0,
    min_top_wall_mm: float = 1.6,
) -> dict[str, float]:
    """Positive-fit assertion for rotary encoder / potentiometer shaft into a blind-top knob.

    Prevents both:
      - Zero/insufficient shaft engagement (e.g., 15 mm shaft barely reaching knob bottom), and
      - Through-hole punch-out on top of a blind-top knob.
    """
    shaft_tip_w = encoder_top_w + shaft_len_mm
    engagement = shaft_tip_w - knob_bore_bottom_w
    top_wall = knob_top_w - shaft_tip_w
    if engagement < min_engagement_mm:
        raise AssertionError(
            f"Shaft engagement {engagement:.2f} mm < required {min_engagement_mm:.2f} mm "
            f"(encoder_top={encoder_top_w}, shaft_len={shaft_len_mm}, knob_bore_bottom={knob_bore_bottom_w}). "
            "Never stretch the shaft in collision scripts — raise the encoder or lower the knob."
        )
    if top_wall < min_top_wall_mm:
        raise AssertionError(
            f"Knob blind-top wall thickness {top_wall:.2f} mm < required {min_top_wall_mm:.2f} mm "
            f"(shaft_tip={shaft_tip_w}, knob_top={knob_top_w})."
        )
    return {
        "shaft_tip_w_mm": round(shaft_tip_w, 2),
        "engagement_mm": round(engagement, 2),
        "knob_top_wall_mm": round(top_wall, 2),
    }


def assert_proportion_budget(
    actual_diameter_mm: float,
    actual_height_mm: float,
    target_hd_ratio: float,
    tolerance: float = 0.06,
) -> dict[str, float]:
    """Verify the 3D envelope H/D aspect ratio stays locked to the calibrated concept sheet."""
    actual_hd = actual_height_mm / max(1e-6, actual_diameter_mm)
    delta = actual_hd - target_hd_ratio
    if abs(delta) > tolerance:
        raise AssertionError(
            f"Proportion drift: actual H/D = {actual_hd:.3f} ({actual_height_mm:.1f}/{actual_diameter_mm:.1f} mm) "
            f"differs from calibrated target {target_hd_ratio:.3f} by {delta:+.3f} (limit ±{tolerance:.3f})."
        )
    return {
        "actual_hd_ratio": round(actual_hd, 3),
        "target_hd_ratio": round(target_hd_ratio, 3),
        "delta": round(delta, 3),
    }


def _transform_vertex_xyz(
    v: tuple[float, float, float],
    offset: Sequence[float] = (0.0, 0.0, 0.0),
    rotation_deg: Sequence[float] = (0.0, 0.0, 0.0),
    scale: float = 1.0,
) -> tuple[float, float, float]:
    """Apply scale -> intrinsic XYZ Euler rotation (Rz @ Ry @ Rx) -> translation in Z-Up mm."""
    x, y, z = v[0] * scale, v[1] * scale, v[2] * scale
    rx, ry, rz = math.radians(rotation_deg[0]), math.radians(rotation_deg[1]), math.radians(rotation_deg[2])
    if rx:
        cx, sx = math.cos(rx), math.sin(rx)
        y, z = y * cx - z * sx, y * sx + z * cx
    if ry:
        cy, sy = math.cos(ry), math.sin(ry)
        x, z = x * cy + z * sy, -x * sy + z * cy
    if rz:
        cz, sz = math.cos(rz), math.sin(rz)
        x, y = x * cz - y * sz, x * sz + y * cz
    return (x + offset[0], y + offset[1], z + offset[2])


def _slice_tris_segments(
    tris: Sequence[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]],
    plane: str = "yz",
    plane_offset: float = 0.0,
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Intersect a list of 3D Z-Up triangles with plane X=offset ('yz') or Y=offset ('xz')."""
    p = plane.lower()
    if p not in ("yz", "xz"):
        raise ValueError(f"plane must be 'yz' (X=const) or 'xz' (Y=const), got {plane!r}")
    axis_idx = 0 if p == "yz" else 1
    u_idx = 1 if p == "yz" else 0
    eps = 1e-6

    segs: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for verts in tris:
        d = [v[axis_idx] - plane_offset for v in verts]
        if (d[0] > eps and d[1] > eps and d[2] > eps) or (d[0] < -eps and d[1] < -eps and d[2] < -eps):
            continue

        pts: list[tuple[float, float]] = []
        for i in range(3):
            j = (i + 1) % 3
            di, dj = d[i], d[j]
            vi, vj = verts[i], verts[j]
            if abs(di) <= eps:
                pts.append((vi[u_idx], vi[2]))
            if (di > eps and dj < -eps) or (di < -eps and dj > eps):
                t = di / (di - dj)
                u = vi[u_idx] + t * (vj[u_idx] - vi[u_idx])
                z = vi[2] + t * (vj[2] - vi[2])
                pts.append((u, z))

        uniq: list[tuple[float, float]] = []
        for pt in pts:
            if not any(math.hypot(pt[0] - q[0], pt[1] - q[1]) < 1e-4 for q in uniq):
                uniq.append(pt)
        if len(uniq) == 2:
            segs.append((uniq[0], uniq[1]))
    return segs


def _slice_stl_segments(
    stl_path: Path,
    plane: str = "yz",
    plane_offset: float = 0.0,
    offset: Sequence[float] = (0.0, 0.0, 0.0),
    rotation_deg: Sequence[float] = (0.0, 0.0, 0.0),
    scale: float = 1.0,
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Intersect every triangle of a binary STL with plane X=offset ('yz') or Y=offset ('xz').

    Returns 2D line segments `((u0, z0), (u1, z1))` in millimeters.
    """
    import struct

    data = stl_path.read_bytes()
    if len(data) < 84:
        raise ValueError(f"Invalid binary STL: {stl_path}")
    n_tris = struct.unpack_from("<I", data, 80)[0]
    if len(data) != 84 + n_tris * 50:
        raise ValueError(f"Non-binary or corrupt STL: {stl_path}")

    has_xf = (
        any(abs(c) > 1e-9 for c in offset)
        or any(abs(c) > 1e-9 for c in rotation_deg)
        or abs(scale - 1.0) > 1e-9
    )
    tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []
    off = 84
    for _ in range(n_tris):
        vals = struct.unpack_from("<9f", data, off + 12)
        off += 50
        v0 = (vals[0], vals[1], vals[2])
        v1 = (vals[3], vals[4], vals[5])
        v2 = (vals[6], vals[7], vals[8])
        if has_xf:
            v0 = _transform_vertex_xyz(v0, offset, rotation_deg, scale)
            v1 = _transform_vertex_xyz(v1, offset, rotation_deg, scale)
            v2 = _transform_vertex_xyz(v2, offset, rotation_deg, scale)
        tris.append((v0, v1, v2))
    return _slice_tris_segments(tris, plane=plane, plane_offset=plane_offset)


def _slice_glb_segments(
    glb_path: Path,
    plane: str = "yz",
    plane_offset: float = 0.0,
    offset: Sequence[float] = (0.0, 0.0, 0.0),
    rotation_deg: Sequence[float] = (0.0, 0.0, 0.0),
    scale: float = 1.0,
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Slice a standard glTF `.glb` COTS model directly in Z-Up engineering coordinates (pure stdlib)."""
    import sys

    tools_dir = str(Path(__file__).resolve().parents[1])
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    from fab_models.glb_io import parse_glb_to_zup_submeshes

    submeshes = parse_glb_to_zup_submeshes(
        glb_path,
        position=offset,
        rotation_deg=rotation_deg,
        scale=scale,
        yup_to_zup=True,
    )
    all_tris = [tri for sm in submeshes for tri in sm["tris"]]
    return _slice_tris_segments(all_tris, plane=plane, plane_offset=plane_offset)


def _text_width_px(text: str, font_size: float = 10.5) -> float:
    """Estimate rendered pixel width accurately for mixed ASCII and CJK labels."""
    w = 0.0
    for ch in text:
        w += font_size * (1.05 if ord(ch) > 0x7F else 0.60)
    return w


def _stitch_segments_to_loops(
    segs: Sequence[tuple[tuple[float, float], tuple[float, float]]],
    tol_mm: float = 0.02,
) -> tuple[list[list[tuple[float, float]]], list[tuple[tuple[float, float], tuple[float, float]]]]:
    """Stitch unordered 2D slice segments into closed polygon loops for CAD hatching.

    Returns `(closed_loops, remaining_open_segments)`.
    """
    if not segs:
        return [], []
    inv_tol = 1.0 / max(1e-4, tol_mm)

    def qkey(pt: tuple[float, float]) -> tuple[int, int]:
        return (int(round(pt[0] * inv_tol)), int(round(pt[1] * inv_tol)))

    adj: dict[tuple[int, int], list[tuple[int, tuple[int, int], tuple[float, float]]]] = {}
    pts_map: dict[tuple[int, int], tuple[float, float]] = {}
    valid_segs: list[tuple[tuple[int, int], tuple[int, int], tuple[float, float], tuple[float, float]]] = []

    for p0, p1 in segs:
        k0, k1 = qkey(p0), qkey(p1)
        if k0 == k1:
            continue
        pts_map.setdefault(k0, p0)
        pts_map.setdefault(k1, p1)
        s_idx = len(valid_segs)
        valid_segs.append((k0, k1, p0, p1))
        adj.setdefault(k0, []).append((s_idx, k1, p1))
        adj.setdefault(k1, []).append((s_idx, k0, p0))

    used = [False] * len(valid_segs)
    loops: list[list[tuple[float, float]]] = []
    open_segs: list[tuple[tuple[float, float], tuple[float, float]]] = []

    for s_idx, (k0, k1, p0, p1) in enumerate(valid_segs):
        if used[s_idx]:
            continue
        used[s_idx] = True
        chain_keys = [k0, k1]
        chain_pts = [pts_map[k0], pts_map[k1]]
        closed = False

        while True:
            cur_k = chain_keys[-1]
            nxt = None
            for e_idx, nb_k, _ in adj.get(cur_k, ()):
                if not used[e_idx]:
                    nxt = (e_idx, nb_k)
                    break
            if nxt is None:
                break
            used[nxt[0]] = True
            if nxt[1] == chain_keys[0]:
                closed = True
                break
            chain_keys.append(nxt[1])
            chain_pts.append(pts_map[nxt[1]])

        if not closed:
            while True:
                cur_k = chain_keys[0]
                prv = None
                for e_idx, nb_k, _ in adj.get(cur_k, ()):
                    if not used[e_idx]:
                        prv = (e_idx, nb_k)
                        break
                if prv is None:
                    break
                used[prv[0]] = True
                if prv[1] == chain_keys[-1]:
                    closed = True
                    break
                chain_keys.insert(0, prv[1])
                chain_pts.insert(0, pts_map[prv[1]])

        if closed and len(chain_pts) >= 3:
            loops.append(chain_pts)
        else:
            for i in range(len(chain_pts) - 1):
                open_segs.append((chain_pts[i], chain_pts[i + 1]))

    return loops, open_segs


def _layout_legend_rows(
    items: Sequence[tuple[str, str]],
    max_width: float,
    x_start: float = 16.0,
    font_size: float = 10.5,
) -> list[list[tuple[float, str, str]]]:
    """Wrap legend entries across rows using accurate CJK/ASCII widths (no silent truncation)."""
    rows: list[list[tuple[float, str, str]]] = []
    cur_row: list[tuple[float, str, str]] = []
    cx = x_start
    limit = max(240.0, max_width - 16.0)
    for name, col in items:
        item_w = 24.0 + _text_width_px(name, font_size)
        if cur_row and cx + item_w > limit:
            rows.append(cur_row)
            cur_row = []
            cx = x_start
        cur_row.append((cx, name, col))
        cx += item_w + 10.0
    if cur_row:
        rows.append(cur_row)
    return rows


def _nice_tick_step(span_mm: float) -> int:
    if span_mm <= 45:
        return 5
    if span_mm <= 120:
        return 10
    if span_mm <= 260:
        return 20
    return 50


def slice_stls_to_section_svg(
    stl_specs: Sequence[Path | str | dict[str, Any]],
    out_path: Path | str,
    plane: str = "yz",
    plane_offset: float = 0.0,
    cots_boxes: Sequence[dict[str, Any]] | None = None,
    cots_models: Sequence[dict[str, Any]] | None = None,
    rays: Sequence[dict[str, Any]] | None = None,
    title: str | None = None,
    scale_px_per_mm: float = 6.0,
) -> Path:
    """Slice real exported binary STLs (and optional COTS `.glb`/`.stl` models) along X=0 ('yz') or Y=0 ('xz') into a 1:1 SVG cross-section.

    Features (v0.11.0):
      - Stitches slice segments into closed loops with 45-deg CAD section hatching (evenodd cavities)
      - Overlays real COTS 3D models (`cots_models`: `.glb` or `.stl` with `position`/`rotation_deg`/`scale`)
        directly on top of printed enclosures for 1:1 true internal clearance verification
      - Embeds millimeter coordinate metadata (`data-plane`, `data-vu0`, `data-vz1`, `data-scale`)
        for interactive cursor readout & 2D caliper measurement in the cockpit
      - Automatic outer span/height dimension lines + Z/U axis ticks
      - Dark-mode aware CSS classes (`.sec-bg`, `.sec-grid`, `.sec-text`)
      - Multi-row CJK-aware legend (never truncates at 6 parts or overlaps Chinese labels)
    """
    palette = ["#C2631A", "#2563EB", "#0F766E", "#D97706", "#7C3AED", "#DC2626", "#0891B2", "#16A34A"]
    cots_boxes = list(cots_boxes or [])
    cots_models = list(cots_models or [])
    rays = list(rays or [])
    p_lower = plane.lower()
    p_upper = plane.upper()
    if title is None:
        cut_lbl = f"X={plane_offset:g} mm" if p_lower == "yz" else f"Y={plane_offset:g} mm"
        title = f"1:1 True-STL Engineering Cross-Section ({p_upper} @ {cut_lbl})"

    sliced_parts: list[dict[str, Any]] = []
    min_u = float("inf")
    max_u = float("-inf")
    min_z = 0.0
    max_z = float("-inf")

    def _acc(u: float, z: float) -> None:
        nonlocal min_u, max_u, min_z, max_z
        if u < min_u: min_u = u
        if u > max_u: max_u = u
        if z < min_z: min_z = z
        if z > max_z: max_z = z

    for idx, spec in enumerate(stl_specs):
        if isinstance(spec, dict):
            stl_p = Path(spec["path"])
            name = str(spec.get("name") or stl_p.stem)
            col = str(spec.get("color") or palette[idx % len(palette)])
            pos = tuple(spec.get("position", (0.0, 0.0, 0.0)))
            rot = tuple(spec.get("rotation_deg", (0.0, 0.0, 0.0)))
            scl = float(spec.get("scale", 1.0))
        else:
            stl_p = Path(spec)
            name = stl_p.stem
            col = palette[idx % len(palette)]
            pos, rot, scl = (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), 1.0
        if stl_p.suffix.lower() == ".glb":
            segs = _slice_glb_segments(stl_p, plane=plane, plane_offset=plane_offset, offset=pos, rotation_deg=rot, scale=scl)
        else:
            segs = _slice_stl_segments(stl_p, plane=plane, plane_offset=plane_offset, offset=pos, rotation_deg=rot, scale=scl)
        for (u0, z0), (u1, z1) in segs:
            _acc(u0, z0)
            _acc(u1, z1)
        loops, open_segs = _stitch_segments_to_loops(segs)
        sliced_parts.append({"name": name, "color": col, "segments": segs, "loops": loops, "open_segs": open_segs})

    for idx, cm in enumerate(cots_models):
        raw_ref = str(cm.get("path") or cm.get("glb") or cm.get("model") or "")
        mp = Path(raw_ref)
        if not mp.is_file():
            import sys as _sys
            _tools_dir = str(Path(__file__).resolve().parents[1])
            if _tools_dir not in _sys.path:
                _sys.path.insert(0, _tools_dir)
            from fab_models.glb_io import resolve_model_glb as _resolve_glb
            resolved = _resolve_glb(raw_ref)
            if resolved is None:
                raise FileNotFoundError(f"COTS model not found for section slice: {raw_ref}")
            mp = resolved
        name = str(cm.get("name") or f"COTS: {mp.stem}")
        col = str(cm.get("color") or "#059669")
        pos = tuple(cm.get("position", (0.0, 0.0, 0.0)))
        rot = tuple(cm.get("rotation_deg", (0.0, 0.0, 0.0)))
        scl = float(cm.get("scale", 1.0))
        if mp.suffix.lower() == ".glb":
            segs = _slice_glb_segments(mp, plane=plane, plane_offset=plane_offset, offset=pos, rotation_deg=rot, scale=scl)
        else:
            segs = _slice_stl_segments(mp, plane=plane, plane_offset=plane_offset, offset=pos, rotation_deg=rot, scale=scl)
        for (u0, z0), (u1, z1) in segs:
            _acc(u0, z0)
            _acc(u1, z1)
        loops, open_segs = _stitch_segments_to_loops(segs)
        sliced_parts.append({"name": name, "color": col, "segments": segs, "loops": loops, "open_segs": open_segs})

    for b in cots_boxes:
        x0, z0, x1, z1 = b["rect"]
        _acc(x0, z0); _acc(x1, z1)
    for ry in rays:
        _acc(*ry["p0"]); _acc(*ry["p1"])

    if not math.isfinite(min_u):
        min_u, max_u, min_z, max_z = -50.0, 50.0, 0.0, 50.0

    span_u = max(10.0, max_u - min_u)
    span_z = max(10.0, max_z - min_z)
    pad_u_l = max(14.0, span_u * 0.14)
    pad_u_r = max(24.0, span_u * 0.22)
    pad_z_b = max(13.0, span_z * 0.15)
    pad_z_t = max(13.0, span_z * 0.14)
    vu0, vu1 = min_u - pad_u_l, max_u + pad_u_r
    vz0, vz1 = min_z - pad_z_b, max_z + pad_z_t

    header_h = 54.0
    w = max(460.0, (vu1 - vu0) * scale_px_per_mm)
    actual_u_span = w / scale_px_per_mm
    if actual_u_span > (vu1 - vu0):
        extra = (actual_u_span - (vu1 - vu0)) * 0.5
        vu0 -= extra
        vu1 += extra

    legend_pairs = [(p["name"], p["color"]) for p in sliced_parts if p["segments"]]
    legend_rows = _layout_legend_rows(legend_pairs, w)
    legend_h = max(30.0, 14.0 + len(legend_rows) * 20.0)
    plot_h = (vz1 - vz0) * scale_px_per_mm
    h = header_h + plot_h + legend_h

    def su(u: float) -> float:
        return (u - vu0) * scale_px_per_mm

    def sz(z: float) -> float:
        return header_h + (vz1 - z) * scale_px_per_mm

    hd_ratio = span_z / span_u if span_u > 1e-6 else 0.0
    axis_lbl = "Y" if p_lower == "yz" else "X"
    tick_step = _nice_tick_step(max(span_u, span_z))

    elems: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" class="fab-section-svg" width="{w:.0f}" height="{h:.0f}" viewBox="0 0 {w:.1f} {h:.1f}" '
        f'data-plane="{p_lower}" data-offset="{plane_offset:g}" data-axis-u="{axis_lbl}" '
        f'data-vu0="{vu0:.4f}" data-vz1="{vz1:.4f}" data-scale="{scale_px_per_mm:.4f}" data-header-h="{header_h:.1f}" '
        f'style="font-family:-apple-system,BlinkMacSystemFont,PingFang SC,Noto Sans SC,sans-serif;">',
        "<defs>",
        "<style>"
        ".sec-bg{fill:#FBF8F1}"
        ".sec-title{fill:#18181B;font-size:14px;font-weight:700}"
        ".sec-sub{fill:#52525B;font-size:11.5px}"
        ".sec-grid{stroke:#E5E1D8;stroke-width:0.8}"
        ".sec-grid-maj{stroke:#D4CFC3;stroke-width:1.05}"
        ".sec-axis{stroke:#94A3B8;stroke-width:1.2;stroke-dasharray:4,3}"
        ".sec-bed{stroke:#18181B;stroke-width:1.5}"
        ".sec-tick{fill:#71717A;font-size:9.5px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace}"
        ".sec-dim{stroke:#0F766E;stroke-width:1.1}"
        ".sec-dim-txt{fill:#0F766E;font-size:10px;font-weight:700;font-family:ui-monospace,SFMono-Regular,Menlo,monospace}"
        ".sec-legend{fill:#18181B;font-size:10.5px}"
        ".sec-cots-txt{fill:#0F172A;font-size:9.5px;font-weight:700}"
        "</style>",
    ]

    for idx, part in enumerate(sliced_parts):
        col = html.escape(part["color"])
        ang = 45 if idx % 2 == 0 else -45
        elems.append(
            f'<pattern id="fab-hatch-{idx}" width="6" height="6" patternTransform="rotate({ang} 0 0)" patternUnits="userSpaceOnUse">'
            f'<rect width="6" height="6" fill="{col}" fill-opacity="0.14"/>'
            f'<line x1="0" y1="0" x2="0" y2="6" stroke="{col}" stroke-opacity="0.46" stroke-width="1.2"/>'
            f'</pattern>'
        )
    elems.append("</defs>")

    elems.append(f'<rect class="sec-bg" x="0" y="0" width="{w:.1f}" height="{h:.1f}"/>')
    elems.append(f'<text class="sec-title" x="16" y="24">{html.escape(title)}</text>')
    elems.append(
        f'<text class="sec-sub" x="16" y="42">'
        f'True-STL Slice ({axis_lbl}-Z): Span={span_u:.1f} mm · H={span_z:.1f} mm · H/D={hd_ratio:.2f} · Grid={tick_step} mm</text>'
    )

    gu_start = int(math.floor(vu0 / tick_step) * tick_step)
    gu_end = int(math.ceil(vu1 / tick_step) * tick_step)
    gz_start = int(math.floor(vz0 / tick_step) * tick_step)
    gz_end = int(math.ceil(vz1 / tick_step) * tick_step)
    plot_bottom = h - legend_h

    for gu in range(gu_start, gu_end + 1, tick_step):
        px = su(gu)
        if px < 26 or px > w - 8:
            continue
        is_axis = gu == 0
        cls = "sec-axis" if is_axis else ("sec-grid-maj" if gu % (tick_step * 5) == 0 else "sec-grid")
        elems.append(f'<line class="{cls}" x1="{px:.1f}" y1="{header_h:.1f}" x2="{px:.1f}" y2="{plot_bottom:.1f}"/>')
        elems.append(f'<text class="sec-tick" x="{px:.1f}" y="{plot_bottom - 4:.1f}" text-anchor="middle">{gu}</text>')

    for gz in range(gz_start, gz_end + 1, tick_step):
        py = sz(gz)
        if py < header_h + 6 or py > plot_bottom - 12:
            continue
        is_bed = gz == 0
        cls = "sec-bed" if is_bed else ("sec-grid-maj" if gz % (tick_step * 5) == 0 else "sec-grid")
        elems.append(f'<line class="{cls}" x1="26" y1="{py:.1f}" x2="{w:.1f}" y2="{py:.1f}"/>')
        elems.append(f'<text class="sec-tick" x="23" y="{py + 3.5:.1f}" text-anchor="end">{gz}</text>')
        if is_bed:
            elems.append(f'<text class="sec-legend" x="30" y="{py - 4:.1f}" font-size="9.5" font-weight="700">Z=0 Build Plate</text>')

    for b in cots_boxes:
        x0, z0, x1, z1 = b["rect"]
        col = b.get("color", "#059669")
        name = str(b.get("name", "COTS"))
        rx = su(min(x0, x1))
        ry = sz(max(z0, z1))
        rw = abs(x1 - x0) * scale_px_per_mm
        rh = abs(z1 - z0) * scale_px_per_mm
        elems.append(
            f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rh:.1f}" '
            f'fill="{html.escape(col)}" fill-opacity="0.22" stroke="{html.escape(col)}" stroke-width="1.3"/>'
        )
        elems.append(
            f'<text class="sec-cots-txt" x="{rx + rw / 2:.1f}" y="{ry + rh / 2 + 3.5:.1f}" text-anchor="middle">'
            f'{html.escape(name)}</text>'
        )

    for idx, part in enumerate(sliced_parts):
        col = html.escape(part["color"])
        loops = part["loops"]
        open_segs = part["open_segs"]
        if loops:
            path_parts = []
            for loop in loops:
                coords = " ".join(f"{'M' if i == 0 else 'L'}{su(u):.2f},{sz(z):.2f}" for i, (u, z) in enumerate(loop))
                path_parts.append(coords + " Z")
            d_closed = " ".join(path_parts)
            elems.append(
                f'<path d="{d_closed}" fill="url(#fab-hatch-{idx})" fill-rule="evenodd" '
                f'stroke="{col}" stroke-width="1.9" stroke-linejoin="round"/>'
            )
        if open_segs:
            d_open = " ".join(
                f"M{su(u0):.2f},{sz(z0):.2f}L{su(u1):.2f},{sz(z1):.2f}"
                for (u0, z0), (u1, z1) in open_segs
            )
            elems.append(
                f'<path d="{d_open}" fill="none" stroke="{col}" stroke-width="1.9" stroke-linecap="round"/>'
            )

    for ry in rays:
        u0, z0 = ry["p0"]
        u1, z1 = ry["p1"]
        col = ry.get("color", "#DC2626")
        name = str(ry.get("name", "Ray"))
        elems.append(
            f'<line x1="{su(u0):.1f}" y1="{sz(z0):.1f}" x2="{su(u1):.1f}" y2="{sz(z1):.1f}" '
            f'stroke="{html.escape(col)}" stroke-width="2.0" stroke-dasharray="5,3"/>'
        )
        elems.append(
            f'<text x="{(su(u0)+su(u1))/2:.1f}" y="{(sz(z0)+sz(z1))/2 - 5:.1f}" text-anchor="middle" '
            f'font-size="9.5" font-weight="700" fill="{html.escape(col)}">{html.escape(name)}</text>'
        )

    ux0, ux1 = su(min_u), su(max_u)
    zy0, zy1 = sz(max_z), sz(min_z)
    dim_top_y = max(header_h + 14.0, zy0 - 18.0)
    elems.append(f'<line class="sec-dim" x1="{ux0:.1f}" y1="{dim_top_y:.1f}" x2="{ux1:.1f}" y2="{dim_top_y:.1f}"/>')
    elems.append(f'<line class="sec-dim" x1="{ux0:.1f}" y1="{dim_top_y - 4:.1f}" x2="{ux0:.1f}" y2="{zy0:.1f}" stroke-opacity="0.45"/>')
    elems.append(f'<line class="sec-dim" x1="{ux1:.1f}" y1="{dim_top_y - 4:.1f}" x2="{ux1:.1f}" y2="{zy0:.1f}" stroke-opacity="0.45"/>')
    elems.append(f'<text class="sec-dim-txt" x="{(ux0 + ux1) / 2:.1f}" y="{dim_top_y - 4:.1f}" text-anchor="middle">{axis_lbl} = {span_u:.1f} mm</text>')

    dim_right_x = min(w - 16.0, ux1 + 36.0)
    elems.append(f'<line class="sec-dim" x1="{dim_right_x:.1f}" y1="{zy0:.1f}" x2="{dim_right_x:.1f}" y2="{zy1:.1f}"/>')
    elems.append(f'<line class="sec-dim" x1="{ux1:.1f}" y1="{zy0:.1f}" x2="{dim_right_x + 4:.1f}" y2="{zy0:.1f}" stroke-opacity="0.45"/>')
    elems.append(f'<line class="sec-dim" x1="{ux1:.1f}" y1="{zy1:.1f}" x2="{dim_right_x + 4:.1f}" y2="{zy1:.1f}" stroke-opacity="0.45"/>')
    elems.append(
        f'<text class="sec-dim-txt" x="{dim_right_x + 7:.1f}" y="{(zy0 + zy1) / 2:.1f}" '
        f'transform="rotate(90 {dim_right_x + 7:.1f} {(zy0 + zy1) / 2:.1f})" text-anchor="middle">H = {span_z:.1f} mm</text>'
    )

    for r_idx, row in enumerate(legend_rows):
        ly = plot_bottom + 18.0 + r_idx * 20.0
        for lx, name, col in row:
            elems.append(f'<rect x="{lx:.1f}" y="{ly - 9:.1f}" width="10" height="10" rx="2" fill="{html.escape(col)}"/>')
            elems.append(f'<text class="sec-legend" x="{lx + 14:.1f}" y="{ly:.1f}">{html.escape(name)}</text>')

    elems.append("</svg>")
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(elems), encoding="utf-8")
    return out


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="Parametric 2D profile & True-STL cross-section SVG utility (v0.9.1)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ps = sub.add_parser("slice", help="Slice binary STL file(s) or directory into a 1:1 engineering cross-section SVG")
    ps.add_argument("targets", nargs="+", help="STL file(s) or directory containing *.stl")
    ps.add_argument("-o", "--output", required=True, help="Output SVG path (e.g. design/section-yz.svg)")
    ps.add_argument("--plane", choices=("yz", "xz"), default="yz", help="Section plane: yz (X=offset) or xz (Y=offset)")
    ps.add_argument("--offset", type=float, default=0.0, help="Plane offset in mm (default: 0.0)")
    args = ap.parse_args()

    stls: list[Path] = []
    for t in args.targets:
        tp = Path(t)
        if tp.is_dir():
            stls.extend(sorted(tp.glob("*.stl")))
        elif tp.is_file():
            stls.append(tp)
    if not stls:
        print("[ERROR] No STL files found.", file=sys.stderr)
        sys.exit(1)
    out_svg = slice_stls_to_section_svg(stls, args.output, plane=args.plane, plane_offset=args.offset)
    print(f"[FAB-PROFILES] Sliced {len(stls)} STL(s) ({args.plane.upper()} @ {args.offset:g} mm) -> {out_svg}")
