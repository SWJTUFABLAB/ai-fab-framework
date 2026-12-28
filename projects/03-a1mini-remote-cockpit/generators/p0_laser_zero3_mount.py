"""P0 laser-cut Zero 3 mounting plate (3 mm plywood).

Run:
  py -3 projects/03-a1mini-remote-cockpit/generators/p0_laser_zero3_mount.py

Why this exists: P0 structure is minimal (user 2026-12-26) — no printed
housing shell.  Zero 3 mounts on a 3 mm plywood plate that bolts directly to
the Z-pillar clamp boom via M3 screws.  26pin / 13pin headers get clearance
slots so dupont wires can exit toward the front of the housing.

Geometry facts (from the P2 verified carrier-derived pattern + user 2026-12-27 clarification):
  * Zero 3 board envelope            : 90 x 54 mm
  * Zero 3 mounting holes            : Ø3.0 mm each (4 holes, M3 screws)
  * Zero 3 hole pitch (CENTRE-to-centre): 50 x 45 mm
    NOTE: the official "53 x 48" spec is OUTER-EDGE-to-OUTER-EDGE (includes
    both hole radii: 53 - 2*1.5 = 50, 48 - 2*1.5 = 45).  User measured the
    board on 2026-12-27 and confirmed the centre-to-centre pitch is 50 x 45.
  * Zero 3 local M3 hole centres    : (-25.0, -22.5) / (+25.0, -22.5) /
                                       (-25.0, +22.5) / (+25.0, +22.5)
                                       (origin = board centre)
  * Plate outer size                : 122 x 82 mm
  * Screw holes                     : Ø3.2 mm through-hole at the 4 M3 centres
                                       (0.2 mm clearance over Ø3.0 board holes;
                                       user provides M3 screws)
Material: 3 mm plywood (NOT acrylic).  Kerf / thickness stay nominal (W-02).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.fab_cad.laser_primitives import (
    export_panels_to_svg,
    extrude_panel_to_stl,
)

OUT_DIR = PROJECT_DIR / "design" / "laser-cut"
PLATE_NAME = "04-zero3-mount"
PLATE_W = 122.0
PLATE_H = 82.0
PLATE_T = 3.0

# Zero 3 board envelope (90x54) centred on the plate.
ZERO_W = 90.0
ZERO_H = 54.0
ZERO_X0 = (PLATE_W - ZERO_W) / 2.0   # 16
ZERO_Y0 = (PLATE_H - ZERO_H) / 2.0   # 14

# Zero 3 M3 hole pattern in board-local coords.
# CENTRE-to-centre pitch is 50 x 45 mm (NOT 53 x 48 — that is outer-edge-to-
# outer-edge, includes both hole radii of Ø3.0).  Origin = board centre.
ZERO_M3_LOCAL = [(-25.0, -22.5), (25.0, -22.5), (-25.0, 22.5), (25.0, 22.5)]


def build_panels() -> list[dict]:
    # Inner cuts (blue): M3 screw through-holes + header clearance slots.
    # We model M3 holes as Ø3.2 through-holes (cut, NOT engrave) so Zero 3
    # can be screwed down; the board outline stays engraved as a reference.
    holes = []  # inner cuts: screw holes + header slots
    engraving = []  # green: board outline reference only

    # Board outline reference (engrave, green dashed-rectangle)
    engraving.append({
        "points_mm": [
            [ZERO_X0, ZERO_Y0],
            [ZERO_X0 + ZERO_W, ZERO_Y0],
            [ZERO_X0 + ZERO_W, ZERO_Y0 + ZERO_H],
            [ZERO_X0, ZERO_Y0 + ZERO_H],
        ]
    })

    # M3 through-holes (cut, blue): Ø3.2 at the 4 mounting centres.
    # Zero 3 local M3 pitch is 50 x 45 (centre-to-centre); origin = board centre.
    for lx, ly in ZERO_M3_LOCAL:
        cx = ZERO_X0 + ZERO_W / 2.0 + lx
        cy = ZERO_Y0 + ZERO_H / 2.0 + ly
        holes.append({
            "cx_mm": cx,
            "cy_mm": cy,
            "d_mm": 3.2,  # M3 screw clearance hole
        })

    # Header clearance slots (inner cut, blue): 26pin and 13pin rows.
    # Zero 3 26pin header is 6.5 mm from the board top edge (per PRD verified
    # spec).  Slot must clear the header WITHOUT overlapping the M3 mounting
    # holes (which sit at y=±22.5 from board centre, i.e. 4.5 mm from top/bottom
    # edge).  Header slot y-range = [board_top - 6.5 - 5.08, board_top - 6.5]
    # = [56.42, 61.5] in board coords; mounting hole bottom edge = 63.5 - 1.6
    # = 61.9 mm -> 0.4 mm clearance (just enough).
    # 26pin: 26 x 2.54 = 66.04 mm long, 5.08 mm wide (2 rows).
    slot_26_y = ZERO_Y0 + ZERO_H - 6.5 - 5.08  # 56.42 (bottom edge of slot)
    slot_26_x = ZERO_X0 + (ZERO_W - 66.04) / 2.0
    holes.append({
        "outline_mm": [
            [slot_26_x, slot_26_y],
            [slot_26_x + 66.04, slot_26_y],
            [slot_26_x + 66.04, slot_26_y + 5.08],
            [slot_26_x, slot_26_y + 5.08],
        ]
    })
    # 13pin: 13 x 2.54 = 33.02 mm long (vertical), 5.08 mm wide (horizontal).
    # PRD: "13pin#13 距上边 6.5 mm" -> 13pin is vertical on the board, #13 at
    # the TOP (6.5 mm below board top edge), #1 at the BOTTOM.
    # In panel coords:
    #   board top edge    = ZERO_Y0 + ZERO_H = 14 + 54 = 68
    #   board bottom edge = ZERO_Y0 = 14
    #   #13 centre y      = 68 - 6.5 = 61.5
    #   #1 centre y       = 61.5 + (13-1)*2.54 = 61.5 + 30.48 = 91.98
    #   slot y range      = [#13 - 2.54/2, #1 + 2.54/2] = [60.23, 93.25]
    #   but panel plate height is 82 -> slot y must stay within [0, 82].
    #   93.25 > 82 -> slot would pierce the top edge!  Fix: the slot is only
    #   needed for wire clearance; shorten it to fit within the plate.
    #   Actually #13 is at y=61.5 (near top), #1 at y=91.98 (near bottom).
    #   The slot spans [60.23, 93.25] in panel coords.  Plate top edge = 92
    #   (panel y=0..82 with origin at panel y_mm=10).  Wait: panel y_mm=10,
    #   so panel physical Y range = [10, 92].  Slot y=93.25 > 92 -> pierces
    #   top edge by 1.25 mm.  Solution: shift slot down by 1.25 mm, or
    #   shorten to [60.23, 92] (drop last 1.25 mm — acceptable, the header
    #   is 33.02 mm but we only need wire clearance for the rows actually
    #   used; P0 uses pins 1-4 only for camera).
    #   Simpler: clamp slot bottom to plate top edge.
    slot_13_x = ZERO_X0  # 16
    slot_13_top_y = ZERO_Y0 + ZERO_H - 6.5 - 2.54 / 2.0  # 60.23
    slot_13_bottom_y = slot_13_top_y + 33.02  # 93.25 — too tall
    # Clamp to plate height (panel physical Y = [0, PLATE_H] in panel-local
    # coords; but panel y_mm=10 shifts it.  Use panel-local coords: slot
    # y must be in [0, PLATE_H] = [0, 82]).
    # Recompute in panel-local coords (subtract panel y_mm=10):
    #   slot_13_top_y_local = 60.23 - 10 = 50.23
    #   slot_13_bottom_y_local = 93.25 - 10 = 83.25 > 82
    # Clamp bottom to 82:
    slot_13_bottom_y_local = PLATE_H  # 82
    slot_13_top_y_local = slot_13_bottom_y_local - 33.02  # 48.98
    holes.append({
        "outline_mm": [
            [slot_13_x, slot_13_top_y_local],
            [slot_13_x + 5.08, slot_13_top_y_local],
            [slot_13_x + 5.08, slot_13_bottom_y_local],
            [slot_13_x, slot_13_bottom_y_local],
        ]
    })

    panel = {
        "name": PLATE_NAME,
        "part_id": "L4",
        "subassembly": "a1mini-zero3",
        "x_mm": 10.0,
        "y_mm": 10.0,
        "w_mm": PLATE_W,
        "h_mm": PLATE_H,
        "holes": holes,
        "engraving": engraving,
    }
    return [panel]


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    panels = build_panels()

    svg_path = OUT_DIR / f"{PLATE_NAME}.svg"
    summary = export_panels_to_svg(panels, [PLATE_W + 20.0, PLATE_H + 20.0], svg_path, auto_label=False)
    print(f"[SVG] {svg_path}")

    stl_path = OUT_DIR / f"{PLATE_NAME}.stl"
    stl_summary = extrude_panel_to_stl(panels[0], PLATE_T, stl_path)
    print(f"[STL] {stl_path}")

    report = {
        "svg": str(svg_path.name),
        "stl": str(stl_path.name),
        "panel_w_mm": PLATE_W,
        "panel_h_mm": PLATE_H,
        "panel_t_mm": PLATE_T,
        "zero3_board_mm": [ZERO_W, ZERO_H],
        "m3_hole_d_mm": 3.2,
        "m3_hole_pitch_mm": [50.0, 45.0],
        "m3_hole_pitch_outer_edge_mm": [53.0, 48.0],
        "m3_board_hole_d_mm": 3.0,
        "m3_hole_centres_local": ZERO_M3_LOCAL,
        "header_slots_mm": {"26pin": [66.04, 5.08], "13pin": [33.02, 5.08]},
        "svg_summary": summary,
        "stl_summary": stl_summary,
    }
    report_path = OUT_DIR / f"p0-{PLATE_NAME}.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"[JSON] {report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
