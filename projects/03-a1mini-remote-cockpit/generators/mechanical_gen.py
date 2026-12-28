#!/usr/bin/env python3
"""Stage 3 mechanical STL generator for 03-a1mini-remote-cockpit.

All parts are exported in support-free print orientations, one watertight shell
per binary STL.  Assembly datums and the few first-article fit allowances are
kept here instead of modifying the locked Stage-2 constraint files.

Run from the repository root:
  py -3 projects/03-a1mini-remote-cockpit/generators/mechanical_gen.py
"""
from __future__ import annotations

import argparse
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Callable, Iterable

PROJECT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.fab_cad.primitives import Tri, translate, write_binary_stl
from tools.fab_cad.laser_primitives import _triangulate_polygon_with_holes

Pt2 = tuple[float, float]
Map2 = Callable[[float, float, float], tuple[float, float, float]]

# Nominal structural dimensions (mm).  The 50.3 sleeve bore is an as-printed
# allowance: file/fit it to the measured 50 x 50 pillar top plate; it is NOT a
# claim that the printer or the printed bore has already been measured.
WALL = 3.0
SLEEVE_BORE = 50.3
M3_CLEAR_R = 1.70
M3_PILOT_R = 1.35
M2_PILOT_R = 0.875
CIRCLE_SEGMENTS = 48


def area2(ring: list[Pt2]) -> float:
    return 0.5 * sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1]))


def orient(ring: Iterable[Pt2], ccw: bool = True) -> list[Pt2]:
    pts = list(ring)
    return pts if (area2(pts) >= 0.0) == ccw else list(reversed(pts))


def rect(x0: float, y0: float, x1: float, y1: float) -> list[Pt2]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def rect_c(cx: float, cy: float, sx: float, sy: float) -> list[Pt2]:
    return rect(cx - sx / 2, cy - sy / 2, cx + sx / 2, cy + sy / 2)


def circle(cx: float, cy: float, radius: float, segments: int = CIRCLE_SEGMENTS) -> list[Pt2]:
    return [
        (cx + radius * math.cos(2 * math.pi * i / segments),
         cy + radius * math.sin(2 * math.pi * i / segments))
        for i in range(segments)
    ]


def mirror_x(ring: Iterable[Pt2]) -> list[Pt2]:
    return orient([(-x, y) for x, y in ring])


def densify_axis_aligned(ring: Iterable[Pt2], xcuts: list[float], ycuts: list[float]) -> list[Pt2]:
    pts = list(ring)
    out: list[Pt2] = []
    for a, b in zip(pts, pts[1:] + pts[:1]):
        out.append(a)
        if abs(a[1] - b[1]) < 1e-9:
            for x in sorted(xcuts, reverse=b[0] < a[0]):
                if min(a[0], b[0]) + 1e-9 < x < max(a[0], b[0]) - 1e-9:
                    out.append((x, a[1]))
        elif abs(a[0] - b[0]) < 1e-9:
            for y in sorted(ycuts, reverse=b[1] < a[1]):
                if min(a[1], b[1]) + 1e-9 < y < max(a[1], b[1]) - 1e-9:
                    out.append((a[0], y))
    return out


def point_in_polygon(point: Pt2, ring: list[Pt2]) -> bool:
    x, y = point
    inside = False
    for a, b in zip(ring, ring[1:] + ring[:1]):
        if (a[1] > y) != (b[1] > y):
            hit_x = a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
            if hit_x > x:
                inside = not inside
    return inside


def add_cap(
    tris: list[Tri], outer: list[Pt2], holes: list[list[Pt2]], depth: float,
    mapper: Map2, upward: bool = True,
) -> None:
    outer = orient(outer)
    holes = [orient(h, False) for h in holes]
    verts, faces = _triangulate_polygon_with_holes(outer, holes)
    for ia, ib, ic in faces:
        tri = (mapper(*verts[ia], depth), mapper(*verts[ib], depth), mapper(*verts[ic], depth))
        tris.append(tri if upward else (tri[0], tri[2], tri[1]))


def add_walls(
    tris: list[Tri], outer: list[Pt2], holes: list[list[Pt2]],
    z0: float, z1: float, mapper: Map2, skip_outer_edges: set[int] | None = None,
    outer_ccw: bool = True,
) -> None:
    outer = orient(outer, outer_ccw)
    holes = [orient(h, False) for h in holes]
    skip = skip_outer_edges or set()
    for ring_index, ring in enumerate([outer, *holes]):
        for i, (a, b) in enumerate(zip(ring, ring[1:] + ring[:1])):
            if ring_index == 0 and i in skip:
                continue
            b0, b1 = mapper(*a, z0), mapper(*b, z0)
            t0, t1 = mapper(*a, z1), mapper(*b, z1)
            tris.extend(((b0, b1, t1), (b0, t1, t0)))


def add_prism(
    tris: list[Tri], outer: list[Pt2], holes: list[list[Pt2]],
    z0: float, z1: float, mapper: Map2,
    cap_bottom: bool = True, cap_top: bool = True,
    skip_outer_edges: set[int] | None = None,
) -> None:
    if cap_bottom:
        add_cap(tris, outer, holes, z0, mapper, upward=False)
    if cap_top:
        add_cap(tris, outer, holes, z1, mapper, upward=True)
    add_walls(tris, outer, holes, z0, z1, mapper, skip_outer_edges)


def add_integrated_boss(
    tris: list[Tri], cx: float, cy: float, z_base: float,
    z_bore: float, z_top: float, outer_r: float, bore_r: float,
) -> None:
    """Boss grows from a floor cap that already has the same outer-circle hole."""
    outer = circle(cx, cy, outer_r)
    inner = circle(cx, cy, bore_r)
    xyz: Map2 = lambda x, y, z: (x, y, z)
    add_walls(tris, outer, [], z_base, z_top, xyz)
    add_walls(tris, inner, [], z_bore, z_top, xyz, outer_ccw=False)
    add_cap(tris, inner, [], z_bore, xyz, upward=True)  # blind-bore floor
    add_cap(tris, outer, [inner], z_top, xyz, upward=True)


def radial_union_square_with_corner_circles(
    cx: float, cy: float, half: float, corner_offset: float, radius: float,
) -> list[Pt2]:
    """Star-shaped exact-boundary sampling of the 52.2 pocket + four M2 bores.

    The 52 mm hole pitch puts hole centers on the nominal board outline.  The
    rear pocket and blind pilot bores therefore intentionally merge at the four
    corners instead of leaving impossible sub-millimetre webs.
    """
    centers = [(corner_offset * sx, corner_offset * sy) for sx in (-1, 1) for sy in (-1, 1)]
    angles = {2 * math.pi * i / 24 for i in range(24)}
    for x, y in centers:
        angles.add(math.atan2(y, x) % (2 * math.pi))
        for h, sign in ((half, -1), (half, 1)):
            # Intersections with each square edge become exact polygon vertices.
            dx = x - sign * h
            if abs(dx) <= radius:
                dy = math.sqrt(max(0.0, radius * radius - dx * dx))
                for yy in (y - dy, y + dy):
                    if -half - 1e-8 <= yy <= half + 1e-8:
                        angles.add(math.atan2(yy, sign * h) % (2 * math.pi))
            dy = y - sign * h
            if abs(dy) <= radius:
                dx = math.sqrt(max(0.0, radius * radius - dy * dy))
                for xx in (x - dx, x + dx):
                    if -half - 1e-8 <= xx <= half + 1e-8:
                        angles.add(math.atan2(sign * h, xx) % (2 * math.pi))
    result: list[Pt2] = []
    for a in sorted(angles):
        ca, sa = math.cos(a), math.sin(a)
        tx = half / abs(ca) if abs(ca) > 1e-12 else float("inf")
        ty = half / abs(sa) if abs(sa) > 1e-12 else float("inf")
        distance = min(tx, ty)
        for x, y in centers:
            projection = x * ca + y * sa
            disc = projection * projection - (x * x + y * y - radius * radius)
            if disc >= 0.0:
                hit = projection + math.sqrt(disc)
                if hit > 0.0:
                    distance = max(distance, hit)
        result.append((cx + distance * ca, cy + distance * sa))
    # Remove redundant points on long straight square edges.
    simplified: list[Pt2] = []
    for p in result:
        if len(simplified) >= 2:
            a, b = simplified[-2], simplified[-1]
            cross = (b[0] - a[0]) * (p[1] - b[1]) - (b[1] - a[1]) * (p[0] - b[0])
            if abs(cross) < 1e-8:
                simplified[-1] = p
                continue
        simplified.append(p)
    return orient(simplified)


def build_base() -> list[Tri]:
    """130 x 90 x 97 lower shell; lid adds the final 3 mm to reach H=100."""
    tris: list[Tri] = []
    xyz: Map2 = lambda x, y, z: (x, y, z)
    # Shared vertices at every slab/vent boundary prevent T-junctions.
    floor = orient([  # front fascia supplies the Y=42..45 strip
        (-65, 42), (-65, 18), (-65, -18), (-65, -45), (-20, -45),
        (20, -45), (65, -45), (65, -18), (65, 18), (65, 42), (62, 42), (-62, 42),
    ])
    interior = orient([
        (-62, 42), (-62, 18), (-62, -18), (-62, -42), (-20, -42),
        (20, -42), (62, -42), (62, -18), (62, 18), (62, 42),
    ])
    u_wall = orient([
        (-65, 42), (-65, 18), (-65, -18), (-65, -45), (-20, -45),
        (20, -45), (65, -45), (65, -18), (65, 18), (65, 42),
        (62, 42), (62, 18), (62, -18), (62, -42), (20, -42),
        (-20, -42), (-62, -42), (-62, -18), (-62, 18), (-62, 42),
    ])
    add_cap(tris, floor, [], 0, xyz, upward=False)
    add_walls(tris, floor, [], 0, WALL, xyz)
    add_walls(tris, u_wall, [], WALL, 80, xyz)

    lid_bosses = [(sx * 56, sy * 32) for sx in (-1, 1) for sy in (-1, 1)]
    # Existing PCB board-layout.json: holes (6.35,6.35)/(92.71,69.85),
    # i.e. +/-43.18 x +/-31.75 about the exact 99.06 x 76.20 board centre.
    carrier_bosses = [(sx * 43.18, sy * 31.75) for sx in (-1, 1) for sy in (-1, 1)]
    floor_holes = [circle(x, y, 4.6) for x, y in lid_bosses + carrier_bosses]
    add_cap(tris, interior, floor_holes, WALL, xyz, upward=True)
    for x, y in lid_bosses:
        add_integrated_boss(tris, x, y, WALL, 89, 97, 4.6, 2.0)  # M3 heat-set Ø4.0
    for x, y in carrier_bosses:
        add_integrated_boss(tris, x, y, WALL, 5, 9, 4.6, M3_PILOT_R)

    # Three open-top ventilation slots avoid unsupported horizontal lintels.
    left_slot = rect(-65, -18, -62, 18)
    back_slot = rect(-20, -45, 20, -42)
    for slot in (left_slot, mirror_x(left_slot), back_slot):
        add_cap(tris, slot, [], 80, xyz, upward=True)
    rear_left = orient([(-65, -18), (-65, -45), (-20, -45), (-20, -42), (-62, -42), (-62, -18)])
    upper_regions = [
        rear_left, mirror_x(rear_left),
        rect(-65, 18, -62, 42), rect(62, 18, 65, 42),
    ]
    for region in upper_regions:
        add_prism(tris, region, [], 80, 97, xyz, cap_bottom=False, cap_top=True)
    return tris


def lid_spigots() -> list[list[Pt2]]:
    rear = orient([
        (-61.7, -37), (-61.7, -41.7), (61.7, -41.7), (61.7, -37),
        (58.7, -37), (58.7, -38.7), (-58.7, -38.7), (-58.7, -37),
    ])
    return [
        rect(58.7, -27, 61.7, 27),
        rect(-61.7, -27, -58.7, 27),
        rear,
    ]


def build_lid() -> list[Tri]:
    """Printed top-face down; assembled at Z=97..100 with a 5 mm spigot."""
    tris: list[Tri] = []
    xyz: Map2 = lambda x, y, z: (x, y, z)
    lock_xy = [(sx * 56, sy * 32) for sx in (-1, 1) for sy in (-1, 1)]
    # Two extra screws positively retain the fascia tabs at assembly Y=28.
    fascia_xy = [(-45, 28), (45, 28)]
    screw_xy = lock_xy + fascia_xy
    screw_holes = [circle(x, y, M3_CLEAR_R) for x, y in screw_xy]
    spigots = lid_spigots()

    # The general ear-clipper can create a repeated bridge when six circular
    # holes and three concave contact holes share one large face.  Partition on
    # feature-aligned grid lines instead: each exposed cell has <=1 round hole,
    # and cells wholly covered by a spigot have no internal interface face.
    xcuts = [-65, -61.7, -58.7, -50, -40, 40, 50, 58.7, 61.7, 65]
    ycuts = [-45, -41.7, -38.7, -37, -34, -30, -27, 27, 30, 34, 45]
    plate = densify_axis_aligned(rect(-65, -45, 65, 45), xcuts, ycuts)
    add_walls(tris, plate, screw_holes, 0, WALL, xyz)
    for xa, xb in zip(xcuts, xcuts[1:]):
        for ya, yb in zip(ycuts, ycuts[1:]):
            cell = rect(xa, ya, xb, yb)
            center = ((xa + xb) / 2, (ya + yb) / 2)
            cell_holes = [circle(x, y, M3_CLEAR_R) for x, y in screw_xy
                          if xa < x < xb and ya < y < yb]
            add_cap(tris, cell, cell_holes, 0, xyz, upward=False)
            if not any(point_in_polygon(center, spigot) for spigot in spigots):
                add_cap(tris, cell, cell_holes, WALL, xyz, upward=True)
    for spigot in spigots:
        detailed = densify_axis_aligned(spigot, xcuts, ycuts)
        add_prism(tris, detailed, [], WALL, 8, xyz, cap_bottom=False, cap_top=True)
    return tris


def build_fascia() -> list[Tri]:
    """Front-face-down panel: X=assembly X, Y=assembly Z, Z=rearward depth.

    EC11 Ø8 and USB-C 12 x 6 are conservative service apertures, NOT measured
    connector data.  Verify bushing/anti-rotation and plug overmould before the
    first article.  The continuous 46 x 6 light-guide opening does not assume an
    unmeasured WS2812 pitch.  TFT fixing-hole pitch is likewise not invented;
    its 34.4 x 56.4 rear pocket supplies repeatable edge positioning.
    """
    tris: list[Tri] = []
    xyz: Map2 = lambda x, y, z: (x, y, z)
    front = rect(-65, 0, 65, 97)
    rear = rect(-62, 3, 62, 96)

    tft_window = rect_c(-38, 55, 29.30, 35.58)
    lens_hole = circle(31, 56, 12.0, 64)
    led_window = rect(-53, 9, -7, 15)
    ec11_hole = circle(10, 14, 4.0, 40)
    usb_window = rect(40, 9, 52, 15)
    # Keep this order exactly paired with recesses below (camera, TFT, LED, EC11, USB-C).
    through = [lens_hole, tft_window, led_window, ec11_hole, usb_window]

    camera_recess = radial_union_square_with_corner_circles(31, 56, 26.1, 26.0, M2_PILOT_R)
    tft_recess = rect_c(-38, 55, 34.4, 56.4)
    led_recess = rect(-57, 6, -3, 18)
    ec11_recess = rect(3, 7, 17, 21)
    usb_recess = rect(37, 5, 55, 19)
    recesses = [camera_recess, tft_recess, led_recess, ec11_recess, usb_recess]

    add_cap(tris, front, through, 0, xyz, upward=False)
    add_walls(tris, front, through, 0, 3, xyz)
    # Exposed step around the tongue, then the five recessed pocket floors.
    add_cap(tris, front, [rear], 3, xyz, upward=True)
    for recess, hole in zip(recesses, through):
        add_cap(tris, recess, [hole], 3, xyz, upward=True)

    tab_contacts = [rect(-50, 87, -40, 95), rect(40, 87, 50, 95)]
    add_walls(tris, rear, recesses, 3, 7, xyz)
    add_cap(tris, rear, recesses + tab_contacts, 7, xyz, upward=True)

    # Integral 10 x 18 x 8 mm M3 pilot ears.  Small horizontal Ø2.7 bores are
    # printable without support; the ears positively lock the fascia to the lid.
    for xc in (-45, 45):
        tab = rect(7, xc - 5, 25, xc + 5)  # coordinates are (depth, X)
        pilot = circle(17, xc, M3_PILOT_R, 40)
        tab_map: Map2 = lambda depth, x, vertical: (x, vertical, depth)
        add_cap(tris, tab, [pilot], 87, tab_map, upward=False)
        add_cap(tris, tab, [pilot], 95, tab_map, upward=True)
        # Last outer edge is depth=7, the shared fascia contact face.
        add_walls(tris, tab, [pilot], 87, 95, tab_map, skip_outer_edges={3})
    return tris


def build_sleeve_boom(with_tail: bool = True) -> list[Tri]:
    """Top-down 56 x 56 x 20 sleeve with a -Y boom and two-hole mounting pad.

    with_tail=False (P0): drop the 6 mm-wide tail strip (z 3..6) that used to
    stand above the pad, so the pad top (z=3) is a clean flat face for the
    horizontal plate to sit on directly (no 3 mm air gap under the plate).
    """
    tris: list[Tri] = []
    xyz: Map2 = lambda x, y, z: (x, y, z)
    cap = orient([
        (-28, 28), (-28, -28), (-3, -28), (-3, -44.5), (-23, -44.5),
        (-23, -67.5), (23, -67.5), (23, -44.5), (3, -44.5), (3, -28),
        (28, -28), (28, 28), (10, 28), (-10, 28),
    ])
    pad_holes = [circle(-12, -56, M3_CLEAR_R), circle(12, -56, M3_CLEAR_R)]
    add_cap(tris, cap, pad_holes, 0, xyz, upward=False)
    add_walls(tris, cap, pad_holes, 0, 3, xyz)

    inner = 25.15  # 50.3 / 2; residual side walls are (56-50.3)/2 = 2.85 mm.
    c_wall = orient([
        (-28, 28), (-28, -28), (-3, -28), (3, -28), (28, -28), (28, 28),
        (10, 28), (10, inner), (inner, inner), (inner, -inner),
        (-inner, -inner), (-inner, inner), (-10, inner), (-10, 28),
    ])
    c_with_tail = orient([
        (-28, 28), (-28, -28), (-3, -28), (-3, -44.5), (-3, -64.5),
        (3, -64.5), (3, -44.5), (3, -28),
        (28, -28), (28, 28), (10, 28), (10, inner), (inner, inner),
        (inner, -inner), (-inner, -inner), (-inner, inner), (-10, inner), (-10, 28),
    ])
    cavity_floor = orient([
        (-inner, -inner), (inner, -inner), (inner, inner), (10, inner),
        (10, 28), (-10, 28), (-10, inner), (-inner, inner),
    ])
    pad_step = orient([
        (-23, -44.5), (-23, -67.5), (23, -67.5), (23, -44.5),
        (3, -44.5), (3, -64.5), (-3, -64.5), (-3, -44.5),
    ])
    add_cap(tris, cavity_floor, [], 3, xyz, upward=True)
    if with_tail:
        add_cap(tris, pad_step, pad_holes, 3, xyz, upward=True)
        add_walls(tris, c_with_tail, [], 3, 6, xyz)
        add_walls(tris, c_wall, [], 6, 20, xyz)
        tail_top = densify_axis_aligned(rect(-3, -64.5, 3, -28), [], [-64.5, -44.5, -28])
        add_cap(tris, tail_top, [], 6, xyz, upward=True)
    else:
        # P0: no tail -> clean flat pad top (z=3) for the horizontal plate;
        # sleeve ring runs 3..20 at once.  Cap = neck (x +-3, y -28..-44.5)
        # UNION pad (x +-23, y -44.5..-67.5), with the two pad holes.
        no_tail_top = orient([
            (-3, -28), (-3, -44.5), (-23, -44.5), (-23, -67.5),
            (23, -67.5), (23, -44.5), (3, -44.5), (3, -28),
        ])
        add_cap(tris, no_tail_top, pad_holes, 3, xyz, upward=True)
        add_walls(tris, c_wall, [], 3, 20, xyz)
    add_cap(tris, c_wall, [], 20, xyz, upward=True)
    return tris


def build_zero3_mount_frame() -> list[Tri]:
    """99.06 x 76.2 carrier-compatible frame with derived Zero-3 hole pattern.

    Zero origin in carrier coordinates is (35.10,13.82), derived from JP1.1 and
    the locked 3.0/6.5 header offsets.  Its official 53 x 48 M3 pattern therefore
    maps to X=-10.93/42.07, Y=-20.78/27.22 here.  All Zero holes are Ø3.4 for
    metal M3 standoffs; their length/header stack remains W-07 first-article
    verification, so no fictitious plastic standoff height is introduced.
    """
    tris: list[Tri] = []
    xyz: Map2 = lambda x, y, z: (x, y, z)
    outer = rect(-49.53, -38.1, 49.53, 38.1)
    vent = rect(-30, -15, 34, 15)
    carrier_holes = [circle(sx * 43.18, sy * 31.75, M3_CLEAR_R) for sx in (-1, 1) for sy in (-1, 1)]
    zero_holes = [circle(x, y, M3_CLEAR_R) for x in (-10.93, 42.07) for y in (-20.78, 27.22)]
    add_prism(tris, outer, [vent] + carrier_holes + zero_holes, 0, 3, xyz)
    return tris


def assert_one_watertight_shell(name: str, tris: list[Tri]) -> None:
    def q(p: tuple[float, float, float]) -> tuple[int, int, int]:
        return tuple(round(v * 10000) for v in p)

    edges: Counter = Counter()
    directed: Counter = Counter()
    parent: dict[tuple[int, int, int], tuple[int, int, int]] = {}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        parent.setdefault(a, a)
        parent.setdefault(b, b)
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    volume = 0.0
    for a, b, c in tris:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        cross = (uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)
        if math.sqrt(sum(v * v for v in cross)) < 1e-8:
            raise ValueError(f"{name}: degenerate triangle")
        volume += (a[0] * (b[1] * c[2] - b[2] * c[1])
                   + a[1] * (b[2] * c[0] - b[0] * c[2])
                   + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
        qa, qb, qc = q(a), q(b), q(c)
        union(qa, qb)
        union(qb, qc)
        for u, v in ((qa, qb), (qb, qc), (qc, qa)):
            edges[tuple(sorted((u, v)))] += 1
            directed[(u, v)] += 1
    components = len({find(p) for p in parent})
    open_list = [edge for edge, count in edges.items() if count == 1]
    open_edges = len(open_list)
    over_list = [edge for edge, count in edges.items() if count > 2]
    over_two = len(over_list)
    mismatch = sum(count != directed.get((b, a), 0) for (a, b), count in directed.items())
    if components != 1 or open_edges or over_two or mismatch or volume <= 0:
        raise ValueError(
            f"{name}: components={components}, open={open_edges}, over2={over_two}, "
            f"winding={mismatch}, signed_volume={volume:.3f} mm^3, open_examples={open_list[:6]}, "
            f"over_examples={over_list[:4]}"
        )
    print(f"[MESH] {name}: 1 shell, 0 open, 0 non-manifold, 0 winding errors, {len(tris)} tris")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=PROJECT_DIR / "design" / "exports")
    parser.add_argument("--assembly-dir", type=Path, default=PROJECT_DIR / "design" / "assembly")
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.assembly_dir.mkdir(parents=True, exist_ok=True)

    models = [
        ("01-base-shell.stl", build_base(), (0, 0, 0)),
        ("02-locking-lid.stl", build_lid(), (160, 0, 0)),
        ("03-front-fascia.stl", build_fascia(), (-160, -48.5, 0)),
        ("04-a1-sleeve-boom.stl", build_sleeve_boom(), (0, 150, 0)),
        ("05-zero3-mount-frame.stl", build_zero3_mount_frame(), (160, 120, 0)),
    ]
    for filename, local_tris, offset in models:
        assert_one_watertight_shell(filename, local_tris)
        out = args.out_dir / filename
        write_binary_stl(out, translate(local_tris, *offset), header=f"03-a1mini Stage3 {filename}")
        print(f"[STL] {out}")
    # Same-source assembly coordinates: Z up, box front Y=45, fascia front Y=0.
    # The separate assembly_json places fascia/laser at Y=45 and the carrier frame at Z=9.
    def map_tris(tris: list[Tri], fn: Map2, flip: bool = False) -> list[Tri]:
        mapped = [(fn(*a), fn(*b), fn(*c)) for a, b, c in tris]
        return [(a, c, b) for a, b, c in mapped] if flip else mapped

    assembly_models = [
        ("01-base-shell.stl", models[0][1]),
        ("02-locking-lid.stl", map_tris(models[1][1], lambda x, y, z: (x, y, 100 - z), flip=True)),
        ("03-front-fascia.stl", map_tris(models[2][1], lambda x, y, z: (x, -z, y))),
        ("04-a1-sleeve-boom.stl", models[3][1]),
        ("05-zero3-mount-frame.stl", models[4][1]),
    ]
    for filename, tris in assembly_models:
        assert_one_watertight_shell(f"assembly/{filename}", tris)
        out = args.assembly_dir / filename
        write_binary_stl(out, tris, header=f"03-a1mini Stage3 assembly {filename}")
        print(f"[STL-ASSEMBLY] {out}")
    print("NOTE: EC11/USB-C fit, 50.3->50.0 sleeve filing, connector/header stack and COTS clearance require first-article verification.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
