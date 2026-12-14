# outdoor-weatherproof 领域工程红线（Outdoor Weatherproof Enclosure Domain Pack · Wave 3-2 · Track A）

> 目标入库路径：`knowledge/domains/outdoor-weatherproof/rules.md`。编号前缀为三路公共契约，**严禁擅自更改**。
> 本包为 Wave 3-2 领域包 `outdoor-weatherproof`（户外防雨与耐候壳体）的工程知识红线部分，与 `catalog/outdoor-weatherproof/*.yaml` 下 8 张新增 COTS 器件卡配套（Track A 交付物 2）。

- **适用范围**：以 XIAO ESP32C3 类低功耗 Wi-Fi/BLE 主控为核心，带温湿度传感器（SHT40）、太阳能板 + 单节锂电供电、3D 打印耐候密封壳体、长期安装在户外暴晒淋雨环境的监测节点与类似装置（气象节点、环境监测站、户外摄像头壳、太阳能传感器盒）。
- **关联资产**：
  - COTS 器件卡（同包，8 张，目标入库 `catalog/outdoor-weatherproof/`）：`gland-pg7-nylon-ip68`、`vent-eptfe-m12-breather`、`seal-oring-silicone-2mm-cord`、`solar-panel-6v-2w-pet-130x110`、`charger-cn3065-solar-lipo`、`material-asa-uv-filament`、`coating-pcb-acrylic-conformal`、`fastener-ss304-m3-gasket-kit`
  - 已有主仓器件卡（**本包直接复用，严禁重复建卡**）：`catalog/seeed-cots/xiao-esp32c3.yaml`、`catalog/seeed-cots/xiao-esp32s3.yaml`、`catalog/desktop-iot/sensor-sht40-breakout.yaml`、`catalog/power-battery/cell-18650-flat-top.yaml`、`catalog/power-battery/ic-module-tp4056-usbc.yaml`、`catalog/power-battery/conn-jst-ph-2p-2mm.yaml`
  - 主仓器件卡规范：`scripts/validate_catalog.py`、`catalog/seeed-cots/RESEARCH-PROTOCOL.md`
  - 配套门禁（Track B）：`tools/fab_gates/outdoor_gate.py`；原语（Track B）：`tools/fab_cad/outdoor_primitives.py`；标杆项目（Track C）：`docs/benchmarks/outdoor-weatherproof-benchmark-prd.md`
- **单位与坐标系**：`mm`、`cm3`、`deg`、`%`、`C`（°C）、`V`、`A`；右手 Z 轴朝上，壳体安装底面为 Z=0，离地净空沿 +Z 量取。
- **证据等级（诚实声明）**：**本包 15 条规则与 8 张器件卡一律为 `E1_wiki_only`**——阈值来自原厂 Wiki / 数据手册文字与行业通行设计惯例，**未做任何实物卡尺复测、淋雨试验或装机验证，严禁标注或推断为 `E3_physical_verified`**。凡涉及具体模块的外廓、孔位、螺纹长度，入库字段均写明「待卡尺复核」；按 RESEARCH-PROTOCOL，`E1_wiki_only` 的器件只能做开放式 / 可调公差支架，不得直接出紧配腔体。
- **阈值来源标记**：`◆` 行业通行设计惯例（工程经验值，非数据手册直证）｜`★` 原厂文档 / 规范直证。
- **机器校验约定**：每条规则给出可直接写入 Python `if` 语句的硬阈值表达式（100% 纯 Python 3.9 标准库，严禁 Python 3.12 同引号嵌套 f-string）；门禁脚本为 `outdoor_gate.py`，输入为 `outdoor-spec.json`（`seals` / `enclosure` / `weather_shield` / `solar_power` 四段），缺失关键输入字段必须报 `FAIL` 或 `WARN`，禁止静默 PASS。

---

## 0. 硬规则速查总表（15 条）

| 规则 ID | 类别 | 硬阈值（摘要） | 证据等级 |
|---|---|---|---|
| `ENV-SEAL-01` | 密封 / O 型圈 | 静态压缩率 `(d−t)/d×100` 须在 `[15, 30] %`；`<10` 或 `>35` 硬 FAIL，`10–15` / `30–35` WARN | E1_wiki_only |
| `ENV-SEAL-02` | 密封 / O 型圈 | 沟槽填充率 `π(d/2)²/(b×t)×100` 须在 `[60, 85] %`；`>90` 撑裂壳体硬 FAIL | E1_wiki_only |
| `ENV-SEAL-03` | 密封 / 法兰 | 螺钉中心距 `≤45.0 mm`（`>60` 硬 FAIL）；法兰壁厚 `≥3.0 mm`（`<2.4` 硬 FAIL） | E1_wiki_only |
| `ENV-SEAL-04` | 密封 / 穿线 | 必须格兰头或灌封；电缆外径落在 `[gland_min, gland_max]`；必须圆形护套线 | E1_wiki_only |
| `ENV-SEAL-05` | 密封 / 压差 | 腔体 `≥100 cm³` 必须配 ePTFE 防水透气阀（防负压吸潮） | E1_wiki_only |
| `ENV-DRIP-01` | 防雨 / 百叶 | 叶片倾角 `[35, 55] °`（`<30` 硬 FAIL）；垂直投影重叠 `≥2.0 mm`（`<0` 硬 FAIL） | E1_wiki_only |
| `ENV-DRIP-02` | 防雨 / 排水 | 最低点排水孔必须有；孔径 `[3.0, 6.0] mm`（`<2.0` 硬 FAIL）；须配防虫网 | E1_wiki_only |
| `ENV-DRIP-03` | 防雨 / 出线 | 严禁顶面进线；须底面/侧向下出线 + 滴水弯垂度 `≥20.0 mm` | E1_wiki_only |
| `ENV-DRIP-04` | 防雨 / 安装 | 离地防溅净空 `≥150 mm`（`<50` 硬 FAIL）；太阳能板倾角 `≥15°`（`<10` 硬 FAIL） | E1_wiki_only |
| `ENV-DRIP-05` | 防雨 / 传感 | 温湿度传感器须百叶辐射屏蔽 + 热源隔离；户外 PCB 须三防漆/灌封声明 | E1_wiki_only |
| `ENV-MAT-01` | 材料 / 耐 UV | 户外暴晒壳体严禁 PLA；允许 `asa/petg/pc/abs_uv/aluminum` | E1_wiki_only |
| `ENV-MAT-02` | 材料 / 高温 | 暴晒最高壳温 `≤ T_hdt − 15 °C`（`> T_hdt − 10` 硬 FAIL）；深色须防吸热声明 | E1_wiki_only |
| `ENV-MAT-03` | 材料 / 紧固 | 紧固件 ∈ `{ss304, ss316, nylon}`（碳钢硬 FAIL）；异种金属须绝缘隔断声明 | E1_wiki_only |
| `ENV-MAT-04` | 材料 / 线缆密封 | 暴露线缆须耐 UV；密封圈 ∈ `{silicone, epdm, viton}`（天然橡胶硬 FAIL） | E1_wiki_only |
| `ENV-MAT-05` | 材料 / 能源 | 太阳能 + 锂电须防夜间反灌 + 高低温充电保护声明 | E1_wiki_only |

---

## 1. 密封红线（`ENV-SEAL-01` ~ `ENV-SEAL-05`）

### `ENV-SEAL-01`｜O 型圈静态压缩率 15–30%：压不够漏水，压过头压溃

- **规则 ID**：`ENV-SEAL-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  # cord_dia_mm: O 型圈线径；groove_depth_mm: 矩形密封槽深（端面静密封，法兰金属对金属贴合）
  compression_pct = (cord_dia_mm - groove_depth_mm) / cord_dia_mm * 100.0
  if compression_pct < 10.0:
      raise GateFail(f"ENV-SEAL-01: 压缩率 {compression_pct:.1f}% < 10%，密封面比压不足，漏水")
  if compression_pct > 35.0:
      raise GateFail(f"ENV-SEAL-01: 压缩率 {compression_pct:.1f}% > 35%，橡胶压溃/法兰锁不死")
  if not (15.0 <= compression_pct <= 30.0):
      gate.warn(f"ENV-SEAL-01: 压缩率 {compression_pct:.1f}% 落在 10–15 或 30–35 边缘带")
  ```
- **物理机理**：O 型圈靠压缩后橡胶的回弹比压堵住两法兰面之间的微观间隙。压缩率太小，橡胶回弹量盖不住打印层纹与法兰翘曲形成的缝隙，水沿缝隙渗入；压缩率太大，橡胶几乎不可压缩（泊松比 ≈0.5），多余的体积无处让位，要么把法兰顶开一条缝（螺钉锁不到金属贴合），要么橡胶本身被压溃永久变形。静密封端面压缩率取 15–30% 是密封行业通行区间<sup>◆</sup>；Apple Rubber 设计指南给出的端面静密封 squeeze 上限约 30%<sup>★</sup>；Dichtomatik 手册对 2 mm 线径静密封推荐槽深 1.5 mm（即 25% 压缩）<sup>★</sup>。FDM 打印槽深公差约 ±0.1–0.2 mm<sup>◆</sup>：对 1.5 mm 细线径这相当于 ±7–13 个百分点的压缩率波动，所以细线径必须首件试压或打槽深阶梯块，2.0 mm 以上线径对打印公差更宽容。
- **典型创客踩坑反例**：按「槽深 = 线径」画图（压缩率 0%），O 型圈只是松松躺在槽里，淋雨试验直接漏；或把 2 mm 圈压进 1.0 mm 浅槽（压缩率 50%），合盖螺钉拧到底仍留 0.5 mm 缝，橡胶被挤出槽外啃伤；用 1.5 mm 细圈配打印槽，同一批件有的漏有的不漏——槽深公差吃掉了全部压缩率裕量。
- **证据等级**：`E1_wiki_only`（区间为行业惯例 ◆ + 密封手册文字直证 ★，无实物淋雨验证）

### `ENV-SEAL-02`｜沟槽填充率 60–85%：给橡胶热膨胀与溶胀留让位空间

- **规则 ID**：`ENV-SEAL-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  import math
  cord_area_mm2 = math.pi * (cord_dia_mm / 2.0) ** 2      # O 型圈截面积
  groove_area_mm2 = groove_width_mm * groove_depth_mm     # 矩形沟槽截面积
  fill_pct = cord_area_mm2 / groove_area_mm2 * 100.0
  if fill_pct > 90.0:
      raise GateFail(f"ENV-SEAL-02: 填充率 {fill_pct:.1f}% > 90%，无膨胀余量，撑裂壳体")
  if not (60.0 <= fill_pct <= 85.0):
      gate.warn(f"ENV-SEAL-02: 填充率 {fill_pct:.1f}% 不在 60–85% 推荐区间")
  ```
- **物理机理**：橡胶受压时体积不变、只改变形状：轴向压扁必然横向鼓出，沟槽宽度必须容纳鼓出后的截面。此外弹性体热膨胀系数比塑料/金属大一个量级，户外昼夜温差与暴晒升温还会让圈进一步膨胀（硅胶尤甚），接触油脂、防晒霜等化学品还会溶胀。Angst+Pfister 技术指南明确「沟槽体积通常应比 O 型圈截面积大约 25%」以容纳热膨胀与溶胀<sup>★</sup>——换算即填充率 ≈80%。填充率 >90% 时，受压 + 升温后的橡胶把沟槽塞满，对槽壁产生液压式侧向力，FDM 打印壳体层间强度低（ASA 层间拉伸强度仅约 32 MPa，为 XY 向的 73%<sup>★</sup>），直接从槽底圆角处撑裂。填充率 <60% 则圈在槽里晃荡，受压时被推向一侧、局部卸载渗漏。
- **典型创客踩坑反例**：2 mm 圈画 2.0 mm 宽 × 1.5 mm 深槽（填充率 105%），拧紧螺钉当场把壳体槽壁撑出白痕裂缝；或槽宽随手画 5 mm（填充率 42%），圈被水压推到槽外侧，密封比压不均，隔夜渗水。
- **证据等级**：`E1_wiki_only`

#### 附表 A｜常见线径矩形密封槽深宽速查表（端面静密封，配合 `ENV-SEAL-01/02`）

设计公式：槽深 `t = 0.75 × d`（压缩率 25%），槽宽 `b = 1.30 × d`（填充率 ≈80%）。两值均落在红线区间中部，给打印公差留双向裕量。

| 线径 d (mm) | 槽深 t (mm) | 槽宽 b (mm) | 实际压缩率 | 实际填充率 | 备注 |
|---:|---:|---:|---:|---:|---|
| 1.5 | 1.13 | 1.95 | 24.7% | 80.2% | 细圈对打印公差敏感，首件必须试压；适合小盖板 |
| 2.0 | 1.50 | 2.60 | 25.0% | 80.6% | **本域推荐默认**（配套卡 `seal-oring-silicone-2mm-cord`）；Dichtomatik 2 mm 静密封槽深 1.5 mm 直证 ★ |
| 2.5 | 1.88 | 3.25 | 24.8% | 80.3% | 中大型壳体，抗法兰翘曲能力更好 |
| 3.0 | 2.25 | 3.90 | 25.0% | 80.6% | 大壳体/粗密封面；需要更宽法兰（见 ENV-SEAL-03） |

- 槽底圆角 R0.2–0.4 mm、槽口倒角 0.1–0.2 mm 防装配切伤圈体<sup>◆</sup>；密封面打印层纹建议打磨或薄涂硅脂辅助微观填缝<sup>◆</sup>。
- 表中为**标称设计值**；FDM 实测槽深偏小 0.1–0.2 mm 时压缩率上升，仍须落在 15–30% 内再放行。
- 硅胶圈粘接成环时接口斜切 45° 并用硅胶专用胶粘接<sup>◆</sup>；接口避开螺钉孔与拐角。

### `ENV-SEAL-03`｜法兰螺钉跨距 ≤45 mm、壁厚 ≥3.0 mm：防跨中翘曲卸载

- **规则 ID**：`ENV-SEAL-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if bolt_spacing_mm > 60.0:
      raise GateFail(f"ENV-SEAL-03: 螺钉跨距 {bolt_spacing_mm:.1f} mm > 60，法兰跨中翘曲渗水")
  if bolt_spacing_mm > 45.0:
      gate.warn(f"ENV-SEAL-03: 螺钉跨距 {bolt_spacing_mm:.1f} mm 在 45–60 边缘带")
  if flange_wall_mm < 2.4:
      raise GateFail(f"ENV-SEAL-03: 法兰壁厚 {flange_wall_mm:.1f} mm < 2.4，压紧即变形")
  if flange_wall_mm < 3.0:
      gate.warn(f"ENV-SEAL-03: 法兰壁厚 {flange_wall_mm:.1f} mm 在 2.4–3.0 边缘带")
  ```
- **物理机理**：螺钉只在离散点施加压紧力，两螺钉之间的法兰像简支梁一样在密封圈回弹力作用下向外拱起。跨距越大，跨中挠度按跨距的高次方增长，跨中密封比压下降直至出现缝隙——这就是「螺钉旁边不漏、两颗螺钉中间漏」的原因。45 mm 上限是对 3 mm 级打印法兰刚度的经验约束<sup>◆</sup>。法兰壁厚决定梁的抗弯刚度（∝ 厚度³）：2.4 mm 以下的打印法兰在螺钉预紧力下局部凹陷，压缩率失控；≥3.0 mm（约 7–8 层 0.4 mm 层高 + 3 圈以上周长）才能把压紧力均匀传到整圈密封面<sup>◆</sup>。
- **典型创客踩坑反例**：120 mm 长的矩形盖只在四角锁 4 颗螺钉，长边跨距 120 mm，淋雨时长边中部滴水；法兰画 2 mm 薄壁，螺钉一拧法兰局部下陷，O 型圈压缩率从 25% 掉到 8%；热熔螺母凸台太矮，拧紧后螺母把法兰顶裂。
- **证据等级**：`E1_wiki_only`

### `ENV-SEAL-04`｜格兰头夹紧匹配：圆护套线 + 外径落在夹紧窗口内

- **规则 ID**：`ENV-SEAL-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if not cable_gland_present:
      raise GateFail("ENV-SEAL-04: 外接电缆未经防水格兰头或灌封密封")
  if not (gland_min_od_mm <= cable_od_mm <= gland_max_od_mm):
      raise GateFail(f"ENV-SEAL-04: 电缆外径 {cable_od_mm:.1f} mm 不在格兰头夹紧窗口 [{gland_min_od_mm}, {gland_max_od_mm}] mm")
  if not round_jacket_cable:
      raise GateFail("ENV-SEAL-04: 扁平排线/散线严禁穿格兰头，必须圆形护套线")
  ```
- **物理机理**：格兰头靠拧紧帽压缩内部的锥形弹性密封爪，对电缆护套做**整周径向密封**。密封成立的前提是护套为连续圆柱面：扁平排线、杜邦散线束的截面有缝有角，弹性爪无法贴合每一根线之间的三角形空隙，水沿缝隙毛细渗入，拧得再紧也没用。电缆外径低于夹紧下限时密封爪压到底仍抱不紧；高于上限时护套被过度压缩、线芯受压变形甚至破皮。PG7 常见夹紧窗口 3–6.5 mm（本域设计窗口取 3.5–6.5 mm，留出下限裕量）、螺纹外径 12.5 mm、安装孔 12.5–12.8 mm<sup>★</sup>。格兰头同时提供抗拉拔 strain relief，防止线缆被拽动时把密封面拉松。
- **典型创客踩坑反例**：把 4 根杜邦线拧成一股穿 PG7，雨后盒内结露——水从线与线的缝隙毛细进来；用 Ø2 mm 细线配 PG7（下限 3.5 mm），帽拧到底仍晃；扁平 RGB 排线直接穿孔打胶，胶老化开裂后沿线渗水。
- **证据等级**：`E1_wiki_only`（夹紧窗口与孔径为厂商表格直证 ★，密封机理为通行知识 ◆）

### `ENV-SEAL-05`｜≥100 cm³ 密闭腔必须装 ePTFE 透气阀：防昼夜负压吸潮

- **规则 ID**：`ENV-SEAL-05`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if enclosure_volume_cm3 >= 100.0 and not breather_vent_present:
      raise GateFail(f"ENV-SEAL-05: 密闭腔体 {enclosure_volume_cm3:.0f} cm³ ≥ 100，未配 ePTFE 防水透气阀，昼夜负压吸潮")
  ```
- **物理机理**：户外壳体昼夜温差可达 20–30 °C。按理想气体近似，20 K 温降在 293 K 基准上产生约 `101.3 × 20 / 293 ≈ 6.9 kPa` 的内外压差。完全密闭的壳体靠密封圈硬扛这个循环压差：白天正压把腔内空气经微观缝隙挤出，夜间负压把**外部潮湿空气**经同样的缝隙吸回——密封再好的壳体也存在微米级泄漏路径，这个「呼吸泵」每个昼夜都把水汽泵进盒内，遇冷凝露成液态水后不再排出，逐日累积烧板。ePTFE 膜的微孔（亚微米级）让气体分子双向自由扩散、快速平衡压差，同时表面能极低、液态水无法穿透（IP68 级防液态水<sup>★</sup>），从根上消除压差驱动力并让水汽能扩散出去。100 cm³ 门槛是「压差呼吸量足以在数周内积露」的工程分界<sup>◆</sup>；Gore / Amphenol LTW 等原厂均将「平衡压差、降低密封应力、减少凝露」列为透气阀核心功能<sup>★</sup>。
- **典型创客踩坑反例**：用 IP67 接线盒全密封做户外节点，一个月后盒底积水 2 mm，PCB 绿锈；给壳体打满胶「加强密封」，反而把凝露彻底锁死在盒内；透气阀装在内侧被电池贴住膜面，等于没装。
- **证据等级**：`E1_wiki_only`

---

## 2. 防雨与冷凝红线（`ENV-DRIP-01` ~ `ENV-DRIP-05`）

### `ENV-DRIP-01`｜百叶倾角 35–55°、垂直投影重叠 ≥2 mm：挡斜雨不挡空气

- **规则 ID**：`ENV-DRIP-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if louver_angle_deg < 30.0:
      raise GateFail(f"ENV-DRIP-01: 叶片倾角 {louver_angle_deg:.1f}° < 30°，横风飘雨直灌")
  if not (35.0 <= louver_angle_deg <= 55.0):
      gate.warn(f"ENV-DRIP-01: 叶片倾角 {louver_angle_deg:.1f}° 不在 35–55° 推荐区间")
  if louver_overlap_mm < 0.0:
      raise GateFail(f"ENV-DRIP-01: 相邻叶片垂直投影重叠 {louver_overlap_mm:.1f} mm < 0，见天直漏")
  if louver_overlap_mm < 2.0:
      gate.warn(f"ENV-DRIP-01: 投影重叠 {louver_overlap_mm:.1f} mm < 2.0 mm，斜雨可穿过")
  ```
- **物理机理**：史蒂文森百叶罩（Stevenson Screen）的任务是「空气自由流通 + 雨滴/直射辐射进不来」。叶片向下倾斜 45° 左右时，雨滴的弹道（重力 + 横风合成，常见风驱雨入射角 30–60°<sup>◆</sup>）打在叶片上表面被导流向外；相邻叶片在垂直方向的投影必须重叠，才能保证任意入射角的雨线至少撞到一片叶片。倾角 <30° 时叶片接近水平，横风把雨「平着」吹进叶片间隙；重叠 <0 意味着从某个角度能直接「看穿」百叶缝，雨直线进入。45° 倾角 + ≥2 mm 重叠是气象百叶箱通行几何的打印简化版<sup>◆</sup>；双层交错百叶（内外两层错半格）可进一步挡溅射<sup>◆</sup>。
- **典型创客踩坑反例**：用水平横缝当「百叶」，台风天 SHT40 直接淋湿读数漂移；叶片 45° 但间距拉大到投影零重叠，斜雨从缝里穿过；百叶开口朝主导风向且无内层挡板，风驱雨长驱直入。
- **证据等级**：`E1_wiki_only`

### `ENV-DRIP-02`｜最低点冷凝排水孔 Ø3–6 mm + 防虫网

- **规则 ID**：`ENV-DRIP-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if not drain_hole_present:
      raise GateFail("ENV-DRIP-02: 百叶/壳体最低点未设冷凝排水孔")
  if drain_hole_dia_mm < 2.0:
      raise GateFail(f"ENV-DRIP-02: 排水孔径 {drain_hole_dia_mm:.1f} mm < 2.0，表面张力堵水")
  if not (3.0 <= drain_hole_dia_mm <= 6.0):
      gate.warn(f"ENV-DRIP-02: 排水孔径 {drain_hole_dia_mm:.1f} mm 不在 3–6 mm 推荐区间")
  if not insect_mesh_declared:
      raise GateFail("ENV-DRIP-02: 排水孔未配防虫网")
  ```
- **物理机理**：百叶罩内的传感器腔不可能绝对不进水汽——高湿夜晚罩内壁面温度低于露点即凝露。凝露水必须能靠重力从**几何最低点**排出，否则积在罩底泡传感器。孔径下限由水的表面张力决定：Ø2 mm 以下的孔会被水膜「糊住」（毛细压力 ≈ `4γ/d`，γ≈72 mN/m，Ø1.5 mm 孔对应约 190 Pa 的 breakthrough 压头），几毫米深的水柱压不开水膜，孔等于虚设<sup>◆</sup>。Ø3–6 mm 既能可靠排水，又不至于让溅射水反灌；>6 mm 则虫鼠易入。防虫网（不锈钢或尼龙纱网）挡住蚂蚁/蜘蛛进罩筑巢——虫巢吸湿且直接趴在 PCB 上造成短路<sup>◆</sup>。排水孔必须在真正的最低点：安装倾角改变后「最低点」会移位，支架设计时就要按实际安装姿态校核。
- **典型创客踩坑反例**：罩底打 Ø1.5 mm「排水孔」，水膜封孔，罩底积水 3 mm 泡了 SHT40 转接板；排水孔打在侧壁而非最低点，永远排不干净；没装防虫网，蚂蚁在罩内筑巢把传感器引脚啃短路。
- **证据等级**：`E1_wiki_only`

### `ENV-DRIP-03`｜下出线 + 滴水弯 ≥20 mm：让水在线缆最低点滴掉

- **规则 ID**：`ENV-DRIP-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if cable_entry_orientation == "top":
      raise GateFail("ENV-DRIP-03: 线缆从顶面进线，雨水顺线直灌")
  if cable_entry_orientation not in ("bottom", "side_downward"):
      raise GateFail(f"ENV-DRIP-03: 进线方向 {cable_entry_orientation} 非法，须 bottom 或 side_downward")
  if not drip_loop_declared:
      raise GateFail("ENV-DRIP-03: 进线前未声明向下滴水弯（drip loop）")
  if drip_loop_drop_mm < 20.0:
      raise GateFail(f"ENV-DRIP-03: 滴水弯垂度 {drip_loop_drop_mm:.1f} mm < 20.0，水会爬过弯底进格兰头")
  ```
- **物理机理**：雨水会沿电缆护套表面形成连续水膜流动（附壁效应），并顺着绞线缝隙毛细渗透。线缆从顶面进盒时，水膜一路流到格兰头密封唇口，在风压与毛细作用下沿护套-密封圈界面渗入。正确做法是让线缆**先向下走**：进盒前留一个 U 形滴水弯，弯底比进线口低 ≥20 mm，水膜流到弯底（整条线的几何最低点）即聚滴滴落，无法「爬坡」进盒<sup>◆</sup>。20 mm 垂度保证弯底明显低于格兰头下缘并覆盖线缆弯折半径，风雨摆动时仍维持低点。底面出线 + 滴水弯是户外电气安装的标准做法<sup>◆</sup>。
- **典型创客踩坑反例**：太阳能板引线从顶盖穿孔进主板仓，一场雨顺着线毛细进盒，XIAO 底部焊盘绿锈；线从底部进盒但拉得笔直没有滴水弯，屋面雨水顺线一路流到格兰头；滴水弯只留 5 mm，风一吹线缆摆动，水直接甩进密封唇口。
- **证据等级**：`E1_wiki_only`

### `ENV-DRIP-04`｜离地防溅净空 ≥150 mm、太阳能板倾角 ≥15°

- **规则 ID**：`ENV-DRIP-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if ground_clearance_mm < 50.0:
      raise GateFail(f"ENV-DRIP-04: 离地净空 {ground_clearance_mm:.0f} mm < 50，溅水倒灌")
  if ground_clearance_mm < 150.0:
      gate.warn(f"ENV-DRIP-04: 离地净空 {ground_clearance_mm:.0f} mm 在 50–150 边缘带")
  if has_solar_panel:
      if solar_tilt_deg < 10.0:
          raise GateFail(f"ENV-DRIP-04: 太阳能板倾角 {solar_tilt_deg:.1f}° < 10°，积灰积水")
      if solar_tilt_deg < 15.0:
          gate.warn(f"ENV-DRIP-04: 太阳能板倾角 {solar_tilt_deg:.1f}° 在 10–15° 边缘带")
  ```
- **物理机理**：雨滴打击地面/屋面会溅起泥水，溅射高度与雨强和地面材质有关，硬质地面上常见溅射可达 100 mm 量级<sup>◆</sup>；壳体底部（格兰头、排水孔所在面）低于溅射带时，泥水直接糊住密封口与排水孔，溅射水压也远高于淋雨。150 mm 净空把底部接口抬出溅射带并留出滴水弯空间<sup>◆</sup>。太阳能板倾角 ≥15° 让雨水在板面形成径流冲走灰尘（自清洁），并避免水在边框/层压边缘积存渗入；平放的板面积灰积水后输出功率显著衰减，PET 层压板边缘长期泡水还会分层<sup>◆</sup>。倾角同时影响发电量，北半球朝南 15–35° 兼顾自清洁与全年辐照<sup>◆</sup>。
- **典型创客踩坑反例**：节点直接放草坪地面，暴雨溅泥糊死排水孔与格兰头；太阳能板水平装在盒顶，一周积灰功率掉三成，雨后边缘积水 PET 分层起泡；支架把板面朝北倾斜，冬季几乎不发电。
- **证据等级**：`E1_wiki_only`

### `ENV-DRIP-05`｜温湿度传感器百叶辐射屏蔽 + PCB 三防漆（附 XIAO ESP32C3 引脚映射）

- **规则 ID**：`ENV-DRIP-05`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if not sensor_in_radiation_shield:
      raise GateFail("ENV-DRIP-05: 温湿度传感器未置于百叶辐射屏蔽罩内或未与热源隔离")
  if not conformal_coating_or_potting:
      raise GateFail("ENV-DRIP-05: 户外 PCB 未声明三防漆/灌封防潮隔离")
  ```
- **物理机理**：SHT40 测的是芯片表面的薄层空气。太阳直射（短波辐射）与地面反射会把传感器本体加热到高于气温数 °C，湿度读数随之系统性偏低——气象观测用百叶箱正是为了同时挡直射/反射辐射又保持通风<sup>◆</sup>。主控 Wi-Fi 发射、充电 IC 与电池都是热源，传感器必须放在与主仓隔热隔离的独立百叶腔（沿用 `desktop-iot` 域 `IOT-ENCL-03` 的 ≥15 mm 热源间距结论<sup>◆</sup>）。另一条独立防线是 PCB 三防漆：户外腔体即使密封良好，昼夜凝露仍会在板面形成水膜，离子污染 + 水膜导致电化学迁移与爬电短路；丙烯酸三防漆（如 MG 419D，介电强度 1000 V/mil、耐湿绝缘电阻 1×10¹² Ω<sup>★</sup>）把铜箔与水膜隔开。**感测孔严禁涂漆**：SHT40 感测窗、气压计通气孔被漆膜封住后读数失真，连接器触点涂漆后接触不良<sup>◆</sup>。
- **典型创客踩坑反例**：SHT40 贴在主盒内壁正对太阳，午后温度读数比气象站高 6 °C、湿度低 15%；传感器与 CN3065 充电板同仓，充电时温度读数跳升 2 °C；整板喷三防漆连 SHT40 感测窗一起盖住，湿度读数恒死；不涂漆的板子一个雨季后引脚间长出绿色铜锈桥接短路。
- **证据等级**：`E1_wiki_only`

#### 附表 C｜Seeed XIAO ESP32C3 低功耗深睡 + SHT40 + 太阳能 ADC 采样推荐引脚映射（E1_wiki_only）

约束：按 Seeed 官方 Wiki Pin Map 与 `desktop-iot` 域 `IOT-PIN-01/02`，ESP32-C3 的 Strapping 脚为 `D0/D8/D9`（`GPIO2/8/9`），UART0 为 `D6/D7`（`GPIO21/20`），Wi-Fi 工作时模拟输入仅可用 ADC1（`D0/D1/D2`）；因此保留 `D0/D8/D9` 与 `D6/D7`，将 `D1(GPIO3)` 用于太阳能板电压采样、`D2(GPIO4)` 用于 18650 电池电压采样。

| XIAO 引脚 | 芯片 GPIO | 分配功能 | 理由与避坑 |
|---|---|---|---|
| D4 | GPIO6 | I²C SDA → SHT40（7-bit 地址 `0x44`） | 默认 I²C 数据脚；上拉等效 2.2–10 kΩ（沿用 IOT-PIN-03）★ |
| D5 | GPIO7 | I²C SCL → SHT40 | 默认 I²C 时钟脚 ★ |
| D1 | GPIO3（A1 / ADC1_CH3） | 太阳能板电压 ADC 采样（分压后） | ADC1 脚、非 Strapping、非 UART0，Wi-Fi 开启时可读 ★；分压见下 |
| D2 | GPIO4（A2 / ADC1_CH4） | 18650 电池电压 ADC 采样（分压 1/2，可选） | ADC1 脚、非 Strapping、非 UART0，Wi-Fi 开启时可读 ★ |
| D3 | GPIO5 | CN3065 `CHRG` 开漏充电状态输入（仅内部上拉，启动后使能） | 普通数字 IO；开漏输出低=充电中、高阻=停止/异常 ★；属 ADC2，**禁做模拟** ★ |
| D10 | GPIO10 | 备用（可选接 CN3065 `DONE`，仅内部上拉、启动后使能） | 不外加上下拉，避免复位瞬间偏置（IOT-PIN-01）★ |
| D0 / D8 / D9 | GPIO2 / GPIO8 / GPIO9 | **禁止分配**（ESP32-C3 Strapping 脚） | D0/D8/D9 决定 Boot 启动模式，严禁外接上下拉负载 ★ |
| D6 / D7 | GPIO21 / GPIO20 | **保留 UART0** 日志/烧录 | 严禁挪作他用（IOT-PIN-05）★ |

**太阳能电压采样分压（ADC 前端）**：

- 推荐 `R_top = 1 MΩ`（板正极 → ADC 节点）、`R_bottom = 330 kΩ`（ADC 节点 → GND），分压比 `330/1330 ≈ 0.248`：6 V → 1.49 V，开路 7.5 V → 1.86 V，落在 ESP32-C3 ADC 11/12 dB 衰减的线性区（约 0–2.5 V）内，满量程约 10 V<sup>◆</sup>。
- **分压常耗电流 ≈ 6 V / 1.33 MΩ ≈ 4.5 µA**，与 XIAO ESP32C3 深睡电流（器件卡记 ~43 µA ★）同量级可接受；**严禁照搬 100 k/100 k 分压**（6 V 下常耗 30 µA，深睡预算直接翻倍）<sup>◆</sup>。
- ADC 节点对地并 `100 nF` 电容作电荷库：高阻分压的戴维南阻抗 ≈ 1 M∥330 k ≈ 248 kΩ，与 100 nF 构成 τ ≈ 25 ms 的建立时间，**深睡唤醒后延时 ≥100 ms（4τ）再采样**，并多次平均 + 出厂 ADC 校准<sup>◆</sup>。
- 功耗预算：深睡 ~43 µA（XIAO）+ 4.5 µA（分压）+ <3 µA（CN3065 睡眠，BAT 端 ★）+ SHT40 待机（µA 级以下 ★）≈ 50 µA 量级；采样/无线上报按占空比另计，Wi-Fi 发射峰值 350 mA 须由电池/充电轨承担（IOT-PIN-04）★。
- 电池温度保护由 CN3065 `TEMP` 脚 + 电池 NTC 独立完成（46%×VIN 阈值 ★），**不占用 MCU 引脚**；MCU 只读 `CHRG` 状态做遥测。

---

## 3. 耐候材料与电化学红线（`ENV-MAT-01` ~ `ENV-MAT-05`）

### `ENV-MAT-01`｜户外暴晒壳体严禁 PLA：耐 UV 材料白名单

- **规则 ID**：`ENV-MAT-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  ALLOWED_OUTDOOR = {"asa", "petg", "pc", "abs_uv", "aluminum"}
  if enclosure_material == "pla":
      raise GateFail("ENV-MAT-01: 户外长期暴晒壳体严禁 PLA（受热软化 + UV 脆化）")
  if enclosure_material not in ALLOWED_OUTDOOR:
      raise GateFail(f"ENV-MAT-01: 材料 {enclosure_material} 不在户外白名单 {sorted(ALLOWED_OUTDOOR)}")
  ```
- **物理机理**：PLA 的玻璃化转变温度仅约 55–60 °C<sup>◆</sup>，夏季暴晒壳温轻松越过（见 ENV-MAT-02），壳体在自重与螺钉预紧力下蠕变下垂、密封面失效；同时 PLA 主链在紫外线下断链降解，数周暴晒即表面粉化、冲击强度骤降。ASA 用丙烯酸酯橡胶替代了 ABS 中的丁二烯橡胶——后者主链双键正是 UV 攻击的靶点，因此 ASA 本体耐候：Polymaker 自然老化两年 ΔE<2.5、加速老化 8000 kJ/m² 后拉伸强度损失极小<sup>★</sup>。PETG 耐候中等（长期暴晒仍黄变脆化，适合半遮蔽或涂装件<sup>◆</sup>）；PC 力学与耐温优秀但未加 UV 稳定剂会黄变粉化，户外须 UV 涂层/共挤层<sup>◆</sup>；铝材阳极氧化后耐候优秀但引入电偶腐蚀问题（ENV-MAT-03）。
- **典型创客踩坑反例**：用 PLA 打户外气象站外壳，车顶放一周中午软化塌陷、O 型圈槽口张开；PLA 件暴晒一个月表面 chalk 粉化一摸一手白；透明 PETG 罩暴晒半年黄变发脆，螺钉孔周围放射状开裂。
- **证据等级**：`E1_wiki_only`

### `ENV-MAT-02`｜暴晒高温 HDT 裕量 ≥15 °C + 深色防吸热声明

- **规则 ID**：`ENV-MAT-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  T_HDT_C = {"asa": 95.0, "petg": 70.0, "pc": 120.0, "abs_uv": 95.0, "aluminum": 200.0}
  t_hdt = T_HDT_C[enclosure_material]
  if solar_exposed_max_c > t_hdt - 10.0:
      raise GateFail(f"ENV-MAT-02: 暴晒壳温 {solar_exposed_max_c:.0f}°C > HDT−10（{t_hdt - 10.0:.0f}°C），蠕变失效")
  if solar_exposed_max_c > t_hdt - 15.0:
      gate.warn(f"ENV-MAT-02: 暴晒壳温 {solar_exposed_max_c:.0f}°C 吃掉 15°C 裕量（HDT−15 = {t_hdt - 15.0:.0f}°C）")
  if dark_color_enclosure and not dark_color_solar_heating_mitigated:
      raise GateFail("ENV-MAT-02: 深色壳体未声明防暴晒温升措施（浅色涂装/遮阳/通风）")
  ```
- **物理机理**：HDT（热变形温度）是材料在载荷下开始明显变形的温度，结构件必须在 HDT 之下留足裕量：打印件层间缺陷、螺钉预紧应力与长期蠕变都让实际失效温度低于标称 HDT，15 °C 是通行安全裕量<sup>◆</sup>。暴晒壳温不等于气温：深色表面太阳吸收率高，夏季正午壳温可高出环境 20–30 °C（环境 40 °C → 深色壳 60–70 °C）<sup>◆</sup>。PETG（HDT≈70 °C）在深色暴晒下直接触线；ASA/ABS_UV（≈95 °C）浅色使用裕量充足；PC（≈120 °C）耐温最高但受 UV 限制。浅色（白/浅灰）+ 遮阳罩 + 通风是控制壳温的三件套<sup>◆</sup>。
- **典型创客踩坑反例**：黑色 PETG 盒子夏天正午软化下垂，格兰头被拉歪漏水；按气温 35 °C 校核 PETG「70−35=35 裕量很大」，忽略了深色暴晒壳温实际 65 °C；ASA 件染黑色且无遮阳，正午壳温 80 °C 逼近 HDT−15 红线。
- **证据等级**：`E1_wiki_only`

#### 附表 B｜ASA / PETG / PC / PLA 户外耐 UV 与 HDT 对比表（配合 `ENV-MAT-01/02`）

| 材料 | 户外耐 UV | HDT / 软化参考 (°C) | 门禁 `T_hdt_c` (°C) | 密度 (g/cm³) | 户外结论 |
|---|---|---|---:|---|---|
| **ASA** | **优**：本体耐候，2 年自然老化 ΔE<2.5 ★（Polymaker） | ~95 ◆（PolyLite ASA TDS：Tg 97.8 °C、维卡 105.3 °C ★，未列 HDT，95 为保守惯例值） | 95 | **1.07（本域建模值）**；品牌实测 1.10 ★（TDS）–1.13 ★（官网） | **户外暴晒首选**（浅色） |
| PETG | 中：长期暴晒黄变脆化 ◆ | ~70 ◆ | 70 | 1.27 ◆ | 半遮蔽/涂装可用；深色暴晒触线 |
| PC | 差（未稳定化）：UV 黄变粉化 ◆ | ~120 ◆ | 120 | 1.20 ◆ | 耐温最高，户外须 UV 涂层 |
| PLA | **极差**：数周粉化脆化 ◆ | ~55 ◆（Tg 55–60） | —（禁用） | 1.24 ◆ | **严禁户外暴晒**（ENV-MAT-01 硬 FAIL） |
| ABS_UV（改性） | 良：UV 稳定化改性 ◆ | ~95 ◆ | 95 | 1.05 ◆ | 可用，逊于 ASA |
| 铝（阳极氧化） | 优 ◆ | ~200 ◆（结构退火温度远高于壳温，取保守门禁值） | 200 | 2.70 ◆ | 可用；须防电偶腐蚀（ENV-MAT-03） |

- 门禁 `T_hdt_c` 为公共契约固定值，供 `outdoor_gate.py` 直接查表；`◆` 值为行业通行保守取值，非单一牌号实测。
- ASA 密度建模统一取 **1.07 g/cm³**（`budget_gate.py --density 1.07`）；品牌差异（1.10–1.13）在器件卡 `conflicts` 字段如实登记，实物到货后按称重法复核。
- 打印取向影响耐热与强度：ASA 层间（Z）拉伸强度 32.0 MPa，仅为 XY 向 43.8 MPa 的 73% ★——法兰螺钉预紧方向尽量避开纯 Z 向受拉。

### `ENV-MAT-03`｜不锈钢紧固件 + 异种金属绝缘隔断

- **规则 ID**：`ENV-MAT-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  ALLOWED_FASTENER = {"ss304", "ss316", "nylon"}
  if fastener_material not in ALLOWED_FASTENER:
      raise GateFail(f"ENV-MAT-03: 户外紧固件材质 {fastener_material} 非法（碳钢/镀锌硬 FAIL），须 {sorted(ALLOWED_FASTENER)}")
  if not galvanic_isolation_declared:
      raise GateFail("ENV-MAT-03: 异种金属接触未声明绝缘隔断（尼龙垫圈/绝缘套）")
  ```
- **物理机理**：普通碳钢/镀锌螺钉的锌层在雨水与划痕处破损后，铁基体迅速锈蚀，锈胀把打印件螺孔撑裂、螺钉锈死断头。304（A2）/316（A4）不锈钢靠钝化膜耐大气腐蚀，316 加钼更耐盐雾（沿海选 316）<sup>◆</sup>。电偶腐蚀：两种电位不同的金属在电解液（雨水/凝露）中导通时，电位低的一方加速腐蚀——不锈钢（钝态，电位高）与铝（电位低）直接接触，铝作阳极被啃出白色氧化铝粉，螺钉孔半年报废；不锈钢与黄铜电位差小、风险低<sup>◆</sup>。尼龙平垫/绝缘套切断电子通路即阻断电偶回路；同理铝壳上的不锈钢螺钉必须垫尼龙垫圈或用尼龙螺钉。
- **典型创客踩坑反例**：户外盒用镀锌自攻螺钉，一个雨季锈死断头拆不开；不锈钢螺钉直接锁铝板支架，半年接触面一圈白粉、孔位松旷；碳钢螺钉 + 尼龙垫只隔了头部，螺纹仍与铝件导通，照样电偶腐蚀。
- **证据等级**：`E1_wiki_only`

### `ENV-MAT-04`｜暴露线缆耐 UV + 密封圈耐候弹性体

- **规则 ID**：`ENV-MAT-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if not cable_uv_rated:
      raise GateFail("ENV-MAT-04: 暴露线缆未声明耐 UV 护套（户外级 PE/TPU/UV-PVC）")
  ALLOWED_SEAL = {"silicone", "epdm", "viton"}
  if seal_material == "natural_rubber":
      raise GateFail("ENV-MAT-04: 天然橡胶密封圈户外臭氧龟裂，硬 FAIL")
  if seal_material not in ALLOWED_SEAL:
      raise GateFail(f"ENV-MAT-04: 密封圈材质 {seal_material} 非法，须 {sorted(ALLOWED_SEAL)}")
  ```
- **物理机理**：室内 PVC 护套线（灰白杜邦线、USB 线）的增塑剂在 UV 与热循环下迁移析出，护套数月粉化开裂，铜芯暴露短路；户外级线缆用炭黑填充 PE/TPU 或 UV 稳定化 PVC 护套，炭黑吸收紫外线保护聚合物主链<sup>◆</sup>。密封弹性体同理：天然橡胶/NBR 主链含双键，臭氧与 UV 攻击双键产生表面龟裂，半年失去回弹；硅胶（Si-O 主链无双键）耐 UV/臭氧/宽温（约 −50–200 °C<sup>◆</sup>），EPDM 主链饱和耐臭氧耐候，Viton（FKM）耐化学与高温——三者为户外密封白名单<sup>◆</sup>。硅胶机械强度较低，选 50–60 Shore A 并控制压缩率在区间中部。
- **典型创客踩坑反例**：传感器用室内杜邦线引出，户外一个月线皮粉化一弯就裂、铜丝绿锈短路；天然橡胶 O 型圈半年表面龟裂掉渣，密封面漏；用普通白色 PVC 护套线做太阳能引线，两年护套开裂进水。
- **证据等级**：`E1_wiki_only`

### `ENV-MAT-05`｜太阳能 + 锂电：防夜间反灌 + 高低温充电保护

- **规则 ID**：`ENV-MAT-05`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if has_solar_panel and has_battery:
      if not reverse_current_blocking:
          raise GateFail("ENV-MAT-05: 未声明防夜间反灌二极管/电路，电池经太阳能板放电")
      if not temp_charge_protection_declared:
          raise GateFail("ENV-MAT-05: 未声明高低温充电保护（NTC 温控/充电温度窗口）")
  ```
- **物理机理**：夜间/遮阴时太阳能板不再发电，其 PN 结变成正向导通的负载，电池若无阻断会经充电电路向板子反向放电（暗电流 + 并联负载），一夜掉电甚至过放。阻断手段：肖特基二极管（SS34/1N5819，Vf ≈0.3–0.45 V @0.3 A<sup>◆</sup>）串在板正极，或选用内置防反灌的充电 IC——CN3065 在输入掉电/低于电池电压时自动进入睡眠，BAT 端电流 <3 µA，且内部功率管结构无需外部阻流二极管<sup>★</sup>。温度保护：锂电 <0 °C 充电负极析锂（锂枝晶刺穿隔膜内短路），>45 °C 充电加速老化鼓包；CN3065 `TEMP` 脚接电池 NTC 分压，超出 46%×VIN 窗口即暂停充电、恢复后自动继续<sup>★</sup>，DFR0559 工作温度 −40–85 °C<sup>★</sup>。**严禁太阳能板经 TP4056 直连电池**：TP4056 无输入限流折返，弱光下输入被拉垮反复重启（打嗝），且无 NTC 温控脚，两条红线同时踩<sup>◆</sup>。
- **典型创客踩坑反例**：太阳能板经 TP4056 充 18650，阴天充电灯闪烁打嗝、电池越充越少；板子直连电池无任何阻断，夜间反向放电一周过放报废；冬天户外 0 °C 以下照常充电，电池鼓包；NTC 贴在充电 IC 旁边测的是芯片温度不是电池温度（CN3065 手册明确要求 NTC 远离芯片热源 ★）。
- **证据等级**：`E1_wiki_only`

---

## 4. 入库与验收备注

1. 本文件与 8 张器件卡全部 `E1_wiki_only`；实物到货后按 RESEARCH-PROTOCOL Step 5 卡尺复核并回写晋级，**严禁在无实测的情况下标注 E2/E3**。
2. 15 条规则与 Track B `outdoor_gate.py` 一一对应；`◆` 阈值若与 Track B 实现不一致，以公共契约 `docs/harvest-prompts/outdoor-weatherproof-abc.md` 为准并回改本文件。
3. 器件卡本地校验：在本目录运行 `python3 check_catalog.py`（复用主仓 `scripts/validate_catalog.py` 的校验逻辑，不修改主仓文件）。