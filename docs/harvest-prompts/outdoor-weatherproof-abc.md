# Wave 3-2 `outdoor-weatherproof`（户外防雨与耐候壳体）A/B/C 三路并发收割提示词

> **适用阶段**：[技能树路线图](../skill-tree-roadmap.md) Wave 3 第二个领域包。  
> **使用方式**：将下方 **Track A / Track B / Track C** 分别在 `tmp/outdoor-a-rules-cots/`、`tmp/outdoor-b-gate-cad/`、`tmp/outdoor-c-benchmark/` 中并发执行；三路交卷后统一做交叉裁决与主仓入库。

---

## 公共契约（三路共享，严禁擅自更改编号前缀）

- **领域 ID**：`outdoor-weatherproof`
- **器件目录目标路径**：`catalog/outdoor-weatherproof/*.yaml`（严格遵循 `scripts/validate_catalog.py` Schema，证据等级用 `E1_wiki_only` / `E2_cad_verified` / `E3_physical_verified`；**注意复用** `catalog/seeed-cots/xiao-esp32c3.yaml`、`catalog/seeed-cots/xiao-esp32s3.yaml`、`catalog/desktop-iot/sensor-sht40-breakout.yaml`、`catalog/power-battery/cell-18650-flat-top.yaml`、`catalog/power-battery/ic-module-tp4056-usbc.yaml`、`catalog/power-battery/conn-jst-ph-2p-2mm.yaml`，严禁重复建卡或 ID 撞车）
- **规则编号体系（共 15 条）**：
  - `ENV-SEAL-01` ~ `ENV-SEAL-05`（O 型圈压缩密封、格兰头穿线与压差平衡）：
    - `ENV-SEAL-01`：O 型圈压缩率红线：静态压缩率 `compression_pct = (cord_dia_mm - groove_depth_mm) / cord_dia_mm * 100` 须在 `[15.0, 30.0] %`（`< 10.0 %` 漏水或 `> 35.0 %` 压溃/锁不死硬 FAIL；`10–15` 或 `30–35` WARN）。
    - `ENV-SEAL-02`：O 型圈沟槽体积填充率红线：沟槽面积 `groove_width_mm * groove_depth_mm` 与 O 型圈截面积 `pi * (cord_dia_mm/2)^2` 之比（填充率 `fill_pct`）须在 `[60.0, 85.0] %`（`> 90.0 %` 无膨胀余量撑裂壳体硬 FAIL）。
    - `ENV-SEAL-03`：密封法兰螺钉跨距与法兰壁厚红线：相邻锁紧螺钉中心距 `bolt_spacing_mm <= 45.0 mm`（`> 60.0 mm` 法兰翘曲渗水硬 FAIL）且法兰壁厚 `flange_wall_mm >= 3.0 mm`（`< 2.4 mm` 变形硬 FAIL）。
    - `ENV-SEAL-04`：防水格兰头（PG7/M12）夹紧匹配红线：外接电缆必须经防水格兰头或灌封密封（`cable_gland_present == true`），电缆外径 `cable_od_mm` 须落在 `[gland_min_od_mm, gland_max_od_mm]` 内（超范围硬 FAIL），且必须使用圆形护套线（`round_jacket_cable == true`，严禁扁平排线/散线穿格兰头）。
    - `ENV-SEAL-05`：防水透气膜（ePTFE）平衡压差红线：密闭户外腔体体积 `enclosure_volume_cm3 >= 100.0 cm³` 时须配置 ePTFE 防水透气阀（`breather_vent_present == true`，防昼夜温差负压吸潮硬 FAIL）。
  - `ENV-DRIP-01` ~ `ENV-DRIP-05`（百叶防雨罩、滴水弯与冷凝排水）：
    - `ENV-DRIP-01`：百叶窗（Stevenson Screen）倾角与重叠红线：叶片倾角 `louver_angle_deg` 在 `[35.0, 55.0] °`（`< 30.0 °` 横风飘雨直灌硬 FAIL），相邻叶片垂直投影重叠量 `louver_overlap_mm >= 2.0 mm`（`< 0.0 mm` 见天直漏硬 FAIL）。
    - `ENV-DRIP-02`：底部冷凝排水孔与防虫网红线：百叶/户外壳体最低点须设冷凝排水孔（`drain_hole_present == true`），孔径 `drain_hole_dia_mm` 在 `[3.0, 6.0] mm`（`< 2.0 mm` 表面张力堵水硬 FAIL），且须配防虫网（`insect_mesh_declared == true`）。
    - `ENV-DRIP-03`：下出线与滴水弯（Drip Loop）红线：线缆严禁从顶面进线（`cable_entry_orientation == "top"` 硬 FAIL，须 `"bottom"` 或 `"side_downward"`），且进线前须声明向下滴水弯（`drip_loop_declared == true`，垂度 `drip_loop_drop_mm >= 20.0 mm`）。
    - `ENV-DRIP-04`：安装离地防溅高度与太阳能板倾角红线：离地/安装面防溅净空 `ground_clearance_mm >= 150.0 mm`（`< 50.0 mm` 溅水倒灌硬 FAIL）；若搭载太阳能板（`has_solar_panel == true`），倾角 `solar_tilt_deg >= 15.0 °`（`< 10.0 °` 积灰积水硬 FAIL）。
    - `ENV-DRIP-05`：温湿度传感器辐射屏蔽与 PCB 三防红线：温湿度传感器须置于百叶遮阳罩内并与电池/主控热源隔离（`sensor_in_radiation_shield == true`），且户外 PCB 须声明三防漆/防潮隔离（`conformal_coating_or_potting == true`）。
  - `ENV-MAT-01` ~ `ENV-MAT-05`（耐候材料、抗 UV 与电化学防腐蚀）：
    - `ENV-MAT-01`：户外耐候耐 UV 材料红线（禁 PLA）：户外长期暴晒壳体严禁使用 PLA（`enclosure_material == "pla"` 硬 FAIL），须使用 `asa` / `petg` / `pc` / `abs_uv` / `aluminum`。
    - `ENV-MAT-02`：暴晒高温 HDT 裕量与浅色防吸热红线：按材料 `T_hdt_c`（`asa=95`, `petg=70`, `pc=120`, `abs_uv=95`, `aluminum=200` °C），户外暴晒估算最高壳温 `solar_exposed_max_c <= T_hdt_c - 15.0`（`> T_hdt_c - 10.0` 硬 FAIL），且深色壳体须声明防暴晒温升措施（`dark_color_solar_heating_mitigated == true`）。
    - `ENV-MAT-03`：不锈钢紧固件与防电偶腐蚀红线：户外暴露紧固件须为耐蚀材质（`fastener_material` ∈ `{"ss304", "ss316", "nylon"}`，`"carbon_steel"` 硬 FAIL），且异种金属接触须声明绝缘隔断（`galvanic_isolation_declared == true`）。
    - `ENV-MAT-04`：户外线缆 UV 耐候与密封圈材质红线：暴露线缆须耐 UV（`cable_uv_rated == true`），密封圈须为耐候弹性体（`seal_material` ∈ `{"silicone", "epdm", "viton"}`，`"natural_rubber"` 硬 FAIL）。
    - `ENV-MAT-05`：太阳能锂电防反灌与高低温充电保护红线：若含太阳能板与锂电池（`has_solar_panel == true` 且 `has_battery == true`），须声明防夜间反灌二极管/电路（`reverse_current_blocking == true`）及高低温充电保护（`temp_charge_protection_declared == true`）。
- **单位与坐标系**：`mm`、`cm3`、`deg`、`%`、`C`（°C）、`V`、`A`；100% 纯 Python 3.9 标准库（**严禁使用 Python 3.12 同引号嵌套 f-string**）；严禁编造 `E3_physical_verified` 实测数据。

---

## Track A 提示词：户外耐候工程红线与 COTS 户外器件目录

```markdown
你正在为 `ai-digital-fabrication` 仓库构建 Wave 3-2 领域包 `outdoor-weatherproof`（户外防雨与耐候壳体），负责 **Track A（工程知识红线 + COTS 器件卡）**。

> 工作区边界：所有文件直接产出在当前目录（`tmp/outdoor-a-rules-cots/`）下，严禁修改主仓文件。
> 完整公共契约与 15 条规则定义请先阅读 `../../docs/harvest-prompts/outdoor-weatherproof-abc.md`。

### 交付物 1：`rules.md`（目标入库 `knowledge/domains/outdoor-weatherproof/rules.md`）
严格按公共契约编写 15 条可机检硬规则（`ENV-SEAL-01..05`、`ENV-DRIP-01..05`、`ENV-MAT-01..05`）。
每条必须包含：`规则 ID`、`硬阈值（可写进 Python if 语句）`、`物理机理`、`典型创客踩坑反例`、`证据等级`。
请在 `ENV-SEAL-01/02` 中给出常见截面 O 型圈（线径 1.5 / 2.0 / 2.5 / 3.0 mm）的矩形密封槽深宽速查表；在 `ENV-MAT-01/02` 中给出 ASA / PETG / PC / PLA 的户外耐 UV 与 HDT 对比表；在 `ENV-DRIP-05` 中给出 Seeed XIAO ESP32C3 低功耗深睡 + SHT40 + 太阳能电压采样（ADC 分压）的推荐引脚映射（避开 Strapping `D2/D8/D9` 与 UART0 `D6/D7`）。

### 交付物 2：8 张新增 COTS 户外与耐候器件卡（`catalog/*.yaml`，目标入库 `catalog/outdoor-weatherproof/*.yaml`）
先读取 `../../scripts/validate_catalog.py` 确保 100% 符合必填字段 Schema（`evidence_level` 填 `E1_wiki_only`，严禁编造 E3；严禁重复 `catalog/seeed-cots/`、`catalog/desktop-iot/`、`catalog/power-battery/` 已有卡片）：
1. `gland-pg7-nylon-ip68.yaml`（PG7 尼龙 IP68 防水电缆格兰头：夹紧范围 Ø3.5–6.5 mm，安装孔 Ø12.5 mm）
2. `vent-eptfe-m12-breather.yaml`（M12 ePTFE 防水透气压力平衡阀：IP68 防液态水 + 平衡昼夜压差）
3. `seal-oring-silicone-2mm-cord.yaml`（2.0 mm 线径耐候硅胶 O 型圈工艺参考卡：推荐槽深 1.50 mm、槽宽 2.60 mm）
4. `solar-panel-6v-2w-pet-130x110.yaml`（6V 2W 小型户外太阳能电池板：130×110 mm，配防反灌肖特基二极管）
5. `charger-cn3065-solar-lipo.yaml`（CN3065 / DFR0559 太阳能单节锂电 MPPT 级充电管理板：4.4–6V 输入，带 NTC 温控口）
6. `material-asa-uv-filament.yaml`（ASA 抗紫外线耐候 3D 打印耗材工艺卡：HDT ~95 °C、密度 1.07 g/cm³、户外首选）
7. `coating-pcb-acrylic-conformal.yaml`（PCB 丙烯酸三防漆防潮工艺参考卡：防凝露爬电，避开气压/温湿度传感器感测孔）
8. `fastener-ss304-m3-gasket-kit.yaml`（304 不锈钢 M3 内六角螺钉 + 热熔螺母 + 尼龙平垫户外紧固套件）
```

---

## Track B 提示词：确定性 Python 门禁 `outdoor_gate.py` 与密封/百叶原语

```markdown
你正在为 `ai-digital-fabrication` 仓库构建 Wave 3-2 领域包 `outdoor-weatherproof`（户外防雨与耐候壳体），负责 **Track B（确定性 Python 门禁 + 参数化 O 型圈/百叶窗/格兰头原语 + 单元测试）**。

> 工作区边界：所有文件直接产出在当前目录（`tmp/outdoor-b-gate-cad/`）下，严禁修改主仓文件。
> 完整公共契约与 15 条规则定义请先阅读 `../../docs/harvest-prompts/outdoor-weatherproof-abc.md`。

### 硬约束
- 100% 纯 Python 标准库（零第三方依赖），且必须兼容 macOS **Python 3.9**（严禁使用 Python 3.12 同引号嵌套 f-string）。
- 规则 ID 严格对齐公共契约全部 15 条：`ENV-SEAL-01..05`、`ENV-DRIP-01..05`、`ENV-MAT-01..05`。
- 禁止静默 PASS：缺失关键输入字段必须报 `FAIL` 或 `WARN`。

### 交付物 1：`outdoor_gate.py`（目标入库 `tools/fab_gates/outdoor_gate.py`）
CLI：`python3 outdoor_gate.py <outdoor-spec.json> [--out report.json]`
输入 `outdoor-spec.json` 包含：
- `seals` 列表（每项含 `name`, `cord_dia_mm`, `groove_depth_mm`, `groove_width_mm`, `seal_material`, `bolt_spacing_mm`, `flange_wall_mm`）
- `enclosure`（`enclosure_volume_cm3`, `breather_vent_present`, `enclosure_material`, `solar_exposed_max_c`, `dark_color_solar_heating_mitigated`, `cable_gland_present`, `cable_od_mm`, `gland_min_od_mm`, `gland_max_od_mm`, `round_jacket_cable`, `cable_uv_rated`, `cable_entry_orientation`, `drip_loop_declared`, `drip_loop_drop_mm`, `ground_clearance_mm`, `fastener_material`, `galvanic_isolation_declared`）
- `weather_shield`（`louver_angle_deg`, `louver_overlap_mm`, `drain_hole_present`, `drain_hole_dia_mm`, `insect_mesh_declared`, `sensor_in_radiation_shield`, `conformal_coating_or_potting`）
- `solar_power`（`has_solar_panel`, `solar_tilt_deg`, `has_battery`, `reverse_current_blocking`, `temp_charge_protection_declared`）

确定性检查逻辑必须涵盖全部 15 条规则，输出标准 JSON：`{status, failure_count, warning_count, failures, warnings, metrics}`，FAIL 退出码 1，PASS 退出码 0。

### 交付物 2：`outdoor_primitives.py`（目标入库 `tools/fab_cad/outdoor_primitives.py`）
提供纯标准库参数化户外密封与百叶结构辅助函数（返回标准字典规格，含 `gate_fields` 与 `rule_checks`）：
- `oring_groove_spec(cord_dia_mm=2.0, target_compression_pct=25.0, target_fill_pct=75.0, flange_wall_mm=3.2)`：按 `ENV-SEAL-01/02/03` 计算 O 型圈矩形沟槽精确深度 `groove_depth_mm`、宽度 `groove_width_mm`、最小法兰宽及压缩率/填充率；
- `stevenson_louver_spec(inner_dia_mm=65.0, louver_angle_deg=45.0, blade_thickness_mm=2.0, vertical_pitch_mm=10.0, ring_width_mm=14.0)`：按 `ENV-DRIP-01` 计算百叶水平投影宽度、相邻叶片垂直投影重叠量 `louver_overlap_mm` 及单层高度；
- `cable_gland_and_drip_spec(cable_od_mm=4.8, gland_min_od_mm=3.5, gland_max_od_mm=6.5, mounting_hole_mm=12.5, drip_drop_mm=25.0)`：按 `ENV-SEAL-04` 与 `ENV-DRIP-03` 校核格兰头夹紧匹配与滴水弯几何；
- `solar_tilt_mount_spec(tilt_deg=25.0, panel_w_mm=130.0, panel_h_mm=110.0, ground_clearance_mm=200.0)`：按 `ENV-DRIP-04` 计算太阳能板支架投影包络、倾角与防溅高度。

### 交付物 3：`test_outdoor_gate.py`（目标入库 `tools/fab_gates/test_outdoor_gate.py`）
兼容同目录与合入后的 `../fab_cad/outdoor_primitives.py` 布局，至少 1 个全绿 `PASS` 夹具（触发 15/15 规则）+ ≥15 个定点 `FAIL` 反例（覆盖全部 15 条 `ENV-*` 规则）+ 关键字段缺失防静默 PASS 测试 + 原语函数单测，运行 `python3 test_outdoor_gate.py` 全绿。
```

---

## Track C 提示词：最小闭环标杆项目 PRD 与种子避坑账本

```markdown
你正在为 `ai-digital-fabrication` 仓库构建 Wave 3-2 领域包 `outdoor-weatherproof`（户外防雨与耐候壳体），负责 **Track C（最小闭环标杆项目 + 种子避坑账本）**。

> 工作区边界：所有文件直接产出在当前目录（`tmp/outdoor-c-benchmark/`）下，严禁修改主仓文件。
> 完整公共契约与 15 条规则定义请先阅读 `../../docs/harvest-prompts/outdoor-weatherproof-abc.md`。

### 目标
设计一个柴火创客空间 1 天工作坊内即可完成、且能一次性触发 `outdoor_gate.py` ≥80%（目标 15/15）门禁的最小闭环标杆项目：**`11-solar-outdoor-weather-node`（太阳能户外气象监测节点：XIAO ESP32C3 + SHT40 百叶辐射屏蔽罩 + 6V 2W 太阳能板 + CN3065 充电 + 18650 电池 + ASA 耐候密封主盒 + 2 mm 硅胶 O 型圈 + PG7 格兰头 + M12 ePTFE 透气阀）**。

### 交付物 1：`outdoor-weatherproof-benchmark-prd.md`（目标入库 `docs/benchmarks/outdoor-weatherproof-benchmark-prd.md`，参照 `../../templates/project-prd-template.md`）
必须明确：
1. **产品定位与 MVP 边界**：
   - 主控与传感：Seeed XIAO ESP32C3（复用 `catalog/seeed-cots/xiao-esp32c3.yaml`）低功耗深睡采样 + SHT40 温湿度传感器（复用 `catalog/desktop-iot/sensor-sht40-breakout.yaml`）独立置于底部史蒂文森百叶辐射屏蔽罩内（与主控/电池仓隔热隔离），PCB 涂覆丙烯酸三防漆（避开 SHT40 感测窗）；
   - 密封与防雨：ASA 浅白色/浅灰色主盒（HDT 95 °C，密度 1.07 g/cm³，**严禁 PLA**），腔体 ~250 cm³ 配 M12 ePTFE 防水透气阀 + 2.0 mm 硅胶 O 型圈（槽深 1.50 mm / 压缩率 25%，槽宽 2.60 mm / 填充率 ~77%）+ 6×M3 304 不锈钢螺钉（跨距 ≤ 42 mm，法兰壁厚 3.2 mm）；SHT40 传感器圆形护套线经底面 PG7 格兰头（Ø3.5–6.5 mm 匹配 Ø4.8 mm 线缆）下出线 + ≥ 25 mm 滴水弯进入底部 45° 史蒂文森百叶罩（投影重叠 ≥ 2.5 mm，底部 Ø4 mm 冷凝排水孔 + 防虫网）；
   - 能源与保护：顶部 6V 2W 太阳能板（倾角 25° ≥ 15°）+ 防反灌肖特基二极管 + CN3065 充电管理（带 NTC 温度保护）+ 18650 单节电池；节点安装离地 ≥ 200 mm；
   - XIAO ESP32C3 引脚映射（避开 Strapping 脚与 UART0）；
   - 明确不做 4G/LoRa 远距外置大天线、不做风速风向机械旋转杯、不做市电供电。
2. **使用状态与交互（4 态）**：`DEEP_SLEEP 超低功耗休眠` / `MEASURE 传感器采集` / `REPORT_BLE_WIFI 无线广播上报` / `THERMAL_SOLAR_PROTECT 高低温停充保护`。
3. **关键密封、百叶与能源校核（E2_calc，严禁编造 E3）**：O 型圈压缩率与沟槽填充率、螺钉跨距、百叶倾角与重叠量、PG7 匹配与滴水弯、ASA 暴晒 HDT 裕量、XIAO ESP32C3 引脚映射表。
4. **Stage 4 完整门禁命令链**：`outdoor_gate.py`（核心）+ `dfm_gate.py` + `budget_gate.py --density 1.07 --catalog-dir catalog`（ASA 密度 1.07）+ `package_gate.py`，并附 15 条 `ENV-*` 规则覆盖矩阵（目标 15/15）。

### 交付物 2：`seed-pitfalls.yaml`（目标入库 `knowledge/domains/outdoor-weatherproof/seed-pitfalls.yaml`，参照 `../../templates/pitfalls.yaml`）
编写 6 条创客空间户外项目最高频真实踩坑项（每条含 `id`, `title`, `symptom`, `root_cause`, `prevention`, `check_rule_id` 对应公共契约 ID）：
1. `ENV-PIT-001`：用普通 PLA 打印户外外壳，暴晒一周后受热变形软化、UV 脆化开裂
2. `ENV-PIT-002`：密封圈沟槽画得太窄太浅（填充率 > 95%），拧紧螺钉时橡胶无处让位直接撑裂打印壳体
3. `ENV-PIT-003`：全密闭防水盒不装 ePTFE 透气阀，昼夜温差产生负压把接缝水汽吸入盒内凝露烧板
4. `ENV-PIT-004`：传感器线从顶盖穿孔且无滴水弯，雨水顺着线缆毛细倒灌进主板仓
5. `ENV-PIT-005`：百叶窗叶片倾角过平且无投影重叠，横风斜雨直接打湿内部 SHT40 传感器
6. `ENV-PIT-006`：户外用普通镀锌铁螺钉或室内杜邦线，雨季一个月锈死断头、线皮粉化短路
```
