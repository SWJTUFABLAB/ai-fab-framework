---
id: EXP-0106
title: "柴火 CO₂ 激光机一页纸结构标定卡（切缝、倒角压配、柔性卡扣与活页折弯）"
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
  - ../knowledge/domains/laser-enclosure/rules.md
---

# EXP-0106｜柴火 CO₂ 激光机一页纸结构标定卡（切缝、倒角压配、柔性卡扣与活页折弯）

## 1. 实验目标与假设

承接 [RES-0021](../research/RES-0021-maker-laser-structures-and-fabacademy.md) 对 14 个 Fab Lab（含柴火 2026 SMDX 80–100W CO₂ 机台数据）的系统调研，制作一张 **`150 × 120 mm`** 的紧凑型一页纸激光标定卡（1:1 mm SVG），用于单遍切割快速完成以下 5 项物理标定，将 `knowledge/domains/laser-enclosure/` 的核心经验从 `E1` 推进到柴火本土 `E3`：

1. **累计切缝条（10×10 mm × 10 条，11 刀共边去重）**：实测总宽 $L$，计算 $\text{kerf} = (100 - L) / 10$；
2. **4×4 功率/速度微矩阵**：验证国产 Ruida/SmartCarve `Min Power = 0.6 × Max Power` 下单遍切透且拐角无过烧的甜蜜点；
3. **13 档 45° 倒角压配测试梳**：围绕实测板厚 $t$ 覆盖 $t - 0.45$ 至 $t + 0.15\text{ mm}$（步进 `0.05 mm`，自动雕刻槽宽读数）；
4. **悬臂卡扣 + 双爪柔性试片**：实测 `deflection = 0.5 mm / R = 1 mm` 悬臂卡扣与 `0.45t / 0.55t` 双爪在本地板材上的抗裂上限；
5. **三档活页折弯条（1.0 / 1.5 / 2.0 mm 筋宽）**：验证顺木纹下的最小不断筋宽与安全折弯半径。

## 2. 生成脚本与资产

- **纯 Python 生成器**：[`generate_calibration_card.py`](EXP-0106-chaihuo-laser-calibration-card/generate_calibration_card.py)（支持 `--thickness <实测板厚>` 一键重生成）
- **默认 3.0 mm 输出 SVG**：[`exports/chaihuo-laser-calibration-card-3mm.svg`](EXP-0106-chaihuo-laser-calibration-card/exports/chaihuo-laser-calibration-card-3mm.svg)
- **分色与切割顺序**：`#00FF00` 绿色雕刻层（第 1 步）→ `#0000FF` 蓝色内切与槽口层（第 2 步）→ `#FF0000` 红色外框层（第 3 步）。

## 3. 上机实切与 E3 升级验收步骤（待柴火实切回写）

1. **卡尺测板**：取 3 mm 椴木板（及可选 3 mm 浇铸亚克力 / 3 mm 奥松板），在板面 3–5 点实测平均厚度 $t_{\text{actual}}$，若偏差 `>0.10 mm`，运行 `python3 experiments/EXP-0106-chaihuo-laser-calibration-card/generate_calibration_card.py --thickness <t_actual>` 重生成 SVG。
2. **防翘与对焦**：木板压平固定（避开喷头路径），走斜坡测焦或标准对焦尺；亚克力撕去 PE 膜并架空防蜂窝床反光；木纹方向与活页切缝平行。
3. **单遍切割**：按 绿（雕）→ 蓝（内切）→ 红（外切）顺序单遍切完，确认 `Min Power` 设为 `Max Power` 的 `50%–60%`。
4. **回写实测数据**：将实测 $t_{\text{actual}}$、$\text{kerf}$、最佳压配槽宽、悬臂/柔性是否断裂、三档活页最小折弯半径回写本报告与 `catalog/tolerances.yaml`，并将本实验晋级为 `E3`（`status: passed`）。
