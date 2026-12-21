#!/usr/bin/env python3
"""Unit tests for tools/fab_gates/stl_gate.py."""

from __future__ import annotations

import struct
import tempfile
import unittest
from pathlib import Path

from tools.fab_gates.stl_gate import (
    check_bbox_overlap,
    check_stl_watertight,
    parse_binary_stl,
)


def _write_cube_stl(path: Path, origin: tuple[float, float, float] = (0.0, 0.0, 0.0), size: float = 10.0, drop_last_tri: bool = False) -> None:
    ox, oy, oz = origin
    s = size
    verts = [
        (ox, oy, oz), (ox + s, oy, oz), (ox + s, oy + s, oz), (ox, oy + s, oz),
        (ox, oy, oz + s), (ox + s, oy, oz + s), (ox + s, oy + s, oz + s), (ox, oy + s, oz + s),
    ]
    faces = [
        (0, 2, 1), (0, 3, 2),
        (4, 5, 6), (4, 6, 7),
        (0, 1, 5), (0, 5, 4),
        (3, 7, 6), (3, 6, 2),
        (0, 4, 7), (0, 7, 3),
        (1, 2, 6), (1, 6, 5),
    ]
    if drop_last_tri:
        faces = faces[:-1]
    buf = bytearray(80)
    buf += struct.pack("<I", len(faces))
    for i0, i1, i2 in faces:
        buf += struct.pack("<3f3f3f3fH", 0.0, 0.0, 1.0, *verts[i0], *verts[i1], *verts[i2], 0)
    path.write_bytes(bytes(buf))


class TestStlGate(unittest.TestCase):
    def test_watertight_cube_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "cube.stl"
            _write_cube_stl(p, size=15.0)
            info = parse_binary_stl(p)
            self.assertTrue(info["watertight"])
            self.assertEqual(info["open_edges"], 0)
            self.assertEqual(info["triangles"], 12)
            self.assertEqual(info["size_mm"], [15.0, 15.0, 15.0])

            res = check_stl_watertight([p])
            self.assertEqual(res["status"], "PASS")

    def test_open_mesh_fails_watertight(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "open.stl"
            _write_cube_stl(p, drop_last_tri=True)
            res = check_stl_watertight([p])
            self.assertEqual(res["status"], "FAIL")
            self.assertGreater(res["open_edges"], 0)

    def test_empty_list_returns_empty(self) -> None:
        res = check_stl_watertight([])
        self.assertEqual(res["status"], "EMPTY")

    def test_bbox_overlap_detection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            a = Path(td) / "a.stl"
            b = Path(td) / "b.stl"
            c = Path(td) / "c.stl"
            _write_cube_stl(a, origin=(0.0, 0.0, 0.0), size=10.0)
            _write_cube_stl(b, origin=(5.0, 5.0, 5.0), size=10.0)
            _write_cube_stl(c, origin=(20.0, 0.0, 0.0), size=10.0)
            ia, ib, ic = parse_binary_stl(a), parse_binary_stl(b), parse_binary_stl(c)
            self.assertTrue(check_bbox_overlap(ia, ib)["collides"])
            self.assertFalse(check_bbox_overlap(ia, ic)["collides"])


if __name__ == "__main__":
    unittest.main()
