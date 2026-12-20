#!/usr/bin/env python3
"""Single-Source 3D Physical Wiring Compiler for ai-digital-fabrication (MIT License).

Zero-dependency pure-stdlib companion to `tools/fab_wiring/render_wiring.py`.
Consumes the exact same `wiring-manifest.json` (augmented with optional `layout_3d`
and per-net `cable_type`) to synthesize:
  1. Calibrated 3D placement of COTS hardware modules (resolved from `catalog/models/manifest.json`
     or custom `.glb` paths), automatically inheriting calibrated `ports` from each model's `.meta.json`.
  2. Smooth, twist-free 3D cubic Bezier harness centerlines with pin-axis-aligned ribbon frames:
     - `grove_4pin`: 4-wire anti-reverse ribbon (`#18181B` GND, `#DC2626` VCC, `#F1F5F9` SIG1, `#EAB308` SIG2)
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


def _load_catalog_meta_ports(mod_layout: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Auto-load calibrated `ports` from a model's `.meta.json` in `catalog/models/`."""
    model_slug = str(mod_layout.get("model") or "").strip()
    glb_path_str = str(mod_layout.get("glb") or "").strip()
    meta_candidates: list[Path] = []
    if glb_path_str:
        meta_candidates.append(Path(glb_path_str).with_suffix(".meta.json"))
    if model_slug:
        repo_root = Path(__file__).resolve().parents[2]
        manifest_path = repo_root / "catalog" / "models" / "manifest.json"
        if manifest_path.is_file():
            try:
                mf = json.loads(manifest_path.read_text(encoding="utf-8"))
                for entry in mf.get("models", []):
                    if entry.get("id") == model_slug or entry.get("sku") == model_slug:
                        meta_rel = entry.get("meta")
                        if meta_rel:
                            meta_candidates.append((manifest_path.parent / meta_rel).resolve())
                        break
            except Exception:
                pass
        meta_candidates.append(repo_root / "catalog" / "models" / "seeed" / model_slug / f"{model_slug}.meta.json")
        meta_candidates.append(repo_root / "catalog" / "models" / "generic" / model_slug / f"{model_slug}.meta.json")
        meta_candidates.append(repo_root / "catalog" / "models" / model_slug / f"{model_slug}.meta.json")

    for mp in meta_candidates:
        if mp.is_file():
            try:
                data = json.loads(mp.read_text(encoding="utf-8"))
                raw_ports = data.get("ports")
                out: dict[str, dict[str, Any]] = {}
                if isinstance(raw_ports, dict):
                    for k, v in raw_ports.items():
                        if isinstance(v, dict):
                            out[str(k)] = v
                elif isinstance(raw_ports, list):
                    for item in raw_ports:
                        if isinstance(item, dict) and item.get("id"):
                            out[str(item["id"])] = item
                if out:
                    return out
            except Exception:
                pass
    return {}


def _resolve_port_world(
    mod_layout: dict[str, Any],
    port_id: str,
    pin_index: int,
) -> tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float] | None]:
    """Compute world-space `(pos_mm, exit_dir, pin_spread_dir)` for a module's port or pin."""
    pos = mod_layout.get("position_mm") or mod_layout.get("position") or [0.0, 0.0, 0.0]
    rot = mod_layout.get("rotation_deg") or [0.0, 0.0, 0.0]
    explicit_ports = mod_layout.get("ports") or {}
    meta_ports = mod_layout.get("_meta_ports") or {}

    def _lookup_port(ports_obj: Any, pid: str) -> dict[str, Any] | None:
        pid_low = pid.lower().strip()
        candidates = [pid_low]
        if "_" in pid_low:
            base = pid_low.split("_", 1)[0]
            if base and base not in candidates:
                candidates.append(base)

        def _matches(k: str, v: dict[str, Any], target: str) -> bool:
            if k.lower() == target:
                return True
            aliases = v.get("aliases")
            if isinstance(aliases, list):
                return any(str(a).lower() == target for a in aliases)
            return False

        for target in candidates:
            if isinstance(ports_obj, dict):
                if target in ports_obj and isinstance(ports_obj[target], dict):
                    return ports_obj[target]
                for k, v in ports_obj.items():
                    if isinstance(v, dict) and _matches(str(k), v, target):
                        return v
            elif isinstance(ports_obj, list):
                for pdef in ports_obj:
                    if isinstance(pdef, dict) and _matches(str(pdef.get("id", "")), pdef, target):
                        return pdef
        return None

    pdef = _lookup_port(explicit_ports, port_id) or _lookup_port(meta_ports, port_id)

    local_pt = None
    local_dir = (0.0, 0.0, 1.0)
    local_pin_dir: tuple[float, float, float] | None = None
    if pdef is not None:
        local_pt = pdef.get("pos_mm") or pdef.get("port_mm") or [0.0, 0.0, 4.0]
        ax = str(pdef.get("axis", "+z")).lower()
        local_dir = AXIS_VECTORS.get(ax, (0.0, 0.0, 1.0))
        pax = pdef.get("pin_axis")
        if pax:
            local_pin_dir = AXIS_VECTORS.get(str(pax).lower())

    if local_pt is None:
        local_pt = [0.0, (pin_index - 1.5) * 2.54, 4.0]
        local_dir = (0.0, 0.0, 1.0)

    w_off = _rot_xyz_vec(local_pt, rot)
    w_dir = _v_norm(_rot_xyz_vec(local_dir, rot))
    w_pin_dir = _v_norm(_rot_xyz_vec(local_pin_dir, rot)) if local_pin_dir is not None else None
    return (pos[0] + w_off[0], pos[1] + w_off[1], pos[2] + w_off[2]), w_dir, w_pin_dir


def _load_catalog_meta_bbox(mod_layout: dict[str, Any]) -> list[float] | None:
    """Load calibrated `bbox_zup_mm` from a model's `.meta.json` if available."""
    model_slug = str(mod_layout.get("model") or "").strip()
    glb_path_str = str(mod_layout.get("glb") or "").strip()
    meta_candidates: list[Path] = []
    if glb_path_str:
        meta_candidates.append(Path(glb_path_str).with_suffix(".meta.json"))
    if model_slug:
        repo_root = Path(__file__).resolve().parents[2]
        manifest_path = repo_root / "catalog" / "models" / "manifest.json"
        if manifest_path.is_file():
            try:
                mf = json.loads(manifest_path.read_text(encoding="utf-8"))
                for entry in mf.get("models", []):
                    if entry.get("id") == model_slug or entry.get("sku") == model_slug:
                        bbox = entry.get("bbox_zup_mm")
                        if isinstance(bbox, list) and len(bbox) == 3:
                            return [float(bbox[0]), float(bbox[1]), float(bbox[2])]
                        meta_rel = entry.get("meta")
                        if meta_rel:
                            meta_candidates.append((manifest_path.parent / meta_rel).resolve())
                        break
            except Exception:
                pass
        for sub in ("seeed", "generic", ""):
            meta_candidates.append(repo_root / "catalog" / "models" / sub / model_slug / f"{model_slug}.meta.json")
    for mp in meta_candidates:
        if mp.is_file():
            try:
                data = json.loads(mp.read_text(encoding="utf-8"))
                bbox = data.get("bbox_zup_mm")
                if isinstance(bbox, list) and len(bbox) == 3:
                    return [float(bbox[0]), float(bbox[1]), float(bbox[2])]
            except Exception:
                pass
    return None


def compute_module_aabb(
    mod_layout: dict[str, Any],
    bbox_zup_mm: Sequence[float] | None = None,
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Compute world-space Z-Up AABB `(min_xyz, max_xyz)` for a placed COTS module."""
    pos = mod_layout.get("position_mm") or mod_layout.get("position") or [0.0, 0.0, 0.0]
    rot = mod_layout.get("rotation_deg") or [0.0, 0.0, 0.0]
    sz = bbox_zup_mm or mod_layout.get("size_mm") or [24.0, 20.0, 8.0]
    hx, hy, hz = float(sz[0]) * 0.5, float(sz[1]) * 0.5, float(sz[2])
    corners = [
        (sx, sy, sz_v)
        for sx in (-hx, hx)
        for sy in (-hy, hy)
        for sz_v in (0.0, hz)
    ]
    w_pts = []
    for c in corners:
        rc = _rot_xyz_vec(c, rot)
        w_pts.append((pos[0] + rc[0], pos[1] + rc[1], pos[2] + rc[2]))
    mins = (min(p[0] for p in w_pts), min(p[1] for p in w_pts), min(p[2] for p in w_pts))
    maxs = (max(p[0] for p in w_pts), max(p[1] for p in w_pts), max(p[2] for p in w_pts))
    return mins, maxs


def find_module_overlaps(
    module_aabbs: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]],
    shrink_mm: float = 0.4,
) -> list[dict[str, Any]]:
    """Detect pairwise 3D AABB overlaps between placed modules."""
    ids = sorted(module_aabbs.keys())
    overlaps: list[dict[str, Any]] = []
    for i in range(len(ids)):
        a_id = ids[i]
        a_min, a_max = module_aabbs[a_id]
        for j in range(i + 1, len(ids)):
            b_id = ids[j]
            b_min, b_max = module_aabbs[b_id]
            ox = min(a_max[0], b_max[0]) - max(a_min[0], b_min[0]) - shrink_mm
            oy = min(a_max[1], b_max[1]) - max(a_min[1], b_min[1]) - shrink_mm
            oz = min(a_max[2], b_max[2]) - max(a_min[2], b_min[2]) - shrink_mm
            if ox > 0.0 and oy > 0.0 and oz > 0.0:
                overlaps.append({
                    "module_a": a_id,
                    "module_b": b_id,
                    "overlap_mm": [round(ox, 2), round(oy, 2), round(oz, 2)],
                })
    return overlaps


def find_wire_module_collisions(
    pts: Sequence[tuple[float, float, float]],
    radius_mm: float,
    module_aabbs: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]],
    endpoint_modules: set[str],
    margin_mm: float = 0.35,
) -> list[str]:
    """Return sorted IDs of modules penetrated by a sampled 3D wire centerline."""
    if len(pts) < 3:
        return []
    pad = radius_mm + margin_mm
    hits: set[str] = set()
    n = len(pts)
    for mid, (bmin, bmax) in module_aabbs.items():
        # Skip immediate pin-connection tips (first/last 3 samples) for the wire's own endpoint modules
        start_i = 3 if mid in endpoint_modules else 1
        end_i = (n - 3) if mid in endpoint_modules else (n - 1)
        for idx in range(start_i, max(start_i, end_i)):
            px, py, pz = pts[idx]
            if (
                (bmin[0] - pad) <= px <= (bmax[0] + pad)
                and (bmin[1] - pad) <= py <= (bmax[1] + pad)
                and (bmin[2] - pad) <= pz <= (bmax[2] + pad)
            ):
                hits.add(mid)
                break
    return sorted(hits)


def min_polyline_bend_radius_mm(pts: Sequence[tuple[float, float, float]]) -> float:
    """Estimate minimum discrete Menger bend radius (mm) along a 3D polyline."""
    if len(pts) < 3:
        return 999.0
    min_r = 999.0
    for i in range(1, len(pts) - 1):
        a = _v_sub(pts[i], pts[i - 1])
        b = _v_sub(pts[i + 1], pts[i])
        c = _v_sub(pts[i + 1], pts[i - 1])
        la = math.sqrt(_v_dot(a, a))
        lb = math.sqrt(_v_dot(b, b))
        lc = math.sqrt(_v_dot(c, c))
        if la < 1e-4 or lb < 1e-4 or lc < 1e-4:
            continue
        cross = _v_cross(a, b)
        area2 = math.sqrt(_v_dot(cross, cross))
        if area2 < 1e-6:
            continue
        r = (la * lb * lc) / (2.0 * area2)
        if r < min_r:
            min_r = r
    return round(min_r, 2)


def compile_wiring_3d(manifest: dict[str, Any]) -> dict[str, Any]:
    """Compile a `wiring-manifest.json` dict into a 3D physical wiring scene payload."""
    layout_3d = manifest.get("layout_3d") or {}
    raw_mods = layout_3d.get("modules") or {}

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
    mcu_id = str((manifest.get("mcu") or {}).get("id") or "")
    mcu_pin_labels: dict[str, str] = {}
    if manifest.get("mcu"):
        for pl in list(manifest["mcu"].get("left_pins") or []) + list(manifest["mcu"].get("right_pins") or []):
            if isinstance(pl, dict) and pl.get("id"):
                mcu_pin_labels[str(pl["id"]).lower()] = str(pl.get("label") or pl["id"])

    for mid, info in all_mods.items():
        ldef = dict(raw_mods.get(mid) or {})
        raw_m = info.get("raw") or {}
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
        ldef["_meta_ports"] = _load_catalog_meta_ports(ldef)
        mod_layout_map[mid] = ldef
        modules_out.append({
            "id": mid,
            "role": "mcu" if (mid == mcu_id or info["side"] == "center") else "peripheral",
            "name": ldef.get("name") or info["name"],
            "subtitle": str(raw_m.get("subtitle") or ldef.get("subtitle") or ""),
            "sku": str(raw_m.get("sku") or ldef.get("sku") or ""),
            "voltage": str(raw_m.get("voltage") or ldef.get("voltage") or ""),
            "port_label": str(raw_m.get("port_label") or ldef.get("port_label") or ""),
            "model": ldef.get("model", ""),
            "glb": ldef.get("glb", ""),
            "position_mm": [round(float(x), 2) for x in (ldef.get("position_mm") or ldef.get("position") or [0, 0, 0])],
            "rotation_deg": [round(float(x), 2) for x in ldef["rotation_deg"]],
            "size_mm": ldef.get("size_mm") or [24.0, 20.0, 8.0],
            "color": ldef.get("color") or ("#1E293B" if info["side"] == "center" else "#0F766E"),
        })

    wires_out: list[dict[str, Any]] = []
    pin_counter: dict[str, int] = {}
    lift_mm = float(layout_3d.get("cable_lift_mm", 18.0))
    mod_net_records: dict[str, list[dict[str, Any]]] = {mid: [] for mid in all_mods}
    module_aabbs: dict[str, tuple[tuple[float, float, float], tuple[float, float, float]]] = {}
    scene_top_z = 0.0
    for m_out in modules_out:
        mid_k = m_out["id"]
        ldef_k = mod_layout_map[mid_k]
        meta_bbox = _load_catalog_meta_bbox(ldef_k)
        if meta_bbox is not None:
            m_out["size_mm"] = [round(v, 2) for v in meta_bbox]
        aabb = compute_module_aabb(ldef_k, meta_bbox)
        module_aabbs[mid_k] = aabb
        scene_top_z = max(scene_top_z, aabb[1][2])

    avoidance_reroutes = 0
    unresolved_collisions: list[dict[str, Any]] = []
    min_bend_mm = 999.0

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

        pt0, dir0, pin_dir0 = _resolve_port_world(mod_layout_map[m1], p1, idx1)
        pt3, dir3, pin_dir3 = _resolve_port_world(mod_layout_map[m2], p2, idx2)
        span = math.sqrt(sum((pt3[i] - pt0[i]) ** 2 for i in range(3)))
        lead = max(8.0, min(22.0, span * 0.24))

        base_ctrl1 = _v_add(pt0, _v_scale(dir0, lead))
        base_ctrl2 = _v_add(pt3, _v_scale(dir3, lead))
        z_clear = max(pt0[2], pt3[2], scene_top_z + 3.5)
        z_arch = z_clear + max(6.0, lift_mm * 0.65) + (n_idx % 5) * 2.0

        # Collision-aware harness auto-avoidance against all module 3D AABBs
        cable_type_preview = str(net.get("cable_type", "single")).lower()
        wire_rad_preview = 2.6 if cable_type_preview == "grove_4pin" else 0.75
        dx_xy, dy_xy = pt3[0] - pt0[0], pt3[1] - pt0[1]
        xy_len = math.hypot(dx_xy, dy_xy)
        perp_xy = (-dy_xy / xy_len, dx_xy / xy_len) if xy_len > 1e-4 else (0.0, 1.0)

        best_pts: list[tuple[float, float, float]] | None = None
        best_hits: list[str] = []
        rerouted = False
        for attempt in range(10):
            z_try = z_arch + attempt * 6.0
            lat = 0.0 if attempt < 4 else ((attempt - 3) * 7.0 * (1.0 if attempt % 2 == 0 else -1.0))
            c1 = (base_ctrl1[0] + perp_xy[0] * lat, base_ctrl1[1] + perp_xy[1] * lat, max(base_ctrl1[2], z_try))
            c2 = (base_ctrl2[0] + perp_xy[0] * lat, base_ctrl2[1] + perp_xy[1] * lat, max(base_ctrl2[2], z_try))
            cand_pts = _cubic_bezier(pt0, c1, c2, pt3, steps=26)
            hits = find_wire_module_collisions(cand_pts, wire_rad_preview, module_aabbs, {m1, m2})
            if best_pts is None or len(hits) < len(best_hits):
                best_pts = cand_pts
                best_hits = hits
            if not hits:
                if attempt > 0:
                    rerouted = True
                break
        center_pts = best_pts if best_pts is not None else _cubic_bezier(pt0, base_ctrl1, base_ctrl2, pt3, steps=26)
        if rerouted:
            avoidance_reroutes += 1
        if best_hits:
            unresolved_collisions.append({"net": f"{src}->{dst}", "modules": best_hits})
        b_rad = min_polyline_bend_radius_mm(center_pts)
        if b_rad < min_bend_mm:
            min_bend_mm = b_rad
        cable_type = str(net.get("cable_type", "single")).lower()
        kind = str(net.get("kind", "gpio")).lower()
        base_color = str(net.get("color") or DEFAULT_NET_COLORS.get(kind, "#3F3F46"))
        label = str(net.get("label") or f"{src} -> {dst}")
        net_key = f"{src}->{dst}"

        rec = {
            "net": net_key,
            "m1": m1,
            "p1": p1,
            "m2": m2,
            "p2": p2,
            "kind": kind,
            "cable_type": cable_type,
            "color": base_color,
            "label": label,
        }
        mod_net_records.setdefault(m1, []).append(rec)
        if m2 != m1:
            mod_net_records.setdefault(m2, []).append(rec)

        if cable_type == "grove_4pin":
            frames = _parallel_transport_frames(center_pts)
            pitch_mm = 1.65
            if pin_dir0 is not None or pin_dir3 is not None:
                s_ax = pin_dir0 if pin_dir0 is not None else frames[0][1]
                e_ax = pin_dir3 if pin_dir3 is not None else frames[-1][1]
                if _v_dot(s_ax, e_ax) < 0.0:
                    e_ax = (-e_ax[0], -e_ax[1], -e_ax[2])
                n_pts = len(center_pts)
                spread_dirs: list[tuple[float, float, float]] = []
                for k in range(n_pts):
                    t = k / max(1, n_pts - 1)
                    w = t * t * (3.0 - 2.0 * t)
                    blended = (
                        s_ax[0] * (1.0 - w) + e_ax[0] * w,
                        s_ax[1] * (1.0 - w) + e_ax[1] * w,
                        s_ax[2] * (1.0 - w) + e_ax[2] * w,
                    )
                    spread_dirs.append(_v_norm(blended) if _v_dot(blended, blended) > 1e-6 else s_ax)
            else:
                spread_dirs = [side for (_t, side, _u) in frames]

            for w_i, w_col in enumerate(GROVE_4PIN_COLORS):
                off = (w_i - 1.5) * pitch_mm
                w_pts = [
                    (
                        round(pt[0] + sdir[0] * off, 2),
                        round(pt[1] + sdir[1] * off, 2),
                        round(pt[2] + sdir[2] * off, 2),
                    )
                    for pt, sdir in zip(center_pts, spread_dirs)
                ]
                length = sum(
                    math.sqrt(sum((w_pts[k + 1][j] - w_pts[k][j]) ** 2 for j in range(3)))
                    for k in range(len(w_pts) - 1)
                )
                wires_out.append({
                    "id": f"wire-{n_idx}-{w_i}",
                    "net": net_key,
                    "from_module": m1,
                    "to_module": m2,
                    "kind": kind,
                    "label": f"{label} [Pin {w_i + 1}]",
                    "color": w_col,
                    "cable_type": "grove_4pin",
                    "radius_mm": 0.56,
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
                "net": net_key,
                "from_module": m1,
                "to_module": m2,
                "kind": kind,
                "label": label,
                "color": base_color,
                "cable_type": cable_type,
                "radius_mm": 0.65 if kind in ("5v", "3v3", "gnd") else 0.50,
                "points_mm": w_pts,
                "length_mm": round(length, 1),
            })

    # Synthesize single-source peripheral wiring cards, legend & 5V load notice
    has_grove = any(w.get("cable_type") == "grove_4pin" for w in wires_out)
    has_5v_load = any(w.get("kind") == "5v" for w in wires_out)
    cards_out: list[dict[str, Any]] = []
    for mod in modules_out:
        if mod["role"] == "mcu":
            continue
        mid = mod["id"]
        recs = mod_net_records.get(mid, [])
        is_mod_grove = any(r["cable_type"] == "grove_4pin" for r in recs)
        port_label = mod["port_label"]
        if not port_label and recs:
            pins_seen: list[str] = []
            for r in recs:
                mcu_pin = r["p1"] if r["m1"] == mcu_id else (r["p2"] if r["m2"] == mcu_id else r["p1"])
                pretty = mcu_pin_labels.get(mcu_pin.lower(), mcu_pin.upper())
                short_pin = pretty.split("·")[0].strip()
                if short_pin and short_pin not in pins_seen:
                    pins_seen.append(short_pin)
            port_label = " · ".join(pins_seen[:4])
        voltage = mod["voltage"]
        if not voltage:
            if any(r["kind"] == "5v" for r in recs):
                voltage = "5V"
            elif is_mod_grove:
                voltage = "3.3V / 5V"
            else:
                voltage = "3.3V"
        if "5v" in voltage.lower():
            has_5v_load = True
        if is_mod_grove:
            w_colors = list(GROVE_4PIN_COLORS)
        else:
            w_colors = []
            for r in recs:
                if r["color"] not in w_colors:
                    w_colors.append(r["color"])
        cards_out.append({
            "id": mid,
            "name": mod["name"],
            "subtitle": mod["subtitle"],
            "sku": mod["sku"],
            "voltage": voltage,
            "port_label": port_label or "—",
            "cable_mode": "grove_4pin" if is_mod_grove else "single",
            "wire_colors": w_colors,
            "nets": [r["net"] for r in recs],
        })
        if not mod["port_label"]:
            mod["port_label"] = port_label

    if has_grove:
        wire_legend = [
            {"color": "#18181B", "label": "黑 GND"},
            {"color": "#DC2626", "label": "红 VCC"},
            {"color": "#F1F5F9", "label": "白 SDA/NC"},
            {"color": "#EAB308", "label": "黄 SCL/SIG"},
        ]
    else:
        kind_names = {
            "5v": "5V 供电",
            "3v3": "3.3V 供电",
            "gnd": "GND 共地",
            "i2c": "I2C 总线",
            "i2s": "I2S 音频",
            "pwm": "PWM 控制",
            "uart": "UART 串口",
            "spi": "SPI 总线",
            "gpio": "GPIO 信号",
        }
        seen_leg: set[tuple[str, str]] = set()
        wire_legend = []
        for w in wires_out:
            k = str(w.get("kind", "gpio"))
            col = str(w.get("color", "#3F3F46"))
            lbl = kind_names.get(k, k.upper())
            if (col, lbl) not in seen_leg:
                seen_leg.add((col, lbl))
                wire_legend.append({"color": col, "label": lbl})

    power_warning = str(manifest.get("power_warning") or "").strip()
    if not power_warning and has_5v_load:
        power_warning = "含 5V 负载模块（灯条/舵机/继电器），请确认 5V 供电稳定与就近去耦"

    mod_overlaps = find_module_overlaps(module_aabbs)
    return {
        "schema_version": "1.1",
        "title": manifest.get("title", "3D 物理接线图"),
        "is_grove": has_grove,
        "power_warning": power_warning,
        "wire_legend": wire_legend,
        "modules": modules_out,
        "cards": cards_out,
        "wires": wires_out,
        "qa": {
            "collision_count": len(unresolved_collisions),
            "collisions": unresolved_collisions,
            "avoidance_reroutes": avoidance_reroutes,
            "module_overlap_count": len(mod_overlaps),
            "module_overlaps": mod_overlaps,
            "min_bend_radius_mm": round(min_bend_mm, 2) if wires_out else 999.0,
        },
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
