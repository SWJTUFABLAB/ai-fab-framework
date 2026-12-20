"""Reusable deterministic hardware verification gates for ai-digital-fabrication (ARCH v0.15).

Modules:
- stl_gate: Binary STL watertightness (open_boundary_edges == 0) & bounding-box/clearance checks.
- dfm_gate: Strict 3D DFM topology (open_edges, over2, winding, outward normals, FDM overhang, print orientations) & 2x2 multi-view PNG renderer.
- kicad_gate: KiCad 9 native ZONE_FILLER + DRC + schematic ERC (`kicad-cli sch erc`) + anti-staircase/drill-hazard/copper-pour/silkscreen checks.
- package_gate: Cockpit relative-link audit, interactivity tier & 6-folder delivery ZIP builder.
- visual_gate: Automatic PNG rendering (schematic, PCB F.Cu/B.Cu, wiring, concept, WebGL cockpit) & non-blank pixel QA.
- firmware_gate: Firmware static sanity, C++ SIL host unit-test execution, PlatformIO / arduino-cli compilation, & mech/pinmap consistency checks.
- fab_check: Unified cross-domain gate orchestrator & E3 physical caliper measurement writeback.
"""

from .stl_gate import parse_binary_stl, check_stl_watertight, check_bbox_overlap
from .dfm_gate import analyze_stl_dfm, run_dfm_gate, render_multiview_png, load_print_orientations
from .kicad_gate import find_kicad_cli, find_kicad_python, run_kicad_gate, run_schematic_gate
from .package_gate import check_html_links, build_6folder_zip
from .visual_gate import run_visual_gate
from .firmware_gate import (
    run_firmware_gate,
    check_mech_firmware_consistency,
    check_pinmap_firmware_consistency,
)
from .fab_check import discover_project_artifacts, record_e3_measurements, run_fab_check

__all__ = [
    "parse_binary_stl",
    "check_stl_watertight",
    "check_bbox_overlap",
    "analyze_stl_dfm",
    "run_dfm_gate",
    "render_multiview_png",
    "load_print_orientations",
    "find_kicad_cli",
    "find_kicad_python",
    "run_kicad_gate",
    "run_schematic_gate",
    "check_html_links",
    "build_6folder_zip",
    "run_visual_gate",
    "run_firmware_gate",
    "check_mech_firmware_consistency",
    "check_pinmap_firmware_consistency",
    "discover_project_artifacts",
    "record_e3_measurements",
    "run_fab_check",
]
