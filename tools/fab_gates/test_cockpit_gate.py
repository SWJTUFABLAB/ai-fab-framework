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
            self.assertEqual(rep["summary"]["pass"], 6)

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

    def test_compiled_cockpit_renders_fab_check_and_e3_offline(self) -> None:
        import json

        cockpit_dir = Path(__file__).resolve().parents[1] / "fab_cockpit"
        if str(cockpit_dir) not in sys.path:
            sys.path.insert(0, str(cockpit_dir))
        import build_cockpit as bc

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            guide = ws / "guide"
            design = ws / "design"
            guide.mkdir(parents=True)
            design.mkdir(parents=True)
            (ws / "fab-check-report.json").write_text(
                json.dumps({
                    "schema": "fab-check-report/v1",
                    "overall_status": "WARN",
                    "evidence_level": "E3_measured",
                    "summary": {
                        "gates_run": 2,
                        "gates_passed": 1,
                        "gates_warned": 1,
                        "gates_failed": 0,
                        "total_errors": 0,
                        "total_warnings": 1,
                    },
                    "gates": {
                        "dfm_gate": {"status": "PASS", "errors": [], "warnings": []},
                        "firmware_gate": {"status": "WARN", "errors": [], "warnings": ["FW-MECH-01W: servo angle check"]},
                    },
                }),
                encoding="utf-8",
            )
            (design / "caliper-e3.json").write_text(
                json.dumps({
                    "schema": "fab-caliper-e3/v1",
                    "evidence_level": "E3_measured",
                    "printer": "Bambu A1",
                    "material": "PLA Matte",
                    "updated_at": "2026-12-20",
                    "measurements": [
                        {
                            "feature": "gear_center_distance",
                            "nominal_mm": 22.0,
                            "measured_mm": 22.15,
                            "delta_mm": 0.15,
                            "recorded_at": "2026-12-20T10:00:00",
                        }
                    ],
                }),
                encoding="utf-8",
            )
            manifest = guide / "cockpit-manifest.json"
            manifest.write_text(
                json.dumps({
                    "title": "Test Cockpit E3",
                    "version": "v0.1",
                    "stage": 4,
                    "checklist": [{"gate": "G1", "item": "Verify shell fit"}],
                }),
                encoding="utf-8",
            )
            out_html = bc.compile_cockpit(manifest)
            txt = out_html.read_text(encoding="utf-8")
            self.assertIn("fc-panel", txt)
            self.assertIn("E3_measured", txt)
            self.assertIn("gear_center_distance", txt)
            self.assertIn("FW-MECH-01W", txt)
            rep = cg.audit_cockpit_html(out_html)
            self.assertEqual(rep["status"], "PASS", rep)

    def test_kinematics_gate_missing_and_bad_part_fail(self) -> None:
        import json

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "design").mkdir()
            (ws / "guide").mkdir()
            (ws / "design" / "mech-spec.json").write_text(
                json.dumps({
                    "kinematics": {
                        "joints": [{"id": "j1", "parts": ["gear.stl"]}]
                    }
                }),
                encoding="utf-8",
            )
            idx = ws / "guide" / "index.html"
            idx.write_text(
                '<html><body><canvas></canvas><script>const PARTS = [{"file":"gear.stl"}]; const KINEMATICS = null;</script></body></html>',
                encoding="utf-8",
            )
            rep = cg.audit_cockpit_html(idx)
            chk = next(c for c in rep["checks"] if c["id"] == "COCKPIT-KINEMATICS-01")
            self.assertEqual(chk["status"], "FAIL")

            idx.write_text(
                '<html><body><canvas></canvas><script>const PARTS = [{"file":"gear.stl"}]; '
                'const KINEMATICS = {"joints":[{"id":"j1","parts":["ghost.stl"]}]};</script></body></html>',
                encoding="utf-8",
            )
            rep2 = cg.audit_cockpit_html(idx)
            chk2 = next(c for c in rep2["checks"] if c["id"] == "COCKPIT-KINEMATICS-01")
            self.assertEqual(chk2["status"], "FAIL")

            idx.write_text(
                '<html><body><canvas></canvas><script>const PARTS = [{"file":"gear.stl"}]; '
                'const KINEMATICS = {"joints":[{"id":"j1","parts":["gear.stl"]}]};</script></body></html>',
                encoding="utf-8",
            )
            rep3 = cg.audit_cockpit_html(idx)
            chk3 = next(c for c in rep3["checks"] if c["id"] == "COCKPIT-KINEMATICS-01")
            self.assertEqual(chk3["status"], "PASS")

    def test_steps_gate_orphan_and_missing_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            idx = Path(td) / "index.html"
            idx.write_text(
                '<html><body><canvas></canvas><script>const PARTS = [{"file":"a.stl"},{"file":"b.stl"}]; '
                'const STEPS = [];</script></body></html>',
                encoding="utf-8",
            )
            rep = cg.audit_cockpit_html(idx)
            chk = next(c for c in rep["checks"] if c["id"] == "COCKPIT-STEPS-01")
            self.assertEqual(chk["status"], "FAIL")

            idx.write_text(
                '<html><body><canvas></canvas><script>const PARTS = [{"file":"a.stl","step":1},{"file":"b.stl"}]; '
                'const STEPS = [{"step":1,"title":"Step 1","desc":"Install A","parts":["a"]}];</script></body></html>',
                encoding="utf-8",
            )
            rep2 = cg.audit_cockpit_html(idx)
            chk2 = next(c for c in rep2["checks"] if c["id"] == "COCKPIT-STEPS-01")
            self.assertEqual(chk2["status"], "FAIL")
            self.assertIn("b.stl", chk2["message"])

            idx.write_text(
                '<html><body><canvas></canvas><script>const PARTS = [{"file":"a.stl","step":1},{"file":"b.stl","step":2}]; '
                'const STEPS = [{"step":1,"title":"S1","desc":"A","parts":["a"]},{"step":2,"title":"S2","desc":"B","parts":["b"]}];</script></body></html>',
                encoding="utf-8",
            )
            rep3 = cg.audit_cockpit_html(idx)
            chk3 = next(c for c in rep3["checks"] if c["id"] == "COCKPIT-STEPS-01")
            self.assertEqual(chk3["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
