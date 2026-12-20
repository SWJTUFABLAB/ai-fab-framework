#!/usr/bin/env python3
"""Single-Source Pinmap Consistency Gate (`pinmap_gate.py`) for ai-digital-fabrication.

Zero-dependency pure-stdlib engineering gate verifying that a project's canonical
`schematic/pinmap.yaml` (or `.json`) stays 100% synchronized across four artifacts:
  1. Calibrated MCU 3D model `.meta.json` (`PINMAP-BOARD-01`)
  2. `schematic/wiring-manifest.json` nets (`PINMAP-WIRING-01`)
  3. Firmware source code (`main.cpp`, `.ino`, `.h`, `.py`) pin macros/constants (`PINMAP-FW-01`)
  4. `guide/**/cockpit-manifest.json` `pins` table (`PINMAP-COCKPIT-01`)
Plus MCU pin collision detection (`PINMAP-CONFLICT-01`).

Usage:
  python3 tools/fab_gates/pinmap_gate.py <pinmap.yaml> \
      [--wiring <wiring-manifest.json>] \
      [--firmware <main.cpp> ...] \
      [--cockpit <cockpit-manifest.json>] \
      [--board-meta <mcu.meta.json>] \
      [--json]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

POWER_KINDS = {"5v", "3v3", "vbus", "vcc", "gnd", "power", "vin", "bat"}
POWER_PIN_TOKENS = {"5V", "3V3", "VBUS", "VCC", "GND", "VIN", "BAT", "BAT+", "BAT-"}


# ---------------------------------------------------------------------------
# Minimal Pure-Stdlib YAML Subset Parser (supports dicts, lists, inline lists,
# quoted/unquoted scalars, booleans, numbers, and `#` comments).
# ---------------------------------------------------------------------------

def _strip_yaml_comment(line: str) -> str:
    in_single = False
    in_double = False
    for idx, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
                return line[:idx]
    return line


def _parse_yaml_scalar(raw: str) -> Any:
    s = raw.strip()
    if not s or s in ("null", "Null", "NULL", "~"):
        return None
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        if s.startswith('"'):
            try:
                return json.loads(s)
            except Exception:
                return s[1:-1]
        return s[1:-1]
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        parts: list[str] = []
        buf: list[str] = []
        in_q: str | None = None
        for ch in inner:
            if in_q:
                buf.append(ch)
                if ch == in_q:
                    in_q = None
            else:
                if ch in ('"', "'"):
                    in_q = ch
                    buf.append(ch)
                elif ch == ",":
                    parts.append("".join(buf))
                    buf = []
                else:
                    buf.append(ch)
        if buf:
            parts.append("".join(buf))
        return [_parse_yaml_scalar(p) for p in parts]
    low = s.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d+", s):
        return float(s)
    return s


def _split_yaml_kv(text: str) -> tuple[str, str] | None:
    in_single = False
    in_double = False
    for idx, ch in enumerate(text):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            if idx + 1 == len(text) or text[idx + 1].isspace():
                key = text[:idx].strip().strip('"').strip("'")
                val = text[idx + 1:].strip()
                return key, val
    return None


def parse_simple_yaml(text: str) -> Any:
    """Parse a clean YAML subset (or JSON) using only Python stdlib."""
    stripped = text.strip()
    if not stripped:
        return {}
    if stripped.startswith("{") or stripped.startswith("["):
        return json.loads(stripped)

    lines: list[tuple[int, str]] = []
    for raw_line in text.splitlines():
        cleaned = _strip_yaml_comment(raw_line).rstrip()
        if not cleaned.strip():
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        lines.append((indent, cleaned.lstrip(" ")))

    def _parse_block(idx: int, min_indent: int) -> tuple[Any, int]:
        if idx >= len(lines):
            return {}, idx
        indent0, content0 = lines[idx]
        if content0.startswith("- ") or content0 == "-":
            items: list[Any] = []
            while idx < len(lines):
                ind, txt = lines[idx]
                if ind < min_indent or ind != indent0:
                    break
                if not (txt.startswith("- ") or txt == "-"):
                    break
                rest = txt[2:].strip() if txt.startswith("- ") else ""
                idx += 1
                if not rest:
                    if idx < len(lines) and lines[idx][0] > ind:
                        val, idx = _parse_block(idx, lines[idx][0])
                        items.append(val)
                    else:
                        items.append(None)
                else:
                    kv = _split_yaml_kv(rest)
                    if kv is not None:
                        k, v_str = kv
                        item_dict: dict[str, Any] = {}
                        if v_str:
                            item_dict[k] = _parse_yaml_scalar(v_str)
                        elif idx < len(lines) and lines[idx][0] > ind + 2:
                            item_dict[k], idx = _parse_block(idx, lines[idx][0])
                        else:
                            item_dict[k] = None
                        # Consume continuation keys belonging to this list item dict
                        while idx < len(lines) and lines[idx][0] > ind:
                            c_ind, c_txt = lines[idx]
                            if c_txt.startswith("- "):
                                break
                            c_kv = _split_yaml_kv(c_txt)
                            if c_kv is None:
                                break
                            ck, cv_str = c_kv
                            idx += 1
                            if cv_str:
                                item_dict[ck] = _parse_yaml_scalar(cv_str)
                            elif idx < len(lines) and lines[idx][0] > c_ind:
                                item_dict[ck], idx = _parse_block(idx, lines[idx][0])
                            else:
                                item_dict[ck] = None
                        items.append(item_dict)
                    else:
                        items.append(_parse_yaml_scalar(rest))
            return items, idx

        mapping: dict[str, Any] = {}
        while idx < len(lines):
            ind, txt = lines[idx]
            if ind < min_indent or ind != indent0:
                break
            if txt.startswith("- "):
                break
            kv = _split_yaml_kv(txt)
            if kv is None:
                idx += 1
                continue
            k, v_str = kv
            idx += 1
            if v_str:
                mapping[k] = _parse_yaml_scalar(v_str)
            elif idx < len(lines) and lines[idx][0] > ind:
                mapping[k], idx = _parse_block(idx, lines[idx][0])
            else:
                mapping[k] = None
        return mapping, idx

    result, _ = _parse_block(0, lines[0][0])
    return result


def load_pinmap(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    data = parse_simple_yaml(text)
    if not isinstance(data, dict):
        raise ValueError(f"Pinmap root must be a mapping: {path}")
    return data


# ---------------------------------------------------------------------------
# Helpers for resolving board metadata, firmware symbols, and canonical pins
# ---------------------------------------------------------------------------

def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _resolve_board_meta_path(model_slug: str, explicit_meta: Path | None = None) -> Path | None:
    if explicit_meta is not None and explicit_meta.is_file():
        return explicit_meta
    if not model_slug:
        return None
    root = _repo_root()
    manifest_path = root / "catalog" / "models" / "manifest.json"
    if manifest_path.is_file():
        try:
            mf = json.loads(manifest_path.read_text(encoding="utf-8"))
            for entry in mf.get("models", []):
                if entry.get("id") == model_slug or entry.get("sku") == model_slug:
                    meta_rel = entry.get("meta")
                    if meta_rel:
                        cand = (manifest_path.parent / meta_rel).resolve()
                        if cand.is_file():
                            return cand
        except Exception:
            pass
    for sub in ("seeed", "generic", ""):
        cand = root / "catalog" / "models" / sub / model_slug / f"{model_slug}.meta.json"
        if cand.is_file():
            return cand
    return None


def _norm_token(tok: Any) -> str:
    return str(tok or "").strip().upper()


def _base_pin_token(pin_id: str) -> str:
    """Normalize e.g. 'gnd_led' -> 'GND', 'vbus' -> 'VBUS', 'd0' -> 'D0'."""
    p = pin_id.strip().upper()
    if "_" in p and not p.startswith("GPIO_") and not p.startswith("USB_"):
        head = p.split("_", 1)[0]
        if head in POWER_PIN_TOKENS or re.fullmatch(r"[DA]\d+", head):
            return head
    return p


def _extract_firmware_pins(fw_paths: list[Path]) -> dict[str, list[dict[str, Any]]]:
    """Extract `#define`, `const`/`constexpr`, and Python pin assignments from firmware files."""
    found: dict[str, list[dict[str, Any]]] = {}
    re_define = re.compile(r"^\s*#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)\s+([^\s/;]+)")
    re_cpp_const = re.compile(
        r"^\s*(?:static\s+)?(?:constexpr|const)\s+[A-Za-z0-9_:<>\s\*]+?\b([A-Za-z_][A-Za-z0-9_]*)\s*=\s*([^;]+?)\s*;"
    )
    re_py_assign = re.compile(r"^\s*([A-Z][A-Z0-9_]*)\s*=\s*([^\s#]+)")

    for fp in fw_paths:
        if not fp.is_file():
            continue
        is_py = fp.suffix.lower() == ".py"
        for lineno, line in enumerate(fp.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
            m = re_py_assign.match(line) if is_py else (re_define.match(line) or re_cpp_const.match(line))
            if not m:
                continue
            sym = m.group(1).strip()
            val = m.group(2).strip().strip("()")
            # Strip trailing inline comment in C++
            if "//" in val:
                val = val.split("//", 1)[0].strip()
            if "/*" in val:
                val = val.split("/*", 1)[0].strip()
            # Normalize `board.D0` -> `D0`
            if "." in val and is_py:
                val = val.split(".")[-1]
            found.setdefault(sym, []).append({"value": val, "file": str(fp), "line": lineno})
    return found


def _expected_fw_values(sig: dict[str, Any]) -> set[str]:
    vals: set[str] = set()
    explicit = sig.get("firmware_values")
    if isinstance(explicit, list) and explicit:
        for v in explicit:
            vals.add(_norm_token(v))
        return vals
    mcu_pin = _norm_token(sig.get("mcu_pin"))
    gpio = _norm_token(sig.get("gpio"))
    if mcu_pin:
        vals.add(mcu_pin)
    if gpio:
        vals.add(gpio)
        m = re.fullmatch(r"GPIO(\d+)", gpio)
        if m:
            vals.add(m.group(1))
    return vals


# ---------------------------------------------------------------------------
# Main Gate Evaluator
# ---------------------------------------------------------------------------

def evaluate_pinmap(
    pinmap_path: Path,
    *,
    wiring_path: Path | None = None,
    firmware_paths: list[Path] | None = None,
    cockpit_path: Path | None = None,
    board_meta_path: Path | None = None,
) -> dict[str, Any]:
    """Run all 5 cross-artifact consistency gates and return structured PASS/FAIL report."""
    pinmap = load_pinmap(pinmap_path)
    mcu = pinmap.get("mcu") or {}
    mcu_id = str(mcu.get("id") or "mcu").strip()
    mcu_model = str(mcu.get("model") or "").strip()
    signals = pinmap.get("signals") or []
    if not isinstance(signals, list) or not signals:
        return {
            "status": "FAIL",
            "pinmap": str(pinmap_path),
            "checks": [
                {
                    "id": "PINMAP-SCHEMA-01",
                    "status": "FAIL",
                    "message": "pinmap.yaml must define a non-empty `signals` list.",
                }
            ],
            "summary": {"total": 1, "pass": 0, "warn": 0, "fail": 1},
        }

    checks: list[dict[str, Any]] = []

    # 1. PINMAP-CONFLICT-01: Duplicate non-power MCU pin or GPIO detection
    seen_pins: dict[str, str] = {}
    seen_gpios: dict[str, str] = {}
    conflict_errs: list[str] = []
    for sig in signals:
        sname = str(sig.get("name") or "UNNAMED")
        kind = str(sig.get("kind") or "gpio").lower()
        mpin = _norm_token(sig.get("mcu_pin"))
        gpio = _norm_token(sig.get("gpio"))
        shared = bool(sig.get("shared_bus", False))
        is_power = (kind in POWER_KINDS) or (mpin in POWER_PIN_TOKENS)
        if not mpin:
            conflict_errs.append(f"Signal `{sname}` is missing `mcu_pin`.")
            continue
        if not is_power and not shared:
            if mpin in seen_pins:
                conflict_errs.append(f"MCU pin `{mpin}` claimed by both `{seen_pins[mpin]}` and `{sname}`.")
            else:
                seen_pins[mpin] = sname
            if gpio:
                if gpio in seen_gpios:
                    conflict_errs.append(f"GPIO `{gpio}` claimed by both `{seen_gpios[gpio]}` and `{sname}`.")
                else:
                    seen_gpios[gpio] = sname
    checks.append({
        "id": "PINMAP-CONFLICT-01",
        "status": "PASS" if not conflict_errs else "FAIL",
        "message": (
            f"All {len(signals)} signal(s) have conflict-free MCU pin assignments."
            if not conflict_errs else "; ".join(conflict_errs)
        ),
        "details": conflict_errs,
    })

    # 2. PINMAP-BOARD-01: Calibrated `.meta.json` port verification
    resolved_meta = _resolve_board_meta_path(mcu_model, board_meta_path)
    if resolved_meta is None:
        checks.append({
            "id": "PINMAP-BOARD-01",
            "status": "WARN",
            "message": f"No calibrated `.meta.json` found for mcu.model=`{mcu_model}` (skipped).",
            "details": [],
        })
    else:
        meta_data = json.loads(resolved_meta.read_text(encoding="utf-8"))
        raw_ports = meta_data.get("ports") or []
        port_tokens: set[str] = set()
        if isinstance(raw_ports, list):
            for p in raw_ports:
                if isinstance(p, dict) and p.get("id"):
                    port_tokens.add(_norm_token(p["id"]))
                    for a in p.get("aliases") or []:
                        port_tokens.add(_norm_token(a))
        elif isinstance(raw_ports, dict):
            for k, p in raw_ports.items():
                port_tokens.add(_norm_token(k))
                if isinstance(p, dict):
                    for a in p.get("aliases") or []:
                        port_tokens.add(_norm_token(a))
        board_errs: list[str] = []
        for sig in signals:
            sname = str(sig.get("name") or "UNNAMED")
            mpin = _norm_token(sig.get("mcu_pin"))
            gpio = _norm_token(sig.get("gpio"))
            if mpin and mpin not in port_tokens and (not gpio or gpio not in port_tokens):
                board_errs.append(
                    f"Signal `{sname}` pin `{mpin}` (gpio `{gpio or '-'}`) not found in `{resolved_meta.name}` calibrated ports."
                )
        checks.append({
            "id": "PINMAP-BOARD-01",
            "status": "PASS" if not board_errs else "FAIL",
            "message": (
                f"All {len(signals)} signal(s) matched calibrated ports in `{resolved_meta.name}`."
                if not board_errs else "; ".join(board_errs)
            ),
            "details": board_errs,
        })

    # 3. PINMAP-WIRING-01: `wiring-manifest.json` net consistency
    if wiring_path is not None:
        if not wiring_path.is_file():
            checks.append({
                "id": "PINMAP-WIRING-01",
                "status": "FAIL",
                "message": f"Wiring manifest not found: {wiring_path}",
                "details": [str(wiring_path)],
            })
        else:
            wm = json.loads(wiring_path.read_text(encoding="utf-8"))
            wm_nets = wm.get("nets") or []
            # Build normalized undirected pairs `(m1.p1, m2.p2)` and base-pin pairs
            exact_pairs: set[tuple[str, str]] = set()
            base_pairs: set[tuple[str, str]] = set()
            mcu_connected_nets: list[tuple[str, str]] = []
            for net in wm_nets:
                f_ep = str(net.get("from") or "").strip().lower()
                t_ep = str(net.get("to") or "").strip().lower()
                if "." not in f_ep or "." not in t_ep:
                    continue
                exact_pairs.add((f_ep, t_ep))
                exact_pairs.add((t_ep, f_ep))
                fm, fp = f_ep.split(".", 1)
                tm, tp = t_ep.split(".", 1)
                bf = f"{fm}.{_base_pin_token(fp).lower()}"
                bt = f"{tm}.{_base_pin_token(tp).lower()}"
                base_pairs.add((bf, bt))
                base_pairs.add((bt, bf))
                if fm == mcu_id.lower() or tm == mcu_id.lower():
                    mcu_connected_nets.append((f_ep, t_ep))

            wiring_errs: list[str] = []
            declared_pairs: set[tuple[str, str]] = set()
            for sig in signals:
                sname = str(sig.get("name") or "UNNAMED")
                nf = str(sig.get("net_from") or "").strip().lower()
                nt = str(sig.get("net_to") or "").strip().lower()
                if not nf or not nt:
                    continue
                declared_pairs.add((nf, nt))
                declared_pairs.add((nt, nf))
                if (nf, nt) in exact_pairs:
                    continue
                # Fallback: match base pin token (e.g. xiao.gnd matches xiao.gnd_led)
                fm, fp = nf.split(".", 1) if "." in nf else ("", nf)
                tm, tp = nt.split(".", 1) if "." in nt else ("", nt)
                bf = f"{fm}.{_base_pin_token(fp).lower()}"
                bt = f"{tm}.{_base_pin_token(tp).lower()}"
                if (bf, bt) not in base_pairs:
                    wiring_errs.append(
                        f"Signal `{sname}` net `{nf} -> {nt}` missing from `{wiring_path.name}`."
                    )

            # Check for undocumented nets in wiring-manifest.json
            for f_ep, t_ep in mcu_connected_nets:
                if (f_ep, t_ep) in declared_pairs:
                    continue
                fm, fp = f_ep.split(".", 1)
                tm, tp = t_ep.split(".", 1)
                bf = f"{fm}.{_base_pin_token(fp).lower()}"
                bt = f"{tm}.{_base_pin_token(tp).lower()}"
                matched_base = any(
                    (f"{a.split('.', 1)[0]}.{_base_pin_token(a.split('.', 1)[1]).lower()}" == bf
                     and f"{b.split('.', 1)[0]}.{_base_pin_token(b.split('.', 1)[1]).lower()}" == bt)
                    for a, b in declared_pairs if "." in a and "." in b
                )
                if not matched_base:
                    wiring_errs.append(
                        f"Undocumented wiring net `{f_ep} -> {t_ep}` in `{wiring_path.name}` not listed in `pinmap.yaml`."
                    )

            checks.append({
                "id": "PINMAP-WIRING-01",
                "status": "PASS" if not wiring_errs else "FAIL",
                "message": (
                    f"All {len(mcu_connected_nets)} MCU wiring net(s) match `{wiring_path.name}` 1-to-1."
                    if not wiring_errs else "; ".join(wiring_errs)
                ),
                "details": wiring_errs,
            })

    # 4. PINMAP-FW-01: Firmware source pin definitions check
    fw_list = [p for p in (firmware_paths or [])]
    if fw_list:
        missing_fw = [str(p) for p in fw_list if not p.is_file()]
        if missing_fw:
            checks.append({
                "id": "PINMAP-FW-01",
                "status": "FAIL",
                "message": f"Firmware file(s) not found: {', '.join(missing_fw)}",
                "details": missing_fw,
            })
        else:
            fw_symbols = _extract_firmware_pins(fw_list)
            fw_errs: list[str] = []
            checked_count = 0
            for sig in signals:
                sname = str(sig.get("name") or "UNNAMED")
                syms = sig.get("firmware_symbols") or []
                if isinstance(syms, str):
                    syms = [syms]
                if not syms:
                    continue
                expected = _expected_fw_values(sig)
                for sym in syms:
                    checked_count += 1
                    hits = fw_symbols.get(sym)
                    if not hits:
                        fw_errs.append(f"Firmware symbol `{sym}` (for signal `{sname}`) not found in {[p.name for p in fw_list]}.")
                        continue
                    for h in hits:
                        actual = _norm_token(h["value"])
                        if actual not in expected:
                            fw_errs.append(
                                f"Firmware symbol `{sym}` = `{h['value']}` ({Path(h['file']).name}:{h['line']}) "
                                f"conflicts with pinmap `{sname}` expected {sorted(expected)}."
                            )
            checks.append({
                "id": "PINMAP-FW-01",
                "status": "PASS" if not fw_errs else "FAIL",
                "message": (
                    f"Verified {checked_count} firmware pin symbol(s) across {len(fw_list)} file(s)."
                    if not fw_errs else "; ".join(fw_errs)
                ),
                "details": fw_errs,
            })

    # 5. PINMAP-COCKPIT-01: `cockpit-manifest.json` `pins` table check
    if cockpit_path is not None:
        if not cockpit_path.is_file():
            checks.append({
                "id": "PINMAP-COCKPIT-01",
                "status": "FAIL",
                "message": f"Cockpit manifest not found: {cockpit_path}",
                "details": [str(cockpit_path)],
            })
        else:
            cm = json.loads(cockpit_path.read_text(encoding="utf-8"))
            cpins = cm.get("pins") or []
            cockpit_errs: list[str] = []
            checked_rows = 0
            for sig in signals:
                sname = str(sig.get("name") or "UNNAMED")
                mpin = _norm_token(sig.get("mcu_pin"))
                gpio = _norm_token(sig.get("gpio"))
                csig = _norm_token(sig.get("cockpit_signal") or sname)
                if sig.get("cockpit_skip"):
                    continue
                checked_rows += 1
                # Find matching row by signal name or pin token
                matched_row = None
                for row in cpins:
                    if _norm_token(row.get("signal")) == csig:
                        matched_row = row
                        break
                if matched_row is None:
                    # Fallback for shared power rails like GND / 5V where multiple signals share one row
                    for row in cpins:
                        row_pin_toks = set(re.findall(r"[A-Z0-9]+", _norm_token(row.get("pin"))))
                        if mpin in row_pin_toks and (mpin in POWER_PIN_TOKENS):
                            matched_row = row
                            break
                if matched_row is None:
                    cockpit_errs.append(
                        f"Signal `{sname}` (pin `{mpin}`) missing from `{cockpit_path.name}` pins table."
                    )
                    continue
                row_pin_text = _norm_token(matched_row.get("pin"))
                row_toks = set(re.findall(r"[A-Z0-9]+", row_pin_text))
                if mpin not in row_toks and (not gpio or gpio not in row_toks):
                    cockpit_errs.append(
                        f"Cockpit row `{matched_row.get('signal')}` lists pin `{matched_row.get('pin')}`, "
                        f"expected `{mpin}` ({gpio or '-'}) from pinmap."
                    )
            checks.append({
                "id": "PINMAP-COCKPIT-01",
                "status": "PASS" if not cockpit_errs else "FAIL",
                "message": (
                    f"Verified {checked_rows} signal(s) against `{cockpit_path.name}` pins table."
                    if not cockpit_errs else "; ".join(cockpit_errs)
                ),
                "details": cockpit_errs,
            })

    n_pass = sum(1 for c in checks if c["status"] == "PASS")
    n_warn = sum(1 for c in checks if c["status"] == "WARN")
    n_fail = sum(1 for c in checks if c["status"] == "FAIL")
    overall = "FAIL" if n_fail > 0 else ("WARN" if n_warn > 0 else "PASS")
    return {
        "status": overall,
        "pinmap": str(pinmap_path),
        "mcu": mcu,
        "signal_count": len(signals),
        "checks": checks,
        "summary": {"total": len(checks), "pass": n_pass, "warn": n_warn, "fail": n_fail},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Single-source pinmap.yaml cross-artifact consistency gate.")
    parser.add_argument("pinmap", type=Path, help="Path to schematic/pinmap.yaml (or .json)")
    parser.add_argument("--wiring", type=Path, default=None, help="Path to schematic/wiring-manifest.json")
    parser.add_argument("--firmware", type=Path, nargs="*", default=[], help="Firmware source file(s)")
    parser.add_argument("--cockpit", type=Path, default=None, help="Path to cockpit-manifest.json")
    parser.add_argument("--board-meta", type=Path, default=None, help="Override MCU calibrated .meta.json path")
    parser.add_argument("--json", action="store_true", help="Output JSON report")
    args = parser.parse_args(argv)

    # Auto-discover sibling wiring-manifest.json if --wiring not given
    wiring_path = args.wiring
    if wiring_path is None:
        sib = args.pinmap.parent / "wiring-manifest.json"
        if sib.is_file():
            wiring_path = sib

    report = evaluate_pinmap(
        args.pinmap,
        wiring_path=wiring_path,
        firmware_paths=list(args.firmware or []),
        cockpit_path=args.cockpit,
        board_meta_path=args.board_meta,
    )
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        s = report["summary"]
        print(f"[FAB-PINMAP-GATE] {report['status']} ({s['pass']}/{s['total']} PASS, {s['warn']} WARN, {s['fail']} FAIL)")
        for c in report["checks"]:
            print(f"  - [{c['status']}] {c['id']}: {c['message']}")
    return 0 if report["status"] != "FAIL" else 1


if __name__ == "__main__":
    sys.exit(main())
