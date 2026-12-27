#!/usr/bin/env python3
"""Build two-tier AI-Ready hardware capability index (PRD v0.5 · Gate B).

Reads:
  - catalog/seeed-cots/*.yaml
  - catalog/models/manifest.json + *.meta.json
  - catalog/capability_overrides.yaml (top-30 curated flagship overrides)

Writes:
  - catalog/capability_index.json   (full structured index for query_catalog.py & bom_preflight.py)
  - catalog/capability_summary.md   (< 4 KB compact domain overview for Stage 0 first-turn context)

Design guarantees:
  - Pure Python stdlib + PyYAML, 100% offline.
  - Tolerates malformed/in-progress YAMLs with a stderr warning instead of crashing.
  - Enforces capability_summary.md < 4096 bytes.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
COTS_DIR = REPO_ROOT / "catalog" / "seeed-cots"
MODELS_DIR = REPO_ROOT / "catalog" / "models"
MANIFEST_PATH = MODELS_DIR / "manifest.json"
OVERRIDES_PATH = REPO_ROOT / "catalog" / "capability_overrides.yaml"
OUT_INDEX = REPO_ROOT / "catalog" / "capability_index.json"
OUT_SUMMARY = REPO_ROOT / "catalog" / "capability_summary.md"

EVIDENCE_RANK = {
    "E3_physical_verified": 4,
    "E3": 4,
    "E2_cad_verified": 3,
    "E2_measured": 3,
    "E2": 3,
    "E1_photo_proxy": 2,
    "E1_wiki_only": 1,
    "E1": 1,
    "E0_pending_official_step": 0,
    "E0": 0,
}

DOMAIN_LABELS: dict[str, str] = {
    "mcu_wireless": "无线主控 (XIAO/ESP32/nRF)",
    "mcu_ai_vision_audio": "AI 视觉/语音主控",
    "mcu_wearable": "超低功耗/穿戴主控",
    "mcu_arduino": "Arduino/通用主控",
    "shield_expansion": "免焊扩展板/Shield",
    "mmwave_radar": "毫米波雷达 (跌倒/呼吸/存在)",
    "display_oled": "OLED/LCD 屏幕",
    "display_epaper": "墨水屏 (ePaper)",
    "display_touch": "触控彩屏/圆屏",
    "env_sensor": "环境/温湿度/气体/土壤传感",
    "distance_sensor": "测距/雷达/超声波/PIR 感应",
    "motion_sensor": "姿态/IMU/霍尔/磁传感",
    "light_audio_sensor": "光学/声音/颜色传感",
    "input_ui": "按键/旋钮/摇杆/触摸输入",
    "motion_actuator": "舵机/电机/振动执行器",
    "motion_driver": "电机/舵机/PWM 驱动板",
    "fluid_actuator": "水泵/雾化/流体执行",
    "power_switch": "继电器/开关/供电模块",
    "lighting_led": "LED/灯环/灯带/灯条",
    "ai_vision": "端侧 AI 视觉模组",
    "audio_voice": "语音阵列/扬声器/蜂鸣器",
    "comm_wireless": "LoRa/CAN/RS485/以太网/GNSS",
    "integrated_terminal": "一体化终端/整机",
    "edu_kit": "教学综合套件",
    "other": "其他通用模块",
}

DOMAIN_RULES: list[tuple[str, tuple[str, ...], list[str]]] = [
    ("mmwave_radar", ("mmwave", "mr60", "mr24", "radar", "fall", "breathing"), ["mmwave", "radar", "presence"]),
    ("display_epaper", ("epaper", "eink", "e-ink", "e-paper", "opendisplay"), ["epaper", "eink", "display"]),
    ("display_touch", ("round-display", "touch", "tft", "lcd-rgb", "screen"), ["display", "screen"]),
    ("display_oled", ("oled", "ssd1306", "ssd1315", "sh1107", "lcd", "4-digit", "7-segment", "matrix"), ["display", "oled"]),
    ("ai_vision", ("vision-ai", "camera", "ov5640", "ov2640"), ["ai_vision", "camera"]),
    ("audio_voice", ("respeaker", "speaker", "buzzer", "sound-event", "mp3", "audio", "mic"), ["audio", "voice"]),
    ("edu_kit", ("beginner-kit", "starter-kit"), ["edu_kit", "solderless"]),
    ("integrated_terminal", ("wio-terminal", "sensecap-indicator", "watcher"), ["terminal", "display"]),
    ("mcu_wireless", ("xiao-esp32", "xiao-nrf", "xiao-mg24", "xiao-rp2040", "xiao-rp2350", "xiao-samd", "xiao-ra4m1", "xiao-stm32", "xiao-ch32"), ["mcu", "xiao"]),
    ("mcu_arduino", ("seeeduino", "arduino", "lotus"), ["mcu", "arduino"]),
    ("shield_expansion", ("shield", "expansion-board", "breakout-board", "logger-hat", "debug-mate", "i2c-hub"), ["expansion", "shield"]),
    ("fluid_actuator", ("pump", "water-atomization", "atomizer", "solenoid"), ["fluid", "water"]),
    ("motion_driver", ("pca9685", "motor-driver", "servo-driver", "servo-adapter", "stepper-driver", "tb6612", "l298"), ["motor_driver", "servo_driver"]),
    ("motion_actuator", ("servo", "motor", "vibration", "fan", "actuator"), ["actuator", "motion"]),
    ("power_switch", ("relay", "mosfet", "battery", "charger", "power", "solar", "lipo", "buck", "boost"), ["power", "switch"]),
    ("lighting_led", ("led", "ws281", "neopixel", "rgb", "cob"), ["led", "lighting"]),
    ("comm_wireless", ("lora", "sx1262", "wio-e5", "can-bus", "rs485", "ethernet", "w5500", "gnss", "gps", "l76k", "nfc", "rfid", "halow", "zigbee"), ["communication", "wireless"]),
    ("env_sensor", ("dht", "sht", "bme", "bmp", "scd4", "sgp", "voc", "co2", "gas", "air-quality", "soil", "moisture", "water-sensor", "temp", "humidity", "baro", "pressure", "uv", "ph", "tds"), ["environment", "sensor"]),
    ("distance_sensor", ("ultrasonic", "vl53", "tof", "pir", "infrared", "ir-", "lidar", "range", "distance"), ["distance", "proximity"]),
    ("motion_sensor", ("imu", "lis3", "lsm6", "mpu", "accel", "gyro", "compass", "mag", "hall", "tilt", "as5600"), ["imu", "motion_sensor"]),
    ("light_audio_sensor", ("light-sensor", "luminance", "color", "sound-sensor", "loudness", "gesture", "apds", "tsl", "bh1750"), ["optical", "sensor"]),
    ("input_ui", ("button", "switch", "rotary", "encoder", "potentiometer", "joystick", "thumb", "touch", "slide"), ["input", "ui"]),
]

I2C_HEX_RE = re.compile(r"0x[0-9A-Fa-f]{2}")
CURRENT_MA_RE = re.compile(r"(\d+(?:\.\d+)?)\s*mA", re.IGNORECASE)
VOLT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*V", re.IGNORECASE)


def _infer_domain_and_caps(slug: str, name: str, category: str) -> tuple[str, list[str]]:
    hay = f"{slug} {name} {category}".lower()
    for domain, needles, caps in DOMAIN_RULES:
        if any(n in hay for n in needles):
            return domain, list(caps)
    if category == "xiao":
        return "mcu_wireless", ["mcu", "xiao"]
    if category == "shield":
        return "shield_expansion", ["expansion", "shield"]
    if category == "display":
        return "display_oled", ["display"]
    if category == "actuator":
        return "motion_actuator", ["actuator"]
    return "other", [category or "module"]


def _infer_bus(text: str, ports: list[str]) -> list[str]:
    hay = f"{text} {' '.join(ports)}".lower()
    buses: list[str] = []
    for b, keys in (
        ("i2c", ("i2c", "sda", "scl", "0x")),
        ("spi", ("spi", "mosi", "miso")),
        ("uart", ("uart", "serial", "tx/rx", "rs485")),
        ("pwm", ("pwm", "servo")),
        ("analog", ("analog", "adc", "a0", "a2")),
        ("digital", ("digital", "gpio", "dio")),
        ("i2s", ("i2s", "pdm")),
        ("can", ("can-bus", "can bus", "can_")),
    ):
        if any(k in hay for k in keys):
            buses.append(b)
    return buses or ["digital"]


def _infer_mode_fit(slug: str, category: str, domain: str) -> list[str]:
    if domain in ("edu_kit", "integrated_terminal"):
        return ["cots-modular"]
    if category in ("shield",):
        return ["cots-modular"]
    if category in ("xiao",):
        return ["cots-modular", "hybrid-carrier"]
    if slug.startswith("grove-"):
        return ["cots-modular", "hybrid-carrier"]
    return ["cots-modular", "hybrid-carrier", "custom-pcb"]


def _extract_tokens(text: str) -> list[str]:
    raw = re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]{2,}", text.lower())
    seen: set[str] = set()
    out: list[str] = []
    for tok in raw:
        if len(tok) < 2 or tok in seen:
            continue
        seen.add(tok)
        out.append(tok)
    return out


def build_index(
    cots_dir: Path = COTS_DIR,
    models_dir: Path = MODELS_DIR,
    overrides_path: Path = OVERRIDES_PATH,
) -> tuple[dict[str, Any], str]:
    manifest_path = models_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {"models": []}
    model_by_id: dict[str, dict[str, Any]] = {}
    meta_by_id: dict[str, dict[str, Any]] = {}
    for m in manifest.get("models", []):
        mid = str(m.get("id") or "").strip()
        if not mid:
            continue
        model_by_id[mid] = m
        meta_rel = m.get("meta")
        if meta_rel:
            mp = models_dir / meta_rel
            if mp.exists():
                try:
                    meta_by_id[mid] = json.loads(mp.read_text(encoding="utf-8"))
                except Exception:
                    pass

    overrides_doc: dict[str, Any] = {}
    if overrides_path.exists():
        overrides_doc = yaml.safe_load(overrides_path.read_text(encoding="utf-8")) or {}
    overrides: dict[str, dict[str, Any]] = overrides_doc.get("overrides") or {}
    canonical_aliases: dict[str, str] = {
        str(k).strip(): str(v).strip()
        for k, v in (overrides_doc.get("canonical_aliases") or {}).items()
        if str(k).strip() and str(v).strip()
    }
    aliases_by_canonical: dict[str, list[str]] = defaultdict(list)
    for alias_slug, canon_id in canonical_aliases.items():
        if alias_slug != canon_id and alias_slug not in aliases_by_canonical[canon_id]:
            aliases_by_canonical[canon_id].append(alias_slug)

    profiles: dict[str, dict[str, Any]] = dict(overrides_doc.get("profiles") or {})
    warnings: list[str] = []
    profiles_dir = overrides_path.parent / "profiles"
    if profiles_dir.is_dir():
        for pp in sorted(profiles_dir.glob("*.yaml")):
            try:
                pdoc = yaml.safe_load(pp.read_text(encoding="utf-8"))
                if isinstance(pdoc, dict):
                    pid = str(pdoc.get("id") or pp.stem).strip()
                    profiles[pid] = pdoc
            except Exception as exc:
                warnings.append(f"Skipped malformed profile {pp.name}: {exc}")

    cots_by_id: dict[str, dict[str, Any]] = {}
    if cots_dir.exists():
        for yp in sorted(cots_dir.glob("*.yaml")):
            try:
                data = yaml.safe_load(yp.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    continue
                raw_cid = str(data.get("id") or yp.stem).strip()
                cid = canonical_aliases.get(raw_cid, raw_cid)
                if cid in cots_by_id:
                    existing = cots_by_id[cid]
                    for k, v in data.items():
                        if k == "id":
                            continue
                        if k not in existing or not existing[k]:
                            existing[k] = v
                else:
                    cots_by_id[cid] = data
            except Exception as exc:
                warnings.append(f"Skipped malformed YAML {yp.name}: {exc}")

    all_ids = sorted(set(cots_by_id.keys()) | set(model_by_id.keys()) | set(overrides.keys()))
    modules: list[dict[str, Any]] = []

    for cid in all_ids:
        # Skip sub-parts of multi-body SKUs (e.g. scs0009-servo__jst-board) as standalone catalog entries
        if "__" in cid:
            continue
        # Skip secondary slugs already merged into their canonical ID
        if cid in canonical_aliases and canonical_aliases[cid] != cid:
            continue
        cots = cots_by_id.get(cid, {})
        mdl = model_by_id.get(cid, {})
        meta = meta_by_id.get(cid, {})
        ovr = overrides.get(cid, {})

        name = str(ovr.get("name") or cots.get("name") or mdl.get("name") or meta.get("name") or cid).strip()
        sku = str(cots.get("sku") or mdl.get("sku") or meta.get("sku") or "").strip()
        alt_skus_raw: list[str] = []
        for s in (ovr.get("alt_skus") or []):
            sv = str(s).strip()
            if sv and sv != sku and sv not in alt_skus_raw:
                alt_skus_raw.append(sv)
        for s in (cots.get("alt_skus") or []):
            sv = str(s).strip()
            if sv and sv != sku and sv not in alt_skus_raw:
                alt_skus_raw.append(sv)
        aliases_list = sorted(
            set(aliases_by_canonical.get(cid, []))
            | {str(a).strip() for a in (ovr.get("aliases") or []) if str(a).strip()}
        )

        category = str(mdl.get("category") or meta.get("category") or ("grove" if cid.startswith("grove-") else "xiao" if cid.startswith("xiao-") else "module")).strip()
        evidence = str(cots.get("evidence_level") or meta.get("evidence_level") or ("E1_photo_proxy" if mdl else "E1_wiki_only")).strip()
        ev_rank = EVIDENCE_RANK.get(evidence, 1)

        domain_auto, caps_auto = _infer_domain_and_caps(cid, name, category)
        domain = str(ovr.get("domain") or domain_auto)
        capabilities = sorted(set(caps_auto) | set(ovr.get("capabilities") or []))

        elec = cots.get("electrical") if isinstance(cots.get("electrical"), dict) else {}
        iface_text = str(elec.get("interface") or "") + " " + str(cots.get("notes") or "")
        ports_raw = mdl.get("ports") or []
        ports_list = [str(p) for p in (ports_raw.keys() if isinstance(ports_raw, dict) else ports_raw)]

        bus = list(ovr.get("bus") or _infer_bus(iface_text, ports_list))
        i2c_addrs = list(ovr.get("i2c_addr") or sorted(set(I2C_HEX_RE.findall(iface_text))))

        peak_ma = ovr.get("peak_current_ma")
        if peak_ma is None and elec.get("peak_current_ma") is not None:
            try:
                peak_ma = float(elec["peak_current_ma"])
            except Exception:
                m_ma = CURRENT_MA_RE.search(str(elec["peak_current_ma"]))
                if m_ma:
                    peak_ma = float(m_ma.group(1))

        voltage_v = ovr.get("voltage_v")
        if voltage_v is None and elec.get("voltage_v") is not None:
            try:
                voltage_v = float(elec["voltage_v"])
            except Exception:
                m_v = VOLT_RE.search(str(elec["voltage_v"]))
                if m_v:
                    voltage_v = float(m_v.group(1))

        bbox = meta.get("bbox_zup_mm") or mdl.get("bbox_zup_mm")
        if not bbox and isinstance(cots.get("envelope_mm"), dict):
            env = cots["envelope_mm"]
            if all(k in env for k in ("length", "width")):
                bbox = [
                    round(float(env["length"]), 2),
                    round(float(env["width"]), 2),
                    round(float(env.get("max_height_with_components") or env.get("thickness_pcb") or 8.0), 2),
                ]

        mode_fit = list(ovr.get("mode_fit") or _infer_mode_fit(cid, category, domain))
        keywords = sorted(
            {str(k).lower() for k in (ovr.get("keywords") or [])}
            | {a.lower() for a in aliases_list}
            | set(_extract_tokens(f"{cid.replace('-', ' ')} {name} {' '.join(capabilities)}"))
        )

        glb_tris = mdl.get("glb_tris") if mdl.get("glb_tris") is not None else mdl.get("tris")
        glb_size_kb = mdl.get("glb_size_kb") if mdl.get("glb_size_kb") is not None else mdl.get("size_kb")
        assets_info: dict[str, Any] = {
            "has_3d_model": bool(mdl),
            "glb_relpath": f"catalog/models/{mdl['glb']}" if mdl.get("glb") else "",
            "meta_relpath": f"catalog/models/{mdl['meta']}" if mdl.get("meta") else "",
            "tris": int(glb_tris) if glb_tris is not None else 0,
            "size_kb": round(float(glb_size_kb), 2) if glb_size_kb is not None else 0.0,
            "port_count": len(ports_list),
            "high_poly_fallback": bool(glb_tris is not None and int(glb_tris) > 8000),
        }

        is_multi_body = bool(
            ovr.get("multi_body")
            or meta.get("assembly_type") in ("multi_body", "tethered_multi_part")
            or cots.get("assembly_type") == "tethered_multi_part"
            or meta.get("companion_parts")
            or meta.get("sub_parts")
        )
        companion_entries: list[dict[str, Any]] = []
        for comp_id in (meta.get("companion_parts") or []):
            comp_id_s = str(comp_id).strip()
            if not comp_id_s:
                continue
            c_mdl = model_by_id.get(comp_id_s, {})
            c_meta = meta_by_id.get(comp_id_s, {})
            c_bbox = c_meta.get("bbox_zup_mm") or c_mdl.get("bbox_zup_mm")
            companion_entries.append({
                "id": comp_id_s,
                "name": str(c_meta.get("name") or c_mdl.get("name") or comp_id_s).strip(),
                "bbox_zup_mm": c_bbox,
                "active_face": c_meta.get("active_face"),
            })
        harnesses_out: list[dict[str, Any]] = []
        for h in (meta.get("internal_harnesses") or []):
            if not isinstance(h, dict):
                continue
            max_len = h.get("max_length_mm", h.get("length_mm"))
            h_item: dict[str, Any] = {
                "cable_type": str(h.get("cable_type") or h.get("kind") or "single"),
                "max_length_mm": float(max_len) if isinstance(max_len, (int, float)) else None,
                "included_in_sku": bool(h.get("included_in_sku", True)),
            }
            if h.get("from") and h.get("to"):
                h_item["from"] = str(h["from"])
                h_item["to"] = str(h["to"])
            elif isinstance(h.get("ends"), list) and len(h["ends"]) == 2:
                h_item["ends"] = [str(x) for x in h["ends"]]
            harnesses_out.append(h_item)

        entry: dict[str, Any] = {
            "id": cid,
            "aliases": aliases_list,
            "name": name,
            "sku": sku,
            "alt_skus": alt_skus_raw,
            "category": category,
            "domain": domain,
            "capabilities": capabilities,
            "keywords": keywords,
            "evidence_level": evidence,
            "evidence_rank": ev_rank,
            "has_3d_model": bool(mdl),
            "port_count": len(ports_list),
            "ports": ports_list,
            "bbox_zup_mm": bbox,
            "assets": assets_info,
            "mode_fit": mode_fit,
            "bus": bus,
            "i2c_addr": i2c_addrs,
            "voltage_v": voltage_v,
            "peak_current_ma": peak_ma,
            "inductive_load": bool(ovr.get("inductive_load", False)),
            "requires_external_power": bool(ovr.get("requires_external_power", False)),
            "multi_body": is_multi_body,
            "active_face": meta.get("active_face") or cots.get("active_face"),
            "mechanical_outputs": meta.get("mechanical_outputs"),
            "pin_budget": ovr.get("pin_budget"),
            "grove_ports": ovr.get("grove_ports"),
            "pin_cost": ovr.get("pin_cost"),
            "reason": str(ovr.get("reason") or "").strip(),
            "curated": cid in overrides,
        }
        if companion_entries:
            entry["companion_parts"] = companion_entries
        if meta.get("sub_parts"):
            entry["sub_parts"] = [
                {"id": str(sp.get("id") or ""), "bbox_zup_mm": sp.get("bbox_zup_mm")}
                for sp in meta["sub_parts"]
                if isinstance(sp, dict)
            ]
        if harnesses_out:
            entry["internal_harnesses"] = harnesses_out
        modules.append(entry)

    # Sort deterministically: curated & highest evidence first, then id
    modules.sort(key=lambda x: (-int(x["curated"]), -x["evidence_rank"], -int(x["has_3d_model"]), x["id"]))

    index_payload = {
        "schema": "fab-capability-index/v1",
        "interface_version": "1.1",
        "stats": {
            "total_modules": len(modules),
            "with_3d_model": sum(1 for m in modules if m["has_3d_model"]),
            "e2_or_higher": sum(1 for m in modules if m["evidence_rank"] >= 3),
            "curated_flagships": sum(1 for m in modules if m["curated"]),
            "canonical_aliases_merged": len(canonical_aliases),
            "skipped_warnings": len(warnings),
        },
        "profiles": profiles,
        "modules": modules,
    }

    summary_md = _render_summary_md(modules, index_payload["stats"])
    if len(summary_md.encode("utf-8")) >= 4096:
        raise ValueError(
            f"capability_summary.md exceeded 4 KB hard limit: {len(summary_md.encode('utf-8'))} bytes"
        )
    for w in warnings:
        print(f"[WARN] {w}", file=sys.stderr)
    return index_payload, summary_md


def _render_summary_md(modules: list[dict[str, Any]], stats: dict[str, Any]) -> str:
    by_domain: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in modules:
        by_domain[m["domain"]].append(m)

    lines = [
        "# Seeed AI-Ready 硬件能力目录（Stage 0 极简速查）",
        "",
        f"> 总计 **{stats['total_modules']}** 款模块（3D 实模 {stats['with_3d_model']} 款，E2/E3 精确 CAD {stats['e2_or_higher']} 款）。",
        "> 用法：先扫本表锁定能力域，再运行 `python3 scripts/query_catalog.py --need \"<意图关键词>\" --mode cots-modular --top 8` 按需拉取精确 SKU 与 3D 尺寸；库外器件标 `OUT_OF_CATALOG`，严禁编造 SKU。",
        "",
        "| 能力域 | 数量 | 代表模块（优先 E2/E3） |",
        "|---|---:|---|",
    ]
    ordered_domains = sorted(by_domain.keys(), key=lambda d: (-len(by_domain[d]), d))
    for dom in ordered_domains:
        items = by_domain[dom]
        label = DOMAIN_LABELS.get(dom, dom)
        reps = [x["id"] for x in items[:3]]
        lines.append(f"| {label} | {len(items)} | `{'`, `'.join(reps)}` |")

    lines.extend([
        "",
        "**三档硬件路线**：`cots-modular`（免焊积木版，默认，0 焊接）｜`hybrid-carrier`（定制载板版，2 层载板+外置核心件，省 40–60% 体积）｜`custom-pcb`（全自研 PCB 版）。",
    ])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Build capability_index.json and <4KB capability_summary.md")
    parser.add_argument("--out-index", default=str(OUT_INDEX))
    parser.add_argument("--out-summary", default=str(OUT_SUMMARY))
    args = parser.parse_args()

    idx, summary = build_index()
    out_idx = Path(args.out_index)
    out_sum = Path(args.out_summary)
    out_idx.write_text(json.dumps(idx, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    out_sum.write_text(summary, encoding="utf-8")
    print(
        f"OK: {out_idx} ({idx['stats']['total_modules']} modules, "
        f"{round(out_idx.stat().st_size / 1024, 1)} KB) | "
        f"{out_sum} ({len(summary.encode('utf-8'))} bytes < 4096)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
