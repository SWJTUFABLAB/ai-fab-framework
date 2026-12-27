---
id: RES-0029
title: "2025–2026 主流与热门 3D 打印机全景能力矩阵、切片器 .3mf 方言与光固化分流边界调研"
type: guide
url: https://bambulab.com/en-us/h2d/tech-specs
lifecycle: triaged
evidence: E1
last_verified: 2026-12-27
---

# RES-0029｜2025–2026 主流与热门 3D 打印机全景能力矩阵、切片器 `.3mf` 方言与光固化分流边界调研

## 1. 调研背景与核心结论

继 [RES-0028](RES-0028-multicolor-fdm-3mf-and-print-ux-pipeline.md) 建立多色 FDM 工艺决策树与纯 Python `.3mf` 装配体导出器后，本报告将设备支持范围从单机（Bambu Lab A1 + AMS lite）扩展至 **2025–2026 年主流及最新热门 3D 打印机全生态**（覆盖 Bambu Lab、Prusa、Creality、Anycubic、QIDI、Flashforge、Elegoo、Snapmaker、Voron/Sovol 及桌面光固化边界），用于驱动 `tools/fab_cad/export_multicolor_3mf.py` 中的 `PRINTER_PRESETS` 预设库。

四大跨品牌核心发现：

1. **`.3mf` 切片器方言已高度收敛为两大阵营**：
   - **`bambu_bbs` 家族（占 85%+ 热门机型）**：Bambu Studio、OrcaSlicer、**Creality Print 6/7**（OrcaSlicer 分支，已实证 `bbs_3mf.cpp`）、**Anycubic Slicer Next**（OrcaSlicer 分支）、**QIDI Studio**（Bambu Studio 分支）、**Orca-Flashforge**、**Elegoo Slicer**、**Snapmaker Orca** 全都原生读取 `Metadata/model_settings.config`（1-based `extruder="1..N"`）+ `Metadata/project_settings.config`（0-based `filament_colour`）。
   - **`prusa_slic3rpe` 家族**：PrusaSlicer（MK4S / CORE One+ / XL+）读取 `Metadata/Slic3r_PE_model.config` + `Metadata/Slic3r_PE.config`，会忽略 `model_settings.config`；导出器支持 `dual` 双写即可一份 `.3mf` 通吃全生态。
2. **层暂停换料 G-code 存在 4 种互不兼容方言**：
   - Bambu Lab 全系：**`M400 U1`**（忽略 `M600` / `M0`）；
   - Flashforge AD5M / AD5M Pro / AD5X 原厂固件：**`M25`**（忽略 `M600` / `M0`）；
   - Klipper 系（Creality K2/Hi/K1、QIDI、Voron、Sovol SV08、Snapmaker U1）：**`PAUSE`**（部分含 `M600` 宏别名）；
   - Prusa / Anycubic / Elegoo Centauri Carbon：**`M600`**（Elegoo CC 原厂固件 `PAUSE`/`M25` 存在挂死 Bug）。
3. **2025–2026 换头机 / 多热端普及改写多色路由阈值**：Bambu Lab **H2D**（双喷嘴）、**H2C**（Vortek 7 喷嘴）、**H3C**（Swaptek 9 工具头，**3.4 s** 换头 / `0.038 g` 废料，2026-11 发布）、**P3C**（Swaptek 7 工具头，标配 5 颗、$1,149，2026-11-24 发布，同款 3.4 s / ~6 s 低废料）、Prusa **CORE One+ & Bondtech INDX**（4/8 无线感应被动喷嘴，~12–14 s）、**Prusa XL+**（5 头）、**Snapmaker U1**（4 工具头，**<5 s** 换头，$899，2026-04 现货）大幅消除了单喷嘴冲刷废料，路由器对 `toolchanger` / `dual_nozzle` 机型应自动放宽换色上限。
4. **生命周期更新（截至 2026-12）**：Bambu Lab **X1C / X1E** 已于 2026-03-31 停产（由 **P2S** / **X2D** / **H 系列**接替）；Anycubic 初代 Kobra 3 / K3 Max 与 QIDI Q1 Pro 已停产（由 **Kobra 3 V2** / **K3 Max V2** 与 **QIDI Q2** 接替）。

---

## 2. 专题一：Bambu Lab 与 Prusa 2025–2026 热门机型矩阵

| 机型与状态（2026-12） | 构型与腔温 | 构建体积 X×Y×Z (mm) | 多色系统与槽位 | 换色机制与耗时/废料 | 支持工程料 | 主力切片器与 `.3mf` 方言 | 暂停码 | 关键 DFM / 切片踩坑 |
|---|---|---|---|---|---|---|---|---|
| **Bambu Lab A1 mini**（在售） | 龙门架，开放式 | `180×180×180` | AMS lite，**4 槽上限** | 单喷嘴切料冲刷，~60–100 s/次，废料高 | PLA / PETG / TPU / PVA（80 °C 热床，不锈钢喷嘴） | Bambu Studio (`bambu_bbs`) | `M400 U1` | AMS lite 开放吸湿；不支持 ABS/ASA/PA/CF |
| **Bambu Lab A1**（在售） | 龙门架，开放式 | `256×256×256` | AMS lite，**4 槽上限** | 单喷嘴切料冲刷，~60–100 s/次（优化后 45–60 s） | PLA / PETG / TPU / PVA（100 °C 热床） | Bambu Studio (`bambu_bbs`) | `M400 U1` | AMS lite 开放吸湿；高瘦件受 Y 轴热床惯性限制 |
| **Bambu Lab P1S**（旧款，P2S 接替） | CoreXY，被动封箱 | `256×256×256`（左前切刀禁区 `18×28 mm`） | AMS / AMS 2 Pro，最高 **16 槽** | 单喷嘴切料冲刷，~90–100 s/次，废料高 | PLA / PETG / TPU / ABS / ASA / PA / PC（标配不锈钢喷嘴，CF 需升级） | Bambu Studio (`bambu_bbs`) | `M400 U1` | 须避开左前 `18×28 mm` 切刀禁区；无主动加热腔 |
| **Bambu Lab P2S**（2025-10 发布，主力中端） | CoreXY，被动封箱（~50 °C） | `256×256×256` | 4×AMS 2 Pro + 4×AMS HT，最高 **20 槽** | 单喷嘴切料冲刷（AMS 2 Pro 提速） | 全系含 **CF/GF**（标配硬化钢喷嘴、110 °C 热床、40 mm³/s） | Bambu Studio (`bambu_bbs`) | `M400 U1` | 被动腔温非主动加热；1080p 30fps 摄像头 + 碳滤 |
| **Bambu Lab P3C**（Swaptek，2026-11-24 发布，$1,149） | CoreXY，被动封箱（无主动腔温，H11 HEPA + 碳滤） | `256×256×260` | **7 工具头位**（标配 5×0.4 mm，预留 2 位）+ 内置 **AMS 3P**（可扩展至 22 色） | 真换头机：**3.4 s** 换头 / **~6 s** 换料，**~0.038 g/次近零废料**，支持混口径与 CMYKW | PLA / PETG / TPU（可选 2.85 mm 75A 头）/ ABS / ASA / PA / PC / PPA / CF-GF（300 °C 硬化喷嘴、110 °C 热床、40 mm³/s） | Bambu Studio (`bambu_bbs`) | `M400 U1` | AMS 3P 需手动上/退料（区别于 H3C 自动上下料）；无主动加热腔与工具头摄像头；可选 75 °C 双槽烘干模块与 CraftTool |
| **Bambu Lab H2D**（2025 上市，双喷嘴） | CoreXY，**65 °C 主动加热腔** | 单头 `325×320×325`；**双头交集 `300×320×320`**（部分表列 `325` Z）；双头合集 `350×320×325` | 双喷嘴 + 多台 AMS 2 Pro / HT | 左右喷嘴机械切换 **~14 s**（双色低废料）；同喷嘴 AMS 换色仍高废料 | 全工程料含 PPA-CF / PPS-CF（350 °C 硬化喷嘴、120 °C 热床） | Bambu Studio (`bambu_bbs`) | `M400 U1` | **非对称双喷嘴有效区**：双料打印 X 上限缩至 `300 mm`（保守 Z 取 `320 mm`） |
| **Bambu Lab H2C**（Vortek，2025-11 发布） | CoreXY，**65 °C 主动加热腔** | 左 `325×320×325` / 右 `305×320×325` / 双头交集 `300×320×325` | **7 喷嘴**（1 左 + 6 右 Vortek 热端架）+ AMS | 换热端 ~38–45 s，左右切 ~14 s，**架内极低废料** | 全工程料至 350 °C（全 7 颗硬化喷嘴） | Bambu Studio (`bambu_bbs`) | `M400 U1` | 右喷嘴有效 X 缩至 `305 mm`；仅 Wi-Fi 无网口 |
| **Bambu Lab H3C**（Swaptek，2026-11 发布） | CoreXY，**65 °C 主动加热腔** | `330×320×325` | **9 独立工具头** + 内置 AMS 3H（扩展至 24 卷） | 真换头机：**3.4 s** 换头 / **~6 s** 换料，**~0.038 g/次近零废料** | 全工程料至 350 °C + 专用 2.85 mm 软 TPU（至 Shore 75A） | Bambu Studio (`bambu_bbs`) | `M400 U1` | 8 号烘干槽标配 2.85 mm TPU 头；仅 Wi-Fi 6；峰值 1,850 W |
| **Prusa MK4S**（在售） | 龙门架，开放式 | `250×210×220` | MMU3，**5 槽上限** | 尖端成型回抽 + 擦料塔（无切刀），废料比常规 AMS 显著低 | PLA / PETG / TPU / PVA（ABS/ASA 需加罩） | PrusaSlicer (`prusa_slic3rpe`) | `M600` | 高流量喷嘴不利于 MMU3 尖端成型；PrusaSlicer 忽略 Bambu `model_settings.config` |
| **Prusa CORE One+ (Gen 2)**（2026-08；INDX 2026-07/08 交付） | CoreXY，**55 °C 主动控温封箱** | `250×220×270` | MMU3（5 槽）或 **Bondtech INDX（4 或 8 感应被动喷嘴）** | INDX 换喷嘴 **~12–14 s**（含加热），**近零冲刷废料** | PLA / PETG / TPU / ABS / ASA / PC / PA / CF（290–300 °C） | PrusaSlicer (`prusa_slic3rpe`) | `M600` | 全开源离线可控；INDX 需专用感应喷嘴；须写 `Slic3r_PE_model.config` |
| **Prusa XL+ (2/5 头)**（2026-08 升级） | CoreXY，默认开放（可选 60 °C 加热罩） | `360×360×360` | **2 或 5 独立 Nextruder 工具头** | 真换头机 **~10 s/次**，**近零废料、零交叉污染** | PLA / PETG / TPU / 水溶支撑；加罩支持 ABS / ASA / PC / PA | PrusaSlicer (`prusa_slic3rpe`) | `M600` | 支持单机混装不同口径喷嘴；占地大（700×900 mm），默认无罩 |

*(注：Bambu X1C / X1E 已于 2026-03-31 正式 EOL，新项目不再作为默认推荐；其接替机型 X2D 为 `256×256×260` 双喷嘴 + 65 °C 主动腔温。)*

---

## 3. 专题二：Creality、Anycubic 与 QIDI 2025–2026 热门机型矩阵

| 机型与状态（2026-12） | 构型与腔温 | 构建体积 X×Y×Z (mm) | 多色系统与槽位 | 换色机制与耗时/废料 | 支持工程料 | 主力切片器与 `.3mf` 方言 | 暂停码 | 关键 DFM / 切片踩坑 |
|---|---|---|---|---|---|---|---|---|
| **Creality K2 Plus Combo**（在售旗舰） | CoreXY，**60 °C 主动加热腔** | `350×350×350` | **CFS** 或 **CFS 2**（85 °C 烘干），4–**16 槽** | 单喷嘴切料冲刷，单次 30–60 mm 冲刷 | 全工程料含 PA-CF / PPA-CF / PC / PPS-CF（350 °C） | Creality Print 6/7 (`bambu_bbs`) / OrcaSlicer | `PAUSE` | **TPU 不可进 CFS**；CFS 2 仅限硬塑料卷轴（禁纸盘）；CLI 需 `--allow-newer-file` |
| **Creality K2 Pro Combo**（2025-08 发布） | CoreXY，**60 °C 主动加热腔** | `300×300×300` | **CFS** / **CFS 2**，4–**16 槽** | 同 K2 Plus | PLA / PETG / ABS / ASA / PA-CF / PPA-CF / PC（300 °C） | Creality Print 6/7 (`bambu_bbs`) / OrcaSlicer | `PAUSE` | 同 CFS 缓冲开关卡料与禁 TPU 规则；手动调皮带 |
| **Creality Hi Combo**（2025-03 发布） | 龙门架，开放式 | `260×260×300` | **CFS**，4–**16 槽**（不兼容 CFS 2） | 单喷嘴切料冲刷（高流量热端废料略偏高） | PLA / PLA-CF / PETG / TPU（外挂） | Creality Print 6/7 (`bambu_bbs`) / OrcaSlicer | `PAUSE` | 开放式不适合大件 ABS/ASA；2 台以上 CFS 需外接电源 |
| **Creality K1C (2025 Rev)**（在售） | CoreXY，被动封箱 | `220×220×250`（旧 CFS 套件缩至 `220×215×250`） | 2025 版仅支持 **CFS-C**（**4 槽上限**，1 台） | 外部后置切刀 + 缓冲器 | PLA / PETG / ABS / ASA / PA-CF（CFS-C 初期限 PLA 系） | Creality Print 6/7 (`bambu_bbs`) / OrcaSlicer | `PAUSE` | 2025 版取消 root 权限且不兼容旧款 K1 喷头 CFS 套件 |
| **Anycubic Kobra 3 V2 Combo**（2025-05，取代初代） | 龙门架，开放式 | `255×255×260` | **ACE Pro**（55 °C 烘干，8 槽）或 **ACE 2 Pro**（65 °C，16 槽） | 单喷嘴切料冲刷，**ACE 2 Pro ~56 s/次** | PLA / PETG / TPU（外挂）；ACE 2 Pro 增 PLA-CF / PETG-CF | Anycubic Slicer Next (`bambu_bbs`) / OrcaSlicer | `M600` | 初代 ACE Pro 纸盘打滑与回卷故障多发；开放式忌 ABS |
| **Anycubic Kobra 3 Max V2 Combo**（2026，取代初代） | 龙门架，开放式 | **`420×420×500`** | **ACE 2 Pro**（65 °C 烘干），4–**16 槽** | 单喷嘴切料冲刷，~56 s/次 | PLA / PETG / TPU（外挂，90 °C 交流热床） | Anycubic Slicer Next (`bambu_bbs`) / OrcaSlicer | `M600` | 超大移动热床限制高瘦件加速度；适合单盘大尺寸道具 |
| **Anycubic Kobra S1 Combo**（2025 上市） | CoreXY，被动封箱（S1 Max 增 65 °C 主动腔温） | `250×250×250`（部分批次标注 `256³`，以实机为准） | **ACE Pro**（8 槽）/ **ACE 2 Pro**（16 槽） | 单喷嘴切料冲刷，~38–56 s/次 | PLA / PETG / ABS / ASA / PLA-CF / PAHT-CF（320 °C） | Anycubic Slicer Next (`bambu_bbs`) / OrcaSlicer | `M600` | 基础版为被动腔温，打 PLA 需开门防堵头 |
| **QIDI Q2**（2025/2026，取代已停产 Q1 Pro） | CoreXY，**65 °C 主动加热腔**（Q2C 无加热） | `270×270×256` | **QIDI Box**（65 °C 烘干），4–**16 槽** | 单喷嘴切料冲刷，**~60–70 s/次** | 全工程料含 ABS / ASA / PA / PC / PPS-CF（370 °C 喷嘴） | QIDI Studio（Bambu 分支，`bambu_bbs`）/ OrcaSlicer | `PAUSE` | QIDI Box 禁纸盘与软 TPU；注意固件版本稳定性 |
| **QIDI Plus 4**（2024-10，2026 另有 Plus 5） | CoreXY，**65 °C 主动加热腔** | `305×305×280` | **QIDI Box**，4–**16 槽** | 单喷嘴切料冲刷，~60–70 s/次 | 全工程料至 370 °C | QIDI Studio (`bambu_bbs`) / OrcaSlicer | `PAUSE` | 早期 110 V SSR 过热风险，须核实后期改版硬件；早期 Box 易在 Hub 卡料 |
| **QIDI Max4**（2025 旗舰） | CoreXY，**65 °C 主动加热腔** | **`390×390×340`** | **QIDI Box**，4–**16 槽** | 单喷嘴切料冲刷，~60–70 s/次 | 全工程料至 370 °C（120 °C 热床） | QIDI Studio (`bambu_bbs`) / OrcaSlicer | `PAUSE` | 实测 QIDI Box 换色偏慢且噪音大，更适合大尺寸工程料而非高频多色 PLA |

---

## 4. 专题三：新兴热门、开源创客机型与桌面光固化边界

| 机型与状态（2026-12） | 构型与腔温 | 构建体积 X×Y×Z (mm) | 多色系统与槽位 | 换色机制与耗时/废料 | 支持工程料 | 主力切片器与 `.3mf` 方言 | 暂停码 | 关键 DFM / 切片踩坑 |
|---|---|---|---|---|---|---|---|---|
| **Flashforge AD5X**（2025-02 上市） | CoreXY，开放式（可选封箱件） | `220×220×220` | 内置 **IFS**，**4 槽上限** | 单喷嘴切料冲刷，~75 s/次，90–800 mm³ | PLA / PETG / TPU 64D–75D / PLA-CF（300 °C） | Orca-Flashforge / OrcaSlicer (`bambu_bbs`) | **`M25`** | **触屏原生固件会覆盖切片器的冲刷倍数**；原厂固件忽略 `M600`；无辅助散热风扇 |
| **Elegoo Centauri Carbon 2 Combo (CC2)**（2026 上市） | CoreXY，被动封箱 + 自动百叶 | `256×256×256` | 顶置 **CANVAS**（RFID），**4 槽上限** | 单喷嘴冲刷，实测 **~70 s/次** | PLA / PETG / ABS / ASA / PC / PAHT-CF（350 °C、110 °C 热床） | Elegoo Slicer / OrcaSlicer (`bambu_bbs`) | **`M600`** | 非 Klipper 专有固件，**`PAUSE`/`M25` 易挂死必须用 `M600`**；钢喷嘴停机时易吸附嵌入式磁铁；忌纸盘 |
| **Snapmaker U1**（2026-04 零售现货 $899） | CoreXY，开放式（可选 50 °C 顶罩） | `270×270×270` | **SnapSwap 4 独立工具头**，**4 槽上限** | **真换头机 <5 s/次，近零冲刷废料** | 开放打 PLA / PETG / TPU / PVA；加罩增 ABS / ASA / PA / PC（300 °C） | Snapmaker Orca (`bambu_bbs`) | `PAUSE` | 暂停恢复前须确认工具头完全落座防撞机；性价比极高的 4 色低废料标杆 |
| **Voron 2.4 (350) + BoxTurtle / ERCF v2**（开源 DIY） | CoreXY（飞龙门），封箱 | `350×350×330`（300 版为 `300×300×280`） | BoxTurtle AFC（4 通道）或 ERCF v2（6–12+ 通道） | 单喷嘴切刀/尖端成型 + 冲刷（受铁氟龙管长影响） | 全工程料（ABS / ASA / PA / PC / CF，110 °C 交流铝床） | OrcaSlicer / PrusaSlicer (`dual`) | `PAUSE` | DIY 机台差异大；需 Klipper ≥0.12.0；Trident 机型须防 Z 床顶升冲刷撞顶盖 |
| **Sovol SV08**（开源 CoreXY） | CoreXY，开放式（可选玻璃罩） | `350×350×345` | 标配单色（开源 Klipper 可改装 BoxTurtle/ERCF） | 标配手动换料 | 加罩支持 ABS / ASA / PC / PA（300 °C，**热床上限 100 °C**） | OrcaSlicer (`bambu_bbs`) | `PAUSE` | 热床上限定在 100 °C（比常规 Voron 低 10 °C），大件 ABS 注意防翘边 |

### 桌面光固化（SLA / MSLA）工艺分流边界
当零件命中以下任一条件时，管线应明确建议**分流至桌面光固化**（如 Elegoo Saturn 4 Ultra 12K `218.88×122.88×220 mm` / `19×24 µm` XY，或 Formlabs Form 4 `200×125×210 mm` / `50 µm` XY），**不走 FDM `.3mf` 挤出机槽位链路**，而是直接输出水密 `.stl` / `.step` 交给 Chitubox / Lychee（`.ctb` / `.goo`）或 PreForm（`.form`）：
- 精细特征/壁厚/微齿 **`< 0.4 mm`**；
- 强光学透明导光件或各向同性低孔隙密封件；
- 需要专用热固性树脂（如 40A 硅胶、生物相容/耐高温树脂）。

---

## 5. 架构落地：`PRINTER_PRESETS` 与双写 `.3mf` 导出器

上述调研已全部编码落地至 `tools/fab_cad/export_multicolor_3mf.py`：
1. **`PRINTER_PRESETS`（22 款主流与 2025–2026 热门机型）** + `get_printer_profile()` 别名解析（如 `"a1"`, `"p2s"`, `"p3c"`, `"h2d"`, `"h3c"`, `"core-one-indx"`, `"k2-plus"`, `"kobra-3-v2"`, `"kobra-s1"`, `"qidi-q2"`, `"ad5x"`, `"cc2"`, `"snapmaker-u1"`, `"voron-2.4-350"` 等）。
2. **`.3mf` 双写方言支持（`three_mf_dialect = "bambu_bbs" | "prusa_slic3rpe" | "dual"`）**：针对 Prusa 系列或跨切片器通用包，自动同步写入 `Metadata/Slic3r_PE_model.config`，实现一份 `.3mf` 覆盖九大切片器。
3. **机型感知路由器升级**：自动检查 H2D 双喷嘴交集有效区（`300×320×320 mm`）、按机型输出准确暂停码（`M400 U1` / `M25` / `PAUSE` / `M600`）、对开放式机台拦截 ABS/ASA/PA/PC 翘边风险、对真换头机（P3C / H3C / Snapmaker U1 / Prusa XL+ / CORE One+ INDX）自动走低废料 `multi_nozzle` 通道。

---

## 6. 参考来源（已核验）

- Bambu Lab A1 / A1 mini / H2D / P2S / X1 EOL: `https://bambulab.com/en/a1/tech-specs`, `https://bambulab.com/en/a1-mini/tech-specs`, `https://bambulab.com/en-us/h2d/tech-specs`, `https://bambulab.com/en-in/support/buying-guide?page=6&id=904691763439546368`, `https://blog.bambulab.com/the-x1-series-is-eol-the-standard-it-set-will-remain-forever/`
- Bambu Lab P3C / H2C / H3C (2025–2026): `https://bambulab.com/en-us/p3c/specs`, `https://blog.bambulab.com/bambu-lab-p3c-brings-home-its-h3c-technology-at-half-the-price/`, `https://3dprint.com/322174/bambu-releases-h2c-with-vortek-system-upgrade/`, `https://www.congeriem.com/blog/blog-bambu-lab-h3c-price-specs`
- Prusa MK4S / CORE One+ / Bondtech INDX / XL+: `https://www.prusa3d.com/product/prusa-core-one/`, `https://www.prusa3d.com/p/bondtech-indx/`, `https://www.prusa3d.com/product/original-prusa-xl-single-toolhead-3d-printer-4/`, `https://3mftostl.io/blog/prusaslicer-project-3mf/`
- Creality K2 Series / Hi / K1C & CFS / CFS 2: `https://www.creality.com/eu/products/k2-series-3d-printer`, `https://3dphub.net/learn/creality-cfs-vs-cfs-c-vs-cfs-2`, `https://github.com/KeWang0622/creality-print-skill/blob/main/SKILL.md`
- Anycubic Kobra 3 V2 / K3 Max V2 / Kobra S1 & ACE 2 Pro: `https://ca.anycubic.com/products/kobra-3-v2`, `https://us.anycubic3d.com/products/ace-2-pro`, `https://github.com/ANYCUBIC-3D/AnycubicSlicerNext`
- QIDI Plus 4 / Q2 / Max4 & QIDI Studio: `https://uk.qidi3d.com/pages/qidi-q2-techspecs`, `https://qidi3d.com/blogs/news/qidi-3d-printer-comparison`, `https://github.com/QIDITECH/QIDIStudio`
- Flashforge AD5X / Elegoo CC2 / Snapmaker U1 / Voron / Sovol SV08: `https://www.flashforge.com/products/flashforge-ad5x-3d-printer`, `https://www.congeriem.com/blog/elegoo-centauri-2-vs-centauri-carbon-2`, `https://press.snapmaker.com/`, `https://armoredturtle.org/docs/boxturtle/index.html`, `https://www.sovol3d.com/products/sovol-sv08-3d-printer`
- Desktop Resin Boundary (Saturn 4 Ultra / Formlabs Form 4): `https://formlabs.com/compare/form-4-vs-elegoo-saturn/`, `https://developer.formlabs.com/api-reference/scenes/`
