# `tools/fab_cad/`｜参数化机械 CAD 工具集（v0.6）

本目录提供面向 AI Agent 与人类工程师的双轨参数化建模工具：

1. **`primitives.py`（零依赖纯 Python 真圆弧流形原语）**
   - 无需任何第三方依赖，提供 `make_cylinder`、`make_tube`、`make_heatset_boss`、`make_square_flange_with_round_hole` 等保证 `open_edges == 0`、`over2 == 0`、`signed_volume > 0` 的水密网格原语。
   - 适用于无 OpenCASCADE 环境的快速 3D 打印结构生成。

2. **`step_export.py`（v0.6 新增：STL + ISO 10303 STEP 工业双轨导出与审计）**
   - 当本机安装了 `build123d` 或 `cadquery`（`pip install build123d`）时，调用 `export_dual_track(solid, Path("design/exports/upper-shell"))` 即可从同一份 B-Rep 参数化代码同时输出：
     - `upper-shell.stl`（供 3D 切片与离线 WebGL 驾驶舱使用）
     - `upper-shell.step`（ISO-10303-21 AP214，可直接导入 Fusion 360 / SolidWorks / FreeCAD 二次修改圆角与公差）
   - 环境检测与审计命令：
     ```bash
     python3 tools/fab_cad/step_export.py check-env
     python3 tools/fab_cad/step_export.py audit <project>/design/exports
     ```

3. **`profiles.py`（v0.8.3 新增：2D 圆角截面旋转建模 + 1:1 剖面工程图 + 正向配合断言）**
   - 解决旋转体外壳、磨砂灯碗、盲孔旋钮用直筒布尔硬拼导致“无圆角、倒角写反、顶面打穿、轴够不到”的问题：
     - `fillet_polygon_2d(pts, radii)` & `arc_points(...)`：在 2D `(r, z)` 平面构造带真实圆弧倒角与弧形收底的封闭轮廓。
     - `revolve_profile_manifold(pts_2d, circular_segments=96)` / `revolve_profile_tris(...)`：360° 旋转生成保证法线朝外的水密 3D 实体（支持 `manifold3d` 与纯 Python 零依赖双后端）。
     - `export_section_svg(out_path, parts_2d, cots_boxes=..., rays=...)`：输出带 10 mm 网格标尺与 `H/D` 读数的 1:1 `design/section-xz.svg` 剖面工程图，直观核验壁厚、真实轴长啮合与 USB-C 通道。
     - `assert_shaft_engagement(...)` & `assert_proportion_budget(...)`：强校验真实标准件啮合深度与外观高径比不漂移。

4. **`ortho_measure.py`（v0.8.4 新增：零依赖正交三视图像素测量 + VISTA-CAD 确定性轮廓 IoU 裁判）**
   - 依据 [RES-0016](../../research/RES-0016-render-to-ortho-to-parametric-cad-pipeline.md)（VISTA-CAD 2026 范式：VLM 提修改建议，确定性算法当裁判，杜绝 VLM 自夸自判）：
     - `python3 tools/fab_cad/ortho_measure.py analyze design/concept-ortho-3view.png --outer-d 78.0`：自动切分 `FRONT | SIDE | TOP` 三视图（自动过滤底部文字标签），校验跨视图高/宽一致性，并输出精确 `H/D`、`bottom_taper_ratio`、`top_slope_deg` 与 16 段缩放后 `(r, z)` 外轮廓。
     - `python3 tools/fab_cad/ortho_measure.py compare design/concept-ortho-3view.png guide/_qa_shots/dfm-multiview.png --ref-grid 3x1 --ref-cell 1 --cad-grid 2x2 --cad-cell 2`：计算确定性 **Silhouette IoU**（目标 `≥ 0.85`）、**Boundary F1** 与 `hd_error`，仅当客观得分提升时接受 CAD 修订。

5. **`sculta_bridge.py`（v0.10.1 新增：可选外部 Sculta 纯 Rust 3D/B-Rep 进程桥接）**
   - 依据 [RES-0018](../../research/RES-0018-sculta-pure-rust-cad-engine-evaluation.md) 与 [EXP-0103](../../experiments/EXP-0103-sculta-vs-manifold3d-enclosure-ab.md)（G1–G6 全部通过，E2）：纯标准库 MIT 包装器，仅通过 `subprocess` 调用用户本机独立安装的 `sculta` CLI（GPL-3.0 隔离边界，不合入任何 GPL 源码或 WASM），默认强制 `units("mm")` + `--unit mm --strict`，并同步导出 `.stl` / `.3mf` / 解析 `.step` 及 ISO-10303-21 实体审计。
   - **硬约束**：`sculta lint` 不替代本仓制造门禁，所有导出的 `print/*.stl` 仍必须通过 `tools/fab_gates/dfm_gate.py` 与 `tools/fab_gates/assembly_gate.py`；保留 Python + `manifold3d` 作为零外置二进制兜底内核。
   - 常用命令：
     ```bash
     python3 tools/fab_cad/sculta_bridge.py check --allow-npx
     python3 tools/fab_cad/sculta_bridge.py eval model.sculta --out model.stl --out model.step
     python3 tools/fab_cad/sculta_bridge.py audit-step design/exports/step/base.step
     ```

6. **`waffle_slicer.py`（v0.13.1 新增：纯标准库 3D 体积 Waffle 切片器 — 支持 3D SDF 与外接 Tripo/Meshy `.stl`/`.obj` 网格）**
   - 依据 [RES-0023](../../research/RES-0023-render-to-3d-to-laser-slicer-landscape.md) 与 [LSN-0036](../../knowledge/lessons/LSN-0036-laser-render-to-3d-slicer-and-three-track-routing.md)，并在 `03-laserwave-nightlight`（坐姿圆胖熊 v2.0）实测验证通过后沉淀为主仓原生纯 Python 标准库模块（零第三方依赖、零 AGPL 代码）：
     - **外接 Tripo / Meshy / Hunyuan3D 网格切片（`slice_mesh_to_waffle` + CLI）**：原生读取 Binary STL、ASCII STL 与 Wavefront OBJ（含四边/多边形扇面三角化），自动完成 `Y-up → Z-up` 翻转（`--swap-yz`）、等比缩放、平底裁切（`--trim-bottom-mm`）与精确三角形-平面求交切片。
     - **纯参数化 3D SDF 切片（`slice_sdf_to_waffle`）**：内置纯 Python Marching Squares 等值面提取、底面贴合与拉普拉斯平滑。
     - **同源制造闭环（`build_waffle_from_contours` + `audit_waffle_3d_mating`）**：自动生成严格双法向正交十字插槽（内置 `0.007 mm` 防共线错位与倒角护栏）、可选 3 层叠层底座与 Kerf 补偿榫卯锁定、调用 `export_nested_sheets_to_svg()` 自动完成省料排板、2D→3D SSOT 水密 STL（`0` 开放边）、四道硬门禁（`audit_waffle_3d_mating` + `audit_waffle_assembly` + `laser_gate` + `stl_gate`）与可选离线 3D 驾驶舱（`--cockpit`）。
   - 常用命令（外接 Tripo/Meshy 网格一键出图）：
     ```bash
     python3 tools/fab_cad/waffle_slicer.py \
       --mesh model.stl --out-dir design/exports \
       --target-height-mm 85 --trim-bottom-mm 3 \
       --nx 5 --ny 4 --thickness-mm 3.0 --kerf-mm 0.15 --cockpit
     ```

7. **`laser_primitives.py`（激光切割 2D→3D 同源原语 + 木纹安全自动旋转省料排板）**
   - `rotate_panel_90_cw(panel)`：纯刚体 90° 顺时针旋转（`det = +1` 严格保持左右手系，同步旋转 `outline_mm`、圆形/多边形 `holes`、`hinge_slits` 与 `engraving`）。
   - `compute_sheet_nesting_plan(..., allow_rotate=True, packer="shelf"|"maxrects")`：内置木纹/活页锁保护（凡声明 `grain_locked=True` 或含 `hinge_slits` 的活页件自动禁止 90° 旋转，防止顺纹弯折断裂），支持 `shelf`（Roadkill 子装配件分组）与纯标准库多启发式 **MaxRects-BSSF/BL/BAF** 紧凑排料。
   - `export_nested_sheets_to_svg(panels, out_dir, prefix, ...)`：一键排板并导出分色 SVG——自动对比“子装配分组排板”与“MaxRects 紧凑排板”，张数相同时保留同模块零件同板（便于工作坊防混件），能至少省下 1 张整板时自动切换 MaxRects 并真实执行几何旋转后导出（实测坐姿圆胖熊从 3×A4 降至 **2×A4**，省料 **33.3%**，净面积利用率 `22.87% → 34.3%`）。

8. **`enclosure_primitives.py`（FDM 可拆外壳与快拆结构水密原语库，纯标准库）**
   - 面向创客高频桌面 IoT / 电源 / 音箱 / 控制器外壳，所有公差直接对齐 [catalog/tolerances.yaml](../../catalog/tolerances.yaml) 与 `IOT-ENCL-01/04`、`IOT-HMI-01/03` 红线（`E2_calc`）：
     - 规格计算器：`enclosure_fastener_spec(size)`（M2/M2.5/M3 热熔螺母柱与沉头孔）、`lip_and_groove_spec(...)`（子母止口配合尺寸）、`snap_fit_clip_spec(...)`（悬臂卡扣 `L/t ≥ 5` 与 PLA/PETG 弯曲应变校核）、`wall_cutout_spec(kind)`（USB-C / 0.96" OLED / 1.3" OLED / 6×6 按键 / EC11 编码器标准开窗）。
     - 严格单壳水密 STL 生成器（基于精确非均匀正交网格表面提取，零 T-junction、0 开放边、0 悬垂告警）：`build_enclosure_body_stl(...)`（盒体 + 侧壁 USB-C 等开窗 + 四角一体热熔螺母柱）、`build_enclosure_lid_stl(...)`（倒置打印盒盖 + 子母止口 + 顶面屏幕/按键开窗）、`build_snap_fit_clip_stl(...)`（平躺打印悬臂卡扣）、`generate_enclosure_test_coupon_stl(out_dir)`（单壳外壳公差试片 `enclosure_tolerance_coupon.stl`）。
     - Sprint E2 扩展：`pcb_standoff_spec(...)` / `vent_slot_array_spec(...)`、`build_enclosure_body_stl(..., pcb_standoffs=..., vent_slots=...)`（底板一体 PCB 定位柱阵列 + 侧壁零悬垂散热百叶槽）、`build_enclosure_lid_stl(..., corner_screw_size="M3")`（与盒体四角热熔螺母柱 1:1 对齐的盒盖螺丝通孔），以及一键生成全套可拆外壳与 `enclosure_spec.json` 的 CLI：
       ```bash
       python3 tools/fab_cad/enclosure_primitives.py --out-dir design/exports --width 84 --depth 62 --height 28 --boss-size M3 --pcb-grid 48x32
       ```
