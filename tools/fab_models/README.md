# `tools/fab_models/` — COTS 3D 硬件模型规范化与零依赖读取工具集

本目录提供一套**双层解耦**的 COTS 3D 硬件模型工程工具：

- **运行时零依赖层（纯 Python stdlib）**：
  - `glb_io.py`：纯标准库解析标准 glTF 2.0 `.glb`（支持节点层级矩阵、材质分组、glTF Y-Up → `ai-df` Z-Up 坐标变换、按需导出二进制 `.stl` 包络、全局模型 slug 解析）。被 `build_cockpit.py`、`profiles.py` 与 `wiring_3d.py` 直接调用，无需用户安装任何第三方库。
- **离线入库转换层（可选依赖 `cascadio` + `trimesh` + `numpy`）**：
  - `convert_model.py`：单模型规范化工具，支持 `.step/.stp/.igs/.iges/.stl/.glb/.zip`，具备自适应曲面离散控体积、单位缩放修正（`--scale`）、自动平放（`--auto-flat`）、合规体检（PASS/WARN/FAIL）与等轴测预览图生成。
  - `batch_convert.py`：批量处理整个目录的原始 CAD 模型，自动生成/更新 `catalog/models/manifest.json` 与离线 HTML 审核总表。

## 常用命令

```bash
# 1. 零依赖查看任意 .glb 的 Z-Up 尺寸、面数与材质
python3 tools/fab_models/glb_io.py catalog/models/seeed/xiao-esp32s3/xiao-esp32s3.glb

# 2. 单模型转换入库（需 cascadio + trimesh + numpy）
python3 tools/fab_models/convert_model.py input.step --vendor custom --id my-board --out-root catalog/models

# 3. 批量转换目录并输出离线审核页
python3 tools/fab_models/batch_convert.py /path/to/raw-models --vendor seeed --out-root catalog/models --audit-html /tmp/audit.html

# 4. 运行单元测试
python3 -m unittest tools/fab_models/test_fab_models.py
```

完整规范、坐标系约定、端口标定方法与在驾驶舱/剖面/3D 接线中的调用示例，请参阅 [`docs/3d-model-ingestion-guide.md`](../../docs/3d-model-ingestion-guide.md)。
