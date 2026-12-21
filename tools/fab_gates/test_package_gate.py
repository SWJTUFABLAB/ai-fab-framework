#!/usr/bin/env python3
"""Unit tests for tools/fab_gates/package_gate.py."""

from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path

from tools.fab_gates.package_gate import check_html_links, check_zip_bundle


class TestPackageGate(unittest.TestCase):
    def test_valid_relative_links_and_subpage_pass(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            guide = root / "guide"
            guide.mkdir(parents=True)
            (root / "bom.csv").write_text("part,qty\nXIAO,1\n", encoding="utf-8")
            (guide / "doc-prd.html").write_text(
                '<html><body><a href="index.html">Back</a><a href="../bom.csv">BOM</a></body></html>',
                encoding="utf-8",
            )
            idx = guide / "index.html"
            idx.write_text(
                '<html><body><a href="doc-prd.html">PRD</a><a href="../bom.csv">BOM</a></body></html>',
                encoding="utf-8",
            )
            res = check_html_links(idx)
            self.assertEqual(res["status"], "PASS")
            self.assertEqual(res["broken_links"], [])

    def test_broken_link_detected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            idx = Path(td) / "index.html"
            idx.write_text(
                '<html><body><a href="missing-file.stl">Download STL</a></body></html>',
                encoding="utf-8",
            )
            res = check_html_links(idx)
            self.assertEqual(res["status"], "FAIL")
            self.assertTrue(len(res["broken_links"]) >= 1)

    def test_zip_bundle_audit_passes_and_catches_broken_links(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ok_zip = root / "ok.zip"
            with zipfile.ZipFile(ok_zip, "w") as zf:
                zf.writestr("guide/index.html", '<html><a href="../bom.csv">BOM</a></html>')
                zf.writestr("bom.csv", "part,qty\nMG90S,1\n")
            res_ok = check_zip_bundle(ok_zip)
            self.assertEqual(res_ok["status"], "PASS")

            bad_zip = root / "bad.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("guide/index.html", '<html><a href="../nope.stl">STL</a></html>')
            res_bad = check_zip_bundle(bad_zip)
            self.assertEqual(res_bad["status"], "FAIL")


if __name__ == "__main__":
    unittest.main()
