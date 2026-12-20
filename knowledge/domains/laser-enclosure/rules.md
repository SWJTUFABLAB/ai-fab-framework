# laser-enclosure 领域工程红线（Laser-Cut Enclosure & Sheet-Structure Domain Pack v0.1 · Track A）

> 目标入库路径：`knowledge/domains/laser-enclosure/rules.md`。编号前缀为三路（A 规则 / B 门禁 / C 标杆）公共契约，**严禁擅自更改**。
> 本包为 Wave 1-2 领域包 `laser-enclosure`（激光切割箱体与板材结构）的工程知识红线部分，与 `catalog/laser-enclosure/` 下 8 张板材/激光紧固件卡配套（Track A 交付物 2）。

- **适用范围**：CO₂ 激光切割的 3 mm / 5 mm 桦木胶合板与 3 mm / 5 mm 浇铸亚克力板材，指接榫、M3 T 型槽螺母槽、活页（kerf bend / living hinge）、磁吸与外置合页等箱体结构，以及排料（nesting）、图层与切割顺序、材料准入。
- **关联资产**：
  - 板材/紧固件卡（同包）：`catalog/laser-enclosure/*.yaml`（8 张）
  - 主仓工艺公差单一真源：`catalog/tolerances.yaml`（`laser_cutting` 段）
  - 主仓器件卡规范：`scripts/validate_catalog.py`、`catalog/seeed-cots/RESEARCH-PROTOCOL.md`
  - 确定性门禁（Track B）：`tools/fab_gates/laser_gate.py`；参数化原语：`tools/fab_cad/laser_primitives.py`
- **单位与坐标系**：`mm`、`g`、`°`；原点在机床幅面左下角，X 向右、Y 向上，SVG 1:1 mm。
- **证据等级（与器件卡 E0–E3 分级同一套词汇，不混用他名）**：
  - `E1_wiki_only`：公开标准条文、厂商技术页、高校 EHS 指南、行业技术文章等**非数据手册级**公开来源；未做实物核验。
  - `E2_calc`：由 E1 参数按几何/力学公式推导的阈值（公式在规则内给出，可复算）。
  - `E2_cad_verified`：可由 Track B 参数化原语在 CAD/门禁中复算的几何项（本包规则均属此类可机检项）。
  - `E3_physical_verified`：梳尺/卡尺/弯折试验等实测。**本包不包含任何 E3 数据，严禁编造**；凡需实测的字段一律写「待梳尺 / 待卡尺复核」。
- **契约阈值**：`排料间距 ≥2.0 mm`、`幅面留白 ≥10 mm`、`亚克力内角 R≥1.0 mm`、`留肩 ≥6 mm` 为三路公共契约给定的硬阈值，标注为「契约阈值 · 待 E3 标定」。
- **置信度标记**：`★` 公开来源直证 ｜ `◆` 工程推导（E2_calc）｜ `▲` 安全红线（门禁 FAIL 级）。
- **机器校验约定**：每条规则给出可直接写入 Python `if` 语句的硬阈值表达式；输入为 `laser-spec.json`（字段名以 Track B `laser_gate.py` 为准，本节表达式为**语义契约**）。缺失关键输入字段一律 `FAIL` 或 `WARN`，**禁止静默 PASS**。

---

## 0. 硬规则速查总表（19 条）

| 规则 ID | 类别 | 硬阈值（摘要） | 证据等级 |
|---|---|---|---|
| `LASER-KERF-01` | 切缝补偿 | 每条切割路径须声明补偿方向；`0.05 ≤ kerf ≤ 0.40 mm`；外轮廓外扩、内孔内缩各 `kerf/2` | E1_wiki_only + E2_calc |
| `LASER-KERF-02` | 配合公式 | 槽画线 `= t实测 + Cs + kerf`，齿画线 `= t实测 − Cf + kerf`；胶合板总间隙 `0~0.30`，亚克力 `≥0.10` | E2_calc |
| `LASER-KERF-03` | 板厚锁参 | 几何必须用四点实测均值 `t实测`；同板厚度差 `≤0.2 mm`，`>0.3 mm` FAIL | E1_wiki_only + E2_calc |
| `LASER-JOINT-01` | 指接榫 | 齿宽 `≥ max(6.0, 1.5×t)`（亚克力 `≥ max(8.0, 2×t)`）；留肩 `≥6.0 mm`；齿距整除余量 `≤1.0 mm` | E1_wiki_only + E2_calc |
| `LASER-JOINT-02` | T 型槽 | 槽宽 `≥5.8`、槽长 `≥8.0`（切出值）；螺母厚 `+0.3 ≤ 板厚`；螺钉长 `≥ 叠厚 + 螺母厚` | E1_wiki_only + E2_calc |
| `LASER-JOINT-03` | 亚克力配合 | 总间隙 `≥0.10 mm`，过盈量 `≤0` 即 FAIL；禁敲击装配；受框嵌装伸缩量 `≥2.5 mm/m` | E1_wiki_only + E2_calc |
| `LASER-JOINT-04` | 活页 | 缝距 `≥1.0 mm`；留桥 `= 缝距 − kerf ≥0.5 mm`；同排端距 `≥2.0 mm`；弯曲半径 `≥5×t` | E1_wiki_only + E2_calc |
| `LASER-JOINT-05` | 亚克力内角 | 内角 `R≥1.0 mm`；特征最窄处 `≥1.0 mm`（`<t` WARN）；孔边距 `≥2.0 mm` | E1_wiki_only（契约阈值） |
| `LASER-NEST-01` | 路径拓扑 | 切割路径全部闭合；零重线（共线距离 `≤0.05 mm` 且重叠 `>0.5 mm` 即 FAIL） | E2_calc |
| `LASER-NEST-02` | 图层与顺序 | 内孔、外框、雕刻三图层分离；每个零件的内孔序号全部小于外框序号 | E2_calc |
| `LASER-NEST-03` | 排料间距 | 不同零件切割路径最小间距 `≥2.0 mm` | E1_wiki_only（契约阈值） |
| `LASER-NEST-04` | 幅面留白 | 所有几何落在幅面内缩 `≥10 mm` 的有效加工区内 | E2_calc（契约阈值） |
| `LASER-MAT-01` | 材料准入 | 材料必须在白名单内；PVC/ABS/PC 及含氯、未知材料一律 FAIL | E1_wiki_only |
| `LASER-MAT-02` | 木纹方向 | 每块胶合板须声明木纹角；承力板木纹沿跨度；活页切缝平行于表板木纹 | E1_wiki_only |
| `LASER-MAT-03` | 贴膜与床面 | 正反面贴保护膜；开辅助气；禁止板材直接贴在整面金属板上切 | E1_wiki_only + E2_calc |
| `LASER-MAT-04` | 多光源边界 | 蓝光（450 nm）禁切透明/白/浅蓝亚克力；矩形光斑须分别申报 `kerf_x` 与 `kerf_y` | E1_wiki_only（RES-0022） |
| `LASER-POST-01` | 退火与粘接 | 亚克力溶剂粘接默认 Weld-On #4；禁 502/丙酮/酒精擦拭；受力或溶剂粘接前 80 °C 退火 1 h/mm（≥2 h） | E1_wiki_only（RES-0022） |
| `LASER-OPT-01` | 光学导光 | 侧发光导光板必用 3–6 mm 透明浇铸亚克力背面镜像雕刻；LED 灯带与柔光面须留防热点间距/扩散层 | E1_wiki_only（RES-0022） |
| `LASER-THERM-01` | 电子热安全 | 亚克力壳内连续工作温度 ≤82 °C（禁高密 LED 直贴裸亚克力）；木壳热源接触面 ≤100 °C；锂电防刺穿与 USB 止挡 | E1_wiki_only + E2_calc |

---

## 1. 切缝与板厚红线（`LASER-KERF-01` ~ `LASER-KERF-03`）

### `LASER-KERF-01`｜切缝补偿：先梳尺测 kerf，每条路径声明补偿方向

- **规则 ID**：`LASER-KERF-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  # kerf：光斑实际切掉的缝宽。未实测时取主仓 catalog/tolerances.yaml 的标称值，
  # 但标称值只允许用于打样首件，整板生产前必须用梳尺试片覆盖。
  KERF_NOMINAL = {"birch_plywood_3mm": 0.15, "cast_acrylic_3mm": 0.12}   # mm，标称
  k = machine.get("kerf_measured_mm") or KERF_NOMINAL.get(material.id)
  if k is None:
      raise GateFail("LASER-KERF-01: 材料无 kerf 标称值且未实测（5 mm 板/未登记材料）")
  if not (0.05 <= k <= 0.40):
      raise GateFail(f"LASER-KERF-01: kerf={k} 超出 0.05~0.40mm 合理区间，梳尺或功率设置有误")
  if machine.get("kerf_measured_mm") is None:
      warn("LASER-KERF-01: 使用标称 kerf，整板前须梳尺实测并回写 kerf_measured_mm")

  # 补偿方向：每个闭合切割路径必须显式声明，缺省即 FAIL（禁止静默不补偿）
  for path in cut_paths:
      if path.role == "outer_contour":       # 零件外轮廓：材料在外侧，路径向外偏 kerf/2
          required = "out"
      elif path.role in ("inner_cut", "hole", "slot"):
          required = "in"                    # 内孔/槽：路径向内偏 kerf/2（孔切出来会变大）
      if path.kerf_side != required:
          raise GateFail(f"LASER-KERF-01: 路径 {path.id} 补偿方向应为 {required}，实为 {path.kerf_side}")
  ```
- **物理机理**：激光切缝不是一条几何线，而是被烧蚀/汽化掉的一条缝，宽度即 kerf<sup>★</sup>。行业经验 kerf 在 0.08~1 mm 之间，板材常见 0.1~0.3 mm，随材料、厚度、焦距、辅助气压变化，甚至同一张板上直线与曲线、X 与 Y 方向都不一样<sup>★</sup>。缝被切掉后，**外轮廓的零件比图纸小、内孔比图纸大**，各差一个 kerf。所以补偿必须按「材料在哪一侧」逐路径决定：外轮廓向外偏 `kerf/2`，内孔向内偏 `kerf/2`。kerf 只能靠本机本材料的梳尺试片得到（一组间距递增的平行线，量哪一档开始连/断），标称值只是起点。
- **典型创客踩坑反例**：Inkscape 里画好 3.0 mm 的槽直接下发，切出来槽宽 3.15 mm，榫头一插就晃；导入 SVG 时软件「按路径中心线」而绘图者以为「按外形」，孔全部偏大 0.15 mm；同一文件换一台 60 W 机器切，kerf 从 0.12 变成 0.22，整盒全部松垮；或者只给外轮廓做了补偿，圆孔全部忘了，磁铁一按就掉。
- **证据等级**：E1_wiki_only（CutLaserCut 技术页：kerf 0.08~1 mm、随材料/焦距/气压/方向变化；主仓 `catalog/tolerances.yaml` 标称值）+ E2_calc（偏置 `kerf/2` 的几何推导）。

### `LASER-KERF-02`｜紧配/滑配公式：槽与齿按实测板厚和 kerf 分别画线

- **规则 ID**：`LASER-KERF-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  t = material["measured_thickness_mm"]          # 来自 LASER-KERF-03，禁止用标称值
  k = machine["kerf_measured_mm"] or kerf_nominal
  # 切出尺寸与画线尺寸的关系（单侧吃掉 kerf/2）：
  #   槽（孔）：切出槽宽 = 画线槽宽 + kerf   →  画线 = 目标 − kerf
  #   齿（岛）：切出齿宽 = 画线齿宽 − kerf   →  画线 = 目标 + kerf
  # 装配总间隙 C = 切出槽宽 − 切出齿宽 = Cs + Cf
  Cs, Cf = joint.slot_clearance_mm, joint.finger_clearance_mm
  joint.slot_drawn_mm   = t + Cs + k
  joint.finger_drawn_mm = t - Cf + k

  C = Cs + Cf
  if material.family == "acrylic":
      if C < 0.10:
          raise GateFail(f"LASER-KERF-02: 亚克力配合总间隙 {C:.2f}mm < 0.10mm（过盈，见 LASER-JOINT-03）")
      if C > 0.30:
          raise GateFail("LASER-KERF-02: 亚克力间隙 >0.30mm，仅靠胶层无法定位")
  else:  # 胶合板
      if not (0.00 <= C <= 0.30):
          raise GateFail(f"LASER-KERF-02: 胶合板配合总间隙 {C:.2f}mm 超出 0~0.30mm")
  if joint.fit_class == "slip_fit" and C < 0.15:
      raise GateFail("LASER-KERF-02: 滑配总间隙 <0.15mm，拆不下来")
  if joint.fit_class == "press_fit" and C > 0.10:
      raise GateFail("LASER-KERF-02: 紧配总间隙 >0.10mm，失去定位作用")
  if joint.fit_class == "press_fit" and material.family == "acrylic":
      raise GateFail("LASER-KERF-02: 亚克力禁止紧配（过盈）设计")
  # 紧固件过孔同理：M3 螺杆过孔切出目标 3.2~3.4mm → 画线 = 目标 − kerf
  ```
- **物理机理**：槽和齿来自两张不同的板，各自被 kerf 影响的方向相反——槽被切大一个 kerf，齿被切小一个 kerf；若两者都按 `t` 画线，装配后总间隙是 `2 × kerf`（约 0.3 mm），这就是「按实测板厚画也松」的根源<sup>◆</sup>。正确做法是槽画大、齿画小，把 kerf 补回来，再叠加想要的配合间隙：胶合板紧配（胶合定位）总间隙 0~0.10 mm，滑配（可反复拆装）0.15~0.30 mm；主仓公差表对 3 mm 桦木板给出的单侧配合补偿 0.08 mm<sup>★</sup> 对应总间隙约 0.16 mm，属偏紧的滑配。亚克力是脆性材料且以胶接为主，间隙只用来容纳胶层，不能为负。
- **典型创客踩坑反例**：槽和齿都画成 3.0 mm，自以为「零间隙紧配」，实际切出来 0.3 mm 间隙，箱子晃得像纸盒；反过来为了「紧」把齿画成 3.3 mm、槽画成 2.8 mm，桦木板敲两下就劈，亚克力直接角裂；或者只按 3.0 mm 标称板厚算间隙，这张板实测 3.25 mm，齿比槽还宽。
- **证据等级**：E2_calc（切出/画线尺寸关系与配合间隙推导）+ E1_wiki_only（主仓 `catalog/tolerances.yaml` 的桦木板配合补偿 0.08 mm）。

### `LASER-KERF-03`｜标称 vs 实测板厚：下料前四点卡尺锁参

- **规则 ID**：`LASER-KERF-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  # 测法（桦木板厂商标准）：距板边 ≥25mm、四边中点各测一点，取算术平均；
  # 同板厚度差 = 四点最大值 − 最小值。
  t_pts = material["thickness_samples_mm"]        # 长度必须为 4
  if t_pts is None or len(t_pts) != 4:
      raise GateFail("LASER-KERF-03: 缺少四点实测板厚，禁止用标称值生成榫槽几何")
  t = sum(t_pts) / 4
  material["measured_thickness_mm"] = t
  t_min, t_max = card.envelope_mm["thickness_range_standard_mm"]
  if not (t_min <= t <= t_max):
      raise GateFail(f"LASER-KERF-03: 实测 {t:.2f}mm 超出板材卡范围 [{t_min}, {t_max}]，来料与卡不符")
  if max(t_pts) - min(t_pts) > 0.30:
      raise GateFail("LASER-KERF-03: 同板厚度差 >0.30mm，不适合做整板指接榫")
  if max(t_pts) - min(t_pts) > 0.20:
      warn("LASER-KERF-03: 同板厚度差 0.20~0.30mm，超出激光级桦木板标准，榫槽按最厚点复核")
  if sheet.batch_id != material.last_calibrated_batch:
      warn("LASER-KERF-03: 新批次板材，须重做梳尺与配合试片")
  # 榫槽深度、齿长、T 型槽叠厚等全部引用 measured_thickness_mm
  if any(j.thickness_mm != t for j in joints):
      raise GateFail("LASER-KERF-03: 存在未使用实测板厚的榫槽定义")
  ```
- **物理机理**：胶合板厚度由单板层数与砂光决定，3 mm 激光级桦木板为 3 层，标称公差 ±0.3 mm，同一张板内厚度差允许到 0.2 mm<sup>★</sup>；普通 Baltic birch 砂光板 3 mm 的公差是 +0.3/−0.4 mm<sup>★</sup>。浇铸亚克力更松：ISO 7823-1 规定公差为 ±(0.4 + 0.1 × 标称厚度)，3 mm 板即 ±0.7 mm<sup>★</sup>。榫槽深 0.1 mm 的偏差就足以让榫头凸出或凹陷、让滑配变紧配，所以几何必须以「这一张板」的实测值为准，标称值只用于采购。换批次等于换材料，须重新锁参。
- **典型创客踩坑反例**：按 3.0 mm 画好整套榫槽，到手的板实测 3.28 mm，所有齿插不到底、箱角外凸一圈；两张板来自不同批次，一张 2.9、一张 3.2，混用后一半榫头松一半紧；亚克力视窗按 3.0 mm 开槽，板子实际 3.6 mm，直接卡不进去。
- **证据等级**：E1_wiki_only（SVEZA LASER 桦木板企业标准 STO 52654419-003-2024：3.0 mm/3 层、标称公差 ±0.3、同板差 ≤0.2、四点测法；Wolstenholme Baltic birch 公差表；PLEXIGLAS 厚度公差公式）+ E2_calc（厚度差对配合的影响与 0.30 mm 拒收线）。

---

## 2. 结构与节点红线（`LASER-JOINT-01` ~ `LASER-JOINT-05`）

### `LASER-JOINT-01`｜指接榫：齿宽下限、留肩 ≥6 mm、齿距整除

- **规则 ID**：`LASER-JOINT-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  t = material["measured_thickness_mm"]
  if material.family == "acrylic":
      w_min = max(8.0, 2.0 * t)
  else:
      w_min = max(6.0, 1.5 * t)
  for j in joints where j.type == "finger_joint":
      if j.finger_cut_width_mm < w_min:          # 切出后的齿宽
          raise GateFail(f"LASER-JOINT-01: 齿宽 {j.finger_cut_width_mm:.2f}mm < {w_min:.1f}mm")
      if j.shoulder_mm < 6.0:                    # 首末齿/槽到板角的实体留肩
          raise GateFail("LASER-JOINT-01: 指接榫留肩 <6.0mm，板角易劈裂")
      # 一条边的分配：边长 = n×(齿宽 + 槽宽) + 2×留肩，n 为整数且 ≥2
      n = j.finger_count
      if n < 2 or n != int(n):
          raise GateFail("LASER-JOINT-01: 齿数不是 ≥2 的整数")
      pitch = j.finger_cut_width_mm + j.slot_cut_width_mm
      if abs(j.edge_length_mm - (n * pitch + 2 * j.shoulder_mm)) > 1.0:
          raise GateFail("LASER-JOINT-01: 齿距无法整除边长，余量 >1.0mm")
      if abs(j.slot_depth_mm - t) > 0.10:        # 槽深 = 对接板实测厚度
          raise GateFail("LASER-JOINT-01: 槽深与对接板实测厚度不一致")
  ```
- **物理机理**：齿是被两条切缝夹出来的一条窄梁，齿宽越小，剩下的截面越接近切缝的热影响区（烧焦、碳化），受力时从齿根劈开；行业建议切割特征宽度不要小于板厚<sup>★</sup>，胶合板还要再留余量，所以下限取 1.5×t 且不小于 6 mm；亚克力脆，取 2×t 且不小于 8 mm。留肩是齿列两端保留的实体，用来把载荷从齿根分散到整块板，留肩过小等于在板角开了缺口。齿距不能整除边长时，余量若硬塞进某一端，会造成两板齿列错位、合不上角。Track B 原语默认齿宽 8.0 mm，对应 3 mm 板。
- **典型创客踩坑反例**：3 mm 板画 3 mm 宽的齿，切完一排齿像梳子，掰一下整排齐根断；为了「齿多一点更结实」把首齿贴着板角，箱角一受力就沿木纹裂开；边长 250 mm、齿距 16 mm 算出 15.625 个齿，软件自动在末尾补一个半齿，对插时两板差半个齿距。
- **证据等级**：E1_wiki_only（CutLaserCut：切割特征最小宽度不宜小于板厚）+ E2_calc（齿宽/留肩/整除关系推导）；留肩 6.0 mm 为契约阈值。

### `LASER-JOINT-02`｜M3 T 型槽：方螺母 DIN 562 的槽宽、槽长与螺钉长度

- **规则 ID**：`LASER-JOINT-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  # 螺母卡 fastener-m3-square-nut-din562：M3 对边 s=5.5(max)/5.2(min)，厚 m=1.8(max)/1.4(min)，
  # 对角 e≥7.0；最大正方形几何对角线 = 5.5×√2 = 7.78 mm（E2_calc）
  nut = bom["fastener-m3-square-nut-din562"]
  s_max, m_max, e_geo = 5.5, 1.8, 7.78
  for j in joints where j.type == "tslot_m3":
      if j.nut_slot_cut_width_mm < s_max + 0.3:           # 切出后的槽宽 ≥5.8
          raise GateFail("LASER-JOINT-02: 螺母槽宽 <5.8mm，方螺母放不进")
      if j.nut_slot_cut_length_mm < e_geo + 0.2:          # 切出后的槽长 ≥8.0
          raise GateFail("LASER-JOINT-02: 螺母槽长 <8.0mm，螺母无法转正落位")
      if m_max + 0.3 > j.carrier_sheet_min_thickness_mm:  # 螺母须完全卧入载板厚度
          raise GateFail("LASER-JOINT-02: 螺母厚 1.8mm 超出载板可用厚度，需叠板做槽")
      if j.slot_edge_to_panel_edge_mm < max(3.0, t):
          raise GateFail("LASER-JOINT-02: 螺母槽边距板边 <max(3.0, t)，槽壁易撕裂")
      stack = j.cover_sheet_thickness_mm + j.carrier_sheet_thickness_mm
      if not (j.screw_length_mm >= stack + m_max):
          raise GateFail("LASER-JOINT-02: 螺钉长度不足以穿过叠板并拧满螺母")
      if j.screw_length_mm > stack + m_max + 3.0:
          warn("LASER-JOINT-02: 螺钉伸出螺母 >3.0mm，核对箱内是否干涉")
      warn("LASER-JOINT-02: DIN 562 薄螺母有效啮合仅 1.8mm(0.6d)，仅限面板定位锁紧；振动/承载处改用尼龙隔离柱")
  ```
- **物理机理**：激光切割箱体的免胶 T 型槽由两块板叠成：载板开出能让方螺母整体落位的宽槽（按对角线留长），盖板只开螺杆过孔并压住螺母，螺钉从盖板穿入拧进卧在载板里的螺母<sup>◆</sup>。螺母能否落位取决于三个尺寸：对边 5.5 mm 决定槽宽，对角 7.78 mm 决定螺母转正所需的槽长，厚度 1.8 mm 决定它能否卧进载板——3 mm 板够用，2 mm 板不够。薄螺母的牙长只有 1.8 mm，远低于钢对钢 1 倍直径的啮合经验值，所以它只适合面板定位，不适合承受拉脱或振动载荷<sup>◆</sup>。所有槽尺寸都是**切出值**，画线须再按 `LASER-KERF-01` 减去 kerf。
- **典型创客踩坑反例**：槽按对边 5.5 mm 开成 5.5×5.5 的方孔，螺母斜着能塞进去却转不正，螺钉拧不上；槽画线 5.8 mm 忘了减 kerf，切出来 5.95 mm，螺母在槽里晃、每次开合都移位；用 12 mm 螺钉锁 3+3 mm 板叠，螺钉尖穿出螺母 7 mm 顶到里面的电路板；把 T 型槽开在离板边 1.5 mm 处，拧紧时槽壁整条撕裂。
- **证据等级**：E1_wiki_only（DIN 562 尺寸表：M3 对边 5.5、厚 1.8、e≥7.0）+ E2_calc（对角线 7.78、槽宽/槽长余量、螺钉长度链）。

### `LASER-JOINT-03`｜亚克力防敲击过盈：只做间隙配合 + 胶接

- **规则 ID**：`LASER-JOINT-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  for j in joints where j.material_b == "acrylic" or j.material_a == "acrylic":
      C = j.slot_cut_width_mm - j.finger_cut_width_mm
      if C < 0.10:
          raise GateFail(f"LASER-JOINT-03: 亚克力配合间隙 {C:.2f}mm <0.10mm（过盈/零间隙），禁止敲击装配")
      if j.assembly_method in ("press_fit", "hammer", "mallet"):
          raise GateFail("LASER-JOINT-03: 亚克力节点禁止压配/敲击装配，须间隙配合 + 胶接")
      if j.bonding not in ("solvent_cement", "acrylic_adhesive", "mechanical_clamp"):
          raise GateFail("LASER-JOINT-03: 亚克力间隙配合缺少胶接或机械夹紧定义")
  # 亚克力件被刚性框/槽嵌装时须预留热伸缩量：全长间隙 ≥ 2.5 mm/m（E2_calc，取厂商 5 mm/m 余量的一半）
  for p in parts where p.material == "acrylic" and p.captured_both_ends:
      gap_total = p.left_gap_mm + p.right_gap_mm
      if gap_total < 0.0025 * p.free_length_mm:
          raise GateFail("LASER-JOINT-03: 嵌装亚克力板伸缩余量不足（需 ≥2.5 mm/m）")
  ```
- **物理机理**：浇铸亚克力是脆性、低伸长的材料（拉伸断裂伸长约 8%<sup>★</sup>），应力集中在缺口和尖角处，不会像木材那样压溃让位。过盈配合靠材料塑性变形实现，亚克力没有这个余地：敲进去的瞬间在槽底和角部产生拉应力，裂纹从缺陷处起裂并沿切缝热影响区扩展，常见「装的时候没事，一周后自己裂开」<sup>◆</sup>。亚克力箱体的正确做法是 0.10~0.30 mm 间隙就位，用氯代烃溶剂胶（二氯甲烷类）或亚克力专用胶把间隙填满形成胶接。另外亚克力的热伸缩明显，厂商给出的安装伸缩余量是 5 mm/m<sup>★</sup>，被两端固定的视窗必须留出伸缩空间，否则温升后自行拱起或把框顶裂。
- **典型创客踩坑反例**：把桦木板那套「齿比槽大 0.1 mm」的紧配照搬到亚克力，用橡皮锤敲进去，当天没裂，三天后从齿根裂到板边；视窗按框内尺寸零间隙开料，夏天太阳一晒中间鼓起、角上崩边；用 502 胶粘亚克力（氰基丙烯酸酯会使 PMMA 产生应力开裂），胶没干透就出现蛛网状裂纹。
- **证据等级**：E1_wiki_only（ACRYLITE 浇铸板技术页：断裂伸长率约 8%；PLEXIGLAS 常见问题：安装伸缩余量 5 mm/m）+ E2_calc（间隙配合与 2.5 mm/m 室内余量推导）。

### `LASER-JOINT-04`｜活页（kerf bend / living hinge）：缝距、留桥、端距与弯曲半径

- **规则 ID**：`LASER-JOINT-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  t = material["measured_thickness_mm"]
  k = machine["kerf_measured_mm"] or kerf_nominal
  for h in joints where h.type == "living_hinge":
      pitch = h.slit_pitch_mm                 # 相邻切缝中心距
      ligament = pitch - k                     # 留桥：相邻切缝之间剩余的实体宽度
      if pitch < 1.0:
          raise GateFail(f"LASER-JOINT-04: 切缝间距 {pitch:.2f}mm <1.0mm")
      if ligament < 0.5:
          raise GateFail(f"LASER-JOINT-04: 留桥宽 {ligament:.2f}mm <0.5mm，一折即断")
      if h.bridge_mm < 2.0:                    # 同一排相邻切缝端部之间的实体桥
          raise GateFail("LASER-JOINT-04: 同排切缝端部桥宽 <2.0mm")
      if h.edge_margin_mm < 3.0:               # 活页区两侧到零件边的实体带
          raise GateFail("LASER-JOINT-04: 活页区边缘留白 <3.0mm")
      if h.bend_radius_mm < 5.0 * t:
          raise GateFail(f"LASER-JOINT-04: 弯曲半径 {h.bend_radius_mm:.1f}mm <5×t={5*t:.1f}mm")
      if material.family == "acrylic":
          if t >= 5.0:
              raise GateFail("LASER-JOINT-04: 5mm 及以上亚克力禁止做活页，改用外置合页")
          if not h.coupon_bend_tested:
              warn("LASER-JOINT-04: 亚克力活页须先做试片弯折 ≥20 次再投产")
  ```
- **物理机理**：活页把一块刚性板变成铰链，靠的是密排切缝之间留下的一排细「桥」：切缝让材料在厚度方向失去约束，桥像一串短梁一样转动<sup>★</sup>。柔度由缝距决定——缝距越小越软，但留桥 `= 缝距 − kerf` 也越窄；留桥一旦低于 0.5 mm，桥宽已与切缝热影响区同量级，弯折时受拉面一次拉断。同排切缝端部之间必须留一段实体桥传递拉力，交错排布（砖缝式）让载荷分散到相邻行<sup>★</sup>。弯曲半径决定桥的转角与外侧纤维的拉伸应变，半径越小外侧越先裂；按板厚比例取 `R ≥ 5×t`（3 mm 板即 15 mm）<sup>◆</sup>。亚克力本身不耐反复弯折，长期恒定载荷（如书的重量）会把桥压断<sup>★</sup>，所以只用于弯折次数有限的盒盖，并且越薄越好。Track B 原语默认缝距 1.8 mm、桥宽 2.0 mm，对应 3 mm 板。
- **典型创客踩坑反例**：缝距设成 0.6 mm，kerf 0.15 mm 之下留桥只剩 0.45 mm，试片一折整条齐刷刷断；缝距 1.0 mm 但 kerf 实测 0.25 mm，留桥比预期窄 0.1 mm；桥宽给 1 mm，翻盖十几次就从桥的位置开裂；给 5 mm 亚克力做活页当书封，合上一次就裂；活页区一直切到零件边缘，边缘那排桥没有约束，翻几次外翻。
- **证据等级**：E1_wiki_only（Trotec：亚克力切缝间距约 1~1.5 mm、恒定载荷会压断桥；1c3d 技术文：3 mm 浇铸亚克力桥宽 0.8~1.2 mm、最小弯曲半径 15 mm；Handyloom：3 mm 胶合板切缝间距 2~3 mm）+ E2_calc（留桥 = 缝距 − kerf、`R ≥ 5×t`）。

### `LASER-JOINT-05`｜亚克力内角 R≥1.0 mm 防裂

- **规则 ID**：`LASER-JOINT-05`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  R_MIN = 1.0                                   # 契约阈值；标杆项目设计目标取 1.5mm
  for path in cut_paths where path.material == "acrylic":
      for corner in path.inside_corners:        # 凹角：材料在转角内侧
          if corner.radius_mm < R_MIN:
              raise GateFail(f"LASER-JOINT-05: 亚克力内角 R={corner.radius_mm:.2f}mm <1.0mm")
      if path.min_feature_width_mm < 1.0:
          raise GateFail("LASER-JOINT-05: 亚克力特征最窄处 <1.0mm")
      if path.min_feature_width_mm < t:
          warn("LASER-JOINT-05: 亚克力特征宽度小于板厚，结构脆弱")
      if path.min_hole_edge_distance_mm < 2.0:
          raise GateFail("LASER-JOINT-05: 孔边到板边 <2.0mm，孔口易崩")
  # 装配：亚克力上禁止攻丝；螺钉夹紧须带垫片/隔离柱，不得直接拧紧到板面
  ```
- **物理机理**：尖的凹角在力学上是应力集中点，应力集中系数随曲率半径减小急剧上升，半径趋近于零时趋于无穷<sup>◆</sup>。木材有纤维桥接裂纹，亚克力没有——凹角处一旦产生拉应力（装配别劲、螺钉预紧、热伸缩），裂纹立刻沿切缝的熔融再凝固层向外跑。把凹角倒成 `R≥1.0 mm` 的圆角能显著降低峰值应力；行业经验还指出切割特征窄于 1 mm 很容易在切割中翘曲或变脆<sup>★</sup>。孔口同样是应力集中点，孔边离板边太近时拧紧即崩边。
- **典型创客踩坑反例**：视窗口四个内角画成直角，装进框里第二天对角裂开；隔板槽的端部是尖角，插隔板时一用力槽端裂穿；M3 孔开在离板边 1 mm 处，拧螺丝把边拧掉一块；想在亚克力上直接攻 M3 丝，丝锥一转就裂。
- **证据等级**：E1_wiki_only（CutLaserCut：窄于 1 mm 的特征易碎易翘曲）+ E2_calc（凹角应力集中机理）；`R≥1.0 mm` 为契约阈值 · 待 E3 标定，标杆项目按更严的 1.5 mm 执行。

---

## 3. 排料与切割顺序红线（`LASER-NEST-01` ~ `LASER-NEST-04`）

### `LASER-NEST-01`｜闭合路径与零重线：共边必须合并，禁止双线重切

- **规则 ID**：`LASER-NEST-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  EPS_PT, EPS_DIST, EPS_OVERLAP = 0.05, 0.05, 0.5      # mm
  for path in cut_paths:
      if path.role == "engrave":
          continue
      if dist(path.start, path.end) > EPS_PT or path.node_count < 3:
          raise GateFail(f"LASER-NEST-01: 切割路径 {path.id} 未闭合")
      if path.self_intersects():
          raise GateFail(f"LASER-NEST-01: 路径 {path.id} 自相交")
  for a, b in combinations(cut_paths, 2):
      for sa in a.segments:
          for sb in b.segments:
              if sa.collinear_with(sb, tol=EPS_DIST) and sa.overlap_length(sb) > EPS_OVERLAP:
                  raise GateFail(f"LASER-NEST-01: 重线 {a.id}/{b.id}，同一条边被切两次")
  if cut_paths.count_containing_duplicate_geometry() > 0:
      raise GateFail("LASER-NEST-01: 存在完全重合的重复路径（复制粘贴残留）")
  ```
- **物理机理**：激光按矢量逐段执行，图纸里的每一条线都会被真实地走一遍。两条零件共用一条边时，如果各自都画了这条线，激光会在同一位置切两次：第二次切的是空气和已碳化的侧壁，能量被侧壁吸收，边缘烧成深槽、严重时起火引燃蜂窝床上的碎屑；同时也白白多花一倍时间<sup>◆</sup>。正确做法是共边合并成一条只切一次的线（两零件共用，零间距），或者不共边、拉开到安全间距（`LASER-NEST-03`）。路径不闭合则是更隐蔽的问题：图形软件里的「开口」会在切割时留一个小桥，零件掉不下来，或者被当成雕刻线。
- **典型创客踩坑反例**：Illustrator 里「路径查找器 → 合并」没点，两个矩形共用边被描了两遍，切完那条边焦黑且比别处宽 0.3 mm；复制粘贴出一排零件时忘了删原件，整套文件被切两遍，蜂窝床冒火；DXF 导入后多出几十条 0.01 mm 长的碎线段，机器在那来回空走，局部烧出黑点。
- **证据等级**：E2_calc（共线重叠判定与重复切割的能量叠加分析）。

### `LASER-NEST-02`｜图层分离与切割顺序：内孔先切、外框后切

- **规则 ID**：`LASER-NEST-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  LAYERS = {"engrave": "green", "inner_cut": "blue", "outer_cut": "red"}   # Track B 约定
  for layer in svg.layers:
      if layer.color not in LAYERS.values():
          raise GateFail(f"LASER-NEST-02: 未登记的图层颜色 {layer.color}，切割/雕刻职责不明")
      roles = {p.role for p in layer.paths}
      if len(roles) != 1:
          raise GateFail("LASER-NEST-02: 同一图层混有内孔与外框，无法保证切割顺序")
  order = machine.exec_order                         # 实际执行序：图层顺序 + 图层内路径顺序
  idx = lambda p: order.index(p)
  for part in parts:
      if idx(part.outer_contour) <= max(idx(p) for p in part.inner_cuts):
          raise GateFail(f"LASER-NEST-02: 零件 {part.id} 外框先于内孔切割")
      if idx(part.outer_contour) <= max(idx(p) for p in part.engraves):
          raise GateFail(f"LASER-NEST-02: 零件 {part.id} 外框先于雕刻")
  # 推荐顺序：雕刻（绿）→ 全部内孔（蓝，小孔先于大孔）→ 外框（红）最后
  ```
- **物理机理**：外框一旦切完，零件就与母材分离，只剩自重、蜂窝床摩擦或几条微连接（micro-tabs）固定；此时再切内孔，任何一点振动或气流都会让零件移位，内孔随之偏位、孔壁出现台阶<sup>◆</sup>。雕刻在材料表面上进行，如果放在切割之后，掉下来的零件已经不在原位，雕刻内容会错位甚至刻到蜂窝床上。所以顺序必须是雕刻 → 内孔 → 外框，且内孔与外框分别放在独立图层，让操作者和门禁都能一眼核对。
- **典型创客踩坑反例**：全部线条都在一个红色图层，机器按绘制顺序切，先切了外框再切磁铁孔，孔位偏 0.5 mm、孔壁一圈台阶；学员以为「软件会自动先切里面」，结果那台机器按图层从上到下执行，外框图层在上面；盒盖上的刻字在切割后进行，文字刻在了母材上，盒盖上是空白。
- **证据等级**：E2_calc（零件脱离母材后的自由度与顺序约束推导）。

### `LASER-NEST-03`｜排料间距 ≥2.0 mm

- **规则 ID**：`LASER-NEST-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  GAP_MIN = 2.0                                  # mm，契约阈值
  for a, b in combinations(parts, 2):
      d = min_distance(a.cut_geometry, b.cut_geometry)
      if d < GAP_MIN:
          raise GateFail(f"LASER-NEST-03: 零件 {a.id}/{b.id} 间距 {d:.2f}mm <2.0mm")
  # 例外：同一零件内部按设计排布的活页切缝，须显式声明 hinge_zone，否则同样按 <2.0mm 判 FAIL
  ```
- **物理机理**：两条切缝之间的材料是一根细梁，间距小于 2 mm 时它只有几个 kerf 宽，切割时两侧的热量叠加，小梁被烤焦、翘曲，甚至直接烧穿，零件与母材粘在一起<sup>◆</sup>；间距足够还能在切割时保留一条约 1 mm 的细颈作为微连接，让切完的零件不掉落。2.0 mm 也是给排料软件和门禁一个统一、可机检的下限，避免「看起来差不多挨着」的判断。
- **典型创客踩坑反例**：为了省料把零件间隙排成 0.8 mm，切完一整排小零件互相粘连，掰下来边缘全带焦渣；共边排料没做合并（见 `LASER-NEST-01`），间距是 0，那条边被切两遍起火；活页缝距 1.8 mm 被门禁误报，是因为没在 spec 里声明 `hinge_zone`。
- **证据等级**：E2_calc（细梁热叠加与间距下限推导）；`2.0 mm` 为契约阈值 · 待 E3 标定。

### `LASER-NEST-04`｜有效加工区留白 ≥10 mm

- **规则 ID**：`LASER-NEST-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  MARGIN = 10.0                                  # mm，契约阈值
  bed = machine["bed_mm"]                        # 如 600×400
  for geom in all_geometry:                      # 含切割与雕刻
      if not (MARGIN <= geom.x_min and geom.x_max <= bed.x - MARGIN
              and MARGIN <= geom.y_min and geom.y_max <= bed.y - MARGIN):
          raise GateFail("LASER-NEST-04: 几何越出幅面内缩 10mm 的有效加工区")
  sheet = material["sheet_size_mm"]
  if sheet.x > bed.x or sheet.y > bed.y:
      raise GateFail("LASER-NEST-04: 板材尺寸大于机床幅面")
  # 几何相对板材四边另留 ≥5mm 修边余量（不足记 WARN，由人确认）
  if distance_from_geometry_to_sheet_edge() < 5.0:
      warn("LASER-NEST-04: 几何距板材边缘 <5mm，板边通常不平直/有贴膜残胶")
  ```
- **物理机理**：机床标称幅面不等于可用幅面：幅面四周有压条、夹具、蜂窝床边框，光口在边缘处可能被遮挡或离焦，板边本身也不平直。给所有几何留 10 mm 的内缩，可以保证每一条切缝都在焦点稳定、辅助气流可达的区域内<sup>◆</sup>，同时避免切割到夹具。图纸原点约定在幅面左下角，SVG 以 1:1 mm 导出，避免软件默认的像素单位或 Y 轴翻转造成整板镜像。
- **典型创客踩坑反例**：排料贴着 600×400 的边排满，最外圈零件被压条压住切不透；按 600×400 画好，机器实际是 500×300 幅面，文件直接越界报警；SVG 以 96 dpi 导入，尺寸变成原来的 1.33 倍，整板放不下。
- **证据等级**：E2_calc（有效加工区几何判定）；`10 mm` 为契约阈值 · 待按机床 E3 标定。

---

## 4. 材料与工艺红线（`LASER-MAT-01` ~ `LASER-MAT-03`）

### `LASER-MAT-01`｜严禁切割 PVC / ABS / PC 等含氯有毒材料（白名单制）

- **规则 ID**：`LASER-MAT-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  ALLOWED = {"birch_plywood", "mdf_laser_grade", "cast_acrylic", "extruded_acrylic",
             "paper", "cardboard"}
  BANNED_ALIAS = ("pvc", "vinyl", "pleather", "faux leather", "sintra", "kydex",
                  "abs", "polycarbonate", "lexan", "pc板", "亚克力abs", "泡沫", "hdpe",
                  "fiberglass", "carbon fiber", "pcb")
  if material.id not in ALLOWED:
      raise GateFail(f"LASER-MAT-01: 材料 '{material.id}' 不在激光白名单，禁止下发")
  text = f"{material.name} {material.sku}".lower()
  if any(alias in text for alias in BANNED_ALIAS):
      raise GateFail(f"LASER-MAT-01: 材料 {material.id} 命中禁切关键词")
  for item in bom.sheet_goods:                    # BOM 级拦截：来料名里带 PVC/ABS/PC 一律 FAIL
      if any(a in item.name.lower() for a in BANNED_ALIAS):
          raise GateFail(f"LASER-MAT-01: BOM 项 {item.sku} 含禁切材料")
  ```
- **物理机理**：激光切割靠高温分解材料。PVC（聚氯乙烯）含氯，受热释放氯化氢/氯气，会腐蚀聚焦镜片、反射镜、金属运动部件与运动控制系统，且对呼吸系统有毒；人造革、PVC 发泡板（Sintra）、Kydex 等都是同类含氯材料<sup>★</sup>。ABS 不易汽化而是熔融，容易起火并在蜂窝床上留下熔融物，烟气中含氰化氢类产物<sup>★</sup>；聚碳酸酯（Lexan）强烈吸收 CO₂ 激光，切割效果差、变色、易起火，多所高校创客空间将其列为禁切<sup>★</sup>。由于材料风险来自「未知成分」，本规则采用**白名单制**：只有明确在名单内的材料才能下发，未知材料、无标识的塑料板一律 FAIL，由人查阅 SDS 第 10 节确认后再加白<sup>★</sup>。
- **典型创客踩坑反例**：学员拿一块「透明塑料板」当亚克力切，切完机器镜头起雾、一周内镜片报废——那是 PC；切 PVC 展板做标牌，排风管里全是白霜状腐蚀物；用 ABS 打印板的边角料切割，整板起火、蜂窝床粘满熔渣；以为「亚克力」都一样，买到 ABS/PMMA 共挤板。
- **证据等级**：E1_wiki_only（MIT EHS 激光切割指南：禁含氯热塑性塑料；密歇根大学 EHS、UC Merced、华盛顿大学 FabLab 的禁切材料表：PVC 放出氯气并腐蚀镜片、ABS 放出氰化物类气体且易熔融起火、PC 切割效果差易起火）。

### `LASER-MAT-02`｜木纹方向：承力沿木纹，活页切缝平行于表板木纹

- **规则 ID**：`LASER-MAT-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  for panel in parts where panel.material.family == "plywood":
      if panel.grain_angle_deg is None:
          raise GateFail(f"LASER-MAT-02: 胶合板 {panel.id} 未声明表板木纹方向 grain_angle_deg")
      long_axis = 0.0 if panel.w_mm >= panel.h_mm else 90.0
      along = abs(((panel.grain_angle_deg - long_axis) % 180)) <= 5.0
      if panel.role == "shelf" and not along:
          raise GateFail("LASER-MAT-02: 承力搁板木纹未沿长边（跨度）方向")
      if not along:
          warn(f"LASER-MAT-02: 面板 {panel.id} 木纹与长边成 {abs(((panel.grain_angle_deg-long_axis)%180)):.0f}°")
  # 活页：切缝方向须平行于表板木纹（夹角 ≤5°）；垂直即 FAIL
  for h in joints where h.type == "living_hinge" and h.panel.material.family == "plywood":
      ang = abs(((h.slit_angle_deg - h.panel.grain_angle_deg) % 180))
      if ang > 5.0:
          raise GateFail(f"LASER-MAT-02: 活页切缝与表板木纹夹角 {ang:.0f}°，须平行（≤5°）")
  ```
- **物理机理**：胶合板的强度来自单板纤维方向：桦木板顺纹抗弯强度 ≥45 MPa、横纹 ≥30 MPa，顺纹弹性模量 ≥5000 MPa、横纹 ≥3000 MPa<sup>★</sup>，即横纹方向只有顺纹的三分之二强度、五分之三刚度。搁板受弯时若木纹垂直于跨度，挠度和断裂风险都显著上升，所以原板长边定义为表板木纹方向<sup>★</sup>，开料后每一块面板都要记住自己的木纹角。活页的桥是一排与切缝平行的细梁：切缝平行于表板木纹时，桥由顺纹纤维构成，能弯曲；垂直于木纹时，桥被切成一段段横纹短料，弯折时顺纹方向没有纤维连续，一折就断<sup>◆</sup>。注意胶合板内层单板方向与表板垂直，这里约束的是**表板**木纹。
- **典型创客踩坑反例**：搁板横着开料，木纹跨跨度，装上工具后中间明显下弯；活页按「好看」的方向排，切缝刚好垂直木纹，试片第一次翻折就整条断开；排料软件自动旋转零件省料，把本该顺纹的搁板转了 90°；用小边角料拼板，两块木纹方向不同，指接后受力不一致。
- **证据等级**：E1_wiki_only（SVEZA LASER 标准：顺纹/横纹抗弯强度与弹性模量、原板长边为外层木纹方向； Kalama 等 kerf bending 综述：天然木材纹理方向影响弯曲；Stumpy Nubs：胶合板切缝应平行于表板木纹）+ E2_calc（桥的纤维连续性推导）。**待 E3 的相反经验**：部分创客教程建议活页切缝垂直于木纹以获得更大挠度（见 `catalog/sheet-birch-plywood-3mm.yaml` 的 conflicts），须做 A/B 试片后用实测回写本规则。

### `LASER-MAT-03`｜贴膜保护与蜂窝床防回火

- **规则 ID**：`LASER-MAT-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if material.family == "acrylic":
      if not process.masking_top:
          raise GateFail("LASER-MAT-03: 亚克力正面未贴保护膜/蒙纸，切缝烟渍会熏黄板面")
      if not process.masking_bottom:
          warn("LASER-MAT-03: 亚克力背面未贴保护膜，下方飞溅/烟渍会沾污透明视窗")
  else:
      if not process.masking_top:
          raise GateFail("LASER-MAT-03: 板材正面未贴保护膜/美纹纸，切边烟渍难以清除")
  if not process.air_assist:
      raise GateFail("LASER-MAT-03: 辅助气未开，切缝易回燃且烟渍上行熏黑板面")
  if process.bed_type not in ("honeycomb", "pin", "knife_slats"):
      raise GateFail("LASER-MAT-03: 床面类型未登记，禁止把板材直接放在整面金属板上切割")
  if material.measured_thickness_mm >= 5.0 and material.family == "acrylic" and process.passes == 1:
      warn("LASER-MAT-03: 5mm 亚克力建议降低功率多次切，降低回火与熔边")
  ```
- **物理机理**：切割时切缝里的烟和熔融物会被辅助气流向下压，也会从板面上方回窜，未贴膜的板面会留下一圈黄褐色烟渍，亚克力上尤其明显；正反面贴保护膜（蒙纸、PE 膜或美纹纸）能把烟渍留在膜上、切完撕掉<sup>◆</sup>。「回火」指光束穿透板材后打在下方的金属床面上，反射回来的能量再次加热切缝底口，造成背面发白、熔边、焦痕，严重时引燃床面碎屑<sup>◆</sup>。对策是让板材下方保持镂空（蜂窝床、针床、刀条床）并开启辅助气把热量和熔融物向下带走；板材若直接贴在一整面钢板上，反射不可避免。
- **典型创客踩坑反例**：切完透明视窗再撕膜，结果膜早被烟渍熏黄，视窗边缘一圈褐色怎么擦都擦不掉；为省事不开气泵，切缝里持续冒火，3 mm 板切出 5 mm 的焦边；把亚克力放在一块不锈钢托板上切，背面全是一条条白痕；5 mm 亚克力满功率单刀切，边口熔成一圈透明圆唇，还多次回火。
- **证据等级**：E1_wiki_only（Trotec 弯折工艺页：亚克力切割会熔融粘连、须关注焦距与间距）+ E2_calc（烟渍路径、床面反射与辅助气流向推导）；贴膜与床面类型要求为工艺规范，**待按本空间机床做 E3 标定**。

### `LASER-MAT-04`｜多光源波长准入与矩形光斑双轴割缝

- **规则 ID**：`LASER-MAT-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if machine.laser_source == "blue_diode_450nm":
      if material.family == "acrylic" and material.color_opacity in ("clear", "translucent", "white", "light_blue"):
          raise GateFail("LASER-MAT-04: 蓝光二极管（450 nm）不可切割透明/白色/浅蓝色亚克力，请改用 CO2 机台或深色不透明亚克力")
      if machine.get("kerf_x_mm") is None or machine.get("kerf_y_mm") is None:
          warn("LASER-MAT-04: 二极管矩形光斑 X/Y 割缝不等，整板精配前须实测双轴割缝")
  if machine.laser_source == "co2_10600nm" and material.family == "plywood" and material.measured_thickness_mm > 12.0:
      warn("LASER-MAT-04: 桌面 CO2 切割 >12 mm 胶合板存在高起火风险，须改多遍降焦或 CNC 铣削")
  ```
- **物理机理**：蓝光二极管激光（445–455 nm）在透明、白色及浅蓝色 PMMA 中几乎直接透射不被吸收，强行切割只会烧穿底部垫板或产生熔融起泡；且多模二极管光斑呈矩形（如 0.08×0.10 mm），导致 X/Y 轴切缝宽不同，精密插接需分别标定或 45° 排料<sup>★</sup>。详见 `research/RES-0022-laser-design-craft-and-xtool-ecosystem.md`。
- **证据等级**：E1_wiki_only（xTool S1 MSDS、xTool Support 825、RES-0022）。

---

## 4B. 产品级后处理、光学与嵌入式电子热安全红线（`LASER-POST-01` / `LASER-OPT-01` / `LASER-THERM-01`）

### `LASER-POST-01`｜亚克力退火与胶水化学选型

- **规则 ID**：`LASER-POST-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if material.family == "acrylic":
      if process.adhesive in ("ca_glue", "super_glue", "502", "acetone"):
          raise GateFail("LASER-POST-01: 亚克力禁止使用 502/CA 胶（光学面白雾）或丙酮（龟裂）")
      if process.cleaner in ("ipa", "isopropyl_alcohol", "ethanol", "acetone"):
          raise GateFail("LASER-POST-01: 激光切后亚克力禁止用酒精/丙酮擦拭（瞬间应力银纹开裂）")
      if process.adhesive in ("weld_on_3", "weld_on_4", "solvent_cement") and not process.annealed_80c:
          warn("LASER-POST-01: 建议溶剂粘接前 80 °C 退火 1 h/mm（至少 2 h）并缓冷至 <60 °C，防延迟银纹开裂并提升粘接强度 >50%")
  ```
- **物理机理**：激光切割的亚克力边缘存在高热残余应力，接触溶剂、酒精或 502 蒸气会产生银纹开裂（crazing）或白雾（blooming）；80 °C 退火可释放内应力，默认选用抗发白的 Weld-On #4，且粘接前禁止火焰抛光<sup>★</sup>。
- **证据等级**：E1_wiki_only（ACRYLITE Annealing Manual、We Cut Acrylic、RES-0022）。

### `LASER-OPT-01`｜光学导光板与灯具防热点红线

- **规则 ID**：`LASER-OPT-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if product.has_edge_lit_panel:
      if panel.material != "cast_acrylic" or panel.color_opacity != "clear" or not (3.0 <= panel.thickness_mm <= 6.0):
          raise GateFail("LASER-OPT-01: 侧发光导光板必须使用 3–6 mm 透明浇铸亚克力")
      if not panel.rear_mirrored_engrave:
          warn("LASER-OPT-01: 侧发光图案建议镜像雕刻在背面以保护表面并增强景深")
  if product.has_led_diffuser and product.led_to_diffuser_mm < 15.0 and not product.high_density_cob_led:
      warn("LASER-OPT-01: SMD 灯带距柔光面 <15 mm 易出现明显灯珠热点，需加大间距、加乳白扩散板或改 COB 灯带")
  ```
- **物理机理**：透明浇铸 PMMA 透光率 >92%，靠全反射导光并在背面磨砂刻痕处散射发光；大面积导光需近疏远密微点梯度；普通 SMD 灯带距柔光面过近会产生颗粒感热点<sup>★</sup>。
- **证据等级**：E1_wiki_only（Snijlab、Routeck、RES-0022）。

### `LASER-THERM-01`｜木材与亚克力外壳嵌入式电子热安全红线

- **规则 ID**：`LASER-THERM-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if product.has_embedded_electronics:
      if material.family == "acrylic" and thermal.max_contact_temp_c > 82.0:
          raise GateFail("LASER-THERM-01: 亚克力长期工作温度上限 82 °C（HDT 99 °C），禁止高密 LED/发热器件直贴裸亚克力")
      if product.has_high_power_led_strip and material.family == "acrylic" and not thermal.aluminum_heatsink_channel:
          raise GateFail("LASER-THERM-01: 高密度 LED 灯带必须安装于铝槽散热器，严禁直接粘贴在亚克力板上")
      if material.family in ("plywood", "mdf") and thermal.max_contact_temp_c > 100.0:
          raise GateFail("LASER-THERM-01: 木质外壳热源接触面不得超过 100 °C（160 °C 起半纤维素分解，225 °C 热解产可燃气）")
      if product.has_lipo_pouch and not mechanical.lipo_foam_padding:
          raise GateFail("LASER-THERM-01: 软包锂电池舱必须加装泡棉缓冲并远离激光锐边")
      if product.has_usb_port and not mechanical.usb_backstop_relief:
          warn("LASER-THERM-01: 外部 USB 接口建议设计背面机械止挡，防止插拔推力顶断主板")
  ```
- **物理机理**：浇铸亚克力连续耐温仅 82 °C、维卡软化 115 °C；木材 160–200 °C 开始分解、225–275 °C 释放可燃热解气、350 °C 明火引燃<sup>★</sup>。灯具与物联网桌面外壳必须隔离发热驱动、加铝槽散热并保护软包锂电。
- **证据等级**：E1_wiki_only（ACRYLITE GP Datasheet、Brandforsk 2023 Timber Fire Report、RES-0022）+ E2_calc。

---

## 5. 权威参考来源

**本包规则引用的 E1 一手公开源（均在成稿前经检索/打开核对，等级 E1_wiki_only）**：

- SVEZA LASER 桦木胶合板企业标准 STO 52654419-003-2024（3.0 mm/3 层、5.0 mm/5 层、标称公差 ±0.3 mm、同板厚度差 ≤0.2 mm、四点测厚法、顺纹/横纹强度）：`https://sveza.com/upload/iblock/eef/6zky9v9736j3n7qjma91wgi9e0byh89g.pdf`
- Baltic birch 胶合板规格（砂光板厚度公差 3 mm +0.3/−0.4 mm）：`https://www.wolstenholme.com/pdf/Baltic%20Birch%20Plywood%20Specifications.pdf`
- PLEXIGLAS® 常见问题（ISO 7823-1/-2 厚度公差公式、安装伸缩余量 5 mm/m、最小冷弯半径）：`https://www.plexiglas.de/en/contact`
- ACRYLITE® 浇铸板技术页（3 mm 板典型力学值、断裂伸长约 8%、长宽公差 ±2 mm）：`https://www.acrylite.co/files/content/acrylite.co/documents/product-information/Cast-General-Grade-Technical-Information.pdf`
- CutLaserCut 激光 kerf 技术页（kerf 0.08~1 mm、随材料/焦距/气压/方向变化、特征宽度不小于板厚）：`https://cutlasercut.com/drawing-resources/expert-tips/laser-kerf/`
- Trotec 弯折切割工艺页（亚克力切缝间距约 1~1.5 mm、恒定载荷会压断桥）：`https://www.troteclaser.com/en-ca/helpcenter/materials/application-techniques/bending-technique`
- 1c3d 活页技术文（3 mm 浇铸亚克力桥宽 0.8~1.2 mm、最小弯曲半径 15 mm；胶合板木纹方向的经验建议）：`https://1c3d.com/howtos/how-to-create-laser-cut-living-hinges-in-wood-and-acrylic`
- Handyloom 活页指南（3 mm 胶合板切缝间距 2~3 mm、3 mm 亚克力 1~2 mm）：`https://handyloom.com/how-to-use-living-hinges/`
- Kerf bending 图谱综述（天然木材纹理方向对弯曲的影响）：`https://www.arch.uth.gr/uploads/users/205/publications/moNGeometrija2020_Paper_Kalama_Tzoni_Symeonidou_rev-1.pdf`
- 胶合板 kerf bending 静弯研究（纹理方向、失效起于受拉侧外层单板）：`https://www.mdpi.com/2076-3417/12/9/4303`
- Stumpy Nubs 木工期刊（胶合板切缝须平行于薄表板木纹）：`https://www.stumpynubs.com/shop-vlog/bending-plywood`
- DIN 562 方螺母尺寸表（M3：对边 5.5、厚 1.8、e≥7.0）：`https://fullerfasteners.com/tech/din-562-specifications-sqaure-thin-nuts/`、`https://bugel.kz/static/uploads/uploaded_files/standarts/DIN%20562.pdf`
- MIT EHS 激光切割指南（禁含氯热塑性塑料；未知材料查 SDS）：`https://ehs.mit.edu/wp-content/uploads/MITEHS_Laser_Cutter_Guidance.pdf`
- 密歇根大学 EHS 创客空间指南：`https://ehs.umich.edu/wp-content/uploads/2018/09/MakerspaceGuideline.pdf`
- 华盛顿大学 FabLab 许可/禁切材料表：`https://fablab.cs.washington.edu/wp-content/uploads/2023/02/Laser-Cutter-Approved-Materials-2022.12.29.pdf`
- UC Merced 创客空间激光切割说明：`https://soeinstructional.ucmerced.edu/sites/g/files/ufvvjh1671/f/page/documents/laser_cutting_in_the_makerspace.pdf`

**E2_calc 依据**：kerf 单侧偏置 `kerf/2`、槽/齿切出尺寸关系、方螺母对角线 `5.5×√2`、螺钉长度链、留桥 `= 缝距 − kerf`、`R ≥ 5×t`、共线重叠判定、有效加工区几何判定。

**E3_physical_verified**：本包未包含任何实测数据。契约阈值（2.0 mm 排料间距、10 mm 幅面留白、内角 1.0 mm、留肩 6 mm）与工艺规范（贴膜、床面）均待本空间梳尺/卡尺/弯折试验标定；实测回写后由总控统一升级证据等级，**严禁未经实测标注 E3**。
