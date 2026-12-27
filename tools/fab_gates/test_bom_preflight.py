#!/usr/bin/env python3
"""Acceptance & unit test suite for PRD v0.5 Gate B (Capability Index, Query CLI, BOM Preflight & DAG).

Covers PRD v0.5 Section 5 acceptance cases:
  - POS-IDX-01: capability_index.json + capability_summary.md (< 4 KB) + query_catalog.py (< 50 ms, < 3 KB)
  - NEG-DISC-01: Classroom solderless request auto-locks cots-modular without asking or proposing custom-pcb
  - NEG-DISC-02: cots-modular with target thickness <= 12mm triggers PREFLIGHT-ENV-01 WARN + hybrid-carrier suggestion
  - NEG-PREFLIGHT-01: Dual 0x3C OLED + high-current servo on xiao_3v3 hits I2C + PWR warnings; passive missing-current is UNKNOWN/non-blocking
  - NEG-OOC-01: Out-of-catalog need ("微型蠕动泵") classified OUT_OF_CATALOG + logged to catalog-gaps.yaml without fake SKU
  - DAG-V05-01 / DAG-V05-02: $.hardware_mode & $.bom_slots invalidation rules preserve untouched nodes
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "tools" / "fab_gates"))
sys.path.insert(0, str(REPO_ROOT / "tools" / "fab_ssot"))

import build_capability_index as bci
import query_catalog as qc
import bom_preflight as bp
from dag import SSOTDagEngine


class TestPRDv05GateB(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.index_path = REPO_ROOT / "catalog" / "capability_index.json"
        cls.summary_path = REPO_ROOT / "catalog" / "capability_summary.md"
        if not cls.index_path.exists() or not cls.summary_path.exists():
            idx, summary = bci.build_index()
            cls.index_path.write_text(json.dumps(idx, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            cls.summary_path.write_text(summary, encoding="utf-8")

    def test_pos_idx_01_index_summary_and_fast_query(self) -> None:
        summary_bytes = self.summary_path.read_bytes()
        self.assertLess(len(summary_bytes), 4096, "capability_summary.md must be < 4 KB")

        res = qc.query_catalog(
            need="fall_detection,epaper,battery",
            mode="cots-modular",
            profile="general",
            top=10,
            index_path=self.index_path,
        )
        self.assertLess(res["latency_ms"], 50.0, f"query latency {res['latency_ms']}ms >= 50ms")
        raw = json.dumps(res, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.assertLess(len(raw), 3072, f"query JSON payload {len(raw)} bytes >= 3 KB")

        ids = [r["id"] for r in res["results"]]
        self.assertIn("mr60fda2", ids)
        self.assertTrue(any("epaper" in i for i in ids))
        self.assertIn("xiao-nrf52840-sense", ids)

    def test_neg_disc_01_classroom_solderless_autolock(self) -> None:
        route = bp.suggest_hardware_mode(
            user_prompt="课堂 2 小时免焊接完成一个桌面温湿度提醒器",
            model_ids=["xiao-esp32c6", "grove-shield-xiao", "grove-dht20", "grove-oled-0p96-ssd1315"],
            index_path=self.index_path,
        )
        self.assertEqual(route["recommended_mode"], "cots-modular")
        self.assertTrue(route["auto_locked"])
        self.assertFalse(route["ask_user"])

    def test_neg_disc_02_envelope_conflict_recommends_hybrid(self) -> None:
        pf = bp.run_bom_preflight(
            model_ids=["xiao-esp32c6", "grove-shield-xiao", "grove-oled-0p96-ssd1315", "grove-dht20"],
            mode="cots-modular",
            target_envelope_mm=[80, 50, 12],
            index_path=self.index_path,
        )
        env_chk = next(c for c in pf["checks"] if c["code"] == "PREFLIGHT-ENV-01")
        self.assertEqual(env_chk["level"], "warn")
        self.assertIn("hybrid-carrier", env_chk["msg"])
        # Envelope values must be rounded to 5mm increments
        for v in pf["approx_envelope_mm"]:
            self.assertEqual(v % 5, 0)

        route = bp.suggest_hardware_mode(
            user_prompt="做一个超薄桌面摆件，厚度不超过 12mm",
            model_ids=["xiao-esp32c6", "grove-shield-xiao", "grove-oled-0p96-ssd1315"],
            target_envelope_mm=[80, 50, 12],
            index_path=self.index_path,
        )
        self.assertEqual(route["recommended_mode"], "hybrid-carrier")
        self.assertTrue(route["ask_user"])

    def test_neg_preflight_01_i2c_collision_power_overload_and_unknown_tolerance(self) -> None:
        pf = bp.run_bom_preflight(
            model_ids=["xiao-esp32c6", "grove-oled-0p96-ssd1315", "grove-oled-0p66", "grove-servo"],
            mode="cots-modular",
            power_source="xiao_3v3",
            index_path=self.index_path,
        )
        self.assertEqual(pf["status"], "WARN")
        i2c_chk = next(c for c in pf["checks"] if c["code"] == "PREFLIGHT-I2C-01")
        pwr_chk = next(c for c in pf["checks"] if c["code"] == "PREFLIGHT-PWR-01")
        self.assertEqual(i2c_chk["level"], "warn")
        self.assertIn("0X3C", i2c_chk["collisions"])
        self.assertEqual(pwr_chk["level"], "warn")

        # Passive / missing-current module alone should not false-positive WARN
        pf_passive = bp.run_bom_preflight(
            model_ids=["grove-button", "grove-rotary-angle-sensor"],
            mode="cots-modular",
            index_path=self.index_path,
        )
        pwr_passive = next(c for c in pf_passive["checks"] if c["code"] == "PREFLIGHT-PWR-01")
        self.assertIn(pwr_passive["level"], ("pass", "unknown"))

    def test_neg_ooc_01_out_of_catalog_honest_degradation_and_gap_log(self) -> None:
        res = qc.query_catalog(
            need="微型蠕动泵",
            mode="cots-modular",
            top=5,
            index_path=self.index_path,
        )
        self.assertEqual(res["results"], [])
        self.assertEqual(len(res["out_of_catalog"]), 1)
        self.assertEqual(res["needs"][0]["match_tier"], "OUT_OF_CATALOG")

        with tempfile.TemporaryDirectory() as td:
            gap_path = Path(td) / "log" / "catalog-gaps.yaml"
            qc.record_catalog_gaps(res["out_of_catalog"], gap_path, context="自动配液器")
            content = gap_path.read_text(encoding="utf-8")
            self.assertIn("微型蠕动泵", content)
            self.assertIn("OUT_OF_CATALOG", content)

    def test_profile_filtering_edu_aks_v2(self) -> None:
        res = qc.query_catalog(
            need="温湿度,屏幕",
            mode="cots-modular",
            profile="edu-aks-v2",
            top=8,
            index_path=self.index_path,
        )
        self.assertGreater(len(res["results"]), 0)
        self.assertIn("grove-dht20", [r["id"] for r in res["results"]])

    def test_dag_v05_hardware_mode_and_bom_slots_invalidation(self) -> None:
        eng = SSOTDagEngine()
        base_spec = {
            "title": "Demo",
            "hardware_mode": "cots-modular",
            "bom_slots": [{"slot": "MCU", "selected_model": "xiao-esp32c6"}],
            "skeleton": {"w": 80},
            "instances": {"btn": 1},
            "interfaces": {},
            "datums": {},
            "appearance": {"color": "white", "cmf": "matte", "style": "minimal", "corner_radius_mm": 6},
            "manufacturing": {"printer_profile": "bambu_a1"},
            "electronics": {"mcu": "xiao-esp32c6", "bus_assignments": {}},
            "pcb": {},
            "firmware": {},
        }
        state1, _, _ = eng.execute_build(base_spec)

        # Changing hardware_mode invalidates chassis/islands/shell/wiring/pcb/cockpit, NOT concept_render or firmware
        spec_hybrid = dict(base_spec, hardware_mode="hybrid-carrier")
        plan_h = eng.plan_build(spec_hybrid, state1)
        for n in ("l1_chassis", "l2_islands", "l3_shell", "wiring", "pcb", "cockpit"):
            self.assertIn(n, plan_h.recompute_nodes)
        self.assertIn("concept_render", plan_h.cache_hit_nodes)
        self.assertIn("firmware", plan_h.cache_hit_nodes)

        # Same-footprint MCU swap in bom_slots invalidates pinmap/wiring/pcb/firmware/cockpit, keeps shell/chassis intact!
        spec_mcu = dict(base_spec, bom_slots=[{"slot": "MCU", "selected_model": "xiao-esp32c3"}])
        plan_m = eng.plan_build(spec_mcu, state1)
        for n in ("pinmap", "wiring", "pcb", "firmware", "cockpit"):
            self.assertIn(n, plan_m.recompute_nodes)
        for n in ("l1_chassis", "l2_islands", "l3_shell"):
            self.assertIn(n, plan_m.cache_hit_nodes)

    def test_gate_d_profile_files_and_downstream_contracts(self):
        """Gate D: catalog/profiles/*.yaml feed edu-aks-v2 (aks-studio) & fusion-badge (fusion-badge-studio)."""
        import query_catalog as qc_mod

        # edu-aks-v2 defaults to cots-modular, requires solderless, and excludes AC relay / industrial CAN
        res_aks = qc_mod.query_catalog("wifi,oled,relay", profile="edu-aks-v2", top=10)
        self.assertEqual(res_aks["mode"], "cots-modular")
        self.assertEqual(res_aks["profile_meta"]["downstream_consumer"], "aks-studio")
        self.assertTrue(res_aks["profile_meta"]["require_solderless"])
        aks_ids = {r["id"] for r in res_aks["results"]}
        self.assertNotIn("xiao-2ch-wifi-ac-relay", aks_ids)
        self.assertNotIn("xiao-console-can", aks_ids)

        # fusion-badge defaults to hybrid-carrier
        res_badge = qc_mod.query_catalog("epaper,nfc,battery", profile="fusion-badge", top=10)
        self.assertEqual(res_badge["mode"], "hybrid-carrier")
        self.assertEqual(res_badge["profile_meta"]["downstream_consumer"], "fusion-badge-studio")
        self.assertIn("hybrid-carrier", res_badge["profile_meta"]["allowed_hardware_modes"])

        # Direct external profile YAML file path also works
        ext_prof = REPO_ROOT / "catalog" / "profiles" / "fusion-badge.yaml"
        res_ext = qc_mod.query_catalog("epaper", profile=str(ext_prof), top=5)
        self.assertEqual(res_ext["mode"], "hybrid-carrier")
        self.assertGreaterEqual(len(res_ext["results"]), 1)

    def test_gate_d_harvest_catalog_gaps_dedup_and_ranking(self):
        """Gate D: harvest_catalog_gaps.py aggregates & ranks OUT_OF_CATALOG needs across projects."""
        import harvest_catalog_gaps
        import query_catalog as qc_mod

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            p1 = root / "proj-a" / "log" / "catalog-gaps.yaml"
            p2 = root / "proj-b" / "log" / "catalog-gaps.yaml"
            p3 = root / "proj-c" / "log" / "catalog-gaps.yaml"
            qc_mod.record_catalog_gaps(
                [{"need": "微型蠕动泵", "reason": "No micro peristaltic pump in catalog"}], p1, context="smart planter"
            )
            qc_mod.record_catalog_gaps(
                [
                    {"need": "微型蠕动泵", "reason": "No micro peristaltic pump in catalog"},
                    {"need": "气体流量计", "reason": "Out of catalog"},
                ],
                p2,
                context="lab dispenser",
            )
            qc_mod.record_catalog_gaps(
                [{"need": "微型蠕动泵", "reason": "No micro peristaltic pump in catalog"}], p3, context="aquaponics"
            )

            out_backlog = root / "catalog-gaps-backlog.yaml"
            report = harvest_catalog_gaps.harvest_gaps([root])
            self.assertEqual(report["files_scanned"], 3)
            self.assertEqual(report["unique_gaps"], 2)
            self.assertEqual(report["total_occurrences"], 4)
            self.assertEqual(report["backlog"][0]["need"], "微型蠕动泵")
            self.assertEqual(report["backlog"][0]["occurrences"], 3)
            self.assertEqual(len(report["backlog"][0]["sources"]), 3)

            rc = harvest_catalog_gaps.main(["--scan-dir", str(root), "--out", str(out_backlog)])
            self.assertEqual(rc, 0)
            self.assertTrue(out_backlog.is_file())
            self.assertIn("微型蠕动泵", out_backlog.read_text(encoding="utf-8"))

    def test_gate_d_e2e_stage0_cots_modular_and_hybrid_carrier(self):
        """Gate C+D E2E: run query_catalog -> bom_preflight -> build_cockpit for both cots-modular & hybrid-carrier."""
        import query_catalog as qc_mod
        from fab_gates import bom_preflight
        cockpit_dir = str(REPO_ROOT / "tools" / "fab_cockpit")
        if cockpit_dir not in sys.path:
            sys.path.insert(0, cockpit_dir)
        import build_cockpit
        import cockpit_gate

        scenarios = [
            {
                "name": "AKS 课堂免焊环境监测仪",
                "profile": "edu-aks-v2",
                "need": "wifi,oled,temperature",
                "expected_mode": "cots-modular",
                "target_thickness_mm": 38.0,
            },
            {
                "name": "Fusion 定制载板墨水屏徽章",
                "profile": "fusion-badge",
                "need": "wifi,epaper",
                "expected_mode": "hybrid-carrier",
                "target_thickness_mm": 14.0,
            },
        ]

        for sc in scenarios:
            q = qc_mod.query_catalog(sc["need"], profile=sc["profile"], top=8)
            self.assertEqual(q["mode"], sc["expected_mode"])
            self.assertLess(q["latency_ms"], 50.0)
            picked = [r for r in q["results"] if r.get("3d")][:3]
            self.assertGreaterEqual(len(picked), 2, f"Expected >=2 3D models for {sc['profile']}")

            pf = bom_preflight.run_bom_preflight(
                [p["id"] for p in picked],
                mode=q["mode"],
                target_envelope_mm=[90.0, 65.0, sc["target_thickness_mm"]],
            )
            with tempfile.TemporaryDirectory() as td:
                guide = Path(td) / "guide"
                guide.mkdir(parents=True, exist_ok=True)
                manifest = {
                    "title": sc["name"],
                    "case_id": f"e2e-{sc['profile']}",
                    "stage": 0,
                    "hardware_mode": q["mode"],
                    "hardware_path_comparison": [
                        {
                            "mode": "cots-modular",
                            "label": "免焊积木版",
                            "approx_envelope_mm": [90, 68, 34],
                            "est_bom_usd": 32,
                            "soldering": "0 焊接",
                            "lead_time": "1-2 天",
                        },
                        {
                            "mode": "hybrid-carrier",
                            "label": "定制载板版",
                            "approx_envelope_mm": [85, 58, 13],
                            "est_bom_usd": 28,
                            "soldering": "Fusion SMT",
                            "lead_time": "5-7 天",
                        },
                    ],
                    "bom_preflight": pf,
                    "bom_slots": [
                        {
                            "slot": f"Slot {i+1}",
                            "selected_model": p["id"],
                            "selected_name": p["id"],
                            "sku": p.get("sku", ""),
                            "evidence_tier": p.get("ev", "E1"),
                            "rationale": f"Profile {sc['profile']} top match",
                            "alternatives": ["备选模块纯文本"],
                        }
                        for i, p in enumerate(picked)
                    ],
                }
                mpath = guide / "cockpit-manifest.json"
                mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
                out_html = build_cockpit.compile_cockpit(mpath)
                self.assertLess(out_html.stat().st_size, 1_500_000)
                audit = cockpit_gate.audit_cockpit_html(out_html, allow_parent_links=True)
                self.assertEqual(audit["status"], "PASS", f"E2E cockpit audit failed for {sc['profile']}: {audit}")
                mfg_txt = (guide / "manufacturing.html").read_text(encoding="utf-8")
                if sc["expected_mode"] == "cots-modular":
                    self.assertIn('data-hardware-mode="cots-modular"', mfg_txt)
                    self.assertIn("模块接线、USB-C 烧录与上电自检", mfg_txt)
                else:
                    self.assertNotIn('data-hardware-mode="cots-modular"', mfg_txt)
                    self.assertIn("焊接、烧录与首次限流通电顺序", mfg_txt)


    def test_multi_body_sku_preflight_details_and_companion_envelope(self) -> None:
        """MULTI-PART-01: bom_preflight surfaces companion IDs, cable limits & includes companion bbox."""
        pf = bp.run_bom_preflight(
            model_ids=["xiao-esp32c6", "scs0009-servo", "respeaker-flex-circular4-xiao"],
            mode="cots-modular",
            index_path=self.index_path,
        )
        phys = next(c for c in pf["checks"] if c["code"] == "PREFLIGHT-PHYS-01")
        self.assertEqual(phys["level"], "warn")
        self.assertIn("scs0009-servo__jst-board", phys["msg"])
        self.assertIn("150mm", phys["msg"])
        self.assertIn("respeaker-flex-circular4-xiao", phys["msg"])
        self.assertIn("200mm", phys["msg"])
        details_by_id = {d["id"]: d for d in phys["multi_body_details"]}
        self.assertEqual(details_by_id["scs0009-servo"]["companion_parts"], ["scs0009-servo__jst-board"])
        self.assertEqual(details_by_id["scs0009-servo"]["max_harness_mm"], 150)
        self.assertEqual(details_by_id["respeaker-flex-circular4-xiao"]["max_harness_mm"], 200)

if __name__ == "__main__":
    unittest.main()
