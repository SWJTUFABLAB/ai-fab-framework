#!/usr/bin/env python3
"""Zero-Dependency Multi-Color `.3mf` Assembly Exporter, Printer Preset Catalog & Strategy Router (RES-0028 / RES-0029).

Provides three deterministic Stage 0 / Stage 3 capabilities using Python stdlib only:
  1. `PrinterProfile`, `SpoolSlot` & `PRINTER_PRESETS` (22 mainstream & 2025-2026 printers across
     Bambu Lab, Prusa, Creality, Anycubic, QIDI, Flashforge, Elegoo, Snapmaker, Voron, Sovol)
     with `get_printer_profile()` alias resolution.
  2. `estimate_ams_cost()` & `recommend_multicolor_strategy()`: Quantitative single-nozzle /
     dual-nozzle / toolchanger cost model + deterministic multi-color FDM routing tree
     (`face_down_flush`, `m400_layer_swap`, `relief_2_5d`, `ams_3d_multicolor`,
     `physical_split`, `multi_nozzle`), dual-nozzle overlap checking (e.g. H2D 300 mm X),
     open-frame engineering material guards, and accurate per-firmware pause G-code
     (`M400 U1`, `M25`, `PAUSE`, `M600`).
  3. `export_multicolor_3mf()`: Packs multiple co-registered watertight STL meshes into a
     single multi-part assembly `.3mf` with inline `<mesh>` objects, single `<build><item>`,
     `Metadata/model_settings.config` (`bambu_bbs` family: Bambu/Orca/Creality/Anycubic/QIDI/
     Flashforge/Elegoo/Snapmaker) and optional `Metadata/Slic3r_PE_model.config`
     (`prusa_slic3rpe` / `dual` dialect for PrusaSlicer).

Usage:
    python3 tools/fab_cad/export_multicolor_3mf.py list-printers
    python3 tools/fab_cad/export_multicolor_3mf.py recommend --preset h2d --colors 4 --size 240,240,26 --mass-g 214
    python3 tools/fab_cad/export_multicolor_3mf.py export --preset a1 --out sword.3mf --part base=base.stl:1 --part blue=blue.stl:3
"""

from __future__ import annotations

import argparse
import json
import math
import struct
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
    "PA": 1.14,
    "PC": 1.20,
}

ENCLOSURE_REQUIRED_MATERIALS = frozenset({"ABS", "ASA", "PA", "PA-CF", "PAHT-CF", "PPA-CF", "PC", "PPS", "PPS-CF"})

# Representative transition purge volumes (mm^3) at multiplier 1.00 (RES-0028 §3.1)
DEFAULT_AVG_FLUSH_MM3_PER_SWAP = 392.0
DEFAULT_PRIME_VOLUME_MM3_PER_SWAP = 45.0


@dataclass(frozen=True)
class SpoolSlot:
    """1-based physical spool slot on an AMS / AMS lite / CFS / ACE / QIDI Box / MMU / toolchanger."""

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


DEFAULT_4COLOR_SPOOLS: tuple[SpoolSlot, ...] = (
    SpoolSlot(slot=1, material="PLA", color_hex="#181818", opacity="opaque", name="Black"),
    SpoolSlot(slot=2, material="PLA", color_hex="#8E949E", opacity="opaque", name="Grey"),
    SpoolSlot(slot=3, material="PLA", color_hex="#33A8FF", opacity="translucent", name="Translucent Blue"),
    SpoolSlot(slot=4, material="PLA", color_hex="#F2F6FA", opacity="translucent", name="Translucent White"),
)


@dataclass(frozen=True)
class PrinterProfile:
    """Minimal-but-complete Stage 0 3D printer capability profile (RES-0028 & RES-0029)."""

    printer_model: str = "Bambu Lab A1"
    printer_variant: str = "0.4"
    brand: str = "Bambu Lab"
    kinematics: str = "bed_slinger"  # bed_slinger | corexy
    enclosed: bool = False
    active_chamber_temp_c: int = 0  # 0 = passive or open
    bed_xyz_mm: tuple[float, float, float] = (256.0, 256.0, 256.0)
    dual_nozzle_bed_xyz_mm: tuple[float, float, float] | None = None
    nozzle_mm: float = 0.4
    build_plate: str = "textured_pei"  # textured_pei | smooth_pei | cool_plate
    multicolor_capability: str = "ams_lite_4"  # none | manual_m600 | ams_lite_4 | ams_4 | ams_multi | cfs | ace_pro | qidi_box | ifs_4 | canvas_4 | mmu3 | mmu_diy | dual_nozzle | toolchanger
    max_slots: int = 4
    slicer_preference: str = "bambu"  # bambu | orca | prusa | creality | anycubic | qidi | elegoo | flashforge | snapmaker
    three_mf_dialect: str = "bambu_bbs"  # bambu_bbs | prusa_slic3rpe | dual
    pause_gcode: str = "M400 U1"  # M400 U1 | M600 | M25 | PAUSE
    purge_multiplier: float = 0.7
    swap_time_sec: float = 60.0
    exclusion_note: str = ""
    spools: tuple[SpoolSlot, ...] = DEFAULT_4COLOR_SPOOLS


# ---------------------------------------------------------------------------
# 2025-2026 Mainstream & Popular 3D Printer Preset Catalog (RES-0029)
# ---------------------------------------------------------------------------

PRINTER_PRESETS: dict[str, PrinterProfile] = {
    "bambu-a1-mini": PrinterProfile(
        printer_model="Bambu Lab A1 mini",
        brand="Bambu Lab",
        kinematics="bed_slinger",
        enclosed=False,
        bed_xyz_mm=(180.0, 180.0, 180.0),
        multicolor_capability="ams_lite_4",
        max_slots=4,
        slicer_preference="bambu",
        three_mf_dialect="bambu_bbs",
        pause_gcode="M400 U1",
        swap_time_sec=60.0,
        exclusion_note="AMS lite open-air spools; 80 C bed cap (PLA/PETG/TPU only).",
    ),
    "bambu-a1": PrinterProfile(
        printer_model="Bambu Lab A1",
        brand="Bambu Lab",
        kinematics="bed_slinger",
        enclosed=False,
        bed_xyz_mm=(256.0, 256.0, 256.0),
        multicolor_capability="ams_lite_4",
        max_slots=4,
        slicer_preference="bambu",
        three_mf_dialect="bambu_bbs",
        pause_gcode="M400 U1",
        swap_time_sec=60.0,
        exclusion_note="AMS lite open-air spools; 1 AMS lite ceiling (4 slots max).",
    ),
    "bambu-p1s": PrinterProfile(
        printer_model="Bambu Lab P1S",
        brand="Bambu Lab",
        kinematics="corexy",
        enclosed=True,
        bed_xyz_mm=(256.0, 256.0, 256.0),
        multicolor_capability="ams_multi",
        max_slots=16,
        slicer_preference="bambu",
        three_mf_dialect="bambu_bbs",
        pause_gcode="M400 U1",
        swap_time_sec=90.0,
        exclusion_note="Front-left 18x28 mm cutter exclusion zone; passive enclosure.",
    ),
    "bambu-p2s": PrinterProfile(
        printer_model="Bambu Lab P2S",
        brand="Bambu Lab",
        kinematics="corexy",
        enclosed=True,
        bed_xyz_mm=(256.0, 256.0, 256.0),
        multicolor_capability="ams_multi",
        max_slots=20,
        slicer_preference="bambu",
        three_mf_dialect="bambu_bbs",
        pause_gcode="M400 U1",
        swap_time_sec=75.0,
        exclusion_note="Stock hardened steel nozzle; up to 4x AMS 2 Pro + 4x AMS HT (20 slots).",
    ),
    "bambu-p3c": PrinterProfile(
        printer_model="Bambu Lab P3C",
        brand="Bambu Lab",
        kinematics="corexy",
        enclosed=True,
        active_chamber_temp_c=0,
        bed_xyz_mm=(256.0, 256.0, 260.0),
        multicolor_capability="toolchanger",
        max_slots=7,
        slicer_preference="bambu",
        three_mf_dialect="bambu_bbs",
        pause_gcode="M400 U1",
        swap_time_sec=6.0,
        exclusion_note="Swaptek 7-slot toolchanger (5x 0.4 mm included, 3.4 s swap / ~0.038 g purge); passive enclosure (300 C nozzle / 110 C bed); manual AMS 3P loading; optional 75 C 2-slot dryer & 2.85 mm TPU 75A tool.",
    ),
    "bambu-h2d": PrinterProfile(
        printer_model="Bambu Lab H2D",
        brand="Bambu Lab",
        kinematics="corexy",
        enclosed=True,
        active_chamber_temp_c=65,
        bed_xyz_mm=(325.0, 320.0, 325.0),
        dual_nozzle_bed_xyz_mm=(300.0, 320.0, 320.0),
        multicolor_capability="dual_nozzle",
        max_slots=16,
        slicer_preference="bambu",
        three_mf_dialect="bambu_bbs",
        pause_gcode="M400 U1",
        swap_time_sec=18.0,
        exclusion_note="Dual-nozzle overlap zone is 300x320x320 mm (conservative Z); 65 C active chamber.",
    ),
    "bambu-h2c": PrinterProfile(
        printer_model="Bambu Lab H2C",
        brand="Bambu Lab",
        kinematics="corexy",
        enclosed=True,
        active_chamber_temp_c=65,
        bed_xyz_mm=(325.0, 320.0, 325.0),
        dual_nozzle_bed_xyz_mm=(300.0, 320.0, 325.0),
        multicolor_capability="toolchanger",
        max_slots=7,
        slicer_preference="bambu",
        three_mf_dialect="bambu_bbs",
        pause_gcode="M400 U1",
        swap_time_sec=40.0,
        exclusion_note="Vortek 7-nozzle hotend swap rack (right X=305 mm); minimal purge within rack.",
    ),
    "bambu-h3c": PrinterProfile(
        printer_model="Bambu Lab H3C",
        brand="Bambu Lab",
        kinematics="corexy",
        enclosed=True,
        active_chamber_temp_c=65,
        bed_xyz_mm=(330.0, 320.0, 325.0),
        multicolor_capability="toolchanger",
        max_slots=9,
        slicer_preference="bambu",
        three_mf_dialect="bambu_bbs",
        pause_gcode="M400 U1",
        swap_time_sec=6.0,
        exclusion_note="Swaptek 9-toolhead changer (3.4 s swap / ~0.038 g purge); slot 8 ships 2.85 mm TPU tool.",
    ),
    "prusa-mk4s-mmu3": PrinterProfile(
        printer_model="Original Prusa MK4S MMU3",
        brand="Prusa Research",
        kinematics="bed_slinger",
        enclosed=False,
        bed_xyz_mm=(250.0, 210.0, 220.0),
        multicolor_capability="mmu3",
        max_slots=5,
        slicer_preference="prusa",
        three_mf_dialect="dual",
        pause_gcode="M600",
        purge_multiplier=0.5,
        swap_time_sec=45.0,
        exclusion_note="Uses PrusaSlicer Slic3r_PE_model.config; standard nozzle preferred over HF for MMU3 tip-forming.",
    ),
    "prusa-core-one-indx": PrinterProfile(
        printer_model="Prusa CORE One+ INDX",
        brand="Prusa Research",
        kinematics="corexy",
        enclosed=True,
        active_chamber_temp_c=55,
        bed_xyz_mm=(250.0, 220.0, 270.0),
        multicolor_capability="toolchanger",
        max_slots=8,
        slicer_preference="prusa",
        three_mf_dialect="dual",
        pause_gcode="M600",
        swap_time_sec=14.0,
        exclusion_note="Bondtech INDX 4/8 passive induction nozzles (~12-14 s swap, near-zero purge); 55 C active chamber.",
    ),
    "prusa-xl-5": PrinterProfile(
        printer_model="Original Prusa XL 5-Head",
        brand="Prusa Research",
        kinematics="corexy",
        enclosed=False,
        bed_xyz_mm=(360.0, 360.0, 360.0),
        multicolor_capability="toolchanger",
        max_slots=5,
        slicer_preference="prusa",
        three_mf_dialect="dual",
        pause_gcode="M600",
        swap_time_sec=10.0,
        exclusion_note="5 independent Nextruder toolheads (~10 s swap, zero cross-contamination); optional enclosure for ABS/PC.",
    ),
    "creality-k2-plus": PrinterProfile(
        printer_model="Creality K2 Plus",
        brand="Creality",
        kinematics="corexy",
        enclosed=True,
        active_chamber_temp_c=60,
        bed_xyz_mm=(350.0, 350.0, 350.0),
        multicolor_capability="cfs",
        max_slots=16,
        slicer_preference="creality",
        three_mf_dialect="bambu_bbs",
        pause_gcode="PAUSE",
        swap_time_sec=75.0,
        exclusion_note="CFS/CFS 2 (no TPU in CFS; CFS 2 rigid plastic spools only); 60 C active chamber.",
    ),
    "creality-hi": PrinterProfile(
        printer_model="Creality Hi Combo",
        brand="Creality",
        kinematics="bed_slinger",
        enclosed=False,
        bed_xyz_mm=(260.0, 260.0, 300.0),
        multicolor_capability="cfs",
        max_slots=16,
        slicer_preference="creality",
        three_mf_dialect="bambu_bbs",
        pause_gcode="PAUSE",
        swap_time_sec=75.0,
        exclusion_note="Open-frame bed-slinger with CFS (no TPU in CFS; no CFS 2 support).",
    ),
    "anycubic-kobra-3-v2": PrinterProfile(
        printer_model="Anycubic Kobra 3 V2",
        brand="Anycubic",
        kinematics="bed_slinger",
        enclosed=False,
        bed_xyz_mm=(255.0, 255.0, 260.0),
        multicolor_capability="ace_pro",
        max_slots=8,
        slicer_preference="anycubic",
        three_mf_dialect="bambu_bbs",
        pause_gcode="M600",
        swap_time_sec=56.0,
        exclusion_note="ACE Pro / ACE 2 Pro active drying (55-65 C); external spool required for soft TPU.",
    ),
    "anycubic-kobra-s1": PrinterProfile(
        printer_model="Anycubic Kobra S1 Combo",
        brand="Anycubic",
        kinematics="corexy",
        enclosed=True,
        bed_xyz_mm=(250.0, 250.0, 250.0),
        multicolor_capability="ace_pro",
        max_slots=8,
        slicer_preference="anycubic",
        three_mf_dialect="bambu_bbs",
        pause_gcode="M600",
        swap_time_sec=56.0,
        exclusion_note="Passive enclosure (open door for PLA); ACE Pro / ACE 2 Pro active drying.",
    ),
    "qidi-q2": PrinterProfile(
        printer_model="QIDI Q2",
        brand="QIDI Tech",
        kinematics="corexy",
        enclosed=True,
        active_chamber_temp_c=65,
        bed_xyz_mm=(270.0, 270.0, 256.0),
        multicolor_capability="qidi_box",
        max_slots=16,
        slicer_preference="qidi",
        three_mf_dialect="bambu_bbs",
        pause_gcode="PAUSE",
        swap_time_sec=65.0,
        exclusion_note="QIDI Box 65 C active drying (no cardboard spools, no TPU in Box); 370 C nozzle + 65 C chamber.",
    ),
    "qidi-max4": PrinterProfile(
        printer_model="QIDI Max4",
        brand="QIDI Tech",
        kinematics="corexy",
        enclosed=True,
        active_chamber_temp_c=65,
        bed_xyz_mm=(390.0, 390.0, 340.0),
        multicolor_capability="qidi_box",
        max_slots=16,
        slicer_preference="qidi",
        three_mf_dialect="bambu_bbs",
        pause_gcode="PAUSE",
        swap_time_sec=65.0,
        exclusion_note="390x390x340 mm engineering-grade chamber; QIDI Box swaps are slow (~60-70 s) for heavy multicolor PLA.",
    ),
    "flashforge-ad5x": PrinterProfile(
        printer_model="Flashforge AD5X",
        brand="Flashforge",
        kinematics="corexy",
        enclosed=False,
        bed_xyz_mm=(220.0, 220.0, 220.0),
        multicolor_capability="ifs_4",
        max_slots=4,
        slicer_preference="flashforge",
        three_mf_dialect="bambu_bbs",
        pause_gcode="M25",
        swap_time_sec=75.0,
        exclusion_note="Stock firmware uses M25 (ignores M600) and touchscreen overrides slicer flush multipliers.",
    ),
    "elegoo-cc2": PrinterProfile(
        printer_model="Elegoo Centauri Carbon 2",
        brand="Elegoo",
        kinematics="corexy",
        enclosed=True,
        bed_xyz_mm=(256.0, 256.0, 256.0),
        multicolor_capability="canvas_4",
        max_slots=4,
        slicer_preference="elegoo",
        three_mf_dialect="bambu_bbs",
        pause_gcode="M600",
        swap_time_sec=70.0,
        exclusion_note="CANVAS 4-slot RFID; use M600 (PAUSE/M25 hang on stock fw); steel nozzle attracts embedded magnets.",
    ),
    "snapmaker-u1": PrinterProfile(
        printer_model="Snapmaker U1",
        brand="Snapmaker",
        kinematics="corexy",
        enclosed=False,
        bed_xyz_mm=(270.0, 270.0, 270.0),
        multicolor_capability="toolchanger",
        max_slots=4,
        slicer_preference="snapmaker",
        three_mf_dialect="bambu_bbs",
        pause_gcode="PAUSE",
        swap_time_sec=5.0,
        exclusion_note="4 independent SnapSwap toolheads (<5 s swap, near-zero purge); optional Top Cover adds ABS/ASA/PA/PC.",
    ),
    "voron-2.4-350": PrinterProfile(
        printer_model="Voron 2.4 350",
        brand="Voron Design",
        kinematics="corexy",
        enclosed=True,
        bed_xyz_mm=(350.0, 350.0, 330.0),
        multicolor_capability="mmu_diy",
        max_slots=4,
        slicer_preference="orca",
        three_mf_dialect="dual",
        pause_gcode="PAUSE",
        swap_time_sec=55.0,
        exclusion_note="Klipper + BoxTurtle AFC (4 lanes) or ERCF v2 (6-12+ lanes); 110 C AC bed for ABS/ASA/PA/PC.",
    ),
    "sovol-sv08": PrinterProfile(
        printer_model="Sovol SV08",
        brand="Sovol",
        kinematics="corexy",
        enclosed=False,
        bed_xyz_mm=(350.0, 350.0, 345.0),
        multicolor_capability="none",
        max_slots=1,
        slicer_preference="orca",
        three_mf_dialect="bambu_bbs",
        pause_gcode="PAUSE",
        swap_time_sec=0.0,
        exclusion_note="Open-source Klipper CoreXY; 100 C bed cap (watch ABS edge warp on large prints).",
    ),
}

_PRESET_ALIASES: dict[str, str] = {
    "a1": "bambu-a1",
    "a1-mini": "bambu-a1-mini",
    "a1mini": "bambu-a1-mini",
    "p1s": "bambu-p1s",
    "p2s": "bambu-p2s",
    "p3c": "bambu-p3c",
    "h2d": "bambu-h2d",
    "h2c": "bambu-h2c",
    "h3c": "bambu-h3c",
    "mk4s": "prusa-mk4s-mmu3",
    "core-one": "prusa-core-one-indx",
    "coreone": "prusa-core-one-indx",
    "xl": "prusa-xl-5",
    "prusa-xl": "prusa-xl-5",
    "k2-plus": "creality-k2-plus",
    "k2plus": "creality-k2-plus",
    "hi": "creality-hi",
    "kobra-3": "anycubic-kobra-3-v2",
    "kobra-3-v2": "anycubic-kobra-3-v2",
    "kobra-s1": "anycubic-kobra-s1",
    "q2": "qidi-q2",
    "max4": "qidi-max4",
    "ad5x": "flashforge-ad5x",
    "cc2": "elegoo-cc2",
    "centauri-carbon-2": "elegoo-cc2",
    "u1": "snapmaker-u1",
    "voron": "voron-2.4-350",
    "voron-2.4": "voron-2.4-350",
    "sv08": "sovol-sv08",
}

BAMBU_A1_AMS_LITE_DEFAULT = PRINTER_PRESETS["bambu-a1"]


def get_printer_profile(name_or_alias: str) -> PrinterProfile:
    """Resolve a printer preset key or short alias (case-insensitive) to a PrinterProfile."""
    key = name_or_alias.strip().lower().replace("_", "-").replace(" ", "-")
    canonical = _PRESET_ALIASES.get(key, key)
    if canonical in PRINTER_PRESETS:
        return PRINTER_PRESETS[canonical]
    for k, prof in PRINTER_PRESETS.items():
        if key in k or key in prof.printer_model.lower().replace(" ", "-"):
            return prof
    raise KeyError(
        f"Unknown printer preset '{name_or_alias}'. Available: {', '.join(sorted(PRINTER_PRESETS))}"
    )


@dataclass(frozen=True)
class AmsCostEstimate:
    """Quantitative AMS / AMS lite / CFS / ACE / toolchanger color-change cost estimate."""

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
    """Estimate swap count, purge waste (g), and extra swap time (min)."""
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
    pause_gcode: str = "M400 U1"
    three_mf_dialect: str = "bambu_bbs"
    dfm_checklist: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def recommend_multicolor_strategy(
    profile: PrinterProfile,
    *,
    num_colors: int,
    part_xyz_mm: tuple[float, float, float],
    model_mass_g: float,
    material: str = "PLA",
    colors_strictly_by_z: bool = False,
    graphic_is_planar_single_face: bool = True,
    colored_zone_height_mm: float = 0.6,
    layer_height_mm: float = 0.2,
    has_translucent_color: bool = False,
    batch_copies: int = 1,
) -> StrategyRecommendation:
    """Route a multi-color FDM job to the optimal manufacturing strategy (RES-0028 & RES-0029)."""
    n_colors = max(1, int(num_colors))
    effective_bed = (
        profile.dual_nozzle_bed_xyz_mm
        if (n_colors > 1 and profile.dual_nozzle_bed_xyz_mm is not None)
        else profile.bed_xyz_mm
    )
    bx, by, bz = effective_bed
    px, py, pz = part_xyz_mm
    colored_layers = max(1, int(math.ceil(max(0.0, colored_zone_height_mm) / max(0.05, layer_height_mm))))
    dfm: list[str] = []
    warnings: list[str] = []

    mat_upper = material.upper()
    if mat_upper in ENCLOSURE_REQUIRED_MATERIALS and not profile.enclosed:
        warnings.append(
            f"Material '{mat_upper}' is warp/fume-prone on open-frame {profile.printer_model}; "
            "use an enclosed/heated-chamber printer or switch to PLA/PETG."
        )

    if profile.exclusion_note:
        dfm.append(f"Printer note ({profile.printer_model}): {profile.exclusion_note}")

    if has_translucent_color:
        dfm.append("Disable 'Flush into objects' infill' (prevents dark purge showing through translucent walls).")
        dfm.append("Use >= 0.80 mm (4 layers) translucent diffuser depth and >= 3 opaque black walls (1.26 mm) to block LED bleed.")

    # 1. Build volume hard ceiling (including dual-nozzle overlap for H2D/H2C)
    if px > bx or py > by or pz > bz:
        cost = estimate_ams_cost(colored_layers=0, colors_per_layer=1, material=mat_upper, model_mass_g=model_mass_g)
        warnings.append(
            f"Part ({px:.1f}x{py:.1f}x{pz:.1f} mm) exceeds {profile.printer_model} usable bed "
            f"({bx:.0f}x{by:.0f}x{bz:.0f} mm)."
        )
        return StrategyRecommendation(
            strategy="physical_split",
            reason="Part exceeds usable printer build volume; split into interlocked sub-assemblies.",
            recommended_color_depth_mm=None,
            cost_estimate=cost,
            pause_gcode=profile.pause_gcode,
            three_mf_dialect=profile.three_mf_dialect,
            dfm_checklist=dfm,
            warnings=warnings,
        )

    # 2. Strictly Z-tiered colors -> firmware-accurate layer pause (zero same-layer waste)
    if colors_strictly_by_z:
        cost = estimate_ams_cost(
            colored_layers=0,
            colors_per_layer=1,
            extra_transition_swaps=max(0, n_colors - 1),
            purge_multiplier=profile.purge_multiplier,
            swap_time_sec=profile.swap_time_sec,
            material=mat_upper,
            model_mass_g=model_mass_g,
        )
        dfm.append(
            f"Use layer-boundary filament change ({profile.pause_gcode} for manual pause on "
            f"{profile.printer_model}, or automatic by-layer swap with Prime Tower OFF)."
        )
        return StrategyRecommendation(
            strategy="m400_layer_swap",
            reason=f"All color boundaries are strictly horizontal in Z; layer-based swap ({profile.pause_gcode}) eliminates same-layer purge waste.",
            recommended_color_depth_mm=colored_zone_height_mm,
            cost_estimate=cost,
            pause_gcode=profile.pause_gcode,
            three_mf_dialect=profile.three_mf_dialect,
            dfm_checklist=dfm,
            warnings=warnings,
        )

    # 3. Printer lacks automated multi-color hardware
    if profile.multicolor_capability in ("none", "manual_m600"):
        cost = estimate_ams_cost(colored_layers=0, colors_per_layer=1, material=mat_upper, model_mass_g=model_mass_g)
        warnings.append(f"Printer capability '{profile.multicolor_capability}' cannot print same-layer multi-color automatically.")
        return StrategyRecommendation(
            strategy="physical_split",
            reason="Printer has no automated multi-color changer; split into separate mono-color parts with >= 0.20 mm assembly clearance.",
            recommended_color_depth_mm=None,
            cost_estimate=cost,
            pause_gcode=profile.pause_gcode,
            three_mf_dialect=profile.three_mf_dialect,
            dfm_checklist=dfm,
            warnings=warnings,
        )

    # 4. Color count exceeds hardware slot ceiling
    if n_colors > profile.max_slots:
        cost = estimate_ams_cost(colored_layers=0, colors_per_layer=1, material=mat_upper, model_mass_g=model_mass_g)
        warnings.append(
            f"Design uses {n_colors} colors, exceeding {profile.printer_model} ceiling of {profile.max_slots} slots."
        )
        return StrategyRecommendation(
            strategy="physical_split",
            reason=f"Color count ({n_colors}) exceeds hardware slots ({profile.max_slots}); reduce palette or split extra colors.",
            recommended_color_depth_mm=None,
            cost_estimate=cost,
            pause_gcode=profile.pause_gcode,
            three_mf_dialect=profile.three_mf_dialect,
            dfm_checklist=dfm,
            warnings=warnings,
        )

    # 5. Toolchanger / dual-nozzle (when n_colors <= 2 on dual_nozzle, or <= max_slots on toolchanger)
    if profile.multicolor_capability == "toolchanger" or (
        profile.multicolor_capability == "dual_nozzle" and n_colors <= 2
    ):
        swap_s = max(3.5, profile.swap_time_sec)
        cost = estimate_ams_cost(
            colored_layers=colored_layers,
            colors_per_layer=n_colors,
            avg_flush_mm3_per_swap=30.0,
            purge_multiplier=1.0,
            swap_time_sec=swap_s,
            swap_time_upper_sec=round(swap_s * 1.35, 1),
            material=mat_upper,
            model_mass_g=model_mass_g,
        )
        return StrategyRecommendation(
            strategy="multi_nozzle",
            reason=(
                f"{profile.printer_model} ({profile.multicolor_capability}) switches heads in ~{swap_s:.0f} s "
                "with near-zero purge waste."
            ),
            recommended_color_depth_mm=colored_zone_height_mm,
            cost_estimate=cost,
            pause_gcode=profile.pause_gcode,
            three_mf_dialect=profile.three_mf_dialect,
            dfm_checklist=dfm,
            warnings=warnings,
        )

    # 6. Single-nozzle AMS / AMS lite / CFS / ACE Pro / QIDI Box / IFS / CANVAS / MMU3 / DIY MMU
    if graphic_is_planar_single_face:
        recommended_depth = 0.8 if has_translucent_color else 0.6
        flush_layers = max(3, int(math.ceil(recommended_depth / max(0.05, layer_height_mm))))
        flush_cost = estimate_ams_cost(
            colored_layers=flush_layers,
            colors_per_layer=n_colors,
            purge_multiplier=profile.purge_multiplier,
            swap_time_sec=profile.swap_time_sec,
            swap_time_upper_sec=max(profile.swap_time_sec * 1.35, 90.0),
            material=mat_upper,
            model_mass_g=model_mass_g,
        )
        if flush_cost.total_swaps <= 50:
            dfm.extend([
                f"Orient colored face flat onto {profile.build_plate} plate; limit color inlay depth to {recommended_depth:.1f} mm ({flush_layers} layers @ {layer_height_mm:.2f} mm).",
                "Set slicer 'First layer filament sequence' = Customize: lightest/translucent color FIRST, black LAST.",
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
                pause_gcode=profile.pause_gcode,
                three_mf_dialect=profile.three_mf_dialect,
                dfm_checklist=dfm,
                warnings=warnings,
            )

    cost = estimate_ams_cost(
        colored_layers=colored_layers,
        colors_per_layer=n_colors,
        purge_multiplier=profile.purge_multiplier,
        swap_time_sec=profile.swap_time_sec,
        swap_time_upper_sec=max(profile.swap_time_sec * 1.35, 90.0),
        material=mat_upper,
        model_mass_g=model_mass_g * max(1, int(batch_copies)),
    )
    effective_waste_ratio = cost.waste_ratio_vs_model or 0.0

    if cost.total_swaps > 150 or (effective_waste_ratio > 1.0 and batch_copies <= 1):
        warnings.append(
            f"Single-nozzle multi-color threshold exceeded: {cost.total_swaps} swaps (>150) or "
            f"waste ratio {effective_waste_ratio:.2f}x (>1.0x single-unit mass)."
        )
        return StrategyRecommendation(
            strategy="physical_split",
            reason="Same-layer swap count or purge waste exceeds single-unit threshold; split into mono-color parts or flatten graphic face-down.",
            recommended_color_depth_mm=None,
            cost_estimate=cost,
            pause_gcode=profile.pause_gcode,
            three_mf_dialect=profile.three_mf_dialect,
            dfm_checklist=dfm,
            warnings=warnings,
        )

    strat = "relief_2_5d" if colored_zone_height_mm <= 4.5 else "ams_3d_multicolor"
    dfm.append("Place highest-swap color zone as close to the build plate as possible to minimize prime tower height.")
    return StrategyRecommendation(
        strategy=strat,
        reason=(
            f"Within multi-color budget ({cost.total_swaps} swaps, ~{cost.purge_waste_tuned_g:.1f} g tuned purge, "
            f"+{cost.extra_swap_time_min:.0f} min)."
        ),
        recommended_color_depth_mm=colored_zone_height_mm,
        cost_estimate=cost,
        pause_gcode=profile.pause_gcode,
        three_mf_dialect=profile.three_mf_dialect,
        dfm_checklist=dfm,
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Pure-Python STL Reader & Multi-Part Assembly `.3mf` Writer (Bambu/Orca + Prusa)
# ---------------------------------------------------------------------------

@dataclass
class MeshPart:
    """Single watertight sub-mesh belonging to a multi-color `.3mf` assembly."""

    name: str
    extruder: int  # 1-based slot (1..N)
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


@dataclass
class PlateObject:
    """One independent top-level build-plate object (single mesh or co-registered multi-color assembly)."""

    name: str
    parts: list[MeshPart]
    bed_xy_mm: tuple[float, float] | None = None  # optional explicit center (x, y) on bed; None = auto-place
    drop_to_bed: bool = True  # shift min_z -> 0.0


def transform_mesh_part(
    part: MeshPart,
    *,
    rotate_xyz_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    translate_xyz: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> MeshPart:
    """Rotate (Rx -> Ry -> Rz, degrees) and translate a MeshPart, returning a new MeshPart."""
    rx, ry, rz = (math.radians(a) for a in rotate_xyz_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    tx, ty, tz = translate_xyz

    new_verts: list[tuple[float, float, float]] = []
    for x, y, z in part.vertices:
        y1 = y * cx - z * sx
        z1 = y * sx + z * cx
        x1 = x
        x2 = x1 * cy + z1 * sy
        z2 = -x1 * sy + z1 * cy
        y2 = y1
        x3 = x2 * cz - y2 * sz
        y3 = x2 * sz + y2 * cz
        z3 = z2
        new_verts.append((round(x3 + tx, 5), round(y3 + ty, 5), round(z3 + tz, 5)))
    return MeshPart(
        name=part.name,
        extruder=part.extruder,
        vertices=new_verts,
        triangles=list(part.triangles),
    )


def _rasterize_xy_footprint(
    parts: Sequence[MeshPart],
    *,
    cell_mm: float = 2.0,
) -> tuple[tuple[float, float, float], tuple[float, float, float], set[tuple[int, int]]]:
    """Rasterize XY triangle projections of parts into relative integer grid cells around bmin."""
    bmin, bmax = _compute_combined_bbox(parts)
    x0, y0 = bmin[0], bmin[1]
    cells: set[tuple[int, int]] = set()
    inv = 1.0 / cell_mm
    for p in parts:
        verts = p.vertices
        for i0, i1, i2 in p.triangles:
            ax, ay = verts[i0][0], verts[i0][1]
            bx, by = verts[i1][0], verts[i1][1]
            cx, cy = verts[i2][0], verts[i2][1]
            gx0 = int(math.floor((min(ax, bx, cx) - x0) * inv))
            gx1 = int(math.floor((max(ax, bx, cx) - x0) * inv))
            gy0 = int(math.floor((min(ay, by, cy) - y0) * inv))
            gy1 = int(math.floor((max(ay, by, cy) - y0) * inv))
            if (gx1 - gx0 + 1) * (gy1 - gy0 + 1) <= 9:
                for gx in range(gx0, gx1 + 1):
                    for gy in range(gy0, gy1 + 1):
                        cells.add((gx, gy))
            else:
                den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
                if abs(den) < 1e-9:
                    for gx in range(gx0, gx1 + 1):
                        for gy in range(gy0, gy1 + 1):
                            cells.add((gx, gy))
                else:
                    inv_den = 1.0 / den
                    for gx in range(gx0, gx1 + 1):
                        px = x0 + (gx + 0.5) * cell_mm
                        for gy in range(gy0, gy1 + 1):
                            py = y0 + (gy + 0.5) * cell_mm
                            l1 = ((by - cy) * (px - cx) + (cx - bx) * (py - cy)) * inv_den
                            l2 = ((cy - ay) * (px - cx) + (ax - cx) * (py - cy)) * inv_den
                            l3 = 1.0 - l1 - l2
                            if l1 >= -0.05 and l2 >= -0.05 and l3 >= -0.05:
                                cells.add((gx, gy))
    return bmin, bmax, cells


def _dilate_cells(cells: set[tuple[int, int]], radius_cells: int) -> set[tuple[int, int]]:
    if radius_cells <= 0 or not cells:
        return set(cells)
    offsets = [
        (dx, dy)
        for dx in range(-radius_cells, radius_cells + 1)
        for dy in range(-radius_cells, radius_cells + 1)
        if dx * dx + dy * dy <= radius_cells * radius_cells + 1
    ]
    out: set[tuple[int, int]] = set()
    for gx, gy in cells:
        for dx, dy in offsets:
            out.add((gx + dx, gy + dy))
    return out


_BAMBU_BED_TYPE_MAP: dict[str, str] = {
    "textured_pei": "Textured PEI Plate",
    "smooth_pei": "High Temp Plate",
    "high_temp": "High Temp Plate",
    "cool_plate": "Cool Plate",
    "engineering_plate": "Engineering Plate",
}


def _auto_place_plate_objects(
    objects: Sequence[PlateObject],
    *,
    bed_xy_mm: tuple[float, float],
    center_on_bed: bool = True,
    part_gap_mm: float = 8.0,
    edge_margin_mm: float = 5.0,
    cell_mm: float = 2.0,
) -> tuple[list[dict[str, Any]], set[tuple[int, int]]]:
    """Compute non-overlapping (tx, ty, tz) build-plate placements and dilated 2D occupancy grid."""
    bed_w, bed_h = bed_xy_mm
    gap_cells = max(1, int(math.ceil(part_gap_mm / cell_mm)))
    occupied: set[tuple[int, int]] = set()
    placements: list[dict[str, Any]] = []
    overflow_x = bed_w + 15.0

    for idx, obj in enumerate(objects):
        bmin, bmax, rel_cells = _rasterize_xy_footprint(obj.parts, cell_mm=cell_mm)
        sx = bmax[0] - bmin[0]
        sy = bmax[1] - bmin[1]
        sz = bmax[2] - bmin[2]
        cx = (bmin[0] + bmax[0]) * 0.5
        cy = (bmin[1] + bmax[1]) * 0.5
        tz = round(-bmin[2], 4) if obj.drop_to_bed else 0.0

        placed_on_bed = True
        if obj.bed_xy_mm is not None:
            tx = round(obj.bed_xy_mm[0] - cx, 4)
            ty = round(obj.bed_xy_mm[1] - cy, 4)
            wx0, wy0 = bmin[0] + tx, bmin[1] + ty
            placed_on_bed = (
                wx0 >= -0.5 and wy0 >= -0.5 and (wx0 + sx) <= bed_w + 0.5 and (wy0 + sy) <= bed_h + 0.5
            )
        elif idx == 0:
            if center_on_bed:
                tx = round(bed_w * 0.5 - cx, 4)
                ty = round(bed_h * 0.5 - cy, 4)
            else:
                tx, ty = 0.0, 0.0
            wx0, wy0 = bmin[0] + tx, bmin[1] + ty
            placed_on_bed = (
                wx0 >= -0.5 and wy0 >= -0.5 and (wx0 + sx) <= bed_w + 0.5 and (wy0 + sy) <= bed_h + 0.5
            )
        else:
            min_gx = int(math.ceil(edge_margin_mm / cell_mm))
            max_gx = int(math.floor((bed_w - edge_margin_mm - sx) / cell_mm))
            min_gy = int(math.ceil(edge_margin_mm / cell_mm))
            max_gy = int(math.floor((bed_h - edge_margin_mm - sy) / cell_mm))
            best: tuple[float, int, int] | None = None
            target_cx, target_cy = bed_w * 0.5, bed_h * 0.5
            step = 2
            if max_gx >= min_gx and max_gy >= min_gy:
                for ox in range(min_gx, max_gx + 1, step):
                    for oy in range(min_gy, max_gy + 1, step):
                        collision = False
                        for rx, ry in rel_cells:
                            if (ox + rx, oy + ry) in occupied:
                                collision = True
                                break
                        if not collision:
                            cand_cx = ox * cell_mm + sx * 0.5
                            cand_cy = oy * cell_mm + sy * 0.5
                            dist2 = (cand_cx - target_cx) ** 2 + (cand_cy - target_cy) ** 2
                            if best is None or dist2 < best[0]:
                                best = (dist2, ox, oy)
            if best is not None:
                _, best_ox, best_oy = best
                tx = round(best_ox * cell_mm - bmin[0], 4)
                ty = round(best_oy * cell_mm - bmin[1], 4)
                placed_on_bed = True
            else:
                tx = round(overflow_x - bmin[0], 4)
                ty = round(bed_h * 0.5 - cy, 4)
                overflow_x += sx + part_gap_mm
                placed_on_bed = False

        ox_cells = int(round((bmin[0] + tx) / cell_mm))
        oy_cells = int(round((bmin[1] + ty) / cell_mm))
        shifted = {(ox_cells + rx, oy_cells + ry) for rx, ry in rel_cells}
        occupied.update(_dilate_cells(shifted, gap_cells))

        placements.append({
            "name": obj.name,
            "tx": tx,
            "ty": ty,
            "tz": tz,
            "size_xyz_mm": [round(sx, 3), round(sy, 3), round(sz, 3)],
            "bed_center_xy_mm": [round(cx + tx, 2), round(cy + ty, 2)],
            "placed_on_bed": placed_on_bed,
            "part_count": len(obj.parts),
        })

    return placements, occupied


def _find_wipe_tower_xy(
    occupied: set[tuple[int, int]],
    *,
    bed_xy_mm: tuple[float, float],
    tower_width_mm: float = 35.0,
    brim_width_mm: float = 3.0,
    edge_margin_mm: float = 6.0,
    cell_mm: float = 2.0,
) -> tuple[float, float] | None:
    """Find a collision-free (x, y) anchor for the Bambu/Orca Wipe Tower.

    Prefers the rear-right corner (standard Bambu Studio home, clear of front-left cutter zones).
    """
    bed_w, bed_h = bed_xy_mm
    span_mm = tower_width_mm + 2.0 * brim_width_mm
    span_cells = int(math.ceil(span_mm / cell_mm))
    min_bx = int(math.ceil(edge_margin_mm / cell_mm))
    max_bx = int(math.floor((bed_w - edge_margin_mm - span_mm) / cell_mm))
    min_by = int(math.ceil(edge_margin_mm / cell_mm))
    max_by = int(math.floor((bed_h - edge_margin_mm - span_mm) / cell_mm))
    if max_bx < min_bx or max_by < min_by:
        return None

    pref_x = bed_w - edge_margin_mm - span_mm
    pref_y = bed_h - edge_margin_mm - span_mm
    best: tuple[float, int, int] | None = None
    step = 2
    for bx in range(min_bx, max_bx + 1, step):
        for by in range(min_by, max_by + 1, step):
            collision = False
            for dx in range(span_cells + 1):
                for dy in range(span_cells + 1):
                    if (bx + dx, by + dy) in occupied:
                        collision = True
                        break
                if collision:
                    break
            if not collision:
                wx = bx * cell_mm
                wy = by * cell_mm
                dist2 = (wx - pref_x) ** 2 + (wy - pref_y) ** 2
                if best is None or dist2 < best[0]:
                    best = (dist2, bx, by)
    if best is None:
        return None
    _, best_bx, best_by = best
    return (round(best_bx * cell_mm + brim_width_mm, 1), round(best_by * cell_mm + brim_width_mm, 1))


def _build_3dmodel_xml_multi(
    objects: Sequence[PlateObject],
    placements: Sequence[dict[str, Any]],
    spools: Sequence[SpoolSlot],
    *,
    title: str,
    application_tag: str = "BambuStudio-02.06.00.51",
) -> tuple[str, list[dict[str, Any]]]:
    """Build `3D/3dmodel.model` supporting one or more independent top-level PlateObjects."""
    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<model unit="millimeter" xml:lang="en-US" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
        'xmlns:BambuStudio="http://schemas.bambulab.com/package/2021">',
        f'  <metadata name="Application">{_xml_escape(application_tag)}</metadata>',
        '  <metadata name="BambuStudio:3mfVersion">1</metadata>',
        f'  <metadata name="Title">{_xml_escape(title)}</metadata>',
        '  <resources>',
        '    <basematerials id="1">',
    ]

    for sp in spools:
        sp_name = sp.name or f"Slot {sp.slot} ({sp.material})"
        lines.append(
            f'      <base name="{_xml_escape(sp_name)}" displaycolor="{sp.normalized_hex()}FF"/>'
        )
    lines.append('    </basematerials>')

    next_id = 2
    object_records: list[dict[str, Any]] = []
    for obj, plc in zip(objects, placements):
        part_ids: list[tuple[int, MeshPart]] = []
        for part in obj.parts:
            pid = next_id
            next_id += 1
            mat_idx = max(0, min(len(spools) - 1, part.extruder - 1))
            lines.append(
                f'    <object id="{pid}" type="model" name="{_xml_escape(part.name)}" '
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
            part_ids.append((pid, part))

        asm_id = next_id
        next_id += 1
        lines.append(f'    <object id="{asm_id}" type="model" name="{_xml_escape(obj.name)}">')
        lines.append('      <components>')
        for pid, _ in part_ids:
            lines.append(f'        <component objectid="{pid}" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>')
        lines.append('      </components>')
        lines.append('    </object>')
        object_records.append({
            "assembly_id": asm_id,
            "name": obj.name,
            "part_ids": part_ids,
            "placement": plc,
        })

    lines.append('  </resources>')
    lines.append('  <build>')
    for rec in object_records:
        plc = rec["placement"]
        lines.append(
            f'    <item objectid="{rec["assembly_id"]}" '
            f'transform="1 0 0 0 1 0 0 0 1 {plc["tx"]:g} {plc["ty"]:g} {plc["tz"]:g}"/>'
        )
    lines.append('  </build>')
    lines.append('</model>')
    return "\n".join(lines) + "\n", object_records


def _build_model_settings_xml_multi(
    object_records: Sequence[dict[str, Any]],
    *,
    plate_name: str = "Plate 1",
) -> str:
    """Build Bambu/Orca/Creality/Anycubic/QIDI `Metadata/model_settings.config` for 1+ objects."""
    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<config>',
    ]
    for rec in object_records:
        part_ids: list[tuple[int, MeshPart]] = rec["part_ids"]
        root_extruder = part_ids[0][1].extruder if part_ids else 1
        lines.extend([
            f'  <object id="{rec["assembly_id"]}">',
            f'    <metadata key="name" value="{_xml_escape(rec["name"])}"/>',
            f'    <metadata key="extruder" value="{root_extruder}"/>',
        ])
        for pid, part in part_ids:
            lines.extend([
                f'    <part id="{pid}" subtype="normal_part">',
                f'      <metadata key="name" value="{_xml_escape(part.name)}"/>',
                f'      <metadata key="extruder" value="{part.extruder}"/>',
                '    </part>',
            ])
        lines.append('  </object>')
    lines.extend([
        '  <plate>',
        '    <metadata key="plater_id" value="1"/>',
        f'    <metadata key="plater_name" value="{_xml_escape(plate_name)}"/>',
        '    <metadata key="locked" value="false"/>',
        '    <metadata key="gcode_file" value=""/>',
    ])
    for idx, rec in enumerate(object_records, start=1):
        lines.extend([
            '    <model_instance>',
            f'      <metadata key="object_id" value="{rec["assembly_id"]}"/>',
            '      <metadata key="instance_id" value="0"/>',
            f'      <metadata key="identify_id" value="{idx}"/>',
            '    </model_instance>',
        ])
    lines.extend([
        '  </plate>',
        '</config>',
    ])
    return "\n".join(lines) + "\n"


def _build_slic3r_pe_model_xml_multi(
    object_records: Sequence[dict[str, Any]],
) -> str:
    """Build PrusaSlicer `Metadata/Slic3r_PE_model.config` for 1+ top-level objects."""
    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<config>',
    ]
    for rec in object_records:
        lines.extend([
            f'  <object id="{rec["assembly_id"]}" instances_count="1">',
            f'    <metadata type="object" key="name" value="{_xml_escape(rec["name"])}"/>',
        ])
        tri_offset = 0
        for _, part in rec["part_ids"]:
            first_id = tri_offset
            last_id = tri_offset + len(part.triangles) - 1
            tri_offset += len(part.triangles)
            lines.extend([
                f'    <volume firstid="{first_id}" lastid="{last_id}">',
                f'      <metadata type="volume" key="name" value="{_xml_escape(part.name)}"/>',
                '      <metadata type="volume" key="volume_type" value="ModelPart"/>',
                f'      <metadata type="volume" key="extruder" value="{part.extruder}"/>',
                '    </volume>',
            ])
        lines.append('  </object>')
    lines.append('</config>')
    return "\n".join(lines) + "\n"


def _build_project_settings_json(
    profile: PrinterProfile,
    spools: Sequence[SpoolSlot],
    *,
    enable_prime_tower: bool = False,
    wipe_tower_xy_mm: tuple[float, float] | None = None,
    bed_xy_mm: tuple[float, float] | None = None,
    prime_tower_width_mm: float = 35.0,
    prime_tower_brim_mm: float = 3.0,
) -> str:
    """Build 0-based parallel filament arrays & Bambu/Orca printer/plate/tower settings."""
    printer_settings_id = f"{profile.printer_model} {profile.nozzle_mm:g} nozzle"
    curr_bed_type = _BAMBU_BED_TYPE_MAP.get(profile.build_plate.strip().lower(), "Textured PEI Plate")
    payload: dict[str, Any] = {
        "printer_model": profile.printer_model,
        "printer_variant": profile.printer_variant,
        "printer_settings_id": printer_settings_id,
        "curr_bed_type": curr_bed_type,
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
        "enable_prime_tower": "1" if enable_prime_tower else "0",
    }
    if enable_prime_tower:
        payload["prime_tower_width"] = f"{prime_tower_width_mm:g}"
        payload["prime_tower_brim_width"] = f"{prime_tower_brim_mm:g}"
        payload["wipe_tower_rotation_angle"] = "0"
        if wipe_tower_xy_mm is not None:
            payload["wipe_tower_x"] = [f"{wipe_tower_xy_mm[0]:g}"]
            payload["wipe_tower_y"] = [f"{wipe_tower_xy_mm[1]:g}"]
            bw, bh = bed_xy_mm or (profile.bed_xyz_mm[0], profile.bed_xyz_mm[1])
            nx = 1 if (wipe_tower_xy_mm[0] + prime_tower_width_mm * 0.5) >= bw * 0.5 else 0
            ny = 1 if (wipe_tower_xy_mm[1] + prime_tower_width_mm * 0.5) >= bh * 0.5 else 0
            payload["default_wipe_tower_pos"] = f"{nx},{ny}"
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def export_plate_3mf(
    objects: Sequence[PlateObject],
    out_path: Path | str,
    *,
    profile: PrinterProfile = BAMBU_A1_AMS_LITE_DEFAULT,
    plate_name: str = "Plate 1",
    center_on_bed: bool = True,
    dialect: str | None = None,
    part_gap_mm: float = 8.0,
) -> dict[str, Any]:
    """Write a native multi-color `.3mf` containing one or more independent bed-placed PlateObjects."""
    if not objects or any(not o.parts for o in objects):
        raise ValueError("export_plate_3mf requires at least one non-empty PlateObject.")

    all_parts = [p for obj in objects for p in obj.parts]
    active_dialect = (dialect or profile.three_mf_dialect or "bambu_bbs").lower()
    max_extruder = max(p.extruder for p in all_parts)
    spools = list(profile.spools)
    while len(spools) < max_extruder:
        slot_num = len(spools) + 1
        spools.append(SpoolSlot(slot=slot_num, material="PLA", color_hex="#CCCCCC", name=f"Slot {slot_num}"))

    used_slots = sorted({p.extruder for p in all_parts})
    usable_bed = (
        profile.dual_nozzle_bed_xyz_mm
        if (len(used_slots) > 1 and profile.dual_nozzle_bed_xyz_mm is not None)
        else profile.bed_xyz_mm
    )

    placements, occupied = _auto_place_plate_objects(
        objects,
        bed_xy_mm=(usable_bed[0], usable_bed[1]),
        center_on_bed=center_on_bed,
        part_gap_mm=part_gap_mm,
    )
    enable_prime_tower = len(used_slots) > 1 and profile.multicolor_capability != "none"
    wipe_tower_xy_mm = (
        _find_wipe_tower_xy(occupied, bed_xy_mm=(usable_bed[0], usable_bed[1]))
        if enable_prime_tower
        else None
    )
    curr_bed_type = _BAMBU_BED_TYPE_MAP.get(profile.build_plate.strip().lower(), "Textured PEI Plate")
    printer_settings_id = f"{profile.printer_model} {profile.nozzle_mm:g} nozzle"

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    title = objects[0].name

    content_types = _build_content_types_xml()
    rels = _build_root_rels_xml()
    model_xml, object_records = _build_3dmodel_xml_multi(
        objects,
        placements,
        spools,
        title=title,
    )

    written_metadata: list[str] = []
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("3D/3dmodel.model", model_xml)

        if active_dialect in ("bambu_bbs", "dual"):
            zf.writestr(
                "Metadata/model_settings.config",
                _build_model_settings_xml_multi(object_records, plate_name=plate_name),
            )
            zf.writestr(
                "Metadata/project_settings.config",
                _build_project_settings_json(
                    profile,
                    spools,
                    enable_prime_tower=enable_prime_tower,
                    wipe_tower_xy_mm=wipe_tower_xy_mm,
                    bed_xy_mm=(usable_bed[0], usable_bed[1]),
                ),
            )
            written_metadata.extend(["Metadata/model_settings.config", "Metadata/project_settings.config"])

        if active_dialect in ("prusa_slic3rpe", "dual"):
            zf.writestr(
                "Metadata/Slic3r_PE_model.config",
                _build_slic3r_pe_model_xml_multi(object_records),
            )
            written_metadata.append("Metadata/Slic3r_PE_model.config")

    primary_size = placements[0]["size_xyz_mm"]
    all_fit_bed = all(
        plc["placed_on_bed"] and plc["size_xyz_mm"][2] <= usable_bed[2]
        for plc in placements
    )

    return {
        "ok": True,
        "output_3mf": str(out),
        "assembly_name": title,
        "printer_model": profile.printer_model,
        "printer_settings_id": printer_settings_id,
        "curr_bed_type": curr_bed_type,
        "three_mf_dialect": active_dialect,
        "metadata_files": written_metadata,
        "object_count": len(objects),
        "part_count": len(all_parts),
        "total_triangles": sum(len(p.triangles) for p in all_parts),
        "used_extruder_slots_1based": used_slots,
        "wipe_tower_xy_mm": list(wipe_tower_xy_mm) if wipe_tower_xy_mm is not None else None,
        "size_xyz_mm": primary_size,
        "fits_bed": all_fit_bed,
        "objects": [
            {
                "name": plc["name"],
                "part_count": plc["part_count"],
                "size_xyz_mm": plc["size_xyz_mm"],
                "bed_center_xy_mm": plc["bed_center_xy_mm"],
                "placed_on_bed": plc["placed_on_bed"],
            }
            for plc in placements
        ],
    }


def export_multicolor_3mf(
    parts: Sequence[MeshPart],
    out_path: Path | str,
    *,
    profile: PrinterProfile = BAMBU_A1_AMS_LITE_DEFAULT,
    assembly_name: str = "MulticolorAssembly",
    plate_name: str = "Plate 1",
    center_on_bed: bool = True,
    dialect: str | None = None,
    separate_parts: Sequence[MeshPart] = (),
    part_gap_mm: float = 8.0,
) -> dict[str, Any]:
    """Write a native multi-color `.3mf` (`bambu_bbs`, `prusa_slic3rpe`, or `dual`).

    `parts` are grouped into one co-registered multi-color assembly object; each item in
    `separate_parts` is placed on the build plate as its own independent flat-on-bed object.
    """
    if not parts:
        raise ValueError("export_multicolor_3mf requires at least one MeshPart.")

    plate_objects = [PlateObject(name=assembly_name, parts=list(parts))]
    for sp in separate_parts:
        plate_objects.append(PlateObject(name=sp.name, parts=[sp]))

    return export_plate_3mf(
        plate_objects,
        out_path,
        profile=profile,
        plate_name=plate_name,
        center_on_bed=center_on_bed,
        dialect=dialect,
        part_gap_mm=part_gap_mm,
    )


def _parse_part_arg(spec: str) -> tuple[str, Path, int]:
    """Parse CLI `--part name=path/to/file.stl:slot`."""
    if "=" not in spec or ":" not in spec:
        raise ValueError(f"Invalid --part spec '{spec}'; expected 'name=path.stl:slot'.")
    name, rest = spec.split("=", 1)
    path_str, slot_str = rest.rsplit(":", 1)
    return name.strip(), Path(path_str.strip()), int(slot_str.strip())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Multi-Color .3mf Exporter, Printer Presets & Strategy Router")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list-printers", help="List all built-in 2025-2026 printer presets as JSON")

    exp = sub.add_parser("export", help="Pack co-registered STLs into one multi-color assembly .3mf")
    exp.add_argument("--out", required=True, help="Output .3mf path")
    exp.add_argument("--part", action="append", required=True, help="Sub-part spec: name=path.stl:slot (1-based)")
    exp.add_argument(
        "--separate-part",
        action="append",
        default=[],
        help="Independent bed-placed part spec: name=path.stl:slot (1-based, auto-placed flat on bed)",
    )
    exp.add_argument("--assembly-name", default="MulticolorAssembly", help="Root assembly name")
    exp.add_argument("--preset", default="bambu-a1", help="Printer preset key/alias (e.g. a1, h2d, k2-plus, core-one)")
    exp.add_argument("--dialect", default=None, choices=("bambu_bbs", "prusa_slic3rpe", "dual"), help="Override 3MF dialect")
    exp.add_argument("--colors", default="", help="Comma-separated hex colors for slots 1..N")
    exp.add_argument("--part-gap-mm", type=float, default=8.0, help="Clearance gap between separate bed objects (mm)")

    rec = sub.add_parser("recommend", help="Recommend multi-color FDM strategy and estimate swap cost")
    rec.add_argument("--preset", default="bambu-a1", help="Printer preset key/alias")
    rec.add_argument("--colors", type=int, required=True, help="Number of colors in design")
    rec.add_argument("--size", required=True, help="Part size X,Y,Z in mm (e.g. 240,240,26)")
    rec.add_argument("--mass-g", type=float, required=True, help="Estimated part mass in grams")
    rec.add_argument("--material", default="PLA", help="Filament material (e.g. PLA, PETG, ABS, PA-CF)")
    rec.add_argument("--colored-height-mm", type=float, default=0.6, help="Height of multi-color zone in mm")
    rec.add_argument("--layer-height-mm", type=float, default=0.2, help="Layer height in mm")
    rec.add_argument("--z-only", action="store_true", help="Colors separated strictly by Z height")
    rec.add_argument("--non-planar", action="store_true", help="Graphic is NOT planar on a single bed-facing plane")
    rec.add_argument("--translucent", action="store_true", help="Design uses translucent filament")

    args = parser.parse_args(argv)
    if args.cmd == "list-printers":
        summary = {
            k: {
                "printer_model": p.printer_model,
                "brand": p.brand,
                "bed_xyz_mm": list(p.bed_xyz_mm),
                "dual_nozzle_bed_xyz_mm": list(p.dual_nozzle_bed_xyz_mm) if p.dual_nozzle_bed_xyz_mm else None,
                "enclosed": p.enclosed,
                "active_chamber_temp_c": p.active_chamber_temp_c,
                "multicolor_capability": p.multicolor_capability,
                "max_slots": p.max_slots,
                "three_mf_dialect": p.three_mf_dialect,
                "pause_gcode": p.pause_gcode,
            }
            for k, p in PRINTER_PRESETS.items()
        }
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "export":
        base_prof = get_printer_profile(args.preset)
        spools = list(base_prof.spools)
        if args.colors:
            hexes = [c.strip() for c in args.colors.split(",") if c.strip()]
            spools = [
                SpoolSlot(slot=i, material="PLA", color_hex=hx, name=f"Slot {i}")
                for i, hx in enumerate(hexes, start=1)
            ]
        profile = PrinterProfile(
            **{
                **asdict(base_prof),
                "bed_xyz_mm": base_prof.bed_xyz_mm,
                "dual_nozzle_bed_xyz_mm": base_prof.dual_nozzle_bed_xyz_mm,
                "spools": tuple(spools),
            }
        )
        parts = []
        for spec in args.part:
            name, path, slot = _parse_part_arg(spec)
            parts.append(read_stl_mesh(path, name=name, extruder=slot))
        sep_parts = []
        for spec in args.separate_part:
            name, path, slot = _parse_part_arg(spec)
            sep_parts.append(read_stl_mesh(path, name=name, extruder=slot))
        res = export_multicolor_3mf(
            parts,
            args.out,
            profile=profile,
            assembly_name=args.assembly_name,
            dialect=args.dialect,
            separate_parts=sep_parts,
            part_gap_mm=args.part_gap_mm,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "recommend":
        dims = tuple(float(v) for v in args.size.split(","))
        if len(dims) != 3:
            raise SystemExit("--size must be X,Y,Z in mm")
        profile = get_printer_profile(args.preset)
        res = recommend_multicolor_strategy(
            profile,
            num_colors=args.colors,
            part_xyz_mm=(dims[0], dims[1], dims[2]),
            model_mass_g=args.mass_g,
            material=args.material,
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
