# A1 mini 远程驾驶舱盒子（`03-a1mini-remote-cockpit`）

本项目基于 `ai-digital-fabrication` 开源数字制造底座（v0.11.0）创建，遵循 Fab Academy 6 阶段渐进式活文档与真引擎硬门禁流程。

## 推进清单
- [x] **Stage 0｜需求 PRD & 骨架驾驶舱**：完善 [prd.md](prd.md)，编译 Stage 0 `guide/index.html` 并人工签核
- [x] **Stage 1｜外观比选 & 正交三视图标定**：已选定 56×56×20 套筒 + Y 负方向伸臂方案并锁定 `form_proportions`
- [x] **Stage 2｜实测尺寸与约束锁定**：已锁定 [electronics/pcb/constraints.yaml](electronics/pcb/constraints.yaml)；剩余实测均以 W-01…W-07 waiver 记录，禁止视为已测
- [ ] **Stage 3｜分段机电软同源生成**：3A 参数化 3D 与 STL → 3B KiCad 原理图 + **单面 THT 载板**（`generators/pcb_gen.py`，非 2 层编译流）→ 3C 同源 2D 接线图、固件与 BOM
- [ ] **Stage 4｜真引擎硬门禁自检**：通过 `dfm_gate.py --render` + `ortho_measure.py compare`（Silhouette IoU ≥ 0.85）+ `kicad_gate.py` + `firmware_gate.py` + `visual_gate.py`
- [ ] **Stage 5｜交互驾驶舱与实物制造**：补齐 `context_volumes`（优先用 `shape: "cots_model"` 引入真实 3D 实模）与 `wiring_manifest`，重新编译 `guide/index.html` 与 6 目录制造 ZIP 并记录实物首件照片
