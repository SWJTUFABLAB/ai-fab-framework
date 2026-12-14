# Wave 2-3 `optics-light`（漫射光柱、导光管与光学窗口）A/B/C 三路并发收割提示词

> **适用阶段**：[技能树路线图](../skill-tree-roadmap.md) Wave 2 第三个领域包（Wave 2 收官包）。  
> **使用方式**：将下方 **Track A / Track B / Track C** 分别在 `tmp/optics-a-rules-cots/`、`tmp/optics-b-gate-cad/`、`tmp/optics-c-benchmark/` 中并发执行；三路交卷后统一做交叉裁决与主仓入库。

---

## 公共契约（三路共享，严禁擅自更改编号前缀）

- **领域 ID**：`optics-light`
- **器件目录目标路径**：`catalog/optics-light/*.yaml`（严格遵循 `scripts/validate_catalog.py` Schema，证据等级用 `E1_wiki_only` / `E2_cad_verified` / `E3_physical_verified`；**注意复用** `catalog/seeed-cots/` 中已有的 `led-ws2812b-5050`、`led-ring-ws2812b-24`、`grove-light-sensor`、`grove-vl53l0x`、`grove-vision-ai-v2`、`mmwave-24ghz-xiao`、`xiao-esp32s3`、`xiao-esp32c3`，严禁重复建卡或 ID 撞车）
- **规则编号体系（共 15 条）**：
  - `OPT-DIFF-01` ~ `OPT-DIFF-05`（漫射匀光、混光腔与光串扰隔离）：
    - `OPT-DIFF-01`：混光距离比红线（防灯珠颗粒感）：多灯珠阵列中漫射罩距 LED 发光面净距 `mix_distance_mm` 须满足 `mix_distance_mm >= 0.8 * led_pitch_mm`（`< 0.5 * led_pitch_mm` 明显颗粒/斑马纹硬 FAIL，`0.5–0.8` WARN）；单灯珠/点光源须 `mix_distance_mm >= 6.0 mm`（`< 3.0 mm` 硬 FAIL）。
    - `OPT-DIFF-02`：漫射层壁厚与材质匹配红线：半透 PLA/PETG（`translucent_pla` / `translucent_petg`）漫射壁厚须在 `[0.8, 2.4] mm`（`< 0.6 mm` 漏光脆弱或 `> 3.0 mm` 严重吸光硬 FAIL）；磨砂/乳白亚克力（`frosted_pmma` / `opal_pmma`）须在 `[1.5, 5.0] mm`；严禁使用未声明漫射/透光属性的不透明深色耗材作漫射罩。
    - `OPT-DIFF-03`：多分区光串扰隔离（Light Baffle）：多发光分区（`zone_count >= 2`）相邻分区间须设置不透明遮光隔墙（`light_baffle_present == true`），隔墙厚 `baffle_wall_mm >= 1.2 mm` 且距漫射罩内壁间隙 `baffle_to_diffuser_gap_mm <= 0.3 mm`（`> 0.8 mm` 严重串光硬 FAIL）。
    - `OPT-DIFF-04`：导光管（Light Pipe）几何与全反射弯曲半径红线：若声明导光管，管径/最小宽 `pipe_dia_mm >= 2.0 mm`，弯曲半径 `bend_radius_mm >= 2.0 * pipe_dia_mm`（`< 1.5 * pipe_dia_mm` 破坏全反射漏光硬 FAIL），端面距 LED `led_to_pipe_gap_mm <= 1.5 mm` 且同轴偏移 `pipe_offset_mm <= 0.5 mm`。
    - `OPT-DIFF-05`：壳体接缝遮光迷宫（Light Trap）：电子舱非发光接缝/按键缝须声明防漏光结构（`light_trap_seam_declared == true`，如阶梯搭接/黑色遮光隔板），避免内部电源指示灯或 LED 背面光从外壳接缝漏出。
  - `OPT-FOV-01` ~ `OPT-FOV-05`（光学传感器窗口、FOV 视场锥角与抗杂散光）：
    - `OPT-FOV-01`：传感器 FOV 视场锥角零遮挡红线：给定传感器水平/垂直视场角 `fov_h_deg` / `fov_v_deg`、窗口内侧距镜片/芯片距离 `window_standoff_mm` 与面板厚度 `panel_thickness_mm`，实际开窗口径 `window_w_mm` / `window_h_mm` 须严格 `>= 2 * (window_standoff_mm + panel_thickness_mm) * tan(fov/2) + sensor_aperture_mm + 2 * align_margin_mm`（默认 `align_margin_mm = 0.5`；暗角或遮挡硬 FAIL）。
    - `OPT-FOV-02`：ToF / 红外传感器抗发射-接收光学串扰（Crosstalk）红线：ToF（如 VL53L0X/VL53L1X）若加保护盖片（`has_cover_glass == true`），盖片距传感器 `cover_gap_mm <= 2.0 mm`（推荐 `<= 1.0 mm`）、发射/接收腔间须有不透明光学隔离垫片（`tx_rx_optical_divider == true`）、盖片材质须为高红外透射（`ir_transmissive_cover == true`；严禁普通磨砂/乳白漫射片罩在 ToF 前）。
    - `OPT-FOV-03`：摄像头/光敏传感器防杂散光隔离：传感器窗口周边不得直接暴露在机身内部 LED/氛围灯杂散光下（`stray_light_shielded == true`），镜头窗内壁建议黑色哑光或消光阶梯。
    - `OPT-FOV-04`：毫米波雷达（24 GHz）天线罩红线：若搭载雷达传感器（`sensor_type == "mmwave_radar"`），正前方 `±60°` 锥角内严禁金属/碳纤/镀层遮挡（`metal_in_radar_fov == false`），塑料罩壁厚在 `[1.0, 2.5] mm` 且天线距壳体内壁净空 `radome_clearance_mm >= 3.0 mm`。
    - `OPT-FOV-05`：光学窗口同轴对准与防尘保护：传感器光学中心与壳体窗口同轴偏差 `window_offset_mm <= 0.5 mm`，且须声明窗口防尘/可清洁保护策略（`window_protection_declared == true`）。
  - `OPT-LED-01` ~ `OPT-LED-05`（WS2812B/可编程 LED 电气安全、电平匹配与热保护）：
    - `OPT-LED-01`：全白峰值电流与软件亮度限流钳位红线：每颗 WS2812B 按 `60 mA`（SK6812 RGBW 按 `80 mA`）核算，按软件亮度上限 `max_brightness_pct / 100` 折算后的 LED 峰值电流 + `mcu_peak_a` 须 `<= 0.80 * supply_max_a`；且必须显式声明软件限流 `software_current_limit_ma > 0`。
    - `OPT-LED-02`：3.3V MCU → 5V WS2812B 逻辑电平匹配红线：WS2812B `V_IH >= 0.7 * led_vdd_v`；当 `mcu_logic_v < 0.7 * led_vdd_v` 时，必须声明有效电平转换方案（`level_shifter` ∈ `{"74ahct125", "74hct1g125", "sacrificial_diode_pixel", "led_vdd_4v5", "mosfet_fast_shifter"}`），若为 `"none"` 或缺失硬 FAIL。
    - `OPT-LED-03`：数据线串联阻尼电阻与电源大电容红线：数据首端须串联 `220–470 Ω` 电阻（`data_series_resistor_ohm` 在 `[220, 470]`，缺失或 `0` 硬 FAIL）；电源入口就近并联大电容（灯珠 `> 8` 颗须 `bulk_cap_uf >= 470`，`<= 8` 颗须 `>= 220`）。
    - `OPT-LED-04`：供电注入与 MCU LDO 隔离红线：灯珠 `> 5` 颗时严禁挂在 MCU 3.3V LDO 下游（`led_on_mcu_3v3_ldo == true` 硬 FAIL）；串联灯珠 `> 30` 颗或 LED 峰值电流 `> 1.5 A` 时须声明多点供电注入（`power_injection_declared == true`）。
    - `OPT-LED-05`：漫射腔局部热负荷与 PLA 耐温红线：当灯珠持续电功率 `led_continuous_w > 2.0 W` 且漫射腔/外壳材料为 PLA（`enclosure_material == "pla"`）时，必须声明散热通风或改用 PETG/PC/PMMA（`thermal_mitigation_declared == true`，否则硬 FAIL 防 PLA 软化变形）。
- **单位与坐标系**：`mm`、`deg`、`V`、`A`、`mA`、`W`、`Ohm`、`uF`；100% 纯 Python 3.9 标准库（**严禁使用 Python 3.12 同引号嵌套 f-string**）；严禁编造 `E3_physical_verified` 实测数据。

---

## Track A 提示词：光学工程红线与 COTS 光学/LED 器件目录

```markdown
你正在为 `ai-digital-fabrication` 仓库构建 Wave 2-3 领域包 `optics-light`（漫射光柱、导光管与光学窗口），负责 **Track A（工程知识红线 + COTS 器件卡）**。

> 工作区边界：所有文件直接产出在当前目录（`tmp/optics-a-rules-cots/`）下，严禁修改主仓文件。

### 交付物 1：`rules.md`（目标入库 `knowledge/domains/optics-light/rules.md`）
严格按公共契约编写 15 条可机检硬规则（`OPT-DIFF-01..05`、`OPT-FOV-01..05`、`OPT-LED-01..05`）。
每条必须包含：`规则 ID`、`硬阈值（可写进 Python if 语句）`、`物理机理`、`典型创客踩坑反例`、`证据等级`。
请在 `OPT-DIFF-01/02` 中给出常见半透 PLA / 磨砂亚克力 / 乳白亚克力的壁厚与混光距离比速查表；在 `OPT-FOV-01` 中给出 VL53L0X（25°）、BH1750（±60°）、OV2640（65°/120°）与 24 GHz 毫米波雷达（±60°）的窗口最小口径速查公式；在 `OPT-LED-02` 中给出 Seeed XIAO ESP32S3 经 74AHCT125 驱动 5V WS2812B 的推荐引脚与电路拓扑（避开 Strapping `D2=GPIO3` 与 UART0 `D6/D7=GPIO43/44`）。

### 交付物 2：8 张新增 COTS 光学与 LED 器件卡（`catalog/*.yaml`，目标入库 `catalog/optics-light/*.yaml`）
先读取 `../../scripts/validate_catalog.py` 确保 100% 符合必填字段 Schema（`evidence_level` 填 `E1_wiki_only`，严禁编造 E3；且严禁重复已有 `catalog/seeed-cots/` 中的 `led-ws2812b-5050`、`led-ring-ws2812b-24`、`grove-light-sensor`、`grove-vl53l0x`、`grove-vision-ai-v2`、`mmwave-24ghz-xiao`）：
1. `led-sk6812-rgbw-strip.yaml`（SK6812 RGBW 5V 60 珠/米灯带：单珠 80 mA 峰值、3000K/4000K 独立白光通道）
2. `ic-74ahct125-level-shifter.yaml`（74AHCT125 / SN74AHCT125N 四路 3.3V→5V 高速电平转换芯片：WS2812B 800 kHz 信号标准匹配）
3. `sensor-bh1750-ambient-light.yaml`（BH1750 / GY-302 I2C 数字环境光传感器模块：1–65535 lx、±60° 半角视场）
4. `sensor-vl53l1x-tof-4m.yaml`（VL53L1X 4 米 ToF 激光测距模块：27° FOV、940 nm 红外、需防盖片串扰隔离）
5. `sensor-pir-am312-mini.yaml`（AM312 微型人体红外热释电传感器 + 菲涅尔透镜：100° 锥角、透镜禁止被亚克力/玻璃遮挡）
6. `material-diffuser-translucent-pla.yaml`（半透白/自然色 PLA 3D 打印漫射壁工艺卡：推荐壁厚 0.8–2.4 mm、混光距 ≥ 0.8×pitch、Tg 55–60 °C）
7. `material-diffuser-opal-pmma-3mm.yaml`（3 mm 乳白/磨砂亚克力漫射板工艺卡：透光率 45–65%、激光切割均匀漫射）
8. `hardware-light-pipe-pmma-3mm.yaml`（Ø3 mm 实心亚克力导光柱工艺卡：全反射最小弯曲半径 ≥ 2×D、端面距 LED ≤ 1.5 mm）
```

---

## Track B 提示词：确定性 Python 门禁 `optics_gate.py` 与光学漫射/FOV 原语

```markdown
你正在为 `ai-digital-fabrication` 仓库构建 Wave 2-3 领域包 `optics-light`（漫射光柱、导光管与光学窗口），负责 **Track B（确定性 Python 门禁 + 参数化漫射/FOV/导光管原语 + 单元测试）**。

> 工作区边界：所有文件直接产出在当前目录（`tmp/optics-b-gate-cad/`）下，严禁修改主仓文件。

### 硬约束
- 100% 纯 Python 标准库（零第三方依赖），且必须兼容 macOS **Python 3.9**（严禁使用 Python 3.12 同引号嵌套 f-string）。
- 规则 ID 严格对齐公共契约全部 15 条：`OPT-DIFF-01..05`、`OPT-FOV-01..05`、`OPT-LED-01..05`。
- 禁止静默 PASS：缺失关键输入字段必须报 `FAIL` 或 `WARN`。

### 交付物 1：`optics_gate.py`（目标入库 `tools/fab_gates/optics_gate.py`）
CLI：`python3 optics_gate.py <optics-spec.json> [--out report.json]`
输入 `optics-spec.json` 包含：
- `diffusers` 列表（每项含 `name`, `led_count_in_zone`, `led_pitch_mm`, `mix_distance_mm`, `diffuser_material` 如 `translucent_pla`/`translucent_petg`/`frosted_pmma`/`opal_pmma`/`opaque`, `diffuser_wall_mm`, `zone_count`, `light_baffle_present`, `baffle_wall_mm`, `baffle_to_diffuser_gap_mm`, `light_trap_seam_declared`）
- `light_pipes` 列表（可选，若非空每项含 `name`, `pipe_dia_mm`, `bend_radius_mm`, `led_to_pipe_gap_mm`, `pipe_offset_mm`）
- `optical_windows` 列表（每项含 `name`, `sensor_type` 如 `tof`/`camera`/`ambient_light`/`pir`/`mmwave_radar`, `fov_h_deg`, `fov_v_deg`, `sensor_aperture_mm`, `window_standoff_mm`, `panel_thickness_mm`, `window_w_mm`, `window_h_mm`, `align_margin_mm`, `window_offset_mm`, `window_protection_declared`, `stray_light_shielded`, 以及 ToF 专属 `has_cover_glass`/`cover_gap_mm`/`tx_rx_optical_divider`/`ir_transmissive_cover` 与雷达专属 `metal_in_radar_fov`/`radome_wall_mm`/`radome_clearance_mm`）
- `led_system`（`led_type` 如 `ws2812b`/`sk6812_rgbw`, `led_count`, `per_led_max_ma`, `max_brightness_pct`, `software_current_limit_ma`, `supply_v`, `supply_max_a`, `mcu_peak_a`, `mcu_logic_v`, `led_vdd_v`, `level_shifter`, `data_series_resistor_ohm`, `bulk_cap_uf`, `led_on_mcu_3v3_ldo`, `power_injection_declared`, `led_continuous_w`, `enclosure_material`, `thermal_mitigation_declared`）

确定性检查逻辑必须涵盖全部 15 条规则，输出标准 JSON：`{status, failure_count, warning_count, failures, warnings, metrics}`，FAIL 退出码 1，PASS 退出码 0。

### 交付物 2：`optics_primitives.py`（目标入库 `tools/fab_cad/optics_primitives.py`）
提供纯标准库参数化光学几何辅助函数（返回标准字典规格，含 `gate_fields` 与 `rule_checks`，可直接驱动 CAD 与 `optics_gate.py` 复核）：
- `diffuser_cavity_spec(led_pitch_mm=7.5, target_mix_ratio=1.0, diffuser_material="translucent_pla", wall_mm=1.2, ring_dia_mm=66.0)`：计算满足 `OPT-DIFF-01/02` 的漫射光柱最小混光高度、漫射壁厚与内外径包络；
- `fov_window_aperture_spec(fov_h_deg=25.0, fov_v_deg=25.0, window_standoff_mm=4.0, panel_thickness_mm=2.0, sensor_aperture_mm=4.0, align_margin_mm=0.5)`：按 `OPT-FOV-01` 精确计算最小无遮挡开窗宽高（含倒角/沉孔外扩角建议）；
- `light_pipe_spec(pipe_dia_mm=3.0, bend_radius_mm=8.0, led_to_pipe_gap_mm=1.0, pipe_offset_mm=0.2)`：按 `OPT-DIFF-04` 校验全反射最小弯曲半径、端面耦合间隙与同轴度；
- `ws2812_power_budget_spec(led_count=24, led_type="ws2812b", max_brightness_pct=50.0, supply_v=5.0, supply_max_a=2.0, mcu_peak_a=0.35)`：按 `OPT-LED-01/03/04/05` 计算全白峰值电流、软件限流上限、推荐电容与持续热功耗。

### 交付物 3：`test_optics_gate.py`（目标入库 `tools/fab_gates/test_optics_gate.py`）
兼容同目录与合入后的 `../fab_cad/optics_primitives.py` 布局，至少 1 个全绿 `PASS` 夹具（触发 15/15 规则）+ ≥15 个定点 `FAIL` 反例（覆盖全部 15 条 `OPT-*` 规则）+ 关键字段缺失防静默 PASS 测试 + 原语函数单测，运行 `python3 test_optics_gate.py` 全绿。
```

---

## Track C 提示词：最小闭环标杆项目 PRD 与种子避坑账本

```markdown
你正在为 `ai-digital-fabrication` 仓库构建 Wave 2-3 领域包 `optics-light`（漫射光柱、导光管与光学窗口），负责 **Track C（最小闭环标杆项目 + 种子避坑账本）**。

> 工作区边界：所有文件直接产出在当前目录（`tmp/optics-c-benchmark/`）下，严禁修改主仓文件。

### 目标
设计一个柴火创客空间 1 天工作坊内即可完成、且能一次性触发 `optics_gate.py` ≥80%（目标 15/15）门禁的最小闭环标杆项目：**`09-ambient-presence-status-lamp`（桌面感知氛围状态灯：XIAO ESP32S3 + 24 珠 WS2812B 漫射光柱 + 74AHCT125 电平转换 + VL53L0X ToF 手势窗口 + BH1750 环境光窗口 + Ø3 mm 电源状态导光柱）**。

### 交付物 1：`optics-light-benchmark-prd.md`（目标入库 `docs/benchmarks/optics-light-benchmark-prd.md`，参照 `../../templates/project-prd-template.md`）
必须明确：
1. **产品定位与 MVP 边界**：
   - 主控：Seeed XIAO ESP32S3（复用 `catalog/seeed-cots/xiao-esp32s3.yaml`），驱动 24 珠 WS2812B 灯环（复用 `catalog/seeed-cots/led-ring-ws2812b-24.yaml`）+ I2C（VL53L0X + BH1750，**避开 Strapping `D2=GPIO3` 与 UART0 `D6/D7=GPIO43/44`**）；
   - 漫射与导光子系统：半透白色 PLA 圆柱漫射光柱（`wall_mm = 1.2 mm`，混光距离 `mix_distance_mm = 10.0 mm >= 0.8 * 8.6 mm` 无灯珠颗粒感）+ 内部双区不透明黑色遮光隔墙（区分底部状态环与顶部氛围光，隔墙厚 `1.6 mm`、贴合间隙 `0.2 mm`）+ 底座接缝阶梯遮光迷宫 + 侧面 1 根 Ø3 mm 亚克力导光柱（弯曲半径 `8.0 mm >= 2*3 mm`）引出板载电源指示灯；
   - 光学传感窗口：正面 VL53L0X ToF 手势窗口（25° FOV，无遮挡开窗，带透明 IR 保护盖片 + 发射/接收光学隔断垫片，距传感器 1.0 mm，周边遮蔽内部灯环杂散光）+ 顶面 BH1750 环境光自动调光窗口（±60° 视场角无遮挡）；
   - 电气与热安全：独立 5V/2A USB-C 供电 + 74AHCT125 3.3V→5V 电平转换 + 330 Ω 数据串联电阻 + 470 µF 电解电容 + 软件亮度钳位 50%（24×60 mA×0.5 = 0.72 A，+ 0.35 A MCU = 1.07 A ≤ 1.6 A）+ 底座散热对流孔（PLA 腔体防热软化）；
   - 明确不做内置锂电池、不做 220V 市电调光、不做外接屏幕。
2. **使用状态与交互（4 态）**：`IDLE 柔和呼吸` / `FOCUS 专注冷白` / `GESTURE 挥手切态（VL53L0X）` / `AUTO_DIM 暗室自动降亮（BH1750）`。
3. **关键光学与电学校核（E2_calc，严禁编造 E3）**：混光距离比、漫射壁厚、VL53L0X/BH1750 FOV 最小开窗口径解析推导、导光管弯曲半径、WS2812B 峰值电流与 5V/2A 80% 裕量、XIAO ESP32S3 引脚映射表。
4. **Stage 4 完整门禁命令链**：`optics_gate.py`（核心）+ `dfm_gate.py` + `budget_gate.py --density 1.24 --catalog-dir catalog` + `package_gate.py`，并附 15 条 `OPT-*` 规则覆盖矩阵（目标 14/15 或 15/15；若不含毫米波雷达则明确 `OPT-FOV-04` 为 N/A 或通过可选 24 GHz 雷达扩展位覆盖）。

### 交付物 2：`seed-pitfalls.yaml`（目标入库 `knowledge/domains/optics-light/seed-pitfalls.yaml`，参照 `../../templates/pitfalls.yaml`）
编写 6 条创客空间光学/LED 项目最高频真实踩坑项（每条含 `id`, `title`, `symptom`, `root_cause`, `prevention`, `check_rule_id` 对应公共契约 ID）：
1. `OPT-PIT-001`：WS2812B 灯珠紧贴漫射罩（混光距 < 0.5×灯珠间距），呈现刺眼亮点与斑马纹颗粒感
2. `OPT-PIT-002`：3.3V ESP32 GPIO 直接驱动 5V WS2812B 且无 330 Ω 串联电阻，灯珠随机乱闪、首珠变绿或死机
3. `OPT-PIT-003`：24 珠以上 WS2812B 全白无软件限流且挂开发板引脚供电，瞬态峰值拉塌 5V 轨导致 MCU 反复重启
4. `OPT-PIT-004`：VL53L0X ToF 传感器前加普通磨砂亚克力且无发收隔断，红外光在盖片内壁反射串扰导致永远测得 20 mm 假距离
5. `OPT-PIT-005`：摄像头/环境光/ToF 开窗按芯片尺寸直挖深孔未按 FOV 锥角外扩，视野四周严重暗角或测距失效
6. `OPT-PIT-006`：高密度灯带塞进密闭 PLA 漫射腔长亮满功率，腔内升温超 55 °C 导致 PLA 漫射罩软化塌陷
```
