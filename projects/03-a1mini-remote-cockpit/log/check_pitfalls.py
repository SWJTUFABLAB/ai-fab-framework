#!/usr/bin/env python3
"""Executable regression checks for automatable entries in pitfalls.yaml."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAILURES = []


def check(name, condition, detail):
    print(f"{'PASS' if condition else 'FAIL'} {name}: {detail}")
    if not condition:
        FAILURES.append(name)


def zero3_13pin_numbering_and_header_offsets():
    manifest = json.loads((ROOT / "electronics/pcb/schematic-manifest.json").read_text(encoding="utf-8"))
    jp2 = next(c for c in manifest["components"] if c["ref"] == "JP2")
    nets = {p["num"]: p["net"] for p in jp2["right_pins"]}
    expected = {"1": "+5V", "2": "GND", "3": "USB_DM", "4": "USB_DP"}
    check("PIT-015/13pin-nets", all(nets.get(k) == v for k, v in expected.items()), str(nets))

    genome = json.loads((ROOT / "genome.json").read_text(encoding="utf-8"))
    board = genome["stage_2_closeout"]["op_board"]
    geometry = board["header_geometry"]
    check("PIT-015/board-geometry", board["bbox_mm"][:2] == [60, 55] and board["hole_pitch_mm"] == [53, 48],
          f'bbox={board["bbox_mm"]}, pitch={board["hole_pitch_mm"]}')
    check("PIT-015/header-geometry",
          geometry["h26"]["pin1_y"] == 6.5 and geometry["h13"]["pin13_y"] == 6.5
          and geometry["h13"]["pin1_y"] == 36.98 and geometry["dx_pin1_to_pin13"] == 53.6
          and geometry["dy_pin1_to_pin13"] == 0.0,
          json.dumps(geometry, ensure_ascii=False))

    layout_path = ROOT / "electronics/pcb/board-layout.json"
    if layout_path.exists():
        layout = json.loads(layout_path.read_text(encoding="utf-8"))
        comps = {c["ref"]: c for c in layout["components"]}
        jp1 = {p["num"]: p for p in comps["JP1"]["pads"]}
        jp2p = {p["num"]: p for p in comps["JP2"]["pads"]}
        check("PIT-015/carrier-offset",
              abs(jp2p["13"]["x"] - jp1["1"]["x"] - 53.6) < 0.01
              and abs(jp2p["13"]["y"] - jp1["1"]["y"]) < 0.001
              and abs(jp2p["1"]["y"] - jp1["25"]["y"]) < 0.001,
              f'JP1.1={jp1["1"]}, JP2.13={jp2p["13"]}')


def all_cots_measured_before_stage3():
    genome = json.loads((ROOT / "genome.json").read_text(encoding="utf-8"))
    board = genome["stage_2_closeout"]["op_board"]
    check("PIT-006/zero3-envelope", board["bbox_mm"][:2] == [60, 55] and board["hole_diameter_mm"] == 3.0,
          "Zero 3 uses the user-supplied 60x55mm envelope and M3 holes; W-07 remains waived_deferred")
    deferred = {c["name"]: c for c in genome["cots_inventory"]
                if c.get("measurement_status") == "waived_deferred_to_first_article"}
    check("PIT-006/tbd-not-measured",
          {"WS2812B-8", "EC11-encoder"} <= set(deferred)
          and all(c.get("dimensions_measured") is False for c in deferred.values()),
          ", ".join(f"{name}={c.get('dimensions_measured')}" for name, c in deferred.items()))


def single_layer_topology():
    layout_path = ROOT / "electronics/pcb/board-layout.json"
    if not layout_path.exists():
        return
    layout = json.loads(layout_path.read_text(encoding="utf-8"))
    comps = {c["ref"]: c for c in layout["components"]}
    pads = {ref: {p["num"]: p for p in c["pads"]} for ref, c in comps.items()}
    jumpers = {ref: next(iter(p.values()))["net"] for ref, p in pads.items() if ref in {"W1", "W2", "W3"}}
    check("PIT-012/cs-bl-hardwired",
          pads["J2"]["7"]["net"] == "GND" and pads["J2"]["8"]["net"] == "3V3"
          and pads["JP1"]["13"]["net"] == "" and pads["JP1"]["24"]["net"] == "",
          f'J2.7={pads["J2"]["7"]["net"]}, J2.8={pads["J2"]["8"]["net"]}')
    check("PIT-012/jumper-plan",
          jumpers == {"W1": "GND", "W2": "GND", "W3": "WS2812_DATA_3V3"}, str(jumpers))
    check("PIT-012/unused-oe",
          pads["U1"]["4"]["net"] == "GND" and pads["U1"]["10"]["net"] == "GND",
          f'U1.4={pads["U1"]["4"]["net"]}, U1.10={pads["U1"]["10"]["net"]}')

    manifest = json.loads((ROOT / "electronics/pcb/schematic-manifest.json").read_text(encoding="utf-8"))
    mismatches = []
    for comp in manifest["components"]:
        ref = comp["ref"]
        for side in ("left_pins", "right_pins"):
            for pin in comp.get(side, []):
                expected = "" if pin["net"] == "NC" else pin["net"]
                actual = pads.get(ref, {}).get(pin["num"], {}).get("net")
                if actual is not None and actual != expected:
                    mismatches.append(f'{ref}.{pin["num"]}:sch={expected},pcb={actual}')
    check("PIT-012/schematic-layout-net-parity", not mismatches,
          "; ".join(mismatches) if mismatches else "all common pins match")


def p0_through_holes_not_covered():
    """PIT-016: 04 的枢轴孔/弧槽必须真贯通（盖板不得静默覆盖孔）。"""
    stl = ROOT / "design/p0/04-zero3-horizontal.stl"
    if not stl.exists():
        return
    import math
    import struct

    d = stl.read_bytes()
    n = struct.unpack("<I", d[80:84])[0]
    tris = []
    for i in range(n):
        v = struct.unpack("<12fH", d[84 + i * 50:84 + i * 50 + 50])
        tris.append(((v[3], v[4], v[5]), (v[6], v[7], v[8]), (v[9], v[10], v[11])))

    def inside(px, py, a, b, c, eps=1e-7):
        def cr(u, v):
            return u[0] * v[1] - u[1] * v[0]

        ab = (b[0] - a[0], b[1] - a[1])
        bc = (c[0] - b[0], c[1] - b[1])
        ca = (a[0] - c[0], a[1] - c[1])
        ap = (px - a[0], py - a[1])
        bp = (px - b[0], py - b[1])
        cp = (px - c[0], py - c[1])
        d1, d2, d3 = cr(ab, ap), cr(bc, bp), cr(ca, cp)
        neg = (d1 < -eps) or (d2 < -eps) or (d3 < -eps)
        pos = (d1 > eps) or (d2 > eps) or (d3 > eps)
        return not (neg and pos)

    def cnt(px, py, z):
        return sum(
            1 for a, b, c in tris
            if abs(a[2] - z) < 1e-4 and abs(b[2] - z) < 1e-4 and abs(c[2] - z) < 1e-4
            and inside(px, py, (a[0], a[1]), (b[0], b[1]), (c[0], c[1]))
        )

    # 04 local coords: pivot (0,-43.5); slot at radius 14, +10deg from +Y
    slot_pt = (14 * math.sin(math.radians(10)), -43.5 + 14 * math.cos(math.radians(10)))
    samples = [("pivot", (0.5, -43.0)), ("slot", slot_pt)]
    bad = [lbl for lbl, (px, py) in samples if cnt(px, py, 3.0) or cnt(px, py, 0.0)]
    check("PIT-016/04-holes-through-not-covered", not bad,
          f"covered: {bad}" if bad else "pivot & slot are through (top/bottom clear)")


if __name__ == "__main__":
    zero3_13pin_numbering_and_header_offsets()
    all_cots_measured_before_stage3()
    single_layer_topology()
    p0_through_holes_not_covered()
    print(f"\n{len(FAILURES)} FAIL")
    sys.exit(1 if FAILURES else 0)
