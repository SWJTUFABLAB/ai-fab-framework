# 标杆项目一页纸 PRD｜08-offline-voice-assistant-box（离线桌面语音助手音箱：XIAO ESP32S3 + MAX98357A + Ø40 mm 4Ω 3W 密封音腔喇叭 + 双 INMP441 I2S 阵列麦克风）

> **领域包**：`acoustic-audio`（扬声器音腔与麦克风阵列）· Wave 2-2 Track C 最小闭环标杆
> **目标入库路径**：`docs/benchmarks/acoustic-audio-benchmark-prd.md`（本稿产出于 `tmp/audio-c-benchmark/`，由总控三路交叉裁决后合并）
> **复刻门槛**：普通创客空间（0.4 mm 喷嘴 FDM 打印机 + 卡尺 + 十字螺丝刀 + 5V/2A USB-C 适配器 + 烙铁），1 天；一次性触发 `audio_gate.py` ≥80% 检查项（本设计 15/15，见 §7 覆盖矩阵）。
> **证据诚实**：本 PRD 所有数值为 `E1_datasheet`（器件规格，复用 `catalog/seeed-cots/` 已核验卡或 Track A 新增卡）或 `E2_calc`（后腔容积/开孔率/长径比/距离/功率裕量解析推导）；`E3_measured` 一律留待复刻实测后回写，**严禁预填**。扬声器 `xmax` 等以 Track A 器件卡 datasheet 为准，本稿仅取保守下界做安全系数。
> **规则语义约定（供交叉裁决）**：Track A `rules.md` 与 Track B `audio_gate.py` 尚未入库，本稿按派发提示词公共契约的 15 条语义（见 §7 表首列）推定，**编号前缀不变**（`AUDIO-CAV-01..05` / `AUDIO-MIC-01..05` / `AUDIO-PWR-01..05`）；若 Track A/B 最终切分不同，由总控同步改写本稿 §4/§7 与 `seed-pitfalls.yaml` 的 `check_rule_id`。

## 1. 产品一句话与使用场景

- **项目名称**：`08-offline-voice-assistant-box`
- **解决什么问题**：一只掌心大小的桌面音箱，用「XIAO ESP32S3 双 I2S」把 **2× INMP441 双麦阵列（I2S0 输入）** 与 **MAX98357A 3W 功放 + Ø40 mm 密封音腔喇叭（I2S1 输出）** 接到同一块板子上，离线完成「唤醒词 → 本地命令词识别 → 语音播报」的 4 态闭环。既是 1 天可复刻的桌面语音助手原型，也是 `acoustic-audio` 领域包的最小闭环标杆与低成本盲测考题（Stage 0→5 全门禁，重点压测扬声器密封后腔、出音网罩、麦克风拾音通道与功放供电这四类最容易翻车的声学工程点）。
- **目标使用者**：创客空间会员 / 工作坊学员（1 天复刻）；后续作为领域包盲测基准项目；可用于桌面天气/时间播报、串口下发一句话 TTS、唤醒词演示等轻量离线语音交互。

## 2. 核心交互与状态机（4 态）

| 状态 | 触发条件 | 声音/视觉反馈 | 硬件动作 | 约束与要求 |
|---|---|---|---|---|
| **IDLE 静音待机**（默认） | 上电自检后进入；无唤醒词 | 0 dB 静音（功放 `SD_MODE` 拉低进入 0.6 µA 关机态） | 麦克风停止采集（I2S0 关），功放关机 | 待机电流 ≤ 0.6 µA（功放）+ MCU 浅睡；无爆音 |
| **LISTEN 唤醒拾音** | 本地唤醒词（ESP-SR/SenseCraft AI 关键词检测）或按键/串口触发 | 可选板载 LED 呼吸指示（MVP 可省） | I2S0 双麦采集，I2S1 功放保持关机 | 拾音期间不播放，避免自回声；双麦 16 kHz 采样 |
| **SPEAK 语音播报** | 识别到命令词 / 串口下发一句话 | 喇叭播报结果 | `SD_MODE` 先拉低→延时软启→拉高，I2S1 播报，播完回 IDLE | 播报全程不采集（半双工）；`SD_MODE` 软启防开机爆音 |
| **MUTE 硬件静音与开壳维护** | 用户拨静音开关 / 需要开壳 | 无声音（硬件级静音） | `SD_MODE` 拉低 = 功放硬件关机；断电开壳维护 | 硬件静音优先于任何固件状态；开壳前先拔 USB-C |

**迁移规则**：IDLE→LISTEN 由唤醒词触发；LISTEN→SPEAK 由命令词命中触发；SPEAK→IDLE 播报结束自动回；任意态→MUTE 由 `SD_MODE` 硬件拉低即时生效（不依赖固件，杜绝固件卡死时喇叭仍响）；MUTE→IDLE 松开静音后回待机。**半双工设计（LISTEN 与 SPEAK 严格分时）是本 MVP 免硬件 AEC 的依据**。

## 3. 功能边界（做与不做）

- **本期必做（MVP）**：
  - [ ] **主控**：Seeed XIAO ESP32S3（复用 `catalog/seeed-cots/xiao-esp32s3.yaml`），双 I2S：I2S0 接 2× INMP441 立体声阵列、I2S1 接 MAX98357A，零 Strapping/USB/UART0 冲突
  - [ ] **放音子系统**：MAX98357A（复用 `catalog/seeed-cots/max98357a-i2s-amp.yaml`）+ Ø40 mm 4Ω 3W 全频喇叭 + 独立密闭后腔（≥ 50 cm³，2.8 mm 壁厚 + 2 mm EVA 密封垫圈 + 开孔率 ≥ 50% 蜂窝网罩 + 3.5 mm 振膜前净空）
  - [ ] **拾音子系统**：顶面 2× INMP441 I2S MEMS 麦克风（间距 36 mm，距正面喇叭中心 ≥ 48 mm，独立 EVA 密封垫圈 + Ø2.0 mm 短通道 L/D ≤ 2.0 + 透声防尘网布 + 底进音 PCB 通孔对齐）
  - [ ] **供电**：5V/2A USB-C，MAX98357A 独立走 5V 轨（+ 470 µF + 0.1 µF 退耦 + `SD_MODE` 软启防爆音），严禁挂 XIAO 3.3V LDO
  - [ ] 全套 FDM 打印件 + `audio-spec.json`（15 条 `AUDIO-*` 规则全覆盖）
- **本期明确不做（防范围蔓延）**：
  - [ ] **不做内置锂电池**（桌面使用，直接 USB-C 5V/2A 供电；省去充放电/BMS/过放保护与重量）
  - [ ] **不做低音倒相管 / 无源辐射器**（密闭后腔即可，倒相管长度/口径调试成本高、易引入箱体共振）
  - [ ] **不做外接屏幕**（语音交互闭环，无显示需求）
  - [ ] 不做全双工回声消除（AEC）/ 远场波束成形（半双工分时 + 麦距喇叭 ≥ 40 mm 已覆盖 MVP）
  - [ ] 不做立体声双功放 / 更大口径低音单元（单声道 Ø40 mm 3W 足够桌面播报）

## 4. 物理、供电与声学/电学校核（E2_calc）

- **整体尺寸（E2_calc，设计初值，以 STL 实测体积为准）**：外壳约 **60 × 60 × 60 mm**（W×D×H），含出音网罩/振膜净空/扬声器/后腔/后壁的前后堆叠约 48 mm 深度、电子舱与顶盖补齐到 60 mm。整体打印质量 ≈ 50–70 g（PLA，密度 1.24 g/cm³，以 `budget_gate.py` 实测 STL 体积为准）。
- **扬声器（E1_datasheet，保守取整）**：Ø40 mm 4Ω 3W 全频内磁喇叭（Track A `speaker-40mm-4ohm-3w.yaml`），本稿取 `xmax = 1.2 mm` 保守下界、`rated_w = 3 W`、`rated_ohm = 4 Ω`。

### 4.1 扬声器密封后腔（AUDIO-CAV-01/02/04，E2_calc）

- **密闭后腔净容积**：内腔 **54 × 54 × 20 mm = 58.3 cm³**（未扣除扬声器背部磁钢凸起体积，净容积按 ≥ 50 cm³ 设计裕量）。红线 `cavity_volume_cm3 ≥ 0.025 × speaker_dia_mm² = 0.025 × 40² = 40.0 cm³`，本设计 `58.3 ≥ 40` ✓ 且达 PROMPT 目标 ≥ 50 cm³ ✓。
- **声学短路隔离**：扬声器前后声波严格隔离——`acoustic_short_circuit_sealed = true`，扬声器座 Ø40.4 mm 沉台 + 2 mm 闭孔 EVA 压紧垫圈 `gasket_present = true`，压缩率 20–35%，杜绝后腔漏气。
- **箱体壁厚**：`wall_thickness_mm = 2.8 ≥ 2.4` ✓（红线 `< 2.0` FAIL、`2.0–2.4` WARN）；后腔最大无支撑内跨度 `54.0 mm ≤ 60 mm`，`audio_primitives` 判 `ribs_required = false`（`internal_ribs = false` 合规；可选加十字筋 `true` 进一步提升 3 W 大音量刚度）。
- **振膜前净空（AUDIO-CAV-05）**：`cone_clearance_mm = 3.5 ≥ max(2.5, 2 × xmax) = max(2.5, 2.4) = 2.5` ✓（若 Track A 实测 `xmax > 1.75 mm`，需同步加大净空，本稿按 1.2 mm 保守核算）。

### 4.2 出音网罩（AUDIO-CAV-03，E2_calc）

- **六角蜂窝圆孔阵列**：有效辐射孔径 `aperture_dia = 38 mm`、`hole_dia = 2.4 mm`、`pitch = 3.2 mm`、`thickness = 2.0 mm`。
- **实际开孔率**：无限六方密排单元估算 `A_hole / A_cell ≈ 51%`，而 `audio_primitives.speaker_grille_pattern_spec` 计入 Ø38 mm 边界裁切后的精确开孔率为 **`0.4826`（48.26%）** ≥ 0.45 ✓（门禁请以原语精确输出 `0.4826` 为准）；`hole_dia 2.4 ≥ 1.8` ✓、`thickness 2.0 ≤ 2.5` ✓。

### 4.3 拾音通道（AUDIO-MIC-01/02/05，E2_calc）

- **同轴对齐与密封**：MEMS 进音孔（INMP441 底进音 Ø1.0 mm）与壳体 Ø2.0 mm 拾音孔同轴偏差 `port_offset_mm = 0.3 ≤ 0.5` ✓，`port_gasket_sealed = true`（独立 EVA 垫圈隔绝壳内喇叭漏声）。
- **短通道长径比**：`port_dia = 2.0 mm`、总通道长 = 顶盖 2.4 mm + 垫圈压缩 1.4 mm = `duct_length = 3.8 mm`，`L/D = 3.8 / 2.0 = 1.9 ≤ 2.0`（PROMPT 目标）且 `≤ 3.0`（红线）✓。
- **防尘防风噪与底进音核验**：`mesh_or_foam_declared = true`（透声防尘网布贴合拾音孔）；INMP441 为底进音，`bottom_port_pcb_hole_verified = true`（PCB 背面通孔与壳体拾音孔对齐）。

### 4.4 双麦阵列与麦-喇叭隔离（AUDIO-MIC-03/04，E2_calc）

- **阵列间距与锥角**：2× INMP441 顶面间距 `mic_spacing = 36 mm ≥ 20` ✓，拾音孔正前方 ±60° 锥角无凸起遮挡 `acoustic_fov_clear = true`。
- **麦-喇叭距离**：扬声器中心位于正面（x=30, y=0, z=30），双麦位于顶面（x=12/48, y=45, z=60），3D 欧氏距离 `√(18² + 45² + 30²) ≈ 57.0 mm`，XY 平面 2D 保守投影距离 `√(18² + 45²) ≈ 48.47 mm`（均 ≥ 40 mm 红线 ✓；`dual_mic_array_spec` 支持传入 `mic_z_mm`/`speaker_z_mm` 同时核算 2D 与 3D 值）。因 `mic_to_speaker_dist ≥ 40 mm` 且半双工分时，`aec_enabled = false` 合规；双麦与喇叭分处顶面/正面、各自密封，`shared_rigid_baffle_without_isolation = false` ✓。

### 4.5 功放供电与阻抗匹配（AUDIO-PWR-01/02/03/05，E2_calc）

- **阻抗/功率匹配**：`speaker_ohm 4 ≥ amp_min_ohm 4` ✓（禁低阻过载）；`speaker_rated_w 3 ≥ 0.8 × amp_output_w 3 = 2.4` ✓ → 无需软件限幅，`software_gain_limit_db = 0`。
- **供电裕量与退耦**：功放峰值电流取 `catalog` 卡 `peak_current_ma = 800` → `amp_peak_current_a = 0.8`，MCU 峰值 `mcu_peak_a = 0.35`（`catalog/seeed-cots/xiao-esp32s3.yaml` `peak_current_ma 350`），合计 `1.15 A ≤ 0.80 × 2.0 A = 1.6 A` ✓。功放总输出 3 W > 1 W，`amp_on_mcu_3v3_ldo = false`（独立 5V 轨）✓；就近 `bulk_cap_uf = 470 ≥ 220` ✓ + `decoupling_cap_uf = 0.1 ≥ 0.1` ✓。
- **BTL 输出**：MAX98357A 为 BTL 桥接差分输出，`btl_output_grounded_or_shared = false`（SPK+/SPK− 严禁任一端接地或负端共地）✓。
- **接地与防爆音**：`star_ground_or_separated_return = true`（麦参考地与功放大电流地分离、单点共地）；`pop_suppression = "sd_mode_soft_start"`（`SD_MODE` 软启防开机/切换爆音，`catalog` 卡明确 `SD` 拉低进 0.6 µA 静音）✓。

### 4.6 I2S 引脚映射（AUDIO-PWR-04，已与 Track A `rules.md` 附表 C 对齐，E1/E2）

| 总线 | 角色 | XIAO 引脚 | GPIO | 信号 |
|---|---|---|---|---|
| I2S0 | 双 INMP441 阵列（RX） | D8 | GPIO7 | BCLK（两颗 INMP441 SCK 并接） |
| | | D9 | GPIO8 | LRCK / WS（两颗 INMP441 WS 并接） |
| | | D10 | GPIO9 | DIN（双麦 SD 共线；L/R 脚一接 GND、一接 3.3V） |
| I2S1 | MAX98357A（TX） | D0 | GPIO1 | BCLK |
| | | D1 | GPIO2 | LRCK / WS |
| | | D3 | GPIO4 | DOUT（功放 DIN） |
| 控制 | 硬件静音 / 软启 | D4 | GPIO5 | SD_MODE（低电平 = 0.6 µA 关机静音） |
| 保留 | Strapping / UART0 | D2 / D6 / D7 | GPIO3 / GPIO43 / GPIO44 | 保留 Strapping 脚与 UART0 TX/RX 下载调试口，严禁占用 |

- **冲突避让**：Seeed XIAO ESP32S3 的 **`D2=GPIO3`**（Strapping）与 **`D6/D7=GPIO43/44`**（UART0 TX/RX）及原生 USB（GPIO19/20）全部保留不占用，`strapping_conflict = false`、`debug_port_conflict = false`；`D5=GPIO6` 留空备用。双 I2S 各用独立 BCLK/LRCK（`shared_clock_declared = false`，独立 I2S0/I2S1）✓。此映射为 E1/E2（Seeed Wiki 引脚表），上机实测（E3）后回写。

**种子坑 → 本标杆对策**（详见 `knowledge/domains/acoustic-audio/seed-pitfalls.yaml`）：

| 种子坑 | 对策 |
|---|---|
| AUDIO-PIT-001 裸喇叭不做密封后腔声短路 | 独立密闭后腔 58.3 cm³ + 2 mm EVA 垫圈，`audio_gate.py` 对 `acoustic_short_circuit_sealed/gasket_present` 硬 FAIL |
| AUDIO-PIT-002 网孔过密过小闷音糊孔 | 六方蜂窝孔 Ø2.4 / 距 3.2，开孔率 51% ≥ 45%，厚度 2.0 mm |
| AUDIO-PIT-003 底进音麦无垫圈紧邻喇叭啸叫 | 双麦独立 EVA 垫圈 + 麦距喇叭 57 mm ≥ 40 mm，半双工分时 |
| AUDIO-PIT-004 功放挂 MCU 3.3V LDO 播报重启 | 独立 5V 轨 + 470 µF + 0.1 µF，1.15 A ≤ 1.6 A 裕量 |
| AUDIO-PIT-005 BTL 功放 OUT− 接地烧芯片 | `btl_output_grounded_or_shared = false`，SPK+/SPK− 差分直连喇叭 |
| AUDIO-PIT-006 麦克风细长深孔 L/D>5 共振失真 | Ø2.0 mm 短通道 L/D = 1.9 ≤ 2.0 |

## 5. 初步硬件选型（优先查 `catalog/seeed-cots/` 实测库）

| 子系统 | 拟选型号 / SKU | catalog 核验 | 备注 |
|---|---|---|---|
| 主控 MCU | Seeed XIAO ESP32S3（SKU 113991114） | `catalog/seeed-cots/xiao-esp32s3.yaml`（E2_cad_verified，已核验） | 21×17.5 mm，峰值 350 mA，双 I2S 引脚映射见 §4.6 |
| 功放 | MAX98357A I2S 3W Class-D（紫板/黑板） | `catalog/seeed-cots/max98357a-i2s-amp.yaml`（E1，已核验） | 19.4×17.8 mm，5V 轨，峰值 800 mA，SD_MODE 软启；BTL 禁接地 |
| 扬声器 | Ø40 mm 4Ω 3W 全频内磁喇叭 | Track A `catalog/acoustic-audio/speaker-40mm-4ohm-3w.yaml`（E1） | 满功率搭档，最小后腔 ≥ 40 cm³（本设计 58.3 cm³）；**勿复用 8Ω/2W 卡** |
| 麦克风 | INMP441 I2S MEMS ×2 | Track A `catalog/acoustic-audio/mic-inmp441-i2s-mems.yaml`（E1） | Ø14 mm 圆板、底进音 Ø1.0 mm、L/R 引脚支持同总线双麦立体声 |
| 密封垫圈 | 2 mm 闭孔 EVA 声学垫圈 | Track A `catalog/acoustic-audio/acoustic-foam-gasket-eva-2mm.yaml`（E1） | 压缩率 20–35%，防声短路与麦串扰 |
| 网罩/网布 | 蜂窝网罩 + 透声防尘网布 | Track A `catalog/acoustic-audio/hardware-speaker-grille-mesh-cloth.yaml`（E1） | 开孔率 ≥ 45%（本设计 51%），网布贴合避让振膜 |
| 退耦 | 470 µF 电解 + 0.1 µF 陶瓷 | 通用件 | 就近 Vin 15 mm 内；`catalog` 卡明确 ≥ 220 µF + ≥ 100 nF |
| 打印耗材 | PLA | 通用件 | 密度 1.24，仅用于 `budget_gate.py` 估重 |
| 供电 | 5V/2A USB-C 适配器 | 通用件 | 功放独立 5V 轨，**不从 XIAO 3.3V LDO 取电** |

## 6. Stage 1｜概念草图与结构分解（盲测时必出图，此处为文字基准）

- **底到顶 / 前到后分解**：外壳一体打印（底板 + 四周壁 + 顶盖，前板为网罩格栅）；前板内侧 Ø40.4 mm 沉台压装扬声器（2 mm EVA 垫圈压紧）→ 扬声器正后方为**独立密闭后腔**（54×54×20 mm，内十字筋，2.8 mm 壁）→ 后腔之后为**电子舱**（叠装 XIAO + MAX98357A + 2× INMP441 模块）→ 顶盖 2.4 mm 开两个 Ø2.0 mm 拾音孔（贴透声网布）→ 后壁 USB-C 开孔。
- **放音链**：XIAO I2S1（`D0/D1/D3 = GPIO1/2/4`）→ MAX98357A（BCLK/LRC/DIN）→ BTL 差分 SPK+/SPK− → Ø40 mm 喇叭；`SD_MODE`（`D4=GPIO5`）控制软启/静音。
- **拾音链**：2× INMP441 底进音孔朝上，经顶盖 Ø2.0 mm 短通道 + EVA 垫圈 + 透声网布进音；L/R 引脚一麦接 GND（左声道）、一麦接 3.3V（右声道），共享 BCLK/LRCK/SD 三线回 XIAO I2S0（`D8/D9/D10 = GPIO7/8/9`）。
- **分件与连接**：壳体 + 顶盖两件（或一体 + 顶盖可拆），M2/M2.5 自攻螺钉；扬声器压装可拆、功放/麦模块排针可拔，**禁热熔胶直粘振膜与 MEMS 进音孔**；后腔与电子舱之间隔板打胶/密封筋保证气密。
- **走线**：功放大电流 5V 走线 ≥ 0.8 mm 宽、就近 470 µF；麦克风 I2S 信号线远离功放电源线与喇叭磁钢；麦参考地与大电流地单点共地。
- **系统框图（电源树与信号）**：

```
  USB-C 5V/2A ──┬── [470µF + 0.1µF] ── MAX98357A Vin（独立 5V 轨，BTL 输出）
                ├── XIAO ESP32S3 5V → 板载 3.3V LDO → 2× INMP441 VDD（低功耗逻辑）
                │      ├─ I2S0: D8/GPIO7 BCLK · D9/GPIO8 LRCK · D10/GPIO9 DIN ← 2× INMP441（L/R 分声道）
                │      ├─ I2S1: D0/GPIO1 BCLK · D1/GPIO2 LRCK · D3/GPIO4 DOUT → MAX98357A DIN
                │      ├─ D4/GPIO5 → MAX98357A SD_MODE（软启 / 硬件静音）
                │      └─ 保留 D2/GPIO3 (Strapping) 与 D6/D7 (UART0 GPIO43/44)；共地单点汇流
```

## 7. Stage 4｜门禁验收命令链（硬门禁，全 PASS 才可 Stage 5）

前置：按 `projects/08-offline-voice-assistant-box/` 建仓（`design/audio-spec.json`、`design/exports/*.stl`、`design/genome.json`、`bom.csv`、`guide/index.html`、`log/`）。`audio-spec.json` 按 Track B 字段契约填齐 `speakers / microphones / power_and_amp / i2s_bus` 四段（数值即 §4 所列）。

```bash
# 1) 声学领域门禁（本包核心；≥80% 检查项须被真实触发，failure_count == 0）
python3 tools/fab_gates/audio_gate.py projects/08-offline-voice-assistant-box/design/audio-spec.json \
  --out projects/08-offline-voice-assistant-box/log/audio_report.json

# 2) 3D 打印 DFM：水密/严格 2-流形/法线朝外/悬垂 + 2×2 四视图
python3 tools/fab_gates/dfm_gate.py projects/08-offline-voice-assistant-box/design/exports \
  --render projects/08-offline-voice-assistant-box/design/exports/qa_views.png

# 3) 预算与 BOM 一致性（STL 体积 vs genome.json、bom.csv 行数学、catalog 卡存在性；PLA 密度 1.24）
python3 tools/fab_gates/budget_gate.py projects/08-offline-voice-assistant-box --density 1.24 --catalog-dir catalog

# 4) 驾驶舱链接 + 6 目录制造 ZIP 解压实测（0 断链）
python3 tools/fab_gates/package_gate.py projects/08-offline-voice-assistant-box/guide/index.html
python3 tools/fab_gates/package_gate.py projects/08-offline-voice-assistant-box/delivery.zip
```

**验收判据**：四条链退出码全 0；`audio_report.json` 的 `failure_count == 0` 且无静默 PASS（缺字段必须 FAIL/WARN）；下表覆盖 15/15（≥80%）。合并入库后另跑 `python3 scripts/validate_repo.py` 须 0 errors / 0 warnings。

**门禁覆盖矩阵（15 条公共契约 → 触发方式）**：

| 规则 ID（语义为推定） | 标杆触发点 | 预期 |
|---|---|---|
| AUDIO-CAV-01 声学短路隔离 | `acoustic_short_circuit_sealed=true` + `gasket_present=true`（2 mm EVA） | PASS（反例：`acoustic_short_circuit_sealed=false` → FAIL） |
| AUDIO-CAV-02 有效后腔容积 | `cavity_volume_cm3=58.3 ≥ 0.025×40²=40` | PASS（反例：30 cm³ → FAIL） |
| AUDIO-CAV-03 网罩开孔率与孔径 | `grille_open_area_ratio=0.4826 ≥ 0.45`（原语精确值）、`hole 2.4 ≥ 1.8`、`thickness 2.0 ≤ 2.5` | PASS（反例：0.30 → FAIL） |
| AUDIO-CAV-04 壁厚与防共振 | `wall 2.8 ≥ 2.4`、span 54.0 ≤ 60（`internal_ribs` 可选 `false`/`true` 均合规） | PASS（反例：wall 1.8 → FAIL） |
| AUDIO-CAV-05 振膜前净空 | `cone_clearance 3.5 ≥ max(2.5, 2×1.2=2.4)=2.5` | PASS（反例：1.5 → FAIL） |
| AUDIO-MIC-01 拾音孔同轴对齐与密封 | `port_offset 0.3 ≤ 0.5`、`port_gasket_sealed=true` | PASS（反例：offset 1.0 → FAIL） |
| AUDIO-MIC-02 拾音通道长径比 | `duct 3.8 / port 2.0 = 1.9 ≤ 3.0`、`port 2.0 ≥ 1.5` | PASS（反例：duct 10 → L/D 5 → FAIL） |
| AUDIO-MIC-03 麦-喇叭隔离与减振 | `mic_to_speaker_dist` 3D `57.0 mm` / 2D `48.47 mm` ≥ 40、`shared_rigid_baffle=false` | PASS（反例：dist 25 且 `aec_enabled=false` → FAIL） |
| AUDIO-MIC-04 阵列间距与锥角无遮挡 | `mic_spacing 36 ≥ 20`、`acoustic_fov_clear=true` | PASS（反例：spacing 15 → FAIL） |
| AUDIO-MIC-05 防尘防风噪与底进音核验 | `mesh_or_foam_declared=true`、`bottom_port_pcb_hole_verified=true` | PASS（反例：`bottom_port_pcb_hole_verified=false` → FAIL） |
| AUDIO-PWR-01 阻抗与功率匹配 | `4 ≥ 4`、`3 ≥ 0.8×3=2.4`、`software_gain_limit_db=0` | PASS（反例：2Ω 喇叭 → FAIL） |
| AUDIO-PWR-02 供电裕量与退耦 | `0.8+0.35=1.15 ≤ 0.8×2=1.6`、`amp_on_mcu_3v3_ldo=false`、`bulk 470 ≥ 220`、`decoup 0.1` | PASS（反例：`amp_on_mcu_3v3_ldo=true` → FAIL） |
| AUDIO-PWR-03 BTL 桥接禁接地/短接 | `btl_output_grounded_or_shared=false` | PASS（反例：`=true` → FAIL） |
| AUDIO-PWR-04 I2S 时钟/数据零冲突 | I2S0(`D8/D9/D10=GPIO7/8/9`) + I2S1(`D0/D1/D3=GPIO1/2/4`) + `SD_MODE`(`D4=GPIO5`) 全唯一，避开 `D2=GPIO3` Strapping 与 `D6/D7=GPIO43/44` UART0 | PASS（反例：占用 D2=GPIO3 或 D6=GPIO43 → FAIL） |
| AUDIO-PWR-05 星形接地与防爆音 | `star_ground_or_separated_return=true`、`pop_suppression="sd_mode_soft_start"` | PASS（反例：`pop_suppression="none"` → FAIL） |

**设计触发 15/15 = 100%（保底 12/15 = 80%）**。本稿按公共契约阈值逐条核算，无 WARN；若 Track B 将某阈值实现为更严的区间（如 L/D 按 ≤ 2.0 目标设为 WARN 带），本设计仍为 15 条全触发、0 FAIL。

## 8. 复刻时间预算与成本（1 天）

- **上午**：领料与 PRD 签核（30 min）→ 打印网罩试片 + 卡尺核 Ø40 沉台/垫圈压缩（40 min，打印期间并行）→ 参数化建模出 `audio-spec.json` + `audio_gate.py`（80 min）。
- **下午**：FDM 打印壳体/顶盖/网罩（90 min，可提前开打）→ 装配 + 4 态交互与播报/拾音实测（60 min）→ E3 回写 `log/` + 四条门禁链 + 驾驶舱 + 制造 ZIP（60 min）→ 人类验收（30 min）。
- **BOM 预算**：≈ ¥60–90（E2 估算，以 `bom.csv` 实价为准）；XIAO ESP32S3 ≈ ¥25、MAX98357A ≈ ¥8、INMP441 ×2 ≈ ¥12、Ø40 4Ω 3W 喇叭 ≈ ¥6、EVA 垫圈/网布 ≈ ¥3、470 µF + 0.1 µF ≈ ¥3、PLA ≈ 60 g ≈ ¥4、USB-C 线与五金 ≈ ¥5（5V/2A 适配器复用）。
- **整机重量**：≈ 0.08–0.12 kg（E2_calc，PLA 50–70 g + 扬声器/功放/麦/主控 ≈ 30 g；以 `budget_gate.py` 实测 STL 体积与实物实称为准）。

## 9. 人类签核（Gate 0 & Gate 1）

- [ ] **PRD 签核**：目标、4 态状态机、尺寸/供电与声学边界已确认。
- [ ] **概念草图签核**：外观形态、分件装配思路与器件选型已确认，批准进入 Stage 2–4 代码化设计与门禁校验。
- [ ] **上机前签核**：Ø40 沉台/垫圈压缩实测已回写 `audio-spec`，网罩开孔率 51% 打印无糊孔，`audio_gate.py` 0 FAIL，操作者已确认 MAX98357A 走独立 5V 轨、SPK− 未接地、双麦 L/R 分声道接线正确。
- **签核日期**：`YYYY-MM-DD`
