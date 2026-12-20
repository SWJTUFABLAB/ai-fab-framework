# 来源注册表 v0.2

本表登记需要持续关注的来源及其变化信号。登记不代表来源中的每项声明都已通过本地验证。

## 字段口径

- **优先级**：P0 直接影响当前项目；P1 影响后续能力；P2 仅观察。
- **检查方式**：事件驱动、里程碑复核或未来另行配置的周期任务。
- **最后核验**：实际读取来源的日期，不是计划日期。
- **状态**：active／watch／paused／deprecated。

## 已登记来源

| Source ID | 来源与 URL | 类型 | 关注技能 | 变化信号 | 优先级 | 检查方式 | 最后核验 | 状态 |
|---|---|---|---|---|---|---|---|---|
| SRC-FAB26-SCHEDULE | [Fab Academy 2026 Schedule](https://fabacademy.org/2026/schedule.html) | 官方课程文档 | FA-00～FA-18、AI-03 | 课程、recitation 或综合项目结构变化 | P1 | 里程碑复核 | 2026-12-03 | active |
| SRC-FAB26-ASSIGN | [Fab Academy 2026 Weekly Assignments](https://fabacademy.org/2026/labs/chaihuo/docs/assignments_requirements/) | 官方任务文档 | FA-00～FA-18 | 任务、验收与源文件要求变化 | P1 | 里程碑复核 | 2026-12-03 | active |
| SRC-BUILD123D | [gumyr/build123d Releases](https://github.com/gumyr/build123d/releases) | 开源 CAD 仓库 | FA-01、FA-02、FA-04、AI-02、AI-04 | `build123d` 版本、`llms.txt` 与 MCP 几何校验更新 | P0 | 事件驱动 | 2026-12-03 | active |
| SRC-KICAD | [KiCad 10 Releases](https://www.kicad.org/blog/2026/10/KiCad-10.0.8-Release/) | 开源 EDA 官方发布 | FA-05、FA-07、AI-02、AI-04 | KiCad 10/11 `kicad-cli`、IPC API 与 MCP 兼容性变化 | P0 | 里程碑复核 | 2026-12-03 | active |
| SRC-ATOPILE | [atopile/atopile](https://github.com/atopile/atopile) & [diodeinc/pcb](https://github.com/diodeinc/pcb) | 开源 Code-EDA 仓库 | FA-05、AI-02、AI-04 | `.ato` / Zener DSL 与 KiCad 10 同步能力更新 | P0 | 事件驱动 | 2026-12-03 | active |
| SRC-SEEED-OPL | [Seeed-Studio/OPL_Kicad_Library](https://github.com/Seeed-Studio/OPL_Kicad_Library) | 官方硬件封装与 Wiki | FA-05、FA-07、FA-08、FA-09、AI-01 | XIAO 系列与 Grove 封装、引脚表或 STEP 模型更新 | P0 | 里程碑复核 | 2026-12-03 | active |
| SRC-PIO-MCP | [jl-codes/platformio-mcp](https://github.com/jl-codes/platformio-mcp) & [hardware-mcp/arduino-mcp-server](https://github.com/hardware-mcp/arduino-mcp-server) | 嵌入式 MCP 仓库 | FA-03、FA-08、FA-09、AI-02、AI-07 | XIAO 板型支持、安全策略与串口断言工具变化 | P0 | 事件驱动 | 2026-12-03 | active |
| SRC-PYTEST-EMB | [espressif/pytest-embedded](https://github.com/espressif/pytest-embedded) & [wokwi/wokwi-cli](https://github.com/wokwi/wokwi-cli/releases) | 仿真与 HIL 测试框架 | FA-03、FA-14、AI-04、AI-05 | Wokwi MCP / XIAO 仿真支持与 `pytest-embedded` 驱动更新 | P0 | 事件驱动 | 2026-12-03 | active |
| SRC-BENCHCAD | [BenchCAD (arXiv:2605.10865v1)](https://arxiv.org/html/2605.10865v1) | 学术基准论文 | FA-01、AI-02、AI-04 | 参数化 CAD 编辑失效模式与新基准发布 | P1 | 里程碑复核 | 2026-12-03 | watch |
| SRC-EMBEDGYM | [EmbedGym (arXiv:2611.21845v1)](https://arxiv.org/html/2611.21845v1) | 学术基准论文 | FA-03、FA-05、AI-01、AI-04、AI-05 | 嵌入式仿真/HIL 评测与数据手册驱动生成开源进展 | P1 | 里程碑复核 | 2026-12-03 | watch |
| SRC-FAB-STUDENT-SITES | [Fab Academy 学员站点（2024–2026 三届 597 人）](https://fabacademy.org/2025/people.html) | 学员一手实录 | FA-01～FA-18（重点 FA-05、FA-07、FA-08、FA-11、FA-14、FA-16） | 新增/更新 System Integration、Final Project、Input/Output Devices 页面与实验室小组实测表 | P0 | 里程碑复核 | 2026-12-05 | active |
| SRC-FAB-NUEVAL | [Fab Academy 评估标准（Final Project / System Integration / General Essentials / Electronics Design）](https://fabacademy.org/2025/nueval/project_requirements.html) | 官方评估标准 | FA-14、FA-16、FA-18 | 15 问、BOM/视频/幻灯片要求与 packaging 定义变更 | P1 | 里程碑复核 | 2026-12-05 | active |
| SRC-BOB | [Bndrwe/bob](https://github.com/bndrwe/bob) | 开源 3D 建模与路径追踪引擎（MIT，Rattle 单文件 1.02 MB，兼容 Sculta-Pipe） | FA-01、FA-02、AI-02、AI-04 | 发布原生 `darwin-arm64` / `win64` 二进制、版本升至 `v0.3+` 或新增 STEP/3MF 导出 | P2 | 里程碑复核 | 2026-12-19 | watch |

## 待登记的来源类别

以下来源在 G0 锁定制件与现场设备后补齐真实 URL、版本和许可信息再入表，不预先编造条目：

- 选定的具体 XIAO SKU、两个 Grove 传感器、低速运动执行器与灯光器件的数据手册。
- 现场数字切割与 3D 打印设备官方手册及板厂（如嘉立创）设计规则页面。
- 与 AI-09 有关的版本监测、知识溯源与证据图谱工具仓库。

## 新增来源检查

- 是否为一手来源；若只有二手报道，能否找到原始论文、仓库或文档。
- 是否有明确版本、维护状态、许可证、运行条件和成本。
- 能否映射到技能点与当前研究问题。
- 什么变化值得再次检查，什么变化可以忽略。
- 是否涉及外部代码执行、私有数据、采购或设备安全。

## 变更记录

| 日期 | Source ID | 变化 | 对研究队列／技能的影响 |
|---|---|---|---|
| 2026-12-04 | MODULE | 建立注册表；仅登记已实际核验的两条 Fab Academy 来源 | 后续来源需按检查规则进入 |
| 2026-12-04 | SRC-BUILD123D～SRC-EMBEDGYM | 完成首轮前沿技术调研，登记 8 组 P0/P1 一手工具与基准论文来源，并生成 `RES-0001`～`RES-0008` | 支撑 `Q-0002`、`Q-0003`、`Q-0004`、`Q-0006` 进入本地复现实验阶段 |
| 2026-12-05 | SRC-FAB-STUDENT-SITES、SRC-FAB-NUEVAL | 新增两条例外来源：学员一手实录站点（2024–2026 三届）与官方评估标准；同步证伪「GitLab 源码捷径」 | 生成 `RES-0011`～`RES-0013` 与 `LSN-0009`～`LSN-0012`，回写 `FA-05`（新增网络连通图 DRC 与铣板间距门禁）；全部为 `evidence: E1` |
| 2026-12-05 | SRC-FAB-STUDENT-SITES | 补完 2024 届定向交叉验证（`extractions-2024.jsonl` 9 条 / 7 URL；三届合计 79 条抽取、38 位独立学员） | 新建 `FA-11`（机械／机器设计）与 `FA-14`（系统集成）draft 卡（`maturity: M1` / `evidence: E1`）；把限位完整包络、嵌入式光学视窗、线缆出口净空与 EE 标准接线图、PCB 网络连通图（BFS/并查集零孤岛）回写为 `AGENTS.md` §2.1 第 7–9 条与第 6 项硬 DRC；4 张 LSN 与 2 张新技能卡均未升级 |
| 2026-12-19 | SRC-BOB | 新增 `Bndrwe/bob`（`v0.1.5`，MIT，1.02 MB 单文件 Sculta 兼容建模 + CPU 路径追踪渲染器）为 `watch` 项 | 记入研究队列 `Q-0012`，待官方发布原生 `darwin-arm64`/`win64` 二进制且版本趋稳后，评估通过 `tools/adapters/` 接入作为 Stage 1 离线写实渲染适配器 |
