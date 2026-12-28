# 自主迭代学习型知识库 v0.1

- 日期：2026-12-04（最新更新：2026-12-10）
- 状态：模块规则草案；尚未开启定时采集或外部代码自动执行
- 定位：连接技术前沿、技能树、实验项目与经验复用的学习系统，而不是资料收藏夹

## 1. 核心模型：两条循环、一个主干

### 外部学习循环｜Outside-in

```text
来源注册与变化监测
  → 去重、版本和许可证检查
  → 提取原子结论，保留外部来源
  → 映射技能点与能力缺口
  → 选择观察／复现／项目验证
  → 根据证据更新技能状态
  → 产生新的研究问题与来源
```

解决“世界正在发生什么、哪些进展与本项目有关、哪些值得亲自验证”。

### 内部学习循环｜Inside-out

```text
实验／项目记录
  → 现象、失败、人工干预与根因
  → 经验卡 Lesson
  → 可复用模式 Pattern／反模式 Anti-pattern
  → 更新模板、Genome、生成器、检查规则或教学方法
  → 在下一任务中复用并记录效果
```

解决“我们亲自学到了什么、哪些经验只在特定条件成立、如何避免重复踩坑”。

### 共同主干

技能树、研究队列和 E0–E3 证据等级是两条循环的共同主干。知识条目不能只连接到 URL，必须连接到能力、实验、项目或明确的研究缺口。

## 2. 四层知识，不混写为“事实”

| 层 | 保存什么 | 不能做什么 |
|---|---|---|
| 外部来源层 | 官方文档、论文、仓库、模型、案例、发布与版本变化 | 不把作者宣传直接写成本地已验证能力 |
| 能力知识层 | 技能映射、原子结论、适用条件、矛盾、缺口和验证状态 | 不用资料数量替代能力成熟度 |
| 实践经验层 | 实验观察、失败、根因、修复、测量、经验、模式和反模式 | 不从单次偶然成功归纳普遍规律 |
| 决策与溯源层 | 采纳／拒绝、修改原因、版本、许可、弃用与替代关系 | 不静默覆盖旧结论或删除失败历史 |

外部结论与本地观察必须分字段保存；出现冲突时保留双方来源和条件，进入复核队列。

## 3. 知识对象与存放位置

首版精简对象数量以降低维护摩擦：将外部研究笔记与资源卡合并为统一的 `Resource Card`，其余卡片均明确存放子目录与命名规范（详见 [AGENTS.md](../AGENTS.md)）。

| 对象 | 作用 | 存放位置／模板 |
|---|---|---|
| Source | 持续关注的官方来源及其更新方式 | [source-registry.md](source-registry.md) |
| Resource / Research | 技术进展、论文、工具、模型、仓库及其能力与证据 | `research/RES-XXXX-*.md`，[resource-card 模板](../templates/resource-card.md) |
| Question | 待研究问题及其优先级、触发条件与下一步 | [research-queue.md](research-queue.md) |
| Experiment | 原始输入、环境、操作、日志和结果 | `experiments/EXP-XXXX-*.md`，[experiment-report 模板](../templates/experiment-report.md) |
| Lesson / Pattern | 从实践中提炼、带适用边界的经验、模式与反模式 | `knowledge/lessons/LSN-XXXX-*.md`，[lesson-card 模板](../templates/lesson-card.md) |
| Review | 阶段性汇总、冲突、弃用和能力状态变化 | `knowledge/reviews/REVIEW-XXXX-*.md`，[knowledge-review 模板](../templates/knowledge-review.md) |
| Decision | 为什么采纳、拒绝或修改某条规则 | `docs/` 与相关资产版本记录 |

`research/` 保存外部研究与资源卡，`experiments/` 和 `projects/` 保存原始证据，`knowledge/` 保存注册表、研究队列、经验卡（`lessons/`）和复盘（`reviews/`），`skills/` 保存当前能力状态。内容通过相对路径链接关联，并由 [scripts/validate_repo.py](../scripts/validate_repo.py) 自动校验链接与证据门禁。

## 4. 生命周期与晋级规则

### 研究条目

```text
inbox → triaged → queued → testing → validated → distilled
                  ↘ rejected / watch / deprecated
```

- `inbox`：只完成来源和版本记录，尚未判断价值。
- `triaged`：已去重并映射技能点，明确为什么关注。
- `queued`：已有可执行的下一步和优先级。
- `testing`：正在本地复现或进入项目验证。
- `validated`：结论在指定条件下成立，并链接对应证据。
- `distilled`：已转化为技能更新、经验、模式或设计规则。
- `watch`：暂不投入，但保留变化触发条件。
- `rejected`：与范围不符、证据不足或成本不合理，必须写明原因。
- `deprecated`：曾被采纳但后来被新版、反证或工艺变化替代，保留历史。

### 经验与模式

- 单次实验只能先形成 `draft lesson`。
- 经验必须链接原始实验／项目证据、环境、失败或成功条件和适用边界。
- 在另一任务中复用后，记录“仍然有效／需要修改／失效”。
- 至少经过一次跨任务复用，才可成为 `validated pattern`；否则保持候选状态。
- 负结果、无效路线和人工补救同样是知识，不得只保留最佳路径。

证据强度继续沿用 E0–E3，不另建一套容易混淆的评分。

## 5. 自主运行的最小闭环

每一轮学习任务都应产出以下结果，而不是只返回一份新闻摘要：

1. **发现了什么**：新增或变化来源、版本、差异与链接。
2. **与什么有关**：对应技能点、项目需求或现有经验。
3. **是否可信**：外部声明、本地证据、冲突和许可证状态。
4. **改变了什么**：研究队列、待复现任务或拟更新的能力状态。
5. **下一步做什么**：最小实验、负责人／Agent、所需上下文和通过条件。
6. **需要谁批准**：代码执行、投板、上机、安全规则、公开发布或高成本行动。

一次扫描如果没有价值，可以只记录“无重要变化”和检查时间，不为了显得活跃而制造摘要。

## 6. 自动化权限边界

### 可在明确来源和规则内自动完成

- 获取公开来源、记录检查时间、比较版本与变更。
- 去重、索引、提取候选结论、映射技能点和生成研究建议。
- 更新 `inbox`、来源检查状态、冲突提醒和待复核清单。
- 对项目自有、已审查的生成器与测试执行预先授权的数字验证。

### 必须另行授权或人工批准

- 执行来源不明或尚未审查的外部仓库、安装脚本和依赖。
- 访问私有凭据、向外部服务发送项目资料或忽略许可证。
- 自动投板、采购、控制加工设备、修改安全边界或无人值守运行。
- 没有对应证据就把技能提升到 E2／E3，或把单次经验晋级为通用模式。
- 自动删除矛盾、失败、旧版本和弃用记录。

“自主学习”首先意味着能持续提出更好的问题并管理证据，不等于可以无边界执行代码或机器。

## 7. 去重、版本与冲突

每条来源尽量保存：

- 规范化 URL、作者／机构、来源类型和发布日期；
- 仓库 tag／commit、工具／模型版本、文档版本或固件版本；
- 获取日期、最后核验日期、许可证和访问限制；
- 对应技能点、项目、实验、经验和替代关系；
- 关键结论的原文位置或摘要，以及本地判断。

同一资源的新版本应形成变化记录，不覆盖旧版复现环境。失效链接可标记，不应让关键结论失去最后已知来源。相互矛盾的技术结论应按硬件、材料、版本、设备和测试方法拆分条件。

## 8. 复盘节奏与触发器

暂不锁定固定日历频率，先使用事件驱动：

- 发现重要来源或版本变化时，更新研究队列。
- 每个实验结束后，完成经验提炼，无论成功或失败。
- 每个项目阶段门结束后，更新相关技能卡和反模式。
- 第二个 Genome、第二个项目或跨设备复现时，检查旧经验是否真正可迁移。
- 阶段性 Review 负责合并重复经验、处理冲突、弃用过时资源并重新排序研究队列。

未来若要开启定时任务，应另行确定来源范围、频率、时区、预算、通知方式和静默规则；本文件本身不创建定时任务。

## 9. 衡量学习是否发生

- **有效转化**：多少来源进入了复现、实验或明确的拒绝，而非长期堆在 inbox。
- **证据增长**：多少技能从 E0／E1 进入 E2／E3，是否有对应原始证据。
- **经验复用**：多少 Lesson 被下一任务实际调用，效果如何。
- **重复避免**：是否减少已知错误、错误工具路线和重复研究。
- **冲突处理**：多少过期、矛盾和失效结论被识别并保留处理记录。
- **缺口收敛**：研究问题是否被关闭、拆分或转化成了新能力。

不以收藏页面数、摘要字数、向量库大小或扫描频率作为核心成功指标。

## 10. MVP 落地顺序

1. 使用来源注册表、研究队列和三类模板，先以“人工发起 + Agent 执行”跑通闭环。
2. 用 Fab Genome 的真实实验产生第一批 Lesson，检查模板是否能保留根因和适用边界。
3. 再把重复、稳定的公开来源监测与索引步骤自动化。
4. 只有当条目和关联明显增加后，才考虑数据库、全文索引或向量检索；首版仍以 Markdown、结构化字段和链接为准。

## 11. 当前文件与知识资产总览（截至 2026-12-24）

- **制度与模板**：[AI Agent 协作契约](../AGENTS.md) ｜ [正交三视图定妆板提示词模板](../templates/ortho-3view-prompt-template.md) ｜ [来源注册表](source-registry.md) ｜ [研究队列](research-queue.md) ｜ [经验卡模板](../templates/lesson-card.md) ｜ [阶段复盘模板](../templates/knowledge-review.md) ｜ [人机对标模板](../templates/diff-report.md) ｜ [仓库校验脚本](../scripts/validate_repo.py)
- **垂类领域知识包（`knowledge/domains/` + `catalog/`）**：[微型多旋翼领域工程规范（Micro-UAV Domain Pack）](domains/micro-uav.md) ｜ [微型无人机 COTS 参数库](../catalog/micro-uav/README.md)（8 张 E1 卡 + `tools/fab_gates/uav_gate.py`）｜ [激光切割箱体与板材结构规范（Laser-Enclosure Domain Pack）](domains/laser-enclosure/rules.md)（19 条硬规则 + [避坑种子](domains/laser-enclosure/seed-pitfalls.yaml) + [多光源材料工艺 Schema](domains/laser-enclosure/material-process-schema.yaml) + `catalog/laser-enclosure/` 8 张 E1 板材与五金卡 + `tools/fab_cad/laser_primitives.py` + `tools/fab_gates/laser_gate.py`）
- **前沿技术研究卡（`research/RES-0001` ~ `RES-0029`，共 29 篇）**：最新新增 [RES-0029｜2025–2026 主流与热门 3D 打印机全景能力矩阵、切片器 `.3mf` 方言与光固化分流边界调研](../research/RES-0029-2026-mainstream-3d-printer-profiles-and-slicer-dialects.md)、[RES-0028｜多色 FDM 3D 打印工艺决策树、AMS 换色经济学、Bambu/Orca `.3mf` 装配体规范与切片自动化制造体验调研](../research/RES-0028-multicolor-fdm-3mf-and-print-ux-pipeline.md)、[RES-0027｜L1/L2/L3 曲面功能岛、双内核无体素精密接口、受限 CAD DSL / 字段级 SSOT DAG 与首件装配率基准调研](../research/RES-0027-l1-l2-l3-functional-islands-dual-kernel-and-ssot-dag.md)、[RES-0026｜离线 WebGL 驾驶舱无头视觉回归判据与 image_to_3d / laser_slicer 适配器桥接边界调研](../research/RES-0026-cockpit-visual-regression-and-final-adapters.md)、[RES-0025｜单源原理图/PCB 网表架构、FreeRouting Specctra DSN/SES 高密回环与 KiCad 10/11 IPC API 迁移调研](../research/RES-0025-single-source-eda-freerouting-and-kicad-ipc-api.md)、[RES-0024｜创客高频传动机构原语、FDM 工艺补偿、纯标准库 3D 扫掠碰撞与单源运动学 Schema 调研](../research/RES-0024-maker-transmission-primitives-and-kinematics.md)、[RES-0023｜效果图 → 3D 网格 → 2D 激光切片开源仓库、计算制造方法论与三轨路由调研](../research/RES-0023-render-to-3d-to-laser-slicer-landscape.md)、[RES-0022｜激光切割产品级结构语法、xTool 生态审计、计算制造论文与光学热安全工艺调研](../research/RES-0022-laser-design-craft-and-xtool-ecosystem.md)、[RES-0021｜创客激光切割结构谱系、Fab Academy 实证公差与现场施工工艺全景调研](../research/RES-0021-maker-laser-structures-and-fabacademy.md)（配套柴火一页纸激光标定卡 [EXP-0106](../experiments/EXP-0106-chaihuo-laser-calibration-card.md)）、[RES-0020｜AI 30 秒 WOW 外观流与「AI 有机外衣 + 参数化 COTS 内胆」混合制造管线调研](../research/RES-0020-ai-wow-id-and-hybrid-organic-shell-pipeline.md)（配套原型实验 [EXP-0104](../experiments/EXP-0104-star-nightlight-hybrid-shell.md) 与跨形态复用验证 [EXP-0105](../experiments/EXP-0105-cloud-nightlight-hybrid-reuse.md)，已落地通用引擎 [`tools/fab_cad/organic_shell.py`](../tools/fab_cad/organic_shell.py) 与可选适配器 [`tools/adapters/image_to_3d/`](../tools/adapters/image_to_3d/adapter.json)）、[RES-0019｜2026 数字制造 AI 工具箱生态全景与可扩展适配器架构调研](../research/RES-0019-agent-toolbox-ecosystem-and-adapter-architecture.md)（配套可选适配器规范 [tools/adapters/README.md](../tools/adapters/README.md)）、[RES-0018｜Sculta 纯 Rust 无头 3D/B-Rep 引擎调研与引入可行性评估](../research/RES-0018-sculta-pure-rust-cad-engine-evaluation.md)（配套评估方案 [EXP-0103](../experiments/EXP-0103-sculta-vs-manifold3d-enclosure-ab.md)）、[RES-0017｜微型多旋翼重量、推重比与 FDM 工艺红线基准调研](../research/RES-0017-micro-uav-benchmarks-and-thrust-data.md)、[RES-0016｜效果图 → 正交三视图 → 参数化 CAD 模型的 2026 成熟管线与确定性裁判调研](../research/RES-0016-render-to-ortho-to-parametric-cad-pipeline.md)
- **阶段工程复盘（5 篇）**：
  - [REVIEW-0001｜Project 01 设计完成态复盘](reviews/REVIEW-0001-project01-design-complete.md)
  - [REVIEW-0002｜Project 01 机械 DFMA 迭代复盘](reviews/REVIEW-0002-project01-mechanical-dfma-iteration.md)
  - [REVIEW-0003｜Project 01 视觉复审到自动化门禁闭环（v0.8.2 → v0.9.1）](reviews/REVIEW-0003-project01-v082-to-v091-visual-audit-to-automated-gates.md)
  - [REVIEW-0004｜Wave 3 & Wave 4 盲测总复盘（pilot-04 ~ pilot-08 连续满分与底座泛化验证）](reviews/REVIEW-0004-wave3-wave4-blind-evals-pilot04-to-pilot08.md)
  - [REVIEW-0005｜Agent vs. 人类作者首次系统对标复盘（pilot-01 / 02 / 03 / 09 盲测解封审计）](reviews/REVIEW-0005-agent-vs-human-author-diff-audit.md)
- **最新实证经验卡（`lessons/LSN-0001` ~ `LSN-0042`，共 42 张）**：
  - `LSN-0001 ~ LSN-0015`：双界面交付、Code-CAD、齿轮/DFMA、圆形 PCB、限位/光学窗、线束、真实 STL 网格碰撞门禁
  - `LSN-0016 ~ LSN-0020`：[2 层 PCB 覆铜与 KiCad 9 `ZONE_FILLER` 防护](lessons/LSN-0016-2layer-pcb-grounding-pour-and-dru-rules.md)、[驾驶舱交付 QA](lessons/LSN-0017-cockpit-delivery-qa-and-manufacturing-standards.md)、[外购模块实测与 CAD 管线](lessons/LSN-0018-cots-module-dimension-and-cad-acquisition-pipeline.md)、[圆形 PCB 与圆屏避坑](lessons/LSN-0019-circular-pcb-and-round-display-pitfalls.md)、[混合工艺参考壳与零方孔原语](lessons/LSN-0020-hybrid-laser-fdm-and-parametric-primitives.md)
  - `LSN-0021 ~ LSN-0042`（Wave 3–5 & v0.6–v0.21.0 新增）：[射频透波、光学视场与声学隔离外壳红线](lessons/LSN-0021-rf-optical-acoustic-enclosure-redlines.md)、[水电干湿分舱、感性负载保护与人机公差](lessons/LSN-0022-wet-dry-isolation-inductive-load-and-hid-tolerances.md)、[高面数 STL 渲染禁止隔面抽稀与 MkDocs 双语链接](lessons/LSN-0023-high-poly-stl-webgl-cockpit-and-mkdocs-i18n-pitfalls.md)、[v0.6 严格 DFM、C++ SIL 实测、STEP 双轨与 E3 闭环](lessons/LSN-0024-v06-dfm-sil-step-and-e3-physical-loop.md)、[人机对标收益管线与太阳能锂电户外节点硬红线](lessons/LSN-0025-human-vs-agent-gap-harvest-and-solar-lipo-redlines.md)、[新用户冷启动 PCB 踩坑与驾驶舱 v1.3.1](lessons/LSN-0026-cold-start-pcb-pitfalls-and-cockpit-v131.md)、[渐进式活驾驶舱 v1.4、多外观方案与分会话治理](lessons/LSN-0027-progressive-living-cockpit-and-multi-concept-id-workflow.md)、[声明式 2 层 KiCad 9 PCB 编译器消除裸 `pcbnew` 布线死循环](lessons/LSN-0028-declarative-2layer-pcb-compiler-architecture.md)、[端到端全链路实测（test6）机械承载、内部约束、PCB/固件与交付包断链硬规律](lessons/LSN-0029-test6-end-to-end-dfma-pcb-firmware-and-packaging-pitfalls.md)、[特征级概念保真门禁、旋转体外包络约束、半透明视口与 test7 人机对标经验](lessons/LSN-0030-feature-level-concept-fidelity-and-test7-benchmark.md)、[非凸环形放样封盘陷阱、悬空多壳体零容忍与跨文件预算门禁（test9 复盘）](lessons/LSN-0031-nonconvex-loft-disconnected-shells-and-uav-domain-pitfalls.md)、[单主干灰模优先概念渲染（Method D）与无生图环境优雅降级（clay_fallback）架构](lessons/LSN-0032-massing-first-guided-concept-rendering-and-clay-fallback.md)、[「AI 有机外衣 + 参数化 COTS 内胆」混合管线 E3 实证、薄壳 SDF 防内封顶铁律与单底座换壳解耦架构](lessons/LSN-0033-hybrid-organic-shell-and-parametric-cots-chassis-e3.md)、[激光切割真 SVG 2D 几何门禁与非盒体结构原语（test20 复盘）](lessons/LSN-0034-laser-svg-true-geometry-gate-and-nonbox-primitives.md)、[效果图先行拓扑反推、激光切割 2D→3D 单源拉伸与工艺感知拼板驾驶舱](lessons/LSN-0035-render-first-deconstruction-2d3d-ssot-and-laser-cockpit.md)、[激光切割「效果图 → 3D 模型」断层根因与三轨路由规则（test21 复盘）](lessons/LSN-0036-laser-render-to-3d-slicer-and-three-track-routing.md)、[动态传动机构、外壳快拆原语与跨领域固件/几何联动门禁（test22 复盘）](lessons/LSN-0037-test22-motion-enclosure-and-cross-domain-gates.md)、[舵机传力耦合、双向脱扣卡扣、固件行程对齐与占位体实体穿模门禁（test23 复盘）](lessons/LSN-0038-test23-drivetrain-coupling-snap-release-and-primitive-clearance.md)、[全周齿轮缺齿脱啮、28BYJ-48 双面扁轴孔、608ZZ PETG 压配与 BOM 紧固件核对（test24 复盘）](lessons/LSN-0039-test24-gear-continuity-28byj48-double-d-and-608zz-petg-fit.md)、[单 SKU 多刚体套件（MULTI-PART-01）全链路契约、元数据 Schema 静默漂移与复杂圆盘叠层模组 AI-Ready 建模规范](lessons/LSN-0040-tethered-multi-part-skus-and-complex-module-ai-ready-contract.md)、[大体积实心件抽壳告警（DFM-SOLID-01）、PCB 禁沉头与 BOM 紧固件一致（COTS-FASTENER-01）及承重止口/起子可达性铁律](lessons/LSN-0041-dfa-tool-access-solid-shelling-and-joint-retention.md)、[三明治叠层 3D 爆炸自动分层、LED 避让窝攒尖屋顶免支撑与异形薄壳旋转内接校验（test-宝剑 PCB 复盘）](lessons/LSN-0042-sandwich-explode-and-led-pocket-roof.md)
