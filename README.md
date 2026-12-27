# AI Digital Fabrication｜AI 数字制造开源底座

**简体中文** ｜ [English](README.en.md)

[![Version](https://img.shields.io/badge/version-v0.21.0-0F766E?style=flat-square)](CHANGELOG.md) [![3D Showcase](https://img.shields.io/badge/3D_Showcase-16_Projects-D97706?style=flat-square)](https://mouseart2025.github.io/ai-digital-fabrication/showcase/) [![License](https://img.shields.io/badge/license-MIT_%2B_CC_BY--SA_4.0-18181B?style=flat-square)](LICENSE) [![CAD%20%2B%20EDA](https://img.shields.io/badge/Engine-WebGL_v2.3_%7C_KiCad_9_%7C_C%2B%2B_SIL-059669?style=flat-square)](tools/)

> **柴火创客空间 × Seeed Studio 开源共创计划（v0.21.0）**  
> 让人类创客、一线教师与 AI Agent 协同打造**真实可制造的开源硬件**——从 Stage 0 硬件路径分流、两级低开销能力检索（`query_catalog.py`）与静默 BOM 预检（`bom_preflight.py`），到单主干灰模优先概念渲染（支持无生图 API 自动降级），到可打印的 3D 结构与激光真轮廓自动排料、COTS 实模碰撞/插拔与引脚/3D 线束防穿模门禁、可直出 JLCPCB SMT BOM/CPL 的 2 层 PCB 编译器与可扩展专业工具箱适配器（`tools/adapters/`，含 EasyEDA Pro / Slicer / Sculta / Ngspice / vpype）、可烧录的固件，统一 `fab_check` 硬门禁编排与切片耗材估算（`slicer_cli`），以及集成 211 款真实 COTS 3D 实模（181 款端口标定、865 个已核验接口）、Stage 0 1:1 3D 实模工作台（`fab_cockpit v2.2`）、自动机械运动模拟（滑块 + 自动演示 + 耦合读数）、分步装配聚焦与 2D/3D 物理接线图的离线交互驾驶舱（含 `COCKPIT-KINEMATICS-01` / `COCKPIT-STEPS-01` 离线回归门禁，支持[自定义 3D 模型引入规范](docs/3d-model-ingestion-guide.md)）。

---

## 1. 这到底是什么项目？

如果你试过直接找通用 AI 帮你做硬件，大概率遇到过这些问题：外壳尺寸全靠猜、3D 打印件悬空炸面、电路图只是概念框图、PCB 根本不敢发板厂。

![人类创客、一线教师与 AI Agent 协同工作流](docs/assets/workflow-zh.svg)

**`ai-digital-fabrication` 是一套给 AI 装上“真实工程规范 + 实测器件库 + 自动质检门禁”的开源硬件底座与教学案例库。** 它包含四个部分：

1. **人机协作流程（`AGENTS.md`）**：规定 AI 必须先对齐需求、画概念草图、等人类拍板，再动手生成代码，不瞎猜、不跳步。
2. **实测器件与公差库（`catalog/`）**：收录 **278 张实测 YAML 卡** 与 **211 款归一化 3D 实模**（181 款端口标定、865 个已核验接口，配套 238 款规范模块能力索引 v1.1 与 3 套场景 Profile），覆盖 Seeed XIAO/Grove 基线与 10 个工程域包（电源锂电、激光护罩、桌面 IoT、微型无人机、传动机构、声学音频、光学透光、户外防雨、CNC 铣削夹具、热管理），附孔距、净空与数据来源，以及实验室 3D 打印 / 激光切割公差基线。
3. **真引擎自动质检（`tools/`）**：用真实工业工具而非“AI 嘴上说没问题”把关——STL 水密与防穿模校验、KiCad 9 原理图 ERC 0 错 + 2 层 PCB 覆铜 DRC 0 错、真机固件编译与视觉自检。
4. **交互式 3D 交付驾驶舱（`showcase/`）**：每个项目自动编译为一个**零外网依赖的单文件 HTML**，打开浏览器就能旋转 3D 装配、一键平铺零件矩阵、看分步装配引导和 KiCad 原生图纸。

| 对比维度 | 普通 AI 聊天做硬件 | 接入本仓库底座的 AI 协同 |
|---|---|---|
| **器件尺寸与孔距** | 凭记忆估算，打出来装不进 | 强制查 `catalog/` 实测 YAML 卡，缺失先查官网资料核验 |
| **3D 结构与装配** | 只给概念图或易破面模型 | 零依赖脚本单源出图，强制过水密（`open_edges=0`）与干涉检查 |
| **电路与 PCB** | 概念连线图，无法打板 | KiCad 9 原生原理图（ERC 0 错）+ 双面覆铜 2 层 PCB（DRC 0 错）+ Gerber + 自动 JLCPCB SMT BOM/CPL（可选 EasyEDA Pro 4 层适配器） |
| **交付与教学体验** | 一堆零散文件和代码 | 1 个离线 3D 驾驶舱网页 + 完整可下载制造包，学生打开即懂 |

---

## 2. 先看成果：16 个可直接在线体验的 3D 工程驾驶舱

不需要安装任何软件，点击下方链接即可在桌面浏览器中 **360° 旋转模型、一键拆解零件矩阵、切换分步装配引导、查看 KiCad 9 原理图与 PCB 蓝图**：

- 👉 **[打开 AI 数字制造成果陈列馆（全部 16 个项目总览）](https://mouseart2025.github.io/ai-digital-fabrication/showcase/)**（本地克隆后也可双击 `showcase/index.html` 离线打开）

| 精选项目 | 生成方式 | 核心硬件与工艺 | 真引擎硬门禁实测 | 在线体验 |
|---|---|---|---|---|
| **Minecraft 像素感应光剑（单盘四色 3MF 范例）** | 首个 v0.21.0 单盘四色 0.8 mm 朝下平嵌 3MF 实测范例（Bambu Lab A1 + AMS lite） | 240×240×22 mm 像素浮雕宝剑 + 0.8 mm 平嵌四色（黑/灰/蓝透 PETG/白透 PLA）· LED 灯槽 4 正面承托桥 + 双压筋盖板（0.35 mm 双侧夹持）· 纯 Grove 免焊直插（XIAO ESP32-C6 + Grove Shield + MMA7660 + 10×WS2813） | A1 实测 12 次换料 / 3.46 g 废料 / 95.76 g 总耗材 / 8h6m 零碰撞 · 55×水密 STL · `cots_mount_gate` & `cockpit_gate` 6/6 PASS · 真编译固件 & SIL 21 断言 | [打开 v2.3 驾驶舱](showcase/minecraft-smart-sword/index.html) |
| **AeroDial 指针式空气质量温湿度气象仪** | 首个 v0.18.0 自动运动模拟 + 2 层 PCB + 激光表盘全栈范例 | 28BYJ-48 z18/z54 指针齿轮传动（3:1，自动运动模拟 + 自动演示）· 608ZZ Ø22.16 mm PETG 轴承座 · 激光雕刻表盘 · 自制 2 层 FR-4 载板（XIAO ESP32-C3 + ULN2003A + SHT40 + OLED + JST XH-5P） | 10×PETG STL（E2 估算 123.82 g / 12h 11m）· 2 组联动关节 & 7 步 10/10 零件覆盖 · KiCad DRC 0 错误 · 27 条 3D 走线 0 碰撞 · `cockpit_gate` 6/6 PASS | [打开 v2.1 驾驶舱](showcase/aerodial-weather-dial/index.html) |
| **DoseDial 6 桌面 6 格定时补剂转盘盒** | 全栈机电软 + 2 层 KiCad PCB + 切片估算（已同步 v0.18.0 运动模拟） | 28BYJ-48 双面扁轴 z20/z60 分度齿轮（3:1，自动运动模拟）· 608ZZ 轮毂轴承塔轴 · KW12 限位归零 · 自制 120×105 mm 2 层 FR-4 载板（ULN2003A + XIAO ESP32-C3 + OLED + EC11） | 10×PETG STL（E2 估算 222.6 g / 21h 54m）· 6/6 不变量 & 15 项 COTS 0 干涉 · KiCad DRC 0 错误 · 18 条 3D 走线 0 碰撞 · `cockpit_gate` 6/6 PASS | [打开 v2.1 驾驶舱](showcase/dosedial-6/index.html) |
| **FOCUS FLIP-90 桌面自动翻盖专注提醒盒** | 首个 v0.15.1 传动机构 + 电动卡扣全门禁范例 | 卧装 MG90S + 原厂舵盘沉槽 24T/36T 渐开线直齿轮（0°~90° 自动翻盖）· 方榫防转 · 左右独立 M3 短轴 · 45° 双向斜面卡扣 · XIAO ESP32-C3 + WS2812B | 6×水密零支撑 PETG STL · 25 姿态扫掠 0 干涉 · `fab_check` 8/8 门禁全过（含 `COTS-PRIM-01`）· SIL 7/7 PASS | [打开 v2.1 驾驶舱](showcase/focus-flip-90/index.html) |
| **LaserWave 坐姿圆胖熊 Waffle 夜灯** | 首个 3D SDF 体积切片激光切割有机雕塑（Pilot · 激光轨道 A v0.13.1） | 11 片正交 Waffle 肋（7×4 十字互锁）+ 3 层免胶榫卯底座（3 mm 椴木 · 104×74×87.6 mm）· 纯 COTS XIAO ESP32-C3 + 3× WS2812B 暖光三态 | 14 件 2D→3D 同源水密 STL（0 开放边 · 8724 面）· 24 处正交槽 · 6 对底座榫卯 · 质心裕量 37.0 mm · 2×A4 / 1×6040 真形排料省料 33% · `laser_gate` 0 失败 | [打开 v2.0 驾驶舱](https://mouseart2025.github.io/ai-digital-fabrication/showcase/laserwave-bear/) |
| **85 mm 室内防撞护圈微型无人机** | AI 盲测 · 无人机域包 v0.9.0 | F4 20A AIO（串口 ELRS 2.4G）· 1103 11000KV ×4 · Gemfan 45 mm 三叶桨 · 2S 450 mAh LiHV | 3× 严格 2-流形 PETG-CF STL（8.62 g）· 96/96 桨盘射线 0% 遮挡 · 桨尖间隙 1.99 mm · UAV 门禁全过 | [打开 v2.0 驾驶舱](https://mouseart2025.github.io/ai-digital-fabrication/showcase/guarded-micro-drone/) |
| **机械含羞草桌面小灯** | 人机协作标杆（Project 01） | Ø78mm 圆形 2L PCB · 1218-N20 蜗轮自锁 · ISO-53 齿轮 · 木片/折纸双变体 | 9×STL 水密 · PCB 9/9 DRC PASS · 12 步装配动画 | [打开 3D 驾驶舱](https://mouseart2025.github.io/ai-digital-fabrication/projects/01-fab-genome/guide/) |
| **旋钮灯光番茄钟（提灯沙漏光柱版）** | 人机渐进共创 **首个 v1.5 多页驾驶舱** | XIAO ESP32-C3 · Ø60×60.8 提灯半透光柱 · EC11 旋钮 · 3 块 2L PCB（主板/旋钮板/双通道灯条） | 4×STL 严格 2-流形 · 插入路径 6/6 通畅 · 轮廓 IoU 0.869 · ERC 0 & 三板 DRC 0 · SIL 455 项断言 PASS | [打开 v1.5 多页驾驶舱](showcase/knob-light-pomodoro/index.html) |
| **工位静音番茄钟旋钮摆件** | 人机渐进共创 **首个 v0.8 范例** | XIAO ESP32-S3 · Ø78 斜切漫射碗 · EC11 旋钮 · 24 灯环 · `fab_pcb` Ø60 圆形 2L 板 | 3×STL 严格 2-流形 · KiCad 9 ERC 0 & DRC 0 错 0 丝印告警 · SIL 55/55 & ESP32-S3 编译 PASS | [打开 3D 驾驶舱](https://mouseart2025.github.io/ai-digital-fabrication/showcase/pomodoro-knob/) |
| **太阳能锂电户外微气象节点** | AI 盲测 **v0.6 首个满分**（pilot-09） | XIAO ESP32-S3 · 3 层斜百叶防雨罩 · 防穿刺独立电池仓 · SS34 + AO3401A 太阳能路径 | 9×STL 严格 2-流形 · KiCad 9 ERC 0 & DRC 0/0 · C++ SIL 672 周期实测 PASS | [打开 3D 驾驶舱](https://mouseart2025.github.io/ai-digital-fabrication/showcase/lipo-solar-node/) |
| **毫米波墨水屏状态看板** | AI 盲测 **v0.5 首个满分**（pilot-04） | XIAO ESP32-S3 · 24GHz 毫米波雷达 · 2.9" 电子纸 · 1.7mm 透波窗 · P-MOS 门控 | 3×STL 水密 · KiCad 9 原理图 ERC 0 & PCB DRC 0/0 · PlatformIO 真机编译 PASS | [打开 3D 驾驶舱](https://mouseart2025.github.io/ai-digital-fabrication/showcase/epaper-mmwave-sign/) |
| **端侧 AI 视觉双轴追踪云台** | AI 盲测精选（pilot-05） | XIAO ESP32-S3 · Grove Vision AI V2 · 双 ES08A · 62° 视场扩口 | 9×STL 水密 & 双轴扫掠 0 干涉 · KiCad 9 原理图 ERC 0 & PCB DRC 0/0 · 真机编译 PASS | [打开 3D 驾驶舱](https://mouseart2025.github.io/ai-digital-fabrication/showcase/vision-ai-gimbal/) |
| **桌面智能语音交互终端** | AI 盲测 **v0.5 保留集满分**（pilot-06） | Ø150 扁圆声学盒 · reSpeaker XVF3800 · MAX98357A · 物理 DPDT 硬静音 | 5×STL 水密 · 双面覆铜 PCB DRC 0/0（0 锯齿）· KiCad 9 原理图 ERC 0 | [打开 3D 驾驶舱](https://mouseart2025.github.io/ai-digital-fabrication/showcase/voice-hub/) |
| **桌面智能微气候浇花器** | AI 盲测 **Wave 4 保留集满分**（pilot-07） | XIAO ESP32-S3 · 干湿分舱 ≥6mm 围堰 + 滴水弯 · 5V 水泵续流保护 · 抽屉水箱 | 8×STL 水密 · KiCad 9 原理图 ERC 0 & PCB DRC 0/0（0 锯齿）· 防干烧单测 | [打开 3D 驾驶舱](https://mouseart2025.github.io/ai-digital-fabrication/showcase/smart-planter/) |
| **桌面旋钮快捷键/MIDI 控制台** | AI 盲测 **Wave 4 保留集满分**（pilot-08） | XIAO ESP32-S3 · 12° 倾角机身 · 4×MX 机械轴定位板 · EC11 滚花旋钮 · 4 路导光柱 | 8×STL 水密 · KiCad 9 原理图 ERC 0 & PCB DRC 0/0（0 锯齿）· 32 项单测 | [打开 3D 驾驶舱](https://mouseart2025.github.io/ai-digital-fabrication/showcase/macro-knob-deck/) |
| **混合工艺智能分类垃圾桶** | AI 盲测精选（pilot-03） | 3mm 桦木板激光切割壳体 + 3D 打印舵机连杆 + XIAO 主控 PCB | 激光/3D 混合结构 · KiCad 9 DRC 0 错 · 适合 1 天工作坊复现 | [打开 3D 驾驶舱](https://mouseart2025.github.io/ai-digital-fabrication/showcase/smart-bin/) |

---

## 3. 我们沉淀的专有工程知识体系（为什么 AI 不再“瞎画”？）

通用大模型并不缺写代码的能力，真正缺的是**经过实验室与工厂实测验证的硬件专有知识**。本仓库把柴火创客空间 × Seeed Studio 一线工程经验、Fab Academy 教学实录与多轮 AI 盲测踩坑，系统化沉淀为四层可直接被 Agent 检索和门禁脚本执行的专有知识资产（详见 [knowledge/README.md](knowledge/README.md)）：

| 知识资产层 | 规模与目录 | 解决的核心工程问题 |
|---|---|---|
| **10 套垂类工程域包** | `knowledge/domains/` + `catalog/<domain>/` + 专用门禁 | 覆盖 **电源锂电、激光护罩、桌面 IoT、微型无人机、传动机构、声学音频、光学透光、户外防雨、CNC 铣削夹具、高功率散热**，将领域物理红线（如推重比、干湿围堰、透波窗厚、散热通道）编码为可执行规则 |
| **41 张实证避坑经验卡 & 5 篇阶段复盘** | `knowledge/lessons/LSN-0001~0041`、`knowledge/reviews/REVIEW-0001~0005` | 全部源于真实项目与人机盲测对标（如 KiCad 9 `ZONE_FILLER` 防段错误、非凸环形放样防封盘、有机外壳+参数化内胆混合管线 `LSN-0033`、激光 SVG 真几何门禁与 2D→3D 单源拼板驾驶舱 `LSN-0034~0035`、激光效果图→3D 切片三轨路由 `LSN-0036`），并配套项目级 `log/pitfalls.yaml` 活体账本持续回流 |
| **29 篇前沿调研卡 & Fab Academy 三届案例收割** | `research/RES-0001~0029`、`knowledge/harvest/`（2024–2026） | 跟踪并本地实测 AI+CAD/EDA 前沿管线（轮廓保真、Sculta Rust B-Rep、双引擎 PCB、有机外壳混合管线 `RES-0020`、激光切割结构谱系与 Fab Academy 收割 `RES-0021`、xTool 多光源/HPI 计算制造与光学热安全工艺 `RES-0022`、3D→2D 激光切片开源仓库与三轨路由 `RES-0023`、创客传动原语与单源运动学 Schema `RES-0024`），同时拆解 Fab Academy 2024–2026 人类学员真实作品，把“人类作者赢在哪”转化为硬门禁 |
| **278 张实测 COTS 卡 & 211 款 3D 实模** | `catalog/seeed-cots/`、`catalog/models/`、`catalog/capability_index.json` | 标注 `E0–E3` 证据等级、真实孔距与实验室 3D 打印/激光公差基线；211 款归一化多材质 `.glb` 实模（181 款内置标定接口坐标、865 个已核验接口；`calibrate_ports` 211/211 PASS）与能力索引 v1.1（238 款规范模块）支撑 Stage 0 主动发现、真实网格碰撞/插拔门禁与 2D/3D 物理接线同源生成 |

---

## 4. 怎么用？（按你的角色选一条路）

### 角色 A｜创客教师 / 课堂展示（0 代码，1 分钟上手）

1. **课堂/分享直接演示**：打开 [在线成果陈列馆](https://mouseart2025.github.io/ai-digital-fabrication/showcase/)（或参考 [《15 分钟现场演示节奏卡》](docs/DEMO-GUIDE-for-teachers.md)），用鼠标带着学生 360° 拆解 3D 结构、切「零件矩阵」、走分步装配，还可在右上角一键切换 **🌙 暗房 / ☀ 浅色**（投影仪或暗室演示更清晰）。
2. **直接复刻进实验室**：参考标杆项目的 [《实物制造与拍照记录说明书》](projects/01-fab-genome/reproduction/manufacturing-guide.md) 与 [《物理验收总清单》](projects/01-fab-genome/reproduction/verification-checklist.md) 开展教学。
3. **没有编程环境也能参与共创**：见 [《创客教师共创指南》](CONTRIBUTING.md)（含**用豆包 / ChatGPT / Kimi / Claude 网页版直接参与的方法**）。

---

### 角色 B｜用 AI 从零做一个新硬件（渐进式 4 步协作 · 推荐）

> **核心理念**：不要让 AI 在一轮聊天里“一杆子插到底”吐出一堆无法修改的文件。本仓库采用 **v0.7.0 渐进式活文档驾驶舱**：第一轮聊完需求就能在浏览器看到项目驾驶舱框架，随后每拍板一个阶段，3D 模型、外观方案、电路 PCB 与验收单就会逐格点亮。

#### 第 1 步：把仓库交给你的 AI 编程/工作台工具

支持 **WorkBuddy、Cursor、Claude Code、Gemini CLI、Windsurf** 等任意能读写本地目录的 AI 工具：

```bash
git clone https://github.com/mouseart2025/ai-digital-fabrication.git
cd ai-digital-fabrication
```

- 在工具中打开 `ai-digital-fabrication` 目录（AI 会自动读取根目录 `AGENTS.md` / `.cursorrules` / `CLAUDE.md`）。
- 如果使用支持联网执行命令的 Agent（如 WorkBuddy），也可以直接把本仓库 GitHub 链接发给它，让它先克隆到本地工作区再开始。

#### 第 2 步：首轮启动 —— 对齐需求 + 立刻点亮骨架驾驶舱（Stage 0）

在对话框复制粘贴下方提示词（把括号里换成你的想法）：

```text
请先阅读根目录的 AGENTS.md，按 6 阶段门禁流帮我做一个新硬件项目，项目目录建在 projects/ 下：
【我想做一个：放在书桌上的番茄钟旋钮，用 XIAO ESP32-C3 + EC11 编码器 + 环形灯带，桌面 FDM 3D 打印，Type-C 供电】

请先停留在 Stage 0：
1. 用 3–5 个简短问题跟我对齐尺寸、交互、供电与手头制造设备；
2. 达成一致后生成 1 页纸 prd.md，并立刻用 tools/fab_cockpit/build_cockpit.py 编译出 Stage 0 骨架版驾驶舱（guide/index.html）；
3. 等我确认后再进入下一步，先不要写 3D 建模或 PCB 代码。
```

> **此时你就能看到**：浏览器打开 `projects/<项目名>/guide/index.html`，顶部的 `S0 → S5` 进度条已点亮 `S0`，页面展示你的 PRD 基线，尚未开始的 3D 与 PCB 区块以待点亮占位卡呈现。

#### 第 3 步：多外观方案比选拍板（Stage 1 → Stage 2）

确认 `prd.md` 后，直接回复：

```text
PRD 确认没问题，进入 Stage 1：请给出 2–3 套风格不同的外观工业设计方案（如极简桌面风 vs 趣味造型风），说明各自优缺点与打印耗时，写入 cockpit-manifest.json 的 concept_options 并重新编译驾驶舱，我对比完拍板后再锁参建模。
```

你在浏览器驾驶舱里点击对比不同外观方案并拍板，AI 再查 `catalog/` 实测器件卡锁死尺寸与接口（Stage 2）。

#### 第 4 步：分段生成 + 跨阶段新开会话防卡死（Stage 3 → Stage 5）

硬件工程横跨 **3D 机械 → 原理图与 PCB → 固件与总装**，**强烈建议分阶段推进**，每过一个硬门禁就刷新一次驾驶舱：
- **Stage 3A（机械结构）**：生成参数化 CAD 与 STL → 跑通 `dfm_gate.py`（水密 + 0 干涉）→ 刷新驾驶舱点亮 **3D 视口**。
- **Stage 3B（电子与 PCB）**：生成原理图与 2 层覆铜 PCB → 跑通 `kicad_gate.py`（ERC 0 错 / DRC 0 错）→ 刷新驾驶舱点亮 **PCB 蓝图**。
- **Stage 3C（固件与交付）**：编写固件与主机单测 → 跑通 `firmware_gate.py` 与 `package_gate.py` → 导出制造总包 ZIP。

> **实测防卡死技巧（重要）**：如果同一个聊天窗口已经很长，**不要硬撑着继续跑 PCB 或固件**（上下文过长容易触发模型压缩循环或报错）。随时**新开一个会话**，粘贴下面这句接力提示词即可无缝续接：
> ```text
> 请阅读根目录 AGENTS.md 以及 projects/<你的项目名>/ 下已有文件（prd.md、genome 与 guide/cockpit-manifest.json）。当前已完成【机械 3D 与 dfm_gate】，请继续推进【原理图与 2 层 PCB 并跑通 kicad_gate.py】，完成后重新编译驾驶舱。
> ```

> 更详细的图文步骤与环境准备，见 [《3 分钟上手指南》](docs/START-YOUR-PROJECT.md)。

---

### 角色 C｜开发者 / 实验室直接调用工具链与硬门禁（CLI 速查）

- **轻量起步（零重依赖）**：仅需 **Python 3.9+** 即可运行仓库校验、STL 水密检查与驾驶舱编译（高级 3D 布尔运算可选安装 `manifold3d`）。
- **完整硬门禁（强烈推荐）**：
  - [KiCad 9.0+](https://www.kicad.org/download/)：启用原理图 ERC、原生 C++ `ZONE_FILLER` 铺铜、PCB DRC 与 Gerber/SVG 蓝图导出。
  - `arduino-cli` 或 PlatformIO：启用 ESP32/MCU 固件真实编译验证。

```bash
# 0. 一键环境体检与三级工坊档位检查（starter / maker-pro / fablab-full）
python3 scripts/doctor.py --profile maker-pro

# 1. 校验整个仓库的器件卡、3D 实模、文档与链接完整性
python3 scripts/validate_repo.py

# 2. 校验 3D STL 水密流形与 COTS 实模碰撞/插拔门禁
python3 tools/fab_gates/stl_gate.py <你的STL目录>
python3 tools/fab_gates/cots_clearance_gate.py <你的项目>/guide/cockpit-manifest.json

# 3. 编译 2 层 PCB + 自动导出 JLCPCB SMT BOM/CPL（可加 --skip-kicad 零依赖运行）
python3 tools/fab_pcb/build_pcb.py <pcb-manifest.json> -o <输出目录>

# 4. 探测可选 EasyEDA Pro CLI 适配器（4 层板 / 立创库 / STEP 导出，未装自动回退）
python3 tools/adapters/easyeda_cli/bridge.py --probe

# 5. 将清单编译为离线 WebGL 3D 驾驶舱（v1.5 多页，支持 Stage 0 空骨架与 -o 指定输出）
python3 tools/fab_cockpit/build_cockpit.py <你的项目>/guide/cockpit-manifest.json
```

---

## 5. 邀请创客教师与开源伙伴一起共创

AI 时代最稀缺的不是“更会聊天的模型”，而是**一线教师用游标卡尺量出来的真实孔距、在课堂踩过的真实机电坑，以及贴近学生的真实题目**。

你不需要会写 Python，也不需要熟悉 Git 命令行——**15 分钟就能通过 GitHub Issues 中文表单完成一次共创**（详见 [《创客教师共创指南》](CONTRIBUTING.md)）：

1. **量一张实测器件卡**：量出常用传感器/舵机/屏幕的外形与孔距，补进 `catalog/seeed-cots/` 或对应 `catalog/<域包>/`，让全网 AI 不再瞎猜尺寸。
2. **投稿一道真实课堂题目**：把创客课作业或竞赛题写成 1 页需求卡，我们用多个大模型盲测并把 3D 驾驶舱反哺课堂。
3. **校准你的实验室公差**：分享你们学校 3D 打印机与激光切割机的实测装配间隙。
4. **沉淀一条防踩坑经验**：把学生和 AI 最常犯的机电错误写成经验卡 `LSN-XXXX`，写入规则后全网 Agent 永久避坑。
5. **认领一次实物打样验收**：从 `showcase/` 挑一个项目打印或打板，反馈实物装配体验。

---

## 6. 仓库结构与文档索引

<details>
<summary>点击展开完整目录结构与核心文档索引</summary>

```text
.
├── AGENTS.md             # 面向 AI Agent 的统一工程契约与安全红线（AI 入口）
├── CONTRIBUTING.md       # 创客教师与开源伙伴共创指南（含零代码与通用 AI 参与法）
├── showcase/             # 精选离线/在线交互式 3D 驾驶舱成果陈列馆（15 个陈列项目 + Project 01 共 16 个）
├── catalog/              # 278 张实测 Seeed 与域包 COTS YAML 卡 + 211 款 3D 实模 + 能力索引 v1.1 + 场景 Profile + 实验室公差表
│   ├── seeed-cots/       #   Seeed XIAO / Grove 基线卡
│   ├── models/           #   211 款归一化多材质 .glb 实模（181 款标定接口坐标、865 个已核验接口）
│   └── <domain>/         #   power-battery · laser-enclosure · desktop-iot · micro-uav · motion-mechanism · acoustic-audio · optics-light · outdoor-weatherproof · cnc-milling-fixture · thermal-highpower
├── tools/                # 确定性工具链（fab_render / fab_gates / fab_cockpit v2.2 / fab_pcb 含 JLCPCB SMT BOM/CPL / fab_sch / fab_cad / fab_wiring / fab_models / adapters 专业工具箱适配层）
├── evals/                # Fab Academy 影子盲测题库与自动评分裁判脚本
├── projects/             # 端到端数字制造标杆项目（Project 01 机械含羞草全套日志与制造包）
├── knowledge/            # 41 条实证经验卡（LSN-0001~0041）、5 篇阶段复盘（REVIEW-0001~0005）、10 套域包与 Fab Academy 2024–2026 收割
├── research/             # 前沿 AI + EDA/CAD 调研证据卡（RES-0001~0029）
├── skills/               # Fab Academy 2026 能力骨架与技能点卡片
├── context/              # 柴火实验室设备、材料与板厂工艺基线（Lab Profile）
├── docs/                 # 上手指南、教师演示节奏卡与系统架构文档（ARCH v0.3）
├── scripts/              # 仓库校验（validate_repo.py）、新项目脚手架与盲测编排脚本
└── templates/            # PRD、器件卡、经验卡、实验与复盘标准模板
```

- **在线文档站**：[https://mouseart2025.github.io/ai-digital-fabrication/](https://mouseart2025.github.io/ai-digital-fabrication/)
- **新手与演示**：[3 分钟上手指南](docs/START-YOUR-PROJECT.md) ｜ [15 分钟教师现场演示节奏卡](docs/DEMO-GUIDE-for-teachers.md) ｜ [创客教师共创指南](CONTRIBUTING.md)
- **架构与契约**：[AI Agent 协作契约（AGENTS.md）](AGENTS.md) ｜ [系统架构 ARCH v0.3](docs/ARCH-v0.3-self-evolving-fab-agent.md) ｜ [实验室基线（Lab Profile）](context/lab-profile.md)
- **标杆项目日志**：[Log 00 创意](projects/01-fab-genome/log/log-00-ideation-and-precedents.md) ｜ [Log 03 参数化 CAD](projects/01-fab-genome/log/log-03-parametric-cad.md) ｜ [Log 06 自制 2 层 PCB](projects/01-fab-genome/log/log-06-pcb-design-and-bringup.md)

</details>

---

## 7. 适用边界与安全声明

- **当前生态重心**：实测器件库优先覆盖 **Seeed Studio XIAO + Grove** 教学常用生态，结构工艺聚焦桌面 **FDM 3D 打印、激光切割与 2 层 FR-4 PCB**；非常欢迎社区扩展 ESP32/RP2040/Arduino/树莓派等其他生态器件卡。
- **物理安全红线**：自动化门禁能大幅消灭几何破面、短路、漏连与尺寸臆造，但**不能替代人类实物核验**。投板打样、首件试装、限流通电、散热测试与所有涉及市电/锂电安全的操作，必须由人类在实验室按规程亲自确认。

---

## 8. 开源协议（License）

本项目采用**代码与内容双协议**，方便个人创客、学校课堂与开源社区放心使用、修改与再分发：

| 仓库内容范围 | 适用协议 | 简要说明 |
|---|---|---|
| **代码、工具链、生成器与嵌入式固件**（`tools/`、`scripts/`、`firmware/` 等） | **[MIT License](LICENSE)** | 可自由用于个人、教学或商业项目，保留版权声明即可 |
| **文档、教案、经验卡、器件实测卡与开源硬件设计**（`docs/`、`knowledge/`、`catalog/`、`projects/`、`showcase/` 的 CAD/PCB 设计） | **[CC BY-SA 4.0](LICENSE-CONTENT.md)** | 可自由教学、改编与分享，需署名来源并以相同协议回馈社区 |

**基线参考**：[Fab Academy 2026 Schedule](https://fabacademy.org/2026/schedule.html) ｜ [Fab Academy 2026 Weekly Assignments (ChaiHuo)](https://fabacademy.org/2026/labs/chaihuo/docs/assignments_requirements/)
