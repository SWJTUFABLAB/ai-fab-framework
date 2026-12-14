# optics-light 领域工程红线（Diffuser Column, Light Pipe & Optical Window Domain Pack · Wave 2-3 · Track A）

> 目标入库路径：`knowledge/domains/optics-light/rules.md`。编号前缀为三路公共契约，**严禁擅自更改**。
> 本包为 Wave 2-3 领域包 `optics-light`（漫射光柱、导光管与光学窗口）的工程知识红线部分，与 `catalog/optics-light/*.yaml` 下 8 张新增 COTS 器件卡配套（Track A 交付物 2）。

- **适用范围**：以 XIAO ESP32S3 / ESP32C3 类主控为核心，带 WS2812B / SK6812 RGBW 可编程灯珠阵列 + 3D 打印半透漫射罩 / 亚克力漫射板 / 实心导光柱，并集成 ToF / 环境光 / 摄像头 / PIR / 24 GHz 毫米波等光学或射频传感窗口、由 USB 5V 供电的桌面氛围灯 / 感知状态灯 / 交互灯具类设备。
- **关联资产**：
  - COTS 器件卡（同包，8 张，目标入库 `catalog/optics-light/`）：`led-sk6812-rgbw-strip`、`ic-74ahct125-level-shifter`、`sensor-bh1750-ambient-light`、`sensor-vl53l1x-tof-4m`、`sensor-pir-am312-mini`、`material-diffuser-translucent-pla`、`material-diffuser-opal-pmma-3mm`、`hardware-light-pipe-pmma-3mm`
  - 已有主仓器件卡（`catalog/seeed-cots/`，本包**复用、不重复建卡**）：`led-ws2812b-5050.yaml`、`led-ring-ws2812b-24.yaml`、`grove-light-sensor.yaml`、`grove-vl53l0x.yaml`、`grove-vision-ai-v2.yaml`、`mmwave-24ghz-xiao.yaml`、`xiao-esp32s3.yaml`、`xiao-esp32c3.yaml`
  - 主仓器件卡规范：`scripts/validate_catalog.py`、`catalog/seeed-cots/RESEARCH-PROTOCOL.md`
- **单位与坐标系**：`mm`、`deg`、`V`、`A`、`mA`、`W`、`Ohm`、`uF`；右手 Z 轴朝上，外壳底面为 Z=0，LED 发光面 / 传感器光轴朝 +Z 或面板法线方向；`fov_h_deg` / `fov_v_deg` 一律为**全角**（±60° 半角 → 填 120）。
- **证据等级（诚实声明）**：**本包 15 条规则与 8 张器件卡一律为 `E1_wiki_only`**——阈值来自原厂数据手册 / Wiki 文字与行业通行光学设计惯例，**未做任何实物照度计 / 卡尺复测或装机验证，严禁标注或推断为 `E3_physical_verified`**。凡涉及具体模块的外形、孔位、透镜高度，入库字段均写明「待卡尺复核」；按 RESEARCH-PROTOCOL，`E1_wiki_only` 的器件只能做开放式 / 可调公差支架与压环，不得直接出紧配腔体。
- **阈值来源标记**：`◆` 行业通行设计惯例 / 公共契约核算值（工程经验，非数据手册直证）｜`★` 原厂文档 / 规范直证。
- **机器校验约定**：每条规则给出可直接写入 Python `if` 语句的硬阈值表达式（100% 纯 Python 3.9 标准库，严禁 Python 3.12 同引号嵌套 f-string）；门禁脚本为 Track B 的 `optics_gate.py`，输入 `optics-spec.json` 字段名与下方代码块一致：`diffusers[]`、`light_pipes[]`（可选）、`optical_windows[]`、`led_system`。缺失关键输入字段必须报 `FAIL` 或 `WARN`，禁止静默 PASS。

---

## 0. 硬规则速查总表（15 条）

| 规则 ID | 类别 | 硬阈值（摘要） | 证据等级 |
|---|---|---|---|
| `OPT-DIFF-01` | 漫射 / 混光 | 多灯珠 `mix_distance_mm >= 0.8 × led_pitch_mm`（`< 0.5×` 硬 FAIL，`0.5–0.8×` WARN）；单灯珠 `>= 6.0 mm`（`< 3.0 mm` 硬 FAIL） | E1_wiki_only |
| `OPT-DIFF-02` | 漫射 / 材质 | 半透 PLA/PETG 壁厚 `[0.8, 2.4] mm`（`< 0.6` 或 `> 3.0` 硬 FAIL）；磨砂/乳白亚克力 `[1.5, 5.0] mm`；不透明深色耗材禁作漫射罩 | E1_wiki_only |
| `OPT-DIFF-03` | 漫射 / 串扰 | `zone_count >= 2` 须遮光隔墙：`baffle_wall_mm >= 1.2` 且 `baffle_to_diffuser_gap_mm <= 0.3`（`> 0.8` 硬 FAIL） | E1_wiki_only |
| `OPT-DIFF-04` | 导光管 | `pipe_dia_mm >= 2.0`；`bend_radius_mm >= 2 × pipe_dia_mm`（`< 1.5×` 硬 FAIL）；`led_to_pipe_gap_mm <= 1.5`；`pipe_offset_mm <= 0.5` | E1_wiki_only |
| `OPT-DIFF-05` | 壳体 / 遮光 | 非发光接缝须声明遮光迷宫 `light_trap_seam_declared == true` | E1_wiki_only |
| `OPT-FOV-01` | 窗口 / 视场 | `window_w/h >= 2(s+t)·tan(FOV/2) + sensor_aperture + 2×align_margin`（默认 margin 0.5 mm；不足硬 FAIL） | E1_wiki_only |
| `OPT-FOV-02` | ToF / 串扰 | 盖片 `cover_gap_mm <= 2.0`（推荐 `<= 1.0`）+ `tx_rx_optical_divider` + `ir_transmissive_cover`，缺一硬 FAIL | E1_wiki_only |
| `OPT-FOV-03` | 窗口 / 杂散光 | `stray_light_shielded == true`：传感窗口不得暴露在机内 LED 杂散光下 | E1_wiki_only |
| `OPT-FOV-04` | 雷达 / 天线罩 | ±60° 锥角内无金属/碳纤/镀层；罩壁厚 `[1.0, 2.5] mm`；`radome_clearance_mm >= 3.0` | E1_wiki_only |
| `OPT-FOV-05` | 窗口 / 对准 | `window_offset_mm <= 0.5` 且 `window_protection_declared == true` | E1_wiki_only |
| `OPT-LED-01` | 电气 / 限流 | WS2812B 60 mA / SK6812 RGBW 80 mA 每珠核算：亮度折算峰值 + MCU 峰值 `<= 0.80 × supply_max_a`；须 `software_current_limit_ma > 0` | E1_wiki_only |
| `OPT-LED-02` | 电气 / 电平 | `mcu_logic_v < 0.7 × led_vdd_v` 时必须声明有效电平转换（74AHCT125 等 5 种），`"none"` 或缺失硬 FAIL | E1_wiki_only |
| `OPT-LED-03` | 电气 / 信号 | 数据首端串联电阻 `[220, 470] Ohm`；入口大电容：`> 8` 珠 `>= 470 uF`，`<= 8` 珠 `>= 220 uF` | E1_wiki_only |
| `OPT-LED-04` | 电气 / 供电 | `> 5` 珠严禁挂 MCU 3.3V LDO；`> 30` 珠或全白峰值 `> 1.5 A` 须声明多点供电注入 | E1_wiki_only |
| `OPT-LED-05` | 热 / 材料 | `led_continuous_w > 2.0` 且外壳为 PLA 时须 `thermal_mitigation_declared == true`（防 Tg 55–60 °C 软化） | E1_wiki_only |

---

## 1. 漫射匀光、混光腔与光串扰隔离红线（`OPT-DIFF-01` ~ `OPT-DIFF-05`）

### `OPT-DIFF-01`｜混光距离比：多灯珠 `>= 0.8×pitch`，单灯珠 `>= 6 mm`，防颗粒感

- **规则 ID**：`OPT-DIFF-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  for d in spec["diffusers"]:
      if d["led_count_in_zone"] <= 1:
          if d["mix_distance_mm"] < 3.0:
              raise GateFail(f'OPT-DIFF-01: {d["name"]} 单灯珠混光距 {d["mix_distance_mm"]:.1f} mm < 3.0 mm，刺眼亮斑硬 FAIL')
          if d["mix_distance_mm"] < 6.0:
              gate.warn(f'OPT-DIFF-01: {d["name"]} 单灯珠混光距 {d["mix_distance_mm"]:.1f} mm < 6.0 mm，中心热点风险')
      else:
          pitch = d["led_pitch_mm"]
          if d["mix_distance_mm"] < 0.5 * pitch:
              raise GateFail(f'OPT-DIFF-01: {d["name"]} 混光距 {d["mix_distance_mm"]:.1f} mm < 0.5×灯珠间距 {pitch:.1f} mm，斑马纹硬 FAIL')
          if d["mix_distance_mm"] < 0.8 * pitch:
              gate.warn(f'OPT-DIFF-01: {d["name"]} 混光距比 {d["mix_distance_mm"] / pitch:.2f} 落在 0.5–0.8 WARN 区')
  ```
- **物理机理**：LED 是近朗伯（Lambertian）点光源，WS2812B / SK6812 视角约 120°（半角 60°）★，在距离 h 处的光斑半径约 `h·tan(60°) ≈ 1.73h`，且照度随距离平方衰减。相邻灯珠间距为 pitch 时，要让两个光斑在漫射罩内表面充分交叠、把「亮珠—暗谷」的周期性照度调制抹平，几何上需要 h 与 pitch 同量级：`h < 0.5×pitch` 时每个珠对应一个孤立亮斑，呈现刺眼亮点与斑马纹；`h >= 0.8×pitch` 时相邻光斑重叠区照度差已收敛到肉眼难辨的程度◆。漫射片的体散射（haze）只能做「最后一层模糊」，**不能替代几何混光距离**——薄雾度磨砂片贴脸照样透出灯珠轮廓◆。单灯珠虽无斑马纹问题，但中心热点照度 ∝ 1/h²，`h < 3 mm` 时中心与边缘照度比可达数十倍，故单列 6 mm 下限◆。混光距一律取 **LED 发光面到漫射罩内壁的净距**，不含漫射壁厚。
- **典型创客踩坑反例**：60 珠/米灯带（pitch 16.7 mm）塞进内壁距灯带仅 5 mm 的打印灯罩，点亮后一条条「斑马纹」清晰可数；或单颗 5050 灯珠直贴 2 mm 厚的半透罩，中央一个刺眼亮斑四周全暗。
- **证据等级**：`E1_wiki_only`（120° 视角为数据手册直证 ★；0.8/0.5/6.0/3.0 为公共契约光学工程经验阈值 ◆）

#### 附表 A-1｜常见灯珠阵列最小混光距离速查（`h_min = 0.8 × pitch`，E1_wiki_only，◆）

| 阵列形态 | 灯珠间距 pitch | `< 0.5×pitch` 硬 FAIL 线 | `>= 0.8×pitch` 红线 | 推荐设计值 |
|---|---:|---:|---:|---|
| 24 珠灯环（节圆 Ø66，Track C 标杆） | 8.6 mm | 4.3 mm | **6.9 mm** | **10.0 mm**（≈1.16×pitch） |
| 24 珠灯环（节圆 Ø57.5，主仓卡标称） | 7.5 mm | 3.8 mm | **6.0 mm** | 8–10 mm |
| 60 珠/米灯带 | 16.7 mm | 8.3 mm | **13.3 mm** | 15–17 mm |
| 144 珠/米高密灯带 | 6.9 mm | 3.5 mm | **5.6 mm** | 7–10 mm |
| 30 珠/米灯带 | 33.3 mm | 16.7 mm | **26.7 mm** | ≥ 30 mm |
| 单灯珠 / 点光源 | — | < 3.0 mm 硬 FAIL | **≥ 6.0 mm** | 8–12 mm |

> 备注：灯环节圆直径各批次有差异（主仓 `led-ring-ws2812b-24` 标 Ø57.5，Track C 按 Ø66 保守核算），**pitch 以实物卡尺复核为准，设计时取两档中较大的红线**；灯带 pitch = 1000 / 每米珠数。混光距不足时优先加高腔体，其次才考虑换更高雾度漫射片。

### `OPT-DIFF-02`｜漫射壁厚与材质匹配：半透 PLA/PETG `[0.8, 2.4] mm`，磨砂/乳白亚克力 `[1.5, 5.0] mm`

- **规则 ID**：`OPT-DIFF-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  WALL_BANDS = {
      "translucent_pla": (0.8, 2.4),
      "translucent_petg": (0.8, 2.4),
      "frosted_pmma": (1.5, 5.0),
      "opal_pmma": (1.5, 5.0),
  }
  for d in spec["diffusers"]:
      m = d["diffuser_material"]
      if m not in WALL_BANDS:
          raise GateFail(f'OPT-DIFF-02: {d["name"]} 材质 {m} 未声明漫射/透光属性（不透明深色禁作漫射罩）')
      lo, hi = WALL_BANDS[m]
      w = d["diffuser_wall_mm"]
      if m in ("translucent_pla", "translucent_petg"):
          if w < 0.6:
              raise GateFail(f'OPT-DIFF-02: {d["name"]} 半透打印壁 {w:.1f} mm < 0.6 mm，漏光且脆弱')
          if w > 3.0:
              raise GateFail(f'OPT-DIFF-02: {d["name"]} 半透打印壁 {w:.1f} mm > 3.0 mm，严重吸光')
      else:
          if w < 1.5 or w > 5.0:
              raise GateFail(f'OPT-DIFF-02: {d["name"]} 亚克力漫射板 {w:.1f} mm 超出 [1.5, 5.0] mm')
      if not (lo <= w <= hi):
          gate.warn(f'OPT-DIFF-02: {d["name"]} 壁厚 {w:.1f} mm 落在推荐带 [{lo}, {hi}] 之外')
  ```
- **物理机理**：漫射片的透光率随壁厚按 Beer–Lambert 型指数衰减，雾度（haze，散射占比）随壁厚上升——壁厚是「亮度 ↔ 均匀度」的调节旋钮：太薄则灯珠轮廓直接透出且结构脆弱，太厚则光被吸收殆尽、灯具效率骤降◆。FDM 侧：壁厚应取喷嘴线宽整数倍（0.4 mm 喷嘴 → 0.8 = 2 圈、1.2 = 3 圈、2.4 = 6 圈），`< 0.6 mm` 只剩单圈走线，层间微孔漏光且一捏就裂；`> 3.0 mm` 半透 PLA 透光率已低到不可用◆。实测研究直证：乳白 PLA 试片比无色试片散射更强、出光更匀，且壁厚对透光率/雾度影响显著（层高影响不显著），0.8 mm 为光效—成本折中优选★（BioResources 灯罩论文）；商品半透耗材官方也明确「壁厚越厚越柔和、越薄越亮」★。亚克力侧：乳白（opal）靠体内散射粒子遮蔽灯珠，3 mm 乳白板透光率典型 ~48%★（Lasersheets 实测标称），整个 opal 家族按牌号在 30–74% 区间★（3A CRYLUX），`[1.5, 5.0] mm` 是「遮蔽力足够又不至于太暗」的创客工作带◆。**未声明漫射属性的不透明深色耗材（黑/深灰 PLA 等）透光率近零，一律禁止作漫射罩**——它们只配做遮光隔墙（OPT-DIFF-03）。
- **典型创客踩坑反例**：用花瓶模式 0.4 mm 单壁打「半透」灯罩，灯珠位置一个个透出来，运输途中还捏裂一角；或反向翻车——4 mm 实心自然色 PLA 罩，点亮后暗得像没开灯；再或拿黑色 PLA 打罩指望「透光高级感」，全黑。
- **证据等级**：`E1_wiki_only`（壁厚—透光/雾度关系与 0.8 mm 优选有公开论文直证 ★；0.6/3.0/1.5/5.0 边界为公共契约工程经验阈值 ◆）

#### 附表 A-2｜漫射材质壁厚 × 混光距离比组合速查（E1_wiki_only）

| 漫射材质 | 硬 FAIL 边界 | 推荐壁厚带 | 推荐默认值 | 典型透光率 | 多灯珠最小混光距 | 单灯珠最小混光距 |
|---|---|---|---|---|---|---|
| 半透白/自然色 PLA（`translucent_pla`） | `< 0.6` 或 `> 3.0 mm` | **0.8–2.4 mm** | **1.2 mm**（3×0.4 线宽） | 随壁厚指数降；乳白优于无色★ | `0.8×pitch` | 6.0 mm |
| 半透 PETG（`translucent_petg`） | `< 0.6` 或 `> 3.0 mm` | **0.8–2.4 mm** | 1.2 mm | 略高于同厚 PLA、更透◆ | `0.8×pitch` | 6.0 mm |
| 磨砂亚克力（`frosted_pmma`） | `< 1.5` 或 `> 5.0 mm` | **1.5–5.0 mm** | **3.0 mm** | 高（磨砂面散射为主）◆ | `0.8×pitch` | 6.0 mm |
| 乳白亚克力（`opal_pmma`） | `< 1.5` 或 `> 5.0 mm` | **1.5–5.0 mm** | **3.0 mm** | 3 mm 约 48%★；家族 30–74%★ | `0.8×pitch` | 6.0 mm |
| 不透明深色（`opaque` 等） | **任意壁厚硬 FAIL** | — | — | ≈ 0 | 禁作漫射罩 | 禁作漫射罩 |

> 使用要诀：**壁厚不能替代混光距离**。同等外观下「薄壁 + 足距」优于「厚壁 + 近贴」——前者效率高、后者暗且仍可能有热点。磨砂亚克力把磨砂面朝内（朝向 LED）散射效果更好且外表面耐刮◆；半透 PLA 打印用 100% 风扇 + 0.2–0.3 mm 层高，避免层间气泡成为随机亮点◆。

### `OPT-DIFF-03`｜多分区遮光隔墙：厚 `>= 1.2 mm`、距漫射罩内壁间隙 `<= 0.3 mm`

- **规则 ID**：`OPT-DIFF-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  for d in spec["diffusers"]:
      if d["zone_count"] >= 2:
          if not d["light_baffle_present"]:
              raise GateFail(f'OPT-DIFF-03: {d["name"]} 多分区无遮光隔墙，相邻分区串光')
          if d["baffle_wall_mm"] < 1.2:
              raise GateFail(f'OPT-DIFF-03: {d["name"]} 隔墙厚 {d["baffle_wall_mm"]:.1f} mm < 1.2 mm，薄壁透光')
          if d["baffle_to_diffuser_gap_mm"] > 0.8:
              raise GateFail(f'OPT-DIFF-03: {d["name"]} 隔墙距漫射罩 {d["baffle_to_diffuser_gap_mm"]:.1f} mm > 0.8 mm，严重串光')
          if d["baffle_to_diffuser_gap_mm"] > 0.3:
              gate.warn(f'OPT-DIFF-03: {d["name"]} 隔墙间隙 {d["baffle_to_diffuser_gap_mm"]:.1f} mm 落在 0.3–0.8 mm WARN 区')
  ```
- **物理机理**：光沿直线传播，但漫射罩内壁本身会把光「摊开」——A 区的光打到共用漫射罩内表面后向各方向散射，其中一部分横向进入 B 区正对的罩面，表现为分区边界一圈「串色晕」◆。唯一可靠的切断手段是在两区之间立一道**不透明遮光隔墙并顶到漫射罩内壁**：光要绕过去必须经历「隔墙顶面缝隙 → 罩内壁反射 → 再折回」的多跳路径，每跳都被黑色哑光面吸收大半。间隙 `<= 0.3 mm` 时绕行通道的立体角小到可忽略；`> 0.8 mm` 时缝隙已是一条可见光带◆。隔墙自身也要够厚：FDM 黑色 PLA 在 1–2 圈走线厚度下对红光仍有明显透射（薄壁黑件透光是最常被低估的坑），1.2 mm ≈ 3 圈 0.4 线宽才做到实用意义上的全遮光◆。隔墙推荐黑色哑光 PLA/PETG，顶缘可做 0.2 mm 宽的平边贴紧罩内壁。
- **典型创客踩坑反例**：双区状态灯（底部红/绿状态环 + 顶部氛围光）不立隔墙，红绿在罩内混成脏橙色，「状态」完全读不出来；或隔墙立了但顶部停在距漫射罩 2 mm 处，两区交界处一圈亮带漏光。
- **证据等级**：`E1_wiki_only`（1.2/0.3/0.8 为公共契约 FDM 光学工程经验阈值 ◆）

### `OPT-DIFF-04`｜导光管几何：管径 `>= 2 mm`、弯曲半径 `>= 2×D`、端面间隙 `<= 1.5 mm`、同轴 `<= 0.5 mm`

- **规则 ID**：`OPT-DIFF-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  for p in spec.get("light_pipes", []):
      dia = p["pipe_dia_mm"]
      if dia < 2.0:
          raise GateFail(f'OPT-DIFF-04: {p["name"]} 管径 {dia:.1f} mm < 2.0 mm，耦合与强度不足')
      if p["bend_radius_mm"] < 1.5 * dia:
          raise GateFail(f'OPT-DIFF-04: {p["name"]} 弯曲半径 {p["bend_radius_mm"]:.1f} mm < 1.5×管径，全反射破坏漏光')
      if p["bend_radius_mm"] < 2.0 * dia:
          gate.warn(f'OPT-DIFF-04: {p["name"]} 弯曲半径落在 1.5–2.0×管径 WARN 区，损耗偏高')
      if p["led_to_pipe_gap_mm"] > 1.5:
          raise GateFail(f'OPT-DIFF-04: {p["name"]} 端面距 LED {p["led_to_pipe_gap_mm"]:.1f} mm > 1.5 mm，耦合效率骤降')
      if p["pipe_offset_mm"] > 0.5:
          raise GateFail(f'OPT-DIFF-04: {p["name"]} 同轴偏移 {p["pipe_offset_mm"]:.1f} mm > 0.5 mm')
  ```
- **物理机理**：实心导光管靠全内反射（TIR）传光：PMMA 折射率 n≈1.49，对空气的临界角 θc = arcsin(1/1.49) ≈ 42°★。光线在管壁入射角大于 42° 才全反射；弯管外侧的入射角随弯曲变陡而减小，**弯曲半径小于 2×管径时外侧入射角跌破临界角，光从弯段外侧成批漏出**——Bivar 官方应用指南原文：「The minimum radius of curvature on these light pipes is twice the diameter of the pipe」★。需要急转 90° 时不要硬弯，用 45° 切角端面做棱镜反射★。端面耦合侧：LED 是 120° 宽视角光源，进入管端面的通量占比随间隙增大按立体角迅速衰减，管径应不小于 LED 发光面且两者尽量贴近，只留 ~0.5 mm 防机械碰撞★（Bivar）；同轴偏移超过管半径量级时光斑直接错位出管口◆。管径 `< 2 mm` 时既难耦合又易折断，且 FDM 壳体上对应的定位孔精度撑不住◆。直管无弯曲时 `bend_radius_mm` 填一个大数（如 999）表示无穷大。
- **典型创客踩坑反例**：Ø3 mm 亚克力棒热风枪烤弯成 R3 mm 直角，弯段整段发亮、出光端面反而暗了一半；或导光柱端面距板载 LED 3 mm 且偏轴 1 mm，面板上的「电源指示灯」白天完全看不见。
- **证据等级**：`E1_wiki_only`（2×D 弯曲半径与 ~0.5 mm 耦合间隙为 Bivar 官方设计指南直证 ★；2.0/1.5/0.5 其余边界为公共契约经验阈值 ◆）

### `OPT-DIFF-05`｜壳体接缝遮光迷宫：非发光接缝必须声明防漏光结构

- **规则 ID**：`OPT-DIFF-05`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  for d in spec["diffusers"]:
      if not d["light_trap_seam_declared"]:
          raise GateFail(f'OPT-DIFF-05: {d["name"]} 电子舱接缝/按键缝未声明遮光迷宫，夜间漏光')
  ```
- **物理机理**：漫射罩把主光路管住了，但电子舱里还有板载电源 LED、充电指示灯、WS2812B 背面漏光这些「次级光源」。直缝（two flat faces butting）对光是一条直线通道：FDM 装配面 0.1–0.3 mm 的缝在暗室里就是一圈亮线◆。遮光迷宫（light trap）的原理是让任何一条出射光线至少经历两次折转：阶梯搭接（step joint / tongue-and-groove）、内衬黑色遮光隔板、或错位双唇边，每跳都被哑光黑面吸收，两跳后可见漏光基本归零◆。按键缝同理：键帽裙边深入壳体形成搭接，而不是平面对平面留缝。声明值可以是 `step_joint` / `black_baffle_liner` / `offset_lip` 等具体结构，`false`/缺失即 FAIL——这是「设计意图核验」型规则，禁止靠运气。
- **典型创客踩坑反例**：氛围灯白天看着精致，夜里底盖直缝漏出一圈亮线外加一颗 ESP32 板载红灯的「鬼影」；按键缝正对充电 IC 指示灯，一充电按键就发光。
- **证据等级**：`E1_wiki_only`（遮光迷宫为消费电子结构通行惯例 ◆）

---

## 2. 光学传感器窗口、FOV 视场锥角与抗杂散光红线（`OPT-FOV-01` ~ `OPT-FOV-05`）

### `OPT-FOV-01`｜FOV 锥角零遮挡：开窗必须按锥角外扩，禁止按芯片尺寸直挖深孔

- **规则 ID**：`OPT-FOV-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  import math
  for w in spec["optical_windows"]:
      margin = w.get("align_margin_mm", 0.5)
      depth = w["window_standoff_mm"] + w["panel_thickness_mm"]
      need_w = 2.0 * depth * math.tan(math.radians(w["fov_h_deg"] / 2.0)) + w["sensor_aperture_mm"] + 2.0 * margin
      need_h = 2.0 * depth * math.tan(math.radians(w["fov_v_deg"] / 2.0)) + w["sensor_aperture_mm"] + 2.0 * margin
      if w["window_w_mm"] < need_w or w["window_h_mm"] < need_h:
          raise GateFail(f'OPT-FOV-01: {w["name"]} 开窗 {w["window_w_mm"]:.1f}x{w["window_h_mm"]:.1f} mm < FOV 需求 {need_w:.1f}x{need_h:.1f} mm，暗角/遮挡')
  ```
- **物理机理**：传感器视场是一个以光心为顶点、全角 FOV 的锥体。窗口内表面距光心的总深度为 `depth = window_standoff_mm + panel_thickness_mm`（空气间隙 + 面板厚，两段都要计入），锥体在该深度的截面半径为 `depth·tan(FOV/2)`。要不切掉任何视场光线，开窗宽度必须 ≥ 锥体截面直径 + 芯片/镜头有效孔径 + 两侧装配余量（默认每侧 0.5 mm）◆。按芯片尺寸直挖深孔等于给传感器戴了一根「隧道」：边缘视场光线打在孔壁上被截断，摄像头四角暗角、ToF 有效视场缩水、照度计余弦响应失真。FOV 越大、孔越深，外扩量按 tan 急剧放大——±60° 传感器的窗口系数是 25° ToF 的近 8 倍（3.464 vs 0.443）。工程上优先**把传感器尽量贴近面板**（减小 standoff），深面板用内侧沉孔/外侧 45° 倒角外扩，而不是缩小视场◆。24 GHz 毫米波是电磁波不是可见光，但 ±60° 锥角遮挡几何同样适用（材质约束另见 OPT-FOV-04）。
- **典型创客踩坑反例**：VL53L0X 前板厚 2 mm、离板 4 mm，按模块尺寸挖了个 5 mm 见方的孔——理论要 Ø7.7 mm，实测手势识别只有正对时灵；OV2640 装进 3D 打印壳按镜头座外径开孔，画面四角全黑。
- **证据等级**：`E1_wiki_only`（锥角投影为几何光学直证；各传感器 FOV 数值见附表 B ★；0.5 mm 余量为公共契约经验值 ◆）

#### 附表 B｜四类传感器窗口最小口径速查（E1_wiki_only）

**通用公式**：`W_min = 2 × (s + t) × tan(FOV/2) + a + 2m`，其中 `s` = 窗口内侧距镜片/芯片净距、`t` = 面板厚、`a` = 传感器有效孔径、`m` = 对准余量（默认 0.5 mm，`2m = 1.0 mm`）。记 `k = 2·tan(FOV/2)`，则 `W_min = k×(s+t) + a + 1.0`。

| 传感器 | FOV（全角）★ | 系数 k | 示例 s / t / a (mm) | W_min 计算 | 推荐开窗 |
|---|---|---:|---|---|---|
| VL53L0X ToF（复用主仓卡） | 25° | **0.443** | 4.0 / 2.0 / 4.0 | 0.443×6.0 + 4.0 + 1.0 = **7.66 mm** | **Ø8 mm** |
| VL53L1X ToF（本包新卡） | 27° | **0.480** | 4.0 / 2.0 / 4.9 | 0.480×6.0 + 4.9 + 1.0 = **8.78 mm** | **Ø9 mm** |
| BH1750 环境光（本包新卡） | ±60° → 120° | **3.464** | 1.0 / 1.2 / 1.0 | 3.464×2.2 + 1.0 + 1.0 = **9.62 mm** | **Ø10 mm** |
| OV2640 标准镜头（XIAO 摄像头系） | 65° | **1.274** | 2.0 / 2.0 / 8.0 | 1.274×4.0 + 8.0 + 1.0 = **14.10 mm** | **Ø15 mm** |
| OV2640 鱼眼镜头版 | 120° | **3.464** | 2.0 / 2.0 / 8.0 | 3.464×4.0 + 8.0 + 1.0 = **22.86 mm** | **Ø23 mm** |
| 24 GHz 毫米波雷达（复用主仓卡） | ±60° → 120° | **3.464** | 3.0 / 2.0 / 15.0 | 3.464×5.0 + 15.0 + 1.0 = **33.32 mm** | **≥ 34 mm 非金属窗**，或全塑封闭罩免开窗（见 OPT-FOV-04） |

> 备注：
> 1. FOV 来源：VL53L0X 25°（Seeed Wiki ★）、VL53L1X 27° 典型全角（ST 数据手册 ★，ROI 可缩至 15°）、BH1750 ±60° 半角（公共契约/方向特性 ◆）、OV2640 65°/120° 随镜头版本（模组规格 ★）、24 GHz ±60°（Seeed Wiki ★）。
> 2. 示例中的 `s/t/a` 仅为演示值，**实际设计以结构剖面实测与器件卡孔径为准**；`a` 取芯片感光面/镜头座/天线阵面的有效尺寸。
> 3. k=3.464 的宽视场传感器对深度极其敏感：s+t 每多 1 mm，窗口就要大 3.5 mm——**贴面板安装永远是最便宜的解法**；面板厚时用内侧沉孔把有效 t 减薄，孔口外侧加 45° 倒角进一步放行边缘光线。
> 4. ToF 窗口若加盖片，几何满足本条后还须过 OPT-FOV-02 的串扰三件套。

### `OPT-FOV-02`｜ToF 盖片抗发射-接收串扰：间隙 `<= 2 mm` + 发收隔断 + 红外高透材质

- **规则 ID**：`OPT-FOV-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  for w in spec["optical_windows"]:
      if w["sensor_type"] == "tof" and w["has_cover_glass"]:
          if w["cover_gap_mm"] > 2.0:
              raise GateFail(f'OPT-FOV-02: {w["name"]} 盖片间隙 {w["cover_gap_mm"]:.1f} mm > 2.0 mm，串扰光斑放大')
          if w["cover_gap_mm"] > 1.0:
              gate.warn(f'OPT-FOV-02: {w["name"]} 盖片间隙 {w["cover_gap_mm"]:.1f} mm 落在 1.0–2.0 mm WARN 区')
          if not w["tx_rx_optical_divider"]:
              raise GateFail(f'OPT-FOV-02: {w["name"]} 发射/接收腔间无光学隔离垫片，盖片内反射直灌 RX')
          if not w["ir_transmissive_cover"]:
              raise GateFail(f'OPT-FOV-02: {w["name"]} 盖片非红外高透材质（磨砂/乳白漫射片禁罩 ToF）')
  ```
- **物理机理**：VL53L0X/VL53L1X 的 940 nm 激光发射器（TX）与 SPAD 接收阵列（RX）同封装并排★。盖片每个空气-介质界面按菲涅尔反射约 4% 能量，TX 光在盖片内表面反射后横向进入 RX——这条路径的光程只有几毫米，对应「距离 ≈ 0–20 mm」的假回波，且强度远超几米外目标的真实回波，传感器输出被钉死在假近距◆。三件套缺一不可：**① 间隙压到 ≤1–2 mm**（反射光斑还没扩散开就被 RX 孔径外的隔断挡住）；**② TX/RX 腔间不透明隔断垫片**（黑色硅胶/泡棉，物理切断横向路径）；**③ 盖片对 940 nm 高透且两面光滑**（透明 PC / IR 透过亚克力 / 茶色 IR 片；磨砂或乳白漫射片会把 TX 光散射成整个盖片的面光源，隔断也救不回来）◆。ST 官方明确：**只要加了保护盖片，就必须重新做 RefSPAD 与 crosstalk 校准**★（VL53L1X 数据手册原文），软件侧要把盖片串扰校准确认列入装配流程。茶色/深色 IR 盖片虽损失少量信号，但能同时遮蔽机内可见光杂散（配合 OPT-FOV-03），是氛围灯类产品的推荐选择◆。
- **典型创客踩坑反例**：给 VL53L0X 罩了一块 3 mm 磨砂亚克力「保护窗」，无论手在哪都永远输出 ~20 mm；或盖片离芯片 4 mm、无隔断，读数在 30–80 mm 间乱跳，误以为芯片坏了。
- **证据等级**：`E1_wiki_only`（加盖片必须串扰校准为 ST 数据手册直证 ★；2.0/1.0 mm 与三件套为公共契约 + 行业惯例 ◆）

### `OPT-FOV-03`｜摄像头/光敏窗口防杂散光：不得暴露在机内 LED 直射下

- **规则 ID**：`OPT-FOV-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  for w in spec["optical_windows"]:
      if w["sensor_type"] in ("camera", "ambient_light", "tof", "pir"):
          if not w["stray_light_shielded"]:
              raise GateFail(f'OPT-FOV-03: {w["name"]} 窗口未遮蔽机内 LED/氛围灯杂散光')
  ```
- **物理机理**：氛围灯类产品里，传感器和光源同住一个壳体，机内杂散光路径比外部目标信号短得多、强得多。BH1750 光谱响应近似人眼★，对自家 WS2812B 的可见光全盘接收——若环境光窗口能「看见」机内灯环，自动调光就构成正反馈振荡：灯亮 → 读数高 → 调暗 → 读数低 → 调亮，表现为整灯呼吸式抽搐◆。摄像头窗口被机内灯照射会在镜头/盖片间产生鬼影与眩光幕，ToF 虽用 940 nm 窄带滤光★但强可见光仍抬高噪声底，PIR 则会被灯珠热源的热辐射漂移误触发◆。结构解法：传感窗口周边立黑色哑光遮光环/隔墙，把「机内光源 → 窗口」的直视路径切掉；镜头窗内壁做黑色哑光或消光阶梯（同 OPT-DIFF-05 的迷宫思路），禁止亮色/光滑内壁把光反射进镜头◆。软件侧可辅以「读照度时短暂熄灯采样」，但结构遮蔽是硬要求，软件补偿不能替代声明。
- **典型创客踩坑反例**：BH1750 开窗正对灯环背面，AUTO_DIM 模式整灯 2 秒周期抽搐；摄像头夜拍画面中央一团光晕，拆机发现是壳内电源指示灯经窗口内壁反射进镜头。
- **证据等级**：`E1_wiki_only`（BH1750 光谱响应与 VL53L1X 滤光为数据手册直证 ★；遮光环/消光内壁为光学结构通行惯例 ◆）

### `OPT-FOV-04`｜24 GHz 雷达天线罩：±60° 无金属、壁厚 `[1.0, 2.5] mm`、净空 `>= 3 mm`

- **规则 ID**：`OPT-FOV-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  for w in spec["optical_windows"]:
      if w["sensor_type"] == "mmwave_radar":
          if w["metal_in_radar_fov"]:
              raise GateFail(f'OPT-FOV-04: {w["name"]} ±60° 锥角内存在金属/碳纤/镀层遮挡')
          t = w["radome_wall_mm"]
          if t < 1.0 or t > 2.5:
              raise GateFail(f'OPT-FOV-04: {w["name"]} 天线罩壁厚 {t:.1f} mm 超出 [1.0, 2.5] mm')
          if w["radome_clearance_mm"] < 3.0:
              raise GateFail(f'OPT-FOV-04: {w["name"]} 天线距壳体净空 {w["radome_clearance_mm"]:.1f} mm < 3.0 mm')
  ```
- **物理机理**：24 GHz 电磁波波长约 12.5 mm，金属表面对它是全反射镜——天线正前方的金属螺丝、铜柱、PCB 铺铜既是遮挡体又是强假目标（静止杂波），会持续报「有人」◆。碳纤维耗材导电、金属粉/珠光耗材含金属 flakes，同样衰减/反射毫米波，一律禁止入锥角★（主仓 `mmwave-24ghz-xiao` 卡明示：可穿透非金属塑料/木质外壳免开视窗，但天线正前方严禁金属与碳纤）。塑料罩的损耗随壁厚与介电常数呈周期性干涉：壁厚接近介质内半波长整数倍时反射最小，1.0–2.5 mm PLA/PETG 是 24 GHz 下低损耗且结构可行的经验窗口◆（过薄强度不足、过厚落入高反射区且吸收增大）。天线近场区的介质负载会改变阵列阻抗匹配与波束形状，`>= 3 mm` 净空把罩体推出最敏感的近场耦合区◆。与光学传感器不同：**雷达可以不开窗**，用满足本条的全塑封闭罩即可，此时 `window_w/h` 按 OPT-FOV-01 的锥角公式核验罩面有效区域。
- **典型创客踩坑反例**：用碳纤纹 PLA 打「高级感」外壳，雷达检测距离从 6 m 掉到 2 m；天线正前方 10 mm 处一颗 M3 金属螺柱，APP 里 24 小时显示「有人静止」。
- **证据等级**：`E1_wiki_only`（非金属可穿透与禁金属/碳纤为 Seeed Wiki/主仓卡直证 ★；1.0/2.5/3.0 为公共契约射频结构经验阈值 ◆）

### `OPT-FOV-05`｜窗口同轴对准 `<= 0.5 mm` + 防尘/可清洁保护策略声明

- **规则 ID**：`OPT-FOV-05`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  for w in spec["optical_windows"]:
      if w["window_offset_mm"] > 0.5:
          raise GateFail(f'OPT-FOV-05: {w["name"]} 光学中心与窗口同轴偏差 {w["window_offset_mm"]:.2f} mm > 0.5 mm')
      if not w["window_protection_declared"]:
          raise GateFail(f'OPT-FOV-05: {w["name"]} 未声明窗口防尘/可清洁保护策略')
  ```
- **物理机理**：OPT-FOV-01 的开窗余量默认每侧只有 0.5 mm——同轴偏差一旦超过 0.5 mm，等于把一侧余量吃光、另一侧翻倍，FOV 边缘光线开始单侧被切，视场变成不对称的「斜视」◆。ToF 的有效测距区还会整体平移，手势区域与实际窗口错位。0.5 mm 上限对应 FDM 孔位 + 模块装配公差的可达精度，模块定位必须靠止口/定位柱而不是「目测热熔胶」◆。防尘侧：ToF 盖片积灰等效于增加一层散射串扰源（读数漂移、近距假回波），摄像头积灰直接成像黑斑，BH1750 积灰照度读数系统性偏低导致调光偏亮◆。必须显式声明保护策略：可擦拭平面窗（外表面齐平/微凹便于清洁）、可更换盖片、凹入式防尘檐、或疏尘涂层等；`false`/缺失即 FAIL。策略是设计意图核验，与 OPT-DIFF-05 同类。
- **典型创客踩坑反例**：ToF 模块热熔胶随手固定，窗口偏轴 1.5 mm，挥手识别区整体偏到窗口左侧一半失效；桌面灯用了半年 BH1750 窗口积灰，AUTO_DIM 把灯越调越亮。
- **证据等级**：`E1_wiki_only`（0.5 mm 为公共契约 FDM 装配经验阈值 ◆；防尘策略为消费电子光学窗口通行惯例 ◆）

---

## 3. WS2812B/可编程 LED 电气安全、电平匹配与热保护红线（`OPT-LED-01` ~ `OPT-LED-05`）

### `OPT-LED-01`｜全白峰值电流核算 + 软件亮度限流钳位：总峰值 `<= 0.80 × supply_max_a`

- **规则 ID**：`OPT-LED-01`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  p = spec["led_system"]
  per_ma = p.get("per_led_max_ma", 80.0 if p["led_type"] == "sk6812_rgbw" else 60.0)
  i_led_a = p["led_count"] * per_ma * (p["max_brightness_pct"] / 100.0) / 1000.0
  i_peak_a = i_led_a + p["mcu_peak_a"]
  if p["software_current_limit_ma"] <= 0:
      raise GateFail('OPT-LED-01: 未声明软件限流 software_current_limit_ma > 0')
  if i_peak_a > 0.80 * p["supply_max_a"]:
      raise GateFail(f'OPT-LED-01: 峰值 {i_peak_a:.2f} A > 0.80×供电上限 {p["supply_max_a"]:.2f} A')
  ```
- **物理机理**：WS2812B 每珠 R/G/B 三通道各 ~20 mA，全白峰值 60 mA★（主仓 `led-ws2812b-5050` 卡同值）；SK6812 RGBW 多一个独立白光通道，按 4×20 mA = **80 mA/珠**核算◆（公共契约值；W 通道分档 WS 2700–3000K / NW 4000–4500K / BW 6000–7000K★）。灯珠是 PWM 恒流驱动，平均电流近似随亮度占空比线性折算，所以**软件亮度上限就是最便宜的硬件限流器**：24 珠 WS2812B 钳位 50% → 24×60×0.5 = 0.72 A，加 XIAO ESP32S3 峰值 0.35 A★ = 1.07 A ≤ 0.80×2 A = 1.6 A，5V/2A USB-C 供电成立（Track C 标杆同款核算）。80% 裕量覆盖 USB 线阻/接口接触电阻压降、适配器标称虚高与 PWM 同步开关的 µs 级瞬态◆。`software_current_limit_ma` 必须显式声明为正值（FastLED `setMaxPowerInVoltsAndMilliamps` / Adafruit_NeoPixel 亮度钳位 / WLED ABL 均可），「用户不会开满亮度」不是工程保障。
- **典型创客踩坑反例**：60 珠灯带不设限流挂 2 A 充电头，全白动画一跑 3.6 A 需求直接把 5V 拉塌，ESP32 brownout 重启循环，灯带闪成迪厅；换 SK6812 RGBW 后按 60 mA 老经验核算，白光通道一开预算超 25%。
- **证据等级**：`E1_wiki_only`（60 mA/珠与 XIAO 峰值为主仓卡/数据手册直证 ★；80 mA/珠与 0.80 裕量为公共契约核算值 ◆）

### `OPT-LED-02`｜3.3V MCU → 5V 灯带逻辑电平匹配：`V_IH >= 0.7×VDD`，不满足必须电平转换

- **规则 ID**：`OPT-LED-02`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  p = spec["led_system"]
  VALID_SHIFTERS = {"74ahct125", "74hct1g125", "sacrificial_diode_pixel", "led_vdd_4v5", "mosfet_fast_shifter"}
  if p["mcu_logic_v"] < 0.7 * p["led_vdd_v"]:
      shifter = p.get("level_shifter", "none")
      if shifter not in VALID_SHIFTERS:
          raise GateFail(f'OPT-LED-02: {p["mcu_logic_v"]:.1f}V 逻辑 < 0.7×{p["led_vdd_v"]:.1f}V VDD 且电平转换方案非法（{shifter}）')
  ```
- **物理机理**：WS2812B 数据手册 DIN 高电平阈值 `V_IH = 0.7×VDD`★：5V 供电时要 3.5 V，而 ESP32 系 GPIO 只输出 3.3 V——差 0.2 V 在室温、单珠、短线时「碰巧能跑」，但温度漂移、批次差异、级联整形后立刻随机乱闪、首珠变绿◆。SK6812RGBW 同样：`V_IH = 3.4 V @ VDD=5.0 V`★（约 0.68×VDD），3.3 V 逻辑没有可靠裕量。**首选方案 74AHCT125**：AHCT 家族是 TTL 输入阈值，`V_IH(min) = 2.0 V`★，3.3 V 输入有 1.3 V 裕量；VCC=5V 时输出满摆幅到 5V；传播延迟 ≤6.5 ns @15 pF★，对 800 kHz NRZ（位宽 1.25 µs）快到可忽略。**严禁用 74HC125 冒充**：HC 是 CMOS 阈值 `0.7×VCC = 3.5 V`，3.3 V 输入同样不被识别，症状与直连一模一样◆。备选合法方案：`74hct1g125`（单路小封装）、`sacrificial_diode_pixel`（首珠 VDD 串 1N4148 降到 ~4.4 V，V_IH 变 3.08 V，首珠作电平牺牲位——主仓 WS2812B 卡即此思路★）、`led_vdd_4v5`（整带 4.5 V 供电，V_IH=3.15 V）、`mosfet_fast_shifter`（BSS138 类双向快管，须核上升沿）。`"none"` 或缺失一律硬 FAIL。
- **典型创客踩坑反例**：ESP32 直连 5V WS2812B，桌面调试正常，装壳后温度上来首珠恒绿、后面乱闪；买了「电平转换模块」实为 74HC125，换上去症状纹丝不动，怀疑人生。
- **证据等级**：`E1_wiki_only`（0.7×VDD、3.4 V、TTL 2.0 V、6.5 ns 均为原厂数据手册直证 ★；方案集合为公共契约 ◆）

#### 附表 C｜Seeed XIAO ESP32S3 + 74AHCT125 驱动 5V WS2812B 推荐引脚与电路拓扑（E1_wiki_only）

| 功能 | XIAO 引脚 | 芯片 GPIO | 说明 |
|---|---|---|---|
| LED 数据（经 74AHCT125） | **D10** | **GPIO9** | 推荐默认；备选 D0=GPIO1 / D1=GPIO2 |
| I2C SDA（VL53L0X + BH1750 共总线） | D4 | GPIO5 | 默认 SDA；VL53L0X 0x29 + BH1750 0x23 无冲突★ |
| I2C SCL | D5 | GPIO6 | 默认 SCL |
| 自由扩展 | D3 / D8 / D9 | GPIO4 / 7 / 8 | ToF XSHUT、PIR 输入、按键等 |
| **保留 Strapping** | **D2** | **GPIO3** | **不外加上下拉、不作数据输出**★ |
| **保留 UART0** | **D6/D7** | **GPIO43/44** | 串口日志/下载生命线，禁占★ |
| 保留原生 USB | —（不在排针） | GPIO19/20 | USB D-/D+，自定义载板勿挪用★ |

**电路拓扑（DIP-14 SN74AHCT125N，'125 标准引脚号）**：

```text
                 +5V（独立 USB-C 供电，非 MCU 3.3V LDO）
                  │
     ┌────────────┼──────────────────────┐
     │            │                      │
  XIAO 5V 脚   VCC(14)──0.1uF──GND    470uF 电解（近灯带入口）
     │            │                      │
 XIAO ESP32S3  SN74AHCT125N          WS2812B 灯带 5V
 D10=GPIO9 ──> 1A(2)    1Y(3) ──> 330Ω ──> 首珠 DIN
 （3.3V 逻辑）  1OE(1) ──> GND（低电平使能）
               未用 2A/3A/4A(5/9/12) ──> GND
               未用 2OE/3OE/4OE(4/10/13) ──> VCC
               GND(7) ──> 公共地
 星形接地：XIAO GND、74AHCT125 GND、灯带 GND 各自回电源入口一点汇合
```

> **注意事项**：
> 1. TI 官方要求：未用通道的输入必须终止（A 接地、OE 接 VCC 禁用），悬空 CMOS 输入会自激振荡★；VCC 就近 0.1 uF 陶瓷退耦。
> 2. 330 Ω 串联阻尼电阻放在 **74AHCT125 输出与首珠 DIN 之间**（OPT-LED-03 的 `[220, 470] Ω` 带内），470 uF 大电容放灯带电源入口（>8 珠档）。
> 3. 若叠插 24 GHz 雷达（主仓卡官方占用 D2/D3 软串口），LED 数据必须用 D10，I2C D4/D5 不受影响；D2 此时按官方参考设计使用，禁止再外加上下拉。
> 4. Strapping 全表（S3：GPIO0/3/45/46）：GPIO0/45/46 未引到 XIAO 排针，自定义载板不得挪用★；D2=GPIO3 上电瞬间被外设拉低会影响启动模式，故 LED 数据绝不用 D2。
> 5. 74AHCT125 输出高电平 ≈5V，直驱 3.3V 器件（如把 I2C 也「顺便」过一遍转换）会反灌损坏——本芯片只用于 3.3V→5V 单向灯带数据线。

### `OPT-LED-03`｜数据线串联阻尼电阻 `[220, 470] Ω` + 电源入口大电容（>8 珠 470 uF / ≤8 珠 220 uF）

- **规则 ID**：`OPT-LED-03`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  p = spec["led_system"]
  r = p.get("data_series_resistor_ohm", 0)
  if r < 220 or r > 470:
      raise GateFail(f'OPT-LED-03: 数据串联电阻 {r} Ohm 超出 [220, 470]（缺失/0 同样 FAIL）')
  need_cap_uf = 470.0 if p["led_count"] > 8 else 220.0
  if p["bulk_cap_uf"] < need_cap_uf:
      raise GateFail(f'OPT-LED-03: 入口大电容 {p["bulk_cap_uf"]:.0f} uF < 需求 {need_cap_uf:.0f} uF')
  ```
- **物理机理**：数据线是一段阻抗失配的传输线：驱动器输出阻抗几十欧、导线特征阻抗上百欧、首珠 DIN 是高阻 CMOS 输入，阶跃沿在两端来回反射形成振铃与过冲，超过 `VDD+0.5 V` 绝对最大值即打伤首珠输入级★（SK6812RGBW 绝对最大额定：VIN ≤ VDD+0.5 V）。在驱动端串 220–470 Ω 与 DIN 输入电容构成 RC 阻尼，把沿放缓到既能吸收振铃、又远快于 800 kHz 位宽的量级◆。电源侧：整带上千个 PWM 通道近似同步开关，灯带在 µs 沿上抽取安培级电流阶跃，供电线寄生电感来不及供给，5V 轨瞬态塌陷会让灯珠内部逻辑复位、颜色错乱◆。入口就近并联大电解（>8 珠 ≥470 uF、≤8 珠 ≥220 uF◆）供给瞬态电荷，配合每珠自带的小电容形成分级储能。Adafruit NeoPixel 通行指南同样要求数据线串阻 + 入口大电容★（其推荐 300–500 Ω / 1000 uF，本契约取 220–470 Ω / 470 uF 为创客工作带）。
- **典型创客踩坑反例**：热插拔灯带数据线，没串阻的首珠 DIN 被打坏，整条带从第一颗起全乱；无入口电容，全白↔全黑切换瞬间 MCU 复位、灯带颜色集体跳变。
- **证据等级**：`E1_wiki_only`（VIN 绝对最大额定为数据手册直证 ★；220/470/470 uF/220 uF 为公共契约工程阈值 ◆，与 Adafruit 通行实践同向）

### `OPT-LED-04`｜供电注入与 MCU LDO 隔离：>5 珠禁挂 3.3V LDO，>30 珠或 >1.5 A 须多点注入

- **规则 ID**：`OPT-LED-04`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  p = spec["led_system"]
  per_ma = p.get("per_led_max_ma", 80.0 if p["led_type"] == "sk6812_rgbw" else 60.0)
  i_full_a = p["led_count"] * per_ma / 1000.0   # 全白峰值，不按亮度折算：布线须承受软件失效
  if p["led_count"] > 5 and p["led_on_mcu_3v3_ldo"]:
      raise GateFail('OPT-LED-04: >5 珠挂在 MCU 3.3V LDO 下游，必拉塌电压')
  if (p["led_count"] > 30 or i_full_a > 1.5) and not p["power_injection_declared"]:
      raise GateFail('OPT-LED-04: >30 珠或全白峰值 >1.5 A 未声明多点供电注入')
  ```
- **物理机理**：开发板 3.3V LDO 额定通常仅 300–500 mA 且要优先保 MCU，而 WS2812B 正常工作电压下限约 3.5–4.4 V◆——3.3V 轨既供不起电流也不够电压，>5 珠挂 LDO 是双重错误：亮度昏暗偏色 + 峰值把 MCU 拉复位。灯带 FPC 铜箔薄（等效每米数百毫欧量级◆），电流沿途压降累积：60 珠全白 3.6 A 从单端注入，尾部电压可掉到 4 V 以下，蓝/绿芯片正向压降高先「饿死」，尾部整体偏红黄◆。多点注入（首尾双端、或每 1–2 m 中间补电）把单段电流路径砍半以上，压降按平方改善。**注入判定按全白峰值而不按软件亮度折算**——布线是硬件，必须承受固件跑飞/限流失效的最坏情况◆。注入线与主线同径、共地良好，避免地电位差反过来调制数据参考电平。
- **典型创客踩坑反例**：24 珠灯环从 XIAO 的 3V3 引脚取电，全白瞬间整机重启；2 m 60 珠灯带单端供电，渐变动画里尾部永远比头部黄一截，被当成「灯珠色差」。
- **证据等级**：`E1_wiki_only`（LDO 电流与灯珠电压范围为主仓卡/数据手册直证 ★；5/30/1.5 A 为公共契约工程阈值 ◆）

### `OPT-LED-05`｜漫射腔热负荷与 PLA 耐温：持续 >2 W 且 PLA 腔必须声明散热对策

- **规则 ID**：`OPT-LED-05`
- **硬阈值（可写进 Python if 语句）**：
  ```python
  p = spec["led_system"]
  if p["led_continuous_w"] > 2.0 and p["enclosure_material"] == "pla":
      if not p["thermal_mitigation_declared"]:
          raise GateFail('OPT-LED-05: >2 W 持续热负荷 + PLA 腔体未声明散热/换材，软化变形风险')
  ```
- **物理机理**：LED 电光转换效率只有 ~20–30%，其余 70–80% 电功率全部变成热◆；密闭漫射腔既挡光又挡对流，腔内温升 ΔT ≈ P×R_th，小型 3D 打印密闭腔的自然散热热阻在 15–25 °C/W 量级◆——2 W 持续即 30–50 °C 温升，叠加室温 25 °C 后腔壁 55–75 °C，正好越过 PLA 玻璃化转变温度 Tg 55–60 °C★（Snapmaker 半透 PLA 标称 Tg 60 °C）。越过 Tg 后 PLA 从玻璃态进入高弹态，承载自重都会蠕变：漫射罩口部椭圆化、灯环支架下沉、卡扣松脱，且是**不可逆**变形◆。合法对策（声明其一即可）：底座+顶部对流孔形成烟囱风道、灯板贴金属基板/散热片导热出壳、改用 PETG（Tg ~80 °C）/PC/PMMA 耐热材料、或软件把持续功率压到 ≤2 W（峰值动画不在此列，按持续热负荷核算）。注意 PMMA 漫射板自身耐温 ~80 °C★，但把它嵌在 PLA 框里时短板仍是 PLA 框。
- **典型创客踩坑反例**：高密度灯带塞进密闭 PLA 光柱满功率长亮，一小时后罩体上口软化塌成椭圆；夏天车内（仪表台 >60 °C）放的 PLA 氛围灯直接「融化雕塑」。
- **证据等级**：`E1_wiki_only`（PLA Tg 为耗材厂商直证 ★；2.0 W 与热阻量级为公共契约热设计经验 ◆）

---

## 4. 与 Track B / Track C 的对接说明

- **Track B（`optics_gate.py`）**：本文件 15 段 `if` 代码块的字段名与 `optics-spec.json` 契约一一对应，可直接移植；`GateFail` / `gate.warn` 为门禁脚本的异常与告警接口。缺失关键字段时按公共契约报 FAIL/WARN，禁止静默 PASS。`led_count_in_zone <= 1` 走单灯珠分支；`light_pipes` 为空列表时跳过 OPT-DIFF-04；`sensor_type != "mmwave_radar"` 时 OPT-FOV-04 记 N/A（不得静默 PASS 成「已检查」）。
- **Track C（标杆项目 `09-ambient-presence-status-lamp`）**：24 珠 WS2812B 灯环 + 混光距 10.0 mm（≥0.8×8.6）+ 半透 PLA 壁 1.2 mm + 双区黑隔墙 1.6 mm/间隙 0.2 mm + 底座阶梯遮光迷宫 + Ø3 mm 导光柱（R8 ≥ 2×3、端面隙 ≤1.5 mm）+ VL53L0X 25° 窗口（IR 盖片隙 1.0 mm + 发收隔断 + 杂散遮蔽）+ BH1750 ±60° 顶窗 + 74AHCT125 电平转换 + 330 Ω + 470 uF + 亮度钳位 50%（1.07 A ≤ 1.6 A）+ 底座对流孔，即为 15/15 全绿的参考参数组（雷达规则可经可选 24 GHz 扩展位覆盖或明确 N/A）。
- **器件卡证据晋级**：8 张新卡当前均为 `E1_wiki_only`，结构一律开放式 / 可调公差 + 压环 / 垫圈；实物卡尺复测后按 RESEARCH-PROTOCOL Step 5 回写晋级，严禁提前标注 E2/E3。
- **主要一手来源**：ST VL53L1X 数据手册（4 m / 27° / 940 nm / 盖片串扰校准）、TI SN74AHCT125 数据手册（TTL V_IH 2.0 V / tPD 6.5 ns / 未用输入终止）、ROHM BH1750FVI 数据手册（1–65535 lx / 人眼响应 / 光学窗口补偿）、SK6812RGBW 规格书（V_IH 3.4 V@5V / W 分档 2700–3000K、4000–4500K）、Bivar Illumination Application Guide（弯曲半径 2×D / 耦合隙 ~0.5 mm / TIR 42°）、Seeed Wiki（VL53L0X 25° / 24 GHz ±60° 禁金属）、BioResources PLA 灯罩光学论文（壁厚—透光/雾度、0.8 mm 优选）、Lasersheets 3 mm opal PMMA（48% 透光）、Snapmaker 半透 PLA（Tg 60 °C）、AM312 芯片手册与 TinyTronics 模块页（<100° 锥角 / 2.7–12 V 模块）。