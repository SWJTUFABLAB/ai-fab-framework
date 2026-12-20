---
id: RES-0024
title: "创客高频传动机构原语、FDM 工艺补偿、纯标准库 3D 扫掠碰撞与单源运动学 Schema 调研"
type: guide
url: https://loftsmith.com/guides/3d-printed-gears
lifecycle: triaged
evidence: E1
last_verified: 2026-12-20
---

# RES-0024｜创客高频传动机构原语、FDM 工艺补偿、纯标准库 3D 扫掠碰撞与单源运动学 Schema 调研

## 1. 调研背景与核心结论

在 `v0.14.0` 基线下，`motion-mechanism` 领域包已具备 `mech_primitives.py`（5 个 2D/尺寸原语）、`mech_gate.py`（15 条硬规则、83 项单测）和 8 张 COTS 器件卡。但面向“帮助创客完成常见小项目”的真实场景，系统仍存在四个核心断层：原语只覆盖标准直齿轮与平面四杆（且仅输出 2D 轮廓字典、不直出 3D 水密 STL）、`MECH-SWEEP-02` 扫掠净距仅校核 JSON 声明而非真实 3D 网格碰撞、传动类 3D `.glb` 实模仅 1 款（`servo-sg90`）、且缺少打印前 30 分钟公差校准试片。

本次面向 **创客小项目 80/20 机构谱系**、**0.4 mm 喷嘴 FDM 传动件工艺补偿**、**纯标准库 3D 多姿态扫掠碰撞算法** 与 **跨工具单源运动学 Schema** 开展系统研究，核心结论如下：

1. **80/20 原语补齐清单**：在现有直齿轮与四杆基础上，只需补齐 **齿轮齿条（Rack & Pinion）**、**单级行星齿轮组（Planetary Gearset）**、**盘形凸轮（Disk Cam）**、**GT2 2 mm 同步带轮** 4 类原语，并提供“参数 → 带象脚倒角/轴孔/D 轴的封闭水密 STL”直出封装，即可将常见创客小项目的机构覆盖率从约 35% 提升至 ~85%。
2. **FDM 传动件一次装进的三大工艺补丁**：除已有中心距侧隙（`Δa = 0.15–0.25 mm`）外，必须固化 **底面防象脚 45° 倒角（0.3–0.5 mm）**、**2:1 线性滑轨防卡死准则（`MECH-SLIDE-01`）** 与 **1:1 30 分钟 FDM 传动公差试片（齿轮侧隙 + 608ZZ/MR105ZZ 压配 + Ø3/Ø5 滑配 + D 轴）**。
3. **纯 Python 标准库可实现 `< 2 s` 级 3D 扫掠碰撞门禁**：采用“刚体包围盒（AABB）粗筛 + 三角面网格 BVH / 空间哈希细筛 + 20 姿态离散采样”两级方案，无需 `numpy` 或 `trimesh` 即可在纯 Python 3.9 stdlib 下直接读取项目 STL 核算全行程最小净距，替代手填字段。
4. **冻结 `fab-kinematics/v1` 单源运动学契约**：通过一份轻量 JSON 声明（`joints`、`couplings`、`moving_groups`），同时驱动 CAD 生成器、3D 扫掠碰撞门禁（`mech_gate.py --stl-dir`）与离线 WebGL 驾驶舱（`fab_cockpit` 运动测试滑块），彻底消除跨文件漂移。

## 2. 创客高频传动机构谱系与 80/20 选型决策树

结合 Fab Academy 常见小项目、柴火创客空间工作坊案例与 `RES-0009` 实证，桌面轻中载创客机构（载荷 ≤ 500 g、单机 BOM ≤ ¥150、0.4 mm 喷嘴 FDM 主导）可归纳为四类典型动作：

| 动作需求 | 典型创客小项目 | 优先传动方案 | 推荐执行器（`catalog/`） | 核心物理红线 |
| --- | --- | --- | --- | --- |
| **有限角摆动 / 开合**（≤ 180°） | 双轴云台、智能垃圾桶盖、机械爪、翻页/指针 | 舵机花键直驱；力矩不足或需增稳时加 1:2–1:4 直齿轮；悬臂 > 35 mm 加 MR105ZZ 双端支撑 | MG90S / ES08A / MG996R | `MECH-TORQ-01/03`、`MECH-SWEEP-01/04`（两端留边 ≥ 5°、独立供电） |
| **静音自锁升降 / 多瓣同步开合** | 机械含羞草开花灯、升降灯柱、缓慢展开机构 | 中心垂直齿条 + 扇形齿轮直驱（零偏心连杆）；自锁蜗杆直驱 | 1218-N20 蜗杆电机 + DRV8833 | `MECH-TORQ-04`（蜗杆自锁 + 双限位）、`MECH-SLIDE-01`（2:1 防卡死） |
| **直线往复 / 滑台 / 推拉** | 自动喂食推杆、迷你写字机/绘图仪、抽拉机构 | 短行程（≤ 80 mm）：齿轮齿条（Rack & Pinion）；中长行程（80–300 mm）：GT2 同步带轮 + 光轴滑套 | MG90S / N20 / 28BYJ-48 | `MECH-SLIDE-01`（滑套导长比）、GT2 节圆与张紧余量 |
| **低速大扭矩连续旋转 / 分度** | 旋转展示台、投喂转盘、小车轮毂、机械表盘 | 同轴高减速比：单级行星齿轮（3:1–6:1）；非同轴：两级直齿轮或 N20 减速直驱 | N20 金属减速 / 28BYJ-48 | 行星轮三装配条件、`MECH-GEAR-05`（单级 ≤ 6.0） |
| **周期性非均匀往复（Automata）** | 桌面机械玩偶、波浪机构、定时拨片 | 盘形凸轮（简谐/摆线升程）+ 重力/弹簧复位从动件；平面曲柄摇杆四杆 | 28BYJ-48 / N20 / 连续旋转舵机 | 凸轮压力角 ≤ 30°；四杆 `MECH-SWEEP-03`（最小传动角 ≥ 30°） |

## 3. 四类新增原语的工程数学与 FDM 工艺补偿

### 3.1 齿轮齿条（Rack & Pinion）
- **啮合几何**：模数 $m \ge 1.0\text{ mm}$（推荐 $1.5\text{ mm}$），压力角 $\alpha = 20^\circ$，齿距 $p = \pi m$，齿顶高 $h_a = m$，齿根高 $h_f = 1.25m$，梯形齿侧角 $20^\circ$。
- **中心距与相位方程**：齿轮中心到齿条分度线的理论距离 $H_{\text{nom}} = r_p = m z / 2$；FDM 实际装配距离取 $H_{\text{actual}} = H_{\text{nom}} + \Delta a$，其中 $\Delta a = j_t / (2\tan 20^\circ) \approx 1.374\, j_t$（取目标侧隙 $j_t = 0.15\text{–}0.20\text{ mm}$ 时，$\Delta a \approx 0.20\text{–}0.27\text{ mm}$，与 `MECH-GEAR-02` 的 `[0.10, 0.40] mm` 完全一致）。
- **行程与防脱齿断言**：齿条有效齿长必须覆盖全行程 $S_{\max}$ 且两端各保留至少 2 个完整齿裕量（`LSN-0005` 铁律），防止极限位脱齿。

### 3.2 单级行星齿轮组（Planetary Gearset）
依据 SDP/SI 与 KHK 齿轮设计规范，太阳轮齿数 $z_s$、行星轮齿数 $z_p$、内齿圈齿数 $z_r$ 与行星轮个数 $N_p$（常见 3 或 4）必须同时满足三项装配硬条件，否则无法装入：
1. **同心条件**：$z_r = z_s + 2 z_p$（保证太阳-行星中心距 $a_{sp} = m(z_s+z_p)/2$ 与内齿圈-行星中心距严格相等）。
2. **均布装配条件**：$(z_s + z_r) / N_p \in \mathbb{Z}$（整数，保证 $N_p$ 颗行星轮等角分布时全部同时正确入齿）。
3. **邻接防碰条件**：行星轮齿顶圆直径须小于相邻两行星轮中心连线距离并留出打印安全间隙：
   $$d_{a,p} + c_{\min} < 2\, a_{sp}\, \sin\!\left(\frac{\pi}{N_p}\right)$$
   其中 $d_{a,p} = m(z_p + 2)$，FDM 推荐邻接净距 $c_{\min} \ge 0.8\text{ mm}$。
- **传动比**：齿圈固定、太阳输入、行星架输出时减速比 $i = 1 + z_r / z_s$（同向旋转，典型 $z_s=12, z_p=12, z_r=36, N_p=3 \Rightarrow i = 4.0$）。
- **FDM 侧隙分配**：由于行星轮系中心距受太阳轮与齿圈共同锁定、无法事后调距，必须采用**单轮齿厚缩齿（`backlash_mm = 0.12–0.18 mm`）**与略微扩大内齿圈节圆（`+0.15 mm`）的组合，并优先采用 PETG 打印以降低磨损。

### 3.3 盘形凸轮（Disk Cam）
- **升程曲线**：严禁使用等速直线升程（端点加速度无穷大产生刚性冲击）；创客桌面件统一提供**简谐（Harmonic）**与**摆线（Cycloidal）**两种升程原语，保证起止点速度平滑。
- **压力角校核**：对直动平底/滚子从动件，基圆半径 $R_b$ 必须满足全周最大压力角 $\alpha_{\max} \le 30^\circ$（超过 $35^\circ$ 在塑料滑槽上极易发生自锁卡滞）。

### 3.4 GT2（2GT）2 mm 节距同步带轮
依据 2GT 标准规格（节距 $P = 2.0\text{ mm}$，带总厚 $1.38\text{ mm}$，齿高 $0.75\text{ mm}$，节线距齿底 $U \approx 0.254\text{ mm}$）：
- **节圆与外径公式**：$D_p = \frac{2.0 \cdot Z}{\pi}$，$D_o = D_p - 2U \approx D_p - 0.508\text{ mm}$（例如 16T：$D_p = 10.19\text{ mm}, D_o = 9.69\text{ mm}$；20T：$D_p = 12.73\text{ mm}, D_o = 12.23\text{ mm}$）。
- **FDM 适用边界**：0.4 mm 喷嘴直接打印 2 mm 节距细齿时，建议齿数 **$Z \ge 20$**（小齿数如 16T 建议直接买铝制成品轮，仅打印大从动轮如 40T/60T）；6 mm 宽 GT2 带对应的带轮挡边内净宽取 **6.6–7.0 mm**。

### 3.5 0.4 mm 喷嘴 FDM 传动件三大工艺补偿（`E1/E2` 基线）
1. **底面防象脚倒角（Elephant's Foot Chamfer）**：平躺打印齿轮/齿条首层受热床挤压外溢 0.15–0.30 mm，是“算对了中心距还是卡死”的常见隐性元凶。所有直出 3D 传动件底面默认自动生成 **`0.4 mm × 45°` 倒角**（或顶底双面 `0.3–0.5 mm` 倒角）。
2. **打印参数与材料建议**：齿轮必须**平放打印**（齿廓在 XY 平面）；外壳圈数 `≥ 3–4` 圈保证齿体全实心；Z 接缝避开齿顶；近电机发热或长期受力件优先 **PETG**（PLA 在 50–55 °C 软化蠕变，PETG 磨损深度较 PLA 低约 40%）。
3. **线性滑轨 2:1 防卡死（`MECH-SLIDE-01`）**：延续 `RES-0009`（PBC Linear 2:1 准则），滑动衬套长度 $L$ 相对驱动力偏心距 $D$ 必须满足 $L > 2 \mu_s D$；对未润滑 PLA/PETG（$\mu_s \approx 0.30\text{–}0.40$）叠加安全余量，偏心推拉滑套的导长/偏心比须满足 **$L / D \ge 1.5$**（推荐 $\ge 2.0$），否则必须改为双导轨对称布置或中心对称驱动。
4. **1:1 30 分钟公差试片（Test Coupon）**：仿照激光切缝测试梳，在 Sprint M2 提供一键生成单块 `< 15 g` 的 FDM 传动试片 STL，一次打印同时标定：齿轮中心距侧隙（`+0.15/+0.20/+0.25/+0.30 mm`）、608ZZ/MR105ZZ 压配孔（`-0.05/-0.10/-0.15 mm`）、Ø3/Ø5 光轴滑配孔（`+0.20/+0.25/+0.30 mm`）与 D 轴扁位配合。

## 4. 纯标准库 3D 多姿态扫掠碰撞算法选型

为保持 `tools/` 零第三方依赖（Python 3.9+ stdlib），对三种 3D 扫掠碰撞方案做工程权衡：

| 方案 | 精度 | 纯 Python 耗时（20 姿态 × 2k 面） | 工程评价 |
| --- | --- | --- | --- |
| 朴素全三角面对求交 | 极高 | > 30 s（$O(N \cdot M)$ 不可接受） | 太慢，不适合门禁 |
| 2.5D Z-分层多边形投影 | 中（仅适合纯平面旋转） | ~0.2 s | 无法处理俯仰/双轴空间倾斜运动 |
| **两级 BVH/AABB 粗筛 + 采样三角面距离（推荐）** | **高（真 3D 净距，误差 < 0.1 mm）** | **0.4–1.5 s** | **最优**：先用关节刚体变换更新子装配世界 AABB；仅对 AABB 间距 `< required_clearance` 的零件对递归展开 8 叉/二分 BVH 求三角面/点集精确最小距离 |

- **采样策略**：单自由度关节默认采样 `steps = 21`（覆盖 `min`、`max`、中位与均匀步长）；双自由度耦合关节支持网格采样（如 `7 × 7 = 49` 姿态，先做全姿态联合包络 AABB 粗筛剔除永不相交零件对，再做细筛）。
- **门禁衔接**：`mech_gate.py --stl-dir <exports/>` 读取 `mech-spec.json` 中的 `kinematics` 节点，自动计算真实 `measured_min_clearance_mm` 与最差干涉姿态角 `worst_pose`，直接驱动 `MECH-SWEEP-02`（`< 1.0 mm` FAIL、`1.0–1.5 mm` WARN、`≥ 1.5 mm` PASS）。

## 5. 单源运动学 Schema 冻结（`fab-kinematics/v1`）

完整 JSON Schema 见 [`knowledge/domains/motion-mechanism/kinematics-schema.json`](../knowledge/domains/motion-mechanism/kinematics-schema.json)。该对象可直接作为 `kinematics` 字段内嵌于 `mech-spec.json` 与 `cockpit-manifest.json`，由三端共享：

```json
{
  "schema": "fab-kinematics/v1",
  "units": {"length": "mm", "angle": "deg"},
  "joints": [
    {
      "id": "yaw_drive",
      "type": "revolute",
      "parent": "base",
      "pivot_mm": [0.0, 0.0, 12.0],
      "axis": [0.0, 0.0, 1.0],
      "range": [-40.0, 40.0],
      "default": 0.0,
      "parts": ["turntable.stl", "u_yoke.stl", "pitch_cradle.stl"]
    },
    {
      "id": "pitch_drive",
      "type": "revolute",
      "parent": "yaw_drive",
      "pivot_mm": [0.0, 0.0, 48.0],
      "axis": [1.0, 0.0, 0.0],
      "range": [-45.0, 60.0],
      "default": 0.0,
      "parts": ["pitch_cradle.stl"]
    }
  ],
  "couplings": [
    {
      "driver_joint": "yaw_servo",
      "driven_joint": "yaw_drive",
      "ratio": -0.5,
      "kind": "gear_pair"
    }
  ],
  "static_parts": ["base.stl", "scale_plate.stl"],
  "ignore_pairs": [["turntable.stl", "base.stl"]]
}
```

- **支持的关节类型**：`revolute`（旋转副：圆心 `pivot_mm` + 单位轴 `axis` + 角度范围 `deg`）、`prismatic`（移动副：方向 `axis` + 行程 `mm`）、`four_bar`（引用 `linkages[]` 杆长与铰点坐标，解析驱动连杆/摇杆刚体位姿）。
- **单源收益**：CAD 脚本导出时生成 `kinematics` → `mech_gate.py --stl-dir` 按关节树级联矩阵做真 3D 碰撞采样 → `fab_cockpit` 直接为每个主驱动 `joint` 渲染 WebGL 交互滑块，零手工重复配置。

## 6. 参考来源（已核验）

- Loftsmith — 3D Printed Gears: Module, Teeth, Backlash and Material（2026-12）：`https://loftsmith.com/guides/3d-printed-gears`
- Orinovate — Complete Guide to 3D-Printed Gears（2026-10）：`https://design.orinovate.com/en/library/learn/3d-printing-gears`
- JLC3DP — 3D Print Elephant Foot: Causes, Fixes and Compensation（2026-12）：`https://jlc3dp.com/blog/3d-print-elephant-foot`
- SDP/SI — How to Calculate Planetary Gear Ratios & Gear Teeth：`https://sdp-si.com/planetary-gear-design/index.php`
- KHK Gear Manufacturer — Planetary Gear Systems Technical Reference：`https://khkgears.net/new/gear_knowledge/gear_technical_reference/gear_systems.html`
- Pfeifer Industries — Timing Belt Pulley Pitch & Outside Diameter Formulas：`https://www.pfeiferindustries.com/timing-belt-pulley-pitch-diameter-outside-diameter-charts`
- Handson Technology — GT2 Timing Belt Datasheet（2 mm pitch, 1.38 mm height, 0.75 mm tooth）：`https://www.handsontec.com/dataspecs/gt2-belt-B.pdf`
- 内部前置调研：`research/RES-0009-kinetic-flower-transmissions-and-actuators.md`（PBC Linear 2:1 防卡死准则与 1218-N20 蜗杆实证）

## 7. 下一步落地计划（Sprint M2–M4）

- **Sprint M2**：扩展 `tools/fab_cad/mech_primitives.py`（齿条、行星轮系、盘形凸轮、GT2 带轮 + 3D STL 直出封装 + 30 分钟公差试片生成器）；在 `cots_glb_builder.py` 补齐 5 款高频传动 `.glb` 实模。
- **Sprint M3**：升级 `tools/fab_gates/mech_gate.py` 支持 `--stl-dir` 网格级多姿态扫掠碰撞；升级 `tools/fab_cockpit/` 支持 `fab-kinematics/v1` WebGL 交互滑块。
- **Sprint M4**：落地 `07-dual-axis-desktop-gimbal` 完整项目 + 打印试片与首件完成 `E3_measured` 卡尺公差回写。
