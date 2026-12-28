---
id: LSN-0042
title: "三明治叠层 3D 爆炸自动分层、LED 避让窝攒尖屋顶免支撑与异形薄壳旋转内接校验"
type: lesson
skills: [fab-cockpit, fdm-dfm, dfma-assembly]
applies_to_domain: [mechatronics, consumer-product, iot-hardware, maker-props]
applies_to_process: [fdm, assembly, pcb]
applies_to_material: [pla, petg, fr4]
applies_to_mcu: [xiao-esp32c6, xiao-esp32s3, xiao-esp32c3]
lifecycle: validated_pattern
evidence: E2
created: 2026-12-28
related: [LSN-0041]
---

# LSN-0042 · 三明治叠层 3D 爆炸自动分层、LED 避让窝攒尖屋顶免支撑与异形薄壳旋转内接校验

## 1. 背景与实证来源（E2）

在双面 168 颗 WS2812B 定制载板版像素宝剑测试项目（`09-minecraft-smart-sword-pcb`，`231.2 × 36.9 × 231.2 mm` 沿 Y 轴对称三明治结构：核心框 + 前/后 LED PCB + 前/后镂空面板 + 前/后三色连筋像素块）中，暴露出 3 类高度通用的系统级管线问题，其中 3D 驾驶舱爆炸黏连缺陷已直接固化修复至主仓库编译器并补齐回归测试。

## 2. 核心经验与固化修复

### 2.1 驾驶舱 3D 爆炸视图：共享 `explode_dir` 导致三明治多层黏连
- **现象**：前侧 3 层（`led-pcb-front`、`panel-front`、`tiles-front-*`）均声明 `explode_dir: [0, -1, 0]`，后侧 3 层均声明 `[0, 1, 0]`；旧版 `getItemShift()` 对同向向量乘以相同标量且在 `explodeMode` 分支之前直接 `return`，导致 PCB 与面板/像素块同步平移零分离，且切换「径向」模式完全失效。
- **根因**：(a) 同向单位向量缺少按法向投影排序的分层倍率；(b) `explode_dir` 短路了模式切换；(c) 默认轴向硬编码 Z 轴，未识别薄型立式三明治的 Y/X 堆叠主轴。
- **固化规则**：
  - 新增 `computeExplodeLayerRanks()`：对共享同一归一化 `explode_dir` 且模长一致的零件，按 `(center - gCenter) · u` 聚类（`< 0.5 mm` 视为同层，确保三色共面像素块不撕裂），自动赋予从内到外 `0.40 → 1.30` 递增分层倍率；若 manifest 显式传入不等长向量则尊重人工倍率。
  - 新增 `autoExplodeAxis`：若装配包围盒 Y 或 X 跨度 `< 其余两轴最小值的 45%`，自动沿薄轴分层展开。
  - 「径向」模式不再被 `explode_dir` 短路，叠加径向扩散与薄轴分层间距。

### 2.2 导光像素块内侧 LED 避让窝平顶误触 `dfm_gate` 悬空门禁
- **现象**：像素块内侧面朝下打印时，`5.6 × 5.6 mm` 的 LED 避让平顶窝触发 `dfm_gate` `unsupported_flat_overhang` FAIL（判据：`nz < -0.95`，即与水平面夹角 `< 18.19°`）；浅倒角（`0.2 mm` 深）无法消除水平平顶。
- **通用解法**：将向下开口的 LED/元件避让窝设计为 **「直段（覆盖 LED 顶面 + ≥0.2 mm 间隙）+ ≥20° 四坡攒尖屋顶」**（如 `0.8 mm` 直段 + `22°` 攒尖，屋面法线 `nz = -0.927 > -0.95`），0 支撑一次通过 `dfm_gate`。

### 2.3 异形薄壳的 Stage 2 旋转内接搜索与充电口贴壁深度约束
- **现象**：`65 × 40 × 20 mm` 实测电池包在 `231.2 mm` 像素剑中空核心内水平/垂直放置均为 0 可行位；且侧置 USB-C 充电口若距外壳内壁 `> 1.6 mm`（叠加 `2.5 mm` 壁厚后超出插头金属壳长度），将无法插线充电。
- **通用解法**：异形/非矩形外壳在 Stage 2 锁参前，应对核心净空做 2D 栅格掩膜 + 多角度（含 45°/90°）内接搜索，并同步断言充电/调试口到外壁的插头可达深度；后续减薄迭代严格锁死外观 X/Z 轮廓，只压缩厚度轴（Y）层叠。

## 3. 落地到主仓库的自动化修复与回归测试

- **[`tools/fab_cockpit/build_cockpit.py`](../../tools/fab_cockpit/build_cockpit.py)**：新增 `autoExplodeAxis` 与 `computeExplodeLayerRanks()`，升级 `getItemShift()`，修复同向 `explode_dir` 三明治多层黏连、薄型立式装配轴向识别及「径向」模式被短路问题。
- **[`tools/fab_cockpit/test_build_cockpit.py`](../../tools/fab_cockpit/test_build_cockpit.py)**：新增回归测试 `test_sandwich_shared_explode_dir_auto_layers`，覆盖 3D 爆炸分层聚类、同层共面像素块不撕裂及径向模式兼容断言。
