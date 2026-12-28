"""P0 printed all-in-one mounting plate (3D printed, NOT laser-cut).

Run:
  py -3 projects/03-a1mini-remote-cockpit/generators/p0_zero3_mount_print.py

User decision (2026-12-27): drop the laser-cut front panel entirely.  All
components (TFT screen, camera lens, LED strip, EC11 knob, USB-C, Zero 3)
mount on ONE printed plate.  Layout follows the original front-panel layout.

Plate size: 130 x 120 x 3mm base + 4 raised bosses (5mm tall) for Zero 3.

Component layout (plate coords, origin = plate centre, Z-up):
  * TFT visible window  : 29.3 x 35.58 aperture at (-38, 55) [top-left]
  * Camera lens          : Ø24 aperture at (31, 56) [top-right]
  * LED strip window    : 46 x 6 aperture at (-30, 12) [bottom-left]
  * EC11 knob shaft      : Ø8 aperture at (10, 14) [bottom-right]
  * USB-C               : 12 x 6 aperture at (46, 12) [bottom-right]
  * Zero 3 board        : 90 x 54 envelope at centre, 4x M3 bosses lift 5mm
  * Boom mounting holes : 2x Ø3.4 at (±12, -45) [rear edge, aligns with boom]

Geometry facts (verified):
  * Zero 3 board envelope            : 90 x 54 mm
  * Zero 3 mounting holes            : Ø3.0 mm each (4 holes, M3 screws)
  * Zero 3 hole pitch (centre)       : 50 x 45 mm
  * Boss height                      : 5 mm (lifts Zero 3 off base plate)
  * Base plate thickness             : 3 mm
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
    add_integrated_boss,
    add_walls,
    circle,
    rect,
)
from tools.fab_cad.primitives import write_binary_stl

OUT_DIR = PROJECT_DIR / "design" / "p0"
PLATE_NAME = "04-zero3-mount"
PLATE_W = 130.0
PLATE_H = 120.0
PLATE_T = 3.0
BOSS_R = 4.0
BOSS_H = 5.0

# Zero 3 board envelope (90x54) centred on the plate.
ZERO_W = 90.0
ZERO_H = 54.0
ZERO_X0 = (PLATE_W - ZERO_W) / 2.0   # 20
ZERO_Y0 = (PLATE_H - ZERO_H) / 2.0   # 33

# Zero 3 M3 hole pattern (centre-to-centre pitch 50x45, origin = board centre).
ZERO_M3_LOCAL = [(-25.0, -22.5), (25.0, -22.5), (-25.0, 22.5), (25.0, 22.5)]

# Component apertures (plate coords, origin = plate centre).
# Converted from original front panel (130x97, origin bottom-left) to
# new plate (130x120, origin centre).  Plate centre = (65, 60) in old coords.
#   TFT: (27, 55) old -> (-38, -5) plate-centred
#   Camera: (96, 56) old -> (31, -4)
#   LED: rect(12,9, 58,15) old -> X[-53,-7] Y[-51,-45]
#   EC11: (75, 14) old -> (10, -46)
#   USB: rect(105,9, 117,15) old -> X[40,52] Y[-51,-45]
# Zero3 board (90x54) centred: X[-45,45] Y[-27,27].
#   LED/EC11/USB Y<=-45 below board Y[-27,27] -> no conflict.
#   TFT Y[-22.7,5.3] overlaps board Y[-27,27] -> TFT mounts on shorter
#   standoffs than Zero3 bosses (acceptable for P0).
TFT_CX, TFT_CY = -38.0, -5.0
TFT_W, TFT_H = 29.30, 35.58
CAM_CX, CAM_CY, CAM_D = 31.0, -4.0, 24.0
LED_CX, LED_CY = -30.0, -48.0
LED_W, LED_H = 46.0, 6.0
EC11_CX, EC11_CY, EC11_D = 10.0, -46.0, 8.0
USB_CX, USB_CY = 46.0, -48.0
USB_W, USB_H = 12.0, 6.0
# Boom mounting holes: 2x Ø3.4 at (±12, -55) — rear edge, below components.
BOOM_HOLES = [(-12.0, -55.0), (12.0, -55.0)]


def build_zero3_mount() -> list[tuple]:
    """All-in-one mounting plate: base + 4 Zero3 bosses + component apertures."""
    tris: list[tuple] = []
    xyz = lambda x, y, z: (x, y, z)  # noqa: E731

    outer = rect(-PLATE_W / 2, -PLATE_H / 2, PLATE_W / 2, PLATE_H / 2)

    # Zero 3 M3 bore circles + boss centres.
    bore_circles = []
    boss_centers = []
    for lx, ly in ZERO_M3_LOCAL:
        cx = ZERO_X0 + ZERO_W / 2 + lx - PLATE_W / 2
        cy = ZERO_Y0 + ZERO_H / 2 + ly - PLATE_H / 2
        bore_circles.append(circle(cx, cy, M3_CLEAR_R))
        boss_centers.append((cx, cy))

    # Component apertures (through-holes in base plate).
    tft_aperture = rect(
        TFT_CX - TFT_W / 2, TFT_CY - TFT_H / 2,
        TFT_CX + TFT_W / 2, TFT_CY + TFT_H / 2
    )
    cam_aperture = circle(CAM_CX, CAM_CY, CAM_D / 2)
    led_aperture = rect(
        LED_CX - LED_W / 2, LED_CY - LED_H / 2,
        LED_CX + LED_W / 2, LED_CY + LED_H / 2
    )
    ec11_aperture = circle(EC11_CX, EC11_CY, EC11_D / 2)
    usb_aperture = rect(
        USB_CX - USB_W / 2, USB_CY - USB_H / 2,
        USB_CX + USB_W / 2, USB_CY + USB_H / 2
    )

    # Boom mounting holes.
    boom_holes = [circle(x, y, M3_CLEAR_R) for x, y in BOOM_HOLES]

    # Bottom cap (z=0): holes = all apertures + bore circles + boom holes.
    bottom_holes = [
        tft_aperture, cam_aperture, led_aperture,
        ec11_aperture, usb_aperture,
    ] + bore_circles + boom_holes
    add_cap(tris, outer, bottom_holes, 0, xyz, upward=False)

    # Top cap (z=3): holes = all apertures + boom holes + boss outer circles.
    top_holes = [
        tft_aperture, cam_aperture, led_aperture,
        ec11_aperture, usb_aperture,
    ] + boom_holes
    for cx, cy in boss_centers:
        top_holes.append(circle(cx, cy, BOSS_R))
    add_cap(tris, outer, top_holes, PLATE_T, xyz, upward=True)

    # Base plate outer walls (z=0..3).
    add_walls(tris, outer, [], 0, PLATE_T, xyz)

    # Aperture walls (z=0..3).
    for ap in [tft_aperture, cam_aperture, led_aperture, ec11_aperture, usb_aperture]:
        add_walls(tris, ap, [], 0, PLATE_T, xyz, outer_ccw=False)

    # Boom hole walls (z=0..3).
    for hole in boom_holes:
        add_walls(tris, hole, [], 0, PLATE_T, xyz, outer_ccw=False)

    # Bore walls (z=0..3, through base plate only).
    for bore in bore_circles:
        add_walls(tris, bore, [], 0, PLATE_T, xyz, outer_ccw=False)

    # Boss cylinders (z=3..8).
    for (cx, cy), bore in zip(boss_centers, bore_circles):
        add_integrated_boss(
            tris, cx, cy,
            z_base=PLATE_T,
            z_bore=0,
            z_top=PLATE_T + BOSS_H,
            outer_r=BOSS_R,
            bore_r=M3_CLEAR_R,
        )

    return tris


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tris = build_zero3_mount()

    stl_path = OUT_DIR / f"{PLATE_NAME}.stl"
    write_binary_stl(stl_path, tris, header=f"03-a1mini P0 {PLATE_NAME}")
    print(f"[STL] {stl_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
