---
name: slicer-cli
description: Optional Maker-Pro adapter for headless FDM slicing estimates (real filament grams, print time, layer count, and slicer-level support detection) via OrcaSlicer, Bambu Studio, or PrusaSlicer CLI.
---

# Headless FDM Slicer CLI Adapter

Use this optional adapter when you want **real slicer-computed print telemetry** (filament grams, estimated print time, layer count, and actual slicer support toolpath detection) beyond `tools/fab_gates/dfm_gate.py`'s pure-geometry overhang checks.

## 1. Probe & Fallback First
Always probe local slicer availability first:

```bash
python3 tools/adapters/slicer_cli/bridge.py --probe --json
```

- **Supported slicers (AGPL-3.0, strictly subprocess-isolated)**:
  - `orca-slicer` / `/Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer`
  - `bambu-studio` / `/Applications/BambuStudio.app/Contents/MacOS/BambuStudio`
  - `prusa-slicer` / `prusa-slicer-console` / `/Applications/PrusaSlicer.app/Contents/MacOS/PrusaSlicer`
  - Custom override via `FAB_SLICER_BIN`
- **Graceful Fallback**: If no slicer binary is installed, `SlicerBridge.slice_estimate()` automatically falls back to pure-Python STL signed-volume estimation (`source: "geometry_fallback_e2"`) and `tools/fab_gates/dfm_gate.py` without blocking the workflow.

## 2. Read-Only Estimation & Audit Trail
Run a read-only estimate against any exported STL (slices into a temporary directory and deletes intermediates automatically):

```bash
python3 tools/adapters/slicer_cli/bridge.py --estimate design/exports/lower_shell.stl --material petg --json
```

- **Read-Only Default**: Exporting `.3mf` directly into a user workspace requires explicit `allow_write=True` in `SlicerBridge.slice_estimate(..., export_3mf_path=..., allow_write=True)`.
- **Support Honesty**: `support_detected` is `true` only when real `;TYPE:Support` toolpath blocks appear in the sliced `.gcode` / `.gcode.3mf`. Geometry fallback always reports `source: "geometry_fallback_e2"` so it is never confused with a real slicer run.

## References
- Adapter contract: `tools/adapters/README.md`
- Architecture survey: `research/RES-0019-agent-toolbox-ecosystem-and-adapter-architecture.md`
