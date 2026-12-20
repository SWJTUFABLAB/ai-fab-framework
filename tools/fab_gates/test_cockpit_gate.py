#!/usr/bin/env python3
"""Unit tests for `tools/fab_gates/cockpit_gate.py`."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cockpit_gate as cg


class TestCockpitGate(unittest.TestCase):
    def test_clean_offline_cockpit_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "manufacturing.html").write_text("<html><body>ok</body></html>", encoding="utf-8")
            idx = p / "index.html"
            idx.write_text(
                """<!doctype html>
<html><body>
  <a href="manufacturing.html">BOM</a>
  <canvas id="v3d"></canvas>
  <svg viewBox="0 0 100 100"><rect x="10" y="10" width="80" height="80"/></svg>
  <script>const WIRING_3D = {"wires": [{"id": "w0"}], "qa": {"collision_count": 0, "module_overlap_count": 0}};</script>
</body></html>""",
                encoding="utf-8",
            )
            rep = cg.audit_cockpit_html(idx)
            self.assertEqual(rep["status"], "PASS", rep)
            self.assertEqual(rep["summary"]["pass"], 4)

    def test_external_cdn_script_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            idx = Path(td) / "index.html"
            fake_url = "https://" + "cdn.example.invalid/three.min.js"
            idx.write_text(
                f'<html><head><script src="{fake_url}"></script></head><body><canvas></canvas></body></html>',
                encoding="utf-8",
            )
            rep = cg.audit_cockpit_html(idx)
            self.assertEqual(rep["status"], "FAIL")
            chk = next(c for c in rep["checks"] if c["id"] == "COCKPIT-CDN-01")
            self.assertEqual(chk["status"], "FAIL")

    def test_broken_companion_link_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            idx = Path(td) / "index.html"
            idx.write_text(
                '<html><body><a href="missing-doc.html">Doc</a><canvas></canvas></body></html>',
                encoding="utf-8",
            )
            rep = cg.audit_cockpit_html(idx)
            self.assertEqual(rep["status"], "FAIL")
            chk = next(c for c in rep["checks"] if c["id"] == "COCKPIT-LINKS-01")
            self.assertEqual(chk["status"], "FAIL")

    def test_svg_nan_and_wiring_collision_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            idx = Path(td) / "index.html"
            idx.write_text(
                """<html><body>
  <canvas></canvas>
  <svg><rect x="NaN" y="0" width="10" height="10"/></svg>
  <script>const WIRING_3D = {"wires": [{"id": "w0"}], "qa": {"collision_count": 2, "module_overlap_count": 0}};</script>
</body></html>""",
                encoding="utf-8",
            )
            rep = cg.audit_cockpit_html(idx)
            self.assertEqual(rep["status"], "FAIL")
            p_chk = next(c for c in rep["checks"] if c["id"] == "COCKPIT-PAYLOAD-01")
            w_chk = next(c for c in rep["checks"] if c["id"] == "COCKPIT-WIRING3D-01")
            self.assertEqual(p_chk["status"], "FAIL")
            self.assertEqual(w_chk["status"], "FAIL")

    def test_leaked_absolute_path_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            idx = Path(td) / "index.html"
            idx.write_text(
                '<html><body><a href="/Users/demo/project/body.stl">STL</a><canvas></canvas></body></html>',
                encoding="utf-8",
            )
            rep = cg.audit_cockpit_html(idx, allow_parent_links=True)
            self.assertEqual(rep["status"], "FAIL")
            chk = next(c for c in rep["checks"] if c["id"] == "COCKPIT-LINKS-01")
            self.assertEqual(chk["status"], "FAIL")
            self.assertIn("leaked_absolute_path", chk["message"])


if __name__ == "__main__":
    unittest.main()
