---
id: EXP-0105
title: "云朵智能夜灯：organic_shell.py 跨形态复用与 EXP-0104 COTS 底座零改模验证"
type: experiment
date: 2026-12-19
owner: leonfeng
skills:
  - FA-02
  - FA-03
  - AI-04
evidence_before: E1
evidence_after: E2
status: passed
related:
  - ../research/RES-0020-ai-wow-id-and-hybrid-organic-shell-pipeline.md
  - EXP-0104-star-nightlight-hybrid-shell.md
  - ../knowledge/lessons/LSN-0033-hybrid-organic-shell-and-parametric-cots-chassis-e3.md
---

# EXP-0105｜云朵智能夜灯：`organic_shell.py` 跨形态复用与 EXP-0104 COTS 底座零改模验证

## 1. 实验目标与假设

承接 [RES-0020](../research/RES-0020-ai-wow-id-and-hybrid-organic-shell-pipeline.md)、[EXP-0104](EXP-0104-star-nightlight-hybrid-shell.md) 与研究队列 `Q-0011`，验证将混合制造管线抽象为通用纯 Python + NumPy 引擎 [`tools/fab_cad/organic_shell.py`](../tools/fab_cad/organic_shell.py) 与可选外部适配器 [`tools/adapters/image_to_3d/`](../tools/adapters/image_to_3d/adapter.json) 后：

1. **底座零改模跨形态复用**：在不修改一个字节的前提下，直接复用 `EXP-0104` 的 `Ø68×20 mm` 参数化 COTS 底座（`star-chassis-base.stl`，`Ø59.0 mm` 承插槽 + Seeed XIAO ESP32-C3 导轨 + 45° 人字顶 USB-C 窗），换装截然不同的 **5 瓣蓬松云朵** 柔光外衣。
2. **默认内嵌 LSN-0033 工程铁律**：`organic_shell.py` 默认锁定 `wall_mm = 2.6 mm`、`taper_slope = 0.78`（`38° < 40°` 自支撑锥形敞口裙边）、2 轮温和 Taubin 平滑及双坐标系自动导出（装配版 + `Z=0` 打印落地版），确保 `dfm_gate.py` 的低 Z 内腔平悬垂告警清零。
3. **离线驾驶舱体积与实时 CMF 预演**：通过合理体素分辨率控制单文件离线驾驶舱 `guide/index.html <= 6 MB`，并实测新增的 5 套浏览器实时 CMF 材质切换与一键「透视内胆」功能。

## 2. 环境与输入资产

- **通用有机抽壳引擎**：[`tools/fab_cad/organic_shell.py`](../tools/fab_cad/organic_shell.py)（纯 Python 3 + NumPy，零重依赖；支持解析 3D SDF 与外部 STL 网格输入）
- **可选 Image-to-3D 适配器**：[`tools/adapters/image_to_3d/adapter.json`](../tools/adapters/image_to_3d/adapter.json)（`isolation: "subprocess"`，`fallback_to: "tools/fab_cad/organic_shell.py"`）
- **实验构建脚本**：[`build_cloud_nightlight.py`](EXP-0105-cloud-nightlight-hybrid-reuse/build_cloud_nightlight.py)
- **复用底座源文件**：`experiments/EXP-0104-star-nightlight-hybrid-shell/exports/star-chassis-base.stl` → 字节级复制为 `exports/shared-chassis-base.stl`（`sha256: c2d1f632e100...`，`byte_identical: true`）
- **接口契约（`CollarContract`）**：`collar_outer_radius_mm = 29.25`（`Ø58.5 mm`）、`base_z_mm = 14.2`、`collar_straight_top_z_mm = 19.5`、`wall_mm = 2.6`、`taper_slope = 0.78`（`38.0°`）。

## 3. 执行结果与硬门禁证据

| 门禁 / 产物 | 命令与路径 | 实测结果 | 判定 |
|---|---|---|---|
| 云朵壳生成 | `python3 experiments/EXP-0105-cloud-nightlight-hybrid-reuse/build_cloud_nightlight.py` | `cloud-diffuser-shell.stl`：`100,816 tris`，`0.23s`，外包络 `106.5 × 58.6 × 65.3 mm`（装配总高 `79.5 mm`）；同步写出 `exports/print/cloud-diffuser-shell-print.stl`（`Z=0`） | **PASS** |
| 底座零改模校验 | `exports/build-summary.json` | `shared-chassis-base.stl` 与 `EXP-0104` 底座 SHA-256 完全一致（`byte_identical: true`） | **PASS** |
| DFM 几何与低 Z 内腔门禁 | `python3 tools/fab_gates/dfm_gate.py experiments/EXP-0105-cloud-nightlight-hybrid-reuse/exports --allow-supports --render .../assets/dfm-multiview.png` | `open_edges: 0`、`non_manifold_edges: 0`、`winding_mismatches: 0`、`all_outward_normals: true`、`disconnected_parts: []`、**`low_z_interior_overhang_parts: []`** | **PASS** |
| COTS 实模间隙门禁 | `python3 tools/fab_gates/cots_clearance_gate.py .../guide/cockpit-manifest.json --out .../exports/cots-report.json` | **3/3 PASS**（`COTS-COLL-01` 最小净空 `0.319 mm >= 0.30 mm`、`COTS-PORT-01` USB-C 通道无遮挡、`COTS-INS-01` +Z 装入无倒扣） | **PASS** |
| 离线驾驶舱编译 | `python3 tools/fab_cockpit/build_cockpit.py .../guide/cockpit-manifest.json` | `guide/index.html` 体积 **`6,085,232 bytes`（`5.80 MB < 6 MB` 预算）**，内置 5 套实时 CMF 材质预演与一键「透视内胆」 | **PASS** |
| 适配器注册表测试 | `python3 tools/adapters/test_registry.py` | `Ran 4 tests in 0.008s — OK`（`image_to_3d` 通过 `subprocess` 隔离与 `fablab-full` 校验） | **PASS** |

- **四视图渲染体检图**：[`assets/dfm-multiview.png`](EXP-0105-cloud-nightlight-hybrid-reuse/assets/dfm-multiview.png)（已目视确认 5 瓣云朵蓬松轮廓清晰、底部锥形过渡顺滑落入青色底座槽口、后侧 45° USB-C 窗口对位居中、零穿模/零缝隙）。
- **COTS 报告**：[`exports/cots-report.json`](EXP-0105-cloud-nightlight-hybrid-reuse/exports/cots-report.json)
- **离线 3D 驾驶舱**：[`guide/index.html`](EXP-0105-cloud-nightlight-hybrid-reuse/guide/index.html)

## 4. 结论与知识库回流

1. **跨形态复用成立**：从星星夜灯切换到 5 瓣云朵夜灯，整个实验脚本仅需 **20 行云朵 SDF 定义 + `CollarContract` 声明**，0.23 秒内生成水密双坐标系 STL，并 100% 字节级复用 `EXP-0104` 底座与 XIAO 内胆。
2. **经验卡晋级**：满足跨任务复用门槛，[LSN-0033](../knowledge/lessons/LSN-0033-hybrid-organic-shell-and-parametric-cots-chassis-e3.md) 正式由 `draft` 晋级为 **`validated_pattern`**；`Q-0011` 在研究队列更新为 **`validated`**。
3. **当前证据级别**：本实验全部数字几何、门禁与驾驶舱均已通过实测（`E2`）；因复用底座已在 `EXP-0104` 完成 Bambu Lab A1 `E3` 物理验证，若后续打印云朵壳实装可升级本实验至 `E3`。
