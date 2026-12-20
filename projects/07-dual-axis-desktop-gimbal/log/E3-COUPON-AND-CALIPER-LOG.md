# E3 物理实物打样与卡尺实测回写单｜07-dual-axis-desktop-gimbal

- **项目来源**：`motion-mechanism` 领域包 1 天工作坊标杆项目（[PRD](../../../docs/benchmarks/motion-mechanism-benchmark-prd.md)）
- **交互驾驶舱**：[打开 3D 驾驶舱（含实时关节滑块）](../guide/index.html)
- **公差试片 STL**：[mech_tolerance_coupon_plate.stl](../design/coupons/mech_tolerance_coupon_plate.stl) · [mech_tolerance_coupon_gear_pair.stl](../design/coupons/mech_tolerance_coupon_gear_pair.stl) · [mech_tolerance_coupon_gear_m1p5_z14.stl](../design/coupons/mech_tolerance_coupon_gear_m1p5_z14.stl)
- **当前证据等级**：`E2_calc`（15/15 `mech_gate.py` + 3D 多姿态扫掠 0 碰撞 + `dfm_gate.py` + `budget_gate.py` 已全部通过）
- **目标证据跃迁**：`E2_calc` → **`E3_measured`（Bambu Lab A1 打印试片 + 首件装配 + 卡尺实测回写，严禁预填实测值）**

## 1. 试片与首件打印清单（Bambu Lab A1 / 0.4 mm 喷嘴 / PLA）

| STL 文件 | 推荐工艺参数 | 关键配合检查点 |
|---|---|---|
| `mech_tolerance_coupon_plate.stl` / `mech_tolerance_coupon_gear_pair.stl` | 0.16 mm 层高 · 3 壁 · 25% 填充（优先打印，约 20 分钟） | 608ZZ 压配、MR105ZZ 压配、Ø5 滑配、Ø3 滑配、m=1.5 齿隙 |
| `yaw_pinion_z16.stl` / `yaw_gear_z32.stl` | **0.16 mm 层高 · 4 壁 · 35% 填充 · 关闭象脚** | `m=1.5` 中心距 `36.25 mm`（Δa=0.25 mm）啮合顺滑度 |
| `base_plate.stl` | 0.20 mm 层高 · 3 壁 · 20% 填充 | 608ZZ 轴承座孔 `Ø21.90 mm`（外圈壁厚 3.0 mm） |
| `turntable_yoke.stl` | 0.20 mm 层高 · 4 壁 · 25% 填充 | MR105ZZ 轴承座孔 `Ø9.92 mm`、MG90S 耳壁 2.5 mm |
| `pitch_cradle.stl` / `pitch_pointer.stl` | 0.16 mm 层高 · 3 壁 · 25% 填充 | Ø3 光轴滑配孔 `Ø3.20 mm`、全行程净距 ≥2.0 mm |

## 2. G1–G5 实物验收与游标卡尺实测表（打样后手填）

| 闸门 | 检验项 | E2 设计标称值 | E3 实测值（卡尺 / 手感 / 电流表） | 判定（PASS / 需修） | 拟回写目标 |
|---|---|---|---|---|---|
| **G1** | 608ZZ 主轴承压配孔（OD 22 mm） | `21.90 mm`（压配余量 `0.10 mm`） | 实测 `___ mm` / 压入阻尼：___ | [ ] | `catalog/tolerances.yaml` (`bearing_608zz_press_pla`) |
| **G2** | MR105ZZ 副轴轴承压配孔（OD 10 mm） | `9.92 mm`（压配余量 `0.08 mm`） | 实测 `___ mm` / 压入阻尼：___ | [ ] | `catalog/tolerances.yaml` (`bearing_mr105zz_press_pla`) |
| **G3** | `m=1.5` z16/z32 齿轮啮合与侧隙 | 中心距 `36.25 mm`（Δa=`0.25 mm`） | 手转顺滑无卡滞 / 齿隙手感：___ | [ ] | `design/mech-spec.json` (`gear_pairs[0]`) |
| **G4** | Ø5 D 轴顶丝传扭 + Ø3 指针铰链滑配 | Ø3 孔 `3.20 mm`（单侧 `0.10 mm`） | 实测 `___ mm` / 顶丝防滑：___ | [ ] | `catalog/tolerances.yaml` (`fdm_shaft_slide_d3_pla`) |
| **G5** | 独立 5V/3A 轨上电 + 4 态扫掠实测 | 并发堵转 `≤1.5 A` / 定位误差 `≤±2°` | 实测峰值 `___ A` / 误差 `±___°` / 4 态：___ | [ ] | 升级本项目 `evidence_level` 至 `E3_measured` |

## 3. 实物回写步骤（打样完成后执行）

1. 将上表 G1–G4 卡尺实测偏差更新至 [catalog/tolerances.yaml](../../../catalog/tolerances.yaml) 与 [design/mech-spec.json](../design/mech-spec.json)（并把 `evidence_level` 升级为 `E3_measured`）。
2. 重新运行四条门禁链确认 0 FAIL：
   - `python3 tools/fab_gates/mech_gate.py projects/07-dual-axis-desktop-gimbal/design/mech-spec.json --stl-dir projects/07-dual-axis-desktop-gimbal/design/exports --out projects/07-dual-axis-desktop-gimbal/log/mech_report.json`
   - `python3 tools/fab_gates/dfm_gate.py projects/07-dual-axis-desktop-gimbal/design/exports --render projects/07-dual-axis-desktop-gimbal/design/exports/qa_views.png`
   - `python3 tools/fab_gates/budget_gate.py projects/07-dual-axis-desktop-gimbal --density 1.24 --catalog-dir catalog`
   - `python3 tools/fab_gates/package_gate.py projects/07-dual-axis-desktop-gimbal/guide/index.html`
3. 运行 `python3 scripts/check_release.py` 确认全仓库通过后提交。
