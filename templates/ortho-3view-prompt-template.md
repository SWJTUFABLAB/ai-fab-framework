# 工业设计正交三视图定妆板提示词模板（Stage 1B · 外观冻结）

> **v0.12.0 优先路线（单主干灰模直出，推荐）**：自 v0.12.0 起，Stage 1A 已先建立轻量参数化体块 STL，因此 Stage 1B **优先直接运行确定性正交导出器**，零比例畸变直出 `design/concept-ortho-3view.png` 与 JSON 尺寸账本（详见 [LSN-0032](../knowledge/lessons/LSN-0032-massing-first-guided-concept-rendering-and-clay-fallback.md)）：
> ```bash
> python3 tools/fab_render/greybox_render.py \
>   --stl-dir projects/<slug>/design/massing/<chosen> \
>   --out-ortho projects/<slug>/design/concept-ortho-3view.png \
>   --out-metrics projects/<slug>/design/massing/metrics.json
> ```
> 下方 AI 正交三视图提示词模板仅作为**无灰模体块时的兼容回退方案**保留。
>
> **核心分工（见 [RES-0016](../research/RES-0016-render-to-ortho-to-parametric-cad-pipeline.md)）**：  
> - 正交三视图用于**锁定外部轮廓、高径比 `H/D`、收底弧线、倾角、上下材质分界与控制件位置**；  
> - **严禁**把文生图生成的“内部透视/剖面图”当作毫米级内部施工蓝图（内部 PCB/轴长/壁厚一律交由 `tools/fab_cad/profiles.py` 输出 1:1 `design/section-xz.svg` 工程剖面图锁定）。

---

## 0. 生成前的工艺可制造性护栏（Process Manufacturability Guardrail）

在 Stage 1 生成概念效果图与正交三视图之前，必须先按项目允许的制造工艺约束外观材质，**禁止把 FDM 无法直接打印的光学效果画进效果图后再靠 CAD 硬凑**：

- **纯 FDM 3D 打印项目**：灯罩/导光件只能按**乳白 PLA/PETG 薄壁匀光罩（壁厚 1.2–1.6mm，可加竖向条纹/波纹）**或**半透明 PETG 导光带**表现；**禁止**在纯 FDM 方案里画「光学级烟熏透明玻璃外筒 + 内部悬浮发白发光内柱」的双层光学玻璃效果（除非 BOM 明确采购标准亚克力管/PC 管或采用树脂/激光切割工艺）。
- **混合工艺项目（FDM + 激光切割/标准管材）**：若效果图含透明外罩或木/亚克力盒体，必须在 BOM 中明确对应标准管材（如 Ø90/Ø95mm 亚克力管）或激光切割板材厚度（3mm 椴木/亚克力），不得事后降级为全灰不透明塑料壳。
- **外部功能开孔强制穷举（防 PIT-003 遗漏）**：在下方 `{FRONT / SIDE / TOP}` 提示词中，必须把 PRD 已锁定的**所有外部接口与机构开孔**（如背面 USB-C 供电口、抽屉拉手/拉缝、状态灯槽、按键/旋钮、通风孔、刷卡感应区标识）显式写入对应视图描述；未写进三视图的开孔严禁在 CAD 阶段临时补洞或漏开。

---

## 1. 标准英文提示词（推荐直接用于支持图生图 / 参考图编辑的模型）

> 将中选的主效果图作为唯一参考图传入，画幅设为 **`16:9`**，替换 `{方括号}` 中的项目信息：

```text
Create a clean industrial design orthographic technical 3-view sheet of the exact {PRODUCT_DESCRIPTION_AND_MATERIALS} shown in the reference image, arranged horizontally in 3 equally spaced panels on a pure solid #FFFFFF white background with zero shadows, zero table, and zero perspective distortion (strict parallel orthographic projection):

- Left panel = FRONT ELEVATION view (straight-on horizontal eye level, exact horizontal baseline, showing {FRONT_KEY_FEATURES_AND_OPENINGS}).
- Middle panel = RIGHT SIDE ELEVATION view (strictly 90 degrees profile view, exact same vertical scale and baseline height as the front view, clearly showing {SIDE_KEY_FEATURES_TILT_TAPER_SEAM_REAR_PORTS}).
- Right panel = TOP PLAN view (strictly 90 degrees straight down, showing {TOP_KEY_FEATURES_SYMMETRY_CONTROLS}).

Flat even studio lighting, crisp clean silhouettes, minimal thin gray panel labels FRONT / SIDE / TOP below each view, no dimension numbers, no callout arrows, no watermarks, no background props.
```

## 2. 中文提示词（适用于国产文生图/图生图工具）

```text
严格基于参考图中的{产品名称与材质特征}，生成一张工业设计标准正交三视图定妆板（16:9 横幅），水平等距排列 3 个视图，纯白背景（#FFFFFF），无桌面、无投影、无透视畸变（严格平行正交投影）：

- 左图 = 正视图 FRONT（水平平视，底边水平对齐，清晰呈现{正面关键特征、材质分界、抽屉/状态光槽与交互件}）；
- 中图 = 右侧视图 SIDE（严格 90° 侧视，与正视图保持完全一致的缩放比例与底边高度，清晰呈现{侧面倾角、收底弧线、上下接缝、背面 USB-C/开关开孔与旋钮凸出高度}）；
- 右图 = 俯视图 TOP（严格 90° 垂直俯视，清晰呈现{顶面轮廓对称性、发散环/面板与中心交互件直径比例}）。

柔和均匀的棚拍平光，边缘轮廓锐利干净，每张视图正下方仅保留极简浅灰英文标签 FRONT / SIDE / TOP，严禁添加任何尺寸数字、标注箭头、水印或背景杂物。
```

---

## 3. 生成后强制一致性门禁（写 CAD 代码前必须跑）

将生成的定妆板保存为 `design/concept-ortho-3view.png`，运行零依赖确定性测量脚本（替代 VLM 肉眼估比例）：

```bash
python3 tools/fab_cad/ortho_measure.py analyze design/concept-ortho-3view.png --outer-d <目标外径mm>
```

通过标准：
1. **`status == "PASS"`**：`front_vs_side_height_err_pct <= 12%` 且 `front_vs_side_width_err_pct <= 12%`（若超标说明三视图自相矛盾，重生成一次，切忌硬抄坏图）。
2. **严禁拿 AI 俯视图（TOP）做尺寸标定（PIT-001）**：AI 文生图常将圆形俯视图独立放大 15%–20%；若脚本输出 `top_view_scale_warning`，仅以 **FRONT / SIDE** 面板换算外径与高度比例，俯视图只用于确认对称性与顶面特征。
3. 将脚本输出的 **`hd_ratio`**、**`bottom_taper_ratio`**、**`top_slope_deg`** 与 **`outer_profile_rz_mm`** 写入 `constraints.yaml`。

---

## 4. 特征级 Z 轴分段契约与并排目视验收（v0.8.8 · 防「轮廓通过但特征错位」）

`ortho_measure.py compare` 的 **Silhouette IoU 只验证外轮廓包络，无法感知内凹灯缝、状态灯槽高度、抽屉/顶盖分段比例或透明材质**（见 `LSN-0030`）。因此从 Stage 1B 冻结外观起，必须执行以下双保险：

1. **在 `constraints.yaml` 强制登记 `visual_features` Z-band 账本**（写第一行 CAD 代码前由人类或 Agent 对照正视图 FRONT 逐条填表，误差容限 `±3 mm`）：
   ```yaml
   visual_features:
     - name: front_drawer_panel
       z_band_mm: [2, 22]
       location: front_arc
       note: 前置抽屉面板与底座齐平
     - name: status_light_slit
       z_band_mm: [24, 28]
       location: front_arc_pm45deg
       note: 抽屉正上方水平短光槽（须与内部状态 LED 共 Z 共轴）
     - name: waist_halo_ring
       z_band_mm: [62, 66]
       location: full_360deg
       note: 上下分界缝 360° 发光腰环（须与 LED 环同 Z）
     - name: translucent_lamp_shade
       z_band_mm: [66, 156]
       material_opacity: 0.38   # 同步写入 cockpit-manifest.json parts[].opacity
     - name: thin_top_cap
       z_band_mm: [156, 160]
       note: 4mm 薄金属/深色顶盖（禁止擅自拉高为 30mm 实心柱）
   ```
2. **3D 建模完成后跑「双门禁 + 并排复核」**：
   - 先跑确定性外轮廓门禁（`silhouette_iou >= 0.85` 且 `hd_error <= 0.06`）：
     ```bash
     python3 tools/fab_cad/ortho_measure.py compare \
       design/concept-ortho-3view.png guide/_qa_shots/dfm-multiview.png \
       --ref-grid 3x1 --ref-cell 1 --cad-grid 2x2 --cad-cell 2
     ```
   - 同时跑旋转体外包络半径门禁（防内部直隔墙穿出圆弧外壁，PIT-009）：
     ```bash
     python3 tools/fab_gates/dfm_gate.py design/exports/ --max-radius <外径/2> --render guide/_qa_shots/dfm-multiview.png
     ```
   - **逐特征并排核对**：把 `design/concept-ortho-3view.png` 的 FRONT 面板与驾驶舱正视截图（开启半透明灯罩 `opacity`）及 `section-yz.svg` 剖面图并排核对，逐项确认 `visual_features` 中每一条的 **Z 轴位置、发光件与光源共位、顶盖/底座比例、外侧壁干净无凸起** 全部吻合后，方可宣布视觉与结构验收通过。
