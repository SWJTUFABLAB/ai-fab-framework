#!/usr/bin/env python3
"""Generate EXP-0106 One-Page Chaihuo Laser Calibration Card (1:1 mm SVG) & Record E3 Measurements.

Upgraded in Phase 4 (RES-0022) to cover both CO2 (10600 nm) and Blue Diode (450 nm)
calibration in a single 170 x 145 mm SVG coupon that passes ``tools/fab_gates/laser_gate.py``
with 0 failures:

  1A. X-Axis Cumulative Kerf Strip (10 x 10 mm bars -> kerf_x = (100 - Lx) / 10)
  1B. Y-Axis Cumulative Kerf Strip (5 x 6 mm bars  -> kerf_y = (30 - Ly) / 5, for diode spot asymmetry)
  2.  4x4 Power/Speed Reference Matrix (5 x 5 mm squares, 3 mm spacing)
  3.  13-Step 45-deg Chamfered Press-Fit Comb (t-0.45..t+0.15 mm, step 0.05 mm)
  4A. SpringFit Compliant Test Slot (from tools/fab_cad/laser_primitives.py)
  4B. FoolProof Asymmetric Finger-Joint Strip (poka-yoke 180-deg flip prevention)
  5.  3-Zone Living Hinge Bend Strip (1.0 / 1.5 / 2.0 mm ribs, ``data-kerf-offset="0"``)

Layer color convention (matching tools/fab_cad/laser_primitives.py):
  - #00FF00 (green):  Engrave / score labels (run 1st)
  - #0000FF (blue):   Inner cuts / slots / zero-kerf slits (run 2nd)
  - #FF0000 (red):    Outer perimeter cut (run 3rd / last)

Also supports ``--record-measurement`` to compute X/Y kerf from physical caliper
readings and emit a schema-valid ``fab-laser-material-process/v1`` YAML block plus
an xTool Studio / LightBurn / Ruida SmartCarve process card.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.fab_cad.laser_calibration import (  # noqa: E402
    build_make_profile_record,
    compute_kerf_from_measurements,
    format_make_profile_yaml,
    render_cam_process_card_markdown,
)
from tools.fab_cad.laser_primitives import (  # noqa: E402
    finger_joint_panel_spec,
    springfit_slot_panel_spec,
)


def _svg_line(x1: float, y1: float, x2: float, y2: float) -> str:
    return f'<line x1="{x1:.3f}" y1="{y1:.3f}" x2="{x2:.3f}" y2="{y2:.3f}"/>'


def _svg_rect(x: float, y: float, w: float, h: float, rx: float = 0.0) -> str:
    if rx > 0:
        return f'<rect x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" height="{h:.3f}" rx="{rx:.3f}" ry="{rx:.3f}"/>'
    return f'<rect x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" height="{h:.3f}"/>'


def _svg_poly(pts: list[tuple[float, float]] | list[list[float]]) -> str:
    s = " ".join(f"{float(x):.3f},{float(y):.3f}" for x, y in pts)
    return f'<polygon points="{s}"/>'


def _svg_text(x: float, y: float, text: str, size: float = 2.4, anchor: str = "middle") -> str:
    safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return (
        f'<text x="{x:.3f}" y="{y:.3f}" font-family="Helvetica, Arial, sans-serif" '
        f'font-size="{size:.2f}" text-anchor="{anchor}" fill="#00FF00" stroke="none">{safe}</text>'
    )


def _translate_outline(outline: list[list[float]], dx: float, dy: float) -> list[tuple[float, float]]:
    return [(float(p[0]) + dx, float(p[1]) + dy) for p in outline]


def build_calibration_card(
    thickness_mm: float = 3.0,
    kerf_mm: float = 0.11,
    out_svg: Path | None = None,
) -> dict:
    card_w = 170.0
    card_h = 145.0

    engrave: list[str] = []
    inner_closed: list[str] = []
    kerf_strip_x_lines: list[str] = []
    kerf_strip_y_lines: list[str] = []
    hinge_slit_lines: list[str] = []
    outer: list[str] = []

    # Header (engraved)
    engrave.append(
        _svg_text(
            card_w / 2.0,
            6.0,
            f"CHAIHUO LASER CALIBRATION CARD (EXP-0106 v2) | t={thickness_mm:.2f}mm | 1:1 mm",
            size=3.0,
        )
    )
    engrave.append(
        _svg_text(
            card_w / 2.0,
            9.5,
            "GREEN=ENGRAVE(1st)  BLUE=INNER(2nd)  RED=OUTER(3rd) | CAM KERF OFFSET=0.0mm ON SLITS",
            size=2.0,
        )
    )

    # ------------------------------------------------------------------
    # ZONE 1A: X-Axis Cumulative Kerf Strip (10 x 10 mm bars, 11 cuts)
    # x=8..108, y=16..28 -> kerf_x = (100 - Lx) / 10
    # ------------------------------------------------------------------
    kx0, ky0 = 8.0, 16.0
    bar_w, bar_h, n_bars_x = 10.0, 12.0, 10
    engrave.append(
        _svg_text(kx0, ky0 - 1.4, "1A. X-KERF: 10x10mm (kerf_x=(100-Lx)/10)", size=2.1, anchor="start")
    )
    kerf_strip_x_lines.append(_svg_line(kx0, ky0, kx0 + n_bars_x * bar_w, ky0))
    kerf_strip_x_lines.append(_svg_line(kx0, ky0 + bar_h, kx0 + n_bars_x * bar_w, ky0 + bar_h))
    for i in range(n_bars_x + 1):
        xv = kx0 + i * bar_w
        kerf_strip_x_lines.append(_svg_line(xv, ky0, xv, ky0 + bar_h))
        if i < n_bars_x:
            engrave.append(_svg_text(xv + bar_w / 2.0, ky0 + bar_h / 2.0 + 0.8, str(i + 1), size=2.2))

    # ------------------------------------------------------------------
    # ZONE 1B: Y-Axis Cumulative Kerf Strip (5 x 6 mm bars, 6 cuts)
    # x=114..126, y=14..44 -> kerf_y = (30 - Ly) / 5 (rectangular diode spot check)
    # ------------------------------------------------------------------
    yx0, yy0 = 114.0, 14.0
    ybar_w, ybar_h, n_bars_y = 12.0, 6.0, 5
    engrave.append(_svg_text(yx0 + ybar_w / 2.0, yy0 - 1.2, "1B. Y-KERF", size=2.0))
    kerf_strip_y_lines.append(_svg_line(yx0, yy0, yx0, yy0 + n_bars_y * ybar_h))
    kerf_strip_y_lines.append(_svg_line(yx0 + ybar_w, yy0, yx0 + ybar_w, yy0 + n_bars_y * ybar_h))
    for j in range(n_bars_y + 1):
        yv = yy0 + j * ybar_h
        kerf_strip_y_lines.append(_svg_line(yx0, yv, yx0 + ybar_w, yv))
        if j < n_bars_y:
            engrave.append(_svg_text(yx0 + ybar_w / 2.0, yv + ybar_h / 2.0 + 0.7, f"Y{j + 1}", size=1.8))

    # ------------------------------------------------------------------
    # ZONE 2: 4x4 Micro Power/Speed Reference Matrix
    # x=132..161, y=14..43 (5x5 mm squares, 3 mm spacing)
    # ------------------------------------------------------------------
    mx0, my0 = 132.0, 14.0
    sq, gap = 5.0, 3.0
    engrave.append(_svg_text(mx0 + 14.5, my0 - 1.2, "2. 4x4 TEST", size=2.1))
    for r in range(4):
        for c in range(4):
            sx = mx0 + c * (sq + gap)
            sy = my0 + r * (sq + gap)
            inner_closed.append(_svg_rect(sx, sy, sq, sq))
            engrave.append(_svg_text(sx + sq / 2.0, sy + sq / 2.0 + 0.7, f"{r + 1}{c + 1}", size=1.7))

    # ------------------------------------------------------------------
    # ZONE 3: 13-Step 45-deg Chamfered Press-Fit Comb
    # x=8..146, y=52..74 (step 0.05 mm from t-0.45 to t+0.15)
    # ------------------------------------------------------------------
    cx0, cy0 = 8.0, 52.0
    comb_w, comb_h = 138.0, 22.0
    slot_depth = 10.0
    chamfer = 0.8
    offsets = [round(-0.45 + i * 0.05, 2) for i in range(13)]
    slot_widths = [round(thickness_mm + off, 2) for off in offsets]

    engrave.append(
        _svg_text(
            cx0,
            cy0 - 1.5,
            f"3. PRESS-FIT COMB (step 0.05mm, 45-deg lead-in, depth={slot_depth:.0f}mm)",
            size=2.1,
            anchor="start",
        )
    )
    pitch = 10.0
    pts: list[tuple[float, float]] = [(cx0, cy0 + comb_h), (cx0, cy0)]
    for idx, sw in enumerate(slot_widths):
        scx = cx0 + 9.0 + idx * pitch
        x_l = scx - sw / 2.0
        x_r = scx + sw / 2.0
        pts.extend(
            [
                (x_l - chamfer, cy0),
                (x_l, cy0 + chamfer),
                (x_l, cy0 + slot_depth),
                (x_r, cy0 + slot_depth),
                (x_r, cy0 + chamfer),
                (x_r + chamfer, cy0),
            ]
        )
        engrave.append(_svg_text(scx, cy0 + slot_depth + 4.5, f"{sw:.2f}", size=2.0))
    pts.extend([(cx0 + comb_w, cy0), (cx0 + comb_w, cy0 + comb_h)])
    inner_closed.append(_svg_poly(pts))

    # ------------------------------------------------------------------
    # ZONE 4A: SpringFit Compliant Test Slot (closed polygon from laser_primitives)
    # Placed at x=8..72, y=82..106 (64 x 24 mm)
    # ------------------------------------------------------------------
    sf_x0, sf_y0 = 8.0, 81.0
    sf_spec = springfit_slot_panel_spec(
        w_mm=64.0,
        h_mm=26.0,
        thickness_mm=thickness_mm,
        edge="top",
        slot_depth_mm=15.0,
        beam_w_mm=2.2,
        bump_mm=0.4,
        root_radius_mm=1.0,
        kerf_mm=kerf_mm,
    )
    engrave.append(_svg_text(sf_x0, sf_y0 - 1.3, "4A. SPRINGFIT COMPLIANT SLOT", size=2.0, anchor="start"))
    inner_closed.append(_svg_poly(_translate_outline(sf_spec["outline_mm"], sf_x0, sf_y0)))
    engrave.append(_svg_text(sf_x0 + 32.0, sf_y0 + 23.0, "SPRINGFIT R=1.0 b=2.2", size=1.8))

    # ------------------------------------------------------------------
    # ZONE 4B: FoolProof Asymmetric Finger-Joint Strip (closed polygon)
    # Placed at x=8..72, y=119..137 (64 x 18 mm body + top asymmetric tabs)
    # ------------------------------------------------------------------
    fp_x0, fp_y0 = 8.0, 119.0
    fp_spec = finger_joint_panel_spec(
        w_mm=64.0,
        h_mm=18.0,
        thickness_mm=thickness_mm,
        edges={"top": "tab", "bottom": "flat", "left": "flat", "right": "flat"},
        finger_w_mm=6.0,
        shoulder_w_mm=6.0,
        kerf_mm=kerf_mm,
        foolproof=True,
    )
    engrave.append(_svg_text(fp_x0, fp_y0 - 4.2, "4B. FOOLPROOF ASYMMETRIC FINGER", size=2.0, anchor="start"))
    inner_closed.append(_svg_poly(_translate_outline(fp_spec["outline_mm"], fp_x0, fp_y0)))
    engrave.append(_svg_text(fp_x0 + 32.0, fp_y0 + 11.5, "POKA-YOKE (+2mm SHIFT)", size=1.8))

    # ------------------------------------------------------------------
    # ZONE 5: 3-Zone Living Hinge Bend Strip (1.0 / 1.5 / 2.0 mm rib pitch)
    # Placed at x=80..162, y=82..135 (82 x 53 mm? Use 82 x 44 mm at y=86..130)
    # Slits wrapped in data-hinge-zone="true" data-kerf-offset="0"
    # ------------------------------------------------------------------
    hx0, hy0 = 80.0, 86.0
    hw, hh = 82.0, 44.0
    engrave.append(
        _svg_text(
            hx0 + hw / 2.0,
            hy0 - 1.5,
            "5. LIVING HINGE (SLITS // GRAIN) | KERF=0",
            size=2.0,
        )
    )
    inner_closed.append(_svg_rect(hx0, hy0, hw, hh, rx=1.5))

    zones = [
        ("1.0mm", hx0 + 6.0, 20.0, 1.0),
        ("1.5mm", hx0 + 30.0, 22.0, 1.5),
        ("2.0mm", hx0 + 56.0, 20.0, 2.0),
    ]
    bridge = 2.0
    for label, zx0, zw, rib in zones:
        engrave.append(_svg_text(zx0 + zw / 2.0, hy0 + 3.4, label, size=1.9))
        y_top = hy0 + 5.5
        y_bot = hy0 + hh - 3.0
        span_h = y_bot - y_top
        col = 0
        x_cur = zx0
        while x_cur <= zx0 + zw + 1e-6:
            if col % 2 == 0:
                mid = y_top + span_h / 2.0
                hinge_slit_lines.append(_svg_line(x_cur, y_top, x_cur, mid - bridge / 2.0))
                hinge_slit_lines.append(_svg_line(x_cur, mid + bridge / 2.0, x_cur, y_bot))
            else:
                hinge_slit_lines.append(_svg_line(x_cur, y_top + bridge, x_cur, y_bot - bridge))
            x_cur += rib
            col += 1

    # ------------------------------------------------------------------
    # Outer Card Boundary (RED, cut last)
    # ------------------------------------------------------------------
    outer.append(_svg_rect(0.0, 0.0, card_w, card_h, rx=2.0))

    svg_lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{card_w:.1f}mm" height="{card_h:.1f}mm" '
            f'viewBox="0 0 {card_w:.1f} {card_h:.1f}">'
        ),
        '  <g id="layer-engrave" stroke="#00FF00" stroke-width="0.1" fill="none">',
        *[f"    {el}" for el in engrave],
        "  </g>",
        '  <g id="layer-inner-cut" stroke="#0000FF" stroke-width="0.1" fill="none">',
        *[f"    {el}" for el in inner_closed],
        '    <g data-hinge-zone="true" data-kerf-offset="0" data-zone="kerf-strip-x">',
        *[f"      {el}" for el in kerf_strip_x_lines],
        "    </g>",
        '    <g data-hinge-zone="true" data-kerf-offset="0" data-zone="kerf-strip-y">',
        *[f"      {el}" for el in kerf_strip_y_lines],
        "    </g>",
        '    <g data-hinge-zone="true" data-kerf-offset="0" data-zone="living-hinge">',
        *[f"      {el}" for el in hinge_slit_lines],
        "    </g>",
        "  </g>",
        '  <g id="layer-outer-cut" stroke="#FF0000" stroke-width="0.1" fill="none">',
        *[f"    {el}" for el in outer],
        "  </g>",
        "</svg>",
    ]

    if out_svg is not None:
        out_svg.parent.mkdir(parents=True, exist_ok=True)
        out_svg.write_text("\n".join(svg_lines) + "\n", encoding="utf-8")

    return {
        "card_size_mm": [card_w, card_h],
        "nominal_thickness_mm": thickness_mm,
        "assumed_kerf_mm": kerf_mm,
        "slot_widths_mm": slot_widths,
        "zones": [
            "1A_kerf_strip_x_10x10mm",
            "1B_kerf_strip_y_5x6mm",
            "2_power_speed_4x4",
            "3_press_fit_comb_13step",
            "4A_springfit_compliant_slot",
            "4B_foolproof_asymmetric_finger",
            "5_living_hinge_zero_kerf",
        ],
        "engrave_elements": len(engrave),
        "inner_closed_elements": len(inner_closed),
        "zero_kerf_slit_elements": len(kerf_strip_x_lines) + len(kerf_strip_y_lines) + len(hinge_slit_lines),
        "outer_cut_elements": len(outer),
        "svg_path": str(out_svg) if out_svg else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate EXP-0106 Chaihuo Laser Calibration Card SVG or emit E3 Make Profile YAML."
    )
    parser.add_argument("--thickness", type=float, default=3.0, help="Nominal/measured sheet thickness in mm (default: 3.0)")
    parser.add_argument("--kerf", type=float, default=0.11, help="Assumed kerf in mm for SpringFit/FoolProof test coupons (default: 0.11)")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parent / "exports" / "chaihuo-laser-calibration-card-3mm.svg",
        help="Output SVG path",
    )

    # Phase 4 physical measurement writeback options
    parser.add_argument("--record-measurement", action="store_true", help="Compute kerf & emit material-process-schema.yaml entry + CAM process card")
    parser.add_argument("--method", choices=("strip10", "vernier_de40"), default="strip10", help="Kerf measurement method")
    parser.add_argument("--measured-x", type=float, default=None, help="strip10: measured total X length of 10 bars (nominal 100 mm)")
    parser.add_argument("--measured-y", type=float, default=None, help="strip10: measured total Y length of 5 bars (nominal 30 mm)")
    parser.add_argument("--vernier-x", type=float, default=None, help="vernier_de40: LightBurn D.E reading along X")
    parser.add_argument("--vernier-y", type=float, default=None, help="vernier_de40: LightBurn D.E reading along Y")
    parser.add_argument("--thickness-samples", type=str, default="", help="Comma-separated caliper readings in mm (e.g. '2.95,2.97,2.96')")
    parser.add_argument("--profile-id", type=str, default="MP-CHAIHUO-SMDX-BASSWOOD-3MM-002", help="Make Profile ID")
    parser.add_argument("--machine", type=str, default="Chaihuo SMDX 80-100W CO2", help="Machine model")
    parser.add_argument("--laser-source", type=str, default="co2_10600nm", help="co2_10600nm | blue_diode_450nm | ir_fiber_1064nm | uv_355nm")
    parser.add_argument("--cam", type=str, default="SmartCarve 4.3 / RDWorks", help="CAM software")
    parser.add_argument("--material", type=str, default="basswood_plywood", help="Material name")
    parser.add_argument("--material-family", type=str, default="plywood", help="Material family")
    parser.add_argument("--power-max", type=float, default=80.0, help="Max cutting power percent")
    parser.add_argument("--power-min", type=float, default=50.0, help="Min cutting power percent (Ruida corner power)")
    parser.add_argument("--speed-mm-s", type=float, default=None, help="Cutting speed in mm/s")
    parser.add_argument("--speed-mm-min", type=float, default=None, help="Cutting speed in mm/min (auto-converted to mm/s)")
    parser.add_argument("--passes", type=int, default=1, help="Number of passes")
    parser.add_argument("--notes", type=str, default="", help="Optional measurement notes")

    args = parser.parse_args()

    if args.record_measurement:
        samples = [float(s.strip()) for s in args.thickness_samples.split(",") if s.strip()]
        t_meas = round(sum(samples) / len(samples), 3) if samples else args.thickness
        kerf_res = compute_kerf_from_measurements(
            method=args.method,
            measured_x_mm=args.measured_x,
            measured_y_mm=args.measured_y,
            nominal_x_mm=100.0,
            cuts_x=10,
            nominal_y_mm=30.0,
            cuts_y=5,
            vernier_de_x=args.vernier_x,
            vernier_de_y=args.vernier_y,
            thickness_measured_mm=t_meas,
            material_family=args.material_family,
        )
        speed_s = args.speed_mm_s
        speed_min = args.speed_mm_min
        if speed_s is None and speed_min is None:
            speed_s = 30.0
        profile = build_make_profile_record(
            profile_id=args.profile_id,
            machine_model=args.machine,
            laser_source=args.laser_source,
            cam_software=args.cam,
            material_name=args.material,
            material_family=args.material_family,
            thickness_nominal_mm=args.thickness,
            thickness_measured_mm=t_meas,
            kerf_x_mm=kerf_res["kerf_x_mm"],
            kerf_y_mm=kerf_res["kerf_y_mm"] if (args.measured_y is not None or args.vernier_y is not None) else None,
            power_max_pct=args.power_max,
            power_min_pct=args.power_min,
            speed_mm_s=speed_s,
            speed_mm_min=speed_min,
            passes=args.passes,
            caliper_samples_mm=samples,
            physically_measured=True,
            notes=args.notes,
        )
        print("# === Paste into knowledge/domains/laser-enclosure/material-process-schema.yaml (make_profiles:) ===")
        print(format_make_profile_yaml(profile))
        print(render_cam_process_card_markdown(profile))
        return

    summary = build_calibration_card(thickness_mm=args.thickness, kerf_mm=args.kerf, out_svg=args.out)
    summary_path = args.out.with_suffix(".summary.json")
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
