"""Unit tests for tools/fab_gates/visual_gate.py PNG filter decoding (PIT-001)."""
from __future__ import annotations

import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from tools.fab_gates.visual_gate import _analyze_png_nonblank, _unfilter_png_scanlines


def _write_sub_filtered_png(path: Path, width: int = 200, height: int = 200) -> None:
    """Write a valid RGB PNG using PNG filter type 1 (Sub) with a white background and dark center box."""
    stride = width * 3
    rows = bytearray()
    for y in range(height):
        raw_row = bytearray([255] * stride)
        if 60 <= y <= 140:
            for x in range(60, 140):
                raw_row[x * 3 : x * 3 + 3] = bytes((40, 45, 55))
        # Apply PNG Sub filter (type 1): flat regions become 0 residuals!
        filt = bytearray(stride)
        for i in range(stride):
            left = raw_row[i - 3] if i >= 3 else 0
            filt[i] = (raw_row[i] - left) & 0xFF
        rows.append(1)
        rows.extend(filt)

    def _chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + _chunk(b"IEND", b"")
    path.write_bytes(png)


class TestVisualGatePngNonblank(unittest.TestCase):
    def test_sub_filtered_white_ortho_sheet_is_detected_as_nonblank(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sub_filtered_ortho.png"
            _write_sub_filtered_png(p)
            res = _analyze_png_nonblank(p)
            self.assertTrue(res["valid_png"])
            self.assertTrue(res["non_blank"], res)
            self.assertGreater(res["center_std_dev"], 10.0)

    def test_pure_python_unfilter_reconstructs_sub_filter_pixels(self) -> None:
        # 4x2 RGB image: [255,255,255] then [40,45,55] x 3
        raw_row = bytes([255, 255, 255, 40, 45, 55, 40, 45, 55, 40, 45, 55])
        filt = bytearray(len(raw_row))
        for i in range(len(raw_row)):
            left = raw_row[i - 3] if i >= 3 else 0
            filt[i] = (raw_row[i] - left) & 0xFF
        payload = bytes([1]) + bytes(filt)
        rows = _unfilter_png_scanlines(payload, width=4, height=1, bpp=3, max_rows=1)
        self.assertEqual(bytes(rows[0]), raw_row)


if __name__ == "__main__":
    unittest.main()
