---
id: RES-0021
title: 创客激光切割结构谱系、Fab Academy 实证公差与现场施工工艺全景调研
type: guide
url: https://fabacademy.org/2026/labs/chaihuo/students/lu-zhao/docs/weekly-assignments/week03/assignment/
lifecycle: triaged
evidence: E1
last_verified: 2026-12-19
---

# RES-0021｜创客激光切割结构谱系、Fab Academy 实证公差与现场施工工艺全景调研

## 核心问题

仓库此前已沉淀 `knowledge/domains/laser-enclosure/`（15 条箱体硬规则）、`catalog/laser-enclosure/`（8 张板材与五金卡）及 `tools/fab_cad/laser_primitives.py`、`tools/fab_gates/laser_gate.py`，但存在三大结构性缺口：
1. **覆盖面偏窄**：仅覆盖指接榫、M3 T-slot 与直线活页 3 种经典箱体结构，缺少创客高频使用的十字插接（Waffle）、多层叠层、柔性悬臂卡扣、斜角加强、POM/亚克力平面机构与“激光 + 3D 打印”混搭结构；
2. **证据停留在 `E1_wiki_only`**：缺少跨实验室（尤其是柴火本土 CO₂ 机台）的实测切缝、板厚漂移与节点翻车复盘数据；
3. **重 CAD 轻施工**：缺少现场压平、斜坡测焦、防烟熏/去膜时机、亚克力防蜂窝床反光烫伤、胶合板胶疤补救等“画对了但切废了”的施工 SOP。

本次调研综合 **Fab Academy 2022–2026（14 个 Fab Lab 含柴火 2026 本土数据）**、**开源参数化激光工具生态**与**工业板材/激光安全规范**，沉淀出可直接反哺规则库、公差库与自动化门禁的 5 张结构化资产表。

---

## 一、Fab Academy Week 3 跨实验室表征与柴火本土实证

### 1.1 跨实验室 CO₂ 切缝与配合区间（2022–2026，14 个 Fab Lab）

| 实验室 / 年份 | 机台与控制软件 | 测焦方法 | 实测切缝 `kerf` (mm) | 标称 vs 实测板厚 (mm) | 最佳压配槽宽 / 过盈量 | 出处 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **柴火创客空间 (2026)** | SMDX（深明大鑫）80–100W CO₂（1300×900）；SmartCarve 4.3 / RDWorks | 手动对焦 + 走边框 | 3 mm 椴木（30 mm/s，Max 80% / **Min 50%**）：**`0.11 mm`**（单边 `0.055 mm`） | 3 mm 椴木：小组板 **`2.96 mm`**；个人换板 **`3.21 mm`** | 小组板 **`2.74 mm`**（`2.80` 略松、`2.85` 过松）；个人板按 `#thickness - #kerf = 3.10 mm` | [Chaihuo 2026 (Lu Zhao)](https://fabacademy.org/2026/labs/chaihuo/students/lu-zhao/docs/weekly-assignments/week03/assignment/) |
| **Fab Lab Kamakura (2025)** | Trotec Speedy 300 30W CO₂；Ruby / JobControl | 落尺对焦 | 0.05 mm 步进测试梳（Daisuke Doyo 生成器） | 3 mm 瓦楞纸：`3.00 mm` | **`2.55–2.65 mm`**（压缩量 `0.35–0.45 mm`；`<2.55` 折弯纸板，`>2.65` 过松） | [Kamakura 2025](https://fabacademy.org/2025/labs/kamakura/assignments/week03/) |
| **Fab Lab Kamp-Lintfort (2025)** | Epilog Fusion Edge 30W CO₂ | 斜坡测焦（290 mm 跨度，测出 AF 误差 `0.087 mm`） | 11 刀累计：3 mm 胶合板/HDF 单边 `0.044 mm`（全缝 `0.088 mm`）；3 mm 亚克力单边 `0.08 mm` | 3 mm/4 mm 胶合板与 HDF | 柔性双爪宽 `0.40–0.50×t`，中缝 `0.39 mm` | [Kamp-Lintfort 2025](https://fabacademy.org/2025/labs/kamplintfort/computer_controlled_cutting.html) |
| **Fab Lab Kamp-Lintfort (2024)** | Epilog Fusion 60W CO₂ | Z 轴步进扫焦（`-5~+5 mm` → `0.25 mm` 精扫） | 15 刀累计：4 mm 胶合板 **`0.17 mm`**；3 mm 瓦楞纸 **`0.34 mm`**；3 mm MDF **`0.15 mm`** | 3–4 mm 标称 | 3 mm MDF 最佳 **`2.65 mm`**（`2.59` 过紧、`2.71` 略松）；4 mm 胶合板柔性爪 `1.8–2.2 mm`（`45–55%×t`） | [Kamp-Lintfort 2024](https://fabacademy.org/2024/labs/kamplintfort/computer_controlled_cutting.html) |
| **Super Fablab Kochi (2025)** | Trotec Speedy 400 Flexx 60–120W CO₂ | 自动对焦 + 避开板边手动尺 | 内外方框差 ÷2：瓦楞纸 `0.23 mm`；木板 `0.245 mm`；亚克力 `0.125 mm` | 瓦楞纸 `3.25 mm`；木板 `3.72 mm`；亚克力 `2.82 mm` | 通用间隙建议 `0.1–0.3 mm` | [Kochi 2025](https://fabacademy.org/2025/labs/kochi/group_assignments/Week_3_Group_Assignment/) |
| **Fab Lab Waag (2024)** | BRM 90130 150W CO₂（LightBurn）& Epilog 80W | 折纸斜坡测焦（排查出脏镜片/装反镜筒） | 10 刀累计：BRM 调校后 `0.30–0.33 mm`；Epilog 3 mm MDF **`0.095 mm`** | 3 mm MDF / 胶合板 | Epilog 3 mm MDF 单边偏移 `0.035 mm` 紧配 | [Waag 2024 (Kuipers)](https://fabacademy.org/2024/labs/waag/students/leo-kuipers/weekly-assignments/03_computer-controlled-cutting/03_computer-controlled-cutting/) |
| **Fab Lab Waag (2023)** | BRM 1612 100W CO₂（Ruida 644XG / LightBurn） | 固定 `12.10 mm` 木块尺 | 10 刀累计（Min 20%）：3 mm 亚克力 **`0.218 mm`**（单遍）；3 mm 胶合板 **`0.146 mm`**；瓦楞纸 **`0.211 mm`** | 亚克力/胶合板 `3.0 mm`；瓦楞纸 `2.75 mm` | 亚克力 **`2.80 mm`**；瓦楞纸 **`2.50 mm`**；胶合板 **`2.95 mm`** | [Waag 2023 (Vossen)](https://fabacademy.org/2023/labs/waag/students/michelle-vossen/computer-controlled-cutting/) |
| **Fab Lab Puebla (2024)** | CAMFive 100W CO₂（SmartCarve） | 固定 `5 mm` 尺 | 10–21 刀累计：3 mm MDF **`0.123 mm`**；3 mm 亚克力 **`0.252 mm`** | 3 mm 标称 | `t + kerf` 至 `t - kerf`（`0.5×kerf` 步进） | [Puebla 2024](https://fabacademy.org/2024/labs/puebla/week3/) |
| **Fab Lab Lima / HK iSPACE / Aalto / Dilijan** | Rayjet / Reci 100W / Epilog | 尺规/自动对焦 | `0.10–0.20 mm`（Dilijan 11 刀 `0.135 mm` vs 千分尺 `0.140 mm`） | 2–6 mm 标称 | 3 mm 亚克力 `2.86 mm`（[HK iSPACE 2022](http://fabacademy.org/2022/labs/hkispace/assignments/03/)）；3 mm 胶合板 `2.75 mm`（[Lima 2024](https://fabacademy.org/2024/labs/lima/Week3.html)） | [Dilijan 2023](https://fabacademy.org/2023/labs/dilijan/students/maxime-richard/assignments/week03/)、[Aalto 2022](https://fabacademy.org/2022/labs/aalto/students/arthur-tollet/assignments/week04.html) |

**跨实验室共性红线**：
- **禁止用多遍切割（multi-pass）测切缝**：[Waag 2023](https://fabacademy.org/2023/labs/waag/students/michelle-vossen/computer-controlled-cutting/) 2 遍亚克力测出伪值 `0.128 mm`（真实单遍 `0.218 mm`）。
- **国产 CO₂（Ruida / SmartCarve）必须设 `Min Power < Max Power`**：如柴火实测 `Min 50% / Max 80%`，防止拐角减速过烧扩槽。
- **每张板下刀前必须卡尺测 3–5 点**：同一实验室同一周的 3 mm 椴木板就出现 `2.96 mm → 3.21 mm`（`+0.25 mm` 漂移）。

### 1.2 Neil Gershenfeld 经典 9 大激光节点实证汇总

| 节点类型 | 核心几何规则 / 参数公式 | 材料与木纹约束 | 真实学生翻车案例 → 二次修正 |
| :--- | :--- | :--- | :--- |
| **1. 直插压配（Press-fit）** | `slot_w = t_actual - kerf`（或再减压缩量）；槽深 `8–12 mm`（`3–4×t`）；内角圆角 `~1 mm` | 瓦楞纸需 `0.25–0.45 mm` 压缩；亚克力脆性不可强压；POM 最韧 | 椭圆槽插不紧 → 改矩形槽补偿切缝（[Formshop 2026](https://fabacademy.org/2026/labs/formshop/students/yaroslav-artsishevskiy/assignments/week03.html)）；1.0 mm 细壁烧断 → 提高最小壁厚至 **`1.6 mm`**（[Aalto 2022](https://fabacademy.org/2022/labs/aalto/students/arthur-tollet/assignments/week04.html)） |
| **2. 倒角压配（Chamfered）** | 槽口与插头加 **`30°–45°` 导角** | 瓦楞纸必加（防压溃面纸）；木板/亚克力防崩边对位 | 无导角直插压烂槽口 → 补 `45°` 倒角顺滑插入（[Sorbonne 2023](https://fabacademy.org/2023/labs/sorbonne/students/clara-devanz/assignments/week03/)、[Lima 2024](https://fabacademy.org/2024/labs/lima/Week3.html)） |
| **3. 悬臂卡扣（Snap-fit）** | `entrance_angle = 25°`，`exit_angle = 100°`，`root_radius = 1 mm`，末端渐薄至 `0.5×` 根厚可增挠度 `>60%` | POM 首选（允许应变 `6–9%`）；亚克力极易脆断；胶合板仅小挠度可用 | 5 mm 胶合板 `1.0–1.5 mm` 挠度全断 → 降挠度至 **`0.5 mm`**、加 `1 mm` 根圆角、扣高由 `5` 改 `4.5 mm` 通过（[Kamp-Lintfort 2023](https://fabacademy.org/2023/labs/kamplintfort/students/dorian-somers/weekly-assignments/week03/)） |
| **4. 柔性双爪（Flexure）** | 单爪宽 **`0.40–0.55 × t`**（4 mm 板取 `1.8–2.2 mm`），中缝 `~0.39 mm` | 胶合板/POM 适用；亚克力易崩；`<1 mm` 必断 | `1 mm` 爪一插即断、`3 mm` 太硬且平头打不开 → 改为 `0.45–0.55×t` 并加尖端导角（[Kamp-Lintfort 2024](https://fabacademy.org/2024/labs/kamplintfort/computer_controlled_cutting.html)、[2025](https://fabacademy.org/2025/labs/kamplintfort/computer_controlled_cutting.html)） |
| **5. 销接（Pinned）** | 双板开齐平孔由独立销/方栓抗剪锁紧 | 通吃胶合板/MDF/亚克力/POM（不靠摩擦与弯折） | 圆销孔比指接对 `kerf` 更敏感（`0.13 mm` 偏移指接可装而圆销已装不进，[Kamp-Lintfort 2023](https://fabacademy.org/2023/labs/kamplintfort/students/dorian-somers/weekly-assignments/week03/)） |
| **6. 指接榫（Finger / Box）** | 均分交替齿槽，严格区分内外轮廓 `kerf` 补偿方向 | 胶合板/MDF/亚克力 90° 强连接；瓦楞纸需宽齿（`>2×` 楞距） | 插件自动偏移内外线反了导致忽松忽紧 → 导出 DXF 前核对内外轮廓偏移方向（[Kamp-Lintfort 2023](https://fabacademy.org/2023/labs/kamplintfort/students/dorian-somers/weekly-assignments/week03/)） |
| **7. 斜接（Scarf）** | 同面长条斜搭接，用于突破机台幅面 | 胶合板/MDF 接长 | *2022–2026 Fab Academy 激光周未检出实测翻车日志，待本地补测* |
| **8. 楔形锁紧（Wedge）** | 榫头穿出卯口后打入锥形楔（可配防脱销孔） | 胶合板/MDF 极强，**天然吸收板厚波动**；亚克力卯口需倒圆防裂 | 压配受板厚漂移松动时改用楔形锁紧（[EnergyLab 2023](https://fabacademy.org/2023/labs/energylab/students/ousia-foli/assignments/week03/)、[Moonlighter 2025](https://fabacademy.org/2025/labs/moonlighter/2025_group_assignments.html)） |
| **9. 活页折弯（Living Hinge）** | 交错平行切缝形成扭转连杆（总弯角 `Θ = θ × n`） | **胶合板必须顺外层木纹**、筋宽 `≥1.5 mm`；瓦楞纸 `1 mm` 间距直接吹碎；亚克力极脆 | `0.5/1.0 mm` 筋一弯即断 → 锁定**筋宽 `≥1.5 mm` + 10 分段**最稳（[Barcelona 2024](https://fabacademy.org/2024/labs/barcelona/students/riichiro-yamamoto/01_Task/Week3/W3_Documentation.html)）；瓦楞纸加倍连接宽（[Waag 2023](https://fabacademy.org/2023/labs/waag/students/michelle-vossen/computer-controlled-cutting/)） |

---

## 二、箱体之外的 6 大创客激光结构族选型矩阵

| 结构族 | 典型创客应用 | 推荐材料 | 免胶/可拆 | 承重/抗振与主要失效 | 关键几何公式与红线 | 开源工具 / 参考 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1. 十字插接 / Waffle 肋板** | 灯罩、曲面雕塑、桌面支架、展架 | 胶合板、MDF、瓦楞纸（亚克力慎用） | 是 | 竖向承压中、抗侧移弱；怕板厚漂移与插入死锁 | 90° 槽深 `L/2`；非 90° 槽宽 **`w = t_meas / sin(θ)`**；槽底留筋 `≥ max(1.5t, 5 mm)`；夹角 `≥25°`；配 T-bone/Dog-bone 与 DAG 装配序检查 | [Lamina](https://marcelfarres.github.io/lamina/)、[Slicer-Studio](https://github.com/iSuat/Slicer-Studio)、[FlatFitFab](https://www.researchgate.net/publication/285944089_FlatFitFab_Interactive_modeling_with_planar_sections) |
| **2. 多层叠层（Laminated）** | 厚底座、机械连杆、内嵌电路腔、治具 | 桦木/椴木、MDF、亚克力（溶剂粘） | 胶合否 / 螺栓是 | 刚度与抗压极高；怕湿胶滑移、烟灰脱胶、溢胶堵孔 | **≥2 个非对称定位销孔**防装反 + 隐藏面刻层号 + 3–4 层分批加压板（caul）夹持 + 盲沉孔加 `≥1.0 mm` 余量 + 溢胶槽 | [Signature Laser Designs](https://signaturelaserdesigns.com/how-to-glue-multiple-layers-of-laser-cut-wood-together/)、[US10376326B2](https://patents.google.com/patent/US10376326B2/en) |
| **3. 柔性卡扣与活页折弯壳** | 免螺丝检修盖、卷帘盒、包覆灯罩 | **POM（卡扣首选）**、胶合板（活页顺纹）；禁 MDF/少用亚克力 | 是 | 仅轻载，非疲劳件；怕根部拉裂、逆纹断桥、蠕变 | 锥形臂（末厚 `0.5×` 根厚）提挠度 `>60%`（[LA NPDT](https://lanpdt.com/snap-fit-design-guide/)）；切缝端头加止裂圆孔 `R ≥ 0.25 mm`；POM 允许应变 `6–9%` | [SpringFit (UIST 2019)](https://thijsroumen.eu/data/publications/2019-UIST-springFit.pdf)、[Boxes.py](https://boxes.hackerspace-bamberg.de/boxes.py) |
| **4. 斜角筋、榫卯与 T-slot 框架** | 封闭 Boxel 家具、机器人底盘、可拆机箱 | 胶合板、MDF、POM（亚克力禁过拧） | 是 | 封闭 4 mm 胶合板 Boxel 承重 **`>500 kg`**；抗振优 | M3 六角螺母槽 `5.7×2.6 mm`（过孔 `3.2/3.4 mm`）；螺母槽距板边残留筋 `≥1.5×d`（M3 即 `≥4.5 mm`）；非对称防呆齿距 | [Kyub (CHI 2019)](https://robertkovax.com/assets/documents/papers/2019-kyub.pdf)、[What Make Art](https://whatmakeart.com/digital-fabrication/laser-cutting/laser-cut-joints/) |
| **5. 平面连杆与激光机构** | 齿轮箱、凸轮、棘轮、四连杆 | **POM（首选）**；木/亚克力仅配轴承/铜套 | 是 | 中低扭矩；裸木摩擦迅速磨旷碳化、尼龙吸湿 `~8%` 卡死 | POM 跨湿度保持 `±0.001–0.002"`；销轴必须配**铜套/法兰轴承/叠层垫片**防磨旷与轴向晃动 | [Laird Plastics](https://lairdplastics.com/resources/what-plastics-are-used-in-machine-shops-/)、[Proform PM](https://proformpm.com/comparison-of-bronze-and-plastic-bushings/) |
| **6. 激光 + 3D 打印 / COTS 混搭** | 激光大面骨架 + 3D 打印转角/轴承座/曲面外衣 | 全板材 + PLA/PETG + 铝型材 | 是 | 结构刚度与抗振均高 | 3D 打印 M3×5.7 热熔螺母孔 `4.0–4.2 mm`、盲深 `6.7 mm`、径向壁厚 `≥1.6–3.0 mm` | [Flux AI](https://www.flux.ai/p/blog/heat-set-inserts-hole-size-pcb-mounting)、[PrintStack3D](https://printstack3d.nl/en/blog/heat-set-threaded-inserts-design-guide)、[Kannai 2024](https://academany.fabcloud.io/fabacademy/2024/labs/kannai/site/Machine_Building_Project_JPN/) |

---

## 三、6 大常用板材工程边界与禁切红线

### 3.1 创客高频板材对比（CO₂ 60W–130W）

| 板材 | 真实厚度公差（3 mm 标称） | CO₂ 切缝 | 切面与雕刻特征 | 柔性 / 折弯 | 粘接与后处理 | 安全与排烟红线 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **桦木胶合板** | `+0.3 / -0.4 mm`（6 mm `+0.4/-0.5`） | `0.10–0.25 mm` | 棕褐色净边；内部胶疤/空洞会阻断切割 | 优（活页最小内弯 `~5×t`，顺纹） | PVA / CA 胶；切前贴低粘美纹纸防熏黑 | 选激光级室内胶，避开酚醛室外胶 |
| **椴木层板** | **EN 315: `2.6–3.3 mm`**（单张可差 0.5 mm） | `0.10–0.20 mm` | 最易单遍切透，浅象牙面雕刻对比极高 | 中（3 mm 为甜点，1.5–2 mm 脆） | PVA / CA 胶；轻砂去烟晕 | 常规室外排烟，核对芯层胶水 |
| **MDF / 奥松板** | `±0.3 mm`（匀质无节疤） | `0.10–0.30 mm` | 重烟灰碳化，需强吹气+较高速度 | 差（活页 `~8×t`，易断） | 切边多孔上漆前须封底；遇水急剧膨胀 | **必须 E1/E0 或 CARB 低甲醛级 + 强排烟** |
| **浇铸亚克力 (PMMA-GS)** | **ISO 7823-1: `±(0.4+0.1h)` → 3 mm 达 `±0.70 mm`** | `0.12–0.20 mm` | **火焰抛光玻璃边**；**纯白高对比磨砂雕刻** | 脆（活页 `~15×t`，宜热弯条热弯） | Weld-On 3/4 溶剂粘接；**严禁 IPA/酒精擦拭（瞬间应力龟裂）** | **保留牛皮纸膜切**；若为 PE 塑料膜必须先撕 |
| **挤出亚克力 (PMMA-XT)** | **ISO 7823-2: `±5%` → 3 mm `±0.15 mm`** | `0.12–0.25 mm` | 边缘略熔糊；雕刻发灰发闷；便宜 20–40% | 内部应力大，更易开裂与各向异性收缩 | 溶剂粘接快但更易银纹龟裂；适合隐藏结构件 | **必撕蓝色 PE 膜**（防熔化起火），改贴纸胶带 |
| **POM / 赛钢** | 挤出正公差（如 `+0.2 mm`+） | `0.15–0.30 mm` | **极净方正切边、零焦痕**；热膨胀高（`110–130×10⁻⁶/K`） | **极优**（齿轮/卡扣/弹簧首选） | **普通胶粘不住**，必须机械紧固；立放会自重翘曲，须平放 | **高危：释放甲醛气体**，仅在验证强排至室外时切割 |
| **瓦楞纸** | E(`~1.5`)/B(`~3`)/C(`~4.8`)/A(`~6.4 mm`) | 随湿度波动，必实测 | 内部空腔蓄热易焦；浅划痕可折弯 | **顺楞易折、逆楞抗压** | 热熔胶/PVA/摩擦压配快打原型 | **极高火灾风险**：强吹气、高速优先、严禁离人 |

### 3.2 绝对禁切材料红线

| 禁切材料（常见别名） | 危害机理与后果 |
| :--- | :--- |
| **PVC / 乙烯基**（雪弗板 Sintra、人造革） | 释放氯气/氯化氢 → 生成盐酸腐蚀镜片、导轨与轴承，剧毒且损毁整机 |
| **聚碳酸酯 PC**（耐力板 Lexan） | 强吸收 10.6 µm 红外，`>1 mm` 熔融发黄、浓烟并起火 |
| **ABS** | 熔化燃烧而非气化，释放**剧毒氰化氢（HCN）**与浓黑烟 |
| **HDPE / 泡沫塑料（PS）** | 熔成胶泥并剧烈起火（泡沫塑料为激光机第一大起火源） |
| **FR-4 玻纤板 / 带树脂碳纤维 / PTFE** | 玻纤切不断+毒烟；碳纤导电粉尘损电路；PTFE 释放**氢氟酸（HF）** |

---

## 四、现场施工 SOP 与 Top 15 翻车图谱

### 4.1 6 条高频现场施工经验（防止“CAD 对了但切废了”）

1. **翘曲板压平**：3–6 mm 木板切前平放重压 24–48 h；上机用蜂窝销 / 低矮钕磁铁压平并走红光边框确认不撞喷头。
2. **斜坡测焦与镜片选型**：用斜坡废料测“沙漏最细点”校准真实零焦；`>3 mm` 厚板焦距下移至板厚 `1/3` 减切缝锥度；`1.5"` 精雕 / `2.0"` 通用（≤6 mm）/ `2.5"–4.0"` 厚切直边。
3. **吹气与保护膜**：雕刻吹气 `8–13 PSI`，切割 **`20+ PSI`**；木板贴低粘美纹纸防熏黑，亚克力**留牛皮纸膜、撕 PE 塑料膜**。
4. **亚克力防蜂窝床反光烫伤（row-of-dots）**：用非燃立柱/针床架空亚克力，**架空后必须重新对焦并走边框**，切忌靠盲目加大功率补救。
5. **排料与防掉床**：共边去重、**先内后外**切割、零件间距 **`≥3 mm`** 防蓄热起火、小件加微连接桥（micro-tabs）防掉入蜂窝或翘起撞头。
6. **胶合板胶疤/空洞急救**：切完**绝对不要挪动板材**，镊子轻戳确认全部落料；遇到局部胶疤未切断，仅选中该闭合路径原地补切 1 遍（避免多遍猛烤起火，必要时美工刀收尾）。

### 4.2 Top 15 翻车模式与自动化门禁映射

| # | 翻车模式 | 根因 | 预防手段（设计 / 施工） | 可入 `laser_gate.py` 静态门禁？ |
| :--- | :--- | :--- | :--- | :--- |
| 1 | 共边/重复线段双切 | 图形叠放未去重 | 去重合并路径 / 开启 Delete Duplicates | **是**（共线重复段检测） |
| 2 | 先外后内切割错位 | 外轮廓先切导致零件移位/落床 | 开启 *Cut inner shapes first* | **是**（嵌套包含树顺序校验） |
| 3 | 粗线/位图误当切割线 | 导出线宽过粗或混入 `<image>` | 极细线宽（0.001 mm）分色分层 | **是**（SVG 线宽与 `<image>` 检查） |
| 4 | 压配未做切缝补偿 | 名义槽宽直接等于板厚 | 参数化 `t_actual - kerf` + 试片梳 | **半自动**（核对元数据标称槽宽） |
| 5 | 标称与真实板厚漂移 | 3 mm 浇铸亚克力实测 3.5 mm / 椴木 2.6 mm | 上机前卡尺测 3–5 点 + 切试片 | 否（物理实测） |
| 6 | 板材翘曲局部失焦 | 胶合板拱起 / POM 立放变形 | 平放静置 + 蜂窝销/磁铁压平 | 否（物理装夹） |
| 7 | 镜片脏污功率骤降 | 烟油飞溅未清洁 | 切前查镜片与吹气，月度查光路 | 否（设备维保） |
| 8 | 焦距/镜片不匹配锥度大 | 1.5" 镜片切厚板或焦距定在顶面 | 换 2.0"–2.5" 镜片，厚板焦距下移 1/3 | 否（光学设置） |
| 9 | 胶合板内部胶疤切不断 | 芯层硬节/溢胶空洞 | 不动板镊子试探，单路径原地补切 | 否（板材暗伤） |
| 10 | 亚克力背面蜂窝反光点 | 激光穿透后在金属蜂窝反射 | 非燃立柱/针床架空 + 重对焦 | 否（床面工装） |
| 11 | 留 PE 膜起火 / IPA 擦裂 | 未撕塑料膜或用酒精擦激光亚克力 | 撕 PE 膜；仅用温和肥皂水清洁 | 否（材料前/后处理） |
| 12 | 误用挤出亚克力做精雕 | 未区分 PMMA-GS 与 PMMA-XT | 核对纸膜/供货单并做边角试雕 | 否（来料核验） |
| 13 | 小件掉床或翘起撞喷头 | 无微桥小零件落入蜂窝格 | 小于蜂窝孔径的零件加 micro-tabs | **是**（最小闭合轮廓尺寸告警） |
| 14 | 排料过密蓄热焦边/起火 | 间距 `<3 mm` 或瓦楞纸低速慢切 | 间距 `≥3 mm`、强吹气、高速优先 | **是**（轮廓最小间距/窄筋校验） |
| 15 | 误切有毒/禁切板材 | 混入 PVC/ABS/PC/未强排 POM | 严格材料白名单 + MSDS 核验 | 否（安全准入） |

---

## 五、面向本仓库的落地与代码化 Backlog

1. **知识库挂载（本轮完成）**：将既有 `knowledge/domains/laser-enclosure/`、`catalog/laser-enclosure/`（8 卡）、`laser_primitives.py` 与 `laser_gate.py` 正式挂载至 `knowledge/README.md` 与 `AGENTS.md`。
2. **柴火一页纸激光标定卡（`EXP-0106`，本轮生成 SVG）**：融合 Fab Academy 最佳实践，150×120 mm 单页集成 5 大标定区（4×4 功率速度微矩阵、10 刀累计切缝条、0.05 mm 步进双向倒角压配梳、悬臂卡扣与 0.45t/0.55t 柔性双爪试片、1.0/1.5/2.0 mm 三档 10 分段活页条），待柴火 SMDX CO₂ 上机实切升格为 `E3`。
3. **`tools/fab_cad/laser_primitives.py` 扩展 Backlog**：新增 `waffle_rib_intersection()`（含 `t/sin(θ)` 与退刀角）、`laminated_stack()`（非对称定位销 + 隐藏层号雕刻）、`cantilever_snap_hook()`（应变校核 + 根圆角）。
4. **`tools/fab_gates/laser_gate.py` 扩展 Backlog**：补齐小件无微桥掉床告警与嵌套间距 `<3 mm` 蓄热告警。
5. **`catalog/tolerances.yaml` 扩展 Backlog**：在既有 3 mm 桦木与 3 mm 浇铸亚克力之外，补齐椴木层板（EN 315）、MDF/奥松板、挤出亚克力、POM 赛钢、瓦楞纸及 2/4/5/6 mm 厚度条目。
