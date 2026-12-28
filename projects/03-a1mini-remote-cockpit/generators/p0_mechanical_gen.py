"""Generate the P0 single printed part for the A1 mini remote cockpit.

P0 (self-use prototype, not for sale) — structure minimalism (user 2026-12-26):
  * NO printed housing shell at all.
  * NO printed front panel.
  * Laser-cut parts are 3 mm plywood (NOT acrylic).
Parts split:
  1. 03-z-pillar-clamp.stl  printed clamp + boom (reuses 04-a1-sleeve-boom)
  Laser (3 mm plywood, NOT acrylic):
    * 03-front-panel.svg    opaque front face (all service openings)
    * 04-zero3-mount.svg    Zero 3 mounting plate (M3 through-holes + slots)
The housing shell, printed fascia, and printed mount frame remain on disk as
the P2 baseline (not deleted).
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

sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tools.fab_cad.primitives import Tri, translate, write_binary_stl
from tools.fab_cad.laser_primitives import _triangulate_polygon_with_holes

Pt2 = tuple[float, float]
Map2 = Callable[[float, float, float], tuple[float, float, float]]

WALL = 3.0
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
) -> None:
    if cap_bottom:
        add_cap(tris, outer, holes, z0, mapper, upward=False)
    if cap_top:
        add_cap(tris, outer, holes, z1, mapper, upward=True)
    add_walls(tris, outer, holes, z0, z1, mapper)


def build_housing() -> list[Tri]:
    """130 x 90 open-top trough (P0).

    Geometry reuses the verified P2 base floor/interior loops (see
    mechanical_gen.build_base) so the triangulator sees the exact same
    non-self-touching contours that already passed dfm_gate.  Changes vs P2:
      * no lid, no boss, no carrier frame boss, no ventilation lintel
      * walls are a plain full-height band 0..85 mm
    Zero 3 rests on foam feet on the floor (P0, no carrier frame).
    """
    from mechanical_gen import add_cap, add_walls, add_prism, orient, rect, mirror_x
    tris: list[Tri] = []
    xyz: Map2 = lambda x, y, z: (x, y, z)
    floor = orient([
        (-65, 42), (-65, 18), (-65, -18), (-65, -45), (-20, -45),
        (20, -45), (65, -45), (65, -18), (65, 18), (65, 42), (62, 42), (-62, 42),
    ])
    interior = orient([
        (-62, 42), (-62, 18), (-62, -18), (-62, -42), (-20, -42),
        (20, -42), (62, -42), (62, -18), (62, 18), (62, 42),
    ])
    u_wall = orient([
        (-65, 42), (-65, 18), (-65, -18), (-65, -45), (-20, -45), (20, -45),
        (65, -45), (65, -18), (65, 18), (65, 42),
        (62, 42), (62, 18), (62, -18), (62, -42), (20, -42),
        (-20, -42), (-62, -42), (-62, -18), (-62, 18), (-62, 42),
    ])
    add_cap(tris, floor, [], 0, xyz, upward=False)   # underside
    add_walls(tris, floor, [], 0, WALL, xyz)          # floor slab edge
    add_cap(tris, interior, [], WALL, xyz, upward=True)  # inner floor
    add_walls(tris, u_wall, [], WALL, 85, xyz)         # plain wall band to 85
    # Top rim: close the shell with a horizontal annulus using the SAME outer
    # (u_wall) and inner (interior) contours so every top edge mates exactly.
    # The cavity stays open from above; the rim is the flat bed-contact face.
    outer_top = orient([
        (-65, 42), (-65, 18), (-65, -18), (-65, -45), (-20, -45), (20, -45),
        (65, -45), (65, -18), (65, 18), (65, 42),
    ])
    inner_top = orient([
        (-62, 42), (-62, 18), (-62, -18), (-62, -42), (-20, -42), (20, -42),
        (62, -42), (62, -18), (62, 18), (62, 42),
    ])
    add_cap(tris, outer_top, [inner_top], 85, xyz, upward=True)
    return tris


def build_fascia() -> list[Tri]:
    """Printed front fascia (Y=0 front, +Y rearward into housing), 130 x 97 x 6.

    Snap-fit: two 4 mm side lugs are part of the SAME outer contour (not separate
    prisms) so the whole panel is one watertight shell.  All service openings
    kept from the verified stage-3 fascia geometry.
    """
    from mechanical_gen import add_prism, orient
    tris: list[Tri] = []
    xyz: Map2 = lambda x, y, z: (x, y, z)
    # Outer contour = 130x97 panel with two lug bumps at the sides.
    panel = orient([
        (-69, 30), (-69, 40), (-65, 40), (-65, 97), (65, 97),
        (65, 40), (69, 40), (69, 30), (65, 30), (65, 0), (-65, 0), (-65, 30),
    ])
    tft_window = rect_c(-38, 55, 29.30, 35.58)
    lens_hole = circle(31, 56, 12.0, 64)
    led_window = rect(-53, 9, -7, 15)
    ec11_hole = circle(10, 14, 4.0, 40)
    usb_window = rect(40, 9, 52, 15)
    openings = [tft_window, lens_hole, led_window, ec11_hole, usb_window]
    add_prism(tris, panel, openings, 0, 6, xyz)
    return tris


def build_z_pillar_clamp() -> list[Tri]:
    """56 x 56 x 20 clamp on the A1 Z pillar with a -Y boom.

    Reuses the stage-3 sleeve/boom geometry (verified watertight).  Bore 50.3 is
    an as-printed allowance to be filed to the measured pillar (W-08); not a
    measured fit.
    """
    from mechanical_gen import build_sleeve_boom  # P2 baseline source (same dir)
    # P0: with_tail=False -> no 6 mm tail strip; pad top (z=3) is a flat seat
    # so 04-horizontal lands directly on it (no 3 mm air gap under the plate).
    return build_sleeve_boom(with_tail=False)


def assert_one_watertight_shell(name: str, tris: list[Tri]) -> None:
    """Reuse the verified P2 assertion (mechanical_gen) verbatim."""
    from mechanical_gen import assert_one_watertight_shell as _a
    _a(name, tris)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=PROJECT_DIR / "design" / "p0")
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    models = [
        # 01-housing.stl intentionally NOT exported in P0: user cut the shell
        # (2026-12-26). The clamp holds the front panel + mount plate directly.
        # build_housing() is kept as the P2 baseline generator but is no longer
        # called from P0.
        # 02-front-panel.stl intentionally NOT exported in P0: the front face
        # is laser-cut only (03-front-panel.svg). build_fascia() is kept as the
        # P2 baseline generator but is no longer called from P0.
        ("03-z-pillar-clamp.stl", build_z_pillar_clamp()),
    ]
    for filename, local_tris in models:
        assert_one_watertight_shell(filename, local_tris)
        out = args.out_dir / filename
        write_binary_stl(out, local_tris, header=f"03-a1mini P0 {filename}")
        print(f"[STL] {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
