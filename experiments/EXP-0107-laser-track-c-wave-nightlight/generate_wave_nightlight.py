#!/usr/bin/env python3
"""EXP-0107: Track C 1-Sheet A4 Smooth-Wave + Living-Hinge Nightlight (Pure Python stdlib).

End-to-end validation benchmark for the RES-0023 / LSN-0036 Step A1 & A2 upgrades:
  - Track C (prototype-locked parametric CAD) fitting 9 panels onto 1x A4 (300x200 mm)
  - Separate 3-layer laminated electronics plinth (zero Notch-Intersects-Hole risk)
  - Smooth Catmull-Rom spline organic wave ribs (zero jagged low-vertex polygons)
  - Exact CofiFab SIGGRAPH 2016 oblique slots s = t*(|cos(a)|+1)/sin(a) at 75 deg
  - Kerf-tolerant SpringFit cantilever-spring cross-rib
  - Zero-kerf living-hinge service door (data-hinge-zone="true" data-kerf-offset="0")
  - Roadkill subassembly-grouped nesting + auto-engraved labels
  - 2D -> 3D SSOT watertight STL assembly + interactive offline cockpit
  - Automated verification via audit_waffle_assembly(), laser_gate.py, and stl_gate.py
"""

from __future__ import annotations

import json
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


def _build_spline_wave_rib(
    name: str,
    width_mm: float = 84.0,
    crest_offsets: tuple[float, float, float, float, float] = (44.0, 56.0, 46.0, 58.0, 44.0),
    slot_positions_mm: tuple[float, float] = (24.0, 60.0),
    slot_depth_mm: float = 20.0,
    angle_deg: float = 75.0,
) -> dict[str, Any]:
    """Build a longitudinal wave rib with a smooth Catmull-Rom top edge and CofiFab oblique bottom slots."""
    slot_calc = cofifab_oblique_slot_width_mm(THICKNESS_MM, angle_deg, kerf_mm=KERF_MM, model="cofifab")
    hw = slot_calc["drawn_slot_w_mm"] * 0.5
    chamfer = 0.8

    xs = [0.0, width_mm * 0.25, width_mm * 0.5, width_mm * 0.75, width_mm]
    ctrl = [[x, y] for x, y in zip(xs, crest_offsets)]
    top_curve = sample_catmull_rom_spline(ctrl, samples_per_segment=8, closed=False, alpha=0.5)

    # Walk clockwise: top smooth curve (left->right), right edge down to (w, 0),
    # bottom edge right->left with open CofiFab oblique slots, left edge up to top_curve[0].
    outline: list[list[float]] = [list(p) for p in top_curve]
    outline.append([width_mm, 0.0])
    for pos in sorted(slot_positions_mm, reverse=True):
        outline.extend([
            [round(pos + hw + chamfer, 6), 0.0],
            [round(pos + hw, 6), chamfer],
            [round(pos + hw, 6), slot_depth_mm],
            [round(pos - hw, 6), slot_depth_mm],
            [round(pos - hw, 6), chamfer],
            [round(pos - hw - chamfer, 6), 0.0],
        ])
    outline.append([0.0, 0.0])
    max_y = max(p[1] for p in outline)
    return {
        "name": name,
        "part_id": name,
        "subassembly": "shade",
        "w_mm": width_mm,
        "h_mm": round(max_y, 3),
        "outline_mm": outline,
        "holes": [],
        "slot_calc": slot_calc,
        "slot_positions_mm": list(slot_positions_mm),
    }


def build_all() -> dict[str, Any]:
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    GUIDE_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Plinth subassembly (3x laminated layers, 90x52 mm, electronics isolated from Waffle slots)
    plinth_bottom = laminated_layer_panel_spec(90.0, 52.0, THICKNESS_MM, corner_r_mm=4.0, kerf_mm=KERF_MM)
    plinth_mid = laminated_layer_panel_spec(
        90.0, 52.0, THICKNESS_MM, corner_r_mm=4.0, kerf_mm=KERF_MM,
        cavity_mm={"x_mm": 23.0, "y_mm": 14.0, "w_mm": 44.0, "h_mm": 24.0, "corner_r_mm": 2.0},
    )
    plinth_top = laminated_layer_panel_spec(
        90.0, 52.0, THICKNESS_MM, corner_r_mm=4.0, kerf_mm=KERF_MM,
        cavity_mm={"x_mm": 26.0, "y_mm": 17.0, "w_mm": 38.0, "h_mm": 18.0, "corner_r_mm": 2.0},
    )

    # 2. Shade subassembly: 3x smooth Catmull-Rom wave ribs + 1x CofiFab oblique cross-rib + 1x SpringFit cross-rib
    rib_x1 = _build_spline_wave_rib("rib_x1", crest_offsets=(38.0, 48.0, 40.0, 49.0, 38.0), slot_depth_mm=18.0)
    rib_x2 = _build_spline_wave_rib("rib_x2", crest_offsets=(40.0, 50.0, 42.0, 50.0, 40.0), slot_depth_mm=18.0)
    rib_x3 = _build_spline_wave_rib("rib_x3", crest_offsets=(38.0, 49.0, 40.0, 48.0, 38.0), slot_depth_mm=18.0)

    rib_y1 = waffle_rib_panel_spec(
        72.0, 38.0, THICKNESS_MM,
        slots=[
            {"edge": "top", "pos_mm": 16.0, "depth_mm": 18.0, "angle_deg": 75.0},
            {"edge": "top", "pos_mm": 36.0, "depth_mm": 18.0, "angle_deg": 75.0},
            {"edge": "top", "pos_mm": 56.0, "depth_mm": 18.0, "angle_deg": 75.0},
        ],
        kerf_mm=KERF_MM,
        oblique_slot_model="cofifab",
    )
    rib_y2 = springfit_slot_panel_spec(
        72.0, 38.0, THICKNESS_MM,
        edge="top",
        slot_pos_mm=36.0,
        slot_depth_mm=18.0,
        beam_w_mm=2.4,
        bump_mm=0.45,
        root_radius_mm=1.1,
        kerf_mm=KERF_MM,
    )

    # 3. Rear living-hinge service door (zero-kerf hinge zone)
    hinge = living_hinge_pattern_spec(48.0, 18.0, slit_pitch_mm=2.4, bridge_mm=2.0, kerf_mm=KERF_MM, thickness_mm=THICKNESS_MM)
    hinge_slits = [dict(s, offset_x_mm=16.0, offset_y_mm=5.0) for s in hinge["slits"]]

    # Assemble panel records with subassembly tags for Roadkill grouped nesting
    raw_panels: list[dict[str, Any]] = [
        {"name": "plinth_bottom", "part_id": "plinth_bottom", "subassembly": "plinth", "w_mm": 90.0, "h_mm": 52.0, "outline_mm": plinth_bottom["outline_mm"], "holes": plinth_bottom["holes"]},
        {"name": "plinth_mid", "part_id": "plinth_mid", "subassembly": "plinth", "w_mm": 90.0, "h_mm": 52.0, "outline_mm": plinth_mid["outline_mm"], "holes": plinth_mid["holes"]},
        {"name": "plinth_top", "part_id": "plinth_top", "subassembly": "plinth", "w_mm": 90.0, "h_mm": 52.0, "outline_mm": plinth_top["outline_mm"], "holes": plinth_top["holes"]},
        rib_x1,
        rib_x2,
        rib_x3,
        {"name": "rib_y1_cofifab", "part_id": "rib_y1_cofifab", "subassembly": "shade", "w_mm": 72.0, "h_mm": 38.0, "outline_mm": rib_y1["outline_mm"], "holes": []},
        {"name": "rib_y2_springfit", "part_id": "rib_y2_springfit", "subassembly": "shade", "w_mm": 72.0, "h_mm": 38.0, "outline_mm": rib_y2["outline_mm"], "holes": []},
        {"name": "hinge_door", "part_id": "hinge_door", "subassembly": "door", "w_mm": 80.0, "h_mm": 28.0, "hinge_slits": hinge_slits},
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

    # 2D -> 3D SSOT per-part & assembled STLs (aligned with 90x52 mm plinth)
    placements_3d = {
        "plinth_bottom": ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
        "plinth_mid": ((0.0, 0.0, 3.0), (0.0, 0.0, 0.0)),
        "plinth_top": ((0.0, 0.0, 6.0), (0.0, 0.0, 0.0)),
        "rib_x1": ((3.0, 12.0, 9.0), (90.0, 0.0, 0.0)),
        "rib_x2": ((3.0, 26.0, 9.0), (90.0, 0.0, 0.0)),
        "rib_x3": ((3.0, 40.0, 9.0), (90.0, 0.0, 0.0)),
        "rib_y1_cofifab": ((27.0, -10.0, 9.0), (90.0, 0.0, 90.0)),
        "rib_y2_springfit": ((63.0, -10.0, 9.0), (90.0, 0.0, 90.0)),
        "hinge_door": ((5.0, 52.0, 9.0), (90.0, 0.0, 0.0)),
    }
    ssot_panels: list[dict[str, Any]] = []
    part_stls: list[Path] = []
    for p in raw_panels:
        pos3, rot3 = placements_3d[p["name"]]
        p_stl = EXPORTS_DIR / f"{p['name']}.stl"
        extrude_panel_to_stl(p, THICKNESS_MM, p_stl, pos_mm=pos3, rot_deg=rot3)
        part_stls.append(p_stl)
        ssot_panels.append(dict(p, pos_mm=pos3, rot_deg=rot3))

    asm_stl = EXPORTS_DIR / "exp0107-wave-nightlight-assembly.stl"
    stl_meta = export_panels_to_stl_ssot(ssot_panels, THICKNESS_MM, asm_stl)

    # Hard Gate 1: audit_waffle_assembly (connectivity, cycles, >= 3t ligament, CoM tipping)
    # The 2-axis shade waffle (rib_x1/2/3 x rib_y1/y2) slides together cleanly and drops onto the
    # laminated plinth via a single locating key joint (plinth <-> rib_y1_cofifab), avoiding any
    # 3-normal slide-assembly deadlock cycle.
    waffle_slices = [
        {"id": "plinth", "axis": "z", "mass_g": 28.0, "com_mm": [45.0, 26.0, 4.5], "footprint_xy_mm": [[0, 0], [90, 0], [90, 52], [0, 52]]},
        {"id": "rib_x1", "axis": "y", "thickness_mm": THICKNESS_MM, "slot_positions_mm": [24.0, 60.0], "mass_g": 7.5, "com_mm": [45.0, 12.0, 35.0]},
        {"id": "rib_x2", "axis": "y", "thickness_mm": THICKNESS_MM, "slot_positions_mm": [24.0, 60.0], "mass_g": 8.0, "com_mm": [45.0, 26.0, 36.0]},
        {"id": "rib_x3", "axis": "y", "thickness_mm": THICKNESS_MM, "slot_positions_mm": [24.0, 60.0], "mass_g": 7.5, "com_mm": [45.0, 40.0, 35.0]},
        {"id": "rib_y1_cofifab", "axis": "x", "thickness_mm": THICKNESS_MM, "slot_positions_mm": [16.0, 36.0, 56.0], "mass_g": 6.0, "com_mm": [27.0, 26.0, 31.0]},
        {"id": "rib_y2_springfit", "axis": "x", "thickness_mm": THICKNESS_MM, "slot_positions_mm": [36.0], "mass_g": 6.0, "com_mm": [63.0, 26.0, 31.0]},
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

    # Compile interactive offline cockpit with 2D SVG <-> 3D WebGL bidirectional highlight
    manifest_path = GUIDE_DIR / "cockpit-manifest.json"
    manifest = {
        "title": "EXP-0107｜轨道 C 单张 A4 波浪活页夜灯（Track C 验证）",
        "version": "v1.0",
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
                "name": "Seeed Studio XIAO ESP32C3（底部电子仓）",
                "shape": "box",
                "size_mm": [21.0, 17.5, 4.5],
                "pos_mm": [36.0, 26.0, 5.25],
                "color": "#16a34a",
            },
            {
                "id": "ws2812_strip",
                "name": "WS2812B 5V 灯珠条（下沉底座出光口）",
                "shape": "box",
                "size_mm": [34.0, 10.0, 2.0],
                "pos_mm": [45.0, 26.0, 8.0],
                "color": "#f59e0b",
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
        "waffle_audit_status": waffle_audit["status"],
        "waffle_com_margin_mm": waffle_audit["com_margin_mm"],
        "laser_gate_status": laser_rep["status"],
        "laser_gate_failures": laser_rep["failure_count"],
        "laser_gate_warnings": laser_rep["warning_count"],
        "stl_gate_status": stl_rep["status"],
        "stl_open_edges": stl_rep["open_edges"],
        "assembly_triangles": stl_meta["triangle_count"],
        "svg_layer_counts": svg_meta["layer_counts"],
    }
    (EXPORTS_DIR / "verification-summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


if __name__ == "__main__":
    result = build_all()
    print(json.dumps(result, indent=2, ensure_ascii=False))
    assert result["waffle_audit_status"] == "PASS", result
    assert result["laser_gate_status"] == "PASS", result
    assert result["stl_gate_status"] == "PASS", result
