#!/usr/bin/env python3
"""Zero-Dependency Multi-Color `.3mf` Assembly Exporter & Print Strategy Router (RES-0028).

Provides three deterministic Stage 0 / Stage 3 capabilities using Python stdlib only:
  1. `PrinterProfile` & `SpoolSlot`: Stage 0 printer capability & loaded-spool schema
     (1-based slot indexing matching Bambu Studio / OrcaSlicer `model_settings.config`).
  2. `estimate_ams_cost()` & `recommend_multicolor_strategy()`: Quantitative AMS / AMS lite
     swap-time & purge-waste model + deterministic multi-color FDM routing tree
     (`face_down_flush`, `m400_layer_swap`, `relief_2_5d`, `physical_split`, `multi_nozzle`).
  3. `export_multicolor_3mf()`: Packs multiple co-registered watertight STL meshes into a
     single Bambu Studio / OrcaSlicer multi-part assembly `.3mf` (inline `<mesh>` objects
     inside one `<components>` assembly + single `<build><item>` so parts never drop to Z=0
     or scatter on auto-arrange, 1-based `extruder` in `Metadata/model_settings.config`,
     0-based `filament_colour` in `Metadata/project_settings.config`, plus Core 3MF
     `<m:basematerials>` fallback).

Usage:
    python3 tools/fab_cad/export_multicolor_3mf.py \
        --out sword.3mf \
        --part base=base.stl:1 \
        --part blue=inlay_blue.stl:3 \
        --part white=inlay_white.stl:4 \
        --printer "Bambu Lab A1" \
        --colors "#111111,#888888,#2288FF,#F4F6FA"
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Sequence
from xml.sax.saxutils import escape as _xml_escape

PLA_DENSITY_G_CM3 = 1.24
MATERIAL_DENSITY_G_CM3: dict[str, float] = {
    "PLA": 1.24,
    "PETG": 1.27,
    "ABS": 1.04,
    "ASA": 1.07,
    "TPU": 1.21,
}

# Representative transition purge volumes (mm^3) at multiplier 1.00 (RES-0028 §3.1)
DEFAULT_AVG_FLUSH_MM3_PER_SWAP = 392.0
DEFAULT_PRIME_VOLUME_MM3_PER_SWAP = 45.0


@dataclass(frozen=True)
class SpoolSlot:
    """1-based physical spool slot on an AMS / AMS lite / MMU / toolchanger."""

    slot: int  # 1-based: 1..N
    material: str = "PLA"
    color_hex: str = "#FFFFFF"
    opacity: str = "opaque"  # "opaque" | "translucent" | "transparent"
    filament_settings_id: str = "Bambu PLA Basic"
    filament_id: str = "GFA00"
    name: str = ""

    def normalized_hex(self) -> str:
        raw = self.color_hex.strip().lstrip("#").upper()
        if len(raw) == 6:
            return f"#{raw}"
        if len(raw) == 8:
            return f"#{raw[:6]}"
        return "#CCCCCC"


@dataclass(frozen=True)
class PrinterProfile:
    """Minimal-but-complete Stage 0 3D printer capability profile (RES-0028 §5.2)."""

    printer_model: str = "Bambu Lab A1"
    printer_variant: str = "0.4"
    bed_xyz_mm: tuple[float, float, float] = (256.0, 256.0, 256.0)
    nozzle_mm: float = 0.4
    build_plate: str = "textured_pei"  # textured_pei | smooth_pei | cool_plate
    multicolor_capability: str = "ams_lite_4"  # none | manual_m600 | ams_lite_4 | ams_4 | ams_multi | mmu | toolchanger
    max_slots: int = 4
    slicer_preference: str = "bambu"  # bambu | orca | prusa
    purge_multiplier: float = 0.7
    swap_time_sec: float = 60.0
    spools: tuple[SpoolSlot, ...] = (
        SpoolSlot(slot=1, material="PLA", color_hex="#181818", opacity="opaque", name="Black"),
        SpoolSlot(slot=2, material="PLA", color_hex="#8E949E", opacity="opaque", name="Grey"),
        SpoolSlot(slot=3, material="PLA", color_hex="#33A8FF", opacity="translucent", name="Translucent Blue"),
        SpoolSlot(slot=4, material="PLA", color_hex="#F2F6FA", opacity="translucent", name="Translucent White"),
    )


BAMBU_A1_AMS_LITE_DEFAULT = PrinterProfile()


@dataclass(frozen=True)
class AmsCostEstimate:
    """Quantitative AMS / AMS lite color-change cost estimate."""

    colored_layers: int
    colors_per_layer: int
    total_swaps: int
    purge_waste_default_1x_g: float
    purge_waste_tuned_g: float
    purge_multiplier: float
    direct_prime_g: float
    extra_swap_time_min: float
    extra_swap_time_upper_min: float
    waste_ratio_vs_model: float | None


def estimate_ams_cost(
    *,
    colored_layers: int,
    colors_per_layer: int,
    avg_flush_mm3_per_swap: float = DEFAULT_AVG_FLUSH_MM3_PER_SWAP,
    purge_multiplier: float = 0.6,
    swap_time_sec: float = 60.0,
    swap_time_upper_sec: float = 90.0,
    material: str = "PLA",
    model_mass_g: float | None = None,
    extra_transition_swaps: int = 0,
) -> AmsCostEstimate:
    """Estimate AMS / AMS lite swap count, purge waste (g), and extra time (min).

    Uses Bambu Studio layer-continuation rule: each multi-color layer with `N` colors
    requires `N - 1` swaps (last filament of layer k starts layer k+1).
    """
    n_colors = max(1, int(colors_per_layer))
    n_layers = max(0, int(colored_layers))
    swaps = n_layers * max(0, n_colors - 1) + max(0, int(extra_transition_swaps))

    density_g_mm3 = MATERIAL_DENSITY_G_CM3.get(material.upper(), PLA_DENSITY_G_CM3) / 1000.0
    mult = max(0.0, float(purge_multiplier))

    purge_1x = round(swaps * avg_flush_mm3_per_swap * density_g_mm3, 2)
    purge_tuned = round(swaps * avg_flush_mm3_per_swap * mult * density_g_mm3, 2)
    direct_prime = round(swaps * DEFAULT_PRIME_VOLUME_MM3_PER_SWAP * density_g_mm3, 2)
    extra_min = round((swaps * swap_time_sec) / 60.0, 1)
    extra_upper_min = round((swaps * swap_time_upper_sec) / 60.0, 1)

    ratio: float | None = None
    if model_mass_g and model_mass_g > 0:
        ratio = round((purge_tuned + direct_prime) / float(model_mass_g), 3)

    return AmsCostEstimate(
        colored_layers=n_layers,
        colors_per_layer=n_colors,
        total_swaps=swaps,
        purge_waste_default_1x_g=purge_1x,
        purge_waste_tuned_g=purge_tuned,
        purge_multiplier=mult,
        direct_prime_g=direct_prime,
        extra_swap_time_min=extra_min,
        extra_swap_time_upper_min=extra_upper_min,
        waste_ratio_vs_model=ratio,
    )


@dataclass
class StrategyRecommendation:
    """Deterministic multi-color FDM routing decision with DFM guardrails."""

    strategy: str  # face_down_flush | m400_layer_swap | relief_2_5d | ams_3d_multicolor | physical_split | multi_nozzle
    reason: str
    recommended_color_depth_mm: float | None
    cost_estimate: AmsCostEstimate
    dfm_checklist: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def recommend_multicolor_strategy(
    profile: PrinterProfile,
    *,
    num_colors: int,
    part_xyz_mm: tuple[float, float, float],
    model_mass_g: float,
    colors_strictly_by_z: bool = False,
    graphic_is_planar_single_face: bool = True,
    colored_zone_height_mm: float = 0.6,
    layer_height_mm: float = 0.2,
    has_translucent_color: bool = False,
    batch_copies: int = 1,
) -> StrategyRecommendation:
    """Route a multi-color FDM job to the optimal manufacturing strategy (RES-0028 §2 & §3.3)."""
    bx, by, bz = profile.bed_xyz_mm
    px, py, pz = part_xyz_mm
    n_colors = max(1, int(num_colors))
    colored_layers = max(1, int(math.ceil(max(0.0, colored_zone_height_mm) / max(0.05, layer_height_mm))))
    dfm: list[str] = []
    warnings: list[str] = []

    if has_translucent_color:
        dfm.append("Disable 'Flush into objects' infill' (prevents dark purge showing through translucent walls).")
        dfm.append("Use >= 0.80 mm (4 layers) translucent diffuser depth and >= 3 opaque black walls (1.26 mm) to block LED bleed.")

    # 1. Build volume hard ceiling
    if px > bx or py > by or pz > bz:
        cost = estimate_ams_cost(colored_layers=0, colors_per_layer=1, model_mass_g=model_mass_g)
        warnings.append(
            f"Part ({px:.1f}x{py:.1f}x{pz:.1f} mm) exceeds {profile.printer_model} bed ({bx:.0f}x{by:.0f}x{bz:.0f} mm)."
        )
        return StrategyRecommendation(
            strategy="physical_split",
            reason="Part exceeds printer build volume; split into interlocked mono-color or bed-sized sub-assemblies.",
            recommended_color_depth_mm=None,
            cost_estimate=cost,
            dfm_checklist=dfm,
            warnings=warnings,
        )

    # 2. Strictly Z-tiered colors -> M400 U1 / M600 layer swap (zero same-layer waste)
    if colors_strictly_by_z:
        cost = estimate_ams_cost(
            colored_layers=0,
            colors_per_layer=1,
            extra_transition_swaps=max(0, n_colors - 1),
            purge_multiplier=profile.purge_multiplier,
            swap_time_sec=profile.swap_time_sec,
            model_mass_g=model_mass_g,
        )
        pause_cmd = "M400 U1" if "bambu" in profile.printer_model.lower() else "M600"
        dfm.append(f"Use layer-boundary filament change ({pause_cmd} on manual printer, or AMS by-layer with Prime Tower OFF).")
        return StrategyRecommendation(
            strategy="m400_layer_swap",
            reason="All color boundaries are strictly horizontal in Z; layer-based swap eliminates same-layer purge waste.",
            recommended_color_depth_mm=colored_zone_height_mm,
            cost_estimate=cost,
            dfm_checklist=dfm,
            warnings=warnings,
        )

    # 3. Printer lacks multi-color hardware
    if profile.multicolor_capability in ("none", "manual_m600"):
        cost = estimate_ams_cost(colored_layers=0, colors_per_layer=1, model_mass_g=model_mass_g)
        warnings.append(f"Printer capability '{profile.multicolor_capability}' cannot print same-layer multi-color automatically.")
        return StrategyRecommendation(
            strategy="physical_split",
            reason="Printer has no automated multi-color changer; split into separate mono-color parts with >= 0.20 mm assembly clearance.",
            recommended_color_depth_mm=None,
            cost_estimate=cost,
            dfm_checklist=dfm,
            warnings=warnings,
        )

    # 4. Color count exceeds hardware slot ceiling (e.g., >4 on A1 + AMS lite)
    if n_colors > profile.max_slots:
        cost = estimate_ams_cost(colored_layers=0, colors_per_layer=1, model_mass_g=model_mass_g)
        warnings.append(
            f"Design uses {n_colors} colors, exceeding {profile.printer_model} ceiling of {profile.max_slots} slots."
        )
        return StrategyRecommendation(
            strategy="physical_split",
            reason=f"Color count ({n_colors}) exceeds loaded hardware slots ({profile.max_slots}); reduce palette or split extra colors.",
            recommended_color_depth_mm=None,
            cost_estimate=cost,
            dfm_checklist=dfm,
            warnings=warnings,
        )

    # 5. Toolchanger / multi-nozzle hardware
    if profile.multicolor_capability == "toolchanger":
        cost = estimate_ams_cost(
            colored_layers=colored_layers,
            colors_per_layer=n_colors,
            avg_flush_mm3_per_swap=40.0,
            purge_multiplier=1.0,
            swap_time_sec=15.0,
            swap_time_upper_sec=20.0,
            model_mass_g=model_mass_g,
        )
        return StrategyRecommendation(
            strategy="multi_nozzle",
            reason="Toolchanger/multi-nozzle printer enables low-waste multi-color printing without single-nozzle purge penalties.",
            recommended_color_depth_mm=colored_zone_height_mm,
            cost_estimate=cost,
            dfm_checklist=dfm,
            warnings=warnings,
        )

    # 6. Single-nozzle AMS / AMS lite / MMU routing
    if graphic_is_planar_single_face:
        recommended_depth = 0.8 if has_translucent_color else 0.6
        flush_layers = max(3, int(math.ceil(recommended_depth / max(0.05, layer_height_mm))))
        flush_cost = estimate_ams_cost(
            colored_layers=flush_layers,
            colors_per_layer=n_colors,
            purge_multiplier=profile.purge_multiplier,
            swap_time_sec=profile.swap_time_sec,
            model_mass_g=model_mass_g,
        )
        if flush_cost.total_swaps <= 50:
            dfm.extend([
                f"Orient colored face flat onto {profile.build_plate} plate; limit color inlay depth to {recommended_depth:.1f} mm ({flush_layers} layers @ {layer_height_mm:.2f} mm).",
                "Set Bambu Studio 'First layer filament sequence' = Customize: lightest/translucent color FIRST, black LAST.",
                "Enable Arachne wall generator and Elephant Foot Compensation = 0.15-0.20 mm; keep XY strokes >= 0.6 mm.",
            ])
            return StrategyRecommendation(
                strategy="face_down_flush",
                reason=(
                    f"Planar single-face graphic fits bed with only {flush_cost.total_swaps} swaps "
                    f"(~{flush_cost.purge_waste_tuned_g:.1f} g tuned purge, +{flush_cost.extra_swap_time_min:.0f} min)."
                ),
                recommended_color_depth_mm=recommended_depth,
                cost_estimate=flush_cost,
                dfm_checklist=dfm,
                warnings=warnings,
            )

    # Non-planar or multi-layer relief / 3D multi-color: check reversal thresholds
    cost = estimate_ams_cost(
        colored_layers=colored_layers,
        colors_per_layer=n_colors,
        purge_multiplier=profile.purge_multiplier,
        swap_time_sec=profile.swap_time_sec,
        model_mass_g=model_mass_g * max(1, int(batch_copies)),
    )
    effective_waste_ratio = cost.waste_ratio_vs_model or 0.0

    if cost.total_swaps > 150 or (effective_waste_ratio > 1.0 and batch_copies <= 1):
        warnings.append(
            f"AMS same-layer threshold exceeded: {cost.total_swaps} swaps (>150) or "
            f"waste ratio {effective_waste_ratio:.2f}x (>1.0x single-unit mass)."
        )
        return StrategyRecommendation(
            strategy="physical_split",
            reason="AMS same-layer swap count or purge waste exceeds single-unit threshold; split into mono-color parts or flatten graphic face-down.",
            recommended_color_depth_mm=None,
            cost_estimate=cost,
            dfm_checklist=dfm,
            warnings=warnings,
        )

    strat = "relief_2_5d" if colored_zone_height_mm <= 4.5 else "ams_3d_multicolor"
    dfm.append("Place highest-swap color zone as close to the build plate as possible to minimize prime tower height.")
    return StrategyRecommendation(
        strategy=strat,
        reason=(
            f"Within AMS budget ({cost.total_swaps} swaps, ~{cost.purge_waste_tuned_g:.1f} g tuned purge, "
            f"+{cost.extra_swap_time_min:.0f} min)."
        ),
        recommended_color_depth_mm=colored_zone_height_mm,
        cost_estimate=cost,
        dfm_checklist=dfm,
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Pure-Python STL Reader & Multi-Part Assembly `.3mf` Writer
# ---------------------------------------------------------------------------

@dataclass
class MeshPart:
    """Single watertight sub-mesh belonging to a multi-color `.3mf` assembly."""

    name: str
    extruder: int  # 1-based AMS slot (1..N)
    vertices: list[tuple[float, float, float]]
    triangles: list[tuple[int, int, int]]


def read_stl_mesh(stl_path: Path | str, *, name: str | None = None, extruder: int = 1) -> MeshPart:
    """Read binary or ASCII STL into indexed vertices and triangles (deduplicated at 1e-5 mm)."""
    path = Path(stl_path)
    data = path.read_bytes()
    vert_map: dict[tuple[int, int, int], int] = {}
    vertices: list[tuple[float, float, float]] = []
    triangles: list[tuple[int, int, int]] = []

    def _add_vertex(x: float, y: float, z: float) -> int:
        key = (int(round(x * 100000.0)), int(round(y * 100000.0)), int(round(z * 100000.0)))
        idx = vert_map.get(key)
        if idx is None:
            idx = len(vertices)
            vert_map[key] = idx
            vertices.append((round(x, 5), round(y, 5), round(z, 5)))
        return idx

    is_binary = len(data) >= 84 and 84 + struct.unpack("<I", data[80:84])[0] * 50 == len(data)
    if is_binary:
        tri_count = struct.unpack("<I", data[80:84])[0]
        offset = 84
        for _ in range(tri_count):
            vals = struct.unpack_from("<12fH", data, offset)
            offset += 50
            i0 = _add_vertex(vals[3], vals[4], vals[5])
            i1 = _add_vertex(vals[6], vals[7], vals[8])
            i2 = _add_vertex(vals[9], vals[10], vals[11])
            if i0 != i1 and i1 != i2 and i2 != i0:
                triangles.append((i0, i1, i2))
    else:
        text = data.decode("utf-8", errors="ignore")
        tri: list[int] = []
        for line in text.splitlines():
            parts = line.strip().split()
            if len(parts) == 4 and parts[0].lower() == "vertex":
                tri.append(_add_vertex(float(parts[1]), float(parts[2]), float(parts[3])))
                if len(tri) == 3:
                    if tri[0] != tri[1] and tri[1] != tri[2] and tri[2] != tri[0]:
                        triangles.append((tri[0], tri[1], tri[2]))
                    tri = []

    if not triangles:
        raise ValueError(f"STL contains no valid triangles: {path}")

    return MeshPart(
        name=name or path.stem,
        extruder=max(1, int(extruder)),
        vertices=vertices,
        triangles=triangles,
    )


def _compute_combined_bbox(parts: Sequence[MeshPart]) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    min_x = min_y = min_z = float("inf")
    max_x = max_y = max_z = -float("inf")
    for p in parts:
        for x, y, z in p.vertices:
            if x < min_x:
                min_x = x
            if y < min_y:
                min_y = y
            if z < min_z:
                min_z = z
            if x > max_x:
                max_x = x
            if y > max_y:
                max_y = y
            if z > max_z:
                max_z = z
    return (min_x, min_y, min_z), (max_x, max_y, max_z)


def _build_content_types_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
        '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
        '  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
        '  <Default Extension="config" ContentType="text/xml"/>\n'
        '  <Default Extension="json" ContentType="application/json"/>\n'
        '</Types>\n'
    )


def _build_root_rels_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '  <Relationship Target="/3D/3dmodel.model" Id="rel-1" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n'
        '</Relationships>\n'
    )


def _build_3dmodel_xml(
    parts: Sequence[MeshPart],
    spools: Sequence[SpoolSlot],
    *,
    assembly_name: str,
    assembly_id: int,
    bed_xy_mm: tuple[float, float],
    center_on_bed: bool = True,
    application_tag: str = "BambuStudio-02.06.00.51",
) -> str:
    bmin, bmax = _compute_combined_bbox(parts)
    if center_on_bed:
        cx = (bmin[0] + bmax[0]) * 0.5
        cy = (bmin[1] + bmax[1]) * 0.5
        tx = round(bed_xy_mm[0] * 0.5 - cx, 4)
        ty = round(bed_xy_mm[1] * 0.5 - cy, 4)
        tz = round(-bmin[2], 4)
    else:
        tx, ty, tz = 0.0, 0.0, 0.0

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<model unit="millimeter" xml:lang="en-US" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
        'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021">',
        f'  <metadata name="Application">{_xml_escape(application_tag)}</metadata>',
        '  <metadata name="BambuStudio:3mfVersion">1</metadata>',
        f'  <metadata name="Title">{_xml_escape(assembly_name)}</metadata>',
        '  <resources>',
        '    <basematerials id="1">',
    ]

    for sp in spools:
        sp_name = sp.name or f"Slot {sp.slot} ({sp.material})"
        lines.append(
            f'      <base name="{_xml_escape(sp_name)}" displaycolor="{sp.normalized_hex()}FF"/>'
        )
    lines.append('    </basematerials>')

    # Sub-mesh objects start at object id=2 (id=1 is basematerials)
    for idx, part in enumerate(parts, start=2):
        mat_idx = max(0, min(len(spools) - 1, part.extruder - 1))
        lines.append(
            f'    <object id="{idx}" type="model" name="{_xml_escape(part.name)}" '
            f'pid="1" pindex="{mat_idx}">'
        )
        lines.append('      <mesh>')
        lines.append('        <vertices>')
        for x, y, z in part.vertices:
            lines.append(f'          <vertex x="{x:g}" y="{y:g}" z="{z:g}"/>')
        lines.append('        </vertices>')
        lines.append('        <triangles>')
        for v1, v2, v3 in part.triangles:
            lines.append(f'          <triangle v1="{v1}" v2="{v2}" v3="{v3}"/>')
        lines.append('        </triangles>')
        lines.append('      </mesh>')
        lines.append('    </object>')

    # Single composite assembly object locks all sub-parts in exact relative coordinates
    lines.append(f'    <object id="{assembly_id}" type="model" name="{_xml_escape(assembly_name)}">')
    lines.append('      <components>')
    for idx in range(2, 2 + len(parts)):
        lines.append(f'        <component objectid="{idx}" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>')
    lines.append('      </components>')
    lines.append('    </object>')
    lines.append('  </resources>')
    lines.append('  <build>')
    lines.append(
        f'    <item objectid="{assembly_id}" transform="1 0 0 0 1 0 0 0 1 {tx:g} {ty:g} {tz:g}"/>'
    )
    lines.append('  </build>')
    lines.append('</model>')
    return "\n".join(lines) + "\n"


def _build_model_settings_xml(
    parts: Sequence[MeshPart],
    *,
    assembly_name: str,
    assembly_id: int,
    plate_name: str = "Plate 1",
) -> str:
    root_extruder = parts[0].extruder if parts else 1
    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<config>',
        f'  <object id="{assembly_id}">',
        f'    <metadata key="name" value="{_xml_escape(assembly_name)}"/>',
        f'    <metadata key="extruder" value="{root_extruder}"/>',
    ]
    for idx, part in enumerate(parts, start=2):
        lines.extend([
            f'    <part id="{idx}" subtype="normal_part">',
            f'      <metadata key="name" value="{_xml_escape(part.name)}"/>',
            f'      <metadata key="extruder" value="{part.extruder}"/>',
            '    </part>',
        ])
    lines.extend([
        '  </object>',
        '  <plate>',
        '    <metadata key="plater_id" value="1"/>',
        f'    <metadata key="plater_name" value="{_xml_escape(plate_name)}"/>',
        '    <metadata key="gcode_file" value=""/>',
        '  </plate>',
        '</config>',
    ])
    return "\n".join(lines) + "\n"


def _build_project_settings_json(profile: PrinterProfile, spools: Sequence[SpoolSlot]) -> str:
    """Build 0-based parallel filament arrays for Bambu Studio / OrcaSlicer."""
    payload = {
        "printer_model": profile.printer_model,
        "printer_variant": profile.printer_variant,
        "filament_colour": [sp.normalized_hex() for sp in spools],
        "filament_type": [sp.material.upper() for sp in spools],
        "filament_settings_id": [sp.filament_settings_id for sp in spools],
        "filament_ids": [sp.filament_id for sp in spools],
        "filament_density": [
            f"{MATERIAL_DENSITY_G_CM3.get(sp.material.upper(), PLA_DENSITY_G_CM3):.2f}"
            for sp in spools
        ],
        "filament_diameter": ["1.75" for _ in spools],
        "flush_multiplier": f"{profile.purge_multiplier:.2f}",
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def export_multicolor_3mf(
    parts: Sequence[MeshPart],
    out_path: Path | str,
    *,
    profile: PrinterProfile = BAMBU_A1_AMS_LITE_DEFAULT,
    assembly_name: str = "MulticolorAssembly",
    plate_name: str = "Plate 1",
    center_on_bed: bool = True,
) -> dict[str, Any]:
    """Write a Bambu Studio / OrcaSlicer native multi-color assembly `.3mf` file."""
    if not parts:
        raise ValueError("export_multicolor_3mf requires at least one MeshPart.")

    max_extruder = max(p.extruder for p in parts)
    spools = list(profile.spools)
    while len(spools) < max_extruder:
        slot_num = len(spools) + 1
        spools.append(SpoolSlot(slot=slot_num, material="PLA", color_hex="#CCCCCC", name=f"Slot {slot_num}"))

    assembly_id = 2 + len(parts)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    content_types = _build_content_types_xml()
    rels = _build_root_rels_xml()
    model_xml = _build_3dmodel_xml(
        parts,
        spools,
        assembly_name=assembly_name,
        assembly_id=assembly_id,
        bed_xy_mm=(profile.bed_xyz_mm[0], profile.bed_xyz_mm[1]),
        center_on_bed=center_on_bed,
    )
    model_settings = _build_model_settings_xml(
        parts,
        assembly_name=assembly_name,
        assembly_id=assembly_id,
        plate_name=plate_name,
    )
    project_settings = _build_project_settings_json(profile, spools)

    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("3D/3dmodel.model", model_xml)
        zf.writestr("Metadata/model_settings.config", model_settings)
        zf.writestr("Metadata/project_settings.config", project_settings)

    bmin, bmax = _compute_combined_bbox(parts)
    size_xyz = tuple(round(bmax[i] - bmin[i], 3) for i in range(3))
    used_slots = sorted({p.extruder for p in parts})

    return {
        "ok": True,
        "output_3mf": str(out),
        "assembly_name": assembly_name,
        "printer_model": profile.printer_model,
        "part_count": len(parts),
        "total_triangles": sum(len(p.triangles) for p in parts),
        "used_extruder_slots_1based": used_slots,
        "size_xyz_mm": list(size_xyz),
        "fits_bed": (
            size_xyz[0] <= profile.bed_xyz_mm[0]
            and size_xyz[1] <= profile.bed_xyz_mm[1]
            and size_xyz[2] <= profile.bed_xyz_mm[2]
        ),
    }


def _parse_part_arg(spec: str) -> tuple[str, Path, int]:
    """Parse CLI `--part name=path/to/file.stl:slot`."""
    if "=" not in spec or ":" not in spec:
        raise ValueError(f"Invalid --part spec '{spec}'; expected 'name=path.stl:slot'.")
    name, rest = spec.split("=", 1)
    path_str, slot_str = rest.rsplit(":", 1)
    return name.strip(), Path(path_str.strip()), int(slot_str.strip())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Multi-Color .3mf Assembly Exporter & Strategy Router (RES-0028)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    exp = sub.add_parser("export", help="Pack co-registered STLs into one multi-color assembly .3mf")
    exp.add_argument("--out", required=True, help="Output .3mf path")
    exp.add_argument("--part", action="append", required=True, help="Sub-part spec: name=path.stl:slot (1-based)")
    exp.add_argument("--assembly-name", default="MulticolorAssembly", help="Root assembly name")
    exp.add_argument("--printer", default="Bambu Lab A1", help="Printer model string")
    exp.add_argument("--colors", default="", help="Comma-separated hex colors for slots 1..N")

    rec = sub.add_parser("recommend", help="Recommend multi-color FDM strategy and estimate AMS cost")
    rec.add_argument("--colors", type=int, required=True, help="Number of colors in design")
    rec.add_argument("--size", required=True, help="Part size X,Y,Z in mm (e.g. 240,240,26)")
    rec.add_argument("--mass-g", type=float, required=True, help="Estimated part mass in grams")
    rec.add_argument("--colored-height-mm", type=float, default=0.6, help="Height of multi-color zone in mm")
    rec.add_argument("--layer-height-mm", type=float, default=0.2, help="Layer height in mm")
    rec.add_argument("--z-only", action="store_true", help="Colors separated strictly by Z height")
    rec.add_argument("--non-planar", action="store_true", help="Graphic is NOT planar on a single bed-facing plane")
    rec.add_argument("--translucent", action="store_true", help="Design uses translucent filament")
    rec.add_argument("--capability", default="ams_lite_4", help="Printer multi-color capability")
    rec.add_argument("--max-slots", type=int, default=4, help="Max hardware filament slots")

    args = parser.parse_args(argv)
    if args.cmd == "export":
        spools = list(BAMBU_A1_AMS_LITE_DEFAULT.spools)
        if args.colors:
            hexes = [c.strip() for c in args.colors.split(",") if c.strip()]
            spools = [
                SpoolSlot(slot=i, material="PLA", color_hex=hx, name=f"Slot {i}")
                for i, hx in enumerate(hexes, start=1)
            ]
        profile = PrinterProfile(printer_model=args.printer, spools=tuple(spools), max_slots=max(4, len(spools)))
        parts = []
        for spec in args.part:
            name, path, slot = _parse_part_arg(spec)
            parts.append(read_stl_mesh(path, name=name, extruder=slot))
        res = export_multicolor_3mf(parts, args.out, profile=profile, assembly_name=args.assembly_name)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "recommend":
        dims = tuple(float(v) for v in args.size.split(","))
        if len(dims) != 3:
            raise SystemExit("--size must be X,Y,Z in mm")
        profile = PrinterProfile(multicolor_capability=args.capability, max_slots=args.max_slots)
        res = recommend_multicolor_strategy(
            profile,
            num_colors=args.colors,
            part_xyz_mm=(dims[0], dims[1], dims[2]),
            model_mass_g=args.mass_g,
            colors_strictly_by_z=args.z_only,
            graphic_is_planar_single_face=not args.non_planar,
            colored_zone_height_mm=args.colored_height_mm,
            layer_height_mm=args.layer_height_mm,
            has_translucent_color=args.translucent,
        )
        print(json.dumps(asdict(res), indent=2, ensure_ascii=False))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
