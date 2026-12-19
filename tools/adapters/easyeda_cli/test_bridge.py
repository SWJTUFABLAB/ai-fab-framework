#!/usr/bin/env python3
"""Unit tests for tools/adapters/easyeda_cli/bridge.py (mocked subprocess)."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.adapters.easyeda_cli.bridge import (
    EasyEDABridge,
    parse_drc_detailed,
    probe_easyeda_cli,
)


class TestEasyEDABridge(unittest.TestCase):
    def test_probe_version_gating_and_fallback(self) -> None:
        # Case 1: Not installed -> graceful fallback
        with mock.patch(
            "tools.adapters.easyeda_cli.bridge.probe_adapter",
            return_value={"installed": False, "binary": None, "version": None},
        ):
            p = probe_easyeda_cli()
            self.assertFalse(p.available)
            self.assertIn("build_pcb.py", p.fallback_to)
            self.assertTrue(any("not installed" in w for w in p.warnings))

        # Case 2: Installed v4.1.90 (>= 4.1.70 min, < 4.1.118 recommended) -> available with warning
        with mock.patch(
            "tools.adapters.easyeda_cli.bridge.probe_adapter",
            return_value={"installed": True, "binary": "/usr/local/bin/lceda-pro", "version": "4.1.90"},
        ):
            p = probe_easyeda_cli()
            self.assertTrue(p.available)
            self.assertTrue(p.meets_min_version)
            self.assertFalse(p.meets_recommended_version)
            self.assertTrue(any("4.1.118" in w for w in p.warnings))

        # Case 3: Installed v4.1.50 (< 4.1.70 min) -> unavailable
        with mock.patch(
            "tools.adapters.easyeda_cli.bridge.probe_adapter",
            return_value={"installed": True, "binary": "/usr/local/bin/lceda-pro", "version": "4.1.50"},
        ):
            p = probe_easyeda_cli()
            self.assertFalse(p.available)
            self.assertFalse(p.meets_min_version)

        # Case 4: Installed v4.1.120 -> clean pass
        with mock.patch(
            "tools.adapters.easyeda_cli.bridge.probe_adapter",
            return_value={"installed": True, "binary": "/usr/local/bin/lceda-pro", "version": "4.1.120"},
        ):
            p = probe_easyeda_cli()
            self.assertTrue(p.available)
            self.assertTrue(p.meets_recommended_version)
            self.assertEqual(p.warnings, [])

    def test_headless_session_and_audit_log(self) -> None:
        calls: list[list[str]] = []

        def fake_runner(cmd: list[str], **_kwargs) -> subprocess.CompletedProcess[str]:
            calls.append(cmd)
            if "open" in cmd:
                return subprocess.CompletedProcess(cmd, 0, '{"sessionId": "sess-42"}', "")
            return subprocess.CompletedProcess(cmd, 0, '{"ok": true}', "")

        with tempfile.TemporaryDirectory() as tmp:
            audit_path = Path(tmp) / "audit.jsonl"
            bridge = EasyEDABridge(
                binary="/mock/lceda-pro",
                audit_log_path=audit_path,
                runner=fake_runner,
            )
            sid, res_open = bridge.open_session("/tmp/demo.epro")
            self.assertTrue(res_open.ok)
            self.assertEqual(sid, "sess-42")
            self.assertIn("--headless", calls[0])
            self.assertIn("true", calls[0])

            res_close = bridge.close_session("sess-42")
            self.assertTrue(res_close.ok)

            lines = audit_path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 2)
            self.assertEqual(json.loads(lines[0])["action"], "session.open")
            self.assertEqual(json.loads(lines[1])["action"], "session.close")

    def test_read_only_guard_blocks_unapproved_mutation(self) -> None:
        called = False

        def fake_runner(cmd: list[str], **_kwargs) -> subprocess.CompletedProcess[str]:
            nonlocal called
            called = True
            return subprocess.CompletedProcess(cmd, 0, "{}", "")

        bridge = EasyEDABridge(binary="/mock/lceda-pro", runner=fake_runner)
        res = bridge.invoke("sess-1", "/tmp/mutate.js", mutates_project=True, allow_write=False)
        self.assertFalse(res.ok)
        self.assertFalse(called)
        self.assertIn("read_only_default", res.error or "")

        res_ok = bridge.invoke("sess-1", "/tmp/mutate.js", mutates_project=True, allow_write=True)
        self.assertTrue(res_ok.ok)
        self.assertTrue(called)

    def test_request_timeout_marks_retry_unsafe(self) -> None:
        def fake_timeout_runner(cmd: list[str], **_kwargs) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(cmd, 1, "", "Error: REQUEST_TIMEOUT after 60000ms")

        bridge = EasyEDABridge(binary="/mock/lceda-pro", runner=fake_timeout_runner)
        res = bridge.invoke("sess-1", "/tmp/export.js")
        self.assertFalse(res.ok)
        self.assertTrue(res.timed_out)
        self.assertFalse(res.retry_safe)
        self.assertIn("REQUEST_TIMEOUT", res.error or "")

        def fake_subprocess_timeout(cmd: list[str], **_kwargs):
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=60)

        bridge2 = EasyEDABridge(binary="/mock/lceda-pro", runner=fake_subprocess_timeout)
        res2 = bridge2.invoke("sess-1", "/tmp/export.js", timeout=60)
        self.assertFalse(res2.ok)
        self.assertTrue(res2.timed_out)
        self.assertFalse(res2.retry_safe)

    def test_parse_drc_detailed(self) -> None:
        pass_res = parse_drc_detailed({"errors": [], "warnings": [{"msg": "silkscreen near pad"}]})
        self.assertEqual(pass_res["status"], "PASS")
        self.assertEqual(pass_res["error_count"], 0)
        self.assertEqual(pass_res["warning_count"], 1)

        fail_res = parse_drc_detailed(json.dumps({
            "items": [
                {"severity": "error", "rule": "clearance", "net": "5V"},
                {"severity": "warning", "rule": "silkscreen"},
            ]
        }))
        self.assertEqual(fail_res["status"], "FAIL")
        self.assertEqual(fail_res["error_count"], 1)
        self.assertEqual(fail_res["warning_count"], 1)


if __name__ == "__main__":
    unittest.main()
