"""P0 printed component vertical plate with yaw turntable foot (L-joint).

Run:
  py -3 projects/03-a1mini-remote-cockpit/generators/p0_vertical_plate.py

User decision (2026-12-27): the vertical plate can swing left/right (yaw) to
aim the view, friction lock.  Changes vs the fixed 90-degree flange version:
  * bottom flange -> a 40 x 40 foot block centred on the yaw axis (0, -112)
  * foot block has: 1 pivot hole (on the axis) + 1 lock hole at R=14 (+Y)
    -> lock bolt slides in the arc slot of 04-zero3-horizontal
  * friction lock: tighten pivot + lock bolts = fixed; loosen = swing, retighten
  * usable swing: +/-20 deg (04 arc slot is +/-22 deg)

Two STLs are written:
  * design/p0/05-vertical-plate.stl              print pose (board flat on bed,
                                                 foot block stands across the bed)
                                                 -> this is what dfm_gate checks
  * design/p0-posed/05-vertical-plate-posed.stl  assembled pose (standing,
                                                 world coords) -> cockpit 3D view

World (assembled) geometry:
  * vertical board : x +/-64.8, y -113.5..-110.5 (3 mm), z 6..126 (120 high)
  * foot block     : x +/-20,  y -152..-113.5 (38.5 deep), z 6..9 (3 thick)
                     (front edge flush with the 04 horizontal plate front
                      edge at world y=-152: no unsupported overhang)
  * pivot hole     : (0, -133.5), dia 3.4 (through foot)  -> 04 pivot hole
  * lock hole      : (0, -119.5), dia 3.4 (through foot)  -> 04 arc slot
  * 5 apertures in (x, z), board centre z = 69:
        TFT 29.30 x 35.58 @ (-38, 79), camera dia 24 @ (31, 80),
        LED 46 x 6 @ (-30, 29), EC11 dia 8 @ (10, 29), USB 12 x 6 @ (46, 29)

Print pose transform (world -> print):
    x' = x
    y' = z - 66
    z' = -(y + 110.5)
  -> board lies at z' 0..3, y' -60..60; foot block crosses the bed plane
     (needs support, allowed for this P0 print).
"""
from __future__ import annotations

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
    orient,
    rect,
)
from tools.fab_cad.primitives import write_binary_stl

OUT_PRINT = PROJECT_DIR / "design" / "p0"
OUT_POSED = PROJECT_DIR / "design" / "p0-posed"
PLATE_NAME = "05-vertical-plate"

# --- world (assembled) geometry -------------------------------------------
XW = 64.8                    # half width of vertical board (129.6, 0.2 inset)
XF = 20.0                    # half width of foot block (40 wide)
BAND_Y0, BAND_Y1 = -113.5, -110.5   # vertical board thickness span (3 mm)
Z0_W, Z1_W = 6.0, 126.0      # vertical board z span (120 high); sits on 04 top z=6
# Foot block sits entirely in FRONT of the board (y < BAND_Y0), so in print
# pose (board flat) the foot is a standing wall on the board's front band
# (no part of it drops below the bed).
FOOT_Y0, FOOT_Y1 = -152.0, -113.5   # foot block y span (38.5 deep; front flush with 04 plate edge)
FOOT_Z0, FOOT_Z1 = 6.0, 9.0         # foot block z span (3 thick; rides on 04 top z=6)

PIVOT = (0.0, -133.5)        # yaw axis (world) = foot block centre
LOCK = (0.0, -119.5)         # lock bolt (R=14 from pivot, +Y)

# 5 component apertures in (x, z); board centre z = 69.
TFT_CX, TFT_CZ = -38.0, 76.0
TFT_W, TFT_H = 29.30, 35.58
CAM_CX, CAM_CZ, CAM_D = 31.0, 77.0, 24.0
LED_CX, LED_CZ = -30.0, 26.0
LED_W, LED_H = 46.0, 6.0
EC11_CX, EC11_CZ, EC11_D = 10.0, 26.0, 8.0
USB_CX, USB_CZ = 46.0, 26.0
USB_W, USB_H = 12.0, 6.0


def add_y_prism(
    tris: list[tuple],
    outline_xz: list[tuple[float, float]],
    holes_xz: list[list[tuple[float, float]]],
    y0: float,
    y1: float,
    open_bottom_z: float | None = None,
) -> None:
    """Extrude an XZ-plane outline (with holes) along +Y from y0 to y1.

    Uses the orientation-preserving map (u, v, w) -> (u, w, -v) so v = -z is
    passed in; the resulting 3D point is (x=u, y=w, z=-v).
    If open_bottom_z is set, the wall lying on that z plane is omitted
    (fused to the layer below).
    """
    mapper = lambda u, v, w: (u, w, -v)  # noqa: E731  (det = +1)

    outer2 = orient([(x, -z) for x, z in outline_xz])
    holes2 = [orient([(x, -z) for x, z in h], False) for h in holes_xz]

    add_cap(tris, outer2, holes2, y0, mapper, upward=False)
    add_cap(tris, outer2, holes2, y1, mapper, upward=True)

    for ring in [outer2, *holes2]:
        for a, b in zip(ring, ring[1:] + ring[:1]):
            if open_bottom_z is not None:
                za, zb = -a[1], -b[1]
                if abs(za - open_bottom_z) < 1e-9 and abs(zb - open_bottom_z) < 1e-9:
                    continue
            b0, b1 = mapper(*a, y0), mapper(*b, y0)
            t0, t1 = mapper(*a, y1), mapper(*b, y1)
            tris.extend(((b0, b1, t1), (b0, t1, t0)))


def build_vertical_plate_world() -> list[tuple]:
    """World/assembled pose: vertical board + foot block (yaw turntable).

    Layer A (z 6..9): cross footprint = band (x +-64.8, y -113.5..-110.5) UNION
    foot (x +-20, y -152..-113.5).  Exact 3.0 mm thick, same as the board
    above -> no 0.1 lip, no notch.
    Layer B (z 9..126): vertical board xz-prism; its bottom edge is densified
    at x = +-20 so the seam with the cross walls matches vertex-for-vertex.
    """
    tris: list[tuple] = []
    xyz = lambda x, y, z: (x, y, z)  # noqa: E731

    holes_a = [circle(PIVOT[0], PIVOT[1], M3_CLEAR_R),
               circle(LOCK[0], LOCK[1], M3_CLEAR_R)]

    foot_rect = rect(-XF, FOOT_Y0, XF, BAND_Y0)      # x +-20, y -152..-113.5
    # band (x +-64.8, y -113.5..-110.5), with split points at x=+-20 so the
    # band cap shares edges with foot_rect and with the cross outline.
    band_poly = [(-XW, BAND_Y0), (-XF, BAND_Y0), (XF, BAND_Y0), (XW, BAND_Y0),
                 (XW, BAND_Y1), (XF, BAND_Y1), (-XF, BAND_Y1), (-XW, BAND_Y1)]
    cross = [(-XW, BAND_Y0), (-XF, BAND_Y0), (-XF, FOOT_Y0), (XF, FOOT_Y0),
             (XF, BAND_Y0), (XW, BAND_Y0), (XW, BAND_Y1), (XF, BAND_Y1),
             (-XF, BAND_Y1), (-XW, BAND_Y1)]

    # --- layer A bottom (z=6): two caps tiling the cross (foot + band) ---
    add_cap(tris, foot_rect, holes_a, FOOT_Z0, xyz, upward=False)
    add_cap(tris, band_poly, [], FOOT_Z0, xyz, upward=False)

    # outer walls + bolt hole walls (z 6..9)
    add_walls(tris, cross, [], FOOT_Z0, FOOT_Z1, xyz)
    for h in holes_a:
        add_walls(tris, h, [], FOOT_Z0, FOOT_Z1, xyz, outer_ccw=False)

    # --- layer A top (z=9): only the foot part; the band top is interior
    #     (the board continues straight up from z=9) ---
    add_cap(tris, foot_rect, holes_a, FOOT_Z1, xyz, upward=True)

    # --- layer B: vertical board z 9..126 (xz prism), bottom edge densified
    #     at x=+-20 to match the cross-wall top rim ---
    board_xz = [(-XW, FOOT_Z1), (-XF, FOOT_Z1), (XF, FOOT_Z1), (XW, FOOT_Z1),
                (XW, Z1_W), (-XW, Z1_W)]
    apertures_xz = [
        rect(TFT_CX - TFT_W / 2, TFT_CZ - TFT_H / 2,
             TFT_CX + TFT_W / 2, TFT_CZ + TFT_H / 2),
        circle(CAM_CX, CAM_CZ, CAM_D / 2),
        rect(LED_CX - LED_W / 2, LED_CZ - LED_H / 2,
             LED_CX + LED_W / 2, LED_CZ + LED_H / 2),
        circle(EC11_CX, EC11_CZ, EC11_D / 2),
        rect(USB_CX - USB_W / 2, USB_CZ - USB_H / 2,
             USB_CX + USB_W / 2, USB_CZ + USB_H / 2),
    ]
    add_y_prism(tris, board_xz, apertures_xz, BAND_Y0, BAND_Y1,
                open_bottom_z=FOOT_Z1)
    return tris


def world_to_print(tris: list[tuple]) -> list[tuple]:
    """world -> print pose: (x, y, z) -> (x, z - 66, -(y + 110.5))."""
    return [
        tuple((x, z - 66.0, -(y + 110.5)) for (x, y, z) in tri)
        for tri in tris
    ]


def main() -> int:
    OUT_PRINT.mkdir(parents=True, exist_ok=True)
    OUT_POSED.mkdir(parents=True, exist_ok=True)

    world = build_vertical_plate_world()
    assert_one_watertight_shell(PLATE_NAME + "-posed", world)

    posed_path = OUT_POSED / f"{PLATE_NAME}-posed.stl"
    write_binary_stl(posed_path, world, header=f"03-a1mini P0 {PLATE_NAME} (assembled pose)")
    print(f"[STL] {posed_path}")

    printed = world_to_print(world)
    assert_one_watertight_shell(PLATE_NAME, printed)
    print_path = OUT_PRINT / f"{PLATE_NAME}.stl"
    write_binary_stl(print_path, printed, header=f"03-a1mini P0 {PLATE_NAME} (print pose)")
    print(f"[STL] {print_path}")

    print("[CHECK] posed board  : x[-64.8,64.8] y[-113.5,-110.5] z[6,126]")
    print("[CHECK] posed foot   : x[-20,20] y[-152,-113.5] z[6,9]")
    print("[CHECK] pivot/lock   : world (0,-133.5) / (0,-119.5); lock R14 in 04 arc slot")
    print("[CHECK] print pose   : board flat z0..3; foot = standing wall z3..43 on front band")
    return 0


if __name__ == "__main__":
    sys.exit(main())
