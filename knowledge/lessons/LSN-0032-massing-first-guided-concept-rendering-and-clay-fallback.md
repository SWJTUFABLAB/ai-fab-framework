---
id: LSN-0032
type: lesson
title: "单主干灰模优先概念渲染（Method D）与无生图环境优雅降级（clay_fallback）架构"
created: 2026-12-17
updated: 2026-12-17
lifecycle: draft
evidence: E2
tags:
  - stage1-concept-rendering
  - massing-first
  - greybox-to-i2i
  - clay-fallback
  - blender-antipattern
  - ortho-3view
related:
  - ../../research/RES-0016-render-to-ortho-to-parametric-cad-pipeline.md
  - LSN-0027-progressive-living-cockpit-and-multi-concept-id-workflow.md
  - LSN-0030-feature-level-concept-fidelity-and-test7-benchmark.md
  - ../../tools/fab_render/greybox_render.py
  - ../../tools/fab_render/concept_render.py
---

# LSN-0032｜单主干灰模优先概念渲染（Method D）与无生图环境优雅降级（clay_fallback）架构

## 1. 背景与触发事件

在 `DS-test6`（`03-knob-lantern-pomodoro`）实测中，宿主 Agent 在无内置文生图工具的情况下，自发编写了 **Blender 5.2.2 LTS + Cycles CPU** 程序化 Python 场景脚本来生成 Stage 1A 概念效果图（1600×1200，48 samples，约 3–4 分钟/张，含后期 Pillow/NumPy bloom）。

随后，我们在已有四件流形封闭 STL 项目 `test15/09-ambient-presence-status-lamp`（Ø82×120 mm，`base` + `diffuser-column` + `baffle-ring` + `top-cover`）上进行了 **4 路线同源视觉与几何保真对照实验**：

| 方案 | 实现方式 | 耗时 | 几何保真度（实测关键特征） | 视觉观感 | 结论 |
|---|---|---|---|---|---|
| **A｜灰模直出** | 纯 Python NumPy+PIL 渲染 3/4 灰模 + 1:1 平行正交三视图 | `1.50 s` + `0.02 s` | **100% 精确**（保留 1 mm 径向台阶 Ø82→Ø80、2 mm 乳白薄顶盖、Ø14 mm 居中孔） | 干净的工业设计白模/灰模，无桌面氛围 | 最佳结构母体 + 无生图 API 时的唯一降级方案 |
| **B｜零 API Python 离线 PBR** | 纯 Python 程序化着色器 + 光晕 | `3.08 s` | 100% 精确 | 塑料感重、过曝，明显“程序员着色器味” | **淘汰**（观感不如诚实灰模） |
| **C｜纯文生图（原仓库默认）** | 仅文字描述生图 | `~12 s` | **漂移严重**：吞掉 1 mm 底座台阶，将 2 mm 乳白薄顶盖改画成 ~8 mm 黑色厚斜角盖 | 商业级摄影质感 | **废弃**（易产生几何幻觉，且迫使 Stage 1B 反推比例） |
| **D｜灰模引导图生图（`guided_i2i`）** | 方案 A 的 3/4 灰模 PNG 作为结构参考 → 图像模型仅上材质与氛围光 | `1.50 s` + `~12 s` | **100% 锁定**：1 mm 底座台阶、Z-band 比例、2 mm 乳白薄顶盖、Ø14 mm 内凹传感器孔全部精确保留 | 商业级摄影质感 | **v0.12.0 唯一推荐正轨** |
| **E｜手写 Blender Cycles 脚本** | Agent 手写 Blender 场景 + 材质 + CPU 光追 | `180–240 s/张` | 非制造 CAD（无公差/水密/STL 导出），与下游 `fab_cad` 割裂 | 中等偏硬，受限于脚本几何表达 | **Stage 1 明令禁止**（高耗时、强依赖本机 Blender、不可复用） |

## 2. 核心架构结论（v0.12.0 单主干 + 优雅降级）

为彻底消除多轨并行带来的不确定性，同时保证无生图 API 的轻量环境也能零阻塞跑完 6 阶段流程，确立以下铁律：

1. **单一确定性几何主干（Single Deterministic Backbone）**：
   - Stage 1A 一律先用轻量参数化体块 CAD 生成 STL，再用 `tools/fab_render/greybox_render.py`（纯 Python NumPy+PIL，零 Blender/浏览器依赖）在 ~1.5 秒内渲染出 3/4 工业灰模 PNG。
   - Stage 1B 一律由 `greybox_render.py --out-ortho` **直接从选定灰模导出 1:1 平行正交三视图与 JSON 尺寸账本**，彻底消灭 AI 正交图 TOP 视图膨胀（`+18.6%`，见 `LSN-0030`）与像素反推误差。
2. **启动期能力探测（Startup Capability Probe）**：
   - 首次运行 `scripts/doctor.py` 或 `tools/fab_render/concept_render.py --check` 自动检测生图能力（`GEMINI_API_KEY` / `OPENAI_API_KEY` / `FAB_IMAGE_API_KEY`+`FAB_IMAGE_API_BASE` / `FAL_KEY`，或宿主 IDE 原生参考图 I2I 工具）。
3. **两态清晰切换，拒绝模糊中间态**：
   - **有生图能力 → `guided_i2i`（Method D）**：把 3/4 灰模 PNG 作为严格结构锚点喂给 `concept_render.py`（或宿主 I2I 工具），仅赋予真实材质、灯光和桌面语境。
   - **无生图能力 → `clay_fallback`（唯一兜底）**：跳过所有文生图/图生图与伪 PBR，直接采用 1:1 工业设计灰模图继续流程；在 `cockpit-manifest.json` 写入 `concept_render.mode = "clay_fallback"`，驾驶舱 Section `01` 顶部展示非阻塞升级提示横幅，明确告知“制造精度不受影响”并给出原地升级命令 `python3 tools/fab_render/concept_render.py --upgrade-project projects/<slug>`。
4. **Stage 1 反模式禁令**：
   - 严禁在 Stage 1 手写 Blender/Cycles 渲染脚本充当概念图管线；
   - 严禁在无生图能力时退回纯文本伪 PBR 或把未验证的文生图直接当毫米级蓝图。

## 3. 已落地工具与文档变更（本地实证证据）

- [`tools/fab_render/greybox_render.py`](../../tools/fab_render/greybox_render.py)：纯 Python 3/4 工业灰模 + 1:1 平行正交三视图 + 边界框/Z-band JSON 导出器。
- [`tools/fab_render/concept_render.py`](../../tools/fab_render/concept_render.py)：生图能力探测、统一 I2I 渲染接口、无 Key 自动 `clay_fallback` 与 `--upgrade-project` 原地升级器。
- [`scripts/doctor.py`](../../scripts/doctor.py)：新增 `concept_image_gen` 检测项与 `fab_render` 门禁状态。
- [`tools/fab_cockpit/build_cockpit.py`](../../tools/fab_cockpit/build_cockpit.py)：Section `01` 新增 `concept_render` 模式徽章与 `clay_fallback` 非阻塞升级横幅（兼容浅色/暗房双主题）。
- 关联规范与调研：[RES-0016](../../research/RES-0016-render-to-ortho-to-parametric-cad-pipeline.md)、[LSN-0030](LSN-0030-feature-level-concept-fidelity-and-test7-benchmark.md)、[AGENTS.md](../../AGENTS.md)。
