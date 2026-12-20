#!/usr/bin/env python3
"""Unit tests for tools/fab_cad/waffle_slicer.py (SDF + External Tripo/Meshy STL/OBJ Slicer)."""

from __future__ import annotations

import json
import math
import struct
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.fab_cad.waffle_slicer import (
    audit_waffle_3d_mating,
    load_mesh_triangles,
    main as waffle_cli_main,
    mesh_bbox,
    normalize_mesh_triangles,
    slice_mesh_to_waffle,
    slice_sdf_to_waffle,
    slice_triangles_on_plane,
)


def _make_ellipsoid_triangles(
    rx: float = 35.0,
    ry: float = 28.0,
    rz: float = 40.0,
    *,
    n_lat: int = 16,
    n_lon: int = 24,
    cx: float = 0.0,
    cy: float = 0.0,
    cz: float = 0.0,
) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    """Generate a closed watertight triangulated ellipsoid mesh."""
    rings: list[list[tuple[float, float, float]]] = []
    for i in range(1, n_lat):
        phi = -0.5 * math.pi + math.pi * (i / n_lat)
        cp, sp = math.cos(phi), math.sin(phi)
        ring = []
        for j in range(n_lon):
            theta = 2.0 * math.pi * (j / n_lon)
            ring.append((cx + rx * cp * math.cos(theta), cy + ry * cp * math.sin(theta), cz + rz * sp))
        rings.append(ring)
    south = (cx, cy, cz - rz)
    north = (cx, cy, cz + rz)
    tris = []
    for j in range(n_lon):
        jn = (j + 1) % n_lon
        tris.append((south, rings[0][jn], rings[0][j]))
    for i in range(len(rings) - 1):
        for j in range(n_lon):
            jn = (j + 1) % n_lon
            a, b = rings[i][j], rings[i][jn]
            c, d = rings[i + 1][jn], rings[i + 1][j]
            tris.append((a, b, c))
            tris.append((a, c, d))
    for j in range(n_lon):
        jn = (j + 1) % n_lon
        tris.append((rings[-1][j], rings[-1][jn], north))
    return tris


def _write_binary_stl(path: Path, tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]) -> None:
    buf = bytearray(80)
    buf[0:12] = b"test_waffle!"
    buf.extend(struct.pack("<I", len(tris)))
    for a, b, c in tris:
        buf.extend(struct.pack("<12fH", 0.0, 0.0, 0.0, a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2], 0))
    path.write_bytes(bytes(buf))


def _write_ascii_stl(path: Path, tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]) -> None:
    lines = ["solid test_mesh"]
    for a, b, c in tris:
        lines.append("  facet normal 0 0 0")
        lines.append("    outer loop")
        lines.append(f"      vertex {a[0]:.6f} {a[1]:.6f} {a[2]:.6f}")
        lines.append(f"      vertex {b[0]:.6f} {b[1]:.6f} {b[2]:.6f}")
        lines.append(f"      vertex {c[0]:.6f} {c[1]:.6f} {c[2]:.6f}")
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append("endsolid test_mesh")
    path.write_text("\n".join(lines), encoding="utf-8")


def _write_obj_box_with_quads(path: Path, wx: float = 60.0, wy: float = 70.0, wz: float = 50.0) -> None:
    """Write a closed box in Wavefront OBJ using quad faces & v/vt/vn indices (Y-up)."""
    hx, hy, hz = wx * 0.5, wy * 0.5, wz * 0.5
    verts = [
        (-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
        (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz),
    ]
    quads = [
        (1, 4, 3, 2), (5, 6, 7, 8),
        (1, 2, 6, 5), (2, 3, 7, 6),
        (3, 4, 8, 7), (4, 1, 5, 8),
    ]
    lines = ["# test Y-up OBJ with quads"]
    for x, y, z in verts:
        lines.append(f"v {x:.4f} {y:.4f} {z:.4f}")
    lines.append("vt 0.0 0.0")
    lines.append("vn 0.0 1.0 0.0")
    for a, b, c, d in quads:
        lines.append(f"f {a}/1/1 {b}/1/1 {c}/1/1 {d}/1/1")
    path.write_text("\n".join(lines), encoding="utf-8")


class TestWaffleSlicer(unittest.TestCase):
    def test_load_binary_ascii_stl_and_obj(self) -> None:
        tris = _make_ellipsoid_triangles(n_lat=8, n_lon=12)
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            bin_p = td_p / "sphere_bin.stl"
            asc_p = td_p / "sphere_asc.stl"
            obj_p = td_p / "box.obj"
            _write_binary_stl(bin_p, tris)
            _write_ascii_stl(asc_p, tris)
            _write_obj_box_with_quads(obj_p)

            loaded_bin = load_mesh_triangles(bin_p)
            loaded_asc = load_mesh_triangles(asc_p)
            loaded_obj = load_mesh_triangles(obj_p)

            self.assertEqual(len(loaded_bin), len(tris))
            self.assertEqual(len(loaded_asc), len(tris))
            self.assertEqual(len(loaded_obj), 12)  # 6 quads -> 12 triangles

    def test_normalize_swap_yz_and_trim_bottom(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            obj_p = Path(td) / "yup_box.obj"
            _write_obj_box_with_quads(obj_p, wx=40.0, wy=80.0, wz=50.0)
            tris = load_mesh_triangles(obj_p)
            norm, meta = normalize_mesh_triangles(
                tris, target_height_mm=60.0, swap_yz=True, trim_bottom_mm=3.0
            )
            bb = mesh_bbox(norm)
            self.assertAlmostEqual(bb[2], -3.0, places=3)
            self.assertAlmostEqual(bb[5], 57.0, places=3)
            self.assertAlmostEqual(meta["scale_factor"], 0.75, places=4)
            # Verify slicing clips cleanly to v_floor=0.0
            contour = slice_triangles_on_plane(norm, "y", 0.0, v_floor=0.0)
            self.assertGreaterEqual(len(contour), 4)
            self.assertAlmostEqual(min(p[1] for p in contour), 0.0, places=3)

    def test_slice_mesh_to_waffle_binary_stl_with_plinth_and_cockpit(self) -> None:
        tris = _make_ellipsoid_triangles(rx=36.0, ry=28.0, rz=42.0, n_lat=14, n_lon=20)
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            stl_p = td_p / "tripo_organic.stl"
            out_dir = td_p / "out"
            _write_binary_stl(stl_p, tris)

            summary = slice_mesh_to_waffle(
                stl_p,
                out_dir,
                project_name="tripo-egg",
                target_height_mm=78.0,
                trim_bottom_mm=8.0,
                nx=4,
                ny=3,
                thickness_mm=3.0,
                kerf_mm=0.15,
                include_plinth=True,
                build_cockpit=True,
            )

            self.assertEqual(summary["mating_audit"]["status"], "PASS", summary["mating_audit"])
            self.assertEqual(summary["laser_gate_total_failures"], 0)
            self.assertEqual(summary["stl_gate_status"], "PASS")
            self.assertEqual(summary["stl_open_edges"], 0)
            self.assertNotEqual(summary["waffle_audit_status"], "FAIL", summary["waffle_audit_failures"])
            self.assertGreaterEqual(summary["crossings_verified"], 8)
            self.assertGreaterEqual(summary["plinth_mortise_tenon_pairs"], 2)
            self.assertTrue(Path(summary["assembly_stl"]).exists())
            self.assertTrue(summary["cockpit_html"] and Path(summary["cockpit_html"]).exists())

    def test_slice_mesh_to_waffle_obj_standalone_no_plinth(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            obj_p = td_p / "meshy_block.obj"
            out_dir = td_p / "out_obj"
            _write_obj_box_with_quads(obj_p, wx=60.0, wy=75.0, wz=50.0)

            summary = slice_mesh_to_waffle(
                obj_p,
                out_dir,
                target_height_mm=70.0,
                swap_yz=True,
                trim_bottom_mm=0.0,
                nx=3,
                ny=3,
                include_plinth=False,
            )
            self.assertEqual(summary["part_count"], 6)
            self.assertEqual(summary["mating_audit"]["status"], "PASS")
            self.assertEqual(summary["laser_gate_total_failures"], 0)
            self.assertEqual(summary["stl_gate_status"], "PASS")
            self.assertEqual(summary["stl_open_edges"], 0)
            self.assertEqual(summary["crossings_verified"], 9)

    def test_slice_sdf_to_waffle_end_to_end(self) -> None:
        def dome_sdf(x: float, y: float, z: float) -> float:
            d_body = math.sqrt((x / 30.0) ** 2 + (y / 24.0) ** 2 + ((z - 22.0) / 30.0) ** 2) - 1.0
            d_head = math.sqrt(((x - 4.0) / 16.0) ** 2 + (y / 16.0) ** 2 + ((z - 54.0) / 15.0) ** 2) - 1.0
            return max(min(d_body * 24.0, d_head * 15.0), -z)

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "sdf_out"
            summary = slice_sdf_to_waffle(
                dome_sdf,
                out_dir,
                rib_y_centers=(-14.0, 0.0, 14.0),
                rib_x_centers=(-14.0, 0.0, 14.0),
                x_bounds=(-36.0, 36.0),
                y_bounds=(-30.0, 30.0),
                z_bounds=(-2.0, 74.0),
                project_name="sdf-dome",
                include_plinth=True,
            )
            self.assertEqual(summary["mating_audit"]["status"], "PASS")
            self.assertEqual(summary["laser_gate_total_failures"], 0)
            self.assertEqual(summary["stl_gate_status"], "PASS")
            self.assertEqual(summary["stl_open_edges"], 0)
            self.assertNotEqual(summary["waffle_audit_status"], "FAIL")
            self.assertGreaterEqual(summary["crossings_verified"], 5)

    def test_audit_waffle_3d_mating_detects_errors(self) -> None:
        rep = audit_waffle_3d_mating(
            part_bboxes={"rib_xz_1": [0.0, 8.0, 9.0, 50.0, 11.0, 60.0]},
            rib_y_centers={"rib_xz_1": 15.0},
            rib_x_centers={},
            plinth_xy_bounds=(0.0, 0.0, 40.0, 40.0),
        )
        self.assertEqual(rep["status"], "FAIL")
        self.assertEqual(rep["failure_count"], 2)

    def test_cli_entry_point(self) -> None:
        tris = _make_ellipsoid_triangles(rx=30.0, ry=26.0, rz=36.0, n_lat=10, n_lon=16)
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            stl_p = td_p / "cli_model.stl"
            out_dir = td_p / "cli_out"
            _write_binary_stl(stl_p, tris)
            rc = waffle_cli_main([
                "--mesh", str(stl_p),
                "--out-dir", str(out_dir),
                "--target-height-mm", "70",
                "--trim-bottom-mm", "6",
                "--nx", "3",
                "--ny", "3",
            ])
            self.assertEqual(rc, 0)
            summary_path = out_dir / "waffle-summary.json"
            self.assertTrue(summary_path.exists())
            data = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertEqual(data["stl_open_edges"], 0)
            self.assertEqual(data["laser_gate_total_failures"], 0)

    def test_rotate_panel_90_cw_preserves_geometry_and_handedness(self) -> None:
        from tools.fab_cad.laser_primitives import rotate_panel_90_cw

        panel = {
            "name": "tall_rib",
            "w_mm": 40.0,
            "h_mm": 80.0,
            "outline_mm": [[0.0, 0.0], [40.0, 0.0], [40.0, 80.0], [10.0, 80.0], [0.0, 60.0]],
            "holes": [
                {"cx_mm": 10.0, "cy_mm": 20.0, "d_mm": 4.0},
                {"outline_mm": [[15.0, 30.0], [25.0, 30.0], [25.0, 50.0], [15.0, 50.0]]},
            ],
            "hinge_slits": [{"x_mm": 20.0, "y_start_mm": 5.0, "y_end_mm": 75.0}],
            "engraving": [
                {"text": "R1", "x_mm": 12.0, "y_mm": 65.0, "size_mm": 4.0},
                {"points_mm": [[5.0, 10.0], [15.0, 10.0], [15.0, 15.0]]},
            ],
        }
        rot = rotate_panel_90_cw(panel)
        self.assertAlmostEqual(rot["w_mm"], 80.0, places=4)
        self.assertAlmostEqual(rot["h_mm"], 40.0, places=4)
        self.assertTrue(rot["rotated"])
        # (x, y) -> (y, 40 - x): circle (10, 20) -> (20, 30)
        self.assertAlmostEqual(rot["holes"][0]["cx_mm"], 20.0, places=4)
        self.assertAlmostEqual(rot["holes"][0]["cy_mm"], 30.0, places=4)
        # text (12, 65) -> (65, 28)
        self.assertAlmostEqual(rot["engraving"][0]["x_mm"], 65.0, places=4)
        self.assertAlmostEqual(rot["engraving"][0]["y_mm"], 28.0, places=4)
        # slit (20, 5)-(20, 75) -> (5, 20)-(75, 20)
        self.assertAlmostEqual(rot["hinge_slits"][0]["x1_mm"], 5.0, places=4)
        self.assertAlmostEqual(rot["hinge_slits"][0]["y1_mm"], 20.0, places=4)
        self.assertAlmostEqual(rot["hinge_slits"][0]["x2_mm"], 75.0, places=4)
        self.assertAlmostEqual(rot["hinge_slits"][0]["y2_mm"], 20.0, places=4)
        # Original panel untouched
        self.assertEqual(panel["w_mm"], 40.0)
        self.assertNotIn("rotated", panel)

    def test_grain_locked_and_hinge_slits_prevent_rotation(self) -> None:
        from tools.fab_cad.laser_primitives import compute_sheet_nesting_plan

        panels = [
            {"name": "free_tall", "w_mm": 40.0, "h_mm": 90.0},
            {"name": "locked_tall", "w_mm": 40.0, "h_mm": 90.0, "grain_locked": True},
            {
                "name": "hinge_tall",
                "w_mm": 40.0,
                "h_mm": 90.0,
                "hinge_slits": [{"x_mm": 20.0, "y_start_mm": 2.0, "y_end_mm": 88.0}],
            },
        ]
        plan = compute_sheet_nesting_plan(panels, beds=((300.0, 200.0),), allow_rotate=True)[0]
        by_name = {pl["name"]: pl for sh in plan["sheets"] for pl in sh["placements"]}
        self.assertTrue(by_name["free_tall"]["rotated"])
        self.assertFalse(by_name["locked_tall"]["rotated"])
        self.assertFalse(by_name["hinge_tall"]["rotated"])

    def test_export_nested_sheets_to_svg_reduces_sheets_and_passes_laser_gate(self) -> None:
        from tools.fab_cad.laser_primitives import compute_sheet_nesting_plan, export_nested_sheets_to_svg
        from tools.fab_gates.laser_gate import check_svg_only

        panels = [
            {"name": f"plinth_{k}", "subassembly": "plinth", "w_mm": 104.0, "h_mm": 74.0}
            for k in range(3)
        ] + [
            {"name": f"rib_a_{k}", "subassembly": "ribs_a", "w_mm": 64.0, "h_mm": 82.0}
            for k in range(7)
        ] + [
            {"name": f"rib_b_{k}", "subassembly": "ribs_b", "w_mm": 54.0, "h_mm": 80.0}
            for k in range(4)
        ]
        baseline = compute_sheet_nesting_plan(
            panels, beds=((300.0, 200.0),), margin_mm=10.0, spacing_mm=3.0,
            allow_rotate=False, group_by_subassembly=True,
        )[0]
        self.assertEqual(baseline["sheet_count"], 3)

        with tempfile.TemporaryDirectory() as td:
            res = export_nested_sheets_to_svg(
                panels,
                td,
                "nested-test",
                bed_mm=(300.0, 200.0),
                margin_mm=10.0,
                spacing_mm=3.0,
                allow_rotate=True,
                group_by_subassembly=True,
                optimize_material=True,
                auto_label=True,
            )
            self.assertEqual(res["sheet_count"], 2)
            self.assertEqual(len(res["svg_paths"]), 2)
            self.assertGreater(len(res["rotated_panels"]), 0)
            for svg_p in res["svg_paths"]:
                rep = check_svg_only(svg_p, bed_mm=(300.0, 200.0), margin_mm=10.0, thickness_mm=3.0)
                self.assertEqual(rep["failure_count"], 0, rep)


if __name__ == "__main__":
    unittest.main()
