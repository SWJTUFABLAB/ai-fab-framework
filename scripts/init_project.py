#!/usr/bin/env python3
"""One-click project scaffold generator for ai-digital-fabrication (v0.11.0).

Creates a standardized Fab Academy + AI Digital Fabrication project directory
under `projects/<slug>/` with pre-populated PRD template, v0.11.0 constraints.yaml
(including Stage 1B `form_proportions`), Stage 0 `guide/cockpit-manifest.json`,
and standard subdirectories.

Usage:
    python3 scripts/init_project.py 02-auto-waterer --title "桌面自动浇花器"
    python3 scripts/init_project.py _smoke-test --title "Smoke Test" --dry-run
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECTS_DIR = ROOT / "projects"
PRD_TEMPLATE = ROOT / "templates" / "project-prd-template.md"
PITFALLS_TEMPLATE = ROOT / "templates" / "pitfalls.yaml"

SUBDIRS = [
    "design/exports",
    "electronics/pcb/gerbers",
    "schematic",
    "firmware/src",
    "generators",
    "genomes",
    "guide",
    "log",
    "reproduction",
    "releases",
]


def make_default_constraints(slug: str, title: str) -> str:
    today = date.today().isoformat()
    return f"""# Single Source of Truth — Mechanical, Form & PCB Constraints ({slug})
# Generated on {today} by scripts/init_project.py (v0.11.0)
# Always populate COTS dimensions from catalog/seeed-cots/*.yaml before coding!

project:
  slug: "{slug}"
  title: "{title}"
  version: "0.1.0"
  updated: "{today}"

# Stage 1B Form Proportion Budget (populate from `ortho_measure.py analyze design/concept-ortho-3view.png`)
form_proportions:
  source_ortho_sheet: "design/concept-ortho-3view.png"
  target_outer_diameter_mm: 80.0
  target_hd_ratio: 0.45
  hd_tolerance: 0.06
  bottom_taper_ratio: 0.90
  top_slope_deg: 0.0

board:
  name: "{slug.upper()}"
  revision: "REV 0.1"
  fab_target: "JLCPCB-2L-1.6mm-1oz"
  thickness_mm: 1.6
  copper_oz: 1.0
  gnd_plane_layer: "F.Cu+B.Cu"

dfm:
  edge_clearance_mm: 0.8
  courtyard_gap_mm: 0.8
  min_trace_width_mm: 0.20
  signal_trace_width_mm: 0.25
  power_3v3_width_mm: 0.50
  power_5v_width_mm: 1.20
  motor_trace_width_mm: 1.20
  min_via_drill_mm: 0.30
  min_via_pad_mm: 0.60
  chamfer_45_mm: 1.20

grounding:
  net: "GND"
  layers: ["F.Cu", "B.Cu"]
  clearance_mm: 0.30
  edge_clearance_mm: 0.50
  thermal_gap_mm: 0.35
  thermal_bridge_width_mm: 0.30
  remove_islands: true

fdm_tolerances:
  m3_clearance_hole_mm: 3.4
  m3_heatset_hole_mm: 4.0
  m2_clearance_hole_mm: 2.2
  sliding_fit_clearance_mm: 0.40
"""


def make_stage0_manifest(slug: str, title: str) -> dict:
    return {
        "title": title,
        "subtitle": "Stage 0 需求基线骨架（待补充产品定位与硬件栈）",
        "case_id": slug,
        "version": "v0.1",
        "stage": 0,
        "language": "zh-CN",
        "badges": [
            {"label": "Stage 0 需求对齐中", "tone": "warn"},
        ],
        "prd_summary": {
            "goal": "待补充：一句话产品目标与核心体验",
            "states": ["IDLE 待机", "ACTIVE 运行", "ALERT 提示"],
            "in_scope": ["待补充：本期核心交互与硬件功能"],
            "out_of_scope": ["待补充：本期排除的过度设计边界"],
        },
        "concept_options": [],
        "maker_summary": {
            "audience": "创客空间工作坊 / 桌面原型",
            "equipment": ["FDM 3D 打印机", "2 层 PCB 打样"],
            "power": "USB-C 5V",
            "serviceability": "免胶水可拆装配",
        },
        "parts": [],
        "hardware_items": [],
        "assembly_steps": [],
        "context_volumes": [],
        "pcb": {},
        "pins": [],
        "checklist": [
            {"gate": "G1", "item": "首件打印公差、外壳锁紧与安装孔穿销核验"},
            {"gate": "G2", "item": "KiCad 9 原理图 ERC 0 错 & 双面覆铜 PCB DRC 0 错"},
            {"gate": "G3", "item": "5V 限流通电与待机功耗/温升核验"},
            {"gate": "G4", "item": "全状态机交互触发与异常恢复测试"},
            {"gate": "G5", "item": "整机免胶水装配与连续烤机验收"},
        ],
        "downloads": [
            {"label": "一页纸 PRD", "href": "../prd.md", "kind": "doc"},
        ],
    }


def make_project_readme(slug: str, title: str) -> str:
    return f"""# {title}（`{slug}`）

本项目基于 `ai-digital-fabrication` 开源数字制造底座（v0.11.0）创建，遵循 Fab Academy 6 阶段渐进式活文档与真引擎硬门禁流程。

## 推进清单
- [ ] **Stage 0｜需求 PRD & 骨架驾驶舱**：完善 [prd.md](prd.md)，编译 Stage 0 `guide/index.html` 并人工签核
- [ ] **Stage 1｜外观比选 & 正交三视图标定**：在 `concept_options` 比选方案 → 用 `templates/ortho-3view-prompt-template.md` 生成正交三视图 → 用 `tools/fab_cad/ortho_measure.py analyze` 锁定 `form_proportions`
- [ ] **Stage 2｜实测尺寸与约束锁定**：核对 `catalog/seeed-cots/` 与 `catalog/models/manifest.json`（68 款标准件 3D 实模）并锁定 [electronics/pcb/constraints.yaml](electronics/pcb/constraints.yaml)
- [ ] **Stage 3｜分段机电软同源生成**：3A 参数化 3D（`tools/fab_cad/profiles.py` 2D 圆角旋转 + 真实 STL 剖面 SVG）→ 3B KiCad 原理图与 2 层 PCB（`tools/fab_pcb/`）→ 3C 同源 2D/3D 接线图（`tools/fab_wiring/render_wiring.py` + `wiring_3d.py`）、固件与 BOM
- [ ] **Stage 4｜真引擎硬门禁自检**：通过 `dfm_gate.py --render` + `ortho_measure.py compare`（Silhouette IoU ≥ 0.85）+ `kicad_gate.py` + `firmware_gate.py` + `visual_gate.py`
- [ ] **Stage 5｜交互驾驶舱与实物制造**：补齐 `context_volumes`（优先用 `shape: "cots_model"` 引入真实 3D 实模）与 `wiring_manifest`，重新编译 `guide/index.html` 与 6 目录制造 ZIP 并记录实物首件照片
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialize a new AI Digital Fabrication project scaffold.")
    parser.add_argument("slug", help="Lowercase kebab-case project folder name, e.g. 02-auto-waterer")
    parser.add_argument("--title", default="", help="Human-readable project title")
    parser.add_argument("--dry-run", action="store_true", help="Preview created files without writing to disk")
    args = parser.parse_args()

    slug = args.slug.strip().lower()
    if not re.match(r"^[a-z0-9][a-z0-9-]{1,48}$", slug):
        print(f"[ERROR] Invalid slug '{slug}'. Use lowercase kebab-case (e.g. 02-auto-waterer).", file=sys.stderr)
        return 1

    title = args.title.strip() or slug
    target = PROJECTS_DIR / slug
    if target.exists() and not args.dry_run:
        print(f"[ERROR] Project directory already exists: {target.relative_to(ROOT)}", file=sys.stderr)
        return 1

    if args.dry_run:
        print(f"[DRY-RUN] Would create project scaffold at {target.relative_to(ROOT)}/")
        for sd in SUBDIRS:
            print(f"  + {sd}/")
        print("  + prd.md (from templates/project-prd-template.md)")
        print("  + README.md")
        print("  + electronics/pcb/constraints.yaml (with form_proportions)")
        print("  + guide/cockpit-manifest.json (Stage 0 skeleton)")
        print("  + log/pitfalls.yaml (live engineering pitfalls ledger)")
        return 0

    for sd in SUBDIRS:
        (target / sd).mkdir(parents=True, exist_ok=True)

    if PRD_TEMPLATE.exists():
        prd_text = PRD_TEMPLATE.read_text(encoding="utf-8").replace(
            "`[例如：会害羞的桌面机械含羞草灯 / 桌面自动浇花器]`",
            f"`{title}`",
        )
        (target / "prd.md").write_text(prd_text, encoding="utf-8")
    else:
        shutil.copyfile(PRD_TEMPLATE, target / "prd.md")

    (target / "README.md").write_text(make_project_readme(slug, title), encoding="utf-8")
    (target / "electronics" / "pcb" / "constraints.yaml").write_text(
        make_default_constraints(slug, title), encoding="utf-8"
    )
    (target / "guide" / "cockpit-manifest.json").write_text(
        json.dumps(make_stage0_manifest(slug, title), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    if PITFALLS_TEMPLATE.exists():
        pit_txt = (
            PITFALLS_TEMPLATE.read_text(encoding="utf-8")
            .replace("__PROJECT_SLUG__", slug)
            .replace("__DATE__", date.today().isoformat())
        )
        (target / "log" / "pitfalls.yaml").write_text(pit_txt, encoding="utf-8")

    print(f"[INIT-PROJECT] Created standardized v0.11.0 project scaffold: {target.relative_to(ROOT)}/")
    print(f"  Next step (Stage 0): Complete {target.relative_to(ROOT)}/prd.md, then compile the Stage 0 cockpit:")
    print(f"  python3 tools/fab_cockpit/build_cockpit.py {target.relative_to(ROOT)}/guide/cockpit-manifest.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
