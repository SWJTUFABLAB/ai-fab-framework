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
- **真 75° 平行斜交双法向 Waffle + SpringFit**：两片斜肋（`rib_y1_cofifab` 与 `rib_y2_springfit`）在 3D 中真实旋转至平行 75°（双法向可垂直滑入无死锁），所有 6 处交叉槽均按 **CofiFab（SIGGRAPH 2016）** 精确公式 $s = \tau(|\cos\alpha|+1)/\sin\alpha$ 开槽（绘图槽宽 `3.7597 mm`），`rib_y2_springfit` 中槽叠加 HPI SpringFit 悬臂弹簧槽吸收板厚波动，且上下对槽深 `18 + 18 = 36 mm` 与斜肋高严格等齐、落座零干涉；
- **零补偿活页检修背板**：后侧 `hinge_door` 集成 20 条交替桥接活页切缝，自动写入 `data-hinge-zone="true" data-kerf-offset="0"`，紧贴底座后缘 `Y ∈ [49, 52]`，与两片斜肋保持 `1.40 mm` 净空；
- **Roadkill 子装配就近排料**：9 片板件按 `plinth` / `shade` / `door` 三个子装配同层聚合，全部压入 **1 张 A4（300 × 200 mm）**；
- **2D → 3D SSOT 水密装配与离线驾驶舱**：同一 2D 轮廓挤出 9 个零件 STL + 1 个总装 STL，编译零 CDN 离线交互驾驶舱（含 2D SVG ↔ 3D WebGL 双向高亮及底座电子仓内 X-Ray 上下文体）。

## 2. 资产与复现入口

- **纯 Python 生成与门禁脚本**：[`generate_wave_nightlight.py`](EXP-0107-laser-track-c-wave-nightlight/generate_wave_nightlight.py)
- **1×A4 分色切割图（300×200 mm）**：[`exports/exp0107-wave-nightlight-a4.svg`](EXP-0107-laser-track-c-wave-nightlight/exports/exp0107-wave-nightlight-a4.svg)
- **2D→3D 同源总装 STL**：[`exports/exp0107-wave-nightlight-assembly.stl`](EXP-0107-laser-track-c-wave-nightlight/exports/exp0107-wave-nightlight-assembly.stl)
- **门禁汇总 JSON**：[`exports/verification-summary.json`](EXP-0107-laser-track-c-wave-nightlight/exports/verification-summary.json)
- **离线交互驾驶舱（浏览器直接打开）**：[`guide/index.html`](EXP-0107-laser-track-c-wave-nightlight/guide/index.html)（含制造子页 [`guide/manufacturing.html`](EXP-0107-laser-track-c-wave-nightlight/guide/manufacturing.html)）

## 3. 自动化验证结果（E2 · v1.1 3D 装配复检通过）

运行 `python3 experiments/EXP-0107-laser-track-c-wave-nightlight/generate_wave_nightlight.py` 实测结果（与 [`verification-summary.json`](EXP-0107-laser-track-c-wave-nightlight/exports/verification-summary.json) 一致）：

| 门禁 / 指标 | 实测结果 | 结论 |
| --- | --- | --- |
| A4 排料张数与利用率 | `1 张`（300×200 mm），利用率 `49.85%` | PASS |
| Roadkill 子装配就近排料 | `plinth=True`, `shade=True`, `door=True` | PASS |
| CofiFab 75° 斜交绘图槽宽 | `3.759676 mm`（$\tau=3.0, \text{kerf}=0.15$） | PASS |
| Catmull-Rom 波浪肋板顶点数 | `47` 顶点（平滑无锯齿） | PASS |
| 3D 物理对槽与包络校验（6 处交叉） | 0 底座越界 / 0 背板穿模 / 槽深和 `18+18=36 mm` / 中心线误差 `< 0.02 mm` | PASS |
| `audit_waffle_assembly()` | `PASS`，质心稳定余量 `25.57 mm`，0 断联 / 0 死锁环 | PASS |
| `laser_gate.py`（SVG 审计） | `PASS`（`0 FAIL / 0 WARN`；内切 `28`、外框 `9`、雕刻 `9`、活页缝 `20`） | PASS |
| `stl_gate.py`（10 份 STL） | `PASS`（`0` 开放边，总装 `1932` 三角面） | PASS |
| `fab_cockpit` 离线编译 | 0 告警生成 `index.html` + `manufacturing.html` | PASS |

## 4. 本次端到端基准捕获并修复的缺陷（含目视复检）

1. **三法向滑入死锁环（由 `WAFFLE-CYCLE-01` 实时拦截）**：初版将底座 `plinth`（Z 法向）同时与两片横肋刚性互锁，构成跨 3 法向闭环；改为单定位键槽落座后清零。后续将两片斜肋统一为平行 75°（共 2 法向）同样满足无死锁滑入。
2. **`laser_gate.py` 漏计 `<text>` 绿色雕刻标签**：修复 `tools/fab_gates/laser_gate.py` 的 `_walk_svg` 与 `engrave` 计数并在单元测试中锁死回归。
3. **v1.0 → v1.1 目视 3D 视口复检揪出的 5 处装配穿模与渲染错位（以及门禁盲区）**：
   - 初版在 `laser_gate` / `stl_gate` / `audit_waffle_assembly` 全绿的情况下，浏览器 3D 视口目视暴露出 5 处物理错误：① 横肋宽 `72 mm` 前后伸出 `52 mm` 底座各 `10 mm`；② `rib_y1` 槽位坐标与 `rib_x1/2/3` 错位且 `rib_y2` 仅开 1 槽导致 `rib_x1/3` 硬穿实心板；③ 槽深和 `18+18=36 < 38 mm` 导致竖向顶死 `2 mm` 且未扣除 `extrude_panel_to_stl` 厚度偏移 `t/2`；④ `hinge_door` 被伸出横肋直接穿刺；⑤ `context_volumes` 误写 `pos_mm`/`size_mm`（`build_cockpit.py` 的 `ctxVolumeDims` 读取 `center`/`size`）导致电子件参考盒退化为原点角 `10×10×10` 悬空方块。
   - **根因**：`laser_gate` 只审 2D SVG、`stl_gate` 只审单件水密性、`audit_waffle_assembly` 只审用户手填的抽象拓扑图，**三者均未对挤出后的 3D 实体执行槽位中心线对齐与板件干涉校验**。v1.1 已改为单一参数基准自动推导全部 2D 槽位与 3D 变换矩阵，并在脚本内强制运行 3D 包络/对槽/净空校验门禁（Hard Gate 0）。
