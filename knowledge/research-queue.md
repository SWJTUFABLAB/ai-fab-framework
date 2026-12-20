# 研究队列 v0.1

研究队列把外部发现和内部经验转化为可执行问题。它不是愿望清单；进入 P0 的问题必须有明确的下一步产物。

## 优先级口径

- **P0**：阻断 Fab Genome G0～G2 或学习闭环的最小运行。
- **P1**：影响首项目后半程、第二变体与独立复现。
- **P2**：后续项目或长期能力，不在首项目前大规模铺开。

| Question ID | 优先级 | 技能映射 | 要回答的问题 | 最小下一步产物 | 状态 |
|---|---|---|---|---|---|
| Q-0001 | P0 | AI-00、AI-02、AI-04、FA-01 | Genome 如何同时表达叙事、形态、电子接口、行为和验收，并保持字段间一致？ | 已完成 [EXP-0102](../experiments/EXP-0102-genome-schema-and-boundaries.md)（`platform`/`genome` 双层 Schema、双变体 + 非法样例 + 校验脚本）；下一步：`EXP-0101` 叙事自动映射 | testing |
| Q-0002 | P0 | AI-02、AI-04、FA-01、FA-02、FA-04 | 哪些工具链能生成可编辑、可重复构建、可做几何检查的参数化 CAD，而非只输出网格或图片？ | 已建 [RES-0001](../research/RES-0001-build123d-and-mcp.md)、[RES-0007](../research/RES-0007-benchcad-and-embodied-cad.md)；下一步：`EXP-0103` 最小结构复现对比 | queued |
| Q-0003 | P0 | AI-02、AI-04、FA-05 | AI 在原理图、封装、引脚、电源树、Layout、ERC／DRC 中分别能可靠承担什么？ | 已建 [RES-0002](../research/RES-0002-kicad10-cli-and-mcp.md)、[RES-0003](../research/RES-0003-atopile-and-diode-zener.md)、[RES-0004](../research/RES-0004-seeed-opl-kicad-library.md)、[RES-0008](../research/RES-0008-schgen-pcbschemagen-embedgym.md)；下一步：PCB 设计任务书 + `EXP-0105` | queued |
| Q-0004 | P0 | AI-01、AI-06、FA-03、FA-08、FA-09 | XIAO + Grove 原型需要哪些真实数据手册、库、引脚和测量，才能避免硬件幻觉并冻结投板接口？ | 已建 [RES-0004](../research/RES-0004-seeed-opl-kicad-library.md)、[RES-0005](../research/RES-0005-platformio-mcp-and-arduino-mcp.md)、[RES-0006](../research/RES-0006-wokwi-cli-and-pytest-embedded.md)；下一步：补齐 `context/lab-profile.md` 并冻结接口 | queued |
| Q-0005 | P1 | AI-02、AI-04、AI-05、FA-07 | 如何把 PCB 制造文件检查、裸板检查、装配、限流通电和板级测试纳入自动证据链？ | 板级测试计划与制造放行检查表 | queued |
| Q-0006 | P1 | AI-05、FA-14 | 实物测量、照片、日志和失败如何结构化回写到 Genome、CAD、PCB 或固件的正确层级？ | 已建 [RES-0006](../research/RES-0006-wokwi-cli-and-pytest-embedded.md)、[RES-0008](../research/RES-0008-schgen-pcbschemagen-embedgym.md)；下一步：物理反馈记录格式 + `EXP-0106` 闭环实验 | queued |
| Q-0007 | P1 | AI-03、AI-08、AI-09 | 如何监测仓库／文档版本、去重、比较变化，并把外部声明与本地证据分开？ | 一个来源变化检测与复核原型 | queued |
| Q-0008 | P1 | AI-06、AI-09 | 什么样的 Lesson 才能在下一任务中被 Agent 正确检索、复用、验证或否定？ | 一条真实实验经验卡 + 一次跨任务复用记录 | blocked：等待首个真实实验 |
| Q-0009 | P2 | AI-06、FA-00 | AI 参与后，哪些基础技能仍需亲手训练，哪些只要求审核能力？ | 人类最低能力清单的实验化评价方案 | queued |
| Q-0010 | P2 | AI-08、AI-09 | 如何表示结论冲突、版本替代、经验失效和资源弃用，而不丢失历史？ | 冲突／替代关系的最小数据示例 | queued |
| Q-0011 | P1 | AI-04、FA-02、FA-03 | 如何将「AI 30 秒 WOW 外观流 + 有机外衣/参数化 COTS 内胆混合管线」与真实 Image-to-3D 网格（自动水密抽壳、锥形免内撑承插口、QEM 减面）整合进主线？ | 已完成 [RES-0020](../research/RES-0020-ai-wow-id-and-hybrid-organic-shell-pipeline.md)、[EXP-0104](../experiments/EXP-0104-star-nightlight-hybrid-shell.md)（E3 实物闭环）、[EXP-0105](../experiments/EXP-0105-cloud-nightlight-hybrid-reuse.md)（云朵跨形态零改模复用）、通用引擎 `tools/fab_cad/organic_shell.py`、可选适配器 `tools/adapters/image_to_3d/`、`dfm_gate.py` 低 Z 内腔悬垂告警与 `build_cockpit.py` 浏览器 CMF/透视内胆升级，[LSN-0033](lessons/LSN-0033-hybrid-organic-shell-and-parametric-cots-chassis-e3.md) 已晋级 `validated_pattern` | validated |
| Q-0012 | P2 | AI-02、AI-04、FA-01 | 能否用 1 MB 零依赖路径追踪引擎 [Bndrwe/bob](https://github.com/bndrwe/bob)（兼容 Sculta-Pipe）作为 `tools/adapters/` 可选离线写实渲染器，补齐 Stage 1 `clay_fallback` 无生图 API 时的工业设计渲染短板？ | 已在独立 Linux x86_64 沙盒完成 `v0.1.8`（1.1 MB）四组实测：XIAO 底座 `38.7 ms` / `shell(2.6)` 方盒 `6.9 ms` / 渐开线齿轮对 `9.2 ms`（内置 `clearance=0.0838 mm`）均全水密且 **100% 通过 `dfm_gate.py`**；但 960×720@64spp 2 核渲染需 `24–46 s`、`units("mm")` 下木纹/灯光尺度需手动调教，且仍缺 `darwin-arm64`/`win64` 二进制与 STEP 导出。结论：**不并入主线**，保留为 `SRC-BOB` 观察项，待跨平台二进制就绪或云端 Linux 服务端需要时再通过 `tools/adapters/` 接入 | watch |

## 入队规则

1. 映射至少一个技能点、项目阶段门或明确能力缺口。
2. 写清下一步可交付物，而不是只写“关注”“研究一下”。
3. 外部进展先附统一的 Resource Card（`research/RES-XXXX-*.md`）；内部问题先附实验、项目或经验来源。
4. 标出是否涉及代码执行、私有数据、采购、投板或设备安全。
5. 完成、拒绝或延后都记录原因；不从队列中静默消失。

## 出队与复盘

- 已回答：链接结论、证据及更新的技能／规则。
- 不可行：记录阻断条件，转为 `blocked` 或 `rejected`。
- 不再重要：说明范围或优先级变化，转为 `watch`。
- 产生新问题：保留父子关系，避免问题无限扩散而无结果。
