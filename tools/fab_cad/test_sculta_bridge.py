#!/usr/bin/env python3
"""Unit tests for tools/fab_cad/sculta_bridge.py and scripts/doctor.py Sculta probe."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools" / "fab_cad"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import doctor  # noqa: E402
import sculta_bridge as sb  # noqa: E402


SAMPLE_STEP_MM = """ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('Sculta STEP'),'2;1');
ENDSEC;
DATA;
#10=(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.));
#20=CARTESIAN_POINT('',(-12.5, -12.5, 0.0));
#21=CARTESIAN_POINT('',(12.5, 12.5, 5.0));
#22=CARTESIAN_POINT('',(0.0, 0.0, 85.34));
#30=VERTEX_POINT('',#20);
#31=VERTEX_POINT('',#21);
#40=CYLINDRICAL_SURFACE('',#100,12.5);
#41=CYLINDRICAL_SURFACE('',#101,3.05);
#42=CONICAL_SURFACE('',#102,31.4,0.785);
#43=PLANE('',#103);
ENDSEC;
END-ISO-10303-21;
"""


class TestScultaBridge(unittest.TestCase):
    def test_ensure_mm_preamble_prepends_and_is_idempotent(self) -> None:
        raw = "knob = cyl(12.5, 5.0, z0=0)\n"
        out = sb.ensure_mm_preamble(raw)
        self.assertTrue(out.startswith('units("mm")\n'))
        self.assertEqual(sb.ensure_mm_preamble(out), out)

        with_comment = '# header\nunits("mm")\nbase = box(10, 10, 10)\n'
        self.assertEqual(sb.ensure_mm_preamble(with_comment), with_comment)

    def test_detect_script_warnings_flags_revolve_and_non_mm(self) -> None:
        w1 = sb.detect_script_warnings('units("mm")\na = revolve([(30, 0), (32, 0), (31, 1)])\n')
        self.assertTrue(any("SCULTA_REVOLVE_DISC_CLOSURE" in msg for msg in w1))

        w2 = sb.detect_script_warnings('units("m")\na = box(1, 1, 1)\n')
        self.assertTrue(any("SCULTA_NON_MM_UNIT" in msg for msg in w2))

        w3 = sb.detect_script_warnings('units("mm")\na = cone(31.42, 32.27, 0.85) | cut(cone(31.38, 30.53, 0.85))\n')
        self.assertEqual(w3, [])

    def test_audit_step_file_extracts_vertex_bbox_and_surfaces(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sp = Path(td) / "knob.step"
            sp.write_text(SAMPLE_STEP_MM, encoding="utf-8")
            res = sb.audit_step_file(sp)
            self.assertTrue(res["exists"])
            self.assertTrue(res["valid_iso_10303_21"])
            self.assertTrue(res["unit_mm"])
            self.assertEqual(res["vertex_points"], 2)
            self.assertEqual(res["cylindrical_surfaces"], 2)
            self.assertEqual(res["conical_surfaces"], 1)
            self.assertEqual(res["planes"], 1)
            # Ignores #22 (plane origin at Z=85.34) since only #20 and #21 are VERTEX_POINTs
            self.assertEqual(res["vertex_bbox_min_mm"], [-12.5, -12.5, 0.0])
            self.assertEqual(res["vertex_bbox_max_mm"], [12.5, 12.5, 5.0])

    def test_find_sculta_env_and_missing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake_bin = Path(td) / "sculta"
            fake_bin.write_text("#!/bin/sh\necho sculta 0.4.7\n", encoding="utf-8")
            fake_bin.chmod(0o755)
            with mock.patch.object(sb, "_probe_version", return_value="sculta 0.4.7"):
                found = sb.find_sculta(sculta_bin=str(fake_bin))
                self.assertIsNotNone(found)
                assert found is not None
                self.assertEqual(found.mode, "env")
                self.assertEqual(found.version, "sculta 0.4.7")

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SCULTA_BIN", None)
            with mock.patch("shutil.which", return_value=None), mock.patch("os.path.exists", return_value=False):
                self.assertIsNone(sb.find_sculta(allow_npx=False))

    def test_eval_script_strict_pass_and_step_audit(self) -> None:
        fake_binary = sb.ScultaBinary(cmd=("/usr/local/bin/sculta",), version="sculta 0.4.7", mode="native")
        fake_stdout = json.dumps({
            "ok": True,
            "boolean_approximate": False,
            "elapsed_ms": 24.5,
            "parts": {"knob": {"watertight": True, "tris": 700}},
            "lint": {"clean": True, "contacts": [], "findings": []},
            "warnings": [],
        })

        with tempfile.TemporaryDirectory() as td:
            step_out = Path(td) / "knob.step"

            def fake_run(cmd, capture_output, text, timeout):
                self.assertIn("--unit", cmd)
                self.assertIn("mm", cmd)
                self.assertIn("--strict", cmd)
                step_out.write_text(SAMPLE_STEP_MM, encoding="utf-8")
                return mock.Mock(returncode=0, stdout=fake_stdout, stderr="")

            with mock.patch.object(sb, "find_sculta", return_value=fake_binary), mock.patch("subprocess.run", side_effect=fake_run):
                res = sb.eval_script("knob = cyl(12.5, 5.0, z0=0)", outputs=[step_out])
                self.assertTrue(res["ok"])
                self.assertFalse(res["boolean_approximate"])
                self.assertEqual(res["engine_ms"], 24.5)
                self.assertEqual(len(res["step_audits"]), 1)
                self.assertEqual(res["step_audits"][0]["cylindrical_surfaces"], 2)

    def test_eval_script_rejects_strict_exit_code_3(self) -> None:
        fake_binary = sb.ScultaBinary(cmd=("/usr/local/bin/sculta",), version="sculta 0.4.7", mode="native")
        with mock.patch.object(sb, "find_sculta", return_value=fake_binary), mock.patch(
            "subprocess.run",
            return_value=mock.Mock(returncode=3, stdout="SCULTA_BOOLEAN_APPROXIMATE", stderr=""),
        ):
            with self.assertRaises(sb.ScultaBooleanError):
                sb.eval_script("a = box(10, 10, 10) | cut(box(10, 10, 10))")

    def test_export_project_parts_layout_and_flip(self) -> None:
        fake_binary = sb.ScultaBinary(cmd=("/usr/local/bin/sculta",), version="sculta 0.4.7", mode="native")
        seen_scripts: list[str] = []

        def fake_run(cmd, capture_output, text, timeout):
            script_text = Path(cmd[-1]).read_text(encoding="utf-8")
            seen_scripts.append(script_text)
            for idx, arg in enumerate(cmd):
                if arg == "--out" and cmd[idx + 1].endswith(".step"):
                    Path(cmd[idx + 1]).write_text(SAMPLE_STEP_MM, encoding="utf-8")
            return mock.Mock(
                returncode=0,
                stdout=json.dumps({
                    "ok": True,
                    "boolean_approximate": False,
                    "elapsed_ms": 15.0,
                    "parts": {},
                    "lint": {"clean": True, "contacts": [], "findings": []},
                    "warnings": [],
                }),
                stderr="",
            )

        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(sb, "find_sculta", return_value=fake_binary), mock.patch("subprocess.run", side_effect=fake_run):
                rep = sb.export_project_parts(
                    {
                        "base": {"expr": "base = cyl(36, 11, z0=2)", "flip_x180": True},
                        "bottom-cover": {"expr": "bottom_cover = cyl(36, 2, z0=0)", "flip_x180": False},
                    },
                    td,
                )
                self.assertTrue(rep["ok"])
                self.assertIn("base", rep["parts"])
                self.assertIn("bottom-cover", rep["parts"])
                self.assertTrue(any("base_print = base | rot(180, 0, 0) | align_z0(0)" in s for s in seen_scripts))
                self.assertTrue(any("bottom_cover_print = bottom_cover | align_z0(0)" in s for s in seen_scripts))

    def test_doctor_includes_sculta_optional_check(self) -> None:
        diag = doctor.run_diagnostics()
        ids = {c["id"] for c in diag["checks"]}
        self.assertIn("sculta", ids)
        self.assertIn("sculta_bridge (Optional External B-Rep STEP/3MF)", diag["gates"])


if __name__ == "__main__":
    unittest.main()
