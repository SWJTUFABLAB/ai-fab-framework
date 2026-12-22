#!/usr/bin/env python3
"""Single-sided milled carrier board generator for 03-a1mini-remote-cockpit.

Zero-dependency: defines placement + netlist, routes all nets on F.Cu only
(grid A* with turn penalty), verifies net connectivity / clearance / trace
width / 45-degree angles / edge clearance, then emits:
  - electronics/pcb/board.kicad_pcb
  - electronics/pcb/board.kicad_dru
  - electronics/pcb/board-layout.json
  - electronics/pcb/blueprint-top.svg
  - electronics/pcb/blueprint-bottom.svg
  - electronics/pcb/copper-milling.svg
  - electronics/pcb/pcb-gate-report.json
"""

from __future__ import annotations

import heapq
import json
import math
import uuid
from collections import defaultdict, deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PCB_DIR = ROOT / "electronics" / "pcb"

# ---------------------------------------------------------------- board setup
W, H = 99.06, 76.20
GRID = 0.254
NX, NY = int(round(W / GRID)), int(round(H / GRID))
EDGE_CL = 1.0
CLR = 0.45          # design clearance between different nets
SIGNAL_W = 0.50
POWER5_W = 1.50
POWER3_W = 0.80
GND_W = 1.00
PAD_DRILL = 1.0
PAD_SIZE = 1.70
MH_DRILL = 3.40
MH_SIZE = 4.40


def U(pid: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"03-a1mini-remote-cockpit/{pid}"))


# ------------------------------------------------------------- footprint data
# pad: dict(num, x, y, net, drill, size, shape)
COMPS: list[dict] = []


def add_comp(ref: str, value: str, fp: str, pads: list[dict], body: tuple[float, float, float, float] | None = None):
    for p in pads:
        p["ref"] = ref
    xs = [p["x"] for p in pads]
    ys = [p["y"] for p in pads]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    if body is None:
        bw = max(max(xs) - min(xs) + 2.54, 2.54)
        bh = max(max(ys) - min(ys) + 2.54, 2.54)
        body = (cx - bw / 2, cy - bh / 2, bw, bh)
    COMPS.append({"ref": ref, "value": value, "fp": fp, "pads": pads, "body": body, "origin": (cx, cy)})


def header(ref: str, value: str, fp: str, x: float, y0: float, nets: list[str], pitch: float = 2.54, horizontal: bool = False):
    pads = []
    for i, net in enumerate(nets):
        px = x + (i * pitch if horizontal else 0)
        py = y0 + (0 if horizontal else i * pitch)
        pads.append({"num": str(i + 1), "x": round(px, 3), "y": round(py, 3), "net": net, "drill": PAD_DRILL, "size": PAD_SIZE, "shape": "circle"})
    add_comp(ref, value, fp, pads)


def two_pin(ref: str, value: str, fp: str, x1: float, y1: float, x2: float, y2: float, n1: str, n2: str, body_w: float = 7.62):
    pads = [
        {"num": "1", "x": round(x1, 3), "y": round(y1, 3), "net": n1, "drill": PAD_DRILL, "size": PAD_SIZE, "shape": "circle"},
        {"num": "2", "x": round(x2, 3), "y": round(y2, 3), "net": n2, "drill": PAD_DRILL, "size": PAD_SIZE, "shape": "circle"},
    ]
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    horiz = abs(x2 - x1) >= abs(y2 - y1)
    bw, bh = (body_w, 2.54) if horiz else (2.54, body_w)
    add_comp(ref, value, fp, pads, (cx - bw / 2, cy - bh / 2, bw, bh))


# --- power input section (top edge)
header("J1", "USB-C 16P power-only", "Connector_USB:USB_C_PowerOnly_THT", 27.94, 8.89,
       ["VBUS_IN", "GND", "USB_CC1", "USB_CC2"], pitch=2.54, horizontal=True)
# body box for J1 (connector overhang at top edge)
COMPS[-1]["body"] = (26.67, 2.54, 11.43, 10.16)
two_pin("F1", "PTC 3A", "Fuse:Fuse_PTC_THT", 39.37, 8.89, 47.752, 8.89, "VBUS_IN", "+5V")
two_pin("D1", "SMBJ5.0A", "Diode_SMD:D_SMB", 53.34, 8.89, 53.34, 13.97, "+5V", "GND", body_w=5.08)
two_pin("C1", "470uF/10V", "Capacitor_THT:CP_Radial_D8.0mm", 59.69, 12.70, 62.23, 12.70, "+5V", "GND", body_w=5.08)
two_pin("C3", "0.1uF", "Capacitor_THT:C_Disc_D5.0mm", 67.31, 12.70, 69.85, 12.70, "+5V", "GND", body_w=5.08)
two_pin("R2", "5.1k", "Resistor_THT:R_Axial_DIN0207", 33.02, 11.43, 33.02, 16.51, "USB_CC1", "GND")
two_pin("R3", "5.1k", "Resistor_THT:R_Axial_DIN0207", 35.56, 11.43, 35.56, 16.51, "USB_CC2", "GND")
# C4 sits on the left 3V3 corridor next to J2.2 (3V3) / J2.1 (GND)
two_pin("C4", "0.1uF", "Capacitor_THT:C_Disc_D5.0mm", 10.16, 36.83, 10.16, 39.37, "3V3", "GND", body_w=5.08)
# C2 decouples U1 across its top +5V/GND pins and sits on the left +5V trunk.
two_pin("C2", "0.1uF", "Capacitor_THT:C_Disc_D5.0mm", 20.32, 43.18, 20.32, 45.72, "+5V", "GND", body_w=5.08)

# --- Orange Pi Zero 3 26pin header (2x13, vertical)
# Pinout per official Zero 3 v1.3.1 diagram (user-provided 2026-12-21):
#   odd  (left):  1 3V3, 3 PH5, 5 PH4, 7 PC9, 9 GND, 11 PC6, 13 PC5(NC), 15 PC8, 17 3V3(NC), 19 PH7, 21 PH8(NC), 23 PH6, 25 GND
#   even (right): 2 5V, 4 unlabeled, 6 GND, 8 PH2, 10 PH3, 12 PC11, 14 GND, 16 PC15, 18 PC14, 20 GND, 22 PC7, 24 PH9(NC), 26 PC10
# TFT_CS is hard-wired to GND because SPI1 is dedicated to the TFT; TFT_BL is fixed to 3V3.
# Redundant SBC grounds JP1#6/#9/#14 are NC on the carrier: JP1#20/#25 + JP2#2
# provide the actual ground return and avoid a copper wall across the EC11 fan.
# EC11 uses the SoC internal pull-ups, so no external 3V3 pull-up branch is needed.
jp1_nets_odd = ["3V3", "", "", "TFT_DC", "", "TFT_RES", "", "WS2812_DATA_3V3", "", "TFT_SDA", "", "TFT_SCL", "GND"]
jp1_nets_even = ["+5V", "", "", "", "", "EC11_A", "", "EC11_SW", "", "GND", "", "", "EC11_B"]
# Header geometry (Zero 3 top view, 2026-12-21 caliper photos + pinout diagram):
#   26pin odd col 3.0 mm / even col 5.54 mm from board left edge; pin1 y = 6.5 mm from top edge.
#   13pin col 56.6 mm from board left edge; pin13 (IR/RX) y = 6.5 mm from top edge; pin1 (5V, square pad) at y = 36.98 mm.
#   -> carrier offset: JP2 col - JP1 odd col = 53.6 mm; JP1 pin1 and JP2 pin13 share the same Y; JP2 pin1 = JP1 pin25 row.
JP1_X_ODD, JP1_X_EVEN = 38.10, 40.64
JP1_Y0 = 20.32
JP2_X = 91.694
JP2_Y_TOP = JP1_Y0            # pin13 (top)
JP2_Y_BOT = JP1_Y0 + 30.48    # pin1 (bottom)
jp1_pads = []
for i in range(13):
    y = round(JP1_Y0 + 2.54 * i, 3)
    jp1_pads.append({"num": str(2 * i + 1), "x": JP1_X_ODD, "y": y, "net": jp1_nets_odd[i], "drill": PAD_DRILL, "size": PAD_SIZE, "shape": "circle"})
    jp1_pads.append({"num": str(2 * i + 2), "x": JP1_X_EVEN, "y": y, "net": jp1_nets_even[i], "drill": PAD_DRILL, "size": PAD_SIZE, "shape": "circle"})
add_comp("JP1", "2x13P 2.54", "Connector_PinSocket_2.54mm:PinSocket_2x13", jp1_pads, (JP1_X_ODD - 1.27, JP1_Y0 - 1.27, 5.08, 33.02))

# --- TFT 1x8 (rotated 180 deg: pin1 GND at the bottom, pin8 BL at the top) so the
#     SPI/control fan from JP1 odd column is planar (DC<RES<...<SDA<SCL order preserved)
j2_order_top_down = [
    ("8", "3V3"), ("7", "GND"), ("6", "TFT_DC"), ("5", "TFT_RES"),
    ("4", "TFT_SDA"), ("3", "TFT_SCL"), ("2", "3V3"), ("1", "GND"),
]
j2_pads = []
for i, (num, net) in enumerate(j2_order_top_down):
    j2_pads.append({"num": num, "x": 15.24, "y": round(21.59 + 2.54 * i, 3), "net": net, "drill": PAD_DRILL, "size": PAD_SIZE, "shape": "circle"})
add_comp("J2", "TFT 1x8P", "Connector_PinSocket_2.54mm:PinSocket_1x08", j2_pads, (13.97, 20.32, 2.54, 20.32))

# --- WS2812 1x3
header("J3", "WS2812 1x3P", "Connector_PinHeader_2.54mm:PinHeader_1x03", 15.24, 43.18, ["+5V", "WS2812_DIN", "GND"])

# --- 74AHCT125N DIP-14
u1_map = {
    "1": ("+5V", 24.13, 43.18), "2": ("GND", 24.13, 45.72), "3": ("", 24.13, 48.26),
    "4": ("GND", 24.13, 50.80), "5": ("GND", 24.13, 53.34), "6": ("", 24.13, 55.88), "7": ("GND", 24.13, 58.42),
    "14": ("+5V", 31.75, 43.18), "13": ("GND", 31.75, 45.72), "12": ("WS2812_DATA_3V3", 31.75, 48.26), "11": ("WS2812_LV_OUT", 31.75, 50.80),
    "10": ("GND", 31.75, 53.34), "9": ("GND", 31.75, 55.88), "8": ("", 31.75, 58.42),
}
u1_pads = [{"num": n, "x": x, "y": y, "net": net, "drill": 0.9, "size": 1.6, "shape": "circle"} for n, (net, x, y) in u1_map.items()]
add_comp("U1", "74AHCT125N", "Package_DIP:DIP-14_W7.62mm", u1_pads, (22.86, 41.91, 10.16, 17.78))

# --- R1 330R
two_pin("R1", "330R", "Resistor_THT:R_Axial_DIN0207", 16.51, 60.96, 24.13, 60.96, "WS2812_DIN", "WS2812_LV_OUT")

# --- 13pin function header (square pad = pin1 = 5V at the BOTTOM; pin13 = IR/RX at the top)
# pins from bottom (y=JP2_Y_BOT) to top (y=JP2_Y_TOP): 1 +5V, 2 GND, 3 USB_DM, 4 USB_DP, 5..13 NC
jp2_nets = ["+5V", "GND", "USB_DM", "USB_DP", "", "", "", "", "", "", "", "", ""]
jp2_pads = []
for i, net in enumerate(jp2_nets):
    pin = i + 1
    y = round(JP2_Y_BOT - 2.54 * i, 3)
    jp2_pads.append({"num": str(pin), "x": JP2_X, "y": y, "net": net, "drill": PAD_DRILL, "size": PAD_SIZE, "shape": "circle"})
add_comp("JP2", "1x13P 2.54", "Connector_PinSocket_2.54mm:PinSocket_1x13", jp2_pads, (JP2_X - 1.27, JP2_Y_TOP - 1.27, 2.54, 33.02))

# --- EC11 1x5 (flying-lead terminal: pin order chosen for a crossing-free single-layer fan-out)
header("J4", "EC11 1x4P", "Connector_PinHeader_2.54mm:PinHeader_1x04", 52.0, 43.18,
       ["EC11_A", "EC11_SW", "GND", "EC11_B"])

# --- Camera 1x4 (left of JP2 bottom; pins 1..4 same net order as JP2 pins 1..4 so each
#     USB pair is a straight horizontal run: pin1 +5V y=50.80, pin2 GND 48.26, pin3 DM 45.72, pin4 DP 43.18)
j5_pads = [
    {"num": "1", "x": 81.28, "y": 50.80, "net": "+5V", "drill": PAD_DRILL, "size": PAD_SIZE, "shape": "circle"},
    {"num": "2", "x": 81.28, "y": 48.26, "net": "GND", "drill": PAD_DRILL, "size": PAD_SIZE, "shape": "circle"},
    {"num": "3", "x": 81.28, "y": 45.72, "net": "USB_DM", "drill": PAD_DRILL, "size": PAD_SIZE, "shape": "circle"},
    {"num": "4", "x": 81.28, "y": 43.18, "net": "USB_DP", "drill": PAD_DRILL, "size": PAD_SIZE, "shape": "circle"},
]
add_comp("J5", "Camera 1x4P", "Connector_PinHeader_2.54mm:PinHeader_1x04", j5_pads, (80.01, 41.91, 2.54, 10.16))

# --- 0-ohm / insulated-wire jumpers (budget <= 3) used as single-layer bridges
JUMPERS = [
    # W1/W2 are insulated GND bridges. TFT_CS is hard-wired low (SPI1 is dedicated)
    # and TFT_BL is fixed to 3V3, releasing the two former signal jumpers.
    {"ref": "W1", "net": "GND", "p1": (55.88, 48.26), "p2": (10.16, 41.91)},
    {"ref": "W2", "net": "GND", "p1": (45.72, 48.26), "p2": (17.78, 24.13)},
    # W3: WS2812 data bridges the TFT_SDA/SCL fan to reach U1.12 on the DIP right column
    {"ref": "W3", "net": "WS2812_DATA_3V3", "p1": (35.56, 36.83), "p2": (35.56, 48.26)},
]
for j in JUMPERS:
    x1, y1 = j["p1"]
    x2, y2 = j["p2"]
    pads = [
        {"num": "1", "x": x1, "y": y1, "net": j["net"], "drill": PAD_DRILL, "size": PAD_SIZE, "shape": "circle", "jumper": j["ref"]},
        {"num": "2", "x": x2, "y": y2, "net": j["net"], "drill": PAD_DRILL, "size": PAD_SIZE, "shape": "circle", "jumper": j["ref"]},
    ]
    add_comp(j["ref"], "0R jumper", "Resistor_THT:R_Axial_DIN0207", pads)

MOUNT_HOLES = [(6.35, 6.35), (92.71, 6.35), (6.35, 69.85), (92.71, 69.85)]

# ---------------------------------------------------------------- net tables
PADS: list[dict] = []
for c in COMPS:
    for p in c["pads"]:
        p = dict(p)
        p["ref"] = c["ref"]
        PADS.append(p)

NETS: dict[str, list[dict]] = defaultdict(list)
for p in PADS:
    if p["net"]:
        NETS[p["net"]].append(p)

NET_WIDTH = {
    "+5V": POWER5_W, "VBUS_IN": POWER5_W, "3V3": POWER3_W, "3V3_AUX": POWER3_W, "GND": GND_W,
}
for n in NETS:
    NET_WIDTH.setdefault(n, SIGNAL_W)

# ---------------------------------------------------------------- grid router
GX = [i * GRID for i in range(NX)]
GY = [j * GRID for j in range(NY)]


def to_cell(x: float, y: float) -> tuple[int, int]:
    return int(round(x / GRID)), int(round(y / GRID))


def pt_seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    if dx == 0 and dy == 0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def seg_seg_dist(a, b, c, d):
    # sample-free exact check via intersection + endpoint distances
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    if (o1 > 0) != (o2 > 0) and (o3 > 0) != (o4 > 0):
        return 0.0
    return min(pt_seg_dist(*a, *c, *d), pt_seg_dist(*b, *c, *d),
               pt_seg_dist(*c, *a, *b), pt_seg_dist(*d, *a, *b))


ROUTED: dict[str, list[tuple[float, float, float, float]]] = defaultdict(list)
TRACES: list[dict] = []


POWER_NETS = {"+5V", "GND", "3V3", "3V3_AUX", "VBUS_IN"}
RING_MM = 5.5


def build_blocked(net: str, w: float):
    """Return blocked bytearray (1 = blocked) for routing `net` with trace width w."""
    blocked = bytearray([1]) * (NX * NY)
    half = w / 2.0
    # board edge; signals stay out of the reserved perimeter ring (power/GND bus lane)
    ex = EDGE_CL + half
    if net not in POWER_NETS:
        ex = max(ex, RING_MM)
    i0 = max(0, int(math.ceil(ex / GRID - 1e-9)))
    i1 = min(NX - 1, int(math.floor((W - ex) / GRID + 1e-9)))
    j0 = max(0, int(math.ceil(ex / GRID - 1e-9)))
    j1 = min(NY - 1, int(math.floor((H - ex) / GRID + 1e-9)))
    for j in range(j0, j1 + 1):
        row = j * NX
        for i in range(i0, i1 + 1):
            blocked[row + i] = 0

    def mark_circle(cx: float, cy: float, r: float):
        ia = max(0, int(math.floor((cx - r) / GRID)))
        ib = min(NX - 1, int(math.ceil((cx + r) / GRID)))
        ja = max(0, int(math.floor((cy - r) / GRID)))
        jb = min(NY - 1, int(math.ceil((cy + r) / GRID)))
        rr = r * r
        for jj in range(ja, jb + 1):
            dy = GY[jj] - cy
            row = jj * NX
            for ii in range(ia, ib + 1):
                dx = GX[ii] - cx
                if dx * dx + dy * dy <= rr:
                    blocked[row + ii] = 1

    def mark_capsule(x1: float, y1: float, x2: float, y2: float, r: float):
        ia = max(0, int(math.floor((min(x1, x2) - r) / GRID)))
        ib = min(NX - 1, int(math.ceil((max(x1, x2) + r) / GRID)))
        ja = max(0, int(math.floor((min(y1, y2) - r) / GRID)))
        jb = min(NY - 1, int(math.ceil((max(y1, y2) + r) / GRID)))
        for jj in range(ja, jb + 1):
            yy = GY[jj]
            row = jj * NX
            for ii in range(ia, ib + 1):
                if pt_seg_dist(GX[ii], yy, x1, y1, x2, y2) <= r:
                    blocked[row + ii] = 1

    # A small sub-cell margin avoids grid aliasing without banning channels that
    # satisfy the exact copper clearance check (a full extra cell was too conservative).
    grid_margin = GRID * 0.25
    for hx, hy in MOUNT_HOLES:
        mark_circle(hx, hy, MH_DRILL / 2 + CLR + half + grid_margin)
    for p in PADS:
        if p["net"] != net:
            mark_circle(p["x"], p["y"], p["size"] / 2 + CLR + half + grid_margin)
    for n2, segs in ROUTED.items():
        if n2 == net:
            continue
        hw = NET_WIDTH.get(n2, SIGNAL_W) / 2 + CLR + half + grid_margin
        for (x1, y1, x2, y2) in segs:
            mark_capsule(x1, y1, x2, y2, hw)
    # unblock own pads (and a small halo)
    for p in NETS[net]:
        ci, cj = to_cell(p["x"], p["y"])
        r = int(math.ceil((p["size"] / 2 + 0.05) / GRID))
        for dj in range(-r, r + 1):
            for di in range(-r, r + 1):
                i, j = ci + di, cj + dj
                if 0 <= i < NX and 0 <= j < NY and (di * GRID) ** 2 + (dj * GRID) ** 2 <= (r * GRID) ** 2:
                    blocked[j * NX + i] = 0
    return blocked


DIRS = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]


POWER_LANE = {"VBUS_IN": 2.45, "+5V": 2.45, "GND": 4.15, "3V3": 2.45, "3V3_AUX": 4.15}


def astar(blocked: bytearray, start: tuple[int, int], goals: set[tuple[int, int]], lane_pref: float | None = None):
    sx, sy = start
    if blocked[sy * NX + sx]:
        return None
    goal_list = list(goals)
    gx_avg = sum(g[0] for g in goal_list) / len(goal_list)
    gy_avg = sum(g[1] for g in goal_list) / len(goal_list)

    def h(x, y):
        return math.hypot(x - gx_avg, y - gy_avg)

    pq = [(h(sx, sy), 0.0, sx, sy, -1)]
    best = {(sx, sy, -1): 0.0}
    parent = {}
    goal_set = goals
    while pq:
        f, g, x, y, d = heapq.heappop(pq)
        if g > best.get((x, y, d), 1e18) + 1e-9:
            continue
        if (x, y) in goal_set:
            path = [(x, y)]
            state = (x, y, d)
            while state in parent:
                state = parent[state]
                path.append((state[0], state[1]))
            path.reverse()
            return path
        for nd, (dx, dy) in enumerate(DIRS):
            nx, ny = x + dx, y + dy
            if not (0 <= nx < NX and 0 <= ny < NY):
                continue
            if blocked[ny * NX + nx]:
                continue
            step = 1.41421356 if (dx and dy) else 1.0
            turn = 0.0 if (d == -1 or d == nd) else 1.2
            # discourage diagonal corner cutting
            if dx and dy:
                if blocked[y * NX + nx] or blocked[ny * NX + x]:
                    continue
            bias = 0.0
            if lane_pref is not None:
                # steer power/GND buses onto their dedicated perimeter lane
                cx, cy = nx * GRID, ny * GRID
                d_edge = min(cx, W - cx, cy, H - cy)
                bias = 0.30 * abs(d_edge - lane_pref)
            ng = g + step + turn + bias
            st = (nx, ny, nd)
            if ng + 1e-9 < best.get(st, 1e18):
                best[st] = ng
                parent[st] = (x, y, d)
                heapq.heappush(pq, (ng + h(nx, ny), ng, nx, ny, nd))
    return None


def path_to_segments(path: list[tuple[int, int]]) -> list[tuple[float, float, float, float]]:
    pts = [(i * GRID, j * GRID) for i, j in path]
    # remove collinear midpoints
    simp = [pts[0]]
    for k in range(1, len(pts) - 1):
        ax, ay = simp[-1]
        bx, by = pts[k]
        cx, cy = pts[k + 1]
        if abs((bx - ax) * (cy - by) - (by - ay) * (cx - bx)) > 1e-9:
            simp.append((bx, by))
    simp.append(pts[-1])
    return [(round(simp[k][0], 3), round(simp[k][1], 3), round(simp[k + 1][0], 3), round(simp[k + 1][1], 3)) for k in range(len(simp) - 1)]


# Deterministic escape corridors for nets whose shortest A* path would wall off JP1.
ROUTE_HINTS = {
    # Main +5V trunk through J3.1 -> C2.1 -> U1.1 -> U1.14 on y=43.18.
    ("+5V", "F1.2", "U1.14"): [(47.752, 5.08), (13.97, 5.08), (13.97, 17.78), (6.604, 17.78), (6.604, 43.18)],
    ("TFT_SDA", "JP1.19", "J2.4"): [(37.338, 43.18), (30.48, 36.322), (20.32, 36.322), (15.748, 31.75)],
    ("TFT_SCL", "JP1.23", "J2.3"): [(36.068, 45.72), (34.29, 42.164), (33.02, 41.402), (27.94, 41.402), (20.32, 38.10)],
    ("3V3", "JP1.1", "J2.2"): [(36.576, 20.32), (36.576, 19.05), (10.16, 19.05), (10.16, 36.83)],
    ("+5V", "F1.2", "JP1.2"): [(47.752, 30.48), (42.926, 30.48), (42.926, 20.32)],
    ("GND", "W1.1", "J5.2"): [(70.0, 48.26)],
    ("GND", "W1.1", "J4.3"): [],
    ("GND", "J4.3", "W2.1"): [],
    ("GND", "W2.2", "J2.7"): [],
    ("GND", "W1.2", "C4.2"): [(10.16, 40.64)],
}
# First connect each jumper's source-side pad; otherwise Prim may choose the far pad.
MST_PRIORITY = {"+5V": "U1.14", "GND": "W1.1", "WS2812_DATA_3V3": "W3.1"}


def route_net(net: str) -> bool:
    pads = NETS[net]
    if len(pads) < 2:
        return True
    w = NET_WIDTH.get(net, SIGNAL_W)
    blocked = build_blocked(net, w)
    # Prim MST over pads; a jumper body is a zero-cost edge (physical bridge)
    def is_jumper_pair(a: int, b: int) -> bool:
        ja, jb = pads[a].get("jumper"), pads[b].get("jumper")
        return ja is not None and ja == jb and pads[a]["num"] != pads[b]["num"]

    connected = {0}
    remaining = set(range(1, len(pads)))
    attempted = set()
    ok = True
    while remaining:
        best_pair = None
        for a in connected:
            for b in remaining:
                if (a, b) in attempted:
                    continue
                d = 0.0 if is_jumper_pair(a, b) else abs(pads[a]["x"] - pads[b]["x"]) + abs(pads[a]["y"] - pads[b]["y"])
                if a == 0 and len(connected) == 1 and f'{pads[b]["ref"]}.{pads[b]["num"]}' == MST_PRIORITY.get(net):
                    d = -1.0
                if best_pair is None or d < best_pair[0]:
                    best_pair = (d, a, b)
        if best_pair is None:
            ok = False
            break
        _, a, b = best_pair
        if is_jumper_pair(a, b):
            connected.add(b)
            remaining.remove(b)
            continue
        pa, pb = pads[a], pads[b]
        pair_key = (net, f'{pa["ref"]}.{pa["num"]}', f'{pb["ref"]}.{pb["num"]}')
        reverse_key = (net, pair_key[2], pair_key[1])
        hints = ROUTE_HINTS.get(pair_key)
        if hints is None and reverse_key in ROUTE_HINTS:
            hints = list(reversed(ROUTE_HINTS[reverse_key]))
        waypoints = [(pa["x"], pa["y"])] + (hints or []) + [(pb["x"], pb["y"])]
        segs = []
        leg_failed = False
        for (wx1, wy1), (wx2, wy2) in zip(waypoints, waypoints[1:]):
            path = astar(blocked, to_cell(wx1, wy1), {to_cell(wx2, wy2)}, lane_pref=POWER_LANE.get(net))
            if path is None:
                print(f"[PCB][ROUTE-RETRY] net={net} {pa['ref']}.{pa['num']} -> {pb['ref']}.{pb['num']} via=({wx2},{wy2})")
                leg_failed = True
                break
            segs.extend(path_to_segments(path))
        if leg_failed:
            attempted.add((a, b))
            continue
        for s in segs:
            ROUTED[net].append(s)
            TRACES.append({"net": net, "x1": s[0], "y1": s[1], "x2": s[2], "y2": s[3], "w": w})
        # Same-net copper may be touched/reused: do NOT block own segments in the
        # local grid (earlier bug: blocking them cut multi-pad nets like GND into islands).
        connected.add(b)
        remaining.remove(b)
    return ok


# Route order: constrained local signals, then the explicit +5V trunk, then
# GND around that trunk, and finally the flexible EC11 pair.
ORDER = [
    # planar TFT fan first (order-preserving from JP1 odd column to rotated J2)
    "TFT_DC", "TFT_RES", "TFT_SDA", "TFT_SCL",
    # Route the explicit left +5V trunk before GND: otherwise the J1-to-outer
    # ground diagonal forms a continuous wall that no single-sided power path
    # can cross. Redundant JP1 grounds #6/#9/#14 are NC, keeping GND flexible.
    "EC11_B", "WS2812_DIN", "WS2812_LV_OUT", "WS2812_DATA_3V3",
    "USB_DP", "USB_DM", "USB_CC1", "USB_CC2",
    "VBUS_IN", "3V3", "+5V", "GND", "EC11_A", "EC11_SW",
]
FAILED = []
for n in ORDER:
    if n not in NETS:
        continue
    if not route_net(n):
        FAILED.append(n)
for n in NETS:
    if n not in ORDER:
        if not route_net(n):
            FAILED.append(n)

print(f"[PCB] routed nets={len(NETS)} failed={FAILED} traces={len(TRACES)}")

# ---------------------------------------------------------------- validation
def copper_items():
    items = []
    for p in PADS:
        if p["net"]:
            items.append(("pad", p["net"], p["x"], p["y"], p["size"] / 2))
    for t in TRACES:
        items.append(("seg", t["net"], t["x1"], t["y1"], t["x2"], t["y2"], t["w"] / 2))
    return items


def check_clearance():
    items = copper_items()
    worst = 999.0
    worst_pair = None
    # bounding-box prefilter
    for a in range(len(items)):
        ia = items[a]
        ax1 = min(ia[2], ia[4] if ia[0] == "seg" else ia[2]) - (ia[4] if ia[0] == "pad" else ia[6])
        ax2 = max(ia[2], ia[4] if ia[0] == "seg" else ia[2]) + (ia[4] if ia[0] == "pad" else ia[6])
        ay1 = min(ia[3], ia[5] if ia[0] == "seg" else ia[3]) - (ia[4] if ia[0] == "pad" else ia[6])
        ay2 = max(ia[3], ia[5] if ia[0] == "seg" else ia[3]) + (ia[4] if ia[0] == "pad" else ia[6])
        for b in range(a + 1, len(items)):
            ib = items[b]
            if ia[1] == ib[1]:
                continue
            bx1 = min(ib[2], ib[4] if ib[0] == "seg" else ib[2]) - (ib[4] if ib[0] == "pad" else ib[6])
            bx2 = max(ib[2], ib[4] if ib[0] == "seg" else ib[2]) + (ib[4] if ib[0] == "pad" else ib[6])
            by1 = min(ib[3], ib[5] if ib[0] == "seg" else ib[3]) - (ib[4] if ib[0] == "pad" else ib[6])
            by2 = max(ib[3], ib[5] if ib[0] == "seg" else ib[3]) + (ib[4] if ib[0] == "pad" else ib[6])
            if ax2 + CLR < bx1 or bx2 + CLR < ax1 or ay2 + CLR < by1 or by2 + CLR < ay1:
                continue
            if ia[0] == "pad" and ib[0] == "pad":
                d = math.hypot(ia[2] - ib[2], ia[3] - ib[3]) - ia[4] - ib[4]
            elif ia[0] == "pad" and ib[0] == "seg":
                d = pt_seg_dist(ia[2], ia[3], ib[2], ib[3], ib[4], ib[5]) - ia[4] - ib[6]
            elif ia[0] == "seg" and ib[0] == "pad":
                d = pt_seg_dist(ib[2], ib[3], ia[2], ia[3], ia[4], ia[5]) - ib[4] - ia[6]
            else:
                d = seg_seg_dist((ia[2], ia[3]), (ia[4], ia[5]), (ib[2], ib[3]), (ib[4], ib[5])) - ia[6] - ib[6]
            if d < worst:
                worst = d
                worst_pair = (ia, ib)
    return worst, worst_pair


def check_connectivity():
    """Per-net copper graph: pads + trace endpoints; BFS components == 1."""
    res = {}
    for net, pads in NETS.items():
        if len(pads) < 2:
            continue
        # nodes: pads (by index) and trace endpoints
        segs = ROUTED.get(net, [])
        # union-find over quantized points
        parent = {}

        def find(a):
            parent.setdefault(a, a)
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb

        def key(x, y):
            return (round(x, 2), round(y, 2))

        for (x1, y1, x2, y2) in segs:
            union(key(x1, y1), key(x2, y2))
        # segments of the same net that cross/touch are electrically joined
        for a in range(len(segs)):
            sa = segs[a]
            for b in range(a + 1, len(segs)):
                sb = segs[b]
                if seg_seg_dist((sa[0], sa[1]), (sa[2], sa[3]), (sb[0], sb[1]), (sb[2], sb[3])) <= 0.15:
                    union(key(sa[0], sa[1]), key(sb[0], sb[1]))
        # attach pads to nearby endpoints (within pad radius + 0.3)
        for p in pads:
            k = key(p["x"], p["y"])
            find(k)
            for (x1, y1, x2, y2) in segs:
                if pt_seg_dist(p["x"], p["y"], x1, y1, x2, y2) <= p["size"] / 2 + 0.35:
                    union(k, key(x1, y1))
        # jumper component bridges its two pads electrically
        by_j = defaultdict(list)
        for p in pads:
            if p.get("jumper"):
                by_j[p["jumper"]].append(p)
        for ps in by_j.values():
            if len(ps) == 2:
                union(key(ps[0]["x"], ps[0]["y"]), key(ps[1]["x"], ps[1]["y"]))
        roots = {find(key(p["x"], p["y"])) for p in pads}
        res[net] = len(roots)
    return res


def check_edge():
    worst = 999.0
    for t in TRACES:
        for (x, y) in [(t["x1"], t["y1"]), (t["x2"], t["y2"])]:
            worst = min(worst, x - t["w"] / 2, W - x - t["w"] / 2, y - t["w"] / 2, H - y - t["w"] / 2)
    for p in PADS:
        worst = min(worst, p["x"] - p["size"] / 2, W - p["x"] - p["size"] / 2,
                    p["y"] - p["size"] / 2, H - p["y"] - p["size"] / 2)
    return worst


def check_angles():
    bad = []
    for t in TRACES:
        ang = math.degrees(math.atan2(abs(t["y2"] - t["y1"]), abs(t["x2"] - t["x1"])))
        if min(abs(ang - k * 45.0) for k in range(5)) > 0.2:
            bad.append(round(ang, 1))
    return bad


worst_clr, worst_pair = check_clearance()
conn = check_connectivity()
edge_min = check_edge()
bad_angles = check_angles()
pad_ring_min = min((p["size"] - p["drill"]) / 2 for p in PADS)
min_drill = min(p["drill"] for p in PADS)
widths_ok = all(t["w"] >= {"+5V": 1.5, "VBUS_IN": 1.5, "3V3": 0.8, "3V3_AUX": 0.8, "GND": 0.8}.get(t["net"], 0.5) - 1e-6 for t in TRACES)

GATE = {
    "board_mm": [W, H],
    "process": "DESKTOP-MILL-1L-FR4-1.6mm",
    "layers": 1,
    "jumpers": len(JUMPERS),
    "jumper_budget": 3,
    "jumper_parts": [{"ref": j["ref"], "net": j["net"], "p1": j["p1"], "p2": j["p2"]} for j in JUMPERS],
    "nets_total": len(NETS),
    "route_failed_nets": FAILED,
    "connectivity_components": conn,
    "connectivity_ok": all(v == 1 for v in conn.values()) and not FAILED,
    "min_clearance_mm": round(worst_clr, 3),
    "min_clearance_pair": None if not worst_pair else [
        {"kind": worst_pair[0][0], "net": worst_pair[0][1]},
        {"kind": worst_pair[1][0], "net": worst_pair[1][1]},
    ],
    "clearance_ok": worst_clr >= 0.40,
    "min_edge_clearance_mm": round(edge_min, 3),
    "edge_clearance_ok": edge_min >= 0.90,
    "bad_angles": bad_angles,
    "angles_ok": not bad_angles,
    "min_pad_ring_mm": round(pad_ring_min, 3),
    "pad_ring_ok": pad_ring_min >= 0.30,
    "min_drill_mm": min_drill,
    "drill_ok": min_drill >= 0.90,
    "widths_ok": widths_ok,
    "kicad_cli_available": False,
    "note": "Generated without KiCad CLI; connectivity/clearance/angles checked by zero-dependency verifier. Run kicad-cli DRC after installing KiCad 9.",
}
GATE["status"] = "PASS" if all([
    GATE["connectivity_ok"], GATE["clearance_ok"], GATE["edge_clearance_ok"],
    GATE["angles_ok"], GATE["pad_ring_ok"], GATE["drill_ok"], GATE["widths_ok"],
]) else "FAIL"

print(json.dumps({k: v for k, v in GATE.items() if k not in ("connectivity_components", "min_clearance_pair")}, ensure_ascii=False, indent=2))

# ---------------------------------------------------------------- emit KiCad PCB
NET_NAMES = sorted(NETS.keys())
NET_ID = {n: i + 1 for i, n in enumerate(NET_NAMES)}


def emit_pad(p, cx, cy, net_id):
    net_name = p["net"]
    drill = p["drill"]
    size = p["size"]
    lines = [
        f'\t\t(pad "{p["num"]}" thru_hole circle',
        f'\t\t\t(at {p["x"] - cx:.3f} {p["y"] - cy:.3f})',
        f'\t\t\t(size {size:.3f} {size:.3f})',
        f'\t\t\t(drill {drill:.3f})',
        f'\t\t\t(layers "*.Cu" "*.Mask")',
    ]
    if net_id:
        lines.append(f'\t\t\t(net {net_id} "{net_name}")')
    lines.append(f'\t\t\t(uuid "{U(p["ref"] + p["num"])}")')
    lines.append("\t\t)")
    return "\n".join(lines)


def emit_footprint(c):
    cx, cy = c["origin"]
    bx, by, bw, bh = c["body"]
    lines = [
        f'\t(footprint "Fab:THT_{c["ref"]}"',
        f'\t\t(layer "F.Cu")',
        f'\t\t(uuid "{U("fp-" + c["ref"])}")',
        f'\t\t(at {cx:.3f} {cy:.3f})',
        f'\t\t(property "Reference" "{c["ref"]}"',
        f'\t\t\t(at 0 {-bh / 2 - 1.0:.3f} 0)',
        f'\t\t\t(layer "F.SilkS")',
        f'\t\t\t(uuid "{U("ref-" + c["ref"])}")',
        f'\t\t\t(effects (font (size 1.0 1.0) (thickness 0.15)))',
        f'\t\t)',
        f'\t\t(property "Value" "{c["value"]}"',
        f'\t\t\t(at 0 {bh / 2 + 1.0:.3f} 0)',
        f'\t\t\t(layer "F.Fab")',
        f'\t\t\t(uuid "{U("val-" + c["ref"])}")',
        f'\t\t\t(effects (font (size 0.8 0.8) (thickness 0.12)))',
        f'\t\t)',
        f'\t\t(fp_rect (start {bx - cx:.3f} {by - cy:.3f}) (end {bx + bw - cx:.3f} {by + bh - cy:.3f})',
        f'\t\t\t(stroke (width 0.12) (type solid)) (fill no) (layer "F.SilkS") (uuid "{U("silk-" + c["ref"])}"))',
        f'\t\t(fp_rect (start {bx - cx - 0.25:.3f} {by - cy - 0.25:.3f}) (end {bx + bw - cx + 0.25:.3f} {by + bh - cy + 0.25:.3f})',
        f'\t\t\t(stroke (width 0.05) (type solid)) (fill no) (layer "F.CrtYd") (uuid "{U("crtyd-" + c["ref"])}"))',
    ]
    for p in c["pads"]:
        lines.append(emit_pad(p, cx, cy, NET_ID.get(p["net"], 0)))
    lines.append('\t\t(embedded_fonts no)')
    lines.append('\t)')
    return "\n".join(lines)


def emit_mh(hx, hy, idx):
    return "\n".join([
        f'\t(footprint "Fab:MountingHole_M3"',
        f'\t\t(layer "F.Cu")',
        f'\t\t(uuid "{U("mh-" + str(idx))}")',
        f'\t\t(at {hx:.3f} {hy:.3f})',
        f'\t\t(property "Reference" "MH{idx}" (at 0 -3.2 0) (layer "F.SilkS") (uuid "{U("mhref-" + str(idx))}") (effects (font (size 0.8 0.8) (thickness 0.12))))',
        f'\t\t(property "Value" "M3" (at 0 3.2 0) (layer "F.Fab") (uuid "{U("mhval-" + str(idx))}") (effects (font (size 0.8 0.8) (thickness 0.12))))',
        f'\t\t(pad "" np_thru_hole circle (at 0 0) (size {MH_DRILL:.2f} {MH_DRILL:.2f}) (drill {MH_DRILL:.2f}) (layers "*.Cu" "*.Mask") (uuid "{U("mhpad-" + str(idx))}"))',
        f'\t\t(embedded_fonts no)',
        f'\t)',
    ])


out = []
out.append('(kicad_pcb')
out.append('\t(version 20241229)')
out.append('\t(generator "fab_single_layer")')
out.append('\t(generator_version "0.1")')
out.append('\t(general (thickness 1.6) (legacy_teardrops no))')
out.append('\t(paper "A4")')
out.append('\t(layers')
out.append('\t\t(0 "F.Cu" signal)')
out.append('\t\t(2 "B.Cu" signal)')
out.append('\t\t(5 "F.SilkS" user "F.Silkscreen")')
out.append('\t\t(7 "B.SilkS" user "B.Silkscreen")')
out.append('\t\t(1 "F.Mask" user)')
out.append('\t\t(3 "B.Mask" user)')
out.append('\t\t(25 "Edge.Cuts" user)')
out.append('\t\t(31 "F.CrtYd" user "F.Courtyard")')
out.append('\t\t(35 "F.Fab" user)')
out.append('\t)')
out.append('\t(setup (pad_to_mask_clearance 0) (tenting front back))')
out.append('\t(net 0 "")')
for n in NET_NAMES:
    out.append(f'\t(net {NET_ID[n]} "{n}")')
for c in COMPS:
    out.append(emit_footprint(c))
for idx, (hx, hy) in enumerate(MOUNT_HOLES, start=1):
    out.append(emit_mh(hx, hy, idx))
# edge cuts
out.append(f'\t(gr_rect (start 0 0) (end {W:.3f} {H:.3f}) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "{U("edge")}"))')
for t in TRACES:
    out.append("\n".join([
        '\t(segment',
        f'\t\t(start {t["x1"]:.3f} {t["y1"]:.3f})',
        f'\t\t(end {t["x2"]:.3f} {t["y2"]:.3f})',
        f'\t\t(width {t["w"]:.3f})',
        f'\t\t(layer "F.Cu")',
        f'\t\t(net {NET_ID[t["net"]]})',
        f'\t\t(uuid "{U("seg-%d" % len(out))}")',
        '\t)',
    ]))
out.append('\t(embedded_fonts no)')
out.append(')')
(PCB_DIR / "board.kicad_pcb").write_text("\n".join(out) + "\n", encoding="utf-8")

(PCB_DIR / "board.kicad_dru").write_text(
    '(version 1)\n(rule "single_side_mill" (constraint clearance (min 0.40)) (constraint track_width (min 0.40)) '
    '(constraint hole_size (min 0.90)) (constraint edge_clearance (min 1.0)))\n',
    encoding="utf-8",
)

# ---------------------------------------------------------------- emit SVG
def svg_board(show_copper=True, title="F.Cu 顶层蓝图"):
    s = []
    s.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W + 20}mm" height="{H + 26}mm" viewBox="-10 -14 {W + 20} {H + 26}">')
    s.append(f'<rect x="-10" y="-14" width="{W + 20}" height="{H + 26}" fill="#0b1220"/>')
    s.append(f'<text x="0" y="-6" fill="#e2e8f0" font-family="monospace" font-size="3.2">{title} · {W:.1f}×{H:.1f} mm · 单面 F.Cu · 跳线 {len(JUMPERS)}/{3}</text>')
    s.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#111a2b" stroke="#facc15" stroke-width="0.3"/>')
    if show_copper:
        for t in TRACES:
            s.append(f'<line x1="{t["x1"]:.2f}" y1="{t["y1"]:.2f}" x2="{t["x2"]:.2f}" y2="{t["y2"]:.2f}" stroke="#f97316" stroke-width="{t["w"]:.2f}" stroke-linecap="round"/>')
    for p in PADS:
        if show_copper and p["net"]:
            s.append(f'<circle cx="{p["x"]:.2f}" cy="{p["y"]:.2f}" r="{p["size"] / 2:.2f}" fill="#fbbf24" stroke="#f59e0b" stroke-width="0.15"/>')
            s.append(f'<circle cx="{p["x"]:.2f}" cy="{p["y"]:.2f}" r="{p["drill"] / 2:.2f}" fill="#0b1220"/>')
        else:
            # NC holes and bottom-side references must remain visible without
            # implying a copper connection on the single-sided carrier.
            s.append(f'<circle cx="{p["x"]:.2f}" cy="{p["y"]:.2f}" r="{p["size"] / 2:.2f}" fill="#0b1220" stroke="#64748b" stroke-width="0.15"/>')
            s.append(f'<circle cx="{p["x"]:.2f}" cy="{p["y"]:.2f}" r="{p["drill"] / 2:.2f}" fill="#0b1220" stroke="#94a3b8" stroke-width="0.1"/>')
    for hx, hy in MOUNT_HOLES:
        s.append(f'<circle cx="{hx:.2f}" cy="{hy:.2f}" r="{MH_DRILL / 2:.2f}" fill="#0b1220" stroke="#94a3b8" stroke-width="0.3"/>')
    for c in COMPS:
        bx, by, bw, bh = c["body"]
        s.append(f'<rect x="{bx:.2f}" y="{by:.2f}" width="{bw:.2f}" height="{bh:.2f}" fill="none" stroke="#38bdf8" stroke-width="0.18" stroke-dasharray="1 0.6"/>')
        s.append(f'<text x="{bx + bw / 2:.2f}" y="{by - 0.6:.2f}" fill="#7dd3fc" font-family="monospace" font-size="1.7" text-anchor="middle">{c["ref"]}</text>')
    s.append('</svg>')
    return "\n".join(s)


(PCB_DIR / "blueprint-top.svg").write_text(svg_board(True, "F.Cu 顶层蓝图（单面载板 · 自生成）"), encoding="utf-8")
(PCB_DIR / "blueprint-bottom.svg").write_text(svg_board(False, "B.Cu 底层蓝图（单面板：无铜，仅板框/丝印参考）"), encoding="utf-8")

# copper milling SVG: 1:1 mm, black background, white copper = traces+pads
ms = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{H}mm" viewBox="0 0 {W} {H}">']
ms.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#000"/>')
for t in TRACES:
    ms.append(f'<line x1="{t["x1"]:.2f}" y1="{t["y1"]:.2f}" x2="{t["x2"]:.2f}" y2="{t["y2"]:.2f}" stroke="#fff" stroke-width="{t["w"]:.2f}" stroke-linecap="round"/>')
for p in PADS:
    if p["net"]:
        ms.append(f'<circle cx="{p["x"]:.2f}" cy="{p["y"]:.2f}" r="{p["size"] / 2:.2f}" fill="#fff"/>')
ms.append('</svg>')
(PCB_DIR / "copper-milling.svg").write_text("\n".join(ms), encoding="utf-8")

# ---------------------------------------------------------------- layout json + gate report
layout = {
    "board_mm": [W, H],
    "grid_mm": GRID,
    "components": [
        {"ref": c["ref"], "value": c["value"], "origin": [round(c["origin"][0], 3), round(c["origin"][1], 3)],
         "body": [round(v, 3) for v in c["body"]],
         "pads": [{"num": p["num"], "x": p["x"], "y": p["y"], "net": p["net"], "drill": p["drill"], "size": p["size"]} for p in c["pads"]]}
        for c in COMPS
    ],
    "mount_holes": MOUNT_HOLES,
    "traces": TRACES,
    "nets": {n: [f'{p["ref"]}.{p["num"]}' for p in ps] for n, ps in NETS.items()},
}
(PCB_DIR / "board-layout.json").write_text(json.dumps(layout, ensure_ascii=False, indent=2), encoding="utf-8")
(PCB_DIR / "pcb-gate-report.json").write_text(json.dumps(GATE, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"[PCB] gate={GATE['status']} wrote {PCB_DIR}")
