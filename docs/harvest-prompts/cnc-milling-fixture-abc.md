# Wave 3-3 `cnc-milling-fixture`（桌面 CNC 铣削与工装夹具）A/B/C 三路并发收割提示词

> **适用阶段**：[技能树路线图](../skill-tree-roadmap.md) Wave 3 第三个（收官）领域包。  
> **使用方式**：将下方 **Track A / Track B / Track C** 分别在 `tmp/cnc-a-rules-cots/`、`tmp/cnc-b-gate-cad/`、`tmp/cnc-c-benchmark/` 中并发执行；三路交卷后统一做交叉裁决与主仓入库。

---

## 公共契约（三路共享，严禁擅自更改编号前缀）

- **领域 ID**：`cnc-milling-fixture`
- **器件目录目标路径**：`catalog/cnc-milling-fixture/*.yaml`（严格遵循 `scripts/validate_catalog.py` Schema，证据等级用 `E1_wiki_only` / `E2_cad_verified` / `E3_physical_verified`；**注意复用** `catalog/seeed-cots/xiao-esp32s3.yaml`、`catalog/desktop-iot/sensor-sht40-breakout.yaml`，严禁重复建卡或 ID 撞车）
- **规则编号体系（共 15 条）**：
  - `CNC-TOOL-01` ~ `CNC-TOOL-05`（刀具可达性、最小内半径、深径比与切削参数）：
    - `CNC-TOOL-01`：最小内角半径红线：所有铣削内角半径 `min_internal_corner_radius_mm >= tool_diameter_mm / 2.0 + 0.1`（`< tool_diameter_mm / 2.0` 刀具物理无法切出硬 FAIL；在 `[0.5*D, 0.55*D)` 且未声明清角时 WARN 防满包角振刀）。
    - `CNC-TOOL-02`：最窄槽宽与刀具直径匹配红线：`min_slot_width_mm >= tool_diameter_mm * 1.05`（`< tool_diameter_mm` 无法进刀硬 FAIL；`< 1.15 * tool_diameter_mm` WARN 建议留精加工余量）。
    - `CNC-TOOL-03`：型腔深径比与有效刃长红线：`max_pocket_depth_mm <= tool_flute_length_mm`（超刃长撞刀柄硬 FAIL），且深径比 `max_pocket_depth_mm / tool_diameter_mm <= 4.0`（`> 5.0` 断刀/让刀硬 FAIL；`4.0–5.0` WARN）。
    - `CNC-TOOL-04`：薄壁与底板残厚红线：金属（`aluminum_6061`）侧壁 `min_wall_thickness_mm >= 1.5 mm`（`< 1.0 mm` 硬 FAIL）、底板残厚 `min_floor_thickness_mm >= 1.5 mm`（`< 1.0 mm` 硬 FAIL）；硬木/塑料（`hardwood` / `pom` / `acrylic`）侧壁 `>= 2.5 mm`（`< 1.5 mm` 硬 FAIL）、底板残厚 `>= 2.0 mm`（`< 1.2 mm` 硬 FAIL）。
    - `CNC-TOOL-05`：单次切深（DOC）与步距（Stepover）红线：桌面 CNC 下 `aluminum_6061` 单次切深 `stepdown_doc_mm <= min(0.35 * tool_diameter_mm, 1.0)`（`> 0.6 * tool_diameter_mm` 硬 FAIL）；`hardwood` / `pom` / `acrylic` 单次切深 `<= 0.6 * tool_diameter_mm`（`> 1.0 * tool_diameter_mm` 硬 FAIL）；径向步距 `stepover_ratio` 在 `[0.25, 0.50]`（`> 0.70` 硬 FAIL）。
  - `CNC-DOG-01` ~ `CNC-DOG-05`（Dogbone/T-bone 清角、2.5D 特征与配合公差）：
    - `CNC-DOG-01`：直角嵌件清角过切红线：凡 `has_rectangular_mating_pocket == true`，必须声明 `corner_relief_type` ∈ `{"dogbone", "t_bone", "mating_part_chamfer"}`（`"none"` 硬 FAIL），且 `relief_radius_mm >= tool_diameter_mm / 2.0 + 0.05`（`< tool_diameter_mm / 2.0` 硬 FAIL）。
    - `CNC-DOG-02`：清角残留壁厚红线：过切圆外缘到相邻特征/外轮廓最小净壁厚 `relief_remaining_wall_mm >= 2.0 mm`（`< 1.2 mm` 铣穿/崩角硬 FAIL）。
    - `CNC-DOG-03`：3 轴禁倒扣与双面翻面定位红线：若 `has_undercut == true` 且 `undercut_tooling_declared == false` 硬 FAIL；若 `setup_count >= 2`（双面/多面翻面），须满足 `flip_datum_pins_count >= 2` 且 `flip_datum_asymmetric == true`（防翻面装反 180° 硬 FAIL）。
    - `CNC-DOG-04`：通孔/销孔/盲孔攻丝公差红线：螺钉通孔余量 `clearance_hole_delta_mm` 在 `[0.2, 0.6] mm`（`< 0.1 mm` 干涉硬 FAIL）；若含定位销孔须声明配合制 `dowel_pin_fit_declared == true`；若含盲孔攻丝（`has_tapped_holes == true`）须留退刀余量 `blind_tap_relief_mm >= 2.0 mm`（`< 1.0 mm` 断丝锥硬 FAIL）。
    - `CNC-DOG-05`：去毛刺倒角与基准面清角红线：须声明外露棱边倒角/去毛刺工序（`edge_deburr_declared == true`）及贴合基准面平整度/防圆角干涉（`datum_edge_flatness_declared == true`）。
  - `CNC-FIX-01` ~ `CNC-FIX-05`（工装夹具、压板避让、垫板与原点对刀）：
    - `CNC-FIX-01`：压板避让与安全抬刀红线：压板/螺柱与最近刀路水平净空 `clamp_xy_clearance_mm >= 8.0 mm`（`< 4.0 mm` 撞压板飞刀硬 FAIL），且安全抬刀高度 `safe_z_mm >= max_clamp_height_mm + 5.0`（`<= max_clamp_height_mm` 跨移撞夹具硬 FAIL）。
    - `CNC-FIX-02`：通铣牺牲垫板（Spoilboard）红线：若 `has_through_cuts == true`，须满足 `spoilboard_present == true`（否则切坏铝台面硬 FAIL），且穿透余量 `through_cut_overtravel_mm` 在 `[0.3, 1.5] mm`（`> 3.0 mm` 切坏底板/T 槽硬 FAIL；`< 0.1 mm` WARN）。
    - `CNC-FIX-03`：小件防飞件红线：须声明 `workholding_method` ∈ `{"tabs", "tape_and_ca", "fixture_bolts", "vise", "vacuum"}`（`"none"` 硬 FAIL）；若为 `"tabs"`，须 `tab_count >= 2`、`tab_width_mm >= 3.0`、`tab_thickness_mm >= 1.0`。
    - `CNC-FIX-04`：毛坯夹持余量与多点压紧红线：毛坯单边夹持余量 `stock_margin_xy_mm >= 5.0 mm`（采用 `fixture_bolts` 预钻工装孔直锁时允许 `>= 2.0 mm`；不足硬 FAIL）；压紧点数 `clamp_points_count >= 2`（当 `part_length_mm >= 120.0 mm` 时须 `>= 4` 点防抬刀振颤）。
    - `CNC-FIX-05`：WCS 原点对刀与工装重复定位红线：须声明 `wcs_origin_declared == true` 与 `z_probe_or_touch_off_declared == true`；若使用可复用工装底板（`uses_fixture_plate == true`），须 `fixture_dowel_pins >= 2`。
- **单位与坐标系**：`mm`、`cm3`、`g/cm3`、`rpm`、`mm/min`；100% 纯 Python 3.9 标准库（**严禁使用 Python 3.12 同引号嵌套 f-string**）；严禁编造 `E3_physical_verified` 实测数据。

---

## Track A 提示词：桌面 CNC 工程红线与 COTS 刀具/毛坯/夹具目录

```markdown
你正在为 `ai-digital-fabrication` 仓库构建 Wave 3-3 领域包 `cnc-milling-fixture`（桌面 CNC 铣削与工装夹具），负责 **Track A（工程知识红线 + COTS 刀具/毛坯/夹具卡）**。

> 工作区边界：所有文件直接产出在当前目录（`tmp/cnc-a-rules-cots/`）下，严禁修改主仓文件。
> 完整公共契约与 15 条规则定义请先阅读 `../../docs/harvest-prompts/cnc-milling-fixture-abc.md`。

### 交付物 1：`rules.md`（目标入库 `knowledge/domains/cnc-milling-fixture/rules.md`）
严格按公共契约编写 15 条可机检硬规则（`CNC-TOOL-01..05`、`CNC-DOG-01..05`、`CNC-FIX-01..05`）。
每条必须包含：`规则 ID`、`硬阈值（可写进 Python if 语句）`、`物理机理`、`典型创客踩坑反例`、`证据等级`。
请在 `CNC-TOOL-05` 中给出桌面 CNC（3018/6040 级，主轴 10000–24000 rpm）加工 6061 铝 / 桦木多层板 / POM / 亚克力的保守转速、进给、单次切深速查表；在 `CNC-DOG-01` 中给出 Dogbone vs T-bone 过切圆心几何公式与选型对比。

### 交付物 2：8 张新增 COTS 刀具/毛坯/工装夹具卡（`catalog/*.yaml`，目标入库 `catalog/cnc-milling-fixture/*.yaml`）
先读取 `../../scripts/validate_catalog.py` 确保 100% 符合必填字段 Schema（`evidence_level` 填 `E1_wiki_only`，严禁编造 E3；严禁重复 `catalog/seeed-cots/` 或 `catalog/desktop-iot/` 已有卡片）：
1. `endmill-carbide-3.175mm-1flute-alu.yaml`（Ø3.175 mm 1/8" 硬质合金单刃螺旋立铣刀：6061 铝专用防粘刀，刃长 12 mm）
2. `endmill-carbide-6mm-2flute-flat.yaml`（Ø6 mm 硬质合金双刃平底立铣刀：硬木/铝粗加工与工装底板主力，刃长 22 mm）
3. `endmill-carbide-2mm-2flute-detail.yaml`（Ø2 mm 硬质合金双刃精铣刀：小内角清角与细槽，刃长 8 mm）
4. `stock-aluminum-6061-t6-10mm.yaml`（6061-T6 铝合金板材毛坯工艺卡：10 mm 厚，密度 2.70 g/cm³）
5. `stock-birch-plywood-18mm-spoilboard.yaml`（18 mm 桦木多层板工装底板/牺牲垫板工艺卡：密度 0.68 g/cm³）
6. `fixture-dowel-pin-6x20-ss304.yaml`（Ø6×20 mm 304 不锈钢圆柱定位销 DIN 6325：翻面与重复装夹基准销）
7. `fixture-t-slot-step-clamp-m6.yaml`（M6 桌面 CNC T 型槽压板与阶梯垫块套件：压板高度包络与避让参考）
8. `fixture-threaded-insert-m6-wood.yaml`（M6 预埋木牙螺母：18 mm 桦木工装底板阵列锁紧件）
```

---

## Track B 提示词：确定性 Python 门禁 `cnc_gate.py` 与清角/夹具原语

```markdown
你正在为 `ai-digital-fabrication` 仓库构建 Wave 3-3 领域包 `cnc-milling-fixture`（桌面 CNC 铣削与工装夹具），负责 **Track B（确定性 Python 门禁 + 参数化 Dogbone/夹具/切削原语 + 单元测试）**。

> 工作区边界：所有文件直接产出在当前目录（`tmp/cnc-b-gate-cad/`）下，严禁修改主仓文件。
> 完整公共契约与 15 条规则定义请先阅读 `../../docs/harvest-prompts/cnc-milling-fixture-abc.md`。

### 硬约束
- 100% 纯 Python 标准库（零第三方依赖），且必须兼容 macOS **Python 3.9**（严禁使用 Python 3.12 同引号嵌套 f-string）。
- 规则 ID 严格对齐公共契约全部 15 条：`CNC-TOOL-01..05`、`CNC-DOG-01..05`、`CNC-FIX-01..05`。
- 禁止静默 PASS：缺失关键输入字段必须报 `FAIL` 或 `WARN`。

### 交付物 1：`cnc_gate.py`（目标入库 `tools/fab_gates/cnc_gate.py`）
CLI：`python3 cnc_gate.py <cnc-spec.json> [--out report.json]`
输入 `cnc-spec.json` 包含：
- `stock_and_tool`（`material` ∈ `{"aluminum_6061", "hardwood", "pom", "acrylic"}`, `tool_diameter_mm`, `tool_flute_length_mm`, `min_internal_corner_radius_mm`, `min_slot_width_mm`, `max_pocket_depth_mm`, `min_wall_thickness_mm`, `min_floor_thickness_mm`, `stepdown_doc_mm`, `stepover_ratio`, `part_length_mm`）
- `features`（`has_rectangular_mating_pocket`, `corner_relief_type`, `relief_radius_mm`, `relief_remaining_wall_mm`, `has_undercut`, `undercut_tooling_declared`, `setup_count`, `flip_datum_pins_count`, `flip_datum_asymmetric`, `clearance_hole_delta_mm`, `dowel_pin_fit_declared`, `has_tapped_holes`, `blind_tap_relief_mm`, `edge_deburr_declared`, `datum_edge_flatness_declared`）
- `fixture`（`clamp_xy_clearance_mm`, `max_clamp_height_mm`, `safe_z_mm`, `has_through_cuts`, `spoilboard_present`, `through_cut_overtravel_mm`, `workholding_method`, `tab_count`, `tab_width_mm`, `tab_thickness_mm`, `stock_margin_xy_mm`, `clamp_points_count`, `wcs_origin_declared`, `z_probe_or_touch_off_declared`, `uses_fixture_plate`, `fixture_dowel_pins`）

确定性检查逻辑必须涵盖全部 15 条规则，输出标准 JSON：`{status, failure_count, warning_count, failures, warnings, metrics}`，FAIL 退出码 1，PASS 退出码 0。

### 交付物 2：`cnc_primitives.py`（目标入库 `tools/fab_cad/cnc_primitives.py`）
提供纯标准库参数化 CNC 清角与工装辅助函数（返回标准字典规格，含 `gate_fields` 与 `rule_checks`）：
- `dogbone_relief_spec(tool_diameter_mm=3.175, corner_x=0.0, corner_y=0.0, corner_dir=(1.0, 1.0), relief_type="dogbone", extra_clearance_mm=0.1, outer_wall_distance_mm=5.0)`：按 `CNC-DOG-01/02` 计算 Dogbone（45° 对角退刀）或 T-bone（单轴退刀）圆心坐标、半径、过切侵蚀量与残留壁厚；
- `pocket_machining_spec(material="aluminum_6061", tool_diameter_mm=3.175, tool_flute_length_mm=12.0, pocket_depth_mm=6.0, slot_width_mm=5.0, wall_thickness_mm=2.5, floor_thickness_mm=2.5)`：按 `CNC-TOOL-01..05` 校核最小内半径、深径比、推荐安全 `stepdown_doc_mm`、分层刀数与步距；
- `fixture_clamp_clearance_spec(part_w_mm=90.0, part_h_mm=65.0, stock_margin_xy_mm=8.0, max_clamp_height_mm=18.0, clamp_xy_clearance_mm=10.0, safe_z_mm=25.0, spoilboard_thickness_mm=18.0, through_cut_overtravel_mm=0.8)`：按 `CNC-FIX-01..04` 计算毛坯外包络、安全抬刀高度与防切台面校验；
- `flip_fixture_dowel_spec(part_w_mm=90.0, part_h_mm=65.0, pin_dia_mm=6.0, pin_margin_mm=10.0)`：按 `CNC-DOG-03` 与 `CNC-FIX-05` 生成 2–3 颗非对称定位销孔坐标（显式验证 180° 翻转不重合，防装反）。

### 交付物 3：`test_cnc_gate.py`（目标入库 `tools/fab_gates/test_cnc_gate.py`）
兼容同目录与合入后的 `../fab_cad/cnc_primitives.py` 布局，至少 1 个全绿 `PASS` 夹具（触发 15/15 规则）+ ≥15 个定点 `FAIL` 反例（覆盖全部 15 条 `CNC-*` 规则）+ 关键字段缺失防静默 PASS 测试 + 原语函数单测，运行 `python3 test_cnc_gate.py` 全绿。
```

---

## Track C 提示词：最小闭环标杆项目 PRD 与种子避坑账本

```markdown
你正在为 `ai-digital-fabrication` 仓库构建 Wave 3-3 领域包 `cnc-milling-fixture`（桌面 CNC 铣削与工装夹具），负责 **Track C（最小闭环标杆项目 + 种子避坑账本）**。

> 工作区边界：所有文件直接产出在当前目录（`tmp/cnc-c-benchmark/`）下，严禁修改主仓文件。
> 完整公共契约与 15 条规则定义请先阅读 `../../docs/harvest-prompts/cnc-milling-fixture-abc.md`。

### 目标
设计一个柴火创客空间 1 天工作坊内即可完成、且能一次性触发 `cnc_gate.py` ≥80%（目标 15/15）门禁的最小闭环标杆项目：**`12-cnc-aluminum-sensor-chassis-fixture`（6061 铝合金桌面传感器底盘与定位工装夹具：90×65×10 mm 6061-T6 铝合金底盘 + 18 mm 桦木多层板定位工装底板 + Ø6×20 mm 非对称不锈钢定位销 + M6 压板避让 + 嵌入 XIAO ESP32S3 与 SHT40 传感器腔体）**。

### 交付物 1：`cnc-milling-fixture-benchmark-prd.md`（目标入库 `docs/benchmarks/cnc-milling-fixture-benchmark-prd.md`，参照 `../../templates/project-prd-template.md`）
必须明确：
1. **产品定位与 MVP 边界**：
   - 被加工主件：90×65×10 mm **6061-T6 铝合金**桌面传感器底盘（密度 `2.70 g/cm³`），使用 Ø3.175 mm（1/8"）单刃铝用硬质合金立铣刀（刃长 12 mm）精铣：内置 XIAO ESP32S3（复用 `catalog/seeed-cots/xiao-esp32s3.yaml`）与 SHT40 传感器模块（复用 `catalog/desktop-iot/sensor-sht40-breakout.yaml`）直角嵌槽，采用 **Dogbone 清角**（`relief_radius_mm = 1.70 mm >= 3.175/2 + 0.05`），清角残壁 `>= 3.0 mm`，最深型腔 `6.5 mm`（深径比 `2.05 <= 4.0`），侧壁 `>= 3.0 mm`，底板残厚 `3.5 mm`，单次切深 `0.6 mm`（`0.19×D <= 0.35×D`），步距 `0.35`；
   - 工装夹具：150×120×18 mm **桦木多层板**可复用定位工装底板兼牺牲垫板（`spoilboard_present = true`，通孔过切 `0.8 mm`），配 3 颗非对称 **Ø6×20 mm 304 不锈钢定位销**（支持双面加工翻面零装反，`setup_count = 2`），4 颗 **M6 预埋木牙螺母 + T 型槽压板**（压板距刀路 `12 mm >= 8 mm`，压板最高 `18 mm`，安全抬刀 `safe_z = 26 mm >= 23 mm`），毛坯单边余量 `10 mm`，外轮廓使用 `fixture_bolts`（预钻工装孔螺栓直锁）或 4 处 `tabs`（宽 4 mm / 厚 1.5 mm）防飞件；
   - 明确不做 4 轴/5 轴联动斜面、不做内螺纹数控铣削（M3 盲孔手攻并留 `2.5 mm` 退刀底隙）、不做阳极氧化化工池工艺。
2. **加工与装夹流程（4 阶段状态机）**：`OP0_FIXTURE_PREP 工装底板铣销孔与埋螺母` / `OP1_ROUGH_POCKET 铝合金正面开腔与清角` / `OP2_FLIP_BACK 翻面基准销定位与背面沉孔` / `OP3_DEBURR_ASSEMBLY 去毛刺与电子件嵌装`。
3. **关键切削、清角与工装校核（E2_calc，严禁编造 E3）**：内半径/Dogbone 几何、深径比、单次切深与步距、压板 XY/Z 避让、非对称翻面销坐标、毛坯尺寸与质量估算。
4. **Stage 4 完整门禁命令链**：`cnc_gate.py`（核心）+ `dfm_gate.py` + `budget_gate.py --density 2.70 --catalog-dir catalog`（6061 铝密度 2.70）+ `package_gate.py`，并附 15 条 `CNC-*` 规则覆盖矩阵（目标 15/15）。

### 交付物 2：`seed-pitfalls.yaml`（目标入库 `knowledge/domains/cnc-milling-fixture/seed-pitfalls.yaml`，参照 `../../templates/pitfalls.yaml`）
编写 6 条创客空间桌面 CNC 最高频真实踩坑项（每条含 `id`, `title`, `symptom`, `root_cause`, `prevention`, `check_rule_id` 对应公共契约 ID）：
1. `CNC-PIT-001`：方槽未加 Dogbone/T-bone 清角，铣完后方形 PCB/传感器模块死活塞不进圆角槽
2. `CNC-PIT-002`：安全抬刀高度低于压板螺柱高度，G0 快速横移一刀劈断硬质合金立铣刀
3. `CNC-PIT-003`：桌面 3018/6040 铣 6061 铝贪快下刀 > 1.5 mm 且用多刃刀，瞬间粘铝积屑瘤断刀
4. `CNC-PIT-004`：通轮廓切穿未放牺牲垫板或过切太深，直接把机器原装铝型材 T 型槽台面铣出深沟
5. `CNC-PIT-005`：切下小件未留连接筋（Tabs）也未用工装螺栓锁紧，最后一刀零件飞出打断刀具
6. `CNC-PIT-006`：双面翻面加工用了对称两销孔，翻面装反 180° 导致正背面孔位彻底错位报废
```
