#!/usr/bin/env python3
"""EXP-0105: Second-Shape Cross-Reuse Validation (Cloud Smart Night Light).

Proves the LSN-0033 / RES-0020 hybrid architecture across a second completely
different organic silhouette (fluffy 5-lobe cloud) while reusing the EXACT
byte-for-byte parametric COTS chassis base (`star-chassis-base.stl`, Ø68×20 mm,
Ø59.0 mm pocket, Seeed XIAO ESP32-C3 rails + 45° USB-C gable window) from
EXP-0104 with ZERO base redesign.

Built exclusively on the reusable pure-Python + NumPy engine:
    tools/fab_cad/organic_shell.py

Usage:
    python3 experiments/EXP-0105-cloud-nightlight-hybrid-reuse/build_cloud_nightlight.py
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np

EXP_DIR = Path(__file__).resolve().parent
REPO_ROOT = EXP_DIR.parents[1]
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

from fab_cad.organic_shell import (  # noqa: E402
    CollarContract,
    build_organic_shell_from_sdf,
    sd_ellipsoid,
    smin,
)

EXPORTS_DIR = EXP_DIR / "exports"
EXP0104_BASE_STL = (
    REPO_ROOT
    / "experiments"
    / "EXP-0104-star-nightlight-hybrid-shell"
    / "exports"
    / "star-chassis-base.stl"
)


def cloud_body_sdf(x: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
    """Fluffy 5-lobe sculptural tabletop cloud SDF (distinct puffy cloud silhouette, mm)."""
    # 5 overlapping puffy cloud lobes with moderate smin (k=5.0) so each puff reads clearly
    d_center = sd_ellipsoid(x, y, z, 0.0, 0.0, 56.0, 23.0, 22.5, 23.5)
    d_left_hi = sd_ellipsoid(x, y, z, -24.5, 0.0, 48.0, 19.5, 20.0, 19.0)
    d_right_hi = sd_ellipsoid(x, y, z, 24.5, 0.0, 49.0, 19.0, 19.5, 18.5)
    d_far_l = sd_ellipsoid(x, y, z, -38.0, 0.0, 36.5, 15.5, 16.5, 14.5)
    d_far_r = sd_ellipsoid(x, y, z, 37.5, 0.0, 37.5, 15.5, 16.5, 14.5)

    d = smin(d_center, d_left_hi, k=5.5)
    d = smin(d, d_right_hi, k=5.5)
    d = smin(d, d_far_l, k=4.5)
    d = smin(d, d_far_r, k=4.5)
    return d


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    if not EXP0104_BASE_STL.exists():
        raise FileNotFoundError(f"Expected EXP-0104 shared COTS base at {EXP0104_BASE_STL}")

    print("[EXP-0105] Building Cloud Smart Night Light (reusing EXP-0104 COTS base byte-for-byte)...")

    # 1. Reuse EXP-0104 parametric COTS base with zero modification
    shared_base_stl = EXPORTS_DIR / "shared-chassis-base.stl"
    shutil.copy2(EXP0104_BASE_STL, shared_base_stl)
    base_sha = sha256_file(shared_base_stl)
    orig_sha = sha256_file(EXP0104_BASE_STL)
    assert base_sha == orig_sha

    # 2. Build organic cloud diffuser shell on the exact same Ø58.5 mm collar contract
    contract = CollarContract(
        collar_outer_radius_mm=29.25,
        base_z_mm=14.2,
        collar_straight_top_z_mm=19.5,
        wall_mm=2.6,
        taper_slope=0.78,
        blend_radius_mm=6.0,
    )
    res_shell = build_organic_shell_from_sdf(
        cloud_body_sdf,
        bounds_min=(-56.0, -32.0, 11.5),
        bounds_max=(56.0, 32.0, 88.0),
        out_assembly_stl=EXPORTS_DIR / "cloud-diffuser-shell.stl",
        out_print_stl=EXPORTS_DIR / "print" / "cloud-diffuser-shell-print.stl",
        contract=contract,
        shape=(66, 40, 50),  # Targets ~35k-45k tris -> offline cockpit HTML < 6 MB
        smooth_iterations=2,
        header_text="EXP-0105 Cloud Nightlight Organic SDF Diffuser Shell",
    )

    print(
        f"  [1/2] {res_shell['file']}: {res_shell['triangles']:,d} tris "
        f"({res_shell['build_sec']}s) bbox={res_shell['bbox_min']}..{res_shell['bbox_max']}"
    )
    print(f"  [2/2] {shared_base_stl.name}: byte-identical reuse of EXP-0104 base (sha256={base_sha[:12]}...)")

    summary = {
        "experiment": "EXP-0105",
        "title": "Cloud Smart Night Light (Second-Shape Cross-Reuse of EXP-0104 COTS Base)",
        "reused_base": {
            "source": "experiments/EXP-0104-star-nightlight-hybrid-shell/exports/star-chassis-base.stl",
            "local_copy": "exports/shared-chassis-base.stl",
            "sha256": base_sha,
            "byte_identical": True,
        },
        "collar_contract": {
            "collar_od_mm": round(contract.collar_outer_radius_mm * 2.0, 2),
            "base_pocket_id_mm": 59.0,
            "slip_clearance_per_side_mm": 0.25,
            "wall_mm": contract.wall_mm,
            "taper_slope": contract.taper_slope,
        },
        "shell": res_shell,
    }
    (EXPORTS_DIR / "build-summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print("[EXP-0105] Done! STLs exported to:", EXPORTS_DIR)


if __name__ == "__main__":
    main()
