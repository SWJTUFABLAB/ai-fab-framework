---
id: LSN-0035
title: "效果图先行拓扑反推、激光切割 2D→3D 单源拉伸（SSOT）、薄连筋门禁与工艺感知拼板驾驶舱"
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
  - fab_cockpit
lifecycle: draft
evidence: E2
created: 2026-12-20
last_reused: 2026-12-20
supersedes: []
related:
  - ../../research/RES-0021-maker-laser-structures-and-fabacademy.md
  - ../../experiments/EXP-0106-chaihuo-laser-calibration-card.md
  - LSN-0034-laser-svg-true-geometry-gate-and-nonbox-primitives.md
  - ../domains/laser-enclosure/rules.md
---

# LSN-0035｜效果图先行拓扑反推、激光切割 2D→3D 单源拉伸（SSOT）、薄连筋门禁与工艺感知拼板驾驶舱

## 一句话经验

在 `test20-laser_primitives`（LaserWave 折光波浪灯）重跑复审中发现四类系统性断点：① **效果图到 3D 拓扑失真**（效果图是 6 片开放式双排卵形透光肋片无顶罩，3D 却凭空长出实心弧形拱罩并把 6 片肋片改为单排平行）；② **2D SVG 与 3D STL 各自手写导致双源脱节**；③ **2D 激光门禁漏检薄连筋与无雕刻编号**（`base-top` 槽孔距板边仅剩 `2.46 mm < 3.0 mm` 易烧焦断裂，16 个板件 0 绿色雕刻编号）；④ **驾驶舱硬编码 FDM 3D 打印文案且缺失 1:1 激光切割图与多幅面拼板方案**。必须通过「效果图拓扑反推 + 2D→3D 单源拉伸 + `SVG-LIGAMENT-01` / `LASER-LABEL-01` 门禁 + 工艺感知激光切割驾驶舱」四项联动升级彻底闭环。

## 来源与上下文

- **复审对象**：`test20-laser_primitives` 重跑产出（`projects/laserwave-wave-lamp`：2 张 `300×200 mm` 切割 SVG `lamp-sheet-1.svg` / `lamp-sheet-2.svg`、16 件 3D STL、概念效果图与 `guide/cockpit-manifest.json`）
- **前序经验与调研**：[LSN-0034](LSN-0034-laser-svg-true-geometry-gate-and-nonbox-primitives.md)、[RES-0021](../../research/RES-0021-maker-laser-structures-and-fabacademy.md)、[EXP-0106](../../experiments/EXP-0106-chaihuo-laser-calibration-card.md)
- **落地工具与契约**：`tools/fab_gates/laser_gate.py`、`tools/fab_cad/laser_primitives.py`、`tools/fab_cockpit/subpages.py`、`tools/fab_cockpit/build_cockpit.py`、`AGENTS.md`

## 预期与实际

- **预期**：效果图拍板后，3D 装配模型应严格还原视觉结构；激光切割 SVG 与 3D 装配预览同源；驾驶舱应清晰展示切割板张数、1:1 分色切割图与不同机台幅面的拼板方案，而非把激光板件当成 3D 打印件。
- **实际（`test20` 重跑复审）**：
  - **结构与效果图严重漂移**：选定效果图 A 是开放式交错卵形木肋片（顶部开放、自然露出层叠弧线），但生成的 3D 模型顶部多出一块实心 `shade-arch` 拱罩，肋片退化为单排平行直板。
  - **薄连筋与无编号漏检**：`lamp-sheet-1.svg` 中 `base-top` 内部槽孔距板边最小连筋仅 `2.46 mm`（`< 1.0×t = 3.0 mm`），切椴木极易炭化折断；2 张板共 16 个零件却有 `0` 条绿色 `#00FF00` 雕刻编号，上机后极易装反。
  - **驾驶舱误导为 3D 打印**：`guide/index.html` 与 `guide/manufacturing.html` 把 16 个激光板件 STL 列入「`01 · 3D 打印件 STL`」和「`02 · 3D 打印工艺卡`」，且完全没有展示 2 张激光切割图和拼板利用率。

## 原始证据

升级后直接对 `test20` 的真实文件运行回归验证：

- **`laser_gate.py`（`--thickness 3.0`）**：
  - `lamp-sheet-1.svg`：精准拦截 `SVG-LIGAMENT-01 [FAIL]`（`2 inner cutout(s) leave < 3.00 mm web/ligament to the outer edge (worst 2.46 mm on base-top)`）+ `LASER-LABEL-01 [WARN]`（8 件 0 雕刻编号）；自动计算 `300×200 mm` 幅面利用率 `54.16%`、切割总长 `5600.63 mm`。
  - `lamp-sheet-2.svg`：`SVG-LIGAMENT-01 [PASS]` + `LASER-LABEL-01 [WARN]`（8 件 0 雕刻编号）；利用率 `43.30%`、切割总长 `4542.51 mm`。
- **`fab_cockpit` 实测重编 `test20` 清单（输出至 `/tmp/test20_cockpit_out/`）**：
  - 自动识别 `process = "laser_cut"`，零手动配置即在 `index.html` 与 `manufacturing.html` 完整点亮「**激光切割图与拼板方案**」独立章节，内联 2 张 1:1 分色 SVG，自动输出 `300×200 mm` 桌面机 vs `600×400 mm` 创客空间标准机的多幅面拼板对比表；
  - 交付矩阵自动将 2 张切割 SVG 升格为 `01 · 激光切割矢量图（1:1 分色 SVG）`，将 16 个预览 STL 隔离至 `05 · BOM 与 3D 装配预览参考模型（⚠️ 勿 3D 打印）`，`manufacturing.html` 彻底替换为激光切割工艺卡与试片校准表。

## 根因与替代解释

1. **缺少“效果图 → 拓扑结构清单”中间契约**：直接从效果图跳到 CAD 代码时，Agent 倾向于用自己熟悉的“底座+拱罩+平行片”模板覆盖视觉方案，缺少独立的结构拓扑拆解与 3D 轮廓对照校验。
2. **2D 与 3D 双源维护**：缺少纯 Python 零依赖的 2D 多边形（含内孔）直接拉伸 STL 工具，导致 Agent 手写一套 3D 几何、另写一套 2D SVG。
3. **驾驶舱默认假设为 FDM 3D 打印**：`subpages.py` 与 `build_cockpit.py` 未做工艺自动探测（`laser_cut` / `hybrid` / `fdm_3d_print`），也未接入 `laser_gate` 的利用率/路径分析与 `laser_primitives` 的拼板规划。

## 修复与复测

1. **激光门禁升级（`tools/fab_gates/laser_gate.py`）**：
   - 新增 `SVG-LIGAMENT-01`（自动排除 `hinge_zone` 活页区与贴边开口槽，最小留边 `< max(t, 2.0 mm)` 报 `FAIL`，`< max(1.5*t, 3.5 mm)` 报 `WARN`）与 `LASER-LABEL-01`（`>= 6` 个板件却 `0` 绿色雕刻编号报 `WARN`）；
   - `analyze_nesting_svg()` 新增板幅解析 `svg_bed_mm`、板件面积与整板利用率 `utilization_pct`、总切割路径长度 `cut_length_mm`，CLI 新增 `--thickness`。
2. **2D → 3D 单源拉伸与多幅面拼板规划器（`tools/fab_cad/laser_primitives.py`）**：
   - 新增纯 stdlib `extrude_panel_to_stl()` / `export_panels_to_stl_ssot()`（支持带内孔多边形耳切三角化、3D 位置与欧拉角变换、严格水密二进制 STL 导出），让 3D 装配预览与 2D 切割图 100% 同源；
   - 新增 `compute_sheet_nesting_plan()`（FFDH 货架排料算法 + 允许 90° 旋转），一次输出 `300×200 mm` 与 `600×400 mm` 机台的所需整板张数、分板排布与利用率。
3. **工艺感知多页驾驶舱（`tools/fab_cockpit/subpages.py`、`build_cockpit.py`、`manifest-schema.md`）**：
   - 新增 `detect_project_process()`、`collect_laser_sheets()`、`render_laser_cutting_section_html()`，在 `index.html` 与 `manufacturing.html` 呈现 1:1 分色 SVG 预览、红蓝绿加工顺序图例、利用率/总切长 KPI、多幅面拼板对比表及激光功率/切缝工艺卡；
   - 激光项目交付矩阵自动以 `01 · 激光切割矢量图（1:1 分色 SVG）` 为主交付，所有 STL 自动归类为装配预览参考模型并标明「勿 3D 打印」。
4. **流程护栏写入 `AGENTS.md`**：在 Stage 1 与 Stage 3 明确补齐「效果图拓扑反推 + 3D 轮廓对齐」与「激光切割 2D→3D SSOT + 多幅面拼板」强制规范。

## 可复用规则

1. **效果图拍板后先写拓扑反推表再写 CAD**：凡从效果图/参考图出发的项目，写 CAD 前必须先逐项锁定独立组件数、每组板件/肋片的排布轴向与倾角、顶部是否封闭/开放及装配接缝方式，生成 3D 后须对照效果图做正/侧/3/4 视角轮廓一致性核验。
2. **激光切割项目强制 2D→3D 单源真相（SSOT）**：所有激光板件的 3D 装配预览 STL 必须由同一份 2D 轮廓经 `extrude_panel_to_stl()` / `export_panels_to_stl_ssot()` 直接拉伸生成，严禁手写两套独立几何。
3. **激光排样必过薄连筋与编号检查**：执行 `laser_gate.py --thickness <t>`，保证 `SVG-LIGAMENT-01` 0 失败（留边 `>= max(t, 2.0 mm)`），板件数 `>= 6` 时在 `#00FF00` 层添加板件编号与装配方向标记。
4. **驾驶舱按工艺自动分流交付**：激光切割项目（`process: "laser_cut"` 或由 `category: "laser"` 自动推导）必须展示 1:1 切割图、板数/利用率与多幅面拼板方案，并将预览 STL 与可加工 SVG 严格隔离。

## 适用与不适用条件

- **适用**：纯激光切割（`laser_cut`）与激光+3D 打印混合（`hybrid`）的创客硬件项目，以及任何从效果图出发的参数化建模流程。
- **不适用**：纯 3D 打印项目不受影响（驾驶舱默认保持 `fdm_3d_print` 行为完全向后兼容）；目前 `LSN-0035` 为 `draft`（`E2` 单元测试 + `test20` 真实项目回归验证），待下一轮完整激光项目实切闭环（E3）后晋级 `validated_pattern`。

## 反模式

- **反模式 1｜拿效果图当装饰、建模另起炉灶**：效果图拍板后不核对拓扑结构，凭惯性塞入实心顶盖或简化肋片排布，导致实物与预期外观完全不符。
- **反模式 2｜把激光板件 STL 放进“3D 打印件”清单**：用户在驾驶舱里误把 3 mm 激光木板 STL 拖进切片软件 3D 打印，却找不到真正要上激光机的 1:1 切割图和需要准备几张整板。

## 资产更新

- `tools/fab_gates/laser_gate.py`：新增 `SVG-LIGAMENT-01`、`LASER-LABEL-01`、整板利用率/总切长统计与 `--thickness` 参数。
- `tools/fab_cad/laser_primitives.py`：新增 `extrude_panel_to_stl`、`export_panels_to_stl_ssot`、`compute_sheet_nesting_plan`。
- `tools/fab_cockpit/subpages.py`、`tools/fab_cockpit/build_cockpit.py`、`tools/fab_cockpit/manifest-schema.md`：工艺感知分流与「激光切割图与拼板方案」章节。
- `AGENTS.md`：补齐效果图拓扑反推与激光 2D→3D SSOT 护栏。
- `tools/fab_gates/test_laser_gate.py`：新增薄连筋、雕刻编号、2D→3D 拉伸水密 STL、多幅面拼板与激光驾驶舱编译回归测试。

## 复用记录

| 日期 | 实验／项目 | 条件是否相同 | 结果 | 对规则的修改 |
|---|---|---|---|---|
| 2026-12-20 | `test20-laser_primitives` 重跑审计 + 单元测试回归 | 相同（3 mm 椴木激光切割灯具） | 成功拦截 `base-top` 2.46 mm 薄连筋与 0 雕刻编号；驾驶舱自动识别 `laser_cut` 并内联 2 张 1:1 SVG 与 300×200 / 600×400 拼板表 | 首次沉淀为 `draft`（E2），待下一轮完整激光项目实切验证后晋级 |

## 失效与替代

暂无。
