#!/usr/bin/env python3
"""Parametric Native KiCad 9 Footprint Library (Zero-Dependency).

Provides verified, DRC-clean KiCad 9 S-expression footprints for common
digital fabrication components with:
  - Accurate physical pad dimensions & drill sizes (JLCPCB 2-layer safe)
  - Mandatory `F.SilkS` component body outlines + Pin-1 dot
  - Accurate `F.CrtYd` courtyard rectangles for pre-route overlap checking
  - World-space pad coordinate computation (eliminating origin pad-pileup bugs)
"""

from __future__ import annotations

import math
import re
import uuid
from dataclasses import dataclass, field
from typing import Any


def _u() -> str:
    return str(uuid.uuid4())


def _esc(s: str) -> str:
    return str(s).replace("\\", "\\\\").replace('"', '\\"')


@dataclass
class PadSpec:
    num: str
    lx: float
    ly: float
    w: float
    h: float
    pad_type: str = "thru_hole"  # "thru_hole" | "smd" | "np_thru_hole"
    shape: str = "circle"        # "circle" | "roundrect" | "rect" | "oval"
    drill: float = 0.0           # mm (0 for smd)
    layers: tuple[str, ...] = field(default_factory=lambda: ("*.Cu", "*.Mask"))


@dataclass
class FootprintDef:
    fp_id: str
    body_w: float
    body_h: float
    crtyd_w: float
    crtyd_h: float
    pads: list[PadSpec]
    silk_lines: list[tuple[float, float, float, float]] = field(default_factory=list)
    pin1_dot: tuple[float, float] | None = None
    ref_offset: tuple[float, float] = (0.0, 0.0)
    fab_lines: list[tuple[float, float, float, float]] = field(default_factory=list)
    ref_layer: str = "F.SilkS"


def _rect_silk(w: float, h: float) -> list[tuple[float, float, float, float]]:
    hw, hh = w / 2.0, h / 2.0
    return [(-hw, -hh, hw, -hh), (hw, -hh, hw, hh), (hw, hh, -hw, hh), (-hw, hh, -hw, -hh)]


def get_footprint_def(fp_type: str, custom_spec: dict[str, Any] | None = None) -> FootprintDef:
    """Return a FootprintDef for a built-in type or custom inline spec."""
    key = fp_type.strip().upper().replace("-", "_")

    if key == "CUSTOM" and custom_spec:
        bw = float(custom_spec.get("body_w", 6.0))
        bh = float(custom_spec.get("body_h", 6.0))
        cw = float(custom_spec.get("crtyd_w", bw + 0.8))
        ch = float(custom_spec.get("crtyd_h", bh + 0.8))
        pads: list[PadSpec] = []
        for p in custom_spec.get("pads", []):
            ptype = str(p.get("type", "thru_hole"))
            layers = ("F.Cu", "F.Mask", "F.Paste") if ptype == "smd" else ("*.Cu", "*.Mask")
            pads.append(PadSpec(
                num=str(p.get("num", "")),
                lx=float(p["x"]),
                ly=float(p["y"]),
                w=float(p.get("w", 1.5)),
                h=float(p.get("h", p.get("w", 1.5))),
                pad_type=ptype,
                shape=str(p.get("shape", "roundrect" if ptype == "smd" else "circle")),
                drill=float(p.get("drill", 0.0 if ptype == "smd" else 0.9)),
                layers=layers,
            ))
        return FootprintDef(
            fp_id=str(custom_spec.get("fp_id", "FabPCB:Custom")),
            body_w=bw, body_h=bh, crtyd_w=cw, crtyd_h=ch,
            pads=pads,
            silk_lines=_rect_silk(bw, bh),
            ref_offset=(0.0, -(ch / 2.0 + 1.2)),
        )

    if key in ("XIAO_DIP14", "XIAO", "SEEED_XIAO"):
        # Seeed Studio XIAO: 17.8 x 21.0 mm, 2x7 2.54mm pitch, row spacing 15.24mm
        # Pad 1..7 on left (X=-7.62, Y=-7.62..+7.62), Pad 8..14 on right (X=+7.62, Y=+7.62..-7.62)
        pads = []
        for i in range(7):
            pads.append(PadSpec(str(i + 1), -7.62, round(-7.62 + i * 2.54, 2), 1.65, 1.65, "thru_hole", "circle", 1.0))
        for i in range(7):
            pads.append(PadSpec(str(8 + i), 7.62, round(7.62 - i * 2.54, 2), 1.65, 1.65, "thru_hole", "circle", 1.0))
        # Inner silkscreen frame strictly between the two pin rows (never clips board edge or pads on tight circular PCBs)
        silk = _rect_silk(11.6, 18.0)
        # Full physical outline + USB-C overhang notch on F.Fab assembly layer
        fab = _rect_silk(17.8, 21.0)
        fab.append((-4.5, -10.5, -4.5, -11.8))
        fab.append((-4.5, -11.8, 4.5, -11.8))
        fab.append((4.5, -11.8, 4.5, -10.5))
        return FootprintDef(
            fp_id="FabPCB:Seeed_XIAO_DIP14",
            body_w=17.8, body_h=21.0, crtyd_w=18.8, crtyd_h=22.4,
            pads=pads, silk_lines=silk, pin1_dot=(-4.8, -7.62),
            ref_offset=(0.0, 0.0), fab_lines=fab,
        )

    if key in ("SMD_0805", "0805", "R_0805", "C_0805"):
        pads = [
            PadSpec("1", -1.0, 0.0, 1.05, 1.25, "smd", "roundrect", 0.0, ("F.Cu", "F.Mask", "F.Paste")),
            PadSpec("2", 1.0, 0.0, 1.05, 1.25, "smd", "roundrect", 0.0, ("F.Cu", "F.Mask", "F.Paste")),
        ]
        silk = [(-0.45, -0.85, 0.45, -0.85), (-0.45, 0.85, 0.45, 0.85)]
        return FootprintDef("FabPCB:SMD_0805", 2.0, 1.25, 3.4, 2.0, pads, silk, None, (0.0, -1.8))

    if key in ("SMD_0603", "0603", "R_0603", "C_0603"):
        pads = [
            PadSpec("1", -0.8, 0.0, 0.85, 0.95, "smd", "roundrect", 0.0, ("F.Cu", "F.Mask", "F.Paste")),
            PadSpec("2", 0.8, 0.0, 0.85, 0.95, "smd", "roundrect", 0.0, ("F.Cu", "F.Mask", "F.Paste")),
        ]
        silk = [(-0.3, -0.65, 0.3, -0.65), (-0.3, 0.65, 0.3, 0.65)]
        return FootprintDef("FabPCB:SMD_0603", 1.6, 0.8, 2.8, 1.6, pads, silk, None, (0.0, -1.5))

    if key in ("SMD_1206", "1206", "R_1206", "C_1206"):
        pads = [
            PadSpec("1", -1.5, 0.0, 1.3, 1.6, "smd", "roundrect", 0.0, ("F.Cu", "F.Mask", "F.Paste")),
            PadSpec("2", 1.5, 0.0, 1.3, 1.6, "smd", "roundrect", 0.0, ("F.Cu", "F.Mask", "F.Paste")),
        ]
        silk = [(-0.7, -1.05, 0.7, -1.05), (-0.7, 1.05, 0.7, 1.05)]
        return FootprintDef("FabPCB:SMD_1206", 3.2, 1.6, 4.6, 2.4, pads, silk, None, (0.0, -2.0))

    if key in ("SOD_123", "SOD123"):
        pads = [
            PadSpec("1", -1.6, 0.0, 1.1, 1.2, "smd", "roundrect", 0.0, ("F.Cu", "F.Mask", "F.Paste")),
            PadSpec("2", 1.6, 0.0, 1.1, 1.2, "smd", "roundrect", 0.0, ("F.Cu", "F.Mask", "F.Paste")),
        ]
        silk = [(-0.85, -0.95, 0.85, -0.95), (-0.85, 0.95, 0.85, 0.95), (-0.85, -0.95, -0.85, 0.95)]
        return FootprintDef("FabPCB:SOD_123", 2.7, 1.6, 4.6, 2.3, pads, silk, (-2.95, 0.0), (0.0, -1.9))

    if key in ("SOT23_3", "SOT23", "SOT_23"):
        # Standard SOT-23-3: Pin 1 (Gate/Base) bottom-left, Pin 2 (Source/Emitter) bottom-right, Pin 3 (Drain/Collector) top-center
        pads = [
            PadSpec("1", -0.95, 1.1, 0.7, 1.0, "smd", "roundrect", 0.0, ("F.Cu", "F.Mask", "F.Paste")),
            PadSpec("2", 0.95, 1.1, 0.7, 1.0, "smd", "roundrect", 0.0, ("F.Cu", "F.Mask", "F.Paste")),
            PadSpec("3", 0.0, -1.1, 0.7, 1.0, "smd", "roundrect", 0.0, ("F.Cu", "F.Mask", "F.Paste")),
        ]
        silk = [(-1.5, -0.75, -0.6, -0.75), (0.6, -0.75, 1.5, -0.75), (-1.5, -0.75, -1.5, 0.75), (1.5, -0.75, 1.5, 0.75)]
        return FootprintDef("FabPCB:SOT23_3", 3.0, 1.5, 3.6, 3.6, pads, silk, (-1.8, 1.1), (0.0, -2.5))

    if key in ("WS2812B_5050", "WS2812B", "LED_5050"):
        # WS2812B 5050: 1=VDD (-2.45, -1.6), 2=DOUT (-2.45, +1.6), 3=GND (+2.45, +1.6), 4=DIN (+2.45, -1.6)
        pads = [
            PadSpec("1", -2.45, -1.6, 1.6, 1.1, "smd", "roundrect", 0.0, ("F.Cu", "F.Mask", "F.Paste")),
            PadSpec("2", -2.45, 1.6, 1.6, 1.1, "smd", "roundrect", 0.0, ("F.Cu", "F.Mask", "F.Paste")),
            PadSpec("3", 2.45, 1.6, 1.6, 1.1, "smd", "roundrect", 0.0, ("F.Cu", "F.Mask", "F.Paste")),
            PadSpec("4", 2.45, -1.6, 1.6, 1.1, "smd", "roundrect", 0.0, ("F.Cu", "F.Mask", "F.Paste")),
        ]
        silk = [(-2.5, -2.6, 2.5, -2.6), (-2.5, 2.6, 2.5, 2.6)]
        return FootprintDef("FabPCB:WS2812B_5050", 5.0, 5.0, 7.0, 5.8, pads, silk, (-3.6, -1.6), (0.0, -3.5))

    if key in ("EC11_ENCODER", "EC11"):
        # Standard EC11 rotary encoder + push switch + 2 mounting legs
        # Top row (Y=-7.0): SW1 (-2.5), SW2 (+2.5); Bottom row (Y=+7.5): A (-2.5), C (0), B (+2.5)
        # Mechanical tabs (NPTH / shield): (-6.0, 0), (+6.0, 0)
        pads = [
            PadSpec("A", -2.5, 7.5, 1.7, 1.7, "thru_hole", "circle", 1.0),
            PadSpec("C", 0.0, 7.5, 1.7, 1.7, "thru_hole", "circle", 1.0),
            PadSpec("B", 2.5, 7.5, 1.7, 1.7, "thru_hole", "circle", 1.0),
            PadSpec("SW1", -2.5, -7.0, 1.7, 1.7, "thru_hole", "circle", 1.0),
            PadSpec("SW2", 2.5, -7.0, 1.7, 1.7, "thru_hole", "circle", 1.0),
            PadSpec("", -6.0, 0.0, 2.2, 2.2, "np_thru_hole", "circle", 2.0),
            PadSpec("", 6.0, 0.0, 2.2, 2.2, "np_thru_hole", "circle", 2.0),
        ]
        silk = _rect_silk(12.0, 12.4)
        return FootprintDef("FabPCB:EC11_Encoder", 12.0, 12.4, 15.0, 17.4, pads, silk, (-4.2, 7.5), (0.0, -9.8))

    if key in ("TACT_6X6", "TACT_SWITCH", "SW_TACT_6X6"):
        # Standard 6x6mm tactile button (pins 1 & 2 bridged internally, 3 & 4 bridged)
        pads = [
            PadSpec("1", -3.25, -2.25, 1.6, 1.6, "thru_hole", "circle", 1.0),
            PadSpec("2", 3.25, -2.25, 1.6, 1.6, "thru_hole", "circle", 1.0),
            PadSpec("3", -3.25, 2.25, 1.6, 1.6, "thru_hole", "circle", 1.0),
            PadSpec("4", 3.25, 2.25, 1.6, 1.6, "thru_hole", "circle", 1.0),
        ]
        silk = _rect_silk(6.0, 6.0)
        return FootprintDef("FabPCB:TACT_6x6", 6.0, 6.0, 8.6, 6.8, pads, silk, (-4.5, -2.25), (0.0, -4.2))

    if key in ("GROVE_4P_2MM", "GROVE_4P", "HY2.0_4P"):
        # 4-pin 2.0mm pitch Grove / HY2.0 connector
        pads = [
            PadSpec("1", -3.0, 0.0, 1.35, 1.35, "thru_hole", "circle", 0.8),
            PadSpec("2", -1.0, 0.0, 1.35, 1.35, "thru_hole", "circle", 0.8),
            PadSpec("3", 1.0, 0.0, 1.35, 1.35, "thru_hole", "circle", 0.8),
            PadSpec("4", 3.0, 0.0, 1.35, 1.35, "thru_hole", "circle", 0.8),
        ]
        silk = _rect_silk(10.0, 7.2)
        return FootprintDef("FabPCB:Grove_HY2.0_4P", 10.0, 7.2, 10.8, 8.0, pads, silk, (-3.0, -4.4), (0.0, -5.0))

    m_jst = re.match(r"^JST_PH_(\d+)P?$", key)
    if m_jst:
        n = int(m_jst.group(1))
        pitch = 2.0
        pads = [
            PadSpec(str(i + 1), round((i - (n - 1) / 2.0) * pitch, 2), 0.0, 1.35, 1.35, "thru_hole", "circle", 0.8)
            for i in range(n)
        ]
        bw = (n - 1) * pitch + 3.9
        bh = 4.6
        return FootprintDef(
            f"FabPCB:JST_PH_{n}P", bw, bh, bw + 0.8, bh + 0.8,
            pads, _rect_silk(bw, bh), (pads[0].lx, -bh / 2.0 - 0.8), (0.0, -(bh / 2.0 + 1.6)),
        )

    m_xh = re.match(r"^(?:JST_)?XH_(\d+)P?$", key)
    if m_xh:
        n = int(m_xh.group(1))
        pitch = 2.54
        pads = [
            PadSpec(str(i + 1), round((i - (n - 1) / 2.0) * pitch, 2), 0.0, 1.65, 1.65, "thru_hole", "circle", 1.0)
            for i in range(n)
        ]
        bw = (n - 1) * pitch + 4.9
        bh = 5.75
        return FootprintDef(
            f"FabPCB:JST_XH_{n}P", bw, bh, bw + 0.8, bh + 0.8,
            pads, _rect_silk(bw, bh), (pads[0].lx, -bh / 2.0 - 0.8), (0.0, -(bh / 2.0 + 1.6)),
        )

    m_hdr = re.match(r"^HDR_1X(\d+)$", key)
    if m_hdr:
        n = int(m_hdr.group(1))
        pitch = 2.54
        pads = [
            PadSpec(str(i + 1), round((i - (n - 1) / 2.0) * pitch, 2), 0.0, 1.65, 1.65, "thru_hole", "circle", 1.0)
            for i in range(n)
        ]
        bw = n * pitch
        bh = 2.54
        return FootprintDef(
            f"FabPCB:PinHeader_1x{n}_P2.54mm", bw, bh, bw + 0.8, bh + 0.8,
            pads, _rect_silk(bw, bh), (pads[0].lx, -2.0), (0.0, -2.6),
        )

    if key in ("SCREW_TERM_2P", "TERM_2P"):
        pads = [
            PadSpec("1", -2.54, 0.0, 2.2, 2.2, "thru_hole", "circle", 1.3),
            PadSpec("2", 2.54, 0.0, 2.2, 2.2, "thru_hole", "circle", 1.3),
        ]
        return FootprintDef("FabPCB:ScrewTerm_2P_5.08mm", 10.2, 7.5, 11.0, 8.3, pads, _rect_silk(10.2, 7.5), (-2.54, -4.5), (0.0, -5.2))

    if key in ("TEST_POINT", "TP"):
        pads = [PadSpec("1", 0.0, 0.0, 1.2, 1.2, "smd", "circle", 0.0, ("F.Cu", "F.Mask"))]
        return FootprintDef("FabPCB:TestPoint_D1.2mm", 1.6, 1.6, 2.0, 2.0, pads, [], None, (0.0, -1.6))

    mount_map = {"MOUNT_M2": (2.2, 4.4), "MOUNT_M2P5": (2.7, 5.2), "MOUNT_M3": (3.2, 6.0)}
    if key in mount_map:
        drill, crtyd = mount_map[key]
        pads = [PadSpec("", 0.0, 0.0, drill, drill, "np_thru_hole", "circle", drill, ("*.Cu", "*.Mask"))]
        return FootprintDef(f"FabPCB:{key}", crtyd, crtyd, crtyd, crtyd, pads, [], None, (0.0, 0.0), ref_layer="F.Fab")

    raise ValueError(
        f"Unknown footprint type '{fp_type}'. Supported: XIAO_DIP14, SMD_0805, SMD_0603, SMD_1206, "
        "SOD_123, SOT23_3, WS2812B_5050, EC11_ENCODER, TACT_6X6, GROVE_4P_2MM, JST_PH_<N>P, "
        "JST_XH_<N>P, HDR_1X<N>, SCREW_TERM_2P, TEST_POINT, MOUNT_M2, MOUNT_M2P5, MOUNT_M3, or CUSTOM."
    )


def local_to_world(cx: float, cy: float, rot_deg: float, lx: float, ly: float) -> tuple[float, float]:
    """Convert KiCad footprint-local (lx, ly) to board-world (wx, wy).

    Note: In KiCad PCB files (Y-down), positive rotation is counter-clockwise in screen
    coordinates: wx = cx + lx*cos(a) + ly*sin(a), wy = cy - lx*sin(a) + ly*cos(a).
    """
    a = math.radians(rot_deg)
    ca, sa = math.cos(a), math.sin(a)
    wx = cx + lx * ca + ly * sa
    wy = cy - lx * sa + ly * ca
    return round(wx, 4), round(wy, 4)


def render_footprint_sexp(
    ref: str,
    value: str,
    fp_def: FootprintDef,
    x: float,
    y: float,
    rot_deg: float,
    pin_nets: dict[str, tuple[int, str]],
) -> str:
    """Emit a KiCad 9 `(footprint ...)` S-expression with F.SilkS outline and F.CrtYd."""
    rx, ry = fp_def.ref_offset
    lines = [
        f'\t(footprint "{_esc(fp_def.fp_id)}"',
        '\t\t(layer "F.Cu")',
        f'\t\t(uuid "{_u()}")',
        f'\t\t(at {x:.4f} {y:.4f} {rot_deg:.2f})' if abs(rot_deg) > 1e-4 else f'\t\t(at {x:.4f} {y:.4f})',
        f'\t\t(property "Reference" "{_esc(ref)}"',
        f'\t\t\t(at {rx:.2f} {ry:.2f} 0)',
        f'\t\t\t(layer "{fp_def.ref_layer}")',
        f'\t\t\t(uuid "{_u()}")',
        '\t\t\t(effects (font (size 0.85 0.85) (thickness 0.15)))',
        '\t\t)',
        f'\t\t(property "Value" "{_esc(value)}"',
        f'\t\t\t(at 0 {fp_def.crtyd_h / 2.0 + 1.0:.2f} 0)',
        '\t\t\t(layer "F.Fab")',
        f'\t\t\t(uuid "{_u()}")',
        '\t\t\t(effects (font (size 0.8 0.8) (thickness 0.15)))',
        '\t\t)',
        '\t\t(property "Datasheet" "" (at 0 0 0) (layer "F.Fab") (hide yes)'
        f' (uuid "{_u()}") (effects (font (size 1.27 1.27) (thickness 0.15))))',
        '\t\t(property "Description" "" (at 0 0 0) (layer "F.Fab") (hide yes)'
        f' (uuid "{_u()}") (effects (font (size 1.27 1.27) (thickness 0.15))))',
    ]

    # Courtyard
    hcw, hch = fp_def.crtyd_w / 2.0, fp_def.crtyd_h / 2.0
    lines.append(
        f'\t\t(fp_rect (start {-hcw:.3f} {-hch:.3f}) (end {hcw:.3f} {hch:.3f}) '
        f'(stroke (width 0.05) (type solid)) (fill no) (layer "F.CrtYd") (uuid "{_u()}"))'
    )

    # Silkscreen body lines
    for x1, y1, x2, y2 in fp_def.silk_lines:
        lines.append(
            f'\t\t(fp_line (start {x1:.3f} {y1:.3f}) (end {x2:.3f} {y2:.3f}) '
            f'(stroke (width 0.15) (type solid)) (layer "F.SilkS") (uuid "{_u()}"))'
        )
    if fp_def.pin1_dot:
        dx, dy = fp_def.pin1_dot
        lines.append(
            f'\t\t(fp_circle (center {dx:.3f} {dy:.3f}) (end {dx + 0.3:.3f} {dy:.3f}) '
            f'(stroke (width 0.15) (type solid)) (fill yes) (layer "F.SilkS") (uuid "{_u()}"))'
        )

    # Assembly / fabrication outline lines (F.Fab)
    for x1, y1, x2, y2 in fp_def.fab_lines:
        lines.append(
            f'\t\t(fp_line (start {x1:.3f} {y1:.3f}) (end {x2:.3f} {y2:.3f}) '
            f'(stroke (width 0.12) (type solid)) (layer "F.Fab") (uuid "{_u()}"))'
        )

    # Pads
    for pad in fp_def.pads:
        layers_str = " ".join(f'"{l}"' for l in pad.layers)
        net_entry = pin_nets.get(pad.num)
        net_str = f'\n\t\t\t(net {net_entry[0]} "{_esc(net_entry[1])}")' if net_entry and net_entry[0] > 0 else ""
        drill_str = f'\n\t\t\t(drill {pad.drill:.3f})' if pad.drill > 0 else ""
        rr_str = "\n\t\t\t(roundrect_rratio 0.25)" if pad.shape == "roundrect" else ""
        rot_str = f" {rot_deg:.2f}" if abs(rot_deg) > 1e-4 else ""
        rem_str = "\n\t\t\t(remove_unused_layers no)" if pad.pad_type == "thru_hole" else ""
        lines.append(
            f'\t\t(pad "{_esc(pad.num)}" {pad.pad_type} {pad.shape}\n'
            f'\t\t\t(at {pad.lx:.3f} {pad.ly:.3f}{rot_str})\n'
            f'\t\t\t(size {pad.w:.3f} {pad.h:.3f}){drill_str}\n'
            f'\t\t\t(layers {layers_str}){rr_str}{rem_str}{net_str}\n'
            f'\t\t\t(uuid "{_u()}")\n'
            f'\t\t)'
        )

    lines.append("\t\t(embedded_fonts no)")
    lines.append("\t)")
    return "\n".join(lines)
