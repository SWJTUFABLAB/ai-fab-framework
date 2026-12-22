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


if __name__ == "__main__":
    zero3_13pin_numbering_and_header_offsets()
    all_cots_measured_before_stage3()
    single_layer_topology()
    print(f"\n{len(FAILURES)} FAIL")
    sys.exit(1 if FAILURES else 0)
