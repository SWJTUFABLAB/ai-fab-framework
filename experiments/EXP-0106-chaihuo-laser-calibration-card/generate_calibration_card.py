#!/usr/bin/env python3
"""Generate EXP-0106 One-Page Chaihuo CO2 Laser Calibration Card (1:1 mm SVG).

Synthesizes Fab Academy 2022-2026 Week 3 best practices (incl. Chaihuo 2026
SMDX 80-100W CO2 baseline: 3mm basswood kerf=0.11mm, Min Power=50% / Max 80%)
into a single 150 x 120 mm compact calibration coupon with 5 zones:

  1. 10x10 mm Cumulative Kerf Strip (11 cuts -> kerf = (100 - L) / 10)
  2. 4x4 Power/Speed Reference Matrix (engraved labels + cut squares)
  3. Dual-Sided Press-Fit & 45-deg Chamfered Slot Comb (t-0.45..t+0.15, step 0.05)
  4. Cantilever Snap-Fit (25 deg, R=1mm root, 0.5mm deflection) + Flexure Pair
  5. 3-Zone Living Hinge Bend Strip (1.0 / 1.5 / 2.0 mm ribs, 10 divisions)

Layer color convention (matching tools/fab_cad/laser_primitives.py):
  - #00FF00 (green):  Engrave / score labels (run 1st)
  - #0000FF (blue):   Inner cuts / slots / hinge slits (run 2nd)
  - #FF0000 (red):    Outer perimeter cuts (run 3rd / last)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def _svg_line(x1: float, y1: float, x2: float, y2: float) -> str:
    return f'<line x1="{x1:.3f}" y1="{y1:.3f}" x2="{x2:.3f}" y2="{y2:.3f}"/>'


def _svg_rect(x: float, y: float, w: float, h: float, rx: float = 0.0) -> str:
    if rx > 0:
        return f'<rect x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" height="{h:.3f}" rx="{rx:.3f}" ry="{rx:.3f}"/>'
    return f'<rect x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" height="{h:.3f}"/>'


def _svg_poly(pts: list[tuple[float, float]]) -> str:
    s = " ".join(f"{x:.3f},{y:.3f}" for x, y in pts)
    return f'<polygon points="{s}"/>'


def _svg_text(x: float, y: float, text: str, size: float = 2.6, anchor: str = "middle") -> str:
    safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return (
        f'<text x="{x:.3f}" y="{y:.3f}" font-family="Helvetica, Arial, sans-serif" '
        f'font-size="{size:.2f}" text-anchor="{anchor}" fill="#00FF00" stroke="none">{safe}</text>'
    )


def build_calibration_card(thickness_mm: float = 3.0, out_svg: Path | None = None) -> dict:
    card_w = 150.0
    card_h = 120.0

    engrave: list[str] = []
    inner: list[str] = []
    outer: list[str] = []

    # Title header (engraved)
    engrave.append(
        _svg_text(
            75.0,
            6.0,
            f"CHAIHUO LASER CALIBRATION CARD (EXP-0106) | t_nom={thickness_mm:.2f}mm | 1:1 mm",
            size=3.0,
        )
    )
    engrave.append(
        _svg_text(
            75.0,
            9.5,
            "GREEN=ENGRAVE (1st)  BLUE=INNER CUT (2nd)  RED=OUTER CUT (3rd) | 1-PASS ONLY",
            size=2.1,
        )
    )

    # ------------------------------------------------------------------
    # ZONE 1: Cumulative Kerf Strip (10 x 10 mm bars, 11 single cuts)
    # Placed at x=6..106, y=14..28 (height 14 mm)
    # ------------------------------------------------------------------
    kx0, ky0 = 6.0, 14.0
    bar_w, bar_h, n_bars = 10.0, 14.0, 10
    engrave.append(_svg_text(kx0, ky0 - 1.2, "1. KERF STRIP: 10x10mm (kerf=(100-L)/10)", size=2.2, anchor="start"))
    # Shared-edge deduplicated grid: top + bottom horizontal lines, 11 vertical cuts
    inner.append(_svg_line(kx0, ky0, kx0 + n_bars * bar_w, ky0))
    inner.append(_svg_line(kx0, ky0 + bar_h, kx0 + n_bars * bar_w, ky0 + bar_h))
    for i in range(n_bars + 1):
        xv = kx0 + i * bar_w
        inner.append(_svg_line(xv, ky0, xv, ky0 + bar_h))
        if i < n_bars:
            engrave.append(_svg_text(xv + bar_w / 2.0, ky0 + bar_h / 2.0 + 0.9, str(i + 1), size=2.4))

    # ------------------------------------------------------------------
    # ZONE 2: 4x4 Micro Power/Speed Reference Matrix
    # Placed at x=112..144, y=14..46 (5x5 mm squares, 3 mm spacing >= 3mm rule)
    # ------------------------------------------------------------------
    mx0, my0 = 112.0, 14.0
    sq, gap = 5.0, 3.0
    engrave.append(_svg_text(mx0 + 14.5, my0 - 1.2, "2. 4x4 TEST", size=2.2))
    for r in range(4):
        for c in range(4):
            sx = mx0 + c * (sq + gap)
            sy = my0 + r * (sq + gap)
            inner.append(_svg_rect(sx, sy, sq, sq))
            engrave.append(_svg_text(sx + sq / 2.0, sy + sq / 2.0 + 0.8, f"{r+1}{c+1}", size=1.8))

    # ------------------------------------------------------------------
    # ZONE 3: Dual-Sided Press-Fit & 45-deg Chamfered Slot Comb
    # 13 slots: t-0.45 .. t+0.15 in 0.05 mm steps
    # Separate detachable comb coupon inside card at x=6..144, y=50..76
    # ------------------------------------------------------------------
    cx0, cy0 = 6.0, 52.0
    comb_w, comb_h = 138.0, 22.0
    slot_depth = 10.0
    chamfer = 0.8
    offsets = [round(-0.45 + i * 0.05, 2) for i in range(13)]
    slot_widths = [round(thickness_mm + off, 2) for off in offsets]

    engrave.append(
        _svg_text(
            cx0,
            cy0 - 1.5,
            f"3. PRESS-FIT COMB (step 0.05mm, 45-deg chamfer lead-in, slot depth={slot_depth:.0f}mm)",
            size=2.2,
            anchor="start",
        )
    )

    # Build closed polygon for comb coupon with 13 top slots (45-deg lead-in)
    # Center-to-center pitch = 10.0 mm, starting at x = cx0 + 9.0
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
        engrave.append(_svg_text(scx, cy0 + slot_depth + 4.5, f"{sw:.2f}", size=2.1))
    pts.extend([(cx0 + comb_w, cy0), (cx0 + comb_w, cy0 + comb_h)])
    # Put comb outline in inner cut (detached inside main card border)
    inner.append(_svg_poly(pts))

    # Mating test tab strip right beside/below: 2 plain + chamfered male tabs
    # Placed at x=6..42, y=80..112
    tx0, ty0 = 6.0, 80.0
    engrave.append(_svg_text(tx0, ty0 - 1.2, "4. SNAP & FLEXURE", size=2.2, anchor="start"))

    # 4A: Cantilever Snap-Fit coupon (deflection=0.5mm, entrance=25deg, root_r=1mm)
    # 34 x 14 mm rectangular body with cantilevered arm cut inside
    inner.append(_svg_rect(tx0, ty0, 34.0, 14.0, rx=1.0))
    # Cantilever slot cut: 18 mm long arm, 2.5 mm arm width, 1.5 mm gap + root stress-relief circle
    inner.append(_svg_line(tx0 + 6.0, ty0 + 4.0, tx0 + 26.0, ty0 + 4.0))
    inner.append(_svg_line(tx0 + 6.0, ty0 + 8.5, tx0 + 26.0, ty0 + 8.5))
    inner.append(f'<circle cx="{tx0 + 6.0:.3f}" cy="{ty0 + 4.0:.3f}" r="1.000"/>')
    inner.append(f'<circle cx="{tx0 + 6.0:.3f}" cy="{ty0 + 8.5:.3f}" r="1.000"/>')
    engrave.append(_svg_text(tx0 + 17.0, ty0 + 12.2, "SNAP d=0.5 R=1", size=1.9))

    # 4B: Dual-prong Flexure pair (0.45t and 0.55t prong widths, 0.4mm central gap)
    fx0, fy0 = 6.0, 98.0
    inner.append(_svg_rect(fx0, fy0, 34.0, 14.0, rx=1.0))
    prong1 = round(0.45 * thickness_mm, 2)
    prong2 = round(0.55 * thickness_mm, 2)
    # Prong 1 slit at x=fx0+9
    inner.append(_svg_line(fx0 + 9.0, fy0 + 2.0, fx0 + 9.0, fy0 + 11.0))
    inner.append(_svg_line(fx0 + 9.0 + prong1, fy0 + 2.0, fx0 + 9.0 + prong1, fy0 + 11.0))
    # Prong 2 slit at x=fx0+22
    inner.append(_svg_line(fx0 + 22.0, fy0 + 2.0, fx0 + 22.0, fy0 + 11.0))
    inner.append(_svg_line(fx0 + 22.0 + prong2, fy0 + 2.0, fx0 + 22.0 + prong2, fy0 + 11.0))
    engrave.append(_svg_text(fx0 + 17.0, fy0 + 13.0, f"FLEX {prong1:.2f}/{prong2:.2f}mm", size=1.9))

    # ------------------------------------------------------------------
    # ZONE 5: 3-Zone Living Hinge Bend Strip (1.0 / 1.5 / 2.0 mm rib pitch)
    # Placed at x=46..144, y=80..112 (98 x 32 mm detachable strip)
    # Grain direction note: align slits PARALLEL to outer wood grain!
    # ------------------------------------------------------------------
    hx0, hy0 = 46.0, 80.0
    hw, hh = 98.0, 32.0
    engrave.append(
        _svg_text(
            hx0 + hw / 2.0,
            hy0 - 1.2,
            "5. LIVING HINGE (ALIGN SLITS PARALLEL TO GRAIN) | 1.0 / 1.5 / 2.0mm RIBS",
            size=2.1,
        )
    )
    inner.append(_svg_rect(hx0, hy0, hw, hh, rx=1.5))

    zones = [
        ("1.0mm", hx0 + 6.0, 24.0, 1.0),
        ("1.5mm", hx0 + 36.0, 26.0, 1.5),
        ("2.0mm", hx0 + 68.0, 24.0, 2.0),
    ]
    bridge = 2.0
    for label, zx0, zw, rib in zones:
        engrave.append(_svg_text(zx0 + zw / 2.0, hy0 + 3.2, label, size=2.0))
        y_top = hy0 + 5.0
        y_bot = hy0 + hh - 2.5
        span_h = y_bot - y_top
        col = 0
        x_cur = zx0
        while x_cur <= zx0 + zw + 1e-6:
            if col % 2 == 0:
                # 2 segments with center bridge
                mid = y_top + span_h / 2.0
                inner.append(_svg_line(x_cur, y_top, x_cur, mid - bridge / 2.0))
                inner.append(_svg_line(x_cur, mid + bridge / 2.0, x_cur, y_bot))
            else:
                # 1 centered segment leaving top/bottom bridges
                inner.append(_svg_line(x_cur, y_top + bridge, x_cur, y_bot - bridge))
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
        *[f"    {el}" for el in inner],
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
        "slot_widths_mm": slot_widths,
        "engrave_elements": len(engrave),
        "inner_cut_elements": len(inner),
        "outer_cut_elements": len(outer),
        "svg_path": str(out_svg) if out_svg else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate EXP-0106 Chaihuo CO2 Laser Calibration Card SVG.")
    parser.add_argument("--thickness", type=float, default=3.0, help="Measured/nominal sheet thickness in mm (default: 3.0)")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parent / "exports" / "chaihuo-laser-calibration-card-3mm.svg",
        help="Output SVG path",
    )
    args = parser.parse_args()
    summary = build_calibration_card(thickness_mm=args.thickness, out_svg=args.out)
    summary_path = args.out.with_suffix(".summary.json")
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
