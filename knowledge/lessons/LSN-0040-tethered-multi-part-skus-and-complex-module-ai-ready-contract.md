---
id: LSN-0040
title: "单 SKU 多刚体套件（MULTI-PART-01）全链路契约、元数据 Schema 静默漂移与复杂圆盘叠层模组 AI-Ready 建模规范"
type: lesson
skills: [cots-catalog, bom-preflight, wiring-3d, cots-clearance]
applies_to_domain: [mechatronics, consumer-product, iot-hardware, robotics]
applies_to_process: [fdm, pcb, assembly]
applies_to_material: [pla, petg]
applies_to_mcu: [xiao-esp32c6, xiao-esp32s3, xiao-esp32c3]
lifecycle: validated_pattern
evidence: E2
created: 2026-12-26
related: [LSN-0018, LSN-0019, LSN-0038, LSN-0039]
---

# LSN-0040 · 单 SKU 多刚体套件（MULTI-PART-01）全链路契约、元数据 Schema 静默漂移与复杂圆盘叠层模组 AI-Ready 建模规范

## 1. 背景与实证来源（E2）

在扩充 Seeed AI-Ready COTS 3D 资产库至 278 张 YAML / 211 个 GLB 期间，两类高复杂度外购硬件暴露了传统「1 SKU = 1 刚体 + 6 正交轴端口」假设的结构性盲区：

1. **单 SKU 多刚体软连接套件**：典型如 **SKU `100067882`（Feetech SCS0009 串行总线舵机，见 [`scs0009-servo.yaml`](../../catalog/seeed-cots/scs0009-servo.yaml) 与 [`scs0009-servo.meta.json`](../../catalog/models/seeed/scs0009-servo/scs0009-servo.meta.json)）**，包装内包含 **1 个舵机本体 + 1 块独立 JST 串行总线转接 PCB + 150 mm 原装 3-pin 线束**；同属此类的全仓 6 款资产还包括 `grove-speaker-plus`（功放板 + 独立音箱）、`grove-125khz-rfid`（主板 + 分体线圈）、`grove-gps-air530`（主板 + 有源陶瓷天线）、`respeaker-flex-circular4-xiao` 与 `respeaker-flex-linear4-xiao`（核心板 + 20 cm FPC 麦克风阵列）。
2. **复杂圆盘 / 双面高密叠层模组**：典型如 **SKU `104030087`（Seeed Studio Round Display for XIAO）**，正面为 1.28" 圆形触控屏，背面密集堆叠 XIAO 双排母座、CR927 RTC 纽扣电池座、3×M2 铜柱、侧向 TF 卡槽、JST 1.25 电池座，以及沿圆周非正交径向伸出的拨动开关 `SW1`。

## 2. 暴露的 3 类系统级缺陷与根因

### 2.1 单 SKU 多刚体「采购唯一 vs. 几何分体」失衡
- **常见错误**：要么把两块分体刚体塞进同一个 `.glb`（导致外壳无法分别给舵机与转接板安排独立腔体与螺柱），要么拆成两条独立采购卡（导致 BOM 数量翻倍），要么只放主件忘了伴生板（实装时转接板/线圈/天线无处安放，或间距超出原装线长）。
- **正确契约（`MULTI-PART-01`）**：
  - **采购唯一**：1 个 SKU 对应 **1 张 YAML 采购卡**（`assembly_type: tethered_multi_part`）和 **1 条 BOM 行**，不重复计价。
  - **几何分体**：N 个由柔性线缆连接的独立刚体对应 **N 个 `.glb` + `.meta.json`**，伴生件统一双下划线命名 `<primary>__<role>`（如 `scs0009-servo__jst-board`），角色严格限定为 `assembly_role: "primary_part"` 与 `"companion_part"`，并建立 `companion_parts` ↔ `parent_id` 双向引用。
  - **显式工程豁免**：当项目确实不需要原装伴生件时（例如多舵机项目改用多路总线舵机驱动板直驱 SCS0009，不再使用随附的单路 JST 转接板），严禁静默不摆，必须在 `context_volumes` 显式声明 `omit_companions: [...]` + 非空 `omit_reason`，供门禁与审阅留痕。

### 2.2 多批次资产入库的「Schema 静默漂移」反模式
- **现象**：审计全仓 6 款 `tethered_multi_part` 资产发现 4 类静默漂移：
  - `grove-125khz-rfid`、`grove-gps-air530` 的 `assembly_role` 误写为 `"standalone"`；
  - `grove-speaker-plus` 与伴生音箱沿用旧名 `"main_part"` / `"sub_part"`；
  - 3 款模块的 `internal_harnesses` 使用旧键 `from_port` / `to_part` / `length_mm`，且线圈与 GPS 天线伴生件缺少端口定义；
  - `scripts/build_capability_index.py` 错检 `assembly_type == "multi_body"`，导致两款 `respeaker-flex-*` 被标为 `multi_body: False`。
- **根因**：`validate_catalog.py` 此前仅校验 YAML 顶层字段而未校验 `.meta.json` 关系图谱；下游 `wiring_3d.py` 遇到非标准键直接 `continue` 静默丢弃，导致内部线束和 `HARNESS-REACH-01` 长期静默失效，且没有任何报错。
- **工程铁律**：凡跨工具链消费的元数据契约，必须在入库校验器（`validate_catalog.py`）中做**双向引用闭环 + 端口存在性 + 规范字段名**硬拦截，绝不把校验责任推给下游静默容错。

### 2.3 复杂圆盘/双面叠层模组的非正交端口与微型拔插走廊
- **非正交端口轴向**：圆盘边缘斜向器件（如 Round Display 的 `SW1` 拨动开关）无法用 `±X/±Y/±Z` 准确表达，`ports[].axis` 必须同时支持 3D 单位方向向量 `[dx, dy, dz]`。
- **微型接口独立走廊**：TF 卡槽（`tf_slot`，12.0×2.5×15.0 mm 退卡与指尖走廊）与 `jst_1p25` 电池座（5.5×4.5×10.0 mm）需与 USB-C（14.0×8.2×18.0 mm）及 Grove（9.5×6.0×16.0 mm）区分建模，避免圆壳弧壁挡住退卡或插头。
- **双面特征分离**：高密双面模组必须同时标注正面 `active_face`（显示/触控有效窗口）与背面堆叠器件/铜柱净空，不能仅以单一外包络盒参与紧配设计。

## 3. 沉淀到主仓库的硬门禁与工具链闭环（`2c20813`）

- **`scripts/validate_catalog.py`（`MULTI-PART-01` 元数据级校验）**：强校验 `primary_part` / `companion_part` 角色、`__` 命名与 `parent_id` ↔ `companion_parts` 双向闭环、`sub_parts` GLB 存在性、以及 `internal_harnesses` 端点端口存在性与 `max_length_mm > 0`。
- **`scripts/build_capability_index.py` & `tools/fab_gates/bom_preflight.py`**：修复 `multi_body` 识别，向 `capability_index.json` 导出 `companion_parts`（含 `bbox_zup_mm`）与 `internal_harnesses`；Stage 0 包络估算纳入伴生刚体面积，`PREFLIGHT-PHYS-01` 显式列出伴生件 ID 与原装线长上限。
- **`tools/fab_wiring/wiring_3d.py`**：兼容标准与存量 `internal_harnesses` 字段，确保所有伴生线束自动编译并接受 `HARNESS-REACH-01` 线长校验，同时尊重 `omit_companions` 豁免。
- **`tools/fab_gates/cots_clearance_gate.py`**：
  - **`COTS-COMPANION-01`**：放置 `tethered_multi_part` 主件时强制校验全部伴生刚体已摆位，或具备 `omit_companions` + 非空 `omit_reason` 显式豁免；
  - **`COTS-HARNESS-01`**：校验主件与伴生件端口世界坐标直线距离 `≤ max_length_mm`，物理不可达直接 FAIL；
  - 支持 3D 方向向量 `axis: [dx, dy, dz]` 以及 `tf_slot` / `jst_1p25` 拔插走廊。
- **规范与回归测试**：同步写入 [`AGENTS.md`](../../AGENTS.md) Stage 4 门禁红线，并在 [`test_cots_clearance_gate.py`](../../tools/fab_gates/test_cots_clearance_gate.py)、[`test_bom_preflight.py`](../../tools/fab_gates/test_bom_preflight.py)、[`test_wiring_3d.py`](../../tools/fab_wiring/test_wiring_3d.py) 补齐端到端回归测试。
