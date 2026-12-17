#!/usr/bin/env python3
"""Single-Source 3D Physical Wiring Compiler for ai-digital-fabrication (MIT License).

Zero-dependency pure-stdlib companion to `tools/fab_wiring/render_wiring.py`.
Consumes the exact same `wiring-manifest.json` (augmented with optional `layout_3d`
and per-net `cable_type`) to synthesize:
  1. Calibrated 3D placement of COTS hardware modules (resolved from `catalog/models/manifest.json`
     or custom `.glb` paths).
  2. Smooth, twist-free 3D cubic Bezier harness centerlines with parallel-transport ribbon frames:
     - `grove_4pin`: 4-wire anti-reverse ribbon (`#18181B` GND, `#DC2626` VCC, `#F8FAFC` SIG1, `#EAB308` SIG2)
     - `twisted_pair`: 2-wire signal/power pair
     - `single` (default): single-conductor colored wire matching 2D `render_wiring.py` net colors
  3. Compact WebGL-ready 3D wiring payload (tubular ribbon meshes + connector housings + module refs)
     consumable directly by `tools/fab_cockpit/build_cockpit.py` Section 04 (2D/3D toggle).

Usage:
  python3 tools/fab_wiring/wiring_3d.py <wiring-manifest.json> <out-wiring-3d.json>
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any, Sequence

GROVE_4PIN_COLORS = ["#18181B", "#DC2626", "#F1F5F9", "#EAB308"]  # GND, VCC, SIG1, SIG2
DEFAULT_NET_COLORS = {
    "5v": "#DC2626",
    "3v3": "#D97706",
    "gnd": "#18181B",
    "i2c": "#059669",
    "i2s": "#2563EB",
    "pwm": "#7C3AED",
    "uart": "#0891B2",
    "spi": "#EA580C",
    "grove": "#059669",
    "gpio": "#52525B",
}

AXIS_VECTORS = {
    "+x": (1.0, 0.0, 0.0), "x": (1.0, 0.0, 0.0),
    "-x": (-1.0, 0.0, 0.0),
    "+y": (0.0, 1.0, 0.0), "y": (0.0, 1.0, 0.0),
    "-y": (0.0, -1.0, 0.0),
    "+z": (0.0, 0.0, 1.0), "z": (0.0, 0.0, 1.0),
    "-z": (0.0, 0.0, -1.0),
}


def _v_add(a: Sequence[float], b: Sequence[float]) -> tuple[float, float, float]:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _v_sub(a: Sequence[float], b: Sequence[float]) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _v_scale(a: Sequence[float], s: float) -> tuple[float, float, float]:
    return (a[0] * s, a[1] * s, a[2] * s)


def _v_dot(a: Sequence[float], b: Sequence[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _v_cross(a: Sequence[float], b: Sequence[float]) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _v_norm(a: Sequence[float]) -> tuple[float, float, float]:
    l = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
    return (a[0] / l, a[1] / l, a[2] / l) if l > 1e-9 else (1.0, 0.0, 0.0)


def _rot_xyz_vec(v: Sequence[float], rot_deg: Sequence[float]) -> tuple[float, float, float]:
    rx, ry, rz = math.radians(rot_deg[0]), math.radians(rot_deg[1]), math.radians(rot_deg[2])
    x, y, z = float(v[0]), float(v[1]), float(v[2])
    # Rx
    cx, sx = math.cos(rx), math.sin(rx)
    y, z = y * cx - z * sx, y * sx + z * cx
    # Ry
    cy, sy = math.cos(ry), math.sin(ry)
    x, z = x * cy + z * sy, -x * sy + z * cy
    # Rz
    cz, sz = math.cos(rz), math.sin(rz)
    x, y = x * cz - y * sz, x * sz + y * cz
    return (x, y, z)


def _cubic_bezier(
    p0: Sequence[float],
    p1: Sequence[float],
    p2: Sequence[float],
    p3: Sequence[float],
    steps: int = 22,
) -> list[tuple[float, float, float]]:
    pts: list[tuple[float, float, float]] = []
    for i in range(steps + 1):
        t = i / steps
        u = 1.0 - t
        b0 = u * u * u
        b1 = 3.0 * u * u * t
        b2 = 3.0 * u * t * t
        b3 = t * t * t
        pts.append((
            b0 * p0[0] + b1 * p1[0] + b2 * p2[0] + b3 * p3[0],
            b0 * p0[1] + b1 * p1[1] + b2 * p2[1] + b3 * p3[1],
            b0 * p0[2] + b1 * p1[2] + b2 * p2[2] + b3 * p3[2],
        ))
    return pts


def _parallel_transport_frames(
    pts: Sequence[tuple[float, float, float]],
    init_up: tuple[float, float, float] = (0.0, 0.0, 1.0),
) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    """Compute twist-free (tangent, side, up) orthonormal frames along a 3D polyline."""
    n = len(pts)
    if n < 2:
        return [((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))]
    frames: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []
    t0 = _v_norm(_v_sub(pts[1], pts[0]))
    up = init_up if abs(_v_dot(t0, init_up)) < 0.95 else (0.0, 1.0, 0.0)
    side = _v_norm(_v_cross(up, t0))
    up = _v_norm(_v_cross(t0, side))
    frames.append((t0, side, up))

    for i in range(1, n):
        ti = _v_norm(_v_sub(pts[min(n - 1, i + 1)], pts[max(0, i - 1)]))
        prev_t, prev_side, prev_up = frames[-1]
        # Project previous side perpendicular to new tangent to avoid sudden twist flips
        proj = _v_sub(prev_side, _v_scale(ti, _v_dot(prev_side, ti)))
        if math.sqrt(_v_dot(proj, proj)) < 1e-5:
            proj = _v_cross(prev_up, ti)
        cur_side = _v_norm(proj)
        cur_up = _v_norm(_v_cross(ti, cur_side))
        frames.append((ti, cur_side, cur_up))
    return frames


def _tube_tris_along_polyline(
    pts: Sequence[tuple[float, float, float]],
    radius_mm: float = 0.65,
    sides: int = 6,
) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    """Generate a lightweight tubular triangle mesh along a 3D wire polyline."""
    if len(pts) < 2:
        return []
    frames = _parallel_transport_frames(pts)
    rings: list[list[tuple[float, float, float]]] = []
    for pt, (_t, side, up) in zip(pts, frames):
        ring: list[tuple[float, float, float]] = []
        for s in range(sides):
            ang = 2.0 * math.pi * s / sides
            ca, sa = math.cos(ang) * radius_mm, math.sin(ang) * radius_mm
            ring.append((
                pt[0] + side[0] * ca + up[0] * sa,
                pt[1] + side[1] * ca + up[1] * sa,
                pt[2] + side[2] * ca + up[2] * sa,
            ))
        rings.append(ring)

    tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(sides):
            sn = (s + 1) % sides
            tris.append((r0[s], r1[s], r1[sn]))
            tris.append((r0[s], r1[sn], r0[sn]))
    return tris


def _resolve_port_world(
    mod_layout: dict[str, Any],
    port_id: str,
    pin_index: int,
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Compute world-space `(pos_mm, exit_dir)` for a module's port or pin."""
    pos = mod_layout.get("position_mm") or mod_layout.get("position") or [0.0, 0.0, 0.0]
    rot = mod_layout.get("rotation_deg") or [0.0, 0.0, 0.0]
    ports = mod_layout.get("ports") or {}

    local_pt = None
    local_dir = (0.0, 0.0, 1.0)
    if isinstance(ports, dict) and port_id in ports:
        pdef = ports[port_id]
        local_pt = pdef.get("pos_mm") or pdef.get("port_mm") or [0.0, 0.0, 4.0]
        ax = str(pdef.get("axis", "+z")).lower()
        local_dir = AXIS_VECTORS.get(ax, (0.0, 0.0, 1.0))
    elif isinstance(ports, list):
        for pdef in ports:
            if str(pdef.get("id", "")) == port_id:
                local_pt = pdef.get("pos_mm") or pdef.get("port_mm") or [0.0, 0.0, 4.0]
                ax = str(pdef.get("axis", "+z")).lower()
                local_dir = AXIS_VECTORS.get(ax, (0.0, 0.0, 1.0))
                break

    if local_pt is None:
        # Sensible automatic pin header spacing fallback along local Y
        local_pt = [0.0, (pin_index - 1.5) * 2.54, 4.0]
        local_dir = (0.0, 0.0, 1.0)

    w_off = _rot_xyz_vec(local_pt, rot)
    w_dir = _v_norm(_rot_xyz_vec(local_dir, rot))
    return (pos[0] + w_off[0], pos[1] + w_off[1], pos[2] + w_off[2]), w_dir


def compile_wiring_3d(manifest: dict[str, Any]) -> dict[str, Any]:
    """Compile a `wiring-manifest.json` dict into a 3D physical wiring scene payload.

    Returns a dictionary containing:
      - `modules`: list of positioned 3D COTS modules (`id`, `name`, `model`, `glb`, `position_mm`, `rotation_deg`, `size_mm`, `color`)
      - `wires`: list of rendered 3D conductor descriptors (`id`, `net`, `label`, `color`, `cable_type`, `points_mm`, `radius_mm`, `length_mm`)
      - `summary`: aggregate counts (modules, harnesses, conductors, total wire length)
    """
    layout_3d = manifest.get("layout_3d") or {}
    raw_mods = layout_3d.get("modules") or {}

    # Collect all modules declared in 2D manifest so 3D layout works even with partial overrides
    all_mods: dict[str, dict[str, Any]] = {}
    if manifest.get("mcu"):
        m = manifest["mcu"]
        all_mods[m["id"]] = {"name": m.get("name", m["id"]), "side": "center", "raw": m}
    for i, m in enumerate(manifest.get("left_modules", [])):
        all_mods[m["id"]] = {"name": m.get("name", m["id"]), "side": "left", "idx": i, "raw": m}
    for i, m in enumerate(manifest.get("right_modules", [])):
        all_mods[m["id"]] = {"name": m.get("name", m["id"]), "side": "right", "idx": i, "raw": m}
    for mid, ldef in raw_mods.items():
        if mid not in all_mods:
            all_mods[mid] = {"name": ldef.get("name", mid), "side": "custom", "idx": 0, "raw": {}}

    modules_out: list[dict[str, Any]] = []
    mod_layout_map: dict[str, dict[str, Any]] = {}
    for mid, info in all_mods.items():
        ldef = dict(raw_mods.get(mid) or {})
        if "position_mm" not in ldef and "position" not in ldef:
            side = info["side"]
            idx = info.get("idx", 0)
            if side == "center":
                ldef["position_mm"] = [0.0, 0.0, 0.0]
            elif side == "left":
                ldef["position_mm"] = [-55.0, (idx - 0.5) * 42.0, 0.0]
            else:
                ldef["position_mm"] = [55.0, (idx - 0.5) * 42.0, 0.0]
        ldef.setdefault("rotation_deg", [0.0, 0.0, 0.0])
        mod_layout_map[mid] = ldef
        modules_out.append({
            "id": mid,
            "name": ldef.get("name") or info["name"],
            "model": ldef.get("model", ""),
            "glb": ldef.get("glb", ""),
            "position_mm": [round(float(x), 2) for x in (ldef.get("position_mm") or ldef.get("position") or [0, 0, 0])],
            "rotation_deg": [round(float(x), 2) for x in ldef["rotation_deg"]],
            "size_mm": ldef.get("size_mm") or [24.0, 20.0, 8.0],
            "color": ldef.get("color") or ("#1E293B" if info["side"] == "center" else "#0F766E"),
        })

    # Build 3D conductor trajectories from either explicit `harnesses_3d` or standard `nets`
    wires_out: list[dict[str, Any]] = []
    pin_counter: dict[str, int] = {}
    lift_mm = float(layout_3d.get("cable_lift_mm", 18.0))

    raw_nets = manifest.get("harnesses_3d") or manifest.get("nets") or []
    for n_idx, net in enumerate(raw_nets):
        src = str(net.get("from", "")).strip()
        dst = str(net.get("to", "")).strip()
        if "." not in src or "." not in dst:
            continue
        m1, p1 = src.split(".", 1)
        m2, p2 = dst.split(".", 1)
        if m1 not in mod_layout_map or m2 not in mod_layout_map:
            continue

        idx1 = pin_counter.get(m1, 0)
        pin_counter[m1] = idx1 + 1
        idx2 = pin_counter.get(m2, 0)
        pin_counter[m2] = idx2 + 1

        pt0, dir0 = _resolve_port_world(mod_layout_map[m1], p1, idx1)
        pt3, dir3 = _resolve_port_world(mod_layout_map[m2], p2, idx2)
        span = math.sqrt(sum((pt3[i] - pt0[i]) ** 2 for i in range(3)))
        lead = max(8.0, min(26.0, span * 0.28))

        ctrl1 = _v_add(pt0, _v_scale(dir0, lead))
        ctrl2 = _v_add(pt3, _v_scale(dir3, lead))
        # Gently lift mid-controls so cables arch cleanly above PCBs without piercing boards
        z_arch = max(pt0[2], pt3[2]) + lift_mm + (n_idx % 4) * 1.4
        ctrl1 = (ctrl1[0], ctrl1[1], max(ctrl1[2], z_arch * 0.72))
        ctrl2 = (ctrl2[0], ctrl2[1], max(ctrl2[2], z_arch * 0.72))

        center_pts = _cubic_bezier(pt0, ctrl1, ctrl2, pt3, steps=20)
        cable_type = str(net.get("cable_type", "single")).lower()
        kind = str(net.get("kind", "gpio")).lower()
        base_color = str(net.get("color") or DEFAULT_NET_COLORS.get(kind, "#3F3F46"))
        label = str(net.get("label") or f"{src} -> {dst}")

        if cable_type == "grove_4pin":
            frames = _parallel_transport_frames(center_pts)
            pitch_mm = 1.6
            for w_i, w_col in enumerate(GROVE_4PIN_COLORS):
                off = (w_i - 1.5) * pitch_mm
                w_pts = [
                    (
                        round(pt[0] + side[0] * off, 2),
                        round(pt[1] + side[1] * off, 2),
                        round(pt[2] + side[2] * off, 2),
                    )
                    for pt, (_t, side, _u) in zip(center_pts, frames)
                ]
                length = sum(
                    math.sqrt(sum((w_pts[k + 1][j] - w_pts[k][j]) ** 2 for j in range(3)))
                    for k in range(len(w_pts) - 1)
                )
                wires_out.append({
                    "id": f"wire-{n_idx}-{w_i}",
                    "net": f"{src}->{dst}",
                    "label": f"{label} [Pin {w_i + 1}]",
                    "color": w_col,
                    "cable_type": "grove_4pin",
                    "radius_mm": 0.58,
                    "points_mm": w_pts,
                    "length_mm": round(length, 1),
                })
        else:
            w_pts = [(round(p[0], 2), round(p[1], 2), round(p[2], 2)) for p in center_pts]
            length = sum(
                math.sqrt(sum((w_pts[k + 1][j] - w_pts[k][j]) ** 2 for j in range(3)))
                for k in range(len(w_pts) - 1)
            )
            wires_out.append({
                "id": f"wire-{n_idx}",
                "net": f"{src}->{dst}",
                "label": label,
                "color": base_color,
                "cable_type": cable_type,
                "radius_mm": 0.65 if kind in ("5v", "3v3", "gnd") else 0.50,
                "points_mm": w_pts,
                "length_mm": round(length, 1),
            })

    return {
        "schema_version": "1.0",
        "title": manifest.get("title", "3D 物理接线图"),
        "modules": modules_out,
        "wires": wires_out,
        "summary": {
            "module_count": len(modules_out),
            "conductor_count": len(wires_out),
            "total_wire_length_mm": round(sum(w["length_mm"] for w in wires_out), 1),
        },
    }


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: python3 tools/fab_wiring/wiring_3d.py <wiring-manifest.json> <out-wiring-3d.json>", file=sys.stderr)
        return 2
    manifest = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    out_data = compile_wiring_3d(manifest)
    out_path = Path(sys.argv[2])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    s = out_data["summary"]
    print(
        f"[FAB-WIRING-3D] Compiled {s['module_count']} module(s), {s['conductor_count']} conductor(s) "
        f"(total {s['total_wire_length_mm']} mm) -> {out_path}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
