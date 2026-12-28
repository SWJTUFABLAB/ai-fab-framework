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

    def test_gate_c_evidence_tiers_3way_lens_layers_and_hotspots(self) -> None:
        """PRD v0.4 Gate C: 5-tier Evidence Badge, SSOT DAG pill, 3-way lens, L1/L2/L3 HUD, and 3D hotspots."""
        self.assertEqual(build_cockpit.compute_evidence_tier(1, None, None, False)["tier"], 0)
        self.assertEqual(build_cockpit.compute_evidence_tier(3, None, None, True)["tier"], 1)
        self.assertEqual(
            build_cockpit.compute_evidence_tier(4, {"overall_status": "PASS"}, None, True)["tier"], 2
        )
        self.assertEqual(
            build_cockpit.compute_evidence_tier(
                4,
                {"overall_status": "PASS", "slice_estimates": {"source": "slicer_cli"}},
                None,
                True,
            )["tier"],
            3,
        )
        self.assertEqual(
            build_cockpit.compute_evidence_tier(
                4,
                {"overall_status": "PASS"},
                {"verified": True, "measurements": [{"id": "m1", "measured_mm": 20.1}]},
                True,
            )["tier"],
            4,
        )
        # Stale E3 record must NOT claim Tier 4
        self.assertEqual(
            build_cockpit.compute_evidence_tier(
                4,
                {"overall_status": "PASS", "evidence_level": "E3_measured"},
                {"verified": True, "stale": True, "measurements": [{"id": "m1"}]},
                True,
            )["tier"],
            2,
        )

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            report = {
                "overall_status": "WARN",
                "evidence_level": "E2_calc",
                "summary": {
                    "gates_run": 2,
                    "gates_passed": 1,
                    "gates_warned": 1,
                    "gates_failed": 0,
                    "total_errors": 0,
                    "total_warnings": 1,
                },
                "gates": {
                    "dfm_gate": {
                        "status": "WARN",
                        "errors": [],
                        "warnings": ["thin wall"],
                        "files": [
                            {
                                "file": "housing.stl",
                                "wall_thickness": {
                                    "hotspots": [
                                        {"severity": "WARN", "thickness_mm": 1.05, "xyz_mm": [10.0, 5.0, 8.0]}
                                    ]
                                },
                            }
                        ],
                    },
                    "cots_clearance_gate": {
                        "status": "FAIL",
                        "checks": [
                            {
                                "id": "COTS-PORT-01",
                                "port_id": "USB_C",
                                "status": "FAIL",
                                "hit_xyz_mm": [12.0, 0.0, 4.2],
                                "blocking_part": "主壳体",
                            }
                        ],
                    },
                },
            }
            manifest_path = _create_workspace(ws, report=report)
            png_1x1 = (
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
                b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
                b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
            )
            img_dir = ws / "guide" / "images"
            img_dir.mkdir(parents=True, exist_ok=True)
            (img_dir / "opt_a.png").write_bytes(png_1x1)
            (img_dir / "opt_a_clay.png").write_bytes(png_1x1)
            (img_dir / "opt_a_xray.png").write_bytes(png_1x1)

            mf = json.loads(manifest_path.read_text(encoding="utf-8"))
            mf["parts"][0]["layer"] = "L3"
            mf["parts"][1]["name"] = "OLED 功能岛边框"
            mf["ssot_dag"] = {"e3_stale": True, "dirty_nodes": ["e3_record"]}
            mf["concept_options"] = [
                {
                    "title": "方案 A · 斜面终端",
                    "image": "images/opt_a.png",
                    "clay_image": "images/opt_a_clay.png",
                    "xray_image": "images/opt_a_xray.png",
                    "selected": True,
                }
            ]
            manifest_path.write_text(json.dumps(mf, ensure_ascii=False, indent=2), encoding="utf-8")

            out_html = build_cockpit.compile_cockpit(manifest_path)
            txt = out_html.read_text(encoding="utf-8")

            self.assertIn('data-evidence-tier="2"', txt)
            self.assertIn("Tier 2 · 几何仿真", txt)
            self.assertIn("SSOT DAG · E3 待复测", txt)
            self.assertIn("concept-lens-bar", txt)
            self.assertIn("概念效果图", txt)
            self.assertIn("1:1 灰模骨架", txt)
            self.assertIn("L1+L2 硬件透视", txt)
            self.assertIn("btnLayerL1", txt)
            self.assertIn("btnLayerL2", txt)
            self.assertIn("btnLayerL3", txt)
            self.assertIn("diagHotspotBar", txt)
            self.assertIn("USB_C", txt)
            self.assertIn("薄壁 1.05mm", txt)

            audit = cockpit_gate.audit_cockpit_html(out_html, allow_parent_links=True)
            self.assertEqual(audit.get("status"), "PASS", f"cockpit_gate failed: {audit.get('checks')}")

    def test_rotated_primitive_context_volumes_emit_rotation_helpers(self) -> None:
        """Primitive context_volumes with rotation_deg emit 3D rotation & AABB helpers and pass cockpit_gate."""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            manifest_path = _create_workspace(ws, report=None)
            mf = json.loads(manifest_path.read_text(encoding="utf-8"))
            mf["context_volumes"] = [
                {
                    "name": "EC11 旋转编码器（竖直安装）",
                    "shape": "cylinder",
                    "diameter_mm": 16.0,
                    "height_mm": 20.0,
                    "center": [0, 12, 18],
                    "rotation_deg": [90, 0, 0],
                    "color": "#557799",
                    "step": 1,
                },
                {
                    "name": "倾斜 OLED 模块",
                    "shape": "box",
                    "size": [27, 27, 4],
                    "center": [0, -10, 22],
                    "rotation_deg": [0, 45, 30],
                    "color": "#3366AA",
                    "step": 2,
                },
            ]
            manifest_path.write_text(json.dumps(mf, ensure_ascii=False, indent=2), encoding="utf-8")

            out_html = build_cockpit.compile_cockpit(manifest_path)
            txt = out_html.read_text(encoding="utf-8")
            self.assertIn("function primRotMatrix(rot)", txt)
            self.assertIn("function primBBoxHalf(rot, isCyl, r, sx, sy, sz)", txt)
            self.assertIn("function primRotateBuffers(b, cx, cy, cz, rot)", txt)
            self.assertIn('"rotation_deg": [90, 0, 0]', txt)
            self.assertIn('"rotation_deg": [0, 45, 30]', txt)

            audit = cockpit_gate.audit_cockpit_html(out_html, allow_parent_links=True)
            self.assertEqual(audit.get("status"), "PASS", f"cockpit_gate failed: {audit.get('checks')}")

    def test_expand_context_volumes_propagates_step_to_all_submeshes(self) -> None:
        """Multi-material COTS GLB submeshes (#m1..) inherit parent cv.step for progressive reveal."""
        with tempfile.TemporaryDirectory() as td:
            guide_dir = Path(td) / "guide"
            guide_dir.mkdir(parents=True, exist_ok=True)
            expanded = build_cockpit._expand_context_volumes(
                [
                    {
                        "id": "mcu",
                        "shape": "cots_model",
                        "model": "xiao-esp32c3",
                        "name": "XIAO ESP32C3",
                        "position": [0, 0, 10],
                        "step": 3,
                    }
                ],
                guide_dir,
            )
            self.assertGreater(len(expanded), 1, "Expected multi-material COTS model to expand into >1 submeshes")
            for sub in expanded:
                self.assertEqual(sub.get("step"), 3, f"Submesh {sub.get('id')} lost step=3")


    def test_stage0_workbench_pos_perf_01(self):
        """PRD v0.5 POS-PERF-01: Stage 0 workbench with 6 real GLBs (2 high-poly >8k tris) compiles <1.5s & <1.5MB."""
        import time

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            guide = ws / "guide"
            guide.mkdir(parents=True, exist_ok=True)
            manifest = {
                "title": "桌面空气质量监测仪（Stage 0 选型工作台）",
                "subtitle": "XIAO + Grove 免焊积木版硬件选型",
                "case_id": "fa-test-stage0-perf",
                "version": "v0.1",
                "stage": 0,
                "hardware_mode": "cots-modular",
                "hardware_path_comparison": [
                    {
                        "mode": "cots-modular",
                        "label": "免焊积木版",
                        "approx_envelope_mm": [95, 72, 34],
                        "est_bom_usd": 38,
                        "soldering": "0 焊接",
                        "lead_time": "1-2 天",
                        "envelope_note": "即插即用，适合创客工作坊",
                    },
                    {
                        "mode": "hybrid-carrier",
                        "label": "定制载板版",
                        "approx_envelope_mm": [76, 56, 22],
                        "est_bom_usd": 31,
                        "soldering": "少量直插",
                        "lead_time": "5-7 天",
                        "envelope_note": "2 层载板减薄 35%",
                    },
                ],
                "bom_preflight": {
                    "status": "PASS",
                    "summary": "6/6 模块电压域与总线无冲突",
                    "issues": [],
                },
                "bom_slots": [
                    {
                        "slot": "视觉/高算力模组",
                        "selected_model": "grove-vision-ai-module-v2",
                        "selected_name": "Grove Vision AI V2",
                        "sku": "101021112",
                        "evidence_tier": "E2",
                        "rationale": "官方 STEP 实模（高面数 >8k，应触发包络降级）",
                        "alternatives": ["XIAO ESP32S3 Sense（省体积）", "OpenMV Cam H7"],
                    },
                    {
                        "slot": "LED 驱动板",
                        "selected_model": "cob-led-driver-board-xiao",
                        "selected_name": "COB LED Driver Board",
                        "sku": "105100028",
                        "evidence_tier": "E2",
                        "rationale": "官方 STEP 实模（高面数 >19k，应触发包络降级）",
                        "alternatives": ["Grove RGB LED Stick"],
                    },
                    {
                        "slot": "OLED 显示",
                        "selected_model": "oled-ssd1306-096",
                        "selected_name": "0.96 寸 OLED SSD1306",
                        "sku": "GENERIC-OLED-096",
                        "evidence_tier": "E1",
                        "rationale": "I2C 0x3C 清晰显示空气指数",
                        "alternatives": ["Grove OLED 1.12"],
                    },
                    {
                        "slot": "电流监测",
                        "selected_model": "ina219-current-sensor",
                        "selected_name": "INA219 功率传感",
                        "sku": "GENERIC-INA219",
                        "evidence_tier": "E1",
                        "rationale": "I2C 0x40 实时监测功耗",
                        "alternatives": [],
                    },
                    {
                        "slot": "电源降压",
                        "selected_model": "buck-mp1584",
                        "selected_name": "MP1584 降压模块",
                        "sku": "GENERIC-MP1584",
                        "evidence_tier": "E1",
                        "rationale": "5V 稳压供电",
                        "alternatives": [],
                    },
                    {
                        "slot": "声音告警",
                        "selected_model": "buzzer-active-12mm",
                        "selected_name": "12mm 有源蜂鸣器",
                        "sku": "GENERIC-BUZZER",
                        "evidence_tier": "E1",
                        "rationale": "超标蜂鸣提醒",
                        "alternatives": [],
                    },
                ],
                "prd_summary": {"目标场景": "桌面 CO2/PM2.5 监测"},
                "checklist": [{"gate": "G0", "item": "确认硬件路线与核心模块选型"}],
            }
            mpath = guide / "cockpit-manifest.json"
            mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

            t0 = time.perf_counter()
            out_html = build_cockpit.compile_cockpit(mpath)
            elapsed = time.perf_counter() - t0
            size_bytes = out_html.stat().st_size
            txt = out_html.read_text(encoding="utf-8")

            self.assertLess(elapsed, 1.5, f"POS-PERF-01 compile time exceeded 1.5s: {elapsed:.3f}s")
            self.assertLess(size_bytes, 1_500_000, f"POS-PERF-01 index.html exceeded 1.5MB: {size_bytes} bytes")
            self.assertIn('<div id="viewportGrid" class="viewport-grid" style="">', txt)
            self.assertIn("if (ALL_3D.length) {", txt)
            self.assertIn('"high_poly_fallback": true', txt)
            self.assertIn('"id": "stage0-envelope"', txt)
            self.assertIn("XIAO ESP32S3 Sense（省体积）", txt)
            self.assertIn('class="alt-chip"', txt)
            self.assertNotIn('"model": "OpenMV Cam H7"', txt)
            self.assertIn('<details class="pf-details pf-pass" data-preflight-status="PASS">', txt)
            self.assertNotIn('data-preflight-status="PASS" open', txt)
            audit = cockpit_gate.audit_cockpit_html(out_html, allow_parent_links=True)
            self.assertEqual(audit["status"], "PASS", f"Cockpit gate failed: {audit}")

    def test_bom_preflight_warn_auto_expands(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            guide = ws / "guide"
            guide.mkdir(parents=True, exist_ok=True)
            manifest = {
                "title": "预检告警测试",
                "case_id": "fa-test-pf-warn",
                "stage": 0,
                "bom_preflight": {
                    "status": "WARN",
                    "summary": "检测到 1 项 I2C 地址冲突风险",
                    "issues": [
                        {
                            "severity": "WARN",
                            "rule": "I2C_ADDR_COLLISION",
                            "message": "两个模块均默认使用 0x3C 地址",
                            "suggestion": "改用带跳线地址位模块或加 TCA9548A 多路复用器",
                        }
                    ],
                },
            }
            mpath = guide / "cockpit-manifest.json"
            mpath.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
            out_html = build_cockpit.compile_cockpit(mpath)
            txt = out_html.read_text(encoding="utf-8")
            self.assertIn('<details class="pf-details pf-warn" data-preflight-status="WARN" open>', txt)
            self.assertIn("I2C_ADDR_COLLISION", txt)

    def test_hardware_mode_manufacturing_trimming_pos_compat_01(self):
        """PRD v0.5 POS-COMPAT-01: cots-modular trims PCB Gerber & soldering; hybrid-carrier keeps both."""
        for mode in ("cots-modular", "hybrid-carrier"):
            with tempfile.TemporaryDirectory() as td:
                ws = Path(td)
                mpath = _create_workspace(ws)
                pcb_dir = ws / "pcb"
                pcb_dir.mkdir(parents=True, exist_ok=True)
                (pcb_dir / "fcu.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"></svg>', encoding="utf-8")
                (pcb_dir / "gerber.zip").write_bytes(b"PK\x05\x06" + b"\x00" * 18)
                m = json.loads(mpath.read_text(encoding="utf-8"))
                m["hardware_mode"] = mode
                m["pcb"] = {
                    "mode": "kicad",
                    "fcu_svg": "../pcb/fcu.svg",
                    "gerber_zip": "../pcb/gerber.zip",
                }
                mpath.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
                build_cockpit.compile_cockpit(mpath)
                mfg_txt = (ws / "guide" / "manufacturing.html").read_text(encoding="utf-8")
                if mode == "cots-modular":
                    self.assertIn('data-hardware-mode="cots-modular"', mfg_txt)
                    self.assertNotIn("Gerber 相对路径", mfg_txt)
                    self.assertIn("模块接线、USB-C 烧录与上电自检", mfg_txt)
                    self.assertNotIn("PCB 制板打样：", mfg_txt)
                else:
                    self.assertIn("Gerber 相对路径", mfg_txt)
                    self.assertIn("焊接、烧录与首次限流通电顺序", mfg_txt)
                    self.assertNotIn('data-hardware-mode="cots-modular"', mfg_txt)

    def test_glb_mesh_loader_max_tris_fallback(self):
        from fab_cockpit import glb_mesh_loader

        repo_root = Path(__file__).resolve().parents[2]
        hp_glb = repo_root / "catalog/models/seeed/cob-led-driver-board-xiao/cob-led-driver-board-xiao.glb"
        if hp_glb.is_file():
            res = glb_mesh_loader.load_glb_for_stage(hp_glb, max_tris=8000)
            self.assertTrue(res.get("decimated_fallback"))
            self.assertEqual(res["tris"], 12)
            self.assertGreater(res.get("raw_tris", 0), 8000)
            self.assertEqual(len(res["bbox_zup_mm"]), 3)

    def test_stage5_multicolor_3mf_workbench_and_delivery_group(self) -> None:
        """RES-0028 / RES-0029: printer_profile + print_plates render .3mf workbench & classify .3mf in delivery."""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            mpath = _create_workspace(ws)
            mf_file = ws / "stl" / "sword_plate1_4color.3mf"
            mf_file.write_bytes(b"PK\x05\x06" + b"\x00" * 18)

            m = json.loads(mpath.read_text(encoding="utf-8"))
            m["stage"] = 5
            m["printer_profile"] = {
                "preset": "p3c",
                "strategy": "face_down_flush",
                "spools": [
                    {"slot": 1, "name": "哑光黑", "material": "PLA", "color_hex": "#181818", "opacity": "opaque"},
                    {"slot": 2, "name": "中性灰", "material": "PLA", "color_hex": "#8E949E", "opacity": "opaque"},
                    {"slot": 3, "name": "半透蓝", "material": "PLA", "color_hex": "#33A8FF", "opacity": "translucent"},
                    {"slot": 4, "name": "半透白", "material": "PLA", "color_hex": "#F2F6FA", "opacity": "translucent"},
                ],
            }
            m["manufacturing_plan"] = {
                "print_plates": [
                    {
                        "plate": 1,
                        "name": "像素剑四色贴面平嵌主体",
                        "file_3mf": "../stl/sword_plate1_4color.3mf",
                        "strategy": "face_down_flush",
                        "slots_used": [1, 2, 3, 4],
                        "filament_g": 214.0,
                        "purge_waste_g": 3.1,
                        "swaps": 9,
                        "print_time": "3h 45m",
                        "first_layer_sequence": "半透白 → 半透蓝 → 灰 → 黑",
                        "note": "0.8 mm 贴面平嵌，关闭冲刷入填充",
                    }
                ]
            }
            m["downloads"] = [
                {"label": "四色装配体 Plate 1 (.3mf)", "href": "../stl/sword_plate1_4color.3mf"}
            ]
            mpath.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")

            out_html = build_cockpit.compile_cockpit(mpath)
            idx_txt = out_html.read_text(encoding="utf-8")
            mfg_txt = (ws / "guide" / "manufacturing.html").read_text(encoding="utf-8")

            # Index delivery matrix classifies .3mf into print_stl
            self.assertIn("01 · 3D 打印件（.3mf 装配体 / STL）", idx_txt)
            self.assertIn("sword_plate1_4color.3mf", idx_txt)

            # Manufacturing workbench assertions
            self.assertIn('data-workbench="multicolor-3mf"', mfg_txt)
            self.assertIn("Bambu Lab P3C", mfg_txt)
            self.assertIn("256×256×260 mm", mfg_txt)
            self.assertIn("M400 U1", mfg_txt)
            self.assertIn("7 槽上限", mfg_txt)
            self.assertIn('data-spool-slot="3"', mfg_txt)
            self.assertIn("半透明", mfg_txt)
            self.assertIn("Flush into objects&#x27; infill", mfg_txt)
            self.assertIn("主料 214.0 g · 冲刷 3.1 g · 9 次换色", mfg_txt)
            self.assertIn("下载 .3mf", mfg_txt)
            self.assertIn("3D 打印原生多色 .3mf 按盘任务（共 1 盘）", mfg_txt)

            audit = cockpit_gate.audit_cockpit_html(out_html, allow_parent_links=True)
            self.assertEqual(audit.get("status"), "PASS", f"cockpit_gate failed: {audit.get('checks')}")

    def test_sandwich_shared_explode_dir_auto_layers(self):
        """Regression for LSN-0042: shared unit explode_dir auto-layers co-directional sandwich parts and never blocks radial mode."""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "design" / "exports").mkdir(parents=True)
            (ws / "guide").mkdir(parents=True)
            # Minimal valid binary STL (1 triangle)
            stl_bytes = b"0" * 80 + (1).to_bytes(4, "little") + (
                b"\x00" * 12 + b"\x00" * 36 + b"\x00\x00"
            )
            for name in ("core.stl", "pcb-front.stl", "panel-front.stl", "tiles-front.stl"):
                (ws / "design" / "exports" / name).write_bytes(stl_bytes)
            manifest = {
                "title": "Sandwich Explode Test",
                "version": "v0.1",
                "parts": [
                    {"id": "core", "name": "Core", "stl": "../design/exports/core.stl", "category": "printed"},
                    {"id": "pcb-front", "name": "PCB Front", "stl": "../design/exports/pcb-front.stl", "category": "pcb", "explode_dir": [0, -1, 0]},
                    {"id": "panel-front", "name": "Panel Front", "stl": "../design/exports/panel-front.stl", "category": "printed", "explode_dir": [0, -1, 0]},
                    {"id": "tiles-front", "name": "Tiles Front", "stl": "../design/exports/tiles-front.stl", "category": "printed", "explode_dir": [0, -1, 0]},
                ],
                "assembly_steps": [
                    {"step": 1, "title": "Assemble", "desc": "All parts", "parts": ["core", "pcb-front", "panel-front", "tiles-front"]}
                ],
            }
            mpath = ws / "guide" / "cockpit-manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            out_html = build_cockpit.compile_cockpit(mpath)
            idx_txt = out_html.read_text(encoding="utf-8")
            self.assertIn("function computeExplodeLayerRanks()", idx_txt)
            self.assertIn("autoExplodeAxis", idx_txt)
            self.assertIn("_explodeRankScale", idx_txt)
            self.assertIn("Radial mode: never short-circuited by explode_dir", idx_txt)


if __name__ == "__main__":
    unittest.main()
