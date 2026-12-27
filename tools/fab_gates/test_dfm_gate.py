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

    def test_cantilever_overhang_rib_detected_and_supports_override(self) -> None:
        """Wall-attached 2.5x6.0 mm (15 mm2) floating rib at z=3.0 mm triggers CANTILEVER_OVERHANG_RIB."""
        def _quad(a, b, c, d):
            return [(a, b, c), (a, c, d)]

        tris = []
        # Bottom (z=0), Top (z=10), Back wall (x=0, split at z=3 and z=6 to match side bands)
        tris += _quad((0, 0, 0), (0, 6, 0), (2, 6, 0), (2, 0, 0))
        tris += _quad((0, 0, 10), (2, 0, 10), (2, 6, 10), (0, 6, 10))
        for za, zb in ((0, 3), (3, 6), (6, 10)):
            tris += _quad((0, 0, za), (0, 0, zb), (0, 6, zb), (0, 6, za))
        # Inner wall (x=2) split into lower (z=0..3) and upper (z=6..10)
        tris += _quad((2, 0, 0), (2, 6, 0), (2, 6, 3), (2, 0, 3))
        tris += _quad((2, 0, 6), (2, 6, 6), (2, 6, 10), (2, 0, 10))
        # Cantilever rib faces: bottom (-Z at z=3), top (+Z at z=6), tip (+X at x=4.5)
        tris += _quad((2, 0, 3), (2, 6, 3), (4.5, 6, 3), (4.5, 0, 3))
        tris += _quad((2, 0, 6), (4.5, 0, 6), (4.5, 6, 6), (2, 6, 6))
        tris += _quad((4.5, 0, 3), (4.5, 6, 3), (4.5, 6, 6), (4.5, 0, 6))
        # Side faces (y=0 and y=6) split into 3 bands + rib side
        for y, flip in ((0, False), (6, True)):
            rects = [
                ((0, y, 0), (2, y, 0), (2, y, 3), (0, y, 3)),
                ((0, y, 3), (2, y, 3), (2, y, 6), (0, y, 6)),
                ((0, y, 6), (2, y, 6), (2, y, 10), (0, y, 10)),
                ((2, y, 3), (4.5, y, 3), (4.5, y, 6), (2, y, 6)),
            ]
            for a, b, c, d in rects:
                tris += _quad(a, d, c, b) if flip else _quad(a, b, c, d)

        with tempfile.TemporaryDirectory() as td:
            p = _write_stl(Path(td) / "floating_boss_rib.stl", tris)
            res = dfm_gate.run_dfm_gate([p])
            self.assertEqual(res["open_edges"], 0)
            self.assertEqual(res["status"], "FAIL")
            self.assertEqual(len(res["cantilever_overhang_rib_parts"]), 1)
            rib = res["cantilever_overhang_rib_parts"][0]["ribs"][0]
            self.assertAlmostEqual(rib["area_mm2"], 15.0, places=1)
            self.assertAlmostEqual(rib["cantilever_reach_mm"], 2.5, places=1)
            self.assertTrue(any("CANTILEVER_OVERHANG_RIB" in h for h in res["mechanical_checklist_hints"]))

            res_sup = dfm_gate.run_dfm_gate([p], allow_supports=True)
            self.assertEqual(res_sup["status"], "PASS")

            # Rotating the part onto its flat side (print_rotation_deg=[0, -90, 0]) removes the overhang without --allow-supports
            orient_file = Path(td) / "orient.json"
            orient_file.write_text('{"floating_boss_rib.stl": [0, -90, 0]}', encoding="utf-8")
            orients = dfm_gate.load_print_orientations(orient_file)
            res_rot = dfm_gate.run_dfm_gate([p], print_orientations=orients)
            self.assertEqual(res_rot["status"], "PASS", res_rot)
            self.assertEqual(res_rot["print_orientations_applied"], {"floating_boss_rib.stl": [0.0, -90.0, 0.0]})

            # Also verify guide/manifest.json format parsing
            manifest_file = Path(td) / "manifest.json"
            manifest_file.write_text(
                '{"parts": [{"file": "exports/floating_boss_rib.stl", "print_rotation_deg": [0, -90, 0]}]}',
                encoding="utf-8",
            )
            self.assertEqual(
                dfm_gate.load_print_orientations(manifest_file),
                {"floating_boss_rib.stl": (0.0, -90.0, 0.0)},
            )

    def test_extreme_overhang_fails_even_with_allow_supports(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # Gear part with 30x25 = 750 mm2 elevated overhang (>=500 mm2 for gear) -> FAIL even with allow_supports
            tris = _box_tris(0, 0, 0, 40, 40, 2) + _box_tris(5, 5, 10, 35, 30, 14)
            p = _write_stl(Path(td) / "output_shaft_gear.stl", tris)
            res = dfm_gate.run_dfm_gate([p], allow_multi_body=True, allow_supports=True)
            self.assertEqual(res["status"], "FAIL")
            self.assertTrue(any("EXTREME_FLAT_OVERHANG" in h for h in res["mechanical_checklist_hints"]))

    def test_solid_block_waste_warns_and_allow_solid_overrides(self) -> None:
        """Bulky near-solid brick (32x22x64 mm, 45 cm3, ~100% fill) triggers SOLID_BLOCK_WASTE WARN (DFM-SOLID-01)."""
        with tempfile.TemporaryDirectory() as td:
            p = _write_stl(Path(td) / "grip.stl", _box_tris(0, 0, 0, 32, 22, 64))
            res = dfm_gate.run_dfm_gate([p])
            self.assertEqual(res["status"], "PASS")
            self.assertEqual(len(res["solid_block_waste_parts"]), 1)
            self.assertEqual(res["solid_block_waste_parts"][0]["file"], "grip.stl")
            self.assertGreater(res["solid_block_waste_parts"][0]["solid_fill_ratio"], 0.95)
            self.assertTrue(any("SOLID_BLOCK_WASTE [WARN]" in h for h in res["mechanical_checklist_hints"]))

            res_ok = dfm_gate.run_dfm_gate([p], allow_solid_parts={"grip.stl"})
            self.assertEqual(res_ok["solid_block_waste_parts"], [])


if __name__ == "__main__":
    unittest.main()
