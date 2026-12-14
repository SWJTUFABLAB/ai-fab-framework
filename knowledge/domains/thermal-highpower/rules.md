# thermal-highpower 领域工程红线（High-Power Thermal & Airflow Domain Pack · Wave 3-1 · Track A）

> 目标入库路径：`knowledge/domains/thermal-highpower/rules.md`。编号前缀为三路公共契约，**严禁擅自更改**。
> 本包为 Wave 3-1 领域包 `thermal-highpower`（高功率散热与风道）的工程知识红线部分，与 `catalog/thermal-highpower/*.yaml` 下 8 张新增 COTS 器件卡配套（Track A 交付物 2）。

- **适用范围**：以 XIAO ESP32S3 / ESP32C3 类主控为核心，带 ≥10 W 级发热负载（COB 摄影补光灯、加热台、大功率 LED 阵列、电机驱动、DCDC 功率级），配铝散热片 / 铝基板 + 3010/4010/4020 轴流风扇或 5015 鼓风机强制风道 + 3D 打印（PETG/ABS/ASA/PC）耐温壳体，由 USB-C PD / XT30 电池 / 适配器供电的桌面高功率设备。
- **关联资产**：
  - COTS 器件卡（同包，8 张，目标入库 `catalog/thermal-highpower/`）：`fan-4010-axial-5v-12v`、`fan-3010-axial-5v`、`heatsink-alu-50x50x20`、`led-cob-20w-5600k-mcpcb`、`mosfet-aod4184-pwm-module`、`sensor-ntc-10k-b3950-probe`、`fuse-thermal-85c-cutoff`、`material-thermal-pad-silicone-1mm`
  - 已有主仓器件卡（本包**复用、不重复建卡**）：`catalog/seeed-cots/xiao-esp32s3.yaml`、`catalog/power-battery/module-usbc-pd-trigger-ch224k.yaml`、`catalog/power-battery/dcdc-mp1584-buck.yaml`、`catalog/power-battery/conn-xt30u-pair.yaml`
  - 主仓器件卡规范：`scripts/validate_catalog.py`
- **单位与坐标系**：`mm`、`mm2`、`C`（°C）、`W`、`C/W`、`CFM`、`V`、`A`、`Ohm`；右手 Z 轴朝上，外壳底面为 Z=0；风道方向以风扇出风指向为 +X；所有温度均为摄氏绝对值（非温升），所有热阻均为稳态等效值。
- **证据等级（诚实声明）**：**本包 15 条规则与 8 张器件卡一律为 `E1_wiki_only`**——阈值来自原厂数据手册 / Wiki 文字、公开热设计公式与行业通行工程惯例，**未做任何实物热电偶 / 风速计 / 卡尺复测，严禁标注或推断为 `E3_physical_verified`**。凡涉及具体模块外形、孔位、风量与热阻，入库字段均写明「待到货复核」；`E1_wiki_only` 器件不得直接出紧配腔体，风道与压紧结构须留可调公差。
- **阈值来源标记**：`◆` 行业通行设计惯例 / 公共契约核算值（工程经验，非数据手册直证）｜`★` 原厂文档 / 物理公式 / 规范直证。
- **机器校验约定**：每条规则给出可直接写入 Python `if` 语句的硬阈值表达式（100% 纯 Python 3.9 标准库，严禁 Python 3.12 同引号嵌套 f-string）；门禁脚本为 Track B 的 `thermal_gate.py`，输入 `thermal-spec.json` 字段名与下方代码块一致：`ambient_temp_c`、`heat_sources[]`、`airflow`、`enclosure_and_safety`。**缺失关键输入字段必须报 `FAIL` 或 `WARN`，禁止静默 PASS**。各代码块共享以下前置约定：

  ```python
  # 前置约定（Track B thermal_gate.py 顶部实现，此处仅示意）
  # spec = json.load(...)；缺失任一被引用字段 → 记 FAIL（防静默 PASS）
  hs = spec["heat_sources"]
  af = spec["airflow"]
  es = spec["enclosure_and_safety"]
  amb = spec["ambient_temp_c"]
  total_heat_w = sum(h["power_diss_w"] for h in hs)
  # GateFail 为门禁自定义异常；gate.warn(...) 记 WARN 不中断
  ```

---

## 0. 硬规则速查总表（15 条）

| 规则 ID | 类别 | 硬阈值（摘要） | 证据等级 |
|---|---|---|---|
| `THM-TEMP-01` | 热阻 / 降额 | `T_j = T_amb + P·Rθ_total <= 0.80×T_j_max`（`> 0.85×` 硬 FAIL，`0.80–0.85×` WARN） | E1_wiki_only |
| `THM-TEMP-02` | 热阻 / 散热片 | `P > 2.0 W` 须 `heatsink_present`，且 `R_sa <= (T_case_max − T_amb)/P − R_cs`（超标硬 FAIL） | E1_wiki_only |
| `THM-TEMP-03` | TIM / 压紧 | `tim_type ∈ {thermal_paste, silicone_pad, thermal_epoxy, soldered_mcpcb}`（`none` 硬 FAIL）；`P > 5.0 W` 须刚性压紧 | E1_wiki_only |
| `THM-TEMP-04` | 防烫伤 | 塑料可触及面 `<= 60 °C`（`> 65` 硬 FAIL）、金属 `<= 50 °C`（`> 55` 硬 FAIL），除非声明防烫护罩 | E1_wiki_only |
| `THM-TEMP-05` | 过温闭环 | `total_heat_w > 10 W` 须 `overtemp_protection ≠ none` 且 `temp_sensor_on_heatsink == true` | E1_wiki_only |
| `THM-FLOW-01` | 风口面积 | 主动：进/出风净面积 `>= 1.0×` 扫风面积（`< 0.80×` 硬 FAIL）；被动 `> 3 W`：`>= 25 mm²/W`（`< 15` 硬 FAIL） | E1_wiki_only |
| `THM-FLOW-02` | 热平衡 | `ΔT_air = P/(0.566×CFM×derating) <= 20 °C`（`> 30` 硬 FAIL，`20–30` WARN；derating 默认 0.6） | E1_wiki_only |
| `THM-FLOW-03` | 净空 / 回流 | `fan_clearance_mm >= 3.0`（`< 1.5` 硬 FAIL）；单向贯通风道、无热风回流短路 | E1_wiki_only |
| `THM-FLOW-04` | 鳍片方向 | 主动：鳍片通道与气流平行；被动：鳍片竖直（横置阻断烟囱效应硬 FAIL） | E1_wiki_only |
| `THM-FLOW-05` | 格栅 / 供电 | 栅格单孔 `<= 6.0 mm`（`> 8.0` 硬 FAIL）且开孔率 `>= 0.55`（`< 0.45` 硬 FAIL）；风扇严禁挂 MCU 3.3V LDO | E1_wiki_only |
| `THM-MAT-01` | 材料耐温 | 壳体局部最高温 `<= HDT − 15 °C`（`> HDT − 10` 硬 FAIL，`−15..−10` WARN；PLA HDT=55） | E1_wiki_only |
| `THM-MAT-02` | 热隔离 | 热源 `> 60 °C` 固定于塑料件：须隔热柱 + 空气间隙 `>= 3.0 mm`（`< 1.5` 硬 FAIL） | E1_wiki_only |
| `THM-MAT-03` | 敏感避让 | 锂电池/电解电容/环境传感器距热源 `>= 20.0 mm`；置于排风下风口硬 FAIL | E1_wiki_only |
| `THM-MAT-04` | 导线耐温 | `I > 2.0 A` 或环境 `> 50 °C`：导线耐温 `>= 105 °C`；高功率回路杜邦线硬 FAIL | E1_wiki_only |
| `THM-MAT-05` | 膨胀 / 熔断 | `>= 50 mm` 金属散热片嵌塑料壳留隙 `>= 0.4 mm`；高功率主输入须过流/熔断保护 | E1_wiki_only |

---

## 1. 热阻网络、散热片校核与过温保护红线（`THM-TEMP-01` ~ `THM-TEMP-05`）

### `THM-TEMP-01`｜功率器件结温与降额红线：`T_j <= 0.80×T_j_max`

- **规则 ID**：`THM-TEMP-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  for h in spec["heat_sources"]:
      r_total = (h["r_theta_jc_c_per_w"]
                 + h["r_theta_cs_c_per_w"]
                 + h["heatsink_r_sa_c_per_w"])
      t_j = spec["ambient_temp_c"] + h["power_diss_w"] * r_total
      if t_j > 0.85 * h["t_j_max_c"]:
          raise GateFail(f'THM-TEMP-01: {h["name"]} 结温 {t_j:.1f} C > 0.85x T_j_max '
                         f'{h["t_j_max_c"]:.1f} C，无降额裕量硬 FAIL')
      if t_j > 0.80 * h["t_j_max_c"]:
          gate.warn(f'THM-TEMP-01: {h["name"]} 结温 {t_j:.1f} C 落在 0.80-0.85x T_j_max WARN 区')
  ```
- **物理机理**：稳态传热服从「热欧姆定律」：结到环境是一串串联热阻 `Rθ_jc（结→壳，芯片封装决定★）+ Rθ_cs（壳→散热片，TIM 与压紧决定◆）+ Rθ_sa（散热片→空气，鳍片面积×对流系数决定◆）`，每瓦热流在每段热阻上产生正比温升★。芯片寿命服从 Arrhenius 型加速：结温每升 10 °C，电解退化 / 电迁移 / 光衰速率约翻倍◆（LED 光衰与结温强相关为原厂应用笔记通行结论★）。取 `0.80×T_j_max` 为红线（`0.85×` 硬 FAIL）是给三重不确定度留裕量：环境温度波动（夏天车内 / 密闭机柜远高于 25 °C）、热阻标称值离散（TIM 涂布与压紧质量可让 Rθ_cs 差 3–5 倍◆）、功耗核算误差（LED 电功的 70–80% 转热◆）。**注意：本契约按摄氏绝对值直接乘系数（如 0.80×125=100 °C），是公共契约统一口径，比物理上的开尔文降额更保守，三路严禁擅改**。无散热片时 `heatsink_r_sa_c_per_w` 填封装对空气热阻 `Rθ_ja`（此时 Rθ_cs 填 0）。
- **典型创客踩坑反例**：20 W COB（热耗 15 W）只垫一片 25×25×10 小散热片（Rθ_sa≈12 °C/W◆），`T_j ≈ 30 + 15×(1.0+0.5+12) = 232 °C`——远超 0.85×125=106 °C，点亮 3 分钟光衰肉眼可见、5 分钟焊点回流；换成 50×50×20 + 4010 强冷（Rθ_sa≈2.2◆）后 `T_j ≈ 30 + 15×3.7 = 85.5 °C < 100 °C` 才过线。
- **证据等级**：`E1_wiki_only`（热阻串联网络与 Arrhenius 加速为公式/原厂应用笔记直证 ★；0.80/0.85 降额系数为公共契约工程经验阈值 ◆）

### `THM-TEMP-02`｜散热片等效热阻校核红线：`P > 2 W` 必须配散热片且热阻达标

- **规则 ID**：`THM-TEMP-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  for h in spec["heat_sources"]:
      p = h["power_diss_w"]
      if p > 2.0:
          if not h["heatsink_present"]:
              raise GateFail(f'THM-TEMP-02: {h["name"]} 热耗 {p:.1f} W > 2.0 W 未声明散热片/铝基板')
          r_sa_max = (h["t_case_max_c"] - spec["ambient_temp_c"]) / p - h["r_theta_cs_c_per_w"]
          if r_sa_max <= 0.0:
              raise GateFail(f'THM-TEMP-02: {h["name"]} 壳温预算 {h["t_case_max_c"]:.1f} C 已被 TIM 吃光，物理不可行')
          if h["heatsink_r_sa_c_per_w"] > r_sa_max:
              raise GateFail(f'THM-TEMP-02: {h["name"]} 实配 R_sa {h["heatsink_r_sa_c_per_w"]:.2f} C/W '
                             f'> 允许上限 {r_sa_max:.2f} C/W，散热片过小硬 FAIL')
  ```
- **物理机理**：把 TEMP-01 的串联网络反解到「散热片→空气」这一段：壳温约束 `T_case = T_amb + P×(Rθ_cs + Rθ_sa) <= T_case_max`，移项即得 `R_sa <= (T_case_max − T_amb)/P − R_cs`★。这是**选散热片的唯一正确姿势**——先算预算再选型，而不是「看起来够大就行」。2 W 是自然对流小封装（TO-220 裸片 Rθ_ja≈62 °C/W★、SOT-223 覆铜）能扛住的分界◆：超过 2 W 裸封装温升即超百度量级。同一散热片的 Rθ_sa 不是常数：自然对流与强制风冷可差 3–4 倍（50×50×20 铝挤被动 ~6–8 °C/W◆，4010 直吹 ~1.8–2.5 °C/W◆；厂商实测锚点：Luxeon Star 50×50×20 针鳍自然对流 5.9 °C/W★、ATS 同尺寸挤型 4.14 °C/W @100 LFM 弱风★），**填表必须按实际风速工况取值，被动工况严禁冒用强冷数值**。
- **典型创客踩坑反例**：给 15 W 热耗的 COB 配「淘宝爆款 40×40×11 散热片」（被动 Rθ_sa≈10 °C/W◆），壳温预算 `(85−30)/15 − 0.5 = 3.17 °C/W`——超标 3 倍，灯板 10 分钟冲到 130 °C 触发光衰；或反向翻车：照抄商家「带风扇 1.8 °C/W」参数做**被动**设计，实际被动 8 °C/W，壳温直接爆表。
- **证据等级**：`E1_wiki_only`（热阻反解为公式直证 ★；2.0 W 分界与 6–8 / 1.8–2.5 °C/W 区间为公共契约工程经验值 ◆，厂商锚点见器件卡 `heatsink-alu-50x50x20`）

### `THM-TEMP-03`｜导热界面材料（TIM）与刚性压紧红线：禁空气干贴、禁纯双面胶挂重

- **规则 ID**：`THM-TEMP-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  ALLOWED_TIM = {"thermal_paste", "silicone_pad", "thermal_epoxy", "soldered_mcpcb"}
  for h in spec["heat_sources"]:
      if h["tim_type"] not in ALLOWED_TIM:
          raise GateFail(f'THM-TEMP-03: {h["name"]} tim_type={h["tim_type"]} 非法（空气干贴/双面胶/缺失硬 FAIL）')
      if h["power_diss_w"] > 5.0 and not h["mechanical_clamp_declared"]:
          raise GateFail(f'THM-TEMP-03: {h["name"]} 热耗 {h["power_diss_w"]:.1f} W > 5.0 W 未声明刚性机械压紧')
  ```
- **物理机理**：两个「看起来贴合」的固体表面，真实接触面积只有名义面积的 1–2%◆，其余全是空气隙——空气导热系数仅 ~0.026 W/(m·K)★，是铝（~200★）的万分之一量级，空气干贴的接触热阻可达 1–3 °C/W·cm²◆。TIM（硅脂 ~1–5、导热垫 1.5–6、导热环氧 ~1–2 W/(m·K)◆）的作用就是**把空气挤出去**。但 TIM 只在「薄且受压」时有效：硅脂要压到 bond line < 0.1 mm◆，导热垫要压缩 15–30%◆（Arctic TP-3 官方明示「越薄热阻越低」★）。纯 3M 导热双面胶的丙烯酸背胶在 60–80 °C 持续受热后蠕变脱粘◆，挂着的散热片一旦悬空，Rθ_cs 从 ~0.5 跳到 >5 °C/W，几秒内热源温度失控——所以 `P > 5 W` 必须螺钉/压板/卡簧刚性压紧，双面胶只允许作辅助定位。铝基板焊在散热器上（soldered_mcpcb）是接触热阻最低的工艺，但需热板/热风工艺◆。
- **典型创客踩坑反例**：20 W COB 用 3M 8810 导热双面胶粘在 50×50 散热片上，点亮 8 分钟后背胶软化、散热片自重把胶层拉开一条缝，灯珠基板温度从 70 °C 跳到 150 °C+，荧光粉发黑报废（对应 Track C `THM-PIT-003`）；或硅脂涂成「一坨牙膏」厚 1 mm，热阻反而比薄层高 5 倍◆。
- **证据等级**：`E1_wiki_only`（空气/铝导热系数与接触热阻机理为物理直证 ★；1–2% 真实接触面积、15–30% 压缩率、5.0 W 压紧分界为公共契约工程经验值 ◆）

### `THM-TEMP-04`｜可触及外壳防烫伤红线（IEC 62368-1 口径）：塑料 ≤60 °C、金属 ≤50 °C

- **规则 ID**：`THM-TEMP-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  t = es["surface_temp_c"]
  if es["surface_is_metal"]:
      warn_c, fail_c = 50.0, 55.0
  else:
      warn_c, fail_c = 60.0, 65.0
  if t > fail_c and not es["burn_guard_declared"]:
      raise GateFail(f'THM-TEMP-04: 可触及表面 {t:.1f} C > {fail_c:.1f} C 且未声明防烫护罩，烫伤硬 FAIL')
  if t > warn_c:
      gate.warn(f'THM-TEMP-04: 可触及表面 {t:.1f} C 超推荐线 {warn_c:.1f} C（护罩/警示/限时接触需复核）')
  ```
- **物理机理**：烫伤取决于「皮肤接触瞬间的热流密度」而非单纯温度：金属导热系数高（铝 ~200 W/(m·K)★），接触瞬间能持续把热量泵进皮肤，同样 60 °C 金属比塑料危险得多——所以 IEC 62368-1 对可触及表面按材质分档限值（金属限值比塑料低约 10–20 °C，且按接触时长分级★）。本契约取「持续可触及」最严档的工程化整值：塑料 60 / 金属 50 °C 为推荐线，65 / 55 °C 为硬 FAIL 线◆。3D 打印壳体导热差（PLA/PETG ~0.2 W/(m·K)◆）是「摸起来不烫」的原因，**但也意味着热量憋在壳内**——表面温度合格不代表内部合格，必须与 TEMP-01/02 联立校核。`burn_guard_declared` 指物理护罩 / 隔热套 / 明示高温警示 + 限时接触设计，不是贴一张贴纸就豁免。
- **典型创客踩坑反例**：加热台项目把铝面板直接外露当「桌面摆件」，稳态 70 °C，同学伸手挪动瞬间起泡；或 COB 灯把散热片鳍片露在壳体外面当「工业风」，指尖扫过鳍片边缘即烫伤——金属外露 >55 °C 一律要加护罩或改风道内藏。
- **证据等级**：`E1_wiki_only`（IEC 62368-1 按材质/时长分档为规范直证 ★；60/65/50/55 整值边界为公共契约工程化口径 ◆，正式合规须按标准原表接触时长核算）

### `THM-TEMP-05`｜过温保护与温度传感闭环红线：`>10 W` 须硬件/主动过温保护且传感器贴热源

- **规则 ID**：`THM-TEMP-05`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  ALLOWED_OTP = {"ntc_mcu_cutoff", "thermal_fuse", "bimetallic_klixon", "driver_otp"}
  if total_heat_w > 10.0:
      if es["overtemp_protection"] not in ALLOWED_OTP:
          raise GateFail(f'THM-TEMP-05: 总热耗 {total_heat_w:.1f} W > 10 W，overtemp_protection='
                         f'{es["overtemp_protection"]} 非法（无过温保护硬 FAIL）')
      if not es["temp_sensor_on_heatsink"]:
          raise GateFail(f'THM-TEMP-05: 温度传感器未紧贴主热源/散热片，测的是空气不是热源，硬 FAIL')
  ```
- **物理机理**：风冷系统的致命单点是**风扇堵转/停转**：Rθ_sa 从强冷 ~2 跳到被动 ~7 °C/W◆，15 W 热源的壳温几分钟内从 60 °C 冲上 130 °C+——任何「靠风扇正常转」的设计都必须假设风扇会坏。防线分两层：**软件闭环**（NTC 贴散热片实时测温 → MCU 降功/停机，响应秒级◆）+ **硬件兜底**（一次性温度保险丝 / Klixon 双金属片 / 驱动 IC OTP，不依赖固件◆）。传感器必须贴在热源/散热片上：悬空测空气的 NTC 时间常数分钟级、且读数比热源低几十度◆，等它报过温热源已经烧了。推荐三级阈值（Track C 标杆口径◆）：`65 °C 降亮 50% + 风扇满速 → 75 °C 关断热源 → 85 °C 温度保险丝熔断兜底`；注意 RY85 保险丝保持温度 Th=58 °C★，**安装点正常工况须 <58 °C**（贴 COB 基板边缘热点而非散热片远端），否则正常使用时误熔断。
- **典型创客踩坑反例**：20 W 补光灯只写了一句「风扇常转」，打印壳进风口被桌布堵住、风扇憋停，5 分钟后 COB 冒烟、PETG 壳软化滴落（对应 Track C `THM-PIT-006`）；或 NTC 用杜邦线悬在壳体中央「测机内温度」，热源 120 °C 时它才读 45 °C，降功逻辑永远不触发。
- **证据等级**：`E1_wiki_only`（RY85 Tf/Th/Tm 与 IEC 60691 公差为规格书直证 ★；10 W 分界、65/75/85 三级阈值为公共契约/Track C 工程口径 ◆）

#### 附表 A-1｜Seeed XIAO ESP32S3「NTC 10k 测温 + PWM 调光 + PWM 风扇调速」推荐引脚映射（E1_wiki_only）

| 功能 | XIAO 丝印 | GPIO | 外设/通道 | 说明 |
|---|---|---|---|---|
| NTC 10k 分压采样 | `D0` | GPIO1 | ADC1_CH0 | **必须用 ADC1**（GPIO1–10），ADC2 与 WiFi 射频冲突不可用★；10 kΩ 1% 上拉到 3.3V，采样点并 100 nF 滤波◆ |
| COB PWM 调光 → D4184 模块 TRIG | `D1` | GPIO2 | LEDC（任意 GPIO 可映射★） | 摄影/摄像用途推荐 **≥20 kHz**◆ 避开卷帘快门条纹与可闻啸叫；D4184 模块触发 3.3–20 V、PWM 0–20 kHz★ |
| 风扇 PWM 调速 | `D3` | GPIO4 | LEDC | 4 线风扇按 Intel 4-wire 规范 **25 kHz**★ 开漏驱动；2 线风扇经 MOSFET 低边调速用低频 ~30 Hz◆（高频斩波会扰乱无刷换相），或直接全速 + 只调 COB |
| 备用 I2C（OLED 状态屏，可选） | `D4`/`D5` | GPIO5/6 | I2C SDA/SCL | XIAO 默认 I2C 引脚★ |
| **禁用** | `D2` | GPIO3 | Strapping（JTAG 信号源选择） | ESP32-S3 上电采样引脚★，外接上下拉可能改变启动行为，公共契约明令避开 |
| **禁用** | `D6`/`D7` | GPIO43/44 | UART0 TX/RX | 烧录与串口日志占用★，占用后无法看日志/救砖 |

> NTC 测温电路（E2_calc 工艺参考）：`3.3V — 10kΩ(1%) — 采样点(D0) — NTC 10k B3950 — GND`。B 参数方程 `T[K] = 1 / (1/298.15 + ln(R/10000)/3950)`◆；速查锚点：25 °C≈10.0 kΩ、65 °C≈2.09 kΩ、75 °C≈1.49 kΩ、85 °C≈1.09 kΩ（B25/85=3950 核算值，未实测）。NTC 用导热环氧/导热垫 + Kapton 胶带贴散热片靠 COB 根部（THM-TEMP-05）；85 °C 温度保险丝串入 COB 供电回路作硬件兜底，与 MCU 固件完全解耦。

---

## 2. 风道截面积、风扇选型与气流组织红线（`THM-FLOW-01` ~ `THM-FLOW-05`）

### `THM-FLOW-01`｜进/出风口有效开孔截面积红线：主动 ≥1.0× 扫风面积，被动 ≥25 mm²/W

- **规则 ID**：`THM-FLOW-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if af["cooling_mode"] == "active_fan":
      swept = af["fan_swept_area_mm2"]
      for key in ("intake_net_area_mm2", "exhaust_net_area_mm2"):
          a = af[key]
          if a < 0.80 * swept:
              raise GateFail(f'THM-FLOW-01: {key}={a:.0f} mm2 < 0.80x 扫风面积 {swept:.0f} mm2，风道憋死硬 FAIL')
          if a < 1.0 * swept:
              gate.warn(f'THM-FLOW-01: {key}={a:.0f} mm2 落在 0.80-1.0x WARN 区，风量已打折')
  elif af["cooling_mode"] == "passive" and total_heat_w > 3.0:
      for key in ("intake_net_area_mm2", "exhaust_net_area_mm2"):
          ratio = af[key] / total_heat_w
          if ratio < 15.0:
              raise GateFail(f'THM-FLOW-01: 被动对流 {key} 比面积 {ratio:.1f} mm2/W < 15，烟囱抽不动硬 FAIL')
          if ratio < 25.0:
              gate.warn(f'THM-FLOW-01: 被动对流 {key} 比面积 {ratio:.1f} mm2/W 落在 15-25 WARN 区')
  else:
      if af["cooling_mode"] not in ("active_fan", "passive"):
          raise GateFail('THM-FLOW-01: cooling_mode 缺失或非法，禁止静默 PASS')
  ```
- **物理机理**：轴流风扇是「低静压大流量」机械：4010 自由风量 5–8 CFM，但最大静压只有 ~0.15–0.25 inH₂O（≈37–62 Pa）★。风口格栅/孔阵是串联风阻，净开孔面积小于叶轮扫风面积时，系统阻抗曲线陡增，工作点沿 P-Q 曲线向「高静压零流量」端滑移◆——**风扇标称 CFM 是自由空气值，装进憋风壳体后可能只剩一半不到**。取进/出风口净面积 ≥1.0× 扫风面积（推荐 1.2×◆）是把风口阻抗压到可忽略的工程下限；`0.80×` 以下风扇进入失速区，噪音尖啸、风量崩塌。被动对流靠「烟囱效应」：热空气密度差产生的驱动压头只有 ~0.1 Pa 量级◆，比风扇小两个数量级，所以开口要按热功率配比（≥25 mm²/W◆）且**下进上出**成对出现——只开上孔不开下孔等于拔火罐。净面积=几何开孔面积×开孔率，格栅筋条占掉的面积必须扣除。
- **典型创客踩坑反例**：4010 风扇外面罩一层「装饰风」密孔面板（开孔率 30%），净面积只剩 0.3× 扫风面积，风扇尖啸空转、壳内热量原地累积（对应 Track C `THM-PIT-002`）；或被动散热壳只开顶部散热缝，底部全封闭，烟囱没有进气口，壳温比全开放高 20 °C+◆。
- **证据等级**：`E1_wiki_only`（风扇 P-Q 特性与静压值为数据手册直证 ★；1.0/0.80×、25/15 mm²/W 为公共契约工程经验阈值 ◆）

#### 附表 A-2｜常见创客风扇扫风面积与风口净面积速查（E1_wiki_only）

> 扫风面积统一保守算法◆：`A_swept ≈ π/4 × (D_frame² − D_hub²)`（外圆取框边长内切圆、扣除轮毂；实际叶尖直径略小于框边长，此算法偏保守即红线略严）。轮毂直径为典型值◆，**以实物卡尺复核为准**。5015 为离心鼓风机，无环形扫风面，按进风圆口/出风矩形口分别核 THM-FLOW-01。

| 风扇规格 | 类型 | 框尺寸 mm | 轮毂Ø（典型◆） | 扫风/进风面积 | 进/出风口红线 ≥1.0× | 硬 FAIL <0.80× | 推荐净面积 ≥1.2×◆ |
|---|---|---|---:|---:|---:|---:|---:|
| 3010（5V） | 轴流 | 30×30×10 | 12 mm | **~594 mm²** | 594 mm² | 475 mm² | **≥713 mm²** |
| 4010（5V/12V） | 轴流 | 40×40×10 | 16 mm | **~1056 mm²（~1050）** | 1050 mm² | 840 mm² | **≥1260 mm²** |
| 4020（12V/24V） | 轴流 | 40×40×20 | 16 mm | **~1056 mm²（同 4010 框）** | 1050 mm² | 840 mm² | **≥1260 mm²** |
| 5015（5V/12V） | 离心鼓风 | 50×50×15 | — | 进风圆口 Ø30 ≈ **707 mm²**；出风口 ≈19×15 ≈ **285 mm²**（待卡尺） | 进 707 / 出 285 mm² | 进 566 / 出 228 mm² | 进 ≥848 / 出 ≥342 mm² |

> 5015 出风侧接风嘴/导风管时，管道截面积不得小于出风口净面积，且 THM-FLOW-02 的降额系数应取 0.4–0.5◆（鼓风机高静压但系统阻抗更大）。

### `THM-FLOW-02`｜强制风冷排风温升热平衡校核：`ΔT_air <= 20 °C`

- **规则 ID**：`THM-FLOW-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if af["cooling_mode"] == "active_fan":
      derating = af.get("airflow_derating", 0.6)   # 契约默认 0.6；显式填 0 视为非法
      effective_cfm = af["fan_airflow_cfm"] * derating
      if effective_cfm <= 0.0:
          raise GateFail('THM-FLOW-02: 有效风量 <= 0（风量缺失/降额为 0），禁止静默 PASS')
      delta_t_air_c = total_heat_w / (0.566 * effective_cfm)
      if delta_t_air_c > 30.0:
          raise GateFail(f'THM-FLOW-02: 排风温升 {delta_t_air_c:.1f} C > 30 C，风量严重不足硬 FAIL')
      if delta_t_air_c > 20.0:
          gate.warn(f'THM-FLOW-02: 排风温升 {delta_t_air_c:.1f} C 落在 20-30 C WARN 区，建议加大风量')
  ```
- **物理机理**：稳态能量守恒：热源功率全部由空气质量流带走，`P = ṁ·cp·ΔT_air`★。常温空气 ρ≈1.19 kg/m³、cp≈1007 J/(kg·K)★，1 CFM=0.000472 m³/s★，代入得每 CFM 每秒带走 ~0.566 W/K——即契约常数 `0.566`★（对应 ~23 °C 空气；高温环境密度下降，此值略乐观，工程上靠 20 °C 红线留裕◆）。**标称 CFM 必须乘降额系数**（默认 0.6◆）：风扇装在格栅+鳍片+弯折风道后，工作点风量通常只剩自由空气值的 40–70%◆。排风温升 >20 °C 意味着风道末端器件泡在「进风温度+20 °C」的热风里，锂电池/电解电容寿命骤降（联动 THM-MAT-03）；>30 °C 说明风量选型根本不够，加散热片也救不回来——**先保风量，再谈热阻**。
- **典型创客踩坑反例**：16 W 热量配 3010 静音版（标称 3 CFM），有效 1.8 CFM，`ΔT_air = 16/(0.566×1.8) ≈ 15.7 °C` 勉强过线但毫无裕量；有人给 30 W 加热台配同一把 3010，`ΔT_air ≈ 29.5 °C`——排风 60 °C 直接把下风口的 18650 电池烤到鼓包。
- **证据等级**：`E1_wiki_only`（ρcp 与单位换算为物理直证 ★；0.6 降额、20/30 °C 分档为公共契约工程经验阈值 ◆）

#### 附表 A-3｜常见创客风扇典型风量与排风带走热量速查（`derating=0.6`，E1_wiki_only）

| 风扇 | 典型额定风量（自由空气） | 有效风量 ×0.6 | ΔT_air≤20 °C 可带走热量上限 `P=0.566×CFM_eff×20` | 备注 |
|---|---:|---:|---:|---|
| 3010 5V | 2.5–5.5 CFM★（Sunon 系列区间；静音版 2.5–3.5◆，高速版 5.5★） | 1.5–3.3 CFM | **~17–37 W** | 11000 rpm 高速版噪音 23 dB(A)★；小空间/低热耗首选 |
| 4010 5V/12V | 5–7 CFM◆（通用商页）；Sunon A99 实测标称 8.0 CFM★ | 3.0–4.8 CFM | **~34–54 W** | 20 W 级 COB 灯标配（Track C 取 6.0 CFM 核算）；静压 ~0.19 inH₂O★ |
| 4020 12V/24V | 6.3–10.8 CFM★（Sunon 40×40×20 系列）；通用 8–12◆ | 3.8–7.2 CFM | **~43–82 W** | 厚叶轮高静压，鳍片密/风道长的工况比 4010 抗憋风◆ |
| 5015 5V/12V 鼓风 | 2.5–5 CFM◆（商页典型） | 1.0–2.5 CFM（derating 取 0.4–0.5◆） | **~11–28 W** | 高静压低流量，适合窄风嘴/高热阻风道；噪音偏大◆ |

> 使用要诀：本表是**空气热平衡上限**，不是散热能力承诺——热源能否压住温度还要过 THM-TEMP-01/02 的热阻校核；两关都过才算散热合格。风量按「进风温度=环境最热工况」取值，夏天车内/密闭机柜按 40–50 °C 环境复核◆。

### `THM-FLOW-03`｜风扇叶轮净空与防热风回流短路红线：净空 ≥3 mm、单向贯通、无回流

- **规则 ID**：`THM-FLOW-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if af["cooling_mode"] == "active_fan":
      if af["fan_clearance_mm"] < 1.5:
          raise GateFail(f'THM-FLOW-03: 叶轮净空 {af["fan_clearance_mm"]:.1f} mm < 1.5 mm，刮擦/失速硬 FAIL')
      if af["fan_clearance_mm"] < 3.0:
          gate.warn(f'THM-FLOW-03: 叶轮净空 {af["fan_clearance_mm"]:.1f} mm 落在 1.5-3.0 mm WARN 区，噪音与风量受损')
      if not af["airflow_path_direct"]:
          raise GateFail('THM-FLOW-03: 未形成进风->热源->出风单向贯通风道，热风在壳内打转硬 FAIL')
      if af["recirculation_short_circuit"]:
          raise GateFail('THM-FLOW-03: 出风被进风口重新吸入（回流短路），有效进风温度失控硬 FAIL')
  ```
- **物理机理**：轴流风扇进风面 3 mm 内有障碍物时，进气流场被切割成高速射流，叶尖涡与障碍物干涉产生尖啸噪音，风量可跌 20–40%◆；出风面贴死鳍片则背压陡增、工作点右移失速◆。净空 ≥3 mm（约 0.075×框径）是通行工程下限◆，Track C 标杆取 4.0 mm。**回流短路**是更隐蔽的杀手：进风口与出风口开在同一面且相距太近时，排出的热风被立刻吸回，等效进风温度逐轮爬升，系统稳态温度比热平衡计算值高 10–20 °C◆——表现为「风扇狂转但温度只升不降」。正确组织是**后进前出/下进上出的单向贯通风道**，进出风口物理分离（不同面或加导流隔板），气流必须先穿过热源鳍片再离开壳体。
- **典型创客踩坑反例**：风扇直接拧在散热片鳍片上零净空，尖啸像哨子、风量剩一半；或壳体进出风口都开在背面同一块板上相距 2 cm，热风原地循环，COB 温度比计算值高 15 °C，怎么加大风扇都压不住。
- **证据等级**：`E1_wiki_only`（3.0/1.5 mm 净空与回流判据为公共契约工程经验阈值 ◆；失速/背压机理为风扇 P-Q 特性直证 ★）

### `THM-FLOW-04`｜散热鳍片方向与气流方向平行红线：主动顺风、被动竖直

- **规则 ID**：`THM-FLOW-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if af["cooling_mode"] == "active_fan":
      if not af["fin_aligned_with_airflow"]:
          raise GateFail('THM-FLOW-04: 鳍片通道横拦气流，风阻暴增热阻翻数倍硬 FAIL')
  elif af["cooling_mode"] == "passive":
      if not af["fin_vertical_for_passive"]:
          raise GateFail('THM-FLOW-04: 被动对流鳍片横置，烟囱通道被切断硬 FAIL')
  ```
- **物理机理**：挤压铝散热片的鳍片通道是**定向风道**：气流平行鳍片时沿通道顺畅通过，全部鳍片表面参与换热；横拦 90° 时鳍片变成一堵堵墙，气流只能从鳍顶绕流，通道内近乎死区，等效热阻可暴增 2–3 倍◆（对应 Track C `THM-PIT-004`）。被动对流同理但驱动力更弱：烟囱效应要求空气沿鳍片通道**自下而上**连续爬升，鳍片横置等于把烟囱拦腰截断，自然对流回路直接失效★（机理）/◆（倍数）。针鳍/椭圆鳍（如 Luxeon Alpha 系列★）是全向设计不受此限，但创客常用的直鳍挤型占绝对多数，装配时必须核对鳍片走向与风扇出风方向一致；被动设计则把鳍片通道竖直放置并在上下留对流口（联动 THM-FLOW-01 被动条款）。
- **典型创客踩坑反例**：散热片随手一放，鳍片方向与 4010 出风垂直，风扇满速啸叫、散热片却烫手——转 90° 后同配置壳温直降 20 °C+◆；或被动散热盒平躺鳍片「好看」，烟囱效应归零，热源闷烧。
- **证据等级**：`E1_wiki_only`（鳍片定向换热机理为散热器厂商应用指南通行结论 ★；2–3 倍热阻恶化为公共契约工程经验值 ◆）

### `THM-FLOW-05`｜防手指格栅开孔与风扇供电隔离红线：单孔 ≤6 mm、开孔率 ≥0.55、禁挂 3.3V LDO

- **规则 ID**：`THM-FLOW-05`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if af["cooling_mode"] == "active_fan":
      if af["grille_hole_max_mm"] > 8.0:
          raise GateFail(f'THM-FLOW-05: 栅格单孔 {af["grille_hole_max_mm"]:.1f} mm > 8.0 mm，手指可触叶轮伤手硬 FAIL')
      if af["grille_hole_max_mm"] > 6.0:
          gate.warn(f'THM-FLOW-05: 栅格单孔 {af["grille_hole_max_mm"]:.1f} mm 落在 6-8 mm WARN 区，儿童手指风险')
      if af["grille_open_area_ratio"] < 0.45:
          raise GateFail(f'THM-FLOW-05: 格栅开孔率 {af["grille_open_area_ratio"]:.2f} < 0.45，憋风硬 FAIL')
      if af["grille_open_area_ratio"] < 0.55:
          gate.warn(f'THM-FLOW-05: 开孔率 {af["grille_open_area_ratio"]:.2f} 落在 0.45-0.55 WARN 区')
      if af["fan_on_mcu_3v3_ldo"]:
          raise GateFail('THM-FLOW-05: 风扇挂在 MCU 3.3V LDO 下游，拉垮主控供电硬 FAIL')
  ```
- **物理机理**：安全侧：外露风扇栅格要挡手指——通行机械安全口径以 Ø6 mm 探棒不可触及危险运动件为工程红线◆（>8 mm 儿童手指可伸入触及 7000–11000 rpm★ 的叶轮，切割伤）。风阻侧：开孔率 <0.45 时格栅自身就是 major 风阻（联动 THM-FLOW-01），蜂窝 Ø4.5 mm 孔、筋宽 1.1 mm 的正六角阵列开孔率 ≈0.58◆，是「防手指 + 不憋风」的平衡解（Track C 口径：孔径 ≤6 mm、开孔率 ≥58%）。供电侧：4010 启动浪涌可达额定 2–3 倍◆（136 mA 额定 → 300 mA+ 瞬态），XIAO 板载 3.3V LDO 余量仅百毫安级★，风扇一启动 LDO 跌压 → MCU 欠压复位 → 风扇停转 → 再启动，无限循环；风扇必须接独立 5V/12V 功率轨（MP1584 降压输出，复用主仓卡），与 MCU 共地不共 LDO。
- **典型创客踩坑反例**：为「颜值」把进风口做成 3 mm 宽细长条阵列（开孔率 0.35），风扇尖啸风量崩塌；或图省事把 5V 风扇焊到 XIAO 的 3V3 引脚，上电后串口日志刷 `Brownout detector was triggered` 无限重启。
- **证据等级**：`E1_wiki_only`（风扇额定电流/转速为数据手册直证 ★；6/8 mm、0.55/0.45 开孔率为公共契约工程经验阈值 ◆，正式合规按 IEC 62368-1 探棒试验）

---

## 3. 打印材料耐温、热隔离与电气防火安全红线（`THM-MAT-01` ~ `THM-MAT-05`）

### `THM-MAT-01`｜壳体材料 HDT/Tg 耐温裕量红线：局部最高温 ≤ HDT − 15 °C，禁 PLA 贴热源

- **规则 ID**：`THM-MAT-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  T_HDT_C = {"pla": 55.0, "petg": 70.0, "abs": 95.0, "asa": 95.0, "pc": 120.0, "aluminum": 200.0}
  m = es["enclosure_material"]
  if m not in T_HDT_C:
      raise GateFail(f'THM-MAT-01: 壳体材料 {m} 未登记 HDT，禁止静默 PASS')
  hdt = T_HDT_C[m]
  t = es["local_max_temp_c"]
  if t > hdt - 10.0:
      raise GateFail(f'THM-MAT-01: {m} 壳体局部 {t:.1f} C > HDT-10 = {hdt - 10.0:.1f} C，软化变形硬 FAIL')
  if t > hdt - 15.0:
      gate.warn(f'THM-MAT-01: {m} 壳体局部 {t:.1f} C 落在 HDT-15..HDT-10 WARN 区，蠕变风险')
  ```
- **物理机理**：FDM 打印件是非晶/半结晶聚合物：超过玻璃化转变温度 Tg 链段开始运动、模量断崖式下跌★；HDT（热变形温度，0.45 MPa 口径）是「带载软化」的工程判据★。但**长期受热远低于 HDT 也会蠕变**：持续应力下打印件在 HDT−20 °C 就可能缓慢下垂◆，且 FDM 层间结合面是弱点、受热后各向异性加剧◆。所以红线取 `HDT − 15 °C`（硬 FAIL 线 `HDT − 10`）◆。PLA 的 HDT 只有 ~55 °C★——70 °C 散热片直接贴 PLA 壳等于把壳放在软化点上烤，**高功率项目一律禁 PLA 贴热源**（退火 PLA 可提 HDT，但打印收缩变形不可控，红线表不认退火加成◆）。PETG（HDT ~70）是 20 W 级风冷壳的性价比下限；ABS/ASA（~95）适合热源近旁结构；PC（~120）用于加热台周边；铝壳按 200 °C 等效登记（实际受可触及温度 THM-TEMP-04 与周边塑料件约束）。
- **典型创客踩坑反例**：PLA 打印的大功率灯壳直接坐在 70 °C 散热片上，开机 10 分钟壳体软化下垂、风扇框变形卡死叶轮（对应 Track C `THM-PIT-001`）；或 PETG 壳局部贴着 85 °C 的 MOSFET 散热片，两周后螺钉柱蠕变松脱、散热片掉落。
- **证据等级**：`E1_wiki_only`（Tg/HDT 典型值为耗材厂商文档直证 ★；−15/−10 °C 裕量与契约 HDT 表为公共契约工程口径 ◆）

#### 附表 A-4｜常见 3D 打印材料 Tg / HDT 与安全连续工作温度速查（E1_wiki_only）

| 材料 | Tg 典型（★） | HDT（契约核算值★/◆） | 红线：局部最高温 ≤ HDT−15 | 硬 FAIL：> HDT−10 | 推荐安全连续工作温度◆ |
|---|---:|---:|---:|---:|---|
| PLA | 55–60 °C | **55 °C** | **≤ 40 °C** | > 45 °C | ≤ 40 °C（禁贴任何 >45 °C 热源） |
| PETG | 75–85 °C | **70 °C** | **≤ 55 °C** | > 60 °C | ≤ 55 °C（20 W 级风冷壳下限选材） |
| ABS | ~105 °C | **95 °C** | **≤ 80 °C** | > 85 °C | ≤ 80 °C（热源近旁结构件） |
| ASA | ~105 °C | **95 °C** | **≤ 80 °C** | > 85 °C | ≤ 80 °C（户外耐候版 ABS） |
| PC | 145–150 °C | **120 °C** | **≤ 105 °C** | > 110 °C | ≤ 105 °C（加热台/高温腔周边） |
| 铝（对照） | — | 200 °C（契约等效值◆） | ≤ 185 °C | > 190 °C | 受 THM-TEMP-04 可触及限值约束 |

> 备注：HDT 为 0.45 MPa 口径的契约统一核算值，各牌号/打印方向/退火状态实测有 ±10 °C 级离散◆；设计时按表取保守值，**到货打印试片做热台实测后才可升级证据等级**。Tg 与 HDT 不是同一指标：Tg 是链段运动起始（材料学），HDT 是带载变形（工程），本红线一律用 HDT。

### `THM-MAT-02`｜热源与塑料结构件热隔离红线：隔热柱 + 空气间隙 ≥3 mm

- **规则 ID**：`THM-MAT-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if es["enclosure_material"] != "aluminum" and es["local_max_temp_c"] > 60.0:
      if not es["thermal_standoff_declared"]:
          raise GateFail('THM-MAT-02: >60 C 热源固定于塑料件却未声明金属隔热柱/铜柱，热传导烤壳硬 FAIL')
      if es["air_gap_to_plastic_mm"] < 1.5:
          raise GateFail(f'THM-MAT-02: 热源距塑料件空气间隙 {es["air_gap_to_plastic_mm"]:.1f} mm < 1.5 mm 硬 FAIL')
      if es["air_gap_to_plastic_mm"] < 3.0:
          gate.warn(f'THM-MAT-02: 空气间隙 {es["air_gap_to_plastic_mm"]:.1f} mm 落在 1.5-3.0 mm WARN 区')
  ```
- **物理机理**：热源固定在塑料件上有两条传热路径：**固体传导**（螺钉/柱体）与**间隙对流+辐射**。普通 PLA/PETG 柱直接导热（~0.2 W/(m·K)◆）虽差，但接触面积大、持续加热，柱根塑料长期泡在热源温度里蠕变松脱；金属铜柱/不锈钢柱导热好但**细长比大、热阻集中在柱身**，配合上下塑料件之间的空气间隙（空气 ~0.026 W/(m·K)★ 是天然隔热层），把「热源→塑料」的等效热流压一个数量级◆。空气间隙 ≥3 mm 才能形成有效对流隔热层（<1.5 mm 时近似纯导热夹层，隔热效果崩塌◆）；间隙同时给热膨胀留了余地（联动 THM-MAT-05）。Track C 口径：M3 金属铜柱架空 + 5.0 mm 空气间隙◆。辐射侧：>80 °C 热源对正对塑料面有可观辐射加热◆，必要时加热源与塑料件之间加抛光铝箔反射屏。
- **典型创客踩坑反例**：COB 散热片直接用 M3 螺钉拧在 PETG 壳的一体打印柱上，柱根长期 75 °C，两周后螺纹蠕变滑牙、散热片连同灯板下垂；或散热片底面距壳底只有 1 mm「悬空」，热空气夹层把壳底烤出波浪纹。
- **证据等级**：`E1_wiki_only`（空气/塑料导热系数为物理直证 ★；60 °C 触发线、3.0/1.5 mm 间隙为公共契约工程经验阈值 ◆）

### `THM-MAT-03`｜热敏感器件避让红线：距热源 ≥20 mm 且严禁置于排风下风口

- **规则 ID**：`THM-MAT-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if es["sensitive_clearance_mm"] < 20.0:
      raise GateFail(f'THM-MAT-03: 热敏感器件距主热源 {es["sensitive_clearance_mm"]:.1f} mm < 20.0 mm 硬 FAIL')
  if es["temp_sensitive_in_exhaust"]:
      raise GateFail('THM-MAT-03: 锂电池/电解电容/环境传感器置于热源排风下风口，热风直烤硬 FAIL')
  ```
- **物理机理**：三类器件对温度最敏感：**锂电池**——长期 >45 °C 循环寿命显著折损、>60 °C SEI 膜分解加速产气鼓包，热失控起点远低于明火温度★（电池厂商应用口径）；**电解电容**——寿命服从「10 °C 减半」律：105 °C/2000 h 的电容在 65 °C 下寿命 ≈2000×2^((105−65)/10)=32000 h★，泡在 85 °C 排风里只剩 8000 h◆；**温湿度/气体环境传感器**——自身发热与外部热流都会污染读数（SHT/BME 类对局部温升 0.5 °C 都敏感★）。20 mm 是桌面尺度下「离热源一块散热片距离」的工程红线◆；更重要的是**风道拓扑**：排风口下游是整机最热的空气（进风+ΔT_air，THM-FLOW-02），把电池/电容放在下风口等于主动烘烤——布局时热敏感器件一律放**进风侧上游**，与热源分仓。
- **典型创客踩坑反例**：18650 电池仓贴着 COB 散热片下风口，夏天拍视频 1 小时后电池 55 °C+、半年鼓包顶裂壳体；或 SHT40 温湿度计放在灯板正上方 10 mm，读数永远比室温高 8 °C，「智能温控」全程误判。
- **证据等级**：`E1_wiki_only`（电容 10 °C 减半律与电池温度口径为厂商文档直证 ★；20 mm 净距为公共契约工程经验阈值 ◆）

### `THM-MAT-04`｜高功率硅胶线耐温红线：>2 A 或 >50 °C 区域须 ≥105 °C 耐温线，禁杜邦线

- **规则 ID**：`THM-MAT-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if es["max_continuous_current_a"] > 2.0 or es["local_max_temp_c"] > 50.0:
      if es["wire_temp_rating_c"] < 105.0:
          raise GateFail(f'THM-MAT-04: 高功率/高温回路导线耐温 {es["wire_temp_rating_c"]:.0f} C < 105 C 硬 FAIL')
  if es["dupont_in_high_power"]:
      raise GateFail('THM-MAT-04: 高功率回路使用普通 80 C 杜邦线，接触发热熔皮短路硬 FAIL')
  ```
- **物理机理**：导线绝缘皮耐温是硬上限：普通 PVC 电子线/杜邦线皮 ~80 °C★，而高功率回路的导线温度=环境温度+I²R 自热+端子接触电阻发热三项叠加◆。杜邦线的压接端子接触电阻可达 10–50 mΩ 量级◆，2 A 电流下单个端子发热 0.04–0.2 W，集中在几平方毫米的触点上——端子局部温升几十度，先熔绝缘皮再短路拉弧（对应 Track C `THM-PIT-005`）。硅胶线皮耐温 150–200 °C★（Track C 取 18 AWG/200 °C），且多股细铜丝柔软抗弯折；18 AWG 硅胶线载流 ~10 A 级◆，20 V/1.5 A 回路裕量充足。>2 A 或 >50 °C 环境任一触发即要求 ≥105 °C 耐温◆；端子侧用 XT30/焊接/螺钉端子替代杜邦插针（复用主仓 `conn-xt30u-pair` 卡）。
- **典型创客踩坑反例**：20 V/1.5 A 的 COB 供电用杜邦线飞线，拍摄中途端子发热熔皮、正负极搭碰短路，PD 电源保护关断整场拍摄中断；或 80 °C PVC 线贴着散热片走线，绝缘皮被烤硬开裂露铜。
- **证据等级**：`E1_wiki_only`（硅胶线/PVC 耐温为线材厂商规格直证 ★；2.0 A/50 °C 触发线与 105 °C 下限为公共契约工程阈值 ◆）

### `THM-MAT-05`｜热膨胀间隙与过流兜底保护红线：≥50 mm 散热片留隙 ≥0.4 mm、主输入须熔断/限流

- **规则 ID**：`THM-MAT-05`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  for h in spec["heat_sources"]:
      if h["heatsink_length_mm"] >= 50.0 and es["enclosure_material"] != "aluminum":
          if h["thermal_expansion_clearance_mm"] < 0.4:
              raise GateFail(f'THM-MAT-05: {h["name"]} 散热片长 {h["heatsink_length_mm"]:.0f} mm 嵌塑料壳，'
                             f'膨胀间隙 {h["thermal_expansion_clearance_mm"]:.2f} mm < 0.4 mm 硬 FAIL')
  if not es["input_fuse_or_current_limit"]:
      raise GateFail('THM-MAT-05: 高功率主输入未声明过流/熔断保护，短路起火无兜底硬 FAIL')
  ```
- **物理机理**：铝线膨胀系数 ~23×10⁻⁶/K★，PETG/ABS ~70–90×10⁻⁶/K◆——两者都膨胀但速率差 3–4 倍。50 mm 铝散热片从 25 °C 升到 85 °C 伸长 `50×23e-6×60 ≈ 0.069 mm`★，看似很小，但塑料壳在同一温升下变形更大且不均匀（FDM 各向异性◆），紧配腔体会在热循环中反复挤压→应力开裂→卡死风扇框。单边 ≥0.4 mm（Track C 取 0.6 mm◆）是覆盖「膨胀差 + 打印公差 ±0.2 mm + 装配公差」的工程留量◆。电气兜底：高功率主输入必须有**独立于固件**的过流保护——自恢复 PTC / 一次性熔断器 / PD 电源限流（CH224K 诱骗的 PD 口自带协议限流★，但电池直供 XT30 回路没有，必须加保险丝◆）。温度保险丝（THM-TEMP-05）防热失控、电流保险丝防短路起火，两者不可互相替代。
- **典型创客踩坑反例**：50×50 散热片按 0.05 mm 过盈「紧配」塞进 PETG 框，第一次热循环后框角开裂、第二次散热片翘起脱离灯板；或 XT30 电池直供 20 W 灯无任何保险丝，导线破皮短路瞬间电池放弧烧线束。
- **证据等级**：`E1_wiki_only`（铝/塑料膨胀系数为材料手册直证 ★；0.4 mm 留量与熔断要求为公共契约工程阈值 ◆）

---

## 4. 三路交接说明（Track A → Track B / Track C）

- **Track B（thermal_gate.py）**：本文件 15 个代码块的字段名、阈值、FAIL/WARN 分档即门禁实现基准；`airflow_derating` 缺省按 0.6、显式 0 或负值按 FAIL；任何被引用字段缺失一律 FAIL（防静默 PASS）。`THM-TEMP-01` 的摄氏绝对值口径为契约统一约定，严禁擅自改成开尔文。
- **Track C（20 W COB 标杆）**：附表 A-1 引脚映射（D0 测温 / D1 调光 / D3 风扇）、附表 A-3 的 4010 取 6.0 CFM、附表 A-4 的 PETG 红线 55 °C、三级过温阈值 65/75/85 °C 与本文件口径一致；标杆 PRD 的 15/15 覆盖矩阵按本文件规则 ID 对号。
- **器件卡**：8 张卡全部 `E1_wiki_only`，外形/孔位/风量/热阻均标「待到货复核」；紧配结构在升级 `E2_cad_verified` 前一律出可调公差方案。