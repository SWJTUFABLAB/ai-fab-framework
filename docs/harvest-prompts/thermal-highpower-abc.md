# Wave 3-1 `thermal-highpower`（高功率散热与风道）A/B/C 三路并发收割提示词

> **适用阶段**：[技能树路线图](../skill-tree-roadmap.md) Wave 3 第一个领域包。  
> **使用方式**：将下方 **Track A / Track B / Track C** 分别在 `tmp/thermal-a-rules-cots/`、`tmp/thermal-b-gate-cad/`、`tmp/thermal-c-benchmark/` 中并发执行；三路交卷后统一做交叉裁决与主仓入库。

---

## 公共契约（三路共享，严禁擅自更改编号前缀）

- **领域 ID**：`thermal-highpower`
- **器件目录目标路径**：`catalog/thermal-highpower/*.yaml`（严格遵循 `scripts/validate_catalog.py` Schema，证据等级用 `E1_wiki_only` / `E2_cad_verified` / `E3_physical_verified`；**注意复用** `catalog/seeed-cots/xiao-esp32s3.yaml`、`catalog/power-battery/module-usbc-pd-trigger-ch224k.yaml`、`catalog/power-battery/dcdc-mp1584-buck.yaml`、`catalog/power-battery/conn-xt30u-pair.yaml`，严禁重复建卡或 ID 撞车）
- **规则编号体系（共 15 条）**：
  - `THM-TEMP-01` ~ `THM-TEMP-05`（热阻网络、散热片校核与过温保护）：
    - `THM-TEMP-01`：功率器件结温与降额红线：`T_j = T_amb + P_diss * R_theta_total` 须 `<= 0.80 * T_j_max`（`> 0.85 * T_j_max` 硬 FAIL，`0.80–0.85` WARN）。
    - `THM-TEMP-02`：散热片等效热阻校核红线：当热源 `P_diss > 2.0 W` 时，须声明散热片/铝基板（`heatsink_present == true`），且实配散热片热阻 `heatsink_r_sa_c_per_w <= (T_case_max - T_amb) / P_diss - R_cs`（超标硬 FAIL）。
    - `THM-TEMP-03`：导热界面材料（TIM）与刚性压紧红线：热源与散热片间严禁空气干贴（`tim_type` ∈ `{"thermal_paste", "silicone_pad", "thermal_epoxy", "soldered_mcpcb"}`，`"none"` 硬 FAIL），且 `P_diss > 5.0 W` 时须声明刚性机械压紧（`mechanical_clamp_declared == true`，禁纯双面胶挂重散热片）。
    - `THM-TEMP-04`：可触及外壳防烫伤红线（IEC 62368-1）：连续稳态可触及表面估算温度 `surface_temp_c` 对塑料壳体 `<= 60.0 °C`（`> 65.0 °C` 硬 FAIL，除非 `burn_guard_declared == true`），对金属壳体 `<= 50.0 °C`（`> 55.0 °C` 硬 FAIL，除非 `burn_guard_declared == true`）。
    - `THM-TEMP-05`：过温保护与温度传感闭环红线：总发热功耗 `total_heat_w > 10.0 W` 时须具备主动/硬件过温保护（`overtemp_protection` ∈ `{"ntc_mcu_cutoff", "thermal_fuse", "bimetallic_klixon", "driver_otp"}`，`"none"` 硬 FAIL），且温度传感器紧贴主热源/散热片（`temp_sensor_on_heatsink == true`）。
  - `THM-FLOW-01` ~ `THM-FLOW-05`（风道截面积、风扇选型与气流组织）：
    - `THM-FLOW-01`：进/出风口有效开孔截面积红线：主动风冷（`cooling_mode == "active_fan"`）时进风口与出风口净开孔面积 `intake_net_area_mm2` 与 `exhaust_net_area_mm2` 均须 `>= 1.0 * fan_swept_area_mm2`（`< 0.80×` 硬 FAIL，`0.80–1.0×` WARN）；被动对流（`cooling_mode == "passive"` 且 `total_heat_w > 3.0 W`）时上下对流净面积须 `>= 25.0 mm²/W`（`< 15.0 mm²/W` 硬 FAIL）。
    - `THM-FLOW-02`：强制风冷排风温升热平衡校核：有效风量 `effective_cfm = fan_airflow_cfm * airflow_derating`（默认 `0.6`）带走总热量产生的空气温升 `delta_t_air_c = total_heat_w / (0.566 * effective_cfm)` 须 `<= 20.0 °C`（`> 30.0 °C` 硬 FAIL，`20–30 °C` WARN）。
    - `THM-FLOW-03`：风扇叶轮净空与防热风回流短路红线：风扇进/出风面距障碍物/鳍片净空 `fan_clearance_mm >= 3.0 mm`（`< 1.5 mm` 硬 FAIL）；须形成单向贯通流道（`airflow_path_direct == true` 且 `recirculation_short_circuit == false`）。
    - `THM-FLOW-04`：散热鳍片方向与气流方向平行红线：主动风冷时鳍片通道须与气流平行（`fin_aligned_with_airflow == true`）；被动对流时鳍片须竖直放置（`fin_vertical_for_passive == true`），横置阻断烟囱效应硬 FAIL。
    - `THM-FLOW-05`：防手指格栅开孔与风扇供电隔离红线：外露风扇栅格单孔宽/径 `grille_hole_max_mm <= 6.0 mm`（`> 8.0 mm` 伤手硬 FAIL）且开孔率 `grille_open_area_ratio >= 0.55`（`< 0.45` 憋风硬 FAIL）；严禁风扇挂在 MCU 3.3V LDO 下游（`fan_on_mcu_3v3_ldo == true` 硬 FAIL）。
  - `THM-MAT-01` ~ `THM-MAT-05`（打印材料耐温、热隔离与电气防火安全）：
    - `THM-MAT-01`：壳体材料 HDT/Tg 耐温裕量红线（禁 PLA 贴热源）：按材料热变形温度 `T_hdt_c`（`pla=55`, `petg=70`, `abs=95`, `asa=95`, `pc=120`, `aluminum=200` °C），壳体局部最高温 `local_max_temp_c <= T_hdt_c - 15.0`（`> T_hdt_c - 10.0` 硬 FAIL，`-15..-10` WARN）。
    - `THM-MAT-02`：热源与塑料结构件热隔离红线：热源工作温度 `> 60.0 °C` 且固定在塑料件上时，须声明耐高温隔热柱/金属铜柱（`thermal_standoff_declared == true`）且与塑料件空气间隙 `air_gap_to_plastic_mm >= 3.0 mm`（`< 1.5 mm` 硬 FAIL）。
    - `THM-MAT-03`：热敏感器件避让红线：锂电池、电解电容、环境传感器距主热源 `sensitive_clearance_mm >= 20.0 mm` 且严禁置于热源排风下风口（`temp_sensitive_in_exhaust == true` 硬 FAIL）。
    - `THM-MAT-04`：高功率硅胶线耐温红线：持续电流 `> 2.0 A` 或局部环境 `> 50 °C` 区域的导线须耐温 `wire_temp_rating_c >= 105 °C`（如硅胶线），严禁使用普通 80 °C 杜邦线（`dupont_in_high_power == true` 硬 FAIL）。
    - `THM-MAT-05`：热膨胀间隙与过流兜底保护红线：长度 `>= 50 mm` 的金属散热片嵌入塑料壳体须预留热膨胀间隙 `thermal_expansion_clearance_mm >= 0.4 mm`；高功率主输入须声明过流/熔断保护（`input_fuse_or_current_limit == true`）。
- **单位与坐标系**：`mm`、`mm2`、`C`（°C）、`W`、`C/W`、`CFM`、`V`、`A`、`Ohm`；100% 纯 Python 3.9 标准库（**严禁使用 Python 3.12 同引号嵌套 f-string**）；严禁编造 `E3_physical_verified` 实测数据。

---

## Track A 提示词：高功率散热工程红线与 COTS 散热/功率器件目录

```markdown
你正在为 `ai-digital-fabrication` 仓库构建 Wave 3-1 领域包 `thermal-highpower`（高功率散热与风道），负责 **Track A（工程知识红线 + COTS 器件卡）**。

> 工作区边界：所有文件直接产出在当前目录（`tmp/thermal-a-rules-cots/`）下，严禁修改主仓文件。
> 完整公共契约与 15 条规则定义请先阅读 `../../docs/harvest-prompts/thermal-highpower-abc.md`。

### 交付物 1：`rules.md`（目标入库 `knowledge/domains/thermal-highpower/rules.md`）
严格按公共契约编写 15 条可机检硬规则（`THM-TEMP-01..05`、`THM-FLOW-01..05`、`THM-MAT-01..05`）。
每条必须包含：`规则 ID`、`硬阈值（可写进 Python if 语句）`、`物理机理`、`典型创客踩坑反例`、`证据等级`。
请在 `THM-MAT-01` 中给出常见 3D 打印材料（PLA / PETG / ABS / ASA / PC）的 `Tg` / `HDT` 与安全连续工作温度速查表；在 `THM-FLOW-01/02` 中给出 3010 / 4010 / 4020 / 5015 常见创客风扇的扫风面积与典型有效风量（CFM）速查表；在 `THM-TEMP-05` 中给出 Seeed XIAO ESP32S3 实现「NTC 10k 测温 + PWM 调光 + PWM 风扇调速」的推荐引脚映射（避开 Strapping `D2=GPIO3` 与 UART0 `D6/D7=GPIO43/44`）。

### 交付物 2：8 张新增 COTS 散热与高功率器件卡（`catalog/*.yaml`，目标入库 `catalog/thermal-highpower/*.yaml`）
先读取 `../../scripts/validate_catalog.py` 确保 100% 符合必填字段 Schema（`evidence_level` 填 `E1_wiki_only`，严禁编造 E3；严禁重复 `catalog/power-battery/` 已有卡片）：
1. `fan-4010-axial-5v-12v.yaml`（40×40×10 mm 轴流散热风扇：孔距 32×32 mm、典型 5–7 CFM、扫风面积 ~1050 mm²）
2. `fan-3010-axial-5v.yaml`（30×30×10 mm 微型轴流风扇：孔距 24×24 mm、典型 2.5–3.5 CFM）
3. `heatsink-alu-50x50x20.yaml`（50×50×20 mm 挤压铝散热片：被动热阻 ~6–8 °C/W、4010 强冷 ~1.8–2.5 °C/W）
4. `led-cob-20w-5600k-mcpcb.yaml`（20W 高显指 COB 摄影补光 LED 铝基板：约 18–20 V / 1 A、热损耗 ~14–16 W、最大壳温 85 °C）
5. `mosfet-aod4184-pwm-module.yaml`（AOD4184 / LR7843 逻辑电平大电流 N-MOSFET PWM 驱动模块：3.3V 可驱动、低导通内阻）
6. `sensor-ntc-10k-b3950-probe.yaml`（NTC 10kΩ B3950 玻封/铝壳测温探头：贴合散热片实现过温降功与停机闭环）
7. `fuse-thermal-85c-cutoff.yaml`（RY85 / 85 °C 一次性温度保险丝：硬件级防热失控兜底）
8. `material-thermal-pad-silicone-1mm.yaml`（1.0 mm 导热硅胶垫 / 硅脂 TIM 工艺参考卡：导热系数 1.5–6 W/m·K、压缩率 15–30%）
```

---

## Track B 提示词：确定性 Python 门禁 `thermal_gate.py` 与散热/风道原语

```markdown
你正在为 `ai-digital-fabrication` 仓库构建 Wave 3-1 领域包 `thermal-highpower`（高功率散热与风道），负责 **Track B（确定性 Python 门禁 + 参数化热阻/风道/散热格栅原语 + 单元测试）**。

> 工作区边界：所有文件直接产出在当前目录（`tmp/thermal-b-gate-cad/`）下，严禁修改主仓文件。
> 完整公共契约与 15 条规则定义请先阅读 `../../docs/harvest-prompts/thermal-highpower-abc.md`。

### 硬约束
- 100% 纯 Python 标准库（零第三方依赖），且必须兼容 macOS **Python 3.9**（严禁使用 Python 3.12 同引号嵌套 f-string）。
- 规则 ID 严格对齐公共契约全部 15 条：`THM-TEMP-01..05`、`THM-FLOW-01..05`、`THM-MAT-01..05`。
- 禁止静默 PASS：缺失关键输入字段必须报 `FAIL` 或 `WARN`。

### 交付物 1：`thermal_gate.py`（目标入库 `tools/fab_gates/thermal_gate.py`）
CLI：`python3 thermal_gate.py <thermal-spec.json> [--out report.json]`
输入 `thermal-spec.json` 包含：
- `ambient_temp_c`（默认核验必填，如 `30.0` °C）
- `heat_sources` 列表（每项含 `name`, `power_diss_w`, `t_j_max_c`, `t_case_max_c`, `r_theta_jc_c_per_w`, `r_theta_cs_c_per_w`, `heatsink_present`, `heatsink_r_sa_c_per_w`, `tim_type`, `mechanical_clamp_declared`, `heatsink_length_mm`, `thermal_expansion_clearance_mm`）
- `airflow`（`cooling_mode`: `"active_fan"`/`"passive"`, `fan_swept_area_mm2`, `fan_airflow_cfm`, `airflow_derating`, `intake_net_area_mm2`, `exhaust_net_area_mm2`, `fan_clearance_mm`, `airflow_path_direct`, `recirculation_short_circuit`, `fin_aligned_with_airflow`, `fin_vertical_for_passive`, `grille_hole_max_mm`, `grille_open_area_ratio`, `fan_on_mcu_3v3_ldo`）
- `enclosure_and_safety`（`enclosure_material`: `"pla"`/`"petg"`/`"abs"`/`"asa"`/`"pc"`/`"aluminum"`, `local_max_temp_c`, `surface_temp_c`, `surface_is_metal`, `burn_guard_declared`, `overtemp_protection`, `temp_sensor_on_heatsink`, `thermal_standoff_declared`, `air_gap_to_plastic_mm`, `sensitive_clearance_mm`, `temp_sensitive_in_exhaust`, `max_continuous_current_a`, `wire_temp_rating_c`, `dupont_in_high_power`, `input_fuse_or_current_limit`）

确定性检查逻辑必须涵盖全部 15 条规则，输出标准 JSON：`{status, failure_count, warning_count, failures, warnings, metrics}`，FAIL 退出码 1，PASS 退出码 0。

### 交付物 2：`thermal_primitives.py`（目标入库 `tools/fab_cad/thermal_primitives.py`）
提供纯标准库参数化热学与风道几何辅助函数（返回标准字典规格，含 `gate_fields` 与 `rule_checks`）：
- `heatsink_thermal_budget_spec(power_diss_w=15.0, ambient_temp_c=30.0, t_j_max_c=125.0, t_case_max_c=85.0, r_theta_jc=1.0, r_theta_cs=0.5, heatsink_r_sa=2.2)`：计算稳态结温 `T_j`、壳温 `T_case`、散热片最大允许热阻 `r_sa_max` 并校验 `THM-TEMP-01/02`；
- `fan_duct_vent_spec(fan_size_mm=40.0, hub_dia_mm=18.0, hole_dia_mm=4.5, pitch_mm=5.6, target_area_ratio=1.2)`：计算风扇扫风面积、满足 `THM-FLOW-01/05`（防手指 `<= 6 mm` + 开孔率 `>= 0.55`）的进/出风口最小外包络与开孔阵列规格；
- `forced_airflow_rise_spec(total_heat_w=16.0, fan_airflow_cfm=6.0, airflow_derating=0.6)`：按 `THM-FLOW-02` 计算有效风量与排风温升 `delta_t_air_c` 及推荐最小额定风量；
- `thermal_standoff_spec(enclosure_material="petg", heat_source_temp_c=75.0, standoff_height_mm=5.0, heatsink_length_mm=50.0)`：按 `THM-MAT-01/02/05` 校核材料 HDT 裕量、隔热空气间隙与金属散热片热膨胀槽留量。

### 交付物 3：`test_thermal_gate.py`（目标入库 `tools/fab_gates/test_thermal_gate.py`）
兼容同目录与合入后的 `../fab_cad/thermal_primitives.py` 布局，至少 1 个全绿 `PASS` 夹具（触发 15/15 规则）+ ≥15 个定点 `FAIL` 反例（覆盖全部 15 条 `THM-*` 规则）+ 关键字段缺失防静默 PASS 测试 + 原语函数单测，运行 `python3 test_thermal_gate.py` 全绿。
```

---

## Track C 提示词：最小闭环标杆项目 PRD 与种子避坑账本

```markdown
你正在为 `ai-digital-fabrication` 仓库构建 Wave 3-1 领域包 `thermal-highpower`（高功率散热与风道），负责 **Track C（最小闭环标杆项目 + 种子避坑账本）**。

> 工作区边界：所有文件直接产出在当前目录（`tmp/thermal-c-benchmark/`）下，严禁修改主仓文件。
> 完整公共契约与 15 条规则定义请先阅读 `../../docs/harvest-prompts/thermal-highpower-abc.md`。

### 目标
设计一个柴火创客空间 1 天工作坊内即可完成、且能一次性触发 `thermal_gate.py` ≥80%（目标 15/15）门禁的最小闭环标杆项目：**`10-compact-20w-cob-video-light`（便携 20W COB 摄影补光灯：USB-C PD 20V + XIAO ESP32S3 PWM 温控 + 20W COB 铝基板 + 50×50×20 挤压铝散热片 + 4010 强制风道 + PETG 耐温壳体）**。

### 交付物 1：`thermal-highpower-benchmark-prd.md`（目标入库 `docs/benchmarks/thermal-highpower-benchmark-prd.md`，参照 `../../templates/project-prd-template.md`）
必须明确：
1. **产品定位与 MVP 边界**：
   - 供电与主控：USB-C PD 20V/1.5A（CH224K 诱骗板，复用 `catalog/power-battery/module-usbc-pd-trigger-ch224k.yaml`）+ 独立降压（MP1584，复用 `catalog/power-battery/dcdc-mp1584-buck.yaml` 输出 5V 给 XIAO ESP32S3 与 4010 5V 风扇，严禁风扇挂 XIAO 3.3V LDO）；
   - 热源与散热：20W COB LED（电功 20 W，热损耗按 `15.0 W` 保守核算）+ 1.0 mm 导热硅胶垫 + 50×50×20 mm 挤压铝散热片（M3 螺钉刚性压紧，鳍片顺风道）+ 4010 轴流风扇（后进侧/前出直通贯通风道，叶轮净空 4.0 mm，进/出风口蜂窝格栅孔径 Ø4.5 mm ≤ 6.0 mm、开孔率 ≥ 58%、有效净面积 ≥ 1.2× 扫风面积）；
   - 材料与热安全：PETG 壳体（HDT 70 °C，**严禁 PLA**）+ M3 金属铜柱隔热架空（空气间隙 5.0 mm）+ 热膨胀间隙 0.6 mm + 18 AWG 硅胶线（200 °C 耐温，禁杜邦线）+ NTC 10k 贴散热片闭环降功 + 85 °C 一次性热保险丝硬件兜底 + 输入自恢复保险丝/PD 限流；
   - XIAO ESP32S3 引脚映射（避开 Strapping `D2=GPIO3` 与 UART0 `D6/D7=GPIO43/44`）；
   - 明确不做内置锂电池、不做 220V 市电直驱、不做防水密封壳体（强风冷开口）。
2. **使用状态与交互（4 态）**：`STANDBY 低功待机` / `ACTIVE 无级调光（PWM + 风扇随动）` / `THERMAL_THROTTLE 过温降功（NTC ≥ 65 °C 自动降亮 50% + 风扇满速）` / `SHUTDOWN 过温停机（NTC ≥ 75 °C 关断 COB 或 85 °C 熔断兜底）`。
3. **关键热阻、风道与电学校核（E2_calc，严禁编造 E3）**：结温 `T_j` 与壳温 `T_case`、散热片热阻裕量、4010 风量与排风温升 `delta_t_air_c`、进/出风口净面积、PETG HDT 裕量、引脚映射表。
4. **Stage 4 完整门禁命令链**：`thermal_gate.py`（核心）+ `dfm_gate.py` + `budget_gate.py --density 1.27 --catalog-dir catalog`（PETG 密度 1.27）+ `package_gate.py`，并附 15 条 `THM-*` 规则覆盖矩阵（目标 15/15）。

### 交付物 2：`seed-pitfalls.yaml`（目标入库 `knowledge/domains/thermal-highpower/seed-pitfalls.yaml`，参照 `../../templates/pitfalls.yaml`）
编写 6 条创客空间高功率散热项目最高频真实踩坑项（每条含 `id`, `title`, `symptom`, `root_cause`, `prevention`, `check_rule_id` 对应公共契约 ID）：
1. `THM-PIT-001`：用 PLA 打印大功率灯/加热台外壳并直接贴合 70 °C 散热片，开机 10 分钟外壳软化变形卡死风扇
2. `THM-PIT-002`：风扇紧贴密孔装饰格栅（开孔率 < 35%）且无排风口，风扇空转尖啸、风道憋死导致内部热累积
3. `THM-PIT-003`：20W COB LED 只靠 3M 导热双面胶粘在铝散热片上，升温后背胶脱粘悬空数秒烧毁灯珠
4. `THM-PIT-004`：挤压铝散热片鳍片横着拦在风道里（或被动散热横置鳍片），气流完全受阻热阻暴增 3 倍
5. `THM-PIT-005`：高功率 20V/1.5A 回路用普通 80 °C 细杜邦线飞线，端子接触发热熔化绝缘皮引发短路
6. `THM-PIT-006`：无 NTC 温度闭环与热保险丝兜底，一旦风扇堵转停转，COB 与壳体几分钟内热失控冒烟
```
