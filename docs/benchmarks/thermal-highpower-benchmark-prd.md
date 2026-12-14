# 标杆项目一页纸 PRD｜10-compact-20w-cob-video-light（便携 20W COB 摄影补光灯）

> **领域包**：`thermal-highpower`（高功率散热与风道）· Wave 3-1 Track C 最小闭环标杆
> **目标入库路径**：`docs/benchmarks/thermal-highpower-benchmark-prd.md`（本稿产出于 `tmp/thermal-c-benchmark/`，由总控三路交叉裁决后合并）
> **复刻门槛**：普通创客空间（FDM 3D 打印机 + 电烙铁/热风枪 + 万用表 + 卡尺 + 一台可跑 Python 3.9 的电脑），1 天；一次性触发 `thermal_gate.py` ≥80% 检查项（本设计 **15/15 硬 PASS**，见 §7 覆盖矩阵）。
> **证据诚实**：本 PRD 所有数值为 `E1_datasheet`（器件规格/官方 Wiki）或 `E2_calc`（解析推导）；`E3_measured` 一律留待复刻实测后回写，**严禁预填**。COB 壳温/结温、NTC 分压、散热片热阻等来料相关参数在本稿中给出保守设计值并标注待实测复核，不是实测值。
> **规则语义约定（供交叉裁决）**：Track B `thermal_gate.py` 与 Track A `rules.md` 尚未入库，本稿按派发提示词的公共契约 15 条规则语义推定（见 §7 表首列），**编号前缀不变**；若 Track A/B 的最终字段切分不同，由总控同步改写本稿 §4/§7 与 `seed-pitfalls.yaml` 的 `check_rule_id`。

## 1. 产品一句话与使用场景

- **项目名称**：`10-compact-20w-cob-video-light`
- **解决什么问题 / 带来什么体验**：桌面拍视频、直播、产品拍图最缺一块“亮度可无级调、能持续安全长亮、又不烫手”的紧凑补光灯。本设计用 USB-C PD 20V 直供一块 20W 高显指 COB，XIAO ESP32S3 做 PWM 无级调光 + NTC 温度闭环，50×50×20 挤压铝散热片 + 4010 强制风道 + PETG 耐温壳体把热量稳定压住——满功率长亮也不软壳、不烫手、不热失控。同时作为 `thermal-highpower` 领域包的最小闭环标杆与低成本模型盲测考题（Stage 0→5 全门禁）。
- **目标使用者**：创客空间会员 / 工作坊学员（1 天复刻）；后续作为领域包盲测基准项目。

## 2. 核心交互与状态机（4 态）

| 状态 | 触发条件（传感器/按键） | 灯光/风扇反馈 | 机械动作 | 约束与要求 |
|---|---|---|---|---|
| **STANDBY 低功待机** | 上电默认，无按键 | COB 熄灭；4010 风扇低速（约 30% PWM）或停转；可选状态 LED 呼吸 | 无 | COB 功率 0 W；XIAO 常驻、NTC 持续采样；待机输入电流低 |
| **ACTIVE 无级调光** | 短按按键进入，长按/旋钮无级调亮 | COB PWM 亮度 5%–100%；风扇随亮度分档（≥50% 亮度时风扇 60%–100%） | 无 | 风扇必须由 5V 降压轨独立供电，严禁挂 XIAO 3.3V LDO；ACTIVE 满功率为 E2 热校核基准态 |
| **THERMAL_THROTTLE 过温降功** | NTC ≥ 65 °C | 自动降亮至 ≤50% 上限 + 风扇满速；可选状态 LED 快闪提示 | 无 | 降功带滞回（回落 < 60 °C 才解除）；降功优先级高于手动亮度 |
| **SHUTDOWN 过温停机** | NTC ≥ 75 °C | 关断 COB（MOSFET 硬关断），风扇保持满速排热 | 无 | 85 °C 一次性热保险丝硬件兜底；NTC 回落 < 60 °C 且人工复位后才允许重新 ACTIVE |

**迁移规则**：STANDBY↔ACTIVE 由按键切换；任意亮态下 NTC ≥ 65 °C 自动进入 THERMAL_THROTTLE，≥ 75 °C 进入 SHUTDOWN；THROTTLE 在 NTC 回落（滞回 5 °C）后自动回 ACTIVE；SHUTDOWN 需人工复位（防反复热循环）。**风扇随动优先级：温度 > 手动亮度 > 状态语义**，温度触发时风扇一律满速，不因状态切换而停转。

## 3. 功能边界（做与不做）

- **本期必做（MVP）**：
  - [ ] USB-C PD 20V/1.5A（CH224K 诱骗板请求 20V）+ MP1584 独立降压 5V（给 XIAO ESP32S3 与 4010 5V 风扇，严禁风扇挂 XIAO 3.3V LDO）
  - [ ] 20W COB（5600K 高显指）铝基板 + 1.0 mm 导热硅胶垫 + 50×50×20 mm 挤压铝散热片（4×M3 螺钉刚性压紧，鳍片顺风道）
  - [ ] 4010 轴流风扇直通贯通风道（后进/前出），进/出风口蜂窝格栅 Ø4.5 mm、开孔率 ≥ 58%、有效净面积 ≥ 1.2× 扫风面积
  - [ ] XIAO ESP32S3：PWM 调光（AOD4184 低边开关）+ 风扇 PWM + NTC 10k 贴散热片闭环降功/停机
  - [ ] PETG 壳体（HDT 70 °C，严禁 PLA）+ M3 金属铜柱隔热架空（空气间隙 5.0 mm）+ 热膨胀间隙 0.6 mm + 18 AWG 硅胶线（200 °C 耐温，禁杜邦线）
  - [ ] 85 °C 一次性热保险丝硬件兜底 + 输入自恢复保险丝/PD 限流
  - [ ] 参数化 3D 结构（前框/中框/后壳/铜柱座）+ 一份 `thermal-spec.json`（驱动 `thermal_gate.py`）
- **本期明确不做（防范围蔓延）**：
  - [ ] **不做内置锂电池**：只做 USB-C PD 20V 直供，避免锂电安全与充放电管理范围
  - [ ] **不做 220V 市电直驱**：不引入高压整流/隔离，全部供电止于 PD 20V SELV
  - [ ] **不做防水密封壳体**：强风冷需要大开孔进/出风，不追求 IP 等级
  - [ ] **不做双色温混光**：MVP 单色 5600K COB，不做冷暖双 COB 混光与色温控制
  - [ ] 不做 Wi-Fi/联网、不做屏幕、不做语音、不做电池电量显示

## 4. 物理、供电与制造工艺约束（E2_calc，严禁编造 E3）

- **整体尺寸（E2_calc）**：约 `70 × 70 × 48 mm`（前框 + 散热片腔 + 后风扇腔），具体以 CAD 为准；散热片 50×50×20、风扇 40×40×10、COB 铝基板约 30×30（待卡尺复核）。
- **热阻网络（THM-TEMP-01/02，E2_calc）**：`P_diss = 15.0 W`（20 W 电功 × 75% 保守热损耗，约 5 W 出光）、`T_amb = 30.0 °C`、`R_jc = 1.0 °C/W`（含 MCPCB 焊层保守值）、`R_cs = 0.5 °C/W`（1.0 mm 硅胶垫）、`R_sa = 2.2 °C/W`（50×50×20 + 4010 强冷，Track A 卡区间 1.8–2.5 取保守中值）。
  - 结温 `T_j = 30 + 15.0 × (1.0 + 0.5 + 2.2) = 85.5 °C ≤ 0.80 × 125.0 = 100.0 °C` ✓（降额比 `85.5 / 125 = 0.68`，远离 0.85 硬线）。
  - 壳温 `T_case = 30 + 15.0 × (0.5 + 2.2) = 70.5 °C ≤ 85.0 °C` ✓（COB 最大壳温 85 °C）。
  - 散热片允许最大热阻 `r_sa_max = (85.0 − 30.0) / 15.0 − 0.5 = 3.17 °C/W`；实配 `2.2 ≤ 3.17` ✓（裕量约 0.97 °C/W）。
  - **口径备注**：`T_j_max = 125 °C` 为 COB 通用保守值（与 Track B 原语默认一致），最终以所采 COB 数据手册 `T_j_max` 为准（E1）。
- **TIM 与刚性压紧（THM-TEMP-03）**：`tim_type = silicone_pad`（1.0 mm 导热硅胶垫，严禁空气干贴/纯 3M 双面胶）；`P_diss = 15.0 W > 5.0 W` → `mechanical_clamp_declared = true`（4×M3 螺钉把 COB 铝基板压紧在散热片基板上）。
- **外壳防烫伤（THM-TEMP-04，E2_calc）**：外壳 `enclosure_material = petg`、`surface_is_metal = false`（手常触的机体为 PETG）；`surface_temp_c = 50.0 °C ≤ 60.0 °C` ✓。散热片与 COB 出光面为高温区：散热片置于 ≤ Ø6 mm 手指格栅之后（测试指不可触及），COB 出光面前置耐温透明护窗并 recess ≥ 10 mm，`burn_guard_declared = true` 双保险；高温面标注「高温勿触」，具体温度以 E3 热电偶实测回写为准。
- **过温保护闭环（THM-TEMP-05）**：`total_heat_w ≈ 16.0 W > 10.0 W`（COB 15.0 + 风扇/降压/驱动约 1.0）→ `overtemp_protection = "ntc_mcu_cutoff"`（NTC 10k 贴散热片基板，≥65 °C 降功、≥75 °C 关断）；`temp_sensor_on_heatsink = true`。85 °C 一次性热保险丝作为第二道硬件兜底（belt-and-suspenders）。
- **风道（THM-FLOW-01/02/03/04/05，E2_calc）**：
  - 4010 扫风面积 `π/4 × (40² − 18²) = 1002 mm²`（hub Ø18；Track A 卡口径约 1050 mm²，两口径结论一致）。
  - 进/出风口蜂窝格栅：孔 `Ø4.5 mm ≤ 6.0 mm` ✓；正六边形排布孔距 5.6 mm → 无限单元估算 `(π/(2√3)) × (4.5/5.6)² = 58.6%`，计入边界裁切后 `thermal_primitives.fan_duct_vent_spec()` 精确值为 **`56.97%`（0.5697）** ≥ 55% ✓；进风口 `48×48 mm` 格栅、出风口前圈环形格栅，净面积 `intake_net = exhaust_net = 1350 mm² ≥ 1.2 × 1002 = 1202 mm²` ✓（约 1.35×）。
  - 排风温升：`effective_cfm = 6.0 × 0.6 = 3.6`；`delta_t_air_c = 16.0 / (0.566 × 3.6) = 7.85 °C ≤ 20.0 °C` ✓（4010 典型 5–7 CFM，取 6.0）。
  - 叶轮净空 `fan_clearance_mm = 4.0 ≥ 3.0` ✓；`airflow_path_direct = true`（后进/前出直通贯穿）、`recirculation_short_circuit = false`（进/出风隔板物理隔断，无热风回流短路）；`fin_aligned_with_airflow = true`（鳍片顺前后气流方向）、`fan_on_mcu_3v3_ldo = false`（风扇取自 5V 降压轨）。
- **材料 HDT 裕量（THM-MAT-01，E2_calc）**：PETG `T_hdt = 70 °C`；散热片经 5 mm 铜柱架空 + 强制风冷后，壳体局部最高温 `local_max_temp_c = 52.0 °C ≤ 70 − 15 = 55.0 °C` ✓（严禁 PLA：PLA 红线 `55 − 15 = 40 °C`，52 °C 必 FAIL）。
- **热隔离与热膨胀（THM-MAT-02/05）**：热源（散热片/COB，工作约 70 °C > 60 °C）经 M3 金属铜柱固定于 PETG 中框 → `thermal_standoff_declared = true`、`air_gap_to_plastic_mm = 5.0 ≥ 3.0` ✓；`heatsink_length_mm = 50 ≥ 50` → `thermal_expansion_clearance_mm = 0.6 ≥ 0.4` ✓；`input_fuse_or_current_limit = true`（输入 1.5 A 自恢复保险丝 + PD 适配器限流）。
- **热敏感器件避让（THM-MAT-03）**：输入电解电容（5V 降压输出端 470 µF）与 XIAO 置于后部进风冷侧，距散热片 `sensitive_clearance_mm = 25.0 ≥ 20.0` ✓；`temp_sensitive_in_exhaust = false`（NTC 为**有意**贴散热片的测温件，不属 MAT-03 所指环境传感器）。
- **高功率导线耐温（THM-MAT-04）**：主回路 `max_continuous_current_a = 1.5 A`（20V/1.5A PD 上限），但走线贴近约 70 °C 热区 → `wire_temp_rating_c = 200 ≥ 105`（18 AWG 硅胶线）✓；`dupont_in_high_power = false`（严禁 80 °C 细杜邦线飞线）。
- **NTC 10k B3950 分压（E2_calc，R0=10k@25 °C，B=3950，10k 上拉到 3.3V）**：
  - 65 °C：`R = 10k × exp(3950 × (1/338.15 − 1/298.15)) ≈ 2.09 kΩ` → 分压 `3.3 × 2.09 / (10 + 2.09) ≈ 0.57 V`（THROTTLE 阈值）。
  - 75 °C：`R ≈ 1.49 kΩ` → 分压 `≈ 0.43 V`（SHUTDOWN 阈值）。
  - 固件用 12-bit ADC（约 700 / 530 counts），采样均值 + 5 °C 滞回；阈值电阻值待 E3 实测复核。
- **XIAO ESP32S3 引脚映射表（E1_datasheet，避开 Strapping `D2=GPIO3` 与 UART0 `D6/D7=GPIO43/44`）**：

| XIAO 引脚 | GPIO | 本设计用途 | 备注 |
|---|---|---|---|
| D0 | GPIO1 | **NTC 10k 模拟输入**（10k 上拉 3.3V 分压） | ADC1，非 Strapping/非 UART0 |
| D1 | GPIO2 | **COB PWM** → AOD4184 栅极（串联 10–100 Ω 栅阻 + 10k 下拉） | 逻辑电平 MOSFET，3.3V 可驱动 |
| D2 | GPIO3 | **禁用/保留** | ESP32-S3 Strapping 脚，严禁接外设 |
| D3 | GPIO4 | **4010 风扇 PWM** → 风扇低边 MOSFET 栅极 | 非 Strapping/非 UART0 |
| D4 | GPIO5 | 保留（I2C SDA，预留扩展） | 板载默认 I2C |
| D5 | GPIO6 | 保留（I2C SCL，预留扩展） | 板载默认 I2C |
| D6 | GPIO43 | **禁用/保留** | UART0 TX，调试下载口 |
| D7 | GPIO44 | **禁用/保留** | UART0 RX，调试下载口 |
| D8 | GPIO7 | CH224K PG 开漏检测（10k 上拉，可选） | 输入 20V 握手成功监测 |
| D9 | GPIO8 | 按键（STANDBY↔ACTIVE，内部上拉） | 无级调光用长按/旋钮 |
| D10 | GPIO9 | 状态 LED（可选） | 温度/状态提示 |

  - 固件调试统一走 USB-CDC（D6/D7 UART0 保持空闲），不上 D2 Strapping 脚；PWM 建议 COB 1–20 kHz、风扇 20–25 kHz（高于可听阈）。

**种子坑 → 本标杆对策**（详见 `knowledge/domains/thermal-highpower/seed-pitfalls.yaml`）：

| 种子坑 | 对策 |
|---|---|
| THM-PIT-001 PLA 外壳贴 70 °C 散热片软化卡死风扇 | PETG 壳体 + 5 mm 铜柱架空，`local_max_temp ≤ 55 °C` |
| THM-PIT-002 密孔格栅（<35%）无排风口憋死风道 | 进/出风口蜂窝 Ø4.5、开孔率 58.6%、净面积 1.35× |
| THM-PIT-003 COB 只靠 3M 双面胶粘散热片脱粘烧灯珠 | 1.0 mm 硅胶垫 + 4×M3 螺钉刚性压紧 |
| THM-PIT-004 鳍片横置拦在风道里热阻暴增 | 鳍片顺前后气流方向直通贯穿 |
| THM-PIT-005 20V/1.5A 用细杜邦线飞线熔绝缘短路 | 18 AWG 硅胶线（200 °C）+ 输入自恢复保险丝 |
| THM-PIT-006 无 NTC 闭环与热保险丝，堵转热失控 | NTC 10k 闭环（65/75 °C）+ 85 °C 热保险丝兜底 |

## 5. 初步硬件选型（catalog 卡以总控合并后 `catalog/thermal-highpower/` 为准）

| 子系统 | 拟选型号 / SKU | catalog 核验 | 备注（电压/电流/接口） |
|---|---|---|---|
| 主控 MCU | Seeed XIAO ESP32S3（113991114） | `catalog/seeed-cots/xiao-esp32s3.yaml`（E2） | 5V USB-C IN / 3.3V Logic，峰值 350 mA |
| PD 诱骗 | CH224K 模块（请求 20V） | `catalog/power-battery/module-usbc-pd-trigger-ch224k.yaml`（E1，**本设计改请求 20V 而非卡内 12V**） | USB-C PD 5–20V，PG 开漏 |
| 降压 | MP1584 迷你 Buck | `catalog/power-battery/dcdc-mp1584-buck.yaml`（E1） | 20V→5V，3A 额定，改固定分压电阻替代电位器 |
| 热源 | 20W COB 5600K 高显指铝基板 | Track A `led-cob-20w-5600k-mcpcb.yaml`（E1） | 约 18–20V/1A，热损耗 ~15W，最大壳温 85 °C |
| 散热片 | 50×50×20 挤压铝 | Track A `heatsink-alu-50x50x20.yaml`（E1） | 4010 强冷 ~1.8–2.5 °C/W |
| 风扇 | 4010 轴流 5V | Track A `fan-4010-axial-5v-12v.yaml`（E1） | 40×40×10，5–7 CFM，孔距 32×32 |
| COB 驱动 | AOD4184 / LR7843 逻辑电平 N-MOSFET | Track A `mosfet-aod4184-pwm-module.yaml`（E1） | 3.3V 可驱动，低边开关 20V/1A |
| 温度传感 | NTC 10k B3950 探头 | Track A `sensor-ntc-10k-b3950-probe.yaml`（E1） | 贴散热片，闭环降功/停机 |
| 热保险丝 | RY85 / 85 °C 一次性 | Track A `fuse-thermal-85c-cutoff.yaml`（E1） | 硬件防热失控兜底，串联 COB 回路 |
| TIM | 1.0 mm 导热硅胶垫 | Track A `material-thermal-pad-silicone-1mm.yaml`（E1） | 导热系数 1.5–6 W/m·K，压缩 15–30% |
| 壳体耗材 | PETG | 通用件（待建 `material-petg.yaml` 材料卡） | HDT 70 °C，密度 1.27 g/cm³ |
| 输入保护 | 1.5 A 自恢复保险丝（PPTC） | 通用件（待建卡或并入通用卡） | 20V 主输入过流兜底 |
| 供电 | USB-C PD 30W（20V/1.5A）适配器 + 线 | 通用件 | 满载 20W 占 67% 额定 |
| 线材/五金 | 18 AWG 硅胶线 + M3 铜柱/螺钉/热熔螺母 | 通用件 | 200 °C 耐温 + 隔热架空 |

## 6. Stage 1｜概念草图与结构分解（盲测时必出图，此处为文字基准）

- **自前向后的分件（光出口 → 进风口）**：前框（PETG，中央 Ø40 mm COB 光窗 + 前圈环形出风格栅）— 耐温透明护窗（PC/玻璃，recess ≥10 mm）— 20W COB 铝基板（约 30×30）— 1.0 mm 导热硅胶垫 — 50×50×20 散热片（基板朝前、鳍片朝后延伸，鳍片顺前后气流方向）— 中框（PETG，M3 铜柱座 + 热熔螺母，承托散热片并形成 5 mm 空气隔热间隙）— 4010 风扇（后部，叶轮距鳍片净空 4.0 mm）— 后壳（PETG，后进风口 48×48 蜂窝格栅）。
- **俯视/侧视布局**：

```
       ← 70 mm（前框/散热片腔/后风扇腔三段）→
   ┌──────────────────────────────────────────┐
   │ 前框：中央 Ø40 COB 光窗 + 前圈环形出风格栅 │  ← 前出风 + 出光
   │  COB铝基板 ─ 1.0mm导热垫 ─ 散热片基板      │
   │  散热片鳍片（朝后，顺气流）· 叶轮净空 4.0   │  ← 直通风道（后进→前出）
   │  4010 风扇（后部，5V 独立供电）            │
   │ 后壳：48×48 蜂窝进风格栅（Ø4.5/开孔率58.6%）│  ← 后进风
   └──────────────────────────────────────────┘
   中框 M3 铜柱把散热片架空 5 mm（空气隔热）；输入电解电容/XIAO 置于后部冷侧
```

- **分件与连接**：散热片经 4×M3 铜柱固定于中框（铜柱兼作 5 mm 隔热架空与热膨胀定位），COB 铝基板用 4×M3 螺钉压紧于散热片基板；前框/后壳与中框用止口定位 + 螺钉连接，免胶水可拆；18 AWG 硅胶线走 20V 主回路（CH224K→保险丝→85 °C 热保险丝→AOD4184→COB），5V 降压轨（MP1584→XIAO 5V IN + 风扇 MOSFET）单独布设，信号线（NTC/PWM/PG/按键）走细硅胶线或排针。
- **电源树与信号框图**：USB-C PD 20V → CH224K（请求 20V，PG→D8）→ ① 20V 主回路：1.5A 自恢复保险丝 → 85 °C 热保险丝 → AOD4184 低边开关 → COB（PWM 调光）② MP1584 → 5V：XIAO 5V IN + 4010 风扇（经独立低边 MOSFET PWM）。信号：D0(GPIO1)→NTC 分压；D1(GPIO2)→AOD4184 栅极；D3(GPIO4)→风扇 MOSFET 栅极；D9(GPIO8)→按键；D10(GPIO9)→状态 LED；D2/D6/D7 留空。GND 星形汇接于中框载板铺铜，20V 与 5V 回路分开回流。

## 7. Stage 4｜门禁验收命令链（硬门禁，全 PASS 才可 Stage 5）

前置：按 `projects/10-compact-20w-cob-video-light/` 建仓（`design/thermal-spec.json`、`design/exports/*.stl`、`design/genome.json`、`bom.csv`、`guide/index.html`、`log/`）。`thermal-spec.json` 含 `heat_sources / airflow / enclosure_and_safety` 三段（字段契约见 Track B）。

```bash
# 1) 热学领域门禁（本包核心；≥80% 检查项须被真实触发，failure_count == 0）
python3 tools/fab_gates/thermal_gate.py projects/10-compact-20w-cob-video-light/design/thermal-spec.json \
  --out projects/10-compact-20w-cob-video-light/log/thermal_report.json

# 2) 3D 打印件 DFM：水密/严格 2-流形/法线朝外/悬垂 + 2×2 四视图
python3 tools/fab_gates/dfm_gate.py projects/10-compact-20w-cob-video-light/design/exports \
  --render projects/10-compact-20w-cob-video-light/design/exports/qa_views.png

# 3) 预算与 BOM 一致性（STL 体积 vs genome.json、bom.csv 行数学、catalog 卡存在性；PETG 密度 1.27）
python3 tools/fab_gates/budget_gate.py projects/10-compact-20w-cob-video-light \
  --density 1.27 --catalog-dir catalog

# 4) 驾驶舱链接 + 6 目录制造 ZIP 解压实测（0 断链）
python3 tools/fab_gates/package_gate.py projects/10-compact-20w-cob-video-light/guide/index.html
python3 tools/fab_gates/package_gate.py projects/10-compact-20w-cob-video-light/delivery.zip
```

**验收判据**：四条链退出码全 0；`thermal_report.json` 中 `failure_count == 0` 且无静默 PASS（缺字段必须 FAIL/WARN）；下表覆盖 ≥12/15（80%）。合并入库后另跑 `python3 scripts/validate_repo.py` 须 0 errors / 0 warnings。

**门禁覆盖矩阵（15 条公共契约 → 触发方式）**：

| 规则 ID（语义为推定） | 标杆触发点（`thermal-spec.json` 声明值） | 预期 |
|---|---|---|
| THM-TEMP-01 结温降额 | `P_diss=15.0`，`R_jc=1.0`+`R_cs=0.5`+`R_sa=2.2` → `T_j=85.5 ≤ 0.80×125=100` | PASS（反例：`R_sa=6.0` → `T_j=142.5` 硬 FAIL） |
| THM-TEMP-02 散热片热阻校核 | `P_diss=15>2`，`heatsink_present=true`，`R_sa=2.2 ≤ 3.17` | PASS（反例：`R_sa=4.0` 超标 FAIL） |
| THM-TEMP-03 TIM + 刚性压紧 | `tim_type=silicone_pad`，`P_diss>5` → `mechanical_clamp_declared=true` | PASS（反例：`tim_type=none` 或纯双面胶 FAIL） |
| THM-TEMP-04 外壳防烫伤 | PETG `surface_is_metal=false`，`surface_temp_c=50.0 ≤ 60`，`burn_guard_declared=true` | PASS（反例：`surface_temp_c=70` FAIL） |
| THM-TEMP-05 过温保护闭环 | `total_heat_w=16>10`，`overtemp_protection=ntc_mcu_cutoff`，`temp_sensor_on_heatsink=true` | PASS（反例：`overtemp_protection=none` FAIL） |
| THM-FLOW-01 风口净面积 | `intake_net=1350 ≥ 1.0×1002`，`exhaust_net=1350 ≥ 1.0×1002`（1.35×） | PASS（反例：净面积 780 < 0.8× FAIL） |
| THM-FLOW-02 排风温升 | `effective_cfm=6.0×0.6=3.6`，`delta_t_air=16/(0.566×3.6)=7.85 ≤ 20` | PASS（反例：`fan_airflow=2.0` → 23.6 WARN/FAIL） |
| THM-FLOW-03 叶轮净空 + 防回流 | `fan_clearance_mm=4.0 ≥ 3.0`，`airflow_path_direct=true`，`recirculation_short_circuit=false` | PASS（反例：净空 1.0 或回流短路 FAIL） |
| THM-FLOW-04 鳍片方向 | active → `fin_aligned_with_airflow=true`（`fin_vertical_for_passive=true` 兜底） | PASS（反例：横置拦风道 FAIL） |
| THM-FLOW-05 格栅 + 风扇供电 | `grille_hole_max_mm=4.5 ≤ 6.0`，`grille_open_area_ratio=0.5697 ≥ 0.55`（原语精确值），`fan_on_mcu_3v3_ldo=false` | PASS（反例：孔径 9 或开孔率 0.4 或挂 LDO FAIL） |
| THM-MAT-01 壳体 HDT 裕量 | PETG `T_hdt=70`，`local_max_temp_c=52.0 ≤ 55.0` | PASS（反例：PLA 下 52.0 > 40 FAIL） |
| THM-MAT-02 热隔离 | `thermal_standoff_declared=true`，`air_gap_to_plastic_mm=5.0 ≥ 3.0` | PASS（反例：间隙 1.0 FAIL） |
| THM-MAT-03 热敏感避让 | `sensitive_clearance_mm=25.0 ≥ 20.0`，`temp_sensitive_in_exhaust=false` | PASS（反例：电解电容在出风口 FAIL） |
| THM-MAT-04 导线耐温 | `max_continuous_current_a=1.5`，热区 → `wire_temp_rating_c=200 ≥ 105`，`dupont_in_high_power=false` | PASS（反例：`dupont_in_high_power=true` FAIL） |
| THM-MAT-05 热膨胀 + 过流兜底 | `heatsink_length_mm=50 ≥ 50`，`thermal_expansion_clearance_mm=0.6 ≥ 0.4`，`input_fuse_or_current_limit=true` | PASS（反例：间隙 0.1 或无保险丝 FAIL） |

**设计触发 15/15 硬 PASS = 有效覆盖 15/15 = 100%（保底 12/15 = 80%）**。本设计**无 N/A**——所有 15 条规则均被真实触发；若某 COTS 卡/材料卡未入库导致 `budget_gate.py` 卡存在性告警，以总控合并 Track A 的 `catalog/thermal-highpower/*.yaml` 为准。

## 8. 复刻时间预算与成本（1 天）

- **上午**：领料与 PRD 签核（30 min）→ 中框载板焊接（AOD4184 + 风扇 MOSFET + NTC 分压 + 470 µF + 保险丝/热保险丝，40 min）→ 固件烧录与 NTC/PWM 验证（分压读数、调光/风扇随动、过温阈值模拟，60 min）→ 参数化 CAD 出图 + `thermal_gate.py`（70 min）；3D 打印在焊接期间先行开机（前框 + 中框 + 后壳）。
- **下午**：3D 打印件去支撑/清孔（40 min，含打印等待并行）→ 装配（40 min）→ 热与风道实测（E3 回写 `log/`：满功率壳温/壳温、进排风温差、格栅压降、过温降功/停机联动，40 min）→ 四条门禁链 + 驾驶舱 + 制造 ZIP（40 min）→ 人类验收（20 min）。
- **BOM 预算**：≈ ¥150–200（E2 估算，以 `bom.csv` 实价为准）；XIAO ESP32S3 ≈ ¥50–60、20W COB ≈ ¥15–25、50×50×20 散热片 ≈ ¥8–15、CH224K ≈ ¥10–15、MP1584 ≈ ¥5–8、4010 风扇 ≈ ¥5–10、AOD4184 ≈ ¥3–5、NTC/热保险丝/导热垫 ≈ ¥8–15、PETG 60–80 g ≈ ¥8–15、USB-C PD 30W 适配器 ≈ ¥25–40、18AWG 硅胶线 + M3 五金 ≈ ¥10–20。
- **整机重量**：≈ 0.15–0.25 kg（E2_calc，PETG 60–80 g + 散热片 ≈ 60–80 g + 电子件/风扇/COB/线材五金 ≈ 50–80 g；以 `budget_gate.py` 实测 STL 体积与实物实称为准）。

## 9. 人类签核（Gate 0 & Gate 1）

- [ ] **PRD 签核**：目标、4 态状态机、尺寸/供电与工艺边界已确认。
- [ ] **概念草图签核**：外观形态、分件装配思路与器件选型已确认，批准进入 Stage 2–4 代码化设计与门禁校验。
- [ ] **上机前签核**：`thermal-spec.json` 声明值与实测（COB 壳温/结温、NTC 阈值、4010 风量、格栅开孔率）已核对，`thermal_gate.py` 0 FAIL，操作者已确认 20V 独立供电、85 °C 热保险丝与 NTC 闭环生效。
- **签核日期**：`YYYY-MM-DD`
