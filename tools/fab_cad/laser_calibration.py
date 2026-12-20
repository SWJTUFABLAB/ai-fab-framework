#!/usr/bin/env python3
"""Laser Kerf Calibration, Make Profile Builder, and Multi-CAM Process Card Helper.

Pure Python standard-library module implementing the Phase 4 calibration &
closed-loop empirical writeback workflow (RES-0022 + EXP-0106 +
knowledge/domains/laser-enclosure/material-process-schema.yaml).

Capabilities:
  1. compute_kerf_from_measurements():
     - ``strip10``: 10-bar cumulative kerf strip ``kerf = (nominal - L) / cuts``
       along X and optional Y axes (required for rectangular-spot blue diodes).
     - ``vernier_de40``: LightBurn vernier kerf gauge ``kerf_offset = D.E / 40``,
       ``full_kerf = D.E / 20`` along X and optional Y axes.
     - Recommends press-fit slot width, slide-fit slot width, and CAM kerf offset.
  2. build_make_profile_record() + format_make_profile_yaml():
     - Emits a schema-valid ``fab-laser-material-process/v1`` ``make_profiles``
       entry with unit normalization (``mm/min -> mm/s``, ``DPI -> lines/cm``),
       wavelength compatibility guard, Ruida Min Power ratio guard, and strict
       E2/E3 evidence gating (never fabricates E3 without physical measurements).
  3. render_cam_process_card_markdown():
     - Generates a concise operational process card for xTool Studio, LightBurn,
       and Ruida SmartCarve / RDWorks with double-kerf prevention and the 6-step
       incomplete-cut diagnostic checklist.
"""

from __future__ import annotations

import json
import math
from datetime import date
from typing import Any

LASER_SOURCE_TAXONOMY = (
    "co2_10600nm",
    "blue_diode_450nm",
    "ir_fiber_1064nm",
    "uv_355nm",
)

SAFETY_CLASSES = (
    "safe_standard_exhaust",
    "restricted_high_exhaust",
    "prohibited_toxic_or_fire",
)

PROHIBITED_MATERIAL_TOKENS = (
    "pvc",
    "vinyl",
    "polyvinyl",
    "abs",
    "polycarbonate",
    "lexan",
    "ptfe",
    "teflon",
    "fiberglass",
    "fr-4",
    "fr4",
)


def mm_min_to_mm_s(speed_mm_min: float) -> float:
    """Convert LightBurn / diode mm/min speed to canonical mm/s."""
    if speed_mm_min <= 0:
        raise ValueError(f"speed_mm_min must be > 0, got {speed_mm_min}")
    return round(float(speed_mm_min) / 60.0, 3)


def mm_s_to_mm_min(speed_mm_s: float) -> float:
    """Convert canonical mm/s speed to mm/min."""
    if speed_mm_s <= 0:
        raise ValueError(f"speed_mm_s must be > 0, got {speed_mm_s}")
    return round(float(speed_mm_s) * 60.0, 1)


def dpi_to_lpcm(dpi: float) -> float:
    """Convert DPI (lines/inch) to canonical lines/cm (254 DPI == 100 LPCM)."""
    if dpi <= 0:
        raise ValueError(f"dpi must be > 0, got {dpi}")
    return round(float(dpi) / 2.54, 2)


def lpcm_to_dpi(lpcm: float) -> float:
    """Convert canonical lines/cm to DPI (100 LPCM == 254 DPI)."""
    if lpcm <= 0:
        raise ValueError(f"lpcm must be > 0, got {lpcm}")
    return round(float(lpcm) * 2.54, 1)


def _validate_kerf_value(axis: str, value_mm: float) -> None:
    if not math.isfinite(value_mm) or value_mm <= 0.0:
        raise ValueError(
            f"Computed {axis}-axis kerf ({value_mm:.4f} mm) must be > 0; check caliper reading vs nominal length."
        )
    if value_mm > 0.60:
        raise ValueError(
            f"Computed {axis}-axis kerf ({value_mm:.4f} mm) exceeds plausible 0.60 mm ceiling; check units or cut count."
        )


def compute_kerf_from_measurements(
    *,
    method: str = "strip10",
    measured_x_mm: float | None = None,
    measured_y_mm: float | None = None,
    nominal_x_mm: float = 100.0,
    cuts_x: int = 10,
    nominal_y_mm: float = 50.0,
    cuts_y: int = 5,
    vernier_de_x: float | None = None,
    vernier_de_y: float | None = None,
    thickness_measured_mm: float | None = None,
    material_family: str = "plywood",
    slide_clearance_mm: float | None = None,
) -> dict[str, Any]:
    """Compute directional X/Y kerf and recommended slot widths from physical measurements.

    Supported methods:
      - ``"strip10"``: Cumulative N-bar kerf strip (``kerf = (nominal - measured) / cuts``).
        Uses ``measured_x_mm`` (required) and optional ``measured_y_mm``.
      - ``"vernier_de40"``: LightBurn vernier kerf gauge (``kerf_offset = D.E / 40``,
        ``full_kerf = D.E / 20``). Uses ``vernier_de_x`` (required) and optional ``vernier_de_y``.
    """
    method_norm = method.strip().lower()
    warnings: list[str] = []

    if method_norm == "strip10":
        if measured_x_mm is None:
            raise ValueError("strip10 method requires measured_x_mm")
        if cuts_x <= 0 or nominal_x_mm <= 0:
            raise ValueError("nominal_x_mm and cuts_x must be positive")
        kerf_x = (float(nominal_x_mm) - float(measured_x_mm)) / float(cuts_x)
        _validate_kerf_value("X", kerf_x)
        if measured_y_mm is not None:
            if cuts_y <= 0 or nominal_y_mm <= 0:
                raise ValueError("nominal_y_mm and cuts_y must be positive")
            kerf_y = (float(nominal_y_mm) - float(measured_y_mm)) / float(cuts_y)
            _validate_kerf_value("Y", kerf_y)
            axis_measured = "xy"
        else:
            kerf_y = kerf_x
            axis_measured = "x_only"
    elif method_norm == "vernier_de40":
        if vernier_de_x is None:
            raise ValueError("vernier_de40 method requires vernier_de_x (D.E reading)")
        kerf_x = float(vernier_de_x) / 20.0  # 2 * (D.E / 40)
        _validate_kerf_value("X", kerf_x)
        if vernier_de_y is not None:
            kerf_y = float(vernier_de_y) / 20.0
            _validate_kerf_value("Y", kerf_y)
            axis_measured = "xy"
        else:
            kerf_y = kerf_x
            axis_measured = "x_only"
    else:
        raise ValueError(f"Unsupported calibration method {method!r}; use 'strip10' or 'vernier_de40'")

    kerf_x_r = round(kerf_x, 4)
    kerf_y_r = round(kerf_y, 4)
    kerf_avg = round((kerf_x + kerf_y) / 2.0, 4)
    kerf_asymmetry = round(abs(kerf_x - kerf_y), 4)

    if kerf_asymmetry >= 0.03:
        warnings.append(
            f"Directional kerf asymmetry {kerf_asymmetry:.3f} mm (X={kerf_x_r:.3f}, Y={kerf_y_r:.3f}) "
            "indicates a rectangular laser spot or axis alignment drift; use directional X/Y kerf compensation."
        )

    fam = material_family.strip().lower()
    if slide_clearance_mm is None:
        slide_clearance_mm = 0.15 if fam == "acrylic" else 0.10

    slot_recommendations: dict[str, Any] = {}
    if thickness_measured_mm is not None:
        t = float(thickness_measured_mm)
        if t <= 0:
            raise ValueError(f"thickness_measured_mm must be > 0, got {t}")
        # Drawn slot width so that after +kerf on each wall (or 2*kerf across slot),
        # the physical opening matches target fit. Matches material-process-schema.yaml:
        # press_fit_slot_mm = t - 2 * kerf (e.g. 2.96 - 2*0.11 = 2.74 mm).
        press_fit_x = round(t - 2.0 * kerf_x, 3)
        press_fit_y = round(t - 2.0 * kerf_y, 3)
        press_fit_avg = round(t - 2.0 * kerf_avg, 3)
        slide_fit_avg = round(t - 2.0 * kerf_avg + float(slide_clearance_mm), 3)
        slot_recommendations = {
            "thickness_measured_mm": round(t, 3),
            "press_fit_slot_mm": press_fit_avg,
            "press_fit_slot_x_mm": press_fit_x,
            "press_fit_slot_y_mm": press_fit_y,
            "slide_fit_slot_mm": slide_fit_avg,
            "slide_clearance_mm": round(float(slide_clearance_mm), 3),
            "acrylic_interference_forbidden": fam == "acrylic",
        }
        if fam == "acrylic":
            warnings.append(
                "Acrylic is brittle (LASER-JOINT-03): use slide_fit_slot_mm with solvent/mechanical fastening instead of press-fit interference."
            )

    return {
        "method": method_norm,
        "axis_measured": axis_measured,
        "kerf_x_mm": kerf_x_r,
        "kerf_y_mm": kerf_y_r,
        "kerf_avg_mm": kerf_avg,
        "kerf_asymmetry_mm": kerf_asymmetry,
        "cam_kerf_offset_if_uncompensated_mm": round(kerf_avg / 2.0, 4),
        "cam_kerf_offset_if_svg_compensated_mm": 0.0,
        "slot_recommendations": slot_recommendations,
        "warnings": warnings,
    }


def build_make_profile_record(
    *,
    profile_id: str,
    machine_model: str,
    laser_source: str,
    cam_software: str,
    material_name: str,
    material_family: str,
    thickness_nominal_mm: float,
    thickness_measured_mm: float,
    kerf_x_mm: float,
    kerf_y_mm: float | None = None,
    power_max_pct: float,
    power_min_pct: float | None = None,
    speed_mm_s: float | None = None,
    speed_mm_min: float | None = None,
    passes: int = 1,
    air_assist: str = "on",
    focus_offset_mm: float = 0.0,
    line_density_lpcm: float | None = None,
    line_density_dpi: float | None = None,
    safety_class: str = "safe_standard_exhaust",
    color_opacity: str = "opaque",
    press_fit_slot_mm: float | None = None,
    caliper_samples_mm: list[float] | None = None,
    physically_measured: bool = False,
    location: str = "Chaihuo Makerspace, Shenzhen",
    measured_date: str | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Build a schema-valid ``fab-laser-material-process/v1`` ``make_profiles`` entry.

    Enforces:
      - Laser source taxonomy & blue-diode clear-acrylic prohibition (LASER-MAT-04).
      - Mandatory X and Y kerf for rectangular-spot ``blue_diode_450nm``.
      - Banned toxic material check (LASER-MAT-01).
      - Canonical unit conversion (``mm/min -> mm/s``, ``DPI -> lines/cm``).
      - Strict E3 evidence gating: ``E3_physical_verified`` is only emitted when
        ``physically_measured=True`` AND ``>= 3`` caliper thickness samples are given.
    """
    src = laser_source.strip().lower()
    if src not in LASER_SOURCE_TAXONOMY:
        raise ValueError(f"laser_source must be one of {LASER_SOURCE_TAXONOMY}, got {laser_source!r}")
    if safety_class not in SAFETY_CLASSES:
        raise ValueError(f"safety_class must be one of {SAFETY_CLASSES}, got {safety_class!r}")

    mat_lower = f"{material_name} {material_family}".lower()
    for token in PROHIBITED_MATERIAL_TOKENS:
        if token in mat_lower:
            raise ValueError(f"LASER-MAT-01 prohibited material token {token!r} in {material_name!r}")

    opacity_lower = color_opacity.strip().lower()
    if src == "blue_diode_450nm" and "acrylic" in mat_lower and opacity_lower in ("clear", "transparent", "translucent"):
        raise ValueError(
            "LASER-MAT-04 wavelength mismatch: 450nm blue diode passes through clear/transparent acrylic; use CO2 10600nm."
        )

    if src == "blue_diode_450nm" and kerf_y_mm is None:
        raise ValueError(
            "blue_diode_450nm requires both kerf_x_mm and kerf_y_mm due to rectangular laser spot asymmetry."
        )

    _validate_kerf_value("X", float(kerf_x_mm))
    effective_kerf_y = float(kerf_x_mm) if kerf_y_mm is None else float(kerf_y_mm)
    _validate_kerf_value("Y", effective_kerf_y)

    if speed_mm_s is None and speed_mm_min is None:
        raise ValueError("Provide either speed_mm_s or speed_mm_min")
    if speed_mm_s is not None and speed_mm_min is not None:
        raise ValueError("Provide only one of speed_mm_s or speed_mm_min, not both")
    canonical_speed_mm_s = round(float(speed_mm_s), 3) if speed_mm_s is not None else mm_min_to_mm_s(float(speed_mm_min))
    if canonical_speed_mm_s <= 0:
        raise ValueError("speed_mm_s must be > 0")

    if not (1.0 <= float(power_max_pct) <= 100.0):
        raise ValueError(f"power_max_pct must be in [1, 100], got {power_max_pct}")
    if passes < 1:
        raise ValueError(f"passes must be >= 1, got {passes}")

    warnings: list[str] = []
    if power_min_pct is not None:
        if not (1.0 <= float(power_min_pct) <= float(power_max_pct)):
            raise ValueError(f"power_min_pct ({power_min_pct}) must be in [1, power_max_pct ({power_max_pct})]")
        ratio = float(power_min_pct) / float(power_max_pct)
        if src == "co2_10600nm" and (ratio < 0.45 or ratio > 0.70):
            warnings.append(
                f"Ruida/CO2 power_min/power_max ratio is {ratio:.2f} (recommended 0.50–0.60 to prevent corner over-burn)."
            )
    elif src == "co2_10600nm":
        warnings.append(
            "CO2 profile omits power_min_pct; for Ruida/SmartCarve controllers set Min Power to 50%–60% of Max Power."
        )

    canonical_lpcm: float | None = None
    if line_density_lpcm is not None and line_density_dpi is not None:
        raise ValueError("Provide only one of line_density_lpcm or line_density_dpi")
    if line_density_lpcm is not None:
        canonical_lpcm = round(float(line_density_lpcm), 2)
    elif line_density_dpi is not None:
        canonical_lpcm = dpi_to_lpcm(float(line_density_dpi))

    if thickness_nominal_mm <= 0 or thickness_measured_mm <= 0:
        raise ValueError("thickness_nominal_mm and thickness_measured_mm must be > 0")
    drift_pct = round(((float(thickness_measured_mm) - float(thickness_nominal_mm)) / float(thickness_nominal_mm)) * 100.0, 2)
    if abs(drift_pct) > 10.0:
        warnings.append(
            f"LASER-KERF-03 thickness drift {drift_pct:+.2f}% exceeds ±10% threshold (nominal {thickness_nominal_mm} vs measured {thickness_measured_mm} mm)."
        )

    samples_clean = [round(float(v), 3) for v in caliper_samples_mm] if caliper_samples_mm else []
    if physically_measured and len(samples_clean) >= 3:
        evidence_level = "E3_physical_verified"
    else:
        evidence_level = "E2_cad_verified"
        if physically_measured and len(samples_clean) < 3:
            warnings.append(
                "physically_measured=True but fewer than 3 caliper_samples_mm provided; kept at E2_cad_verified until 3+ thickness readings are logged."
            )

    kerf_avg = round((float(kerf_x_mm) + effective_kerf_y) / 2.0, 4)
    if press_fit_slot_mm is None:
        press_fit_slot_mm = round(float(thickness_measured_mm) - 2.0 * kerf_avg, 3)

    cut_params: dict[str, Any] = {
        "power_max_pct": round(float(power_max_pct), 1),
        "speed_mm_s": canonical_speed_mm_s,
        "passes": int(passes),
        "air_assist": air_assist,
        "focus_offset_mm": round(float(focus_offset_mm), 2),
        "cam_kerf_offset_if_svg_compensated_mm": 0.0,
    }
    if power_min_pct is not None:
        cut_params["power_min_pct"] = round(float(power_min_pct), 1)
    if canonical_lpcm is not None:
        cut_params["engrave_line_density_lpcm"] = canonical_lpcm

    record: dict[str, Any] = {
        "id": profile_id.strip(),
        "schema": "fab-laser-material-process/v1",
        "evidence_level": evidence_level,
        "measured_date": measured_date or date.today().isoformat(),
        "location": location,
        "machine": {
            "model": machine_model,
            "laser_source": src,
            "cam_software": cam_software,
        },
        "material": {
            "name": material_name,
            "family": material_family,
            "color_opacity": opacity_lower,
            "safety_class": safety_class,
            "thickness_nominal_mm": round(float(thickness_nominal_mm), 3),
            "thickness_measured_mm": round(float(thickness_measured_mm), 3),
            "thickness_drift_pct": drift_pct,
            "caliper_samples_mm": samples_clean,
        },
        "cut_parameters": cut_params,
        "measured_kerf_mm": {
            "x": round(float(kerf_x_mm), 4),
            "y": round(effective_kerf_y, 4),
            "avg": kerf_avg,
        },
        "fit_recommendations_mm": {
            "press_fit_slot_mm": round(float(press_fit_slot_mm), 3),
            "slide_fit_slot_mm": round(
                float(thickness_measured_mm) - 2.0 * kerf_avg + (0.15 if "acrylic" in mat_lower else 0.10),
                3,
            ),
        },
        "warnings": warnings,
        "notes": notes,
    }
    return record


def _yaml_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    return json.dumps(text, ensure_ascii=False)


def format_make_profile_yaml(record: dict[str, Any]) -> str:
    """Serialize a Make Profile dict into a clean YAML list item for material-process-schema.yaml."""
    m = record["machine"]
    mat = record["material"]
    cut = record["cut_parameters"]
    kerf = record["measured_kerf_mm"]
    fit = record["fit_recommendations_mm"]

    lines = [
        f"  - id: {_yaml_scalar(record['id'])}",
        f"    evidence_level: {_yaml_scalar(record['evidence_level'])}",
        f"    measured_date: {_yaml_scalar(record['measured_date'])}",
        f"    location: {_yaml_scalar(record['location'])}",
        "    machine:",
        f"      model: {_yaml_scalar(m['model'])}",
        f"      laser_source: {_yaml_scalar(m['laser_source'])}",
        f"      cam_software: {_yaml_scalar(m['cam_software'])}",
        "    material:",
        f"      name: {_yaml_scalar(mat['name'])}",
        f"      family: {_yaml_scalar(mat['family'])}",
        f"      color_opacity: {_yaml_scalar(mat['color_opacity'])}",
        f"      safety_class: {_yaml_scalar(mat['safety_class'])}",
        f"      thickness_nominal_mm: {mat['thickness_nominal_mm']}",
        f"      thickness_measured_mm: {mat['thickness_measured_mm']}",
    ]
    if mat.get("caliper_samples_mm"):
        samples = ", ".join(str(v) for v in mat["caliper_samples_mm"])
        lines.append(f"      caliper_samples_mm: [{samples}]")
    lines.append("    cut_parameters:")
    lines.append(f"      power_max_pct: {cut['power_max_pct']}")
    if "power_min_pct" in cut:
        lines.append(f"      power_min_pct: {cut['power_min_pct']}")
    lines.append(f"      speed_mm_s: {cut['speed_mm_s']}")
    lines.append(f"      passes: {cut['passes']}")
    lines.append(f"      air_assist: {_yaml_scalar(cut['air_assist'])}")
    lines.append(f"      focus_offset_mm: {cut['focus_offset_mm']}")
    if "engrave_line_density_lpcm" in cut:
        lines.append(f"      engrave_line_density_lpcm: {cut['engrave_line_density_lpcm']}")
    lines.extend(
        [
            "    measured_kerf_mm:",
            f"      x: {kerf['x']}",
            f"      y: {kerf['y']}",
            f"    press_fit_slot_mm: {fit['press_fit_slot_mm']}",
            f"    slide_fit_slot_mm: {fit['slide_fit_slot_mm']}",
        ]
    )
    if record.get("notes"):
        lines.append(f"    notes: {_yaml_scalar(record['notes'])}")
    return "\n".join(lines) + "\n"


def render_cam_process_card_markdown(record: dict[str, Any]) -> str:
    """Render a multi-CAM operational process card (xTool Studio / LightBurn / Ruida SmartCarve)."""
    m = record["machine"]
    mat = record["material"]
    cut = record["cut_parameters"]
    kerf = record["measured_kerf_mm"]
    fit = record["fit_recommendations_mm"]

    speed_s = float(cut["speed_mm_s"])
    speed_min = mm_s_to_mm_min(speed_s)
    p_max = cut["power_max_pct"]
    p_min = cut.get("power_min_pct", round(float(p_max) * 0.55, 1))
    lpcm = cut.get("engrave_line_density_lpcm", 100.0)
    dpi = lpcm_to_dpi(float(lpcm))

    lines = [
        f"## 激光工艺卡 · {record['id']} ({record['evidence_level']})",
        "",
        f"- **设备与光源**：{m['model']} (`{m['laser_source']}`) · CAM `{m['cam_software']}`",
        f"- **材料与实测厚度**：{mat['name']}（标称 {mat['thickness_nominal_mm']} mm / 实测 {mat['thickness_measured_mm']} mm，偏差 {mat['thickness_drift_pct']:+.2f}%）",
        f"- **实测切缝（Kerf）**：X = `{kerf['x']} mm`，Y = `{kerf['y']} mm`（均值 `{kerf['avg']} mm`）",
        f"- **推荐卡槽绘制宽度**：紧配 `{fit['press_fit_slot_mm']} mm` / 滑配 `{fit['slide_fit_slot_mm']} mm`",
        "",
        "### 多 CAM 参数映射（同一工艺在不同软件中的换算）",
        "",
        "| CAM 软件 | 速度单位与设定 | 功率设定 | 雕刻线密 | Kerf 补偿（SVG 已补偿时） |",
        "| --- | --- | --- | --- | --- |",
        f"| **Ruida SmartCarve / RDWorks** | `{speed_s} mm/s` | Max `{p_max}%` / Min `{p_min}%` | `{lpcm} LPCM` | 关闭（`0.0 mm`） |",
        f"| **LightBurn** | `{speed_s} mm/s`（二极管模式 `{speed_min} mm/min`） | Max `{p_max}%` / Min `{p_min}%` | `{dpi} DPI` | Kerf Offset = `0.0 mm` |",
        f"| **xTool Studio / XCS** | `{speed_s} mm/s` | `{p_max}%` × `{cut['passes']}` pass | `{lpcm} lines/cm` | Kerf = `0.0 mm`（切勿双重补偿） |",
        "",
        "### 图层顺序与防呆检查",
        "",
        "1. `#00FF00` 绿色雕刻/编号层（第 1 步）→ `#0000FF` 蓝色内孔/槽口/活页缝（第 2 步）→ `#FF0000` 红色外轮廓（最后 1 步）。",
        "2. 凡带 `data-kerf-offset=\"0\"` 的活页缝或校准狭缝图层，在所有 CAM 软件中必须保持 `Kerf Offset = 0.0 mm`。",
        "3. 若出现未切透，按 `material-process-schema.yaml` 6 步树排查：波长匹配 → 卡尺厚度/含水率 → 焦距与板材翘曲 → 镜片清洁与气辅 → 单块样片降速 10–15% → 胶层空洞改双遍轻切（禁止单遍盲目加功率）。",
    ]
    if record.get("warnings"):
        lines.extend(["", "### 门禁提醒", ""])
        for w in record["warnings"]:
            lines.append(f"- ⚠️ {w}")
    return "\n".join(lines) + "\n"
