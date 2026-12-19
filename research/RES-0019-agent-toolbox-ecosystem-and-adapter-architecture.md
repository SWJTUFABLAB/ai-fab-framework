---
id: RES-0019
title: 2026 数字制造 AI 工具箱生态全景与可扩展适配器架构调研
type: guide
url: https://github.com/easyeda/easyeda-cli-skill
lifecycle: triaged
evidence: E1
last_verified: 2026-12-19
---

# RES-0019｜2026 数字制造 AI 工具箱生态全景与可扩展适配器架构调研

## 核心问题

1. 除 `easyeda-cli-skill` 外，2025–2026 年在 **PCB/电路仿真/嵌入式 HIL** 与 **3D CAD/无头切片/激光/CNC** 领域，有哪些 AI Agent 友好（CLI / `SKILL.md` / MCP）的开源仓库值得本仓库（MIT + CC BY-SA 4.0）吸纳或桥接？
2. 当本仓库的专业工具箱从当前的 8 个增长到 20–30+ 个时，如何设计**插件契约、渐进披露（Progressive Disclosure）、许可证隔离边界与人机双端用户体验**，避免上下文爆炸、脚本泛滥与依赖地狱？

## 外部声明与权威依据

### 1. 跨领域开源工具箱分级评估（截至 2026-12-19）

#### A 档：高优先补齐短板

| 领域 | 项目与链接 | 协议与隔离方式 | 无头 / CI | 补齐的能力短板 | 关键实测/工程陷阱 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **无头 3D 切片门禁** | PrusaSlicer / [OrcaSlicer CLI](https://printago.io/blog/orca-slicer-cli-reference) / [Bambu Studio CLI](https://printago.io/blog/bambu-studio-cli-reference)（参考 [mcp-prusaslicer](https://github.com/superWorldSavior/mcp-prusaslicer) MIT 契约） | **AGPL-3.0**（严格外部 `subprocess` 隔离） | 是 | 真实耗材克重、打印时长、真实支撑体积与悬垂验证 | Orca/Bambu 单次切片残留 200–500 MB 临时文件须隔离 `--datadir` 并清理；Bambu CLI 无默认超时须配 `--mstpp`；macOS 需隔离 `CFFIXED_USER_HOME` 防崩溃恢复弹窗卡死 |
| **嘉立创 SMT / 4 层** | [easyeda-cli-skill](https://github.com/easyeda/easyeda-cli-skill) + [easyeda-client-cli](https://github.com/easyeda/easyeda-client-cli) | **Apache-2.0**（驱动闭源桌面端 v4.1.118+） | 需本机桌面端（支持 `--headless true`） | 直连立创商城真实封装/料号、4 层板、自动布线与 `PCB_Drc.checkDetailed()`、Gerber + BOM + SMT 贴片坐标（CPL）+ 3D STEP | 网页版不支持；异步写入后需等 5–10s 落盘，超时重入会重复摆放；结合 [jlcparts](https://github.com/yaqwsx/jlcparts) / [jlcpcb-mcp](https://github.com/eyalm321/jlcpcb-mcp) 需区分 **LCSC 零售库存 ≠ JLCPCB SMT 贴片库库存** |
| **SPICE 电路仿真** | [ngspice](https://ngspice.sourceforge.io/docs/ngspice-html-manual/manual.xhtml)（v47，2026-08） | **BSD-3-Clause** | 是（`ngspice -b`） | 模拟/电源/滤波电路 DC/AC/瞬态仿真，直连 `kicad-cli sch export netlist --format spice` | 跳过停更在 v1.5.0 且为 GPL-3.0 的 `PySpice`，直接子进程调用 `ngspice -b`；第三方器件模型需单独提供 |
| **虚拟 MCU / HIL 仿真** | [wokwi-cli](https://github.com/wokwi/wokwi-cli) / [Renode](https://github.com/renode/renode) | **MIT** | 是（Wokwi 需云端 Token；Renode 100% 离线） | 无实物开发板时执行固件串口断言、外设联动与指令覆盖率验证（`wokwi-cli` 内置 MCP） | `wokwi-cli` 强依赖 `WOKWI_CLI_TOKEN`；`Renode` 社区 `Renode_RP2040` 已冻结停更，需按芯片型号核验支持度 |
| **2D 激光优化** | [vpype](https://github.com/abey79/vpype) + 可选 [Boxes.py](https://github.com/florianfesti/boxes) / [svg2gcode](https://github.com/sameer/svg2gcode) | `vpype` **MIT**；`Boxes.py` **GPL-3.0+**（外部 CLI） | 是 | `vpype` 优化激光切割路径（`linemerge`/`linesort`）；`Boxes.py` 生成指接/活页盒体 | 切勿误装 `vpype-gscrib`（GPL-3.0）；`svg2gcode` 需先将形状转为 Path |

#### B 档：进阶外部桥接

- **4 层布线与 CI 打包**：[Freerouting](https://github.com/freerouting/freerouting)（GPL-3.0，Java 25+，`.dsn`→`.ses`）、[KiBot](https://github.com/INTI-CMNB/kibot)（AGPL-3.0 Docker CI）。
- **代码优先子电路与 B-Rep 进阶**：[atopile](https://github.com/atopile/atopile)（MIT）、[SKiDL](https://github.com/devbisme/skidl)（MIT）、[build123d](https://github.com/build123d/build123d)（Apache-2.0，参考 [build123d-mcp](https://github.com/pzfreo/build123d-mcp) / [cli-cad](https://github.com/andrewimm/cli-cad)）、[FreeCADCmd](https://github.com/freecad/freecad) + [CalculiX](https://wiki.freecad.org/FEM_CalculiX)（LGPL/GPL 外部子进程）。

#### C 档：明确避坑与 2026 生态变化预警

- **KiCad SWIG `pcbnew` 退场**：KiCad 10 已于 2026 发布，SWIG `pcbnew` 计划在 **KiCad 11.0 正式移除**；新 IPC 库 [kicad-python](https://pypi.org/project/kicad-python/)（MIT）在 KiCad 9/10 中仍需运行 GUI，无头 `kicad-cli api-server` 到 KiCad 11 才落地。本仓库坚持零依赖 S-expr + `kicad-cli` 是正确主干。
- **Copyleft 传染红线**：`kicad-mcp-pro`（2026 年底转向 AGPL-3.0）、`easyeda-mcp-pro`（AGPL-3.0）、`easyeda2kicad.py`（AGPL-3.0）、`PyMeshLab`（GPL）、`Boxes.py`（GPL-3.0+）严禁合入 MIT 核心代码库或同进程 `import`。
- **协议冲突与停维**：`JITX` 免费版强制 CERN OHL-Permissive v2（与 CC BY-SA 4.0 冲突）；`microcad`（2025-11 归档）与 `Fornjot`（2026-06 关闭）已停维；`LightBurn` 截至 2026 年底无无头批量导出 CLI。

### 2. 多工具箱架构与人机双端 UX 共识

1. **三层渐进披露（[agentskills.io 规范](https://agentskills.io/specification)）与按需工具发现（[Anthropic Advanced Tool Use](https://www.anthropic.com/research/advanced-tool-use)）**：一次性加载 58 个 MCP 工具消耗 ~55K tokens，按需发现可降低 **85%** token 开销并将选工具准确率从 49% 提升至 74%。每个专业工具箱应拆分 `metadata (~100 tokens)` → `SKILL.md (<500 lines)` → `references/`。
2. **许可证与进程边界隔离**：依据 [REUSE / SPDX](https://reuse.software/faq/) 与 [GNU GPL FAQ](https://www.gnu.org/licenses/old-licenses/gpl-2.0-faq.html)，外部 GPL/AGPL/闭源桌面工具一律通过 `subprocess` / 容器隔离边界调用，并在 `adapter.yaml` 声明 `license` 与 `isolation: subprocess`。
3. **三档场景能力套餐（Workshop Profiles）+ 非阻塞降级**：面向人类用户隐藏底层脚本复杂度，提供 `starter`（零安装纯 Python） / `maker-pro`（打样与切片） / `fablab-full`（全能实验室）三档能力视图；未安装的可选适配器平滑降级至零依赖核心，在 `scripts/doctor.py` 与驾驶舱给出透明提示。
4. **五大规模化盲区防护**：外部桌面端静默版本漂移（运行时 `--help` 核对 + 配置快照哈希）、核心目录禁 `import` 许可证污染校验、PR 离线 Mock + 夜间容器真引擎双层测试、上游公开 API 404 离线终态兜底、以及外部工具默认只读 + 路径白名单。

## 转化为本仓库工程落地

- 已落地第一版标准化可选适配器架构：[tools/adapters/README.md](../tools/adapters/README.md)、注册与探测引擎 [tools/adapters/registry.py](../tools/adapters/registry.py)（含 5 个首批只读适配器清单：`easyeda_cli`、`slicer_cli`、`sculta_cli`、`ngspice_cli`、`vpype_cli`）与单元测试 [tools/adapters/test_registry.py](../tools/adapters/test_registry.py)。
- 已接入 [scripts/doctor.py](../scripts/doctor.py)，支持 `--profile starter|maker-pro|fablab-full` 展示三档能力就绪度与每个适配器的许可隔离和降级路径。
- 本研究卡当前保持 `evidence: E1`（外部生态与只读探测验证）；各适配器完成真实板卡/切片端到端 `EXP-XXXX` 实测后再逐项晋级 `E2`。
