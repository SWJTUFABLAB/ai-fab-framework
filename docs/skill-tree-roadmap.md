# 创客空间工程能力技能树路线图（Makerspace Engineering Skill Tree Roadmap）

> **核心目标**：以无人机领域包（`02-guarded-micro-drone`，v0.9.0）为方法论样板，按「高频横切底座 → 机电传感与机构 → 专项创客场景」三个波次，系统性扩展 `ai-digital-fabrication` 的可验证工程能力库。  
> **生产流程**：所有 Domain Pack 严格执行 [Domain Pack 五步收割 SOP](../templates/domain-pack-harvest.md)（A/B/C 三路并发收割 → 交叉裁决入库 → 轻量模型端到端盲测 → 摩擦点回流主仓 → 陈列馆上线）。

---

## 已固化基线（Baseline · v0.9.0）

| Domain Pack | 核心能力与工具链 | 核心门禁前缀 | 标杆项目 / 验收状态 |
| :--- | :--- | :--- | :--- |
| **`core-fdm-pcb`** | 参数化 2-流形 STL、正交三视图特征级对齐、KiCad 9 ERC/DRC、WebGL v2.0 3D 驾驶舱与 1:1 交互剖面 | `DFM-*`, `BUDGET-*`, `PKG-*` | `01-fab-genome` / `03-knob-light-pomodoro`（v0.9.0 PASS） |
| **`uav-micro-quad`** | 85 mm 室内护圈四轴：气动 96 射线遮挡检查、桨尖间隙、整机质量与 `cg_z` 重心核算、Betaflight 关键参数校验、COTS 飞控参考模式 | `UAV-AERO-*`, `UAV-MASS-*`, `UAV-ELEC-*`, `UAV-BF-*` | `02-guarded-micro-drone`（DS 4.1 Flash 端到端盲测 PASS） |

---

## Wave 1：高频横切底座（几乎所有创客项目都会复用）

| 顺位 | Domain Pack | 核心覆盖范围 | 拟建门禁前缀 | 拟补 COTS 目录 | 验收标杆项目 | 当前状态 |
| :---: | :--- | :--- | :--- | :--- | :--- | :--- |
| **W1-1** | **`power-battery`**<br>通用电源与锂电安全 | 1S–4S LiPo/18650 充放电与 Load-Sharing、防反接/反插、保险丝/PTC、线径压降与温升、电池仓防穿刺与膨胀余量、UVLO 滞回 | `PWR-SAFE-*`<br>`PWR-THERM-*`<br>`PWR-MECH-*`<br>`PWR-BOM-*` | 18650 电池盒、TP4056/BQ24074、IP5306、USB-C PD 诱骗板、XT30、JST-PH 2P、MT3608/MP1584 | [便携 2S 18650 USB-C 充放稳压电源盒](benchmarks/power-battery-benchmark-prd.md) | 🟢 **盲测通过 · 已回流**<br>[15 条红线](../knowledge/domains/power-battery/rules.md) · `power_gate.py`（14/14 PASS） |
| **W1-2** | **`laser-enclosure`**<br>激光切割箱体与板材结构 | 3 mm/5 mm 桦木板与亚克力 `kerf` 切缝补偿、指接榫（Finger Joint）与 T 型槽螺母、活页弯折（Living Hinge）、DXF/SVG 闭合轮廓与排料 | `LASER-KERF-*`<br>`LASER-JOINT-*`<br>`LASER-NEST-*`<br>`LASER-MAT-*` | 3/5 mm 亚克力与桦木板工艺卡、M3 方形螺母、尼龙六角铜柱、磁吸门碰 | [桌面激光切割 + 3D 打印混合工具收纳箱](benchmarks/laser-enclosure-benchmark-prd.md) | 🟢 **盲测通过 · 已回流**<br>[15 条红线](../knowledge/domains/laser-enclosure/rules.md) · `laser_gate.py`（29/29 PASS） |
| **W1-3** | **`desktop-iot`**<br>桌面 IoT 交互终端 | XIAO/ESP32-S3/C3 引脚避坑（strapping/ADC2）、OLED/墨水屏开窗与排线弯折、EC11/按键消抖、免胶水快拆卡扣/旋锁壳体、USB-C 插头外包络让位 | `IOT-PIN-*`<br>`IOT-HMI-*`<br>`IOT-ENCL-*` | 1.3" SH1106 OLED、2.9" 墨水屏、SHT40/SCD41、侧按开关、USB-C 插头外包络、无源蜂鸣器、M2.5 热熔螺母 | [一体化桌面环境监测与快捷控制终端](benchmarks/desktop-iot-benchmark-prd.md) | 🟢 **盲测通过 · 已回流**<br>[15 条红线](../knowledge/domains/desktop-iot/rules.md) · `iot_gate.py`（26/26 PASS） |

---

## Wave 2：运动机构、声学与光学（中阶机电一体化项目）

| 顺位 | Domain Pack | 核心覆盖范围 | 拟建门禁前缀 | 验收标杆项目 | 当前状态 |
| :---: | :--- | :--- | :--- | :--- | :--- |
| **W2-1** | **`motion-mechanism`**<br>舵机/步进/连杆与齿轮传动 | SG90/MG90S/N20/28BYJ-48 扭矩与堵转电流余量、渐开线齿轮模数与中心距、舵机臂与连杆全行程扫掠零干涉 | `MECH-TORQ-*`, `MECH-GEAR-*`, `MECH-SWEEP-*` | [双轴桌面联动云台（`07-dual-axis-desktop-gimbal`）](benchmarks/motion-mechanism-benchmark-prd.md) | 🟢 **盲测通过 · 已回流**<br>[15 条红线](../knowledge/domains/motion-mechanism/rules.md) · `mech_gate.py`（83/83 PASS） |
| **W2-2** | **`acoustic-audio`**<br>扬声器音腔与麦克风阵列 | 腔体等效容积、开孔率与防共振筋、声学短接隔离、麦克风拾音孔防遮挡与防风噪棉位 | `AUDIO-CAV-*`, `AUDIO-MIC-*`, `AUDIO-PWR-*` | [离线桌面语音助手音箱（`08-offline-voice-assistant-box`）](benchmarks/acoustic-audio-benchmark-prd.md) | 🟢 **盲测通过 · 已回流**<br>[15 条红线](../knowledge/domains/acoustic-audio/rules.md) · `audio_gate.py`（29/29 PASS） |
| **W2-3** | **`optics-light`**<br>漫射光柱、导光管与光学窗口 | 半透 PLA/亚克力壁厚与混光距离（避免灯珠颗粒感）、WS2812B 电平匹配与限流钳位、雷达/红外/摄像头 FOV 锥角无遮挡 | `OPT-DIFF-*`, `OPT-FOV-*`, `OPT-LED-*` | [桌面感知氛围状态灯（`09-ambient-presence-status-lamp`）](benchmarks/optics-light-benchmark-prd.md) | 🟢 **盲测通过 · 已回流**<br>[15 条红线](../knowledge/domains/optics-light/rules.md) · `optics_gate.py`（107/107 PASS） |

---

## Wave 3：专项创客空间与户外/高功场景

| 顺位 | Domain Pack | 核心覆盖范围 | 拟建门禁前缀 | 验收标杆项目 | 当前状态 |
| :---: | :--- | :--- | :--- | :--- | :--- |
| **W3-1** | **`thermal-highpower`**<br>高功率散热与风道 | 大功率 LED/MOSFET/DC-DC 功耗温升估算、散热片与 3010/4010 风扇进出风截面积、PETG/ABS 耐温红线（禁 PLA 贴热源） | `THM-TEMP-*`, `THM-FLOW-*`, `THM-MAT-*` | [便携 20W COB 摄影补光灯（`10-compact-20w-cob-video-light`）](benchmarks/thermal-highpower-benchmark-prd.md) | 🟢 **盲测通过 · 已回流**<br>[15 条红线](../knowledge/domains/thermal-highpower/rules.md) · `thermal_gate.py`（31/31 PASS） |
| **W3-2** | **`outdoor-weatherproof`**<br>户外防雨与耐候壳体 | 百叶防雨罩、侧向滴水弯、防水格兰头（PG7/M12）、O 型圈压紧率、ASA/PETG 防紫外线与冷凝排水孔 | `ENV-SEAL-*`, `ENV-DRIP-*`, `ENV-MAT-*` | [太阳能户外气象监测节点（`11-solar-outdoor-weather-node`）](benchmarks/outdoor-weatherproof-benchmark-prd.md) | 🟢 **盲测通过 · 已回流**<br>[15 条红线](../knowledge/domains/outdoor-weatherproof/rules.md) · `outdoor_gate.py`（34/34 PASS） |
| **W3-3** | **`cnc-milling-fixture`**<br>桌面 CNC 铣削与工装夹具 | 内角清角（Dogbone/T-bone 过切补偿）、刀具直径最小内半径、压板避让区、木/铝件阶梯加工公差 | `CNC-TOOL-*`, `CNC-DOG-*`, `CNC-FIX-*` | [6061 铝合金桌面传感器底盘与定位工装夹具（`12-cnc-aluminum-sensor-chassis-fixture`）](benchmarks/cnc-milling-fixture-benchmark-prd.md) | 🟢 **盲测通过 · 已回流**<br>[15 条红线](../knowledge/domains/cnc-milling-fixture/rules.md) · `cnc_gate.py`（32/32 PASS） |

---

## 推进节奏与验收红线

1. **Wave 1–3 全绿收官（9/9 🟢）**：全部 3 个波次共 9 个领域包（`power-battery` / `laser-enclosure` / `desktop-iot` / `motion-mechanism` / `acoustic-audio` / `optics-light` / `thermal-highpower` / `outdoor-weatherproof` / `cnc-milling-fixture`）均已完成三路收割、交叉入库、低成本模型盲测与摩擦点回流。
2. **门禁必须可独立运行**：每个 Pack 的 `*_gate.py` 必须能被 `projects/<id>/` 与跨领域项目（例如 `desktop-iot` + `power-battery` 组合）直接复用。
3. **每次盲测必须留痕**：盲测结果与暴露的工具链缺陷必须形成具体 commit 回流主仓，驱动主仓版本号演进。
