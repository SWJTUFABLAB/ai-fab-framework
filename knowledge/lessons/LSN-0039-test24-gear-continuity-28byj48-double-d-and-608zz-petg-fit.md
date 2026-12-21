---
id: LSN-0039
title: "test24 补剂转盘盒盲测复盘：全周齿轮缺齿脱啮、28BYJ-48 双面扁轴孔、608ZZ PETG 压配与 BOM 紧固件交叉核对"
type: lesson
skills: [mech-design, dfm-gate, cots-clearance, cockpit-compile]
applies_to_domain: [motion-actuation, consumer-product, mechatronics]
applies_to_process: [fdm, pcb, firmware]
applies_to_material: [petg, pla]
applies_to_mcu: [xiao-esp32c3]
lifecycle: draft
evidence: E2
created: 2026-12-21
related: [LSN-0038, LSN-0037, LSN-0029]
---

# LSN-0039 · test24 补剂转盘盒盲测复盘：全周齿轮缺齿脱啮、28BYJ-48 双面扁轴孔、608ZZ PETG 压配与 BOM 紧固件交叉核对

## 1. 背景与实证来源（E2）

在对 `v0.16.0` 管线进行端到端盲测（`test24`：**DoseDial 6 · 桌面 6 格定时补剂转盘盒**，成品驾驶舱见 [`showcase/dosedial-6/index.html`](../../showcase/dosedial-6/index.html)）时，AI 一次性产出了完整的 **10 件 PETG 结构件 + 2 层 KiCad 载板 PCB（DRC 0 错误）+ XIAO ESP32-C3 固件 + 离线多页驾驶舱**，且 `fab_check` 8/8 门禁（含 15 项 COTS 实体间隙与 18 条 3D 走线碰撞检测）全绿。

但在开打前的人工 CAD 源码与 BOM 复核中，仍发现了 **4 项会直接导致实装打滑、脱啮或装配受阻的物理隐患**。本项目已全部修复并重出 STL（`check_pitfalls.py` 6/6 PASS、`fab_check --slice-estimate` 8 PASS / 0 FAIL），同时将核心防错规则沉淀回主仓库 `v0.17.0`。

## 2. 暴露的 4 类典型缺陷与根因

1. **全周 360° 啮合齿环人为删齿导致周期性脱啮/卡死**
   - **现象**：`rotor_drive.stl`（m=1.0、z=60 分度齿环）在 `build_cad.py` 中设置了 `skip = (44, 45)`，移除了 267° 与 273° 两个连续齿作为归零缺口。
   - **根因与后果**：主动小齿轮 `pinion_z20` 位于 180° 位置驱动转盘做 **360° 整圈 6 格分度**。当 2 个连续缺齿（约 3 个齿距、9.4 mm 空档，远超 m=1.0 渐开线齿轮 ~1.6 齿距的重合度）旋转经过 180° 啮合区时，小齿轮会瞬间失去啮合而空转或顶齿卡死。而归零开关 KW12 实际已由 `turntable_tray.stl` 裙边底部缺口触发，齿环外径（r=31.0 mm）与开关座（r=33.7 mm 起）完全不干涉，删齿纯属多余。
   - **修复**：恢复完整 60 齿（`skip = ()`），归零仅由转盘裙边缺口实现。

2. **28BYJ-48 步进电机输出轴孔画成单边大 D 孔而非双面扁轴（Double-D）**
   - **现象**：`pinion_z20.stl` 轴孔建模为 Ø5.25 mm 圆孔配单侧切边 `y <= 2.15 mm`。
   - **根因与后果**：实物 28BYJ-48 输出轴是 **Ø5.0 mm 双面扁轴（对边宽 3.0 mm，扁面在 `±1.50 mm`）**。`y = 2.15 mm` 离真实扁面差了 0.65 mm，轴孔本身几乎无法传力，只能硬靠一颗侧向 M3 顶丝死顶，长期分度极易打滑。
   - **修复**：改为标准双面扁孔（Ø5.25 mm + 对边宽 `3.25 mm`，即 `|y| <= 1.625 mm`，留 0.25 mm PETG 间隙）。

3. **608ZZ 轴承座 PETG 负间隙压配易胀裂轮毂**
   - **现象**：`turntable_tray.stl` 轮毂轴承孔设计为 `r = 10.9 mm`（Ø21.8 mm），对 Ø22.0 mm 的 608ZZ 轴承呈 0.20 mm 过盈，外圈轮毂壁厚仅 2.6 mm，PETG 直接压入易沿层间胀裂。
   - **修复**：扩至 `r = 11.08 mm`（Ø22.16 mm 紧滑配），同步将 `TRAY_HUB_R` 扩至 `13.6 mm` 维持 ≥2.52 mm 轮毂壁厚。

4. **紧固件孔径与 BOM 清单失配 / 漏项**
   - **现象**：`motor_clamp.stl` 过孔为 Ø2.7 mm、底座电机柱为 Ø2.1 mm 盲孔（适配 M2.5 自攻螺钉），但 `bom.csv` 写为 `M3×16 螺栓 + 螺母`；同时 BOM 漏列了 `pinion_z20`/`knob` 的 2 颗 M3 顶丝以及转盘↔齿环的 3 颗 M3×6 沉头自攻螺钉；PETG 耗材按 100% 实心体积估算为 `~500 g`，与 15% 填充实估（`~223 g`）偏差超 2 倍。
   - **修复**：`motor_clamp` 过孔规范至 Ø2.8 mm 并与 BOM 对齐为 `M2.5×10 自攻螺钉 ×2`，补齐顶丝与转盘连接螺钉，耗材统一以 `fab_check --slice-estimate` 输出为准。

## 3. 沉淀到主仓库的硬门禁与原语（v0.17.0）

- **`tools/fab_gates/mech_gate.py`（`MECH-GEAR-06`）**：对连续 360° 旋转啮合的齿轮副校验 `skipped_teeth` / `max_consecutive_skipped_teeth`——连续缺齿 `>= 2` 硬阻断（FAIL），缺 1 齿告警（WARN），强制使用裙边/轮毂独立归零缺口替代删齿。
- **`tools/fab_gates/mech_gate.py`（`MECH-COUPLE-01` 增强）**：凡 `28byj` / `double_d` 轴系声明为 `single_d` 或 `flat_count == 1` 时直接 FAIL，强制使用双面扁孔。
- **`tools/fab_cad/mech_primitives.py`**：新增 `stepper_28byj48_double_d_bore_spec()` 与 `bearing_608zz_seat_spec()` 参数化原语，避免在各项目 CAD 脚本里手拍轴孔与轴承座公差。
- **`tools/fab_cockpit/build_cockpit.py` & `subpages.py`**：打通 `fab_check --slice-estimate` → 驾驶舱 Section 06 与 `manufacturing.html` 工艺卡展示闭环，消除 BOM 按 100% 实心体积高估耗材的问题。
