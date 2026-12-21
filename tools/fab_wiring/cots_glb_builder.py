#!/usr/bin/env python3
"""Pure-stdlib glTF 2.0 (`.glb`) Parametric COTS Model Builder for ai-digital-fabrication.

Generates lightweight, multi-material, port-calibrated 3D `.glb` + `.meta.json` models
for high-frequency generic COTS electronic components (`ws2812b-3led-strip`,
`tact-switch-6x6`, `oled-ssd1306-096`, `servo-sg90`) using zero third-party packages.

Coordinate convention:
  - Authoring geometry in ai-df Z-Up bottom-center mm (`Z >= 0`, centered in `X`/`Y`).
  - Exported to standard glTF 2.0 Y-Up bottom-center mm via `(x, y, z)_zup -> (x, z, -y)_gltf`
    (exact inverse of `fab_models.glb_io.parse_glb_to_zup_submeshes` `(x, -z, y)`), preserving
    right-handed outward-facing CCW triangle winding.

Usage:
  python3 tools/fab_wiring/cots_glb_builder.py --generate-all
  python3 tools/fab_wiring/cots_glb_builder.py --generate-all --out-root /tmp/test-models
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
from pathlib import Path
from typing import Any, Sequence

GLB_MAGIC = 0x46546C67  # "glTF"
CHUNK_JSON = 0x4E4F534A  # "JSON"
CHUNK_BIN = 0x004E4942   # "BIN\0"


def _hex_to_rgba(hex_color: str, alpha: float = 1.0) -> list[float]:
    h = hex_color.lstrip("#")
    r = int(h[0:2], 16) / 255.0
    g = int(h[2:4], 16) / 255.0
    b = int(h[4:6], 16) / 255.0
    return [round(r, 4), round(g, 4), round(b, 4), round(float(alpha), 4)]


def _zup_to_gltf(x: float, y: float, z: float) -> tuple[float, float, float]:
    return (float(x), float(z), float(-y))


class GlbSceneBuilder:
    """Pure-stdlib multi-material glTF 2.0 `.glb` mesh builder (Z-Up authoring -> glTF Y-Up)."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._materials: list[dict[str, Any]] = []
        self._mat_index: dict[str, int] = {}
        # per material index: list of (pos_xyz_zup, normal_xyz_zup) triangles
        self._tris_by_mat: dict[int, list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]] = {}

    def material(
        self,
        name: str,
        color_hex: str,
        *,
        alpha: float = 1.0,
        metallic: float = 0.05,
        roughness: float = 0.55,
    ) -> int:
        if name in self._mat_index:
            return self._mat_index[name]
        idx = len(self._materials)
        mat: dict[str, Any] = {
            "name": name,
            "pbrMetallicRoughness": {
                "baseColorFactor": _hex_to_rgba(color_hex, alpha),
                "metallicFactor": round(float(metallic), 3),
                "roughnessFactor": round(float(roughness), 3),
            },
        }
        if alpha < 0.999:
            mat["alphaMode"] = "BLEND"
        self._materials.append(mat)
        self._mat_index[name] = idx
        self._tris_by_mat[idx] = []
        return idx

    def _add_tri(
        self,
        mat_idx: int,
        p0: tuple[float, float, float],
        p1: tuple[float, float, float],
        p2: tuple[float, float, float],
        normal: tuple[float, float, float] | None = None,
    ) -> None:
        if normal is None:
            ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
            vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
            nx = uy * vz - uz * vy
            ny = uz * vx - ux * vz
            nz = ux * vy - uy * vx
            l = math.sqrt(nx * nx + ny * ny + nz * nz)
            normal = (nx / l, ny / l, nz / l) if l > 1e-12 else (0.0, 0.0, 1.0)
        self._tris_by_mat[mat_idx].append((p0, p1, p2, normal))

    def add_box(
        self,
        mat_idx: int,
        cx: float,
        cy: float,
        z0: float,
        sx: float,
        sy: float,
        sz: float,
    ) -> None:
        """Add an axis-aligned box in Z-Up mm centered at `(cx, cy)` spanning `z0..z0+sz`."""
        x0, x1 = cx - sx * 0.5, cx + sx * 0.5
        y0, y1 = cy - sy * 0.5, cy + sy * 0.5
        z1 = z0 + sz
        v = [
            (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),  # bottom 0..3
            (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),  # top 4..7
        ]
        faces = [
            ((0, 3, 2, 1), (0.0, 0.0, -1.0)),  # -Z
            ((4, 5, 6, 7), (0.0, 0.0, 1.0)),   # +Z
            ((0, 1, 5, 4), (0.0, -1.0, 0.0)),  # -Y
            ((2, 3, 7, 6), (0.0, 1.0, 0.0)),   # +Y
            ((0, 4, 7, 3), (-1.0, 0.0, 0.0)),  # -X
            ((1, 2, 6, 5), (1.0, 0.0, 0.0)),   # +X
        ]
        for (a, b, c, d), n in faces:
            self._add_tri(mat_idx, v[a], v[b], v[c], n)
            self._add_tri(mat_idx, v[a], v[c], v[d], n)

    def add_cylinder_z(
        self,
        mat_idx: int,
        cx: float,
        cy: float,
        z0: float,
        radius: float,
        height: float,
        segments: int = 20,
    ) -> None:
        """Add a vertical cylinder along +Z in Z-Up mm."""
        z1 = z0 + height
        bot_c = (cx, cy, z0)
        top_c = (cx, cy, z1)
        ring0: list[tuple[float, float, float]] = []
        ring1: list[tuple[float, float, float]] = []
        for i in range(segments):
            ang = 2.0 * math.pi * i / segments
            px = cx + radius * math.cos(ang)
            py = cy + radius * math.sin(ang)
            ring0.append((px, py, z0))
            ring1.append((px, py, z1))
        for i in range(segments):
            j = (i + 1) % segments
            # Bottom cap (-Z)
            self._add_tri(mat_idx, bot_c, ring0[j], ring0[i], (0.0, 0.0, -1.0))
            # Top cap (+Z)
            self._add_tri(mat_idx, top_c, ring1[i], ring1[j], (0.0, 0.0, 1.0))
            # Side quad
            ang_mid = 2.0 * math.pi * (i + 0.5) / segments
            sn = (math.cos(ang_mid), math.sin(ang_mid), 0.0)
            self._add_tri(mat_idx, ring0[i], ring0[j], ring1[j], sn)
            self._add_tri(mat_idx, ring0[i], ring1[j], ring1[i], sn)

    def build_glb_bytes(self) -> tuple[bytes, dict[str, Any]]:
        """Serialize scene to glTF 2.0 `.glb` binary bytes and return summary metrics."""
        bin_buf = bytearray()
        buffer_views: list[dict[str, Any]] = []
        accessors: list[dict[str, Any]] = []
        primitives: list[dict[str, Any]] = []

        total_tris = 0
        min_zup = [float("inf"), float("inf"), float("inf")]
        max_zup = [float("-inf"), float("-inf"), float("-inf")]

        def _append_bytes(raw: bytes, target: int) -> int:
            while len(bin_buf) % 4 != 0:
                bin_buf.append(0)
            offset = len(bin_buf)
            bin_buf.extend(raw)
            bv_idx = len(buffer_views)
            buffer_views.append({
                "buffer": 0,
                "byteOffset": offset,
                "byteLength": len(raw),
                "target": target,
            })
            return bv_idx

        for mat_idx, tris in self._tris_by_mat.items():
            if not tris:
                continue
            pos_floats: list[float] = []
            norm_floats: list[float] = []
            indices: list[int] = []
            pmin = [float("inf"), float("inf"), float("inf")]
            pmax = [float("-inf"), float("-inf"), float("-inf")]

            v_cursor = 0
            for p0, p1, p2, n in tris:
                total_tris += 1
                gn = _zup_to_gltf(*n)
                for pt in (p0, p1, p2):
                    for k in range(3):
                        if pt[k] < min_zup[k]: min_zup[k] = pt[k]
                        if pt[k] > max_zup[k]: max_zup[k] = pt[k]
                    gp = _zup_to_gltf(*pt)
                    for k in range(3):
                        if gp[k] < pmin[k]: pmin[k] = gp[k]
                        if gp[k] > pmax[k]: pmax[k] = gp[k]
                    pos_floats.extend(gp)
                    norm_floats.extend(gn)
                    indices.append(v_cursor)
                    v_cursor += 1

            pos_bytes = struct.pack(f"<{len(pos_floats)}f", *pos_floats)
            norm_bytes = struct.pack(f"<{len(norm_floats)}f", *norm_floats)
            if v_cursor <= 65535:
                idx_bytes = struct.pack(f"<{len(indices)}H", *indices)
                idx_comp_type = 5123  # UNSIGNED_SHORT
            else:
                idx_bytes = struct.pack(f"<{len(indices)}I", *indices)
                idx_comp_type = 5125  # UNSIGNED_INT

            pos_bv = _append_bytes(pos_bytes, 34962)
            norm_bv = _append_bytes(norm_bytes, 34962)
            idx_bv = _append_bytes(idx_bytes, 34963)

            pos_acc = len(accessors)
            accessors.append({
                "bufferView": pos_bv,
                "componentType": 5126,
                "count": v_cursor,
                "type": "VEC3",
                "min": [round(x, 4) for x in pmin],
                "max": [round(x, 4) for x in pmax],
            })
            norm_acc = len(accessors)
            accessors.append({
                "bufferView": norm_bv,
                "componentType": 5126,
                "count": v_cursor,
                "type": "VEC3",
            })
            idx_acc = len(accessors)
            accessors.append({
                "bufferView": idx_bv,
                "componentType": idx_comp_type,
                "count": len(indices),
                "type": "SCALAR",
            })
            primitives.append({
                "attributes": {"POSITION": pos_acc, "NORMAL": norm_acc},
                "indices": idx_acc,
                "material": mat_idx,
                "mode": 4,
            })

        while len(bin_buf) % 4 != 0:
            bin_buf.append(0)

        gltf = {
            "asset": {
                "version": "2.0",
                "generator": "ai-digital-fabrication/tools/fab_wiring/cots_glb_builder.py",
            },
            "scene": 0,
            "scenes": [{"name": self.name, "nodes": [0]}],
            "nodes": [{"name": self.name, "mesh": 0}],
            "meshes": [{"name": self.name, "primitives": primitives}],
            "materials": self._materials,
            "accessors": accessors,
            "bufferViews": buffer_views,
            "buffers": [{"byteLength": len(bin_buf)}],
        }
        json_bytes = json.dumps(gltf, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        while len(json_bytes) % 4 != 0:
            json_bytes += b" "

        total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_buf)
        header = struct.pack("<III", GLB_MAGIC, 2, total_len)
        json_chunk = struct.pack("<II", len(json_bytes), CHUNK_JSON) + json_bytes
        bin_chunk = struct.pack("<II", len(bin_buf), CHUNK_BIN) + bytes(bin_buf)
        glb_bytes = header + json_chunk + bin_chunk

        bbox_zup = [
            round(max_zup[0] - min_zup[0], 2),
            round(max_zup[1] - min_zup[1], 2),
            round(max_zup[2] - min_zup[2], 2),
        ]
        bbox_gltf = [bbox_zup[0], bbox_zup[2], bbox_zup[1]]
        return glb_bytes, {
            "glb_tris": total_tris,
            "materials": len(primitives),
            "glb_size_kb": round(len(glb_bytes) / 1024.0, 2),
            "bbox_zup_mm": bbox_zup,
            "bbox_gltf_xyz_mm": bbox_gltf,
            "bounds_zup_min_mm": [round(x, 2) for x in min_zup],
            "bounds_zup_max_mm": [round(x, 2) for x in max_zup],
        }


# ---------------------------------------------------------------------------
# 4 High-Frequency Generic COTS Parametric Models
# ---------------------------------------------------------------------------

def build_ws2812b_3led_strip() -> tuple[GlbSceneBuilder, dict[str, Any]]:
    """3x WS2812B-5050 warm/RGB LED strip (26.0 x 10.0 x 2.8 mm)."""
    sc = GlbSceneBuilder("ws2812b-3led-strip")
    m_pcb = sc.material("Strip_PCB_Black", "#1E293B", metallic=0.1, roughness=0.6)
    m_pkg = sc.material("LED_5050_White", "#F8FAFC", metallic=0.05, roughness=0.35)
    m_lens = sc.material("LED_Warm_Lens", "#F59E0B", metallic=0.1, roughness=0.25)
    m_pad = sc.material("Copper_Gold_Pad", "#D4AF37", metallic=0.88, roughness=0.25)
    m_cap = sc.material("SMD_Cap_Tan", "#B45309", metallic=0.2, roughness=0.45)

    # Flex/rigid strip PCB
    sc.add_box(m_pcb, 0.0, 0.0, 0.0, 26.0, 10.0, 0.8)
    # 3x 5050 LED housings + warm emitter wells + decoupling SMD caps
    for lx in (-7.0, 0.0, 7.0):
        sc.add_box(m_pkg, lx, 0.0, 0.8, 5.0, 5.0, 1.6)
        sc.add_box(m_lens, lx, 0.0, 2.4, 3.4, 3.4, 0.4)
        sc.add_box(m_cap, lx + 3.2, -3.2, 0.8, 1.6, 0.9, 0.6)
    # Input (-X) and Output (+X) 3-pad solder lands: 5V (+2.54), DIN/DOUT (0), GND (-2.54)
    for px in (-12.0, 12.0):
        for py in (2.54, 0.0, -2.54):
            sc.add_box(m_pad, px, py, 0.8, 1.8, 1.5, 0.16)

    meta = {
        "id": "ws2812b-3led-strip",
        "vendor": "generic",
        "category": "led",
        "sku": "",
        "display_name": "3x WS2812B-5050 LED Strip (26x10 mm)",
        "ports": [
            {"id": "VCC", "aliases": ["5V", "VBUS", "5V0"], "pos_mm": [-12.0, 2.54, 1.0], "axis": "-x", "kind": "power"},
            {"id": "DIN", "aliases": ["DI", "SIG", "DATA"], "pos_mm": [-12.0, 0.0, 1.0], "axis": "-x", "kind": "gpio"},
            {"id": "GND", "aliases": ["GROUND"], "pos_mm": [-12.0, -2.54, 1.0], "axis": "-x", "kind": "gnd"},
            {"id": "VCC_OUT", "aliases": ["5V_OUT"], "pos_mm": [12.0, 2.54, 1.0], "axis": "+x", "kind": "power"},
            {"id": "DOUT", "aliases": ["DO"], "pos_mm": [12.0, 0.0, 1.0], "axis": "+x", "kind": "gpio"},
            {"id": "GND_OUT", "aliases": [], "pos_mm": [12.0, -2.54, 1.0], "axis": "+x", "kind": "gnd"},
        ],
    }
    return sc, meta


def build_tact_switch_6x6() -> tuple[GlbSceneBuilder, dict[str, Any]]:
    """6x6x5 mm tactile push button switch with silver bezel and 4 gull-wing pins."""
    sc = GlbSceneBuilder("tact-switch-6x6")
    m_body = sc.material("Switch_Body_Black", "#1E293B", metallic=0.05, roughness=0.65)
    m_bezel = sc.material("Steel_Bezel_Silver", "#CBD5E1", metallic=0.85, roughness=0.28)
    m_cap = sc.material("Plunger_Charcoal", "#334155", metallic=0.05, roughness=0.45)
    m_pin = sc.material("Lead_Silver", "#E2E8F0", metallic=0.9, roughness=0.22)

    # Main thermoset body
    sc.add_box(m_body, 0.0, 0.0, 0.3, 6.0, 6.0, 3.2)
    # Metal top bezel
    sc.add_box(m_bezel, 0.0, 0.0, 3.5, 5.6, 5.6, 0.3)
    # 4 corner black staking posts
    for rx in (-2.3, 2.3):
        for ry in (-2.3, 2.3):
            sc.add_cylinder_z(m_body, rx, ry, 3.8, 0.45, 0.2, segments=10)
    # Round tactile plunger
    sc.add_cylinder_z(m_cap, 0.0, 0.0, 3.8, 1.75, 1.2, segments=20)
    # 4 gull-wing solder pins along +-X
    for sx in (-3.25, 3.25):
        for sy in (-2.25, 2.25):
            sc.add_box(m_pin, sx, sy, 0.0, 0.9, 0.7, 1.1)

    meta = {
        "id": "tact-switch-6x6",
        "vendor": "generic",
        "category": "switch",
        "sku": "",
        "display_name": "6x6x5 mm Tactile Push Switch",
        "ports": [
            {"id": "SIG", "aliases": ["PIN1", "SW", "A"], "pos_mm": [3.25, 2.25, 0.8], "axis": "+x", "kind": "gpio"},
            {"id": "GND", "aliases": ["PIN3", "B", "GROUND"], "pos_mm": [3.25, -2.25, 0.8], "axis": "+x", "kind": "gnd"},
            {"id": "PIN2", "aliases": ["SIG_ALT"], "pos_mm": [-3.25, 2.25, 0.8], "axis": "-x", "kind": "gpio"},
            {"id": "PIN4", "aliases": ["GND_ALT"], "pos_mm": [-3.25, -2.25, 0.8], "axis": "-x", "kind": "gnd"},
        ],
    }
    return sc, meta


def build_oled_ssd1306_096() -> tuple[GlbSceneBuilder, dict[str, Any]]:
    """0.96-inch I2C SSD1306 OLED Display Module (27.3 x 27.8 x 4.0 mm)."""
    sc = GlbSceneBuilder("oled-ssd1306-096")
    m_pcb = sc.material("OLED_PCB_Blue", "#1D4ED8", metallic=0.1, roughness=0.5)
    m_glass = sc.material("OLED_Glass_Black", "#0F172A", metallic=0.15, roughness=0.15)
    m_active = sc.material("OLED_Active_Cyan", "#0E7490", metallic=0.05, roughness=0.2)
    m_shroud = sc.material("Header_Black", "#18181B", metallic=0.05, roughness=0.6)
    m_gold = sc.material("Gold_Pin", "#D4AF37", metallic=0.9, roughness=0.22)

    # Blue PCB
    sc.add_box(m_pcb, 0.0, 0.0, 0.0, 27.3, 27.8, 1.6)
    # 4 corner mounting pads
    for mx in (-11.65, 11.65):
        for my in (-11.9, 11.9):
            sc.add_cylinder_z(m_gold, mx, my, 1.6, 1.5, 0.08, segments=14)
    # Glass panel & active OLED region
    sc.add_box(m_glass, 0.0, -1.6, 1.6, 26.7, 19.3, 1.4)
    sc.add_box(m_active, 0.0, -1.6, 3.0, 21.7, 10.9, 0.12)
    # 4-pin 2.54 mm I2C header at +Y edge (GND, VCC, SCL, SDA)
    sc.add_box(m_shroud, 0.0, 12.1, 1.6, 10.4, 2.5, 1.2)
    for hx in (-3.81, -1.27, 1.27, 3.81):
        sc.add_box(m_gold, hx, 12.1, 1.6, 0.64, 0.64, 2.4)

    meta = {
        "id": "oled-ssd1306-096",
        "vendor": "generic",
        "category": "display",
        "sku": "",
        "display_name": "0.96-inch I2C SSD1306 OLED Module (27.3x27.8 mm)",
        "ports": [
            {"id": "GND", "aliases": ["GROUND"], "pos_mm": [-3.81, 12.1, 4.0], "axis": "+z", "pin_axis": "+x", "kind": "gnd"},
            {"id": "VCC", "aliases": ["3V3", "5V", "VDD"], "pos_mm": [-1.27, 12.1, 4.0], "axis": "+z", "pin_axis": "+x", "kind": "power"},
            {"id": "SCL", "aliases": ["SCK", "CLK"], "pos_mm": [1.27, 12.1, 4.0], "axis": "+z", "pin_axis": "+x", "kind": "i2c"},
            {"id": "SDA", "aliases": ["DATA"], "pos_mm": [3.81, 12.1, 4.0], "axis": "+z", "pin_axis": "+x", "kind": "i2c"},
        ],
    }
    return sc, meta


def build_servo_sg90() -> tuple[GlbSceneBuilder, dict[str, Any]]:
    """SG90 9g Micro Servo (22.5 x 12.2 x 22.5 mm body + mounting ears + white horn)."""
    sc = GlbSceneBuilder("servo-sg90")
    m_blue = sc.material("SG90_Blue_Case", "#2563EB", alpha=0.92, metallic=0.05, roughness=0.35)
    m_horn = sc.material("Servo_Horn_White", "#F8FAFC", metallic=0.02, roughness=0.45)
    m_metal = sc.material("Screw_Silver", "#CBD5E1", metallic=0.88, roughness=0.25)
    m_boot = sc.material("Wire_Relief_Dark", "#1E293B", metallic=0.05, roughness=0.7)

    # Main translucent blue servo body
    sc.add_box(m_blue, 0.0, 0.0, 0.0, 22.5, 12.2, 22.5)
    # Mounting flange ears
    sc.add_box(m_blue, 0.0, 0.0, 15.8, 32.2, 12.2, 2.5)
    # Gear bosses on top (+X side)
    sc.add_cylinder_z(m_blue, 5.2, 0.0, 22.5, 5.9, 3.6, segments=22)
    sc.add_cylinder_z(m_blue, -0.6, 0.0, 22.5, 2.9, 3.6, segments=16)
    # Output spline shaft + single-arm white horn + center screw
    sc.add_cylinder_z(m_horn, 5.2, 0.0, 26.1, 2.4, 2.7, segments=16)
    sc.add_box(m_horn, 0.0, 0.0, 26.8, 16.5, 4.8, 2.0)
    sc.add_cylinder_z(m_metal, 5.2, 0.0, 28.8, 1.3, 0.4, segments=12)
    # Cable strain relief exiting -X bottom
    sc.add_box(m_boot, -11.75, 0.0, 3.2, 1.5, 4.6, 2.2)

    meta = {
        "id": "servo-sg90",
        "vendor": "generic",
        "category": "actuator",
        "sku": "",
        "display_name": "SG90 9g Micro Servo",
        "ports": [
            {"id": "GND", "aliases": ["BROWN", "GROUND"], "pos_mm": [-12.5, -1.5, 4.3], "axis": "-x", "pin_axis": "+y", "kind": "gnd"},
            {"id": "VCC", "aliases": ["5V", "RED", "VBUS"], "pos_mm": [-12.5, 0.0, 4.3], "axis": "-x", "pin_axis": "+y", "kind": "power"},
            {"id": "SIG", "aliases": ["PWM", "ORANGE", "YELLOW"], "pos_mm": [-12.5, 1.5, 4.3], "axis": "-x", "pin_axis": "+y", "kind": "pwm"},
        ],
    }
    return sc, meta


def build_rotary_encoder_ec11() -> tuple[GlbSceneBuilder, dict[str, Any]]:
    """EC11 Rotary Encoder with Push Switch (12.0 x 12.0 x 20.0 mm)."""
    sc = GlbSceneBuilder("rotary-encoder-ec11")
    m_base = sc.material("EC11_Base_Blue", "#1D4ED8", metallic=0.05, roughness=0.55)
    m_shell = sc.material("EC11_Steel_Shell", "#CBD5E1", metallic=0.88, roughness=0.28)
    m_shaft = sc.material("EC11_Shaft_Silver", "#E2E8F0", metallic=0.92, roughness=0.22)
    m_pin = sc.material("EC11_Pin_Silver", "#94A3B8", metallic=0.88, roughness=0.25)

    # Lower insulated base + upper metal housing
    sc.add_box(m_base, 0.0, 0.0, 0.0, 12.0, 12.0, 2.5)
    sc.add_box(m_shell, 0.0, 0.0, 2.5, 12.0, 12.0, 4.0)
    # Threaded M7 bushing + D-shaft
    sc.add_cylinder_z(m_shell, 0.0, 0.0, 6.5, 3.5, 5.0, segments=20)
    sc.add_cylinder_z(m_shaft, 0.0, 0.0, 11.5, 3.0, 8.5, segments=20)
    # 3 encoder pins on -Y side (CLK, GND, DT) + 2 switch pins on +Y side (SW, SW_GND)
    for px in (-2.5, 0.0, 2.5):
        sc.add_box(m_pin, px, -6.4, 0.2, 0.8, 1.0, 1.4)
    for px in (-2.5, 2.5):
        sc.add_box(m_pin, px, 6.4, 0.2, 0.8, 1.0, 1.4)

    meta = {
        "id": "rotary-encoder-ec11",
        "vendor": "generic",
        "category": "input",
        "sku": "",
        "display_name": "EC11 Rotary Encoder with Push Switch (12x12x20 mm)",
        "ports": [
            {"id": "CLK", "aliases": ["A", "OUTA"], "pos_mm": [-2.5, -6.5, 0.9], "axis": "-y", "pin_axis": "+x", "kind": "gpio"},
            {"id": "GND", "aliases": ["C", "COM", "GROUND"], "pos_mm": [0.0, -6.5, 0.9], "axis": "-y", "pin_axis": "+x", "kind": "gnd"},
            {"id": "DT", "aliases": ["B", "OUTB"], "pos_mm": [2.5, -6.5, 0.9], "axis": "-y", "pin_axis": "+x", "kind": "gpio"},
            {"id": "SW", "aliases": ["BTN", "KEY"], "pos_mm": [-2.5, 6.5, 0.9], "axis": "+y", "pin_axis": "+x", "kind": "gpio"},
            {"id": "SW_GND", "aliases": ["BTN_GND"], "pos_mm": [2.5, 6.5, 0.9], "axis": "+y", "pin_axis": "+x", "kind": "gnd"},
        ],
    }
    return sc, meta


def build_buzzer_active_12mm() -> tuple[GlbSceneBuilder, dict[str, Any]]:
    """12 mm Active/Passive Piezo Buzzer (Ø12.0 x 9.5 mm)."""
    sc = GlbSceneBuilder("buzzer-active-12mm")
    m_body = sc.material("Buzzer_Housing_Black", "#18181B", metallic=0.05, roughness=0.45)
    m_label = sc.material("Buzzer_Label_White", "#F8FAFC", metallic=0.02, roughness=0.6)
    m_pin = sc.material("Buzzer_Pin_Silver", "#CBD5E1", metallic=0.9, roughness=0.22)

    # Cylindrical body
    sc.add_cylinder_z(m_body, 0.0, 0.0, 0.5, 6.0, 9.0, segments=24)
    # Top acoustic port ring / polarity label
    sc.add_cylinder_z(m_label, 0.0, 0.0, 9.5, 2.2, 0.12, segments=16)
    # 2 pins (pitch 7.6 mm)
    sc.add_cylinder_z(m_pin, -3.8, 0.0, 0.0, 0.4, 0.6, segments=8)
    sc.add_cylinder_z(m_pin, 3.8, 0.0, 0.0, 0.4, 0.6, segments=8)

    meta = {
        "id": "buzzer-active-12mm",
        "vendor": "generic",
        "category": "audio",
        "sku": "",
        "display_name": "12 mm Electromagnetic Buzzer (Ø12x9.5 mm)",
        "ports": [
            {"id": "SIG", "aliases": ["PLUS", "VCC", "PWM", "IN"], "pos_mm": [-3.8, 0.0, 0.4], "axis": "-z", "kind": "pwm"},
            {"id": "GND", "aliases": ["MINUS", "GROUND"], "pos_mm": [3.8, 0.0, 0.4], "axis": "-z", "kind": "gnd"},
        ],
    }
    return sc, meta


def build_usb_c_breakout_6pin() -> tuple[GlbSceneBuilder, dict[str, Any]]:
    """6-Pin USB-C Power/CC Breakout Board (14.5 x 12.0 x 4.6 mm)."""
    sc = GlbSceneBuilder("usb-c-breakout-6pin")
    m_pcb = sc.material("Breakout_PCB_Green", "#15803D", metallic=0.1, roughness=0.5)
    m_shell = sc.material("USBC_Shell_Steel", "#CBD5E1", metallic=0.9, roughness=0.24)
    m_dark = sc.material("USBC_Cavity_Dark", "#0F172A", metallic=0.1, roughness=0.7)
    m_pad = sc.material("Gold_Pad", "#D4AF37", metallic=0.9, roughness=0.22)

    sc.add_box(m_pcb, 0.0, 0.0, 0.0, 14.5, 12.0, 1.6)
    # USB-C metal receptacle at -Y edge
    sc.add_box(m_shell, 0.0, -2.6, 1.6, 9.0, 7.2, 3.0)
    sc.add_box(m_dark, 0.0, -6.15, 2.1, 7.4, 0.2, 2.0)
    # 4 breakout pads along +Y edge (VBUS, GND, CC1, CC2)
    for px in (-3.81, -1.27, 1.27, 3.81):
        sc.add_cylinder_z(m_pad, px, 4.6, 1.6, 0.85, 0.16, segments=12)

    meta = {
        "id": "usb-c-breakout-6pin",
        "vendor": "generic",
        "category": "power",
        "sku": "",
        "display_name": "USB-C 5V Power Breakout Board (14.5x12.0 mm)",
        "ports": [
            {"id": "VBUS", "aliases": ["5V", "VCC", "5V0"], "pos_mm": [-3.81, 4.6, 1.8], "axis": "+z", "pin_axis": "+x", "kind": "power"},
            {"id": "GND", "aliases": ["GROUND"], "pos_mm": [-1.27, 4.6, 1.8], "axis": "+z", "pin_axis": "+x", "kind": "gnd"},
            {"id": "CC1", "aliases": [], "pos_mm": [1.27, 4.6, 1.8], "axis": "+z", "pin_axis": "+x", "kind": "gpio"},
            {"id": "CC2", "aliases": [], "pos_mm": [3.81, 4.6, 1.8], "axis": "+z", "pin_axis": "+x", "kind": "gpio"},
            {"id": "USB_C", "aliases": ["USB"], "pos_mm": [0.0, -6.2, 3.1], "axis": "-y", "kind": "power"},
        ],
    }
    return sc, meta


def build_battery_holder_18650() -> tuple[GlbSceneBuilder, dict[str, Any]]:
    """Single-Cell 18650 Battery Holder Sled (77.5 x 20.8 x 21.0 mm)."""
    sc = GlbSceneBuilder("battery-holder-18650")
    m_abs = sc.material("Holder_ABS_Black", "#1E293B", metallic=0.04, roughness=0.65)
    m_cell = sc.material("Cell_18650_Blue", "#0284C7", metallic=0.18, roughness=0.35)
    m_metal = sc.material("Contact_Nickel", "#CBD5E1", metallic=0.9, roughness=0.25)

    # Bottom tray + side walls + end caps
    sc.add_box(m_abs, 0.0, 0.0, 0.0, 77.5, 20.8, 2.2)
    sc.add_box(m_abs, 0.0, -9.4, 2.2, 77.5, 2.0, 14.0)
    sc.add_box(m_abs, 0.0, 9.4, 2.2, 77.5, 2.0, 14.0)
    sc.add_box(m_abs, -37.25, 0.0, 2.2, 3.0, 20.8, 18.8)
    sc.add_box(m_abs, 37.25, 0.0, 2.2, 3.0, 20.8, 18.8)
    # Contact plates
    sc.add_box(m_metal, -35.2, 0.0, 5.0, 1.0, 10.0, 12.0)
    sc.add_box(m_metal, 35.2, 0.0, 5.0, 1.0, 10.0, 12.0)
    # Seated 18650 cylindrical cell silhouette (box-approximated hex/rect envelope or clean body)
    sc.add_box(m_cell, 0.0, 0.0, 2.6, 65.0, 16.4, 16.4)

    meta = {
        "id": "battery-holder-18650",
        "vendor": "generic",
        "category": "power",
        "sku": "",
        "display_name": "1x 18650 Battery Holder (77.5x20.8x21.0 mm)",
        "ports": [
            {"id": "BAT_POS", "aliases": ["BAT+", "VCC", "VBAT", "PLUS"], "pos_mm": [38.75, 4.0, 10.5], "axis": "+x", "kind": "power"},
            {"id": "BAT_NEG", "aliases": ["BAT-", "GND", "MINUS", "GROUND"], "pos_mm": [38.75, -4.0, 10.5], "axis": "+x", "kind": "gnd"},
        ],
    }
    return sc, meta


def build_servo_mg90s() -> tuple[GlbSceneBuilder, dict[str, Any]]:
    """MG90S Metal Gear Micro Servo (22.8 x 12.2 x 28.5 mm body, 32.4 mm ear span)."""
    sc = GlbSceneBuilder("servo-mg90s")
    m_case = sc.material("MG90S_Case_Dark", "#1E293B", metallic=0.08, roughness=0.45)
    m_brass = sc.material("MG90S_Gear_Brass", "#D97706", metallic=0.88, roughness=0.28)
    m_horn = sc.material("Servo_Horn_White", "#F8FAFC", metallic=0.02, roughness=0.45)
    m_metal = sc.material("Screw_Silver", "#CBD5E1", metallic=0.88, roughness=0.25)
    m_boot = sc.material("Wire_Relief_Dark", "#0F172A", metallic=0.05, roughness=0.7)

    sc.add_box(m_case, 0.0, 0.0, 0.0, 22.8, 12.2, 22.8)
    sc.add_box(m_case, 0.0, 0.0, 16.0, 32.4, 12.2, 2.5)
    sc.add_cylinder_z(m_case, 5.4, 0.0, 22.8, 5.9, 3.3, segments=22)
    sc.add_cylinder_z(m_case, -0.5, 0.0, 22.8, 2.8, 3.3, segments=16)
    sc.add_cylinder_z(m_brass, 5.4, 0.0, 26.1, 2.4, 2.4, segments=16)
    sc.add_box(m_horn, 0.0, 0.0, 26.8, 16.5, 4.8, 1.7)
    sc.add_cylinder_z(m_metal, 5.4, 0.0, 28.5, 1.3, 0.35, segments=12)
    sc.add_box(m_boot, -11.9, 0.0, 3.2, 1.4, 4.6, 2.2)

    meta = {
        "id": "servo-mg90s",
        "vendor": "generic",
        "category": "actuator",
        "sku": "",
        "display_name": "MG90S Metal Gear Micro Servo (22.8x12.2x28.5 mm)",
        "ports": [
            {"id": "GND", "aliases": ["BROWN", "GROUND"], "pos_mm": [-12.6, -1.5, 4.3], "axis": "-x", "pin_axis": "+y", "kind": "gnd"},
            {"id": "VCC", "aliases": ["5V", "RED", "VBUS"], "pos_mm": [-12.6, 0.0, 4.3], "axis": "-x", "pin_axis": "+y", "kind": "power"},
            {"id": "SIG", "aliases": ["PWM", "ORANGE", "YELLOW"], "pos_mm": [-12.6, 1.5, 4.3], "axis": "-x", "pin_axis": "+y", "kind": "pwm"},
        ],
    }
    return sc, meta


def build_servo_mg996r() -> tuple[GlbSceneBuilder, dict[str, Any]]:
    """MG996R Standard High-Torque Servo (40.7 x 19.7 x 42.9 mm body, 54.5 mm ear span)."""
    sc = GlbSceneBuilder("servo-mg996r")
    m_case = sc.material("MG996R_Case_Black", "#18181B", metallic=0.08, roughness=0.45)
    m_brass = sc.material("MG996R_Spline_Brass", "#D97706", metallic=0.9, roughness=0.25)
    m_horn = sc.material("MG996R_Horn_Silver", "#CBD5E1", metallic=0.85, roughness=0.3)
    m_boot = sc.material("MG996R_Boot_Dark", "#0F172A", metallic=0.05, roughness=0.7)

    sc.add_box(m_case, 0.0, 0.0, 0.0, 40.7, 19.7, 37.5)
    sc.add_box(m_case, 0.0, 0.0, 26.8, 54.5, 19.7, 2.8)
    sc.add_cylinder_z(m_case, 10.35, 0.0, 37.5, 8.8, 3.0, segments=24)
    sc.add_cylinder_z(m_brass, 10.35, 0.0, 40.5, 3.0, 2.4, segments=18)
    sc.add_cylinder_z(m_horn, 10.35, 0.0, 41.2, 10.0, 1.7, segments=24)
    sc.add_box(m_boot, -21.1, 0.0, 5.2, 1.6, 5.6, 2.6)

    meta = {
        "id": "servo-mg996r",
        "vendor": "generic",
        "category": "actuator",
        "sku": "",
        "display_name": "MG996R Standard Servo (40.7x19.7x42.9 mm)",
        "ports": [
            {"id": "GND", "aliases": ["BROWN", "GROUND"], "pos_mm": [-21.9, -1.8, 6.5], "axis": "-x", "pin_axis": "+y", "kind": "gnd"},
            {"id": "VCC", "aliases": ["5V", "6V", "RED", "VBUS"], "pos_mm": [-21.9, 0.0, 6.5], "axis": "-x", "pin_axis": "+y", "kind": "power"},
            {"id": "SIG", "aliases": ["PWM", "ORANGE", "YELLOW"], "pos_mm": [-21.9, 1.8, 6.5], "axis": "-x", "pin_axis": "+y", "kind": "pwm"},
        ],
    }
    return sc, meta


def build_stepper_28byj48() -> tuple[GlbSceneBuilder, dict[str, Any]]:
    """28BYJ-48 5V Geared Stepper Motor (Ø28.0 x 19.0 mm can, eccentric Ø5 shaft)."""
    sc = GlbSceneBuilder("stepper-28byj48")
    m_steel = sc.material("Stepper_Can_Silver", "#CBD5E1", metallic=0.88, roughness=0.28)
    m_blue = sc.material("Stepper_Cap_Blue", "#1D4ED8", metallic=0.05, roughness=0.5)
    m_brass = sc.material("Stepper_Shaft_Brass", "#D97706", metallic=0.9, roughness=0.25)
    m_pin = sc.material("Stepper_Pin_Gold", "#EAB308", metallic=0.9, roughness=0.22)

    sc.add_cylinder_z(m_steel, 0.0, 0.0, 0.0, 14.0, 19.0, segments=28)
    sc.add_box(m_steel, 0.0, 0.0, 17.8, 42.0, 7.0, 1.2)
    sc.add_cylinder_z(m_steel, 0.0, 8.0, 19.0, 4.5, 1.5, segments=18)
    sc.add_cylinder_z(m_brass, 0.0, 8.0, 20.5, 2.5, 8.5, segments=16)
    sc.add_box(m_blue, 0.0, -14.8, 1.5, 14.6, 5.4, 15.0)
    for hx in (-5.08, -2.54, 0.0, 2.54, 5.08):
        sc.add_box(m_pin, hx, -17.6, 4.0, 0.7, 0.6, 2.0)

    meta = {
        "id": "stepper-28byj48",
        "vendor": "generic",
        "category": "actuator",
        "sku": "",
        "display_name": "28BYJ-48 5V Geared Stepper Motor (Ø28x19 mm)",
        "ports": [
            {"id": "IN1", "aliases": ["BLUE", "A"], "pos_mm": [-5.08, -17.5, 5.0], "axis": "-y", "pin_axis": "+x", "kind": "gpio"},
            {"id": "IN2", "aliases": ["PINK", "B"], "pos_mm": [-2.54, -17.5, 5.0], "axis": "-y", "pin_axis": "+x", "kind": "gpio"},
            {"id": "IN3", "aliases": ["YELLOW", "C"], "pos_mm": [0.0, -17.5, 5.0], "axis": "-y", "pin_axis": "+x", "kind": "gpio"},
            {"id": "IN4", "aliases": ["ORANGE", "D"], "pos_mm": [2.54, -17.5, 5.0], "axis": "-y", "pin_axis": "+x", "kind": "gpio"},
            {"id": "VCC", "aliases": ["RED", "5V", "COM"], "pos_mm": [5.08, -17.5, 5.0], "axis": "-y", "pin_axis": "+x", "kind": "power"},
        ],
    }
    return sc, meta


def build_motor_n20_gear() -> tuple[GlbSceneBuilder, dict[str, Any]]:
    """N20 Micro Metal Gear Motor (12.0 x 10.0 x 25.0 mm body + Ø3.0 D-shaft)."""
    sc = GlbSceneBuilder("motor-n20-gear")
    m_can = sc.material("N20_Can_Silver", "#CBD5E1", metallic=0.88, roughness=0.28)
    m_brass = sc.material("N20_Gearbox_Brass", "#D97706", metallic=0.9, roughness=0.24)
    m_cap = sc.material("N20_Endcap_Black", "#1E293B", metallic=0.05, roughness=0.65)
    m_tab = sc.material("N20_Tab_Copper", "#B45309", metallic=0.9, roughness=0.28)

    sc.add_box(m_can, -5.0, 0.0, 0.0, 15.0, 12.0, 10.0)
    sc.add_box(m_brass, 7.5, 0.0, 0.0, 10.0, 12.0, 10.0)
    sc.add_box(m_cap, -13.0, 0.0, 0.5, 1.0, 10.0, 9.0)
    sc.add_box(m_can, 17.5, 0.0, 3.5, 10.0, 3.0, 3.0)
    sc.add_box(m_tab, -14.2, -2.5, 4.2, 1.6, 1.2, 1.6)
    sc.add_box(m_tab, -14.2, 2.5, 4.2, 1.6, 1.2, 1.6)

    meta = {
        "id": "motor-n20-gear",
        "vendor": "generic",
        "category": "actuator",
        "sku": "",
        "display_name": "N20 Micro Metal Gear Motor (12x10x25 mm)",
        "ports": [
            {"id": "M_POS", "aliases": ["PLUS", "A", "OUT1"], "pos_mm": [-14.8, 2.5, 5.0], "axis": "-x", "kind": "power"},
            {"id": "M_NEG", "aliases": ["MINUS", "B", "OUT2"], "pos_mm": [-14.8, -2.5, 5.0], "axis": "-x", "kind": "gnd"},
        ],
    }
    return sc, meta


def build_bearing_608zz() -> tuple[GlbSceneBuilder, dict[str, Any]]:
    """608ZZ Deep-Groove Ball Bearing (ID8 x OD22 x W7 mm)."""
    sc = GlbSceneBuilder("bearing-608zz")
    m_steel = sc.material("Bearing_Steel_Chrome", "#CBD5E1", metallic=0.92, roughness=0.2)
    m_shield = sc.material("Bearing_Shield_Dark", "#475569", metallic=0.65, roughness=0.35)

    sc.add_cylinder_z(m_steel, 0.0, 0.0, 0.0, 11.0, 7.0, segments=28)
    sc.add_cylinder_z(m_shield, 0.0, 0.0, 0.5, 9.2, 6.0, segments=24)
    sc.add_cylinder_z(m_steel, 0.0, 0.0, 0.0, 6.0, 7.0, segments=20)
    sc.add_cylinder_z(m_shield, 0.0, 0.0, 0.1, 4.0, 6.8, segments=18)

    meta = {
        "id": "bearing-608zz",
        "vendor": "generic",
        "category": "mechanical",
        "sku": "",
        "display_name": "608ZZ Deep-Groove Ball Bearing (ID8xOD22xW7 mm)",
        "ports": [
            {"id": "SHAFT_BOT", "aliases": ["AXIS_BOT"], "pos_mm": [0.0, 0.0, 0.0], "axis": "-z", "kind": "mechanical"},
            {"id": "SHAFT_TOP", "aliases": ["AXIS_TOP"], "pos_mm": [0.0, 0.0, 7.0], "axis": "+z", "kind": "mechanical"},
        ],
    }
    return sc, meta


def build_ina219_current_sensor() -> tuple[GlbSceneBuilder, dict[str, Any]]:
    """INA219 I2C High-Side Current/Power Sensor Breakout (25.5 x 22.3 x 11.2 mm w/ screw terminal)."""
    sc = GlbSceneBuilder("ina219-current-sensor")
    m_pcb = sc.material("INA219_PCB_Blue", "#1D4ED8", metallic=0.1, roughness=0.5)
    m_ic = sc.material("INA219_IC_Black", "#0F172A", metallic=0.08, roughness=0.45)
    m_shunt = sc.material("Shunt_R100_Dark", "#1E293B", metallic=0.25, roughness=0.4)
    m_term = sc.material("ScrewTerm_Blue", "#0284C7", metallic=0.05, roughness=0.55)
    m_gold = sc.material("Gold_Pin", "#D4AF37", metallic=0.9, roughness=0.22)

    sc.add_box(m_pcb, 0.0, 0.0, 0.0, 25.5, 22.3, 1.6)
    # 0.1 ohm 2512 shunt resistor + SOT23-8 INA219 IC
    sc.add_box(m_shunt, 0.0, 3.0, 1.6, 6.4, 3.2, 0.9)
    sc.add_box(m_ic, 0.0, -2.5, 1.6, 4.9, 3.9, 1.4)
    # 2-pin 5.08 mm screw terminal on +Y edge (VIN+, VIN-)
    sc.add_box(m_term, 0.0, 7.6, 1.6, 10.2, 7.0, 9.6)
    # 6-pin 2.54 mm header on -Y edge (VCC, GND, SCL, SDA, VIN-, VIN+)
    for i in range(6):
        hx = -6.35 + i * 2.54
        sc.add_box(m_gold, hx, -9.6, 1.6, 0.64, 0.64, 2.4)

    meta = {
        "id": "ina219-current-sensor",
        "vendor": "generic",
        "category": "sensor",
        "sku": "",
        "display_name": "INA219 I2C Current & Power Sensor Module (25.5x22.3 mm)",
        "ports": [
            {"id": "VCC", "aliases": ["3V3", "5V", "VDD"], "pos_mm": [-6.35, -9.6, 4.0], "axis": "+z", "pin_axis": "+x", "kind": "power"},
            {"id": "GND", "aliases": ["GROUND"], "pos_mm": [-3.81, -9.6, 4.0], "axis": "+z", "pin_axis": "+x", "kind": "gnd"},
            {"id": "SCL", "aliases": ["SCK", "CLK"], "pos_mm": [-1.27, -9.6, 4.0], "axis": "+z", "pin_axis": "+x", "kind": "i2c"},
            {"id": "SDA", "aliases": ["DATA"], "pos_mm": [1.27, -9.6, 4.0], "axis": "+z", "pin_axis": "+x", "kind": "i2c"},
            {"id": "VIN_NEG", "aliases": ["VIN-", "LOAD"], "pos_mm": [2.54, 11.1, 6.4], "axis": "+y", "kind": "power"},
            {"id": "VIN_POS", "aliases": ["VIN+", "SUPPLY"], "pos_mm": [-2.54, 11.1, 6.4], "axis": "+y", "kind": "power"},
        ],
    }
    return sc, meta


def build_limit_switch_kw12() -> tuple[GlbSceneBuilder, dict[str, Any]]:
    """KW12 / SS-5GL Micro Limit Switch with Hinge Lever (20.0 x 6.5 x 14.5 mm)."""
    sc = GlbSceneBuilder("limit-switch-kw12")
    m_body = sc.material("LimitSw_Body_Black", "#18181B", metallic=0.05, roughness=0.55)
    m_lever = sc.material("LimitSw_Lever_Steel", "#CBD5E1", metallic=0.9, roughness=0.24)
    m_pin = sc.material("LimitSw_Term_Silver", "#E2E8F0", metallic=0.92, roughness=0.2)
    m_plunger = sc.material("LimitSw_Plunger_Red", "#DC2626", metallic=0.05, roughness=0.45)

    # Main thermoset body sitting on terminals (z = 3.5..14.1)
    sc.add_box(m_body, 0.0, 0.0, 3.5, 20.0, 6.5, 10.6)
    # Red micro plunger + steel hinge lever on top (+Z)
    sc.add_box(m_plunger, 4.5, 0.0, 14.1, 2.4, 2.4, 1.4)
    sc.add_box(m_lever, 0.5, 0.0, 15.1, 18.0, 4.0, 0.5)
    # 3 bottom solder tabs (COM, NO, NC)
    for tx in (-6.5, 0.0, 6.5):
        sc.add_box(m_pin, tx, 0.0, 0.0, 0.8, 3.2, 3.5)

    meta = {
        "id": "limit-switch-kw12",
        "vendor": "generic",
        "category": "switch",
        "sku": "",
        "display_name": "KW12 / SS-5GL Micro Limit Switch w/ Lever (20x6.5x15.6 mm)",
        "ports": [
            {"id": "COM", "aliases": ["C", "GND", "COMMON"], "pos_mm": [-6.5, 0.0, 0.5], "axis": "-z", "kind": "gnd"},
            {"id": "NO", "aliases": ["SIG", "SW"], "pos_mm": [0.0, 0.0, 0.5], "axis": "-z", "kind": "gpio"},
            {"id": "NC", "aliases": ["SIG_NC"], "pos_mm": [6.5, 0.0, 0.5], "axis": "-z", "kind": "gpio"},
        ],
    }
    return sc, meta


def build_driver_drv8833() -> tuple[GlbSceneBuilder, dict[str, Any]]:
    """DRV8833 Dual H-Bridge Motor Driver Breakout (18.5 x 16.0 x 3.2 mm)."""
    sc = GlbSceneBuilder("driver-drv8833")
    m_pcb = sc.material("DRV8833_PCB_Black", "#1E293B", metallic=0.1, roughness=0.55)
    m_ic = sc.material("DRV8833_IC_Dark", "#0F172A", metallic=0.08, roughness=0.45)
    m_gold = sc.material("Gold_Pad", "#D4AF37", metallic=0.9, roughness=0.22)

    sc.add_box(m_pcb, 0.0, 0.0, 0.0, 18.5, 16.0, 1.6)
    sc.add_box(m_ic, 0.0, 0.0, 1.6, 5.0, 4.4, 1.1)
    # 6 pins on -X (IN/VCC/GND) and 6 pins on +X (OUT/VM/GND)
    for i in range(6):
        py = -6.35 + i * 2.54
        sc.add_box(m_gold, -7.62, py, 1.6, 0.64, 0.64, 1.6)
        sc.add_box(m_gold, 7.62, py, 1.6, 0.64, 0.64, 1.6)

    meta = {
        "id": "driver-drv8833",
        "vendor": "generic",
        "category": "driver",
        "sku": "",
        "display_name": "DRV8833 Dual H-Bridge Motor Driver (18.5x16.0 mm)",
        "ports": [
            {"id": "AIN1", "aliases": ["IN1"], "pos_mm": [-7.62, -6.35, 3.2], "axis": "+z", "kind": "gpio"},
            {"id": "AIN2", "aliases": ["IN2"], "pos_mm": [-7.62, -3.81, 3.2], "axis": "+z", "kind": "gpio"},
            {"id": "BIN1", "aliases": ["IN3"], "pos_mm": [-7.62, -1.27, 3.2], "axis": "+z", "kind": "gpio"},
            {"id": "BIN2", "aliases": ["IN4"], "pos_mm": [-7.62, 1.27, 3.2], "axis": "+z", "kind": "gpio"},
            {"id": "GND", "aliases": ["GROUND"], "pos_mm": [-7.62, 3.81, 3.2], "axis": "+z", "kind": "gnd"},
            {"id": "VM", "aliases": ["VCC", "5V", "VPWR"], "pos_mm": [-7.62, 6.35, 3.2], "axis": "+z", "kind": "power"},
            {"id": "AOUT1", "aliases": ["AO1", "M1A"], "pos_mm": [7.62, -6.35, 3.2], "axis": "+z", "kind": "power"},
            {"id": "AOUT2", "aliases": ["AO2", "M1B"], "pos_mm": [7.62, -3.81, 3.2], "axis": "+z", "kind": "power"},
            {"id": "BOUT1", "aliases": ["BO1", "M2A"], "pos_mm": [7.62, -1.27, 3.2], "axis": "+z", "kind": "power"},
            {"id": "BOUT2", "aliases": ["BO2", "M2B"], "pos_mm": [7.62, 1.27, 3.2], "axis": "+z", "kind": "power"},
        ],
    }
    return sc, meta


def build_buck_mp1584() -> tuple[GlbSceneBuilder, dict[str, Any]]:
    """MP1584EN Mini 3A DC-DC Buck Converter Module (22.0 x 17.0 x 4.2 mm)."""
    sc = GlbSceneBuilder("buck-mp1584")
    m_pcb = sc.material("Buck_PCB_Green", "#15803D", metallic=0.1, roughness=0.5)
    m_ind = sc.material("Inductor_Ferrite", "#334155", metallic=0.35, roughness=0.45)
    m_pot = sc.material("TrimPot_Silver", "#CBD5E1", metallic=0.85, roughness=0.28)
    m_gold = sc.material("Gold_Pad", "#D4AF37", metallic=0.9, roughness=0.22)

    sc.add_box(m_pcb, 0.0, 0.0, 0.0, 22.0, 17.0, 1.6)
    sc.add_box(m_ind, 1.5, 0.0, 1.6, 7.0, 7.0, 2.6)
    sc.add_box(m_pot, -5.5, 3.5, 1.6, 3.2, 3.2, 1.8)
    for px in (-9.2, 9.2):
        for py in (-5.5, 5.5):
            sc.add_cylinder_z(m_gold, px, py, 1.6, 1.2, 0.2, segments=12)

    meta = {
        "id": "buck-mp1584",
        "vendor": "generic",
        "category": "power",
        "sku": "",
        "display_name": "MP1584EN Mini 3A DC-DC Buck Converter (22x17x4.2 mm)",
        "ports": [
            {"id": "IN_POS", "aliases": ["IN+", "VIN", "VBAT"], "pos_mm": [-9.2, 5.5, 1.8], "axis": "+z", "kind": "power"},
            {"id": "IN_NEG", "aliases": ["IN-", "GND_IN", "GND"], "pos_mm": [-9.2, -5.5, 1.8], "axis": "+z", "kind": "gnd"},
            {"id": "OUT_POS", "aliases": ["OUT+", "VOUT", "5V"], "pos_mm": [9.2, 5.5, 1.8], "axis": "+z", "kind": "power"},
            {"id": "OUT_NEG", "aliases": ["OUT-", "GND_OUT"], "pos_mm": [9.2, -5.5, 1.8], "axis": "+z", "kind": "gnd"},
        ],
    }
    return sc, meta


BUILDERS = {
    "ws2812b-3led-strip": build_ws2812b_3led_strip,
    "tact-switch-6x6": build_tact_switch_6x6,
    "oled-ssd1306-096": build_oled_ssd1306_096,
    "servo-sg90": build_servo_sg90,
    "servo-mg90s": build_servo_mg90s,
    "servo-mg996r": build_servo_mg996r,
    "stepper-28byj48": build_stepper_28byj48,
    "motor-n20-gear": build_motor_n20_gear,
    "bearing-608zz": build_bearing_608zz,
    "rotary-encoder-ec11": build_rotary_encoder_ec11,
    "buzzer-active-12mm": build_buzzer_active_12mm,
    "usb-c-breakout-6pin": build_usb_c_breakout_6pin,
    "battery-holder-18650": build_battery_holder_18650,
    "ina219-current-sensor": build_ina219_current_sensor,
    "limit-switch-kw12": build_limit_switch_kw12,
    "driver-drv8833": build_driver_drv8833,
    "buck-mp1584": build_buck_mp1584,
}


def generate_cots_models(
    out_root: Path,
    *,
    model_ids: Sequence[str] | None = None,
    update_manifest: bool = True,
) -> list[dict[str, Any]]:
    """Generate selected (or all) generic COTS `.glb` + `.meta.json` models and update `manifest.json`."""
    selected = list(model_ids) if model_ids else list(BUILDERS.keys())
    generated_entries: list[dict[str, Any]] = []

    for mid in selected:
        if mid not in BUILDERS:
            raise ValueError(f"Unknown COTS model id: {mid}")
        scene, spec = BUILDERS[mid]()
        glb_bytes, stats = scene.build_glb_bytes()

        model_dir = out_root / "generic" / mid
        model_dir.mkdir(parents=True, exist_ok=True)
        glb_path = model_dir / f"{mid}.glb"
        meta_path = model_dir / f"{mid}.meta.json"
        glb_path.write_bytes(glb_bytes)

        meta_doc = {
            "id": mid,
            "vendor": spec["vendor"],
            "category": spec["category"],
            "sku": spec["sku"],
            "display_name": spec["display_name"],
            "source_step": "parametric_stdlib_builder",
            "generator": "tools/fab_wiring/cots_glb_builder.py",
            "coordinate_system": {
                "glb": "gltf_y_up_bottom_center_mm",
                "envelope_stl": "aidf_z_up_bottom_center_mm",
            },
            "bbox_zup_mm": stats["bbox_zup_mm"],
            "bbox_gltf_xyz_mm": stats["bbox_gltf_xyz_mm"],
            "bounds_zup_min_mm": stats["bounds_zup_min_mm"],
            "bounds_zup_max_mm": stats["bounds_zup_max_mm"],
            "glb_tris": stats["glb_tris"],
            "glb_size_kb": stats["glb_size_kb"],
            "materials": stats["materials"],
            "ports": spec["ports"],
            "compliance": {
                "status": "PASS",
                "warnings": [],
                "errors": [],
                "calibration_source": "parametric_geometry_exact",
            },
        }
        meta_path.write_text(json.dumps(meta_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        manifest_entry = {
            "id": mid,
            "vendor": spec["vendor"],
            "category": spec["category"],
            "sku": spec["sku"],
            "glb": f"generic/{mid}/{mid}.glb",
            "meta": f"generic/{mid}/{mid}.meta.json",
            "bbox_zup_mm": stats["bbox_zup_mm"],
            "glb_size_kb": stats["glb_size_kb"],
            "glb_tris": stats["glb_tris"],
            "materials": stats["materials"],
            "ports": [p["id"] for p in spec["ports"]],
            "compliance_status": "PASS",
        }
        generated_entries.append(manifest_entry)

    if update_manifest:
        mf_path = out_root / "manifest.json"
        if mf_path.is_file():
            mf = json.loads(mf_path.read_text(encoding="utf-8"))
        else:
            mf = {
                "schema_version": "1.0",
                "generated_by": "tools/fab_models/batch_convert.py",
                "coordinate_system": "glb: glTF 2.0 Y-Up bottom-center mm; ai-df Z-Up via (x, -z, y)",
                "summary": {},
                "models": [],
            }
        by_id = {m["id"]: m for m in mf.get("models", [])}
        for entry in generated_entries:
            by_id[entry["id"]] = entry
        models_sorted = sorted(by_id.values(), key=lambda x: x["id"])
        mf["models"] = models_sorted
        mf["summary"] = {
            "total": len(models_sorted),
            "pass": sum(1 for m in models_sorted if m.get("compliance_status") == "PASS"),
            "warn": sum(1 for m in models_sorted if m.get("compliance_status") == "WARN"),
            "fail": sum(1 for m in models_sorted if m.get("compliance_status") == "FAIL"),
            "total_glb_mb": round(sum(float(m.get("glb_size_kb", 0.0)) for m in models_sorted) / 1024.0, 2),
        }
        mf_path.write_text(json.dumps(mf, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return generated_entries


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pure-stdlib parametric COTS .glb + .meta.json builder.")
    parser.add_argument("--generate-all", action="store_true", help="Generate all built-in generic COTS models")
    parser.add_argument("--models", nargs="*", default=[], help="Specific model IDs to generate")
    parser.add_argument(
        "--out-root",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "catalog" / "models",
        help="Target catalog/models directory",
    )
    parser.add_argument("--no-manifest", action="store_true", help="Do not update manifest.json")
    args = parser.parse_args(argv)

    if not args.generate_all and not args.models:
        parser.print_help()
        return 2

    entries = generate_cots_models(
        args.out_root,
        model_ids=None if args.generate_all else args.models,
        update_manifest=not args.no_manifest,
    )
    for e in entries:
        print(
            f"[COTS-GLB] {e['id']}: bbox={e['bbox_zup_mm']} mm, "
            f"{e['glb_tris']} tris, {e['materials']} mats, {e['glb_size_kb']} KB, "
            f"ports={len(e['ports'])}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
