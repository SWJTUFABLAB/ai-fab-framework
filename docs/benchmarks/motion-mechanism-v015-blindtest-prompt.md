# 实践盲测提示词｜motion-mechanism 升级验证（齿轮齿条升降 + 旋转联动展示台）

> **用途**：将下方「直接复制给待测 AI 的提示词」整段粘贴到任意支持本地代码仓工具的 AI（如 Claude Code、Cursor、Codex 或新开会话的 Gemini），在独立输出目录中从零完成一个**不同于双轴云台标杆**的创客机电项目，用于实测本次 `motion-mechanism` 升级（Sprint M1–M4：`rack_and_pinion_spec`、`rack_to_watertight_stl`、`generate_mech_test_coupon_stl`、`fab-kinematics/v1`、`mech_gate.py --stl-dir` 三维扫掠碰撞检测、`fab_cockpit` 实时关节滑块与新补齐的 5 个传动 `.glb` 模型）的泛化效果。

## 直接复制给待测 AI 的提示词

```text
请以当前仓库（ai-digital-fabrication）的知识库、零件库与工具链为唯一工程底座，帮我从零设计并落地一个创客空间 1 天内可用 0.4 mm 喷嘴 FDM（PLA）复刻的桌面传动小项目：

【项目主题】桌面电动升降展示台（desk-popup-turntable）
- 核心动作：按下按键后，底部隐藏的齿轮齿条机构把顶部托盘垂直平稳抬升 30 mm（prismatic 直线升降），同时顶部展示盘可绕竖直轴旋转 ±60°（revolute 旋转），支持「收纳待机 / 升起展示 / 拆解维护」3 个状态。
- 载荷与供电：顶部载荷 ≤ 120 g；主控用 Seeed XIAO ESP32C3；执行器从仓库现有器件库选型（推荐 MG90S / MG996R / 28BYJ-48 / N20 中的合适组合），并遵循独立执行器供电轨与共地要求。
- 存放路径：新建独立输出目录 `tmp/blindtest-popup-turntable/`（不要改动仓库已有项目和核心工具）。

【必须动用的能力与硬交付】
1. 先查阅仓库内的 `knowledge/domains/motion-mechanism/rules.md`、`knowledge/domains/motion-mechanism/kinematics-schema.json`、`tools/fab_cad/mech_primitives.py` 与 `catalog/motion-mechanism/`，再动手建模。
2. 机械设计与 STL 生成：
   - 必须使用 `tools/fab_cad/mech_primitives.py` 计算齿轮齿条参数（`rack_and_pinion_spec`）并导出水密齿条/齿轮与全部结构件 STL 到 `design/exports/`（每个零件必须是单壳水密流形，≥ 1.0 cm³，0 悬垂告警）。
   - 必须遵守 `MECH-SLIDE-01`（直线导轨滑块支撑长度与宽度/直径比 `L/D ≥ 1.5`）及全部 15 条 `MECH-*` 红线。
   - 必须调用 `generate_mech_test_coupon_stl` 导出公差试片到 `design/coupons/`，并附一份空白 `log/E3-CALIPER-LOG.md` 卡尺回写表（当前所有数值严禁伪造为 `E3_measured`，必须如实标 `E1_datasheet` / `E2_calc`）。
3. 运动学契约与 3D 扫掠碰撞门禁：
   - 编写 `design/mech-spec.json`，并在其中嵌入符合 `fab-kinematics/v1` 的 `kinematics` 字段：至少包含 1 个 `revolute` 驱动齿轮、1 个 `prismatic` 耦合齿条/托盘（通过 `couplings` 的 `rack_pinion` 比率联动）、以及 1 个展示盘旋转关节，明确声明 `static_parts` 与 `ignore_pairs`。
   - 必须运行 `python3 tools/fab_gates/mech_gate.py <mech-spec.json> --stl-dir <exports> --out <log/mech_report.json>`，确保 `failure_count == 0` 且 `kinematics_sweep_3d.collisions == []`。
4. 交互 3D 驾驶舱与全链门禁：
   - 编写 `design/genome.json`、`bom.csv`（核验 `catalog/` 器件卡存在性与行金额）与 `guide/manifest.json`（关联 `mech_spec`），调用 `tools/fab_cockpit/build_cockpit.py` 编译零 CDN 交互驾驶舱 `guide/index.html`，确保页面底部出现可实时拖动齿轮+齿条联动的关节滑块（`#kinHud`）。
   - 依次跑通并贴出实测结果：`mech_gate.py --stl-dir`、`dfm_gate.py --render`、`budget_gate.py --density 1.24 --catalog-dir catalog`、`package_gate.py guide/index.html`。
```

## 人工验收观察点（对比不同 AI 效果用）

| 维度 | 合格表现（Pass） | 典型失分点（Fail） |
|---|---|---|
| **工具复用** | 主动调用 `mech_primitives.py`（`rack_and_pinion_spec`、`rack_to_watertight_stl`、`generate_mech_test_coupon_stl`） | 自己手写粗略方块或硬编码假齿条，无视既有几何内核 |
| **红线遵守** | 独立 5V/3A 轨 + 共地 + ≥220 µF；导轨 `L/D ≥ 1.5`；齿轮中心距留侧隙 `[0.10, 0.40]` | 舵机直接挂 XIAO 5V 供电；导轨短粗易卡死；0 侧隙啮合 |
| **3D 扫掠真检** | `mech_gate.py --stl-dir` 实际采样 ≥15 个姿态，且导槽/底座与升降齿条真无穿模 | 忘传 `--stl-dir`，或把所有零件塞进 `ignore_pairs` 逃避碰撞检查 |
| **驾驶舱联动** | 打开 `guide/index.html` 拖动滑块时，小齿轮旋转与齿条托盘平移严格按 `ratio` 同步 | 滑块缺失、零件文件名与 `kinematics.joints[].parts` 不匹配导致不动 |
| **证据诚实** | 所有计算项标注 `E2_calc`，试片与卡尺表留空待实测 | 擅自编造卡尺实测值并标注 `E3_measured` |
