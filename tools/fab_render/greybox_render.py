#!/usr/bin/env python3
"""Pure-Python Greybox/Clay 3/4 Renderer & Deterministic 1:1 Ortho 3-View Exporter.

Zero external 3D engine or headless-browser dependency (NumPy + Pillow only).
Designed for Stage 1 Massing-First concept validation in ai-digital-fabrication:
  - Renders clean industrial-design 3/4 clay/greybox views from binary/ASCII STLs
    (usable directly in `clay_fallback` mode or as exact structural reference for
    `guided_i2i` photoreal rendering).
  - Deterministically exports a uniform-scale 1:1 parallel orthographic 3-view sheet
    (`FRONT | SIDE | TOP`) with mm bounding-box / Z-band annotations—eliminating
    AI-generated orthographic proportion drift (LSN-0030).
  - Emits machine-readable geometry metrics JSON to seed Stage 1B `constraints.yaml`.

Usage:
  python3 tools/fab_render/greybox_render.py \
      --stl-dir projects/<slug>/design/massing/option-a \
      --out-clay projects/<slug>/design/assets/option-a-clay.png \
      --out-ortho projects/<slug>/design/concept-ortho-3view.png \
      --out-metrics projects/<slug>/design/massing/option-a-metrics.json
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont


# ---------------------------------------------------------------------------
# STL Loader (Binary + ASCII)
# ---------------------------------------------------------------------------

def load_stl(path: Path) -> np.ndarray:
    """Load triangles from a binary or ASCII STL file. Returns shape (N, 3, 3) float32."""
    raw = path.read_bytes()
    if len(raw) >= 84:
        tri_count = struct.unpack("<I", raw[80:84])[0]
        expected_len = 84 + tri_count * 50
        if expected_len == len(raw) and tri_count > 0:
            dt = np.dtype([
                ("normal", "<f4", (3,)),
                ("v0", "<f4", (3,)),
                ("v1", "<f4", (3,)),
                ("v2", "<f4", (3,)),
                ("attr", "<u2"),
            ])
            arr = np.frombuffer(raw[84:], dtype=dt, count=tri_count)
            tris = np.stack([arr["v0"], arr["v1"], arr["v2"]], axis=1).astype(np.float32)
            return tris

    # Fallback: ASCII STL
    verts: List[List[float]] = []
    text = raw.decode("utf-8", errors="ignore")
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("vertex "):
            parts = s.split()
            if len(parts) >= 4:
                verts.append([float(parts[1]), float(parts[2]), float(parts[3])])
    if len(verts) < 3:
        raise ValueError(f"STL file contains no valid triangles: {path}")
    n_tris = len(verts) // 3
    return np.asarray(verts[: n_tris * 3], dtype=np.float32).reshape(n_tris, 3, 3)


def part_clay_color(name: str, palette: str = "clay") -> Tuple[float, float, float]:
    """Assign subtle industrial-design clay material tone by part filename."""
    low = name.lower()
    if palette == "neutral":
        return (0.82, 0.81, 0.79)

    if any(k in low for k in ("diffuser", "shade", "lens", "lamp", "light", "glow", "window")):
        return (0.94, 0.92, 0.88)  # frosted warm-white diffuser clay
    if any(k in low for k in ("knob", "dial", "brass", "ring", "accent", "button", "switch")):
        return (0.76, 0.72, 0.66)  # warm matte accent clay
    if any(k in low for k in ("top", "cap", "cover", "lid", "bezel")):
        return (0.88, 0.87, 0.84)  # light cap clay
    if any(k in low for k in ("base", "foot", "chassis", "body", "housing", "shell", "case")):
        return (0.73, 0.72, 0.70)  # medium studio greybox clay
    if any(k in low for k in ("baffle", "inner", "bracket", "mount", "pcb", "core")):
        return (0.64, 0.64, 0.63)  # darker internal structural clay
    return (0.81, 0.80, 0.78)


# ---------------------------------------------------------------------------
# Fast Vectorized NumPy Z-Buffer Rasterizer
# ---------------------------------------------------------------------------

def _camera_basis(azim_deg: float, elev_deg: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return camera right, up, and forward (camera-to-target) unit vectors."""
    az = math.radians(azim_deg)
    el = math.radians(elev_deg)
    cam_dir = np.array([
        math.cos(el) * math.cos(az),
        math.cos(el) * math.sin(az),
        math.sin(el),
    ], dtype=np.float32)
    forward = -cam_dir / (np.linalg.norm(cam_dir) + 1e-9)
    world_up = np.array([0.0, 0.0, 1.0], dtype=np.float32)
    if abs(float(np.dot(forward, world_up))) > 0.995:
        world_up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    right = np.cross(forward, world_up)
    right /= np.linalg.norm(right) + 1e-9
    up = np.cross(right, forward)
    up /= np.linalg.norm(up) + 1e-9
    return right, up, forward


def _compute_shading(
    normals: np.ndarray,
    base_colors: np.ndarray,
    view_dir: np.ndarray,
    mode: str = "clay",
) -> np.ndarray:
    """Compute clean 3-point industrial-design studio shading per triangle."""
    key_dir = np.array([0.52, -0.48, 0.70], dtype=np.float32)
    key_dir /= np.linalg.norm(key_dir)
    fill_dir = np.array([-0.65, -0.25, 0.42], dtype=np.float32)
    fill_dir /= np.linalg.norm(fill_dir)
    rim_dir = np.array([-0.25, 0.85, 0.45], dtype=np.float32)
    rim_dir /= np.linalg.norm(rim_dir)

    # Double-sided normals so thin shells never render black
    ndotv = np.sum(normals * view_dir[None, :], axis=1, keepdims=True)
    n = np.where(ndotv < 0.0, -normals, normals)

    key = np.clip(np.sum(n * key_dir[None, :], axis=1, keepdims=True), 0.0, 1.0)
    fill = np.clip(np.sum(n * fill_dir[None, :], axis=1, keepdims=True), 0.0, 1.0)
    rim = np.clip(np.sum(n * rim_dir[None, :], axis=1, keepdims=True), 0.0, 1.0)
    hemi = 0.5 + 0.5 * np.clip(n[:, 2:3], -1.0, 1.0)

    if mode == "ortho":
        intensity = 0.44 + 0.38 * key + 0.14 * fill + 0.08 * hemi
        rgb = base_colors * intensity
    else:
        # Warm key + cool sky fill + crisp Fresnel rim for ID clay readability
        vdotn = np.clip(np.abs(ndotv), 0.0, 1.0)
        fresnel = np.power(1.0 - vdotn, 2.4) * 0.14
        key_tint = np.array([[1.02, 0.99, 0.95]], dtype=np.float32)
        fill_tint = np.array([[0.93, 0.96, 1.02]], dtype=np.float32)
        light = (
            0.24 * hemi
            + 0.58 * key * key_tint
            + 0.20 * fill * fill_tint
            + 0.12 * rim
            + fresnel
        )
        rgb = base_colors * light

    return np.clip(rgb, 0.0, 1.0)


def _rasterize_triangles(
    pts_2d: np.ndarray,
    depths: np.ndarray,
    colors: np.ndarray,
    width: int,
    height: int,
    bg_rgb: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    """Scanline-bbox vectorized barycentric Z-buffer rasterizer.

    Returns:
      img: (H, W, 3) float32 in [0, 1]
      mask: (H, W) bool where geometry was drawn
    """
    img = bg_rgb.copy()
    zbuf = np.full((height, width), np.inf, dtype=np.float32)
    mask = np.zeros((height, width), dtype=bool)

    # Sort coarse front-to-back? Not required with Z-buffer, just iterate triangles.
    x0 = pts_2d[:, 0, 0]
    y0 = pts_2d[:, 0, 1]
    x1 = pts_2d[:, 1, 0]
    y1 = pts_2d[:, 1, 1]
    x2 = pts_2d[:, 2, 0]
    y2 = pts_2d[:, 2, 1]

    z0 = depths[:, 0]
    z1 = depths[:, 1]
    z2 = depths[:, 2]

    denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
    valid = np.abs(denom) > 1e-6

    min_x = np.clip(np.floor(np.minimum(np.minimum(x0, x1), x2)).astype(np.int32), 0, width - 1)
    max_x = np.clip(np.ceil(np.maximum(np.maximum(x0, x1), x2)).astype(np.int32), 0, width - 1)
    min_y = np.clip(np.floor(np.minimum(np.minimum(y0, y1), y2)).astype(np.int32), 0, height - 1)
    max_y = np.clip(np.ceil(np.maximum(np.maximum(y0, y1), y2)).astype(np.int32), 0, height - 1)

    indices = np.nonzero(valid & (max_x >= min_x) & (max_y >= min_y))[0]
    for i in indices:
        xa, xb = int(min_x[i]), int(max_x[i])
        ya, yb = int(min_y[i]), int(max_y[i])
        xs = np.arange(xa, xb + 1, dtype=np.float32) + 0.5
        ys = np.arange(ya, yb + 1, dtype=np.float32) + 0.5
        gx, gy = np.meshgrid(xs, ys)

        inv_d = 1.0 / denom[i]
        w0 = ((y1[i] - y2[i]) * (gx - x2[i]) + (x2[i] - x1[i]) * (gy - y2[i])) * inv_d
        w1 = ((y2[i] - y0[i]) * (gx - x2[i]) + (x0[i] - x2[i]) * (gy - y2[i])) * inv_d
        w2 = 1.0 - w0 - w1

        inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
        if not np.any(inside):
            continue

        z_interp = w0 * z0[i] + w1 * z1[i] + w2 * z2[i]
        sub_z = zbuf[ya : yb + 1, xa : xb + 1]
        closer = inside & (z_interp < sub_z)
        if not np.any(closer):
            continue

        sub_z[closer] = z_interp[closer]
        img[ya : yb + 1, xa : xb + 1][closer] = colors[i]
        mask[ya : yb + 1, xa : xb + 1][closer] = True

    return img, mask


def _studio_background(width: int, height: int) -> np.ndarray:
    """Clean neutral industrial-design cyclorama gradient background."""
    yy = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    xx = np.linspace(-1.0, 1.0, width, dtype=np.float32)[None, :]
    # Subtle warm studio top-to-bottom sweep + soft vignette
    top = np.array([0.935, 0.930, 0.920], dtype=np.float32)
    mid = np.array([0.960, 0.957, 0.950], dtype=np.float32)
    bot = np.array([0.895, 0.890, 0.878], dtype=np.float32)

    horizon = 0.66
    t_top = np.clip(yy / horizon, 0.0, 1.0)
    t_bot = np.clip((yy - horizon) / (1.0 - horizon), 0.0, 1.0)
    bg = np.where(
        yy[:, :, None] <= horizon,
        top * (1.0 - t_top[:, :, None]) + mid * t_top[:, :, None],
        mid * (1.0 - t_bot[:, :, None]) + bot * t_bot[:, :, None],
    )
    vignette = 1.0 - 0.045 * (xx ** 2 + (yy - 0.5) ** 2)
    return np.clip(bg * vignette[:, :, None], 0.0, 1.0).astype(np.float32)


def _add_soft_ground_shadow(
    bg: np.ndarray,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
) -> np.ndarray:
    """Blend a soft contact + ambient shadow ellipse beneath the model."""
    h, w, _ = bg.shape
    shadow_layer = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(shadow_layer)
    # Outer soft ambient shadow
    draw.ellipse([cx - rx * 1.18, cy - ry * 1.15, cx + rx * 1.18, cy + ry * 1.15], fill=46)
    # Tighter contact shadow
    draw.ellipse([cx - rx * 0.86, cy - ry * 0.82, cx + rx * 0.86, cy + ry * 0.82], fill=92)
    blur_r = max(4, int(min(w, h) * 0.022))
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=blur_r))
    s = (np.asarray(shadow_layer, dtype=np.float32) / 255.0)[:, :, None]
    return np.clip(bg * (1.0 - 0.36 * s), 0.0, 1.0)


def _project_perspective(
    tris: np.ndarray,
    center: np.ndarray,
    azim_deg: float,
    elev_deg: float,
    width: int,
    height: int,
    fov_deg: float = 34.0,
    fill_ratio: float = 0.70,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, Tuple[float, float, float, float]]:
    """Project triangles with a 65mm-like low-distortion studio perspective lens."""
    right, up, forward = _camera_basis(azim_deg, elev_deg)
    rel = tris - center[None, None, :]
    x_cam = np.sum(rel * right[None, None, :], axis=2)
    y_cam = np.sum(rel * up[None, None, :], axis=2)
    z_cam = np.sum(rel * forward[None, None, :], axis=2)

    radius = float(np.max(np.linalg.norm(rel.reshape(-1, 3), axis=1)))
    fov_rad = math.radians(fov_deg)
    cam_dist = max(radius * 2.8, radius / math.tan(fov_rad / 2.0) * 1.25)

    depth = cam_dist + z_cam
    focal = 1.0 / math.tan(fov_rad / 2.0)
    px_raw = (x_cam / np.maximum(depth, 1e-3)) * focal
    py_raw = (y_cam / np.maximum(depth, 1e-3)) * focal

    span_x = float(px_raw.max() - px_raw.min())
    span_y = float(py_raw.max() - py_raw.min())
    scale = min((width * fill_ratio) / max(span_x, 1e-6), (height * fill_ratio) / max(span_y, 1e-6))

    mid_x = 0.5 * (float(px_raw.max()) + float(px_raw.min()))
    mid_y = 0.5 * (float(py_raw.max()) + float(py_raw.min()))

    u = (px_raw - mid_x) * scale + width * 0.5
    v = -(py_raw - mid_y) * scale + height * 0.49  # slight upward lift for desk ground plane

    pts_2d = np.stack([u, v], axis=2)
    shadow_cx = float(0.5 * (u.min() + u.max()))
    shadow_cy = float(v.max()) - max(3.0, (float(v.max() - v.min()) * 0.04))
    shadow_rx = float(0.46 * (u.max() - u.min()))
    shadow_ry = max(8.0, shadow_rx * 0.24)

    view_dir = -forward
    return pts_2d, depth, view_dir, (shadow_cx, shadow_cy, shadow_rx, shadow_ry)


def _project_ortho(
    tris: np.ndarray,
    center: np.ndarray,
    azim_deg: float,
    elev_deg: float,
    px_per_mm: float,
    panel_w: int,
    panel_h: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Strict 1:1 parallel orthographic projection at fixed px_per_mm."""
    right, up, forward = _camera_basis(azim_deg, elev_deg)
    rel = tris - center[None, None, :]
    x_cam = np.sum(rel * right[None, None, :], axis=2)
    y_cam = np.sum(rel * up[None, None, :], axis=2)
    z_cam = np.sum(rel * forward[None, None, :], axis=2)

    u = x_cam * px_per_mm + panel_w * 0.5
    v = -y_cam * px_per_mm + panel_h * 0.5
    pts_2d = np.stack([u, v], axis=2)
    depths = z_cam - float(z_cam.min()) + 1.0
    view_dir = -forward
    return pts_2d, depths, view_dir


# ---------------------------------------------------------------------------
# Public High-Level Assembly Pipeline
# ---------------------------------------------------------------------------

def load_assembly(
    stl_paths: Sequence[Path],
    palette: str = "clay",
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, Dict[str, object]]:
    """Load all STL parts, compute normals, colors, and exact bounding-box metrics."""
    all_tris: List[np.ndarray] = []
    all_colors: List[np.ndarray] = []
    parts_meta: List[Dict[str, object]] = []

    for p in stl_paths:
        tris = load_stl(p)
        verts = tris.reshape(-1, 3)
        vmin = verts.min(axis=0)
        vmax = verts.max(axis=0)
        cx = 0.5 * float(vmin[0] + vmax[0])
        cy = 0.5 * float(vmin[1] + vmax[1])
        r_max = float(np.max(np.hypot(verts[:, 0] - cx, verts[:, 1] - cy)))

        color = np.asarray(part_clay_color(p.stem, palette=palette), dtype=np.float32)
        all_tris.append(tris)
        all_colors.append(np.repeat(color[None, :], len(tris), axis=0))
        parts_meta.append({
            "name": p.stem,
            "file": p.name,
            "triangles": int(len(tris)),
            "x_mm": [round(float(vmin[0]), 2), round(float(vmax[0]), 2)],
            "y_mm": [round(float(vmin[1]), 2), round(float(vmax[1]), 2)],
            "z_mm": [round(float(vmin[2]), 2), round(float(vmax[2]), 2)],
            "height_mm": round(float(vmax[2] - vmin[2]), 2),
            "outer_r_mm": round(r_max, 2),
            "outer_d_mm": round(2.0 * r_max, 2),
        })

    tris_cat = np.concatenate(all_tris, axis=0)
    colors_cat = np.concatenate(all_colors, axis=0)

    e1 = tris_cat[:, 1, :] - tris_cat[:, 0, :]
    e2 = tris_cat[:, 2, :] - tris_cat[:, 0, :]
    normals = np.cross(e1, e2)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = normals / np.maximum(norms, 1e-9)

    verts_all = tris_cat.reshape(-1, 3)
    gmin = verts_all.min(axis=0)
    gmax = verts_all.max(axis=0)
    w_mm = float(gmax[0] - gmin[0])
    d_mm = float(gmax[1] - gmin[1])
    h_mm = float(gmax[2] - gmin[2])
    outer_d = max(w_mm, d_mm)
    h_over_d = round(h_mm / outer_d, 4) if outer_d > 0 else 0.0

    metrics: Dict[str, object] = {
        "schema_version": "1.0",
        "part_count": len(parts_meta),
        "total_triangles": int(len(tris_cat)),
        "bbox_mm": {
            "x_min": round(float(gmin[0]), 2),
            "x_max": round(float(gmax[0]), 2),
            "y_min": round(float(gmin[1]), 2),
            "y_max": round(float(gmax[1]), 2),
            "z_min": round(float(gmin[2]), 2),
            "z_max": round(float(gmax[2]), 2),
            "width_mm": round(w_mm, 2),
            "depth_mm": round(d_mm, 2),
            "height_mm": round(h_mm, 2),
        },
        "outer_d_mm": round(outer_d, 2),
        "h_over_d": h_over_d,
        "parts": sorted(parts_meta, key=lambda x: x["z_mm"][0]),
    }
    return tris_cat, normals, colors_cat, metrics


def render_clay_3quarter(
    tris: np.ndarray,
    normals: np.ndarray,
    base_colors: np.ndarray,
    out_path: Path,
    width: int = 1200,
    height: int = 900,
    azim_deg: float = -42.0,
    elev_deg: float = 20.0,
) -> Path:
    """Render a clean borderless 3/4 industrial-design clay view (2x SSAA)."""
    ss = 2
    rw, rh = width * ss, height * ss
    verts = tris.reshape(-1, 3)
    center = 0.5 * (verts.min(axis=0) + verts.max(axis=0))

    bg = _studio_background(rw, rh)
    pts_2d, depths, view_dir, shadow_box = _project_perspective(
        tris, center, azim_deg, elev_deg, rw, rh, fov_deg=34.0, fill_ratio=0.72
    )
    bg = _add_soft_ground_shadow(bg, *shadow_box)
    shaded = _compute_shading(normals, base_colors, view_dir, mode="clay")
    img_arr, _ = _rasterize_triangles(pts_2d, depths, shaded, rw, rh, bg)

    img_u8 = (np.clip(img_arr, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    pil_img = Image.fromarray(img_u8, mode="RGB").resize((width, height), Image.Resampling.LANCZOS)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pil_img.save(out_path)
    return out_path


def render_ortho_3view(
    tris: np.ndarray,
    normals: np.ndarray,
    base_colors: np.ndarray,
    metrics: Dict[str, object],
    out_path: Path,
    panel_size: int = 720,
) -> Path:
    """Export a deterministic uniform-scale 1:1 parallel orthographic 3-view sheet."""
    verts = tris.reshape(-1, 3)
    gmin = verts.min(axis=0)
    gmax = verts.max(axis=0)
    center = 0.5 * (gmin + gmax)
    max_span = float(np.max(gmax - gmin))
    px_per_mm = (panel_size * 0.72) / max(max_span, 1e-3)

    views = [
        ("FRONT (Y-)", -90.0, 0.0),
        ("SIDE (X+)", 0.0, 0.0),
        ("TOP (Z+)", -90.0, 89.9),
    ]

    header_h = 72
    footer_h = 56
    total_w = panel_size * 3
    total_h = header_h + panel_size + footer_h
    canvas = Image.new("RGB", (total_w, total_h), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)

    try:
        font_lg = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 22)
        font_sm = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 16)
    except Exception:
        font_lg = ImageFont.load_default()
        font_sm = ImageFont.load_default()

    white_bg = np.ones((panel_size, panel_size, 3), dtype=np.float32)

    for idx, (label, az, el) in enumerate(views):
        pts_2d, depths, view_dir = _project_ortho(
            tris, center, az, el, px_per_mm, panel_size, panel_size
        )
        shaded = _compute_shading(normals, base_colors, view_dir, mode="ortho")
        arr, mask = _rasterize_triangles(pts_2d, depths, shaded, panel_size, panel_size, white_bg)

        # Crisp 1px silhouette outline for clear engineering readability
        mask_u8 = (mask.astype(np.uint8) * 255)
        edge = Image.fromarray(mask_u8, mode="L").filter(ImageFilter.FIND_EDGES)
        edge_mask = np.asarray(edge) > 64
        arr[edge_mask] = arr[edge_mask] * 0.45

        panel_img = Image.fromarray((np.clip(arr, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8), mode="RGB")
        x_off = idx * panel_size
        canvas.paste(panel_img, (x_off, header_h))

        # Divider & label
        if idx > 0:
            draw.line([(x_off, header_h), (x_off, header_h + panel_size)], fill=(228, 228, 232), width=2)
        draw.text((x_off + 24, 24), label, fill=(28, 30, 36), font=font_lg)

    bbox = metrics["bbox_mm"]
    summary = (
        f"1:1 PARALLEL ORTHOGRAPHIC  |  "
        f"W {bbox['width_mm']} mm  ×  D {bbox['depth_mm']} mm  ×  H {bbox['height_mm']} mm  |  "
        f"H/D = {metrics['h_over_d']}  |  "
        f"Scale = {px_per_mm:.2f} px/mm  |  Parts: {metrics['part_count']}"
    )
    draw.line([(0, header_h + panel_size), (total_w, header_h + panel_size)], fill=(228, 228, 232), width=2)
    draw.text((24, header_h + panel_size + 18), summary, fill=(68, 72, 82), font=font_sm)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    save_png_filter0(canvas, out_path)
    return out_path


def save_png_filter0(img: "Image.Image", out_path: Path) -> None:
    """Write an RGB PNG whose scanlines all use filter type 0 (None)."""
    import zlib

    rgb = img.convert("RGB")
    w, h = rgb.size
    data = rgb.tobytes()
    stride = w * 3
    rows = bytearray()
    for y in range(h):
        rows.append(0)
        rows.extend(data[y * stride : (y + 1) * stride])

    def _chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + _chunk(b"IEND", b"")
    out_path.write_bytes(png)


def collect_stl_files(stl_dir: Optional[str], stls: Optional[List[str]]) -> List[Path]:
    paths: List[Path] = []
    if stl_dir:
        d = Path(stl_dir)
        if not d.is_dir():
            raise FileNotFoundError(f"STL directory not found: {d}")
        paths.extend(sorted(d.glob("*.stl")))
        paths.extend(sorted(d.glob("*.STL")))
    if stls:
        for s in stls:
            p = Path(s)
            if not p.is_file():
                raise FileNotFoundError(f"STL file not found: {p}")
            paths.append(p)
    # Deduplicate preserving order
    seen = set()
    unique: List[Path] = []
    for p in paths:
        rp = p.resolve()
        if rp not in seen:
            seen.add(rp)
            unique.append(p)
    if not unique:
        raise ValueError("No STL files found. Provide --stl-dir or --stl.")
    return unique


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Render 3/4 studio clay view & exact 1:1 parallel ortho 3-view from STL assembly."
    )
    parser.add_argument("--stl-dir", help="Directory containing assembly STL files")
    parser.add_argument("--stl", action="append", help="Individual STL file (repeatable)")
    parser.add_argument("--out-clay", help="Output PNG path for 3/4 studio clay render")
    parser.add_argument("--out-ortho", help="Output PNG path for 1:1 parallel ortho 3-view sheet")
    parser.add_argument("--out-metrics", help="Output JSON path for geometry bbox & Z-band metrics")
    parser.add_argument("--width", type=int, default=1200, help="Clay render width (default: 1200)")
    parser.add_argument("--height", type=int, default=900, help="Clay render height (default: 900)")
    parser.add_argument("--azim", type=float, default=-42.0, help="3/4 camera azimuth deg (default: -42)")
    parser.add_argument("--elev", type=float, default=20.0, help="3/4 camera elevation deg (default: 20)")
    parser.add_argument("--palette", choices=["clay", "neutral"], default="clay")
    args = parser.parse_args(argv)

    if not any([args.out_clay, args.out_ortho, args.out_metrics]):
        parser.error("Specify at least one of --out-clay, --out-ortho, or --out-metrics.")

    stl_paths = collect_stl_files(args.stl_dir, args.stl)
    tris, normals, colors, metrics = load_assembly(stl_paths, palette=args.palette)

    outputs: Dict[str, str] = {}
    if args.out_clay:
        p = render_clay_3quarter(
            tris, normals, colors, Path(args.out_clay),
            width=args.width, height=args.height,
            azim_deg=args.azim, elev_deg=args.elev,
        )
        outputs["clay"] = str(p)
    if args.out_ortho:
        p = render_ortho_3view(tris, normals, colors, metrics, Path(args.out_ortho))
        outputs["ortho"] = str(p)
    if args.out_metrics:
        mp = Path(args.out_metrics)
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        outputs["metrics"] = str(mp)

    print(json.dumps({"ok": True, "outputs": outputs, "bbox_mm": metrics["bbox_mm"], "h_over_d": metrics["h_over_d"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
