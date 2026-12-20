#!/usr/bin/env python3
"""EXP-0107: Track C 1-Sheet A4 Smooth-Wave + Living-Hinge Nightlight (Pure Python stdlib).

End-to-end validation benchmark for the RES-0023 / LSN-0036 Step A1 & A2 upgrades:
  - Track C (prototype-locked parametric CAD) fitting 9 panels onto 1x A4 (300x200 mm)
  - Separate 3-layer laminated electronics plinth (zero Notch-Intersects-Hole risk)
  - Smooth Catmull-Rom spline organic wave ribs (zero jagged low-vertex polygons)
  - Parallel 75 deg oblique CofiFab cross-ribs in 3D: s = t*(|cos(a)|+1)/sin(a) with 0.00 mm slot-centerline error
  - 3-slot cross-rib with kerf-tolerant SpringFit center cantilever-spring slot + 2 outer CofiFab oblique slots
  - Zero-kerf living-hinge rear service panel seated flush at rear of plinth with zero rib collision
  - Roadkill subassembly-grouped nesting + auto-engraved labels
  - 2D -> 3D SSOT watertight STL assembly + interactive offline cockpit
  - Automated verification via 3D mating/clearance audit, audit_waffle_assembly(), laser_gate.py, and stl_gate.py
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.fab_cad.laser_primitives import (  # noqa: E402
    audit_waffle_assembly,
    cofifab_oblique_slot_width_mm,
    compute_sheet_nesting_plan,
    export_panels_to_stl_ssot,
    export_panels_to_svg,
    extrude_panel_to_stl,
    laminated_layer_panel_spec,
    living_hinge_pattern_spec,
    sample_catmull_rom_spline,
    springfit_slot_panel_spec,
    waffle_rib_panel_spec,
)
from tools.fab_cockpit.build_cockpit import compile_cockpit  # noqa: E402
from tools.fab_gates.laser_gate import check_svg_only  # noqa: E402
from tools.fab_gates.stl_gate import check_stl_watertight  # noqa: E402


EXP_DIR = Path(__file__).resolve().parent
EXPORTS_DIR = EXP_DIR / "exports"
GUIDE_DIR = EXP_DIR / "guide"

THICKNESS_MM = 3.0
KERF_MM = 0.15
BED_A4_MM = (300.0, 200.0)

# Shared parametric datum coordinates (all 3D placements & 2D slots derived from this single source)
PLINTH_W_MM = 90.0
PLINTH_D_MM = 52.0
PLINTH_Z_TOP_MM = 9.0  # 3 layers x 3.0 mm

RIB_X_OFFSET_MM = 3.0
RIB_X_W_MM = 84.0  # X in [3.0, 87.0]
RIB_X_Y_CENTERS_MM = (11.0, 25.0, 40.0)  # All strictly inside plinth Y in [0, 52]

CROSS_RIB_W_MM = 46.0
CROSS_RIB_H_MM = 36.0  # Z in [9.0, 45.0]
SLOT_DEPTH_MM = 18.0   # 18.0 (bottom) + 18.0 (top) == 36.0 mm == CROSS_RIB_H_MM -> exact Z=9.0 flush seating

RIB_Y_ANGLE_DEG = 75.0
RIB_Y1_CENTER_XY = (27.0, 25.0)  # Parallel 75 deg oblique cross-rib #1 (CofiFab 3-slot)
RIB_Y2_CENTER_XY = (63.0, 25.0)  # Parallel 75 deg oblique cross-rib #2 (CofiFab + center SpringFit)


def _build_spline_wave_rib(
    name: str,
    width_mm: float,
    crest_offsets: tuple[float, float, float, float, float],
    slot_specs: tuple[tuple[float, float], ...],
    slot_depth_mm: float = SLOT_DEPTH_MM,
) -> dict[str, Any]:
    """Build a longitudinal wave rib with a smooth Catmull-Rom top edge and per-slot angle-matched bottom slots."""
    chamfer = 0.6
    xs = [0.0, width_mm * 0.25, width_mm * 0.5, width_mm * 0.75, width_mm]
    ctrl = [[x, y] for x, y in zip(xs, crest_offsets)]
    top_curve = sample_catmull_rom_spline(ctrl, samples_per_segment=8, closed=False, alpha=0.5)

    outline: list[list[float]] = [list(p) for p in top_curve]
    outline.append([width_mm, 0.0])
    resolved_slots: list[dict[str, Any]] = []
    for pos, angle_deg in sorted(slot_specs, key=lambda item: item[0], reverse=True):
        calc = cofifab_oblique_slot_width_mm(THICKNESS_MM, angle_deg, kerf_mm=KERF_MM, model="cofifab")
        hw = calc["drawn_slot_w_mm"] * 0.5
        outline.extend([
            [round(pos + hw + chamfer, 6), 0.0],
            [round(pos + hw, 6), chamfer],
            [round(pos + hw, 6), slot_depth_mm],
            [round(pos - hw, 6), slot_depth_mm],
            [round(pos - hw, 6), chamfer],
            [round(pos - hw - chamfer, 6), 0.0],
        ])
        resolved_slots.append({"pos_mm": round(pos, 6), "angle_deg": angle_deg, "calc": calc})
    outline.append([0.0, 0.0])
    resolved_slots.reverse()
    max_y = max(p[1] for p in outline)
    return {
        "name": name,
        "part_id": name,
        "subassembly": "shade",
        "w_mm": width_mm,
        "h_mm": round(max_y, 3),
        "outline_mm": outline,
        "holes": [],
        "slot_calc": resolved_slots[0]["calc"],
        "slots": resolved_slots,
        "slot_positions_mm": [s["pos_mm"] for s in resolved_slots],
    }


def _build_springfit_3slot_cross_rib(
    w_mm: float,
    h_mm: float,
    outer_slot_positions_mm: tuple[float, float],
    spring_slot_pos_mm: float,
    angle_deg: float = RIB_Y_ANGLE_DEG,
    slot_depth_mm: float = SLOT_DEPTH_MM,
) -> dict[str, Any]:
    """Build a 3-slot cross-rib: 2 outer CofiFab oblique slots + 1 center SpringFit cantilever-spring slot."""
    oblique_calc = cofifab_oblique_slot_width_mm(THICKNESS_MM, angle_deg, kerf_mm=KERF_MM, model="cofifab")
    oblique_eff_t = oblique_calc["effective_slot_w_mm"]
    sf_ref = springfit_slot_panel_spec(
        w_mm,
        h_mm,
        oblique_eff_t,
        edge="top",
        slot_pos_mm=spring_slot_pos_mm,
        slot_depth_mm=slot_depth_mm,
        beam_w_mm=2.2,
        bump_mm=0.45,
        relief_w_mm=2.2,
        root_radius_mm=1.1,
        lead_in_chamfer_mm=0.6,
        kerf_mm=KERF_MM,
    )
    sf_m = sf_ref["springfit_metrics"]
    oblique_hw = oblique_calc["drawn_slot_w_mm"] * 0.5
    chamfer = 0.6

    u_left, u_right = sorted(outer_slot_positions_mm)
    u_mid = spring_slot_pos_mm
    sf_hw = sf_m["drawn_slot_w_mm"] * 0.5
    beam_w = sf_m["beam_w_mm"]
    bump = sf_m["bump_mm"]
    relief_w = sf_m["relief_w_mm"]
    r = relief_w * 0.5
    root_cu = u_mid + sf_hw + beam_w + r
    root_cv = h_mm - (slot_depth_mm - r)

    pts: list[list[float]] = [[0.0, h_mm]]
    # Slot 1: left CofiFab oblique slot
    pts.extend([
        [round(u_left - oblique_hw - chamfer, 6), h_mm],
        [round(u_left - oblique_hw, 6), round(h_mm - chamfer, 6)],
        [round(u_left - oblique_hw, 6), round(h_mm - slot_depth_mm, 6)],
        [round(u_left + oblique_hw, 6), round(h_mm - slot_depth_mm, 6)],
        [round(u_left + oblique_hw, 6), round(h_mm - chamfer, 6)],
        [round(u_left + oblique_hw + chamfer, 6), h_mm],
    ])
    # Slot 2: center SpringFit cantilever-spring slot
    pts.extend([
        [round(u_mid - sf_hw - chamfer, 6), h_mm],
        [round(u_mid - sf_hw, 6), round(h_mm - chamfer, 6)],
        [round(u_mid - sf_hw, 6), round(h_mm - slot_depth_mm, 6)],
        [round(u_mid + sf_hw, 6), round(h_mm - slot_depth_mm, 6)],
        [round(u_mid + sf_hw, 6), round(h_mm - slot_depth_mm * 0.45, 6)],
        [round(u_mid + sf_hw - bump, 6), round(h_mm - slot_depth_mm * 0.22, 6)],
        [round(u_mid + sf_hw, 6), round(h_mm - max(chamfer, 0.5), 6)],
        [round(u_mid + sf_hw, 6), h_mm],
        [round(u_mid + sf_hw + beam_w, 6), h_mm],
    ])
    for k in range(7):
        ang = math.pi + math.pi * (k / 6.0)
        pts.append([round(root_cu + r * math.cos(ang), 6), round(root_cv + r * math.sin(ang), 6)])
    pts.append([round(u_mid + sf_hw + beam_w + relief_w, 6), h_mm])
    # Slot 3: right CofiFab oblique slot
    pts.extend([
        [round(u_right - oblique_hw - chamfer, 6), h_mm],
        [round(u_right - oblique_hw, 6), round(h_mm - chamfer, 6)],
        [round(u_right - oblique_hw, 6), round(h_mm - slot_depth_mm, 6)],
        [round(u_right + oblique_hw, 6), round(h_mm - slot_depth_mm, 6)],
        [round(u_right + oblique_hw, 6), round(h_mm - chamfer, 6)],
        [round(u_right + oblique_hw + chamfer, 6), h_mm],
    ])
    pts.extend([[w_mm, h_mm], [w_mm, 0.0], [0.0, 0.0]])
    return {
        "name": "rib_y2_springfit",
        "part_id": "rib_y2_springfit",
        "subassembly": "shade",
        "w_mm": w_mm,
        "h_mm": h_mm,
        "outline_mm": pts,
        "holes": [],
        "slot_positions_mm": [u_left, u_mid, u_right],
        "springfit_metrics": sf_m,
    }


def _compute_oblique_rib_placement(
    center_xy: tuple[float, float],
    w_mm: float,
    z_base_mm: float,
    angle_deg: float,
    thickness_mm: float = THICKNESS_MM,
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Compute (pos_mm, rot_deg) so local (u=w/2, v=0, z=t/2) maps exactly to (center_x, center_y, z_base)."""
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    u_mid = w_mm * 0.5
    z_mid = thickness_mm * 0.5
    pos_x = center_xy[0] - (u_mid * c + z_mid * s)
    pos_y = center_xy[1] - (u_mid * s - z_mid * c)
    return ((round(pos_x, 6), round(pos_y, 6), round(z_base_mm, 6)), (90.0, 0.0, angle_deg))


def build_all() -> dict[str, Any]:
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    GUIDE_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Plinth subassembly (3x laminated layers, 90x52 mm, electronics isolated from Waffle slots)
    plinth_bottom = laminated_layer_panel_spec(PLINTH_W_MM, PLINTH_D_MM, THICKNESS_MM, corner_r_mm=4.0, kerf_mm=KERF_MM)
    plinth_mid = laminated_layer_panel_spec(
        PLINTH_W_MM, PLINTH_D_MM, THICKNESS_MM, corner_r_mm=4.0, kerf_mm=KERF_MM,
        cavity_mm={"x_mm": 23.0, "y_mm": 14.0, "w_mm": 44.0, "h_mm": 24.0, "corner_r_mm": 2.0},
    )
    plinth_top = laminated_layer_panel_spec(
        PLINTH_W_MM, PLINTH_D_MM, THICKNESS_MM, corner_r_mm=4.0, kerf_mm=KERF_MM,
        cavity_mm={"x_mm": 26.0, "y_mm": 17.0, "w_mm": 38.0, "h_mm": 18.0, "corner_r_mm": 2.0},
    )

    # 2. Shade subassembly: parallel 75 deg oblique cross-ribs (2-normal slide-assemblable waffle!)
    rad75 = math.radians(RIB_Y_ANGLE_DEG)
    sin75, tan75 = math.sin(rad75), math.tan(rad75)
    y1_cx, y1_cy = RIB_Y1_CENTER_XY
    y2_cx, y2_cy = RIB_Y2_CENTER_XY

    rib_y_slots_u = [round(CROSS_RIB_W_MM * 0.5 + (yc - y1_cy) / sin75, 6) for yc in RIB_X_Y_CENTERS_MM]
    rib_x_y1_world_x = [round(y1_cx + (yc - y1_cy) / tan75, 6) for yc in RIB_X_Y_CENTERS_MM]
    rib_x_y2_world_x = [round(y2_cx + (yc - y2_cy) / tan75, 6) for yc in RIB_X_Y_CENTERS_MM]

    rib_x1 = _build_spline_wave_rib(
        "rib_x1",
        width_mm=RIB_X_W_MM,
        crest_offsets=(38.0, 48.0, 40.0, 49.0, 38.0),
        slot_specs=((rib_x_y1_world_x[0] - RIB_X_OFFSET_MM, RIB_Y_ANGLE_DEG), (rib_x_y2_world_x[0] - RIB_X_OFFSET_MM, RIB_Y_ANGLE_DEG)),
    )
    rib_x2 = _build_spline_wave_rib(
        "rib_x2",
        width_mm=RIB_X_W_MM,
        crest_offsets=(40.0, 50.0, 42.0, 50.0, 40.0),
        slot_specs=((rib_x_y1_world_x[1] - RIB_X_OFFSET_MM, RIB_Y_ANGLE_DEG), (rib_x_y2_world_x[1] - RIB_X_OFFSET_MM, RIB_Y_ANGLE_DEG)),
    )
    rib_x3 = _build_spline_wave_rib(
        "rib_x3",
        width_mm=RIB_X_W_MM,
        crest_offsets=(38.0, 49.0, 40.0, 48.0, 38.0),
        slot_specs=((rib_x_y1_world_x[2] - RIB_X_OFFSET_MM, RIB_Y_ANGLE_DEG), (rib_x_y2_world_x[2] - RIB_X_OFFSET_MM, RIB_Y_ANGLE_DEG)),
    )

    rib_y1 = waffle_rib_panel_spec(
        CROSS_RIB_W_MM,
        CROSS_RIB_H_MM,
        THICKNESS_MM,
        slots=[
            {"edge": "top", "pos_mm": u, "depth_mm": SLOT_DEPTH_MM, "angle_deg": RIB_Y_ANGLE_DEG}
            for u in rib_y_slots_u
        ],
        kerf_mm=KERF_MM,
        lead_in_chamfer_mm=0.6,
        oblique_slot_model="cofifab",
    )
    rib_y2 = _build_springfit_3slot_cross_rib(
        CROSS_RIB_W_MM,
        CROSS_RIB_H_MM,
        outer_slot_positions_mm=(rib_y_slots_u[0], rib_y_slots_u[2]),
        spring_slot_pos_mm=rib_y_slots_u[1],
        angle_deg=RIB_Y_ANGLE_DEG,
        slot_depth_mm=SLOT_DEPTH_MM,
    )

    # 3. Rear living-hinge service panel (zero-kerf hinge zone, flush on rear edge of plinth, zero rib collision)
    hinge = living_hinge_pattern_spec(48.0, 16.0, slit_pitch_mm=2.4, bridge_mm=2.0, kerf_mm=KERF_MM, thickness_mm=THICKNESS_MM)
    hinge_slits = [dict(s, offset_x_mm=18.0, offset_y_mm=5.0) for s in hinge["slits"]]

    raw_panels: list[dict[str, Any]] = [
        {"name": "plinth_bottom", "part_id": "plinth_bottom", "subassembly": "plinth", "w_mm": PLINTH_W_MM, "h_mm": PLINTH_D_MM, "outline_mm": plinth_bottom["outline_mm"], "holes": plinth_bottom["holes"]},
        {"name": "plinth_mid", "part_id": "plinth_mid", "subassembly": "plinth", "w_mm": PLINTH_W_MM, "h_mm": PLINTH_D_MM, "outline_mm": plinth_mid["outline_mm"], "holes": plinth_mid["holes"]},
        {"name": "plinth_top", "part_id": "plinth_top", "subassembly": "plinth", "w_mm": PLINTH_W_MM, "h_mm": PLINTH_D_MM, "outline_mm": plinth_top["outline_mm"], "holes": plinth_top["holes"]},
        rib_x1,
        rib_x2,
        rib_x3,
        {"name": "rib_y1_cofifab", "part_id": "rib_y1_cofifab", "subassembly": "shade", "w_mm": CROSS_RIB_W_MM, "h_mm": CROSS_RIB_H_MM, "outline_mm": rib_y1["outline_mm"], "holes": []},
        rib_y2,
        {"name": "hinge_door", "part_id": "hinge_door", "subassembly": "door", "w_mm": 84.0, "h_mm": 26.0, "hinge_slits": hinge_slits},
    ]

    # Roadkill subassembly-grouped multi-bed nesting plan
    plans = compute_sheet_nesting_plan(
        raw_panels,
        beds=(BED_A4_MM, (600.0, 400.0)),
        margin_mm=10.0,
        spacing_mm=3.0,
        allow_rotate=False,
        group_by_subassembly=True,
    )
    a4_plan = plans[0]
    assert a4_plan["fits_all"] and a4_plan["sheet_count"] == 1, f"Expected 1x A4 sheet, got {a4_plan}"

    pos_by_name = {pl["name"]: (pl["x_mm"], pl["y_mm"]) for pl in a4_plan["sheets"][0]["placements"]}
    export_panels: list[dict[str, Any]] = []
    for p in raw_panels:
        px, py = pos_by_name[p["name"]]
        rec = dict(p)
        rec["x_mm"] = px
        rec["y_mm"] = py
        export_panels.append(rec)

    svg_path = EXPORTS_DIR / "exp0107-wave-nightlight-a4.svg"
    svg_meta = export_panels_to_svg(export_panels, BED_A4_MM, svg_path, auto_label=True)

    # 2D -> 3D SSOT per-part & assembled STLs (exact centerline alignment accounting for z in [0, THICKNESS_MM])
    rib_y1_pos, rib_y1_rot = _compute_oblique_rib_placement(
        RIB_Y1_CENTER_XY, CROSS_RIB_W_MM, PLINTH_Z_TOP_MM, RIB_Y_ANGLE_DEG, THICKNESS_MM
    )
    rib_y2_pos, rib_y2_rot = _compute_oblique_rib_placement(
        RIB_Y2_CENTER_XY, CROSS_RIB_W_MM, PLINTH_Z_TOP_MM, RIB_Y_ANGLE_DEG, THICKNESS_MM
    )
    placements_3d = {
        "plinth_bottom": ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
        "plinth_mid": ((0.0, 0.0, 3.0), (0.0, 0.0, 0.0)),
        "plinth_top": ((0.0, 0.0, 6.0), (0.0, 0.0, 0.0)),
        "rib_x1": ((RIB_X_OFFSET_MM, RIB_X_Y_CENTERS_MM[0] + THICKNESS_MM * 0.5, PLINTH_Z_TOP_MM), (90.0, 0.0, 0.0)),
        "rib_x2": ((RIB_X_OFFSET_MM, RIB_X_Y_CENTERS_MM[1] + THICKNESS_MM * 0.5, PLINTH_Z_TOP_MM), (90.0, 0.0, 0.0)),
        "rib_x3": ((RIB_X_OFFSET_MM, RIB_X_Y_CENTERS_MM[2] + THICKNESS_MM * 0.5, PLINTH_Z_TOP_MM), (90.0, 0.0, 0.0)),
        "rib_y1_cofifab": (rib_y1_pos, rib_y1_rot),
        "rib_y2_springfit": (rib_y2_pos, rib_y2_rot),
        "hinge_door": ((3.0, PLINTH_D_MM, PLINTH_Z_TOP_MM), (90.0, 0.0, 0.0)),
    }

    ssot_panels: list[dict[str, Any]] = []
    part_stls: list[Path] = []
    part_bboxes: dict[str, list[float]] = {}
    for p in raw_panels:
        pos3, rot3 = placements_3d[p["name"]]
        p_stl = EXPORTS_DIR / f"{p['name']}.stl"
        meta = extrude_panel_to_stl(p, THICKNESS_MM, p_stl, pos_mm=pos3, rot_deg=rot3)
        part_bboxes[p["name"]] = meta["bbox_mm"]
        part_stls.append(p_stl)
        ssot_panels.append(dict(p, pos_mm=pos3, rot_deg=rot3))

    asm_stl = EXPORTS_DIR / "exp0107-wave-nightlight-assembly.stl"
    stl_meta = export_panels_to_stl_ssot(ssot_panels, THICKNESS_MM, asm_stl)

    # Hard Gate 0 (3D Geometry & Mating Audit): zero plinth overhang, zero slot misalignment, zero hinge collision
    mating_errors: list[str] = []
    for pname, bb in part_bboxes.items():
        if bb[0] < -0.05 or bb[3] > PLINTH_W_MM + 0.05 or bb[1] < -0.05 or bb[4] > PLINTH_D_MM + 0.05:
            mating_errors.append(f"{pname} overhangs plinth XY [0..{PLINTH_W_MM}, 0..{PLINTH_D_MM}]: bbox={bb}")
    if abs((SLOT_DEPTH_MM + SLOT_DEPTH_MM) - CROSS_RIB_H_MM) > 1e-6:
        mating_errors.append(f"Vertical slot sum {2 * SLOT_DEPTH_MM} != cross-rib height {CROSS_RIB_H_MM}")
    door_bb = part_bboxes["hinge_door"]
    for rib_name in ("rib_x1", "rib_x2", "rib_x3", "rib_y1_cofifab", "rib_y2_springfit"):
        rbb = part_bboxes[rib_name]
        if rbb[4] >= door_bb[1] - 0.1:
            mating_errors.append(f"{rib_name} (y_max={rbb[4]}) collides with hinge_door (y_min={door_bb[1]})")
    # Verify all 6 rib crossings match slot centerlines in 3D world coordinates within 0.02 mm
    for idx, (rname, yc) in enumerate(zip(("rib_x1", "rib_x2", "rib_x3"), RIB_X_Y_CENTERS_MM)):
        rbb = part_bboxes[rname]
        y_center_actual = 0.5 * (rbb[1] + rbb[4])
        if abs(y_center_actual - yc) > 0.02:
            mating_errors.append(f"{rname} Y center {y_center_actual:.3f} != target {yc:.3f}")
        for y_label, y_pos, world_xs in (
            ("rib_y1", rib_y1_pos, rib_x_y1_world_x),
            ("rib_y2", rib_y2_pos, rib_x_y2_world_x),
        ):
            u = rib_y_slots_u[idx]
            sx = y_pos[0] + u * math.cos(rad75) + (THICKNESS_MM * 0.5) * sin75
            sy = y_pos[1] + u * sin75 - (THICKNESS_MM * 0.5) * math.cos(rad75)
            if abs(sx - world_xs[idx]) > 0.02 or abs(sy - yc) > 0.02:
                mating_errors.append(f"{rname} x {y_label} slot mismatch: ({sx:.3f},{sy:.3f}) vs ({world_xs[idx]:.3f},{yc:.3f})")
    assert not mating_errors, f"3D mating audit failed: {mating_errors}"

    # Hard Gate 1: audit_waffle_assembly (connectivity, 2-normal cycles, >= 3t ligament, CoM tipping)
    oblique_normal = [sin75, -math.cos(rad75), 0.0]
    waffle_slices = [
        {"id": "plinth", "axis": "z", "mass_g": 28.0, "com_mm": [45.0, 26.0, 4.5], "footprint_xy_mm": [[0, 0], [90, 0], [90, 52], [0, 52]]},
        {"id": "rib_x1", "axis": "y", "thickness_mm": THICKNESS_MM, "slot_positions_mm": rib_x1["slot_positions_mm"], "mass_g": 7.5, "com_mm": [45.0, RIB_X_Y_CENTERS_MM[0], 31.0]},
        {"id": "rib_x2", "axis": "y", "thickness_mm": THICKNESS_MM, "slot_positions_mm": rib_x2["slot_positions_mm"], "mass_g": 8.0, "com_mm": [45.0, RIB_X_Y_CENTERS_MM[1], 32.0]},
        {"id": "rib_x3", "axis": "y", "thickness_mm": THICKNESS_MM, "slot_positions_mm": rib_x3["slot_positions_mm"], "mass_g": 7.5, "com_mm": [45.0, RIB_X_Y_CENTERS_MM[2], 31.0]},
        {"id": "rib_y1_cofifab", "normal": oblique_normal, "thickness_mm": THICKNESS_MM, "slot_positions_mm": rib_y_slots_u, "mass_g": 5.5, "com_mm": [y1_cx, y1_cy, 27.0]},
        {"id": "rib_y2_springfit", "normal": oblique_normal, "thickness_mm": THICKNESS_MM, "slot_positions_mm": rib_y_slots_u, "mass_g": 5.5, "com_mm": [y2_cx, y2_cy, 27.0]},
    ]
    waffle_joints = [
        {"a": "plinth", "b": "rib_y1_cofifab"},
        {"a": "rib_x1", "b": "rib_y1_cofifab"},
        {"a": "rib_x1", "b": "rib_y2_springfit"},
        {"a": "rib_x2", "b": "rib_y1_cofifab"},
        {"a": "rib_x2", "b": "rib_y2_springfit"},
        {"a": "rib_x3", "b": "rib_y1_cofifab"},
        {"a": "rib_x3", "b": "rib_y2_springfit"},
    ]
    waffle_audit = audit_waffle_assembly(waffle_slices, waffle_joints)

    # Hard Gate 2: laser_gate SVG audit
    laser_rep = check_svg_only(svg_path, bed_mm=BED_A4_MM, margin_mm=10.0, thickness_mm=THICKNESS_MM)

    # Hard Gate 3: stl_gate watertightness on all 9 parts + assembly
    stl_rep = check_stl_watertight([*part_stls, asm_stl])

    # Compile interactive offline cockpit (context_volumes use exact `center` + `size` keys for ctxVolumeDims)
    manifest_path = GUIDE_DIR / "cockpit-manifest.json"
    manifest = {
        "title": "EXP-0107｜轨道 C 单张 A4 波浪活页夜灯（Track C 验证）",
        "version": "v1.1",
        "stage": 5,
        "parts": [
            {
                "id": p["name"],
                "name": p["name"],
                "stl": f"../exports/{p['name']}.stl",
                "category": "laser",
                "process": "3 mm 椴木激光切割（Track C · 1×A4）",
            }
            for p in raw_panels
        ],
        "context_volumes": [
            {
                "id": "xiao_esp32c3",
                "name": "Seeed Studio XIAO ESP32C3（底座电子仓内）",
                "shape": "box",
                "size": [21.0, 17.5, 4.5],
                "center": [45.0, 26.0, 5.25],
                "color": "#16a34a",
                "alpha": 0.72,
            },
            {
                "id": "ws2812_strip",
                "name": "WS2812B 5V 灯珠条（底座出光口内）",
                "shape": "box",
                "size": [34.0, 10.0, 1.8],
                "center": [45.0, 26.0, 8.1],
                "color": "#f59e0b",
                "alpha": 0.78,
            },
        ],
        "pcb": {"mode": "cots_reference", "title": "XIAO ESP32C3 + WS2812 灯带（下沉底部叠层底座）"},
        "downloads": [
            {"label": "1×A4 分色切割图（300×200 mm）", "href": "../exports/exp0107-wave-nightlight-a4.svg", "kind": "img"},
            {"label": "2D→3D 同源装配 STL", "href": "../exports/exp0107-wave-nightlight-assembly.stl", "kind": "stl"},
        ],
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    cockpit_html = compile_cockpit(manifest_path)

    summary = {
        "svg_path": str(svg_path),
        "assembly_stl": str(asm_stl),
        "cockpit_html": str(cockpit_html),
        "a4_sheet_count": a4_plan["sheet_count"],
        "a4_utilization_pct": a4_plan["utilization_pct"],
        "subassembly_colocated": {k: v["colocated"] for k, v in a4_plan["subassembly_summary"].items()},
        "cofifab_75deg_slot_w_mm": rib_x1["slot_calc"]["drawn_slot_w_mm"],
        "spline_rib_vertices": len(rib_x1["outline_mm"]),
        "mating_audit_3d_status": "PASS",
        "mating_crossings_verified": 6,
        "waffle_audit_status": waffle_audit["status"],
        "waffle_com_margin_mm": waffle_audit["com_margin_mm"],
        "laser_gate_status": laser_rep["status"],
        "laser_gate_failures": laser_rep["failure_count"],
        "laser_gate_warnings": laser_rep["warning_count"],
        "stl_gate_status": stl_rep["status"],
        "stl_open_edges": stl_rep["open_edges"],
        "assembly_triangles": stl_meta["triangle_count"],
        "svg_layer_counts": svg_meta["layer_counts"],
        "part_bboxes_mm": part_bboxes,
    }
    (EXPORTS_DIR / "verification-summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


if __name__ == "__main__":
    result = build_all()
    print(json.dumps(result, indent=2, ensure_ascii=False))
    assert result["waffle_audit_status"] == "PASS", result
    assert result["laser_gate_status"] == "PASS", result
    assert result["stl_gate_status"] == "PASS", result
