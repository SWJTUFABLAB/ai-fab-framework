---
id: LSN-0033
title: "「AI 有机外衣 + 参数化 COTS 内胆」混合管线 E3 实证、薄壳 SDF 防内封顶铁律与单底座换壳解耦架构"
type: lesson
source_experiments:
  - EXP-0104
  - EXP-0105
source_projects: []
skills:
  - FA-02
  - FA-03
  - AI-04
applies_to_process:
  - 3d-printing
  - industrial-design
applies_to_hardware:
  - xiao-esp32c3
applies_to_tools:
  - python-numpy-sdf
  - organic_shell
  - dfm_gate
  - cots_clearance_gate
  - bambu-studio
lifecycle: validated_pattern
evidence: E3
created: 2026-12-19
last_reused: 2026-12-19
supersedes: []
related:
  - ../../research/RES-0020-ai-wow-id-and-hybrid-organic-shell-pipeline.md
  - ../../experiments/EXP-0104-star-nightlight-hybrid-shell.md
  - ../../experiments/EXP-0105-cloud-nightlight-hybrid-reuse.md
  - LSN-0032-massing-first-guided-concept-rendering-and-clay-fallback.md
---

# LSN-0033｜「AI 有机外衣 + 参数化 COTS 内胆」混合管线 E3 实证、薄壳 SDF 防内封顶铁律与单底座换壳解耦架构

## 一句话经验

针对强外观/有机曲面消费级硬件（灯具、桌面潮玩、摆件），将整机解耦为**「隐式 SDF / AI 有机外衣」与「参数化 COTS 刚性内胆」**并以单源接口契约（如 `Ø59.0 mm` 槽 vs `Ø58.5 mm` 隐藏裙边、`+0.25 mm/side`）连接，可在 Bambu Lab A1 上一次打通装配并支持**外衣迭代零重打底座**；同时薄壳 SDF 严禁对承插裙边做水平平顶截断，必须改用 `<= 40°` 自支撑锥形收口，否则会在内腔形成大面积封顶并诱发极难拆除的密集内部树状支撑。

## 来源与上下文

- **原始调研与实验**：[RES-0020](../../research/RES-0020-ai-wow-id-and-hybrid-organic-shell-pipeline.md)、[EXP-0104（星星型智能夜灯，E3）](../../experiments/EXP-0104-star-nightlight-hybrid-shell.md)
- **实测设备与耗材**：Bambu Lab A1（0.4 mm 喷嘴、0.20 mm 层高、Bambu Studio；底座哑光灰 PLA / 星壳半透白 PLA）
- **实测硬件**：Seeed Studio XIAO（实装验证导轨与 USB-C 窗口对位）
- **生成与门禁工具**：纯 Python 3 + NumPy（Kuhn Marching Tetrahedra + Taubin 平滑）、`tools/fab_gates/dfm_gate.py`、`tools/fab_gates/cots_clearance_gate.py`

## 预期与实际

- **预期**：纯参数化 CAD 做星形/有机曲面既丑又易破面；改为「SDF 有机外衣 + 参数化 COTS 内胆」后，底座应 100% 免支撑且一次装入 XIAO，星壳仅需外侧少量树状支撑即可轻松拆除。
- **实际（v0.1 实物实打）**：
  - **底座内胆一次满分**：100% 免支撑打印干净；Seeed XIAO 精准卡入双侧定位导轨；45° 人字顶 USB-C 开孔零塌陷且正对接口中心；`+0.25 mm/side` 承插裙边首件直接顺滑落槽，无需打磨。
  - **星壳出现拆支撑痛点与浅坡针孔**：用户在 `Ø58.5 mm` 底部裙边内拆出 40–50 根密集树状支撑（非常难拆），且半透白 PLA 上斜面出现微小针孔。
- **结果属性**：**E3 实物打印与实装闭环结果**（实拍证据见 `experiments/EXP-0104-star-nightlight-hybrid-shell/assets/e3-photos/`）。

## 原始证据

- **实拍照片（4 张归档）**：
  - `e3-base-xiao.jpg`：底座与 XIAO 导轨实装贴合
  - `e3-usbc-port.jpg`：45° 人字顶 USB-C 窗口零塌陷居中对位
  - `e3-assembled.jpg`：v0.1 拆支撑后整机套合
  - `e3-v01-collar-bug.jpg`：底视实拍清楚暴露 `Z = 21.0 mm` 处有一整块实心水平封顶，仅留左右两个小椭圆孔通往星腿
- **门禁日志对比**：
  - v0.1 `dfm_gate.py --allow-supports` 曾报告 `8` 个平悬垂岛，最大一处恰为 `1,721.83 mm²` 位于 `z_above_bed_mm: 5.71`（即内腔平封顶）。
  - v0.2 修复后 `dfm_gate.py --allow-supports` 报告平悬垂岛由 `8` 处降至仅 **`2` 处**（外部左右水平星臂 `395.23 / 375.21 mm²`，`z_above_bed_mm: 60.1 mm`），底部至星腹各高度层实测最小通光内径 `Ø50.9 → Ø29.9 mm`，内腔平悬垂清零至 **`0 mm²`**。
  - `cots_clearance_gate.py` 复验 **`3/3 PASS`**（最小净空 `0.319 mm >= 0.30 mm`）。

## 根因与替代解释

1. **内腔密集支撑根因（已确认）**：v0.1 外轮廓 SDF 在 `Z = 21.0 mm` 对圆柱承插裙边做了水平截断 `d_collar = max(r_xy - R, z - 21.0)`。随后执行均匀壁厚抽壳 `shell = max(d_out, -(d_out + wall))` 时，外轮廓的水平顶面被等距向内偏置，直接形成一道位于 `Z = 18.8..21.0 mm` 的 `1,721.83 mm²` **实心水平内顶盖**。它既触发切片软件在窄裙边内塞满 40–50 根内部树状支撑，又挡住了底座 LED 向上的主光路。
2. **浅坡针孔根因（已确认）**：`2.2 mm` 标称壁厚经过 4 轮 Taubin 平滑收缩叠加半透白 PLA 在浅斜坡处的层间台阶效应，导致局部壁厚跌破安全层数。

## 修复与复测

- **v0.2 几何根治**：
  1. 取消 `z - 21.0` 水平截断，在 `Z > 19.5 mm` 处改为 `dr/dz = -0.78`（52° 陡峭锥面，悬垂角 `38° < 45°` FDM 免支撑红线）平滑收束融入星腹，彻底打通 `Ø53.3 mm` 底部开口；
  2. 将 `SHELL_WALL` 由 `2.2 mm` 提升至 **`2.6 mm`**，Taubin 平滑由 4 轮收敛为 2 轮温和滤波（`lam=0.38, mu=-0.40`）；
  3. 保持 `SHELL_COLLAR_R = 29.25 mm` 与 `BASE_R_POCKET = 29.5 mm` 零变更，直接兼容用户已打印的 v0.1 底座；
  4. 生成器自动同步导出装配坐标系 STL（`exports/*.stl`）与 `Z = 0` 打印落地版 STL（`exports/print/*-print.stl`）。
- **复测结果**：`dfm_gate.py --allow-supports` PASS（0 破边 / 0 非流形 / 0 翻面 / 内腔平悬垂 `0 mm²`），`cots_clearance_gate.py` `3/3 PASS`，`scripts/validate_repo.py` 0 错误。

## 可复用规则

1. **接口契约先于外衣形态**：所有「有机外衣 + 参数化内胆」项目必须在脚本顶部单源锁定承插半径、台阶高度与单边 FDM 滑配间隙（Bambu Lab A1 PLA 实测基线 **`+0.25 mm/side`**），外衣任意迭代不得破坏内胆接口。
2. **薄壳 SDF 禁绝水平顶盖截断**：任何承插裙边向有机主体的过渡，必须采用悬垂角 **`<= 40°`**（`dr/dz <= -0.84`）的自支撑锥面平滑消失于主体内部，严禁使用 `z - z_cap` 类水平平面封顶后再抽壳。
3. **`dfm_gate.py` 低高度内腔悬垂红线**：即便启用 `--allow-supports`，凡检出 `z_above_bed_mm < 25 mm` 且质心位于承插口内径范围内的平悬垂岛，一律判定为“内腔封顶 Bug”而非正常外部支撑，必须先修几何再出片。
4. **柔光薄壳壁厚与平滑下限**：体素 SDF + Taubin 平滑生成的 PLA 柔光罩，建议壁厚 **`>= 2.6 mm`** 且 Taubin 迭代 **`<= 2`** 轮，防止浅坡针孔。
5. **双坐标系自动导出**：`exports/*.stl` 保留装配坐标系供门禁与 3D 驾驶舱使用；同时自动写出 `exports/print/*-print.stl`（`Z_min == 0`），避免用户拖入切片软件时出现悬空报错。

## 适用与不适用条件

- **适用**：桌面智能夜灯、情感陪伴摆件、潮玩外壳、消费级展示件等「外观高自由度 + 内部标准 COTS 模块（XIAO / ESP32 / LED / 传感器）」产品；FDM PLA/PETG（0.4 mm 喷嘴，0.20 mm 层高）。
- **不适用**：承受高机械载荷/精密齿轮啮合/金属 CNC 配合的结构件（仍应走纯参数化 B-Rep 主干）；对 3D 驾驶舱单文件体积有严格 `< 3 MB` 限制的场景（体素 SDF 网格较密，生产化需补一步保边界 QEM 减面）。

## 反模式

- **反模式 1｜用纯参数化 CAD 硬雕有机外观**：耗时极高、易出布尔破面，且视觉上始终带有“积木盒子感”，无法满足 Stage 1 的 30 秒 WOW 体验。
- **反模式 2｜在 `--allow-supports` 掩护下放行内腔低位平悬垂**：把 `dfm_gate.py` 报出的内腔大面积平悬垂当成“切片加树状支撑就行”，结果在实物端造出 40–50 根伸不进钳子的内部死支撑。
- **反模式 3｜只导出装配悬浮坐标 STL 给用户打印**：零件 `Z_min = 14.2 mm` 直接发给用户会导致切片软件悬空报警或误加整片底撑。

## 资产更新

- **通用工具与门禁落地**：新增纯 Python+NumPy 有机抽壳引擎 [`tools/fab_cad/organic_shell.py`](../../tools/fab_cad/organic_shell.py)、可选子进程适配器 [`tools/adapters/image_to_3d/`](../../tools/adapters/image_to_3d/adapter.json)；升级 [`tools/fab_gates/dfm_gate.py`](../../tools/fab_gates/dfm_gate.py)（`LOW_Z_INTERIOR_OVERHANG [WARN]`）与 [`tools/fab_cockpit/build_cockpit.py`](../../tools/fab_cockpit/build_cockpit.py)（5 套浏览器实时 CMF 材质 + 一键「透视内胆」）。
- **实验记录**：[EXP-0104](../../experiments/EXP-0104-star-nightlight-hybrid-shell.md)（E3 实证）与 [EXP-0105](../../experiments/EXP-0105-cloud-nightlight-hybrid-reuse.md)（云朵智能夜灯跨形态零改模复用，E2）。
- **前沿调研与操作契约**：[RES-0020](../../research/RES-0020-ai-wow-id-and-hybrid-organic-shell-pipeline.md)、[AGENTS.md](../../AGENTS.md)（Stage 1 双轨外观分流与内胆前置）、[knowledge/README.md](../README.md) 与 [knowledge/research-queue.md](../research-queue.md)（`Q-0011` 升级为 `validated`）。

## 复用记录

| 日期 | 实验／项目 | 条件是否相同 | 结果 | 对规则的修改 |
|---|---|---|---|---|
| 2026-12-19 | EXP-0104（星星型智能夜灯 v0.1 → v0.2） | 首件实证基线（Bambu Lab A1 + Seeed XIAO） | v0.1 验证底座与接口一次成功并暴露内腔封顶缺陷；v0.2 根治内腔悬垂（`1,721.83 → 0 mm²`）并已上机复打 | 确立 5 条可复用规则，保持 `draft` 待跨项目复用 |
| 2026-12-19 | EXP-0105（云朵智能夜灯跨形态复用） | 第二形态（5 瓣云朵）字节级复用 EXP-0104 底座 + `organic_shell.py` | 0.23s 生成 `100,816 tris` 水密云壳，`dfm_gate` 0 低 Z 内腔悬垂、`cots_clearance_gate` 3/3 PASS、离线驾驶舱 `5.80 MB < 6 MB` | 规则完全有效且已固化进 `organic_shell.py` 与 `dfm_gate.py`，正式晋级 **`validated_pattern`** |

## 失效与替代

当未来管线全面切入原生支持自动去内封顶的 B-Rep / Voxel-to-Quad 混合内核，或采用 SLA/SLS 无支撑工艺时，第 2、3 条 FDM 内部支撑规则可按工艺条件拆分放宽；接口契约解耦与双坐标系导出规则长期有效。
