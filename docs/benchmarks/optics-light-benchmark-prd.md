# 标杆项目一页纸 PRD｜09-ambient-presence-status-lamp（桌面感知氛围状态灯）

> **领域包**：`optics-light`（漫射光柱、导光管与光学窗口）· Wave 2-3 Track C 最小闭环标杆
> **目标入库路径**：`docs/benchmarks/optics-light-benchmark-prd.md`（本稿产出于 `tmp/optics-c-benchmark/`，由总控三路交叉裁决后合并）
> **复刻门槛**：普通创客空间（FDM 3D 打印机 + 电烙铁/热风枪 + 万用表 + 卡尺 + 一台可跑 Python 3.9 的电脑），1 天；一次性触发 `optics_gate.py` ≥80% 检查项（本设计 14/15 硬 PASS + `OPT-FOV-04` 显式 N/A，见 §7 覆盖矩阵）。
> **证据诚实**：本 PRD 所有数值为 `E1_datasheet`（器件规格/官方 Wiki）或 `E2_calc`（解析推导）；`E3_measured` 一律留待复刻实测后回写，**严禁预填**。VL53L0X 单孔孔径、灯环 pitch 等来料相关参数在本稿中给出保守设计值并标注待实测复核，不是实测值。
> **规则语义约定（供交叉裁决）**：Track B `optics_gate.py` 与 Track A `rules.md` 尚未入库，本稿按派发提示词的公共契约 15 条规则语义推定（见 §7 表首列），**编号前缀不变**；若 Track A/B 的最终字段切分不同，由总控同步改写本稿 §4/§7 与 `seed-pitfalls.yaml` 的 `check_rule_id`。

## 1. 产品一句话与使用场景

- **项目名称**：`09-ambient-presence-status-lamp`
- **解决什么问题 / 带来什么体验**：桌面上需要一块既能“报状态”、又能“造氛围”的柔和光斑——底部一圈彩色状态环告诉你当前是待机/专注/挥手交互/暗室自动调光，顶部半透白漫射光柱提供不刺眼的氛围照明；挥手即可切换状态，进暗室自动降低亮度护眼。同时作为 `optics-light` 领域包的最小闭环标杆与低成本模型盲测考题（Stage 0→5 全门禁）。
- **目标使用者**：创客空间会员 / 工作坊学员（1 天复刻）；后续作为领域包盲测基准项目。

## 2. 核心交互与状态机（4 态）

| 状态 | 触发条件（传感器/按键） | 灯光反馈 | 机械动作 | 约束与要求 |
|---|---|---|---|---|
| **IDLE 柔和呼吸**（默认待机） | 上电默认，无手势、无近距遮挡 | 底部状态环与顶部氛围光以低亮度暖白缓慢呼吸（呼吸周期约 3 s） | 无 | 静音 0 dB；待机峰值电流低（软件亮度钳位下的呼吸均值远低于峰值） |
| **FOCUS 专注冷白** | 挥手切换（VL53L0X 检测到一次有效挥手）进入 | 底部状态环亮专注色（冷白/青），顶部氛围光提升到设定亮度用于桌面照明 | 无 | 亮度仍受 50% 软件钳位上限约束；FOCUS 为持续满亮度工况的 E2 热校核基准态 |
| **GESTURE 挥手切态** | VL53L0X ToF 手势窗口检测到手在 50–200 mm 内一次完整接近-离开 | 灯光状态在 IDLE↔FOCUS 间切换，切换瞬间底部环快速闪两下作为确认反馈 | 无 | 窗口内无遮挡、无内部杂散光串扰；挥手不触发误判（见 OPT-FOV-02） |
| **AUTO_DIM 暗室自动降亮** | 顶面 BH1750 测得环境照度低于阈值（如 < 30 lx）持续 2 s | 顶部氛围光自动降至最低可视档，底部环保持状态色但同步调暗 | 无 | 调光必须“渐降”不可骤闪；BH1750 窗口 ±60° 无遮挡，且不得被灯环自身杂散光干扰（见 OPT-FOV-03） |

**迁移规则**：IDLE↔FOCUS 由一次有效挥手切换（GESTURE 是瞬时过渡态）；任意亮态在暗室下自动叠加 AUTO_DIM（调光优先级高于状态色，但不改变状态语义）；AUTO_DIM 在环境照度回升后自动解除。**四个状态共享同一组 24 珠 WS2812B，靠软件分区（底部环段 + 顶部氛围段）与亮度钳位区分，无额外机械切换机构。**

## 3. 功能边界（做与不做）

- **本期必做（MVP）**：
  - [ ] 主控 XIAO ESP32S3 驱动 24 珠 WS2812B 灯环（LED 数据线经 74AHCT125 电平转换 + 330 Ω 串联阻尼电阻）
  - [ ] I2C 双传感器：VL53L0X（`0x29`）手势窗口 + BH1750（`0x23`）环境光自动调光窗口，共用 `D4/D5` I2C 总线
  - [ ] 半透白 PLA 圆柱漫射光柱（壁厚 1.2 mm，径向混光距 10.0 mm）+ 内部双区不透明黑色遮光隔墙（隔墙厚 1.6 mm、贴合间隙 0.2 mm）
  - [ ] 底座接缝阶梯遮光迷宫 + 侧面 1 根 Ø3 mm 亚克力导光柱引出板载电源指示灯
  - [ ] 独立 5V/2A USB-C 供电 + 470 µF 电解电容 + 软件亮度钳位 50% + 底座散热对流孔
  - [ ] 参数化 3D 结构（漫射柱/底座/隔墙/导光柱支架）+ 一份 `optics-spec.json`（驱动 `optics_gate.py`）
- **本期明确不做（防范围蔓延）**：
  - [ ] **不做内置锂电池**：只做 USB-C 5V/2A 直供，避免锂电安全与充放电管理范围
  - [ ] **不做 220V 市电调光**：不做可控硅/高压调光，全部供电只到 5V SELV
  - [ ] **不做外接屏幕**：状态只通过灯光表达，不引入 OLED/墨水屏
  - [ ] **不做毫米波雷达（MVP 不含）**：`OPT-FOV-04` 显式 N/A；仅保留可选 24 GHz 雷达扩展位（见 §5/§7），加入时另跑一次门禁
  - [ ] 不做 Wi-Fi/联网、不做语音、不做多灯组级联（本设计 24 珠 ≤ 30，无需多点供电注入）

## 4. 物理、供电与制造工艺约束（E2_calc，严禁编造 E3）

- **整体尺寸（E2_calc）**：底座 Ø82 × 30 mm + 漫射光柱 Ø80 × 90 mm，装配后总高 ≈ 118 mm；光柱内径 Ø77.5 mm（径向混光距 10.0 mm）、壁厚 1.2 mm。
- **混光距离比（OPT-DIFF-01）**：24 珠灯环 pitch circle Ø57.5 mm（catalog E1），弧距 `led_pitch_mm = π × 57.5 / 24 = 7.53 mm`；`mix_distance_mm = 10.0 mm`。混光距离比 `10.0 / 7.53 = 1.33 ≥ 0.8` ✓。派发提示词保守取 `led_pitch = 8.6 mm` 时 `10.0 / 8.6 = 1.16 ≥ 0.8` 亦 ✓——两种口径下结论一致、均无颗粒感（≥ 0.8 红线）。
  - **口径备注（供交叉裁决）**：本稿以 catalog `led-ring-ws2812b-24.yaml` 的 `led_pitch_circle_diameter = 57.5 mm` 换算 7.53 mm 为准，同时保留提示词的 8.6 mm 作保守校核；Track B `optics_primitives.diffuser_cavity_spec(led_pitch_mm=7.5, ring_dia_mm=66.0)` 默认值与 7.53 mm 同口径。最终以 Track A/B 裁决的单一 `led_pitch_mm` 为准。
- **漫射壁厚（OPT-DIFF-02）**：`diffuser_material = translucent_pla`、`diffuser_wall_mm = 1.2 mm`，落在 `[0.8, 2.4] mm` 内 ✓（不漏光脆弱、不严重吸光）。
- **双区遮光隔墙（OPT-DIFF-03）**：`zone_count = 2`（底部状态环 + 顶部氛围光），`light_baffle_present = true`；`baffle_wall_mm = 1.6 mm ≥ 1.2` ✓；`baffle_to_diffuser_gap_mm = 0.2 mm ≤ 0.3` ✓（不串光）。
- **导光管（OPT-DIFF-04）**：侧面 Ø3 mm 实心亚克力导光柱引出 XIAO 板载电源指示灯。`pipe_dia_mm = 3.0 ≥ 2.0` ✓；`bend_radius_mm = 8.0 ≥ 2.0 × 3.0 = 6.0` ✓（全反射不破）；`led_to_pipe_gap_mm = 1.0 ≤ 1.5` ✓；`pipe_offset_mm = 0.2 ≤ 0.5` ✓。
- **壳体接缝遮光（OPT-DIFF-05）**：底座与光柱接缝做阶梯搭接遮光迷宫（`light_trap_seam_declared = true`），防板载电源指示灯/LED 背面光从外壳接缝漏出。
- **FOV 开窗口径（OPT-FOV-01，解析推导）**：`window ≥ 2 × (window_standoff + panel_thickness) × tan(fov/2) + sensor_aperture + 2 × align_margin`（默认 `align_margin = 0.5 mm`）。
  - **VL53L0X 手势窗口（正面）**：`fov 25°`、`window_standoff 1.0 mm`、`panel_thickness 2.0 mm`、`sensor_aperture 2.5 mm`（单孔保守估计，待实测复核）、`margin 0.5 mm` → 最小口径 `2 × 3.0 × tan(12.5°) + 2.5 + 1.0 = 4.83 mm`；设计开 Ø6.0 mm 圆孔，`6.0 ≥ 4.83` ✓。
  - **BH1750 环境光窗口（顶面）**：`fov ±60°（全角 120°）`、`window_standoff 1.0 mm`、`panel_thickness 2.0 mm`、`sensor_aperture 1.0 mm`、`margin 0.5 mm` → 最小口径 `2 × 3.0 × tan(60°) + 1.0 + 1.0 = 12.39 mm`；设计开 Ø14.0 mm 圆孔，`14.0 ≥ 12.39` ✓。
- **ToF 抗串扰（OPT-FOV-02）**：VL53L0X 前置透明 IR 保护盖片，`has_cover_glass = true`、`cover_gap_mm = 1.0 ≤ 2.0` ✓、`tx_rx_optical_divider = true`（发射/接收光学隔断垫片）、`ir_transmissive_cover = true`（严禁普通磨砂/乳白漫射片罩在 ToF 前）。
- **抗杂散光（OPT-FOV-03）**：两个窗口周边遮蔽内部灯环杂散光（`stray_light_shielded = true`），镜头窗内壁黑色哑光 + 消光阶梯。
- **同轴与防尘（OPT-FOV-05）**：传感器光学中心与窗口同轴偏差 `window_offset_mm = 0.2 ≤ 0.5` ✓；`window_protection_declared = true`（可清洁防尘保护片/防尘网）。
- **WS2812B 峰值电流与 5V/2A 80% 裕量（OPT-LED-01，E2_calc）**：每珠按 `60 mA` 核算，软件钳位 50% → `24 × 60 mA × 0.5 = 720 mA = 0.72 A`；`+ mcu_peak 0.35 A = 1.07 A`；`supply_max = 2.0 A`、`0.80 × 2.0 = 1.6 A`，`1.07 A ≤ 1.6 A` ✓；`software_current_limit_ma = 720 > 0` ✓。
- **电平匹配（OPT-LED-02）**：`mcu_logic_v = 3.3 V`、`led_vdd_v = 5.0 V`，`0.7 × 5.0 = 3.5 V`，`3.3 < 3.5` → 必须电平转换；`level_shifter = "74ahct125"` ✓。
- **数据线与大电容（OPT-LED-03）**：`data_series_resistor_ohm = 330 ∈ [220, 470]` ✓；24 珠 > 8 珠 → `bulk_cap_uf = 470 ≥ 470` ✓。
- **供电隔离（OPT-LED-04）**：灯环直接取自 5V USB 轨，`led_on_mcu_3v3_ldo = false` ✓（严禁挂 3.3V LDO 下游）；24 珠 ≤ 30 且峰值 0.72 A ≤ 1.5 A，多点注入非强制，但本稿仍 `power_injection_declared = true`（单点注入 + 470 µF 就近电容，明示设计）。
- **漫射腔热负荷（OPT-LED-05，E2_calc）**：全白持续电功率 `led_continuous_w = 0.72 A × 5.0 V = 3.6 W > 2.0 W`，且 `enclosure_material = pla` → 必须散热；本稿 `thermal_mitigation_declared = true`（底座对流孔 + 灯环/驱动发热集中在底座，漫射腔顶部与发热源分离）。
- **XIAO ESP32S3 引脚映射表（E1_datasheet，避开 Strapping 与 UART0）**：

| XIAO 引脚 | GPIO | 本设计用途 | 备注 |
|---|---|---|---|
| D0 | GPIO1 | 保留（可选：外部按键） | ADC1 |
| D1 | GPIO2 | **LED DIN → 74AHCT125 1A（1Y → 330 Ω → WS2812B DIN）** | 非 Strapping、非 UART0，ADC1 |
| D2 | GPIO3 | **禁用/保留** | ESP32-S3 Strapping 脚（GPIO3），严禁接外设 |
| D3 | GPIO4 | 保留（可选扩展位） | ADC1 |
| D4 | GPIO5 | **I2C SDA** → VL53L0X(0x29) + BH1750(0x23) | 板载默认 I2C |
| D5 | GPIO6 | **I2C SCL** → 同上 | 板载默认 I2C |
| D6 | GPIO43 | **禁用/保留** | UART0 TX，调试下载口 |
| D7 | GPIO44 | **禁用/保留** | UART0 RX，调试下载口 |
| D8 | GPIO7 | 保留（可选扩展位） | — |
| D9 | GPIO8 | 保留（可选扩展位） | — |
| D10 | GPIO9 | 保留（可选扩展位） | — |

  - **I2C 地址**：VL53L0X = `0x29`、BH1750 = `0x23`，无冲突（共享 `D4/D5` 总线，各配 4.7 kΩ 上拉）。
  - 固件调试统一走 USB-CDC（D6/D7 UART0 保持空闲），不上 D2 Strapping 脚。

**种子坑 → 本标杆对策**（详见 `knowledge/domains/optics-light/seed-pitfalls.yaml`）：

| 种子坑 | 对策 |
|---|---|
| OPT-PIT-001 灯珠紧贴漫射罩（混光距 < 0.5×pitch） | 径向混光距 10.0 mm ≥ 0.8×pitch，光柱壁厚 1.2 mm |
| OPT-PIT-002 3.3V GPIO 直驱 5V WS2812B 且无 330 Ω | 74AHCT125 电平转换 + 330 Ω 串联电阻，DIN 走 D1 |
| OPT-PIT-003 全白无软件限流且挂开发板引脚供电 | 软件钳位 50%（720 mA）+ 独立 5V/2A USB-C + 470 µF |
| OPT-PIT-004 ToF 前加磨砂片且无发收隔断 | 透明 IR 盖片 + 发射/接收光学隔断垫片，盖片距传感器 1.0 mm |
| OPT-PIT-005 开窗按芯片尺寸直挖深孔未按 FOV 外扩 | VL53L0X Ø6.0 / BH1750 Ø14.0，均按 FOV 锥角公式外扩 |
| OPT-PIT-006 高密度灯带塞密闭 PLA 腔满功率 | 底座对流孔 + 50% 钳位 + 发热源与漫射腔分离 |

## 5. 初步硬件选型（catalog 卡以总控合并后 `catalog/optics-light/` 为准）

| 子系统 | 拟选型号 / SKU | catalog 核验 | 备注（电压/电流/接口） |
|---|---|---|---|
| 主控 MCU | Seeed XIAO ESP32S3（113991114） | `catalog/seeed-cots/xiao-esp32s3.yaml`（E2） | 5V USB-C IN / 3.3V Logic，I2C D4/D5，峰值 350 mA |
| 灯环 | 24-LED WS2812B 5050（Ø65 OD / Ø50 ID） | `catalog/seeed-cots/led-ring-ws2812b-24.yaml`（E1） | 5V，单线 800 kbps DIN；峰值 24×60 mA=1.44 A（固件限 50%） |
| 电平转换 | 74AHCT125 / SN74AHCT125N | Track A `ic-74ahct125-level-shifter.yaml`（E1） | 3.3V→5V，四路，WS2812B 800 kHz 匹配 |
| ToF 手势 | Grove VL53L0X（101020532） | `catalog/seeed-cots/grove-vl53l0x.yaml`（E2） | I2C `0x29`，25° FOV，3.3/5V，峰值 40 mA |
| 环境光 | BH1750（GY-302） | Track A `sensor-bh1750-ambient-light.yaml`（E1） | I2C `0x23`，1–65535 lx，±60° 半角 |
| 导光柱 | Ø3 mm 实心亚克力 | Track A `hardware-light-pipe-pmma-3mm.yaml`（E1） | 全反射最小弯曲半径 ≥ 2×D |
| 漫射材 | 半透白/自然色 PLA | Track A `material-diffuser-translucent-pla.yaml`（E1） | 壁厚 0.8–2.4 mm，密度 1.24 g/cm³ |
| 阻容 | 330 Ω（±5%）+ 470 µF/10V 电解 | 通用件（**待建卡**或并入阻容通用卡） | DIN 阻尼 + 电源大电容 |
| 供电 | 5V/2A USB-C 适配器 + USB-C 线 | 通用件 | 满载 1.07 A ≤ 80%×2 A |
| 连接器 | Grove 4P（HY2.0）+ JST-PH 3P + 2.54 排针 | 通用件 | 传感器走 Grove，灯环走 JST-PH 3P |
| 可选扩展（不进 MVP BOM） | 24GHz mmWave XIAO（101010001） | `catalog/seeed-cots/mmwave-24ghz-xiao.yaml`（E2） | 叠加于 XIAO，占 D2/D3；加入时触发 OPT-FOV-04 |

## 6. Stage 1｜概念草图与结构分解（盲测时必出图，此处为文字基准）

- **自下而上的分件（由底到顶）**：底座（黑 PLA，Ø82 × 30）— 24 珠 WS2812B 灯环（Ø65/Ø50，水平安装，LED 朝上，卡在底座中心凸台上）— 内部双区黑色遮光隔墙（环形，厚 1.6 mm）— 漫射光柱（半透白 PLA，Ø80 × 90，壁厚 1.2 mm）— 顶部可清洁防尘盖（预留 BH1750 Ø14 开窗）。底座正面开 VL53L0X Ø6 窗口与 Ø3 导光柱侧出孔，顶面开 BH1750 Ø14 窗口。
- **俯视布局（内腔 Ø77.5）**：

```
         ← Ø80 漫射光柱（壁厚 1.2，内径 Ø77.5）→
      ┌──────────────────────────────────────────┐
      │           顶部氛围区（半透白漫射）         │   ← 顶部 BH1750 Ø14 开窗
      │     内部黑色环形遮光隔墙（厚 1.6，间隙 0.2）│   ← 分隔双区
      │           底部状态环区（半透白漫射）        │   ← 侧面 Ø3 导光柱 + 正面 VL53L0X Ø6 窗口
      └──────────────────────────────────────────┘
       24 珠 WS2812B 环（Ø65 OD / Ø50 ID，pitch circle Ø57.5）水平置于底座，LED 朝上
       底座 Ø82 × 30：XIAO + 74AHCT125 + 传感器 + 电源管理 + 对流孔 + 接缝阶梯遮光迷宫
```

- **分件与连接**：底座与光柱采用环形止口定位 + 阶梯搭接（遮光迷宫），无胶水、免工具可拆；灯环通过中心凸台定位、螺钉/卡扣压紧（出线缺口避开透光区）；VL53L0X/BH1750 用 Grove 4P 直插，背面留 ≥15 mm 开放式出线净空（Grove 立式插座）；74AHCT125 与 330 Ω、470 µF 就近焊接在底座载板/洞洞板上，灯环 5V/GND 从 USB-C 入口直接取电（不经 XIAO 3.3V LDO）。
- **电源树与信号框图**：USB-C 5V/2A → 入口 470 µF 电解 → ① 灯环 5V（独立 5V 轨）② XIAO 5V IN（板载 LDO 出 3.3V 逻辑）③ 74AHCT125 VCC=5V。信号：XIAO D1(GPIO2) → 74AHCT125 → 330 Ω → 灯环 DIN；D4/D5 → I2C（VL53L0X 0x29 + BH1750 0x23，各 4.7 kΩ 上拉）；D6/D7 与 D2 留空。GND 星形汇接于底座载板铺铜。

## 7. Stage 4｜门禁验收命令链（硬门禁，全 PASS 才可 Stage 5）

前置：按 `projects/09-ambient-presence-status-lamp/` 建仓（`design/optics-spec.json`、`design/exports/*.stl`、`design/genome.json`、`bom.csv`、`guide/index.html`、`log/`）。`optics-spec.json` 含 `diffusers / light_pipes / optical_windows / led_system` 四段（字段契约见 Track B）。

```bash
# 1) 光学领域门禁（本包核心；≥80% 检查项须被真实触发，failure_count == 0）
python3 tools/fab_gates/optics_gate.py projects/09-ambient-presence-status-lamp/design/optics-spec.json \
  --out projects/09-ambient-presence-status-lamp/log/optics_report.json

# 2) 3D 打印件 DFM：水密/严格 2-流形/法线朝外/悬垂 + 2×2 四视图
python3 tools/fab_gates/dfm_gate.py projects/09-ambient-presence-status-lamp/design/exports \
  --render projects/09-ambient-presence-status-lamp/design/exports/qa_views.png

# 3) 预算与 BOM 一致性（STL 体积 vs genome.json、bom.csv 行数学、catalog 卡存在性；PLA 密度 1.24）
python3 tools/fab_gates/budget_gate.py projects/09-ambient-presence-status-lamp \
  --density 1.24 --catalog-dir catalog

# 4) 驾驶舱链接 + 6 目录制造 ZIP 解压实测（0 断链）
python3 tools/fab_gates/package_gate.py projects/09-ambient-presence-status-lamp/guide/index.html
python3 tools/fab_gates/package_gate.py projects/09-ambient-presence-status-lamp/delivery.zip
```

**验收判据**：四条链退出码全 0；`optics_report.json` 中 `failure_count == 0` 且无静默 PASS（缺字段必须 FAIL/WARN）；下表覆盖 ≥12/15（80%）。合并入库后另跑 `python3 scripts/validate_repo.py` 须 0 errors / 0 warnings。

**门禁覆盖矩阵（15 条公共契约 → 触发方式）**：

| 规则 ID（语义为推定） | 标杆触发点（`optics-spec.json` 声明值） | 预期 |
|---|---|---|
| OPT-DIFF-01 混光距离比 | `mix_distance_mm = 10.0`，`led_pitch_mm = 7.53`（或 8.6），比 1.33/1.16 ≥ 0.8 | PASS（反例：`mix_distance = 3.0` → 硬 FAIL 颗粒感） |
| OPT-DIFF-02 漫射壁厚 | `diffuser_material = translucent_pla`，`diffuser_wall_mm = 1.2 ∈ [0.8, 2.4]` | PASS（反例：壁厚 0.5 或 3.5 → FAIL） |
| OPT-DIFF-03 双区遮光隔墙 | `zone_count = 2`，`light_baffle_present = true`，`baffle_wall_mm = 1.6`，`baffle_to_diffuser_gap_mm = 0.2` | PASS（反例：间隙 0.9 → FAIL 串光） |
| OPT-DIFF-04 导光管几何 | `pipe_dia_mm = 3.0`，`bend_radius_mm = 8.0`，`led_to_pipe_gap_mm = 1.0`，`pipe_offset_mm = 0.2` | PASS（反例：`bend_radius = 4.0` → FAIL 漏光） |
| OPT-DIFF-05 接缝遮光迷宫 | `light_trap_seam_declared = true` | PASS（反例：缺失 → WARN/FAIL） |
| OPT-FOV-01 FOV 零遮挡 | VL53L0X：`window_w/h = 6.0 ≥ 4.83`；BH1750：`window_w/h = 14.0 ≥ 12.39` | PASS（反例：窗口 3.0 → FAIL 暗角） |
| OPT-FOV-02 ToF 抗串扰 | `has_cover_glass = true`，`cover_gap_mm = 1.0`，`tx_rx_optical_divider = true`，`ir_transmissive_cover = true` | PASS（反例：磨砂片/无隔断 → FAIL） |
| OPT-FOV-03 抗杂散光 | `stray_light_shielded = true`（窗口周边遮蔽内部灯环光） | PASS（反例：false → WARN/FAIL） |
| OPT-FOV-04 毫米波雷达天线罩 | MVP 无雷达窗口，`sensor_type != mmwave_radar` → 显式 N/A | N/A（可选扩展位见下） |
| OPT-FOV-05 同轴与防尘 | `window_offset_mm = 0.2`，`window_protection_declared = true` | PASS（反例：偏移 0.8 或无防尘声明 → FAIL/WARN） |
| OPT-LED-01 峰值电流钳位 | `max_brightness_pct = 50`，`software_current_limit_ma = 720`，`24×60×0.5 + 350 = 1.07 A ≤ 1.6 A` | PASS（反例：无软件限流 → FAIL） |
| OPT-LED-02 电平匹配 | `mcu_logic_v = 3.3 < 0.7×5.0`，`level_shifter = "74ahct125"` | PASS（反例：`none` → FAIL） |
| OPT-LED-03 阻尼电阻 + 大电容 | `data_series_resistor_ohm = 330`，`bulk_cap_uf = 470`（24 > 8） | PASS（反例：电阻 0 或电容 100 → FAIL） |
| OPT-LED-04 供电隔离/注入 | `led_on_mcu_3v3_ldo = false`，`power_injection_declared = true`（24 ≤ 30，非强制但已声明） | PASS（反例：`led_on_mcu_3v3_ldo = true` → FAIL） |
| OPT-LED-05 漫射腔热负荷 | `led_continuous_w = 3.6 > 2.0` 且 `enclosure_material = pla`，`thermal_mitigation_declared = true` | PASS（反例：未声明散热 → FAIL） |

**设计触发 14/15 硬 PASS + `OPT-FOV-04` 显式 N/A = 有效覆盖 15/15 = 100%（保底 12/15 = 80%）**。若加入可选 24 GHz 雷达扩展位（`catalog/seeed-cots/mmwave-24ghz-xiao.yaml`，叠加 XIAO、占 D2/D3），需额外声明 `metal_in_radar_fov = false`、`radome_wall_mm ∈ [1.0, 2.5]`（如 1.5）、`radome_clearance_mm ≥ 3.0` 后 `OPT-FOV-04` 转为 PASS；但雷达占 D2(GPIO3, Strapping) 与 §4 引脚红线存在张力，MVP 阶段明确不做，待独立扩展方案再裁决。

## 8. 复刻时间预算与成本（1 天）

- **上午**：领料与 PRD 签核（30 min）→ 底座载板焊接（74AHCT125 + 330 Ω + 470 µF + Grove 插座，40 min）→ 固件烧录与传感器验证（I2C 扫描 0x29/0x23 + 挥手/调光实测，60 min）→ 参数化 CAD 出图 + `optics_gate.py`（70 min）；3D 打印在焊接期间先行开机（漫射柱 + 底座 + 隔墙）。
- **下午**：3D 打印件去支撑/清孔（40 min，含打印等待并行）→ 装配（40 min）→ 光学与热实测（E3 回写 `log/`：颗粒感目视、串扰/暗角、满载 5V 压降、腔内温度，40 min）→ 四条门禁链 + 驾驶舱 + 制造 ZIP（40 min）→ 人类验收（20 min）。
- **BOM 预算**：≈ ¥130–180（E2 估算，以 `bom.csv` 实价为准）；XIAO ESP32S3 ≈ ¥50–60、24 珠灯环 ≈ ¥10–15、VL53L0X Grove ≈ ¥30–40、BH1750(GY-302) ≈ ¥8–15、74AHCT125/阻容/导光柱 ≈ ¥5–10、PLA ≈ 70–90 g（≈ ¥10–15）、USB-C 5V/2A ≈ ¥15–25。
- **整机重量**：≈ 0.12–0.20 kg（E2_calc，PLA ≈ 70–90 g + 电子件/灯环/传感器/连接器 ≈ 30–60 g + 线材五金 ≈ 10–20 g；以 `budget_gate.py` 实测 STL 体积与实物实称为准）。

## 9. 人类签核（Gate 0 & Gate 1）

- [ ] **PRD 签核**：目标、4 态状态机、尺寸/供电与工艺边界已确认。
- [ ] **概念草图签核**：外观形态、分件装配思路与器件选型已确认，批准进入 Stage 2–4 代码化设计与门禁校验。
- [ ] **上机前签核**：`optics-spec.json` 声明值与实测（灯环 pitch、VL53L0X 孔径、I2C 地址）已核对，`optics_gate.py` 0 FAIL，操作者已确认 5V/2A 独立供电与 50% 软件钳位生效。
- **签核日期**：`YYYY-MM-DD`
