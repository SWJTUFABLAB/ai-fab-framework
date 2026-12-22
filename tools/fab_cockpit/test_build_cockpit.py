"""Unit tests for build_cockpit.py and subpages.py slice_estimates rendering."""
from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_COCKPIT_DIR = _REPO_ROOT / "tools" / "fab_cockpit"
_GATES_DIR = _REPO_ROOT / "tools" / "fab_gates"
for _p in (str(_COCKPIT_DIR), str(_GATES_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import build_cockpit  # noqa: E402
import cockpit_gate  # noqa: E402


def _write_cube_stl(path: Path, size: float = 10.0) -> None:
    """Write a minimal watertight binary STL cube (12 triangles)."""
    s = float(size)
    verts = [
        (0.0, 0.0, 0.0), (s, 0.0, 0.0), (s, s, 0.0), (0.0, s, 0.0),
        (0.0, 0.0, s), (s, 0.0, s), (s, s, s), (0.0, s, s),
    ]
    tris = [
        (0, 2, 1), (0, 3, 2),  # bottom
        (4, 5, 6), (4, 6, 7),  # top
        (0, 1, 5), (0, 5, 4),  # front
        (2, 3, 7), (2, 7, 6),  # back
        (1, 2, 6), (1, 6, 5),  # right
        (3, 0, 4), (3, 4, 7),  # left
    ]
    buf = bytearray(b"test cube binary stl".ljust(80, b" "))
    buf.extend(struct.pack("<I", len(tris)))
    for a, b, c in tris:
        buf.extend(struct.pack("<3f", 0.0, 0.0, 0.0))
        for idx in (a, b, c):
            buf.extend(struct.pack("<3f", *verts[idx]))
        buf.extend(struct.pack("<H", 0))
    path.write_bytes(bytes(buf))


def _create_workspace(
    tmp: Path,
    *,
    report: dict | None = None,
    custom_print_jobs: list[dict] | None = None,
) -> Path:
    """Create a minimal workspace with STLs, manifest, and optional fab-check-report.json."""
    guide_dir = tmp / "guide"
    stl_dir = tmp / "stl"
    guide_dir.mkdir(parents=True, exist_ok=True)
    stl_dir.mkdir(parents=True, exist_ok=True)

    _write_cube_stl(stl_dir / "housing.stl", size=20.0)
    _write_cube_stl(stl_dir / "lid.stl", size=12.0)

    manifest: dict = {
        "title": "Slice Estimate Test Box",
        "version": "v0.1.0",
        "case_id": "test_slice_box",
        "stage": 4,
        "parts": [
            {
                "name": "主壳体",
                "stl": "../stl/housing.stl",
                "color": "#C67A3B",
                "process": "FDM PETG",
                "qty": 1,
                "step": 1,
            },
            {
                "name": "上盖",
                "stl": "../stl/lid.stl",
                "color": "#4A7C9B",
                "process": "FDM PETG",
                "qty": 1,
                "step": 2,
            },
        ],
        "assembly_steps": [
            {"step": 1, "title": "打印并检查主壳体", "desc": "检查孔位与壁厚"},
            {"step": 2, "title": "装配上盖", "desc": "扣合上盖并确认间隙"},
        ],
        "checklist": [
            {"gate": "G1", "item": "STL 水密通过"},
        ],
    }
    if custom_print_jobs is not None:
        manifest["manufacturing_plan"] = {"print_jobs": custom_print_jobs}

    manifest_path = guide_dir / "cockpit-manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    if report is not None:
        (tmp / "fab-check-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return manifest_path


class TestBuildCockpitSliceEstimates(unittest.TestCase):
    """Verify slice_estimates flows from fab-check-report.json to index.html and manufacturing.html."""

    def test_geometry_fallback_e2_renders_in_cockpit_and_manufacturing(self) -> None:
        report = {
            "overall_status": "PASS",
            "evidence_level": "E2_calc",
            "summary": {
                "gates_run": 2,
                "gates_passed": 2,
                "gates_warned": 0,
                "gates_failed": 0,
                "total_errors": 0,
                "total_warnings": 0,
            },
            "gates": {
                "stl_gate": {"status": "PASS", "errors": [], "warnings": [], "summary": "2 watertight STLs"},
                "dfm_gate": {"status": "PASS", "errors": [], "warnings": [], "summary": "All wall checks OK"},
            },
            "slice_estimates": {
                "source": "geometry_fallback_e2",
                "slicer_flavor": "none",
                "material": "petg",
                "infill_pct": 15,
                "layer_height_mm": 0.2,
                "total_filament_g": 18.4,
                "total_time_sec": 4320,
                "total_time_str": "1h 12m",
                "parts": [
                    {
                        "file": "housing.stl",
                        "source": "geometry_fallback_e2",
                        "filament_g": 12.6,
                        "time_sec": 2880,
                        "time_str": "48m",
                        "layer_count": 100,
                        "support_detected": False,
                    },
                    {
                        "file": "lid.stl",
                        "source": "geometry_fallback_e2",
                        "filament_g": 5.8,
                        "time_sec": 1440,
                        "time_str": "24m",
                        "layer_count": 60,
                        "support_detected": False,
                    },
                ],
            },
        }
        with tempfile.TemporaryDirectory() as td:
            manifest_path = _create_workspace(Path(td), report=report)
            out_html = build_cockpit.compile_cockpit(manifest_path)
            mfg_html_path = out_html.parent / "manufacturing.html"

            idx_text = out_html.read_text(encoding="utf-8")
            mfg_text = mfg_html_path.read_text(encoding="utf-8")

            # Cockpit Section 06 assertions
            self.assertIn("切片耗材与打印时长估算", idx_text)
            self.assertIn("geometry_fallback_e2", idx_text)
            self.assertIn("18.4 g", idx_text)
            self.assertIn("1h 12m", idx_text)
            self.assertIn("housing.stl", idx_text)
            self.assertIn("lid.stl", idx_text)
            self.assertIn("合计（共 2 件）", idx_text)

            # Manufacturing plan assertions
            self.assertIn("slice-summary-bar", mfg_text)
            self.assertIn("slice-pill-e2", mfg_text)
            self.assertIn("切片估算（耗材/耗时）", mfg_text)
            self.assertIn("12.6 g", mfg_text)
            self.assertIn("100 层", mfg_text)
            self.assertIn("slice-total-row", mfg_text)
            self.assertIn("18.4 g · 1h 12m", mfg_text)

            # Cockpit gate audit passes with zero errors
            audit = cockpit_gate.audit_cockpit_html(out_html, allow_parent_links=True)
            self.assertEqual(audit.get("status"), "PASS", f"cockpit_gate failed: {audit.get('checks')}")

    def test_slicer_cli_and_support_warning_with_custom_print_jobs(self) -> None:
        report = {
            "overall_status": "PASS",
            "evidence_level": "E2_calc",
            "summary": {
                "gates_run": 1,
                "gates_passed": 1,
                "gates_warned": 0,
                "gates_failed": 0,
                "total_errors": 0,
                "total_warnings": 0,
            },
            "gates": {
                "stl_gate": {"status": "PASS", "errors": [], "warnings": [], "summary": "OK"},
            },
            "slice_estimates": {
                "source": "slicer_cli",
                "slicer_flavor": "bambu",
                "material": "pla",
                "infill_pct": 20,
                "layer_height_mm": 0.16,
                "total_filament_g": 42.5,
                "total_time_sec": 7500,
                "total_time_str": "2h 05m",
                "parts": [
                    {
                        "file": "housing.stl",
                        "source": "slicer_cli",
                        "filament_g": 30.0,
                        "time_sec": 5400,
                        "time_str": "1h 30m",
                        "layer_count": 125,
                        "support_detected": True,
                    },
                    {
                        "file": "lid.stl",
                        "source": "slicer_cli",
                        "filament_g": 12.5,
                        "time_sec": 2100,
                        "time_str": "35m",
                        "layer_count": 75,
                        "support_detected": False,
                    },
                ],
            },
        }
        custom_jobs = [
            {
                "name": "主壳体",
                "stl": "../stl/housing.stl",
                "material": "PLA 哑光黑",
                "orientation": "底面平放",
                "settings": "0.16mm · 3 墙 · 20%",
                "qty": 1,
            },
            {
                "name": "上盖",
                "stl": "../stl/lid.stl",
                "material": "PLA 哑光黑",
                "orientation": "顶面朝下",
                "settings": "0.16mm · 3 墙 · 20%",
                "qty": 1,
            },
        ]
        with tempfile.TemporaryDirectory() as td:
            manifest_path = _create_workspace(Path(td), report=report, custom_print_jobs=custom_jobs)
            out_html = build_cockpit.compile_cockpit(manifest_path)
            mfg_html_path = out_html.parent / "manufacturing.html"

            idx_text = out_html.read_text(encoding="utf-8")
            mfg_text = mfg_html_path.read_text(encoding="utf-8")

            self.assertIn("slicer_cli · Bambu Studio 真实切片", idx_text)
            self.assertIn("fc-st-pass", idx_text)
            self.assertIn("⚠️ 需支撑", idx_text)
            self.assertIn("⚠️ 1 件需支撑", idx_text)

            self.assertIn("slice-pill-cli", mfg_text)
            self.assertIn("slicer_cli · Bambu Studio 真实切片", mfg_text)
            self.assertIn("⚠️ 需支撑", mfg_text)
            self.assertIn('colspan="6"', mfg_text)
            self.assertIn("42.5 g · 2h 05m", mfg_text)

            audit = cockpit_gate.audit_cockpit_html(out_html, allow_parent_links=True)
            self.assertEqual(audit.get("status"), "PASS", f"cockpit_gate failed: {audit.get('checks')}")

    def test_backward_compatible_without_slice_estimates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            manifest_path = _create_workspace(Path(td), report=None)
            out_html = build_cockpit.compile_cockpit(manifest_path)
            mfg_html_path = out_html.parent / "manufacturing.html"

            idx_text = out_html.read_text(encoding="utf-8")
            mfg_text = mfg_html_path.read_text(encoding="utf-8")

            self.assertNotIn("切片耗材与打印时长估算", idx_text)
            self.assertNotIn('<div class="slice-summary-bar">', mfg_text)
            self.assertNotIn("切片估算（耗材/耗时）", mfg_text)
            self.assertNotIn('<tr class="slice-total-row">', mfg_text)

            audit = cockpit_gate.audit_cockpit_html(out_html, allow_parent_links=True)
            self.assertEqual(audit.get("status"), "PASS", f"cockpit_gate failed: {audit.get('checks')}")

    def test_auto_discovers_mech_spec_kinematics_and_step_enhancements(self) -> None:
        """Auto-discover ../design/mech-spec.json kinematics & emit HUD stack, auto-play, step focus, ctx/hw chips."""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            manifest_path = _create_workspace(ws, report=None)
            mf = json.loads(manifest_path.read_text(encoding="utf-8"))
            mf["context_volumes"] = [
                {"name": "28BYJ-48 步进电机", "dims": [28, 19, 28], "pos": [0, 0, 10], "step": 1}
            ]
            mf["hardware_items"] = [
                {"name": "M3×12 螺丝", "qty": 4, "step": 2}
            ]
            manifest_path.write_text(json.dumps(mf, ensure_ascii=False, indent=2), encoding="utf-8")

            design_dir = ws / "design"
            design_dir.mkdir(parents=True, exist_ok=True)
            (design_dir / "mech-spec.json").write_text(
                json.dumps({
                    "schema": "fab-mech-spec/v1",
                    "kinematics": {
                        "schema": "fab-kinematics/v1",
                        "joints": [
                            {
                                "id": "drive_joint",
                                "label": "驱动轴",
                                "type": "revolute",
                                "axis": [0, 1, 0],
                                "pivot_mm": [0, 0, 10],
                                "range": [-90, 90],
                                "parts": ["housing.stl"],
                            },
                            {
                                "id": "follower_joint",
                                "label": "从动盖",
                                "type": "revolute",
                                "axis": [0, 1, 0],
                                "pivot_mm": [0, 0, 10],
                                "range": [-30, 30],
                                "parts": ["lid.stl"],
                            },
                        ],
                        "couplings": [
                            {"driver": "drive_joint", "driven": "follower_joint", "ratio": -0.333, "offset": 0}
                        ],
                    },
                }, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            out_html = build_cockpit.compile_cockpit(manifest_path)
            txt = out_html.read_text(encoding="utf-8")
            self.assertIn("drive_joint", txt)
            self.assertIn("hud-stack", txt)
            self.assertIn("自动演示", txt)
            self.assertIn("btnStepFocus", txt)
            self.assertIn("step-chip-ctx", txt)
            self.assertIn("step-chip-hw", txt)

            audit = cockpit_gate.audit_cockpit_html(out_html, allow_parent_links=False)
            self.assertEqual(audit.get("status"), "PASS", f"cockpit_gate failed: {audit.get('checks')}")
            kin_chk = next(c for c in audit["checks"] if c["id"] == "COCKPIT-KINEMATICS-01")
            step_chk = next(c for c in audit["checks"] if c["id"] == "COCKPIT-STEPS-01")
            self.assertEqual(kin_chk["status"], "PASS")
            self.assertEqual(step_chk["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
