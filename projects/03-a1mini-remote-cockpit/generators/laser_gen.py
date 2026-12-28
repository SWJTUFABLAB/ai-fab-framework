"""Stage 3 single-source laser panels for 03-a1mini-remote-cockpit.

Run from the repository root:
  py -3 projects/03-a1mini-remote-cockpit/generators/laser_gen.py

The SVG coordinates and every STL are derived from the same panel dictionaries.
Kerf and sheet thickness remain nominal/waived; no measured COTS dimensions are
claimed and no WS2812 pitch is inferred from the eight optical zones.
"""
from __future__ import annotations

import copy
import json
import math
import sys
from pathlib import Path
from typing import Iterable

PROJECT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.fab_cad.laser_primitives import (
    compute_sheet_nesting_plan,
    export_panels_to_stl_ssot,
    export_panels_to_svg,
    extrude_panel_to_stl,
)

OUT_DIR = PROJECT_DIR / "design" / "laser-cut"
MARGIN_MM = 10.0
SPACING_MM = 2.5
INNER_R_MM = 1.0
OUTER_R_MM = 1.5
KERF_NOMINAL_MM = 0.15

Pt2 = list[float]


def rectangle(x0: float, y0: float, x1: float, y1: float) -> list[Pt2]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def rounded_rectangle(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    radius: float,
    arc_steps: int = 8,
) -> list[Pt2]:
    if not (x0 < x1 and y0 < y1):
        raise ValueError("Rounded rectangle bounds must be increasing")
    if radius < INNER_R_MM or 2.0 * radius > min(x1 - x0, y1 - y0):
        raise ValueError("Rounded rectangle radius violates the R>=1 mm contract")
    corners = (
        (x1 - radius, y0 + radius, -90.0),
        (x1 - radius, y1 - radius, 0.0),
        (x0 + radius, y1 - radius, 90.0),
        (x0 + radius, y0 + radius, 180.0),
    )
    points: list[Pt2] = []
    for cx, cy, start_deg in corners:
        for step in range(arc_steps + 1):
            angle = math.radians(start_deg + 90.0 * step / arc_steps)
            points.append([cx + radius * math.cos(angle), cy + radius * math.sin(angle)])
    return points


def centered_rounded_rectangle(
    cx: float, cy: float, width: float, height: float, radius: float
) -> list[Pt2]:
    return rounded_rectangle(
        cx - width / 2.0,
        cy - height / 2.0,
        cx + width / 2.0,
        cy + height / 2.0,
        radius,
    )


def mirror_x(points: Iterable[Pt2], width: float) -> list[Pt2]:
    return [[width - point[0], point[1]] for point in points]


SEGMENTS = {
    "1": "bc",
    "2": "abdeg",
    "3": "abcdg",
    "4": "bcfg",
    "5": "acdfg",
    "6": "acdefg",
    "7": "abc",
    "8": "abcdefg",
}


def seven_segment_rectangles(
    digit: str, x: float, y: float, width: float = 1.4, height: float = 2.4, stroke: float = 0.22
) -> list[list[Pt2]]:
    half = height / 2.0
    shapes = {
        "a": rectangle(x + stroke, y + height - stroke, x + width - stroke, y + height),
        "b": rectangle(x + width - stroke, y + half, x + width, y + height - stroke),
        "c": rectangle(x + width - stroke, y + stroke, x + width, y + half),
        "d": rectangle(x + stroke, y, x + width - stroke, y + stroke),
        "e": rectangle(x, y + stroke, x + stroke, y + half),
        "f": rectangle(x, y + half, x + stroke, y + height - stroke),
        "g": rectangle(x + stroke, y + half - stroke / 2.0, x + width - stroke, y + half + stroke / 2.0),
    }
    return [shapes[name] for name in SEGMENTS[digit]]


def vector_part_id(
    digit: str, x: float, y: float, width: float = 1.4, height: float = 2.4, stroke: float = 0.22
) -> list[dict]:
    shapes = [
        rectangle(x, y, x + stroke, y + height),
        rectangle(x, y, x + width, y + stroke),
        *seven_segment_rectangles(digit, x + width + 0.6, y, width, height, stroke),
    ]
    return [{"points_mm": shape, "role": "part_id"} for shape in shapes]


def light_guide_engraving() -> tuple[list[dict], list[dict]]:
    engraving: list[dict] = []
    zones: list[dict] = []
    visible_x, visible_y = 4.0, 3.0
    visible_w, visible_h = 46.0, 6.0
    zone_w = visible_w / 8.0
    for index in range(8):
        zone_x = visible_x + index * zone_w
        zones.append(
            {
                "zone": index + 1,
                "front_bounds_mm": [zone_x, visible_y, zone_x + zone_w, visible_y + visible_h],
                "width_mm": zone_w,
            }
        )
        # Separate inset outlines avoid engraving shared borders twice.  Their
        # centers still divide the 46 x 6 mm visible aperture into eight equal
        # 5.75 mm zones; this is optical segmentation, not an LED-pitch claim.
        zone_art = rectangle(
            zone_x + 0.15,
            visible_y + 0.15,
            zone_x + zone_w - 0.15,
            visible_y + visible_h - 0.15,
        )
        engraving.append({"points_mm": mirror_x(zone_art, 54.0), "role": "rear_zone_outline"})
        digit_x = zone_x + (zone_w - 1.4) / 2.0
        for segment in seven_segment_rectangles(str(index + 1), digit_x, 4.8):
            engraving.append({"points_mm": mirror_x(segment, 54.0), "role": "rear_zone_number"})

    # Mirrored vector L2 part ID in the hidden lower border, outside the 46 x 6
    # visible aperture.  Paths rather than font text keep the rear mirror exact.
    label_l = [rectangle(0.45, 0.45, 0.63, 2.05), rectangle(0.45, 0.45, 1.45, 0.63)]
    for shape in label_l:
        engraving.append({"points_mm": mirror_x(shape, 54.0), "role": "rear_part_id"})
    for shape in seven_segment_rectangles("2", 1.75, 0.45, width=1.0, height=1.6, stroke=0.18):
        engraving.append({"points_mm": mirror_x(shape, 54.0), "role": "rear_part_id"})
    return engraving, zones


def build_panels() -> tuple[list[dict], dict]:
    tft_outline = rounded_rectangle(0.0, 0.0, 34.4, 56.4, OUTER_R_MM)
    guide_outline = rounded_rectangle(0.0, 0.0, 54.0, 12.0, OUTER_R_MM)
    front_outline = rounded_rectangle(0.0, 0.0, 130.0, 97.0, OUTER_R_MM)
    guide_engraving, zones = light_guide_engraving()

    front_holes = [
        {
            "id": "tft-visible-aperture",
            "outline_mm": centered_rounded_rectangle(27.0, 55.0, 29.30, 35.58, INNER_R_MM),
            "interface": {"fascia_center_mm": [-38.0, 55.0], "size_mm": [29.30, 35.58]},
        },
        {
            "id": "camera-lens-aperture",
            "cx_mm": 96.0,
            "cy_mm": 56.0,
            "d_mm": 24.0,
            "interface": {"fascia_center_mm": [31.0, 56.0], "diameter_mm": 24.0},
        },
        {
            "id": "led-visible-aperture",
            "outline_mm": rounded_rectangle(12.0, 9.0, 58.0, 15.0, INNER_R_MM),
            "interface": {"fascia_bounds_mm": {"x": [-53.0, -7.0], "y": [9.0, 15.0]}, "size_mm": [46.0, 6.0]},
        },
        {
            "id": "ec11-service-aperture",
            "cx_mm": 75.0,
            "cy_mm": 14.0,
            "d_mm": 8.0,
            "interface": {"fascia_center_mm": [10.0, 14.0], "diameter_mm": 8.0},
        },
        {
            "id": "usb-service-aperture",
            "outline_mm": rounded_rectangle(105.0, 9.0, 117.0, 15.0, INNER_R_MM),
            "interface": {"fascia_bounds_mm": {"x": [40.0, 52.0], "y": [9.0, 15.0]}, "size_mm": [12.0, 6.0]},
        },
        {
            "id": "boom-mount-hole-left",
            "cx_mm": 53.0,
            "cy_mm": 63.5,
            "d_mm": 3.4,
            "interface": {"aligns_with": "sleeve-boom pad_hole at (-12, -56)"},
        },
        {
            "id": "boom-mount-hole-right",
            "cx_mm": 77.0,
            "cy_mm": 63.5,
            "d_mm": 3.4,
            "interface": {"aligns_with": "sleeve-boom pad_hole at (+12, -56)"},
        },
    ]

    panels = [
        {
            "name": "01-tft-window",
            "part_id": "L1",
            "subassembly": "a1mini-front",
            "w_mm": 34.4,
            "h_mm": 56.4,
            "thickness_mm": 2.0,
            "material": "clear_cast_acrylic",
            "color_opacity": "clear",
            "outline_mm": tft_outline,
            "holes": [],
            "engraving": vector_part_id("1", 15.5, 4.0),
            "assembly": {"fascia_center_mm": [-38.0, 55.0], "rear_pocket_mm": [34.4, 56.4]},
        },
        {
            "name": "02-light-guide",
            "part_id": "L2",
            "subassembly": "a1mini-front",
            "w_mm": 54.0,
            "h_mm": 12.0,
            "thickness_mm": 3.0,
            "material": "clear_cast_acrylic",
            "color_opacity": "clear",
            "outline_mm": guide_outline,
            "holes": [],
            "engraving": guide_engraving,
            "rear_mirrored_engrave": True,
            "visible_area_mm": [46.0, 6.0],
            "optical_zones": zones,
            "ws2812_pitch_assumed": False,
            "assembly": {
                "fascia_bounds_mm": {"x": [-57.0, -3.0], "y": [6.0, 18.0]},
                "visible_fascia_bounds_mm": {"x": [-53.0, -7.0], "y": [9.0, 15.0]},
            },
        },
        {
            "name": "03-front-panel",
            "part_id": "L3",
            "subassembly": "a1mini-front",
            "w_mm": 130.0,
            "h_mm": 97.0,
            "thickness_mm": 3.0,
            "material": "plywood_3mm",
            "color_opacity": "opaque",
            "outline_mm": front_outline,
            "holes": front_holes,
            "engraving": vector_part_id("3", 118.0, 90.0, width=1.8, height=3.0, stroke=0.26),
            "fascia_datum": "local_x = fascia_x + 65; local_y = fascia_y",
        },
    ]
    return panels, {"front_holes": front_holes, "optical_zones": zones}


def cut_path_declarations(panels: list[dict]) -> list[dict]:
    paths: list[dict] = []
    for panel in panels:
        paths.append(
            {
                "id": f"{panel['name']}-outer",
                "part": panel["name"],
                "role": "outer_contour",
                "kerf_side": "out",
                "compensation_status": "not_baked__cam_after_first_article",
            }
        )
        for hole in panel["holes"]:
            paths.append(
                {
                    "id": f"{panel['name']}-{hole['id']}",
                    "part": panel["name"],
                    "role": "inner_cut",
                    "kerf_side": "in",
                    "compensation_status": "not_baked__cam_after_first_article",
                }
            )
    return paths


def placement_panels(panels: list[dict], placements: list[dict]) -> list[dict]:
    by_name = {panel["name"]: panel for panel in panels}
    placed: list[dict] = []
    for placement in placements:
        if placement["rotated"]:
            raise ValueError("This no-rotation plan unexpectedly rotated a panel")
        panel = copy.deepcopy(by_name[placement["name"]])
        panel["x_mm"] = placement["x_mm"]
        panel["y_mm"] = placement["y_mm"]
        placed.append(panel)
    return placed


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    panels, details = build_panels()
    assert len(panels) == 3
    assert all(zone["width_mm"] == 5.75 for zone in details["optical_zones"])

    plans = compute_sheet_nesting_plan(
        panels,
        beds=((300.0, 200.0), (600.0, 400.0)),
        margin_mm=MARGIN_MM,
        spacing_mm=SPACING_MM,
        allow_rotate=False,
        group_by_subassembly=False,
    )
    nesting_exports: list[dict] = []
    first_300_placements: list[dict] | None = None
    for plan in plans:
        if not plan["fits_all"] or plan["oversized_panels"]:
            raise ValueError(f"Panels do not fit {plan['bed_mm']} mm sheet")
        bed_name = f"{int(plan['bed_mm'][0])}x{int(plan['bed_mm'][1])}"
        for sheet in plan["sheets"]:
            placed = placement_panels(panels, sheet["placements"])
            suffix = "" if plan["sheet_count"] == 1 else f"-sheet-{sheet['sheet_index']}"
            svg_path = OUT_DIR / f"nesting-{bed_name}{suffix}.svg"
            export = export_panels_to_svg(placed, plan["bed_mm"], svg_path, auto_label=False)
            nesting_exports.append(
                {
                    "bed_mm": plan["bed_mm"],
                    "sheet_index": sheet["sheet_index"],
                    "svg": svg_path.name,
                    "layer_counts": export["layer_counts"],
                    "panel_boxes_mm": export["panel_boxes_mm"],
                }
            )
            if plan["bed_mm"] == [300.0, 200.0] and sheet["sheet_index"] == 1:
                first_300_placements = copy.deepcopy(sheet["placements"])

    if first_300_placements is None:
        raise ValueError("Missing primary 300 x 200 mm nesting sheet")

    part_exports: list[dict] = []
    for panel in panels:
        svg_panel = copy.deepcopy(panel)
        svg_panel["x_mm"] = MARGIN_MM
        svg_panel["y_mm"] = MARGIN_MM
        svg_path = OUT_DIR / f"{panel['name']}.svg"
        svg_meta = export_panels_to_svg(
            [svg_panel],
            [panel["w_mm"] + 2.0 * MARGIN_MM, panel["h_mm"] + 2.0 * MARGIN_MM],
            svg_path,
            auto_label=False,
        )
        stl_path = OUT_DIR / f"{panel['name']}.stl"
        stl_meta = extrude_panel_to_stl(
            panel,
            panel["thickness_mm"],
            stl_path,
            circle_segments=64,
        )
        part_exports.append(
            {
                "part": panel["name"],
                "svg": svg_path.name,
                "svg_layer_counts": svg_meta["layer_counts"],
                "stl": stl_path.name,
                "stl_triangle_count": stl_meta["triangle_count"],
                "stl_bbox_mm": stl_meta["bbox_mm"],
                "stl_volume_mm3": stl_meta["volume_mm3"],
            }
        )

    # Assembly coordinates follow build_fascia(): local panel Y is assembly Z;
    # Rx(+90 deg) maps extrusion depth to rearward/forward assembly Y.  The TFT
    # and guide occupy their rear pockets, while L3 sits on the exterior face.
    assembly_panels = copy.deepcopy(panels)
    assembly_panels[0]["pos_mm"] = (-55.2, -3.0, 26.8)
    assembly_panels[1]["pos_mm"] = (-57.0, -3.0, 6.0)
    assembly_panels[2]["pos_mm"] = (-65.0, 2.0, 0.0)
    for panel in assembly_panels:
        panel["rot_deg"] = (90.0, 0.0, 0.0)
    assembly_path = OUT_DIR / "laser-panels-assembly.stl"
    assembly_meta = export_panels_to_stl_ssot(
        assembly_panels,
        3.0,
        assembly_path,
        circle_segments=64,
    )
    for panel in assembly_panels:
        extrude_panel_to_stl(
            panel,
            float(panel["thickness_mm"]),
            OUT_DIR / f'{panel["name"]}-assembly.stl',
            pos_mm=panel["pos_mm"],
            rot_deg=panel["rot_deg"],
            circle_segments=64,
        )

    nesting_plan = {
        "schema": "fab-laser-nesting-plan/v1",
        "units": "mm",
        "margin_mm": MARGIN_MM,
        "spacing_mm": SPACING_MM,
        "allow_rotate": False,
        "plans": plans,
        "exports": nesting_exports,
        "production_status": "nominal_geometry__first_article_measurement_required",
    }
    (OUT_DIR / "nesting-plan.json").write_text(
        json.dumps(nesting_plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    spec = {
        "schema": "fab-laser-spec/v1",
        "project": "03-a1mini-remote-cockpit",
        "units": "mm",
        "status": "parametric_nominal__not_released_for_full_sheet_production",
        "material": {
            "name": "clear cast acrylic (primary 3 mm optical sheet; per-part schedule below)",
            "family": "cast_acrylic",
            "type": "acrylic",
            "grade": "PMMA-GS",
            "color_opacity": "clear",
            "thickness_nominal_mm": 3.0,
            "thickness_measured_mm": None,
            "thickness_status": "nominal__four_point_caliper_measurement_pending",
            "kerf_mm": KERF_NOMINAL_MM,
            "kerf_source": "waived_nominal",
            "kerf_status": "waived_nominal__not_measured",
            "scope_note": "The main gate evaluates the 3 mm optical sheet. L1/L3 are 2 mm; per-part SVG gates supplement the mixed-thickness audit.",
        },
        "machine": {
            "name": "xTool P2S",
            "laser_source": "co2_10600nm",
            "wavelength_nm": 10600.0,
            "bed_mm": [300.0, 200.0],
            "kerf_mm": KERF_NOMINAL_MM,
            "kerf_status": "waived_nominal__not_measured",
            "bed_type": "honeycomb",
            "air_assist": True,
            "cam_kerf_offset_mm": 0.0,
        },
        "process": {
            "kerf_compensation_owner": "cam_pending_first_article",
            "geometry_compensation": "none_baked__SVG_is_exact_nominal_interface_geometry",
            "cam_kerf_offset_mm": 0.0,
            "cleaner": "mild_soapy_water",
            "adhesive": "none",
            "protective_film_status": "required_but_not_physically_verified",
            "first_article_only": True,
        },
        "product": {
            "has_edge_lit_panel": True,
            "has_led_diffuser": False,
            "has_embedded_electronics": True,
        },
        "optics": {
            "has_edge_lit_panel": True,
            "rear_mirrored_engrave": True,
            "visible_area_mm": [46.0, 6.0],
            "zone_count": 8,
            "zone_width_mm": 5.75,
            "ws2812_measurement_status": "waived_deferred_to_first_article",
            "ws2812_pitch_assumed": False,
        },
        "joints": [],
        "joint_scope": "No laser-cut joints: all three flat parts locate in the printed fascia pockets; none added here.",
        "nesting": {
            "bed_mm": [300.0, 200.0],
            "margin_mm": MARGIN_MM,
            "min_spacing_mm": SPACING_MM,
            "cut_order": "inner_first",
            "machine_operation_order": ["engrave", "inner_cut", "outer_cut"],
            "layers": {"engrave": "#00FF00", "inner_cut": "#0000FF", "outer_cut": "#FF0000"},
            "open_path_count": 0,
            "duplicate_line_count": 0,
            "panels": first_300_placements,
        },
        "parts": [
            {
                key: value
                for key, value in panel.items()
                if key not in {"outline_mm", "holes", "engraving"}
            }
            | {
                "outer_corner_radius_mm": OUTER_R_MM,
                "hole_count": len(panel["holes"]),
                "holes": [hole["interface"] | {"id": hole["id"]} for hole in panel["holes"]],
                "svg": f"{panel['name']}.svg",
                "stl": f"{panel['name']}.stl",
            }
            for panel in panels
        ],
        "inner_corner_radius_mm": INNER_R_MM,
        "cut_paths": cut_path_declarations(panels),
        "exports": {
            "parts": part_exports,
            "assembly_stl": assembly_path.name,
            "assembly_panel_count": assembly_meta["panel_count"],
            "assembly_bbox_mm": assembly_meta["bbox_mm"],
            "assembly_thickness_by_part_mm": {panel["name"]: panel["thickness_mm"] for panel in panels},
            "nesting": nesting_exports,
            "nesting_plan": "nesting-plan.json",
        },
        "waivers": [
            {
                "id": "W-02",
                "item": "xTool P2S kerf and sheet-thickness coupon",
                "status": "waived_nominal",
                "measured": False,
                "nominal_kerf_mm": KERF_NOMINAL_MM,
                "residual_risk": "As-cut size and fit remain unverified; cut one first article, measure, then set CAM compensation.",
            },
            {
                "id": "W-08",
                "item": "WS2812 strip and EC11 physical dimensions",
                "status": "waived_deferred_to_first_article",
                "measured": False,
                "design_response": "Keep service apertures parametric; eight equal optical zones do not assume LED pitch or count.",
            },
        ],
        "evidence": {
            "geometry": "E2_cad_verified",
            "kerf": "waived_nominal__not_E3",
            "sheet_thickness": "nominal__not_E3",
            "physical_manufacturing_release": False,
        },
    }
    (OUT_DIR / "laser-spec.json").write_text(
        json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(f"Generated {len(panels)} SSOT laser parts in {OUT_DIR}")
    for export in part_exports:
        print(f"  {export['part']}: {export['svg']} + {export['stl']}")
    for export in nesting_exports:
        print(f"  {export['svg']}: {len(export['panel_boxes_mm'])} panels")
    print("Kerf/thickness remain nominal and unmeasured; run laser_gate.py before manufacture.")


if __name__ == "__main__":
    main()
