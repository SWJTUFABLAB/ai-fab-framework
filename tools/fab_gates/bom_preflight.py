#!/usr/bin/env python3
"""Stage 0 Lightweight BOM Combination Preflight Gate (PRD v0.5 · Gate B).

Pure Python stdlib (< 50 ms). Runs silently at Stage 0 once candidate modules are picked:
  - 3-state tolerance: PASS / WARN / UNKNOWN (missing fields on legacy YAMLs record UNKNOWN,
    never false-positive blocking; high-risk categories use built-in safety defaults).
  - Covers all 6 PRD v0.5 checks:
      1. PREFLIGHT-PIN-01   (Pin / Grove port budget vs MCU/Shield)
      2. PREFLIGHT-I2C-01   (Default I2C address collision detection)
      3. PREFLIGHT-PWR-01   (Voltage rail & peak current / inductive load isolation)
      4. PREFLIGHT-ENV-01   (Mode-aware ~5mm rounded minimum envelope check)
      5. PREFLIGHT-PHYS-01  (Active face / mechanical outputs / multi-body SKU summary)
      6. PREFLIGHT-TRUST-01 (Model evidence tier transparency: E3/E2 vs E1 vs OUT_OF_CATALOG)
  - Also exposes `suggest_hardware_mode()` implementing Gate A's locked routing rules.

Usage:
    python3 tools/fab_gates/bom_preflight.py --models xiao-esp32c6,grove-shield-xiao,grove-oled-0p96-ssd1315 --mode cots-modular
    python3 tools/fab_gates/bom_preflight.py --models xiao-esp32c6,grove-oled-0p96-ssd1315,grove-oled-0p66,grove-servo --target-mm 80,50,12
"""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INDEX = REPO_ROOT / "catalog" / "capability_index.json"

VALID_MODES = ("cots-modular", "hybrid-carrier", "custom-pcb")

# Built-in safety defaults for high-risk categories even if a legacy YAML lacks peak_current_ma
HIGH_RISK_DEFAULTS: dict[str, dict[str, Any]] = {
    "servo": {"peak_current_ma": 550.0, "voltage_v": 5.0, "inductive": True, "ext_pwr": True, "label": "舵机"},
    "pump": {"peak_current_ma": 650.0, "voltage_v": 5.0, "inductive": True, "ext_pwr": True, "label": "水泵"},
    "relay": {"peak_current_ma": 100.0, "voltage_v": 5.0, "inductive": True, "ext_pwr": False, "label": "继电器"},
    "ws281": {"peak_current_ma": 500.0, "voltage_v": 5.0, "inductive": False, "ext_pwr": True, "label": "可编程 RGB 灯带/灯环"},
    "rgb-led-ring": {"peak_current_ma": 600.0, "voltage_v": 5.0, "inductive": False, "ext_pwr": True, "label": "WS2813 灯环"},
    "rgb-led-stick": {"peak_current_ma": 350.0, "voltage_v": 5.0, "inductive": False, "ext_pwr": False, "label": "RGB 灯条"},
    "mmwave": {"peak_current_ma": 300.0, "voltage_v": 5.0, "inductive": False, "ext_pwr": False, "label": "毫米波雷达"},
    "mr60": {"peak_current_ma": 350.0, "voltage_v": 5.0, "inductive": False, "ext_pwr": False, "label": "60GHz 毫米波雷达"},
    "mr24": {"peak_current_ma": 150.0, "voltage_v": 5.0, "inductive": False, "ext_pwr": False, "label": "24GHz 毫米波雷达"},
}

PCB_SIGNAL_KEYWORDS = ("画板", "自制pcb", "定制pcb", "定制载板", "嘉立创", "jlcpcb", "fusion smt", "邮票孔", "打板", "custom-pcb", "hybrid-carrier")
SOLDERLESS_SIGNAL_KEYWORDS = ("课堂", "教室", "免焊", "免焊接", "零焊接", "积木", "新手", "比赛", "当天", "2小时", "cots-modular", "solderless")


def _round5(val: float) -> int:
    return int(math.ceil(max(5.0, val) / 5.0) * 5)


def _load_index_map(index_path: Path = DEFAULT_INDEX) -> dict[str, dict[str, Any]]:
    data = json.loads(index_path.read_text(encoding="utf-8"))
    mapping: dict[str, dict[str, Any]] = {}
    for m in data.get("modules", []):
        mapping[m["id"]] = m
        for alias in (m.get("aliases") or []):
            if alias and alias not in mapping:
                mapping[str(alias)] = m
        for sku_val in ([m.get("sku")] + list(m.get("alt_skus") or [])):
            sv = str(sku_val or "").strip()
            if sv and sv not in mapping:
                mapping[sv] = m
    return mapping


def _match_high_risk(cid: str) -> dict[str, Any] | None:
    low = cid.lower()
    for pat, cfg in HIGH_RISK_DEFAULTS.items():
        if pat in low:
            return cfg
    return None


def estimate_approx_envelope(
    resolved_mods: list[dict[str, Any]],
    mode: str,
) -> list[int]:
    """Estimate approximate minimum enclosure envelope [W, D, H] mm rounded to 5 mm increments."""
    if not resolved_mods:
        return [60, 40, 25] if mode == "cots-modular" else [45, 35, 15]

    bboxes: list[tuple[float, float, float]] = []
    for m in resolved_mods:
        bb = m.get("bbox_zup_mm")
        if isinstance(bb, list) and len(bb) == 3:
            bboxes.append((float(bb[0]), float(bb[1]), float(bb[2])))
        else:
            bboxes.append((25.0, 20.0, 10.0))
        # Include independent companion rigid bodies (e.g. scs0009-servo__jst-board) in envelope area
        for comp in (m.get("companion_parts") or []):
            cbb = comp.get("bbox_zup_mm") if isinstance(comp, dict) else None
            if isinstance(cbb, list) and len(cbb) == 3:
                bboxes.append((float(cbb[0]), float(cbb[1]), float(cbb[2])))

    total_area = sum(b[0] * b[1] for b in bboxes)
    max_x = max(b[0] for b in bboxes)
    max_y = max(b[1] for b in bboxes)
    max_z = max(b[2] for b in bboxes)

    if mode == "cots-modular":
        # Packing factor 1.35 + wall 6mm + Grove 18mm plug/bend clearance in Z
        eff_area = total_area * 1.35
        side_a = max(max_x + 10.0, math.sqrt(eff_area * 1.3))
        side_b = max(max_y + 10.0, eff_area / max(side_a, 1.0))
        w, d = max(side_a, side_b), min(side_a, side_b)
        has_grove = any(m["id"].startswith("grove-") or "grove" in m["id"] for m in resolved_mods)
        z_wire = 16.0 if has_grove else 10.0
        h = max(max_z + z_wire + 5.0, 28.0 if has_grove else 20.0)
    elif mode == "hybrid-carrier":
        # Shared 2-layer carrier cuts footprint & vertical wiring corridor by ~40-55%
        eff_area = total_area * 0.95
        side_a = max(max_x + 6.0, math.sqrt(eff_area * 1.25))
        side_b = max(max_y + 6.0, eff_area / max(side_a, 1.0))
        w, d = max(side_a, side_b), min(side_a, side_b)
        h = max(max_z + 6.0, 14.0)
    else:  # custom-pcb
        eff_area = total_area * 0.72
        side_a = max(max_x + 4.0, math.sqrt(eff_area * 1.25))
        side_b = max(max_y + 4.0, eff_area / max(side_a, 1.0))
        w, d = max(side_a, side_b), min(side_a, side_b)
        h = max(max_z + 4.5, 11.0)

    return [_round5(w), _round5(d), _round5(h)]


def run_bom_preflight(
    model_ids: list[str],
    mode: str = "cots-modular",
    target_envelope_mm: list[float] | None = None,
    power_source: str = "usb_5v",
    index_path: Path = DEFAULT_INDEX,
) -> dict[str, Any]:
    """Run all 6 Stage 0 combination preflight checks with PASS / WARN / UNKNOWN tolerance."""
    t0 = time.perf_counter()
    idx_map = _load_index_map(index_path)

    resolved: list[dict[str, Any]] = []
    missing_ids: list[str] = []
    for mid in model_ids:
        clean = str(mid).strip()
        if not clean:
            continue
        if clean in idx_map:
            resolved.append(idx_map[clean])
        else:
            missing_ids.append(clean)

    checks: list[dict[str, Any]] = []

    # 1. PREFLIGHT-PIN-01: Pin & interface budget
    pin_budget = {"digital": 11, "analog": 3, "pwm": 6, "i2c": 1, "uart": 1, "spi": 1}
    has_mcu = False
    has_pwm_expander = False
    for m in resolved:
        if m.get("pin_budget"):
            pin_budget = dict(m["pin_budget"])
            has_mcu = True
        if "pca9685" in m["id"]:
            has_pwm_expander = True
    if has_pwm_expander:
        pin_budget["pwm"] = pin_budget.get("pwm", 6) + 16

    usage = {"digital": 0, "analog": 0, "pwm": 0, "uart": 0, "spi": 0}
    i2c_devices = 0
    for m in resolved:
        if m.get("pin_budget") or m.get("category") in ("xiao", "shield"):
            continue
        pc = m.get("pin_cost")
        if isinstance(pc, dict):
            for k, v in pc.items():
                if k == "i2c":
                    i2c_devices += int(v)
                elif k in usage:
                    usage[k] += int(v)
        else:
            buses = m.get("bus") or []
            if "i2c" in buses:
                i2c_devices += 1
            elif "uart" in buses:
                usage["uart"] += 1
            elif "spi" in buses:
                usage["spi"] += 1
            elif "pwm" in buses:
                usage["pwm"] += 1
            elif "analog" in buses:
                usage["analog"] += 1
            else:
                usage["digital"] += 1

    pin_over: list[str] = []
    for k in ("uart", "analog", "pwm", "digital"):
        if usage[k] > pin_budget.get(k, 99):
            pin_over.append(f"{k.upper()} 需要 {usage[k]} 路 > 可用 {pin_budget[k]} 路")
    if pin_over:
        sug = "建议增加 grove-16ch-pwm-pca9685 / 切换多口主控（如 seeeduino-lotus）"
        checks.append({
            "code": "PREFLIGHT-PIN-01",
            "level": "warn",
            "msg": f"接口余量不足：{'；'.join(pin_over)}。{sug}。",
            "usage": usage,
            "budget": pin_budget,
        })
    else:
        checks.append({
            "code": "PREFLIGHT-PIN-01",
            "level": "pass",
            "msg": f"接口预算充足（I2C 挂载 {i2c_devices} 路，UART {usage['uart']}，PWM {usage['pwm']}，Analog {usage['analog']}）。",
        })

    # 2. PREFLIGHT-I2C-01: Default I2C address collision
    addr_map: dict[str, list[str]] = {}
    i2c_unknown: list[str] = []
    for m in resolved:
        addrs = [str(a).upper() for a in (m.get("i2c_addr") or [])]
        if addrs:
            for a in addrs:
                addr_map.setdefault(a, []).append(m["id"])
        elif "i2c" in (m.get("bus") or []) and m.get("category") not in ("xiao", "shield"):
            i2c_unknown.append(m["id"])

    collisions = {a: ids for a, ids in addr_map.items() if len(ids) > 1}
    if collisions:
        desc = "；".join(f"{a} 被 {', '.join(ids)} 共用" for a, ids in sorted(collisions.items()))
        checks.append({
            "code": "PREFLIGHT-I2C-01",
            "level": "warn",
            "msg": f"I2C 默认地址冲突：{desc}。请确认模块背面跳线改地址或增加 I2C 多路复用器（TCA9548A）。",
            "collisions": collisions,
        })
    elif i2c_unknown and not addr_map:
        checks.append({
            "code": "PREFLIGHT-I2C-01",
            "level": "unknown",
            "msg": f"I2C 地址字段缺失（{', '.join(i2c_unknown[:3])}），跳过阻断，Stage 2 核验数据手册即可。",
        })
    else:
        checks.append({
            "code": "PREFLIGHT-I2C-01",
            "level": "pass",
            "msg": f"已登记 I2C 地址无冲突（共 {len(addr_map)} 个独立地址）。",
        })

    # 3. PREFLIGHT-PWR-01: Voltage rail & peak current budget (3-state tolerance + high-risk defaults)
    total_ma = 0.0
    unknown_pwr: list[str] = []
    high_risk_hits: list[str] = []
    for m in resolved:
        cid = m["id"]
        hr = _match_high_risk(cid)
        ma = m.get("peak_current_ma")
        if ma is None and hr:
            ma = hr["peak_current_ma"]
        if ma is None:
            if m.get("category") not in ("shield",):
                unknown_pwr.append(cid)
        else:
            total_ma += float(ma)

        is_ext = bool(m.get("requires_external_power")) or (hr is not None and hr["ext_pwr"])
        is_ind = bool(m.get("inductive_load")) or (hr is not None and hr["inductive"])
        if is_ext or is_ind:
            high_risk_hits.append(f"{cid}({int(ma or 500)}mA)")

    rail_limit = 300.0 if power_source == "xiao_3v3" else 500.0 if power_source == "usb_5v" else 2000.0
    if high_risk_hits or total_ma > rail_limit:
        reasons: list[str] = []
        if total_ma > rail_limit:
            reasons.append(f"估算峰值电流 ~{int(round(total_ma))} mA 超过 {power_source} 建议上限 {int(rail_limit)} mA")
        if high_risk_hits:
            reasons.append(f"含感性/大电流负载 {', '.join(high_risk_hits)}，严禁仅靠 XIAO 3.3V 直供")
        checks.append({
            "code": "PREFLIGHT-PWR-01",
            "level": "warn",
            "msg": f"供电预警：{'；'.join(reasons)}。建议独立 5V/2A 或外置电池供电并加隔离驱动。",
            "est_peak_ma": round(total_ma, 1),
            "high_risk": high_risk_hits,
        })
    elif unknown_pwr and total_ma == 0.0:
        checks.append({
            "code": "PREFLIGHT-PWR-01",
            "level": "unknown",
            "msg": f"部分无源/存量模块缺失峰值电流字段（{', '.join(unknown_pwr[:4])}），按三态宽容放行不误报。",
        })
    else:
        note_unk = f"（另有 {len(unknown_pwr)} 个普通模块缺电流字段记 UNKNOWN）" if unknown_pwr else ""
        checks.append({
            "code": "PREFLIGHT-PWR-01",
            "level": "pass",
            "msg": f"估算峰值电流 ~{int(round(total_ma))} mA 在 {power_source} 安全范围内{note_unk}。",
            "est_peak_ma": round(total_ma, 1),
            "unknown_modules": unknown_pwr,
        })

    # 4. PREFLIGHT-ENV-01: Approximate minimum envelope (~5mm rounded)
    est_cur = estimate_approx_envelope(resolved, mode)
    est_hybrid = estimate_approx_envelope(resolved, "hybrid-carrier")
    env_conflict = False
    if target_envelope_mm and len(target_envelope_mm) == 3:
        t_sorted = sorted([float(x) for x in target_envelope_mm], reverse=True)
        # Compare W/D sorted and H directly (index 2)
        if float(target_envelope_mm[2]) < est_cur[2] - 2.0 or t_sorted[0] < est_cur[0] - 5.0:
            env_conflict = True

    if env_conflict and target_envelope_mm:
        extra_tip = (
            f"切换至「定制载板版 (hybrid-carrier)」可将近似包络压缩至 ~{est_hybrid[0]}×{est_hybrid[1]}×{est_hybrid[2]} mm。"
            if mode == "cots-modular"
            else "请适当放宽外壳尺寸或精简外部模块。"
        )
        checks.append({
            "code": "PREFLIGHT-ENV-01",
            "level": "warn",
            "msg": (
                f"体积下界冲突：目标尺寸 {int(target_envelope_mm[0])}×{int(target_envelope_mm[1])}×{int(target_envelope_mm[2])} mm "
                f"小于当前路线 ({mode}) 估算最小包络 ~{est_cur[0]}×{est_cur[1]}×{est_cur[2]} mm。{extra_tip}"
            ),
            "approx_envelope_mm": est_cur,
            "hybrid_envelope_mm": est_hybrid,
        })
    else:
        checks.append({
            "code": "PREFLIGHT-ENV-01",
            "level": "pass",
            "msg": f"当前路线 ({mode}) 近似最小包络约 ~{est_cur[0]}×{est_cur[1]}×{est_cur[2]} mm（按 5mm 取整，精确尺寸在 Stage 1 锁定）。",
            "approx_envelope_mm": est_cur,
            "hybrid_envelope_mm": est_hybrid,
        })

    # 5. PREFLIGHT-PHYS-01: Physical orientation, mechanical outputs & multi-body SKUs
    active_faces: list[str] = []
    mech_outs: list[str] = []
    multi_bodies: list[str] = []
    multi_body_details: list[dict[str, Any]] = []
    for m in resolved:
        af = m.get("active_face")
        if isinstance(af, dict) and af.get("axis"):
            active_faces.append(f"{m['id']}({af.get('kind','face')}:{af.get('axis')})")
        mo = m.get("mechanical_outputs")
        if isinstance(mo, list) and mo:
            mech_outs.append(f"{m['id']}({len(mo)}轴/口)")
        if m.get("multi_body"):
            comps = [c["id"] for c in (m.get("companion_parts") or []) if isinstance(c, dict) and c.get("id")]
            subs = [s["id"] for s in (m.get("sub_parts") or []) if isinstance(s, dict) and s.get("id")]
            max_lens = [
                int(round(float(h["max_length_mm"])))
                for h in (m.get("internal_harnesses") or [])
                if isinstance(h, dict) and isinstance(h.get("max_length_mm"), (int, float))
            ]
            len_note = f", 原装线长≤{min(max_lens)}mm" if max_lens else ""
            if comps:
                multi_bodies.append(f"{m['id']}(+ {', '.join(comps)}{len_note})")
            elif subs:
                multi_bodies.append(f"{m['id']}({len(subs)}子体: {'+'.join(subs)}{len_note})")
            else:
                multi_bodies.append(m["id"])
            multi_body_details.append({
                "id": m["id"],
                "companion_parts": comps,
                "sub_parts": subs,
                "max_harness_mm": min(max_lens) if max_lens else None,
            })

    phys_parts: list[str] = []
    if active_faces:
        phys_parts.append(f"外露交互面：{', '.join(active_faces[:4])}")
    if mech_outs:
        phys_parts.append(f"机械输出：{', '.join(mech_outs[:3])}")
    if multi_bodies:
        phys_parts.append(f"多刚体 SKU（1 SKU 对应多独立刚体，需成套装配或显式声明 omit_companions）：{'；'.join(multi_bodies)}")
    checks.append({
        "code": "PREFLIGHT-PHYS-01",
        "level": "warn" if multi_bodies else "pass",
        "msg": "；".join(phys_parts) if phys_parts else "无特殊外露窗口或独立多刚体约束。",
        "active_faces": active_faces,
        "mechanical_outputs": mech_outs,
        "multi_body_skus": multi_bodies,
        "multi_body_details": multi_body_details,
    })

    # 6. PREFLIGHT-TRUST-01: Evidence level transparency
    e2_plus = [m["id"] for m in resolved if m.get("evidence_rank", 0) >= 3]
    e1_only = [m["id"] for m in resolved if m.get("evidence_rank", 0) < 3]
    if missing_ids:
        checks.append({
            "code": "PREFLIGHT-TRUST-01",
            "level": "warn",
            "msg": (
                f"含 {len(missing_ids)} 个库外器件 ({', '.join(missing_ids)}) 标为 OUT_OF_CATALOG（严禁编造 SKU）；"
                f"库内已命中 E2/E3 精确 CAD {len(e2_plus)} 件、E1 代理模 {len(e1_only)} 件。"
            ),
            "e2_plus": e2_plus,
            "e1_only": e1_only,
            "out_of_catalog": missing_ids,
        })
    else:
        checks.append({
            "code": "PREFLIGHT-TRUST-01",
            "level": "pass",
            "msg": f"模型可信度：E2/E3 精确 CAD {len(e2_plus)} 件，E1 代理模 {len(e1_only)} 件（E1 件首件打样建议卡尺复核）。",
            "e2_plus": e2_plus,
            "e1_only": e1_only,
            "out_of_catalog": [],
        })

    levels = [c["level"] for c in checks]
    overall = "WARN" if "warn" in levels else ("UNKNOWN" if "unknown" in levels else "PASS")
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return {
        "schema": "fab-bom-preflight/v1",
        "status": overall,
        "mode": mode,
        "latency_ms": elapsed_ms,
        "approx_envelope_mm": est_cur,
        "hybrid_envelope_mm": est_hybrid,
        "has_mcu": has_mcu,
        "checks": checks,
    }


def suggest_hardware_mode(
    user_prompt: str,
    model_ids: list[str],
    target_envelope_mm: list[float] | None = None,
    index_path: Path = DEFAULT_INDEX,
) -> dict[str, Any]:
    """Gate A locked Stage 0 hardware path router: default cots-modular + signal-driven upgrade."""
    low = user_prompt.lower()
    if any(k in low for k in SOLDERLESS_SIGNAL_KEYWORDS):
        return {
            "recommended_mode": "cots-modular",
            "auto_locked": True,
            "ask_user": False,
            "reason": "检测到免焊/课堂/快速原型信号，自动锁定免焊积木版 (cots-modular)，无需多余反问。",
        }
    if any(k in low for k in PCB_SIGNAL_KEYWORDS):
        is_full = "全自研" in low or "custom-pcb" in low or "裸芯片" in low
        chosen = "custom-pcb" if is_full else "hybrid-carrier"
        return {
            "recommended_mode": chosen,
            "auto_locked": True,
            "ask_user": False,
            "reason": f"检测到明确 PCB/打板信号，直接锁定 {chosen}。",
        }

    pf = run_bom_preflight(model_ids, mode="cots-modular", target_envelope_mm=target_envelope_mm, index_path=index_path)
    env_warn = any(c["code"] == "PREFLIGHT-ENV-01" and c["level"] == "warn" for c in pf["checks"])
    if env_warn:
        return {
            "recommended_mode": "hybrid-carrier",
            "auto_locked": False,
            "ask_user": True,
            "reason": (
                f"目标尺寸小于免焊积木版估算下界 (~{'×'.join(map(str, pf['approx_envelope_mm']))} mm)，"
                f"建议升档定制载板版 (~{'×'.join(map(str, pf['hybrid_envelope_mm']))} mm)。"
            ),
            "preflight": pf,
        }
    if len(model_ids) > 5 or any(k in low for k in ("小批量", "精装", "成品", "超薄")):
        return {
            "recommended_mode": "hybrid-carrier",
            "auto_locked": False,
            "ask_user": True,
            "reason": f"外设较多 ({len(model_ids)} 个) 或要求精装/超薄，建议对比免焊积木版与定制载板版。",
            "preflight": pf,
        }
    return {
        "recommended_mode": "cots-modular",
        "auto_locked": True,
        "ask_user": False,
        "reason": "未指定工艺偏好且无体积冲突，默认按免焊积木版 (cots-modular) 推进，驾驶舱保留切换入口。",
        "preflight": pf,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 0 BOM combination preflight checker (PRD v0.5)")
    parser.add_argument("--models", required=True, help="Comma-separated model IDs")
    parser.add_argument("--mode", default="cots-modular", choices=VALID_MODES)
    parser.add_argument("--target-mm", default=None, help="Optional target envelope W,D,H in mm")
    parser.add_argument("--power", default="usb_5v", choices=["xiao_3v3", "usb_5v", "ext_5v_2a"])
    parser.add_argument("--index", default=str(DEFAULT_INDEX))
    args = parser.parse_args()

    mids = [x.strip() for x in args.models.split(",") if x.strip()]
    target = [float(x) for x in args.target_mm.split(",")] if args.target_mm else None
    res = run_bom_preflight(mids, mode=args.mode, target_envelope_mm=target, power_source=args.power, index_path=Path(args.index))
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
