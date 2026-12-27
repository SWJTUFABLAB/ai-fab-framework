---
id: LSN-0041
title: "大体积实心件抽壳告警（DFM-SOLID-01）、PCB 禁沉头与 BOM 紧固件一致（COTS-FASTENER-01）及承重止口/起子可达性铁律"
type: lesson
skills: [fdm-dfm, cots-mount, dfma-assembly, bom-parity]
applies_to_domain: [mechatronics, consumer-product, iot-hardware, maker-props]
applies_to_process: [fdm, assembly]
applies_to_material: [pla, petg]
applies_to_mcu: [xiao-esp32c6, xiao-esp32s3, xiao-esp32c3]
lifecycle: validated_pattern
evidence: E2
created: 2026-12-27
related: [LSN-0006, LSN-0014, LSN-0015, LSN-0039, LSN-0040]
---

# LSN-0041 · 大体积实心件抽壳告警（DFM-SOLID-01）、PCB 禁沉头与 BOM 紧固件一致（COTS-FASTENER-01）及承重止口/起子可达性铁律

## 1. 背景与实证来源（E2）

在真实手持硬件项目 `09-minecraft-light-sword`（XIAO ESP32-C6 + Grove Shield + MMA7660 + RGB LED Stick，v0.6 → v0.8 / R3–R7）的多轮人工审图与实物备料复核中，全部 10 项确定性门禁均报 `PASS / 0 WARN`，但进入真机装机评估时仍连续暴露 4 类典型的 **DFA（面向装配设计）与结构经济性盲区**：

1. **实心方砖骗过 DFM**：握柄 `grip.stl`（`32 × 22 × 64 mm`）被建成了纯实心方块（仅挖 4 个 Ø1.85 孔），理论体积 `45.63 cm³`（`56.6 g`，占整剑近 1/5）。因为实心块 0 悬挑、0 薄壁，`dfm_gate` 反而最容易放行。
2. **28 mm 矮腔盲拧与偏心螺钉**：护手内腔净高仅 `28 mm`，护手↔握柄（`M2×12`）与护手↔剑身（`M2×8`）共 4 颗螺钉全部要求在矮腔内上下盲拧，常规螺丝刀无法伸入，被迫外购 25 mm 超短批头 + 迷你棘轮；且握柄两颗螺钉挤在 `y = 8.8 mm` 边缘，受力严重偏心。
3. **长杠杆接缝纯平面抗剪 + 沉台薄壁过薄**：长达 `176 mm` 的剑身与护手之间为纯平面贴合、无定位止口；为避让 Grove Shield 挖出 `0.78 mm` 沉台后，螺钉承压壁厚仅剩 `1.22 mm`（刚好踩在非承重壁 `1.2 mm` 告警线下沿），挥砍弯矩易导致拉裂或松动。
4. **紧固件头型跨文件打架**：`cots-mount-spec.json` 写 MMA7660 用 `M2×8 盘头`，但 `cockpit-manifest.json`（`hardware_items` / `pending_actions`）和 `bom.csv` 将其并入 `M2×8 沉头`，PCB 裸孔误用 90° 沉头螺钉会撑裂孔口与焊盘。

## 2. 沉淀的 4 条工程铁律

### 2.1 `DFM-SOLID-01`：禁止用大体积实心方块规避悬挑
- 凡单件三边均 `≥ 18 mm`、体积 `≥ 25 cm³` 且实心填充率（`volume / bbox_volume`）`> 70%` 的打印件，除明确需要配重的零件（`allow_solid_parts`）外，均必须抽壳为 `2.0–2.4 mm` 均匀壁厚（配合 45° 自支撑封顶，0 支撑）。
- 抽壳后的空腔不仅减重 40–55%、显著缩短打印时间，还天然可作为**长杆螺丝刀通道**或**内部走线/配重腔**。

### 2.2 `COTS-FASTENER-01`：PCB 裸孔禁沉头 + 跨文件紧固件口径唯一
- COTS PCB 安装孔一律使用**盘头（pan-head）/ 带垫平头**螺钉，严禁使用 90° 沉头（countersunk）螺钉；沉头仅用于带 90° 沉头锥的 3D 打印外壳盖板。
- `design/cots-mount-spec.json` 声明的紧固件规格与头型，必须与 `bom.csv` 及 `guide/cockpit-manifest.json` 的 `hardware_items` 一致，禁止多份清单各说各话。

### 2.3 起子可达性优先（告别窄腔盲拧）
- 凡螺钉拧入侧净空 `< 45 mm`（常规螺丝刀难以直入），设计阶段应优先重构拧入方向（如利用空心握柄底口直拧、或从外侧/后盖开口直拧），而不是默认要求用户另购超短批头 + 迷你棘轮。

### 2.4 承重/长杠杆拼接件「止口抗剪 + 螺钉拉紧」原则
- 任何手持、摆动或长杠杆打印件的拼接面，禁止「纯平面贴合 + 仅靠 M2 螺钉抗剪」，必须增加 `≥ 3 mm` 高的矩形/山墙定位止口或榫卯承受弯矩与剪切力。
- 承重螺钉沉台底部剩余壁厚须 `≥ 2.0 mm`（可通过局部凸台嵌入对侧沉槽补厚），不得套用非承重壳壁 `1.2 mm` 下限。
- 非对外接口（USB-C/SD 卡/开关）的内部线束若穿出壳体外包络（如外露背线），须在 Stage 3 评审中显式标出由人工确认，不得静默放行。

## 3. 落地到主仓库的自动化门禁

- **[`tools/fab_gates/dfm_gate.py`](../../tools/fab_gates/dfm_gate.py)（`DFM-SOLID-01`）**：计算每件 `solid_fill_ratio`，对 `min_dim >= 18 mm`、`volume >= 25 cm³` 且 `solid_fill_ratio > 0.70` 的非豁免实心大块输出 `SOLID_BLOCK_WASTE [WARN]`，并在 [`test_dfm_gate.py`](../../tools/fab_gates/test_dfm_gate.py) 补齐回归测试。
- **[`tools/fab_gates/cots_mount_gate.py`](../../tools/fab_gates/cots_mount_gate.py) & [`tools/fab_gates/fab_check.py`](../../tools/fab_gates/fab_check.py)（`COTS-FASTENER-01`）**：
  - 拦截 COTS PCB 安装件声明沉头螺钉（`FAIL`）；
  - 传入 `bom.csv` 与 `cockpit-manifest.json`，自动告警紧固件规格漏写或盘头/沉头跨文件不一致（`WARN`），并在 [`test_cots_mount_gate.py`](../../tools/fab_gates/test_cots_mount_gate.py) 补齐回归测试。
