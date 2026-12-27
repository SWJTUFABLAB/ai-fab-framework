# 统一驾驶舱数据契约（`guide/cockpit-manifest.json` · v2.2）

> **核心原则**：Builder Agent **不再从零手写前端 HTML / CSS / 3D / PCB 渲染器**。  
> Agent 只需产出标准化工程资产 + 本 JSON 清单，然后执行：
> ```bash
> python3 tools/fab_cockpit/build_cockpit.py <workspace>/guide/cockpit-manifest.json
> ```
> 即可编译出柴火创客空间 × Seeed 统一视觉规范、100% 离线可用的**多页面驾驶舱套装**：
> - `guide/index.html`：主驾驶舱（6 阶段进度条、**制造就绪判定卡**、待办决策、**Stage 0 硬件路线对比 / 电气空间预检 / BOM Slots 选型表与 1:1 3D 选型工作台**、外观方案、WebGL 1.0 3D 视口与零件矩阵、原理图 + 多板 PCB + 接线图、BOM 与 **6 分组分类交付矩阵**）；
> - `guide/manufacturing.html`：独立**制造计划与工艺卡**（分批启动路线图、已隔离 PCB 参考模型的 3D 打印工艺表、按 `hardware_mode` 自动裁剪的 PCB 下单参数 / 免焊路线提示、BOM 采购、限流通电或免焊 USB-C 自检与与主页 `localStorage` 同步的 G1–G5 验收单）；
> - `guide/doc-*.html`（如 `doc-prd.html`、`doc-firmware.html`）：由 `downloads` / `docs` 中的 `.md` 源文档自动编译的独立格式化离线阅读子页（共享深浅主题与返回导航，主页不再堆砌原始 Markdown `<pre>`）。

## 标准结构（v1.4 · 支持 Stage 0–5 渐进式点亮）

```json
{
  "title": "项目中文名称",
  "title_en": "Optional English project name shown in the hero <h1> and browser <title> when the page language is EN; falls back to `title` when omitted.",
  "subtitle": "一句话产品体验与核心技术栈",
  "case_id": "fa-2025-example",
  "version": "v1.4",
  "stage": 5,
  "process": "fdm_3d_print",
  "language": "zh-CN",
  "laser_sheets": [
    {"label": "切割图 Sheet-1（底板 + 侧板 · 1:1 分色）", "svg": "../design/sheet-1.svg", "material": "3mm 椴木胶合板", "thickness_mm": 3.0}
  ],
  "badges": [
    {"label": "STL 水密 PASS", "tone": "ok"},
    {"label": "KiCad DRC/ERC PASS", "tone": "ok"}
  ],
  "pending_actions": [
    {
      "kind": "decision",
      "title": "灯条拓扑：5 档双面镜像 vs 10 档独立进度",
      "detail": "当前并联镜像 5 像素；若改 10 档独立进度，改灯条链拓扑与固件映射代价最小，机械不动。",
      "blocks": "Stage 4 固件",
      "owner": "人工拍板"
    },
    {
      "kind": "verify",
      "title": "EC11 到货卡尺实测（E1 → E3）",
      "detail": "旋钮盲孔暂按 Ø6.3 圆孔建模，到货实测后补 D 形扁位并重出旋钮 STL。",
      "blocks": "首件打印",
      "owner": "卡尺实测"
    }
  ],
  "prd_summary": {
    "goal": "一句话产品目标与核心价值",
    "states": ["IDLE 待机", "ACTIVE 运行", "ALERT 提示"],
    "in_scope": ["核心交互与关键硬件功能"],
    "out_of_scope": ["本期不做的过度设计边界"]
  },
  "concept_render": {
    "mode": "guided_i2i",
    "provider": "gemini",
    "upgrade_command": "python3 tools/fab_render/concept_render.py --upgrade-project projects/<slug>",
    "note": "可选：mode 支持 guided_i2i（灰模引导写实渲染）或 clay_fallback（1:1 灰模降级，Section 01 顶部自动显示非阻塞升级横幅）"
  },
  "concept_options": [
    {
      "title": "方案 A · 极简桌面旋钮",
      "style": "Dieter Rams 极简",
      "summary": "低矮圆柱旋钮 + 隐藏底光漫射环",
      "clay_image": "../design/assets/concept-a-clay.png",
      "image": "../design/assets/concept-a-render.png",
      "render_prompt": "Matte warm-white PLA diffuser, walnut wood base, soft 2700K desk glow, industrial studio product photo",
      "pros": ["纯旋转体零支撑打印", "极简耐看"],
      "cons": ["远距离辨识度依赖底光"],
      "print_time": "~1.8h · 42g PLA",
      "recommended": true,
      "selected": false
    }
  ],
  "maker_summary": {
    "audience": "创客空间工作坊 / 桌面自用",
    "equipment": ["FDM 3D 打印机", "激光切割机", "嘉立创 2 层打样"],
    "power": "USB-C 5V / 2A",
    "serviceability": "拆 2 颗 M2 螺钉即可维护全部电子件"
  },
  "parts": [
    {
      "id": "base",
      "name": "底盘托架",
      "stl": "../design/exports/base.stl",
      "color": "#E07A22",
      "opacity": 1.0,
      "explode_dir": [0, 0, -1],
      "category": "printed",
      "step": 1,
      "process": "FDM PETG",
      "qty": 1,
      "note": "零支撑平底打印（半透明灯罩/亚克力罩可设 opacity: 0.35~0.55；explode_dir 为可选 3D 爆炸方向向量）"
    }
  ],
  "hardware_items": [
    {"name": "M3×4mm 黄铜热熔螺母", "spec": "外径 4.2–4.5mm", "qty": 4, "category": "fasteners", "step": 1},
    {"name": "XIAO ESP32-S3", "spec": "Seeed COTS 主控", "qty": 1, "category": "electronics", "step": 2}
  ],
  "assembly_steps": [
    {"step": 1, "title": "压入热熔螺母与底座就位", "desc": "将 4 颗 M3 热熔螺母压入底盘立柱，检查与 PCB 孔位对齐。", "parts": ["base"]},
    {"step": 2, "title": "安装主控载板与传感器", "desc": "装入 XIAO 载板并锁紧 M3 螺栓。", "parts": ["pcb-tray"]}
  ],
  "context_volumes": [
    {"name": "2 层圆形主控 PCB（圆柱参考板卡）", "shape": "cylinder", "center": [0, 0, 12], "diameter_mm": 60, "height_mm": 1.6, "color": "#059669", "alpha": 0.55},
    {"name": "XIAO ESP32-S3 实模", "shape": "cots_model", "model": "xiao-esp32s3", "position": [-12, 0, 14], "rotation_deg": [0, 0, 0], "step": 2, "clearance_mm": 0.3, "insert_dir": [0, 0, 1], "category": "electronics", "note": "自动从 catalog/models/manifest.json 解析多材质 GLB，也可直接传 glb 路径；可选 step/clearance_mm/insert_dir/port_checks 供 cots_clearance_gate.py 执行实模防穿模、USB-C/Grove 插头通道与装入路径门禁"},
    {"name": "M2.5 紧固螺柱 #1", "shape": "cylinder", "center": [24, 0, 9], "diameter_mm": 4.5, "height_mm": 10, "color": "#94A3B8", "alpha": 0.75}
  ],
  "assembly_json": "../design/assembly.json",
  "pcb": {
    "mode": "kicad",
    "title": "2 层主控载板（1.6mm · 1oz · 0/45/90° 走线；纯 COTS 板卡项目可设 mode: \"cots_reference\"）",
    "kicad_sch": "../electronics/pcb/board.kicad_sch",
    "schematic_svg": "../electronics/pcb/schematic.svg",
    "fcu_svg": "../electronics/pcb/blueprint-top.svg",
    "bcu_svg": "../electronics/pcb/blueprint-bottom.svg",
    "kicad_pcb": "../electronics/pcb/board.kicad_pcb",
    "kicad_dru": "../electronics/pcb/board.kicad_dru",
    "gerber_zip": "../electronics/pcb/gerber.zip",
    "boards": [
      {
        "id": "main",
        "name": "主板 (Ø54)",
        "desc": "XIAO ESP32-C3 + 电源 + 接口 · 2L 铺铜",
        "fcu_svg": "../electronics/pcb/main-top.svg",
        "bcu_svg": "../electronics/pcb/main-bottom.svg",
        "kicad_pcb": "../electronics/pcb/main.kicad_pcb",
        "gerber_zip": "../electronics/pcb/main-gerber.zip"
      }
    ]
  },
  "wiring_svg": "../schematic/wiring.svg",
  "wiring_manifest": "../schematic/wiring-manifest.json",
  "section_svg": "../design/section-yz.svg",
  "section_svgs": [
    {"label": "Y-Z 纵剖面 (X=0)", "svg": "../design/section-yz.svg"},
    {"label": "X-Z 横剖面 (Y=0)", "svg": "../design/section-xz.svg"}
  ],
  "ortho_image": "../design/concept-ortho-3view.png",
  "concept_svg": "../design/concept.svg",
  "bom_csv": "../electronics/pcb/bom.csv",
  "pins": [
    {"pin": "D4", "signal": "SDA0", "device": "前向 Grove VL53L0X", "note": "I2C0 0x29"}
  ],
  "checklist": [
    {"gate": "G1", "item": "首件打印公差与安装孔穿销核验"},
    {"gate": "G2", "item": "KiCad 9 ERC & DRC 0 error / 0 unconnected / 0 钻孔碰撞"},
    {"gate": "G3", "item": "5V 限流通电与待机 0 dB 核验"},
    {"gate": "G4", "item": "全状态机触发与保护恢复测试"},
    {"gate": "G5", "item": "整机免胶水装配与 30 分钟连续烤机"}
  ],
  "manufacturing_plan": {
    "can_start_now": ["可选覆写：批次 A 现在即可启动的任务列表（留空则由编译器自动推导）"],
    "gated_items": ["可选覆写：批次 B 需等实物核验/采购后定稿的任务列表"],
    "print_jobs": [
      {"name": "底座", "stl": "../design/exports/base.stl", "material": "深灰 PLA", "orientation": "底面平放", "settings": "0.2mm / 3 墙 / 20% 填充", "qty": 1}
    ],
    "pcb_orders": [
      {"name": "主板 (Ø54)", "spec": "2L FR-4 · 1.6mm · 1oz · 喷锡", "qty": "5 片", "gerber_zip": "../electronics/pcb/main-gerber.zip"}
    ],
    "bringup_steps": ["可选覆写：焊接、限流通电与固件烧录顺序步骤"]
  },
  "downloads": [
    {"label": "一页纸 PRD", "href": "../prd.md", "kind": "doc", "role": "独立页面阅读：产品定位、状态机与需求边界"},
    {"label": "固件说明与烧录指引", "href": "../firmware/README.md", "kind": "doc"},
    {"label": "6 目录制造总包 ZIP", "href": "../delivery.zip", "kind": "zip", "group": "docs", "role": "一键归档全部制造与工程文件"}
  ]
}
```

## v2.2 硬件路线与 Stage 0 选型扩展字段（全可选，100% 向后兼容 v2.1）

- `hardware_mode` (`"cots-modular" | "hybrid-carrier" | "custom-pcb"`)：声明项目采用的硬件实现路线。`cots-modular`（免焊积木版）在 `manufacturing.html` 中自动隐藏 PCB Gerber/SMT 下单表，并将上电检查替换为免焊 Grove 接线与 USB-C 烧录自检（若显式提供 `manufacturing_plan.pcb_orders` 或 `bringup_steps` 则以显式配置为准）；`hybrid-carrier` / `custom-pcb` 或缺省时保持完整制板与限流焊接流程。
- `hardware_path_comparison` (`list[dict]`)：在 `00` 节渲染多路线并排对比卡片（`mode`、`label`、`approx_envelope_mm`、`est_bom_usd`、`soldering`、`lead_time`、`envelope_note`），自动高亮与 `hardware_mode` 匹配的当前路线。
- `bom_preflight` (`dict`)：电气与空间预检结果（`status`: `PASS` / `WARN` / `FAIL`、`summary`、`issues[]`）。`PASS` 时默认折叠为一行绿色徽章（`<details class="pf-details pf-pass">`），`WARN`/`FAIL` 时自动展开（`<details ... open>`）逐条显示告警与修复建议。
- `bom_slots` (`list[dict]`)：功能槽位选型表（`slot`、`selected_model`、`selected_name`、`sku`、`evidence_tier`、`rationale`、`alternatives[]`）。`alternatives[]` 强制以纯文本芯片渲染，绝不内联 3D 网格。当 `stage == 0` 且尚无 `parts` 与手动 `context_volumes` 时，编译器自动将各槽位 `selected_model` 按 1:1 mm 网格排布于 `Z = 0` 并叠加半透明粗估包络盒（`stage0-envelope`）直接点亮 `02` 节 3D 视口；同时执行 `stage0_max_tris = 8000` 面数预算，超过 8,000 三角面的高面数官方 GLB 自动降级为精确 1:1 mm Z-up 包络盒（`high_poly_fallback: true`），确保单文件 `index.html < 1.5 MB` 且编译 `< 1.5 s`（`POS-PERF-01`）。

## v2.3 3D 打印机画像与 `.3mf` 多色按盘工作台扩展字段（全可选，100% 向后兼容）

- `printer_profile` (`dict`)：Stage 0 捕获的目标 3D 打印机与多色料槽画像。支持传 `"preset": "bambu-a1"`（或 `"p3c"` / `"h2d"` / `"h3c"` / `"core-one"` / `"k2-plus"` / `"u1"` 等 `PRINTER_PRESETS` 22 款预设/别名），由编译器自动补全热床尺寸、`.3mf` 方言（`bambu_bbs` / `dual`）与固件暂停码（`M400 U1` / `M25` / `PAUSE` / `M600`）；亦可覆写 `spools[]`（1-based `{slot, name, material, color_hex, opacity}`）、`strategy`（如 `face_down_flush` / `multi_nozzle`）与 `dfm_checklist[]`。存在时自动在 `guide/manufacturing.html` 第 `02` 节顶部点亮打印机能力卡与可视化料槽色卡；若含半透明料槽则自动附加防透壁/防串色提醒。
- `manufacturing_plan.print_plates` (`list[dict]`)：原生 `.3mf` 多色/多件按盘打印工作台（每盘含 `plate`、`name`、`file_3mf`、`strategy`、`slots_used[]`、`filament_g`、`purge_waste_g`、`swaps`、`print_time`、`first_layer_sequence`、`note`）。存在时优先于散装 STL 展示于 `manufacturing.html` 与批次 A 路线图，并在主驾驶舱 `06` 节自动归入 `01 · 3D 打印件（.3mf 装配体 / STL）` 交付组。

## 统一章节序列（v2.2 · Stage 0 选型工作台 + 制造就绪门控 + COTS 3D 实模 + 2D/3D 物理接线 + 独立离线子页）

| 编号 | 章节名称 | 绑定 Manifest 字段 | 渲染策略 |
| :--- | :--- | :--- | :--- |
| **就绪卡** | 🟢/🟡/🔴 制造就绪判定与独立子页入口 | 自动由 `stage` + `pending_actions` + `../log/pitfalls.yaml`（`status: open`）推导 | 置顶明示 `READY` / `CONDITIONAL GO` / `NOT READY`，并给出 `manufacturing.html` 与全部 `doc-*.html` 快捷入口 |
| **顶栏** | ⚡ 重要待办与待拍板决策 | `pending_actions` + 自动读取 `../log/pitfalls.yaml`（`status: open`） | 有待办即置顶显示（`blocker / decision / verify / procurement`），清零后自动隐藏 |
| **`00`** | 需求基线与硬件选型（Stage 0 PRD） | `prd_summary`、`hardware_mode`、`hardware_path_comparison`、`bom_preflight`、`bom_slots` | 任一字段有值即显示；完整 PRD 在 `doc-prd.html` 阅读 |
| **`01`** | 外观与工业设计定型（概念方案 + 正交三视图） | `concept_options`、`ortho_image`、`concept_svg` | 任一存在即显示；三视图标定卡紧接概念方案下方展开 |
| **`02`** | 3D 机械结构装配与 1:1 工程剖面（或 Stage 0 COTS 3D 选型工作台） | `parts`、`context_volumes`、`bom_slots`、`assembly_steps`、`section_svg` / `section_svgs` | Stage 0 若有 `bom_slots`/`context_volumes` 即点亮 1:1 模块选型工作台（8000 面预算保护）；Stage 3 起展示完整 STL 装配与 1:1 工程剖面 |
| **`03`** | 电路原理图与双面覆铜 PCB 蓝图（或无自制 PCB 的 COTS/Grove 3D 实物接线图） | `pcb.mode`、`pcb.schematic_svg`、`pcb.fcu_svg`、`pcb.bcu_svg`、`pcb.boards`、`wiring_manifest` | 默认 `mode: "kicad"` 渲染板内原理图与 F.Cu/B.Cu 蓝图；若项目无自制 PCB（`pcb.mode: "cots_reference"` 且未提供 `fcu_svg/bcu_svg`），只要配置了 `wiring_manifest`，`03` 节将自动升级为 **COTS / Grove 3D 实物接线图与外设端口卡片**（支持 3D/2D 切换、3D 模块浮标、5V 负载提醒与点击卡片高亮线束），并自动隐藏重复的 `04` 节 |
| **`04`** | 电子工程标准接线图（板外线束与接插件） | `wiring_svg`、`wiring_manifest`（或 `wiring_3d`） | 当 `03` 节为自制 PCB 蓝图时独立渲染；支持 2D 工程接线图与 3D 物理接线图（零 CDN WebGL 1.0 真实 COTS 模块 + 3D 线束 + 模块端口卡片）同源切换；`layout_3d.modules[id].model` 自动继承 `catalog/models/seeed/<slug>/<slug>.meta.json` 中标定的 `ports` 与 `pin_axis` |
| **`05`** | 引脚映射表与 1:1 物料清单（BOM） | `pins`、`bom_csv` | 始终保留 |
| **`06`** | G1–G5 现场制造验收单与分类交付清单 | `checklist`、`downloads`（支持可选 `group` / `role`） | 按路径去重并自动分为 6 大工艺组（3D 打印 STL / Gerber / KiCad 源码 / 固件 / BOM 与参考模型 / 文档子页），附相对路径、用途与文件大小 |

## 硬约束（编译器自动校验）

1. **三图独立分离**：
   - `pcb.schematic_svg`（推荐由 `kicad-cli sch export svg` 导出）：负责**板内电路原理图**（归属 `03`）；
   - `pcb.fcu_svg` / `pcb.bcu_svg` 或 `pcb.boards[]`（自制 PCB 强制由 `kicad-cli pcb export svg` 导出；若项目无自制 PCB，可设 `pcb.mode: "cots_reference"` 提供顶/底面接口与焊盘参考图）：负责**双面覆铜 PCB 蓝图或 COTS 板卡接口参考**（归属 `03`，自制 PCB 严禁手画简笔画）；
   - `wiring_svg`（推荐由 `tools/fab_wiring/render_wiring.py` 生成）：负责**板外线束与接插件接线图**（独立归属 `04`）。
2. **内部 PCB / 关键模组 / 紧固件 `context_volumes` 必填（禁止空壳 3D 视口）**：
   - 凡项目包含 `parts` 且同时包含 `pcb` 或 `hardware_items`，**必须**在 `context_volumes` 中按真实装配坐标填入内部 PCB（圆形板用 `"shape": "cylinder"` + `diameter_mm` + `height_mm`）、关键外购模组与典型螺钉/铜柱参考体；若留空，编译器将输出 `[FAB-COCKPIT][WARN]`。
3. **零配置工业级 3D 视口 + 交互式 1:1 工程剖面**：所有项目自动获得 WebGL 1.0 v2.0 引擎（构建期量化索引网格 + 预计算折痕边、6 面视角 + 可点击 XYZ Gizmo、正交/透视切换、X/Y/Z 实时 3D 剖切、3D 表面两点测距、轴向/径向爆炸、全局透明度、上下文参考体独立显隐、侧栏折叠/全屏、PNG 截图、零件搜索、触控双指缩放平移）；1:1 工程剖面支持多剖面标签（`section_svgs`，完全兼容旧单图 `section_svg`）、剖面线填充（`evenodd`）、滚轮缩放/拖拽平移、鼠标 `(U, Z)` 毫米实时读数与 2D 两点卡尺测距；填写 `assembly_steps`、`parts[].category/step` 与 `hardware_items` 后自动激活分步装配引导条与「已装 / 本步 / 第 N 步」状态徽章。
4. **多页面离线文档与禁止裸 `.md` 链接**：`downloads` / `docs` 中指向 `.md` 的文档由编译器自动编译为同级 `guide/doc-*.html` 格式化离线子页（并在 `guide/manufacturing.html` 生成完整制造计划）；主页不输出裸 `.md` 链接也不堆砌原始 Markdown `<pre>`，`package_gate.py` 会连同所有同级子页一并校验 0 断链。打包 6 目录制造 ZIP 时须一并收录 `guide/*.html`。
5. **100% 离线自包含**：所有 STL 网格、原理图/PCB/接线图/概念图 SVG、BOM CSV 与子页样式/交互脚本全部离线内联，无任何外部 CDN 依赖。
