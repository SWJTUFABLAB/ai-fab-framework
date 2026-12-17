# 3D 标准件模型引入规范与用户指南（COTS 3D Model Ingestion Guide）

本指南面向 `ai-digital-fabrication`（`ai-df`）用户与贡献者，说明如何将自有或第三方硬件模块的 3D 模型（STEP / IGES / STL / GLB / ZIP）规范化处理后，接入主仓标准件模型库、3D 机械装配驾驶舱、1:1 工程剖面图以及 3D 物理接线图。

## 1. 支持的源格式与处理管线

| 输入格式 | 推荐度 | 色彩/材质保留 | 依赖要求 |
| :--- | :--- | :--- | :--- |
| **`.step` / `.stp`**（推荐） | ★★★ | 完整保留 STEP 装配体多材质颜色（PCB 绿/黑、USB-C 银色壳、金手指、白色排针/Grove 座） | `cascadio` + `trimesh` + `numpy` |
| **`.igs` / `.iges`** | ★★☆ | 保留基础曲面颜色 | `cascadio` + `trimesh` + `numpy` |
| **`.glb` / `.gltf`** | ★★★ | 原生 glTF 2.0 PBR 材质 | `trimesh` + `numpy`（驾驶舱读取为 0 依赖纯 stdlib） |
| **`.stl`** | ★☆☆ | 单色网格（无材质色，适合外壳/机械结构件） | `trimesh` + `numpy` |
| **`.zip`** | ★★★ | 自动解压并选取内部最大的 `.step/.stp/.igs/.iges/.glb/.stl` | 同上 |

> **零运行时依赖原则**：`tools/fab_models/glb_io.py`、`tools/fab_cockpit/build_cockpit.py`、`tools/fab_wiring/wiring_3d.py`、`tools/fab_cad/profiles.py` 与 `scripts/validate_catalog.py` 全部为 **100% Python 标准库零依赖**。仅在执行 STEP/CAD 离线转换入库（`convert_model.py` / `batch_convert.py`）时需要安装可选依赖：
> ```bash
> pip install cascadio trimesh numpy
> ```

## 2. 坐标与单位规范（强制一致）

为同时兼容 WebGL/glTF 生态与 `ai-df` 机械制造坐标系，所有入库模型严格执行以下约定：

1. **单位**：一律为 **毫米（mm）**。
   - 若上游 STEP 以英寸（inch）或米（m）导出（例如 12 mm 模块变成 304.8 mm），转换时必须传入 `--scale` 修正（英寸转毫米：`--scale 0.03937007874`；米转毫米：`--scale 1000`）。
2. **存储格式（`.glb`）**：标准 glTF 2.0 **Y-Up**（`+Y` 朝上），原点位于底面中心 `(X_center = 0, Y_min = 0, Z_center = 0)`，PCB 主板默认平放于水平面。
3. **工程读取（`ai-df` 机械/剖面/接线坐标系）**：`tools/fab_models/glb_io.py` 在读取 `.glb` 时自动执行右手系 `+90°` 绕 X 轴变换：
   $$(x, y, z)_{\text{Z-Up}} = (x, -z, y)_{\text{glTF Y-Up}}$$
   从而保证在 3D 驾驶舱、1:1 剖面切片与 3D 接线图中，所有模型**底面自然贴合 `Z = 0`、厚度沿 `+Z` 向上**，与 3D 打印外壳 STL 完全同坐标系。

## 3. 合规与体积门禁（Compliance Gates）

`convert_model.py` 与 `batch_convert.py` 会自动对每个模型执行 5 项体检，并写入 `<slug>.meta.json`：

| 检查项 | 门禁类型 | 判定标准 | 处理方式 |
| :--- | :--- | :--- | :--- |
| 网格非空且尺寸合理 | **FAIL（阻断）** | 三角面数 `> 0`，且三维包围盒在 `1 mm ~ 500 mm` 之间 | 超出 500 mm 常见于单位错误，用 `--scale` 修正 |
| 接地与居中校验 | **FAIL（阻断）** | 规范化后底面 `Z_min ≈ 0`（误差 `≤ 0.2 mm`）且 `X/Y` 居中 | 自动执行；若原始朝向侧立，用 `--auto-flat` 或 `--rotate-x/y/z` 校正 |
| 色彩材质保留 | **INFO** | 自动记录提取到的 PBR 材质数量与主色 | STEP 导出建议保留装配体颜色 |
| 单体体积预算 | **WARN（软预算）** | 推荐 `≤ 250 KB`（硬上限 `2000 KB`） | 工具内置自适应曲面离散容差（`0.10 → 0.18 → 0.30 → 0.50 → 0.80`）自动压体积 |
| 单体三角面预算 | **WARN（软预算）** | 推荐 `≤ 12,000 tris`（复杂电子纸/屏显总成允许放宽至 `WARN`） | 不影响驾驶舱运行，构建期仍会做 16-bit 量化压缩 |

## 4. 快速上手：导入你自己的 3D 模型

### 4.1 单模型转换与体检

```bash
python3 tools/fab_models/convert_model.py \
  /path/to/my-sensor.step \
  --vendor custom \
  --id my-tof-sensor \
  --category sensor \
  --sku "MY-TOF-001" \
  --out-root catalog/models
```

常用修正参数：
- `--scale 0.03937007874`：修正英寸导出的 STEP 文件（如 `304.8 mm → 12.0 mm`）
- `--rotate-x 90` / `--rotate-y 90` / `--rotate-z 90`：手动修正朝向（默认自动检测最薄轴作为高度 `--auto-flat`，如需禁用加 `--no-auto-flat`）
- `--with-envelope-stl`：可选同时生成 Z-Up 二进制包络 `.envelope.stl`（默认不生成以节省仓库体积；随时可用 `glb_io.py` 按需导出）
- `--preview-dir /tmp/previews`：生成纯 NumPy 等轴测预览图，便于肉眼核验朝向与比例

转换完成后将在 `catalog/models/custom/my-tof-sensor/` 下生成：
- `my-tof-sensor.glb`（规范化多材质 glTF 2.0 实模）
- `my-tof-sensor.meta.json`（Z-Up 包围盒、面数、材质色、合规报告与端口定义占位）

### 4.2 批量处理整个文件夹并生成离线审核表

```bash
python3 tools/fab_models/batch_convert.py \
  /path/to/raw-models-folder \
  --vendor custom \
  --out-root catalog/models \
  --audit-html /tmp/models-audit.html
```

批量工具会自动：
1. 递归扫描目录内的 `.zip` / `.step` / `.stp` / `.igs` / `.iges` / `.glb` / `.stl`；
2. 逐一规范化、自适应压缩体积、执行合规体检；
3. 更新全局索引 `catalog/models/manifest.json`；
4. 在 `/tmp/models-audit.html` 生成带等轴测预览图与 PASS/WARN/FAIL 徽章的离线审核页。

### 4.3 零依赖检查已有 `.glb` 模型

无需安装 `trimesh`，用纯标准库即可随时查看任意 `.glb` 的 Z-Up 尺寸、面数与材质颜色：

```bash
python3 tools/fab_models/glb_io.py catalog/models/seeed/xiao-esp32s3/xiao-esp32s3.glb
```

## 5. 绑定到 COTS 硬件卡片（可选但推荐）

如果你为该模块编写了 `catalog/<domain>/<id>.yaml` 硬件规格卡片，可在卡片末尾增加 `model_3d` 字段：

```yaml
model_3d:
  id: "xiao-esp32s3"
  glb: "seeed/xiao-esp32s3/xiao-esp32s3.glb"
  meta: "seeed/xiao-esp32s3/xiao-esp32s3.meta.json"
  bbox_zup_mm: [22.48, 17.78, 4.46]
  glb_size_kb: 154.73
  glb_tris: 7338
  source: "Seeed Studio Official GrabCAD (normalized Z-Up -> glTF Y-Up)"
```

运行 `python3 scripts/validate_catalog.py` 或 `python3 scripts/validate_repo.py` 时，校验器会自动验证 `model_3d.glb` 路径是否存在，防止断链。

## 6. 在项目工程中调用 3D 模型

### 6.1 3D 机械驾驶舱（`guide/cockpit-manifest.json`）

在 `context_volumes` 中使用 `"shape": "cots_model"`，通过 `model`（自动查 `catalog/models/manifest.json`）或直接通过 `glb`（相对/绝对路径，适合私有项目自定义模型）引入真实多材质 3D 硬件：

```json
"context_volumes": [
  {
    "id": "mcu-xiao",
    "name": "XIAO ESP32-S3 实模",
    "shape": "cots_model",
    "model": "xiao-esp32s3",
    "position": [0, 0, 12.0],
    "rotation_deg": [0, 0, 90],
    "category": "electronics",
    "note": "USB-C 朝向外壳后侧开孔"
  },
  {
    "id": "custom-sensor",
    "name": "自定义雷达模块",
    "shape": "cots_model",
    "glb": "../models/my-radar.glb",
    "position": [24, 0, 14.0],
    "rotation_deg": [0, 0, 0]
  }
]
```

编译器（`tools/fab_cockpit/build_cockpit.py`）会在构建期将 `.glb` 量化为 16-bit 索引网格，**零 CDN、零 Three.js 运行时开销**，并自动继承 3D 剖切、两点卡尺测距、爆炸视图、折痕边与深浅主题。

### 6.2 1:1 工程剖面图（`tools/fab_cad/profiles.py`）

调用 `slice_stls_to_section_svg()` 时，传入 `cots_models` 列表即可将真实 `.glb` 的真实截面轮廓直接叠加到外壳 1:1 工程剖面中，精准检查内部元器件干涉与净空：

```python
slice_stls_to_section_svg(
    stl_specs=[{"path": "base.stl", "name": "底座", "color": "#E07A22"}, {"path": "shell.stl", "name": "上壳", "color": "#3B82F6"}],
    out_path=Path("design/section-yz.svg"),
    plane="yz",
    cots_models=[
        {"name": "XIAO ESP32-S3", "model": "xiao-esp32s3", "position": (0, 0, 12.0), "rotation_deg": (0, 0, 0), "color": "#059669"},
    ],
)
```

### 6.3 2D / 3D 同源物理接线图（`wiring-manifest.json`）

在原有 2D 接线清单 `wiring-manifest.json` 中补充可选的 `layout_3d`（模块 3D 位姿、`.glb` 引用与端口出线方向）及每条网络的 `cable_type`（`grove_4pin` 4 芯防反接排线或 `single` 单芯线），然后在 `cockpit-manifest.json` 中加上 `"wiring_manifest": "../schematic/wiring-manifest.json"`：

```json
{
  "title": "XIAO + Grove 传感器接线",
  "mcu": {"id": "mcu", "name": "XIAO ESP32-S3", "pins_left": ["D4", "D5"], "pins_right": ["3V3", "GND"]},
  "right_modules": [{"id": "sensor", "name": "Grove Vision AI V2", "pins": ["SDA", "SCL", "VCC", "GND"]}],
  "nets": [
    {"from": "mcu.grove_i2c", "to": "sensor.grove", "kind": "grove", "cable_type": "grove_4pin", "label": "I2C Grove 4-Pin"}
  ],
  "layout_3d": {
    "cable_lift_mm": 18.0,
    "modules": {
      "mcu": {
        "model": "xiao-esp32s3",
        "position_mm": [0, 0, 0],
        "rotation_deg": [0, 0, 0],
        "ports": {"grove_i2c": {"pos_mm": [8.5, 0, 4.5], "axis": "+x"}}
      },
      "sensor": {
        "model": "grove-vision-ai-module-v2",
        "position_mm": [65, 0, 0],
        "rotation_deg": [0, 0, 180],
        "ports": {"grove": {"pos_mm": [18.0, 0, 5.0], "axis": "+x"}}
      }
    }
  }
}
```

编译驾驶舱后，第 `04` 节会自动呈现 **「2D 工程接线图 / 3D 物理接线图」** 双视图切换，3D 视图内含真实 COTS 模块、无扭曲平行传输 3D 线束、导线毫米长度统计与交互高亮图例。

## 7. 端口坐标（`ports`）标定约定

在 `<slug>.meta.json` 或 `wiring-manifest.json` 的 `layout_3d.modules.<id>.ports` 中，端口坐标均使用 **模块局部 Z-Up 毫米坐标**（原点为模块底面中心）：

```json
"ports": {
  "usbc": { "pos_mm": [-11.2, 0.0, 2.6], "axis": "-x", "type": "usb_c" },
  "grove_i2c": { "pos_mm": [10.0, 0.0, 6.2], "axis": "+z", "type": "grove_4pin" }
}
```

- `pos_mm`：接插件插口中心在模块局部坐标系下的 `[x, y, z]`（mm）。
- `axis`：线缆拔插/出线方向，支持 `+x` / `-x` / `+y` / `-y` / `+z` / `-z`。

## 8. 开源许可与贡献检查清单

提交新模型 PR 前请确认：
1. 源模型具备明确的开源或官方公开分发授权（严禁上传受 NDA 或未授权商业 CAD）；
2. 已通过 `convert_model.py` / `batch_convert.py` 规范化，无 `FAIL` 项；
3. 若仓库内已存在对应 `catalog/<domain>/<id>.yaml`，同步补充 `model_3d` 字段并确保 `python3 scripts/validate_repo.py` 0 错误通过。
