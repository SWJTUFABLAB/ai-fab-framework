---
id: LSN-0038
title: "test23 自动翻盖番茄钟盲测复盘：舵机传力耦合、双向脱扣卡扣、固件行程对齐与占位体实体穿模门禁"
type: lesson
skills: [mech-design, dfm-gate, firmware-engineering, enclosure-design, cots-clearance]
applies_to_domain: [motion-actuation, consumer-product, mechatronics]
applies_to_process: [fdm, firmware]
applies_to_material: [petg, pla]
applies_to_mcu: [xiao-esp32c3, esp32]
lifecycle: draft
evidence: E2
created: 2026-12-20
related: [LSN-0037, LSN-0029, LSN-0018]
---

# LSN-0038 · test23 自动翻盖番茄钟盲测复盘：舵机传力耦合、双向脱扣卡扣、固件行程对齐与占位体实体穿模门禁

## 1. 背景与实证来源（E2）

在对 `v0.15.0` 管线进行独立盲测（`test23`：`FOCUS FLIP-90` 自动翻盖番茄钟，成品驾驶舱见 [`showcase/focus-flip-90/index.html`](../../showcase/focus-flip-90/index.html)）时，AI 虽在首轮跑通了全部旧门禁，但经人工机械/固件深审与次轮驾驶舱 3D 剖面肉眼复核，暴露出 **两轮共 7 项高危“假合规”工程缺陷**——表面参数与扫掠干涉全绿，实装后却必然打滑、死锁或穿模。随后团队在 `v0.15.1` 将全部发现沉淀为原语与自动化门禁，并在 `test23` 复跑中完成闭环验证（最终 `fab_check` **8/8 项门禁全绿、0 报错、0 警告**，`E2_calc`）。

### 第一轮盲测暴露的 5 类传力、脱扣与固件缺陷

1. **舵机轴向错配 + 主动轮圆孔空转**：MG90S 舵机座按立装（输出轴朝 `+Z`）建模，却要驱动绕 `X` 轴旋转的 24T 主动齿轮；且 24T 主动轮仅开 `Ø4.4 mm` 光面圆孔、未做舵盘沉槽或花键锁止，舵机转动无法向齿轮传递扭矩。
2. **从动轮与翻盖双圆孔空转 + 0.5 mm 悬臂薄耳**：36T 从动轮与 `upper_cover` 铰链耳均在 M3 轴上钻 `Ø3.4 mm` 间隙圆孔，彼此无防转耦合，且单侧铰链耳最薄处仅 `0.5 mm`，FDM PETG 打印后既不传力又易断。
3. **电动翻盖遇 90° 平底卡扣死锁**：悬臂卡扣采用传统 `90°` 不可逆平底倒钩，靠人手按压可解扣，但 MG90S 在 `0°→90°` 自动开盖时会被卡扣顶死并堵转。
4. **固件编译/逻辑/行程三连错**：源码误写 `ESP32Servo` 类名（库实际类名为 `Servo`）；将 `digitalRead() == LOW` 提前取反后又送入低有效 `ButtonTracker` 导致按键逻辑双重取反；舵机行程写为 `5°..135°`（角行程 `130° × 24/36 = 86.7° < 90°`），翻盖无法开足直角。
5. **前置开关与灯珠盲孔无过线通道**：外壳前壁仅切出 `1–2 mm` 深的开关/LED 沉槽，背后为实心壁，焊脚与导线无法引回主舱。

### 第二轮复跑视觉审计暴露的 2 类“占位体穿模掩盖真缺陷”问题

6. **方杆占位体穿模掩盖紧固件 BOM 失配**：BOM 仅配 1 根 `M3×25` 螺钉，却在 `cockpit-manifest.json` 中用 `134 × 3 × 3 mm` 长方体参考体横跨 `134 mm` 双侧铰链——视觉上像“方轴穿圆孔”，实际不仅单颗 `M3×25` 根本够不到两端，全长通轴还会直接贯穿实心后壁（`X = -54.5..+54.5`）。
7. **舵机输出轴占位体穿透主动轮实体法兰**：MG90S 输出轴占位圆柱延伸至 `X = 58.2..65.0`，直接穿入 24T 主动轮 `X = 60.4` 舵盘沉槽底板后的实心轮体，而旧版 `cots_clearance_gate` 仅检查 `.glb` 模型，放过了所有 primitive `box`/`cylinder` 参考体。

## 2. 根因分析与已落地的门禁/原语防线（`v0.15.1`）

| 缺陷类别 | 根因 | 已落地的代码与门禁防线 |
|---|---|---|
| **舵机轴向错配与主动轮空转** | 缺少卧装舵机座原语与标准舵盘沉槽原语；门禁未校验主驱耦合特征 | [`mech_primitives.py`](../../tools/fab_cad/mech_primitives.py) 升级 `servo_mount_pocket_spec(..., orientation="horizontal_x"\|"horizontal_y"\|"vertical_z")` 与 `servo_horn_pocket_spec("mg90s", horn_style="single_arm")`；[`mech_gate.py`](../../tools/fab_gates/mech_gate.py) 新增 `MECH-COUPLE-01` 强制校验驱动端传力锁止特征 |
| **从动件双圆孔空转与薄耳断裂** | 未强制从动轮与摆臂间的正锁紧（方台/D 轴/销钉）与铰链耳壁厚 | [`mech_gate.py`](../../tools/fab_gates/mech_gate.py) 新增 `MECH-COUPLE-02`（校验从动耦合特征与 FDM 配合间隙，如 `4.8 mm` 方台配 `5.15 mm` 方槽，单边 `0.175 mm`），`test23` 同步改为双侧 `≥ 3.2 mm` 封闭圆孔铰链耳 |
| **电动翻盖卡扣死锁** | 原语默认生成 `90°` 不可逆倒钩，未区分“手动快拆”与“电机自脱扣” | [`enclosure_primitives.py`](../../tools/fab_cad/enclosure_primitives.py) 为 `snap_fit_clip_spec` 新增 `bidirectional_release=True` 与 `release_bevel_deg=45.0` 双向脱扣凸轮倒角；[`mech_gate.py`](../../tools/fab_gates/mech_gate.py) 新增 `MECH-SNAP-01` 拦截电动机构配单向死扣 |
| **舵机行程不足与固件静默逻辑错** | 齿轮减速比未与固件角度区间联动；无轻量 C++ 静态规则扫描常见坑 | [`mech_gate.py`](../../tools/fab_gates/mech_gate.py) 新增 `MECH-COUPLE-03` 核算 `舵机行程 × 传动比 ≥ 目标转角`（修复为 `5°..140°` → `135° × 2/3 = 90°`）；[`firmware_gate.py`](../../tools/fab_gates/firmware_gate.py) 新增 `FW-LIB-01`（`ESP32Servo` 类名误用）、`FW-BTN-01`（`INPUT_PULLUP` 双重取反）、`FW-MECH-03`（固件角度跨度对齐机械规格） |
| **primitive 参考体穿透打印实体** | `cots_clearance_gate` 仅校验 `cots_model`（`.glb`），完全忽略 `box`/`cylinder` 占位体；且 `fab_check` 仅在存在 `.glb` 时才触发该门禁 | [`cots_clearance_gate.py`](../../tools/fab_gates/cots_clearance_gate.py) 新增 `COTS-PRIM-01`（对 `context_volumes` 中的 `box`/`cylinder` 执行实心体穿透检测，保留 `0.4 mm` 贴面容差，支持 `check_clearance: false` 显式豁免）；[`fab_check.py`](../../tools/fab_gates/fab_check.py) 更新 `_manifest_has_context_volumes` 自动纳入 primitive 参考体，并修复 `pinmap_gate` 的 `cockpit_manifest` 路由与 `static_checks` 汇总 |

## 3. 实证复跑结果（`test23` → `FOCUS FLIP-90`）

1. **门禁回放验证**：在改动前以只读方式直接对 `test23` v1.1 执行升级后的 `COTS-PRIM-01`，**6 个合规参考体全部通过**，同时精准报出 `134 mm` 通轴贯穿 `lower_shell` 与 MG90S 输出轴穿透 `servo_pinion_z24` 两处真实穿模。
2. **结构与固件闭环**：`test23` 按新门禁完成重构——改用左右独立 `M3×12` / `M3×20` 铰链螺钉、微调舵机座 `X = 31.7`（轴套止于 `X = 57.8`，舵盘落在 `X = 58.3..60.4`）、打通前置开关 `4×Ø1.3 mm` 引脚过孔 + `4.4 mm` 走线槽与 `3.0 mm` 灯珠隧道、补齐 `5°..140°` 行程后，最终 `fab_check` **8/8 门禁全部 PASS（0 errors / 0 warnings）**，6 件免支撑 PETG STL 全流形，25 姿态扫掠 0 碰撞，C++ SIL 7/7 通过，并已发布至 [`showcase/focus-flip-90/index.html`](../../showcase/focus-flip-90/index.html)。

## 4. 可复用工程准则（Agent 执行必守，已同步写入 [`AGENTS.md`](../../AGENTS.md)）

1. **传动链路“每一级必有机械锁止”**：从舵机/电机输出轴 → 主动件 → 从动件 → 负载端，任何一级都禁止出现“光面圆孔套圆轴/螺钉”空转结构；舵机主驱优先使用 `servo_horn_pocket_spec`，从动传动使用方台/D 轴/花键/双销并预留 `0.15–0.20 mm`/边 FDM 配合间隙。
2. **电动开合结构严禁单向 90° 死扣**：凡由电机或舵机驱动脱扣的壳盖，卡扣必须启用 `bidirectional_release=True`（典型 `45°` 脱扣斜面），并校验脱扣力矩留足舵机堵转安全裕度。
3. **参考体（`context_volumes`）必须忠实反映真实五金与空间关系**：禁止用夸大或通长方块“凑合示意”紧固件或轴体；优先调用 `catalog/models/` 中已有的校准 `.glb` 实模（如 `servo-mg90s.glb`），若使用 `box`/`cylinder` 原语占位体，必须满足 `COTS-PRIM-01` 实体零穿模。
4. **减速传动必做“固件行程 × 传动比”双向对齐**：存在齿轮/连杆减速比时，必须在 `mech-spec.json` 与固件常量中同步核验 `|angle_max - angle_min| × ratio ≥ target_travel_deg`，防止单看软件角度以为达标、实装却开不到位。
