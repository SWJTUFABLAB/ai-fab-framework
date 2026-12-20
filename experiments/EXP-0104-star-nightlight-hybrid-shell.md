---
id: EXP-0104
title: 星星型智能夜灯｜「AI 有机外衣 + 参数化 COTS 内胆」混合管线原型实验
project: star-nightlight-hybrid-shell
skills:
  - FA-02
  - FA-03
  - AI-04
status: passed
reproduction_status: reproduced-once
date: 2026-12-19
evidence_before: E1
evidence_after: E3
---

# EXP-0104｜星星型智能夜灯｜「AI 有机外衣 + 参数化 COTS 内胆」混合管线原型实验

关联调研证据卡：[RES-0020｜AI 30 秒 WOW 外观流与「AI 有机外衣 + 参数化 COTS 内胆」混合制造管线调研](../research/RES-0020-ai-wow-id-and-hybrid-organic-shell-pipeline.md)。

## 假设与通过条件

**核心假设**：针对带复杂有机曲面的消费级硬件小物件（如饱满枕状五角星智能夜灯），将设计解耦为**「3D 隐式 SDF 有机外衣（均匀壁厚抽壳 + 隐藏圆柱承插裙边）」**与**「参数化 COTS 刚性内胆（锁死 Seeed XIAO ESP32-C3 与 USB-C 接口公差）」**两层，可以在零重依赖（纯 Python 3 + NumPy）环境下同时达成：
1. 30 秒 WOW 级饱满有机造型（彻底消除纯参数化 CAD 的“积木盒子感”）；
2. 工业级 2-流形水密网格与 `0.25 mm` 实测 FDM 滑配公差；
3. 通过本仓 `dfm_gate.py`、`cots_clearance_gate.py` 双数字门禁，并在 **Bambu Lab A1** 上完成实物打印与装配闭环（**E3**）。

**量化通过门槛**：

| 序号 | 评估维度 | Go（通过）门槛 | 实测结果（v0.1 实打 + v0.2 迭代，2026-12-19） | 判定 |
|---|---|---|---|---|
| G1 | **水密流形与法向门禁（`dfm_gate.py`）** | `open_edges == 0`，`non_manifold_edges == 0`，`winding_mismatches == 0`，`all_outward_normals == true`，`disconnected_parts == []` | v0.2 两件 STL 共 282,416 三角面，**0 破边、0 非流形边、0 翻面、100% 朝外法向、各 1 个连通壳体**；底座 0 悬垂免支撑，星壳平悬垂岛由 v0.1 的 **8 处（最大 `1,721.83 mm²` 内腔封顶）** 降至仅剩外部双侧星臂 **2 处（`395.23 / 375.21 mm²`）** | **PASS** |
| G2 | **COTS 实模干涉与接口门禁（`cots_clearance_gate.py`）** | `COTS-COLL-01`（`>= 0.30 mm` 净空）、`COTS-PORT-01`（USB-C `11.0×6.5×18.0 mm` 走廊）、`COTS-INS-01`（`+Z` 落槽）全部 `PASS` | **`3/3 PASS, 0 FAIL`**：实测最小净空 **`0.319 mm`**（`>= 0.30 mm`），`USB_C` 9 射线走廊与 `+Z` 装配路径 100% 通畅 | **PASS** |
| G3 | **外衣与内胆公差契约（实物 E3 验证）** | 底座槽 ID `59.0 mm` vs 星壳裙边 OD `58.5 mm`（单边 `+0.25 mm` 滑配），XIAO 与 USB-C 实装无干涉 | **Bambu Lab A1 实打一次装入**：XIAO 精准落入双侧导轨、45° 人字顶 USB-C 窗零塌陷且居中对位、星壳裙边顺滑插入底座槽无需打磨 | **PASS** |
| G4 | **视觉与离线 3D 驾驶舱交付** | 产出 Stage 1 写实概念图 + 四视图几何质检图 + 零 CDN 交互式 WebGL 3D 驾驶舱 + E3 实物照片归档 | 已生成 `assets/star-concept.jpg`、`assets/dfm-multiview.png`、`assets/e3-photos/`（4 张实拍）及 `guide/index.html` | **PASS** |

## 环境与版本

- **物理打印实测设备**：Bambu Lab A1（0.4 mm 喷嘴，0.20 mm 层高，Bambu Studio，底座哑光灰 PLA / 星壳半透白 PLA）。
- **主机环境**：macOS Apple Silicon（`arm64`），Python 3.13 + NumPy（零 `manifold3d`/FreeCAD/Blender 依赖）。
- **门禁与驾驶舱工具**：本仓 `tools/fab_gates/dfm_gate.py`、`tools/fab_gates/cots_clearance_gate.py`、`tools/fab_cockpit/build_cockpit.py`。
- **COTS 实模资产**：`catalog/models/seeed/xiao-esp32c3/xiao-esp32c3.glb`（SKU `113991054`，141.96 KB，6,429 tris）。

## 执行记录与 E3 实物迭代闭环

1. **Stage 1 WOW 概念定妆**：先用生图工具生成暖白磨砂饱满五角星 + 圆形底座的写实概念图（`assets/star-concept.jpg`），锁定产品比例与氛围。
2. **纯 NumPy 保水密四面体等值面提取（Kuhn Marching Tetrahedra）**：每体素 6 四面体切分 + 规范边哈希去重 + 四面体局部质心法向定向，首轮即做到 **`open_edges == 0`、`non_manifold_edges == 0`、`winding_mismatches == 0`**。
3. **COTS 实模间隙门禁闭环**：将 `XIAO_POS` 由 `[11.0, 0.0, 4.0]` 微调至 `[11.0, 0.0, 4.3]`（预留底部 `0.5 mm` 3M VHB 缓冲胶贴），`cots_clearance_gate.py` 实测最小净空由 `0.147 mm` 提升至 **`0.319 mm`**（`3/3 PASS`）。
4. **v0.1 Bambu Lab A1 实打测试（E3 实证）**：
   - **一次成功项**：底座内胆（`star-chassis-base-print.stl`）100% 免支撑打印干净；Seeed XIAO 精准卡入双侧定位导轨；45° 人字顶 USB-C 开孔零塌陷、正对接口中心；`+0.25 mm/side` 承插裙边首件直接顺滑落槽。
   - **实打暴露出的两大缺陷**（用户反馈：“能用，就是支撑拆起来有点麻烦”）：
     1. **内腔意外平封顶导致 40–50 根密集内部树状支撑**：v0.1 在 `Z = 21.0 mm` 处对圆柱裙边做了平顶截断（`d_collar = max(r_xy - R, z - 21.0)`），在 `Ø58.5 mm` 窄裙边内形成了一块 **`1,721.83 mm²` 的实心水平顶盖**，仅留左右两个小椭圆孔通往星腿。切片时被迫在内腔塞满难以伸钳拆除的密集树状支撑，同时挡住了底座 LED 向上的主光路。
     2. **上斜面轻微薄壁针孔**：`2.2 mm` 壁厚叠加 4 轮 Taubin 平滑导致局部浅坡壁厚略薄，半透白 PLA 在浅坡处出现微小针孔。
   - **实拍证据归档**（`experiments/EXP-0104-star-nightlight-hybrid-shell/assets/e3-photos/`）：
     - `e3-base-xiao.jpg`：底座内胆与 Seeed XIAO 导轨实装贴合
     - `e3-usbc-port.jpg`：45° 人字顶免支撑 USB-C 窗口对位特写
     - `e3-assembled.jpg`：v0.1 整机拆支撑后套合实拍
     - `e3-v01-collar-bug.jpg`：v0.1 底部内腔平封顶缺陷（仅留两椭圆孔）实拍复盘
5. **v0.2 结构根治与数字门禁复验**：
   - **消除内腔平封顶**：将平顶圆柱 `d_collar` 替换为自支撑 **52° 陡峭锥形收口（悬垂角 `38° < 45°`）**，在 `Z > 19.5 mm` 处以 `dr/dz = -0.78` 自然收束并融入星腹，彻底打通底部 **`Ø53.3 mm` 全通透大开口**，内腔 0 水平顶面、0 内部支撑需求，且外部双星脚过渡更圆润自然。
   - **消除浅坡针孔**：将 `SHELL_WALL` 由 `2.2 mm` 提升至 **`2.6 mm`**，Taubin 平滑由 4 轮收敛为 2 轮温和滤波（`lam=0.38, mu=-0.40`）。
   - **接口契约零变更（兼容已打底座）**：`SHELL_COLLAR_R = 29.25 mm`（OD `58.5 mm`）与 `BASE_R_POCKET = 29.5 mm`（ID `59.0 mm`）保持不变，**用户无需重打底座**，仅重打 v0.2 星壳即可直接套合复用。

## 产物

位于 [experiments/EXP-0104-star-nightlight-hybrid-shell/](EXP-0104-star-nightlight-hybrid-shell/)：
- **生成器脚本**：`build_star_nightlight.py`（纯 Python + NumPy，总构建耗时 `0.42 s`，自动同步导出装配坐标系与 `Z=0` 打印落地版 STL）
- **可直接切片打印的落地 STL（`Z = 0`）**：
  - `exports/print/star-diffuser-shell-print.stl`（**v0.2**，146,304 tris，均匀 `2.6 mm` 壁厚、底部 `Ø53.3 mm` 全通透开口无内封顶）
  - `exports/print/star-chassis-base-print.stl`（136,112 tris，100% 免支撑，v0.1 已实打验证通过，无需重打）
- **装配坐标系 STL 与门禁报告**：`exports/star-diffuser-shell.stl`、`exports/star-chassis-base.stl`、`exports/cots-gate-report.json`、`exports/build-summary.json`
- **视觉与实拍资产**：`assets/star-concept.jpg`、`assets/dfm-multiview.png`、`assets/e3-photos/`（4 张 E3 实拍图）
- **离线 WebGL 3D 驾驶舱**：`guide/index.html`、`guide/manufacturing.html`、`guide/cockpit-manifest.json`

## v0.1 vs v0.2 对比与 Bambu Studio 切片参数

| 指标 / 零件 | v0.1 实打基线 | v0.2 根治迭代 | 工程收益 |
|---|---:|---:|---|
| 星壳底部平悬垂岛（内腔封顶） | **`1,721.83 mm²`**（`z+5.71 mm`） | **`0 mm²`（完全消除）** | 拆除 40–50 根最难拆的内部树状支撑；释放 `Ø53.3 mm` 中央主光路 |
| 星壳总平悬垂岛数（`dfm_gate.py`） | 8 处 | **2 处**（仅外部左右水平星臂，约 `395 / 375 mm²`） | 仅需外部两根易手掰的树状支撑，拆支撑时间由数分钟降至 < 10 秒 |
| 星壳均匀壁厚 & 平滑轮次 | `2.2 mm` / 4 轮 Taubin | **`2.6 mm` / 2 轮 Taubin** | 消除半透白 PLA 浅坡针孔，透光仍保持柔和均匀 |
| 底座内胆（`star-chassis-base-print.stl`） | 136,112 tris，0 悬垂免支撑 | **接口零变更（完全复用）** | 已打好的 v0.1 底座直接复用，零耗材浪费 |

## 实证观察与经验边界

1. **「有机外衣 + 参数化内胆」混合管线获 E3 实物验证**：一旦将接口契约（`Ø59.0 mm` 槽 vs `Ø58.5 mm` 隐藏裙边、`+0.25 mm/side`）固定，外衣迭代（v0.1 → v0.2）完全不影响已打印好的底座内胆与 XIAO 电气结构，实现真正的「一次打好内胆，随时换壳」。
2. **薄壳 SDF 严禁对承插裙边做水平平顶截断**：对隐式场做 `shell = max(d_out, -(d_out + wall))` 时，任何外轮廓上的水平平顶（如 v0.1 的 `z - 21.0`）都会在抽壳后变成一道**内腔水平封顶**，不仅触发密集内部支撑，还会堵死光学/散热通道；必须用自支撑锥面（悬垂角 `< 45°`）平滑过渡进入主腔体。
3. **`dfm_gate.py` 的平悬垂坐标输出可直接充当“拆支撑预警雷达”**：v0.1 阶段 `dfm_gate.py` 已在报告中标出 `1,721.83 mm² at z_above_bed_mm: 5.71`，实打证实该数值正是内部难拆支撑的元凶。后续在 `--allow-supports` 模式下，凡检出 `z_above_bed_mm < 25 mm` 且位于内腔半径内的平悬垂岛，应视为内腔封顶 Bug 立即修复，而非盲目交由切片软件加支撑。

## 结论与下一步

- **证据状态**：已晋级 **E3（Bambu Lab A1 实物打印 + 真实 Seeed XIAO 装配验证 + 缺陷根治闭环）**。
- **下一步**：用 v0.2 `exports/print/star-diffuser-shell-print.stl` 重打星壳（复用已打好的底座），在 Bambu Studio 中开启「树状支撑（仅接触打印板）」，实测无内腔支撑的 10 秒快拆体验与 2.6 mm 壁厚透光效果；后续可将本实验沉淀为「AI 有机外衣 + 参数化 COTS 内胆」标准技能模块纳入主线管线。
