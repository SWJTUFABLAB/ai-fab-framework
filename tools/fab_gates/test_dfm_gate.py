#!/usr/bin/env python3
"""Unit tests for tools/fab_gates/dfm_gate.py (Python 3.9 stdlib only)."""

from __future__ import annotations

import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import dfm_gate  # noqa: E402


def _box_tris(x0: float, y0: float, z0: float, x1: float, y1: float, z1: float) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    """Return 12 outward-wound triangles for an axis-aligned box."""
    p000 = (x0, y0, z0)
    p100 = (x1, y0, z0)
    p110 = (x1, y1, z0)
    p010 = (x0, y1, z0)
    p001 = (x0, y0, z1)
    p101 = (x1, y0, z1)
    p111 = (x1, y1, z1)
    p011 = (x0, y1, z1)
    return [
        # Bottom (-Z)
        (p000, p010, p110), (p000, p110, p100),
        # Top (+Z)
        (p001, p101, p111), (p001, p111, p011),
        # Front (-Y)
        (p000, p100, p101), (p000, p101, p001),
        # Back (+Y)
        (p010, p011, p111), (p010, p111, p110),
        # Left (-X)
        (p000, p001, p011), (p000, p011, p010),
        # Right (+X)
        (p100, p110, p111), (p100, p111, p101),
    ]


def _write_stl(path: Path, tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]) -> Path:
    buf = bytearray(80)
    buf.extend(struct.pack("<I", len(tris)))
    for v0, v1, v2 in tris:
        buf.extend(struct.pack("<12fH", 0.0, 0.0, 0.0, *v0, *v1, *v2, 0))
    path.write_bytes(bytes(buf))
    return path


class TestDfmFlatOverhangGate(unittest.TestCase):
    def test_bed_mounted_solid_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = _write_stl(Path(td) / "clean_base.stl", _box_tris(0, 0, 0, 60, 60, 12))
            res = dfm_gate.run_dfm_gate([p])
            self.assertEqual(res["status"], "PASS")
            self.assertEqual(res["unsupported_flat_overhang_parts"], [])

    def test_mushroom_floating_shelf_fails_by_default(self) -> None:
        """Reproduces test6-style mushroom bracket: thin post supporting a wide floating shelf."""
        with tempfile.TemporaryDirectory() as td:
            # Base plate + floating shelf (16 x 6 mm = 96 mm2 at z=6.0 mm above bed)
            tris = _box_tris(0, 0, 0, 60, 60, 2) + _box_tris(22, 27, 6, 38, 33, 8)
            p = _write_stl(Path(td) / "mushroom_base.stl", tris)
            res = dfm_gate.run_dfm_gate([p], allow_multi_body=True)
            self.assertEqual(res["status"], "FAIL")
            self.assertEqual(len(res["unsupported_flat_overhang_parts"]), 1)
            part = res["unsupported_flat_overhang_parts"][0]
            self.assertEqual(part["file"], "mushroom_base.stl")
            self.assertGreaterEqual(part["islands"][0]["area_mm2"], 90.0)
            self.assertAlmostEqual(part["islands"][0]["z_above_bed_mm"], 6.0, places=1)
            self.assertTrue(any("UNSUPPORTED_FLAT_OVERHANG" in h for h in res["mechanical_checklist_hints"]))

            # Explicitly allowing supports overrides the flat-overhang hard FAIL
            res_sup = dfm_gate.run_dfm_gate([p], allow_multi_body=True, allow_supports=True)
            self.assertEqual(res_sup["status"], "PASS")

    def test_narrow_usbc_bridge_not_falsely_flagged(self) -> None:
        """A 12 x 2.0 mm USB-C cutout top bridge (24 mm2, min_span=2.0 mm) stays PASS."""
        with tempfile.TemporaryDirectory() as td:
            tris = _box_tris(0, 0, 0, 60, 60, 2) + _box_tris(24, 0, 8, 36, 2, 12)
            p = _write_stl(Path(td) / "usbc_bridge.stl", tris)
            res = dfm_gate.run_dfm_gate([p], allow_multi_body=True)
            self.assertEqual(res["status"], "PASS")
            self.assertEqual(res["unsupported_flat_overhang_parts"], [])

    def test_fragile_vertical_pin_detected_and_robust_boss_clean(self) -> None:
        """Isolated 2.0x2.0x4.0 mm vertical pin triggers FRAGILE_VERTICAL_PIN; 6.0x6.0x4.0 mm boss stays clean."""
        with tempfile.TemporaryDirectory() as td:
            pin_tris = _box_tris(0, 0, 0, 60, 60, 2) + _box_tris(10, 10, 2, 12, 12, 6)
            p_pin = _write_stl(Path(td) / "base_with_pin.stl", pin_tris)
            res_pin = dfm_gate.run_dfm_gate([p_pin], allow_multi_body=True)
            self.assertEqual(len(res_pin["fragile_vertical_pin_parts"]), 1)
            self.assertEqual(res_pin["fragile_vertical_pin_parts"][0]["pin_count"], 1)
            self.assertTrue(any("FRAGILE_VERTICAL_PIN" in h for h in res_pin["mechanical_checklist_hints"]))

            boss_tris = _box_tris(0, 0, 0, 60, 60, 2) + _box_tris(10, 10, 2, 16, 16, 6)
            p_boss = _write_stl(Path(td) / "base_with_boss.stl", boss_tris)
            res_boss = dfm_gate.run_dfm_gate([p_boss], allow_multi_body=True)
            self.assertEqual(res_boss["fragile_vertical_pin_parts"], [])


if __name__ == "__main__":
    unittest.main()
