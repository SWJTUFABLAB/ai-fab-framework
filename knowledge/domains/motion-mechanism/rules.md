# motion-mechanism 领域工程红线（Motion & Mechanism Domain Pack v0.1 · Wave 2-1 · Track A）

> 目标入库路径：`knowledge/domains/motion-mechanism/rules.md`。编号前缀为三路公共契约，**严禁擅自更改**。
> 本包为 Wave 2-1 领域包 `motion-mechanism`（舵机/步进/连杆与齿轮传动）的工程知识红线部分，与 `catalog/motion-mechanism/*.yaml` 下 8 张新增 COTS 器件卡配套（Track A 交付物 2）。

- **适用范围**：创客/课程项目中的微型舵机（ES08A / MG90S / MG996R）、步进电机（28BYJ-48 + ULN2003）、微型减速电机（N20）、FDM 渐开线齿轮副、连杆机构、轴承座与转轴、过轴线束与扫掠包络的结构与运动安全红线。
- **关联资产**：
  - COTS 器件卡（同包，8 张，目标入库 `catalog/motion-mechanism/`）：`servo-mg90s-metal-gear`、`servo-mg996r-standard`、`stepper-28byj48-5v`、`driver-uln2003-28byj48`、`motor-n20-micro-metal-gear`、`bearing-608zz-deep-groove`、`bearing-mr105zz-miniature`、`hardware-shaft-d5-m3-coupler`
  - 已有主仓器件卡（`catalog/seeed-cots/`，本包不重复）：`grove-servo-es08a`、`motor-1218-n20-worm`、`drv8833-2x6-module`、`hall-sensor-ss49e-to92`、`xiao-esp32c3`
  - 主仓器件卡规范：`scripts/validate_catalog.py`、`catalog/seeed-cots/RESEARCH-PROTOCOL.md`
- **单位与坐标系**：`mm`、`deg`、`kg·cm`（内部可同步核算 `N·m`，`1 kg·cm ≈ 0.0981 N·m`）、`A`、`N`、`uF`；角度以执行器输出轴为基准，逆时针为正。
- **证据等级（诚实声明）**：本包 15 条规则与 8 张器件卡一律为 `E1_wiki_only` / `E2_calc`——阈值来自原厂 Wiki / 数据手册文字与行业通行设计惯例，**未做任何实物台架卡尺复测或装机验证，严禁标注或推断为 `E3_physical_verified`**。凡涉及具体模块的外廓、孔位、花键齿数，入库字段均写明「待卡尺复核」；按 RESEARCH-PROTOCOL，`E1_wiki_only` 的器件只能做开放式 / 可调公差支架，不得直接出紧配腔体。
- **置信度标记**：`★` 数据手册直证 ｜ `◆` 行业通行设计惯例（E2 推导）｜ `▲` 安全红线（门禁 FAIL 级）。
- **机器校验约定**：每条规则给出可直接写入 Python `if` 语句的硬阈值表达式；门禁脚本建议按 `mech_gate.py` 命名，输入为结构 CAD / BOM / 电机驱动配置导出的 JSON 字段，见各规则的 `if` 代码块。缺失关键输入字段必须报 `FAIL`，禁止静默 PASS。

---

## 0. 硬规则速查总表（15 条）

| 规则 ID | 类别 | 硬阈值（摘要） | 证据等级 |
|---|---|---:|---|
| `MECH-TORQ-01` | 执行器扭矩 | `rated_torque_kgcm / load_torque_kgcm >= 2.0`（重力负载按 `L_max × m × g` 最坏水平力臂核算，步进失步边界同样 ≥2.0） | E1_datasheet + E2_calc |
| `MECH-TORQ-02` | 供电安全 | 并发堵转总电流 `<= 0.80 * supply_max_a`，防堵转拉塌 5V 使 MCU 复位 | E1_datasheet + E2_calc |
| `MECH-TORQ-03` | 供电安全 | 堵转 `> 300 mA` 执行器严禁 MCU 板载 LDO / USB 直供；须独立供电 + 共地 + `>= 220 uF` 储能电容 | E1_datasheet + E2_calc |
| `MECH-TORQ-04` | 执行器保护 | 非自锁传动承持续重力或存在硬限位时，须软限位 / 限位开关 / 电流检测 / 自锁蜗杆其一 | E1_datasheet + E2_calc |
| `MECH-TORQ-05` | 执行器安装 | FDM 安装耳壁厚 `>= 2.0 mm` 且 `>= 2` 颗螺钉；输出轴须 `spline` / `d_shaft_setscrew` / `keyed`，禁光轴纯胶粘 | E1_datasheet + E2_calc |
| `MECH-GEAR-01` | 齿轮几何 | FDM 模数 `module_mm >= 1.0`；齿数 `z >= 12`（12–16 WARN 根切，推荐 `>= 17`） | E2_calc |
| `MECH-GEAR-02` | 齿轮啮合 | `delta_a = actual - a_nom` 须在 `[0.10, 0.40] mm`；`< 0.08` 卡死 FAIL，`> 0.50` 跳齿 FAIL | E2_calc |
| `MECH-GEAR-03` | 齿轮强度 | 齿宽 `face_width_mm >= max(4.0, 3.0 * module_mm)`；轴向窜动 `[0.20, 0.60] mm` | E2_calc |
| `MECH-GEAR-04` | 轴承/转轴 | FDM 光轴滑配直径余量 `0.20–0.40 mm`；轴承压配过盈 `0.05–0.25 mm` 且外圈壁厚 `>= 2.4 mm` | E2_calc |
| `MECH-GEAR-05` | 传动比 | 单级传动比 `ratio <= 6.0`；禁金属小齿高冲击啮合壁厚 `< 4 mm` PLA 大齿 | E2_calc |
| `MECH-SWEEP-01` | 行程留边 | 工作角 `[min,max]` 严格落在物理可达角内且两端各留 `>= 5.0°` | E1_datasheet + E2_calc |
| `MECH-SWEEP-02` | 扫掠干涉 | 全行程最小净距 `>= 1.5 mm`；`< 1.0 mm` 硬 FAIL，`1.0–1.5 mm` WARN | E2_calc |
| `MECH-SWEEP-03` | 连杆机构 | 四杆须闭环可达且全行程最小传动角 `>= 30.0°`；`< 25.0°` 死点 FAIL | E2_calc |
| `MECH-SWEEP-04` | 悬臂支撑 | 跨度 `> 35.0 mm` 或径向载荷 `> 1.5 N` 须副轴轴承双端支撑 `dual_support == true` | E2_calc |
| `MECH-SWEEP-05` | 线束安全 | 非滑环旋转关节单向转角 `<= 270°`；松弛 `>= 15.0 mm`；弯曲半径 `>= 8.0 mm` | E2_calc |

---

## 1. 执行器扭矩与供电红线（`MECH-TORQ-01` ~ `MECH-TORQ-05`）

### `MECH-TORQ-01`｜扭矩安全系数 ≥2.0：按最坏水平力臂核算，不按“平均力矩”

- **规则 ID**：`MECH-TORQ-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  G = 9.81  # m/s^2；m 单位 kg、L 单位 cm 时负载扭矩 kg·cm = m * G * 0.10197 * L_cm
  def gravity_torque_kgcm(mass_kg, lever_arm_cm):       # 最坏情况：力臂取水平、载荷取最远
      return mass_kg * G * 0.10197 * lever_arm_cm        # ≈ m(kg) × L(cm)
  load = gravity_torque_kgcm(m, L_max_cm)                # 尖峰取水平力臂最坏值，禁止取平均/竖直值
  for act in actuators:
      sf = act.rated_torque_kgcm / max(act.load_torque_kgcm, load, 1e-9)
      if sf < 2.0:
          raise GateFail(f"MECH-TORQ-01: {act.name} 扭矩安全系数 {sf:.2f} < 2.0")
      if act.type == "stepper" and act.missed_step_boundary_sf < 2.0:
          raise GateFail(f"MECH-TORQ-01: {act.name} 步进失步边界安全系数 < 2.0")
  # 舵机堵转扭矩是“输出轴锁死才给得到”的峰值，动态工作扭矩应再降额到 50%~70%
  ```
- **物理机理**：舵机铭牌的“堵转扭矩”是在输出轴完全锁死、电机满电流时测得的峰值，动态带载时舵机内部还要留出速度裕量与齿轮回差，实用扭矩只有堵转值的 50%~70%<sup>◆</sup>。负载扭矩必须按“最坏水平力臂”核算：同一条机械臂竖直朝下时负载几乎不产生扭矩，一旦转到水平位置力臂最大、扭矩最大，若按“平均值”或“竖直位”设计，转到水平瞬间就会失步/堵转。步进电机没有“堵转”概念，超载表现为**失步**（丢步），位置彻底不可信，所以失步边界同样要留 ≥2.0 安全系数。
- **典型创客踩坑反例**：用 1.8 kg·cm 的 MG90S 直接驱动 200 g 载荷、15 cm 力臂的云台（负载扭矩 ≈ 0.2×15 = 3.0 kg·cm，安全系数只有 0.6），水平位直接堵转啸叫；或按“臂竖直时力矩≈0”设计，调试时把机构转到水平位就失步；或给 MG996R 按 11 kg·cm 铭牌算“还有 5 倍余量”，忽略堵转值只是锁死峰值、动态可用扭矩远低于此。
- **证据等级**：E1_datasheet（MG90S / MG996R 堵转扭矩铭牌）+ E2_calc（重力力臂与降额推导）。

#### 附表 A｜常见创客执行器速查表（E1_datasheet / E1_wiki_only，本包 `MECH-TORQ-01/02` 共用）

| 器件 | 额定电压 | 堵转扭矩 | 堵转/峰值电流 | 门禁预算提示 |
|---|---|---|---|---|
| EMAX ES08A II（9g 塑料齿） | 4.8–6.0 V | ≈1.5–1.8 kg·cm | ≈0.65 A | 扭矩安全系数按 ≤1.5 kg·cm 起算 |
| Tower Pro MG90S（13.4g 金属齿） | 4.8–6.0 V | 1.8 kg·cm @4.8V / 2.2 kg·cm @6.0V | ≈0.75 A | 峰值按 0.75 A 计入 5V 轨预算 |
| Tower Pro MG996R（55g 金属齿） | 4.8–6.6 V | 9.4 kg·cm @4.8V / 11 kg·cm @6.0V | ≈1.4 A（原厂）~2.5 A（保守） | **必须独立供电**，峰值按 2.5 A 计 |
| 28BYJ-48（5V，1:64 减速步进） | 5 V（5–12 V 可用） | 保持/堵转 ≈0.25–0.35 kg·cm（减速输出） | ≈0.16 A/相（线圈 ~50 Ω） | 失步边界 ≥2.0；低速才给得出扭矩 |
| N20 微型金属减速电机 | 3–12 V（6 V typ） | 0.5–2.6 kg·cm（依减速比） | ≈0.67–0.98 A（依减速比） | 减速比越大扭矩越大、转速越低 |

> 注：堵转电流各厂商标注差异很大（尤其 MG996R 原厂 1.4 A vs 市面 2.5 A），门禁预算一律取区间上限，避免 5V 轨被堵转拉塌。上表数据来自本包器件卡对应一手源，未经台架实测（无 E3）。

### `MECH-TORQ-02`｜并发堵转总电流 ≤ 0.8× 电源额定：防堵转拉塌 5V 导致 MCU 复位

- **规则 ID**：`MECH-TORQ-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  i_stall_sum = sum(a.stall_current_a for a in actuators if a.may_stall_concurrently)
  if i_stall_sum > 0.80 * power_rail.supply_max_a:
      raise GateFail(f"MECH-TORQ-02: 并发堵转 {i_stall_sum:.2f}A > 0.8×{power_rail.supply_max_a}A")
  # 多执行器“可能同时顶死”的集合按并发计，不按“平均只动一个”侥幸计
  ```
- **物理机理**：舵机/有刷电机堵转时电流数倍于空载（MG996R 堵转可达 2 A+），多个执行器同时顶死（如双轴云台两端同时撞限位）会把供电轨瞬间拉到很低。5V 轨一旦跌破 MCU 欠压复位阈值（典型 2.6–2.8 V），主控重启，重启后执行器又回到堵转位 → 复位循环。留 20% 裕量（`≤0.8×额定`）覆盖线阻压降、连接器接触电阻与电源瞬态跌落。
- **典型创客踩坑反例**：用一块 5V/2A 充电头同时带 2×MG996R（并发堵转可达 4–5 A），一撞限位整块板重启；或给 3 个 MG90S 配 5V/1A 电源“正常摆动没问题”，两个同时堵转就拉塌；或用细杜邦线给舵机供电，堵转时线阻把 5V 压到 4V 以下。
- **证据等级**：E1_datasheet（各执行器堵转电流）+ E2_calc（0.8× 降额与轨压塌陷模型）。

### `MECH-TORQ-03`｜执行器电源轨与 MCU 隔离：堵转 >300 mA 严禁板载 LDO / USB 直供

- **规则 ID**：`MECH-TORQ-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  STALL_ISOLATION_THRESHOLD_A = 0.300
  BULK_CAP_MIN_UF = 220
  for act in actuators:
      if act.stall_current_a > STALL_ISOLATION_THRESHOLD_A and act.powered_from_mcu_rail:
          raise GateFail(f"MECH-TORQ-03: {act.name} 堵转 {act.stall_current_a}A > 0.3A 却从 MCU 轨取电")
  if not power_rail.common_ground:
      raise GateFail("MECH-TORQ-03: 独立执行器电源与 MCU 未共地")
  if power_rail.bulk_cap_uf < BULK_CAP_MIN_UF:
      raise GateFail("MECH-TORQ-03: 执行器电源轨缺 >=220uF 储能电容")
  ```
- **物理机理**：开发板（XIAO / Arduino）板载 5V 与 3.3V 来自一个小 LDO，输出能力有限（XIAO ESP32C3 的 5V 经 USB 直通、3.3V 由板载稳压器输出），舵机一动/一堵，瞬间大电流要么拉塌 LDO、要么从 USB 数据口抽取超出 VBUS 设计值的电流，导致 USB 口保护或 MCU 复位。堵转电流 >300 mA 的执行器必须走独立电源轨（电池/独立适配器直供），只与 MCU **共地**；并在执行器供电轨就近并 `≥220 µF` 电解储能电容吸收启动/堵转浪涌。ES08A（~0.65 A）与 MG90S（~0.75 A）虽小，也已超过 300 mA 门槛，**同样禁止从 MCU 5V 直取**。
- **典型创客踩坑反例**：MG90S 的电源线直接插 XIAO 的 5V 排针，舵机一转 ESP32 反复重启、被当成“程序 bug”；或把 2×MG996R 接在 Arduino 的 5V 脚，USB 口过流保护、串口消失；或独立供电却不共地，舵机接到 PWM 信号后乱跳不动作。
- **证据等级**：E1_datasheet（执行器堵转电流、MCU 板载稳压输出能力）+ E2_calc（储能电容取值与轨隔离推导）。

### `MECH-TORQ-04`｜堵转与硬限位保护策略：非自锁传动承持续重力或存在硬限位必须声明保护

- **规则 ID**：`MECH-TORQ-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  VALID_PROTECTIONS = {"soft_limit", "limit_switch", "current_sense", "self_locking"}
  for act in actuators:
      sustained_gravity = act.sustained_gravity_load  # 停机后仍持续承受重力/弹簧等回位力矩
      has_hard_stop = act.has_mechanical_hard_limit
      if (sustained_gravity or has_hard_stop) and act.stall_protection not in VALID_PROTECTIONS:
          raise GateFail(f"MECH-TORQ-04: {act.name} 持续重力/硬限位却无堵转保护策略")
      if act.stall_protection == "none":
          raise GateFail(f"MECH-TORQ-04: {act.name} 未声明任何堵转/限位保护")
      if act.stall_protection == "self_locking" and not act.self_locking:
          raise GateFail(f"MECH-TORQ-04: {act.name} 声明自锁但传动非自锁蜗杆")
  ```
- **物理机理**：堵转是舵机烧齿/烧驱动、步进丢步失位的头号原因。四类保护各有适用场景：**软限位**（固件把工作角钳制在物理可达角内，最便宜但依赖固件正确）；**限位开关**（机械硬触点在行程端点前断使能，独立于固件最可靠）；**电流检测**（驱动芯片/采样电阻监测堵转电流超限即断，通用性最好）；**自锁蜗杆**（蜗杆传动反向不可驱动，停机后不回落，天然无持续重力回位）。持续承受重力的机构（如垂直翻转门）若用的是普通齿轮/直连舵机，停机后重力会反向拽着电机，长时间堵转烧掉。
- **典型创客踩坑反例**：把“0°–180°”直接写进 MG90S 的固件，个体零点漂移让输出轴顶死内部限位块持续堵转烧齿；垂直翻转机构用普通齿轮、断电后被重力拽回，齿轮箱长期受力磨损扫齿；只做软件限位不做任何硬件/电流后备，固件一旦跑飞就顶死。
- **证据等级**：E1_datasheet（舵机/蜗杆规格）+ E2_calc（持续重力回位与堵转失效模式推导）。

### `MECH-TORQ-05`｜安装耳壁厚 ≥2.0 mm + 防转螺钉；输出轴禁光轴纯胶粘

- **规则 ID**：`MECH-TORQ-05`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  VALID_COUPLINGS = {"spline", "d_shaft_setscrew", "keyed"}
  for act in actuators:
      if act.mount_wall_mm < 2.0:
          raise GateFail(f"MECH-TORQ-05: {act.name} 安装耳壁厚 {act.mount_wall_mm}mm < 2.0mm")
      if act.mount_screw_count < 2:
          raise GateFail(f"MECH-TORQ-05: {act.name} 安装螺钉 < 2 颗，无法防转动")
      if act.shaft_coupling not in VALID_COUPLINGS:
          raise GateFail(f"MECH-TORQ-05: {act.name} 输出轴连接 {act.shaft_coupling} 为光轴纯胶粘，禁止传扭")
  ```
- **物理机理**：FDM 安装耳/固定座是力矩从执行器传到结构的路径，壁厚 <2.0 mm 时打印层间抗拉不足，堵转/冲击下耳片直接断裂；≥2 颗螺钉才能锁住执行器本体的回转自由度（单颗螺钉会让执行器绕该螺钉打转）。输出轴是扭矩传递的最终接口：花键（spline）/ D 轴顶丝（d_shaft_setscrew）/ 键（keyed）都能在光圆轴上形成确定的切向锁紧；**光圆轴 + 纯胶粘**的胶层剪切强度在峰值扭矩下必然打滑，且一旦打滑就永久失效。
- **典型创客踩坑反例**：MG996R 安装耳壁厚只留 1.5 mm，堵转时耳片齐根断裂；输出轴用光圆轴直接 502 粘一个 3D 打印摇臂，转两下就打滑，越粘越滑；只上一颗 M2 螺钉固定舵机，高扭矩下整机绕螺钉转动、扫齿。
- **证据等级**：E1_datasheet（花键/D 轴规格）+ E2_calc（FDM 层间抗拉与胶层剪切强度推导）。

---

## 2. 渐开线齿轮与 FDM 公差红线（`MECH-GEAR-01` ~ `MECH-GEAR-05`）

### `MECH-GEAR-01`｜FDM 最小模数 ≥1.0 mm、最小齿数 z ≥12（推荐 ≥17）

- **规则 ID**：`MECH-GEAR-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  MODULE_MIN = 1.0
  Z_MIN, Z_RECOMMENDED = 12, 17
  for g in gear_pairs:
      if g.module_mm < MODULE_MIN:
          raise GateFail(f"MECH-GEAR-01: 模数 {g.module_mm}mm < 1.0mm（0.4mm 喷嘴打印不出可用齿）")
      for z in (g.z1, g.z2):
          if z < Z_MIN:
              raise GateFail(f"MECH-GEAR-01: 齿数 {z} < 12，无法啮合")
          if Z_MIN <= z < Z_RECOMMENDED:
              gate.warn(f"MECH-GEAR-01: 齿数 {z} 在 12–16，标准 20° 压力角未变位存在轻微根切")
  ```
- **物理机理**：0.4 mm 喷嘴的 FDM 最小可靠挤出线宽约 0.4 mm，齿槽在分度圆附近的渐开线轮廓需要至少几个挤出层宽来成形；模数 <1.0 mm 时齿顶到齿根的槽宽挤不出、齿尖塌陷粘连，啮合要么卡死要么跳齿<sup>◆</sup>。标准 20° 压力角、未变位的外齿轮齿数 <17 时发生根切（齿根被刀具/等效齿形切除），12–16 只是轻微根切尚可传轻载（WARN），<12 齿廓强度与啮合连续性彻底崩坏。小齿轮若要 <17 齿应改正变位或改 25° 压力角。
- **典型创客踩坑反例**：为省空间把模数降到 0.6 mm 打印 3D 齿轮，打出来齿是糊的、装上转不动；或直接用 8 齿小齿轮配大齿，齿根薄如纸、一受力就崩齿；或照搬金属齿轮的 0.5 模数参数，FDM 打印后全部报废。
- **证据等级**：E2_calc（0.4 mm 喷嘴成形极限与 20° 压力角根切理论）。

### `MECH-GEAR-02`｜啮合中心距与 FDM 侧隙补偿：`delta_a` 必须在 [0.10, 0.40] mm

- **规则 ID**：`MECH-GEAR-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  def a_nom(m, z1, z2, mesh):
      return m * (z1 + z2) / 2 if mesh == "external" else m * abs(z2 - z1) / 2
  for g in gear_pairs:
      an = a_nom(g.module_mm, g.z1, g.z2, g.mesh_type)
      delta_a = g.actual_center_dist_mm - an
      if delta_a < 0.08:
          raise GateFail(f"MECH-GEAR-02: {g.name} 中心距侧隙 {delta_a:.3f}mm < 0.08mm，FDM 咬死")
      if delta_a > 0.50:
          raise GateFail(f"MECH-GEAR-02: {g.name} 中心距侧隙 {delta_a:.3f}mm > 0.50mm，跳齿风险")
      if not (0.10 <= delta_a <= 0.40):
          gate.warn(f"MECH-GEAR-02: {g.name} 侧隙 {delta_a:.3f}mm 不在推荐 [0.10,0.40]mm")
  ```
- **物理机理**：FDM 打印的齿面存在 ±0.1 mm 级挤出波动与收缩，若按理论中心距 `a_nom = m·(z1+z2)/2` 打 0 侧隙，两轮装上后齿面被挤出误差“撑死”卡死；侧隙太大则齿面脱离、大负载/换向时跳齿打滑。补偿办法是实取中心距比理论值**大 0.10–0.40 mm**（即 `delta_a` 落在该区间），把打印误差“吃掉”并留出润滑/热膨胀余量；<0.08 mm 大概率卡死、>0.50 mm 大概率跳齿，都属硬 FAIL。
- **0.4 mm 喷嘴 FDM 渐开线齿轮打印建议（E2_calc）**：
  - **推荐模数**：`m ≥ 1.0 mm`（小型表盘/指针传动 1.0–1.5 mm 常用；空间允许优先 1.5 mm）。
  - **侧隙补偿**：实取中心距 = 理论中心距 + `0.15–0.25 mm`（取 0.25 mm 是含 0.4 mm 喷嘴挤出波动的稳妥值），单轮也可用“齿厚减薄（Backlash 缩齿）”等效补偿。
  - **打印方向**：齿轮**平放打印**（齿顶/齿根沿 Z 轴分层、齿廓在 XY 平面成形），避免把齿侧朝上立打——立打会让渐开线齿面出现层纹台阶、啮合面粗糙；中心孔沿 Z 向打印以保证与轴同心，孔壁按 `MECH-GEAR-04` 留 0.20–0.40 mm 滑配余量或打后铰孔。
- **典型创客踩坑反例**：按公式算出的 36.0 mm 理论中心距直接打两孔，装上齿轮咬死转不动；或怕卡死把中心距拉到 +0.8 mm，轻载能转、一换向就跳齿丢角度；或齿轮立起来打印，齿面全是层纹、啮合噪音大且齿面快速磨损。
- **证据等级**：E2_calc（理论中心距公式 + FDM 挤出/收缩误差补偿推导）。

### `MECH-GEAR-03`｜齿宽 ≥ max(4.0, 3.0×m)、轴向窜动 [0.20, 0.60] mm

- **规则 ID**：`MECH-GEAR-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  AXIAL_PLAY_MIN, AXIAL_PLAY_MAX = 0.20, 0.60
  for g in gear_pairs:
      if g.face_width_mm < max(4.0, 3.0 * g.module_mm):
          raise GateFail(f"MECH-GEAR-03: {g.name} 齿宽 {g.face_width_mm}mm 不足（需 >= {max(4.0, 3.0*g.module_mm)}mm）")
      if not g.axial_retention:
          raise GateFail(f"MECH-GEAR-03: {g.name} 未声明轴向限位")
      if not (AXIAL_PLAY_MIN <= g.axial_play_mm <= AXIAL_PLAY_MAX):
          raise GateFail(f"MECH-GEAR-03: {g.name} 轴向窜动 {g.axial_play_mm}mm 不在 [0.20,0.60]mm")
  ```
- **物理机理**：齿宽决定齿面接触面积与抗弯强度，太窄（<4.0 mm 或 <3×模数）时齿根受弯应力大、齿面压强高，FDM 层间最易崩齿<sup>◆</sup>。齿轮在轴上必须做轴向限位（卡簧/轴肩/挡圈/紧定螺钉），否则运转时沿轴窜动、啮合区偏移到齿宽外产生偏载；轴向窜动间隙留 0.20–0.60 mm 是为打印收缩与装配留的容差——小于 0.20 mm 容易被打印毛刺/收缩卡住，大于 0.60 mm 窜动量过大、啮合不稳定。
- **典型创客踩坑反例**：齿宽只做 2 mm 的小齿轮带大齿，加载后齿根直接崩断；齿轮轴没做任何轴向限位，一转起来齿轮沿轴滑动、齿面只有一半接触、很快磨偏；轴向间隙留 0 使齿轮被打印毛刺卡死，或留 1.5 mm 导致窜动打齿。
- **证据等级**：E2_calc（齿根弯曲/齿面压强与 FDM 轴向容差推导）。

### `MECH-GEAR-04`｜轴承座与转轴配合公差：滑配余量 0.20–0.40 mm、轴承压配 0.05–0.25 mm

- **规则 ID**：`MECH-GEAR-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  SLIDE_CLEAR_MIN, SLIDE_CLEAR_MAX = 0.20, 0.40   # mm，光轴滑配直径余量（孔 - 轴）
  PRESS_MIN, PRESS_MAX = 0.05, 0.25               # mm，轴承压配过盈（外径 - 孔）
  HOUSING_WALL_MIN = 2.4
  for b in bearings_and_shafts:
      if b.fit_type == "fdm_shaft_slide":
          clr = b.hole_d_mm - b.nominal_d_mm
          if not (SLIDE_CLEAR_MIN <= clr <= SLIDE_CLEAR_MAX):
              raise GateFail(f"MECH-GEAR-04: 光轴滑配直径余量 {clr:.2f}mm 不在 [0.20,0.40]mm")
      elif b.fit_type == "bearing_press":
          interference = b.nominal_d_mm - b.hole_d_mm   # 孔小于轴承外径为过盈
          if not (PRESS_MIN <= interference <= PRESS_MAX):
              raise GateFail(f"MECH-GEAR-04: 轴承压配过盈 {interference:.2f}mm 不在 [0.05,0.25]mm")
          if b.housing_wall_mm < HOUSING_WALL_MIN:
              raise GateFail(f"MECH-GEAR-04: 轴承座外圈壁厚 {b.housing_wall_mm}mm < 2.4mm")
  ```
- **物理机理**：FDM 光轴滑配（转轴在打印孔里转动）需要把孔做得比轴大 0.20–0.40 mm（直径余量）——太小被收缩/毛刺卡死，太大晃动、齿轮中心距漂移。嵌入 608ZZ / MR105ZZ 轴承时，把轴承座孔做成比轴承外径**小 0.05–0.25 mm**（过盈压配）使外圈被稳定抱住、不松动打滑；同时外圈壁厚 ≥2.4 mm 才能在压配环向应力下不撑裂<sup>◆</sup>。注意 PLA 冷压过盈超过 ~0.15 mm 极易开裂：0.05–0.10 mm 可直接冷压滑入、0.15–0.25 mm 需**加热打印件再压入**或改“滑配 + 轴向止口 + 压盖”的等效方案。
- **典型创客踩坑反例**：转轴孔按轴径 1:1 打，装进去卡死、强行压入后转不动；轴承孔做成与 22 mm 外径一样大，轴承松动打转、外圈磨 PLAC；或压配过盈做到 0.3 mm 冷压，PLA 轴承座当场开裂；或轴承座壁厚只留 1.5 mm，压入时座壁被撑裂。
- **证据等级**：E2_calc（FDM 收缩公差与环向压配应力推导；未实测，待卡尺复核）。

### `MECH-GEAR-05`｜单级传动比 ≤6.0、齿面匹配红线

- **规则 ID**：`MECH-GEAR-05`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  RATIO_MAX = 6.0
  PLA_THIN_GEAR_WALL = 4.0   # mm，薄壁 PLA 大齿禁止与金属小齿高冲击啮合
  for g in gear_pairs:
      ratio = max(g.z1, g.z2) / min(g.z1, g.z2)
      if ratio > RATIO_MAX:
          raise GateFail(f"MECH-GEAR-05: 单级传动比 {ratio:.1f} > 6.0，须改两级或蜗杆")
      if (g.pinion_material == "metal" and g.gear_material in ("PLA",) 
          and g.gear_wall_mm < PLA_THIN_GEAR_WALL and g.impact_type == "high"):
          raise GateFail(f"MECH-GEAR-05: 金属小齿高冲击啮合壁厚 <4mm PLA 大齿")
  ```
- **物理机理**：单级圆柱齿轮传动比受小齿轮齿数与结构尺寸限制，超过 ~6 时小齿轮过小（根切/强度崩坏）、大齿轮过大（包络臃肿），应拆成两级或改蜗杆。金属小齿轮硬度远高于 PLA，若直接高冲击（启停/换向/载荷突变）啮合壁厚 <4 mm 的 PLA 大齿，冲击力集中在少数齿面，PLA 齿瞬间被啃掉/崩齿<sup>◆</sup>；要么把 PLA 大齿做厚（≥4 mm）、要么小齿轮也改打印/尼龙、要么降冲击。
- **典型创客踩坑反例**：想用 8:64 一级实现 8 倍减速，小齿 8 齿直接根切+崩齿，只能改 8:20×20:64 两级；或用金属电机小齿轮直接啃 2 mm 壁厚的 PLA 大齿盘，第一次带载启动就把大齿啃平一圈；或高速电机直接接大传动比齿轮，启动冲击反复打齿。
- **证据等级**：E2_calc（传动比拆分与齿面硬度/冲击匹配推导）。

---

## 3. 行程、连杆与扫掠红线（`MECH-SWEEP-01` ~ `MECH-SWEEP-05`）

### `MECH-SWEEP-01`｜执行器工作角留边：两端各留 ≥5.0°

- **规则 ID**：`MECH-SWEEP-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  MARGIN_DEG = 5.0
  for act in actuators:
      if not (act.phys_min_deg + MARGIN_DEG <= act.work_min_deg
              and act.work_max_deg <= act.phys_max_deg - MARGIN_DEG):
          raise GateFail(f"MECH-SWEEP-01: {act.name} 工作角未在物理可达角内留 >=5° 边")
  ```
- **物理机理**：舵机的物理可达角（典型 180° 类）在两端受内部机械限位块约束，而不同批次的零点有 ±2–3° 漂移、不同脉宽标定也有偏差；若固件把工作角直接写到物理极限附近，某次零点漂移就会让输出轴顶死限位块持续堵转（见 `MECH-TORQ-04`）。在物理可达角两端各留 ≥5.0° 裕量，把这批漂移与标定误差“包住”。
- **典型创客踩坑反例**：固件直接 `write(0); write(180)`，个别舵机在 0° 处顶死限位块嗡嗡啸叫、齿箱发热烧齿；或换了一块同型号舵机后零点偏 3°，原本能到位的机构突然卡在端点；或步进电机行程按理论满格配置，未留失步回零余量。
- **证据等级**：E1_datasheet（舵机物理可达角与零点漂移）+ E2_calc（留边裕量推导）。

### `MECH-SWEEP-02`｜全行程扫掠包络零干涉：最小净距 ≥1.5 mm

- **规则 ID**：`MECH-SWEEP-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  CLEAR_MIN, CLEAR_FAIL, CLEAR_WARN = 1.5, 1.0, 1.5
  for pair in sweep_pairs():           # 运动件 × 固定壳体 / 运动件 × 运动件
      d = min_clearance_over_full_sweep(pair)
      if d < CLEAR_FAIL:
          raise GateFail(f"MECH-SWEEP-02: {pair.name} 全行程最小净距 {d:.2f}mm < 1.0mm")
      if CLEAR_FAIL <= d < CLEAR_WARN:
          gate.warn(f"MECH-SWEEP-02: {pair.name} 净距 {d:.2f}mm 在 1.0–1.5mm，打印误差下可能干涉")
  ```
- **物理机理**：运动件在**全行程任意中间位姿**都要与固定壳体及其他运动件保持净距——只校“两端极限位”会漏掉中段扫出的包络（如四杆连杆中段的耦合点轨迹）。FDM 打印有 ±0.3 mm 级误差，最小净距留 ≥1.5 mm 才能吸收误差与振动变形；1.0–1.5 mm 属于“图纸上过得去、打出来可能刮擦”的 WARN 区，<1.0 mm 必然刮擦卡死。
- **典型创客踩坑反例**：只验证云台俯仰 0° 与 90° 两端不碰，转到 45° 时摇臂凸台与外壳擦碰；或连杆扫掠包络与固定螺柱净距图纸上 0.8 mm“应该不碰”，打印后层纹毛刺直接卡住；或两个运动件各自不碰壳体、却在中段互相刮擦。
- **证据等级**：E2_calc（扫掠包络 + FDM 误差叠加推导）。

### `MECH-SWEEP-03`｜四杆连杆闭环可达性与最小传动角 ≥30.0°

- **规则 ID**：`MECH-SWEEP-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  TRANSMISSION_MIN, TRANSMISSION_FAIL = 30.0, 25.0
  for link in linkages:
      if link.type != "four_bar":
          continue
      if not grashof_closable(link):     # 三角形/杆长闭环可达条件（最长杆 <= 其余三杆之和）
          raise GateFail(f"MECH-SWEEP-03: {link.name} 杆长不满足闭环可达")
      t_min = min_transmission_angle_over_sweep(link)   # 全行程解析采样
      if t_min < TRANSMISSION_FAIL:
          raise GateFail(f"MECH-SWEEP-03: {link.name} 最小传动角 {t_min:.1f}° < 25°，死点自锁")
      if TRANSMISSION_FAIL <= t_min < TRANSMISSION_MIN:
          gate.warn(f"MECH-SWEEP-03: {link.name} 最小传动角 {t_min:.1f}° < 30°，效率低/易自锁")
  ```
- **物理机理**：四杆机构的“传动角”是连杆与从动摇杆在铰点处的夹角，反映驱动力沿输出杆有效分量的比例；传动角越接近 90° 效率越高、越接近 0° 越接近死点（机构自锁，舵机大力硬顶会掰断连杆或烧电机）。闭环可达要求任意“最长杆 ≤ 其余三杆之和”，否则机构根本装不成闭环。全行程最小传动角 ≥30° 是稳定工作的下限，<25° 进入死点邻域硬 FAIL。
- **典型创客踩坑反例**：四杆杆长随意取，摇到某角度传动角跌破 20°，机构顶死、舵机堵转掰断连杆；或杆长不满足闭环条件，装配时最后一根连杆硬掰才装上、一转就散；或只看初始位传动角达标，忽略全行程中段的死点。
- **证据等级**：E2_calc（四杆闭环条件与传动角解析几何推导）。

### `MECH-SWEEP-04`｜悬臂轴双端支撑：跨度 >35 mm 或径向载荷 >1.5 N 须副轴轴承

- **规则 ID**：`MECH-SWEEP-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  SPAN_MAX, LOAD_MAX = 35.0, 1.5
  for act in actuators:
      if (act.cantilever_span_mm > SPAN_MAX or act.radial_load_n > LOAD_MAX) and not act.dual_support:
          raise GateFail(f"MECH-SWEEP-04: {act.name} 悬臂跨度 {act.cantilever_span_mm}mm/载荷 {act.radial_load_n}N 须双端支撑")
  ```
- **物理机理**：舵机输出轴是悬臂梁，载荷越远弯矩越大，全部弯矩由舵机那颗轴 + 单侧塑料轴承座吃下。跨度 >35 mm 或径向载荷 >1.5 N 时，悬臂弯矩会使舵机轴晃动量级上升、单侧座磨损，长时间运行后轴晃甚至扫齿<sup>◆</sup>。解法是在对侧加一颗副轴轴承（如 MR105ZZ）形成**双端支撑**，把弯矩分散到两端、舵机只出扭矩不出弯矩。
- **典型创客踩坑反例**：44 mm 跨度的俯仰云台只靠 MG90S 单轴支撑，跑几分钟轴就晃、齿轮扫齿；或把较重载荷（相机/激光头）装在长杆远端，舵机轴偏磨、回差越来越大；或以为“MG996R 扭矩大就扛得住弯矩”，忽略了弯矩走的是轴承不是电机。
- **证据等级**：E2_calc（悬臂梁弯矩模型与轴承双端支撑推导）。

### `MECH-SWEEP-05`｜过轴线束防绞断：单向转角 ≤270°、松弛 ≥15 mm、弯曲半径 ≥8 mm

- **规则 ID**：`MECH-SWEEP-05`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  ROT_MAX, SLACK_MIN, BEND_R_MIN = 270.0, 15.0, 8.0
  for c in cable_passages:
      if not c.slip_ring and c.max_rotation_deg > ROT_MAX:
          raise GateFail(f"MECH-SWEEP-05: {c.name} 无滑环却单向转角 {c.max_rotation_deg}° > 270°")
      if c.slack_mm < SLACK_MIN:
          raise GateFail(f"MECH-SWEEP-05: {c.name} 松弛余量 {c.slack_mm}mm < 15mm")
      if c.min_bend_radius_mm < BEND_R_MIN:
          raise GateFail(f"MECH-SWEEP-05: {c.name} 最小弯曲半径 {c.min_bend_radius_mm}mm < 8mm")
  ```
- **物理机理**：线束穿过旋转关节时，无滑环的关节每转一圈线就绕一次，反复正反转会让线在根部扭绞疲劳断股，最终短路或断路<sup>◆</sup>。三类约束缺一不可：非滑环关节**单向最大转角 ≤270°**（避免超过一整圈把线扭死，360° 连续旋转必须上导电滑环或做无线供电）；过轴段留 **≥15 mm 松弛**吸收旋转带来的绕线位移；最小弯曲半径 **≥8 mm** 避免铜丝在急弯处疲劳折断。
- **典型创客踩坑反例**：舵机排线贴着输出轴走、没留松弛，转几百次后根部铜丝绞断短路；或软件让关节连续 360° 转却没装滑环，线直接扭成麻花拉断；或过轴段弯成 90° 直角紧贴轴，折弯处护套开裂、露铜打火。
- **证据等级**：E2_calc（线缆疲劳/扭绞失效模式与余量推导）。

---

## 4. v0.2 扩展红线（Sprint M1 新增：线性滑轨防卡死与 FDM 防象脚倒角）

> 依据 [`RES-0024`](../../../research/RES-0024-maker-transmission-primitives-and-kinematics.md) 与单源运动学契约 [`kinematics-schema.json`](kinematics-schema.json) 增补；既有 15 条 v0.1 公共契约编号与阈值保持不变。

### `MECH-SLIDE-01`｜线性滑轨 / 滑套 2:1 防卡死准则：导长偏心比 $L/D \ge 1.5$（推荐 $\ge 2.0$）

- **规则 ID**：`MECH-SLIDE-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  SLIDE_RATIO_FAIL = 1.5   # 未润滑 PLA/PETG 滑套（mu_s ~ 0.30-0.40）防自锁底线
  SLIDE_RATIO_WARN = 2.0   # PBC Linear 2:1 稳态推荐线
  for s in linear_slides:
      if s.drive_offset_mm <= 0.0:
          continue  # 中心对称驱动（D ≈ 0）无偏心自锁风险
      ratio = s.bearing_length_mm / s.drive_offset_mm
      if ratio < SLIDE_RATIO_FAIL:
          raise GateFail(f"MECH-SLIDE-01: {s.name} 导长/偏心比 {ratio:.2f} < 1.5，偏心推拉必然爬行卡死")
      if ratio < SLIDE_RATIO_WARN:
          gate.warn(f"MECH-SLIDE-01: {s.name} 导长/偏心比 {ratio:.2f} < 2.0，建议加长滑套或改双导轨")
  ```
- **物理机理**：偏心驱动直线滑套时，静摩擦产生的倾覆力矩使滑套两端死咬导轨（Stick-Slip 爬行锁死），经典条件为 $L > 2 \mu_s D$（`RES-0009`）。未润滑 FDM 塑料件静摩擦系数 $\mu_s \approx 0.30\text{–}0.40$，叠加工艺误差后，当 $L/D < 1.5$ 时几乎必然卡滞；改为双光轴对称导向或中心对称齿条驱动（$D \approx 0$）可彻底规避。
- **证据等级**：E1_datasheet（PBC Linear 2:1 白皮书）+ E2_calc（PLA/PETG 静摩擦推导）。

### `MECH-GEAR-06`｜FDM 平躺齿轮 / 齿条底面防象脚倒角：`0.3–0.5 mm × 45°`

- **规则 ID**：`MECH-GEAR-06`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  CHAMFER_MIN, CHAMFER_MAX = 0.30, 0.50
  for g in fdm_printed_gears:
      if g.print_orientation == "flat" and not (CHAMFER_MIN <= g.bottom_chamfer_mm <= CHAMFER_MAX):
          gate.warn(f"MECH-GEAR-06: {g.name} 底面防象脚倒角 {g.bottom_chamfer_mm}mm 不在 [0.30, 0.50]mm")
  ```
- **物理机理**：0.4 mm 喷嘴热床首层受挤压常产生 0.15–0.30 mm 外溢（Elephant's Foot），即使中心距留了 0.25 mm 侧隙，平躺打印的齿轮底面仍会在首层刮擦卡死。所有由 `mech_primitives.py` 直出 3D STL 的齿轮/齿条/带轮默认自动施加 `0.4 mm × 45°` 底面倒角。
- **证据等级**：E2_calc（FDM 首层外溢工艺模型与 `RES-0024` 汇总）。

---

## 5. 权威参考来源

**本包规则引用的 E1 一手源（已在成稿前逐一打开核验）**：

- Tower Pro MG90S 官方规格页（22.8×12.2×28.5 mm、1.8/2.2 kg·cm、4.8–6.0 V）：`https://www.towerpro.com.tw/product/mg90s-3/`
- Tower Pro MG996R 官方规格页（40.7×19.7×42.9 mm、9.4/11 kg·cm、堵转 1.4 A、4.8–6.6 V）：`https://www.towerpro.com.tw/product/mg996r/`
- 28BYJ-48 5V 步进电机数据手册（5V、1:64、步距角 5.625°、DC 电阻 50 Ω±7%）：`https://www.mouser.com/datasheet/2/758/stepd-01-data-sheet-1143075.pdf`
- Velleman WPI401 ULN2003 + 28BYJ-48 驱动板手册（35×32×10 mm）：`https://cdn.velleman.eu/downloads/25/prototyping/manual_wpi401.pdf`
- N20 6V 微型金属减速电机规格页（12 mm 电机、Ø3 mm D 轴、堵转 ~0.67–0.98 A）：`https://sharvielectronics.com/product/n20-6v-60-rpm-micro-metal-gear-motor/`
- NMB 608ZZ 深沟球轴承规格页（ID8 × OD22 × W7、动态 3297 N / 静态 1368 N）：`https://nmbtc.com/parts/608zz/`
- NSK MR105ZZ 微型深沟球轴承规格页（ID5 × OD10 × W4、动态 475 N / 静态 168 N、倒角 0.15 mm）：`https://www.nsk.com/tw-zh/engineering/products/bearings/ball-bearings/deep-groove-ball-bearings/extra-small-ball-bearings-and-miniature-ball-bearings-metric-series/mr105zzmc5-apn.html`
- 5 mm 轴刚性联轴器（2×M3 顶丝压紧 D 轴扁位）：`https://mecha4makers.co.nz/product/flanged-rigid-coupling-for-5mm-shaft/`
- Seeed Grove-Servo（EMAX ES08A II，峰值 650 mA）与 1218-N20 蜗杆减速电机卡（本包复用、不重复建卡）：`catalog/seeed-cots/grove-servo-es08a.yaml`、`catalog/seeed-cots/motor-1218-n20-worm.yaml`

**E2_calc 依据**：重力力臂 `m·g·L`、FDM 0.4 mm 喷嘴成形极限、渐开线理论中心距 `m·(z1+z2)/2`、标准 20° 压力角根切临界齿数 17、单级传动比 ≤6、四杆 Grashof 闭环条件与传动角解析几何、悬臂梁弯矩模型、线缆疲劳/扭绞失效模式。
**E3_measured**：本包未包含任何实测数据；所有“待卡尺复核 / 待实测”字段在器件卡中以 `null` 或 notes 标注，实测回写后由总控统一升级证据等级。
