#!/usr/bin/env python3
"""Unit tests for tools/fab_gates/cots_clearance_gate.py using real Seeed XIAO .glb models."""

from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.fab_gates.cots_clearance_gate import run_gate  # noqa: E402


def _box_tris(
    x0: float, x1: float, y0: float, y1: float, z0: float, z1: float
) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    """Return 12 outward-oriented triangles for an axis-aligned box."""
    v = [
        (x0, y0, z0),  # 0
        (x1, y0, z0),  # 1
        (x1, y1, z0),  # 2
        (x0, y1, z0),  # 3
        (x0, y0, z1),  # 4
        (x1, y0, z1),  # 5
        (x1, y1, z1),  # 6
        (x0, y1, z1),  # 7
    ]
    faces = [
        (0, 2, 1), (0, 3, 2),  # -Z
        (4, 5, 6), (4, 6, 7),  # +Z
        (0, 1, 5), (0, 5, 4),  # -Y
        (2, 3, 7), (2, 7, 6),  # +Y
        (0, 4, 7), (0, 7, 3),  # -X
        (1, 2, 6), (1, 6, 5),  # +X
    ]
    return [(v[a], v[b], v[c]) for a, b, c in faces]


def _write_binary_stl(
    path: Path,
    tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]],
) -> None:
    buf = bytearray(80)
    buf.extend(struct.pack("<I", len(tris)))
    for a, b, c in tris:
        buf.extend(
            struct.pack(
                "<12fH",
                0.0, 0.0, 0.0,
                a[0], a[1], a[2],
                b[0], b[1], b[2],
                c[0], c[1], c[2],
                0,
            )
        )
    path.write_bytes(bytes(buf))


def _make_tray_tris(
    *,
    close_plus_x: bool = False,
    add_top_lip: bool = False,
    plus_y_wall_x_inner: float = 10.5,
) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    """Build an open-top tray around XIAO ESP32-S3 (bbox ~[-11.24,11.24] x [-8.89,8.89] x [0,4.46])."""
    tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []
    # Floor below z=0 (XIAO sits at z=1.5 -> 1.5mm standoff clearance so 14.0x8.2mm USB-C overmold clears floor)
    tris.extend(_box_tris(-15.0, 15.0, -13.0, 13.0, -2.0, 0.0))
    # -X wall
    tris.extend(_box_tris(-15.0, -13.0, -13.0, 13.0, 0.0, 9.5))
    # -Y wall
    tris.extend(_box_tris(-15.0, 15.0, -13.0, -10.5, 0.0, 9.5))
    # +Y wall
    tris.extend(_box_tris(-15.0, 15.0, plus_y_wall_x_inner, plus_y_wall_x_inner + 2.5, 0.0, 9.5))
    # +X wall: either solid (blocks USB-C) or split with a generous 14.4mm USB-C overmold cutout
    if close_plus_x:
        tris.extend(_box_tris(13.0, 15.0, -13.0, 13.0, 0.0, 9.5))
    else:
        # Leave y in [-7.2, +7.2] completely open for the 14.0x8.2mm molded USB-C plug corridor
        tris.extend(_box_tris(13.0, 15.0, -13.0, -7.2, 0.0, 9.5))
        tris.extend(_box_tris(13.0, 15.0, 7.2, 13.0, 0.0, 9.5))
    if add_top_lip:
        # Inward lip overhanging XIAO at z=[7.5, 9.5] (static clearance >= 1.5mm, but blocks +Z drop-in!)
        tris.extend(_box_tris(-15.0, -5.0, -13.0, 13.0, 7.5, 9.5))
    return tris


class TestCotsClearanceGate(unittest.TestCase):
    def test_pass_with_cutout_and_later_step_lid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            _write_binary_stl(tdir / "base.stl", _make_tray_tris(close_plus_x=False))
            # Lid installed at step 3 (after XIAO at step 2), sitting cleanly above at z=[7.0, 9.0]
            _write_binary_stl(tdir / "lid.stl", _box_tris(-15.0, 15.0, -13.0, 13.0, 8.8, 10.8))
            manifest = {
                "title": "XIAO Pass Fixture",
                "parts": [
                    {"id": "base", "name": "Base Tray", "stl": "base.stl", "step": 1},
                    {"id": "lid", "name": "Top Lid", "stl": "lid.stl", "step": 3},
                ],
                "context_volumes": [
                    {
                        "name": "XIAO ESP32-S3",
                        "shape": "cots_model",
                        "model": "xiao-esp32s3",
                        "position": [0.0, 0.0, 1.5],
                        "rotation_deg": [0.0, 0.0, 0.0],
                        "step": 2,
                    }
                ],
            }
            mpath = tdir / "cockpit-manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            report = run_gate(mpath, min_clearance=0.3)
            self.assertEqual(report["overall"], "PASS", json.dumps(report, indent=2))
            ids = {c["id"] for c in report["checks"]}
            self.assertEqual(ids, {"COTS-COLL-01", "COTS-PORT-01", "COTS-INS-01"})

    def test_fail_collision_penetration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            # Solid block directly intersecting XIAO ESP32-S3
            _write_binary_stl(tdir / "bad_wall.stl", _box_tris(-5.0, 5.0, -5.0, 5.0, 0.0, 6.0))
            manifest = {
                "title": "Collision Fixture",
                "parts": [{"id": "wall", "name": "Colliding Wall", "stl": "bad_wall.stl", "step": 1}],
                "context_volumes": [
                    {
                        "name": "XIAO ESP32-S3",
                        "shape": "cots_model",
                        "model": "xiao-esp32s3",
                        "position": [0.0, 0.0, 1.5],
                        "insert_dir": False,
                        "port_checks": False,
                    }
                ],
            }
            mpath = tdir / "cockpit-manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            report = run_gate(mpath, min_clearance=0.3)
            self.assertEqual(report["overall"], "FAIL")
            coll = [c for c in report["checks"] if c["id"] == "COTS-COLL-01"][0]
            self.assertEqual(coll["status"], "FAIL")
            self.assertEqual(coll["measured_mm"], 0.0)

    def test_fail_insufficient_clearance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            # XIAO +Y edge is at 8.89mm; wall at 9.00mm leaves only 0.11mm < 0.30mm
            _write_binary_stl(tdir / "tight.stl", _make_tray_tris(plus_y_wall_x_inner=9.00))
            manifest = {
                "title": "Tight Clearance Fixture",
                "parts": [{"id": "base", "name": "Tight Tray", "stl": "tight.stl", "step": 1}],
                "context_volumes": [
                    {
                        "name": "XIAO ESP32-S3",
                        "shape": "cots_model",
                        "model": "xiao-esp32s3",
                        "position": [0.0, 0.0, 1.5],
                    }
                ],
            }
            mpath = tdir / "cockpit-manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            report = run_gate(mpath, min_clearance=0.3)
            self.assertEqual(report["overall"], "FAIL")
            coll = [c for c in report["checks"] if c["id"] == "COTS-COLL-01"][0]
            self.assertEqual(coll["status"], "FAIL")
            self.assertGreater(coll["measured_mm"], 0.05)
            self.assertLess(coll["measured_mm"], 0.3)

    def test_fail_blocked_usb_c_port(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            _write_binary_stl(tdir / "no_cutout.stl", _make_tray_tris(close_plus_x=True))
            manifest = {
                "title": "Blocked Port Fixture",
                "parts": [{"id": "base", "name": "Solid Wall Tray", "stl": "no_cutout.stl", "step": 1}],
                "context_volumes": [
                    {
                        "name": "XIAO ESP32-S3",
                        "shape": "cots_model",
                        "model": "xiao-esp32s3",
                        "position": [0.0, 0.0, 1.5],
                    }
                ],
            }
            mpath = tdir / "cockpit-manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            report = run_gate(mpath, min_clearance=0.3)
            self.assertEqual(report["overall"], "FAIL")
            by_id = {c["id"]: c for c in report["checks"]}
            self.assertEqual(by_id["COTS-COLL-01"]["status"], "PASS")
            self.assertEqual(by_id["COTS-INS-01"]["status"], "PASS")
            self.assertEqual(by_id["COTS-PORT-01"]["status"], "FAIL")
            self.assertEqual(by_id["COTS-PORT-01"]["blocking_part"], "Solid Wall Tray")

    def test_fail_insertion_undercut(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            _write_binary_stl(tdir / "undercut.stl", _make_tray_tris(close_plus_x=False, add_top_lip=True))
            manifest = {
                "title": "Undercut Fixture",
                "parts": [{"id": "base", "name": "Undercut Tray", "stl": "undercut.stl", "step": 1}],
                "context_volumes": [
                    {
                        "name": "XIAO ESP32-S3",
                        "shape": "cots_model",
                        "model": "xiao-esp32s3",
                        "position": [0.0, 0.0, 1.5],
                        "step": 2,
                    }
                ],
            }
            mpath = tdir / "cockpit-manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            report = run_gate(mpath, min_clearance=0.3)
            self.assertEqual(report["overall"], "FAIL")
            by_id = {c["id"]: c for c in report["checks"]}
            self.assertEqual(by_id["COTS-COLL-01"]["status"], "PASS")
            self.assertEqual(by_id["COTS-PORT-01"]["status"], "PASS")
            self.assertEqual(by_id["COTS-INS-01"]["status"], "FAIL")

    def test_rotated_xiao_rp2040_port_transform(self) -> None:
        """XIAO RP2040 native USB-C is +Y; rotating -90 deg around Z aligns it to +X cutout."""
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            _write_binary_stl(tdir / "base.stl", _make_tray_tris(close_plus_x=False))
            manifest = {
                "title": "Rotated RP2040 Fixture",
                "parts": [{"id": "base", "name": "Base Tray", "stl": "base.stl", "step": 1}],
                "context_volumes": [
                    {
                        "name": "XIAO RP2040",
                        "shape": "cots_model",
                        "model": "xiao-rp2040",
                        "position": [0.0, 0.0, 1.5],
                        "rotation_deg": [0.0, 0.0, -90.0],
                    }
                ],
            }
            mpath = tdir / "cockpit-manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            report = run_gate(mpath, min_clearance=0.3)
            self.assertEqual(report["overall"], "PASS", json.dumps(report, indent=2))

    def test_primitive_box_flush_contact_passes(self) -> None:
        """A box sitting flush on a tray floor (0 mm gap) must PASS COTS-PRIM-01."""
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            _write_binary_stl(tdir / "tray.stl", _box_tris(-20.0, 20.0, -20.0, 20.0, 0.0, 3.0))
            manifest = {
                "title": "Primitive Flush Pass",
                "parts": [{"id": "tray", "name": "Floor Tray", "stl": "tray.stl", "step": 1}],
                "context_volumes": [
                    {
                        "name": "Flush Module",
                        "shape": "box",
                        "center": [0.0, 0.0, 6.0],
                        "size": [10.0, 10.0, 6.0],
                    }
                ],
            }
            mpath = tdir / "cockpit-manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            report = run_gate(mpath)
            self.assertEqual(report["overall"], "PASS", json.dumps(report, indent=2))
            self.assertEqual(report["checks"][0]["id"], "COTS-PRIM-01")

    def test_primitive_box_wall_penetration_fails(self) -> None:
        """A long rod or servo box clipping through a solid wall must FAIL COTS-PRIM-01."""
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            _write_binary_stl(tdir / "wall.stl", _box_tris(-30.0, 30.0, 10.0, 14.0, 0.0, 20.0))
            manifest = {
                "title": "Primitive Wall Clip",
                "parts": [{"id": "wall", "name": "Rear Wall", "stl": "wall.stl", "step": 1}],
                "context_volumes": [
                    {
                        "name": "Hinge Rod Box",
                        "shape": "box",
                        "center": [0.0, 12.0, 10.0],
                        "size": [80.0, 3.0, 3.0],
                    }
                ],
            }
            mpath = tdir / "cockpit-manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            report = run_gate(mpath)
            self.assertEqual(report["overall"], "FAIL", json.dumps(report, indent=2))
            self.assertEqual(report["checks"][0]["id"], "COTS-PRIM-01")
            self.assertEqual(report["checks"][0]["colliding_part"], "Rear Wall")

    def test_primitive_cylinder_buried_in_wall_fails(self) -> None:
        """A cylinder buried inside a solid printed block must FAIL COTS-PRIM-01."""
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            _write_binary_stl(tdir / "block.stl", _box_tris(-10.0, 10.0, -10.0, 10.0, 0.0, 10.0))
            manifest = {
                "title": "Buried Cylinder",
                "parts": [{"id": "block", "name": "Solid Block", "stl": "block.stl", "step": 1}],
                "context_volumes": [
                    {
                        "name": "Buried LED",
                        "shape": "cylinder",
                        "center": [0.0, 0.0, 5.0],
                        "diameter_mm": 5.0,
                        "height_mm": 2.0,
                    }
                ],
            }
            mpath = tdir / "cockpit-manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            report = run_gate(mpath)
            self.assertEqual(report["overall"], "FAIL", json.dumps(report, indent=2))
            self.assertEqual(report["checks"][0]["id"], "COTS-PRIM-01")

    def test_primitive_check_clearance_false_opt_out(self) -> None:
        """Explicit check_clearance=False skips primitive penetration check."""
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            _write_binary_stl(tdir / "block.stl", _box_tris(-10.0, 10.0, -10.0, 10.0, 0.0, 10.0))
            manifest = {
                "title": "Opt-Out Primitive",
                "parts": [{"id": "block", "name": "Solid Block", "stl": "block.stl", "step": 1}],
                "context_volumes": [
                    {
                        "name": "Reference Envelope",
                        "shape": "box",
                        "center": [0.0, 0.0, 5.0],
                        "size": [4.0, 4.0, 4.0],
                        "check_clearance": False,
                    }
                ],
            }
            mpath = tdir / "cockpit-manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            report = run_gate(mpath)
            self.assertEqual(report["overall"], "PASS", json.dumps(report, indent=2))

    def test_primitive_matching_catalog_glb_emits_warn_hint(self) -> None:
        """Primitive box named 'MG90S Servo Body' should emit non-blocking COTS-PRIM-02 WARN."""
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            _write_binary_stl(tdir / "tray.stl", _box_tris(-30.0, 30.0, -30.0, 30.0, 0.0, 3.0))
            manifest = {
                "title": "GLB Hint Fixture",
                "parts": [{"id": "tray", "name": "Tray", "stl": "tray.stl", "step": 1}],
                "context_volumes": [
                    {
                        "name": "MG90S Servo Body",
                        "shape": "box",
                        "center": [0.0, 0.0, 12.0],
                        "size": [22.8, 12.2, 18.0],
                    },
                    {
                        "name": "MG90S Output Shaft",
                        "shape": "cylinder",
                        "center": [15.0, 0.0, 12.0],
                        "diameter_mm": 4.8,
                        "height_mm": 5.0,
                    },
                    {
                        "name": "XIAO ESP32-C3",
                        "shape": "box",
                        "center": [-15.0, 0.0, 8.0],
                        "size": [21.0, 17.5, 4.0],
                        "allow_primitive": True,
                    },
                ],
            }
            mpath = tdir / "cockpit-manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            report = run_gate(mpath)
            self.assertEqual(report["overall"], "PASS", json.dumps(report, indent=2))
            hints = [c for c in report["checks"] if c["id"] == "COTS-PRIM-02"]
            self.assertEqual(len(hints), 1, json.dumps(hints, indent=2))
            self.assertEqual(hints[0]["status"], "WARN")
            self.assertEqual(hints[0]["suggested_model"], "servo-mg90s")
            self.assertEqual(report["summary"]["warned"], 1)


    def test_tool_access_corridor_pass_and_fail(self) -> None:
        """COTS-TOOL-01: screwdriver approach corridor must detect obstructing earlier-step walls."""
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            _write_binary_stl(tdir / "base.stl", _box_tris(-20.0, 20.0, -20.0, 20.0, 0.0, 3.0))
            _write_binary_stl(tdir / "roof.stl", _box_tris(-10.0, 10.0, -10.0, 10.0, 15.0, 18.0))
            manifest = {
                "title": "Tool Access Fixture",
                "parts": [
                    {"id": "base", "name": "Base", "stl": "base.stl", "step": 1},
                    {"id": "roof", "name": "Overhanging Roof", "stl": "roof.stl", "step": 1},
                ],
                "context_volumes": [],
                "tool_access": [
                    {
                        "name": "M3 Corner Screw (Clear)",
                        "point": [15.0, 0.0, 3.0],
                        "direction": [0.0, 0.0, 1.0],
                        "diameter_mm": 6.0,
                        "depth_mm": 35.0,
                        "step": 2,
                    },
                    {
                        "name": "M3 Center Screw (Blocked by Roof)",
                        "point": [0.0, 0.0, 3.0],
                        "direction": [0.0, 0.0, 1.0],
                        "diameter_mm": 6.0,
                        "depth_mm": 35.0,
                        "step": 2,
                    },
                ],
            }
            mpath = tdir / "cockpit-manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            report = run_gate(mpath)
            self.assertEqual(report["overall"], "FAIL", json.dumps(report, indent=2))
            tool_checks = {c["target"]: c for c in report["checks"] if c["id"] == "COTS-TOOL-01"}
            self.assertEqual(tool_checks["M3 Corner Screw (Clear)"]["status"], "PASS")
            self.assertEqual(tool_checks["M3 Center Screw (Blocked by Roof)"]["status"], "FAIL")
            self.assertEqual(tool_checks["M3 Center Screw (Blocked by Roof)"]["blocking_part"], "Overhanging Roof")

    def test_jst_xh_default_port_corridor_recognized(self) -> None:
        from tools.fab_gates.cots_clearance_gate import _default_port_corridor

        w, h, d = _default_port_corridor({"id": "jst_xh_4p"})
        self.assertGreaterEqual(w, 10.0)
        self.assertGreaterEqual(d, 14.0)
        w2, h2, d2 = _default_port_corridor({"id": "xt30_power"})
        self.assertGreaterEqual(w2, 11.0)
        self.assertGreaterEqual(d2, 16.0)

    def test_tf_slot_jst_1p25_and_3d_vector_axis(self) -> None:
        from tools.fab_gates.cots_clearance_gate import _check_port_corridor, _default_port_corridor, _rot_matrix_deg

        w_tf, h_tf, d_tf = _default_port_corridor({"id": "TF_SLOT", "kind": "tf_slot"})
        self.assertEqual((w_tf, h_tf, d_tf), (12.0, 2.5, 15.0))
        w_j1, h_j1, d_j1 = _default_port_corridor({"id": "JST_1P25_BAT", "kind": "jst_1p25"})
        self.assertEqual((w_j1, h_j1, d_j1), (5.5, 4.5, 10.0))

        # Non-orthogonal radial switch axis (Round Display SW1)
        res = _check_port_corridor(
            {"id": "POWER_SW1", "kind": "switch", "pos_mm": [-17.26, -8.47, 4.3], "axis": [-0.898, -0.440, 0.0]},
            (0.0, 0.0, 0.0),
            _rot_matrix_deg((0.0, 0.0, 0.0)),
            1.0,
            [],
        )
        self.assertEqual(res["status"], "PASS")
        self.assertAlmostEqual(res["world_axis"][0], -0.898, delta=0.005)
        self.assertAlmostEqual(res["world_axis"][1], -0.440, delta=0.005)


    def test_tethered_multi_part_companion_completeness_and_harness_reach(self) -> None:
        """COTS-COMPANION-01 & COTS-HARNESS-01 enforce multi-body SKU placement & cable reach."""
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            # Far-away floor plate that doesn't collide with servo or JST board
            _write_binary_stl(tdir / "floor.stl", _box_tris(-300.0, 300.0, -300.0, 300.0, -10.0, -5.0))
            mpath = tdir / "cockpit-manifest.json"

            # 1) Missing companion scs0009-servo__jst-board -> COTS-COMPANION-01 FAIL
            m_missing = {
                "title": "SCS0009 Missing Companion",
                "parts": [{"id": "floor", "name": "Floor", "stl": "floor.stl", "step": 1}],
                "context_volumes": [
                    {
                        "name": "SCS0009 Servo",
                        "shape": "cots_model",
                        "model": "scs0009-servo",
                        "position": [0.0, 0.0, 0.0],
                        "port_checks": False,
                    }
                ],
            }
            mpath.write_text(json.dumps(m_missing), encoding="utf-8")
            rep_miss = run_gate(mpath)
            self.assertEqual(rep_miss["overall"], "FAIL")
            comp_chk = [c for c in rep_miss["checks"] if c["id"] == "COTS-COMPANION-01"]
            self.assertEqual(len(comp_chk), 1)
            self.assertEqual(comp_chk[0]["status"], "FAIL")

            # 2) Both placed within 60mm (<= 150mm factory cable) -> PASS
            m_ok = {
                "title": "SCS0009 Pair Within Reach",
                "parts": [{"id": "floor", "name": "Floor", "stl": "floor.stl", "step": 1}],
                "context_volumes": [
                    {
                        "name": "SCS0009 Servo",
                        "shape": "cots_model",
                        "model": "scs0009-servo",
                        "position": [0.0, 0.0, 0.0],
                        "port_checks": False,
                    },
                    {
                        "name": "SCS0009 JST Board",
                        "shape": "cots_model",
                        "model": "scs0009-servo__jst-board",
                        "position": [50.0, 0.0, 0.0],
                        "port_checks": False,
                    },
                ],
            }
            mpath.write_text(json.dumps(m_ok), encoding="utf-8")
            rep_ok = run_gate(mpath)
            self.assertEqual(rep_ok["overall"], "PASS", json.dumps(rep_ok, indent=2))
            by_id = {c["id"]: c for c in rep_ok["checks"]}
            self.assertEqual(by_id["COTS-COMPANION-01"]["status"], "PASS")
            self.assertEqual(by_id["COTS-HARNESS-01"]["status"], "PASS")
            self.assertLessEqual(by_id["COTS-HARNESS-01"]["measured_mm"], 150.0)

            # 3) Companion placed 220mm away (> 150mm) -> COTS-HARNESS-01 FAIL
            m_far = json.loads(json.dumps(m_ok))
            m_far["context_volumes"][1]["position"] = [220.0, 0.0, 0.0]
            mpath.write_text(json.dumps(m_far), encoding="utf-8")
            rep_far = run_gate(mpath)
            self.assertEqual(rep_far["overall"], "FAIL")
            h_chk = [c for c in rep_far["checks"] if c["id"] == "COTS-HARNESS-01"][0]
            self.assertEqual(h_chk["status"], "FAIL")
            self.assertGreater(h_chk["measured_mm"], 150.0)

            # 4) Explicit opt-out with omit_companions + omit_reason -> PASS; without omit_reason -> FAIL
            m_opt = json.loads(json.dumps(m_missing))
            m_opt["context_volumes"][0]["omit_companions"] = ["scs0009-servo__jst-board"]
            m_opt["context_volumes"][0]["omit_reason"] = "Driven directly by 6ch Bus Servo Driver Board"
            mpath.write_text(json.dumps(m_opt), encoding="utf-8")
            rep_opt = run_gate(mpath)
            self.assertEqual(rep_opt["overall"], "PASS", json.dumps(rep_opt, indent=2))

            m_opt["context_volumes"][0]["omit_reason"] = ""
            mpath.write_text(json.dumps(m_opt), encoding="utf-8")
            rep_opt_bad = run_gate(mpath)
            self.assertEqual(rep_opt_bad["overall"], "FAIL")

    def test_external_port_deep_recess_warn_and_opt_out(self) -> None:
        """COTS-PORT-02 warns when an external USB-C port is recessed > 22mm inside an enclosure."""
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            tris = []
            tris.extend(_box_tris(-15.0, 45.0, -13.0, 13.0, -2.0, 0.0))
            tris.extend(_box_tris(-15.0, -13.0, -13.0, 13.0, 0.0, 9.5))
            tris.extend(_box_tris(-15.0, 45.0, -13.0, -10.5, 0.0, 9.5))
            tris.extend(_box_tris(-15.0, 45.0, 10.5, 13.0, 0.0, 9.5))
            tris.extend(_box_tris(43.0, 45.0, -13.0, -7.2, 0.0, 9.5))
            tris.extend(_box_tris(43.0, 45.0, 7.2, 13.0, 0.0, 9.5))
            _write_binary_stl(tdir / "deep_tray.stl", tris)

            manifest = {
                "title": "Deep Recess USB-C Fixture",
                "parts": [{"id": "tray", "name": "Deep Tray", "stl": "deep_tray.stl", "step": 1}],
                "context_volumes": [
                    {
                        "name": "XIAO ESP32-S3",
                        "shape": "cots_model",
                        "model": "xiao-esp32s3",
                        "position": [0.0, 0.0, 1.5],
                    }
                ],
            }
            mpath = tdir / "cockpit-manifest.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            rep = run_gate(mpath, min_clearance=0.3)
            self.assertEqual(rep["overall"], "PASS", json.dumps(rep, indent=2))
            recess_warns = [c for c in rep["checks"] if c["id"] == "COTS-PORT-02"]
            self.assertEqual(len(recess_warns), 1, json.dumps(rep["checks"], indent=2))
            self.assertEqual(recess_warns[0]["status"], "WARN")
            self.assertGreater(recess_warns[0]["measured_mm"], 22.0)

            manifest["context_volumes"][0]["allow_deep_recess"] = True
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            rep_opt = run_gate(mpath, min_clearance=0.3)
            self.assertEqual([c for c in rep_opt["checks"] if c["id"] == "COTS-PORT-02"], [])


if __name__ == "__main__":
    unittest.main()
