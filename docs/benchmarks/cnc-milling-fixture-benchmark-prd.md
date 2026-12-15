# 标杆项目一页纸 PRD｜12-cnc-aluminum-sensor-chassis-fixture（6061 铝合金桌面传感器底盘与定位工装夹具）

> **领域包**：`cnc-milling-fixture`（桌面 CNC 铣削与工装夹具）· Wave 3-3 最小闭环标杆
> **复刻门槛**：普通创客空间（桌面 3018/6040 级 CNC + Ø3.175 铝用单刃立铣刀 + 卡尺 + 高度对刀块 + 手丝锥 M3 + 电烙铁/热风枪 + 一台可跑 Python 3.9 的电脑），1 天；一次性触发 `cnc_gate.py` ≥80% 检查项（本设计 **15/15 硬 PASS**，见 §7 覆盖矩阵）。
> **证据诚实**：本 PRD 所有数值为 `E1_wiki_only`（器件规格/官方 Wiki/刀具切削常识）或 `E2_cad_verified`（解析几何/材料体积核算）；`E3_physical_verified` 一律留待复刻实测后回写，**严禁预填**。切削参数（转速/进给/切深）与来料实测（板厚、铝板平整度、销孔实际间隙）在本稿中给出保守设计值并标注待实测复核，不是实测值。

## 1. 产品一句话与使用场景

- **项目名称**：`12-cnc-aluminum-sensor-chassis-fixture`
- **解决什么问题 / 带来什么体验**：桌面传感器（温湿度等）通常散落为“裸板 + 飞线 + 胶布”，既不好看也不稳。本设计用一块 90×65×10 mm 的 6061-T6 铝合金底盘，数控铣出 XIAO ESP32S3 与 SHT40 温湿度传感器的直角嵌槽（Dogbone 清角、不攻丝、背面沉孔），配合一块 150×120×18 mm 桦木多层板可复用工装底板（牺牲垫板 + 3 颗非对称定位销 + M6 压板），把传感器稳当嵌入金属底座，实现“一天内铣完、装完、上电读到温湿度”的最小闭环；同时作为 `cnc-milling-fixture` 领域包的最小闭环标杆与低成本模型盲测考题（Stage 0→5 全门禁）。
- **目标使用者**：创客空间会员 / 工作坊学员（1 天复刻）；后续作为领域包盲测基准项目。

## 2. 核心加工与装夹状态机（4 阶段）

| 状态 | 触发/进入条件 | 加工与反馈 | 工装/装夹 | 约束与红线 |
|---|---|---|---|---|
| **OP0_FIXTURE_PREP 工装底板预制** | 首件开机，先做可复用夹具 | 桦木底板钻 3× Ø6 非对称销孔 + 4× M6 预埋木牙螺母孔，压入木牙螺母；底板四角用 T 型槽压板锁上机床 | 底板兼牺牲垫板；底板→机床 = 4 处 T 型槽压板 | `spoilboard_present=true`；销孔配合制 H7/m6；压板最高 18 mm |
| **OP1_ROUGH_POCKET 正面开腔清角** | 铝毛坯对刀后装夹 | 铣 XIAO/SHT40 直角嵌槽（Dogbone 清角）、Ø6 定位基准通孔、M6 夹具通孔、M3 盲孔、外轮廓（`fixture_bolts` 直锁） | 铝件→底板 = 4× M6 螺栓直锁；`setup_count` 第 1 次 | 最深型腔 6.5 mm；单次切深 0.6 mm；步距 0.35；`safe_z=26` |
| **OP2_FLIP_BACK 翻面基准销定位** | 正面完成后翻面 | 3 颗非对称 Ø6 销定位防装反，铣背面沉孔/通风孔/去基准边圆角 | 3 颗定位销 + 底板兼垫板；`setup_count` 第 2 次 | `flip_datum_asymmetric=true`，翻面 180° 装反物理无法插入 |
| **OP3_DEBURR_ASSEMBLY 去毛刺与嵌装** | 铣削完成下机 | 手工去毛刺/倒角，M3 盲孔手攻（留 2.5 mm 退刀底隙），嵌 XIAO ESP32S3 + SHT40，上电读到温湿度 | 手工台钳 + 手丝锥 | `edge_deburr_declared=true`；不做数控攻丝 |

**迁移规则**：OP0 只需首件做一次（可复用工装底板，重复装夹精度靠 3 销保证）；OP1↔OP2 用翻面销定位切换，不重对刀（WCS 基准边在 OP1 已定，OP2 用同一销系平移）；任意阶段若 `cnc_gate.py` 报 FAIL 即停机上机，修复 `cnc-spec.json` 后重跑。**防装反由非对称销承担，装夹力由 M6 螺栓/tabs 承担（定位与夹紧解耦）**。

## 3. 功能边界（做与不做）

- **本期必做（MVP）**：
  - [ ] 6061-T6 铝合金底盘 90×65×10 mm：XIAO ESP32S3 直角沉槽（23.5×19.5×2.6 mm）+ SHT40 温湿度传感器直角腔（42×22×6.5 mm，最深），全部直角用 Dogbone 清角
  - [ ] Ø3.175 mm（1/8"）单刃铝用硬质合金立铣刀（刃长 12 mm）：单次切深 0.6 mm、步距 0.35、深径比 ≤ 2.05
  - [ ] 150×120×18 mm 桦木多层板可复用工装底板兼牺牲垫板（`spoilboard_present=true`，通孔过切 0.8 mm）
  - [ ] 3× Ø6×20 mm 304 不锈钢非对称定位销（翻面零装反）+ 4× M6 预埋木牙螺母 + T 型槽压板（`safe_z=26 mm`）
  - [ ] 外轮廓 `fixture_bolts`（4× M6 预钻工装孔螺栓直锁）为主，4 处 `tabs`（宽 4 mm / 厚 1.5 mm）为备用防飞件
  - [ ] M3 盲孔手攻（4 处，退刀底隙 2.5 mm）+ 背面沉孔/通风孔（SHT40 透气）
  - [ ] XIAO ESP32S3（I2C 读 SHT40，复用 `catalog/seeed-cots/xiao-esp32s3.yaml`）+ Grove SHT40（复用 `catalog/desktop-iot/sensor-sht40-breakout.yaml`）
  - [ ] 参数化 `cnc-spec.json`（驱动 `cnc_gate.py`）+ 底盘/底板 STL 导出
- **本期明确不做（防范围蔓延）**：
  - [ ] **不做 4 轴/5 轴联动斜面**：全部特征 2.5D，仅 3 轴 + 双面翻面
  - [ ] **不做内螺纹数控铣削**：M3 盲孔只钻不铣牙，手攻（退刀底隙 2.5 mm）
  - [ ] **不做阳极氧化/化工池工艺**：表面只做手工去毛刺，不引入化学表面处理
  - [ ] 不做螺旋下刀斜插粗加工（`ramp` 可选但非硬约束）、不做恒接触角高速摆线（桌面机不适用）
  - [ ] 不换刀（全程 Ø3.175 单刃铝用刀；工装底板钻孔另用 Ø6 钻头，不计入铣削红线）

## 4. 物理、切削与工装校核（E2_calc，严禁编造 E3）

- **整体与毛坯尺寸（E2_calc）**：成品底盘 90×65×10 mm；毛坯单边余量 10 mm → 毛坯 **110×85×10 mm**。毛坯体积 `11.0 × 8.5 × 1.0 = 93.5 cm³`，质量 `93.5 × 2.70 = 252.45 g ≈ 252.5 g`（6061 密度 2.70 g/cm³）。成品底盘扣除两腔/孔/清角后体积约 `51.1 cm³`，质量约 `138 g`（E2 估，以 `budget_gate.py` 实测 STL 体积为准）。
- **最小内角半径与 Dogbone 几何（CNC-TOOL-01 / CNC-DOG-01，E2_calc）**：刀具半径 `R_t = D/2 = 3.175/2 = 1.5875 mm`；Dogbone 圆孔半径 `relief_radius_mm = 1.70 mm ≥ R_t + 0.05 = 1.6375 mm` ✓，同时 `1.70 ≥ D/2 + 0.1 = 1.6875 mm` ✓。工程上采用两种明确清角约定之一（CAM 工单须声明）：① **标准 45° 内偏过角**：圆心相对名义直角点沿槽内 45° 对角内偏 `(r/√2, r/√2) ≈ (1.20, 1.20) mm`，圆心距角点恰好等于 `r = 1.70 mm`，使清角圆周穿过名义角点（最大耳状过切深度约 `r(1 − 1/√2) ≈ 0.50 mm`）；② **圆心落角点（center-at-corner）**：圆心直接放在名义角点 `(0, 0)`，半径 `r = 1.70 mm`，清角余量更充裕但局部过切更明显。清角余隙 `r − R_t = 0.11 mm`（≥ 0.05 红线余量 0.06 mm）；清角残壁（过切圆外缘到相邻特征/外轮廓最小净壁厚）`relief_remaining_wall_mm = 3.0 mm ≥ 2.0 mm` ✓（CNC-DOG-02）。**选 Dogbone（45° 对角退刀）而非 T-bone**：方形嵌件四角让位最省、残壁最大；T-bone（单轴退刀槽）用于窄长直角槽，本设计不采用。
- **最窄槽宽（CNC-TOOL-02，E2_calc）**：XIAO 沉槽短边 19.5 mm、SHT40 腔短边 22.0 mm，`min_slot_width_mm = 19.5 mm ≥ D × 1.05 = 3.33 mm` ✓（`≥ 1.15 × D = 3.65 mm` 的精加工余量建议亦满足）。
- **深径比与有效刃长（CNC-TOOL-03，E2_calc）**：`max_pocket_depth_mm = 6.5 mm ≤ tool_flute_length_mm = 12.0 mm` ✓；深径比 `6.5 / 3.175 = 2.05 ≤ 4.0` ✓（远离 4.0–5.0 WARN 带与 >5.0 硬 FAIL）。底板残厚 `min_floor_thickness_mm = 10.0 − 6.5 = 3.5 mm`，侧壁 `min_wall_thickness_mm = 3.0 mm`：铝件残厚红线 1.5 mm，均满足（CNC-TOOL-04）。
- **单次切深与步距（CNC-TOOL-05，E2_calc）**：`stepdown_doc_mm = 0.6 mm ≤ min(0.35 × 3.175, 1.0) = 1.0 mm` ✓（`0.6 × D = 1.905 mm` 为硬 FAIL 上限，0.6 远低于）；`0.6 / 3.175 = 0.19×D ∈ [0.19, 0.35]×D` 保守区。`stepover_ratio = 0.35 ∈ [0.25, 0.50]` ✓（>0.70 硬 FAIL）。6.5 mm 型腔分层刀数 `ceil(6.5/0.6) = 11` 层（前 10 层 0.6 mm + 末层 0.5 mm）。
- **切削参数速查（桌面 3018/6040，主轴 10000–24000 rpm，E1_datasheet + E2_calc 保守值，待实测复核）**：

| 材料 | 刀具 | 转速 rpm | 进给 mm/min | 单次切深 mm | 步距 |
|---|---|---|---|---|---|
| 6061 铝 | Ø3.175 单刃铝用 | 12000–16000 | 350–500 | 0.6 | 0.35 |
| 桦木多层板 | Ø6 双刃平底（Track A） | 14000–18000 | 800–1200 | 2.0（≤ 0.6×6） | 0.4 |
| 桦木多层板 | Ø3.175 单刃 | 14000–18000 | 400–700 | 1.0（≤ 0.6×3.175） | 0.4 |

- **压板避让与安全抬刀（CNC-FIX-01，E2_calc）**：T 型槽压板与最近刀路水平净空 `clamp_xy_clearance_mm = 12.0 ≥ 8.0` ✓（<4.0 硬 FAIL）；`max_clamp_height_mm = 18.0`，`safe_z_mm = 26.0 ≥ 18.0 + 5.0 = 23.0` ✓（`<= max_clamp_height` 跨移撞夹具硬 FAIL）。压紧点数 `clamp_points_count = 4 ≥ 2`（`part_length_mm = 90 < 120`，4 点已超保底，防抬刀振颤，CNC-FIX-04）。
- **牺牲垫板与通孔过切（CNC-FIX-02，E2_calc）**：底盘含通轮廓切穿 + 3× Ø6 定位通孔 + 4× Ø6.4 夹具通孔 + SHT40 通风孔 → `has_through_cuts = true`、`spoilboard_present = true`（桦木底板兼牺牲垫板，不切铝台面）；`through_cut_overtravel_mm = 0.8 ∈ [0.3, 1.5]` ✓（>3.0 切坏底板/T 槽硬 FAIL，<0.1 WARN）。
- **小件防飞件（CNC-FIX-03）**：`workholding_method = "fixture_bolts"`（4× M6 螺栓穿过铝件 Ø6.4 预钻孔直锁到底板预埋木牙螺母），外轮廓最后一刀零件已被螺栓压死。备用方案 `"tabs"`：`tab_count = 4`、`tab_width_mm = 4.0 ≥ 3.0`、`tab_thickness_mm = 1.5 ≥ 1.0`，切完挫除。
- **毛坯余量与多点压紧（CNC-FIX-04）**：`stock_margin_xy_mm = 10.0 ≥ 5.0` ✓（fixture_bolts 直锁时允许 ≥ 2.0，本设计用 10 mm 更稳）。
- **非对称翻面销坐标（CNC-DOG-03 / CNC-FIX-05，E2_calc）**：`setup_count = 2`、`flip_datum_pins_count = 3 ≥ 2`、`flip_datum_asymmetric = true`。三销相对底盘左下角（原点）坐标：**P1(10, 10)、P2(80, 10)、P3(45, 55)**（单位 mm，均在成品轮廓内、避开两腔）。绕底盘中心 (45, 32.5) 做 180° 翻转：P1→(80, 55)、P2→(10, 55)、P3→(45, 10)，与原始三销 (10,10)/(80,10)/(45,55) **均不重合** → 翻面装反 180° 时销孔对不上销钉，物理无法插入，防装反 ✓。三颗 Ø6×20 mm 304 销同时满足 `CNC-FIX-05` 的 `fixture_dowel_pins = 3 ≥ 2`（可复用工装底板）。
- **通孔/销孔/盲孔攻丝公差（CNC-DOG-04，E2_calc）**：M6 夹具螺栓通孔 Ø6.4 → `clearance_hole_delta_mm = 0.4 ∈ [0.2, 0.6]` ✓（M3 盖板螺钉 Ø3.2、delta 0.2 为次要值）；定位销孔声明 `dowel_pin_fit_declared = true`（Ø6 H7 孔 / m6 销，过渡配合，轻压入可拆，保证重复装夹精度）；`has_tapped_holes = true`（4× M3 盲孔手攻）→ `blind_tap_relief_mm = 2.5 ≥ 2.0` ✓（<1.0 断丝锥硬 FAIL）。
- **去毛刺与基准平整（CNC-DOG-05）**：`edge_deburr_declared = true`（OP3 手工倒角/去毛刺，外露棱边 R≈0.2 手感圆滑）；`datum_edge_flatness_declared = true`（OP1 基准边先精铣一刀保证直线度，贴合基准面无圆角干涉）。
- **对刀与重复定位（CNC-FIX-05）**：`wcs_origin_declared = true`（WCS 原点取毛坯左下角，XY 以基准边对刀，Z 以高度对刀块/纸片法 touch-off）；`z_probe_or_touch_off_declared = true`；`uses_fixture_plate = true`、`fixture_dowel_pins = 3 ≥ 2`。
- **器件嵌装（复用卡）**：XIAO ESP32S3 板 21.0×17.5 mm（E2 核验），沉槽 23.5×19.5 mm 各边留 1.0 mm 间隙 + USB-C 端 12 mm 缺口齐平底板边；XIAO 卡注明“无独立安装孔，用 2×7 排针焊/插固定”，本设计沉槽底留焊脚避让、不攻 XIAO 螺钉。SHT40 Grove 板 40×20 mm（E1），腔 42×22 mm 各边 1.0 mm，深 6.5 mm 容纳板厚 + Grove 插座走线弯折，腔底开通风孔组朝环境空气（卡内热隔离要求）。

**种子坑 → 本标杆对策**（详见 `knowledge/domains/cnc-milling-fixture/seed-pitfalls.yaml`）：

| 种子坑 | 对策 |
|---|---|
| CNC-PIT-001 方槽未加 Dogbone/T-bone 清角 | XIAO/SHT40 所有直角用 Dogbone，`relief_radius=1.70 ≥ D/2+0.05` |
| CNC-PIT-002 safe_z 低于压板螺柱高度 | `safe_z=26 ≥ max_clamp_height(18)+5=23` |
| CNC-PIT-003 贪快下刀 >1.5 mm 且多刃刀积屑瘤断刀 | 单刃铝用刀 + 单次切深 0.6 mm（0.19×D） |
| CNC-PIT-004 通轮廓未放牺牲垫板/过切太深 | 桦木底板兼牺牲垫板 + 过切 0.8 mm |
| CNC-PIT-005 小件未留 tabs/未锁紧飞出 | `fixture_bolts` 直锁为主 + 4 处 tabs（4×1.5 mm）备用 |
| CNC-PIT-006 双面对称两销翻面装反 | 3 颗非对称销 (10,10)/(80,10)/(45,55)，180° 翻转不重合 |

## 5. 初步材料与五金/器件选型（catalog 卡以总控合并后 `catalog/cnc-milling-fixture/` 为准）

| 子系统 | 拟选规格 / SKU | catalog 核验 | 备注 |
|---|---|---|---|
| 铝毛坯 | 6061-T6 铝合金板 110×85×10 mm | Track A `stock-aluminum-6061-t6-10mm.yaml`（E1） | 密度 2.70 g/cm³，毛坯质量 ≈ 252.5 g |
| 铝用刀具 | Ø3.175 mm（1/8"）单刃铝用硬质合金立铣刀，刃长 12 mm | Track A `endmill-carbide-3.175mm-1flute-alu.yaml`（E1） | 6061 防粘刀 |
| 工装底板 | 18 mm 桦木多层板 150×120 mm | Track A `stock-birch-plywood-18mm-spoilboard.yaml`（E1） | 密度 0.68 g/cm³，兼牺牲垫板 |
| 定位销 | Ø6×20 mm 304 不锈钢圆柱定位销 DIN 6325 ×3 | Track A `fixture-dowel-pin-6x20-ss304.yaml`（E1） | H7/m6 过渡配合 |
| 压板 | M6 T 型槽压板与阶梯垫块套件 | Track A `fixture-t-slot-step-clamp-m6.yaml`（E1） | 压板最高 18 mm |
| 木牙螺母 | M6 预埋木牙螺母（螺纹嵌套）×4 | Track A `fixture-threaded-insert-m6-wood.yaml`（E1） | 嵌入桦木底板，接收 M6 螺栓 |
| 主控 MCU | Seeed XIAO ESP32S3（113991114） | `catalog/seeed-cots/xiao-esp32s3.yaml`（E2） | 5V USB-C IN / 3.3V Logic；排针焊/插固定 |
| 温湿度传感器 | Grove - SHT40 I2C（101021032） | `catalog/desktop-iot/sensor-sht40-breakout.yaml`（E1） | I2C 0x44；腔底开通风孔 |
| 夹具螺栓 | M6×20 内六角 ×4 | 通用件（待建紧固件通用卡） | 穿过铝件 Ø6.4 通孔直锁底板 |
| 手攻 | M3 手丝锥 + Ø2.5 钻头 ×4 | 通用件 | 盲孔手攻，退刀底隙 2.5 mm |

## 6. Stage 1｜概念草图与结构分解（盲测时必出图，此处为文字基准）

- **自下而上的分件（机床台面 → 成品）**：机床铝型材 T 槽台面 — 4 处 M6 T 型槽压板（高 18 mm）压住 — 桦木多层板工装底板（150×120×18，兼牺牲垫板）— 底板内 3× Ø6 非对称销孔 + 4× M6 预埋木牙螺母 — 铝件毛坯（110×85×10）经 4× M6 螺栓直锁 / 或 tabs — 成品底盘（90×65×10）铣出 XIAO 沉槽 + SHT40 腔 + 背面沉孔通风孔。
- **俯视布局（底盘 90×65，原点左下，单位 mm）**：

```
        ← 90 mm →  (成品底盘；毛坯外包络 110×85，单边余量 10)
   ┌──────────┬──────────────────────────┬──────────┐
   │P1(10,10) │  XIAO 沉槽 23.5×19.5×2.6  │P2(80,10) │  ← 下缘三销之二 + 夹具螺栓区
   │          │  (USB-C 端齐平底板边)     │          │
   ├──────────┴──────────────────────────┴──────────┤
   │   SHT40 腔 42×22×6.5（最深；腔底通风孔组）        │
   │   P3(45,55)（上缘单销，非对称防装反）             │  ← 上缘
   └─────────────────────────────────────────────────┘
   4× M6 夹具螺栓孔（Ø6.4）预钻直锁底板；外轮廓 fixture_bolts 为主、4 处 tabs 备用
```

- **分件与连接**：铝件通过 4× M6 螺栓（穿过 Ø6.4 通孔）直锁到底板预埋木牙螺母，正面加工用 `fixture_bolts`，翻面用 3× Ø6 非对称销定位后再压紧；XIAO 用 2×7 排针焊/插固定于沉槽，SHT40 用其 M2 孔固定并朝腔底通风孔采气；走线：SHT40 的 Grove 4P 线从腔侧线槽引到 XIAO I2C（D4/D5）。无胶水、无自攻钉、无数控攻丝。
- **电源树与信号框图**：USB-C 5V → XIAO ESP32S3（5V IN）；XIAO 3.3V/5V → Grove SHT40（I2C 0x44，SDA=D4/SCL=D5）；GND 星形汇接。信号线走细硅胶线，避开 D2 Strapping 与 D6/D7 UART0（与本包无关，但固件默认规范沿用）。
- **工装底板排布（150×120，原点左下，E2_calc）**：铝件毛坯居中，底板四周各留约 12–30 mm 让位给 T 型槽压板；3 销孔按底盘坐标平移到底板对应位置；4× M6 木牙螺母与铝件 Ø6.4 孔对位。

## 7. Stage 4｜门禁验收命令链（硬门禁，全 PASS 才可 Stage 5）

前置：按 `projects/12-cnc-aluminum-sensor-chassis-fixture/` 建仓（`design/cnc-spec.json`、`design/exports/*.stl`、`design/genome.json`、`bom.csv`、`guide/index.html`、`log/`）。`cnc-spec.json` 含 `stock_and_tool / features / fixture` 三段（字段契约见 Track B）。

```bash
# 1) CNC 领域门禁（本包核心；≥80% 检查项须被真实触发，failure_count == 0）
python3 tools/fab_gates/cnc_gate.py projects/12-cnc-aluminum-sensor-chassis-fixture/design/cnc-spec.json \
  --out projects/12-cnc-aluminum-sensor-chassis-fixture/log/cnc_report.json

# 2) 几何 DFM 代理：底盘/底板 STL 水密/严格 2-流形/法线朝外 + 2×2 四视图
python3 tools/fab_gates/dfm_gate.py projects/12-cnc-aluminum-sensor-chassis-fixture/design/exports \
  --render projects/12-cnc-aluminum-sensor-chassis-fixture/design/exports/qa_views.png

# 3) 预算与 BOM 一致性（STL 体积 vs genome.json、bom.csv 行数学、catalog 卡存在性；6061 铝密度 2.70）
python3 tools/fab_gates/budget_gate.py projects/12-cnc-aluminum-sensor-chassis-fixture \
  --density 2.70 --catalog-dir catalog

# 4) 驾驶舱链接 + 6 目录制造 ZIP 解压实测（0 断链）
python3 tools/fab_gates/package_gate.py projects/12-cnc-aluminum-sensor-chassis-fixture/guide/index.html
python3 tools/fab_gates/package_gate.py projects/12-cnc-aluminum-sensor-chassis-fixture/delivery.zip
```

**验收判据**：四条链退出码全 0；`cnc_report.json` 中 `failure_count == 0` 且无静默 PASS（缺字段必须 FAIL/WARN）；下表覆盖 ≥12/15（80%）。合并入库后另跑 `python3 scripts/validate_repo.py` 须 0 errors / 0 warnings。

**门禁覆盖矩阵（15 条公共契约 → 触发方式）**：

| 规则 ID | 标杆触发点（`cnc-spec.json` 声明值） | 预期 |
|---|---|---|
| CNC-TOOL-01 最小内角半径 | `min_internal_corner_radius_mm=1.70 ≥ D/2+0.1=1.6875` | PASS（反例：1.0 < D/2 硬 FAIL） |
| CNC-TOOL-02 最窄槽宽 | `min_slot_width_mm=19.5 ≥ 3.175×1.05=3.334` | PASS（反例：2.0 < D FAIL） |
| CNC-TOOL-03 深径比 + 刃长 | `max_pocket_depth=6.5 ≤ flute 12.0`；`6.5/3.175=2.05 ≤ 4.0` | PASS（反例：13.0 超刃长或深径比 5.5 FAIL） |
| CNC-TOOL-04 薄壁 + 底板残厚 | 铝 `min_wall=3.0 ≥ 1.5`、`min_floor=3.5 ≥ 1.5` | PASS（反例：wall 0.8 FAIL） |
| CNC-TOOL-05 DOC + 步距 | `stepdown_doc=0.6 ≤ min(0.35×3.175,1.0)`；`stepover=0.35∈[0.25,0.50]` | PASS（反例：DOC 2.0>0.6D 或 stepover 0.8 FAIL） |
| CNC-DOG-01 直角嵌件清角 | `has_rectangular_mating_pocket=true`、`corner_relief_type=dogbone`、`relief_radius=1.70 ≥ 1.6375` | PASS（反例：`none` 或 1.2 FAIL） |
| CNC-DOG-02 清角残壁 | `relief_remaining_wall_mm=3.0 ≥ 2.0` | PASS（反例：0.8 FAIL） |
| CNC-DOG-03 禁倒扣 + 翻面定位 | `has_undercut=false`、`setup_count=2`、`flip_datum_pins_count=3`、`flip_datum_asymmetric=true` | PASS（反例：`asymmetric=false` 或 1 销 FAIL） |
| CNC-DOG-04 公差 + 销孔 + 盲孔攻丝 | `clearance_hole_delta=0.4∈[0.2,0.6]`、`dowel_pin_fit_declared=true`、`has_tapped_holes=true`、`blind_tap_relief=2.5 ≥ 2.0` | PASS（反例：0.05 或 relief 0.8 FAIL） |
| CNC-DOG-05 去毛刺 + 基准平整 | `edge_deburr_declared=true`、`datum_edge_flatness_declared=true` | PASS（反例：`false` FAIL） |
| CNC-FIX-01 压板避让 + safe_z | `clamp_xy_clearance=12 ≥ 8`、`safe_z=26 ≥ 18+5=23` | PASS（反例：3.0 或 20 FAIL） |
| CNC-FIX-02 牺牲垫板 + 过切 | `has_through_cuts=true`、`spoilboard_present=true`、`through_cut_overtravel=0.8∈[0.3,1.5]` | PASS（反例：无垫板或 4.0 FAIL） |
| CNC-FIX-03 防飞件 | `workholding_method=fixture_bolts`（备用 tabs：4×4.0×1.5） | PASS（反例：`none` FAIL） |
| CNC-FIX-04 毛坯余量 + 压紧点数 | `stock_margin_xy_mm=10 ≥ 5`、`clamp_points_count=4 ≥ 2`（90<120） | PASS（反例：3.0 FAIL） |
| CNC-FIX-05 对刀 + 重复定位 | `wcs_origin_declared=true`、`z_probe_or_touch_off_declared=true`、`uses_fixture_plate=true`、`fixture_dowel_pins=3 ≥ 2` | PASS（反例：1 销或 `false` FAIL） |

**设计触发 15/15 硬 PASS = 有效覆盖 15/15 = 100%（保底 12/15 = 80%）**。本设计**无 N/A**——所有 15 条规则均被真实触发；若某 COTS 卡/材料卡未入库导致 `budget_gate.py` 卡存在性告警，以总控合并 Track A 的 `catalog/cnc-milling-fixture/*.yaml` 为准。

## 8. 复刻时间预算与成本（1 天）

- **上午**：领料与 PRD 签核（30 min）→ 工装底板预制（钻孔 + 埋木牙螺母 + 压板上机，40 min）→ 铝件对刀装夹（20 min）→ 参数化建模 + 出 `cnc-spec.json` + `cnc_gate.py`（80 min）→ 首件正面铣削（约 60 min，含分 11 层开腔 + 清角 + 钻孔 + 外轮廓）。
- **下午**：翻面定位销装夹（15 min）→ 背面沉孔/通风孔铣削（约 30 min）→ 去毛刺 + M3 手攻 + 嵌装 XIAO/SHT40（50 min）→ 上电读到温湿度 + E3 回写 `log/`（30 min）→ 四条门禁链 + 驾驶舱 + 制造 ZIP（50 min）→ 人类验收（15 min）。
- **BOM 预算**：≈ ¥100–180（E2 估算，以 `bom.csv` 实价为准）；6061 铝毛坯 ≈ ¥15–30、桦木底板 ≈ ¥10–20、Ø3.175 铝用刀 ≈ ¥10–20、Ø6 定位销 ×3 ≈ ¥5–10、M6 压板套件/木牙螺母/螺栓 ≈ ¥15–30、XIAO ESP32S3 ≈ ¥50–60、Grove SHT40 ≈ ¥15–25、M3 手丝锥/钻头 ≈ ¥5–15。
- **整机重量**：≈ 0.39–0.47 kg（E2_calc，铝底盘 ≈ 138 g + 桦木底板 ≈ 220 g + 定位销 ≈ 13 g + 电子件/线材五金 ≈ 20–90 g；以 `budget_gate.py` 实测 STL 体积与实物实称为准）。

## 9. 人类签核（Gate 0 & Gate 1）

- [ ] **PRD 签核**：目标、4 阶段加工状态机、尺寸/切削/工装边界已确认。
- [ ] **概念草图签核**：分件装夹思路、非对称翻面销布局与器件选型已确认，批准进入 Stage 2–4 代码化设计与门禁校验。
- [ ] **上机前签核**：来料板厚/平整度、切削参数（转速/进给/切深）与销孔配合已按实测回写 `cnc-spec.json`，`cnc_gate.py` 0 FAIL，操作者已确认 `safe_z=26`、牺牲垫板在位、M3 盲孔为手攻（留 2.5 mm 退刀底隙）。
- **签核日期**：`YYYY-MM-DD`
