#!/usr/bin/env python3
"""Zero-dependency pure-stdlib GLB 2.0 parser & validator for ai-digital-fabrication.

Reads binary glTF 2.0 (`.glb`) files using only Python's standard library (`json`, `struct`, `math`),
applies glTF node hierarchy transforms, converts glTF Y-Up coordinates to ai-df Z-Up engineering
coordinates `(x, y, z)_zup = (x, -z, y)_gltf`, and returns material-grouped triangle submeshes
ready for direct 16-bit quantization into the offline WebGL 1.0 cockpit engine.
"""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path
from typing import Any, Sequence

GLB_MAGIC = 0x46546C67  # "glTF"
CHUNK_JSON = 0x4E4F534A  # "JSON"
CHUNK_BIN = 0x004E4942   # "BIN\0"

COMPONENT_FORMATS = {
    5120: ("b", 1),  # BYTE
    5121: ("B", 1),  # UNSIGNED_BYTE
    5122: ("h", 2),  # SHORT
    5123: ("H", 2),  # UNSIGNED_SHORT
    5125: ("I", 4),  # UNSIGNED_INT
    5126: ("f", 4),  # FLOAT
}

TYPE_COUNTS = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT4": 16,
}


def _mat4_identity() -> list[float]:
    return [
        1.0, 0.0, 0.0, 0.0,
        0.0, 1.0, 0.0, 0.0,
        0.0, 0.0, 1.0, 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]


def _mat4_mul(a: Sequence[float], b: Sequence[float]) -> list[float]:
    """Multiply two row-major 4x4 matrices (A @ B)."""
    out = [0.0] * 16
    for r in range(4):
        r4 = r * 4
        a0, a1, a2, a3 = a[r4], a[r4 + 1], a[r4 + 2], a[r4 + 3]
        for c in range(4):
            out[r4 + c] = a0 * b[c] + a1 * b[4 + c] + a2 * b[8 + c] + a3 * b[12 + c]
    return out


def _mat4_from_gltf_col_major(m: Sequence[float]) -> list[float]:
    """Convert glTF column-major 16-float matrix to row-major."""
    return [
        float(m[0]), float(m[4]), float(m[8]), float(m[12]),
        float(m[1]), float(m[5]), float(m[9]), float(m[13]),
        float(m[2]), float(m[6]), float(m[10]), float(m[14]),
        float(m[3]), float(m[7]), float(m[11]), float(m[15]),
    ]


def _mat4_from_trs(
    t: Sequence[float] | None,
    q: Sequence[float] | None,
    s: Sequence[float] | None,
) -> list[float]:
    tx, ty, tz = (float(t[0]), float(t[1]), float(t[2])) if t else (0.0, 0.0, 0.0)
    qx, qy, qz, qw = (float(q[0]), float(q[1]), float(q[2]), float(q[3])) if q else (0.0, 0.0, 0.0, 1.0)
    sx, sy, sz = (float(s[0]), float(s[1]), float(s[2])) if s else (1.0, 1.0, 1.0)

    xx, yy, zz = qx * qx, qy * qy, qz * qz
    xy, xz, yz = qx * qy, qx * qz, qy * qz
    wx, wy, wz = qw * qx, qw * qy, qw * qz

    return [
        (1.0 - 2.0 * (yy + zz)) * sx, 2.0 * (xy - wz) * sy, 2.0 * (xz + wy) * sz, tx,
        2.0 * (xy + wz) * sx, (1.0 - 2.0 * (xx + zz)) * sy, 2.0 * (yz - wx) * sz, ty,
        2.0 * (xz - wy) * sx, 2.0 * (yz + wx) * sy, (1.0 - 2.0 * (xx + yy)) * sz, tz,
        0.0, 0.0, 0.0, 1.0,
    ]


def _mat4_rot_xyz_deg(rx_deg: float, ry_deg: float, rz_deg: float) -> list[float]:
    """Row-major 4x4 rotation matrix Rz @ Ry @ Rx (intrinsic XYZ Euler in degrees)."""
    rx, ry, rz = math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)

    mx = [1, 0, 0, 0, 0, cx, -sx, 0, 0, sx, cx, 0, 0, 0, 0, 1]
    my = [cy, 0, sy, 0, 0, 1, 0, 0, -sy, 0, cy, 0, 0, 0, 0, 1]
    mz = [cz, -sz, 0, 0, sz, cz, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    return _mat4_mul(mz, _mat4_mul(my, mx))


def _mat4_translate(tx: float, ty: float, tz: float) -> list[float]:
    return [
        1.0, 0.0, 0.0, tx,
        0.0, 1.0, 0.0, ty,
        0.0, 0.0, 1.0, tz,
        0.0, 0.0, 0.0, 1.0,
    ]


def _mat4_scale(s: float) -> list[float]:
    return [
        s, 0.0, 0.0, 0.0,
        0.0, s, 0.0, 0.0,
        0.0, 0.0, s, 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]


def _apply_mat4(m: Sequence[float], x: float, y: float, z: float) -> tuple[float, float, float]:
    return (
        m[0] * x + m[1] * y + m[2] * z + m[3],
        m[4] * x + m[5] * y + m[6] * z + m[7],
        m[8] * x + m[9] * y + m[10] * z + m[11],
    )


def _read_glb_chunks(glb_path: Path) -> tuple[dict[str, Any], bytes]:
    data = glb_path.read_bytes()
    if len(data) < 20:
        raise ValueError(f"GLB file too short ({len(data)} bytes): {glb_path}")
    magic, version, total_len = struct.unpack_from("<III", data, 0)
    if magic != GLB_MAGIC:
        raise ValueError(f"Not a valid GLB file (magic={magic:#x}): {glb_path}")
    if version != 2:
        raise ValueError(f"Unsupported glTF version {version} (expected 2): {glb_path}")

    offset = 12
    gltf_json: dict[str, Any] | None = None
    bin_chunk = b""
    limit = min(len(data), total_len)
    while offset + 8 <= limit:
        chunk_len, chunk_type = struct.unpack_from("<II", data, offset)
        offset += 8
        chunk_data = data[offset:offset + chunk_len]
        offset += chunk_len
        if chunk_type == CHUNK_JSON:
            gltf_json = json.loads(chunk_data.decode("utf-8").rstrip(" \x00"))
        elif chunk_type == CHUNK_BIN:
            bin_chunk = chunk_data

    if gltf_json is None:
        raise ValueError(f"Missing JSON chunk in GLB: {glb_path}")
    return gltf_json, bin_chunk


def _read_accessor(
    gltf: dict[str, Any],
    bin_data: bytes,
    accessor_idx: int,
) -> list[tuple[float, ...]]:
    acc = gltf["accessors"][accessor_idx]
    comp_type = int(acc["componentType"])
    if comp_type not in COMPONENT_FORMATS:
        raise ValueError(f"Unsupported glTF componentType: {comp_type}")
    fmt_char, comp_size = COMPONENT_FORMATS[comp_type]
    type_name = acc["type"]
    num_comps = TYPE_COUNTS.get(type_name)
    if num_comps is None:
        raise ValueError(f"Unsupported glTF accessor type: {type_name}")
    count = int(acc["count"])
    bv_idx = acc.get("bufferView")
    if bv_idx is None:
        return [tuple(0.0 for _ in range(num_comps)) for _ in range(count)]

    bv = gltf["bufferViews"][bv_idx]
    base_off = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    elem_size = comp_size * num_comps
    stride = int(bv.get("byteStride") or elem_size)
    unpack_fmt = "<" + fmt_char * num_comps
    out: list[tuple[float, ...]] = []
    if stride == elem_size:
        end_off = base_off + count * elem_size
        out = list(struct.iter_unpack(unpack_fmt, bin_data[base_off:end_off]))
    else:
        for i in range(count):
            out.append(struct.unpack_from(unpack_fmt, bin_data, base_off + i * stride))
    return out


def _rgba_to_hex(rgba: Sequence[float]) -> tuple[str, float]:
    r = max(0, min(255, int(round(float(rgba[0]) * 255.0))))
    g = max(0, min(255, int(round(float(rgba[1]) * 255.0))))
    b = max(0, min(255, int(round(float(rgba[2]) * 255.0))))
    a = max(0.0, min(1.0, float(rgba[3]) if len(rgba) >= 4 else 1.0))
    return f"#{r:02X}{g:02X}{b:02X}", round(a, 3)


def _node_local_matrix(node: dict[str, Any]) -> list[float]:
    if "matrix" in node:
        return _mat4_from_gltf_col_major(node["matrix"])
    return _mat4_from_trs(node.get("translation"), node.get("rotation"), node.get("scale"))


def parse_glb_to_zup_submeshes(
    glb_path: Path | str,
    position: Sequence[float] = (0.0, 0.0, 0.0),
    rotation_deg: Sequence[float] = (0.0, 0.0, 0.0),
    scale: float = 1.0,
    yup_to_zup: bool = True,
) -> list[dict[str, Any]]:
    """Parse a binary `.glb` into material-grouped Z-Up triangle submeshes.

    Coordinate convention:
      - Standard glTF `.glb` files are Y-Up (`Y` vertical, `X` right, `Z` front).
      - `ai-digital-fabrication` uses Z-Up (`Z` vertical, `X` right, `Y` back).
      - When `yup_to_zup=True` (default), applies `+90 deg` around X:
        `(x, y, z)_gltf -> (x, -z, y)_zup`, which preserves right-handed winding.
      - Then applies `scale`, `rotation_deg` `(rx, ry, rz)` in Z-Up space, and `position` `(tx, ty, tz)`.
    """
    path = Path(glb_path)
    gltf, bin_data = _read_glb_chunks(path)
    nodes = gltf.get("nodes", [])
    meshes = gltf.get("meshes", [])
    materials = gltf.get("materials", [])

    # Determine root nodes from default scene (or all unparented nodes)
    child_set: set[int] = set()
    for n in nodes:
        for ch in n.get("children", []):
            child_set.add(int(ch))
    scenes = gltf.get("scenes", [])
    scene_idx = int(gltf.get("scene", 0))
    if scenes and 0 <= scene_idx < len(scenes) and scenes[scene_idx].get("nodes"):
        root_nodes = [int(i) for i in scenes[scene_idx]["nodes"]]
    else:
        root_nodes = [i for i in range(len(nodes)) if i not in child_set]

    # Build world transform from glTF space -> ai-df Z-Up world space
    post_xf = _mat4_identity()
    if yup_to_zup:
        # +90 deg around X: (x, y, z) -> (x, -z, y)
        yup2zup = [
            1.0, 0.0, 0.0, 0.0,
            0.0, 0.0, -1.0, 0.0,
            0.0, 1.0, 0.0, 0.0,
            0.0, 0.0, 0.0, 1.0,
        ]
        post_xf = _mat4_mul(yup2zup, post_xf)
    if abs(float(scale) - 1.0) > 1e-6:
        post_xf = _mat4_mul(_mat4_scale(float(scale)), post_xf)
    rx, ry, rz = float(rotation_deg[0]), float(rotation_deg[1]), float(rotation_deg[2])
    if abs(rx) > 1e-6 or abs(ry) > 1e-6 or abs(rz) > 1e-6:
        post_xf = _mat4_mul(_mat4_rot_xyz_deg(rx, ry, rz), post_xf)
    tx, ty, tz = float(position[0]), float(position[1]), float(position[2])
    if abs(tx) > 1e-6 or abs(ty) > 1e-6 or abs(tz) > 1e-6:
        post_xf = _mat4_mul(_mat4_translate(tx, ty, tz), post_xf)

    # Group primitives by material signature (color, alpha, metallic)
    grouped: dict[tuple[str, float, float], dict[str, Any]] = {}

    def _visit(node_idx: int, parent_m: list[float]) -> None:
        node = nodes[node_idx]
        world_m = _mat4_mul(parent_m, _node_local_matrix(node))
        if "mesh" in node:
            mesh = meshes[int(node["mesh"])]
            final_m = _mat4_mul(post_xf, world_m)
            for prim in mesh.get("primitives", []):
                mode = int(prim.get("mode", 4))
                if mode != 4:  # TRIANGLES only
                    continue
                pos_acc = prim.get("attributes", {}).get("POSITION")
                if pos_acc is None:
                    continue
                raw_verts = _read_accessor(gltf, bin_data, int(pos_acc))
                verts = [_apply_mat4(final_m, float(v[0]), float(v[1]), float(v[2])) for v in raw_verts]
                if "indices" in prim:
                    idx_vals = [int(x[0]) for x in _read_accessor(gltf, bin_data, int(prim["indices"]))]
                else:
                    idx_vals = list(range(len(verts)))

                mat_idx = prim.get("material")
                color_hex, alpha, metallic = "#64748B", 1.0, 0.1
                mat_name = "default"
                if mat_idx is not None and 0 <= int(mat_idx) < len(materials):
                    mat = materials[int(mat_idx)]
                    mat_name = str(mat.get("name") or f"Mat_{mat_idx}")
                    pbr = mat.get("pbrMetallicRoughness", {})
                    bcf = pbr.get("baseColorFactor")
                    if bcf and len(bcf) >= 3:
                        color_hex, alpha = _rgba_to_hex(bcf)
                    metallic = round(float(pbr.get("metallicFactor", 0.1)), 2)

                gkey = (color_hex, alpha, metallic)
                if gkey not in grouped:
                    grouped[gkey] = {
                        "name": mat_name,
                        "color": color_hex,
                        "alpha": alpha,
                        "metallic": metallic,
                        "tris": [],
                    }
                tris = grouped[gkey]["tris"]
                for i in range(0, len(idx_vals) - 2, 3):
                    i0, i1, i2 = idx_vals[i], idx_vals[i + 1], idx_vals[i + 2]
                    if i0 < len(verts) and i1 < len(verts) and i2 < len(verts):
                        tris.append((verts[i0], verts[i1], verts[i2]))

        for ch in node.get("children", []):
            _visit(int(ch), world_m)

    if root_nodes:
        for rn in root_nodes:
            _visit(rn, _mat4_identity())
    elif meshes:
        # Fallback if GLB has meshes but no scene nodes
        for mi in range(len(meshes)):
            nodes.append({"mesh": mi})
            _visit(len(nodes) - 1, _mat4_identity())

    return sorted(grouped.values(), key=lambda g: -len(g["tris"]))


def inspect_glb_summary(glb_path: Path | str) -> dict[str, Any]:
    """Zero-dependency inspection of a `.glb` file (bbox in Z-Up mm, tri count, materials, KB)."""
    path = Path(glb_path)
    submeshes = parse_glb_to_zup_submeshes(path, yup_to_zup=True)
    min_x = min_y = min_z = float("inf")
    max_x = max_y = max_z = float("-inf")
    total_tris = 0
    for sm in submeshes:
        total_tris += len(sm["tris"])
        for tri in sm["tris"]:
            for vx, vy, vz in tri:
                if vx < min_x: min_x = vx
                if vy < min_y: min_y = vy
                if vz < min_z: min_z = vz
                if vx > max_x: max_x = vx
                if vy > max_y: max_y = vy
                if vz > max_z: max_z = vz
    if total_tris == 0:
        bbox = [0.0, 0.0, 0.0]
        bounds_min = [0.0, 0.0, 0.0]
        bounds_max = [0.0, 0.0, 0.0]
    else:
        bbox = [round(max_x - min_x, 2), round(max_y - min_y, 2), round(max_z - min_z, 2)]
        bounds_min = [round(min_x, 2), round(min_y, 2), round(min_z, 2)]
        bounds_max = [round(max_x, 2), round(max_y, 2), round(max_z, 2)]
    return {
        "path": str(path),
        "size_kb": round(path.stat().st_size / 1024.0, 2),
        "tris": total_tris,
        "materials": len(submeshes),
        "colors": [sm["color"] for sm in submeshes],
        "bbox_zup_mm": bbox,
        "bounds_zup_min_mm": bounds_min,
        "bounds_zup_max_mm": bounds_max,
    }


def glb_to_binary_stl(
    glb_path: Path | str,
    out_stl: Path | str,
    position: Sequence[float] = (0.0, 0.0, 0.0),
    rotation_deg: Sequence[float] = (0.0, 0.0, 0.0),
    scale: float = 1.0,
    yup_to_zup: bool = True,
) -> Path:
    """Export any `.glb` into an ai-df Z-Up binary STL using only Python stdlib."""
    submeshes = parse_glb_to_zup_submeshes(
        glb_path,
        position=position,
        rotation_deg=rotation_deg,
        scale=scale,
        yup_to_zup=yup_to_zup,
    )
    all_tris = [tri for sm in submeshes for tri in sm["tris"]]
    header = b"ai-digital-fabrication Z-Up GLB->STL envelope".ljust(80, b"\x00")[:80]
    chunks = [header, struct.pack("<I", len(all_tris))]
    for v0, v1, v2 in all_tris:
        ux, uy, uz = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
        vx, vy, vz = v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        nlen = math.sqrt(nx * nx + ny * ny + nz * nz)
        if nlen > 1e-12:
            nx, ny, nz = nx / nlen, ny / nlen, nz / nlen
        else:
            nx, ny, nz = 0.0, 0.0, 1.0
        chunks.append(
            struct.pack(
                "<12fH",
                nx, ny, nz,
                v0[0], v0[1], v0[2],
                v1[0], v1[1], v1[2],
                v2[0], v2[1], v2[2],
                0,
            )
        )
    out = Path(out_stl)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(b"".join(chunks))
    return out


def resolve_model_glb(
    model_ref: str,
    base_dir: Path | None = None,
    repo_root: Path | None = None,
) -> Path | None:
    """Resolve a COTS model slug (via `catalog/models/manifest.json`) or relative/absolute `.glb` path."""
    if not model_ref:
        return None
    p = Path(model_ref)
    if p.is_file():
        return p.resolve()
    if base_dir is not None:
        cand = (base_dir / p).resolve()
        if cand.is_file():
            return cand

    roots: list[Path] = []
    if repo_root is not None:
        roots.append(Path(repo_root))
    roots.append(Path(__file__).resolve().parents[2])
    if base_dir is not None:
        roots.append(base_dir)
        roots.extend(list(base_dir.parents)[:4])

    seen: set[Path] = set()
    for r in roots:
        mf = (r / "catalog" / "models" / "manifest.json").resolve()
        if mf in seen or not mf.is_file():
            continue
        seen.add(mf)
        try:
            data = json.loads(mf.read_text(encoding="utf-8"))
        except Exception:
            continue
        for entry in data.get("models", []):
            if entry.get("id") == model_ref or entry.get("sku") == model_ref:
                rel = entry.get("glb")
                if rel:
                    cand = (mf.parent / rel).resolve()
                    if cand.is_file():
                        return cand
    return None


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python3 tools/fab_models/glb_io.py <model.glb>", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(inspect_glb_summary(sys.argv[1]), indent=2, ensure_ascii=False))
