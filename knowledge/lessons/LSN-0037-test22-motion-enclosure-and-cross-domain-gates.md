---
id: LSN-0037
title: "test22 运动机构盲测复盘：堵转证据校验、打印姿态解耦、多孔激光挤出与机电软统一门禁"
type: lesson
skills: [mech-design, dfm-gate, firmware-engineering, laser-cutting, enclosure-design]
applies_to_domain: [motion-actuation, consumer-product, laser-cutting, mechatronics]
applies_to_process: [fdm, laser-cut, firmware]
applies_to_material: [pla, petg, basswood, acrylic]
applies_to_mcu: [xiao-esp32c3, esp32, rp2040]
lifecycle: draft
evidence: E2
created: 2026-12-20
related: [LSN-0036, LSN-0029, LSN-0025]
---

# LSN-0037 · test22 运动机构盲测复盘：堵转证据校验、打印姿态解耦、多孔激光挤出与机电软统一门禁

## 1. 背景与实证来源（E2）

在对 `v0.14.0`（引入 `mech_primitives`、`mech_gate`、`laser_primitives` 与驾驶舱运动学滑块）进行首次零干预盲测（`test22`：全自动微距对焦导轨与激光外框）时，虽然主链路成功跑通并产出完整驾驶舱，但深度审计暴露出 **4 类系统性工程缺陷**。这些缺陷随后在 `v0.15.0` 通过原语库与硬门禁联动升级完成修复：

1. **假合规的堵转保护声明**：`mech-spec.json` 声明 `stall_protection: "current_sense"` 通过了旧版 `mech_gate`，但 BOM 与电路中根本没有 INA219/ACS712 电流采样模块或采样电阻，属于“纸面安全”。
2. **装配态与打印态耦合导致的悬垂误报**：`dfm_gate.py` 直接以装配坐标系的 `-Z` 作为打印底面扫描悬垂，导致“装配时立放、实际打印时平躺”的零件出现大量假阳性悬垂告警。
3. **多孔激光板件 3D 挤出三角化破面**：当激光板件内部含多个切孔（如导轨安装孔 + 走线孔 + 窗口）时，朴素多边形耳切挤出易出现桥接跨越或内外轮廓绕向冲突，生成非流形预览 STL。
4. **结构原语缺口与跨门禁割裂**：缺少参数化直线滑轨/丝杠导轨原语（`linear_guides`）与标准外壳快拆原语（`enclosure_primitives`），且固件里的舵机角度限位与 `mech-spec.json` 缺乏自动交叉核验，门禁分散在 18 个独立脚本中不易一键验收。

## 2. 根因分析与对应机制修复（`v0.15.0`）

| 缺陷类别 | 根因 | 已落地的代码与门禁防线 |
|---|---|---|
| **堵转保护无硬件背书** | `mech_gate` 仅检查字段字符串非空，未核对硬件证据 | [`mech_gate.py`](../../tools/fab_gates/mech_gate.py) 升级 `MECH-STALL-01`，当声明 `current_sense` / `limit_switch` 时强制校验 `stall_evidence` 或对应 COTS/BOM 器件；[`cots_glb_builder.py`](../../tools/fab_wiring/cots_glb_builder.py) 补齐 `ina219-current-sensor`、`limit-switch-kw12`、`driver-drv8833`、`buck-mp1584` 3D 精模 |
| **打印姿态悬垂误报** | 未区分“装配坐标系”与“切片打印坐标系” | [`dfm_gate.py`](../../tools/fab_gates/dfm_gate.py) 新增 `--print-orientations`（支持 `rx`/`ry`/`rz` 旋转与 `auto_flat`），按真实打印姿态核算悬垂与底面接触面积 |
| **多孔激光板件 3D 破面** | 单孔简化三角化无法处理多孔洞桥接 | [`laser_primitives.py`](../../tools/fab_cad/laser_primitives.py) 升级多孔洞桥接耳切算法（按最右顶点排序逐孔桥接至外轮廓），保证流形封闭 3D 预览 |
| **原语缺口与门禁割裂** | 直线导轨与外壳快拆依赖手写低阶网格；固件与机械规格未联动 | 新增 [`enclosure_primitives.py`](../../tools/fab_cad/enclosure_primitives.py)（卡扣分体壳、电池仓、面板开孔）与 [`mech_primitives.py`](../../tools/fab_cad/mech_primitives.py) 直线滑轨原语（详见 [RES-0024](../../research/RES-0024-maker-transmission-primitives-and-kinematics.md)）；[`firmware_gate.py`](../../tools/fab_gates/firmware_gate.py) 新增 `FW-MECH-01/02` 与 `FW-PIN-01` 跨文件硬门禁；新增 [`fab_check.py`](../../tools/fab_gates/fab_check.py) 一键自动发现 18 项门禁并支持 `--record-e3` 卡尺实测回写；[`build_cockpit.py`](../../tools/fab_cockpit/build_cockpit.py) 在 Section 06 自动渲染门禁报告与 E3 卡尺实测表 |

## 3. 可复用工程准则（Agent 执行必守）

1. **安全机制必须有“物理证据”**：凡在 `mech-spec.json` 声明 `current_sense`、`limit_switch` 或软件限位，必须在 BOM、接线清单与固件源码中三处闭环，禁止仅写 JSON 字段敷衍门禁。
2. **打印 DFM 一律显式声明打印姿态**：对立式支架、翻盖、L 型件，务必在 `dfm_gate.py` 传入 `--print-orientations` 映射，避免用装配态误判打印可行性。
3. **跨专业交付前必跑 `fab_check.py`**：交付驾驶舱前先执行 `python3 tools/fab_gates/fab_check.py <workspace> --json-out fab-check-report.json`，再编译 `build_cockpit.py`，让门禁结果与 `E2_calc`/`E3_measured` 证据等级直接进入离线驾驶舱 Section 06。
4. **E2 永不冒充 E3**：未录入 `design/caliper-e3.json` 卡尺实测前，所有门禁通过仅代表 `E2_calc`（软件与物理公式计算通过）；打印首件实测后使用 `fab_check.py --record-e3` 回写偏差，方可升级为 `E3_measured`。
