---
id: RES-0018
title: Sculta 纯 Rust 无头 3D/B-Rep 引擎调研与引入可行性评估
type: doc
url: https://github.com/wrong-nebula/sculta
owner: ai-digital-fabrication
skills:
  - FA-02
  - FA-03
  - AI-04
projects: []
lifecycle: validated
maturity: M2
evidence: E2
created: 2026-12-17
last_verified: 2026-12-17
---

# RES-0018｜Sculta 纯 Rust 无头 3D/B-Rep 引擎调研与引入可行性评估

> **本地研判结论（`validated` · M2 · E2）**：**已完成 [EXP-0103](../experiments/EXP-0103-sculta-vs-manifold3d-enclosure-ab.md) 真实五件套外壳 A/B 实测（G1–G6 全部 PASS：`dfm_gate.py` PASS、`assembly_gate.py` 5/5 PASS、`ortho_measure.py` `iou=0.9866`、全量构建 `227 ms`、导出 47× `CYLINDRICAL_SURFACE` + 2× `CONICAL_SURFACE` 毫米级 STEP）。批准作为「可选外部几何后端（CLI / MCP）」进入 Phase 2 桥接开发，不替代现有 `tools/fab_cad/` 单源参数契约与 `tools/fab_gates/` 硬件制造门禁。**

## 1. 仓库快照与许可证红线

| 字段 | 核验值（2026-12-17） | 备注 |
|---|---|---|
| 仓库地址 | <https://github.com/wrong-nebula/sculta> | 曾用名 `wrong-nebula/forma`（2026-12 更名） |
| 最新发布版本 | `v0.4.7`（2026-12-14）；主干 `0.4.8-dev` | 高频周更期，处于早期 0.4.x 阶段 |
| 开源协议 | **`GPL-3.0-or-later`**（自 `v0.4.2` 切换） | **红线**：本仓 `tools/` 为 MIT，禁止静态链接或合入源码/WASM |
| 运行形态与体积 | 原生二进制 ~1.7–1.8 MB（Linux/macOS/Windows）；npm WASM `sculta-3d` ~0.8 MB；独立 MCP `sculta-mcp`（4 工具） | 零 GPU 依赖，内存占用约 6–14 MB RSS |
| 默认单位 | **米（metres）** | 接入硬件工程必须强锁 `units("mm")` 或 `--unit mm` |

### MIT vs GPL-3.0 架构隔离原则

- **允许（推荐）**：用户本机自行安装 `sculta` 原生二进制或通过外部 MCP 挂载，本仓通过 `subprocess` 调用外部 CLI 读写 `.sculta` / `.stl` / `.3mf` / `.step` 文件——与调用 **KiCad 9 `kicad-cli`（同样为 GPL-3.0）** 的架构边界完全一致，保持本仓 100% MIT 合规。
- **禁止**：将 `sculta` 的 Rust 源码或 `sculta-3d` WASM 包直接 vendoring / 静态打入本仓 `tools/` 或 MIT/闭源 Web 前端（如直接 `import` WASM 到驾驶舱前端会触发 GPL 衍生合规审查）。

## 2. 外部宣称能力 vs 本地核验边界

严格区分作者 README 宣称、社区第三方评测与本仓本地验证状态：

| 能力项 | 作者宣称（外部来源） | 社区/第三方反馈与限制 | 本地验证状态 |
|---|---|---|---|
| **声明式管道与语义选择器** | `Sculta-Pipe`（`box \| bevel \| shell \| cut`）+ `vertical` / `top_rim` / `outer_rim` 等语义选择器，免写易碎顶点索引 | 工业几何件结构清晰、易修改；美学有机造型细节弱于 Blender | 待 `EXP-0103` 实测 |
| **原生 B-Rep STEP 导出** | 解析提升 `PLANE` / `CYLINDRICAL` / `CONICAL` / `SPHERICAL` / `TOROIDAL` 曲面至 ISO 10303-21 `.step` AP214（宣称过 OpenCASCADE 8.0 校验），同步支持 `.3mf` / `.stl` / `.glb` | 变形或导入网格会退化为水密平面面片；需在 FreeCAD / Bambu Studio 实测曲面可用性 | 待 `EXP-0103` 实测 |
| **严格布尔与即时自检** | `--strict` 遇到近似布尔偏移直接退出码 3 并回滚（`SCULTA_BOOLEAN_APPROXIMATE`）；`inspect` / `lint` 输出壁厚（`min/p01/med`）、孔/凸台识别与零件接触图（`INTERSECTING/CONTACT/NEAR_GAP/DISJOINT`） | 仅覆盖通用几何与接触图，**不含** FDM 悬空平底面、小面积悬臂内凸筋、脆断细立柱、旋转卡口扫掠撞柱等制造规则 | 待 `EXP-0103` 实测 |
| **Token 节省与速度** | 宣称相比 headless Blender 5.3（`bpy`）冷启动快 ~77×–89×，完成 token 少 3.49× | 独立实测（2026-12-15 YouTube A/B 对比）未复现 3.5× token 节省（对比脚本化 Blender 两者成本接近）；速度优势真实存在 | **不采信 3.5× 宣称**，以 `EXP-0103` 实测为准 |
| **零 GPU 四视图与工程图** | `sculta render`（~2.8 ms 产出 4 视图 PNG）与 `sculta draw`（带尺寸标注 1200×900 SVG） | 与本仓 `dfm_gate.py --render` + `profiles.py slice` 功能有重叠，可互补不可直接替代真 STL 切片审计 | 待 `EXP-0103` 实测 |

## 3. 与本仓现有 3D 能力栈的互补分析

当前本仓 `tools/fab_cad/` 以零依赖 Python（`primitives.py`、`profiles.py`、8 个领域原语）+ 可选 `manifold3d`（CSG）+ 可选 `build123d`/`cadquery`（`step_export.py`）为主：

1. **核心短板（`sculta` 能直接补齐）**：
   - `manifold3d` 仅输出三角网格 `.stl`，编写倒圆角（`bevel`/`fillet`）、等厚抽壳（`shell`）、真实螺旋螺纹（`thread`）、D-flat 轴孔与扫掠（`sweep`）代码冗长且易出细碎悬空面；
   - `step_export.py` 依赖 OpenCASCADE（安装包 >300 MB），绝大多数教师与 Agent 环境未装而跳过 STEP 导出；`sculta` 单二进制 1.7 MB 即可同步出 `.stl` + `.3mf` + 解析 `.step`。
2. **本仓不可替代的护城河（必须保留）**：
   - `catalog/` 112+ 张实测 COTS 器件卡与 `constraints.yaml` / `genome.json` 单源参数锁定；
   - `tools/fab_gates/dfm_gate.py`（水密 + 悬空 90° 平面 + `CANTILEVER_OVERHANG_RIB` 小面积悬臂内凸筋 + `FRAGILE_VERTICAL_PIN` 脆断细立柱）与 `assembly_gate.py`（同心分区 + 旋转扫掠防撞柱 + 双重锁紧冲突）；
   - 与 KiCad 9 2 层 PCB、PlatformIO 固件及离线 3D 驾驶舱的端到端联动。

## 4. 渐进接入路线（需经 `EXP-0103` 门禁放行）

1. **Phase 1（当前）**：执行 [EXP-0103](../experiments/EXP-0103-sculta-vs-manifold3d-enclosure-ab.md) 控件 A/B 实测，验证真实外壳建模、解析 STEP 导出与 `dfm_gate` / `assembly_gate` 联动效果。
2. **Phase 2（通过后）**：在 `scripts/doctor.py` 增加 `sculta` 可选探测；新增 `tools/fab_cad/sculta_bridge.py`（纯 `subprocess` 调用外部 `sculta`，强制 `--unit mm --strict`），输出统一落入 `design/exports/{assembly,print}/` 并由现有门禁把关。
3. **Phase 3（双轨稳定）**：保持 Python + `manifold3d` 作为零外置二进制兜底内核，`sculta` 作为推荐的进阶外壳/STEP 后端。

## 5. 引用来源

- Sculta 官方仓库与 README：<https://github.com/wrong-nebula/sculta>
- Sculta Releases（含 `v0.4.7` 原生包与 `v0.4.2` GPL-3.0 变更记录）：<https://github.com/wrong-nebula/sculta/releases>
- 独立社区 A/B 对比视频（Claude Code + Sculta vs Blender，2026-12-15）：<https://www.youtube.com/watch?v=ruE12tnSDI8>
