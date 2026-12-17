#!/usr/bin/env python3
"""Single-Model COTS 3D Asset Normalizer for ai-digital-fabrication (MIT License).

Converts a raw CAD/mesh file (`.step`, `.stp`, `.igs`, `.iges`, `.stl`, `.glb`, or `.zip`)
into the standardized ai-df 3D COTS asset triplet:
  1. `<slug>.glb`           — glTF 2.0 Y-Up bottom-centered mm, AP214 RGB preserved, <= 8 PBR materials
  2. `<slug>.envelope.stl`  — Binary STL in ai-df Z-Up engineering frame (Z_min=0, X/Y centered)
  3. `<slug>.meta.json`     — Dimensions, compliance audit, material palette, and port anchor metadata
  4. Optional 3/4 isometric preview PNG (pure NumPy z-buffer, zero GPU required)

Usage:
  python3 tools/fab_models/convert_model.py \\
    --input path/to/xiao-esp32s3.step \\
    --out-dir catalog/models/seeed/xiao-esp32s3 \\
    --slug xiao-esp32s3 \\
    --auto-flat \\
    --preview /tmp/xiao-esp32s3.png
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import struct
import sys
import tempfile
import zipfile
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import trimesh

CAD_PRIORITY = [".step", ".stp", ".igs", ".iges", ".stl", ".glb", ".obj"]
SKU_RE = re.compile(r"\b(1\d{8}|3\d{8})\b")


def extract_primary_cad_from_zip(zip_path: Path, extract_dir: Path) -> tuple[Path, list[str], str]:
    """Extract the highest-priority CAD file from a zip archive.

    Returns `(cad_path, all_member_names, detected_sku)`.
    """
    with zipfile.ZipFile(zip_path, "r") as zf:
        members = [
            n for n in zf.namelist()
            if not n.startswith("__MACOSX") and not n.endswith("/") and "/." not in n
        ]
        detected_sku = ""
        for m in members:
            hit = SKU_RE.search(m)
            if hit:
                detected_sku = hit.group(1)
                break

        candidates: list[tuple[int, int, str]] = []
        for m in members:
            ext = Path(m).suffix.lower()
            if ext in CAD_PRIORITY:
                prio = CAD_PRIORITY.index(ext)
                info = zf.getinfo(m)
                candidates.append((prio, -info.file_size, m))

        if not candidates:
            raise RuntimeError(f"No supported CAD/mesh file found inside {zip_path.name}")

        candidates.sort()
        chosen = candidates[0][2]
        out_file = extract_dir / Path(chosen).name
        out_file.write_bytes(zf.read(chosen))
        return out_file, members, detected_sku


def tessellate_to_raw_glb(cad_path: Path, raw_glb_path: Path, tol_linear: float, tol_angular: float) -> str:
    """Convert STEP/IGES via cascadio or pass STL/GLB/OBJ through trimesh into a raw GLB.

    Returns canonical source format string (`step`, `iges`, `stl`, `glb`, `obj`).
    """
    ext = cad_path.suffix.lower()
    if ext in (".step", ".stp"):
        import cascadio
        cascadio.step_to_glb(
            str(cad_path),
            str(raw_glb_path),
            tol_linear=float(tol_linear),
            tol_angular=float(tol_angular),
            tol_relative=False,
            merge_primitives=True,
            use_parallel=True,
        )
        return "step"
    if ext in (".igs", ".iges"):
        import cascadio
        glb_bytes = cascadio.load(
            cad_path.read_bytes(),
            file_type="iges",
            tol_linear=float(tol_linear),
            tol_angular=float(tol_angular),
            tol_relative=False,
            merge_primitives=True,
            use_parallel=True,
        )
        if not glb_bytes:
            raise RuntimeError(f"cascadio returned empty GLB bytes for IGES: {cad_path}")
        raw_glb_path.write_bytes(glb_bytes)
        return "iges"

    loaded = trimesh.load(str(cad_path), force="scene")
    if isinstance(loaded, trimesh.Trimesh):
        loaded = trimesh.Scene({"part_0": loaded})
    raw_glb_path.write_bytes(loaded.export(file_type="glb"))
    return ext.lstrip(".")


def extract_rgba(mesh: trimesh.Trimesh) -> tuple[int, int, int, int]:
    """Extract representative RGBA (0..255) from a trimesh visual/material."""
    vis = getattr(mesh, "visual", None)
    if vis is not None:
        mat = getattr(vis, "material", None)
        if mat is not None:
            bcf = getattr(mat, "baseColorFactor", None)
            if bcf is not None and len(bcf) >= 3:
                arr = np.array(bcf, dtype=float)
                if arr.max() <= 1.0:
                    arr = arr * 255.0
                r, g, b = int(round(arr[0])), int(round(arr[1])), int(round(arr[2]))
                a = int(round(arr[3])) if len(arr) >= 4 else 255
                return (
                    max(0, min(255, r)),
                    max(0, min(255, g)),
                    max(0, min(255, b)),
                    max(0, min(255, a)),
                )
            mc = getattr(mat, "main_color", None)
            if mc is not None and len(mc) >= 3:
                return tuple(int(x) for x in mc[:4])  # type: ignore[return-value]
        if hasattr(vis, "face_colors") and vis.face_colors is not None and len(vis.face_colors) > 0:
            med = np.median(vis.face_colors, axis=0)
            return tuple(int(round(x)) for x in med[:4])  # type: ignore[return-value]
        if hasattr(vis, "vertex_colors") and vis.vertex_colors is not None and len(vis.vertex_colors) > 0:
            med = np.median(vis.vertex_colors, axis=0)
            return tuple(int(round(x)) for x in med[:4])  # type: ignore[return-value]
    return (71, 85, 105, 255)


def make_pbr_material(name: str, rgba: tuple[int, int, int, int]) -> trimesh.visual.material.PBRMaterial:
    r, g, b, a = rgba
    rf, gf, bf, af = r / 255.0, g / 255.0, b / 255.0, a / 255.0
    is_silver = rf > 0.58 and gf > 0.58 and bf > 0.58 and (max(rf, gf, bf) - min(rf, gf, bf)) < 0.14
    is_gold = rf > 0.62 and gf > 0.42 and bf < 0.28
    metallic = 0.78 if (is_silver or is_gold) else 0.08
    roughness = 0.28 if (is_silver or is_gold) else 0.52
    return trimesh.visual.material.PBRMaterial(
        name=name,
        baseColorFactor=[rf, gf, bf, af],
        metallicFactor=metallic,
        roughnessFactor=roughness,
    )


def optimize_scene_and_export(
    raw_glb: Path,
    out_glb: Path,
    max_materials: int,
    rx_deg: float,
    ry_deg: float,
    rz_deg: float,
    auto_flat: bool,
    merge_digits: int = 2,
    extra_scale: float = 1.0,
) -> tuple[trimesh.Scene, dict[str, Any]]:
    """Normalize units (mm), orient bottom-centered Y-Up, quantize materials, and export GLB."""
    loaded = trimesh.load(str(raw_glb), force="scene")
    scene_in = trimesh.Scene({"part_0": loaded}) if isinstance(loaded, trimesh.Trimesh) else loaded

    world_meshes: list[trimesh.Trimesh] = []
    for node_name in scene_in.graph.nodes_geometry:
        matrix, geom_name = scene_in.graph[node_name]
        geom = scene_in.geometry[geom_name]
        if not isinstance(geom, trimesh.Trimesh) or len(geom.faces) == 0:
            continue
        m = geom.copy()
        m.apply_transform(matrix)
        world_meshes.append(m)

    if not world_meshes:
        raise RuntimeError("No valid triangle meshes found in raw geometry")

    raw_tris = sum(len(m.faces) for m in world_meshes)
    all_min = np.min([m.bounds[0] for m in world_meshes], axis=0)
    all_max = np.max([m.bounds[1] for m in world_meshes], axis=0)
    extents = all_max - all_min
    max_dim = float(np.max(extents))

    # OpenCASCADE/glTF exports meters when < 1.0; convert to mm (plus optional manual scale override)
    unit_scale = (1000.0 if (0.0 < max_dim < 1.0) else 1.0) * float(extra_scale)

    xf = np.eye(4)
    if abs(unit_scale - 1.0) > 1e-9:
        xf = trimesh.transformations.scale_matrix(unit_scale) @ xf

    auto_flat_rot = ""
    if auto_flat:
        scaled_ext = extents * unit_scale
        min_axis = int(np.argmin(scaled_ext))
        if min_axis == 2:
            xf = trimesh.transformations.rotation_matrix(math.radians(-90.0), [1, 0, 0]) @ xf
            auto_flat_rot = "rx=-90"
        elif min_axis == 0:
            xf = trimesh.transformations.rotation_matrix(math.radians(90.0), [0, 0, 1]) @ xf
            auto_flat_rot = "rz=90"

    if rx_deg:
        xf = trimesh.transformations.rotation_matrix(math.radians(rx_deg), [1, 0, 0]) @ xf
    if ry_deg:
        xf = trimesh.transformations.rotation_matrix(math.radians(ry_deg), [0, 1, 0]) @ xf
    if rz_deg:
        xf = trimesh.transformations.rotation_matrix(math.radians(rz_deg), [0, 0, 1]) @ xf

    for m in world_meshes:
        m.apply_transform(xf)

    # Center X and Z at 0, bottom Y at 0 (glTF Y-Up standard)
    all_min = np.min([m.bounds[0] for m in world_meshes], axis=0)
    all_max = np.max([m.bounds[1] for m in world_meshes], axis=0)
    tx = -0.5 * (all_min[0] + all_max[0])
    ty = -all_min[1]
    tz = -0.5 * (all_min[2] + all_max[2])
    tmat = trimesh.transformations.translation_matrix([tx, ty, tz])
    for m in world_meshes:
        m.apply_transform(tmat)

    # Group meshes by quantized color (step 24 on 0..255)
    color_groups: dict[tuple[int, int, int], dict[str, Any]] = {}
    for m in world_meshes:
        rgba = extract_rgba(m)
        qkey = (round(rgba[0] / 24), round(rgba[1] / 24), round(rgba[2] / 24))
        if qkey not in color_groups:
            color_groups[qkey] = {"rgba": rgba, "meshes": [], "faces": 0}
        color_groups[qkey]["meshes"].append(m)
        color_groups[qkey]["faces"] += len(m.faces)

    sorted_keys = sorted(color_groups.keys(), key=lambda k: -color_groups[k]["faces"])
    if len(sorted_keys) > max_materials:
        keep_keys = sorted_keys[:max_materials]
        for drop_k in sorted_keys[max_materials:]:
            dr = color_groups[drop_k]["rgba"]
            nearest_k = min(
                keep_keys,
                key=lambda kk: sum((dr[i] - color_groups[kk]["rgba"][i]) ** 2 for i in range(3)),
            )
            color_groups[nearest_k]["meshes"].extend(color_groups[drop_k]["meshes"])
            color_groups[nearest_k]["faces"] += color_groups[drop_k]["faces"]
            del color_groups[drop_k]

    out_scene = trimesh.Scene()
    opt_tris = 0
    mat_summary: list[dict[str, Any]] = []
    for idx, (_qkey, grp) in enumerate(sorted(color_groups.items(), key=lambda kv: -kv[1]["faces"])):
        parts = grp["meshes"]
        merged = parts[0] if len(parts) == 1 else trimesh.util.concatenate(parts)
        merged.merge_vertices(digits_vertex=merge_digits)
        merged.update_faces(merged.nondegenerate_faces())
        if len(merged.faces) == 0:
            continue
        mat = make_pbr_material(f"Mat_{idx}", grp["rgba"])
        merged.visual = trimesh.visual.TextureVisuals(material=mat)
        merged.vertices = merged.vertices.astype(np.float32)
        out_scene.add_geometry(merged, node_name=f"Part_{idx}", geom_name=f"Geom_{idx}")
        opt_tris += len(merged.faces)
        r, g, b, a = grp["rgba"]
        mat_summary.append({
            "name": f"Mat_{idx}",
            "hex": f"#{r:02X}{g:02X}{b:02X}",
            "rgba": [r, g, b, a],
            "tris": int(len(merged.faces)),
        })

    out_glb.parent.mkdir(parents=True, exist_ok=True)
    glb_bytes = out_scene.export(file_type="glb")
    out_glb.write_bytes(glb_bytes)

    bounds = out_scene.bounds
    bx = round(float(bounds[1][0] - bounds[0][0]), 2)
    by = round(float(bounds[1][1] - bounds[0][1]), 2)
    bz = round(float(bounds[1][2] - bounds[0][2]), 2)
    # glTF Y-Up (X, Y_up, Z_front) -> ai-df Z-Up (X, Y_depth=Z, Z_height=Y)
    return out_scene, {
        "raw_tris": int(raw_tris),
        "opt_tris": int(opt_tris),
        "materials": len(mat_summary),
        "unit_scale_applied": unit_scale,
        "auto_flat_rot": auto_flat_rot,
        "bbox_gltf_xyz_mm": [bx, by, bz],
        "bbox_zup_mm": [bx, bz, by],
        "size_kb": round(len(glb_bytes) / 1024.0, 2),
        "material_breakdown": mat_summary,
    }


def export_zup_envelope_stl(
    scene_yup: trimesh.Scene,
    out_stl: Path,
    weld_digits: int = 1,
) -> dict[str, Any]:
    """Export a lightweight Z-Up engineering binary STL aligned 1:1 with the glTF GLB.

    Applies exact `+90 deg` around X: `(x, y, z)_gltf -> (x, -z, y)_zup`, so Z_min = 0
    and X/Y are centered identically to `glb_io.parse_glb_to_zup_submeshes()`.
    """
    meshes = [
        g.copy() for g in scene_yup.geometry.values()
        if isinstance(g, trimesh.Trimesh) and len(g.faces) > 0
    ]
    if not meshes:
        raise RuntimeError("Empty scene when exporting Z-Up envelope STL")
    combined = meshes[0] if len(meshes) == 1 else trimesh.util.concatenate(meshes)
    rot_x90 = trimesh.transformations.rotation_matrix(math.radians(90.0), [1, 0, 0])
    combined.apply_transform(rot_x90)
    combined.merge_vertices(digits_vertex=weld_digits)
    combined.update_faces(combined.nondegenerate_faces())
    # Ensure exact Z_min = 0 after rounding
    z_min = float(combined.bounds[0][2])
    if abs(z_min) > 1e-4:
        combined.apply_translation([0.0, 0.0, -z_min])

    out_stl.parent.mkdir(parents=True, exist_ok=True)
    stl_bytes = combined.export(file_type="stl")
    out_stl.write_bytes(stl_bytes)
    b = combined.bounds
    return {
        "envelope_stl": out_stl.name,
        "envelope_stl_kb": round(len(stl_bytes) / 1024.0, 2),
        "envelope_stl_tris": int(len(combined.faces)),
        "envelope_bbox_zup_mm": [
            round(float(b[1][0] - b[0][0]), 2),
            round(float(b[1][1] - b[0][1]), 2),
            round(float(b[1][2] - b[0][2]), 2),
        ],
    }


def _write_rgb_png(path: Path, buf: np.ndarray) -> None:
    h, w, _ = buf.shape
    raw = b"".join(b"\x00" + buf[y].tobytes() for y in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack("!IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def render_preview_png(scene: trimesh.Scene, preview_path: Path, width: int = 480, height: int = 340) -> bool:
    """Render a crisp 3/4 isometric shaded preview PNG using pure NumPy + z-buffer."""
    W, H = width, height
    buf = np.full((H, W, 3), (244, 246, 249), dtype=np.uint8)
    zbuf = np.full((H, W), -1e9, dtype=np.float32)

    az = math.radians(38.0)
    el = math.radians(32.0)
    ca, sa = math.cos(az), math.sin(az)
    ce, se = math.cos(el), math.sin(el)

    light_dir = np.array([0.45, 0.78, 0.43], dtype=float)
    light_dir /= np.linalg.norm(light_dir)

    bounds = scene.bounds
    center = (bounds[0] + bounds[1]) * 0.5
    diag = float(np.linalg.norm(bounds[1] - bounds[0])) or 20.0
    scale = min(W, H) * 0.68 / diag

    for mesh in scene.geometry.values():
        if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
            continue
        rgba = extract_rgba(mesh)
        verts = mesh.vertices - center
        x1 = verts[:, 0] * ca - verts[:, 2] * sa
        z1 = verts[:, 0] * sa + verts[:, 2] * ca
        y1 = verts[:, 1]
        y2 = y1 * ce - z1 * se
        z2 = y1 * se + z1 * ce

        sx = W * 0.5 + x1 * scale
        sy = H * 0.52 - y2 * scale

        norms = mesh.face_normals
        nx1 = norms[:, 0] * ca - norms[:, 2] * sa
        nz1 = norms[:, 0] * sa + norms[:, 2] * ca
        ny1 = norms[:, 1]
        ny2 = ny1 * ce - nz1 * se
        nz2 = ny1 * se + nz1 * ce
        ndot = np.clip(nx1 * light_dir[0] + ny2 * light_dir[1] + nz2 * light_dir[2], 0.0, 1.0)
        shade = 0.35 + 0.65 * ndot

        faces = mesh.faces
        for fi in range(len(faces)):
            if nz2[fi] < -0.1:
                continue
            f = faces[fi]
            x0, y0, z0 = sx[f[0]], sy[f[0]], z2[f[0]]
            xa, ya, za = sx[f[1]], sy[f[1]], z2[f[1]]
            xb, yb, zb = sx[f[2]], sy[f[2]], z2[f[2]]
            minx = max(0, int(math.floor(min(x0, xa, xb))))
            maxx = min(W - 1, int(math.ceil(max(x0, xa, xb))))
            miny = max(0, int(math.floor(min(y0, ya, yb))))
            maxy = min(H - 1, int(math.ceil(max(y0, ya, yb))))
            if minx > maxx or miny > maxy:
                continue
            denom = (ya - yb) * (x0 - xb) + (xb - xa) * (y0 - yb)
            if abs(denom) < 1e-6:
                continue
            sh = float(shade[fi])
            col = np.array(
                [min(255, int(rgba[0] * sh)), min(255, int(rgba[1] * sh)), min(255, int(rgba[2] * sh))],
                dtype=np.uint8,
            )
            px = np.arange(minx, maxx + 1, dtype=np.float32)[None, :]
            py = np.arange(miny, maxy + 1, dtype=np.float32)[:, None]
            w0 = ((ya - yb) * (px - xb) + (xb - xa) * (py - yb)) / denom
            w1 = ((yb - y0) * (px - xb) + (x0 - xb) * (py - yb)) / denom
            w2 = 1.0 - w0 - w1
            mask = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
            if not np.any(mask):
                continue
            zz = w0 * z0 + w1 * za + w2 * zb
            sub_z = zbuf[miny:maxy + 1, minx:maxx + 1]
            upd = mask & (zz > sub_z)
            if np.any(upd):
                sub_z[upd] = zz[upd]
                buf[miny:maxy + 1, minx:maxx + 1][upd] = col

    _write_rgb_png(preview_path, buf)
    return True


def evaluate_compliance(
    source_format: str,
    report: dict[str, Any],
    stl_info: dict[str, Any],
    max_kb_warn: float = 250.0,
    max_tris_warn: int = 12000,
) -> dict[str, Any]:
    """Compute standardized compliance status (`PASS` / `WARN` / `FAIL`) and warning list."""
    warnings: list[str] = []
    bbox = report["bbox_zup_mm"]
    max_dim = max(bbox)
    min_dim = min(bbox)

    if report["opt_tris"] <= 0:
        return {"status": "FAIL", "warnings": ["Empty mesh (0 triangles)"]}
    if max_dim < 1.0 or max_dim > 800.0:
        warnings.append(f"Unusual max dimension {max_dim:.1f} mm (check unit scale)")
    if min_dim < 0.05:
        warnings.append(f"Near-zero thickness {min_dim:.2f} mm (flat sheet or degenerate geometry)")
    if source_format in ("iges", "stl", "obj") and report["materials"] <= 1:
        warnings.append(f"Source format .{source_format} lacks native AP214 colors (monochrome)")
    if report["size_kb"] > max_kb_warn:
        warnings.append(f"GLB size {report['size_kb']} KB exceeds {max_kb_warn:.0f} KB soft budget")
    if report["opt_tris"] > max_tris_warn:
        warnings.append(f"Triangle count {report['opt_tris']} exceeds {max_tris_warn} soft budget")
    if max_dim > 180.0:
        warnings.append(f"Large enclosure/display footprint ({bbox[0]}x{bbox[1]}x{bbox[2]} mm)")

    return {
        "status": "WARN" if warnings else "PASS",
        "warnings": warnings,
    }


def convert_single_model(
    input_path: Path,
    out_dir: Path,
    slug: str,
    target_kb: float = 150.0,
    max_tris: int = 8000,
    max_materials: int = 8,
    tol_linear: float = 0.18,
    tol_angular: float = 0.80,
    rx_deg: float = 0.0,
    ry_deg: float = 0.0,
    rz_deg: float = 0.0,
    auto_flat: bool = True,
    preview_path: Path | None = None,
    ports: Sequence[dict[str, Any]] | None = None,
    source_url: str = "",
    sku: str = "",
    category: str = "module",
    extra_scale: float = 1.0,
    export_envelope_stl: bool = False,
) -> dict[str, Any]:
    """Run full conversion + compliance audit for a single raw CAD or ZIP file."""
    out_dir.mkdir(parents=True, exist_ok=True)
    out_glb = out_dir / f"{slug}.glb"
    out_stl = out_dir / f"{slug}.envelope.stl"
    out_meta = out_dir / f"{slug}.meta.json"

    tol_schedule = [
        (tol_linear, tol_angular, 2),
        (max(tol_linear, 0.35), max(tol_angular, 1.05), 2),
        (max(tol_linear, 0.75), max(tol_angular, 1.40), 1),
        (max(tol_linear, 1.40), max(tol_angular, 1.80), 1),
    ]

    with tempfile.TemporaryDirectory(prefix="fab_model_") as tmpdir:
        tmp = Path(tmpdir)
        detected_sku = sku
        if input_path.suffix.lower() == ".zip":
            cad_file, _members, zip_sku = extract_primary_cad_from_zip(input_path, tmp)
            if not detected_sku:
                detected_sku = zip_sku
        else:
            cad_file = input_path
            if not detected_sku:
                hit = SKU_RE.search(input_path.name)
                if hit:
                    detected_sku = hit.group(1)

        raw_glb = tmp / "raw.glb"
        best_scene: trimesh.Scene | None = None
        best_report: dict[str, Any] | None = None
        src_fmt = "step"
        is_cad = cad_file.suffix.lower() in (".step", ".stp", ".igs", ".iges")
        passes = tol_schedule if is_cad else [(tol_linear, tol_angular, 2)]

        for tl, ta, md in passes:
            src_fmt = tessellate_to_raw_glb(cad_file, raw_glb, tl, ta)
            scene, report = optimize_scene_and_export(
                raw_glb, out_glb, max_materials,
                rx_deg, ry_deg, rz_deg, auto_flat,
                merge_digits=md,
                extra_scale=extra_scale,
            )
            best_scene, best_report = scene, report
            if report["size_kb"] <= target_kb and report["opt_tris"] <= max_tris:
                break

        assert best_scene is not None and best_report is not None
        if export_envelope_stl:
            stl_info = export_zup_envelope_stl(best_scene, out_stl, weld_digits=1)
        else:
            stl_info = {"envelope_stl": "", "envelope_stl_kb": 0.0, "envelope_stl_tris": 0}
        compliance = evaluate_compliance(src_fmt, best_report, stl_info)

        if preview_path is not None:
            render_preview_png(best_scene, preview_path)

        files_obj: dict[str, str] = {"glb": out_glb.name}
        if export_envelope_stl:
            files_obj["envelope_stl"] = out_stl.name

        meta: dict[str, Any] = {
            "id": slug,
            "category": category,
            "sku": detected_sku,
            "source_file": cad_file.name,
            "source_format": src_fmt,
            "source_url": source_url,
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "coordinate_system": {
                "glb": "gltf_y_up_bottom_center_mm",
                "zup_transform": "(x, y, z)_zup = (x, -z, y)_gltf",
            },
            "files": files_obj,
            "bbox_zup_mm": best_report["bbox_zup_mm"],
            "bbox_gltf_xyz_mm": best_report["bbox_gltf_xyz_mm"],
            "glb_size_kb": best_report["size_kb"],
            "glb_tris": best_report["opt_tris"],
            "raw_tris": best_report["raw_tris"],
            "envelope_stl_kb": stl_info["envelope_stl_kb"],
            "envelope_stl_tris": stl_info["envelope_stl_tris"],
            "materials": best_report["materials"],
            "has_native_color": best_report["materials"] > 1 or src_fmt == "step",
            "material_breakdown": best_report["material_breakdown"],
            "orientation": {
                "auto_flat": auto_flat,
                "auto_flat_rot": best_report["auto_flat_rot"],
                "rotate_deg": [rx_deg, ry_deg, rz_deg],
                "unit_scale_applied": best_report["unit_scale_applied"],
            },
            "ports": list(ports) if ports else [],
            "compliance": compliance,
        }
        out_meta.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return meta


def main() -> int:
    ap = argparse.ArgumentParser(description="Normalize a single COTS 3D model into ai-df .glb + .meta.json (+ optional Z-Up .envelope.stl)")
    ap.add_argument("--input", required=True, help="Input .step/.stp/.igs/.iges/.stl/.glb/.zip path")
    ap.add_argument("--out-dir", required=True, help="Destination directory for normalized model")
    ap.add_argument("--slug", default="", help="Canonical model slug (defaults to sanitized input stem)")
    ap.add_argument("--preview", default="", help="Optional 3/4 isometric preview PNG output path")
    ap.add_argument("--target-kb", type=float, default=150.0, help="Target max GLB size in KB (default 150)")
    ap.add_argument("--max-tris", type=int, default=8000, help="Target max GLB triangles (default 8000)")
    ap.add_argument("--max-materials", type=int, default=8, help="Max merged PBR materials (default 8)")
    ap.add_argument("--tol-linear", type=float, default=0.18, help="Initial linear deflection in mm (default 0.18)")
    ap.add_argument("--tol-angular", type=float, default=0.80, help="Initial angular deflection in rad (default 0.80)")
    ap.add_argument("--rotate-x", type=float, default=0.0, help="Manual X rotation in degrees")
    ap.add_argument("--rotate-y", type=float, default=0.0, help="Manual Y rotation in degrees")
    ap.add_argument("--rotate-z", type=float, default=0.0, help="Manual Z rotation in degrees")
    ap.add_argument("--scale", type=float, default=1.0, help="Extra uniform scale multiplier (e.g. 0.0393700787 for inch->mm)")
    ap.add_argument("--with-envelope-stl", action="store_true", help="Also emit Z-Up binary .envelope.stl alongside .glb")
    ap.add_argument("--no-auto-flat", action="store_true", help="Disable auto-orienting shortest dimension vertical")
    ap.add_argument("--sku", default="", help="Optional vendor SKU")
    ap.add_argument("--source-url", default="", help="Optional official source URL")
    ap.add_argument("--category", default="module", help="Model category tag (xiao/shield/display/grove/kit/module)")
    args = ap.parse_args()

    in_path = Path(args.input).resolve()
    if not in_path.exists():
        print(f"[FAB-MODELS][ERROR] Input not found: {in_path}", file=sys.stderr)
        return 1

    slug = args.slug.strip() or re.sub(r"[^a-z0-9]+", "-", in_path.stem.lower()).strip("-")
    preview = Path(args.preview).resolve() if args.preview else None
    meta = convert_single_model(
        input_path=in_path,
        out_dir=Path(args.out_dir).resolve(),
        slug=slug,
        target_kb=args.target_kb,
        max_tris=args.max_tris,
        max_materials=args.max_materials,
        tol_linear=args.tol_linear,
        tol_angular=args.tol_angular,
        rx_deg=args.rotate_x,
        ry_deg=args.rotate_y,
        rz_deg=args.rotate_z,
        auto_flat=not args.no_auto_flat,
        preview_path=preview,
        sku=args.sku,
        source_url=args.source_url,
        category=args.category,
        extra_scale=args.scale,
        export_envelope_stl=args.with_envelope_stl,
    )
    print(
        f"[FAB-MODELS] {meta['compliance']['status']} {slug}: "
        f"GLB={meta['glb_size_kb']} KB ({meta['glb_tris']} tris, {meta['materials']} mats) | "
        f"STL={meta['envelope_stl_kb']} KB | bbox_zup={meta['bbox_zup_mm']} mm"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
