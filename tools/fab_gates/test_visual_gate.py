#!/usr/bin/env python3
"""Unit tests for `tools/fab_gates/visual_gate.py` (pure stdlib, no browser required)."""

from __future__ import annotations

import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import visual_gate as vg


def _make_png(width: int, height: int, varied: bool) -> bytes:
    def _chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    rows = bytearray()
    for y in range(height):
        rows.append(0)  # filter type 0
        for x in range(width):
            if varied:
                c = 240 if ((x // 10 + y // 10) % 2 == 0) else 20
            else:
                c = 255
            rows.extend((c, c, c))
    idat = zlib.compress(bytes(rows))
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


class TestVisualGate(unittest.TestCase):
    def test_analyze_png_nonblank_and_blank(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p_blank = Path(td) / "blank.png"
            p_blank.write_bytes(_make_png(120, 120, varied=False))
            r_blank = vg._analyze_png_nonblank(p_blank)
            self.assertTrue(r_blank["valid_png"])
            self.assertFalse(r_blank["non_blank"])

            p_ok = Path(td) / "ok.png"
            p_ok.write_bytes(_make_png(120, 120, varied=True))
            r_ok = vg._analyze_png_nonblank(p_ok)
            self.assertTrue(r_ok["valid_png"])
            self.assertTrue(r_ok["non_blank"])
            self.assertGreater(r_ok["std_dev"], 3.0)

            p_bad = Path(td) / "bad.png"
            p_bad.write_bytes(b"not a png")
            r_bad = vg._analyze_png_nonblank(p_bad)
            self.assertFalse(r_bad["valid_png"])

    def test_visual_gate_missing_pcb_svg_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "guide").mkdir()
            (ws / "guide" / "index.html").write_text("<html><body><canvas></canvas></body></html>", encoding="utf-8")
            with mock.patch.object(vg, "_find_chrome", return_value=None):
                rep = vg.run_visual_gate(ws)
            self.assertEqual(rep["status"], "FAIL")
            self.assertEqual(rep["shots"]["pcb_fcu"]["status"], "MISSING_SOURCE")

    def test_visual_gate_nan_svg_bug_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "electronics" / "pcb").mkdir(parents=True)
            (ws / "guide").mkdir(parents=True)
            svg = '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200"><rect x="10" y="10" width="180" height="180" fill="#111"/></svg>'
            (ws / "electronics" / "pcb" / "board-fcu.svg").write_text(svg, encoding="utf-8")
            (ws / "guide" / "index.html").write_text(
                '<!-- fab-cockpit-builder:v1.5 --><html><body><canvas></canvas><svg><rect x="NaN" y="0" width="10" height="10"/></svg></body></html>',
                encoding="utf-8",
            )
            with mock.patch.object(vg, "_find_chrome", return_value=None), mock.patch.object(
                vg, "_render_svg_to_png", return_value="unavailable"
            ):
                rep = vg.run_visual_gate(ws)
            self.assertEqual(rep["status"], "FAIL")
            self.assertTrue(rep["cockpit_audit"]["has_nan_svg_bug"])

    def test_visual_gate_clean_workspace_writes_report(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "electronics" / "pcb").mkdir(parents=True)
            (ws / "guide").mkdir(parents=True)
            svg = '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200"><rect x="10" y="10" width="180" height="180" fill="#0F766E"/></svg>'
            (ws / "electronics" / "pcb" / "board-fcu.svg").write_text(svg, encoding="utf-8")
            (ws / "guide" / "index.html").write_text(
                '<!-- fab-cockpit-builder:v1.5 --><html><body><canvas></canvas><svg><rect x="0" y="0" width="20" height="20"/></svg>F.Cu</body></html>',
                encoding="utf-8",
            )

            def _fake_render(_src: Path, out_png: Path, size: int = 1400) -> str:
                out_png.write_bytes(_make_png(120, 120, varied=True))
                return "mock"

            with mock.patch.object(vg, "_find_chrome", return_value=None), mock.patch.object(
                vg, "_render_svg_to_png", side_effect=_fake_render
            ):
                rep = vg.run_visual_gate(ws)
            self.assertEqual(rep["status"], "PASS", rep)
            self.assertTrue(rep["cockpit_audit"]["uses_standard_cockpit_builder"])
            self.assertTrue((ws / "guide" / "_qa_shots" / "visual_qa_report.json").is_file())


if __name__ == "__main__":
    unittest.main()
