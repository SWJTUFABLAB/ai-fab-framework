---
id: LSN-0036
title: "激光切割「效果图 → 3D 模型」断层根因与三轨路由规则（test21 复盘）"
type: lesson
source_experiments: []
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
  - blue-diode-laser
applies_to_tools:
  - laser_primitives
  - laser_gate
  - image_to_3d
lifecycle: draft
evidence: E1
created: 2026-12-20
last_reused: 2026-12-20
supersedes: []
related:
  - ../../research/RES-0023-render-to-3d-to-laser-slicer-landscape.md
  - ../../research/RES-0020-ai-wow-id-and-hybrid-organic-shell-pipeline.md
  - LSN-0035-render-first-deconstruction-2d3d-ssot-and-laser-cockpit.md
  - ../domains/laser-enclosure/rules.md
---

# LSN-0036｜激光切割「效果图 → 3D 模型」断层根因与三轨路由规则（test21 复盘）

## 一句话经验

在 `test21-laser_primitives`（`03-laserwave-nightlight` 坐姿圆胖北极熊夜灯）中，Stage 1A 生成了 **360° 有机立体 Waffle 肋笼北极熊**效果图，但因缺少「3D 有机网格 → 2D 激光切片（Waffle/Stacked Slicer）」桥接，且 Stage 1A 未受 PRD「1 张 A4 + 活页拱罩」约束，Agent 在 Stage 1B 被迫用手写 ~15 顶点折线沿 Y 轴原样复制 6 片，产出平头锯齿块体并在 Stage 1 卡死。激光切割项目必须在 Stage 1A 前实行 **「三轨路由（轨道 A 3D 网格自动切片 / 轨道 B 2.5D 叠层灯箱 / 轨道 C 原型锁定参数化 CAD）」**，严禁让大模型手敲低顶点折线平推拟合 3D 有机雕塑。

## 来源与上下文

- **复盘项目**：`test21-laser_primitives/ai-digital-fabrication/projects/03-laserwave-nightlight/`（测试基线 `5d7593a`）
- **核心现场产物**：
  - 选中效果图：`design/assets/bear-concept-sitting.jpg`（圆胖坐姿北极熊，双曲交错木肋笼 + 立体环抱前爪 + 独立双足 + 宽大矩形木底座）
  - Stage 1B 体块与三视图：`design/assets/option-b-sitting-clay.png`、`design/concept-ortho-3view.png`、`design/massing/option-b-sitting/massing.json`（`88.0 × 72.0 × 74.31 mm`，`slat_stations_y_mm: [0, 13, 26, 39, 52, 69]`，684 三角面）
  - 拓扑与需求：`design/topology-seated-bear.md`、`prd.md`、`guide/cockpit-manifest.json`（停留在 `stage: 1`，`parts: []`，`laser_sheets: []`，`design/exports/` 为空）
- **关联调研**：[RES-0023｜效果图 → 3D 网格 → 2D 激光切片开源仓库、计算制造方法论与三轨路由调研](../../research/RES-0023-render-to-3d-to-laser-slicer-landscape.md)

## 预期与实际

- **预期**：从拍板的效果图出发，能够顺畅产出与视觉体量一致的 3D 装配模型与 1:1 分色激光切割 SVG，且满足 PRD 工艺边界。
- **实际**：
  1. **体块与效果图严重割裂**：`option-b-sitting-clay.png` 与 `concept-ortho-3view.png` 将 15 顶点锯齿熊侧影沿 Y 轴无变化复制 6 片，无肚皮圆弧、无吻部外凸、无横向环肋、无爪足，视觉呈平头烤面包架状。
  2. **效果图与 PRD 工艺冲突**：`prd.md` 要求「1 张 A4（300×200 mm）单遍切完 + 顶部活页折弯拱罩 + 后侧悬臂卡扣盖」，而 `bear-concept-sitting.jpg` 既无活页拱罩、也无后盖，且 20+ 片双曲交错肋不可能排进单张 A4。
  3. **流程在 Stage 1B 受阻**：因手写 2D 板件难以还原 3D 有机雕塑，项目停留在 `stage: 1`，未进入 Stage 2/3 生成实际切割板件。

## 根因分析

1. **架构缺口（最核心）**：仓库已有 3D 打印有机壳线（`image_to_3d → organic_shell.py`）和激光平面参数线（`laser_primitives.py`），但**缺少「3D 有机网格 → 2D 激光 Waffle/Stacked 切片」中间引擎**。大模型无法靠手写 Python 坐标凭空构造 15–25 片各不相同的三维截面轮廓。
2. **Stage 1A 缺少结构原型硬约束**：在 PRD 已锁定单张 A4 与活页拱罩的前提下，文生图提示词未锁定结构原型，生成了超出工艺边界的 3D 雕塑效果图，迫使 Stage 1B 硬掰折中拓扑。
3. **缺少光滑轮廓采样器**：即使在 2.5D 侧影场景下，直接手写十余个 `(x, z)` 顶点必然出现僵硬锯齿折角。

## 可复用规则（激光三轨路由）

1. **Stage 1A 出图前先定轨**：
   - **轨道 A（3D 网格自动切片）**：用户明确需要 360° 有机立体动物/雕塑造型时，放宽板材预算（1–2 张 A4 或 1 张 600×400 mm），走 `效果图 → image_to_3d → 体素清理 → 自动 Waffle/Stacked 切片`，**电子件（MCU/PCB/USB-C）一律下沉至底部独立叠层/指接底座**（避免 `Notch Intersects Hole` 切穿插槽）。
   - **轨道 B（2.5D 叠层剪影灯箱）**：正面剪影为主、强调层次透光时，走 `效果图 → 2D 矢量化/样条轮廓 → 定位销叠层板`（参考 UIST 2026 `FabDreamer` 连接桥 $\ge 1.0\text{ mm}$ 门禁）。
   - **轨道 C（原型锁定参数化 CAD）**：PRD 锁定「1 张 A4 工作坊快做件 / 活页拱罩 / 盒体」时，Stage 1A 效果图提示词必须显式锁定可制造结构原型，再走 `laser_primitives` + 样条光滑曲线 + 2D→3D SSOT 拉伸。
2. **严禁手写低顶点折线平推拟合 3D 有机雕塑**：同一平面轮廓沿单轴等比复制 5+ 片不能用于还原圆润 3D 雕塑效果图；遇到此类造型必须切入轨道 A 或重新对齐 Stage 1A 原型。
3. **3 mm 胶合板 Waffle 结构底线**：相邻两槽间实体木桥 $\ge 3t$（约 `9 mm`，肋间距 $\ge 12\text{ mm}$）；非正交斜槽采用 `CofiFab` 精确公式 $s = \tau(|\cos\alpha|+1)/\sin\alpha$；切片器默认关闭 Kerf 补偿以防与 CAM 双重叠加。

## 适用与不适用条件

- **适用**：所有从概念效果图出发的激光切割外观硬件与灯具项目。
- **不适用**：纯功能性矩形工装/测试架（直接走轨道 C 参数化盒体）；纯 3D 打印有机外壳项目（继续走 `LSN-0033` + `organic_shell.py`）。

## 反模式

- **反模式｜手敲 15 点折线平推伪装 3D Waffle**：效果图是圆润立体切片雕塑，代码却把同一张粗糙剪影沿 Y 轴复制 6 份，既失去造型美感又无法形成交叉自锁骨架。
- **反模式｜在 Waffle 有机肋体内硬挖电子件大腔**：直接对交错肋做大体积内部布尔挖空，导致插槽被切穿（`Notch Intersects Hole`）或散成悬空浮岛。

## 资产更新与后续开发队列

- 已归档调研卡：[RES-0023](../../research/RES-0023-render-to-3d-to-laser-slicer-landscape.md)。
- 后续按「选项 1」分步落地（待排期执行）：
  - **Step A1**：`laser_primitives.py` 补 Catmull-Rom 样条采样器 + `CofiFab` 精确斜槽公式 + 连通/防倾倒校验；`tools/adapters/` 新增可选 `laser_slicer` 适配器（独立子进程，隔离 AGPL-3.0）。
  - **Step A2**：将三轨路由规则写入 `AGENTS.md` 与 Stage 1 模板。

## 复用记录

| 日期 | 实验／项目 | 条件是否相同 | 结果 | 对规则的修改 |
|---|---|---|---|---|
| 2026-12-20 | `test21-laser_primitives`（`03-laserwave-nightlight`） | 3 mm 椴木有机造型激光夜灯 | 定位「效果图→3D 切片」断层根因并完成 `RES-0023` 三路调研 | 首次沉淀为 `draft`（E1），待 Step A1/A2 落地并复测后晋级 E2 |

## 失效与替代

暂无。
