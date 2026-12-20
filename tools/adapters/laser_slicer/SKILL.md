# 3D-to-2D Laser Slicer Adapter (`laser_slicer`)

Optional external subprocess adapter for **Track A** organic 3D-to-2D laser slicing (Waffle / Stacked / Radial / Curve / Folded), targeting [`marcelfarres/lamina`](https://github.com/marcelfarres/lamina) (see `research/RES-0023` and `knowledge/lessons/LSN-0036`).

## License & Core Isolation Boundary
- **Strict `subprocess` Isolation (AGPL-3.0)**: `marcelfarres/lamina` is licensed under **AGPL-3.0**. Never copy source code from `lamina` into this MIT repository and never `import` it in-process inside `tools/fab_*`. Always invoke it as an external CLI process via `subprocess.run(...)`.
- **Zero-Dependency Fallback**: When `lamina` / `LAMINA_CLI` / `LASER_SLICER_CLI` is not installed, fall back cleanly to `tools/fab_cad/laser_primitives.py` (Track C parametric CAD, `sample_catmull_rom_spline`, `cofifab_oblique_slot_width_mm`, `waffle_rib_panel_spec`, `audit_waffle_assembly`).

## Track A Pipeline (Organic Sculptures -> Waffle / Stacked SVG)
1. **Clean Manifold Input**: Raw AI Image-to-3D meshes (Hunyuan3D / Tripo / Meshy) often contain non-manifold edges or self-intersections. Always normalize scale and run Voxel Remesh / watertight verification (`tools/fab_gates/stl_gate.py`) before slicing.
2. **Keep Electronics in a Separate Plinth**: Never boolean-hollow a PCB/MCU/USB-C cavity inside the organic Waffle ribs (causes `Notch Intersects Hole`). Mount all electronics in a separate bottom laminated/finger-joint plinth and treat the upper Waffle cage as a hollow light diffuser.
3. **Subprocess Plan & Export (No Double Kerf)**: Invoke the external slicer in headless mode (`core.plan` -> `core.export` SVG/DXF + `core.solid` STL) with **slicer kerf OFF** if CAM software (LightBurn / xTool Studio / SmartCarve) applies kerf offset, or document `data-kerf-offset` explicitly so kerf is never doubled.
4. **Mandatory Downstream Gates**: Run `tools/fab_cad/laser_primitives.py:audit_waffle_assembly()` (connectivity, non-parallel cycle deadlock, `>= 3t` inter-slot ligament, CoM-over-hull tipping check) and `tools/fab_gates/laser_gate.py --svg <sheet.svg> --thickness <t>` before publishing.
