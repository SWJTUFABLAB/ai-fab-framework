---
id: RES-0023
title: "效果图 → 3D 网格 → 2D 激光切片（Waffle / Stacked / 2.5D）开源仓库、计算制造方法论与三轨路由调研"
type: guide
url: https://github.com/marcelfarres/lamina
lifecycle: triaged
evidence: E1
last_verified: 2026-12-20
---

# RES-0023｜效果图 → 3D 网格 → 2D 激光切片开源仓库、计算制造方法论与三轨路由调研

## 1. 调研背景与核心结论

在 `test21-laser_primitives`（`03-laserwave-nightlight` 坐姿圆胖北极熊夜灯）实测中，概念效果图呈现的是 **360° 圆润有机 Waffle 交错肋笼雕塑**，但当 Agent 试图在 Stage 1B 直接用手写 2D 参数板件还原时，退化成了「约 15 顶点锯齿剪影沿 Y 轴原样复制 6 片」的平头块体。

本次针对 **开源 3D→2D 激光切片仓库**、**SIGGRAPH/UIST/CHI 计算制造论文** 与 **Image-to-3D 激光灯具工程实践** 开展三路调研，核心结论如下：

1. **端到端缺口客观存在**：截至 2026 年底，学术界与开源界尚无成熟的一键「单张概念效果图 → 3D 有机网格 → 可装配交错 Waffle 激光切割图」端到端系统（近期顶会如 UIST 2026 [FabDreamer](https://spice-lab.org/papers/FabDreamer.pdf) 仅覆盖 2.5D 叠层剪影）；[MechStyle (ACM SCF 2025)](https://spice-lab.org/papers/FabDreamer.pdf) 实测表明**未经几何/力学门禁的 AI 生成 3D 模型仅 26% 具备结构可行性**。
2. **开源最佳参考架构**：[`marcelfarres/lamina`](https://github.com/marcelfarres/lamina)（v0.3.2，2026-12）是目前唯一持续维护、对标已停更 [Autodesk Slicer for Fusion 360](https://www.autodesk.com/support/technical/article/caas/tsarticles/ts/3yg7zznS94MHNDG7KMV8Qg.html) 的 Python 无头 CLI 切片仓库（`trimesh` + `shapely`），覆盖 Stacked / Interlocking Waffle / Radial / Curve / Folded 全模式与断槽/浮岛校验；**许可红线**：其采用 **AGPL-3.0**，仅可借鉴架构或以独立外部 CLI 适配器隔离调用，严禁向 MIT 仓拷贝源码。
3. **激光切割必须实行「三轨路由」**：在 Stage 1A 出图前先锁定结构轨道——**轨道 A（Image-to-3D → 体素清理 → 自动 Waffle 切片）**、**轨道 B（效果图 → 2D 矢量化 → 2.5D 叠层灯箱）**、**轨道 C（原型锁定效果图 → 参数化 CAD 原语 `laser_primitives`）**，杜绝让大模型手敲 15 点折线去拟合 3D 有机曲面。

## 2. 开源 3D → 2D 激光切片仓库与商业基准对比

| 工具 / 仓库 | 协议 | 语言与几何内核 | 支持切片模式 | 自动半槽 / Kerf / 编号 | 无头 CLI / API | 维护状态与工程局限 |
| --- | --- | --- | --- | --- | --- | --- |
| **[Lamina (`marcelfarres/lamina`)](https://github.com/marcelfarres/lamina)** | **AGPL-3.0** | Python（74.4%）+ `trimesh` + `shapely`（含 FastAPI/Pyodide） | **全模式**：Stacked、Interlocking Waffle、Radial、Curve、Folded（13 种折接） | 射线求交精准半槽、倒角/狗骨槽、Kerf（默认关防双重补偿）+ 独立 `slot_offset`、Hershey 单线编号（`X-3`/`Z-6`）与 `assembly-key.txt` | **是**：`python -m core.plan` → `core.export`（SVG/DXF/PDF）+ `core.solid`（STL/3MF） | **活跃（v0.3.2，2026-12）**；内置薄桥/断槽/浮岛检查；AGPL-3.0 强传染性限制源码直引 |
| **[Kiri:Moto (`GridSpace/grid-apps`)](https://github.com/GridSpace/grid-apps)** | MIT | JavaScript / Node.js / WebGL | 仅 **Stacked**（Z 向叠层） | 无自动半槽；支持 Kerf 偏移与 Z 编号分层 | 仅 Web Worker JS API，无 Python CLI | **活跃（2026）**；面向 3D 打印/CNC 为主，缺 Waffle 交错与装配校验 |
| **[LaserBurn AI Layered Slicer](https://www.laserburnai.com/tools/layered-slicer)** | 专有 Web | 浏览器 GPU **射线计数切片（Ray-Counting）** | Stacked + A/B 交错 Waffle | 自动半槽、矢量路径编号（`A1`/`B1`）与浮岛告警 | 否 | **核心启示**：射线计数绕开平面-三角网布尔崩溃，对非水密脏 AI 网格宽容度极高 |
| **[Export Paper Model](https://github.com/addam/Export-Paper-Model-from-Blender)** | GPL-3.0 | Python（Blender 5.0+ 插件） | 仅 **Folded**（展开纸模） | 仅粘接边与编号，无板厚/Kerf | 依赖 Blender `bpy` | **活跃（2026）**；展开算法可参考，不适用于厚木板插接 |
| **[FreeCAD LCInterlocking](https://github.com/execuc/LCInterlocking)** | LGPL-2.1 | Python（FreeCAD 工作台） | 参数化盒体/隔板（非任意 STL 切片） | 基础卡槽与活页 | 仅 FreeCAD GUI | 2025 v1.5.1；作者标注实验性、切前需人工复核 |
| **[FlatFab](https://github.com/JamesMcCrae/flatfab)** / **[laserscad](https://github.com/mbugert/laserscad)** | GPL-3.0 / LGPL-3.0 | C++/Qt5/Eigen / OpenSCAD+Make | 交互式平面手绘 / Z 向 Stacked | FlatFab 支持交互插槽；laserscad 支持 `lkerf` 与编号 | FlatFab 无 CLI；laserscad 有 Make CLI | 分别停留在 2014 核心 / 2020 归档；PrusaSlicer 等现代分支亦已移除 Slic3r `--export-svg` |
| **[LuBan3D](https://www.luban3d.com/)** / **[Kyub](https://kyub.com/)** | 专有商业 | 闭源桌面 / WebGL+Node | LuBan：Stacked + Hash；Kyub：Boxel 封闭盒体 | 自动槽口与编号；Kyub 4 mm 胶合板盒体实测承重 >500 kg | 无公开 CLI | 闭源收费（LuBan 约 \$18/月 或 \$450 买断）；Kyub 仅面向封闭盒体 |
| **[Autodesk Slicer for Fusion 360](https://www.autodesk.com/support/technical/article/caas/tsarticles/ts/3yg7zznS94MHNDG7KMV8Qg.html)** | 专有（已停更） | 桌面 C++/Qt | Stacked / Interlocked / Radial / Curve / Folded | 自动半槽、Slot Offset、编号 | 否 | 2020 年 8 月正式停更归档 |

## 3. 学术方法论与关键几何算法（SIGGRAPH / UIST / CHI）

| 论文 | 会议与年份 | 核心可迁移算法与工程阈值 | 链接 |
| --- | --- | --- | --- |
| **Slices: A Shape-proxy Based on Planar Sections** | SIGGRAPH Asia 2011 | 证明最小平面特征覆盖为 NP-hard；贪心选面优化感知保真（无插装校验） | [PDF](https://graphics.stanford.edu/~niloy/research/slices/paper_docs/slices_siggA_11.pdf) |
| **crdbrd: Shape Fabrication by Sliding Planar Slices** | Eurographics 2012 | 扩展 BSP 树 + 沿插入方向 $d$ 的法向单调性 $d \times c_k$ 可插装校验；**邻域特征投影**防止薄耳/细肢落在切片缝隙中消失 | [PDF](https://hildebrand.bht-berlin.de/crdbrd/crdbrd.pdf) |
| **Fabrication-aware Design with Intersecting Planar Pieces** | Eurographics 2013 | 非正交相交平面的刚度约束优化与逆向拆卸装配树生成 | [EPFL](https://infoscience.epfl.ch/entities/publication/df2a0cd0-330f-4392-80bd-869b78fc76eb) |
| **FlatFitFab: Interactive Modeling with Planar Sections** | ACM UIST 2014 | 非平行交线环路检测（防装配死锁）、质心落入底面凸包防倾倒校验、切片槽口应力集中估算（$Z_v = \frac{1}{6}t^2 l$，$Z_n = \frac{1}{6}l^2 t$，槽尖应力集中最高 5×） | [PDF](https://www.dgp.toronto.edu/~mccrae/projects/flatfitfab/paper/flatfitfab_2014_07_17.pdf) |
| **CofiFab: Coarse-to-Fine Fabrication of Large 3D Objects** | SIGGRAPH 2016 | **精确非正交斜槽加宽公式** $s = \tau(|\cos\alpha|+1)/\sin\alpha$（修正简化的 $\tau/\sin\alpha$，计入厚板斜插外棱扫掠让位）；二面角安全窗口 $\alpha \in [35^\circ, 145^\circ]$ | [PDF](https://sutd-cgl.github.io/supp/Publication/papers/2016-SIGGRAPH-CofiFab.pdf) |
| **FabDreamer: Image-to-Physical Layered Fabrication** | ACM UIST 2026 | VLM 分层 + SAM2 抠图 + 遮挡补全 → 2.5D 激光 SVG；**形态学开运算**（内缩 $w_{\min}/2$ 再外扩）检测薄特征（胶合板 $\ge 1.0\text{ mm}$、亚克力 $\ge 1.5\text{ mm}$）+ 膨胀 5 px 并查集检测浮岛补桥 | [PDF](https://spice-lab.org/papers/FabDreamer.pdf) · [GitHub](https://github.com/SPICExLAB/FabDreamer) |
| **CAMeleon** / **MechStyle** | CHI 2026 / SCF 2025 | AI 3D 网格多工艺比选框架；实测未经结构校验的 AI 生成 3D 模型仅 **26%** 具备结构可行性 | [CAMeleon](https://arxiv.org/html/2410.18299v3) |

### 算法实现分层（决定自研 vs 外部依赖边界）

- **纯 Python 标准库可实现（`<500 LOC`）**：平面-三角网求交与闭合环拼接、对插半槽区间 $[p_{k+1}, m]$ / $[m, p_{k+2}]$、`CofiFab` 精确斜槽公式 $s = \tau(|\cos\alpha|+1)/\sin\alpha$、Catmull-Rom 样条光滑轮廓、切片连通图与非平行环路检测、质心-支撑凸包防倾倒校验。
- **需借助轻量 2D/3D 几何内核（`shapely`/`pyclipper` + `trimesh`/`manifold3d`）**：任意有机曲线防自交 Kerf 偏置、形态学开运算薄壁检测、槽口布尔扣减与断槽分裂检测、脏 AI 网格体素重构（Voxel Remesh）去非流形边。

## 4. 工程高频坑点与激光「三轨路由」决策阈值

1. **脏 AI 网格崩切片器**：开源 Image-to-3D（Hunyuan3D 2.1、TRELLIS）不保证水密，商业模型（Meshy 7.5、Tripo H3.5、Rodin Gen-2.5）也常带数百万面与细碎噪点，切片前必须经体素重构（Voxel Remesh / Make Manifold）或采用射线计数切片（[PrintPal](https://printpal.io/guides/best-ai-3d-model-generators)；[Depthue](https://depthue.com/blog/meshmixer-vs-blender/)）。
2. **薄耳/细爪断筋与浮岛**：3 mm 胶合板做 Waffle 时，相邻两槽间实体木桥建议 **$\ge 3t$（约 9 mm，肋间距 $\ge 12\text{ mm}$）**（[newMediaWiki](http://newmediawiki.pbworks.com/w/page/134851341/lineToPlaneSculptAndSlice)）；小于 $1t$（3 mm）的局部细节在叠层中直接丢失。
3. **内部挖空 `Notch Intersects Hole` 陷阱**：在有机 Waffle 体内直接布尔挖空放电子件极易切穿插槽（[Autodesk Forum](https://forums.autodesk.com/t5/fusion-support-forum/slicer-for-fusion-360-error-notch-intersects-hole/td-p/7881228)）；工程共识是**将 PCB / MCU / USB-C / 按键全部收进底部独立叠层/指接底座**，上方 Waffle 仅作空心导光笼（匀光板距 LED $\ge$ LED 间距）。
4. **3 mm 胶合板厚漂移**：标称 3 mm 椴木/桦木实测常在 **2.6–3.3 mm** 波动（[Crafteker](https://crafteker.com/3mm-basswood-plywood-thickness-tolerance-guide/)），切片器默认关闭 Kerf 补偿防双重叠加，并用 `springfit_slot` 吸收公差。

| 轨道 | 适用造型 | 150–200 mm 灯具板材与件数 | 关键约束与风险 | 推荐落地策略 |
| --- | --- | --- | --- | --- |
| **轨道 A · 3D 网格自动 Waffle/Stacked 切片** | 360° 圆润有机雕塑（坐姿熊、鲸鱼） | Waffle 12–28 片（1–2 张 A4 或 1 张 600×400）；Stacked 50–66 片 | 槽间木桥 $\ge 9\text{ mm}$；电子件下沉底座；须过浮岛/断槽/倾倒门禁 | `tools/adapters/` 可选外部切片适配器（`lamina` CLI 或 `trimesh`+`shapely`）+ 纯 Python 门禁 |
| **轨道 B · 2.5D 叠层剪影灯箱（FabDreamer 路线）** | 正面剪影为主、层次背光灯箱 | 10–18 层轮廓板（1–3 张 A4） | 连接桥 $\ge 1.0\text{ mm}$（木）/ $\ge 1.5\text{ mm}$（亚克力） | 2D 轮廓矢量化 + `laser_primitives` 定位销叠层 |
| **轨道 C · 原型锁定参数化 CAD** | 建筑/几何波浪、活页拱罩、单张 A4 工作坊快做件 | 6–12 片，**稳进 1 张 A4（300×200 mm）** | 最低；Stage 1A 提示词须锁定结构原型 | 现有 `laser_primitives` + 补 Catmull-Rom 样条平滑与 `CofiFab` 斜槽公式 |

## 5. 下一步渐进开发路线（已确认按选项 1 推进）

- **Step A1（纯 Python 几何补强 + 外部切片适配器）**：在 `tools/fab_cad/laser_primitives.py` 补齐 Catmull-Rom 样条光滑轮廓、`CofiFab` 精确斜槽公式 $s = \tau(|\cos\alpha|+1)/\sin\alpha$ 与切片连通/防倾倒校验；在 `tools/adapters/` 新增可选 `laser_slicer` 适配器（独立子进程探测 `lamina` 或 `trimesh`+`shapely`，零 AGPL 源码混入）。
- **Step A2（Stage 1A 三轨路由护栏）**：在 `AGENTS.md` / Stage 1 模板明确「先选轨、再出图」——单张 A4 活页项目锁定轨道 C；360° 有机造型自动切轨道 A（`image_to_3d → Voxel Remesh → Waffle Slicer`），禁止手写低顶点折线平推拟合有机雕塑。
