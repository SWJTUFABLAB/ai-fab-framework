#!/usr/bin/env python3
"""Unit tests for tools/fab_gates/budget_gate.py (Python 3.9 stdlib only)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import budget_gate  # noqa: E402


class TestBudgetGate(unittest.TestCase):
    def test_dotted_yaml_catalog_ref_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cat_dir = root / "catalog" / "cnc-milling-fixture"
            cat_dir.mkdir(parents=True)
            (cat_dir / "endmill-carbide-3.175mm-1flute-alu.yaml").write_text("id: endmill\n", encoding="utf-8")

            proj = root / "proj"
            proj.mkdir()
            (proj / "bom.csv").write_text(
                "part,qty,unit_price_cny,subtotal_cny,catalog_ref,notes\n"
                "3.175mm endmill,1,12.0,12.0,endmill-carbide-3.175mm-1flute-alu.yaml,planned future-card.yaml ignored\n",
                encoding="utf-8",
            )

            res = budget_gate.run_budget_gate(proj, density_g_cm3=2.70, catalog_dir=root / "catalog")
            self.assertEqual(res["status"], "PASS", res)
            self.assertEqual(res["failures"], [])
            self.assertEqual(res["checks"]["bom_subtotal_sum"], 12.0)

    def test_dotted_yaml_missing_catalog_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cat_dir = root / "catalog" / "cnc-milling-fixture"
            cat_dir.mkdir(parents=True)
            (cat_dir / "stock-aluminum-6061-t6-10mm.yaml").write_text("id: alu\n", encoding="utf-8")

            proj = root / "proj"
            proj.mkdir()
            (proj / "bom.csv").write_text(
                "part,qty,unit_price_cny,subtotal_cny,catalog_ref,notes\n"
                "3.175mm endmill,1,12.0,12.0,endmill-carbide-3.175mm-1flute-alu.yaml,\n",
                encoding="utf-8",
            )

            res = budget_gate.run_budget_gate(proj, density_g_cm3=2.70, catalog_dir=root / "catalog")
            self.assertEqual(res["status"], "FAIL", res)
            self.assertTrue(
                any("endmill-carbide-3.175mm-1flute-alu.yaml" in msg for msg in res["failures"]),
                res["failures"],
            )


if __name__ == "__main__":
    unittest.main()
