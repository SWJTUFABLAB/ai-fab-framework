# cnc-milling-fixture 领域工程红线（Desktop CNC Milling & Fixture Domain Pack v0.1 · Track A）

> 目标入库路径：`knowledge/domains/cnc-milling-fixture/rules.md`。编号前缀为三路（A 规则 / B 门禁 / C 标杆）公共契约，**严禁擅自更改**。
> 本包为 Wave 3-3 领域包 `cnc-milling-fixture`（桌面 CNC 铣削与工装夹具）的工程知识红线部分，与 `catalog/cnc-milling-fixture/` 下 8 张刀具/毛坯/工装夹具卡配套（Track A 交付物 2）。

- **适用范围**：3018 / 6040 级桌面 CNC（主轴 10000–24000 rpm，铝型材框架 + 丝杆/齿条传动）铣削 6061 铝、桦木多层板、POM、浇铸亚克力的 2.5D 零件，以及 T 型槽压板、定位销翻面工装、牺牲垫板、预埋螺母工装底板等装夹体系。
- **关联资产**：
  - 刀具/毛坯/夹具卡（同包）：`catalog/cnc-milling-fixture/*.yaml`（8 张）
  - 复用器件卡：`catalog/seeed-cots/xiao-esp32s3.yaml`、`catalog/desktop-iot/sensor-sht40-breakout.yaml`（严禁重复建卡）
  - 主仓工艺公差单一真源：`catalog/tolerances.yaml`（M3 通孔 3.4 mm 等；**尚无 CNC 段**，本包阈值为新增契约值，入库时由总控统一登记）
  - 主仓器件卡规范：`scripts/validate_catalog.py`、`catalog/seeed-cots/RESEARCH-PROTOCOL.md`
  - 确定性门禁（Track B）：`tools/fab_gates/cnc_gate.py`；参数化原语：`tools/fab_cad/cnc_primitives.py`
- **单位与坐标系**：`mm`、`cm3`、`g/cm3`、`rpm`、`mm/min`；WCS 原点默认毛坯顶面左下角，X 向右、Y 向上、Z 向上（对刀面为 Z0）。
- **证据等级（与器件卡 E0–E3 分级同一套词汇，不混用他名）**：
  - `E1_wiki_only`：厂商技术页/刀具手册、行业标准条文（DIN/ISO）、高校与行业技术文章等公开来源；未做实物核验。
  - `E2_calc`：由 E1 参数按几何/力学公式推导的阈值（公式在规则内给出，可复算）。
  - `E2_cad_verified`：可由 Track B 参数化原语在 CAD/门禁中复算的几何项（本包规则均属此类可机检项）。
  - `E3_physical_verified`：卡尺/对刀仪/试切实测。**本包不包含任何 E3 数据，严禁编造**；凡需实测的字段一律写「待卡尺 / 待试切复核」。
- **契约阈值**：15 条规则的 FAIL/WARN 数值为三路公共契约给定的硬阈值，标注为「契约阈值 · 待 E3 标定」；速查表中的转速/进给为**保守起点**，须按本机试切回写。
- **置信度标记**：`★` 公开来源直证 ｜ `◆` 工程推导（E2_calc）｜ `▲` 安全红线（门禁 FAIL 级）。
- **机器校验约定**：每条规则给出可直接写入 Python `if` 语句的硬阈值表达式；输入为 `cnc-spec.json`（`stock_and_tool` / `features` / `fixture` 三段，字段名以 Track B `cnc_gate.py` 为准，本节表达式为**语义契约**）。缺失关键输入字段一律 `FAIL` 或 `WARN`，**禁止静默 PASS**。代码兼容 Python 3.9（严禁 3.12 同引号嵌套 f-string）。

---

## 0. 硬规则速查总表（15 条）

| 规则 ID | 类别 | 硬阈值（摘要） | 证据等级 |
|---|---|---|---|
| `CNC-TOOL-01` | 最小内角 | 内角半径 `≥ D/2 + 0.1`；`< D/2` FAIL；`[0.5D, 0.55D)` 未声明清角 WARN | E1_wiki_only + E2_calc |
| `CNC-TOOL-02` | 最窄槽宽 | 槽宽 `≥ 1.05×D`；`< D` FAIL；`< 1.15×D` WARN | E2_calc |
| `CNC-TOOL-03` | 深径比/刃长 | 腔深 `≤ 刃长`（超刃长 FAIL）；深径比 `≤ 4.0`；`> 5.0` FAIL；`4.0–5.0` WARN | E1_wiki_only + E2_calc |
| `CNC-TOOL-04` | 薄壁/残厚 | 铝壁/底 `≥ 1.5`（`< 1.0` FAIL）；木/塑壁 `≥ 2.5`（`< 1.5` FAIL）、底 `≥ 2.0`（`< 1.2` FAIL） | E1_wiki_only（契约阈值） |
| `CNC-TOOL-05` | 切深/步距 | 铝 DOC `≤ min(0.35D, 1.0)`（`> 0.6D` FAIL）；木/塑 `≤ 0.6D`（`> 1.0D` FAIL）；步距 `[0.25, 0.50]`（`> 0.70` FAIL） | E1_wiki_only + E2_calc |
| `CNC-DOG-01` | 直角嵌件清角 | 矩形嵌槽必须声明 `dogbone / t_bone / mating_part_chamfer`；清角半径 `≥ D/2 + 0.05`（`< D/2` FAIL） | E1_wiki_only + E2_calc |
| `CNC-DOG-02` | 清角残壁 | 过切圆外缘到相邻特征净壁 `≥ 2.0 mm`（`< 1.2` FAIL） | E2_calc（契约阈值） |
| `CNC-DOG-03` | 倒扣/翻面 | 倒扣未声明专用刀具 FAIL；`setup_count ≥ 2` 须 `≥ 2` 颗非对称基准销 | E1_wiki_only + E2_calc |
| `CNC-DOG-04` | 孔系公差 | 螺钉通孔余量 `[0.2, 0.6]`（`< 0.1` FAIL）；销孔须声明配合制；盲孔攻丝退刀 `≥ 2.0`（`< 1.0` FAIL） | E1_wiki_only + E2_calc |
| `CNC-DOG-05` | 去毛刺/基准 | 须声明外露棱边去毛刺 + 贴合基准面平整度/防圆角干涉 | E1_wiki_only（契约阈值） |
| `CNC-FIX-01` | 压板避让 | 压板距刀路 `≥ 8.0`（`< 4.0` FAIL）；安全抬刀 `≥ 压板最高 + 5.0`（`≤ 压板最高` FAIL） | E1_wiki_only + E2_calc |
| `CNC-FIX-02` | 牺牲垫板 | 通铣必须有垫板；过切余量 `[0.3, 1.5]`（`> 3.0` FAIL；`< 0.1` WARN） | E1_wiki_only（契约阈值） |
| `CNC-FIX-03` | 防飞件 | 装夹方式白名单；tabs 须 `≥ 2` 处、宽 `≥ 3.0`、厚 `≥ 1.0` | E1_wiki_only（契约阈值） |
| `CNC-FIX-04` | 夹持余量 | 单边余量 `≥ 5.0`（螺栓直锁 `≥ 2.0`）；压紧点 `≥ 2`（件长 `≥ 120` 须 `≥ 4`） | E1_wiki_only + E2_calc |
| `CNC-FIX-05` | 原点/重复定位 | 须声明 WCS 原点 + Z 对刀；可复用工装底板须 `≥ 2` 颗定位销 | E1_wiki_only（契约阈值） |

---

## 1. 刀具可达性与切削参数红线（`CNC-TOOL-01` ~ `CNC-TOOL-05`）

### `CNC-TOOL-01`｜最小内角半径：圆柱刀具切不出比自身半径更小的内角

- **规则 ID**：`CNC-TOOL-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  D = stock_and_tool["tool_diameter_mm"]
  r = stock_and_tool["min_internal_corner_radius_mm"]   # 缺失即 FAIL，禁止静默 PASS
  relief_declared = features.get("corner_relief_type", "none") != "none"
  if r < D / 2.0:
      raise GateFail("CNC-TOOL-01: 内角半径 %.3f < 刀具半径 %.3f，物理无法切出" % (r, D / 2.0))
  if r < D / 2.0 + 0.1:
      raise GateFail("CNC-TOOL-01: 内角半径低于红线 D/2+0.1，满包角振刀/让刀")
  if r < 0.55 * D and not relief_declared:
      warn("CNC-TOOL-01: 内角半径落在 [0.5D,0.55D) 且未声明清角，转角包角骤增易振刀")
  ```
- **物理机理**：立铣刀是圆柱体，铣出的内角半径下限就是刀具半径<sup>★</sup>。图纸上画 R0 或 R0.5 的方腔，换任何刀都切不出来——这不是机床精度问题，是几何事实<sup>★</sup>。当内角半径恰好等于刀具半径时，刀具转到角落瞬间切削包角从侧铣的 ~90° 骤增到 ~180°（满包角），切削力尖峰导致让刀、振纹甚至断刀<sup>★</sup>。Autodesk 的 DFM 指南因此要求零件圆角半径**大于**刀具半径，让包角变化平缓<sup>★</sup>；行业经验还建议内圆角半径不小于腔壁高度的 1/3，以便用更刚性的短刃刀分层加工<sup>★</sup>。红线 `D/2 + 0.1` 就是给包角突变留的缓冲<sup>◆</sup>。
- **典型创客踩坑反例**：给 XIAO 模块画了 21×17.5 mm 的「直角」嵌槽，用 Ø3.175 刀铣完四角全是 R1.59 圆角，模块四角顶住装不进去，拿锉刀手工修角修到报废；CAM 里选了 Ø6 刀却画了 R2 内角，软件 silently 留下残料，装配时才发现；内角画成 R1.6 = 刀半径，转角处一圈振纹，铝件表面像搓衣板。
- **证据等级**：E1_wiki_only（Baosheng：最小内角半径 = 刀具半径；Autodesk University：零件圆角须大于刀具半径、R ≥ 壁高/3）+ E2_calc（包角突变与 `D/2+0.1` 缓冲推导）。契约阈值 · 待 E3 标定。

### `CNC-TOOL-02`｜最窄槽宽：槽宽必须大于刀具直径并留精加工余量

- **规则 ID**：`CNC-TOOL-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  D = stock_and_tool["tool_diameter_mm"]
  w = stock_and_tool["min_slot_width_mm"]
  if w < D:
      raise GateFail("CNC-TOOL-02: 槽宽 %.3f < 刀径 %.3f，刀具进不去" % (w, D))
  if w < 1.05 * D:
      raise GateFail("CNC-TOOL-02: 槽宽低于 1.05D 红线，全槽宽满包角切削")
  if w < 1.15 * D:
      warn("CNC-TOOL-02: 槽宽 < 1.15D，建议留精加工余量或换小一号刀")
  ```
- **物理机理**：槽宽等于刀径时是「满槽铣」（slotting）：刀具两侧同时切削、包角 180°、排屑空间被槽壁封死，切削力和热量都达到峰值<sup>◆</sup>。桌面机刚性有限，满槽铣铝极易粘刀断刀。槽宽 ≥ 1.05D 让刀具至少能单侧贴壁走「摆线/螺旋」刀路，把包角压下来<sup>◆</sup>；≥ 1.15D 则给半精加工/精加工留出走刀余量，侧壁粗糙度和尺寸才可控<sup>◆</sup>。槽宽小于刀径则刀具物理上无法进入，CAM 会直接忽略该特征或报警<sup>◆</sup>。
- **典型创客踩坑反例**：画了 3.0 mm 宽的散热槽却用 Ø3.175 刀，CAM 算不出刀路，零件铣完槽根本没出现；槽宽画成 3.2 mm（=1.008D），满槽一刀下 0.5 mm 铝，第二圈就粘铝积屑瘤断刀；为「省刀」用 Ø6 刀铣 6.5 mm 槽，侧壁全是振纹，滑块塞进去卡死。
- **证据等级**：E2_calc（满槽包角与排屑几何推导；契约阈值 1.05D/1.15D）+ E1_wiki_only（Rennie 单刃手册：满槽/型腔须按切深降进给；Autodesk：转角包角尖峰致振刀）。契约阈值 · 待 E3 标定。

### `CNC-TOOL-03`｜型腔深度：不得超有效刃长，深径比限 4（5 即断刀红线）

- **规则 ID**：`CNC-TOOL-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  D = stock_and_tool["tool_diameter_mm"]
  fl = stock_and_tool["tool_flute_length_mm"]     # 有效刃长，非总长
  depth = stock_and_tool["max_pocket_depth_mm"]
  if depth > fl:
      raise GateFail("CNC-TOOL-03: 腔深 %.2f 超刃长 %.2f，光柄撞腔壁" % (depth, fl))
  ratio = depth / D
  if ratio > 5.0:
      raise GateFail("CNC-TOOL-03: 深径比 %.2f > 5.0，断刀/让刀红线" % ratio)
  if ratio > 4.0:
      warn("CNC-TOOL-03: 深径比 %.2f 落在 4.0–5.0，须降切深降步距并实测让刀" % ratio)
  ```
- **物理机理**：立铣刀只有刃部能切削，刃长以上是无切削能力的光柄/缩颈。腔深超过刃长，光柄直接 rubbing 腔壁：铝件粘柄、木件烧焦、刀具瞬间折断<sup>◆</sup>。悬伸的刀具是一根悬臂梁，挠度与悬伸长度的三次方成正比、与直径的四次方成反比<sup>◆</sup>：深径比 4 时 Ø2 刀的让刀量已比深径比 2 时大一个数量级，侧壁出现「上宽下窄」的锥度；超过 5 桌面机的主轴跳动 + 切削力足以直接掰断小径刀<sup>◆</sup>。Autodesk 建议腔壁高度不超过刀具刃长、并用大圆角换大直径刀来压低深径比<sup>★</sup>。
- **典型创客踩坑反例**：用刃长 12 mm 的 Ø3.175 刀铣 14 mm 深腔，最后 2 mm 光柄磨腔壁，铝屑焊在柄上把刀「焊」在工件里；Ø2 刀铣 12 mm 深窄槽（深径比 6），刀在底部让刀 0.3 mm，槽口合格槽底超差，最后一刀断在槽里取不出来；只看刀具总长 50 mm 就以为能铣 40 mm 深，忽略刃长只有 8 mm。
- **证据等级**：E1_wiki_only（Autodesk University：壁高 ≤ 刃长、大圆角换大刀；ONMY 刀具尺寸指南：刃长匹配切深、悬伸加剧振动）+ E2_calc（悬臂梁挠度 ∝ L³/D⁴ 推导；契约阈值 4.0/5.0）。契约阈值 · 待 E3 标定。

### `CNC-TOOL-04`｜薄壁与底板残厚：铝 1.5 / 木塑 2.5 是桌面机的振颤下限

- **规则 ID**：`CNC-TOOL-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  mat = stock_and_tool["material"]
  wall = stock_and_tool["min_wall_thickness_mm"]
  floor = stock_and_tool["min_floor_thickness_mm"]
  if mat == "aluminum_6061":
      wall_min, wall_fail, floor_min, floor_fail = 1.5, 1.0, 1.5, 1.0
  elif mat in ("hardwood", "pom", "acrylic"):
      wall_min, wall_fail, floor_min, floor_fail = 2.5, 1.5, 2.0, 1.2
  else:
      raise GateFail("CNC-TOOL-04: 未登记材料 %s，禁止套用薄壁阈值" % mat)
  if wall < wall_fail:
      raise GateFail("CNC-TOOL-04: 侧壁 %.2f 低于 %.2f 硬下限" % (wall, wall_fail))
  if wall < wall_min:
      warn("CNC-TOOL-04: 侧壁 %.2f 低于推荐 %.2f，须降切深并留精加工余量" % (wall, wall_min))
  if floor < floor_fail:
      raise GateFail("CNC-TOOL-04: 底板残厚 %.2f 低于 %.2f 硬下限" % (floor, floor_fail))
  if floor < floor_min:
      warn("CNC-TOOL-04: 底板残厚 %.2f 低于推荐 %.2f，腔底易振颤/铣穿" % (floor, floor_min))
  ```
- **物理机理**：薄壁在切削力下像音叉一样振颤：壁厚减半，抗弯刚度按厚度三次方掉到 1/8<sup>◆</sup>。6061 铝屈服 276 MPa、弹性模量 68.9 GPa<sup>★</sup>，1.5 mm 壁在桌面机切削力下尚可保持弹性；低于 1.0 mm 时让刀 + 振纹 + 加工硬化叠加，壁顶被「推」出喇叭口，尺寸彻底失控<sup>◆</sup>。桦木多层板横纹强度只有顺纹的 ~2/3、亚克力脆且夹持应力易裂、POM 软而回弹，故木/塑侧壁红线抬到 2.5 mm、底板 2.0 mm<sup>◆</sup>。底板残厚不足时腔底成为薄膜，最后一刀直接铣穿或振出波纹底<sup>◆</sup>。
- **典型创客踩坑反例**：铝外壳侧壁画 0.8 mm 追求「轻量化」，铣到一半壁顶振出 0.2 mm 喇叭口，阳极氧化后全是振纹；亚克力视窗框壁 1.2 mm，最后一刀崩角整块报废；腔底残厚 0.8 mm 想「省料」，底面振成搓衣板，传感器贴不平；POM 滑块壁 1.5 mm，装夹一松开就回弹变形 0.1 mm。
- **证据等级**：E1_wiki_only（Clinton/GNEE 6061-T6 数据表：屈服 276 MPa、E 68.9 GPa；主仓 `catalog/tolerances.yaml` FDM 最小壁 1.6 可作跨工艺参照）+ E2_calc（刚度 ∝ t³ 推导）。契约阈值 1.5/1.0/2.5/1.5/2.0/1.2 · 待 E3 标定。

### `CNC-TOOL-05`｜单次切深与步距：桌面机保守速查表（6061 / 桦木 / POM / 亚克力）

- **规则 ID**：`CNC-TOOL-05`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  D = stock_and_tool["tool_diameter_mm"]
  mat = stock_and_tool["material"]
  doc = stock_and_tool["stepdown_doc_mm"]
  so = stock_and_tool["stepover_ratio"]        # 径向步距 / 刀径
  if mat == "aluminum_6061":
      doc_cap = min(0.35 * D, 1.0)
      doc_fail = 0.6 * D
  elif mat in ("hardwood", "pom", "acrylic"):
      doc_cap = 0.6 * D
      doc_fail = 1.0 * D
  else:
      raise GateFail("CNC-TOOL-05: 未登记材料 %s" % mat)
  if doc > doc_fail:
      raise GateFail("CNC-TOOL-05: 单次切深 %.2f 超硬红线 %.2f" % (doc, doc_fail))
  if doc > doc_cap:
      warn("CNC-TOOL-05: 单次切深 %.2f 超推荐上限 %.2f，桌面机须降档" % (doc, doc_cap))
  if so > 0.70:
      raise GateFail("CNC-TOOL-05: 径向步距 %.2f > 0.70，残脊过高/满包角" % so)
  if not (0.25 <= so <= 0.50):
      warn("CNC-TOOL-05: 步距 %.2f 不在 [0.25,0.50]，过低 rubbing 过高振刀" % so)
  ```
- **桌面 CNC 保守切削速查表（3018 / 6040 级，主轴 10000–24000 rpm；契约阈值 · 保守起点，须本机试切回写）**：

  | 材料 | 推荐刀具 | 机型档 | 转速 n (rpm) | 进给 F (mm/min) | 每齿进给 fz (mm/齿) | 单次切深 DOC (mm) | 径向步距 | 冷却/排屑 |
  |---|---|---|---|---|---|---|---|---|
  | 6061 铝 | Ø3.175 单刃 DLC（卡 1） | 3018 原装 775 主轴 | 8000–10000 | 60–150 | 0.008–0.015 | 0.1–0.2 | 0.25–0.35 | 气吹 + 微量润滑（WD-40/酒精雾），螺旋/斜坡下刀 |
  | 6061 铝 | Ø3.175 单刃 DLC（卡 1） | 6040 / 加固 3018 | 12000–18000 | 300–600 | 0.02–0.04 | 0.2–0.5（上限 min(0.35D,1.0)=1.0） | 0.30–0.40 | 气吹/ mist 必开，禁干磨铝 |
  | 桦木多层板 18 | Ø6 双刃平底（卡 2） | 3018 | 10000–16000 | 600–1000 | 0.03–0.06 | 1.0–1.5 | 0.35–0.45 | 吸尘必开，顺铣 |
  | 桦木多层板 18 | Ø6 双刃平底（卡 2） | 6040 | 12000–18000 | 1000–1800 | 0.04–0.08 | 2.0–3.0（上限 0.6D=3.6） | 0.35–0.45 | 吸尘，分层顺铣 |
  | POM | Ø3.175 单刃/双刃锋利刃 | 桌面通用 | 10000–16000 | 400–800 | 0.03–0.06 | 0.8–1.5（上限 0.6D≈1.9） | 0.30–0.40 | 气吹排屑，刃口锋利防熔 |
  | 浇铸亚克力 | Ø3.175 单刃抛光（卡 1 兼用） | 桌面通用 | 12000–16000 | 500–900 | 0.04–0.07 | 0.5–1.0（上限 0.6D≈1.9） | 0.25–0.35 | **禁液体冷却**（热震裂），气吹；熔边→降转速或提进给 |

  进给公式（Easel/ACRYLITE 同一套）：`F = n × z × fz`（z = 刃数）<sup>★</sup>。工业雕刻机手册的 fz（Rennie 铝 0.10、ACRYLITE 0.10–0.38 mm/齿）建立在铸铁/厚铝机架刚性上<sup>★</sup>；桌面机刚性低一个数量级，fz 取工业值的 1/3–1/10 并以「听声 + 看屑」试切收敛<sup>◆</sup>。3018 原装机的实测保守值（0.1 mm/层、60–120 mm/min 铣铝）来自公开试切记录<sup>★</sup>，加固后可上探到 800–1000 mm/min @ 10000–12000 rpm<sup>★</sup>。
- **物理机理**：切削热大部分应由切屑带走<sup>★</sup>。fz 过低（「磨」而不是「切」）时热量灌入刀具与工件：铝粘刀积屑瘤、亚克力/POM 熔边焊刀<sup>★</sup>；fz 过高则切削力超过桌面机刚性，让刀振颤断刀<sup>◆</sup>。单次切深决定轴向切削力与排屑通道占用：Rennie 手册给出工业机 1×D 全进给、2×D 降 25%、3×D 降 50% 的切深-进给耦合<sup>★</sup>，桌面机把铝的 DOC 上限压到 min(0.35D, 1.0) 正是同一耦合的保守化<sup>◆</sup>。径向步距 > 0.70 时残脊高度骤增且接近满包角<sup>◆</sup>；< 0.25 时刃口在已加工表面 rubbing 生热<sup>◆</sup>。亚克力熔化的正确处置是**降转速或提进给**（增大 fz 让热带走），而不是放慢进给「轻切」——后者恰恰加剧熔化<sup>★</sup>。
- **典型创客踩坑反例**：3018 铣 6061 贪快一刀下 1.5 mm 且用四刃刀，瞬间粘铝积屑瘤断刀（对应 `CNC-PIT-003`）；亚克力用四刃刀 24000 rpm「精切」，切缝熔成一圈透明圆唇并把刀焊住；怕断刀把进给降到 50 mm/min 磨铝，表面加工硬化、刀尖烧蓝；步距设 0.8 想「快点铣完平面」，残脊 0.4 mm 高，钳工锉到崩溃。
- **证据等级**：E1_wiki_only（Rennie 单刃 DLC 手册：18000 rpm 起点、铝 1850 mm/min、DOC 1×D/2×D/3×D 降速、必须 ramp/helix、铝用气吹/mist；Easel 3018 机型页：F=n×z×fz、铝 12000–14000 rpm / 硬木 16000 / 塑料 18000；glue-it 与 Maker Forums 3018 铣铝实测：0.1 mm/层、60–120 mm/min、沙袋阻尼；hplmachining：加固 3018 铝 800–1000 mm/min @ 10000–12000；MCG 机加工手册：POM-H 270–450 ft/min、0.002–0.005 in/齿、顺铣；ACRYLITE 官方工艺卡：0.004–0.015 in/齿、IPM=IPT×z×RPM；Mekanika PMMA：Ø6 双刃 14000 rpm / 2000 mm/min / DOC 1 mm、熔边降转速提进给、单刃 + 气吹；Zorapid：PMMA ≤1 mm/层、禁液冷热震）+ E2_calc（桌面保守化换算与 DOC/步距契约阈值）。**速查表全部为保守起点，待本机 E3 试切标定，严禁标注 E3。**

---

## 2. 清角、2.5D 特征与配合公差红线（`CNC-DOG-01` ~ `CNC-DOG-05`）

### `CNC-DOG-01`｜直角嵌件清角：Dogbone / T-bone / 配件倒角三选一，过切圆几何公式

- **规则 ID**：`CNC-DOG-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if features["has_rectangular_mating_pocket"]:
      rt = features.get("corner_relief_type", "none")
      if rt not in ("dogbone", "t_bone", "mating_part_chamfer"):
          raise GateFail("CNC-DOG-01: 矩形嵌槽未声明清角方式（none 即 FAIL）")
      D = stock_and_tool["tool_diameter_mm"]
      rr = features["relief_radius_mm"]
      if rr < D / 2.0:
          raise GateFail("CNC-DOG-01: 清角半径 %.3f < 刀半径，清角刀进不去" % rr)
      if rr < D / 2.0 + 0.05:
          warn("CNC-DOG-01: 清角半径低于 D/2+0.05 红线，角落残留圆角顶住配件")
  ```
- **Dogbone vs T-bone 过切圆心几何公式（E2_calc，可复算）**：
  设直角角点 `C0 = (cx, cy)`，型腔内部位于角点的 `+x/+y` 象限（材料在其余象限）；`t = D/2` 为刀具半径，`e = extra_clearance_mm`（默认 0.1，契约下限 0.05），清角圆半径 `r = t + e`。`corner_dir = (dx, dy)` 为**指向材料内部**的对角单位方向（本局部坐标系即 `(−1, −1)`）。
  - **Dogbone（45° 对角退刀）**：圆心沿角平分线退入材料，对角距离 = `t`：
    `C_dog = C0 + (dx·t/√2, dy·t/√2)`，即每轴偏移 `t/√2 ≈ 0.7071·t`。
    角点到圆心距离 = `t < r`，故角点被清角圆**严格包含**（裕量 `e`），方形配件角可完全落座<sup>◆</sup>。
    沿角平分线过切深度（角点之外）= `t + r = 2t + e`；垂直于每条壁面的最大侵蚀 = `t/√2 + r ≈ 1.707·t + e`。
    例：D=3.175、e=0.1 → r=1.6875，圆心每轴退 1.1225 mm，对角过切 3.275 mm，单壁最大侵蚀 2.810 mm。
  - **T-bone（单轴退刀，沿一条壁延伸开槽）**：圆心落在该壁延长线上、退入材料 `t`：
    `C_t = C0 + (−t, 0)`（选择延伸 X 向壁时），半径同 `r = t + e`。
    圆在 `x = +e` 处越过角点进入型腔，保证该壁被完全切通到角点之外；槽半宽 = `r`，沿槽轴过切 = `t + r`，垂直侵蚀仅 `r`（另一条壁**全程保持完整直线**）<sup>◆</sup>。
  - **配件倒角（mating_part_chamfer）**：不在型腔过切，改在方形配件四角倒 45° 角，倒角边长 `c ≥ t + e`（保守取 `≥ D/2 + 0.1`）以避开型腔残留圆角<sup>◆</sup>。
  - **选型对比**：

    | 维度 | Dogbone | T-bone | 配件倒角 |
    |---|---|---|---|
    | 过切位置 | 角平分线对称过切，两壁均被侵蚀 | 只沿一条壁开槽，另一壁完整 | 型腔零过切 |
    | 最大侵蚀（沿退刀向） | `2t + e` | `t + r`（槽轴）/ `r`（垂直） | 0（改配件） |
    | 去除材料量 | ≈ 3/4 圆 | ≈ 1/2 圆 | 0 |
    | 外观 | 角部可见圆孔，对称 | 一条壁可见缺口，另一壁干净 | 型腔外观完整 |
    | 适用 | 两壁都可牺牲、要求对称让位 | 一侧为外观面/密封面/承力壁 | 配件可改、型腔壁不可过切 |
    | 残壁校核 | `CNC-DOG-02` 按对角 `W − (t+r)` | 按槽轴 `W − (t+r)` 与垂直 `W − r` 分别校 | 免校（型腔不变） |

    行业实践：清角圆直径应 ≥ 主刀具直径（4 mm 刀配 4.1 mm 清角孔即可完全让位）<sup>★</sup>；角点必须落在 45° 角平分线上才能保证方形配件落座<sup>★</sup>；外观面优先 T-bone<sup>★</sup>；PCB 外形锣槽同样用 dog-bone 让 USB/排线座落座<sup>★</sup>。
- **物理机理**：圆柱刀铣出的内角永远带 R=t 圆角，方形配件的直角会被圆角顶住而无法落座——清角不是「美观选项」而是**装配功能性过切**<sup>★</sup>。Dogbone 把圆孔圆心退到角平分线上距角点 t 处，圆恰好穿过角点（加 e 后严格包含），方形角获得让位空间<sup>◆</sup>；T-bone 把圆退到一条壁的延长线上，用半个圆的代价保住另一条壁的完整直线，适合该壁是外观面或密封面的场合<sup>★</sup>。过切必然侵蚀角部材料，故必须接 `CNC-DOG-02` 残壁校核<sup>◆</sup>。
- **典型创客踩坑反例**：XIAO/SHT40 直角嵌槽不加清角，模块四角顶住 R1.59 圆角死活塞不进（对应 `CNC-PIT-001`）；清角孔画成 R1.5 < 刀半径 1.5875，清角刀根本进不去，CAM 留残料；Dogbone 圆心画在角点上（未退 t），圆只切掉角点一侧，配件另一侧仍顶住；外观面板用了 Dogbone，四个角各露一个圆孔被客户退货。
- **证据等级**：E1_wiki_only（Baosheng：T-bone/dogbone 功能让位对比表；Rejin：清角孔 ≥ 刀径、角点在 45° 平分线、T-bone 保外观壁；Samshion：dogbone 沿平分线、T-bone 沿单壁、配件倒角替代；JLCPCB：PCB 锣槽 dog-bone）+ E2_calc（圆心/半径/侵蚀量公式）。契约阈值 `D/2+0.05` · 待 E3 标定。

### `CNC-DOG-02`｜清角残留壁厚：过切圆外缘到相邻特征净壁 ≥ 2.0 mm

- **规则 ID**：`CNC-DOG-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  rw = features["relief_remaining_wall_mm"]   # 过切圆外缘到相邻特征/外轮廓最小净距
  if rw < 1.2:
      raise GateFail("CNC-DOG-02: 清角残壁 %.2f < 1.2，铣穿/崩角红线" % rw)
  if rw < 2.0:
      warn("CNC-DOG-02: 清角残壁 %.2f < 2.0，须复核过切侵蚀量" % rw)
  # 残壁由 DOG-01 几何复算：dogbone 沿平分线 W_diag - (t + r)；
  # t_bone 取 min(W_axis - (t + r), W_perp - r)
  ```
- **物理机理**：清角是「故意铣穿型腔壁一角」的过切，圆外缘之外的材料就是剩下的壁。净壁 < 1.2 mm 时，铝壁在切削力下让刀 + 振颤直接铣穿，木/亚克力则崩角开裂<sup>◆</sup>；2.0 mm 是桌面机夹持与切削扰动下的安全余量<sup>◆</sup>。残壁必须按**过切圆外缘**而非型腔名义壁计算——Dogbone 沿平分线吃掉 `t + r ≈ 2t`，比名义壁深得多，只看名义壁厚会漏判<sup>◆</sup>。
- **典型创客踩坑反例**：嵌槽离外轮廓只有 4 mm，Dogbone 对角吃掉 3.28 mm，残壁 0.72 mm，最后一刀外壁崩飞一个角；两个嵌槽相邻，清角圆互相打通，隔板消失；T-bone 槽方向选错，槽垂直方向只剩 1 mm 壁，夹紧时裂开。
- **证据等级**：E2_calc（过切侵蚀量 → 残壁几何推导；契约阈值 2.0/1.2）+ E1_wiki_only（Rejin：过大清角孔削弱薄壁 enclosure 结构）。契约阈值 · 待 E3 标定。

### `CNC-DOG-03`｜3 轴禁倒扣与双面翻面：非对称双销防装反 180°

- **规则 ID**：`CNC-DOG-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if features["has_undercut"] and not features["undercut_tooling_declared"]:
      raise GateFail("CNC-DOG-03: 倒扣特征未声明 T 型槽刀/燕尾刀等专用刀具")
  if features["setup_count"] >= 2:
      if features["flip_datum_pins_count"] < 2:
          raise GateFail("CNC-DOG-03: 翻面基准销 < 2，重复定位失效")
      if not features["flip_datum_asymmetric"]:
          raise GateFail("CNC-DOG-03: 基准销对称布置，翻面可装反 180°")
  ```
- **物理机理**：3 轴立铣刀只能沿 Z 向进刀，任何「底大口小」的倒扣（T 型槽、燕尾、内螺纹退刀槽）都切不出来，必须换 T 型槽刀/燕尾刀侧向进刀或改设计<sup>★</sup>。双面加工翻面后，工件与机床坐标系的联系全靠基准销：1 颗销只定原点不定方向，工件可绕销任意转；2 颗**对称**销虽定方向，但翻面后工件调转 180° 仍与两销重合——正背面孔位整体镜像错位<sup>◆</sup>。第 3 颗销打破对称（或 2 销非对称布置），使 180° 翻转后销孔无法重合，物理上杜绝装反<sup>◆</sup>。
- **典型创客踩坑反例**：铝底盘正面开腔后翻面铣背面沉孔，工装上两颗销关于中心对称，学员把工件调头 180° 装上，背面 4 个沉孔与正面腔体完全错位，整批报废（对应 `CNC-PIT-006`）；设计了内 T 型槽却只报 3 轴立铣刀，CAM 空走一遍槽根本没铣出来；翻面只用一颗销 + 压板「目测对齐」，背面孔位偏 0.5 mm。
- **证据等级**：E1_wiki_only（Rejin：倒扣须 T 型槽/键槽刀并留刀具净空；Baosheng：3 轴内角/倒扣几何限制）+ E2_calc（180° 旋转重合判定：销孔集合在绕中心旋转 180° 后不得与自身重合）。契约阈值 · 待 E3 标定。

### `CNC-DOG-04`｜孔系公差：通孔余量、销孔配合制、盲孔攻丝退刀

- **规则 ID**：`CNC-DOG-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  delta = features["clearance_hole_delta_mm"]   # 通孔直径 - 螺钉公称直径
  if delta < 0.1:
      raise GateFail("CNC-DOG-04: 通孔余量 %.2f < 0.1，干涉装不进" % delta)
  if not (0.2 <= delta <= 0.6):
      warn("CNC-DOG-04: 通孔余量 %.2f 不在 [0.2,0.6]，过紧难装/过松失定位" % delta)
  # 销孔存在性由销数推导（契约字段表无 has_dowel_pin_holes）：翻面销或工装销 >=1 即含销孔
  has_dowel = (features.get("flip_datum_pins_count", 0) >= 1
               or fixture.get("fixture_dowel_pins", 0) >= 1)
  if has_dowel and not features["dowel_pin_fit_declared"]:
      raise GateFail("CNC-DOG-04: 定位销孔未声明配合制（H7/m6 等）")
  if features["has_tapped_holes"]:
      rel = features["blind_tap_relief_mm"]
      if rel < 1.0:
          raise GateFail("CNC-DOG-04: 盲孔攻丝退刀 %.2f < 1.0，断丝锥红线" % rel)
      if rel < 2.0:
          warn("CNC-DOG-04: 盲孔攻丝退刀 %.2f < 2.0，须留足不完整牙空间" % rel)
  ```
- **物理机理**：铣削通孔的位置度与孔径都有 ±0.1 mm 级误差，螺钉通孔必须留 0.2–0.6 mm 余量吸收累积误差（主仓公差表 M3 通孔 3.4 → 余量 0.4 mm 正落区间）<sup>★</sup>；余量 < 0.1 时多孔件必然干涉<sup>◆</sup>。定位销是**配合件**而非紧固件：Ø6 m6 销（+0.004/+0.012）配 H7 孔（+0.012/0）得过渡配合，靠微过盈定心<sup>★</sup>；不声明配合制就等于把销孔当普通通孔铣，定位功能失效<sup>◆</sup>。盲孔攻丝时丝锥前端有 2–3 牙不完整切削锥，孔底必须留 ≥ 2 mm 退刀空间容纳不完整牙与切屑，否则丝锥顶底折断<sup>◆</sup>（M3×0.5 取 2.5 mm ≈ 5 个螺距，保守）。
- **典型创客踩坑反例**：M3 通孔画 3.0 mm「零间隙」，四孔叠装第三颗就拧不进；销孔按 6.0 mm 通孔铣，销一插就晃，翻面重复定位 0.2 mm 误差；盲孔深 8 mm 攻 M3 通到底，丝锥顶底「咔」一声断在孔里，电火花取出费用超过零件本身。
- **证据等级**：E1_wiki_only（Ganter DIN 6325：m6 按 DIN ISO 286-2、配 H7 得过渡配合；Huasheng/Güvenal ISO 286-2 表：Ø6 H7 +12/0、IT6=8 µm、m 基本偏差 +4 µm → m6 +12/+4；主仓 `catalog/tolerances.yaml` M3 通孔 3.4）+ E2_calc（余量区间与退刀空间推导）。契约阈值 · 待 E3 标定。

### `CNC-DOG-05`｜去毛刺倒角与基准面清角：必须显式声明两道后处理

- **规则 ID**：`CNC-DOG-05`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if not features["edge_deburr_declared"]:
      raise GateFail("CNC-DOG-05: 未声明外露棱边倒角/去毛刺工序")
  if not features["datum_edge_flatness_declared"]:
      raise GateFail("CNC-DOG-05: 未声明贴合基准面平整度/防圆角干涉")
  ```
- **物理机理**：铣削出口边必然留毛刺（铝为卷曲飞边、亚克力为崩边、木为纤维毛边），不 declaration 去毛刺工序则装配面贴不平、划伤线缆与手指<sup>◆</sup>。贴合基准面（工件贴工装/贴桌面的面）若带铣削圆角或毛刺，工件被「垫高」0.1–0.3 mm 且倾斜，整个 WCS 的 Z0 随之失真，后续所有深度尺寸连锁超差<sup>◆</sup>。故基准面必须声明平整度要求与防圆角干涉（基准面边缘倒角让位或清角）<sup>◆</sup>。
- **典型创客踩坑反例**：铝底盘铣完直接装传感器，底面毛刺把底盘垫高 0.2 mm，腔深 6.5 实际只有 6.3，模块压不进去；亚克力面板出口崩边不处理，装配时裂纹扩展整块裂开；基准面边缘残留 R0.5 圆角顶住工装直角，工件翘起 0.3 mm，背面沉孔深度全错。
- **证据等级**：E1_wiki_only（Zorapid：出口崩边须垫板支撑 + 后处理；ACRYLITE 工艺卡：铣边须后续倒角/抛光）+ E2_calc（基准垫高 → Z0 失真连锁推导）。契约阈值（声明项）· 待 E3 标定。

---

## 3. 工装夹具、压板避让与原点红线（`CNC-FIX-01` ~ `CNC-FIX-05`）

### `CNC-FIX-01`｜压板避让与安全抬刀：G0 横移必须越过最高夹具

- **规则 ID**：`CNC-FIX-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  clr = fixture["clamp_xy_clearance_mm"]     # 压板/螺柱到最近刀路水平净空
  if clr < 4.0:
      raise GateFail("CNC-FIX-01: 压板净空 %.2f < 4.0，撞压板飞刀红线" % clr)
  if clr < 8.0:
      warn("CNC-FIX-01: 压板净空 %.2f < 8.0，须复核刀路包络与刀具半径补偿" % clr)
  h = fixture["max_clamp_height_mm"]         # 含螺柱/蝶形螺母最高点
  sz = fixture["safe_z_mm"]
  if sz <= h:
      raise GateFail("CNC-FIX-01: 安全抬刀 %.2f <= 夹具最高 %.2f，G0 跨移撞夹具" % (sz, h))
  if sz < h + 5.0:
      warn("CNC-FIX-01: 安全抬刀低于夹具最高+5.0，留足对刀/热伸长余量" )
  ```
- **物理机理**：G0 快速横移不走切削进给，操作者常忘记压板螺柱比工件高出一截：刀尖在工件上方 5 mm 横移，却撞上 18 mm 高的压板螺母，硬质合金刀瞬间折断、碎片飞溅<sup>◆</sup>（对应 `CNC-PIT-002`）。安全抬刀必须高于**整套夹具的最高点**（压板 + 阶梯垫块 + 螺柱外露 + 蝶形螺母）再加 5 mm 余量<sup>◆</sup>。水平方向同理：刀路包络含刀具半径与补偿，压板距刀路 < 4 mm 时侧刃或刀柄直接刮压板<sup>◆</sup>；8 mm 是含 CAM 余量与操作误差的保守净空<sup>◆</sup>。M6 压板套件螺柱有 40/60/80 mm 三档，外露高度随装夹变化，**每次装夹后必须实测最高点**而非套用标称<sup>★</sup>。
- **典型创客踩坑反例**：safe_z 设 15 mm 而压板螺母顶到 18 mm，G0 一刀劈断 Ø3.175 刀（`CNC-PIT-002`）；压板压在刀路边缘 3 mm，侧铣最后一圈刮飞压板，工件随之飞出；换了 80 mm 长螺柱没更新 max_clamp_height，报告里 safe_z 合格实际撞刀。
- **证据等级**：E1_wiki_only（STEPCRAFT M6 压板套件：螺柱 40/60/80 mm、阶梯垫块适应 0–80 mm 料厚；Lunyee/Genmitsu 3018 压板：高度包络 56–70 mm）+ E2_calc（G0 包络与净空推导）。契约阈值 8.0/4.0/+5.0 · 待 E3 标定。

### `CNC-FIX-02`｜通铣牺牲垫板：过切 0.3–1.5 mm，切穿不切台面

- **规则 ID**：`CNC-FIX-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if fixture["has_through_cuts"]:
      if not fixture["spoilboard_present"]:
          raise GateFail("CNC-FIX-02: 通铣未放牺牲垫板，切坏铝台面/T 槽")
      ot = fixture["through_cut_overtravel_mm"]
      if ot > 3.0:
          raise GateFail("CNC-FIX-02: 过切 %.2f > 3.0，切穿垫板伤台面红线" % ot)
      if ot < 0.1:
          warn("CNC-FIX-02: 过切 %.2f < 0.1，板厚公差可能切不透" % ot)
      elif not (0.3 <= ot <= 1.5):
          warn("CNC-FIX-02: 过切 %.2f 不在 [0.3,1.5]，复核板厚实测" % ot)
  ```
- **物理机理**：通轮廓/通孔最后一刀必须「切穿」工件，Z 向必然进入下方支撑面。没有牺牲垫板就直接铣原装铝型材 T 型槽台面，台面报废且刀具撞铝断刀<sup>◆</sup>（对应 `CNC-PIT-004`）。过切量须覆盖工件板厚公差（18 mm 桦木砂光板 +0.7/−0.9 mm<sup>★</sup>）与 Z0 对刀误差：0.3–1.5 mm 既能保证切透又不致切穿 18 mm 垫板伤及台面<sup>◆</sup>；> 3 mm 时垫板剩余厚度不足以保护台面，且刀具悬伸进入垫板过深排屑恶化<sup>◆</sup>。
- **典型创客踩坑反例**：切穿 10 mm 铝底盘外轮廓没放垫板，原装 T 槽台面被铣出一圈深沟（`CNC-PIT-004`）；过切设 0.05 mm，板厚实测偏 +0.4 mm，最后一刀没切透，零件掰下来带毛边；过切设 5 mm「保险」，18 mm 垫板被切穿，刀尖啃到铝台面。
- **证据等级**：E1_wiki_only（Wolstenholme 18 mm 砂光板公差 +0.7/−0.9；Zorapid：通孔出口须垫板支撑防崩边）+ E2_calc（板厚公差 + 对刀误差 → 过切区间推导）。契约阈值 · 待 E3 标定。

### `CNC-FIX-03`｜小件防飞件：装夹方式白名单 + Tabs 三参数

- **规则 ID**：`CNC-FIX-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  WHITELIST = ("tabs", "tape_and_ca", "fixture_bolts", "vise", "vacuum")
  method = fixture.get("workholding_method", "none")
  if method not in WHITELIST:
      raise GateFail("CNC-FIX-03: 装夹方式 %s 不在白名单（none 即 FAIL）" % method)
  if method == "tabs":
      if fixture["tab_count"] < 2:
          raise GateFail("CNC-FIX-03: 连接筋 < 2，单筋旋转飞出")
      if fixture["tab_width_mm"] < 3.0:
          raise GateFail("CNC-FIX-03: 连接筋宽 < 3.0，最后一刀断筋飞件")
      if fixture["tab_thickness_mm"] < 1.0:
          raise GateFail("CNC-FIX-03: 连接筋厚 < 1.0，最后一刀断筋飞件")
  ```
- **物理机理**：外轮廓切到最后一圈时，零件与毛坯的连接只剩几个点；若无连接筋/螺栓/胶带约束，切削力把零件掀起，高速旋转的刀把零件打飞——打断刀具、打伤操作者、打坏台面<sup>◆</sup>（对应 `CNC-PIT-005`）。Tabs 是故意留下的未切透连接筋：≥ 2 处防止零件绕单筋旋转，宽 ≥ 3 mm、厚 ≥ 1 mm 保证最后一刀前筋不被切削力提前撕断<sup>◆</sup>。切完后用锯/锉/扭断去筋并打磨（接 `CNC-DOG-05`）<sup>◆</sup>。双面胶 + CA 胶适合薄板小件，工装螺栓适合厚件，台钳/真空适合规则坯料——但**必须显式声明**，缺省即 FAIL<sup>◆</sup>。
- **典型创客踩坑反例**：切 60×40 mm 小盖板不留 tabs 也不锁螺栓，最后一刀零件「啪」地飞出打断 Ø2 刀（`CNC-PIT-005`）；只留 1 处 tab，零件绕筋旋转 90° 把刀别断；tab 厚 0.5 mm 想「好掰」，倒数第二刀就提前断筋飞件。
- **证据等级**：E1_wiki_only（Rennie 手册：工件必须 securely clamped；Zorapid：夹持过紧变形/过松飞件的处置表）+ E2_calc（最后一圈连接几何与切削力推导）。契约阈值（白名单/2/3.0/1.0）· 待 E3 标定。

### `CNC-FIX-04`｜毛坯夹持余量与多点压紧：长件 ≥ 120 mm 须 4 点

- **规则 ID**：`CNC-FIX-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  margin = fixture["stock_margin_xy_mm"]     # 毛坯单边超出零件轮廓的余量
  method = fixture.get("workholding_method", "none")
  margin_min = 2.0 if method == "fixture_bolts" else 5.0
  if margin < margin_min:
      raise GateFail("CNC-FIX-04: 单边余量 %.2f < %.2f，压板/螺栓压不到边" % (margin, margin_min))
  n = fixture["clamp_points_count"]
  if n < 2:
      raise GateFail("CNC-FIX-04: 压紧点 < 2，工件可旋转/抬刀")
  if stock_and_tool["part_length_mm"] >= 120.0 and n < 4:
      raise GateFail("CNC-FIX-04: 件长 >=120 须 >=4 点压紧防抬刀振颤")
  ```
- **物理机理**：压板/螺栓必须压在零件轮廓**之外**的毛坯边上，否则压板侵入刀路（违反 `CNC-FIX-01`）或压伤零件边缘<sup>◆</sup>。单边 5 mm 余量容纳压板爪宽 + 让位；采用预钻工装孔螺栓直锁时螺栓头可沉入毛坯边内，余量可放宽到 2 mm<sup>◆</sup>。压紧点 ≥ 2 防止工件绕单点旋转；件长 ≥ 120 mm 时中部悬空段在切削力下抬刀振颤（像按住的尺子中间翘起），须 ≥ 4 点把跨距压短<sup>◆</sup>。
- **典型创客踩坑反例**：毛坯裁得和零件一样大，压板只能压在零件边上，铣完边缘一圈压痕；150 mm 长条只压两端，中间铣腔时「嗡嗡」抬刀，腔底波纹 0.2 mm；单边余量 1 mm 用螺栓直锁，螺栓头一半悬空压不紧。
- **证据等级**：E2_calc（压板爪宽包络与悬跨抬刀推导；契约阈值 5.0/2.0/2/4）+ E1_wiki_only（MCG 塑料机加工手册：充分装夹允许高进给、但过紧变形）。契约阈值 · 待 E3 标定。

### `CNC-FIX-05`｜WCS 原点对刀与工装重复定位：可复用底板须双销

- **规则 ID**：`CNC-FIX-05`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  if not fixture["wcs_origin_declared"]:
      raise GateFail("CNC-FIX-05: 未声明 WCS 原点（X/Y/Z 基准）")
  if not fixture["z_probe_or_touch_off_declared"]:
      raise GateFail("CNC-FIX-05: 未声明 Z 对刀方式（对刀块/试切）")
  if fixture["uses_fixture_plate"]:
      if fixture["fixture_dowel_pins"] < 2:
          raise GateFail("CNC-FIX-05: 可复用工装底板定位销 < 2，重复定位失效")
  ```
- **物理机理**：G 代码的所有坐标都相对 WCS 原点；原点未声明或对刀方式缺失，Z0 就靠「目测贴纸」，深度尺寸整体偏移<sup>◆</sup>。Genmitsu 3018 手册给出标准 Z 对刀流程：G38.2 探针下行触对刀块（块厚须实测输入），再抬刀到安全高度——对刀块厚度与抬刀高度都是**显式参数**而非默认<sup>★</sup>。可复用工装底板（铣好销孔/螺母阵列的桦木板）每次装夹都靠 ≥ 2 颗定位销重建同一坐标系；单销底板每次装夹角度都不同，「可复用」名存实亡<sup>◆</sup>（与 `CNC-DOG-03` 翻面非对称要求同源）。
- **典型创客踩坑反例**：换了一把刀不重新对 Z，腔深整体浅 0.8 mm；工装底板只用一颗销定位，第二次装夹偏 2°，孔位全偏；对刀块标称 14 mm 实测 13.6 mm 没回写，所有 Z 尺寸偏 0.4 mm。
- **证据等级**：E1_wiki_only（Genmitsu 3018-PROVer V2 手册：G38.2 Z-probe、对刀块厚度须实测、抬刀高度可配置）+ E2_calc（双销重建坐标系推导）。契约阈值（声明项/双销）· 待 E3 标定。

---

## 4. 权威参考来源

**本包规则引用的 E1 一手公开源（均在成稿前经检索/打开核对，等级 E1_wiki_only）**：

- Rennie Tool 单刃 DLC 铝用立铣刀产品页（Ø3.175×12 刃长×38 总长×3.175 柄、DLC 镜面、铝/有色金属）：`https://www.rennietool.co.uk/products/solid-carbide-single-flute-dlc-coated-end-mill-for-aluminium`
- Rennie 单刃 DLC 官方切削手册 PDF（18000 rpm 起点、铝 1850 mm/min、DOC 1×D/2×D−25%/3×D−50%、必须 ramp/helix、铝用气吹/mist、工件须 securely clamped）：`https://cdn.shopify.com/s/files/1/0067/9129/9145/files/Single_Flute_Upcut_DLC_Coated_Brochure_25ffb78c-6b33-40f6-9eef-aa877c79c182.pdf?v=1793357831`
- Haas Tooling 03-3359（Ø6×22 刃长×50 总长×6 柄、双刃直槽 DLC、木材面铣/肩铣/开槽）：`https://www.haastooling.com/p/03-3359`
- 鶴峻實业 2 刃立铣刀规格表 PDF（2E-D2.0L50：D2.0×刃长 6×50 总长×4 柄）：`https://www.hol-drill.com.tw/pdf/2-flute%20end%20mill.pdf`
- Eternal Tools 微型双刃立铣刀（2 mm×刃长 10×38 总长×2 柄，铝/木用）：`https://www.eternaltools.com/miniature-carbide-end-mills-slot-drills`
- Clinton Aluminum 6061-T6/T651 数据表（AA typical：屈服 276 MPa、抗拉 310 MPa）：`https://www.clintonaluminum.com/wp-content/uploads/2014/08/Grade-6061-T6-T651-Text-Data1.pdf`
- GNEE 6061-T6 关键性能 PDF（密度 2.70 g/cm³、E 68.9 GPa、CTE 23.6 µm/m·°C、导热 167 W/m·K）：`https://www.gneealuminum.com/uploads/39644/files/Key-Properties-of-Aluminum-6061-T6-alloy-(1).pdf?rnd=884`
- Wolstenholme Baltic Birch 规格 PDF（18 mm 13 层、砂光公差 +0.7/−0.9 mm、5'×5' 单张 64 lbs、脲醛胶）：`https://www.wolstenholme.com/pdf/Baltic%20Birch%20Plywood%20Specifications.pdf`
- Ganter DIN 6325 圆柱销目录 PDF（m6 按 DIN ISO 286-2、ST 淬硬 HRC60±2、不锈钢可选、配 H7 过渡配合、d6 定心台阶 l2=2.1/l3=0.9）：`https://live-katalog.ganternorm.com/pdf/ganter/en/6325.pdf?dispositiontype=attachment`
- Elesa DIN 6325 PDF（不锈钢按需供应）：`https://www.elesa.com/siteassets/PDF/PDF_US/DIN%206325.pdf`
- SFS DIN 6325 6×20 产品页（标准已撤回、可由 ISO 8734 部分替代）：`https://www.sfs.ch/CH/de/dl/p/2224677`
- Huasheng ISO 286 配合公差表 PDF（Ø3–6 H7 +12/0、IT6=8 µm、H7/m6 过渡配合示例）：`https://precisionsmith.com/downloads/huasheng-iso-fits-tolerance-chart-en-20261129.pdf`
- Güvenal ISO 286-2 孔/轴公差表 PDF：`https://guvenal.net/media/184576/download/iso%20tolerances%20for%20holes%20-%20shofts%20mm%20(iso%20286-2)-1.pdf`
- STEPCRAFT Clamping Set M6（13155：4 压爪 + 4 阶梯垫块 + 螺柱 40/60/80 mm + 蝶形螺母，M6、T 槽宽 6 mm、料厚 ≤80 mm）：`https://shop.stepcraft-systems.com/clamping-set-M6`
- Lunyee 3018 迷你压板套件（65×20×62 mm、夹持 0–45 mm、M6 T  nut 16×16）：`https://www.lunyeecnc.com/products/mini-hold-down-clamp-kit-cnc-router-clamp-for-woodworking-and-metalworking`
- SainSmart Genmitsu MCPV2 压板（99×20×70 mm、夹持 ≤50 mm、6061 铝）：`https://www.sainsmart.com/products/2pcs-t-track-mini-hold-down-clamp-kit-for-wood-working-on-proverxl-4030`
- Albany County Fasteners E-Z LOK 400-M6 黄铜木牙螺母（M6-1.0 内牙×12.7 mm 长、底孔 3/8"=9.525 mm、外牙 11.5 mm、自切削）：`https://www.albanycountyfasteners.com/m6-1-brass-thread-inserts-wood-400-m6-p/117034.htm`
- E-Z LOK 官方手册 PDF（knife thread 硬木系列、标准钻头/丝锥安装、螺栓/螺丝刀旋入）：`https://www.ezlok.com/assets/documents/EZ-LOKBrochure2020.pdf`
- Westfield DIN 7965 木牙螺母规格 PDF（M6：外牙 d2=12、底孔 10.5、螺距 4）：`https://www.westfieldfasteners.co.uk/Standards/ThreadInsert-ForWood-M.pdf`
- Easel SainSmart 3018-PRO 机型页（F = RPM × chipload × 刃数；铝 12000–14000 rpm、硬木 16000、塑料 18000）：`https://www.easel.com/partners/machines/sainsmart-3018-pro-diy`
- glue-it：Genmitsu 3018 铣铝实测（2 mm 铝用双刃、0.1 mm/层、60 mm/min、总深 1 mm）：`https://www.glue-it.com/tools/milling-machines/machining-aluminium-with-the-genmitsu-3018/`
- Maker Forums：3018 铣铝/黄铜实测（~4000 rpm、0.1 mm/层、120 mm/min、沙袋阻尼）：`https://forum.makerforums.info/t/genmitsu-router-engraver/80883?page=3`
- hplmachining：加固 3018 铝 800–1000 mm/min @ 10000–12000 rpm：`https://hplmachining.com/it/blog/cnc-3018-aluminum/`
- Genmitsu 3018-PROVer V2 官方手册 PDF（G38.2 Z-probe、对刀块厚度须实测、抬刀高度可配置）：`https://genmitsu.s3.us-east-1.amazonaws.com/101-60-3018PV2/3018-PROVer_V2_User_Manual_%E3%80%90EN%2BDE%2BJP_V1.0_20220906_1.pdf`
- Mitsubishi Chemical Group 塑料机加工手册 PDF（POM-H 端铣/开槽：carbide、270–450 ft/min、0.002–0.005 in/齿、顺铣、充分装夹）：`https://www.mcam.com/en/dam/jcr:5c7660f2-cbf7-4818-bd41-c1c30dbc7053/MCG-Machinist-Toolkit-V3.pdf`
- ACRYLITE® 官方铣削工艺卡 PDF（chip load 0.004–0.015 in/齿、500–1500 SFM、IPM = IPT × 刃数 × RPM）：`https://grimcoblob.blob.core.windows.net/grimco/eb50274a-8564-451c-aaef-dcda326d629f`
- Mekanika PMMA 铣削指南（Ø6 双刃 14000 rpm / 2000 mm/min / DOC 1 mm；熔边→降转速或提进给；单刃 + 气吹）：`https://www.mekanika.io/nl/blog/material-guides/pmma-cnc-milling-guide`
- SpeTool 单刃亚克力指南（chip load ~0.005–0.007 in、18000–24000 rpm）：`https://spetools.com/es-eu/blogs/tool-operation-guide/single-flute-o-flute-router-bits-acrylic-guide`
- Zorapid 塑料铣削缺陷处置表（PMMA ≤1 mm/层、熔边提转速换单刃加气冷、禁液冷热震裂、出口崩边须垫板）：`https://zorapid.com/plastic-cnc-milling-prevent-warping-melting-and-edge-chipping/`
- Baosheng：内角几何与清角选型（最小内角 = 刀半径；T-bone/dogbone/Rest/拉削对比表）：`https://baoshengindustry.com/resources/how-to/sharp-internal-corners-cnc/`
- Rejin：Dogbone/T-bone 设计准则（清角孔 ≥ 刀径、4 mm 刀配 4.1 mm 孔、角点在 45° 平分线、T-bone 保外观壁、过大清角削弱薄壁）：`https://www.rejincnc.com/fr/blog/how-to-design-internal-corners-and-undercuts-for-cost-effective-cnc-milling/`
- Autodesk University DFM（零件圆角 > 刀具半径防包角尖峰、R ≥ 壁高/3、壁高 ≤ 刃长）：`https://www.autodesk.com/autodesk-university/article/Designing-Manufacture-Keeping-Production-Team-Happy-2020`
- Samshion：dogbone 沿平分线 / T-bone 沿单壁 / 配件倒角替代：`https://samshionrapid.com/understanding-the-internal-radius-in-milling-processing/`
- JLCPCB PCB 外形指南（锣槽内角 ≥0.4 mm、矩形嵌件须 dog-bone 清角）：`https://jlcpcb.com/blog/pcb-board-outline`
- ONMY 立铣刀尺寸指南（D/d/L/H 读法、刃长匹配切深、悬伸加剧振动）：`https://onmytoolings.com/technical/end-mill-sizes-chart/`

**E2_calc 依据**：内角包角突变与 `D/2+0.1` 缓冲、满槽 180° 包角、悬臂梁挠度 ∝ L³/D⁴、薄壁刚度 ∝ t³、`F = n×z×fz` 桌面保守化、Dogbone 圆心 `t/√2` 每轴 / 对角过切 `t+r` / 单壁侵蚀 `t/√2+r`、T-bone 半圆侵蚀、残壁 `W−(t+r)`、180° 旋转重合判定、通孔余量区间、盲孔退刀 ≈ 5 螺距、压板包络 + 5 mm、过切 = 板厚公差 + 对刀误差、tabs 连接几何、悬跨抬刀、双销重建坐标系。

**E3_physical_verified**：本包未包含任何实测数据。15 条契约阈值与速查表转速/进给均待本空间 3018/6040 试切、卡尺与对刀仪标定；实测回写后由总控统一升级证据等级，**严禁未经实测标注 E3**。