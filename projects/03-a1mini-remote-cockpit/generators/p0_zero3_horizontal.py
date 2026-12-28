"""P0 printed Zero 3 horizontal plate (base of the 90-degree L + yaw turntable).

Run:
  py -3 projects/03-a1mini-remote-cockpit/generators/p0_zero3_horizontal.py

User decision (2026-12-27): the vertical component plate can swing left/right
(yaw) to aim the view; friction lock.  This plate carries the turntable:
  * 1 pivot hole at local (0, -34)  (= world (0, -112))
  * 1 arc slot around the pivot, R=14, +/-20 deg (bolt slides in it)
The vertical plate's foot block rides on this plate top (z=9) and is clamped by
the pivot bolt + the lock bolt in the slot.

Layout (local plate coords, origin = plate centre, local +Z = up):
  * plate            : 130 (X) x 124 (Y) x 3 mm, z = 0..3  (X matches the
                       130-wide vertical board so the board never overhangs)
  * 4 Zero3 bosses   : diameter 8 x 5 mm, z = 3..8, Zero3 50 x 45 pattern
                       (Zero3 board centre at local (0, +21.5))
  * boom holes       : 2x dia 3.4 at (+-12, +22) -> world (+-12, -56) = sleeve
                       boom pad_holes (1:1)
  * pivot hole       : 1x dia 3.4 at (0, -34)        -> world (0, -112)
  * arc slot         : annular sector, R=14, +/-20 deg (around pivot)

Assembly (design/p0-assembly.json):
  03 sleeve-boom  pos [0, 0, 0]
  04 horizontal   pos [0, -78, 6]     (world y -128..-28, plate z 6..9)
  05 vertical     pos [0, 0, 0]       (posed STL already in world coords)
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(PROJECT_DIR / "generators") not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR / "generators"))

from mechanical_gen import (
    M3_CLEAR_R,
    add_cap,
    add_walls,
    assert_one_watertight_shell,
    circle,
    rect,
)
from tools.fab_cad.primitives import write_binary_stl

OUT_DIR = PROJECT_DIR / "design" / "p0"
PLATE_NAME = "04-zero3-horizontal"

PLATE_W = 130.0     # X  (matches the 130-wide vertical board: no side overhang)
PLATE_D = 124.0     # Y  (grew to host the yaw turntable at world y=-133.5)
PLATE_T = 3.0
BOSS_R = 4.0
BOSS_H = 5.0

# Zero 3 board centre in plate-local coords (Zero3 board 90 x 54).
ZERO_CX, ZERO_CY = 0.0, 33.5
# Zero 3 M3 hole pattern: centre-to-centre pitch 50 x 45 mm.
ZERO_M3_LOCAL = [(-25.0, -22.5), (25.0, -22.5), (-25.0, 22.5), (25.0, 22.5)]

# Boom mounting holes -> world (+-12, -56) matching sleeve pad_holes.
BOOM_HOLES = [(-12.0, 34.0), (12.0, 34.0)]

# Yaw turntable: pivot hole + arc slot (annular sector around the pivot).
PIVOT = (0.0, -43.5)          # local -> world (0, -133.5)
ARC_R = 14.0                  # bolt radius from pivot (lock bolt at world y=-98)
ARC_HALF_DEG = 22.0           # slot sweep +/-22 deg (usable +/-20 deg)
ARC_WIDTH = 3.4               # slot width (M3 clearance)


def arc_slot(cx: float, cy: float, r: float, half_deg: float,
             width: float, seg: int = 24) -> list[tuple[float, float]]:
    """Annular-sector slot polygon; angle measured from +Y, +/- half_deg."""
    r_in, r_out = r - width / 2.0, r + width / 2.0
    ang = [-half_deg + (2.0 * half_deg) * i / seg for i in range(seg + 1)]
    pts: list[tuple[float, float]] = []
    for a in ang:
        t = math.radians(a)
        pts.append((cx + r_out * math.sin(t), cy + r_out * math.cos(t)))
    for a in reversed(ang):
        t = math.radians(a)
        pts.append((cx + r_in * math.sin(t), cy + r_in * math.cos(t)))
    return pts


PAD = 0.05


def _bbox_of(h):
    xs = [p[0] for p in h]
    ys = [p[1] for p in h]
    return min(xs), max(xs), min(ys), max(ys)


def _bands(y0, y1, cut_holes):
    """Horizontal bands + per-band x cuts, from hole bboxes (padded PAD).

    Returns [(ya, yb, [xcut...]), ...] covering [y0, y1].
    """
    ys = {y0, y1}
    for h in cut_holes:
        b = _bbox_of(h)
        ys.add(round(b[2] - PAD, 6))
        ys.add(round(b[3] + PAD, 6))
    ys = sorted(ys)
    out = []
    for i in range(len(ys) - 1):
        ya, yb = ys[i], ys[i + 1]
        xc = set()
        for h in cut_holes:
            b = _bbox_of(h)
            py0, py1 = round(b[2] - PAD, 6), round(b[3] + PAD, 6)
            if py0 >= ya - 1e-6 and py1 <= yb + 1e-6:
                xc.add(round(b[0] - PAD, 6))
                xc.add(round(b[1] + PAD, 6))
        out.append((ya, yb, sorted(xc)))
    return out


def _emit_tiled_cap(tris, x0, x1, bands, cap_holes, z, mapper, upward):
    """Cap the plate as tiles; each tile holds at most ONE hole.

    NOTE: laser_primitives._triangulate_polygon_with_holes is not reliable
    with several holes in one call (its hole bridges can cross each other
    and the ear-clip then silently covers the holes).  Splitting the cap
    into tiles so that each tile has <=1 hole keeps the triangulation correct.

    To keep seams watertight, every tile's outline is densified with the
    global set of cut coordinates (so neighbouring tiles / bands share the
    exact same edge subdivision).
    """
    padded = []
    for h in cap_holes:
        b = _bbox_of(h)
        padded.append((round(b[0] - PAD, 6), round(b[1] + PAD, 6),
                       round(b[2] - PAD, 6), round(b[3] + PAD, 6), h))

    gx = sorted({v for _, _, xc in bands for v in xc})
    gy = sorted({ya for ya, _, _ in bands} | {yb for _, yb, _ in bands})

    for ya, yb, xc in bands:
        xs = [x0] + xc + [x1]
        for i in range(len(xs) - 1):
            xa, xb = xs[i], xs[i + 1]
            holes = [
                h for px0, px1, py0, py1, h in padded
                if px0 >= xa - 1e-6 and px1 <= xb + 1e-6
                and py0 >= ya - 1e-6 and py1 <= yb + 1e-6
            ]
            if len(holes) > 1:
                raise RuntimeError("tiled cap: more than one hole in a tile")
            xin = [v for v in gx if xa + 1e-9 < v < xb - 1e-9]
            yin = [v for v in gy if ya + 1e-9 < v < yb - 1e-9]
            poly = [(xa, ya)] + [(v, ya) for v in xin] + [(xb, ya)]
            poly += [(xb, v) for v in yin] + [(xb, yb)]
            poly += [(v, yb) for v in reversed(xin)] + [(xa, yb)]
            poly += [(xa, v) for v in reversed(yin)]
            add_cap(tris, poly, holes, z, mapper, upward=upward)


def _densified_ring(x0, x1, y0, y1, gx, gy):
    """Plate outline with vertices matching the tile grid (watertight seams)."""
    xin = [v for v in gx if x0 + 1e-9 < v < x1 - 1e-9]
    yin = [v for v in gy if y0 + 1e-9 < v < y1 - 1e-9]
    pts = [(x0, y0)] + [(v, y0) for v in xin] + [(x1, y0)]
    pts += [(x1, v) for v in yin] + [(x1, y1)]
    pts += [(v, y1) for v in reversed(xin)] + [(x0, y1)]
    pts += [(x0, v) for v in reversed(yin)]
    return pts


def build_zero3_horizontal() -> list[tuple]:
    """Flat 3 mm plate + 4 bosses + boom holes + pivot hole + arc slot."""
    tris: list[tuple] = []
    xyz = lambda x, y, z: (x, y, z)  # noqa: E731

    x0, x1 = -PLATE_W / 2, PLATE_W / 2
    y0, y1 = -PLATE_D / 2, PLATE_D / 2

    bore_circles: list[list[tuple[float, float]]] = []
    boss_centers: list[tuple[float, float]] = []
    for lx, ly in ZERO_M3_LOCAL:
        cx, cy = ZERO_CX + lx, ZERO_CY + ly
        bore_circles.append(circle(cx, cy, M3_CLEAR_R))
        boss_centers.append((cx, cy))

    boom_holes = [circle(x, y, M3_CLEAR_R) for x, y in BOOM_HOLES]
    pivot_hole = circle(PIVOT[0], PIVOT[1], M3_CLEAR_R)
    slot = arc_slot(PIVOT[0], PIVOT[1], ARC_R, ARC_HALF_DEG, ARC_WIDTH)
    boss_outer = [circle(cx, cy, BOSS_R) for cx, cy in boss_centers]

    through = boom_holes + [pivot_hole, slot]

    # Shared tile grid (from through holes + boss_outer; the bore circles are
    # strictly inside the boss_outer bbox so they fit the same tiles).
    bands = _bands(y0, y1, through + boss_outer)
    gx = sorted({v for _, _, xc in bands for v in xc})
    gy = sorted({ya for ya, _, _ in bands} | {yb for _, yb, _ in bands})

    # Bottom cap (z=0): through holes (boom + pivot + arc slot) + Zero3 bores.
    _emit_tiled_cap(tris, x0, x1, bands, through + bore_circles, 0, xyz, upward=False)

    # Plate top cap (z=3): through holes + boss outer circles.
    _emit_tiled_cap(tris, x0, x1, bands, through + boss_outer, PLATE_T, xyz, upward=True)

    # Plate perimeter walls (z=0..3) on the densified outline.
    add_walls(tris, _densified_ring(x0, x1, y0, y1, gx, gy), [], 0, PLATE_T, xyz)

    # Through-hole walls (z=0..3).
    for hole in through:
        add_walls(tris, hole, [], 0, PLATE_T, xyz, outer_ccw=False)

    # Zero3 bore walls run the full height (z=0..8).
    for bore in bore_circles:
        add_walls(tris, bore, [], 0, PLATE_T + BOSS_H, xyz, outer_ccw=False)

    # Boss outer walls (z=3..8) + each boss top cap (z=8) with its bore hole.
    for (cx, cy), bore in zip(boss_centers, bore_circles):
        add_walls(tris, circle(cx, cy, BOSS_R), [], PLATE_T, PLATE_T + BOSS_H, xyz)
        add_cap(tris, circle(cx, cy, BOSS_R), [bore], PLATE_T + BOSS_H, xyz, upward=True)

    return tris


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tris = build_zero3_horizontal()
    assert_one_watertight_shell(PLATE_NAME, tris)

    stl_path = OUT_DIR / f"{PLATE_NAME}.stl"
    write_binary_stl(stl_path, tris, header=f"03-a1mini P0 {PLATE_NAME}")
    print(f"[STL] {stl_path}")

    print("[CHECK] plate world  : x[-65,65] y[-152,-28] z[6,9]  (pos [0,-90,3])")
    print("[CHECK] boom holes   : world (+-12, -56)   <- sleeve pad_holes")
    print("[CHECK] pivot hole   : world (0, -133.5)")
    print("[CHECK] arc slot     : R14, +/-22deg around (0,-133.5); lock bolt at (0,-119.5)")
    print("[CHECK] Zero3 holes  : world x=+-25, y=-79 / -34  (board centre y=-56.5)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
