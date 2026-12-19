---
name: easyeda-cli
description: Optional Maker-Pro adapter for 4-layer+ PCB design, LCSC component lookup, PCB_Drc.checkDetailed(), and Gerber/BOM/CPL/STEP export via EasyEDA Pro / JLCEDA Pro built-in CLI (`lceda-pro` / `easyeda-pro`).
---

# EasyEDA Pro / JLCEDA Pro CLI Adapter

Use this optional adapter when a PCB task exceeds the built-in zero-dependency 2-layer KiCad 9 compiler (`tools/fab_pcb/build_pcb.py`):
- 4-layer+ stackups, impedance-controlled USB/RF routing, or high-density BGA/QFN designs
- Live LCSC / JLCPCB symbol + footprint + 3D model lookup
- Native `PCB_Drc.checkDetailed()` verification or STEP 3D board export from an `.epro` project

## 1. Probe & Fallback First
Always probe local availability before attempting any session command:

```bash
python3 tools/adapters/easyeda_cli/bridge.py --probe --json
```

- **Minimum version**: `v4.1.70` (`recommended >= v4.1.118` for Source APIs, persistence wait, and canvas-consistency wait).
- **Graceful Fallback**: If `available` is `false`, do NOT block the user. Fall back directly to `tools/fab_pcb/build_pcb.py` (2-layer KiCad 9 + automatic JLCPCB BOM & CPL CSV export) and inform the user that 4-layer / `.epro` features require installing JLCEDA Pro `v4.1.118+`.

## 2. Safe Headless Session Lifecycle
Use `EasyEDABridge` from `tools/adapters/easyeda_cli/bridge.py`:

1. Open with `headless=True` (`--headless true`) to avoid hijacking the desktop UI.
2. Default to **read-only** operations (`doctor`, `PCB_Drc.checkDetailed()`, Gerber/BOM/CPL/STEP export). Any script that mutates an `.epro` project MUST pass `mutates_project=True, allow_write=True` only after explicit user confirmation.
3. Always close the session in a `finally:` block (`bridge.close_session(session_id)`).
4. Record every invocation to a JSONL audit log (`audit_log_path`).

## 3. Critical Trap: `REQUEST_TIMEOUT` (No Blind Retry)
EasyEDA Pro CLI's default invocation timeout is 60s. If a timeout occurs (`REQUEST_TIMEOUT`), **the CLI drops the response while the JS script may continue running inside the editor**.
- `EasyEDABridge` marks timed-out results with `retry_safe=False`.
- **Never blindly retry** a timed-out mutation or export. Inspect the session state and output directory first.

## 4. Unified DRC Gate Normalization
Parse raw `PCB_Drc.checkDetailed()` JSON with `parse_drc_detailed(raw)` so results match `tools/fab_gates/` (`status: PASS|FAIL`, `error_count`, `warning_count`).

## References
- Upstream skill & API guide: `https://github.com/easyeda/easyeda-cli-skill` (Apache-2.0)
- Adapter architecture: `research/RES-0019-agent-toolbox-ecosystem-and-adapter-architecture.md`
