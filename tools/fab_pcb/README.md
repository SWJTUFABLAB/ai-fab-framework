# `tools/fab_pcb/` — Declarative 2-Layer KiCad 9 PCB Compiler (Zero-Dependency)

Compiles a concise declarative `pcb-manifest.json` directly into a DRC-verified, JLCPCB-ready 2-layer KiCad 9 PCB package (`*.kicad_pcb`, `*.kicad_dru`, filled `F.Cu` + `B.Cu` GND copper pours, `*-gerbers.zip`, `blueprint-top.svg`, `blueprint-bottom.svg`, and `pcb-gate-report.json`).

## Why This Exists

Hand-writing 400+ lines of raw `pcbnew` coordinates frequently causes AI agents to loop for 30–70+ minutes on trace collisions, footprint courtyard overlaps, off-grid non-45° traces, or single-layer (`B.Cu = 0`) routing deadlocks. `fab_pcb` replaces imperative coordinate scripting with a declarative placement + net manifest compiled by a deterministic 2-layer A* router and verified against real KiCad 9 `kicad-cli` DRC.

## Usage

```bash
python3 tools/fab_pcb/build_pcb.py <pcb-manifest.json> -o <output_dir>
```

Optional flags:
- `--skip-kicad`: emit `.kicad_pcb` and `.kicad_dru` only (skip `ZONE_FILLER`, Gerber/SVG export, and `kicad_gate.py`).

## Pipeline Stages

1. **Pre-Route Placement Audit** (before routing):
   - Oriented Bounding Box (SAT) courtyard overlap detection across all footprints.
   - Pad & NPTH drill board-outline containment & copper-to-edge margin check.
   - Inter-footprint hole-to-hole wall clearance check (`>= 0.50 mm`).
2. **2-Layer (`F.Cu` + `B.Cu`) A* Auto-Router**:
   - Strict board-outline containment (`circle`, `rect`, `rounded_rect`, `polygon`).
   - Manhattan layer preference (`F.Cu` horizontal, `B.Cu` vertical) + high turn penalty + 45° polyline smoothing (eliminates staircase zigzags).
   - Exact 0°/45°/90° off-grid pad escape doglegs (`non_45_count == 0`).
   - Automatic SMD `GND` pad via-stitching into the unbroken `B.Cu` ground plane when `gnd_pour: true`.
3. **Zero-Dependency JLCPCB SMT BOM & CPL Export (`smt_export.py`)**:
   - Automatically emits `<name>-jlcpcb-bom.csv` (`Comment,Designator,Footprint,LCSC Part #`, grouped by identical value/footprint/LCSC) and `<name>-jlcpcb-cpl.csv` (`Designator,Mid X,Mid Y,Layer,Rotation`, Gerber Y-up `Mid Y = -y` with default JLCPCB rotation offsets) — runs even under `--skip-kicad`.
   - Supports optional per-component fields in `pcb-manifest.json`: `lcsc` (e.g. `"C17630"`), `dnp` (`true` excludes from BOM/CPL), `layer` (`"F.Cu"` / `"B.Cu"`), `smt` (override SMD/THT classification), and `jlcpcb_rot_offset` (per-part degree override).
   - Emits `smt_readiness` summary flagging missing/invalid LCSC part numbers and reminding to verify polarized SMD orientations (`WS2812B_5050`, `SOD_123`, `SOT23_3`) in JLCPCB's 3D assembly preview.
4. **Native KiCad 9 Output & Verification**:
   - Emits KiCad 9 `(version 20241229)` `.kicad_pcb` + JLCPCB-safe `.kicad_dru`.
   - Runs KiCad C++ `ZONE_FILLER` to bake filled `F.Cu` & `B.Cu` copper pours.
   - Exports 7-layer Gerbers + Excellon drill zip (`*-gerbers.zip`) and board-cropped `blueprint-top.svg` / `blueprint-bottom.svg`.
   - Runs `tools/fab_gates/kicad_gate.py` and returns a structured JSON summary (`status: "PASS"` when `errors == 0`, `unconnected == 0`, `drill_hazards == 0`, `trace_angles.status == "PASS"`).

## Built-in Footprints

| Type | Description |
| --- | --- |
| `XIAO_DIP14` | Seeed Studio XIAO 2×7 2.54 mm DIP + USB-C overhang silkscreen |
| `SMD_0805`, `SMD_0603`, `SMD_1206` | 2-pad SMD passives (resistors / capacitors) |
| `SOD_123` | 2-pad polarized SMD diode |
| `SOT23_3` | 3-pad SOT-23 MOSFET / transistor |
| `WS2812B_5050` | 4-pad 5050 addressable RGB LED |
| `EC11_ENCODER` | Rotary encoder + push switch + 2× NPTH mounting legs |
| `TACT_6X6` | 6×6 mm 4-pin tactile push switch |
| `GROVE_4P_2MM` | 4-pin 2.0 mm pitch Grove / HY2.0 connector |
| `JST_PH_<N>P` | N-pin 2.0 mm pitch JST-PH header (e.g. `JST_PH_2P`, `JST_PH_4P`) |
| `JST_XH_<N>P` | N-pin 2.54 mm pitch JST-XH header (e.g. `JST_XH_5P` for 28BYJ-48 stepper) |
| `HDR_1X<N>` | N-pin 2.54 mm pitch pin header (e.g. `HDR_1X4`, `HDR_1X6`) |
| `SCREW_TERM_2P` | 2-pin 5.08 mm screw terminal |
| `TEST_POINT` | 1.2 mm SMD test pad |
| `MOUNT_M2`, `MOUNT_M2P5`, `MOUNT_M3` | Non-plated mounting holes with screw-head keepout courtyard |
| `CUSTOM` | Inline custom footprint via `"custom_footprint": { "body_w", "body_h", "pads": [...] }` |

## Minimal `pcb-manifest.json` Example

```json
{
  "name": "sensor-carrier",
  "title": "SENSOR CARRIER REV1.0",
  "board": {
    "shape": "rounded_rect",
    "cx": 100.0,
    "cy": 100.0,
    "width": 56.0,
    "height": 42.0,
    "corner_radius": 3.0
  },
  "rules": {
    "clearance": 0.25,
    "signal_width": 0.30,
    "power_width": 0.50,
    "edge_clearance": 0.75,
    "gnd_pour": true,
    "gnd_net": "GND"
  },
  "components": [
    {
      "ref": "U1",
      "type": "XIAO_DIP14",
      "value": "XIAO-ESP32-S3",
      "x": 88.0,
      "y": 100.0,
      "rot": 0,
      "pins": { "5": "I2C_SDA", "6": "I2C_SCL", "12": "3V3", "13": "GND" }
    },
    {
      "ref": "J1",
      "type": "GROVE_4P_2MM",
      "value": "I2C_GROVE",
      "x": 114.0,
      "y": 100.0,
      "rot": 0,
      "pins": { "1": "I2C_SCL", "2": "I2C_SDA", "3": "3V3", "4": "GND" }
    }
  ]
}
```
