---
id: EXP-0107
title: "轨道 C（原型锁定参数化 CAD）单张 A4 波浪活页夜灯端到端门禁验证"
type: experiment
date: 2026-12-20
owner: leonfeng
skills:
  - FA-03
  - AI-04
evidence_before: E1
evidence_after: E2
status: passed
related:
  - ../research/RES-0023-render-to-3d-to-laser-slicer-landscape.md
  - ../knowledge/lessons/LSN-0036-laser-render-to-3d-slicer-and-three-track-routing.md
  - ../tools/fab_cad/laser_primitives.py
  - ../tools/fab_gates/laser_gate.py
---

# EXP-0107｜轨道 C（原型锁定参数化 CAD）单张 A4 波浪活页夜灯端到端门禁验证

## 1. 实验目标与验证范围

承接 [RES-0023](../research/RES-0023-render-to-3d-to-laser-slicer-landscape.md) 与 [LSN-0036](../knowledge/lessons/LSN-0036-laser-render-to-3d-slicer-and-three-track-routing.md) 落地的 **Step A1 & Step A2** 能力，在不依赖外部 `lamina` CLI（本机 `fablab-full` 环境探测确认 `laser_slicer` 为 `FALLBACK_ONLY`）的纯 Python 标准库环境下，对**轨道 C（原型锁定参数化 CAD）**进行完整端到端闭环基准验证：

- **底座与灯罩解耦**：3 层 `90 × 52 mm` 叠层电子底座（`plinth_bottom` / `plinth_mid` / `plinth_top`）承接 XIAO ESP32C3 与 WS2812B 灯条，彻底隔离电子开孔与 Waffle 穿槽；
- **有机平滑波浪肋板**：3 片纵向波浪肋板（`rib_x1/2/3`）顶部采用向心 Catmull-Rom 样条（`sample_catmull_rom_spline`，47 顶点平滑轮廓，杜绝低顶点锯齿）；
- **精确斜交槽与柔顺卡槽**：`rib_x1/2/3` 与 `rib_y1_cofifab` 采用 **CofiFab（SIGGRAPH 2016）** 精确公式 $s = \tau(|\cos\alpha|+1)/\sin\alpha$（75° 斜交，3.0 mm 板厚 / 0.15 mm 切缝下绘图槽宽 `3.7597 mm`，避免简化投影 `t/sin(α)` 导致的板角顶死）；`rib_y2_springfit` 采用 HPI SpringFit 悬臂弹簧槽吸收板厚波动；
- **零补偿活页检修门**：后侧 `hinge_door` 集成 20 条交替桥接活页切缝，自动写入 `data-hinge-zone="true" data-kerf-offset="0"`；
- **Roadkill 子装配就近排料**：9 片板件按 `plinth` / `shade` / `door` 三个子装配同层聚合，全部压入 **1 张 A4（300 × 200 mm）**；
- **2D → 3D SSOT 水密装配与离线驾驶舱**：同一 2D 轮廓挤出 9 个零件 STL + 1 个总装 STL，编译零 CDN 离线交互驾驶舱（含 2D SVG ↔ 3D WebGL 双向高亮及内部电子件 X-Ray 上下文体）。

## 2. 资产与复现入口

- **纯 Python 生成与门禁脚本**：[`generate_wave_nightlight.py`](EXP-0107-laser-track-c-wave-nightlight/generate_wave_nightlight.py)
- **1×A4 分色切割图（300×200 mm）**：[`exports/exp0107-wave-nightlight-a4.svg`](EXP-0107-laser-track-c-wave-nightlight/exports/exp0107-wave-nightlight-a4.svg)
- **2D→3D 同源总装 STL**：[`exports/exp0107-wave-nightlight-assembly.stl`](EXP-0107-laser-track-c-wave-nightlight/exports/exp0107-wave-nightlight-assembly.stl)
- **门禁汇总 JSON**：[`exports/verification-summary.json`](EXP-0107-laser-track-c-wave-nightlight/exports/verification-summary.json)
- **离线交互驾驶舱（浏览器直接打开）**：[`guide/index.html`](EXP-0107-laser-track-c-wave-nightlight/guide/index.html)（含制造子页 [`guide/manufacturing.html`](EXP-0107-laser-track-c-wave-nightlight/guide/manufacturing.html)）

## 3. 自动化验证结果（E2）

运行 `python3 experiments/EXP-0107-laser-track-c-wave-nightlight/generate_wave_nightlight.py` 实测结果（与 [`verification-summary.json`](EXP-0107-laser-track-c-wave-nightlight/exports/verification-summary.json) 一致）：

| 门禁 / 指标 | 实测结果 | 结论 |
| --- | --- | --- |
| A4 排料张数与利用率 | `1 张`（300×200 mm），利用率 `53.79%` | PASS |
| Roadkill 子装配就近排料 | `plinth=True`, `shade=True`, `door=True` | PASS |
| CofiFab 75° 斜交绘图槽宽 | `3.759676 mm`（$\tau=3.0, \text{kerf}=0.15$） | PASS |
| Catmull-Rom 波浪肋板顶点数 | `47` 顶点（平滑无锯齿） | PASS |
| `audit_waffle_assembly()` | `PASS`，质心稳定余量 `26.0 mm`，0 断联 / 0 死锁环 | PASS |
| `laser_gate.py`（SVG 审计） | `PASS`（`0 FAIL / 0 WARN`；内切 `28`、外框 `9`、雕刻 `9`、活页缝 `20`） | PASS |
| `stl_gate.py`（10 份 STL） | `PASS`（`0` 开放边，总装 `1884` 三角面） | PASS |
| `fab_cockpit` 离线编译 | 0 告警生成 `index.html` + `manufacturing.html` | PASS |

## 4. 本次端到端基准捕获并修复的 2 个真实缺陷

1. **三法向滑入死锁环（由 `WAFFLE-CYCLE-01` 实时拦截）**：初版将底座 `plinth`（Z 法向）同时与两片 X 法向横肋（`rib_y1_cofifab`、`rib_y2_springfit`）刚性互锁，与 Y 法向纵肋构成 6 条跨 3 法向闭环导致滑入装配死锁；改为单定位键槽落座（`plinth ↔ rib_y1_cofifab`，其余支撑面自由贴合）后一次清零。
2. **`laser_gate.py` 漏计 `<text>` 绿色雕刻标签**：初版调用 `export_panels_to_svg(..., auto_label=True)` 已写入 9 个 `#00FF00` `<text>` 编号标签，但 `laser_gate.py` 仅遍历几何图形标签而忽略 `<text>`，导致误报 `LASER-LABEL-01` 告警；已同步修复 `tools/fab_gates/laser_gate.py` 的 `_walk_svg` 与 `engrave` 计数并在单元测试中锁死回归。
