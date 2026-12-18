# `catalog/models/` — 标准化 COTS 3D 硬件模型库

本目录存放经过合规校验的标准化 COTS 硬件 3D 实模（glTF 2.0 `.glb` + `.meta.json`），供以下工程环节直接复用：

1. **3D 机械装配驾驶舱**（`tools/fab_cockpit/build_cockpit.py`）：`context_volumes` 中使用 `"shape": "cots_model"` 自动加载真实多材质 3D 硬件，替代纯色方块/圆柱占位。
2. **1:1 工程剖面图**（`tools/fab_cad/profiles.py`）：直接对 `.glb` 网格做 Z-Up 平面切片，与 3D 打印外壳 STL 叠加校验内部净空与干涉。
3. **3D 物理接线图**（`tools/fab_wiring/wiring_3d.py`）：与 2D `wiring-manifest.json` 同源，生成真实模块 + 3D 线束的可交互物理接线视图。

## 当前内置库统计

- **索引文件**：`catalog/models/manifest.json`
- **Seeed Studio 官方开源模型**（`catalog/models/seeed/`）：共 **68** 款（覆盖 XIAO 系列主控、Grove Shield 与 8 款常用 Grove 传感器/执行器、Round Display、ePaper 电子纸驱动与显示模组、24GHz mmWave、Wio-E5 等，全部经 Seeed 官方 3D CAD 规范化入库；总磁盘占用约 **13.74 MB**，体检 `PASS=58 / WARN=10 / FAIL=0`）。

## 目录结构

```text
catalog/models/
├── manifest.json                 # 全局模型索引（id / sku / glb / bbox_zup_mm / compliance_status）
├── README.md                     # 本说明
└── <vendor>/
    └── <slug>/
        ├── <slug>.glb            # 标准 glTF 2.0 多材质实模（Y-Up，底面中心归零，mm）
        └── <slug>.meta.json      # Z-Up 包围盒、面数、材质、合规报告与端口定义
```

如需导入你自己的 STEP / IGES / STL / GLB 模型，请参阅 [`docs/3d-model-ingestion-guide.md`](../../docs/3d-model-ingestion-guide.md)。
