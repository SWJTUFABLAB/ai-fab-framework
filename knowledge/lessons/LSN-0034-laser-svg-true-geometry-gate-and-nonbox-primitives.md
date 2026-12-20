---
id: LSN-0034
title: "激光切割真 SVG 2D 几何门禁（消除 JSON 声明假绿）与非盒体结构原语（华夫格/层压/悬臂卡扣）"
type: lesson
source_experiments:
  - EXP-0106
source_projects: []
skills:
  - FA-02
  - FA-03
  - AI-04
applies_to_process:
  - laser-cutting
  - sheet-fabrication
applies_to_hardware:
  - co2-laser-80w-100w
applies_to_tools:
  - laser_primitives
  - laser_gate
lifecycle: draft
evidence: E2
created: 2026-12-19
last_reused: 2026-12-19
supersedes: []
related:
  - ../../research/RES-0021-maker-laser-structures-and-fabacademy.md
  - ../../experiments/EXP-0106-chaihuo-laser-calibration-card.md
  - ../domains/laser-enclosure/rules.md
---

# LSN-0034｜激光切割真 SVG 2D 几何门禁（消除 JSON 声明假绿）与非盒体结构原语（华夫格/层压/悬臂卡扣）

## 一句话经验

激光切割门禁绝不能只校对 `laser-spec.json` 的自报声明——在 `test20-laser_primitives`（LaserWave 折光波浪灯）实测中，仅校验 JSON 放行了全部 3 张存在槽孔穿孔、悬空废料槽与活页铰链越界切穿的真实 SVG（`"status": "WARN", "failure_count": 0`）；必须在 `tools/fab_gates/laser_gate.py` 中强制执行真实 SVG 2D 几何硬门禁（`SVG-CONTAIN-01`、`SVG-OPEN-SLOT-01`、`SVG-OVERLAP-01`）并自动关联同名 `.svg`，同时在 `tools/fab_cad/laser_primitives.py` 中直接提供带真开口轮廓的华夫格、层压与悬臂卡扣原语，从源头杜绝 Agent 手工拼 `<rect>` 切槽。

## 来源与上下文

- **外部盲测审计对象**：`/Users/leonfeng/test20-laser_primitives/ai-digital-fabrication/projects/laserwave-refraction-lamp`（基于 `3328143` 跑出的 3 张激光排样 SVG：`lamp-sheet-1.svg`、`lamp-sheet-2.svg`、`lamp-sheet-3.svg`）
- **配套调研与标定资产**：[RES-0021](../../research/RES-0021-maker-laser-structures-and-fabacademy.md)、[EXP-0106](../../experiments/EXP-0106-chaihuo-laser-calibration-card.md)
- **修改与验证工具**：`tools/fab_gates/laser_gate.py`、`tools/fab_cad/laser_primitives.py`、`tools/fab_gates/test_laser_gate.py`

## 预期与实际

- **预期**：`laser_gate.py` 应能拦截存在结构干涉或切出板外的激光排样文件；Agent 借助 `laser_primitives.py` 应能生成可直接上机的非盒体激光结构（华夫格波浪肋片、层压底座、悬臂卡扣盖板）。
- **实际（`test20` 视觉与门禁复审）**：
  - `lamp-sheet-1.svg`：底座 4 条蓝色矩形槽直接穿破 4 个角部 M3 圆孔且首尾相连将中心整块切掉；测试卡右侧活页铰链切缝探出红框外并与第 4 个插槽重叠。
  - `lamp-sheet-2.svg`：波浪肋片左右插槽冲破红框，60° 斜槽是飘在板内的孤立封闭矩形（无法插装），底部插槽冲出波浪下缘切在废料区。
  - `lamp-sheet-3.svg`：LED 压条插槽与安装圆孔重叠；60° 斜撑的两条蓝色槽完全悬空在红框外部；后盖板未生成真正的悬臂卡扣。
  - **门禁假绿**：旧版 `laser_gate.py lamp-sheet-1-spec.json` 返回 `"status": "WARN", "failure_count": 0`，且 `"svg": {}`（未自动加载同名 SVG，且缺少 2D 包含/穿边/重叠几何校验）。

## 原始证据

升级 `laser_gate.py` 后，直接对 `test20` 的 3 份 `-spec.json` 运行门禁（自动关联同名 `.svg`），全部转为严格 `FAIL`（`exit_code = 1`）：

- `lamp-sheet-1-spec.json`：`SVG-CONTAIN-01 [FAIL]`（4 处，面板 `coupon`）+ `SVG-OVERLAP-01 [FAIL]`（15 处，面板 `base-deck, coupon`）
- `lamp-sheet-2-spec.json`：`SVG-OPEN-SLOT-01 [FAIL]`（6 处，面板 `rib-cross-left, rib-cross-right, rib-front, rib-rear`）+ `SVG-OVERLAP-01 [FAIL]`（2 处，面板 `rib-front, rib-rear`）
- `lamp-sheet-3-spec.json`：`SVG-CONTAIN-01 [FAIL]`（2 处，面板 `brace-diagonal`）+ `SVG-OVERLAP-01 [FAIL]`（2 处，面板 `led-beam`）
- `EXP-0106` 校准卡 SVG：3 条新几何规则 `SVG-CONTAIN-01 / SVG-OPEN-SLOT-01 / SVG-OVERLAP-01` 全部 `PASS`（0 误报，正确放行同心环/子测试条嵌套）。
- 单元测试：`python3 -m unittest tools/fab_gates/test_laser_gate.py` **36/36 PASS（0.382s）**。

## 根因与替代解释

1. **工具层缺口**：旧版 `laser_primitives.py` 仅覆盖盒体指接（`finger_joint_panel_spec`）、T 槽（`tslot_cutout_spec`）与活页铰链（`living_hinge_pattern_spec`），缺少华夫格开口槽、层压防呆孔与悬臂卡扣原语，迫使 Agent 在自由形态项目里手写 `<rect>` 叠加，极易产生坐标错位与封闭槽冲破外轮廓。
2. **门禁层缺口**：旧版 `laser_gate.py` 仅在显式传入 `--svg` 时检查闭合/重复/内外顺序，既不自动发现同名 `.svg`，也不执行 2D 多边形包含、边界穿透与内切互相碰撞检测。

## 修复与复测

1. **真实 SVG 2D 几何硬门禁（`tools/fab_gates/laser_gate.py`）**：
   - 新增纯 stdlib 2D 仿射变换（`translate/rotate/scale/matrix`）与多边形/圆/贝塞尔解析；
   - 新增 3 条硬门禁：`SVG-CONTAIN-01`（内切/铰链缝必须位于所属红框外轮廓内）、`SVG-OPEN-SLOT-01`（封闭内切不得骑跨/穿透外轮廓边，必须并入外轮廓做真开口缺口）、`SVG-OVERLAP-01`（同面板内切不得交叉碰撞，允许零交叉同心环/嵌套子件）；
   - CLI 支持直接传入 `.svg` 独立审计、传入 `-spec.json` 自动关联同名 `.svg`（可用 `--no-auto-svg` 关闭），并支持 `--render <out.png>` 输出带违规红框标注的视觉 QA 预览图。
2. **3 个非盒体创客原语（`tools/fab_cad/laser_primitives.py`）**：
   - `waffle_rib_panel_spec()`：生成带真开口十字插槽（支持 `30°–90°` 斜插宽度 `t/sin(θ)` 补偿、45° 导角、波浪边及剩余韧带 `>= max(1.5*t, 5.0 mm)` 断言）的单一闭合外轮廓；
   - `laminated_layer_panel_spec()`：生成带 `>= 2` 非对称防呆定位销孔（poka-yoke）、螺栓孔与内腔的层压板，内置孔-孔/孔-边/孔-腔最小壁厚断言；
   - `cantilever_snap_panel_spec()`：生成集成在外轮廓内的真悬臂卡扣（根部圆角 `R >= 1.0 mm`、锥形臂、导入角 `15°–45°`、悬臂根部应变校核）。

## 可复用规则

1. **边缘插槽必须并入外轮廓（禁止蓝框穿红框）**：凡从板边切入的华夫格槽、指接槽或悬臂卡扣，一律并入 `#FF0000` 外轮廓做成真开口缺口，禁止用独立 `#0000FF` 封闭矩形骑跨外轮廓边界。
2. **激光排样交付前必跑真 SVG 几何门禁**：`laser_gate.py` 必须同时覆盖 `LASER-*` 规格规则与 `SVG-CONTAIN-01 / SVG-OPEN-SLOT-01 / SVG-OVERLAP-01` 真实几何规则；只要任一 `.svg` 触发 `FAIL`，禁止进入打包或上机。
3. **非盒体结构优先调用确定性原语**：华夫格肋片调用 `waffle_rib_panel_spec()`、层压叠片调用 `laminated_layer_panel_spec()`、卡扣盖板调用 `cantilever_snap_panel_spec()`，禁止手工硬编码 `<rect>` 坐标拼插槽。

## 适用与不适用条件

- **适用**：CO₂ 激光切割（胶合板、椴木层板、MDF、浇铸亚克力）的 1:1 mm SVG 排样（红 `#FF0000` 外切、蓝 `#0000FF` 内切、绿 `#00FF00` 雕刻）及非盒体参数化板材结构。
- **不适用**：目前本经验为 `draft`（`E2` 数字几何与真实故障 SVG 回归验证），尚未完成 `test21` 重新生成并上机实切（E3）闭环。

## 反模式

- **反模式 1｜只跑 JSON 规格门禁就宣称激光排样 PASS**：JSON 自报 `open_path_count: 0` 无法证明 SVG 里的蓝色槽孔没切到红框外或没穿破螺钉孔。
- **反模式 2｜用手工蓝色矩形模拟边缘插槽**：在波浪边或斜交肋片上手写 `<rect>` 槽孔，极易在旋转/偏移后漂移到废料区或形成无法插装的封闭孤岛。

## 资产更新

- `tools/fab_gates/laser_gate.py`：新增 `SVG-CONTAIN-01 / SVG-OPEN-SLOT-01 / SVG-OVERLAP-01`、SVG `transform` 解析、同名 `.svg` 自动关联、直接 `.svg` 审计与 `--render <out.png>`。
- `tools/fab_cad/laser_primitives.py`：新增 `waffle_rib_panel_spec`、`laminated_layer_panel_spec`、`cantilever_snap_panel_spec`。
- `tools/fab_gates/test_laser_gate.py`：回归测试扩充至 36 项并全部 PASS。

## 复用记录

| 日期 | 实验／项目 | 条件是否相同 | 结果 | 对规则的修改 |
|---|---|---|---|---|
| 2026-12-19 | `test20-laser_primitives` 3 张故障 SVG 回归 + 36 项单元测试 | 相同（3 mm 胶合板激光排样） | 100% 拦截 3 张故障 SVG 的 31 处真实几何错误；3 个新原语联合导出 SVG 一次通过全部门禁 | 首次沉淀为 `draft`（E2），待 `test21` 端到端重跑及上机实切后晋级 |

## 失效与替代

暂无。
