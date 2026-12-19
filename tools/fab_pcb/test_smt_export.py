#!/usr/bin/env python3
"""Unit tests for zero-dependency JLCPCB SMT BOM & CPL export in tools/fab_pcb."""

from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from tools.fab_pcb.build_pcb import build_kicad_pcb
from tools.fab_pcb.smt_export import normalize_angle


def _sample_manifest() -> dict:
    return {
        "name": "xiao_smt_demo",
        "title": "XIAO SMT DEMO",
        "board": {"shape": "rounded_rect", "cx": 24.0, "cy": 17.0, "width": 48.0, "height": 34.0, "corner_radius": 3.0},
        "rules": {"gnd_pour": True},
        "components": [
            {
                "ref": "U1",
                "type": "XIAO_DIP14",
                "value": "XIAO_ESP32S3",
                "x": 14.0,
                "y": 17.0,
                "pins": {"1": "LED_DIN", "12": "3V3", "13": "GND", "14": "5V"},
            },
            {
                "ref": "R1",
                "type": "SMD_0805",
                "value": "330R",
                "lcsc": "C17630",
                "x": 30.0,
                "y": 10.0,
                "rot": 90,
                "pins": {"1": "LED_DIN", "2": "LED_R"},
            },
            {
                "ref": "R2",
                "type": "SMD_0805",
                "value": "330R",
                "lcsc": "C17630",
                "x": 30.0,
                "y": 15.0,
                "rot": 0,
                "pins": {"1": "LED_R", "2": "3V3"},
            },
            {
                "ref": "D1",
                "type": "WS2812B_5050",
                "value": "WS2812B",
                "lcsc": "C2761795",
                "x": 38.0,
                "y": 17.0,
                "rot": 90,
                "pins": {"1": "5V", "3": "GND", "4": "LED_R"},
            },
            {
                "ref": "C_OPT",
                "type": "SMD_0805",
                "value": "100nF",
                "lcsc": "C49678",
                "dnp": True,
                "x": 30.0,
                "y": 24.0,
                "pins": {"1": "5V", "2": "GND"},
            },
            {
                "ref": "H1",
                "type": "MOUNT_M3",
                "x": 44.0,
                "y": 4.0,
            },
        ],
    }


class TestSMTExport(unittest.TestCase):
    def test_end_to_end_skip_kicad_exports_bom_and_cpl(self) -> None:
        manifest = _sample_manifest()
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            result = build_kicad_pcb(manifest, out_dir, skip_kicad=True)

            self.assertEqual(result["status"], "COMPILED")
            bom_path = Path(result["jlcpcb_bom_csv"])
            cpl_path = Path(result["jlcpcb_cpl_csv"])
            self.assertTrue(bom_path.is_file())
            self.assertTrue(cpl_path.is_file())

            smt = result["smt_readiness"]
            self.assertTrue(smt["ready_for_jlcpcb_smt"])
            self.assertEqual(smt["smd_count"], 3)  # R1, R2, D1
            self.assertEqual(smt["tht_count"], 1)  # U1
            self.assertEqual(smt["dnp_excluded"], ["C_OPT"])
            self.assertEqual(smt["mechanical_excluded"], ["H1"])
            self.assertEqual(smt["missing_lcsc_refs"], [])

            with bom_path.open("r", encoding="utf-8") as f:
                bom_rows = list(csv.reader(f))
            self.assertEqual(bom_rows[0], ["Comment", "Designator", "Footprint", "LCSC Part #"])
            # R1 and R2 should be grouped into one BOM row
            r_row = [r for r in bom_rows[1:] if r[0] == "330R"][0]
            self.assertEqual(r_row[1], "R1,R2")
            self.assertEqual(r_row[3], "C17630")
            # DNP and mounting hole must not appear in BOM
            all_bom_refs = ",".join(r[1] for r in bom_rows[1:])
            self.assertNotIn("C_OPT", all_bom_refs)
            self.assertNotIn("H1", all_bom_refs)

            with cpl_path.open("r", encoding="utf-8") as f:
                cpl_rows = list(csv.reader(f))
            self.assertEqual(cpl_rows[0], ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
            cpl_by_ref = {r[0]: r for r in cpl_rows[1:]}
            self.assertEqual(set(cpl_by_ref.keys()), {"D1", "R1", "R2"})
            # Y coordinate is negated (KiCad Y-down -> Gerber/JLCPCB Y-up)
            self.assertEqual(cpl_by_ref["R1"][1], "30.0000mm")
            self.assertEqual(cpl_by_ref["R1"][2], "-10.0000mm")
            self.assertEqual(cpl_by_ref["R1"][3], "Top")
            self.assertEqual(cpl_by_ref["R1"][4], "90.00")
            # WS2812B_5050 has default +180 deg offset: 90 + 180 = 270.00
            self.assertEqual(cpl_by_ref["D1"][4], "270.00")

    def test_missing_lcsc_and_custom_rotation_override(self) -> None:
        manifest = _sample_manifest()
        del manifest["components"][1]["lcsc"]  # Remove lcsc on R1
        manifest["components"][3]["jlcpcb_rot_offset"] = 270.0  # Override D1 offset: 90 + 270 -> 0.00
        manifest["components"][3]["layer"] = "B.Cu"

        with tempfile.TemporaryDirectory() as tmp:
            result = build_kicad_pcb(manifest, Path(tmp), skip_kicad=True)
            smt = result["smt_readiness"]
            self.assertFalse(smt["ready_for_jlcpcb_smt"])
            self.assertEqual(smt["missing_lcsc_refs"], ["R1"])

            with Path(result["jlcpcb_cpl_csv"]).open("r", encoding="utf-8") as f:
                cpl_by_ref = {r[0]: r for r in list(csv.reader(f))[1:]}
            self.assertEqual(cpl_by_ref["D1"][3], "Bottom")
            self.assertEqual(cpl_by_ref["D1"][4], "0.00")

    def test_normalize_angle(self) -> None:
        self.assertEqual(normalize_angle(-90.0), 270.0)
        self.assertEqual(normalize_angle(360.0), 0.0)
        self.assertEqual(normalize_angle(450.5), 90.5)


if __name__ == "__main__":
    unittest.main()
