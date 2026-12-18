# `tools/fab_render`｜Stage 1 单主干灰模优先渲染工具包（v0.12.0）

`tools/fab_render` 实现了 **Single-Backbone Massing-First（单主干灰模优先）** 概念渲染与优雅降级管线（详见 [`LSN-0032`](../../knowledge/lessons/LSN-0032-massing-first-guided-concept-rendering-and-clay-fallback.md)）。

## 核心设计原则

1. **几何主干完全统一、零分叉**：无论环境是否具备生图能力，Stage 1A 一律先用轻量参数化体块 CAD 生成 STL，Stage 1B 一律从选中灰模**确定性直出 1:1 平行正交三视图与 `constraints.yaml` 尺寸账本**，彻底消除 AI 正交图比例膨胀（`LSN-0030`）。
2. **启动期能力探测与优雅降级**：
   - 有生图能力（`GEMINI_API_KEY` / `OPENAI_API_KEY` / `FAB_IMAGE_API_KEY`+`FAB_IMAGE_API_BASE` / `FAL_KEY`，或宿主 IDE 原生参考图 I2I 工具）→ **Method D（`guided_i2i`）**：以 3/4 灰模 PNG 为结构锚点，仅赋予真实材质、灯光与桌面氛围。
   - 无生图能力 → **唯一兜底（`clay_fallback`）**：直接展示干净的 1:1 工业设计灰模图，**不阻塞流程**，并在驾驶舱 Section `01` 顶部给出非阻塞升级横幅；**严禁**退回伪离线 PBR 或在 Stage 1 手写 Blender/Cycles 场景脚本。

## 工具清单

| 脚本 | 职责 | 依赖 |
|---|---|---|
| `greybox_render.py` | 任意二进制/ASCII STL 装配体 → 3/4 工业灰模图 + 1:1 平行正交三视图 + 边界框/Z-band JSON 指标 | 纯 Python (`numpy`, `Pillow`)，零浏览器/Blender 依赖 |
| `concept_render.py` | 生图能力探测（`--check`）、灰模引导图生图（`guided_i2i`）、无 Key 自动降级（`clay_fallback`）、一键原地升级（`--upgrade-project`） | Python 标准库 (`urllib`) |

## 快速用法

```bash
# 1. 启动期检查生图能力（不阻塞，永远退出码 0）
python3 tools/fab_render/concept_render.py --check

# 2. 从体块 STL 导出 3/4 灰模图 + 1:1 平行正交三视图 + 尺寸指标
python3 tools/fab_render/greybox_render.py \
  --stl-dir projects/<slug>/design/massing/option-a \
  --out-clay projects/<slug>/design/assets/option-a-clay.png \
  --out-ortho projects/<slug>/design/concept-ortho-3view.png \
  --out-metrics projects/<slug>/design/massing/option-a-metrics.json

# 3. 以灰模为结构参考生成材质写实效果图（无 API Key 时自动降级为 clay_fallback）
python3 tools/fab_render/concept_render.py \
  --greybox projects/<slug>/design/assets/option-a-clay.png \
  --prompt "Matte warm-white frosted PLA diffuser, walnut wood base, soft 2700K desk glow, studio product photo" \
  --out projects/<slug>/design/assets/option-a-render.png

# 4. 后续配置 API Key 后，一键把已有项目的灰模原地升级为写实效果图并重编驾驶舱
export GEMINI_API_KEY="your-key"
python3 tools/fab_render/concept_render.py --upgrade-project projects/<slug>
```
