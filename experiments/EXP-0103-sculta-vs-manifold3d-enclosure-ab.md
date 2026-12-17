---
id: EXP-0103
title: Sculta 外部几何后端 vs Python+manifold3d 硬件外壳 A/B 评估方案
project: desk-lantern-pomodoro
skills:
  - FA-02
  - FA-03
  - AI-04
status: planned
reproduction_status: not-tested
date: 2026-12-17
evidence_before: E1
evidence_after: E1
---

# EXP-0103｜Sculta 外部几何后端 vs Python+manifold3d 硬件外壳 A/B 评估方案

关联调研证据卡：[RES-0018｜Sculta 纯 Rust 无头 3D/B-Rep 引擎调研与引入可行性评估](../research/RES-0018-sculta-pure-rust-cad-engine-evaluation.md)。

## 假设与通过条件

**核心假设**：在保持 `constraints.yaml` / `genome.json` 单源参数与本仓下游硬门禁（`dfm_gate.py`、`assembly_gate.py`、`ortho_measure.py`）不变的前提下，将外部 CLI `sculta`（`v0.4.7+`，`--unit mm --strict`）作为可选 3D 建模后端，能够在不降低制造合规率的前提下，显著改善倒角/抽壳/D-flat 等机械特征编写效率，并零重依赖产出真实可用的解析 B-Rep `.step` + `.3mf` + `.stl`。

**量化通过门槛（全部满足才进入 Phase 2 `sculta_bridge.py` 开发）**：

| 序号 | 评估维度 | Go（通过）门槛 | No-Go（拒绝/退回观察）红线 |
|---|---|---|---|
| G1 | **真引擎 FDM 制造门禁** | 打印态 5 个 STL 运行本仓 `dfm_gate.py`（v0.10.0+）：`status == PASS`，`open_edges == 0`，`non_manifold_edges == 0`，`unsupported_flat_overhang_parts == []`，`cantilever_overhang_rib_parts == []`，`fragile_vertical_pin_parts == []` | 任一打印件出现破面、非流形、悬空平面或小面积悬臂内凸筋且无法通过参数化修复 |
| G2 | **装配防干涉门禁** | 同心分区、螺柱与配合副通过 `assembly_gate.py`（`ASM-ZONE-01` / `ASM-SWEEP-01` / `ASM-LOCK-01` 0 FAIL）；`sculta lint` 接触图无意外 `INTERSECTING` | 布尔近似静默偏移（`boolean_approximate == true`）或装配干涉无法收敛 |
| G3 | **概念轮廓保真度** | 装配态四视图运行 `ortho_measure.py compare` 达到 `silhouette_iou >= 0.90` 且 `hd_error <= 0.03` | 单位缩放异常（m/mm 错位）或轮廓严重漂移 |
| G4 | **解析 B-Rep STEP 真实可用性** | 导出的 `.step` 在 FreeCAD 或 Bambu Studio 中无报错打开，尺寸误差 `<= 0.05 mm`，且圆柱/止口/螺孔保留解析 `CYLINDRICAL_SURFACE`（而非全部退化为碎三角面） | STEP 无法导入、单位错乱（放大 1000×）或全部退化为纯平面面片 |
| G5 | **工程收益与稳定性** | 相比基线 `manifold3d` 脚本，建模代码行数减少 `>= 30%` 或新增真倒角/D-flat/止口特征零手工修补，且单次全量构建耗时 `<= 500 ms` | 语法表达复杂孔位/阵列比 Python 更繁琐，或频繁触发 `SCULTA_BOOLEAN_APPROXIMATE` 难以绕开 |
| G6 | **许可证与架构隔离** | 全程仅通过独立外部进程调用 `sculta` CLI，仓库内不引入任何 GPL-3.0 源码或 WASM 静态依赖 | 必须链接或打包 `sculta` 源码/WASM 才能实现目标功能 |

## 环境与版本

- **物理环境基线**：参考 [context/lab-profile.md](../context/lab-profile.md)（Bambu Lab A1，0.4 mm 喷嘴，PLA/PETG）。
- **主机环境**：macOS（Apple Silicon / Intel）或 Linux，Python 3.9+。
- **A 组（基线）**：`Python 3.9 + manifold3d`（现有 `DS-test6` `desk-lantern-pomodoro/generators/generate_cad.py`）。
- **B 组（实验组）**：外部独立安装的 `sculta v0.4.7+` 原生二进制（SHA-256 校验安装至 `~/.local/bin/sculta`）或 `npx -y sculta-3d@0.4.7`；许可证 `GPL-3.0-or-later`（仅子进程调用，隔离于本仓 MIT 代码）。
- **统一裁判**：本仓 `v0.10.0+` 工具链（`tools/fab_gates/dfm_gate.py`、`tools/fab_gates/assembly_gate.py`、`tools/fab_cad/ortho_measure.py`、`tools/fab_cad/profiles.py slice`）。

## 输入与传统基线参考

- **统一测试基准件**：`desk-lantern-pomodoro`（Ø72 × H56 mm 桌面提灯光柱番茄钟，5 个打印件：`base`、`bottom-cover`、`diffuser`、`top-cap`、`knob`）。
- **必须同步修复的 4 项基线真实结构缺陷**（用于检验 `sculta` 能否直接解决真实工程痛点）：
  1. `knob`：将纯圆孔 Ø6.1 mm 升级为带 **EC11 D-flat 切平**（轴径 Ø6.0 + 0.15 mm 间隙，扁位 4.5 mm）的防打滑盲孔，并加顶部 0.8 mm 外缘倒角；
  2. `base` + `diffuser`：移除外露的 Ø4.2 mm 悬挑定位键与穿透底座外圈的通孔，改为 **360° 连续同心止口槽**（`R=30.6..32.2 mm`, 深 `1.0 mm`）防漏光定位；
  3. `base` 底盖螺柱：4 根内凸螺柱从 `Z=2.0` 完整延伸扎根至顶板底面 `Z=11.2`（消除打印态离底板 `1.0 mm` 悬空）；
  4. `top-cap` 锁紧与防暗影：评估将 `Y=±20 mm` 不透明 Ø6 mm 竖柱替换为不遮挡主发光面的细筋或阶梯止口配合，并保证与 XIAO 顶面净空 `>= 1.5 mm`。
- **A 组历史基线数据**（实测自 `DS-test6` `desk-lantern-pomodoro`）：
  - 代码量：`generate_cad.py` 约 350 行 Python；
  - 导出格式：仅 `.stl`（无 `.step` / `.3mf`）；
  - `dfm_gate.py`（v0.10.0 含 `CANTILEVER_OVERHANG_RIB`）：`FAIL`（检出 `base.stl` 4 根 14.67 mm² 悬空螺柱 + `diffuser.stl` 3 处 5.11 mm² 悬挑定位键）；
  - `ortho_measure.py compare`：`silhouette_iou = 0.9864`，`hd_error = 0.008`。

## 执行记录

> 状态：`planned`（尚未执行，以下为标准执行步骤模板，跑完后按实测结果如实回填）。

1. **准备沙箱目录**（不污染主仓，置于独立临时实验目录如 `/tmp/exp-0103-sculta/`）：
   ```bash
   sculta --version
   ```
2. **编写单源参数驱动脚本**：用 Python 读取锁定尺寸生成 `enclosure.sculta`（首行强制声明 `units("mm")`），分别导出装配态与翻面打印态的 `.stl`、`.3mf` 与 `.step`：
   ```bash
   sculta eval --unit mm --strict --critique \
     --out /tmp/exp-0103-sculta/print/base.stl \
     --out /tmp/exp-0103-sculta/step/base.step \
     /tmp/exp-0103-sculta/base.sculta
   ```
3. **运行本仓硬门禁与对比裁判**：
   ```bash
   python3 tools/fab_gates/dfm_gate.py /tmp/exp-0103-sculta/print --render /tmp/exp-0103-sculta/dfm-print.png
   python3 tools/fab_gates/assembly_gate.py /tmp/exp-0103-sculta/assembly-spec.json --out /tmp/exp-0103-sculta/assembly-report.json
   python3 tools/fab_cad/profiles.py slice /tmp/exp-0103-sculta/assembly -o /tmp/exp-0103-sculta/section-xz.svg --plane xz
   ```
4. **STEP 真实软件抽检**：用 FreeCAD / Bambu Studio 打开导出 `.step` 文件，检查边界盒毫米尺寸、`CYLINDRICAL_SURFACE` 实体数量及切片预览是否 0 支撑。
5. **记录耗时、回滚次数与人工修正记录**，填入下方「结果」与「失败与恢复」章节。

## 产物

- 实验脚本与输出目录（执行后归档关键报告与截图，不提交临时大文件）：待执行。

## 结果

- 数字验证：待执行（填写 `dfm_gate.py`、`assembly_gate.py`、`sculta lint`、`ortho_measure.py` 实测 JSON 关键字段）。
- 实物验证：本实验聚焦 E2 数字门禁与 STEP/切片验证；若需 E3 首件打印，另建首件卡尺记录。
- 一次通过率：待执行。
- 总耗时与 AI／人工耗时（对比传统基线）：待执行。
- 人工干预与返工：待执行。
- 成本：免费开源工具（本机算力）。

## 失败与恢复

待执行（如遇 `SCULTA_BOOLEAN_APPROXIMATE`、共面布尔退化、STEP 曲面降级或与 `dfm_gate` 冲突，必须如实记录原貌与绕行成本，不得掩盖）。

## 人类不可替代的核心判断力

- 识别通用几何引擎 `lint` 与真实 FDM 物理制造性之间的盲区（例如“几何合法但层间受拉易断”、“无碰撞但遮挡灯柱光学均匀性”）。
- 审定开源许可证边界（MIT 底座 vs GPL-3.0 外部引擎的进程隔离红线）。

## 结论

- 能力成熟度：待实测判定（当前 `M1`）。
- 证据强度：当前 `E1`（实测通过 G1–G6 后升级为 `E2`）。
- 可复现性：`not-tested`。
- 适用边界：若通过，仅作为外部可选 CLI/MCP 几何后端接入，保留 `manifold3d` 兜底链路。

## 下一步

1. 在本机安装 `sculta v0.4.7+` 原生二进制并执行上述 5 步实测；
2. 回填实测数据至本文件，将 `status` 更新为 `passed` / `partial` / `failed`；
3. 若全部 G1–G6 通过，再启动 `scripts/doctor.py` 探测与 `tools/fab_cad/sculta_bridge.py` 轻量桥接开发，并同步更新 [RES-0018](../research/RES-0018-sculta-pure-rust-cad-engine-evaluation.md) 生命周期为 `validated`。
