#!/usr/bin/env python3
"""Inject a lightweight, zero-CDN Chinese/English (中文 | EN) UI toggle into Fab Cockpit HTML files."""
from __future__ import annotations

import sys
import json
from pathlib import Path

MARKER = "<!-- FAB_COCKPIT_I18N -->"


def _js_str(value: str) -> str:
    """Escape a Python string into a JS double-quoted literal."""
    return json.dumps(str(value), ensure_ascii=False)

SNIPPET = r"""<!-- FAB_COCKPIT_I18N -->
<style>
  #fabLangBar {
    position: fixed;
    top: 10px;
    right: 16px;
    z-index: 9999;
    height: 30px;
    display: inline-flex;
    align-items: center;
    background: var(--card, rgba(255, 255, 255, 0.94));
    border: 1px solid var(--border-strong, #D4D4D8);
    border-radius: 999px;
    box-shadow: var(--shadow-sm, 0 2px 8px rgba(24, 24, 27, 0.08));
    overflow: hidden;
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Segoe UI", sans-serif;
  }
  #fabLangBar button {
    border: 0;
    background: transparent;
    color: var(--ink, #18181B);
    height: 100%;
    padding: 0 11px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    line-height: 1;
    transition: background .15s, color .15s;
  }
  #fabLangBar button.active {
    background: var(--ink, #18181B);
    color: var(--card, #FFFFFF);
    font-weight: 700;
  }
  html[data-theme="dark"] #fabLangBar {
    background: var(--card, #131922);
    border-color: var(--border-strong, #364152);
  }
  html[data-theme="dark"] #fabLangBar button.active {
    background: var(--teal, #2DD4BF);
    color: #0B1117;
  }
  html[data-theme="dark"] #fabLangBar {
    background: rgba(22, 27, 34, 0.96);
    border-color: #484F58;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.4);
  }
  html[data-theme="dark"] #fabLangBar button {
    color: #E6EDF3;
  }
  html[data-theme="dark"] #fabLangBar button.active {
    background: #F59E0B;
    color: #111827;
  }
</style>
<div id="fabLangBar" role="group" aria-label="Language switch">
  <button type="button" id="fabLangZh" class="active">中文</button>
  <button type="button" id="fabLangEn">EN</button>
</div>
<script>
(function () {
  const EXACT = {
    "桌面/门牌两用低功耗毫米波墨水屏状态看板": "mmWave E-Paper Desk/Door Status Sign",
    "端侧 AI 视觉双轴桌面追踪云台": "Edge AI Dual-Axis Vision Tracking Gimbal",
    "桌面智能语音交互终端 · FA-VOICE-HUB": "Desktop AI Voice Hub · FA-VOICE-HUB",
    "互动语音智能垃圾桶 · doudou-bin": "Hybrid-Process Smart Sorting Bin · doudou-bin",
    "机械含羞草（Mechanical Mimosa）": "Mechanical Mimosa Desk Lamp",
    "机械含羞草 v0.9.12（双动力制造交付版）": "Mechanical Mimosa v0.9.12 (Dual-Drive Fabrication Edition)",
    "柴火创客空间 × SEEED STUDIO · 数字制造交互驾驶舱 (V0.4)": "CHAIHUO MAKERSPACE × SEEED STUDIO · DIGITAL FABRICATION COCKPIT (V0.4)",
    "柴火创客空间 × SEEED STUDIO · 数字制造交互驾驶舱 (V0.5)": "CHAIHUO MAKERSPACE × SEEED STUDIO · DIGITAL FABRICATION COCKPIT (V0.5)",
    "柴火创客空间 × SEEED STUDIO · 数字制造交互驾驶舱": "CHAIHUO MAKERSPACE × SEEED STUDIO · DIGITAL FABRICATION COCKPIT",
    "适用场景": "Use Case",
    "所需制造设备": "Lab Machines Required",
    "供电与安全预算": "Power & Safety Budget",
    "可维护性指标": "Serviceability",
    "等轴测": "Isometric",
    "正视": "Front",
    "侧视": "Side",
    "俯视": "Top",
    "零件矩阵：关": "Parts Matrix: Off",
    "零件矩阵：开": "Parts Matrix: On",
    "爆炸系数": "Explode",
    "特征棱线": "Crease Edges",
    "幽灵透视 (Ghost)": "Ghost / X-Ray",
    "参考壳/板卡": "Reference Shell",
    "重置视角": "Reset View",
    "居中聚焦": "Focus (F)",
    "仅看此件": "Isolate (I)",
    "退出独显": "Exit Isolate",
    "隐藏此件": "Hide (H)",
    "下载 STL": "Download STL",
    "显示全部": "Show All",
    "单击选中 · 双击或点 🎯 独显聚焦 · 👁 隐藏": "Click select · Double-click / 🎯 isolate · 👁 hide",
    "左键旋转 · 右键/Shift平移 · 滚轮缩放 · 点击/双击零件聚焦独显": "Orbit (Left) · Pan (Right/Shift) · Zoom (Scroll) · Click/Dbl-Click to Inspect",
    "分步细化装配引导（步内点选零件高亮，双击可独显聚焦）": "Step-by-Step Assembly Guide (click highlight, double-click isolate)",
    "点击上方步骤号或「下一步」开始逐层拆解装配；单击或双击任意零件即可近距离聚焦独显。": "Click a step or 'Next' to inspect layer by layer; click or double-click any part to zoom & isolate.",
    "← 上一步": "← Prev",
    "下一步 →": "Next →",
    "▶ 自动播放": "▶ Auto Play",
    "⏸ 暂停播放": "⏸ Pause",
    "整机视图": "Full View",
    "3D 打印与结构件": "3D-Printed & Structural Parts",
    "自制 PCB 板卡": "Custom PCBs",
    "外购电子与模组": "COTS Electronics & Modules",
    "标准五金紧固件": "Hardware & Fasteners",
    "标准五金与紧固件": "Hardware & Fasteners",
    "03 电子工程接线图与工程剖面 / 概念图": "03 Wiring Diagram, Cross-Section & Concept Views",
    "分步细化装配引导（步内点选零件高亮，不跳转整机）": "Step-by-Step Assembly Guide (click parts to highlight)",
    "左键旋转 · 滚轮缩放 · 支持零件矩阵平铺与分步装配引导": "Drag to orbit · Scroll to zoom · Parts Matrix & step-by-step assembly",
    "点击上方步骤号或「下一步」开始逐层拆解装配；也可点击右上角「零件矩阵」一键平铺清点全部零件。": "Click a step number or 'Next' to inspect assembly layer by layer, or toggle 'Parts Matrix' to lay out all parts.",
    "01 交互式 3D 装配视口（WebGL 硬件深度缓冲 · 真 STL 离线渲染）": "01 Interactive 3D Assembly Viewport (WebGL · Offline STL)",
    "02A KiCad 原生电路原理图（板内电气逻辑）": "02A Native KiCad 9 Schematic (On-Board Circuit Logic)",
    "02 KiCad 原生双面覆铜 PCB 蓝图（F.Cu / B.Cu）": "02 Native KiCad 9 2-Layer Copper-Pour PCB Blueprints (F.Cu / B.Cu)",
    "03 电子工程接线图与外观概念图": "03 Engineering Wiring Diagram & Concept Sketch",
    "04 引脚映射表与 1:1 物料清单（BOM）": "04 Pinout Table & 1:1 Bill of Materials (BOM)",
    "05 G1–G5 现场制造验收单与源文件下载": "05 G1–G5 Lab Verification Checklist & Source Downloads",
    "⚡ 重要待办与待拍板决策（Action Required）": "⚡ Pending Decisions & Open Actions",
    "阻塞待修": "Blocker",
    "待拍板": "Decision",
    "待实测": "Verify",
    "待采购": "Procure",
    "00 需求基线与边界（Stage 0 PRD）": "00 Requirements Baseline & Scope (Stage 0 PRD)",
    "外观与工业设计方案对比（Stage 1 Concept Options）": "Industrial Design Concept Options (Stage 1)",
    "外观与工业设计定型（概念方案 + 正交三视图）": "Industrial Design & Orthographic 3-View (Stage 1)",
    "Stage 1 外观方案对比与正交三视图标定，拍板后进入参数化 3D 建模": "Stage 1 concept comparison & orthographic 3-view calibration before parametric 3D CAD",
    "Stage 1B 正交三视图标定卡（FRONT | SIDE | TOP）": "Stage 1B Orthographic 3-View Reference Sheet (FRONT | SIDE | TOP)",
    "1:1 真实 STL 工程剖面图（壁厚 / 轴插入 / 接口穿孔核验）": "1:1 Real STL Cross-Section (Wall Thickness / Shaft Engagement / Port Clearance)",
    "3D 机械结构装配与 1:1 工程剖面（WebGL 硬件深度缓冲 · 真 STL）": "3D Mechanical Assembly & 1:1 Cross-Section (WebGL · Offline STL)",
    "电路原理图与双面覆铜 PCB 蓝图（KiCad 9 原生导出）": "KiCad 9 Schematic & 2-Layer Copper-Pour PCB Blueprints",
    "KiCad 原生电路原理图（板内电气逻辑 · kicad-cli sch export svg）": "Native KiCad 9 Schematic (On-Board Logic · kicad-cli sch export svg)",
    "电子工程标准接线图（板外线束与接插件）": "Engineering Wiring Diagram (Off-Board Harnesses & Connectors)",
    "板外线束、供电与接插件连接关系，与板内 KiCad 原理图独立分离": "Off-board harnesses, power rails & connectors, separated from on-board KiCad schematic",
    "点击卡片对比风格与制造权衡，拍板后进入参数化 3D 建模": "Click a card to compare form & fabrication trade-offs before parametric 3D CAD",
    "推荐方案": "Recommended",
    "已选定": "Selected",
    "S0 需求 PRD": "S0 PRD",
    "S1 外观与方案": "S1 Concept ID",
    "S2 实测与约束": "S2 Specs & Lock",
    "S3 机电软生成": "S3 CAD/PCB/FW",
    "S4 硬门禁体检": "S4 Hard Gates",
    "S5 交付就绪": "S5 Ready",
    "🌙 暗房": "🌙 Dark",
    "☀ 浅色": "☀ Light",
    "仅 F.Cu 顶层": "F.Cu Top Only",
    "仅 B.Cu 底层": "B.Cu Bottom Only",
    "F.Cu 顶层覆铜 + 丝印 + 板框": "F.Cu Top Copper + Silkscreen + Edge",
    "B.Cu 底层覆铜 + 板框": "B.Cu Bottom Copper + Edge",
    "顶层（F.Cu + 丝印）": "Top Layer (F.Cu + Silkscreen)",
    "底层（B.Cu 覆铜）": "Bottom Layer (B.Cu Copper Pour)",
    "双面并排": "Side-by-Side",
    "电子工程接线图": "Engineering Wiring Diagram",
    "外观概念图": "Concept Sketch",
    "引脚映射表": "Pinout Mapping",
    "1:1 物料清单（BOM）": "1:1 Bill of Materials (BOM)",
    "源文件下载": "Manufacturing File Downloads",
    "G1–G5 现场制造与验收进度（自动保存在浏览器）": "G1–G5 Lab Fabrication & Verification Checklist (Auto-Saved)",
    "标准 EE 电源树与 5 路防呆线束图 5 路防呆接插件 · 轮辐 4 大开放扇区": "Standard EE Power Tree & 5-Channel Keyed Harness Diagram",
    "v0.9.12 双路线电路原理图、2 层双面覆铜布线图与丝印检视器 KiCad 9.0.6 0错误 · 双面覆铜 · Gerber ZIP": "v0.9.12 Dual-Route Schematics, 2L Copper-Pour PCB & Silkscreen Inspector",
    "v0.9.12 实物制造与操作手册（点击即弹窗阅读，零 .md 源码）": "v0.9.12 Fabrication & Operation Manuals (Formatted In-Page Reader)",
    "v0.9.12 制造交付包（一键下载分类 ZIP + 6 大标准目录）": "v0.9.12 Fabrication Packages (One-Click ZIP + 6 Standard Folders)",
    "Live 3D 工程视图卡片 单源真相 · 取代过期 2D 矢量插图": "Live 3D Engineering View Cards (Single Source of Truth)",
    "← 返回驾驶舱主页": "← Back to Cockpit Home",
    "制造计划与工艺卡": "Manufacturing Plan",
    "制造计划与工艺卡（Manufacturing Plan）": "Manufacturing Plan & Fabrication Playbook",
    "查看完整制造计划 →": "Open Manufacturing Plan →",
    "打开完整制造计划 →": "Open Manufacturing Plan →",
    "📋 打开完整制造计划与工艺卡 →": "📋 Open Manufacturing Plan & Playbook →",
    "打开固件烧录指引 →": "Open Firmware & Flashing Guide →",
    "独立工程子页：": "Companion Pages:",
    "G1–G5 现场制造验收单与分类交付清单": "G1–G5 Lab Verification Checklist & Categorized Delivery Matrix",
    "全部制造与工程文件（按用途分组 · 相对路径本地交付）": "All Fabrication & Engineering Files (Grouped by Role · Local Relative Delivery)",
    "文件与相对路径": "File & Relative Path",
    "用途与去向": "Role & Destination",
    "大小": "Size",
    "操作": "Action",
    "下载": "Download",
    "打开阅读 →": "Read Page →",
    "下载 Gerber": "Download Gerber",
    "01 · 3D 打印件 STL": "01 · 3D-Printable STLs",
    "02 · PCB 制板包（Gerber）": "02 · PCB Fabrication Packages (Gerber)",
    "03 · 电子工程源文件与蓝图": "03 · Electronics Sources & Blueprints",
    "04 · 固件源码与烧录指引": "04 · Firmware & Flashing Guide",
    "05 · BOM 与 3D 装配参考模型（⚠️ 勿直接打印）": "05 · BOM & 3D Assembly Reference Models (⚠️ Do Not Print)",
    "06 · 工程文档、制造计划与避坑账本": "06 · Engineering Docs, Manufacturing Plan & Pitfalls Ledger",
    "分批启动路线图": "Phased Fabrication Roadmap",
    "✅ 批次 A｜现在即可启动": "✅ Batch A | Ready to Start Now",
    "⏳ 批次 B｜需等实物核验 / 采购后定稿": "⏳ Batch B | Gated Pending Verification / Procurement",
    "✅ 现在即可启动": "✅ Ready to Start Now",
    "⏳ 需核验/采买后再定稿": "⏳ Gated Pending Verification",
    "3D 打印工艺卡（仅含可打印件 · 已隔离 PCB 参考模型）": "3D Printing Job Sheet (Printable STLs Only · PCB Ref Models Isolated)",
    "PCB 制板下单参数卡": "PCB Ordering Specification",
    "采购与备料清单（1:1 BOM）": "Procurement & 1:1 BOM",
    "焊接、烧录与首次限流通电顺序": "Soldering, Flashing & Current-Limited Bring-up",
    "总装顺序与 G1–G5 现场验收闭环": "Assembly Sequence & G1–G5 Lab Acceptance"
  };

  const REPLACE_RULES = [
    [/^外观与工业设计定型（概念方案 \+ 正交三视图）$/, "Industrial Design & Orthographic 3-View (Stage 1)"],
    [/^3D 机械结构装配与 1:1 工程剖面（WebGL 硬件深度缓冲 · 真 STL）$/, "3D Mechanical Assembly & 1:1 Cross-Section (WebGL · Offline STL)"],
    [/^电路原理图与双面覆铜 PCB 蓝图（KiCad 9 原生导出）$/, "KiCad 9 Schematic & 2-Layer Copper-Pour PCB Blueprints"],
    [/^电子工程标准接线图（板外线束与接插件）$/, "Engineering Wiring Diagram (Off-Board Harnesses & Connectors)"],
    [/^交互式 3D 装配视口（WebGL 硬件深度缓冲 · 真 STL 离线渲染）$/, "Interactive 3D Assembly Viewport (WebGL · Offline STL)"],
    [/^KiCad 原生电路原理图（板内电气逻辑）$/, "Native KiCad 9 Schematic (On-Board Circuit Logic)"],
    [/^KiCad 原生双面覆铜 PCB 蓝图（F\.Cu \/ B\.Cu）$/, "Native KiCad 9 2-Layer Copper-Pour PCB Blueprints (F.Cu / B.Cu)"],
    [/^电子工程接线图与外观概念图$/, "Engineering Wiring Diagram & Concept Sketch"],
    [/^电子工程接线图与工程剖面 \/ 概念图$/, "Wiring Diagram, Cross-Section & Concept Views"],
    [/^引脚映射表与 1:1 物料清单（BOM）$/, "Pinout Table & 1:1 Bill of Materials (BOM)"],
    [/^G1–G5 现场制造验收单与源文件下载$/, "G1–G5 Lab Verification Checklist & Source Downloads"],
    [/^整机装配总览（共\s*(\d+)\s*步）$/, "Full Assembly Overview ($1 Steps)"],
    [/^第\s*(\d+)\s*步$/, "Step $1"],
    [/^全部板卡\s*\((\d+)\)$/, "All Boards ($1)"],
    [/^(\d+)\s*项待处理$/, "$1 open"],
    [/^(\d+)\s*项$/, "$1 items"],
    [/^整机装配\s*·\s*(\d+)\s*件\s*STL/, "Full Assembly · $1 STLs"],
    [/包络\s*/, "Envelope "],
    [/^零件矩阵：关$/, "Parts Matrix: Off"],
    [/^零件矩阵：开$/, "Parts Matrix: On"]
  ];

  const savedOrig = new WeakMap();
  let currentLang = "zh";

  function translateString(s) {
    const t = s.trim();
    if (!t) return null;
    if (Object.prototype.hasOwnProperty.call(EXACT, t)) {
      return s.replace(t, EXACT[t]);
    }
    let out = t;
    let changed = false;
    for (const [re, rep] of REPLACE_RULES) {
      if (re.test(out)) {
        out = out.replace(re, rep);
        changed = true;
      }
    }
    return changed ? s.replace(t, out) : null;
  }

  function walkTextNodes(root, fn) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        const p = node.parentElement;
        if (!p) return NodeFilter.FILTER_REJECT;
        const tag = p.tagName;
        if (tag === "SCRIPT" || tag === "STYLE" || tag === "SVG" || p.closest("#fabLangBar")) {
          return NodeFilter.FILTER_REJECT;
        }
        return node.nodeValue && node.nodeValue.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
      }
    });
    let n;
    while ((n = walker.nextNode())) fn(n);
  }

  // Project title (hero <h1> and <title>) localized from the optional manifest `title_en`.
  const titleZh = document.querySelector("h1[data-en-title]");
  const titleTag = document.querySelector("title[data-en-title]");
  if (titleZh) titleZh.setAttribute("data-zh-title", titleZh.textContent);
  if (titleTag) titleTag.setAttribute("data-zh-title", titleTag.getAttribute("data-zh-title") || titleTag.textContent.split(" · ")[0]);

  function applyLang(lang) {
    currentLang = lang;
    const isEn = lang === "en";
    document.documentElement.lang = isEn ? "en" : "zh-CN";
    walkTextNodes(document.body, (node) => {
      if (!savedOrig.has(node)) savedOrig.set(node, node.nodeValue);
      const orig = savedOrig.get(node);
      if (isEn) {
        const tr = translateString(orig);
        if (tr !== null) node.nodeValue = tr;
      } else {
        node.nodeValue = orig;
      }
    });
    if (titleZh) {
      const enT = titleZh.getAttribute("data-en-title");
      if (enT) titleZh.textContent = isEn ? enT : titleZh.getAttribute("data-zh-title");
    }
    if (titleTag) {
      const enT = titleTag.getAttribute("data-en-title");
      if (enT) titleTag.textContent = (isEn ? enT : titleTag.getAttribute("data-zh-title")) + " · 柴火×Seeed 制造驾驶舱";
    }
    document.getElementById("fabLangZh").classList.toggle("active", !isEn);
    document.getElementById("fabLangEn").classList.toggle("active", isEn);
    try { localStorage.setItem("fab_lang", lang); } catch (e) {}
  }

  document.getElementById("fabLangZh").addEventListener("click", () => applyLang("zh"));
  document.getElementById("fabLangEn").addEventListener("click", () => applyLang("en"));

  // Re-translate dynamic button text (e.g., Parts Matrix toggle / Step transitions) when in EN mode
  const btnMatrix = document.getElementById("btnMatrix");
  if (btnMatrix) {
    btnMatrix.addEventListener("click", () => {
      if (currentLang === "en") {
        setTimeout(() => {
          const tr = translateString(btnMatrix.textContent || "");
          if (tr) btnMatrix.textContent = tr;
        }, 0);
      }
    });
  }

  const params = new URLSearchParams(window.location.search);
  const q = params.get("lang");
  let saved = null;
  try { saved = localStorage.getItem("fab_lang"); } catch (e) {}
  if (q === "en" || (!q && saved === "en")) {
    applyLang("en");
  }
})();
</script>
"""


def inject_html(html: str, title_en: str = "") -> str:
    """Idempotently inject the bilingual toggle before </body>.

    ``title_en`` optionally registers the English project title so the hero
    ``<h1>`` and ``<title>`` follow the language switch (falls back to the
    Chinese title when empty).
    """
    if MARKER in html:
        start = html.index(MARKER)
        end_tag = "</script>\n"
        end_idx = html.find(end_tag, start)
        if end_idx != -1:
            html = html[:start] + html[end_idx + len(end_tag):]
    snippet = SNIPPET
    if title_en:
        # Hand the English title to the h1 carried by the built page.
        snippet = snippet.replace(
            'const titleZh = document.querySelector("h1[data-en-title]");',
            f'const titleZh = document.querySelector("h1[data-en-title]");\n  if (titleZh) titleZh.setAttribute("data-en-title", {_js_str(title_en)});',
        )
    idx = html.rfind("</body>")
    if idx == -1:
        return html + "\n" + snippet
    return html[:idx] + snippet + "\n" + html[idx:]


def inject_file(path: Path) -> bool:
    text = path.read_text(encoding="utf-8")
    updated = inject_html(text)
    if updated != text:
        path.write_text(updated, encoding="utf-8")
        return True
    return False


if __name__ == "__main__":
    targets = [Path(arg) for arg in sys.argv[1:]]
    if not targets:
        print("Usage: python3 tools/fab_cockpit/cockpit_i18n.py <file1.html> [file2.html ...]")
        sys.exit(1)
    for t in targets:
        changed = inject_file(t)
        print(f"[{'UPDATED' if changed else 'UNCHANGED'}] {t}")
