---
id: EXP-0103
title: Sculta 外部几何后端 vs Python+manifold3d 硬件外壳 A/B 评估方案
project: desk-lantern-pomodoro
skills:
  - FA-02
  - FA-03
  - AI-04
status: passed
reproduction_status: reproduced-once
date: 2026-12-17
evidence_before: E1
evidence_after: E2
---

# EXP-0103｜Sculta 外部几何后端 vs Python+manifold3d 硬件外壳 A/B 评估方案

关联调研证据卡：[RES-0018｜Sculta 纯 Rust 无头 3D/B-Rep 引擎调研与引入可行性评估](../research/RES-0018-sculta-pure-rust-cad-engine-evaluation.md)。

## 假设与通过条件

**核心假设**：在保持 `constraints.yaml` / `genome.json` 单源参数与本仓下游硬门禁（`dfm_gate.py`、`assembly_gate.py`、`ortho_measure.py`）不变的前提下，将外部 CLI `sculta`（`v0.4.7+`，`--unit mm --strict`）作为可选 3D 建模后端，能够在不降低制造合规率的前提下，显著改善倒角/抽壳/D-flat 等机械特征编写效率，并零重依赖产出真实可用的解析 B-Rep `.step` + `.3mf` + `.stl`。

**量化通过门槛（全部满足才进入 Phase 2 `sculta_bridge.py` 开发）**：

| 序号 | 评估维度 | Go（通过）门槛 | 实测结果（2026-12-17） | 判定 |
|---|---|---|---|---|
| G1 | **真引擎 FDM 制造门禁** | 打印态 5 个 STL 运行 `dfm_gate.py`（v0.10.0+）：`status == PASS`，`open_edges == 0`，`non_manifold_edges == 0`，`unsupported_flat_overhang_parts == []`，`cantilever_overhang_rib_parts == []`，`fragile_vertical_pin_parts == []` | `status: PASS`（5/5 STL，0 破面/非流形/翻面，0 悬空平面，0 悬臂内凸筋，0 脆断细柱） | **PASS** |
| G2 | **装配防干涉门禁** | 同心分区、螺柱与配合副通过 `assembly_gate.py`（0 FAIL）；`sculta lint` 接触图无意外 `INTERSECTING` 且 `boolean_approximate == false` | `assembly_gate.py`: `5/5 PASS, 0 FAIL`；`boolean_approximate: false`；`sculta lint` 接触图 0 `INTERSECTING`（4× `FlushContact` + 1× `NearGap(0.0141 mm)`） | **PASS** |
| G3 | **概念轮廓保真度** | 装配态四视图运行 `ortho_measure.py compare` 达到 `silhouette_iou >= 0.90` 且 `hd_error <= 0.03` | `verdict: PASS`，`silhouette_iou = 0.9866`（基线 `0.9864`），`boundary_f1_at_2px = 0.9977`，`hd_error = 0.008` | **PASS** |
| G4 | **解析 B-Rep STEP 真实可用性** | 导出的 `.step` 符合 ISO 10303-21 毫米单位，顶点边界盒误差 `<= 0.05 mm`，且圆柱/止口/螺孔保留解析 `CYLINDRICAL_SURFACE` / `CONICAL_SURFACE` | 5 个 `.step` 均含 `SI_UNIT(.MILLI.,.METRE.)`、顶点边界盒误差 `0.00 mm`，共保留 **47 个 `CYLINDRICAL_SURFACE` + 2 个 `CONICAL_SURFACE`**（注：`bevel` 倒角面保留为多边形 `PLANE`；本机未装 FreeCAD/Bambu Studio GUI，已做脚本级 ISO 实体校验） | **PASS（待 GUI 抽检）** |
| G5 | **工程收益与稳定性** | 相比基线 `manifold3d` 脚本代码行数减少 `>= 30%` 或新增真倒角/D-flat/止口特征零手工修补，且单次全量构建耗时 `<= 500 ms` | 纯 `Sculta-Pipe` 五件套 **66 行**（vs 基线 377 行，**-82.5%**；含 Python 单源驱动与多格式导出脚本共 230 行，**-39.0%**）；全量 5 件装配引擎耗时 **`227.27 ms`**（WASM 端到端 `485.8 ms`） | **PASS** |
| G6 | **许可证与架构隔离** | 全程仅通过独立外部进程调用 `sculta` CLI，仓库内不引入任何 GPL-3.0 源码或 WASM 静态依赖 | 全程通过外部 `npx sculta-3d@0.4.7` 缓存二进制在 `/tmp/exp-0103-sculta/` 独立子进程调用，本仓 0 GPL 文件 | **PASS** |

## 环境与版本

- **物理环境基线**：参考 [context/lab-profile.md](../context/lab-profile.md)（Bambu Lab A1，0.4 mm 喷嘴，PLA/PETG）。
- **主机环境**：macOS Apple Silicon（`arm64`），Python 3.9+，Node.js。
- **A 组（基线）**：`Python 3.9 + manifold3d`（`DS-test6/ai-digital-fabrication/projects/desk-lantern-pomodoro/generators/generate_cad.py`，377 行）。
- **B 组（实验组）**：外部独立运行的 `sculta-3d@0.4.7`（WASM CLI，许可证 `GPL-3.0-or-later`，子进程隔离调用）。
- **统一裁判**：本仓 `v0.10.0+` 工具链（`tools/fab_gates/dfm_gate.py`、`tools/fab_gates/assembly_gate.py`、`tools/fab_cad/ortho_measure.py`、`tools/fab_cad/profiles.py slice`）。

## 输入与传统基线参考

- **统一测试基准件**：`desk-lantern-pomodoro`（Ø72 × H56 mm 桌面提灯光柱番茄钟，5 个打印件：`base`、`bottom-cover`、`diffuser`、`top-cap`、`knob`）。
- **同步修复的 4 项基线真实结构缺陷**（本次全部落入 B 组 Sculta 实现）：
  1. `knob`：升级为带 **EC11 D-flat 切平**（`R=3.075 mm`，扁位 `Y=+1.525 mm`，扁距 `4.60 mm`）的防打滑盲孔，并加顶部 `0.8 mm` 外缘真倒角（`bevel(top_rim, 0.8, segs=2)`）；
  2. `base` + `diffuser`：移除外露的 3 处悬挑定位键与底座穿透孔，改为 `base` 顶面 **45° 自支撑 360° V 型止口槽**（圆锥差集，`cone(31.42, 32.27, 0.85) | cut(cone(31.38, 30.53, 0.85))`），`diffuser` 洁净圆管落座于 `Z=12.8..44.0`；
  3. `base` 底盖螺柱：4 根内凸螺柱从 `Z=2.0` 完整延伸扎根至顶板底面 `Z=11.2`（彻底消除 `CANTILEVER_OVERHANG_RIB` 悬空）；
  4. `top-cap` 锁紧与防暗影：加顶部 `0.8 mm` 外缘倒角；将原 `Y=±20 mm` Ø6 mm 竖柱改为对角 180° 对称细柱（`(-14, +16)` 与 `(+14, -16)`，`R=2.4 mm`），在 X 方向与 XIAO MCU（`X∈[-8.9, +8.9]`）净空 `>= 2.7 mm`，避开双灯条（`X=±20`）与编码器柱。
- **A 组历史基线数据**（实测自 `DS-test6` `desk-lantern-pomodoro`）：
  - 代码量：`generate_cad.py` 377 行 Python；
  - 导出格式：仅 `.stl`（无 `.step` / `.3mf`）；
  - `dfm_gate.py`（v0.10.0 含 `CANTILEVER_OVERHANG_RIB`）：`FAIL`（检出 `base.stl` 4 根 14.67 mm² 悬空螺柱 + `diffuser.stl` 3 处 5.11 mm² 悬挑定位键）；
  - `ortho_measure.py compare`：`silhouette_iou = 0.9864`，`hd_error = 0.008`。

## 执行记录

1. **沙箱构建**：在 `/tmp/exp-0103-sculta/` 编写单源参数脚本 `generate_sculta.py`（230 行，生成 66 行 `src/assembly.sculta` 及 5 份单件装配/打印脚本），强制首行 `units("mm")` 与 `--unit mm --strict --critique`。
2. **首轮 `dfm_gate.py` 抓出真问题（验证本仓门禁不可替代）**：
   - 首版在 `base` 顶面开了 360° 平底止口槽（`pipe` 切除 `Z=12..13`），`sculta lint` 返回 `0 findings`，但本仓 `dfm_gate.py` 立刻报 `FAIL`（`UNSUPPORTED_FLAT_OVERHANG`: `base.stl` 翻面打印时 `Z+1.0 mm` 存在 `315.16 mm²` 水平圆环悬空面）。
3. **发现并绕开 Sculta `revolve` 封盘陷阱**：
   - 二版尝试用 `revolve([(30.6, 13.05), (32.2, 13.05), (31.4, 12.2)])` 切 45° V 槽，结果 `dfm_gate.py` 检出 `2921.99 mm²` 巨大平面——实测确认 `Sculta-Pipe` 的 `revolve` 会将未闭合折线默认向 `r=0` 轴线封盘为实心圆盘。
   - 三版改用两个同心圆锥差集 `cone(31.42, 32.27, 0.85) | cut(cone(31.38, 30.53, 0.85))` 实现 45° 自支撑 V 槽，不仅一次通过 `dfm_gate.py`（`status: PASS`），还被 Sculta STEP 导出器解析提升为 **2 个 `CONICAL_SURFACE`**。
4. **全门禁复核**：
   - `dfm_gate.py /tmp/exp-0103-sculta/print --render /tmp/exp-0103-sculta/dfm-print.png` → **`PASS`**（5/5 STL，0 错误）；
   - `assembly_gate.py /tmp/exp-0103-sculta/assembly-spec.json` → **`PASS`（5/5 PASS, 0 FAIL）**；
   - `ortho_measure.py compare` → **`PASS`**（`silhouette_iou=0.9866`, `boundary_f1_at_2px=0.9977`, `hd_error=0.008`）；
   - `profiles.py slice` → 成功导出 `section-xz.svg`；
   - 脚本解析 5 份 `.step`（`base` / `bottom-cover` / `diffuser` / `top-cap` / `knob`），核验 `ISO-10303-21`、`SI_UNIT(.MILLI.,.METRE.)`、`VERTEX_POINT` 精确毫米边界盒与解析曲面数量。

## 产物

- 沙箱临时产物（位于 `/tmp/exp-0103-sculta/`，不污染主仓）：
  - `generate_sculta.py`（230 行）、`src/assembly.sculta`（66 行）；
  - `assembly/{base,bottom-cover,diffuser,top-cap,knob}.stl`、`assembly.{3mf,step}`、`preview-quad.png`、`blueprint.svg`；
  - `print/{base,bottom-cover,diffuser,top-cap,knob}.{stl,3mf}`；
  - `step/{base,bottom-cover,diffuser,top-cap,knob}.step`；
  - `dfm-print-report.json`、`assembly-gate-report.json`、`ortho-compare.json`、`section-xz.svg`、`sculta-build-report.json`。

## 结果

| 指标 | A 组（`DS-test6` Python+`manifold3d`） | B 组（`Sculta v0.4.7` 外部 CLI） |
|---|---|---|
| 建模核心代码量 | 377 行 Python | **66 行 `Sculta-Pipe`**（含 Python 参数驱动 230 行，-39% ~ -82.5%） |
| 全量 5 件装配构建耗时 | ~1–2 s（Python 网格序列化） | **227.27 ms** 引擎 / **485.8 ms** WASM 端到端 |
| `boolean_approximate` / 非流形 | N/A / 0 | **`false` / 0**（全部 5 件水密流形） |
| 导出格式 | 仅 `.stl` | **`.stl` + `.3mf` + 解析 B-Rep `.step` + 4 视图 PNG + SVG** |
| STEP 解析曲面统计 | 无 STEP | **47× `CYLINDRICAL_SURFACE` + 2× `CONICAL_SURFACE`**（`base`: 15+2, `bottom-cover`: 12, `diffuser`: 2, `top-cap`: 14, `knob`: 4） |
| `dfm_gate.py`（v0.10.0+） | `FAIL`（悬空螺柱 + 悬挑键） | **`PASS`**（0 破面、0 悬空平面、0 悬臂内凸筋、0 脆断细柱） |
| `assembly_gate.py` | 未跑 | **`PASS`（5/5 PASS, 0 FAIL）** |
| `ortho_measure.py compare` | `iou=0.9864`, `hd_err=0.008` | **`iou=0.9866`, `f1=0.9977`, `hd_err=0.008`** |

- **实物验证**：本实验为 E2 数字门禁与 ISO STEP 校验；首件打印另行归档 E3。
- **成本**：0 元（开源工具 + 本机算力）。

## 失败与恢复

1. **盲区实证（`sculta lint` ≠ FDM 制造门禁）**：`base` 顶面 360° 平底止口槽翻面打印会在 `Z+1.0 mm` 产生 `315.16 mm²` 空中圆环悬空面，`sculta lint` 报 `clean: true`，由本仓 `dfm_gate.py` 拦截并推动改为 45° 自支撑 V 槽。
2. **语法陷阱（`revolve` 默认向轴线封盘）**：未闭合多边形传给 `revolve` 会自动连接 `r=0` 封实心盘；需用圆锥差集或显式闭合截面绕开。
3. **STEP 倒角面限制**：`bevel(top_rim, 0.8, segs=2)` 在 `.step` 中保留为多边形 `PLANE`（`knob`: 134 平面，`top-cap`: 142 平面），未提升为 `TOROIDAL_SURFACE`/`CONICAL_SURFACE`；若后续加工需要真圆角 B-Rep，仍需 `build123d`/OCCT。

## 人类不可替代的核心判断力

- 识别通用几何引擎 `lint` 与真实 FDM 物理制造性之间的盲区（例如翻面打印 360° 空中圆环桥接、对角拉杆避让 XIAO 与光柱暗影权衡）。
- 审定开源许可证边界（MIT 底座 vs GPL-3.0 外部引擎的进程隔离红线）与 STEP `bevel` 退化边界。

## 结论

- 能力成熟度：从 `M1` 提升至 **`M2`（可用外部可选后端，受本仓门禁约束）**。
- 证据强度：**`E2`**（已完成端到端数字建模、全门禁通过与 ISO STEP 实体解析验证）。
- 可复现性：`reproduced-once`。
- 适用边界：G1–G6 全部通过，**建议批准进入 Phase 2**，作为外部可选 CLI 几何后端接入（强制 `--unit mm --strict`，下游仍必须经过 `dfm_gate.py` 与 `assembly_gate.py`），并保留 Python + `manifold3d` 零外置依赖兜底链路。

## 下一步

1. 在 `scripts/doctor.py` 增加 `sculta` 可选探测（检测本机原生二进制或 `npx sculta-3d` 并打印版本与 GPL-3.0 进程隔离提示）；
2. 新增 `tools/fab_cad/sculta_bridge.py` 轻量桥接（纯 `subprocess` 调用，强制 `--unit mm --strict`，内置 `revolve` 封盘提醒与自动输出 `assembly/` + `print/` + `step/`）；
3. 待本机安装 Bambu Studio / FreeCAD 后，抽检 `/tmp/exp-0103-sculta/step/*.step` 一次 GUI 导入作为补充复核。
