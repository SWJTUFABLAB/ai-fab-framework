# Image-to-3D Organic Shell Adapter (`image_to_3d`)

Optional external subprocess adapter for Stage 1B / Stage 3 organic outer-shell generation (see `research/RES-0020` and `knowledge/lessons/LSN-0033`).

## Contract & Core Isolation
- **Isolation**: `subprocess` only. Never import heavy PyTorch / Open3D / Blender / commercial SDK packages into `tools/fab_*` core modules.
- **Zero-Dependency Fallback**: When no local CLI or BYOK API key (`IMAGE_TO_3D_CLI`, `TRIPO_API_KEY`, `MESHY_API_KEY`, `HUNYUAN3D_ENDPOINT`) is configured, fall back directly to `tools/fab_cad/organic_shell.py` (`build_organic_shell_from_sdf()`).
- **Mandatory Post-Processing Bridge**: Raw AI-generated meshes are **never** sent straight to the slicer or cockpit. Always pass the raw mesh into `tools/fab_cad/organic_shell.py:build_organic_shell_from_stl()` to:
  1. Normalize scale and anchor bottom Z to the parametric COTS base `CollarContract`.
  2. Perform uniform-wall shelling (`wall_mm >= 2.6 mm`).
  3. Fuse a self-supporting conical collar (`taper_slope <= 0.78`, `<= 38 deg` overhang, zero flat interior ceiling).
  4. Extract a guaranteed-watertight 2-manifold STL via Kuhn Marching Tetrahedra (`open_edges == 0`).
  5. Export both assembly STL and `Z=0` print-ready STL, then run `dfm_gate.py` + `cots_clearance_gate.py`.
