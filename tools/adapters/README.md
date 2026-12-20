# `tools/adapters/` — Optional Capability Adapters & Workshop Profiles

> **Architecture Rule**: Keep `ai-digital-fabrication`'s core backbone (`tools/fab_cad`, `tools/fab_pcb`, `tools/fab_sch`, `tools/fab_wiring`, `tools/fab_render`, `tools/fab_models`, `tools/fab_gates`, `tools/fab_cockpit`) **zero-dependency, offline-first, and MIT-clean**.  
> Every optional external desktop app, GPL/AGPL binary, or specialized third-party CLI lives under `tools/adapters/<id>/` with a standardized `adapter.json` contract and graceful fallback.

## Workshop Profiles (Human + Agent Capability Tiers)

| Profile ID | Target Audience | What It Requires |
| :--- | :--- | :--- |
| **`starter`** | Zero-install makers, students, workshops | Pure Python 3.9+ core only (zero external desktop apps) |
| **`maker-pro`** | Domestic/international prototyping & SMT | Adds optional `easyeda_cli` (JLCEDA Pro / EasyEDA Pro) and `slicer_cli` (OrcaSlicer / Bambu Studio / PrusaSlicer) |
| **`fablab-full`** | Full FabLab / hardware engineering lab | Adds `sculta_cli` (analytic B-Rep STEP/3MF), `ngspice_cli` (SPICE simulation), `vpype_cli` (laser path optimization), `image_to_3d` (organic mesh input), and `laser_slicer` (AGPL-3.0 subprocess-isolated 3D-to-2D Waffle/Stacked/Folded laser slicer) |

## Standardized `adapter.json` Contract

Each adapter folder (`tools/adapters/<id>/adapter.json`) declares:

- `id`: unique lowercase snake_case adapter ID matching its folder name
- `name`: human-readable name
- `domain`: `pcb` | `cad` | `slicing` | `simulation` | `laser` | `firmware`
- `capabilities`: list of dot-namespaced capability tags (e.g. `["pcb.4layer", "pcb.smt_cpl"]`)
- `profiles`: list of Workshop Profiles that include this adapter (`maker-pro`, `fablab-full`)
- `license`: SPDX license identifier of the external tool (e.g. `AGPL-3.0`, `GPL-3.0-or-later`, `BSD-3-Clause`, `Proprietary`)
- `isolation`: **`"subprocess"`** or **`"container"`** (MANDATORY for all `GPL*`, `AGPL*`, and `Proprietary` tools — never `import` copyleft libraries in-process into MIT core code!)
- `read_only_default`: boolean (`true` recommended — probing, DRC, slicing estimates, and simulation run read-only; write/order/flash actions require explicit human confirmation)
- `min_version` / `recommended_version`: minimum & recommended external CLI version strings
- `fallback_to`: exact built-in zero-dependency fallback tool/module when this adapter is not installed
- `probe`: read-only detection spec (`binaries`, `extra_paths` per OS, `env_vars`, `version_args`)
- `install_hints`: OS-specific installation commands (`Darwin`, `Linux`, `Windows`, `default`)
- Optional `SKILL.md`: progressive-disclosure agent instructions (`name` + `description` at startup; `< 500` lines body loaded on demand per [agentskills.io](https://agentskills.io/specification)).

## Usage

```bash
# Inspect all discovered adapters & Workshop Profile readiness
python3 tools/adapters/registry.py

# Filter by Workshop Profile or emit machine-readable JSON
python3 tools/adapters/registry.py --profile maker-pro
python3 tools/adapters/registry.py --json

# Integrated automatically into the repository doctor
python3 scripts/doctor.py --profile maker-pro
```
