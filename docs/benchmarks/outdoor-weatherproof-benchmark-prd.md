# 标杆项目一页纸 PRD｜11-solar-outdoor-weather-node（太阳能户外气象监测节点）

> **领域包**：`outdoor-weatherproof`（户外防雨与耐候壳体）· Wave 3-2 最小闭环标杆
> **复刻门槛**：普通创客空间（FDM 3D 打印机 + 电烙铁 + 万用表 + 卡尺 + 一台可跑 Python 3.9 的电脑），1 天；一次性触发 `outdoor_gate.py` ≥80% 检查项（本设计 **15/15 硬 PASS**，见 §7 覆盖矩阵）。
> **证据诚实**：本 PRD 所有数值为 `E1_wiki_only`（器件规格/官方 Wiki）或 `E2_cad_verified`（解析/CAD 核算）；`E3_physical_verified` 一律留待复刻实测后回写，**严禁预填**。壳温、密封压缩回弹、太阳能充电效率、深睡功耗等来料相关参数在本稿中给出保守设计值并标注待实测复核，不是实测值。

## 1. 产品一句话与使用场景

- **项目名称**：`11-solar-outdoor-weather-node`
- **解决什么问题 / 带来什么体验**：户外环境监测最怕「刚装上两周就进水、暴晒变形、电池三天没电」。本设计用一块 XIAO ESP32C3 低功耗深睡采样 + SHT40 温湿度传感器，把传感器单独放进底部 45° 史蒂文森百叶辐射屏蔽罩（与主控/电池仓隔热隔离），主控、充电板、18650 电池封进 ASA 耐候密封主盒；顶部 6V 2W 太阳能板 + CN3065 充电管理实现「白天补电、夜间深睡」的长期无人值守温湿度上报。同时作为 `outdoor-weatherproof` 领域包的最小闭环标杆与低成本模型盲测考题（Stage 0→5 全门禁）。
- **目标使用者**：创客空间会员 / 工作坊学员（1 天复刻）；后续作为领域包盲测基准项目。

## 2. 核心交互与状态机（4 态）

| 状态 | 触发条件（传感器/按键） | 无线/反馈 | 机械动作 | 约束与要求 |
|---|---|---|---|---|
| **DEEP_SLEEP 超低功耗休眠** | 上电默认 / REPORT 完成后；RTC 定时唤醒（如 10 min） | 无无线；可选状态 LED 熄灭 | 无 | XIAO 深睡 ~44 µA；SHT40 掉电；太阳能经 CN3065 持续给 18650 充电 |
| **MEASURE 传感器采集** | RTC 定时唤醒（timer wakeup） | 无 | 无 | 给 SHT40 上电 → I2C 读温湿度；ADC 采样电池电压 + 太阳能板电压（各 16 次平均） |
| **REPORT_BLE_WIFI 无线广播上报** | MEASURE 完成 | 短暂 BLE 广播 / Wi-Fi 上报一帧数据后立即回睡 | 无 | 上报窗口尽量短（秒级），上报完进 DEEP_SLEEP；禁止长连接常驻 |
| **THERMAL_SOLAR_PROTECT 高低温停充保护** | 充电温度越界（CN3065 NTC：<0 °C 或 >45 °C）或电池过放 | 记录/上报一次保护事件 | 无 | 停充由 CN3065 NTC 硬件优先；MCU 监测电池电压（过放截止 ≥3.0 V）与温度，进入保护态并降载，不依赖软件闭环 |

**迁移规则**：DEEP_SLEEP ↔ MEASURE 由 RTC 定时唤醒驱动；MEASURE → REPORT → DEEP_SLEEP 顺序执行；任意时刻充电温度越界自动进入 THERMAL_SOLAR_PROTECT（硬件停充优先于软件状态）。**保护优先级：充电安全 > 上报 > 采样 > 功耗**，THERMAL_SOLAR_PROTECT 下不得因状态机轮转而强制恢复大电流充电。

## 3. 功能边界（做与不做）

- **本期必做（MVP）**：
  - [ ] XIAO ESP32C3 低功耗深睡 + 定时唤醒（RTC），周期采样 SHT40 温湿度并经 BLE/Wi-Fi 上报
  - [ ] SHT40（Grove 4P 插座）独立置于底部 45° 史蒂文森百叶辐射屏蔽罩内，与主控/电池仓隔热隔离，经底面 PG7 格兰头 + 滴水弯下出线
  - [ ] ASA 浅白/浅灰耐候密封主盒（HDT 95 °C，密度 1.07 g/cm³，严禁 PLA）+ M12 ePTFE 防水透气阀 + 2.0 mm 硅胶 O 型圈（槽深 1.50 / 槽宽 2.60）+ 6×M3 304 不锈钢螺钉
  - [ ] PCB 涂覆丙烯酸三防漆（避开 SHT40 感测窗），防凝露爬电
  - [ ] 顶部 6V 2W 太阳能板（倾角 25°）+ 防反灌肖特基二极管 + CN3065 充电管理（带 NTC 温控）+ 18650 单节电池（外配 DW01 保护）
  - [ ] 节点安装离地 ≥200 mm + 防溅支架
  - [ ] 参数化 3D 结构（主盒上盖/盒体/百叶罩/太阳能支架）+ 一份 `outdoor-spec.json`（驱动 `outdoor_gate.py`）
- **本期明确不做（防范围蔓延）**：
  - [ ] **不做 4G/LoRa 远距外置大天线**：MVP 只用 BLE/Wi-Fi 短距上报，避免大天线开孔与密封复杂度
  - [ ] **不做风速风向机械旋转杯**：只做温湿度，不做运动机械件，避免转动密封与轴承维护
  - [ ] **不做市电供电**：全部能源止于太阳能 + 18650，避免市电引入与 IP 等级冲突
  - [ ] 不做雨量/气压/光照多传感器扩展、不做屏幕、不做 OTA 升级、不做双向长连接

## 4. 物理、供电与制造工艺约束（E2_calc，严禁编造 E3）

- **整体尺寸（E2_calc）**：主盒盒体约 `95 × 75 × 45 mm`（盒壁 2.5 mm；外伸密封法兰总宽 ≥ 5.6 mm 以容纳 2.6 mm O 型圈槽 + 两侧 ≥ 1.5 mm 挡边，法兰厚度/螺栓线处有效壁厚 `flange_wall_mm = 3.2 mm`），腔体 ≈ `250 cm³`；底部百叶罩外径 ≈ `79 mm`（内径 65 + 双壁）、高 ≈ `55 mm`；太阳能板 `130 × 110 mm`。整机（含 25° 支架与 200 mm 防溅柱）约 `150 × 130 × 220 mm`，具体以 CAD 为准。
- **O 型圈压缩密封（ENV-SEAL-01/02，E2_calc）**：`cord_dia_mm = 2.0`、`groove_depth_mm = 1.50`、`groove_width_mm = 2.60`、`seal_material = silicone`。
  - 压缩率 `compression_pct = (2.0 − 1.5) / 2.0 × 100 = 25.0 % ∈ [15.0, 30.0] %` ✓。
  - 沟槽面积 `2.60 × 1.50 = 3.90 mm²`；O 型圈截面积 `π × (2.0/2)² = 3.1416 mm²`；填充率 `fill_pct = 3.1416 / 3.90 × 100 = 80.6 % ∈ [60.0, 85.0] %` ✓（派发提示词写「~77%」，本稿按 2.60 mm 槽宽的精确计算 80.6% 为准；若 Track B 原语按 77% 反推，槽宽应为 ≈2.72 mm，两者均在 [60,85] 内，本设计取 2.60 mm）。
  - 压缩率与填充率的待实测项：硅胶 O 型圈回弹与压缩永久变形随温度/批次离散，最终以装机压力手感与淋水测试回写 E3。
- **法兰锁紧（ENV-SEAL-03，E2_calc）**：6×M3 304 不锈钢螺钉，相邻锁紧螺钉中心距 `bolt_spacing_mm = 42.0 ≤ 45.0 mm` ✓；法兰厚度/螺栓线处壁厚 `flange_wall_mm = 3.2 ≥ 3.0 mm` ✓（注意：密封面总宽须 ≥ 5.6 mm 以留足 2.6 mm 槽宽 + 两侧各 ≥ 1.5 mm 挡边）。
- **格兰头匹配（ENV-SEAL-04，E2_calc）**：PG7 尼龙 IP68 格兰头，夹紧范围 `[3.5, 6.5] mm`，SHT40 圆形护套线 `cable_od_mm = 4.8 ∈ [3.5, 6.5]` ✓；`round_jacket_cable = true`（4 芯圆护套线，严禁扁平排线/散线穿格兰头）；`cable_uv_rated = true`（户外 UV 耐候护套）。
- **透气阀（ENV-SEAL-05，E2_calc）**：`enclosure_volume_cm3 = 250.0 ≥ 100.0` → 必须配 ePTFE 透气阀，`breather_vent_present = true`（M12 ePTFE 防水透气阀，平衡昼夜温差负压、防液态水）。
- **百叶与冷凝排水（ENV-DRIP-01/02，E2_calc）**：45° 史蒂文森百叶，`louver_angle_deg = 45.0 ∈ [35.0, 55.0] °` ✓；相邻叶片垂直投影重叠 `louver_overlap_mm = 2.5 ≥ 2.0 mm` ✓；底部最低点 `drain_hole_present = true`，`drain_hole_dia_mm = 4.0 ∈ [3.0, 6.0] mm` ✓，`insect_mesh_declared = true`（防虫网）。
- **下出线与滴水弯（ENV-DRIP-03，E2_calc）**：`cable_entry_orientation = "bottom"`（严禁顶面进线）；`drip_loop_declared = true`，`drip_loop_drop_mm = 25.0 ≥ 20.0 mm` ✓。
- **离地与太阳能倾角（ENV-DRIP-04，E2_calc）**：安装离地/防溅净空 `ground_clearance_mm = 200.0 ≥ 150.0 mm` ✓；`has_solar_panel = true`，`solar_tilt_deg = 25.0 ≥ 15.0 °` ✓（25° 兼顾排水与采光）。
- **辐射屏蔽与三防（ENV-DRIP-05）**：`sensor_in_radiation_shield = true`（SHT40 置于百叶罩内，与主控/电池仓隔热隔离，距热源 ≥15 mm 的独立通气腔）；`conformal_coating_or_potting = true`（PCB 丙烯酸三防漆，避开 SHT40 感测窗）。
- **材料耐候（ENV-MAT-01/02，E2_calc）**：`enclosure_material = asa`（浅白/浅灰，HDT 95 °C、密度 1.07 g/cm³，严禁 PLA）；暴晒估算最高壳温取保守值 `solar_exposed_max_c = 70.0 °C ≤ 95.0 − 15.0 = 80.0 °C` ✓（浅色本体即防暴晒吸热措施，故 `dark_color_solar_heating_mitigated` 按「已用浅色规避」处理；若最终取深色，须显式声明遮阳/温升缓解）。
- **紧固与防电偶腐蚀（ENV-MAT-03）**：`fastener_material = ss304` ✓；`galvanic_isolation_declared = true`（M3 304 螺钉旋入 ASA 塑料法兰耳，18650 端子与太阳能板接线采用尼龙垫片/热缩隔离，异种金属不直接导通）。
- **能源与充放电保护（ENV-MAT-05，E2_calc）**：`has_solar_panel = true` 且 `has_battery = true` → `reverse_current_blocking = true`（肖特基二极管防夜间反灌）+ `temp_charge_protection_declared = true`（CN3065 NTC 温控，0–45 °C 区间充电，越界停充）；18650 单节外配 DW01 类保护（过放 ≥3.0 V 截止、过流保护），充电输入 4.4–6 V、太阳能板 6 V/2 W。
- **XIAO ESP32C3 引脚映射表（E1_datasheet，官方 Seeed Wiki Pin Map；避开 Strapping `D0/D8/D9` 与 UART0 `D6/D7`）**：

| XIAO 引脚 | GPIO | 本设计用途 | 备注 |
|---|---|---|---|
| D0 | GPIO2 | **禁用/保留** | ESP32-C3 Strapping（Boot），严禁接外设 |
| D1 | GPIO3 | **太阳能板电压 ADC**（1MΩ+330kΩ，比 ≈0.248） | ADC1_CH3，非 Strapping/非 UART0 |
| D2 | GPIO4 | **18650 电池电压 ADC**（分压 1/2） | ADC1_CH4，非 Strapping/非 UART0 |
| D3 | GPIO5 | **禁用/保留** | ADC2_CH0，仓库标注噪声脚 `A3(GPIO5)`，避免模拟采样 |
| D4 | GPIO6 | **I2C SDA → SHT40**（4.7k 上拉，就近主控） | 默认 I2C SDA |
| D5 | GPIO7 | **I2C SCL → SHT40** | 默认 I2C SCL |
| D6 | GPIO21 | **禁用/保留** | UART0 TX，下载调试口 |
| D7 | GPIO20 | **禁用/保留** | UART0 RX，下载调试口 |
| D8 | GPIO8 | **禁用/保留** | ESP32-C3 Strapping（Boot），SPI SCK |
| D9 | GPIO9 | **禁用/保留** | ESP32-C3 Strapping（Boot），SPI MISO |
| D10 | GPIO10 | 保留（调试用状态 LED，量产禁用以省电） | SPI MOSI，非 Strapping |

  - 固件调试统一走 USB-CDC（D6/D7 UART0 保持空闲）；电池电压采样用 `analogReadMilliVolts()`（内部校准）读 2×200 kΩ 分压点（官方 Wiki 社区方案搬到非 Strapping 的 D2，规避 D0），16 次平均；太阳能板电压按 `rules.md` 附表 C 统一采用 `1MΩ + 330kΩ` 分压（比 ≈0.248，常耗 ~4.5 µA）进 D1；深睡唤醒用 RTC timer（XIAO ESP32C3 支持 D0–D3 GPIO 唤醒与 timer 唤醒，本设计用 timer）。

**种子坑 → 本标杆对策**（详见 `knowledge/domains/outdoor-weatherproof/seed-pitfalls.yaml`）：

| 种子坑 | 对策 |
|---|---|
| ENV-PIT-001 普通 PLA 户外壳暴晒变形开裂 | ASA 浅色壳（HDT 95 °C），`solar_exposed_max_c ≤ 80 °C` |
| ENV-PIT-002 O 型圈沟槽过窄过浅撑裂壳体 | 槽深 1.50 / 槽宽 2.60，压缩率 25%、填充率 80.6% |
| ENV-PIT-003 全密闭盒不装透气阀负压吸潮凝露 | M12 ePTFE 透气阀（腔体 250 cm³ ≥100 强制） |
| ENV-PIT-004 传感器线顶面穿孔无滴水弯倒灌 | 底面 PG7 格兰头下出线 + ≥25 mm 滴水弯 |
| ENV-PIT-005 百叶倾角过平无重叠斜雨打湿传感器 | 45° 百叶 + 投影重叠 ≥2.5 mm |
| ENV-PIT-006 镀锌铁螺钉锈死/室内杜邦线粉化短路 | M3 304 不锈钢 + UV 耐候圆护套线，禁杜邦线 |

## 5. 初步硬件选型（catalog 卡以总控合并后 `catalog/outdoor-weatherproof/` 为准）

| 子系统 | 拟选型号 / SKU | catalog 核验 | 备注（电压/电流/接口） |
|---|---|---|---|
| 主控 MCU | Seeed XIAO ESP32C3（113991054） | `catalog/seeed-cots/xiao-esp32c3.yaml`（E2） | 3.3V Logic，深睡 ~44 µA，I2C D4/D5 |
| 温湿度传感器 | Grove SHT40（101021032） | `catalog/desktop-iot/sensor-sht40-breakout.yaml`（E1） | I2C 0x44，350–500 µA，感测窗需外露避三防漆 |
| 太阳能板 | 6V 2W PET 层压板 130×110 mm | Track A `solar-panel-6v-2w-pet-130x110.yaml`（E1） | 配防反灌肖特基二极管，倾角 25° |
| 充电管理 | CN3065 / DFR0559 太阳能单节锂电充电板 | Track A `charger-cn3065-solar-lipo.yaml`（E1） | 4.4–6V 输入，带 NTC 温控口 |
| 电池 | 18650 平头锂电（NCR18650B 基准） | `catalog/power-battery/cell-18650-flat-top.yaml`（E1） | 3.6V 标称，外配 DW01 保护，≥500 循环 |
| 格兰头 | PG7 尼龙 IP68 电缆格兰头 | Track A `gland-pg7-nylon-ip68.yaml`（E1） | 夹紧 Ø3.5–6.5 mm，安装孔 Ø12.5 mm |
| 透气阀 | M12 ePTFE 防水透气压力平衡阀 | Track A `vent-eptfe-m12-breather.yaml`（E1） | IP68 防液态水，平衡昼夜压差 |
| O 型圈 | 2.0 mm 线径耐候硅胶 O 型圈 | Track A `seal-oring-silicone-2mm-cord.yaml`（E1） | 推荐槽深 1.50 / 槽宽 2.60 |
| 三防漆 | PCB 丙烯酸三防漆 | Track A `coating-pcb-acrylic-conformal.yaml`（E1） | 防凝露爬电，避开 SHT40 感测窗 |
| 五金 | 304 不锈钢 M3 内六角 + 热熔螺母 + 尼龙平垫 | Track A `fastener-ss304-m3-gasket-kit.yaml`（E1） | 防电偶腐蚀，跨距 ≤42 mm |
| 壳体耗材 | ASA 抗 UV 耐候耗材 | Track A `material-asa-uv-filament.yaml`（E1） | HDT ~95 °C，密度 1.07 g/cm³ |
| 线材 | 4 芯圆形护套线（Ø4.8 mm，UV 耐候） | 通用件（待建卡或并入格兰头卡） | 3.3V/GND/SDA/SCL，禁杜邦线 |

## 6. Stage 1｜概念草图与结构分解（盲测时必出图，此处为文字基准）

- **自顶向下的分件（太阳能板 → 主盒 → 百叶罩）**：太阳能板（130×110，25° 支架，前低后高排雨）— ASA 主盒上盖（顶部走太阳能板线，内部走充电板/XIAO/电池仓）— 2.0 mm 硅胶 O 型圈（矩形密封槽）— ASA 主盒盒体（腔体 ~250 cm³，6 处 M3 法兰耳 + M12 ePTFE 透气阀侧装 + 底面 PG7 格兰头）— 4 芯圆形护套线（下出线 + ≥25 mm 滴水弯）— ASA 45° 史蒂文森百叶罩（SHT40 独立隔热通气腔，底部 Ø4 mm 排水孔 + 防虫网）。
- **侧视布局（文字基准）**：

```
           ☀ 6V 2W 太阳能板（130×110，倾角 25°，前低后高）
        ┌───────────────────────────────┐
        │  ASA 主盒上盖（含太阳能板走线口）  │  ← 密封法兰 + 6×M3 304
        │  ── 2.0mm 硅胶 O 型圈（槽1.50/2.60）│
        │  ┌─ CN3065 ─ 18650 ─ XIAO ─┐   │  ← 主盒腔体 ≈250 cm³
        │  │  丙烯酸三防漆 PCB         │   │  ← 侧装 M12 ePTFE 透气阀
        │  └────────────┴─────────────┘   │
        │        PG7 格兰头（底面下出线）   │  ← Ø4.8 圆护套线
        └───────────────────────────────┘
                 │  4 芯线（3.3V/GND/SDA/SCL）
                 │  滴水弯 ≥25 mm（垂度向下）
                 ▼
        ┌───────────────────────────────┐
        │  ASA 45° 史蒂文森百叶罩          │  ← 叶片投影重叠 ≥2.5 mm
        │    SHT40（隔热通气腔，距热源≥15mm）│
        │    底部 Ø4 mm 排水孔 + 防虫网     │
        └───────────────────────────────┘
        ── 离地防溅柱 ≥200 mm ─────────── 地面
```

- **分件与连接**：主盒上盖/盒体用 6×M3 304 螺钉 + 2.0 mm 硅胶 O 型圈法兰密封（免胶水可拆换电池）；M12 ePTFE 透气阀装在盒体侧壁高处（非最低点，避免积水面）；PG7 格兰头装在盒体底面（最低进线位），SHT40 4 芯圆护套线经格兰头下出、留 ≥25 mm 滴水弯后进入底部百叶罩；太阳能板线从顶盖经格兰头/密封胶进入主盒，板端自带肖特基二极管防反灌；百叶罩与主盒通过线缆 + 支撑耳连接（隔热空气间隙，避免主盒热量传导进 SHT40 腔）。
- **电源树与信号框图**：太阳能板 6V/2W → 肖特基二极管（防反灌）→ CN3065（NTC 温控充电，输入 4.4–6V）→ 18650（外配 DW01 保护）→ 主盒 3.7V 母线 → XIAO BAT 3.7V 输入 → 3V3 LDO → SHT40 与 I2C 上拉。信号：D4(GPIO6)=SDA、D5(GPIO7)=SCL → SHT40；D1(GPIO3)=太阳能板电压分压（1MΩ+330kΩ，比 ≈0.248）；D2(GPIO4)=电池电压分压（2×200kΩ）；D6/D7 UART0 与 D0/D8/D9 Strapping 留空；GND 星形汇接，太阳能板负极、电池负极、XIAO GND 单点共地。

## 7. Stage 4｜门禁验收命令链（硬门禁，全 PASS 才可 Stage 5）

前置：按 `projects/11-solar-outdoor-weather-node/` 建仓（`design/outdoor-spec.json`、`design/exports/*.stl`、`design/genome.json`、`bom.csv`、`guide/index.html`、`log/`）。`outdoor-spec.json` 含 `seals / enclosure / weather_shield / solar_power` 四段（字段契约见 Track B 交付物 1）。

```bash
# 1) 户外防雨耐候领域门禁（本包核心；≥80% 检查项须被真实触发，failure_count == 0）
python3 tools/fab_gates/outdoor_gate.py projects/11-solar-outdoor-weather-node/design/outdoor-spec.json \
  --out projects/11-solar-outdoor-weather-node/log/outdoor_report.json

# 2) 3D 打印件 DFM：水密/严格 2-流形/法线朝外/悬垂 + 2×2 四视图
python3 tools/fab_gates/dfm_gate.py projects/11-solar-outdoor-weather-node/design/exports \
  --render projects/11-solar-outdoor-weather-node/design/exports/qa_views.png

# 3) 预算与 BOM 一致性（STL 体积 vs genome.json、bom.csv 行数学、catalog 卡存在性；ASA 密度 1.07）
python3 tools/fab_gates/budget_gate.py projects/11-solar-outdoor-weather-node \
  --density 1.07 --catalog-dir catalog

# 4) 驾驶舱链接 + 6 目录制造 ZIP 解压实测（0 断链）
python3 tools/fab_gates/package_gate.py projects/11-solar-outdoor-weather-node/guide/index.html
python3 tools/fab_gates/package_gate.py projects/11-solar-outdoor-weather-node/delivery.zip
```

**验收判据**：四条链退出码全 0；`outdoor_report.json` 中 `failure_count == 0` 且无静默 PASS（缺字段必须 FAIL/WARN）；下表覆盖 ≥12/15（80%）。合并入库后另跑 `python3 scripts/validate_repo.py` 须 0 errors / 0 warnings。

**门禁覆盖矩阵（15 条公共契约 → 触发方式）**：

| 规则 ID（语义为推定） | 标杆触发点（`outdoor-spec.json` 声明值） | 预期 |
|---|---|---|
| ENV-SEAL-01 压缩率红线 | `cord_dia=2.0`、`groove_depth=1.5` → `compression=25.0% ∈[15,30]` | PASS（反例：`groove_depth=2.0` → 0% <10 漏水 FAIL） |
| ENV-SEAL-02 沟槽填充率红线 | `groove_width=2.6`、`depth=1.5` → `fill=π·1²/(2.6×1.5)=80.6% ∈[60,85]` | PASS（反例：`groove_width=0.8` → fill>90 撑裂 FAIL） |
| ENV-SEAL-03 螺钉跨距+法兰壁厚 | `bolt_spacing=42 ≤45`，`flange_wall=3.2 ≥3.0` | PASS（反例：`spacing=70` 或 `flange_wall=2.0` FAIL） |
| ENV-SEAL-04 格兰头夹紧匹配 | `cable_gland_present=true`，`cable_od=4.8 ∈[3.5,6.5]`，`round_jacket_cable=true` | PASS（反例：`cable_od=8.0` 超范围 或 扁平排线 FAIL） |
| ENV-SEAL-05 ePTFE 压差平衡 | `enclosure_volume=250 ≥100` → `breather_vent_present=true` | PASS（反例：`breather_vent_present=false` 负压吸潮 FAIL） |
| ENV-DRIP-01 百叶倾角+重叠 | `louver_angle=45 ∈[35,55]`，`louver_overlap=2.5 ≥2.0` | PASS（反例：`angle=20` 或 `overlap=0` FAIL） |
| ENV-DRIP-02 冷凝排水孔+防虫网 | `drain_hole_present=true`，`drain_hole_dia=4.0 ∈[3,6]`，`insect_mesh=true` | PASS（反例：`dia=1.5` 表面张力堵水 FAIL） |
| ENV-DRIP-03 下出线+滴水弯 | `cable_entry_orientation=bottom`，`drip_loop_declared=true`，`drop=25 ≥20` | PASS（反例：`orientation=top` FAIL） |
| ENV-DRIP-04 离地防溅+太阳能倾角 | `ground_clearance=200 ≥150`，`has_solar=true` → `solar_tilt=25 ≥15` | PASS（反例：`clearance=40` 或 `tilt=8` FAIL） |
| ENV-DRIP-05 辐射屏蔽+三防 | `sensor_in_radiation_shield=true`，`conformal_coating_or_potting=true` | PASS（反例：无百叶罩直晒 或 无三防 FAIL） |
| ENV-MAT-01 耐候材料（禁 PLA） | `enclosure_material=asa`（非 pla） | PASS（反例：`enclosure_material=pla` FAIL） |
| ENV-MAT-02 暴晒 HDT 裕量+浅色 | `T_hdt=95`，`solar_exposed_max_c=70 ≤80`（95−15），浅色 | PASS（反例：深色且 `85°C` 或 PLA FAIL） |
| ENV-MAT-03 不锈钢紧固件+防电偶 | `fastener_material=ss304`，`galvanic_isolation_declared=true` | PASS（反例：`carbon_steel` FAIL） |
| ENV-MAT-04 线缆 UV 耐候+密封圈材质 | `cable_uv_rated=true`，`seal_material=silicone` | PASS（反例：`seal_material=natural_rubber` FAIL） |
| ENV-MAT-05 太阳能防反灌+高低温保护 | `has_solar=true`、`has_battery=true` → `reverse_current_blocking=true`、`temp_charge_protection_declared=true` | PASS（反例：无反灌二极管 或 无温保 FAIL） |

**设计触发 15/15 硬 PASS = 有效覆盖 15/15 = 100%（保底 12/15 = 80%）**。本设计**无 N/A**——所有 15 条规则均被真实触发；若某 COTS 卡/材料卡未入库导致 `budget_gate.py` 卡存在性告警，以总控合并 Track A 的 `catalog/outdoor-weatherproof/*.yaml` 为准。

## 8. 复刻时间预算与成本（1 天）

- **上午**：领料与 PRD 签核（30 min）→ 主盒载板焊接（CN3065 + DW01 保护 + 肖特基二极管 + 分压电阻 + XIAO 排母，40 min）→ 固件烧录与验证（深睡唤醒、SHT40 I2C 读数、双路 ADC 电压、CN3065 充停，60 min）→ 参数化 CAD 出图 + `outdoor_gate.py`（70 min）；3D 打印在焊接期间先行开机（主盒上盖/盒体 + 百叶罩 + 太阳能支架）。
- **下午**：3D 打印件去支撑/清孔 + 硅胶 O 型圈试装（40 min，含打印等待并行）→ 装配（40 min）→ 淋水/密封/暴晒与功耗实测（E3 回写 `log/`：静态淋水无渗漏、O 型圈压缩手感、太阳能充电电流、深睡功耗、百叶罩防斜雨，40 min）→ 四条门禁链 + 驾驶舱 + 制造 ZIP（40 min）→ 人类验收（20 min）。
- **BOM 预算**：≈ ¥120–200（E2 估算，以 `bom.csv` 实价为准）；XIAO ESP32C3 ≈ ¥35–50、Grove SHT40 ≈ ¥15–25、6V 2W 太阳能板 ≈ ¥10–20、CN3065/DFR0559 ≈ ¥10–20、18650+电池盒 ≈ ¥15–25、M12 ePTFE 透气阀 ≈ ¥5–10、PG7 格兰头 ≈ ¥2–5、2mm 硅胶 O 型圈 ≈ ¥1–3、M3 304 五金 ≈ ¥5–10、ASA 耗材 60–100 g ≈ ¥10–20、4 芯圆护套线 + 三防漆 ≈ ¥5–10。
- **整机重量**：≈ 0.20–0.33 kg（E2_calc，ASA 实心坯件基线约 150–190 g、轻量化空心支架目标 80–120 g + 18650 ≈ 47.5 g + 太阳能板/电子件/线材五金 ≈ 60–100 g；以 `budget_gate.py` 实测 STL 体积与实物实称为准）。

## 9. 人类签核（Gate 0 & Gate 1）

- [ ] **PRD 签核**：目标、4 态状态机、尺寸/供电与工艺边界已确认。
- [ ] **概念草图签核**：外观形态、分件装配思路与器件选型已确认，批准进入 Stage 2–4 代码化设计与门禁校验。
- [ ] **上机前签核**：`outdoor-spec.json` 声明值与实测（O 型圈压缩率/填充率、淋水无渗漏、太阳能充电电流、深睡功耗、百叶防斜雨）已核对，`outdoor_gate.py` 0 FAIL，操作者已确认 18650 外配保护板与 CN3065 NTC 温控生效。
- **签核日期**：`YYYY-MM-DD`
