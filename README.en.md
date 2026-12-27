# AI Digital Fabrication

[简体中文](README.md) ｜ **English**

[![Version](https://img.shields.io/badge/version-v0.22.0-0F766E?style=flat-square)](CHANGELOG.md) [![3D Showcase](https://img.shields.io/badge/3D_Showcase-16_Projects-D97706?style=flat-square)](https://mouseart2025.github.io/ai-digital-fabrication/showcase/?lang=en) [![License](https://img.shields.io/badge/license-MIT_%2B_CC_BY--SA_4.0-18181B?style=flat-square)](LICENSE) [![CAD%20%2B%20EDA](https://img.shields.io/badge/Engine-WebGL_v2.4_%7C_KiCad_9_%7C_C%2B%2B_SIL-059669?style=flat-square)](tools/)

> **Chaihuo Makerspace × Seeed Studio Open Co-Creation Initiative (v0.22.0)**  
> An open-source engineering foundation that lets human makers, educators, and AI Agents build **real, printable, manufacturable, and inspectable hardware** together—from Stage 0 hardware path routing, low-token capability discovery (`query_catalog.py`), and silent BOM preflight (`bom_preflight.py`), to single-backbone massing-first concept rendering (with graceful clay fallback) to 3D-printable STLs, true-shape laser nesting, real-mesh COTS collision/port-corridor/pinmap/3D-wiring gates, KiCad 9 schematics & 2-layer PCBs with zero-dependency JLCPCB SMT BOM/CPL export, extensible optional capability adapters (`tools/adapters/` for EasyEDA Pro, headless slicers, Sculta, Ngspice, and vpype), compiled firmware, unified `fab_check` orchestration with `slicer_cli` filament/time estimates, and an interactive offline 3D cockpit (`fab_cockpit v2.2`) featuring 211 normalized COTS 3D models (181 port-calibrated, 865 verified ports), Stage 0 1:1 3D BOM workbench, auto-discovered mechanical motion simulation (sliders + auto-play + coupled joint readouts), enhanced step-by-step assembly focus, 2D/3D physical wiring, offline cockpit regression gates (`COCKPIT-KINEMATICS-01` / `COCKPIT-STEPS-01`), and a [3D Model Ingestion Guide](docs/3d-model-ingestion-guide.md).

---

## 1. What Is This Project?

If you have ever asked a general-purpose AI to design a piece of hardware, you probably ran into the same walls: guessed dimensions that never fit real modules, unprintable floating geometry, hand-wavy block diagrams instead of real schematics, and PCBs you would never dare send to a fab house.

![Human + Educator + AI Agent Co-Creation Workflow](docs/assets/workflow-en.svg)

**`ai-digital-fabrication` gives AI Agents a real-world engineering backbone**—built on the [Fab Academy](https://fabacademy.org/2026/schedule.html) methodology and field-tested at Chaihuo Makerspace:

1. **Human-in-the-Loop Engineering Contract (`AGENTS.md`)**: Forces AI Agents to align requirements (Gate 0) and get concept sketches approved (Gate 1) *before* writing CAD or PCB code.
2. **Measured COTS Hardware & Tolerance Catalog (`catalog/`)**: **278 measured YAML cards** and **211 normalized 3D models** (181 port-calibrated, 865 verified ports; backed by Capability Index v1.1 with 238 canonical modules and 3 scene profiles) spanning the Seeed XIAO/Grove baseline plus 10 engineering domain packs (power-battery, laser-enclosure, desktop-iot, micro-UAV, motion-mechanism, acoustic-audio, optics-light, outdoor-weatherproof, cnc-milling-fixture, thermal-highpower) — exact dimensions, mounting holes, keep-outs, and evidence levels — plus lab 3D-printing and laser-cutting tolerance baselines.
3. **Real-Engine Automated Hard Gates (`tools/`)**: Verified by real engineering engines—not AI self-praise—including watertight STL & collision checks, native KiCad 9 schematic ERC (0 errors) + 2-layer copper-poured PCB DRC (0 errors), real MCU compilation (`arduino-cli` / PlatformIO), and automated visual QA.
4. **Zero-CDN Interactive 3D Cockpit (`showcase/`)**: Every project compiles into a single self-contained HTML file where students and makers can rotate 3D assemblies in WebGL, flatten all parts into a Parts Matrix, step through assembly instructions, and inspect native KiCad 9 schematics and PCB blueprints.

| Dimension | Generic AI Chat | AI Agent + This Repository |
|---|---|---|
| **Module Dimensions** | Guessed from memory; parts don't fit | Grounded in measured `catalog/` YAML cards + official datasheet verification |
| **3D Mechanics** | Concept renders or non-manifold meshes | Single-source parametric Python scripts; watertight (`open_edges=0`) & collision-checked |
| **Electronics & PCB** | Conceptual diagrams; not manufacturable | Native KiCad 9 schematic (0 ERC errors) + 2-layer copper-pour PCB (0 DRC errors) + Gerbers + automatic JLCPCB SMT BOM/CPL (plus optional EasyEDA Pro 4-layer adapter) |
| **Classroom Handoff** | Scattered files and broken links | One offline interactive 3D cockpit HTML + ready-to-fabricate ZIP package |

---

## 2. Live Showcase: 16 Interactive 3D Engineering Cockpits

No installation required. Click any link below to **orbit the 3D assembly, toggle the Parts Matrix, step through assembly instructions, and inspect native KiCad 9 schematics & PCB layers** right in your browser:

- 👉 **[Open the AI Digital Fabrication Showcase Gallery (All 16 Projects)](https://mouseart2025.github.io/ai-digital-fabrication/showcase/?lang=en)** *(or open `showcase/index.html` locally offline)*

| Featured Project | Mode | Core Hardware & Process | Verified Hard-Gate Results | Live 3D Cockpit |
|---|---|---|---|---|
| **Minecraft Pixel-Sensing Light Sword (4-Color 3MF)** | First v0.21.0 single-plate 0.8 mm face-down flush 4-color 3MF showcase (Bambu Lab A1 + AMS lite) | 240×240×22 mm pixel-relief sword + 0.8 mm flush 4-color inlay (Black/Grey/Translucent Blue PETG/Translucent White PLA) · LED trough 4 front bridges + dual-rib cover (0.35 mm dual-side clamping) · 0-solder Grove (XIAO ESP32-C6 + Grove Shield + MMA7660 + 10×WS2813) | Real A1 slice: 12 swaps / 3.46 g waste / 95.76 g total / 8h6m zero collision · 55 watertight STLs · `cots_mount_gate` & `cockpit_gate` 6/6 PASS · real firmware compile & 21 SIL assertions | [Open v2.3 Cockpit](showcase/minecraft-smart-sword/index.html) |
| **AeroDial · Analog Air-Quality & Weather Gauge** | First v0.18.0 auto motion-sim + 2-layer PCB + laser dial full-stack showcase | 28BYJ-48 z18/z54 pointer gear train (3:1, auto motion sim + auto-play) · 608ZZ Ø22.16 mm PETG bearing seat · laser-engraved dial · custom 2-layer FR-4 carrier PCB (XIAO ESP32-C3 + ULN2003A + SHT40 + OLED + JST XH-5P) | 10× PETG STLs (123.82 g / 12h 11m E2) · 2 coupled joints & 7-step 10/10 part coverage · KiCad DRC 0 errors · 27-wire 3D harness 0 collisions · `cockpit_gate` 6/6 PASS | [Open v2.1 Cockpit](showcase/aerodial-weather-dial/index.html) |
| **DoseDial 6 · Desktop 6-Slot Timed Pill Carousel** | Full-stack mechatronics + 2-layer KiCad PCB + slice estimates (synced to v0.18.0 motion sim) | 28BYJ-48 Double-D z20/z60 indexing gears (3:1, auto motion sim) · 608ZZ hub-bearing tower stack · KW12 homing switch · custom 120×105 mm 2-layer FR-4 carrier PCB (ULN2003A + XIAO ESP32-C3 + OLED + EC11) | 10× PETG STLs (222.6 g / 21h 54m E2) · 6/6 invariants & 15 COTS clearance checks 0 fail · KiCad DRC 0 errors · 18-wire 3D harness 0 collisions · `cockpit_gate` 6/6 PASS | [Open v2.1 Cockpit](showcase/dosedial-6/index.html) |
| **FOCUS FLIP-90 Auto-Flipping Focus Timer** | First v0.15.1 drivetrain & bidirectional snap-fit showcase | Horizontal MG90S + factory horn-pocket 24T/36T involute gears (0°–90° lid) · square-boss coupling · dual independent M3 pins · 45° snap clips · XIAO ESP32-C3 + WS2812B | 6× watertight support-free PETG STLs · 25 swept poses 0 collision · `fab_check` 8/8 gates PASS (incl. `COTS-PRIM-01`) · SIL 7/7 PASS | [Open v2.1 Cockpit](showcase/focus-flip-90/index.html) |
| **LaserWave Seated Bear Waffle Nightlight** | First 3D-SDF volumetric-sliced organic laser sculpture (Pilot · Laser Track A, v0.13.1) | 11 orthogonal waffle ribs (7×4 cross-interlock) + 3-tier glue-free mortise base (3 mm basswood · 104×74×87.6 mm) · pure COTS XIAO ESP32-C3 + 3× WS2812B warm 3-state lamp | 14× 2D→3D single-source watertight STLs (0 open edges · 8,724 faces) · 24 orthogonal slots · 6 base mortise pairs · 37.0 mm COM margin · 2×A4 / 1×6040 true-shape nesting (33% saved) · `laser_gate` 0 failures | [Open v2.0 Cockpit](https://mouseart2025.github.io/ai-digital-fabrication/showcase/laserwave-bear/?lang=en) |
| **85 mm Guarded Indoor Micro-Drone** | AI Blind Eval · UAV Domain Pack v0.9.0 | F4 20A AIO (Serial ELRS 2.4G) · 1103 11000KV ×4 · Gemfan 45 mm tri-blade · 2S 450 mAh LiHV | 3× strictly 2-manifold PETG-CF STLs (8.62 g) · 96/96 rotor rays clear (0% blockage) · 1.99 mm tip gap · UAV gate PASS | [Open v2.0 Cockpit](https://mouseart2025.github.io/ai-digital-fabrication/showcase/guarded-micro-drone/?lang=en) |
| **Mechanical Mimosa Desk Lamp** | Human + AI Benchmark (Project 01) | Ø78 mm circular 2L PCB · 1218-N20 worm gear · ISO-53 gears · Wood/Origami dual variants | 9× watertight STLs · 9/9 PCB DRC PASS · 12-step animated assembly | [Open 3D Cockpit](https://mouseart2025.github.io/ai-digital-fabrication/projects/01-fab-genome/guide/?lang=en) |
| **Lantern Light-Column Pomodoro Timer** | Human + AI Co-Design (**First v1.5 Multi-Page Cockpit**) | XIAO ESP32-C3 · Ø60×60.8 lantern diffuser column · EC11 knob · 3× 2L PCBs (Main / Encoder / Dual LED Bars) | 4× strictly 2-manifold STLs · 6/6 insertion paths clear · IoU 0.869 · ERC 0 & 3-board DRC 0 · 455 SIL assertions PASS | [Open v1.5 Cockpit](showcase/knob-light-pomodoro/index.html) |
| **Silent Desktop Pomodoro Timer Knob** | Human + AI Co-Design (**First v0.8 Showcase**) | XIAO ESP32-S3 · Ø78 tilted diffuser bowl · EC11 knob · 24-LED ring · `fab_pcb` Ø60 circular 2L PCB | 3× strictly 2-manifold STLs · KiCad 9 ERC 0 & DRC 0/0 (0 silk warnings) · C++ SIL 55/55 & ESP32-S3 compile PASS | [Open 3D Cockpit](https://mouseart2025.github.io/ai-digital-fabrication/showcase/pomodoro-knob/?lang=en) |
| **Solar LiPo Outdoor Weather Node** | AI Blind Eval **First v0.6 100/100** (pilot-09) | XIAO ESP32-S3 · 3-tier louver hood · Puncture-isolated 18650 box · SS34 + AO3401A solar path | 9× strictly 2-manifold STLs · KiCad 9 ERC 0 & DRC 0/0 · Real C++ SIL 672-cycle PASS | [Open 3D Cockpit](https://mouseart2025.github.io/ai-digital-fabrication/showcase/lipo-solar-node/?lang=en) |
| **mmWave E-Paper Status Sign** | AI Blind Eval **First v0.5 100/100** (pilot-04) | XIAO ESP32-S3 · 24 GHz mmWave Radar · 2.9" E-Paper · 1.7 mm RF window · P-MOS power gate | 3× watertight STLs · KiCad 9 ERC 0 & DRC 0/0 · PlatformIO ESP32-S3 compile PASS | [Open 3D Cockpit](https://mouseart2025.github.io/ai-digital-fabrication/showcase/epaper-mmwave-sign/?lang=en) |
| **Edge AI Dual-Axis Vision Gimbal** | AI Blind Eval Pick (pilot-05) | XIAO ESP32-S3 · Grove Vision AI V2 · Dual ES08A servos · 62° FOV shroud | 9× watertight STLs · 0 swept collision · KiCad 9 ERC 0 & DRC 0/0 · MCU compile PASS | [Open 3D Cockpit](https://mouseart2025.github.io/ai-digital-fabrication/showcase/vision-ai-gimbal/?lang=en) |
| **Desktop AI Voice Hub** | AI Blind Eval **v0.5 Held-Out 100/100** (pilot-06) | Ø150 acoustic enclosure · reSpeaker XVF3800 · MAX98357A · Hardware DPDT mute | 5× watertight STLs · 2L PCB DRC 0/0 (0 zigzags) · KiCad 9 schematic ERC 0 | [Open 3D Cockpit](https://mouseart2025.github.io/ai-digital-fabrication/showcase/voice-hub/?lang=en) |
| **Desktop Smart Micro-Climate Planter** | AI Blind Eval **Wave 4 Held-Out 100/100** (pilot-07) | XIAO ESP32-S3 · Dry/wet ≥6 mm weir + drip loop · 5V inductive pump protection · Pull-out drawer | 8× watertight STLs · KiCad 9 ERC 0 & 2L PCB DRC 0/0 (0 zigzags) · Dry-run safety tests | [Open 3D Cockpit](https://mouseart2025.github.io/ai-digital-fabrication/showcase/smart-planter/?lang=en) |
| **Ergonomic Macro & MIDI Knob Deck** | AI Blind Eval **Wave 4 Held-Out 100/100** (pilot-08) | XIAO ESP32-S3 · 12° angled shell · 4×MX switch plate · Knurled EC11 encoder · 4 light pipes | 8× watertight STLs · KiCad 9 ERC 0 & 2L PCB DRC 0/0 (0 zigzags) · 32 host checks | [Open 3D Cockpit](https://mouseart2025.github.io/ai-digital-fabrication/showcase/macro-knob-deck/?lang=en) |
| **Hybrid-Process Smart Bin** | AI Blind Eval Pick (pilot-03) | 3 mm birch plywood laser-cut body + 3D-printed linkage + XIAO carrier PCB | Laser + FDM hybrid assembly · KiCad 9 DRC 0 · 1-day workshop ready | [Open 3D Cockpit](https://mouseart2025.github.io/ai-digital-fabrication/showcase/smart-bin/?lang=en) |

---


![Live Interactive 3D Engineering Cockpit: Edge AI Dual-Axis Vision Gimbal (WebGL 3D + Parts Catalog + Step-by-Step Assembly)](docs/assets/cockpit-pilot05.png)

> **Real End-to-End Outputs (`pilot-04` mmWave E-Paper Sign · First v0.5 100/100)**: Generated from a 1-page brief—concept sketch, KiCad 9 2-layer copper-pour PCB, and engineering wiring harness:
>
> | Concept Sketch & Enclosure Redlines | KiCad 9 2-Layer PCB (0 DRC Errors) | Engineering Wiring Harness |
> |---|---|---|
> | ![Concept Sketch](docs/assets/concept-pilot04.png) | ![KiCad 9 2L PCB](docs/assets/pcb-fcu-pilot04.png) | ![Engineering Wiring](docs/assets/wiring-pilot04.png) |

## 3. Proprietary Domain Engineering Knowledge (Our Core Moat)

What general-purpose AI lacks is not code generation—it is **lab-verified, manufacturable hardware domain knowledge**. This repository distills Chaihuo Makerspace × Seeed Studio engineering practice, Fab Academy 2024–2026 project audits, and multi-wave blind evals into four machine-readable, gate-enforced knowledge layers (see [`knowledge/README.md`](knowledge/README.md)):

| Knowledge Layer | Scale & Location | Engineering Value |
|---|---|---|
| **10 Engineering Domain Packs** | `knowledge/domains/` + `catalog/<domain>/` + dedicated gates | Covers **power-battery, laser-enclosure, desktop-iot, micro-uav, motion-mechanism, acoustic-audio, optics-light, outdoor-weatherproof, cnc-milling-fixture, and thermal-highpower**—encoding physical redlines into executable checks |
| **41 Empirical Lessons & 5 Reviews** | `knowledge/lessons/LSN-0001~0041`, `knowledge/reviews/REVIEW-0001~0005` | Harvested from real builds & human-vs-agent diffs (KiCad 9 `ZONE_FILLER` guards, non-convex loft traps, hybrid organic-shell + parametric-chassis pipeline `LSN-0033`, true SVG laser geometry gate & 2D→3D SSOT laser cockpit `LSN-0034~0035`, laser render-to-3D three-track routing `LSN-0036`), paired with per-project `log/pitfalls.yaml` regression ledgers |
| **29 Frontier Research Cards & Fab Academy Harvest** | `research/RES-0001~0029`, `knowledge/harvest/` (2024–2026) | Benchmarks AI+CAD/EDA pipelines locally (VISTA-CAD silhouette IoU, Sculta Rust B-Rep, dual-engine PCB, hybrid organic-shell pipeline `RES-0020`, maker laser structures & Fab Academy harvest `RES-0021`, xTool multi-source/HPI computational fabrication & optical-thermal craft `RES-0022`, 3D-to-2D laser slicer landscape & three-track routing `RES-0023`, maker transmission primitives & single-source kinematics schema `RES-0024`) and distills 3 years of real Fab Academy human-authored hardware projects |
| **278 Measured COTS Cards & 211 3D Models** | `catalog/seeed-cots/`, `catalog/models/`, `catalog/capability_index.json` | Tagged with `E0–E3` evidence levels, lab tolerances, and 211 normalized multi-material `.glb` models (181 with calibrated connector `ports`, 865 verified ports; `calibrate_ports` 211/211 PASS) plus Capability Index v1.1 (238 canonical modules) powering Stage 0 discovery, real-mesh clearance gates, and 2D/3D physical wiring |

---

## 4. How to Use This Repository

### Path A｜For Educators & Classroom Demos (Zero Code · 1 Minute)

1. **Present live in class**: Open the [Online Showcase Gallery](https://mouseart2025.github.io/ai-digital-fabrication/showcase/?lang=en) to let students orbit 3D assemblies, toggle the Parts Matrix, step through assembly instructions, and switch between **Studio Dark / Drafting Light** themes (top-right button, ideal for projectors).
2. **Fabricate in your lab**: Follow the benchmark [Manufacturing Guide](projects/01-fab-genome/reproduction/manufacturing-guide.md) and [Physical Verification Checklist](projects/01-fab-genome/reproduction/verification-checklist.md).
3. **Co-create without coding**: See [`CONTRIBUTING.en.md`](CONTRIBUTING.en.md) for 15-minute zero-code contribution paths (including using familiar web AI tools).

---

### Path B｜Build a New Hardware Project with Your AI Agent (Progressive 4-Step Flow)

> **Why progressive?** Don't ask an AI to dump CAD, PCB, and firmware in one giant chat turn. Starting in **v0.7.0**, the Living Cockpit compiles right from **Stage 0**—so you see the project frame in your browser after the first conversation, then light up concept renders, 3D STLs, KiCad PCBs, and verification gates step by step.

#### Step 1: Open the repository in your AI Agent / coding tool

Works out of the box with **WorkBuddy, Cursor, Claude Code, Gemini CLI, Windsurf**, or any agent that reads workspace files (`AGENTS.md`, `.cursorrules`, `CLAUDE.md`):

```bash
git clone https://github.com/mouseart2025/ai-digital-fabrication.git
cd ai-digital-fabrication
```

*(If your agent supports cloning repos directly, you can also paste this GitHub URL and ask it to clone into your workspace first.)*

#### Step 2: Kick off Stage 0 — Align Requirements & Light Up the Skeleton Cockpit

Paste this starter prompt (replace the bracketed idea):

```text
Please read AGENTS.md first and follow the 6-stage Fab Academy gated workflow to build a new hardware project under projects/:
[I want to build a desktop Pomodoro timer knob using XIAO ESP32-C3 + EC11 rotary encoder + LED ring, FDM 3D-printed enclosure, USB-C powered.]

Stay in Stage 0 first:
1. Ask 3–5 concise questions to align dimensions, interaction, power, and my lab machines;
2. Once aligned, write a 1-page prd.md and immediately compile a Stage 0 skeleton cockpit (guide/index.html) using tools/fab_cockpit/build_cockpit.py;
3. Wait for my sign-off before writing any 3D CAD or PCB code.
```

> Open `projects/<your-project>/guide/index.html` right away: you'll see the live `S0 → S5` progress bar, your PRD baseline cards, and Studio Dark / Drafting Light toggle.

#### Step 3: Compare Multi-Concept Industrial Designs (Stage 1 → Stage 2)

After approving `prd.md`, reply:

```text
PRD approved. Move to Stage 1: propose 2–3 distinct industrial design concepts (e.g., Dieter Rams minimalist vs. playful sculptural) with pros/cons and print-time estimates, add them to concept_options in cockpit-manifest.json, and recompile the cockpit so I can pick one before locking dimensions.
```

Pick your preferred design in the cockpit gallery, then let the agent lock COTS dimensions from `catalog/` (Stage 2).

#### Step 4: Build Stage by Stage & Start Fresh Sessions to Avoid Context Stalls (Stage 3 → Stage 5)

Run engineering stages incrementally and refresh the cockpit after each gate passes:
- **Stage 3A (Mechanics)**: Parametric CAD + STLs → pass `dfm_gate.py` (watertight & 0 collision) → lights up the **WebGL 3D Viewport**.
- **Stage 3B (Electronics & PCB)**: Native KiCad 9 schematic + 2-layer copper-pour PCB → pass `kicad_gate.py` (0 ERC / 0 DRC) → lights up the **PCB Blueprints**.
- **Stage 3C (Firmware & Delivery)**: MCU firmware + host/SIL tests → pass `firmware_gate.py` & `package_gate.py` → export fabrication ZIP.

> **Pro tip (avoid long-context stalls)**: Hardware spans mechanics, EDA, and firmware. If a chat thread gets long, **start a fresh session** between major stages instead of forcing one endless thread. Paste this handoff prompt:
> ```text
> Please read AGENTS.md and the existing files in projects/<your-project>/ (prd.md, genome, and guide/cockpit-manifest.json). [Mechanical 3D + dfm_gate] are complete—please continue with [KiCad schematic + 2-layer PCB passing kicad_gate.py] and recompile the cockpit.
> ```

---

### Path C｜For Developers: Run Individual Hard Gates & Compilers

- **Lightweight start**: **Python 3.9+** runs repo validation, STL watertight checks, and Living Cockpit compilation with zero heavy dependencies (`manifold3d` optional for advanced CSG booleans).
- **Recommended Real Engines** (for full automated verification):
  - [KiCad 9.0+](https://www.kicad.org/download/) — native schematic ERC, C++ `ZONE_FILLER` copper pour, PCB DRC, Gerber/SVG export.
  - `arduino-cli` or PlatformIO — real MCU firmware compilation.

```bash
# 0. One-command environment & Workshop Profile diagnostics (starter / maker-pro / fablab-full)
python3 scripts/doctor.py --profile maker-pro

# 1. Validate catalog cards, 3D models, markdown docs, and links
python3 scripts/validate_repo.py

# 2. Check STL watertight manifoldness and real-mesh COTS clearance/port/insertion gates
python3 tools/fab_gates/stl_gate.py <path-to-stl-dir>
python3 tools/fab_gates/cots_clearance_gate.py <project>/guide/cockpit-manifest.json

# 3. Compile 2-layer PCB + automatic JLCPCB SMT BOM/CPL (supports --skip-kicad zero-dep mode)
python3 tools/fab_pcb/build_pcb.py <pcb-manifest.json> -o <output-dir>

# 4. Probe optional EasyEDA Pro CLI adapter (4-layer / LCSC / STEP export; falls back cleanly)
python3 tools/adapters/easyeda_cli/bridge.py --probe

# 5. Compile a multi-page offline WebGL 3D cockpit (v1.5, supports Stage 0 skeletons & -o)
python3 tools/fab_cockpit/build_cockpit.py <project>/guide/cockpit-manifest.json
```

---

## 5. Co-Create with Us

What AI hardware design lacks most is not better chat—it is **real caliper measurements, workshop tolerances, authentic classroom briefs, and hard-won fabrication lessons** from makers and educators.

You can contribute in **15 minutes with zero coding** via GitHub Issues (see [`CONTRIBUTING.en.md`](CONTRIBUTING.en.md)):

1. **Measure a COTS module card** (`catalog/seeed-cots/` or the matching `catalog/<domain>/` pack) so AI Agents stop guessing mounting holes.
2. **Submit a classroom project brief** (`evals/`) to benchmark AI Agents and bring 3D cockpits back to your students.
3. **Share your lab tolerances** (`catalog/tolerances.yaml`) for your 3D printers and laser cutters.
4. **Log a fabrication pitfall** (`knowledge/lessons/LSN-XXXX`) so every future AI Agent avoids it permanently.
5. **Test-build a showcase project** and report real-world fit and assembly feedback.

---

## 6. Repository Map

<details>
<summary>Expand full directory tree and documentation links</summary>

```text
.
├── AGENTS.md             # Unified AI Agent engineering contract & safety redlines
├── CONTRIBUTING.en.md    # Educator & community co-creation guide (zero-code & general-AI paths)
├── showcase/             # Offline/online interactive 3D cockpit gallery (15 showcase projects + Project 01 = 16 total)
├── catalog/              # 278 measured Seeed & domain-pack COTS YAML cards + 211 3D models + Capability Index v1.1 + scene profiles + lab tolerances
│   ├── seeed-cots/       #   Seeed XIAO / Grove baseline cards
│   ├── models/           #   211 normalized multi-material .glb models (181 port-calibrated, 865 verified ports)
│   └── <domain>/         #   power-battery · laser-enclosure · desktop-iot · micro-uav · motion-mechanism · acoustic-audio · optics-light · outdoor-weatherproof · cnc-milling-fixture · thermal-highpower
├── tools/                # Deterministic toolchain (fab_render / fab_gates / fab_cockpit v2.2 / fab_pcb w/ JLCPCB SMT BOM/CPL / fab_sch / fab_cad / fab_wiring / fab_models / adapters)
├── evals/                # Fab Academy shadow evaluation suite & automated grading harness
├── projects/             # End-to-end benchmark project (Project 01 Mechanical Mimosa)
├── knowledge/            # 41 empirical lessons (LSN-0001~0041), 5 reviews (REVIEW-0001~0005), 10 domain packs & Fab Academy 2024–2026 harvest
├── research/             # AI + EDA/CAD landscape evidence cards (RES-0001~0029)
├── skills/               # Fab Academy 2026 skill tree & competency cards
├── context/              # Chaihuo Makerspace lab profile & manufacturing baselines
├── docs/                 # Quick-start guide, 15-min teacher demo script & architecture (ARCH v0.3)
├── scripts/               # Repo validator, project scaffolder & shadow eval runner
└── templates/            # Standard templates for PRDs, COTS cards, lessons & build logs
```

- **Online Docs Site**: [https://mouseart2025.github.io/ai-digital-fabrication/](https://mouseart2025.github.io/ai-digital-fabrication/)
- **Getting Started**: [3-Minute Quick Start](docs/START-YOUR-PROJECT.en.md) ｜ [15-Min Teacher Demo Guide](docs/DEMO-GUIDE-for-teachers.en.md) ｜ [Co-Creation Guide](CONTRIBUTING.en.md)
- **Architecture & Contract**: [`AGENTS.md`](AGENTS.md) ｜ [System Architecture ARCH v0.3](docs/ARCH-v0.3-self-evolving-fab-agent.md)
- **Benchmark Project Logs**: [Log 00 Ideation](projects/01-fab-genome/log/log-00-ideation-and-precedents.md) ｜ [Log 03 Parametric CAD](projects/01-fab-genome/log/log-03-parametric-cad.md) ｜ [Log 06 Custom 2-Layer PCB](projects/01-fab-genome/log/log-06-pcb-design-and-bringup.md)

</details>

---

## 7. Scope & Safety Notice

- **Current Hardware Focus**: Measured COTS cards currently center on **Seeed Studio XIAO + Grove** modules, with fabrication pipelines tuned for desktop **FDM 3D printing, laser cutting, and 2-layer FR-4 PCBs**. Community PRs for ESP32, RP2040, Arduino, and Raspberry Pi modules are warmly welcome.
- **Physical Safety Redline**: Automated gates dramatically reduce bad geometry, PCB shorts, and dimension hallucinations, but **never replace human engineering sign-off**. Always inspect Gerbers before ordering, check fit on first-article prints, use current-limited bench power for first bring-up, and follow proper electrical safety for mains or LiPo batteries.

---

## 8. License

This repository uses a **dual-license model** so makers, schools, and developers can reuse code and educational hardware designs with clarity:

| Scope | License | Summary |
|---|---|---|
| **Code, tools, scripts, generators & firmware** (`tools/`, `scripts/`, `firmware/`) | **[MIT License](LICENSE)** | Permissive reuse for personal, educational, and commercial projects |
| **Docs, curriculum, lessons, COTS cards & hardware designs** (`docs/`, `knowledge/`, `catalog/`, `projects/`, `showcase/` CAD/PCB files) | **[CC BY-SA 4.0](LICENSE-CONTENT.md)** | Free to teach, adapt, and share with attribution and ShareAlike |

**Baseline References**: [Fab Academy 2026 Schedule](https://fabacademy.org/2026/schedule.html) ｜ [Fab Academy 2026 Weekly Assignments (ChaiHuo)](https://fabacademy.org/2026/labs/chaihuo/docs/assignments_requirements/)
