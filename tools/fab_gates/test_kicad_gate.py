#!/usr/bin/env python3
"""Unit tests for `tools/fab_gates/kicad_gate.py` (pure stdlib, no KiCad required)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kicad_gate as kg


class TestKiCadGate(unittest.TestCase):
    def test_clean_45deg_traces_pass(self) -> None:
        pcb_txt = """(kicad_pcb (version 20240108)
  (segment (start 0 0) (end 10 0) (width 0.25) (layer "F.Cu") (net 1))
  (segment (start 10 0) (end 15 5) (width 0.25) (layer "F.Cu") (net 1))
  (segment (start 15 5) (end 15 15) (width 0.25) (layer "B.Cu") (net 1))
  (via (at 15 5) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 1))
)"""
        with tempfile.TemporaryDirectory() as td:
            pcb = Path(td) / "clean.kicad_pcb"
            pcb.write_text(pcb_txt, encoding="utf-8")
            ang = kg.check_trace_angles(pcb)
            self.assertEqual(ang["status"], "PASS")
            self.assertEqual(ang["non_45_count"], 0)
            self.assertEqual(ang["staircase_zigzags"], 0)
            layers = kg.check_layer_routing_and_pileup(pcb)
            self.assertTrue(layers["uses_both_layers"])
            self.assertEqual(layers["via_count"], 1)
            self.assertEqual(layers["origin_pad_pileup_footprints"], 0)

    def test_non_45deg_trace_fails(self) -> None:
        pcb_txt = """(kicad_pcb (version 20240108)
  (segment (start 0 0) (end 10 3) (width 0.25) (layer "F.Cu") (net 1))
)"""
        with tempfile.TemporaryDirectory() as td:
            pcb = Path(td) / "bad_angle.kicad_pcb"
            pcb.write_text(pcb_txt, encoding="utf-8")
            ang = kg.check_trace_angles(pcb)
            self.assertEqual(ang["status"], "FAIL")
            self.assertEqual(ang["non_45_count"], 1)

    def test_staircase_zigzag_fails(self) -> None:
        # 12 alternating 0.5mm horizontal/vertical micro-segments -> 11 zigzags (>8)
        segs = []
        x, y = 0.0, 0.0
        for i in range(12):
            nx, ny = (x + 0.5, y) if i % 2 == 0 else (x, y + 0.5)
            segs.append(f'  (segment (start {x} {y}) (end {nx} {ny}) (width 0.25) (layer "F.Cu") (net 1))')
            x, y = nx, ny
        pcb_txt = "(kicad_pcb\n" + "\n".join(segs) + "\n)"
        with tempfile.TemporaryDirectory() as td:
            pcb = Path(td) / "zigzag.kicad_pcb"
            pcb.write_text(pcb_txt, encoding="utf-8")
            ang = kg.check_trace_angles(pcb, max_zigzags=8)
            self.assertEqual(ang["status"], "FAIL")
            self.assertGreater(ang["staircase_zigzags"], 8)

    def test_origin_pad_pileup_detected(self) -> None:
        pcb_txt = """(kicad_pcb
  (footprint "Resistor_SMD:R_0603" (layer "F.Cu")
    (at 40 30)
    (pad "1" smd rect (at -40 -30) (size 0.8 0.9) (layers "F.Cu"))
    (pad "2" smd rect (at -39.5 -30) (size 0.8 0.9) (layers "F.Cu"))
  )
)"""
        with tempfile.TemporaryDirectory() as td:
            pcb = Path(td) / "pileup.kicad_pcb"
            pcb.write_text(pcb_txt, encoding="utf-8")
            layers = kg.check_layer_routing_and_pileup(pcb)
            self.assertEqual(layers["origin_pad_pileup_footprints"], 1)

    def test_manufacturing_outputs_detection(self) -> None:
        pcb_txt = """(kicad_pcb
  (footprint "U1" (layer "F.Cu")
    (fp_rect (start -2 -2) (end 2 2) (layer "F.SilkS"))
  )
  (zone (net 1) (net_name "GND") (layer "B.Cu"))
)"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pcb = root / "board.kicad_pcb"
            pcb.write_text(pcb_txt, encoding="utf-8")
            (root / "board.kicad_dru").write_text("(version 1)\n", encoding="utf-8")
            (root / "board-gerber.zip").write_bytes(b"PK\x05\x06" + b"\x00" * 18)
            mfg = kg.check_manufacturing_outputs(pcb)
            self.assertTrue(mfg["has_dru"])
            self.assertTrue(mfg["has_gerbers"])
            self.assertTrue(mfg["has_component_silk_outlines"])
            self.assertTrue(mfg["has_copper_pour"])

    def test_missing_files_handled_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            missing_pcb = Path(td) / "nope.kicad_pcb"
            missing_sch = Path(td) / "nope.kicad_sch"
            self.assertEqual(kg.run_kicad_gate(missing_pcb)["status"], "FAIL")
            self.assertEqual(kg.run_schematic_gate(missing_sch)["status"], "MISSING")

    def test_pcb_bom_footprint_parity_catches_package_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pcb_dir = root / "electronics" / "pcb"
            pcb_dir.mkdir(parents=True)
            pcb = pcb_dir / "main.kicad_pcb"
            pcb.write_text("(kicad_pcb (version 20240108))\n", encoding="utf-8")
            (pcb_dir / "main-jlcpcb-bom.csv").write_text(
                "Comment,Designator,Footprint,LCSC Part #\n"
                "ULN2003A,U2,DIP16_W7.62,\n"
                "100nF,\"C2,C3\",SMD_0805,\n",
                encoding="utf-8",
            )
            # Mismatched bom.csv (SOP-16 + 0603) -> FAIL
            (root / "bom.csv").write_text(
                "item,qty,notes\n"
                "ULN2003A SOP-16,1,U2 stepper driver\n"
                "100nF 0603 cap,2,C2/C3 decoupling\n",
                encoding="utf-8",
            )
            bad = kg.check_pcb_bom_footprint_parity(pcb)
            self.assertEqual(bad["status"], "FAIL")
            self.assertEqual(len(bad["mismatches"]), 2)

            # Aligned bom.csv (DIP-16 + 0805) -> PASS
            (root / "bom.csv").write_text(
                "item,qty,notes\n"
                "ULN2003A DIP-16,1,U2 stepper driver\n"
                "100nF 0805 cap,2,C2/C3 decoupling\n",
                encoding="utf-8",
            )
            good = kg.check_pcb_bom_footprint_parity(pcb)
            self.assertEqual(good["status"], "PASS", good["mismatches"])

    def test_pcb_bom_footprint_parity_catches_connector_pitch_mismatch_and_jst_xh(self) -> None:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fab_pcb"))
        import footprints as fp_lib
        xh = fp_lib.get_footprint_def("JST_XH_5P")
        self.assertEqual(xh.fp_id, "FabPCB:JST_XH_5P")
        self.assertEqual(len(xh.pads), 5)
        self.assertAlmostEqual(xh.pads[1].lx - xh.pads[0].lx, 2.54, places=2)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pcb_dir = root / "electronics" / "pcb"
            pcb_dir.mkdir(parents=True)
            pcb = pcb_dir / "carrier.kicad_pcb"
            pcb.write_text("(kicad_pcb (version 20240108))\n", encoding="utf-8")
            (pcb_dir / "carrier-jlcpcb-bom.csv").write_text(
                "Comment,Designator,Footprint,LCSC Part #\n"
                "28BYJ48_COIL,J4,JST_PH_5P,\n"
                "SCD41_I2C,J2,PinHeader_1x4_P2.54mm,\n",
                encoding="utf-8",
            )
            (root / "bom.csv").write_text(
                "item,qty,notes\n"
                "28BYJ-48 stepper,1,J4 XH-5P motor plug\n"
                "SCD41 CO2 (PH2.0-4P),1,J2 I2C sensor\n",
                encoding="utf-8",
            )
            bad = kg.check_pcb_bom_footprint_parity(pcb)
            self.assertEqual(bad["status"], "FAIL")
            self.assertEqual(len(bad["mismatches"]), 2)

            (pcb_dir / "carrier-jlcpcb-bom.csv").write_text(
                "Comment,Designator,Footprint,LCSC Part #\n"
                "28BYJ48_COIL,J4,JST_XH_5P,\n"
                "SCD41_I2C,J2,Grove_HY2.0_4P,\n",
                encoding="utf-8",
            )
            good = kg.check_pcb_bom_footprint_parity(pcb)
            self.assertEqual(good["status"], "PASS", good["mismatches"])


if __name__ == "__main__":
    unittest.main()
