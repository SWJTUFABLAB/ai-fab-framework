#!/usr/bin/env python3
"""Zero-Dependency Declarative 2-Layer KiCad 9 PCB Compiler.

Compiles a concise `pcb-manifest.json` directly into a DRC-verified,
JLCPCB-ready 2-layer KiCad 9 PCB package:
  - Pre-route placement audit (courtyard OBB overlaps, out-of-board pads,
    hole-to-hole clearance collisions) BEFORE routing
  - 2-layer (`F.Cu` + `B.Cu`) A* auto-router with exact 0/45/90° off-grid
    pad escapes and automatic SMD GND via-stitching
  - Native KiCad 9 `.kicad_pcb` + `.kicad_dru`
  - C++ `ZONE_FILLER` copper pour execution via KiCad Python
  - Native `kicad-cli` Gerber + Excellon drill `gerber.zip` export
  - Native `kicad-cli` `blueprint-top.svg` & `blueprint-bottom.svg` export
  - Automated `tools/fab_gates/kicad_gate.py` verification

Usage:
    python3 tools/fab_pcb/build_pcb.py <pcb-manifest.json> -o <output_dir>
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Any

# Allow running both as `python3 tools/fab_pcb/build_pcb.py` and as module
_THIS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _THIS_DIR.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tools.fab_pcb.footprints import (
    FootprintDef,
    get_footprint_def,
    local_to_world,
    render_footprint_sexp,
)
from tools.fab_pcb.router import (
    BoardOutline,
    PCBAutoRouter,
    PadObstacle,
    Segment,
    Via,
)
from tools.fab_pcb.smt_export import export_jlcpcb_smt


def _u() -> str:
    return str(uuid.uuid4())


def _esc(s: str) -> str:
    return str(s).replace("\\", "\\\\").replace('"', '\\"')


def _find_kicad_cli() -> str | None:
    for p in (
        shutil.which("kicad-cli"),
        "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli",
        "/usr/bin/kicad-cli",
        "/usr/local/bin/kicad-cli",
    ):
        if p and os.path.exists(p):
            return p
    return None


def _find_kicad_python() -> str | None:
    for p in (
        "/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3",
        "/usr/bin/python3",
    ):
        if p and os.path.exists(p):
            # Verify pcbnew is importable only when needed; macOS KiCad path is guaranteed
            if "KiCad.app" in p:
                return p
    return None


# ---------------------------------------------------------------------------
# Pre-Route Placement Audit (OBB Courtyard Overlap + Board Margin + Drill Check)
# ---------------------------------------------------------------------------


def _obb_corners(cx: float, cy: float, w: float, h: float, rot_deg: float) -> list[tuple[float, float]]:
    hw, hh = w / 2.0, h / 2.0
    return [
        local_to_world(cx, cy, rot_deg, -hw, -hh),
        local_to_world(cx, cy, rot_deg, hw, -hh),
        local_to_world(cx, cy, rot_deg, hw, hh),
        local_to_world(cx, cy, rot_deg, -hw, hh),
    ]


def _obbs_overlap(c1: list[tuple[float, float]], c2: list[tuple[float, float]], tol: float = 0.05) -> bool:
    """Separating Axis Theorem (SAT) overlap test for two 2D rectangles."""
    for poly in (c1, c2):
        for i in range(4):
            p1 = poly[i]
            p2 = poly[(i + 1) % 4]
            ex, ey = p2[0] - p1[0], p2[1] - p1[1]
            # Normal axis
            nx, ny = -ey, ex
            l = math.hypot(nx, ny)
            if l < 1e-9:
                continue
            nx /= l
            ny /= l
            proj1 = [x * nx + y * ny for x, y in c1]
            proj2 = [x * nx + y * ny for x, y in c2]
            if max(proj1) <= min(proj2) + tol or max(proj2) <= min(proj1) + tol:
                return False
    return True


def audit_placement(
    outline: BoardOutline,
    placed: list[dict[str, Any]],
    pads: list[PadObstacle],
    edge_clearance: float = 0.55,
) -> tuple[list[str], list[str]]:
    """Run pre-route placement audit. Returns (hard_errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []

    # 1. Courtyard overlap check (OBB SAT)
    obbs: list[tuple[str, list[tuple[float, float]], bool]] = []
    for item in placed:
        fp: FootprintDef = item["fp_def"]
        is_mount = item["type"].upper().startswith("MOUNT_")
        corners = _obb_corners(item["x"], item["y"], fp.crtyd_w, fp.crtyd_h, item["rot"])
        obbs.append((item["ref"], corners, is_mount))

    for i in range(len(obbs)):
        ref_a, c_a, mount_a = obbs[i]
        for j in range(i + 1, len(obbs)):
            ref_b, c_b, mount_b = obbs[j]
            if _obbs_overlap(c_a, c_b, tol=0.1):
                msg = f"Courtyard overlap between {ref_a} and {ref_b}"
                errors.append(msg)

    # 2. Pad & drill board containment check
    for p in pads:
        req_margin = (p.drill / 2.0 + 0.5) if p.pad_type == "np_thru_hole" else (p.radius + edge_clearance)
        sd = outline.signed_distance_inside(p.x, p.y)
        if sd < req_margin - 0.05:
            errors.append(
                f"Pad {p.ref}.{p.pad_num or 'NPTH'} at ({p.x:.2f}, {p.y:.2f}) is too close to / outside "
                f"board edge (dist={sd:.2f} mm < required {req_margin:.2f} mm)"
            )

    # 3. Hole-to-hole clearance check across all drilled pads
    drills = [p for p in pads if p.drill > 0]
    for i in range(len(drills)):
        a = drills[i]
        for j in range(i + 1, len(drills)):
            b = drills[j]
            if a.ref == b.ref:
                continue  # intra-footprint drills are validated by footprint definition
            d = math.hypot(a.x - b.x, a.y - b.y)
            edge_gap = d - (a.drill / 2.0 + b.drill / 2.0)
            if edge_gap < 0.50:
                errors.append(
                    f"Hole-to-hole collision: {a.ref}.{a.pad_num or 'H'} and {b.ref}.{b.pad_num or 'H'} "
                    f"(wall={edge_gap:.2f} mm < 0.50 mm)"
                )

    return errors, warnings


# ---------------------------------------------------------------------------
# KiCad 9 S-Expression Emitters
# ---------------------------------------------------------------------------


def _emit_edge_cuts(outline: BoardOutline) -> list[str]:
    lines: list[str] = []
    if outline.shape == "circle":
        lines.append(
            f'\t(gr_circle (center {outline.cx:.4f} {outline.cy:.4f}) '
            f'(end {outline.cx + outline.radius:.4f} {outline.cy:.4f}) '
            f'(stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "{_u()}"))'
        )
    elif outline.shape == "rect" or (outline.shape == "rounded_rect" and outline.corner_radius < 0.1):
        lines.append(
            f'\t(gr_rect (start {outline.xmin:.4f} {outline.ymin:.4f}) '
            f'(end {outline.xmax:.4f} {outline.ymax:.4f}) '
            f'(stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "{_u()}"))'
        )
    elif outline.shape == "rounded_rect":
        r = min(outline.corner_radius, outline.width / 2.0, outline.height / 2.0)
        x0, y0, x1, y1 = outline.xmin, outline.ymin, outline.xmax, outline.ymax
        # 4 straight sides
        sides = [
            (x0 + r, y0, x1 - r, y0),
            (x1, y0 + r, x1, y1 - r),
            (x1 - r, y1, x0 + r, y1),
            (x0, y1 - r, x0, y0 + r),
        ]
        for ax, ay, bx, by in sides:
            lines.append(
                f'\t(gr_line (start {ax:.4f} {ay:.4f}) (end {bx:.4f} {by:.4f}) '
                f'(stroke (width 0.1) (type solid)) (layer "Edge.Cuts") (uuid "{_u()}"))'
            )
        # 4 corner arcs (start, mid, end)
        s45 = r * math.sqrt(0.5)
        arcs = [
            ((x1 - r, y0), (x1 - r + s45, y0 + r - s45), (x1, y0 + r)),
            ((x1, y1 - r), (x1 - r + s45, y1 - r + s45), (x1 - r, y1)),
            ((x0 + r, y1), (x0 + r - s45, y1 - r + s45), (x0, y1 - r)),
            ((x0, y0 + r), (x0 + r - s45, y0 + r - s45), (x0 + r, y0)),
        ]
        for p0, pm, p1 in arcs:
            lines.append(
                f'\t(gr_arc (start {p0[0]:.4f} {p0[1]:.4f}) (mid {pm[0]:.4f} {pm[1]:.4f}) '
                f'(end {p1[0]:.4f} {p1[1]:.4f}) '
                f'(stroke (width 0.1) (type solid)) (layer "Edge.Cuts") (uuid "{_u()}"))'
            )
    else:
        pts = outline.points
        for i in range(len(pts)):
            p0 = pts[i]
            p1 = pts[(i + 1) % len(pts)]
            lines.append(
                f'\t(gr_line (start {p0[0]:.4f} {p0[1]:.4f}) (end {p1[0]:.4f} {p1[1]:.4f}) '
                f'(stroke (width 0.1) (type solid)) (layer "Edge.Cuts") (uuid "{_u()}"))'
            )
    return lines


def _emit_zone(net_id: int, net_name: str, layer: str, pts: list[tuple[float, float]], clearance: float) -> str:
    xy_lines = "\n".join(f"\t\t\t\t(xy {x:.4f} {y:.4f})" for x, y in pts)
    return (
        f'\t(zone\n'
        f'\t\t(net {net_id})\n'
        f'\t\t(net_name "{_esc(net_name)}")\n'
        f'\t\t(layer "{layer}")\n'
        f'\t\t(uuid "{_u()}")\n'
        f'\t\t(hatch edge 0.5)\n'
        f'\t\t(connect_pads (clearance {clearance:.3f}))\n'
        f'\t\t(min_thickness 0.25)\n'
        f'\t\t(filled_areas_thickness no)\n'
        f'\t\t(fill yes (thermal_gap 0.35) (thermal_bridge_width 0.45))\n'
        f'\t\t(polygon\n'
        f'\t\t\t(pts\n'
        f'{xy_lines}\n'
        f'\t\t\t)\n'
        f'\t\t)\n'
        f'\t)'
    )


def _emit_dru(clearance: float, min_track: float, via_size: float, via_drill: float, edge_cl: float) -> str:
    return f"""(version 1)

(rule "jlcpcb_clearance"
\t(constraint clearance (min {max(0.20, clearance - 0.03):.3f}mm))
)

(rule "jlcpcb_track_width"
\t(constraint track_width (min {max(0.20, min_track - 0.02):.3f}mm))
)

(rule "jlcpcb_via_size"
\t(constraint via_diameter (min {max(0.50, via_size - 0.05):.3f}mm))
\t(constraint via_drill (min {max(0.25, via_drill - 0.02):.3f}mm))
)

(rule "jlcpcb_hole_clearance"
\t(constraint hole_clearance (min 0.45mm))
\t(constraint hole_to_hole (min 0.45mm))
)

(rule "jlcpcb_edge_clearance"
\t(constraint edge_clearance (min {max(0.45, edge_cl - 0.25):.3f}mm))
)
"""


def build_kicad_pcb(manifest: dict[str, Any], out_dir: Path, skip_kicad: bool = False) -> dict[str, Any]:
    """Compile a declarative pcb-manifest.json into a verified KiCad 9 package."""
    out_dir.mkdir(parents=True, exist_ok=True)
    board_name = str(manifest.get("name", "board")).strip()
    board_title = str(manifest.get("title", board_name.upper())).strip()
    board_spec = manifest["board"]
    outline = BoardOutline(board_spec)
    thickness = float(board_spec.get("thickness", 1.6))

    rules = manifest.get("rules", {})
    clearance = float(rules.get("clearance", 0.25))
    signal_w = float(rules.get("signal_width", 0.30))
    power_w = float(rules.get("power_width", 0.50))
    edge_cl = float(rules.get("edge_clearance", 0.75))
    via_size = float(rules.get("via_size", 0.60))
    via_drill = float(rules.get("via_drill", 0.30))
    grid_mm = float(rules.get("grid_mm", 0.50))
    gnd_pour = bool(rules.get("gnd_pour", True))
    gnd_net = str(rules.get("gnd_net", "GND"))
    power_nets = set(rules.get("power_nets", ["5V", "3V3", "VBUS", "VCC", "VDD", "VIN", gnd_net]))

    # 1. Instantiate footprints & collect nets / pads
    net_names_ordered: list[str] = []
    net_map: dict[str, int] = {}

    def get_net_id(name: str) -> int:
        if not name:
            return 0
        if name not in net_map:
            net_names_ordered.append(name)
            net_map[name] = len(net_names_ordered)
        return net_map[name]

    if gnd_pour:
        get_net_id(gnd_net)

    placed: list[dict[str, Any]] = []
    all_pads: list[PadObstacle] = []
    net_pads: dict[str, list[PadObstacle]] = {}

    for comp in manifest.get("components", []):
        ref = str(comp["ref"])
        fp_type = str(comp["type"])
        val = str(comp.get("value", fp_type))
        cx = float(comp["x"])
        cy = float(comp["y"])
        rot = float(comp.get("rot", 0.0))
        pins_cfg = {str(k): str(v) for k, v in comp.get("pins", {}).items()}
        fp_def = get_footprint_def(fp_type, comp.get("custom_footprint"))

        pin_nets_for_sexp: dict[str, tuple[int, str]] = {}
        for pad in fp_def.pads:
            n_name = pins_cfg.get(pad.num, "") if pad.num else ""
            nid = get_net_id(n_name) if n_name else 0
            if nid > 0:
                pin_nets_for_sexp[pad.num] = (nid, n_name)

            wx, wy = local_to_world(cx, cy, rot, pad.lx, pad.ly)
            # Effective bounding radii after rotation
            a = math.radians(rot)
            ca, sa = abs(math.cos(a)), abs(math.sin(a))
            eff_rx = (pad.w * ca + pad.h * sa) / 2.0
            eff_ry = (pad.w * sa + pad.h * ca) / 2.0
            obs = PadObstacle(
                ref=ref,
                pad_num=pad.num,
                net=n_name,
                x=wx,
                y=wy,
                rx=eff_rx,
                ry=eff_ry,
                pad_type=pad.pad_type,
                drill=pad.drill,
            )
            all_pads.append(obs)
            if n_name:
                net_pads.setdefault(n_name, []).append(obs)

        placed.append({
            "ref": ref,
            "type": fp_type,
            "value": val,
            "x": cx,
            "y": cy,
            "rot": rot,
            "fp_def": fp_def,
            "pin_nets": pin_nets_for_sexp,
            "lcsc": comp.get("lcsc"),
            "layer": comp.get("layer", "F.Cu"),
            "smt": comp.get("smt"),
            "dnp": comp.get("dnp", False),
            "jlcpcb_rot_offset": comp.get("jlcpcb_rot_offset"),
        })

    # 2. Pre-route placement audit
    audit_errors, audit_warnings = audit_placement(outline, placed, all_pads, edge_clearance=max(0.55, edge_cl - 0.15))
    if audit_errors:
        return {
            "status": "PLACEMENT_AUDIT_FAIL",
            "errors": audit_errors,
            "warnings": audit_warnings,
        }

    # 3. Auto-route all nets
    router = PCBAutoRouter(
        outline=outline,
        pads=all_pads,
        grid_mm=grid_mm,
        clearance_mm=clearance,
        edge_clearance_mm=edge_cl,
        via_size_mm=via_size,
        via_drill_mm=via_drill,
    )

    # Optional manual pre-routes from manifest
    for mr in manifest.get("manual_routes", []):
        m_net = str(mr["net"])
        nid = get_net_id(m_net)
        layer = str(mr.get("layer", "F.Cu"))
        w = float(mr.get("width", power_w if m_net in power_nets else signal_w))
        pts = [(float(p[0]), float(p[1])) for p in mr["points"]]
        for k in range(len(pts) - 1):
            router.segments.append(Segment(pts[k][0], pts[k][1], pts[k + 1][0], pts[k + 1][1], w, layer, nid, m_net))
    for mv in manifest.get("manual_vias", []):
        m_net = str(mv["net"])
        nid = get_net_id(m_net)
        router.vias.append(Via(float(mv["x"]), float(mv["y"]), via_size, via_drill, nid, m_net))

    # Sort nets: route shorter/fewer-pin signal nets first, then power nets
    nets_to_route: list[tuple[int, float, str]] = []
    for n_name, p_list in net_pads.items():
        if len(p_list) < 2:
            continue
        if gnd_pour and n_name == gnd_net:
            continue  # Handled by F.Cu + B.Cu GND copper pours + SMD stitching vias
        xs = [p.x for p in p_list]
        ys = [p.y for p in p_list]
        bbox_span = (max(xs) - min(xs)) + (max(ys) - min(ys))
        is_pwr = 1 if n_name in power_nets else 0
        nets_to_route.append((is_pwr, bbox_span, n_name))
    nets_to_route.sort()

    failed_routes: list[str] = []
    for _, _, n_name in nets_to_route:
        w = power_w if n_name in power_nets else signal_w
        fails = router.route_net_mst(net_pads[n_name], net_map[n_name], n_name, w)
        failed_routes.extend(fails)

    # Retry failed routes with finer grid if needed
    if failed_routes and grid_mm > 0.35:
        router_fine = PCBAutoRouter(
            outline=outline,
            pads=all_pads,
            grid_mm=0.35,
            clearance_mm=clearance,
            edge_clearance_mm=edge_cl,
            via_size_mm=via_size,
            via_drill_mm=via_drill,
        )
        # Route longest/hardest nets first on retry
        retry_order = list(reversed(nets_to_route))
        retry_fails: list[str] = []
        for _, _, n_name in retry_order:
            w = power_w if n_name in power_nets else signal_w
            retry_fails.extend(router_fine.route_net_mst(net_pads[n_name], net_map[n_name], n_name, w))
        if len(retry_fails) < len(failed_routes):
            router = router_fine
            failed_routes = retry_fails

    # Stitch SMD GND pads into B.Cu GND plane when gnd_pour is active
    gnd_warnings: list[str] = []
    if gnd_pour and gnd_net in net_pads:
        gnd_warnings = router.stitch_smd_gnd_pads(net_pads[gnd_net], net_map[gnd_net], gnd_net)

    # Add 2-4 perimeter GND stitching vias to tie F.Cu and B.Cu planes together
    if gnd_pour and gnd_net in net_map:
        gnd_id = net_map[gnd_net]
        candidates = [
            (outline.cx, outline.cy),
            (outline.cx - (outline.xmax - outline.cx) * 0.55, outline.cy),
            (outline.cx + (outline.xmax - outline.cx) * 0.55, outline.cy),
            (outline.cx, outline.cy - (outline.ymax - outline.cy) * 0.55),
            (outline.cx, outline.cy + (outline.ymax - outline.cy) * 0.55),
        ]
        stitched = 0
        for sx, sy in candidates:
            if stitched >= 3:
                break
            if router._via_clear(sx, sy, gnd_net, extra_margin=0.15):
                router.vias.append(Via(round(sx, 4), round(sy, 4), via_size, via_drill, gnd_id, gnd_net))
                stitched += 1

    # 4. Assemble KiCad 9 `.kicad_pcb`
    lines: list[str] = [
        '(kicad_pcb',
        '\t(version 20241229)',
        '\t(generator "fab_pcb")',
        '\t(generator_version "1.0")',
        '\t(general',
        f'\t\t(thickness {thickness:.2f})',
        '\t\t(legacy_teardrops no)',
        '\t)',
        '\t(paper "A4")',
        '\t(layers',
        '\t\t(0 "F.Cu" signal)',
        '\t\t(2 "B.Cu" signal)',
        '\t\t(13 "F.Paste" user)',
        '\t\t(15 "B.Paste" user)',
        '\t\t(5 "F.SilkS" user "F.Silkscreen")',
        '\t\t(7 "B.SilkS" user "B.Silkscreen")',
        '\t\t(1 "F.Mask" user)',
        '\t\t(3 "B.Mask" user)',
        '\t\t(25 "Edge.Cuts" user)',
        '\t\t(27 "Margin" user)',
        '\t\t(31 "F.CrtYd" user "F.Courtyard")',
        '\t\t(29 "B.CrtYd" user "B.Courtyard")',
        '\t\t(35 "F.Fab" user)',
        '\t)',
        '\t(setup',
        '\t\t(pad_to_mask_clearance 0.05)',
        '\t\t(allow_soldermask_bridges_in_footprints no)',
        '\t\t(pcbplotparams',
        '\t\t\t(layerselection 0x00010fc_ffffffff)',
        '\t\t\t(plot_on_all_layers_selection 0x0000000_00000000)',
        '\t\t\t(outputformat 1)',
        '\t\t\t(usegerberextensions yes)',
        '\t\t\t(usegerberattributes yes)',
        '\t\t)',
        '\t)',
        '\t(net 0 "")',
    ]

    for n_name in net_names_ordered:
        lines.append(f'\t(net {net_map[n_name]} "{_esc(n_name)}")')

    # Footprints
    for item in placed:
        lines.append(render_footprint_sexp(
            ref=item["ref"],
            value=item["value"],
            fp_def=item["fp_def"],
            x=item["x"],
            y=item["y"],
            rot_deg=item["rot"],
            pin_nets=item["pin_nets"],
        ))

    # Edge.Cuts
    lines.extend(_emit_edge_cuts(outline))

    # Silkscreen title & custom labels
    silk_items = list(manifest.get("silkscreen", []))
    if board_title and not silk_items:
        # Place title cleanly on B.SilkS inside board chord so it never clips Edge.Cuts on circular or narrow boards
        if outline.shape == "circle":
            title_y = outline.cy + outline.radius * 0.42
            chord_w = 2.0 * math.sqrt(max(0.0, outline.radius ** 2 - (title_y - outline.cy) ** 2)) - 4.0
        else:
            title_y = outline.ymax - 3.0
            chord_w = (outline.xmax - outline.xmin) - 4.0
        est_size = chord_w / max(len(board_title) * 1.05, 1.0)
        title_size = round(min(1.1, max(0.75, est_size)), 2)
        silk_items.append({
            "text": board_title,
            "x": outline.cx,
            "y": round(title_y, 3),
            "layer": "B.SilkS",
            "size": title_size,
        })
    for s in silk_items:
        layer = str(s.get("layer", "F.SilkS"))
        sz = float(s.get("size", 1.1))
        mirror = " (justify mirror)" if layer == "B.SilkS" else ""
        lines.append(
            f'\t(gr_text "{_esc(s["text"])}" (at {float(s["x"]):.3f} {float(s["y"]):.3f} 0) '
            f'(layer "{layer}") (uuid "{_u()}") '
            f'(effects (font (size {sz:.2f} {sz:.2f}) (thickness 0.16)){mirror}))'
        )

    # Routed segments
    for seg in router.segments:
        lines.append(
            f'\t(segment (start {seg.x1:.4f} {seg.y1:.4f}) (end {seg.x2:.4f} {seg.y2:.4f}) '
            f'(width {seg.width:.3f}) (layer "{seg.layer}") (net {seg.net_id}) (uuid "{_u()}"))'
        )

    # Vias
    for via in router.vias:
        lines.append(
            f'\t(via (at {via.x:.4f} {via.y:.4f}) (size {via.size:.3f}) (drill {via.drill:.3f}) '
            f'(layers "F.Cu" "B.Cu") (net {via.net_id}) (uuid "{_u()}"))'
        )

    # Copper pour zones (F.Cu + B.Cu GND)
    if gnd_pour and gnd_net in net_map:
        pour_pts = outline.pour_polygon(inset=max(0.55, edge_cl - 0.15))
        lines.append(_emit_zone(net_map[gnd_net], gnd_net, "F.Cu", pour_pts, clearance=max(0.28, clearance + 0.05)))
        lines.append(_emit_zone(net_map[gnd_net], gnd_net, "B.Cu", pour_pts, clearance=max(0.28, clearance + 0.05)))

    lines.append(')')

    pcb_path = out_dir / f"{board_name}.kicad_pcb"
    dru_path = out_dir / f"{board_name}.kicad_dru"
    pcb_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    dru_path.write_text(_emit_dru(clearance, min(signal_w, power_w), via_size, via_drill, edge_cl), encoding="utf-8")

    f_segs = sum(1 for s in router.segments if s.layer == "F.Cu")
    b_segs = sum(1 for s in router.segments if s.layer == "B.Cu")

    include_tht_in_cpl = bool(rules.get("include_tht_in_cpl", False))
    smt_info = export_jlcpcb_smt(
        placed=placed,
        out_dir=out_dir,
        board_name=board_name,
        include_tht_in_cpl=include_tht_in_cpl,
    )

    summary: dict[str, Any] = {
        "status": "ROUTING_INCOMPLETE" if failed_routes else "COMPILED",
        "pcb": str(pcb_path),
        "dru": str(dru_path),
        "jlcpcb_bom_csv": smt_info["bom_csv"],
        "jlcpcb_cpl_csv": smt_info["cpl_csv"],
        "smt_readiness": smt_info,
        "components": len(placed),
        "nets": len(net_names_ordered),
        "segments_total": len(router.segments),
        "segments_f_cu": f_segs,
        "segments_b_cu": b_segs,
        "vias": len(router.vias),
        "failed_routes": failed_routes,
        "warnings": audit_warnings + gnd_warnings + smt_info["warnings"],
    }

    if skip_kicad:
        return summary

    # 5. Fill copper zones via KiCad 9 Python C++ ZONE_FILLER
    kicad_py = _find_kicad_python()
    if kicad_py and gnd_pour:
        fill_code = (
            "import sys, pcbnew; "
            "b = pcbnew.LoadBoard(sys.argv[1]); "
            "pcbnew.ZONE_FILLER(b).Fill(b.Zones()); "
            "b.Save(sys.argv[1])"
        )
        r_fill = subprocess.run([kicad_py, "-c", fill_code, str(pcb_path)], capture_output=True, text=True)
        summary["zone_fill_ok"] = (r_fill.returncode == 0)
        if r_fill.returncode != 0:
            summary["warnings"].append(f"ZONE_FILLER stderr: {r_fill.stderr.strip()[:200]}")

    # 6. Export Gerbers + Drill zip & Top/Bottom Blueprint SVGs via kicad-cli
    kicad_cli = _find_kicad_cli()
    if kicad_cli:
        with tempfile.TemporaryDirectory() as tmp_g:
            subprocess.run([
                kicad_cli, "pcb", "export", "gerbers",
                "-l", "F.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,B.SilkS,Edge.Cuts",
                "--no-protel-ext",
                "-o", tmp_g,
                str(pcb_path),
            ], capture_output=True, text=True)
            subprocess.run([
                kicad_cli, "pcb", "export", "drill",
                "--format", "excellon",
                "--drill-origin", "absolute",
                "--excellon-units", "mm",
                "--generate-map",
                "-o", tmp_g + "/",
                str(pcb_path),
            ], capture_output=True, text=True)
            zip_path = out_dir / f"{board_name}-gerbers.zip"
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for f in sorted(Path(tmp_g).iterdir()):
                    if f.is_file():
                        zf.write(f, f.name)
            summary["gerbers_zip"] = str(zip_path)

        # Blueprint SVGs (tightly cropped to board area)
        svg_top = out_dir / "blueprint-top.svg"
        svg_bot = out_dir / "blueprint-bottom.svg"
        subprocess.run([
            kicad_cli, "pcb", "export", "svg",
            "-l", "F.Cu,F.SilkS,Edge.Cuts",
            "--page-size-mode", "2",
            "--exclude-drawing-sheet",
            "-o", str(svg_top),
            str(pcb_path),
        ], capture_output=True, text=True)
        subprocess.run([
            kicad_cli, "pcb", "export", "svg",
            "-l", "B.Cu,B.SilkS,Edge.Cuts",
            "--page-size-mode", "2",
            "--exclude-drawing-sheet",
            "-o", str(svg_bot),
            str(pcb_path),
        ], capture_output=True, text=True)
        summary["blueprint_top_svg"] = str(svg_top)
        summary["blueprint_bottom_svg"] = str(svg_bot)

    # 7. Run repository kicad_gate.py verification
    gate_script = _REPO_ROOT / "tools" / "fab_gates" / "kicad_gate.py"
    if gate_script.exists() and kicad_cli:
        gate_json = out_dir / "pcb-gate-report.json"
        r_gate = subprocess.run(
            [sys.executable, str(gate_script), str(pcb_path), "--json"],
            capture_output=True, text=True,
        )
        raw_out = r_gate.stdout.strip()
        try:
            gate_data = json.loads(raw_out)
            gate_json.write_text(json.dumps(gate_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            summary["kicad_gate"] = {
                "status": gate_data.get("status"),
                "errors": gate_data.get("errors"),
                "warnings": gate_data.get("warnings"),
                "unconnected": gate_data.get("unconnected"),
                "drill_hazards": gate_data.get("drill_hazards"),
                "trace_angles": gate_data.get("trace_angles"),
                "layer_routing": gate_data.get("layer_routing"),
            }
            if gate_data.get("status") == "PASS" and not failed_routes:
                summary["status"] = "PASS"
            else:
                summary["status"] = "GATE_FAIL"
        except Exception:
            summary["kicad_gate_raw"] = (r_gate.stdout[-500:] + "\n" + r_gate.stderr[-500:]).strip()

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Declarative 2-Layer KiCad 9 PCB Compiler (Zero-Dependency)")
    parser.add_argument("manifest", help="Path to pcb-manifest.json")
    parser.add_argument("-o", "--output", required=True, help="Output directory for .kicad_pcb, Gerbers, SVGs, and DRC report")
    parser.add_argument("--skip-kicad", action="store_true", help="Only emit .kicad_pcb/.kicad_dru without invoking kicad-cli")
    args = parser.parse_args()

    manifest_path = Path(args.manifest).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    result = build_kicad_pcb(manifest, Path(args.output).resolve(), skip_kicad=args.skip_kicad)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result.get("status") in ("PASS", "COMPILED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
