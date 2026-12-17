#!/usr/bin/env python3
"""Zero-dependency unit tests for tools/fab_models/glb_io.py, catalog/models/, and profiles.py GLB slicing."""

from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from fab_models.glb_io import (
    glb_to_binary_stl,
    inspect_glb_summary,
    parse_glb_to_zup_submeshes,
    resolve_model_glb,
)
from fab_cad.profiles import _slice_glb_segments, slice_stls_to_section_svg


class TestFabModels(unittest.TestCase):
    def test_manifest_integrity_all_60_models(self) -> None:
        mf_path = REPO_ROOT / "catalog" / "models" / "manifest.json"
        self.assertTrue(mf_path.is_file(), "catalog/models/manifest.json must exist")
        mf = json.loads(mf_path.read_text(encoding="utf-8"))
        models = mf.get("models", [])
        self.assertGreaterEqual(len(models), 60)
        for entry in models:
            self.assertNotEqual(entry.get("compliance_status"), "FAIL", f"{entry.get('id')} has FAIL status")
            glb = mf_path.parent / entry["glb"]
            meta = mf_path.parent / entry["meta"]
            self.assertTrue(glb.is_file(), f"Missing GLB: {glb}")
            self.assertTrue(meta.is_file(), f"Missing meta: {meta}")
            bbox = entry["bbox_zup_mm"]
            self.assertEqual(len(bbox), 3)
            self.assertTrue(all(0.1 < d < 500.0 for d in bbox), f"Invalid bbox for {entry['id']}: {bbox}")

    def test_resolve_and_parse_xiao_esp32s3(self) -> None:
        glb = resolve_model_glb("xiao-esp32s3", repo_root=REPO_ROOT)
        self.assertIsNotNone(glb)
        assert glb is not None
        by_sku = resolve_model_glb("113991114", repo_root=REPO_ROOT)
        self.assertEqual(glb, by_sku)

        summary = inspect_glb_summary(glb)
        self.assertGreater(summary["tris"], 1000)
        self.assertGreaterEqual(summary["materials"], 3)
        bx, by, bz = summary["bbox_zup_mm"]
        self.assertAlmostEqual(bx, 22.48, delta=1.0)
        self.assertAlmostEqual(by, 17.78, delta=1.0)
        self.assertAlmostEqual(bz, 4.46, delta=1.0)
        # Bottom grounded near Z=0
        self.assertAlmostEqual(summary["bounds_zup_min_mm"][2], 0.0, delta=0.25)

    def test_glb_to_binary_stl_and_profile_slicing(self) -> None:
        glb = resolve_model_glb("xiao-esp32s3", repo_root=REPO_ROOT)
        assert glb is not None
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            out_stl = glb_to_binary_stl(glb, td_p / "xiao.stl", position=(0, 0, 10.0))
            raw = out_stl.read_bytes()
            n_tris = struct.unpack("<I", raw[80:84])[0]
            self.assertEqual(len(raw), 84 + n_tris * 50)
            self.assertGreater(n_tris, 1000)

            segs = _slice_glb_segments(glb, plane="yz", plane_offset=0.0, offset=(0.0, 0.0, 10.0))
            self.assertGreater(len(segs), 10, "Slicing XIAO GLB at X=0 must yield cross-section segments")

            out_svg = td_p / "section.svg"
            slice_stls_to_section_svg(
                stl_specs=[{"path": out_stl, "name": "XIAO 包络", "color": "#E07A22"}],
                out_path=out_svg,
                plane="yz",
                cots_models=[{"name": "XIAO ESP32-S3", "model": "xiao-esp32s3", "position": (0, 0, 10.0)}],
            )
            svg_txt = out_svg.read_text(encoding="utf-8")
            self.assertIn("XIAO ESP32-S3", svg_txt)
            self.assertIn("<svg", svg_txt)

    def test_parse_with_transform(self) -> None:
        glb = resolve_model_glb("wio-e5-wireless-module", repo_root=REPO_ROOT)
        assert glb is not None
        subs = parse_glb_to_zup_submeshes(glb, position=(10.0, -5.0, 20.0), rotation_deg=(0.0, 0.0, 90.0))
        self.assertGreater(len(subs), 0)
        zs = [v[2] for sm in subs for tri in sm["tris"] for v in tri]
        self.assertAlmostEqual(min(zs), 20.0, delta=0.25)
        self.assertAlmostEqual(max(zs) - min(zs), 2.51, delta=0.5)


if __name__ == "__main__":
    unittest.main()
