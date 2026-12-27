# Changelog

All notable changes to the **AI Digital Fabrication** foundation are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses Semantic Versioning (`0.x.y` during E2 digital verification; `1.0.0` upon the first full E3 physical fabrication & caliper-calibrated loop).

## [0.22.0] - 2026-12-27

### Added (Native Multicolor `.3mf` Pipeline, 22-Printer Presets, Multi-Part COTS Contract & Cockpit v2.4 UI/UX Overhaul)
- **Cockpit v2.4 Precision Engineering Design System & Interaction Overhaul (`tools/fab_cockpit/build_cockpit.py`, `subpages.py`, `cockpit_i18n.py`)**:
  - Upgraded Light/Dark design tokens (complete `--brand`, `--surface`, `--border-strong`, `--danger`, `--shadow-sm/md`, `--font-mono`, `tabular-nums`, WCAG 2.1 AA contrast) across both homepage and all companion subpages (`manufacturing.html`, `doc-*.html`).
  - Added glassmorphic sticky topbar navigation (`.cockpit-topbar`) with dynamic section jump links, `IntersectionObserver` Scroll-Spy, and aligned theme/language controls.
  - Redesigned Section `00` into a 12-column Bento layout with full-width Goal card, auto-parsed visual State Machine flow cards (`BOOT`/`IDLE`/`SWING`/`COOLDOWN`/`SLEEP`), and a 7:5 Scope In (`✓` + bold lead-ins) vs. Scope Out (`✕`) split.
  - Added auto-collapsing 3D part-list categories (`> 12` parts), pinned `.3mf` + folded single-part STL delivery matrix (`<details class="dl-fold">`), and live `localStorage`-synced G1–G5 acceptance progress bars.
  - Refreshed 5 flagship multi-page showcases (`minecraft-smart-sword`, `aerodial-weather-dial`, `dosedial-6`, `focus-flip-90`, `knob-light-pomodoro`) with the v2.4 compiler.
- **Native Multicolor `.3mf` Exporter, 22-Printer Presets & Stage 5 `.3mf` Workbench (`tools/fab_cad/export_multicolor_3mf.py`, `research/RES-0028`, `research/RES-0029`)**:
  - Added pure-Python dual-dialect (`bambu_bbs` / `prusa_slic3r`) multicolor `.3mf` exporter with 22 mainstream 2025–2026 printer presets (including Bambu Lab P3C Swaptek 7-slot), separate bed-placed assembly objects with 2D footprint auto-layout, plate `model_instance` placement, and collision-free wipe tower corner coordinates (`default_wipe_tower_pos`).
  - Wired `printer_profile` & `print_plates` into Stage 0–5 and `manufacturing.html` `.3mf` plate workbench, plus `08-minecraft-smart-sword` 4-color flush `.3mf` flagship showcase.
- **Multi-Part COTS Schema, Solid & Fastener Gates (`MULTI-PART-01`, `COTS-COMPANION-01`, `COTS-HARNESS-01`, `DFM-SOLID-01`, `COTS-FASTENER-01`, `LSN-0040`, `LSN-0041`)**:
  - Enforced `tethered_multi_part` SKU schema, companion/harness consistency, solid geometry & fastener retention gates, and corrected `grove-rgb-led-stick` mounting hole geometry.

## [0.21.0] - 2026-12-26

### Added (PRD v0.5 Stage 0 Discovery & Preflight, Wave 5 COTS 3D Twin Library & Physical Mount Gates)
- **Stage 0 Hardware Path Routing, Capability Index v1.1 & BOM Preflight (`docs/PRD-v0.5-hardware-path-and-module-discovery.md`, `scripts/build_capability_index.py`, `scripts/query_catalog.py`, `tools/fab_gates/bom_preflight.py`, `scripts/harvest_catalog_gaps.py`)**:
  - Added two-tier low-token module discovery: `catalog/capability_summary.md` (`< 4 KB`) + `catalog/capability_index.json` (`interface_version: "1.1"`, **238** canonical modules, **207** with 3D twins, **103** `E2+`, **30** curated flagships, **9** canonical aliases merged via `catalog/capability_overrides.yaml`, `alt_skus`, and `assets` poly-budget metadata) + `< 50 ms` `query_catalog.py` CLI.
  - Added tri-state (`PASS / WARN / UNKNOWN`) `bom_preflight.py` checking pin budgets, I2C address collisions, peak current/voltage, mode-aware approximate envelopes (`cots-modular` / `hybrid-carrier` / `custom-pcb`), active faces/multi-body hints, and model trust levels.
  - Added reusable scene profiles (`catalog/profiles/{general,edu-aks-v2,fusion-badge}.yaml`) and `harvest_catalog_gaps.py` for `log/catalog-gaps.yaml` gap feedback.
- **Cockpit v2.2 Stage 0 3D BOM Workbench & Path-Aware Manufacturing Plan (`tools/fab_cockpit/build_cockpit.py`, `glb_mesh_loader.py`, `subpages.py`, `manifest-schema.md`)**:
  - Upgraded Section `00` with `hardware_mode` comparison cards, collapsible `bom_preflight` diagnostics, and `bom_slots` cards; upgraded Section `02` with a 1:1 Stage 0 3D BOM workbench (`stage0_max_tris=8000` high-poly bbox fallback keeping offline HTML `< 1.5 MB`); and dynamically trimmed `manufacturing.html` for `cots-modular` (0-solder) builds.
  - Wired `$.hardware_mode` and `$.bom_slots` into `tools/fab_ssot/dag.py` for incremental cross-path re-builds without invalidating untouched domains.
- **Wave 5 Seeed COTS Catalog & 3D Twin Expansion (`catalog/seeed-cots/`, `catalog/models/`, `tools/fab_models/build_proxy_glb.py`, `scripts/validate_catalog.py`)**:
  - Expanded the verified catalog to **278** COTS YAML cards and **211** normalized multi-material `.glb` models (**181** port-calibrated, **865** verified ports, `calibrate_ports.py --audit-all` **211/211 PASS**).
  - Upgraded SKU `104030087` (`round-display-xiao`) to a CAD-accurate twin (`Ø43.00 mm` PCB/lens, 3× `M2*3.5*1.2 mm` SMD blind nuts, 3D vector port axes) and calibrated Grove Beginner Kit (`110061162`) contour/ports/M3 holes.
  - Added `tools/fab_models/build_proxy_glb.py` (`seeed-proxy-spec/v1` parametric proxy compiler) and `validate_catalog.py` YAML↔GLB twin bbox & unit parity checks (`TWIN-SKU-01`, `TWIN-BBOX-01`, `GLB-UNIT-01`).
- **E3 Physical Mounting & Connector Keepout Hard Gates (`tools/fab_cad/cots_mount_boss.py`, `tools/fab_gates/cots_mount_gate.py`, `cots_clearance_gate.py`, `fab_check.py`, `AGENTS.md`)**:
  - Added Bambu Lab A1 E3-calibrated metal M2 self-tap boss generator (`Ø1.85 mm` default, nylon self-tap ban, PCB contact & floor-thickness checks) and `cots_mount_gate.py` (`COTS-M2-BORE-01`, `COTS-M2-FLOOR-01`, `COTS-M2-CONTACT-01`, `COTS-CONN-KEEPOUT-01`, `COTS-SHIELD-CANTILEVER-01`, SMD blind-nut depth enforcement), auto-wired into `fab_check.py`.
  - Extended `cots_clearance_gate.py` and `wiring_3d.py` with TF-slot / JST 1.25 / arbitrary 3D vector port axes and Grove Shield / stacked XIAO alias routing.

### Fixed (Upstream Toolchain Backports from `test24` & `DS-test6`)
- **Multi-Material COTS Submesh Step Propagation (`tools/fab_cockpit/build_cockpit.py`)**: `_expand_context_volumes()` now propagates numeric `step` to all `#m1..` submeshes so progressive assembly reveal keeps multi-material COTS models together.
- **Per-Component `ref_offset`, EC11 Inset Silkscreen & Custom Footprint Fields (`tools/fab_pcb/build_pcb.py`, `footprints.py`)**: added per-component `comp["ref_offset"]` override, inset `EC11_ENCODER` `F.SilkS` (`9.0 mm` width, `y = -5.8` top) clearing mounting legs while retaining `12.0×12.4 mm` on `F.Fab`, and optional `silk_lines` / `ref_offset` on `CUSTOM` footprints.
- **Visual Gate Nested Multi-Board PCB Discovery & Headless Chrome SVG Fallback (`tools/fab_gates/visual_gate.py`)**: added headless Chrome SVG-to-PNG fallback (`chrome-headless-svg`), recursive `rglob("*.kicad_pcb")` & nested `electronics/pcb/**/blueprint-*.svg` discovery, and `design/*concept*.png` `direct-png` fallback.

## [0.20.1] - 2026-12-25

### Fixed (KiCad 9 DRC Compatibility, Rotated Primitive 3D Rendering & Visual Gate Anchor Scrolling)
- **KiCad 9/10+ DRC Flag Compatibility (`tools/fab_gates/kicad_gate.py`, `test_kicad_gate.py`)**:
  - Gated `--refill-zones` on `kicad_cli` DRC invocations to KiCad `>= 10` only (`kicad_major >= 10`), preventing KiCad 9 CLI argument rejection while preserving `pcbnew.ZONE_FILLER` pre-refill on KiCad 9 and `--refill-zones` on KiCad 10/11+.
- **3D Cockpit Rotated Primitive `context_volumes` (`tools/fab_cockpit/build_cockpit.py`, `test_build_cockpit.py`)**:
  - Added pure-JS `primRotMatrix`, `primBBoxHalf`, and `primRotateBuffers` helpers so primitive `box` and `cylinder` `context_volumes` honor `rotation_deg` (`[rx, ry, rz]` XYZ Euler degrees) for WebGL vertex/normal/crease-edge buffers and rotated AABB bounds/span framing.
- **Playwright Fragment-Anchor Screenshot Alignment (`tools/fab_gates/visual_gate.py`)**:
  - Updated `_screenshot_cockpit_playwright()` to wait for initial DOM settle (`800 ms`), scroll any `#fragment` anchor target into view via `scroll_into_view_if_needed()`, and wait `2800 ms` before capturing WebGL/SVG section screenshots.

## [0.20.0] - 2026-12-25

### Added & Improved (Three-Tier B-Rep/CSG/SDF Massing Compiler, Silhouette Gate & WebGL Visual Hardening)
- **Declarative `massing-spec.json` Shell Compiler & 3-Tier Auto-Fallback (`tools/fab_cad/massing_shell_engine.py`, `tools/fab_cad/build123d_cad.py`, `tools/fab_cad/test_massing_shell_engine.py`)**:
  - Introduced `design/massing-spec.json` single-source shell compilation supporting **5 reusable parametric morphologies**: `elliptical_cylinder`, `cylinder`, `rounded_box`, `chamfered_box` (octagonal chamfered faces), and `tapered_cylinder` (frustum / lofted taper).
  - Implemented automatic 3-tier CAD backend selection: **Tier 1 (`build123d` / OCCT B-Rep with native ISO 10303 `.step` + `.stl` export)** → **Tier 2 (`manifold3d` exact CSG)** → **Tier 3 (analytical pure-Python SDF)**, with verified DFM + silhouette parity across all 3 tiers.
- **Deterministic 3-View Silhouette IoU Hard Gate (`tools/fab_gates/silhouette_gate.py`)**:
  - Added pure-Python 2D orthographic silhouette projection (`Front_XZ`, `Side_YZ`, `Top_XY`) comparing exported assembly STLs against `design/massing-spec.json` (`Mean IoU >= 0.85`, each view `>= 0.80`) across all 5 morphologies, blocking structural drift between Stage 1 massing and Stage 3 CAD.
- **Visual Gate Playwright WebGL & Blank-Canvas Hardening (`tools/fab_gates/visual_gate.py`, `test_visual_gate.py`)**:
  - Prioritized bundled Playwright Chromium WebGL screenshots before falling back to system Chrome CLI, and fixed gating logic so Playwright runs cleanly even when system Chrome is absent.
  - Added center-ROI blank-canvas detection to catch unrendered or empty WebGL viewports during automated visual QA.
- **Repository Hygiene & Contract Sync (`scripts/validate_repo.py`, `AGENTS.md`)**:
  - Updated `scripts/validate_repo.py` to skip local virtual/cache directories (`.venv`, `venv`, `node_modules`, `tmp`, `__pycache__`), eliminating broken-link false positives from installed packages.
  - Synced `design/massing-spec.json`, 5 structural morphologies, 3-tier `build123d → manifold3d → sdf` fallback, and `silhouette_gate.py` into `AGENTS.md` Section 7 (`v0.20` architecture baseline).

## [0.19.0] - 2026-12-22

### Added & Improved (Single-Source EDA, 8/8 Executable Adapters, Zero-Flake Visual Regression & Multi-Track Scaffolds)
- **Single-Source Electronics Compiler & Netlist Parity (`tools/fab_pcb/compile_electronics.py`, `research/RES-0025`)**:
  - Added pure-stdlib `fab-electronics/v1` compiler emitting synchronized `schematic-manifest.json` + `pcb-manifest.json` from a single `electronics-manifest.json` source of truth, eliminating schematic-to-PCB drift.
  - Added **`SCH-PCB-01`** netlist parity checker comparing `fab_sch` and `fab_pcb` refdes, pin-to-net mappings, and values.
- **Specctra DSN/SES Auto-Routing Loop & GPL-Isolated FreeRouting Adapter (`tools/fab_pcb/dsn_export.py`, `build_pcb.py`, `tools/adapters/freerouting_cli/`)**:
  - Built pure-Python Specctra `.dsn` exporter and `.ses` importer wired into `build_pcb.py` (`--export-dsn` / `--import-ses`) for high-density / 4-layer external auto-routing.
  - Added GPL-3.0 subprocess-isolated `tools/adapters/freerouting_cli/` (`adapter.json`, `SKILL.md`, `bridge.py`), expanding the `maker-pro` profile to 3 adapters.
- **KiCad 9/10/11 Three-Tier Headless Gate (`tools/fab_gates/kicad_gate.py`)**:
  - Upgraded `kicad_gate.py` with version-aware 3-tier headless backend discovery (`Tier 1`: KiCad 11+ headless IPC API → `Tier 2`: `kicad-cli` + `--refill-zones` → `Tier 3`: legacy SWIG `pcbnew` fallback with deprecation telemetry).
- **8/8 Executable Adapter Bridges & Zero-Flake WebGL Cockpit Visual Regression (`tools/adapters/image_to_3d/`, `tools/adapters/laser_slicer/`, `tools/fab_gates/cockpit_visual_regression.py`, `research/RES-0026`)**:
  - Completed the final two executable bridges (`image_to_3d/bridge.py` with unit-cube `[-1, 1]` normalization guard; `laser_slicer/bridge.py` with AGPL-3.0 `lamina` subprocess isolation + pure-stdlib fallback), reaching **8/8 adapters** with `adapter.json` + `SKILL.md` + `bridge.py`.
  - Added **`cockpit_visual_regression.py`** enforcing deterministic V1–V6 headless Chromium WebGL invariants (zero console/page errors, non-blank canvas, non-overlapping `.hud-stack`, theme toggle, step switching) instead of brittle cross-OS golden PNG diffs.
- **CI Alignment, COTS 3D Binding & Multi-Track Project Scaffolder (`.github/workflows/validate.yml`, `catalog/`, `scripts/init_project.py`)**:
  - Aligned GitHub Actions CI with `python3 scripts/check_release.py --ci`.
  - Bound 10 exact 1-to-1 COTS YAML cards to `.glb` models (`7 → 17` bound) and geometry-calibrated 3 high-frequency XIAO hats (`53/85` calibrated models, `451` verified ports, `85/85 PASS`).
  - Upgraded `scripts/init_project.py` with `--track fdm|laser|hybrid|uav`, `--output-dir`, starter `bom.csv`, and `electronics/electronics-manifest.json` (+ `scripts/test_init_project.py`), and closed legacy `Q-0002`/`Q-0003`/`Q-0004` in `knowledge/research-queue.md`.

## [0.18.0] - 2026-12-22

### Added & Improved (Gate Orchestration, Tool Access, LCSC Suggestions & FabLab Adapters)
- **Full Gate Orchestration (`tools/fab_gates/fab_check.py`, `visual_gate.py`)**:
  - Wired `uav_gate` (auto-discovered via `design/uav-spec.json`) and `visual_gate` (auto-run whenever `guide/index.html` or `design/exports/*.stl` exist) directly into `fab_check.py` (21/22 non-test gates wired; only `stl_gate` remains subsumed by `dfm_gate`).
  - Fixed `visual_gate.py` so pure-mechanical / non-PCB projects pass cleanly without requiring `pcb_fcu` SVG, and added `.hud-stack` non-overlap layout verification when `KINEMATICS` is embedded.
- **Assembly Tool-Access Corridor & Connector Plug Envelopes (`tools/fab_gates/cots_clearance_gate.py`)**:
  - Added **`COTS-TOOL-01`** ray-bundle check for `manifest["tool_access"]` entries (screwdriver / hex-key / heat-set iron approach corridors, automatically excluding later-step parts).
  - Extended `_default_port_corridor()` with plug + strain-relief corridors for `JST_XH` (`10.0×7.5×14.0 mm`), `JST_PH` (`8.0×6.0×12.0 mm`), `XT30` (`11.0×6.0×16.0 mm`), and `Grove` (`9.5×6.0×14.0 mm`).
- **JLCPCB SMT Default LCSC Suggestions (`tools/fab_pcb/smt_export.py`)**:
  - Added `DEFAULT_LCSC_CATALOG` + `suggest_lcsc_part(fp_type, value)` for common maker SMD parts (`ULN2003A`→`C7512`, `AMS1117-3.3`→`C6186`, `SS34`→`C8678`, `1N5819`→`C8598`, `AO3401A`→`C15127`, `WS2812B`→`C114586`, common `0805`/`0603` R/C), emitting `suggested_lcsc` in `smt_readiness` + warning hints while preserving strict `ready_for_jlcpcb_smt` truthfulness (`auto_fill_lcsc=False` default, opt-in `True`).
- **FabLab-Full Executable Adapter Bridges & Complete `SKILL.md` Coverage (`tools/adapters/`)**:
  - Added pure-stdlib, read-only-default executable `bridge.py` + `SKILL.md` for `ngspice_cli` (SPICE batch simulation + `.meas`/`.op` log parser + static ERC fallback), `vpype_cli` (2D laser `linemerge`/`linesort` + SVG vector audit fallback), and `sculta_cli` (unified adapter wrapper delegating to `tools/fab_cad/sculta_bridge.py` with GPL-3.0 subprocess isolation), raising coverage to **7/7 `SKILL.md`** and **5/7 executable bridges**.
- **Contract & Tests (`AGENTS.md`, unit tests)**:
  - Documented `COTS-TOOL-01` (`tool_access`), `LOW_Z_INTERIOR_OVERHANG` / `FDM_MICRO_PARTS_LT_1CM3` / `FRAGILE_VERTICAL_PIN` warning resolution rules, and `v0.18.0` adapter bridges in `AGENTS.md`, and added unit tests across `test_fab_check.py`, `test_cots_clearance_gate.py`, `test_smt_export.py`, and `tools/adapters/test_fablab_bridges.py`.

## [0.17.3] - 2026-12-21

### Added & Improved (Mechanical Motion Simulator & Step-by-Step Assembly Pipeline)
- **Auto-Discovered Mechanical Motion Simulator (`tools/fab_cockpit/build_cockpit.py`)**:
  - Automatically discovers `../design/mech-spec.json` (and `../mech-spec.json`) when `cockpit-manifest.json` omits `mech_spec`, embedding `KINEMATICS` into the offline WebGL 3D viewport whenever `kinematics.joints` is declared.
  - Refactored bottom HUD into a non-overlapping `.hud-stack` layout (`#kinHud` stacked cleanly above `.hud`), added **▶ 自动演示 / ⏸ 暂停** smooth sine-wave animation loop, and live coupled driven-joint angle/displacement readouts (e.g., `→ Output gear z2=54 -45°`).
- **Step-by-Step Assembly Pipeline Upgrade (`tools/fab_cockpit/build_cockpit.py`)**:
  - Enabled `CTX_VOLS` entries with numeric `step` to participate in 3D progressive transparency (`0.04` future / `0.60` prior / full current).
  - Rendered current-step `CTX_VOLS` (clickable focus) and `HW_ITEMS` (fastener/module quantity pills) alongside `PARTS` in `#stepChips`.
  - Preserved user camera angle/zoom across `setStep(idx)` transitions and added a dedicated **`🎯 聚焦本步`** (`#btnStepFocus`) button plus double-click step framing.
- **New Cockpit Hard Gates (`COCKPIT-KINEMATICS-01` & `COCKPIT-STEPS-01` in `tools/fab_gates/cockpit_gate.py`)**:
  - `COCKPIT-KINEMATICS-01`: fails when `design/mech-spec.json` declares `kinematics.joints` without an embedded `KINEMATICS` simulator in `guide/index.html`, or when any joint references an STL not present in `PARTS`.
  - `COCKPIT-STEPS-01`: verifies multi-part cockpits include unique monotonic `assembly_steps`, 100% part step coverage (0 orphan STLs), non-empty step descriptions, and resolvable step part references (with legacy showcase snapshot compatibility).

## [0.17.2] - 2026-12-21

### Fixed & Added (AeroDial test25 Root-Cause Pipeline Hardening)
- **Catalog (`bearing-608zz-deep-groove.yaml`)**: Corrected FDM 608ZZ bearing seat tolerance from negative interference (`OD - 0.05~0.25 mm`) to positive FDM clearance (`OD + 0.16~0.20 mm`, e.g., `Ø22.16 mm` for PETG via `bearing_608zz_seat_spec`).
- **PCB Footprints (`tools/fab_pcb/footprints.py`)**: Added native `JST_XH_<N>P` (2.54 mm pitch, 1.0 mm drill) footprint so 28BYJ-48 `XH-5P` harnesses no longer fall back to incompatible 2.0 mm `JST_PH_5P`.
- **Gate (`PCB-BOM-01` in `kicad_gate.py`)**: Extended footprint parity check to validate connector series & pitch (`XH-2.54` vs `PH-2.0`/`HY2.0`/`Grove` vs `HDR-2.54` pin headers).
- **Gate (`MECH-GEAR-04` & `MECH-BOM-01` in `mech_gate.py`)**: Added first-class `fdm_bearing_seat` positive-clearance fit type, FDM plastic negative-clearance warning on `bearing_press`, and radial set-screw minimum hub thickness validation (`>= nom_d + 1.5 mm`).
- **Gate (`EXTREME_FLAT_OVERHANG` in `dfm_gate.py`)**: Blocked `--allow-supports` from downgrading giant overhangs (`>= 1500 mm2`) or gear/pinion overhangs (`>= 500 mm2`), enforcing split/flat-print geometry.

## [0.17.1] - 2026-12-21

### Added
- **CAD Fastener ↔ BOM Cross-Check (`MECH-BOM-01` in `tools/fab_gates/mech_gate.py`)**:
  - Automatically verifies declared CAD `fasteners` clearance holes against nominal metric thread diameters (`>= nominal_d + 0.10 mm`), aggregates required screw counts per thread size against `bom.csv`, and rejects `set_screw` / `grub_screw` torque couplings when `bom.csv` lacks a set-screw entry.
- **PCB Footprint ↔ BOM Package Parity Gate (`PCB-BOM-01` in `tools/fab_gates/kicad_gate.py` & `fab_check.py`)**:
  - Pure-Python cross-check (runs even without `kicad-cli`) comparing `*-jlcpcb-bom.csv` footprints against project-root `bom.csv` across SMD passive sizes (`0402`/`0603`/`0805`/`1206`/`1210`) and IC packages (`DIP`/`SOP`/`SOIC`/`QFN`/`SOT`/`SOD`), immediately blocking mismatches such as `DIP-16` vs `SOP-16` or `0805` vs `0603`.
- **Repository Hygiene (`.gitignore`)**:
  - Added `*-print.3mf` to `.gitignore` so temporary Bambu Studio / OrcaSlicer plate exports do not trigger `git_hygiene` warnings.

## [0.17.0] - 2026-12-21

### Added
- **Unified Hard-Gate KiCad & Slicer Integration (`tools/fab_gates/fab_check.py`)**:
  - Wired `kicad_gate` directly into `fab_check.py` (auto-detecting `*.kicad_pcb` / `*.kicad_sch` with graceful `WARN` when `kicad-cli` is absent) and added optional `--slice-estimate` (calling `slicer_cli` with honest `slicer_cli` vs `geometry_fallback_e2` tagging and per-STL filament/time/layer/support aggregation).
- **Cockpit & Manufacturing Plan Slice-Estimate Loop (`tools/fab_cockpit/build_cockpit.py`, `subpages.py`, `test_build_cockpit.py`)**:
  - Section `06` of `index.html` and the `02` 3D print job sheet in `manufacturing.html` now auto-render `slice_estimates` from `fab-check-report.json` (total filament grams, print duration, material/infill/layer height, honest `slicer_cli` vs `geometry_fallback_e2` badge, per-STL breakdown with support alerts, and Light/Dark theme support; 100% backward-compatible when absent).
- **`test24` Mechanical Hard-Gates & Parametric Primitives (`tools/fab_gates/mech_gate.py`, `tools/fab_cad/mech_primitives.py`)**:
  - Added **`MECH-GEAR-06`** to reject `>= 2` consecutive skipped teeth on continuous 360° meshing gears (preventing loss-of-mesh jamming) and enhanced **`MECH-COUPLE-01`** to reject single-D bores on 28BYJ-48 Double-D stepper shafts.
  - Added `stepper_28byj48_double_d_bore_spec()` (Ø5.25 mm + 3.25 mm across flats) and `bearing_608zz_seat_spec()` (Ø22.16 mm PETG snug fit + Ø7.80 mm pin + shoulder) parametric primitives with full unit tests.
- **Empirical Lesson & Full-Stack Showcase (`LSN-0039`, `showcase/dosedial-6/`)**:
  - Added `knowledge/lessons/LSN-0039-test24-gear-continuity-28byj48-double-d-and-608zz-petg-fit.md` capturing the `test24` blind-test audit and closed-loop CAD/BOM fixes.
  - Published **DoseDial 6 (`showcase/dosedial-6/`)** — the first full-stack showcase combining 10 PETG STLs, a 2-layer KiCad 9 carrier PCB (0 DRC errors), XIAO ESP32-C3 firmware, 18-conductor 3D wiring, and the new `slice_estimates` cockpit/manufacturing view (`cockpit_gate` 13/13 PASS).

## [0.16.0] - 2026-12-20

### Added
- **Executable Headless FDM Slicer CLI Adapter (`tools/adapters/slicer_cli/bridge.py`, `SKILL.md`, `test_bridge.py`)**:
  - Built a zero-dependency MIT subprocess bridge for OrcaSlicer, Bambu Studio, and PrusaSlicer (`AGPL-3.0`, strictly out-of-process) with auto-probing, G-code & `.gcode.3mf` zip metadata extraction (filament grams/mm/cm³, print duration, layer count, and `;TYPE:Support` toolpath detection), read-only default guard for `.3mf` export, JSONL audit logging, and honest pure-Python STL volume fallback (`geometry_fallback_e2`) when no slicer binary is installed.
  - Added progressive-disclosure `tools/adapters/slicer_cli/SKILL.md` (`has_skill_md: true` in `registry.py`) and 7 mocked subprocess/parser unit tests (`test_bridge.py`).
- **Calibrated `.glb` Real-Model Upgrade Hint (`COTS-PRIM-02` in `tools/fab_gates/cots_clearance_gate.py`)**:
  - Emits a non-blocking `WARN` whenever a primitive `box`/`cylinder` placeholder in `context_volumes` matches a calibrated `.glb` model already present in `catalog/models/manifest.json` (e.g., `servo-mg90s`, `xiao-esp32c3`, `tact-switch-6x6`), excluding sub-part placeholders (`shaft`, `horn`, `screw`, `rod`, etc.) and supporting `allow_primitive: true` opt-out.
- **Empirical Lesson & Showcase Closure (`LSN-0038`, `showcase/focus-flip-90/`)**:
  - Archived `knowledge/lessons/LSN-0038-test23-drivetrain-coupling-snap-release-and-primitive-clearance.md` and published the `FOCUS FLIP-90` (`test23`) multi-page 3D cockpit to `showcase/`.

## [0.15.1] - 2026-12-20

### Added
- **Drivetrain, Actuator-Travel & Motorized Snap-Fit Hard Gates (`tools/fab_gates/mech_gate.py`, `firmware_gate.py`, `fab_check.py`)**:
  - `mech_gate.py`: added `MECH-COUPLE-01` (blocks uncoupled smooth `fdm_shaft_slide` drive bores without explicit `torque_coupling` and warns on `< 4.6 mm` MG90S spline press-fit), `MECH-COUPLE-02` (requires `part_coupling` on multi-part co-moving revolute joints), `MECH-COUPLE-03` (verifies `actuator_stroke × gear_ratio >= driven_travel`), and `MECH-SNAP-01` (requires `release_bevel_deg <= 60°` or `manual_release_only` on motorized lid snap-fits).
  - `firmware_gate.py`: added `FW-LIB-01` (catches `ESP32Servo` class-name typo; requires `Servo`), `FW-BTN-01` (catches `digitalRead() == LOW` double-inversion into active-low trackers), and `FW-MECH-03` (cross-checks firmware servo angle span × gear ratio against driven travel).
  - `fab_check.py`: fixed `pinmap_gate` cockpit-manifest argument routing, aggregated `firmware_gate` `static_checks` errors/warnings, and auto-triggered `cots_clearance_gate` for both `.glb` (`cots_model`) and primitive `box`/`cylinder` `context_volumes`.
- **Primitive Context Volume Penetration Gate (`tools/fab_gates/cots_clearance_gate.py` + `test_cots_clearance_gate.py`)**:
  - Added `COTS-PRIM-01` checking primitive `box` and `cylinder` `context_volumes` against printed STL solids with a `0.4 mm` inward flush tolerance (catching wall-clipping rods/servos and buried switches/LEDs while preserving zero false positives on flush tray mounts and self-tapping pilot holes).
- **Horizontal Servo Cradle, Factory Horn Pocket & Bidirectional Snap-Fit Primitives (`tools/fab_cad/mech_primitives.py`, `enclosure_primitives.py`)**:
  - Added `orientation="vertical_z"|"horizontal_x"|"horizontal_y"` to `servo_mount_pocket_spec()`, new `servo_horn_pocket_spec()` (MG90S/SG90/MG996R single/double/cross horn pockets + M2 pin holes), and `bidirectional_release` / `release_bevel_deg` to `snap_fit_clip_spec()`.
- **Offline Cockpit Gate & E3 Caliper Card (`tools/fab_cockpit/build_cockpit.py`) & 100% Gate Unit Test Coverage**:
  - Auto-discovers `fab-check-report.json` and `design/caliper-e3.json` to render the unified Gate & E3 Verification panel in Section `06` (light/dark themes, zero CDN).
  - Added pure-stdlib unit tests for `kicad_gate.py`, `uav_gate.py`, and `visual_gate.py` (20/20 `fab_gates/` coverage) and archived `knowledge/lessons/LSN-0037-test22-motion-enclosure-and-cross-domain-gates.md`.

## [0.15.0] - 2026-12-20

### Added
- **Unified Cross-Domain Gate Orchestrator & E3 Caliper Writeback (`tools/fab_gates/fab_check.py` + `test_fab_check.py`)**:
  - Auto-discovers project artifacts (`design/exports/*.stl`, `guide/manifest.json` print orientations, `design/mech-spec.json`, `bom.csv`, `firmware/`, `pinmap.yaml`, `wiring-manifest.json`, `design/laser-spec.json`, `guide/index.html`) and runs all applicable deterministic gates (`dfm_gate`, `mech_gate`, `firmware_gate`, `pinmap_gate`, `wiring_gate`, `laser_gate`, `cockpit_gate`) in one command, outputting a unified `fab-check-report/v1` report.
  - Added `--record-e3 feature=measured_mm[:nominal_mm]` writeback into `design/caliper-e3.json` (`fab-caliper-e3/v1`), upgrading overall `evidence_level` from `E2_calc` to `E3_measured` only when real physical caliper measurements are recorded and no gate fails.
- **Firmware–Mechanical–Pinmap Consistency Gate Upgrade (`tools/fab_gates/firmware_gate.py` + `test_firmware_gate.py`)**:
  - Added `FW-MECH-01` / `FW-MECH-01W` checking literal servo `.write()` calls and angle constants against `mech-spec.json` `phys_min_deg`/`phys_max_deg` (FAIL) and `work_min_deg`/`work_max_deg` (WARN).
  - Added `FW-MECH-02` verifying firmware implementation parity for declared `stall_protection` (`soft_limit`, `limit_switch`, `current_sense`, `timeout`).
  - Added `FW-PIN-01` cross-checking literal GPIO pins in firmware against `pinmap.yaml` / `wiring-manifest.json`, plus 11 dedicated unit tests in `test_firmware_gate.py`.
- **Enclosure & Quick-Release Structural Primitives (`tools/fab_cad/enclosure_primitives.py` + `test_enclosure_primitives.py`)**:
  - Pure-stdlib watertight 3D primitives for split-shell enclosures, snap-fit cantilever hooks, lip-and-groove mating seams, screw bosses & heat-set insert posts, bayonet/twist-lock rings, and ventilation louvers.
- **Motion-Mechanism Primitives, 3D Swept Kinematics & Interactive WebGL Animation (`tools/fab_cad/mech_primitives.py`, `tools/fab_gates/mech_gate.py`, `tools/fab_cockpit/build_cockpit.py`, `research/RES-0024`)**:
  - Pure-stdlib involute spur gear, rack-and-pinion, timing pulley, servo horn spline, and parametric gear test coupon generators (`generate_mech_test_coupon_spec` / `generate_mech_test_coupon_stl` supporting custom `module_mm`, `pinion_teeth`, `backlash_mm`, `face_width_mm`, `bore_d_mm`, `rack_spec`).
  - Single-source `fab-kinematics/v1` schema driving both 3D swept-pose collision checks in `mech_gate.py` and zero-CDN interactive joint sliders / play animation in the 3D cockpit.
- **Blind-Test (`test22`) Toolchain Hardening (`mech_gate.py`, `dfm_gate.py`, `laser_primitives.py`)**:
  - `mech_gate.py`: added `rack_pinion`/`rack_pinions` checks (`MECH-GEAR-01/02/03/05` + `usable_travel_mm >= stroke_required_mm`), `linear_guides` (`MECH-SLIDE-01` `L/D >= 1.5`, radial clearance, cantilever offset), and `--bom <bom.csv>` cross-check blocking unbacked `current_sense` or `slip_ring=true`.
  - `dfm_gate.py`: added `--print-orientations` (supporting both `guide/manifest.json` `parts[].print_rotation_deg` and `{filename: [rx, ry, rz]}`) so print-bed-rotated parts are evaluated for overhangs in their true print orientation.

### Fixed
- **Multi-Hole 2D→3D Extrusion Triangulation (`tools/fab_cad/laser_primitives.py`)**: rewrote `_bridge_hole_into_outer` with `_in_cone_2d` + `_segments_intersect_open_2d` and hardened `_triangulate_polygon_with_holes` (safe zero-width bridge-spike collapse, duplicate-vertex crossing guard, zero boundary-vertex T-junction dropping), ensuring multi-hole laser panels (e.g., 10-hole 6-rect + 4-circle plates) extrude to strictly watertight 2-manifold STLs (`open_edges=0`, `non_manifold_edges=0`).

## [0.14.0] - 2026-12-20

### Added
- **Pure-Stdlib True-Shape Multi-Orientation Laser Nesting (`tools/fab_cad/laser_primitives.py`, `tools/fab_gates/laser_gate.py`)**:
  - Added `packer="trueshape"` and `rotate_panel_deg` using exact 2D polygon raster-bitmap occupancy + 0°/90°/180°/270° multi-orientation interlocking, eliminating rectangular-bbox waste on concave/waffle silhouettes.
  - Upgraded `laser_gate.py` clearance checks to true polygon-to-polygon clearance so interlocked true-shape sheets validate accurately (`test_laser_gate.py` 62/62 PASS).
- **Single-Source `pinmap.yaml` Cross-Artifact Consistency Gate (`tools/fab_gates/pinmap_gate.py` + `test_pinmap_gate.py`)**:
  - Pure-stdlib YAML/JSON pinmap validator enforcing 5 hard gates across MCU calibrated `.meta.json` (`PINMAP-BOARD-01`), `wiring-manifest.json` (`PINMAP-WIRING-01`), firmware C++/Python pin definitions (`PINMAP-FW-01`), `cockpit-manifest.json` pin tables (`PINMAP-COCKPIT-01`), and MCU pin collision checks (`PINMAP-CONFLICT-01`).
- **Pure-Stdlib Parametric COTS 3D `.glb` Builder & Port Calibration Audit (`tools/fab_wiring/cots_glb_builder.py`, `calibrate_ports.py`, `test_cots_models.py`)**:
  - Added zero-dependency glTF 2.0 `.glb` + `.meta.json` parametric generator and published **8 high-frequency generic COTS 3D models** under `catalog/models/generic/` (`ws2812b-3led-strip`, `tact-switch-6x6`, `oled-ssd1306-096`, `servo-sg90`, `rotary-encoder-ec11`, `buzzer-active-12mm`, `usb-c-breakout-6pin`, `battery-holder-18650`).
  - Added `calibrate_ports.py --audit-all` to verify `.glb` actual Z-Up vertex bounding boxes against `.meta.json` `bbox_zup_mm` and `ports[].pos_mm`, and calibrated 4 high-frequency Seeed XIAO shields/displays (`expansion-board-xiao`, `round-display-xiao`, `1-channel-relay-xiao`, `6x10-rgb-ws2812-matrix-xiao`), raising the 3D catalog to **76 `.glb` models (41 calibrated, 370 verified ports, 76/76 PASS)**.
- **3D Wire Harness Auto-Avoidance & Electromechanical Wiring Gate (`tools/fab_wiring/wiring_3d.py`, `tools/fab_gates/wiring_gate.py` + `test_wiring_gate.py`)**:
  - Upgraded `wiring_3d.py` with world-space module 3D AABB collision detection, iterative arch-height & lateral auto-avoidance rerouting, Menger bend-radius telemetry, and automatic port inheritance from `catalog/models/manifest.json` (`seeed/` + `generic/`).
  - Added `wiring_gate.py` enforcing 4 hard gates (`WIRING-OVERLAP-01`, `WIRING-COLLISION-01`, `WIRING-BEND-01`, `WIRING-PORT-01`) and enabled full `tools/fab_wiring/` unittest discovery in `check_release.py` (485 unit tests total).
- **Offline 3D Cockpit Regression Gate (`tools/fab_gates/cockpit_gate.py` + `test_cockpit_gate.py`)**:
  - Audits compiled offline cockpit HTMLs for zero external CDN dependencies (`COCKPIT-CDN-01`), zero leaked absolute paths & valid companion links (`COCKPIT-LINKS-01`), valid WebGL `<canvas>` / zero SVG `NaN` / zero `{{TEMPLATE}}` placeholders (`COCKPIT-PAYLOAD-01`), and embedded `WIRING_3D` zero-collision QA (`COCKPIT-WIRING3D-01`), integrated into `scripts/check_release.py`.
- **System Hard-Problems Roadmap (`docs/EVALUATION-2026-12-hard-problems.md`)**: recorded systematic engineering evaluation and Sprint 1–4 execution ledger.

### Fixed
- **Showcase Portability & Full 3D Model Upgrade (`showcase/pomodoro-knob/`, `showcase/laserwave-bear/`)**:
  - Sanitized 6 leaked local macOS absolute paths in `showcase/pomodoro-knob/index.html` into portable relative paths (`cockpit_gate.py --audit-showcases` **11/11 PASS**).
  - Upgraded `showcase/laserwave-bear/` to true-shape A4 nesting, 1:1 kerf/slot test comb, and 3/3 real `.glb` 3D wiring models (`xiao-esp32c3`, `ws2812b-3led-strip`, `tact-switch-6x6`).

## [0.13.1] - 2026-12-19

### Added
- **Zero-Dependency JLCPCB SMT BOM & Pick-and-Place (CPL) Export (`tools/fab_pcb/smt_export.py` + `test_smt_export.py`)**:
  - Integrated automatic `<board>-jlcpcb-bom.csv` (`Comment,Designator,Footprint,LCSC Part #`) and `<board>-jlcpcb-cpl.csv` (`Designator,Mid X,Mid Y,Layer,Rotation`, Gerber Y-up `Mid Y = -y` with default rotation offsets) export directly into `tools/fab_pcb/build_pcb.py` — works even under `--skip-kicad` with zero external binaries.
  - Supports optional per-component `lcsc`, `dnp`, `layer`, `smt`, and `jlcpcb_rot_offset` fields in `pcb-manifest.json`, and returns a structured `smt_readiness` report flagging missing/invalid LCSC part numbers, excluded DNP/mechanical holes, and polarized SMD preview reminders.
- **First Concrete Executable Capability Adapter (`tools/adapters/easyeda_cli/bridge.py`, `SKILL.md`, `test_bridge.py`)**:
  - Built a zero-dependency MIT subprocess bridge for EasyEDA Pro / JLCEDA Pro built-in CLI (`lceda-pro` / `easyeda-pro`) with version gating (`>= 4.1.70` min, `< 4.1.118` warning), `--headless true` session lifecycle, JSONL audit logging, `read_only_default` mutation guard, `REQUEST_TIMEOUT` no-blind-retry protection (`retry_safe=False`), `PCB_Drc.checkDetailed()` gate normalizer, and graceful fallback to `tools/fab_pcb/build_pcb.py`.
  - Added progressive-disclosure `tools/adapters/easyeda_cli/SKILL.md` (`has_skill_md: true` in `tools/adapters/registry.py`) and mocked subprocess unit tests (`test_bridge.py`).

## [0.13.0] - 2026-12-19

### Added
- **Standardized Optional Capability Adapter Architecture & Workshop Profiles (`tools/adapters/`)**:
  - `tools/adapters/README.md`: defines the `adapter.json` contract (`capabilities`, `profiles`, `license`, `isolation`, `fallback_to`, `read_only_default`, read-only `probe`, OS-specific `install_hints`) and progressive-disclosure `SKILL.md` rules so core MIT Python tools stay zero-dependency and copyleft/proprietary external CLIs remain strictly isolated over `subprocess` or `container` boundaries.
  - `tools/adapters/registry.py` + `tools/adapters/test_registry.py`: zero-dependency pure-Python adapter discovery, schema & license-isolation validator, read-only local binary prober, and 3-tier **Workshop Profile** readiness calculator (`starter` / `maker-pro` / `fablab-full`).
  - Added the first 5 standardized read-only adapter manifests: `easyeda_cli` (`lceda-pro` / `easyeda-pro`, `v4.1.118+`), `slicer_cli` (`orca-slicer` / `bambu-studio` / `prusa-slicer`, `AGPL-3.0`), `sculta_cli` (`GPL-3.0-or-later`), `ngspice_cli` (`BSD-3-Clause`), and `vpype_cli` (`MIT`).
- **Doctor Integration (`scripts/doctor.py`)**: integrated `tools/adapters/registry.py` with `--profile starter|maker-pro|fablab-full` and a new `[3] Workshop Profiles & Optional Capability Adapters` readiness section showing license isolation, detected paths/versions, and graceful fallbacks.
- **2026 Digital Fabrication Agent Toolbox Ecosystem Survey (`research/RES-0019`, `research/RES-0014`, `knowledge/README.md`)**:
  - Authored `research/RES-0019-agent-toolbox-ecosystem-and-adapter-architecture.md` synthesizing cross-domain open-source agent tools (PCB/EDA, SPICE, Wokwi/Renode HIL, CAD, headless slicers, laser/CNC) and multi-toolbox progressive disclosure / dual-UX architecture, indexed in `knowledge/README.md` (19 research cards).
  - Updated `research/RES-0014` with official `easyeda-cli-skill` + `easyeda-client-cli` (`--headless true`, async barriers) and KiCad 10/11 SWIG `pcbnew` deprecation → IPC API guidance.

## [0.12.1] - 2026-12-18

### Added
- **COTS 3D Real-Mesh Clearance, Port Access Corridor & Insertion-Path Hard Gate (`tools/fab_gates/cots_clearance_gate.py` + `test_cots_clearance_gate.py`)**:
  - `COTS-COLL-01`: loads real Z-Up transformed `.glb` meshes from `context_volumes` (`shape: "cots_model"`) via `tools/fab_models/glb_io.py` and checks exact triangle-triangle penetration, vertex containment, and minimum assembly clearance (`>= 0.3 mm` default, configurable per module via `clearance_mm`) against all printed STL enclosures with zero heavy CAD dependencies (pure Python + NumPy).
  - `COTS-PORT-01`: reads calibrated `ports` from `<model>.meta.json`, transforms port origin and outward axis via the module's `position`/`rotation_deg`/`scale`, and casts a 9-ray plug corridor bundle (`11.0×6.5×18.0 mm` for USB-C, `9.5×6.0×12.0 mm` for Grove) to catch enclosure walls blocking plugs or cables.
  - `COTS-INS-01`: sweeps COTS surface points along `insert_dir` (default `[0, 0, 1]`, automatically excluding later-step parts such as top lids) to catch assembly undercuts where a module fits statically but cannot be physically dropped in.
  - Verified with 6 real-mesh unit tests against `xiao-esp32s3.glb` and rotated `xiao-rp2040.glb` (passing in ~0.29 s).
- **Calibrated USB-C `ports` Metadata on 6 Core Seeed XIAO Boards (`catalog/models/seeed/`)**:
  - Measured directly from `.glb` Z-Up geometry (zero guesswork) and added calibrated `USB_C` port entries (`pos_mm`, `axis`, `pin_axis`, `plug_size_mm`, `corridor_mm`) to `xiao-esp32s3`, `xiao-esp32c3`, `xiao-rp2040` (native `+y` USB-C), `xiao-esp32c6`, `xiao-nrf52840`, and `xiao-samd21-aka-seeeduino-xiao` (raising calibrated models from 10 to 16).
- **Toolchain & Contract Integration**: registered `cots_clearance_gate` in `scripts/doctor.py`, added it to Stage 4 in `AGENTS.md`, and documented optional `step` / `clearance_mm` / `insert_dir` / `port_checks` fields in `tools/fab_cockpit/manifest-schema.md`.

## [0.12.0] - 2026-12-17

### Added
- **Single-Backbone Massing-First Concept Rendering & Graceful Degradation (`tools/fab_render/`)**:
  - `tools/fab_render/greybox_render.py`: pure-Python (NumPy + Pillow, zero Blender/Chromium dependency) 3/4 industrial-design clay renderer (~1.5 s) + deterministic uniform-scale 1:1 parallel orthographic 3-view exporter (`FRONT | SIDE | TOP`) + machine-readable bbox/`H/D`/Z-band metrics JSON, eliminating AI orthographic proportion drift (`LSN-0030`).
  - `tools/fab_render/concept_render.py`: startup image-generation capability probe (`--check`, checking `GEMINI_API_KEY` / `OPENAI_API_KEY` / `FAB_IMAGE_API_KEY`+`FAB_IMAGE_API_BASE` / `FAL_KEY`), greybox-guided image-to-image photoreal rendering (`guided_i2i`, Method D), zero-blocking `clay_fallback` degradation when no API key is configured, and one-command in-place project upgrade (`--upgrade-project projects/<slug>`).
  - `tools/fab_render/README.md`: usage guide and CLI quick reference.
- **Startup Capability Probe in `scripts/doctor.py`**: added `concept_image_gen` toolchain check and `fab_render (Stage 1 Massing-First Concept Render)` readiness gate status.
- **Cockpit Non-Blocking Clay Fallback Banner (`tools/fab_cockpit/build_cockpit.py`, `manifest-schema.md`)**: added `concept_render` (`mode: "guided_i2i" | "clay_fallback"`, `provider`, `upgrade_command`, `note`) and `concept_options[].clay_image` / `render_prompt` support; Section `01` now displays a mode badge and a non-blocking upgrade banner (light & dark themes) with the exact one-line upgrade command when running in `clay_fallback` mode.
- **Empirical Lesson & Documentation (`LSN-0032`, `README.md`, `README.en.md`, `AGENTS.md`, `templates/ortho-3view-prompt-template.md`)**:
  - Authored `knowledge/lessons/LSN-0032-massing-first-guided-concept-rendering-and-clay-fallback.md` (distilling the `DS-test6` Blender Cycles finding and the 4-way visual/geometric benchmark on `09-ambient-presence-status-lamp`) and indexed it in `knowledge/README.md` (32 lessons).
  - Updated `AGENTS.md` Stage 1 to enforce the single-backbone Massing-First workflow, explicit `clay_fallback` degradation, deterministic Stage 1B orthographic export, and a strict ban on ad-hoc Stage 1 Blender/Cycles rendering scripts.
  - Added a dedicated **Proprietary Domain Engineering Knowledge** section in `README.md` and `README.en.md` highlighting the repository's 10 domain packs, 32 empirical lessons, 18 research cards, 5 engineering reviews, Fab Academy 2024–2026 harvest, and 116 COTS cards + 68 normalized 3D models.

## [0.11.0] - 2026-12-17

### Added
- **Normalized COTS 3D Hardware Model Library (`catalog/models/seeed/` + `catalog/models/manifest.json`)**:
  - Batch-converted and audited **68** official Seeed Studio 3D CAD models (XIAO series, Grove Shield, Grove Button / Buzzer / Ultrasonic Ranger / Rotary Angle / RGB LED Stick / Soil Moisture / Vision AI V2, Round Display, ePaper driver & display assemblies, 24 GHz mmWave, Wio-E5) into standard multi-material glTF 2.0 `.glb` + `.meta.json` (`PASS=58 / WARN=10 / FAIL=0`, total footprint **13.74 MB**, including inch-to-mm scale correction on `wio-e5-wireless-module`).
  - Bound `model_3d` metadata to 7 matching `catalog/seeed-cots/*.yaml` cards (`xiao-esp32s3`, `xiao-esp32c3`, `xiao-rp2040`, `xiao-epaper-ee04`, `xiao-round-display`, `grove-vision-ai-v2`, `mmwave-24ghz-xiao`) and extended `scripts/validate_catalog.py` to verify optional `model_3d.glb` integrity.
- **Zero-Dependency GLB I/O & User Model Ingestion Tooling (`tools/fab_models/`, `docs/3d-model-ingestion-guide.md`)**:
  - `tools/fab_models/glb_io.py`: 100% pure-stdlib GLB 2.0 parser (`parse_glb_to_zup_submeshes`, `inspect_glb_summary`, `glb_to_binary_stl`, `resolve_model_glb`) converting glTF Y-Up to `ai-df` Z-Up coordinates on the fly.
  - `tools/fab_models/convert_model.py` & `batch_convert.py`: offline STEP/IGES/STL/GLB/ZIP normalizers with adaptive tolerance, `--scale`, `--auto-flat`, compliance audit, and HTML contact sheet generator.
  - `docs/3d-model-ingestion-guide.md`, `tools/fab_models/README.md`, and `catalog/models/README.md`: complete user-facing specification and CLI guide for importing custom 3D hardware models.
- **Single-Source 3D Physical Wiring Compiler (`tools/fab_wiring/wiring_3d.py` + `test_wiring_3d.py`)**:
  - Pure-stdlib 3D harness compiler reading `wiring-manifest.json` (`layout_3d` + `cable_type`) to synthesize twist-free parallel-transport cubic Bezier 3D wiring (`grove_4pin` 4-wire anti-reverse ribbon and `single` conductors) with millimeter length summaries.
- **Cockpit WebGL 1.0 v2.1 (`tools/fab_cockpit/build_cockpit.py`, `manifest-schema.md`) & Real-GLB 1:1 Section Slicing (`tools/fab_cad/profiles.py`)**:
  - Extended `context_volumes` with `"shape": "cots_model"` (`model` slug or custom `glb` path), expanding multi-material `.glb` models into 16-bit quantized indexed WebGL submeshes with zero CDN / zero Three.js runtime overhead (inheriting clipping plane, 3D caliper, explode, crease edges, pick FBO, and dark/light theme).
  - Upgraded Section `04` with a `2D 工程接线图` / `3D 物理接线图` toggle powered by an inline zero-CDN WebGL 1.0 3D wiring viewer with interactive net highlighting.
  - Added `cots_models` support to `tools/fab_cad/profiles.py` (`slice_stls_to_section_svg`) for direct pure-stdlib `.glb` cross-section slicing over printed enclosures.

## [0.10.1] - 2026-12-17

### Added
- **Cantilever Overhang Rib Detector (`tools/fab_gates/dfm_gate.py` + `test_dfm_gate.py`)**:
  - Added `CANTILEVER_OVERHANG_RIB` detection for small-area (5–25 mm²) one-sided wall-attached floating ribs/bosses (`down_support_ratio < 0.55`, `cantilever_reach_mm >= 1.2 mm`) while exempting 360° counterbore roofs (`>= 0.55`) and two-end narrow bridges (`down_chains >= 2` & `obb_min <= 3.0 mm`). Calibrated against `DS-test6` (`base.stl` 4 floating cover bosses, `diffuser.stl` 3 locating keys) with 0 false positives on `test14/15/16`.
- **Optional External Sculta CLI Bridge & Doctor Probe (`tools/fab_cad/sculta_bridge.py`, `test_sculta_bridge.py`, `scripts/doctor.py`)**:
  - Added a pure-stdlib MIT subprocess wrapper around externally installed `sculta` CLI (`GPL-3.0-or-later`, strictly out-of-process with zero vendored GPL code/WASM), enforcing `units("mm")` + `--unit mm --strict`, `revolve(...)` disc-closure static warnings, and ISO 10303-21 `.step` entity auditing (`SI_UNIT(.MILLI.,.METRE.)`, `VERTEX_POINT` bounds, `CYLINDRICAL_SURFACE` / `CONICAL_SURFACE` counts).
  - Added optional `sculta` detection and gate readiness status in `scripts/doctor.py`, keeping Python + `manifold3d` as the zero-external-binary fallback.
- **Sculta Research Card & A/B Benchmark (`research/RES-0018`, `experiments/EXP-0103`)**:
  - Completed `desk-lantern-pomodoro` 5-part A/B evaluation (`G1–G6` PASS, `dfm_gate.py` PASS, `assembly_gate.py` 5/5 PASS, `ortho_measure.py` `silhouette_iou=0.9866`, `227 ms` engine build, 47× `CYLINDRICAL_SURFACE` + 2× `CONICAL_SURFACE` mm STEP export), upgrading `RES-0018` to `validated / M2 / E2` and indexing in `knowledge/README.md`.

### Changed
- **Stage 3 CAD Backend Routing (`AGENTS.md`, `tools/fab_cad/README.md`)**: documented optional routing to `tools/fab_cad/sculta_bridge.py` when external `sculta` CLI is present for bevels/D-flat/analytic `.step` + `.3mf`, while requiring all printed STLs to pass `dfm_gate.py` and `assembly_gate.py`.

## [0.10.0] - 2026-12-15

### Added
- **Mechanical Assembly Zoning & Swept-Path Collision Gate (`tools/fab_gates/assembly_gate.py` + `test_assembly_gate.py`)**:
  - `ASM-ZONE-01`: verifies concentric radial ring clearance (`>= 0.5 mm` default) between Z-overlapping zones and against rotational channel rings.
  - `ASM-SWEEP-01`: samples rotational / bayonet / helical swept paths across `[entry_angle_deg, lock_angle_deg]` and computes exact annular-sector-to-cylinder clearance against stationary screw bosses and standoffs.
  - `ASM-LOCK-01`: blocks conflicting dual-lock designs where twist/bayonet locks and axial screw bosses overlap in Z on the same mating pair.
- **E3 Print-Feedback DFM Hardening (`tools/fab_gates/dfm_gate.py` + `test_dfm_gate.py`)**:
  - Added elevated 90° unsupported flat overhang island detection and `FRAGILE_VERTICAL_PIN` detection for slender vertical FDM dowel pins (`0.5–12.5 mm²` top face, `<= 4.0 mm` span, `>= 1.5 mm` drop), calibrated across 6 real projects with 0 false positives.
- **Wave 2–3 Domain Packs Complete (9/9 Green in `docs/skill-tree-roadmap.md`)**:
  - Completed and blind-tested `acoustic-audio` (W2-2), `optics-light` (W2-3), `thermal-highpower` (W3-1), `outdoor-weatherproof` (W3-2), and `cnc-milling-fixture` (W3-3) domain packs with dedicated COTS cards, CAD primitives, benchmark PRDs, and unit-tested deterministic gates (`audio_gate.py`, `optics_gate.py`, `thermal_gate.py`, `outdoor_gate.py`, `cnc_gate.py`).
- **Localized Cockpit Titles (`tools/fab_cockpit/build_cockpit.py`)**: added optional manifest `title_en` support for localized hero `<h1>` and browser `<title>`.

### Fixed
- **Dotted COTS YAML Filename Matching (`tools/fab_gates/budget_gate.py` + `test_budget_gate.py`)**: updated filename regex so dotted COTS cards such as `endmill-carbide-3.175mm-1flute-alu.yaml` resolve cleanly in BOM checks.
- **Wave 3 Benchmark PRD Backports**: resolved dogbone center geometry ambiguity in `docs/benchmarks/cnc-milling-fixture-benchmark-prd.md` and unified the solar voltage divider (`1MΩ + 330kΩ`) and sealing flange spec in `docs/benchmarks/outdoor-weatherproof-benchmark-prd.md`.

## [0.9.0] - 2026-12-13

### Added
- **Micro-UAV Domain Pack & Hardened Gates**:
  - **`catalog/micro-uav/`**: 1S/2S 450 mAh batteries (BT2 / XT30), BetaFPV F4 1S 5A / 2–3S 20A AIO ELRS boards, 0802SE 19500KV / 1103 11000KV / 1204 5000KV motors, and 40/45/65 mm propeller envelope cards.
  - **`knowledge/domains/micro-uav.md`**, **`research/RES-0017-micro-uav-benchmarks-and-thrust-data.md`**, and **`knowledge/lessons/LSN-0031-nonconvex-loft-disconnected-shells-and-uav-domain-pitfalls.md`**: 3.6 V/节带载推重比、机架净重红线与非凸放样/断连壳体避坑账本。
  - **`tools/fab_gates/uav_gate.py`**: 微型多旋翼/护圈无人机专用门禁；**`tools/fab_gates/budget_gate.py`**: 跨文件重量与 BOM 一致性门禁；**`tools/fab_cad/primitives.py`** 增补基础体素；**`tools/fab_wiring/render_wiring.py`** 接线图加固；**`tools/fab_gates/dfm_gate.py`** DFM 检查增强。
- **Power & LiPo Safety Domain Pack (Wave 1-1)** (`catalog/power-battery/`, `knowledge/domains/power-battery/`, `tools/fab_cad/power_primitives.py`, `tools/fab_gates/power_gate.py` + `test_power_gate.py`, `docs/benchmarks/power-battery-benchmark-prd.md`): 15 条域规则、8 张 COTS 卡（18650、JST-PH、XT30U、MP1584、18650 2S holder、IP5306、TP4056、USB-C PD 12V trigger）、电源/锂电安全门禁与基准 PRD；test10 回填 7 张 COTS 卡（2S 10A 平衡 BMS、Samsung 25R、2S 3A CN3722 充电器、LTC3780 升降压、18650 2S 大电流 holder、CH224K PD trigger、XIAO 1.47" 触屏），`power_gate` 新增省电输入电流检查。
- **Laser-Enclosure Domain Pack (Wave 1-2)** (`catalog/laser-enclosure/`, `knowledge/domains/laser-enclosure/`, `tools/fab_cad/laser_primitives.py`, `tools/fab_gates/laser_gate.py` + `test_laser_gate.py`, `docs/benchmarks/laser-enclosure-benchmark-prd.md`): 胶合板 3/5mm、浇铸亚克力 3/5mm、M3 尼龙六角柱、M3 方形螺母 DIN562、30mm 亚克力平接合页、D8×3 磁吸扣 8 张卡与激光切割护罩域规则、门禁和基准 PRD；test11 盲测摩擦问题回填修复。
- **Desktop-IoT Domain Pack (Wave 1-3)** (`catalog/desktop-iot/`, `knowledge/domains/desktop-iot/`, `tools/fab_cad/iot_primitives.py`, `tools/fab_gates/iot_gate.py` + `test_iot_gate.py`, `docs/benchmarks/desktop-iot-benchmark-prd.md`): 无源蜂鸣器 12095、注塑 USB-C 线、2.9" 墨水屏 SSD1680、1.3" OLED SH1106、M2.5 热熔螺母、SCD41 CO₂、SHT40 温湿度、侧边 6×6 轻触开关 8 张卡与桌面 IoT 域规则、门禁和基准 PRD；test12 盲测修复并收尾 Wave 1。
- **Motion-Mechanism Domain Pack (Wave 2-1)** (`catalog/motion-mechanism/`, `knowledge/domains/motion-mechanism/`, `tools/fab_cad/mech_primitives.py`, `tools/fab_gates/mech_gate.py` + `test_mech_gate.py`, `docs/benchmarks/motion-mechanism-benchmark-prd.md`): 608ZZ / MR105ZZ 轴承、ULN2003 + 28BYJ48 步进、D5-M3 联轴器、N20 微型金属齿轮电机、MG90S / MG996R 舵机、28BYJ48 5V 步进 8 张卡与传动机构域规则、门禁和基准 PRD。
- **Skill-Tree Harvest SOPs**: launched Wave 1-2 laser-enclosure, Wave 1-3 desktop-iot, Wave 2-1 motion-mechanism, and Wave 2-2 acoustic-audio three-track harvest prompts (`docs/harvest-prompts/*.md`); acoustic-audio catalog pack 待后续合入。
- **Showcase**: added `guarded-micro-drone` (test9) multi-page cockpit; refreshed `knob-light-pomodoro` (test6); launched Wave 1 power-battery harvest SOP (`docs/harvest-prompts/power-battery-abc.md`, `templates/domain-pack-harvest.md`).

### Changed
- **WebGL 3D CAD engine v2.0 & interactive 1:1 section viewer** (`tools/fab_cockpit/build_cockpit.py`, `tools/fab_cad/profiles.py`, `manifest-schema.md`): upgraded 3D engine and section inspection; added COTS PCB reference mode, dynamic tooltip clamping, and section right-margin clearance fixes.

## [0.8.8] - 2026-12-12

### Added
- **Feature-Level Concept Fidelity & Outer-Envelope Containment Gates (`LSN-0030`)**:
  - **`tools/fab_cad/ortho_measure.py`**: added PNG/JPG/WEBP magic-byte validation in `load_rgb_image()` (catching HTTP 502/515 CDN error pages saved as `.png`, `PIT-002`), added `scale_source_rule: "FRONT_OR_SIDE_ONLY"` and `top_view_scale_warning` in `analyze` (banning diameter calibration from inflated AI TOP panels, `PIT-001`), and added `feature_fidelity_reminder` in `compare` so agents never treat Silhouette IoU alone as feature-level alignment.
  - **`tools/fab_gates/dfm_gate.py`**: added per-STL `max_radius_xy_mm` and `volume_cm3` telemetry, `--max-radius <mm>` radial outer-envelope containment hard gate (`FAIL` if internal bulkheads/ribs protrude past the exterior cylinder, `PIT-009`), and automatic `fdm_micro_parts_lt_1cm3` warnings to flag fragile sub-1.0 cm³ FDM parts for consolidation.
  - **`tools/fab_cockpit/build_cockpit.py` & `manifest-schema.md`**: added optional `parts[].opacity` (`0.05`–`1.0`) with proper WebGL translucent pass ordering (rendering internal `CTX_VOLS` LED rings/PCBs before translucent lampshades/acrylic sleeves with crisp crease edges).
  - **`catalog/seeed-cots/grove-nfc-pn532.yaml`**: added reusable Grove - NFC (PN532 v1.1, SKU `113020006`) COTS card recording the Wiki vs official EAGLE `.brd` dimension conflict (`E1_wiki_only`, `PIT-004`).
  - **`knowledge/lessons/LSN-0030-feature-level-concept-fidelity-and-test7-benchmark.md`**: distilled all `test7` (`rfid-lock-lamp-box`) root-cause visual/structural audits and Fab Academy 2025 human-author benchmark findings, indexed in `knowledge/README.md` (30 lessons).

### Changed
- **Process Manufacturability Guardrail, External Openings Enumeration & Z-Band `visual_features` Contract** (`templates/ortho-3view-prompt-template.md`, `AGENTS.md`): upgraded Stage 1, Rule 2, and Rule 12 to enforce process-faithful concept rendering, mandatory external openings enumeration (`PIT-003`), `constraints.yaml` `visual_features` Z-band tracking (`±3 mm`, light-guide/LED co-location), `--max-radius` checks, and side-by-side FRONT vs translucent 3D viewport inspection.

## [0.8.7] - 2026-12-12

### Added
- **Multi-Page Offline Cockpit Architecture (`v1.5`)** (`tools/fab_cockpit/subpages.py`, `tools/fab_cockpit/build_cockpit.py`, `tools/fab_cockpit/cockpit_i18n.py`, `tools/fab_cockpit/manifest-schema.md`):
  - **Standalone Markdown Subpages (`guide/doc-*.html`)**: `.md` documents declared in `downloads` / `docs` (such as `prd.md` and `firmware/README.md`) are automatically compiled via a zero-dependency Markdown→HTML renderer into styled offline sibling pages (`guide/doc-prd.html`, `guide/doc-firmware.html`) with TOC jump links, shared Dark/Light theme sync, and a sticky "← 返回驾驶舱主页" top bar — replacing raw `<details><pre class="doc-pre">` Markdown dumps on `guide/index.html`.
  - **Explicit Manufacturing Readiness Gate (`READY` / `CONDITIONAL GO` / `NOT READY`)**: derives an authoritative Go / Conditional / No-Go verdict banner right below the Hero from `stage`, `pending_actions`, and `status: open` entries in `../log/pitfalls.yaml`, splitting Batch A (can start now) vs Batch B (gated pending caliper/procurement verification) with one-click CTA to `manufacturing.html`.
  - **Standalone Manufacturing Plan (`guide/manufacturing.html`)**: generates a 6-section fabrication playbook covering readiness verdict & phased roadmap, printable-only 3D print job sheet (strictly isolating PCB reference STLs), PCB ordering spec table, 1:1 BOM procurement table, soldering/flashing/current-limited bring-up steps, and an assembly + G1–G5 checklist synced with `index.html` via `localStorage` (supports optional `manufacturing_plan` overrides in `cockpit-manifest.json`).
  - **Path-Deduplicated 6-Group Delivery Matrix**: replaces the flat `.dl-grid` chip soup in Section `06` with a structured 6-group table (`01 · 3D 打印件 STL` → `06 · 工程文档、制造计划与避坑账本`) deduplicated by `Path.resolve()`, displaying filename, relative path `<code>`, destination/purpose role (explicitly flagging PCB reference STLs with `⚠️ 勿直接打印`), file size, and Download / Read actions.
- **Sibling Subpage Link Auditing** (`tools/fab_gates/package_gate.py`): `check_html_links()` now checks all relative links by default (including same-directory sibling `.html` subpages) and recursively audits every linked sibling subpage in workspace mode (`subpages_checked` / `subpage_audits`).

### Changed
- **Stage 5 Multi-Page Packaging Contract** (`AGENTS.md`, `tools/fab_cockpit/manifest-schema.md`): updated Stage 5 to compile and bundle `guide/*.html` (`index.html` + `manufacturing.html` + `doc-*.html`) in final 6-folder delivery ZIPs.

## [0.8.6] - 2026-12-10

### Added
- **Unified Cockpit IA (`00`→`06`), Native Multi-Board PCB (`pcb.boards`), Action Banner & Image Budget Guard (v1.4.5)** (`tools/fab_cockpit/build_cockpit.py`, `tools/fab_cockpit/cockpit_i18n.py`, `tools/fab_cockpit/manifest-schema.md`):
  - Reorganized cockpit into a clean 7-section lifecycle (`00 PRD` → `01 ID & 3-View` → `02 3D & Cross-Section` → `03 Schematic & Multi-Board PCB` → `04 Wiring` → `05 Pinout & BOM` → `06 G1–G5 Checklist & Downloads`).
  - Added native `pcb.boards` multi-board switcher (`全部板卡 (N)`) synchronized with `双面并排 / 仅 F.Cu / 仅 B.Cu` layer tabs and automatic per-board Gerber/KiCad download collection (100% backward-compatible with legacy single-board `pcb.fcu_svg/bcu_svg`).
  - Added top Action Required banner merging `pending_actions` with auto-discovered `status: open` items from `../log/pitfalls.yaml`, plus `> 400 KB` inline bitmap / `> 6 MB` HTML budget warnings.
- **Dual-Layer Engineering Experience Loop (`fab-pitfalls/v1`)** (`templates/pitfalls.yaml`, `scripts/init_project.py`, `scripts/harvest_lessons.py`, `AGENTS.md`):
  - Standardized executable per-project pitfall ledgers (`log/pitfalls.yaml` + `invariant_rule.{statement,kind,check,automatable}` + `detected_by`) and Stage 5B knowledge harvester (`scripts/harvest_lessons.py` v1.1 with `--bundle` / `--write-lessons` and full YAML block-scalar fallback parsing).
- **Extracted Delivery ZIP Link Audit** (`tools/fab_gates/package_gate.py`): added `check_zip_bundle()` so `package_gate.py <delivery.zip>` extracts a manufacturing ZIP to a temporary directory and audits every bundled HTML's relative download/asset links (`PIT-038`).
- **End-to-End Pitfall Harvest (`LSN-0029`)** (`knowledge/lessons/LSN-0029-test6-end-to-end-dfma-pcb-firmware-and-packaging-pitfalls.md`, `knowledge/README.md`, `AGENTS.md`): consolidated mechanical gravity/lock separation, internal COTS explicit retention (`PIT-027`), BOM fastener axial engagement (`PIT-040`), real board-solid retention probes & isolated `03-PCB/reference-models/` STLs (`PIT-039`/`PIT-041`), assembly insertion-path sweep undercut checks, pad-edge circular PCB margins, ESP32-C3 strapping/ADC2 blacklist, C++ `math.h` macro collisions, and single-source-of-truth Stage 5 sync.

### Fixed
- **Firmware Gate Toolchain Auto-Discovery & No-Silent-Pass** (`tools/fab_gates/firmware_gate.py`): auto-probes `~/.platformio/penv/bin/pio`, `~/.local/bin/pio`, `/opt/homebrew/bin/pio`, and `arduino-cli`; validates `.pio/build/*/firmware.bin` freshness against source mtimes; exits `1` on `SKIPPED_NO_TOOLCHAIN` by default (opt-in `--allow-no-toolchain` / `--require-compile`).
- **Schematic Frame-Bounds Guard, `A4 -> A3` Auto-Upgrade & Subtitle Wrapping** (`tools/fab_sch/build_schematic.py`): checks A4/A3 safe areas and title-block exclusion, auto-upgrades dense layouts to A3, exits `1` on explicit coordinate overflow, and wraps long subtitles cleanly across KiCad `comment 1..4`.
- **Wiring Diagram Hard Endpoint Validation** (`tools/fab_wiring/render_wiring.py`): falls back to `left_pins + right_pins` on side modules and exits `1` on unresolved endpoints or 0 routed wires.
- **Knolling Parts Matrix Now Includes PCB & COTS `context_volumes`** (`tools/fab_cockpit/build_cockpit.py`, `tools/fab_cockpit/cockpit_i18n.py`): removed the `!matrixMode` suppression of `CTX_VOLS` so enabling `零件矩阵：开` lays out internal PCBs, COTS modules, and fasteners alongside printed STLs (dynamically re-packing when `参考壳/板卡` is toggled), and added the native `pcb` (`自制 PCB 板卡`) catalog category.

## [0.8.5] - 2026-12-10

### Fixed
- **Strict Orthographic Projection in Multi-View Contact Sheet** (`tools/fab_gates/dfm_gate.py`): switched Front (`pitch=0`), Side (`pitch=0`), and Top (`pitch=π/2` with singularity guard) panels of `render_multiview_png` from perspective (`fov_f`, `pitch=0.05`) to true parallel orthographic projection (keeping perspective only for Iso), eliminating perspective distortion when running `ortho_measure.py compare`.
- **Automatic Horizontal Mirror-Flip Matching** (`tools/fab_cad/ortho_measure.py`): `compare` now evaluates both normal and horizontally mirrored orientations (`max(iou_normal, iou_flipped)`, disableable via `--no-auto-flip`) and reports `horizontally_flipped`, preventing false low IoU when CAD side views face opposite the concept sheet.
- **Dark-Mode Language Bar & Fastener i18n Key** (`tools/fab_cockpit/cockpit_i18n.py`): added `html[data-theme="dark"]` styling for `#fabLangBar` and added `"标准五金紧固件"` + updated Section 03 title keys in `EXACT`/`REPLACE_RULES`.

### Added
- **True-STL Cross-Section Slicer & CLI** (`tools/fab_cad/profiles.py`): added `slice_stls_to_section_svg()` + CLI (`python3 tools/fab_cad/profiles.py slice <stl_dir> -o design/section-yz.svg --plane yz|xz`) that directly intersects exported binary STL triangles against `X=offset` or `Y=offset` for 100% single-source-of-truth cross-section verification (capturing oblique cuts, threads, USB-C ports, and knob top wall thickness).
- **Cockpit Section SVG & Orthographic Sheet Embedding (v1.4.2)** (`tools/fab_cockpit/build_cockpit.py`, `tools/fab_cockpit/manifest-schema.md`): added optional `section_svg` and `ortho_image` fields rendered inline inside Section 03 of `guide/index.html`.
- **Browser-Free Multi-View & Section Audit in Visual Gate** (`tools/fab_gates/visual_gate.py`): auto-generates `06-dfm-multiview.png` via `dfm_gate.render_multiview_png` whenever `design/exports/*.stl` exist (even without Chrome/Playwright), and audits optional `design/*section*.svg` and `design/*ortho*.png|jpg`.
- **Empty `context_volumes` Audit Warning** (`tools/fab_gates/package_gate.py`): emits a non-blocking `warnings` entry when a `fab-cockpit-builder` HTML has 3D parts but `CTX_VOLS = []`.

### Changed
- **v0.8.5 Project Scaffolder** (`scripts/init_project.py`): now generates Stage 0 `guide/cockpit-manifest.json`, adds `form_proportions` to `electronics/pcb/constraints.yaml`, and updates generated project `README.md` to the v0.8.5 workflow.
- **Quick-Start Guides & COTS Spec Clarification** (`docs/START-YOUR-PROJECT.md`, `docs/START-YOUR-PROJECT.en.md`, `catalog/seeed-cots/ec11-rotary-encoder.yaml`): updated bilingual quick-start docs from v0.7.0 to v0.8.5 (`doctor.py`, Stage 1B ortho 3-view, `profiles.py`, `ortho_measure.py`, `fab_pcb`), and clarified that EC11 `shaft_length_above_mount_face: 15.0` is measured from the top metal housing mounting face (~5 mm bushing + 10 mm shaft), not the body bottom.

## [0.8.4] - 2026-12-10

### Added
- **Zero-Dependency Orthographic 3-View Analyzer & VISTA-CAD Deterministic Silhouette Judge** (`tools/fab_cad/ortho_measure.py`, `tools/fab_cad/README.md`):
  - `analyze`: pure-Python PNG decoder (with macOS `sips` fallback for JPG/WEBP) that segments `FRONT | SIDE | TOP` panels on a light/white background (auto-filtering bottom text labels), audits cross-view height/width consistency (`<= 12%`), and extracts exact `H/D`, `bottom_taper_ratio`, `top_slope_deg`, and a 16-slice scaled 2D `(r, z)` outer silhouette curve.
  - `compare`: implements the deterministic **VISTA-CAD (arXiv:2612.02631v1)** judge — aligns reference orthographic silhouettes against `dfm_gate.py --render` views in a canonical `128×128` frame and computes `silhouette_iou`, `boundary_f1_at_2px`, and `hd_error` (`PASS` / `NEEDS_REFINEMENT` / `REJECT`), eliminating VLM self-critique hallucinations.
- **Orthographic 3-View Concept Sheet Prompt Template & Research Card**:
  - Added `templates/ortho-3view-prompt-template.md` (bilingual EN/ZH image-to-image orthographic sheet prompt template verified live on `02-pomodoro-knob`, plus consistency gate & IoU judge CLI commands).
  - Added `research/RES-0016-render-to-ortho-to-parametric-cad-pipeline.md` distilling 2025–2026 SOTA (VISTA-CAD, CADeau, IterCAD, Ortho2CAD, Img2CAD) and indexed it in `knowledge/README.md`.

### Changed
- **Contract Hardening (`AGENTS.md` Stage 1 & Rule 12)**: integrated `templates/ortho-3view-prompt-template.md`, `ortho_measure.py analyze` (mandatory cross-view consistency & pixel proportion extraction before CAD), and `ortho_measure.py compare` (mandatory deterministic Silhouette IoU acceptance test — banning VLM-only self-verdicts).

## [0.8.3] - 2026-12-10

### Added
- **2D Filleted Profile Revolution, 1:1 Cross-Section SVG & Positive-Fit Assertions** (`tools/fab_cad/profiles.py`, `tools/fab_cad/README.md`):
  - `fillet_polygon_2d()` & `arc_points()`: builds smooth 2D `(r, z)` cross-sections with true circular-arc fillets (auto-clamped against self-intersection), eliminating sharp cylinder/cone stacks and inverted `-=` chamfer bugs on rotational shells, bowls, and blind-top knobs.
  - `revolve_profile_manifold()` & `revolve_profile_tris()`: 360° revolution into guaranteed outward-normal watertight solids (supports both `manifold3d` and zero-dependency pure-Python STL triangle output).
  - `export_section_svg()`: renders millimeter-calibrated 1:1 `design/section-xz.svg` engineering cross-sections overlaying revolved shells, real COTS envelopes (PCB, LED ring, encoder + true datasheet shaft), port-clearance rays, and live `H/D` ratio readouts.
  - `assert_shaft_engagement()` & `assert_proportion_budget()`: positive-fit assertions that catch zero/shallow shaft engagement, knob top punch-through, and concept-to-CAD `H/D` aspect-ratio drift.

### Changed
- **Three-Stage Render-to-CAD Fidelity Workflow** (`AGENTS.md` Stage 1, Rule 3, Rule 12):
  - **Stage 1**: keep candidate exploration lightweight (2–3 single 3/4 renders); once the user selects one concept, generate **1 white-background Orthographic ID Concept Sheet** (Front + Side + Top + optional exploded view) for the chosen option only (strictly for external silhouette & parting intent, never as millimeter internal blueprints), and lock 5 dimensionless ratios (`H/D`, upper/lower split, bottom taper, key control ratio, seam style) into `constraints.yaml`.
  - **Rule 3**: ban stretching/faking COTS dimensions inside collision scripts; require positive-fit assertions alongside zero-penetration checks.
  - **Rule 12**: mandate 2D filleted `revolve` profiles for rotational organic enclosures and 1:1 `design/section-xz.svg` cross-section output before 3D sign-off.

## [0.8.2] - 2026-12-10

### Fixed
- **Dark-Mode Button & Control Contrast in 3D Cockpit (v1.4.1)** (`tools/fab_cockpit/build_cockpit.py`, `showcase/*/index.html`):
  - Moved all `html[data-theme="dark"]` component overrides to the end of `<style>` (eliminating CSS cascade shadowing) and added complete dark-theme styling for `.cam-bar button`, `.part-inspector`, `.pi-actions button/a`, `.pt-btn`, `.st-pill`, `.part-item.solo`, `.part-item.hidden-part`, `.step-btns button`, `.step-nav button.primary`, `.chk-gate`, `.badge-ok`, `.badge-warn`, and `.sec-num` — eliminating every white-on-white button and unreadable badge in Studio Dark mode.
  - Synced the v1.4.1 dark-mode CSS fix across all 8 compiled showcase cockpits.

### Added
- **3D Viewport Internal Context Enforcement (`context_volumes`)** (`tools/fab_cockpit/build_cockpit.py`, `tools/fab_cockpit/manifest-schema.md`, `AGENTS.md` Rule 12):
  - `build_cockpit.py` now emits an explicit `[FAB-COCKPIT][WARN]` when a manifest declares 3D `parts` + `pcb`/`hardware_items` while leaving `context_volumes` empty.
  - Upgraded `manifest-schema.md` and `AGENTS.md` Rule 12 to mandate `context_volumes` for internal PCBs (`shape: "cylinder"` or box), key COTS modules, and M2/M3 fastener/standoff columns.
- **Mechanical DFM Audit Hints & Bottom-Contact Telemetry** (`tools/fab_gates/dfm_gate.py`, `AGENTS.md` Rule 2 & Stage 5):
  - Added per-part `bottom_contact_area_mm2` and `bottom_contact_ratio` telemetry plus structured `mechanical_checklist_hints` (`MATING_RETENTION`, `WALL_PUNCH_THROUGH`, `BOTTOM_SKIRT_CHECK`, `VISUAL_QA_RECOMMENDED`).
  - Hardened `AGENTS.md` Rule 2 (mandatory mechanical retention between mating shells, `>= 1.2 mm` interior-to-exterior wall clearance against accidental side-wall punch-through, and tilted-shell skirt extension below `Z = 0` before flat truncation) and Stage 5 (mandatory `dfm_gate.py --render` 4-view PNG visual inspection fallback when Playwright is unavailable).

## [0.8.1] - 2026-12-10

### Fixed
- **Zero-Warning Silkscreen Geometry on Compact & Circular PCBs** (`tools/fab_pcb/footprints.py`, `tools/fab_pcb/build_pcb.py`):
  - `XIAO_DIP14`: tightened `F.SilkS` body outline to an inner `11.6 × 18.0 mm` frame strictly between the two pin rows (`pin1_dot` at `(-4.8, -7.62)`, `ref_offset` centered at `(0.0, 0.0)`) and moved the full `17.8 × 21.0 mm` outline + USB-C overhang notch to the `F.Fab` assembly layer.
  - `SOD_123`: shifted cathode `pin1_dot` from `(-2.5, 0.0)` to `(-2.95, 0.0)` to eliminate `silk_over_copper` overlap with Pad 1's solder mask.
  - `MOUNT_M2` / `MOUNT_M2P5` / `MOUNT_M3`: moved mounting-hole `Reference` labels (`H1`–`H4`) to `F.Fab` at `(0.0, 0.0)` so edge-adjacent mounting holes never trigger `silk_edge_clearance`.
  - Board title (`B.SilkS`): auto-placed circular-board titles inside the safe chord (`cy + 0.42*R`) with chord-width font-size clamping so long titles never clip `Edge.Cuts`.
  - Verified against real KiCad 9 `kicad-cli` + `kicad_gate.py` on a compact Ø62 mm circular carrier (`02-pomodoro-knob`): `silk_over_copper` dropped `1 → 0`, `silk_edge_clearance` dropped `3 → 0`, total warnings dropped `16 → 12` (zero silkscreen/clearance/copper warnings; `0 errors / 0 unconnected / PASS`).

### Changed
- **Anti-Drift Workflow Rules** (`AGENTS.md`):
  - **Stage 1**: require a 3-line geometry-semantics confirmation (distinct solid body count, key axis tilts/orientations, material/diffuser split planes) after Gate 1 concept selection and before writing the first line of 3D CAD code.
  - **Stage 5**: enforce mandatory `cockpit-manifest.json` copy & parameter sync against the final `constraints.yaml`/REV before final manufacturing ZIP packaging, and verify that the ZIP bundles the latest `guide/index.html`, `prd.md`, and `bom.csv`.

## [0.8.0] - 2026-12-10

### Added
- **Zero-Dependency Declarative 2-Layer KiCad 9 PCB Compiler (`tools/fab_pcb/`)**:
  - `tools/fab_pcb/footprints.py`: parametric KiCad 9 S-expression footprint library (`XIAO_DIP14`, `SMD_0805/0603/1206`, `SOD_123`, `SOT23_3`, `WS2812B_5050`, `EC11_ENCODER`, `TACT_6X6`, `GROVE_4P_2MM`, `JST_PH_<N>P`, `HDR_1X<N>`, `SCREW_TERM_2P`, `TEST_POINT`, `MOUNT_M2/M2P5/M3`, `CUSTOM`) with mandatory `F.SilkS` body outlines, Pin-1 dots, and `F.CrtYd` courtyards.
  - `tools/fab_pcb/router.py`: 2-layer (`F.Cu` + `B.Cu`) grid A* auto-router with strict `circle`/`rect`/`rounded_rect`/`polygon` board-outline containment, Manhattan layer bias, high turn penalty + greedy 45° polyline smoothing (`non_45_count == 0`, `staircase_zigzags <= 1`), exact 0°/45°/90° off-grid pad escape doglegs, and automatic SMD `GND` pad via-stitching into `B.Cu`.
  - `tools/fab_pcb/build_pcb.py` & `tools/fab_pcb/README.md`: single-command compiler (`pcb-manifest.json` → pre-route OBB courtyard & hole-to-hole audit → auto-route → `.kicad_pcb` + JLCPCB `.kicad_dru` → C++ `ZONE_FILLER` copper pour → 7-layer Gerber + drill zip → `blueprint-top.svg` / `blueprint-bottom.svg` → `kicad_gate.py` verification).
  - Stress-tested against real KiCad 9 `kicad-cli` + `kicad_gate.py` on both a Circular Ø66 mm Pomodoro Dial (`0 errors / 0 unconnected / 0 non-45° / 1 zigzag / PASS`) and a Rounded-Rect 56×42 mm Sensor Carrier (`0 errors / 0 unconnected / 0 non-45° / 0 zigzags / PASS`).
- **Contract & Knowledge Loop**: updated `AGENTS.md` (Stage 3 & Rule 13) to make `tools/fab_pcb/build_pcb.py` the default 2-layer PCB engine, authored `LSN-0028`, and updated `knowledge/README.md` (28 lessons).

## [0.7.0] - 2026-12-10

### Added
- **Progressive Living Cockpit (v1.4)** (`tools/fab_cockpit/build_cockpit.py`, `tools/fab_cockpit/cockpit_i18n.py`, `tools/fab_cockpit/manifest-schema.md`):
  - **Stage 0–5 Progressive Compilation**: `build_cockpit.py` now compiles cleanly starting from Stage 0 (with zero STLs or PCBs yet), displaying a live 6-stage progress stepper (`S0 PRD` → `S5 Ready`), optional `prd_summary` baseline cards, and clean pending-stage placeholders that light up progressively as each engineering gate passes.
  - **Stage 1 Multi-Concept Industrial Design Gallery (`concept_options`)**: embeds local PNG/JPG/WEBP/SVG concept renders offline (base64 data URIs) into interactive side-by-side design option cards with style tags, pros/cons, print-time estimates, and click-to-select highlighting.
  - **Studio Dark / Drafting Light Theme Toggle**: added a persistent `🌙 暗房` / `☀ 浅色` switcher that dynamically updates page cards, controls, and the WebGL 3D studio backdrop + reference grid contrast.
- **Progressive Human-in-the-Loop & Session Handoff Contract** (`AGENTS.md`, `LSN-0027`): upgraded Section 0 so agents compile the skeleton cockpit right after Stage 0, present 2–3 distinct industrial design concept options in Stage 1, progressively refresh `guide/index.html` at every stage, and hand off across clean sessions at major stage boundaries to avoid context-compaction stalls.
- **Showcase Sync**: recompiled and synced all 7 featured showcase cockpits to v1.4 (Studio Dark/Light + 6-stage bar).

## [0.6.3] - 2026-12-10

### Added
- **Actionable KiCad PCB Root-Cause Diagnostics** (`tools/fab_gates/kicad_gate.py`): added `error_breakdown`, `layer_routing` (`f_cu_segments`, `b_cu_segments`, `via_count`, `uses_both_layers`), `origin_pad_pileup_footprints` detection (catching the KiCad `SetPosition` before `Add(pad)` API trap), and machine-readable `diagnostic_hints` for single-layer crowding, out-of-board traces, courtyard overlaps, and non-45° segments.
- **Cylindrical Reference Volumes in 3D Cockpit** (`tools/fab_cockpit/build_cockpit.py`, `tools/fab_cockpit/manifest-schema.md`): added `shape: "cylinder"` (`diameter_mm` / `height_mm`) support to `context_volumes` so circular PCBs and cylindrical housings render accurately without square box corners poking through round shells.
- **Knowledge & Contract Hardening**: added `LSN-0026` (capturing cold-start PCB, cascaded net-naming, and signed-clamp lessons from WorkBuddy + DS v4.1 Flash testing), updated `AGENTS.md` Rule 11, and refreshed `knowledge/README.md` (26 lessons, 5 reviews).

### Fixed
- **3D Cockpit Button Contrast Bug (v1.3.1)** (`tools/fab_cockpit/build_cockpit.py`): explicitly set `color: var(--ink)` on `.tab-btn`, `.step-chip`, and `.step-nav button` to eliminate white-on-white unselected PCB layer toggle buttons (`仅 F.Cu 顶层` / `仅 B.Cu 底层`), and recompiled all 7 showcase cockpits.

## [0.6.2] - 2026-12-10

### Added
- **Agent vs. Human Author Diff Audit Pipeline**:
  - Added `scripts/run_diff_audit.py` (enforces blind-eval hygiene by refusing to unseal `reference_sealed/summary.md` until `code_grade.json` exists; extracts real STL/BOM/KiCad/firmware/cockpit telemetry into `diff_packet.md`).
  - Added `templates/diff-report.md` with the 4-quadrant gap-analysis schema (Human Wins / Agent Wins / Shared Hard Problems / Outdated Human Practices).
  - Upgraded **Rule 14** in `AGENTS.md` to enforce the 3-step closure loop: `grade → run_diff_audit.py → knowledge harvest`.
- **First Systematic Agent-vs-Human Knowledge Harvest**:
  - Audited `pilot-01-mood-indicator`, `pilot-02-distance-clock`, `pilot-03-smart-bin` (real Fab Academy 2024–2025 human-authored projects) and `pilot-09-lipo-solar-node` (Wave 5 first v0.6 `100/100` run).
  - Authored `knowledge/reviews/REVIEW-0005-agent-vs-human-author-diff-audit.md` and `knowledge/lessons/LSN-0025-human-vs-agent-gap-harvest-and-solar-lipo-redlines.md`, and updated `knowledge/README.md` (5 reviews, 25 lessons).
- **Wave 5 Showcase Addition (`lipo-solar-node`, 8th Featured Project)**:
  - Published `showcase/lipo-solar-node/index.html` (compiled with WebGL v1.3 CAD engine) and `showcase/thumbs/thumb-lipo-solar-node.png`, and updated `showcase/index.html`, `README.md`, and `README.en.md`.

## [0.6.1] - 2026-12-10

### Changed
- **Industrial CAD-Grade 3D Cockpit Viewport (v1.3)** (`tools/fab_cockpit/build_cockpit.py`, `tools/fab_cockpit/cockpit_i18n.py`):
  - **Visual Quality**: upgraded WebGL 1.0 shader to 3-point Blinn-Phong + Fresnel studio lighting with automatic client-side CAD crease-edge extraction (`>28°` dihedral & boundary lines with `polygonOffset` anti-Z-fighting) and a live 3D XYZ orientation gizmo.
  - **Single-Part Inspection**: added pixel-accurate offscreen color-ID 3D canvas picking (single-click select, double-click isolate), Solo/Isolate mode with dynamic orbit pivot & 260ms smooth camera focus, floating Part Inspector bar (`W×D×H mm`, Focus/Isolate/Hide/STL download), and per-part 🎯/👁 controls in the catalog.
  - **Navigation & Resilience**: added Right-drag / Shift+drag / Middle-drag panning, keyboard shortcuts (`F`/`I`/`H`/`E`/`R`/`Esc`), and automatic path resolution for both `guide/`-relative and `workspace/`-relative manifests.
- **Showcase Sync**: recompiled and synced all 6 interactive showcase cockpits (`smart-bin`, `epaper-mmwave-sign`, `vision-ai-gimbal`, `voice-hub`, `smart-planter`, `macro-knob-deck`) to v1.3 with full Chinese/English i18n coverage.

## [0.6.0] - 2026-12-10

### Added
- **Strict 2-Manifold DFM & Multi-View QA Gate** (`tools/fab_gates/dfm_gate.py`): pure-Python checks for `open_edges == 0`, `non_manifold_edges (over2) == 0`, `winding_mismatches == 0`, `signed_volume > 0`, and FDM `>45°` overhang ratios, plus a zero-dependency 2×2 Z-buffer isometric/front/side/top PNG renderer (`--render`).
- **Real C++ SIL Host Unit-Test Execution** (`tools/fab_gates/firmware_gate.py`): compiles and executes `firmware/**/*test*.cpp` via system `clang++` / `g++` (automatically avoiding duplicate-symbol linkage when tests `#include` implementation `.cpp` files directly) alongside PlatformIO / `arduino-cli` MCU build support.
- **Dual-Track CAD Export (STL + ISO 10303 STEP)** (`tools/fab_cad/step_export.py`, `tools/fab_cad/README.md`): `build123d` / `cadquery` dual-track `.stl` + `.step` exporter and export-directory auditor with graceful fallback when OpenCASCADE is not installed.
- **E2 → E3 Physical Fabrication & Caliper Feedback Kit** (`projects/02-macro-knob-deck-e3/E3-FABRICATION-AND-CALIPER-LOG.md`): Bambu Lab A1 + JLC PCB fabrication checklist and G1–G5 caliper measurement log for closing real tolerances back into `catalog/tolerances.yaml`.
- **Wave 5 Held-Out Blind Benchmark Cases** (`evals/fab-academy-shadow/dataset-manifest.yaml` `v0.4-wave5`, 10 total cases): added `fa-2026-lipo-solar-node` (solar LiPo weather node) and `fa-2026-geared-desk-lamp` (geared articulated desk lamp).
- **Versioning Baseline**: added root `VERSION` file, `CHANGELOG.md`, and automatic `foundation_version` stamping in `run_meta.json` and `code_grade.json`.
- **Knowledge Loop Closure**: archived `LSN-0024` covering the v0.6 engineering upgrade and updated `knowledge/README.md` (24 lessons total).

### Changed
- **v0.6 Hard Grading Rubric** (`scripts/run_shadow_eval.py`): rebalanced deterministic 100-point rubric to Catalog (5) + STL/DFM (25) + KiCad DRC/ERC (40) + Cockpit (15) + Firmware & C++ SIL (15). Regression check immediately differentiated `pilot-07-smart-planter` (`97/100`, catching `non_manifold_edges = 2`) from `pilot-08-macro-knob-deck` (`100/100`, `ALL 32 checks passed`).

## [0.5.0] - 2026-12-10

### Added
- **Wave 3 & Wave 4 Blind Cases**: completed `pilot-04` through `pilot-08` (5 consecutive `100/100` runs on the v0.5 rubric) and published 7 featured interactive projects to the bilingual Showcase gallery (`showcase/index.html`) with 16:9 visual thumbnails.
- **Bilingual Documentation & Dual Licensing**: added full English/Chinese README, teacher demo guide, contributor guide, and MIT + CC BY-SA 4.0 dual license.
- **Knowledge Base Harvest & Rule 14**: added `LSN-0021` through `LSN-0023` and `REVIEW-0004`, and enforced **Rule 14** in `AGENTS.md` requiring mandatory knowledge-loop closure after every project or blind benchmark wave.

### Fixed
- **3D Cockpit High-Poly Mesh Shredding** (`tools/fab_cockpit/build_cockpit.py`): removed `max_tris=8000` stride-dropping so 100% of STL triangles are preserved, and moved flat normal computation to WebGL JS (`computeFlatNormals`), reducing `pilot-07` cockpit HTML size by 23% with zero visual holes.
- **MkDocs i18n Language-Switch 404s**: replaced raw HTML `.md` anchor tags with standard Markdown links across bilingual docs so directory-URL builds resolve cleanly.
- **KiCad 9 Zone-Filler Stability Guard**: documented and guarded against `ZONE_FILLER` segfaults via SaveBoard/LoadBoard isolation.
