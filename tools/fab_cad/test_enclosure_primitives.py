#!/usr/bin/env python3
"""Unit tests for tools/fab_cad/enclosure_primitives.py (pure stdlib + dfm_gate verification)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS_DIR = HERE.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from fab_cad import enclosure_primitives as ep  # noqa: E402
from fab_cad.mech_primitives import verify_watertight_edges  # noqa: E402

DFM_GATE = TOOLS_DIR / "fab_gates" / "dfm_gate.py"


def _read_stl_tris(path: Path):
    import struct

    data = path.read_bytes()
    nt = struct.unpack_from("<I", data, 80)[0]
    tris = []
    for i in range(nt):
        v = struct.unpack_from("<12fH", data, 84 + i * 50)
        tris.append(((v[3], v[4], v[5]), (v[6], v[7], v[8]), (v[9], v[10], v[11])))
    return tris


class TestEnclosureSpecs(unittest.TestCase):
    def test_fastener_spec_m3_matches_tolerances_yaml(self) -> None:
        s = ep.enclosure_fastener_spec("M3", boss_wall_mm=2.0, boss_height_mm=6.0)
        self.assertEqual(s["heatset_bore_mm"], 4.2)
        self.assertEqual(s["lid_through_hole_mm"], 3.4)
        self.assertEqual(s["boss_od_mm"], 8.2)
        self.assertTrue(s["rule_iot_encl_04_ok"])
        self.assertEqual(s["evidence"], "E2_calc")

    def test_fastener_spec_rejects_thin_wall(self) -> None:
        with self.assertRaises(ValueError):
            ep.enclosure_fastener_spec("M3", boss_wall_mm=1.2)

    def test_lip_and_groove_spec_math(self) -> None:
        s = ep.lip_and_groove_spec(80.0, 60.0, wall_mm=2.4, lip_height_mm=2.0, clearance_mm=0.25)
        self.assertAlmostEqual(s["cavity_w_mm"], 75.2, places=3)
        self.assertAlmostEqual(s["lid_lip_outer_w_mm"], 74.7, places=3)
        self.assertAlmostEqual(s["lid_lip_inner_w_mm"], 72.3, places=3)

    def test_snap_fit_clip_spec_pass_and_fail(self) -> None:
        ok = ep.snap_fit_clip_spec(length_mm=14.0, thickness_mm=1.6, width_mm=6.0, undercut_mm=0.9, material="PLA")
        self.assertTrue(ok["iot_encl_04_pass"], ok["warnings"])
        self.assertGreaterEqual(ok["l_over_t"], 5.0)
        self.assertLessEqual(ok["max_strain_pct"], ok["allowable_strain_pct"])

        bad = ep.snap_fit_clip_spec(length_mm=6.0, thickness_mm=2.0, width_mm=6.0, undercut_mm=1.5, material="PLA")
        self.assertFalse(bad["iot_encl_04_pass"])
        self.assertTrue(bad["warnings"])

        bidir = ep.snap_fit_clip_spec(
            length_mm=14.0, thickness_mm=1.6, width_mm=6.0, undercut_mm=0.8,
            material="PETG", bidirectional_release=True, release_bevel_deg=45.0,
        )
        self.assertTrue(bidir["motorized_lid_safe"])
        self.assertEqual(bidir["release_bevel_deg"], 45.0)
        self.assertEqual(bidir["warnings"], [])

    def test_wall_cutout_spec_usb_c_and_oled(self) -> None:
        u = ep.wall_cutout_spec("usb_c", wall_mm=2.0)
        self.assertGreaterEqual(u["width_mm"], 14.0)
        self.assertGreaterEqual(u["height_mm"], 8.2)
        self.assertEqual(u["warnings"], [])

        u_warn = ep.wall_cutout_spec("usb_c", width_mm=12.0, height_mm=7.0, wall_mm=3.0)
        self.assertEqual(len(u_warn["warnings"]), 2)

        o = ep.wall_cutout_spec("oled_096")
        self.assertEqual(o["rule"], "IOT-HMI-01")


class TestEnclosureWatertightSTLs(unittest.TestCase):
    def test_all_generated_stls_pass_watertight_and_dfm_gate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            body_meta = ep.build_enclosure_body_stl(
                d / "body.stl",
                outer_w_mm=80.0,
                outer_d_mm=60.0,
                outer_h_mm=26.0,
                wall_mm=2.4,
                floor_mm=2.4,
                side_cutouts=[
                    {"face": "back", "center_u_mm": 0.0, "width_mm": 14.4, "z0_mm": 17.4, "z1_mm": 26.0}
                ],
                corner_bosses=True,
                boss_size="M3",
                boss_height_mm=8.0,
            )
            lid_meta = ep.build_enclosure_lid_stl(
                d / "lid.stl",
                outer_w_mm=80.0,
                outer_d_mm=60.0,
                lid_thickness_mm=2.4,
                wall_mm=2.4,
                lip_height_mm=2.0,
                lip_clearance_mm=0.25,
                top_cutouts=[{"center_x_mm": 0.0, "center_y_mm": 0.0, "width_mm": 25.0, "height_mm": 13.5}],
            )
            clip_meta = ep.build_snap_fit_clip_stl(
                d / "snap_clip.stl",
                length_mm=14.0,
                thickness_mm=1.6,
                width_mm=8.0,
                undercut_mm=0.9,
            )
            coupon_meta = ep.generate_enclosure_test_coupon_stl(d)

            self.assertGreater(body_meta["volume_cm3"], 10.0)
            self.assertGreater(lid_meta["volume_cm3"], 5.0)
            self.assertGreater(clip_meta["volume_cm3"], 0.2)
            self.assertEqual(len(coupon_meta["features"]), 6)

            for stl_file in sorted(d.glob("*.stl")):
                audit = verify_watertight_edges(_read_stl_tris(stl_file))
                self.assertTrue(audit["watertight"], f"{stl_file.name}: {audit}")
                self.assertEqual(audit["open_edges"], 0, stl_file.name)
                self.assertEqual(audit["non_manifold_edges"], 0, stl_file.name)
                self.assertEqual(audit["winding_mismatches"], 0, stl_file.name)

            # Run the real dfm_gate.py on all 4 generated STLs
            proc = subprocess.run(
                [sys.executable, str(DFM_GATE), str(d)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            report = json.loads(proc.stdout)
            self.assertEqual(report["status"], "PASS", report)
            self.assertEqual(report["open_edges"], 0)
            self.assertEqual(report["non_manifold_edges"], 0)
            self.assertEqual(report["disconnected_parts"], [])
            self.assertEqual(report["high_overhang_parts"], [])




class TestEnclosureSprintE2(unittest.TestCase):
    """Sprint E2: PCB standoffs, vent louvers, aligned lid screw holes & CLI kit."""

    def test_pcb_standoff_and_vent_specs(self) -> None:
        st = ep.pcb_standoff_spec([(-20, -15), (20, -15), (20, 15), (-20, 15)], screw_size="M2.5", height_mm=5.0)
        self.assertEqual(st["bore_mm"], 2.2)
        self.assertEqual(st["pillar_od_mm"], 5.8)
        self.assertEqual(len(st["hole_centers_mm"]), 4)

        with self.assertRaises(ValueError):
            ep.pcb_standoff_spec([(0, 0)], height_mm=1.0)

        vs = ep.vent_slot_array_spec(span_mm=30.0, slot_w_mm=2.4, slot_h_mm=10.0, pitch_mm=5.0)
        self.assertEqual(vs["count"], 6)
        self.assertAlmostEqual(vs["rib_mm"], 2.6, places=3)
        self.assertAlmostEqual(vs["total_open_area_mm2"], 144.0, places=2)

        with self.assertRaises(ValueError):
            ep.vent_slot_array_spec(span_mm=20.0, slot_w_mm=2.4, pitch_mm=3.5)

    def test_cli_build_enclosure_kit_passes_watertight_and_dfm_gate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            script = HERE / "enclosure_primitives.py"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--out-dir", str(d),
                    "--width", "84",
                    "--depth", "62",
                    "--height", "28",
                    "--boss-size", "M3",
                    "--pcb-grid", "48x32",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["schema"], "fab-enclosure-kit/v1")
            self.assertEqual(payload["parts"]["body"]["pcb_standoff_count"], 4)
            self.assertGreater(payload["parts"]["body"]["vent_open_area_mm2"], 200.0)
            self.assertEqual(payload["parts"]["lid"]["corner_screw_hole_count"], 4)
            self.assertTrue((d / "enclosure_spec.json").is_file())

            for stl_file in sorted(d.glob("*.stl")):
                audit = verify_watertight_edges(_read_stl_tris(stl_file))
                self.assertTrue(audit["watertight"], f"{stl_file.name}: {audit}")
                self.assertEqual(audit["open_edges"], 0, stl_file.name)
                self.assertEqual(audit["non_manifold_edges"], 0, stl_file.name)

            dfm = subprocess.run(
                [sys.executable, str(DFM_GATE), str(d)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(dfm.returncode, 0, dfm.stdout + dfm.stderr)
            rep = json.loads(dfm.stdout)
            self.assertEqual(rep["status"], "PASS", rep)
            self.assertEqual(rep["open_edges"], 0)
            self.assertEqual(rep["non_manifold_edges"], 0)
            self.assertEqual(rep["disconnected_parts"], [])
            self.assertEqual(rep["high_overhang_parts"], [])


if __name__ == "__main__":
    unittest.main()
