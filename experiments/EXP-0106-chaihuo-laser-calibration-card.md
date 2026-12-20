---
id: EXP-0106
title: "柴火激光机一页纸结构标定卡（X/Y 双向切缝、倒角压配、SpringFit、防呆指接与零补偿活页）"
type: experiment
date: 2026-12-19
owner: leonfeng
skills:
  - FA-03
  - AI-04
evidence_before: E1
evidence_after: E1
status: planned
related:
  - ../research/RES-0021-maker-laser-structures-and-fabacademy.md
  - ../research/RES-0022-laser-design-craft-and-xtool-ecosystem.md
  - ../knowledge/domains/laser-enclosure/rules.md
  - ../knowledge/domains/laser-enclosure/material-process-schema.yaml
---

# EXP-0106｜柴火激光机一页纸结构标定卡（X/Y 双向切缝、倒角压配、SpringFit、防呆指接与零补偿活页）

## 1. 实验目标与假设

承接 [RES-0021](../research/RES-0021-maker-laser-structures-and-fabacademy.md) 与 [RES-0022](../research/RES-0022-laser-design-craft-and-xtool-ecosystem.md)，将一页纸标定卡升级为 **`170 × 145 mm`** 1:1 mm 分色 SVG（已通过 `tools/fab_gates/laser_gate.py` 0 失败 / 0 警告审计），同时覆盖 **CO₂（10600 nm）** 与 **蓝光二极管（450 nm 矩形光斑）** 的单遍物理标定，用于将 `knowledge/domains/laser-enclosure/material-process-schema.yaml` 中的柴火工艺档案推进至本土实测 `E3`：

1. **1A. X 向累计切缝条（10×10 mm × 10 条，共边单刀零补偿）**：实测总宽 $L_x$，计算 $\text{kerf}_x = (100 - L_x) / 10$；
2. **1B. Y 向累计切缝条（5×6 mm × 5 条，共边单刀零补偿）**：实测总高 $L_y$，计算 $\text{kerf}_y = (30 - L_y) / 5$，专用于检测蓝光二极管矩形光斑或 X/Y 轴光路偏差；
3. **2. 4×4 功率/速度微矩阵**：验证 Ruida/SmartCarve `Min Power = 50%–60% × Max Power` 下单遍切透且拐角无过烧的甜蜜点；
4. **3. 13 档 45° 倒角压配测试梳**：围绕实测板厚 $t$ 覆盖 $t - 0.45$ 至 $t + 0.15\text{ mm}$（步进 `0.05 mm`，自动雕刻槽宽读数）；
5. **4A. SpringFit 柔顺卡槽试片**：由 `tools/fab_cad/laser_primitives.py` 的 `springfit_slot_panel_spec` 直接生成，验证 `R = 1.0 mm` 根部圆角与 `b = 2.2 mm` 悬臂梁在板厚波动下的免胶自锁；
6. **4B. FoolProof 非对称防呆指接试片**：由 `finger_joint_panel_spec(..., foolproof=True)` 生成（`+2.0 mm` 端肩偏置），实测 180° 装反物理自锁；
7. **5. 三档活页折弯条（1.0 / 1.5 / 2.0 mm 筋宽）**：所有切缝均包裹在 `data-hinge-zone="true" data-kerf-offset="0"` 分组内，验证顺木纹最小不断筋宽与安全折弯半径。

## 2. 生成脚本、校准模块与资产

- **纯 Python 生成与回写脚本**：[`generate_calibration_card.py`](EXP-0106-chaihuo-laser-calibration-card/generate_calibration_card.py)（支持 `--thickness` 重生成 SVG 与 `--record-measurement` 一键输出 `material-process-schema.yaml` 条目及多 CAM 工艺卡）
- **通用校准与工艺卡库**：[`tools/fab_cad/laser_calibration.py`](../tools/fab_cad/laser_calibration.py)（支持 `strip10` 与 LightBurn `vernier_de40` 双向切缝计算、`mm/min ↔ mm/s` 与 `DPI ↔ LPCM` 单位换算）
- **默认 3.0 mm 输出 SVG**：[`exports/chaihuo-laser-calibration-card-3mm.svg`](EXP-0106-chaihuo-laser-calibration-card/exports/chaihuo-laser-calibration-card-3mm.svg)
- **分色与切割顺序**：`#00FF00` 绿色雕刻层（第 1 步）→ `#0000FF` 蓝色内切/槽口/零补偿缝层（第 2 步）→ `#FF0000` 红色外框层（第 3 步）。

## 3. 多 CAM 上机 SOP（Ruida SmartCarve / LightBurn / xTool Studio）

1. **卡尺测板**：在板材 3–5 处测厚取均值 $t_{\text{actual}}$；若与 `3.0 mm` 偏差 `>0.10 mm`，先运行：
   ```bash
   python3 experiments/EXP-0106-chaihuo-laser-calibration-card/generate_calibration_card.py --thickness <t_actual>
   ```
2. **防翘、对焦与木纹方向**：木板压平固定（避开喷头路径）；活页区切缝与外层木纹**平行**；亚克力仅允许在 CO₂ 机台切割，撕去 PE 膜并架空防反光（严禁蓝光二极管切透明亚克力）。
3. **CAM 双重 Kerf 防呆**：
   - **Ruida SmartCarve / RDWorks**：速度单位 `mm/s`，设置 `Min Power = 50%–60% × Max Power` 防拐角过烧；关闭割缝补偿（`0.0 mm`）。
   - **LightBurn**：CO₂ 用 `mm/s`、二极管用 `mm/min`（`mm/s × 60`）；Kerf Offset 保持 `0.0 mm`（尤其是 `data-kerf-offset="0"` 的切缝条与活页图层）。
   - **xTool Studio / XCS**：确认线密单位为 `lines/cm`（`100 LPCM = 254 DPI`）；SVG 已预补偿部件与零补偿狭缝层均设为 `Kerf = 0.0 mm`。
4. **一键生成 E3 Make Profile 并回写知识库**：
   实切后用卡尺测出 10 条 X 累计长度 $L_x$（标称 `100 mm`）、5 条 Y 累计长度 $L_y$（标称 `30 mm`）及 3–5 点实测板厚，运行：
   ```bash
   python3 experiments/EXP-0106-chaihuo-laser-calibration-card/generate_calibration_card.py \
     --record-measurement \
     --measured-x 98.9 --measured-y 29.45 \
     --thickness-samples 2.95,2.97,2.96 \
     --machine "Chaihuo SMDX 80-100W CO2" \
     --laser-source co2_10600nm \
     --cam "SmartCarve 4.3 / RDWorks" \
     --power-max 80 --power-min 50 --speed-mm-s 30 \
     --profile-id MP-CHAIHUO-SMDX-BASSWOOD-3MM-002
   ```
   将输出的 `make_profiles:` YAML 块追加至 `knowledge/domains/laser-enclosure/material-process-schema.yaml`，并同步更新本实验状态为 `evidence_after: E3`、`status: passed`。
