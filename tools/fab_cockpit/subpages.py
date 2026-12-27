#!/usr/bin/env python3
"""Multi-page offline cockpit helpers (v1.5): Markdown-to-HTML compiler,
structured delivery file matrix, manufacturing readiness verdict, and
standalone Manufacturing Plan (`guide/manufacturing.html`) generator.

Zero external dependencies; shares exact CSS variables & dark-theme/i18n sync
with `build_cockpit.py`.
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
from pathlib import Path
from typing import Any


def format_file_size(path: Path) -> str:
    """Return human-readable file size string."""
    if not path.exists():
        return "—"
    sz = path.stat().st_size
    if sz < 1024:
        return f"{sz} B"
    if sz < 1024 * 1024:
        return f"{sz / 1024:.1f} KB"
    return f"{sz / (1024 * 1024):.2f} MB"


def slugify_doc_filename(label: str, src_path: Path, used: set[str]) -> str:
    """Derive a clean, deterministic sibling HTML filename like `doc-prd.html`."""
    low_name = src_path.name.lower()
    low_path = src_path.as_posix().lower()
    low_lbl = label.lower()
    if low_name == "prd.md" or "prd" in low_lbl:
        base = "doc-prd"
    elif "firmware" in low_path or "固件" in label or "烧录" in label:
        base = "doc-firmware"
    else:
        stem = re.sub(r"[^a-z0-9]+", "-", src_path.stem.lower()).strip("-")
        if not stem or stem == "readme":
            parent = re.sub(r"[^a-z0-9]+", "-", src_path.parent.name.lower()).strip("-")
            stem = f"{parent}-{stem}" if parent else (stem or "doc")
        base = f"doc-{stem}"
    cand = f"{base}.html"
    idx = 2
    while cand in used:
        cand = f"{base}-{idx}.html"
        idx += 1
    used.add(cand)
    return cand


def _render_inline_md(
    text: str,
    doc_href_map: dict[str, str] | None = None,
) -> str:
    """Render inline Markdown (code, bold, italic, strike, links) safely."""
    doc_href_map = doc_href_map or {}
    code_slots: list[str] = []

    def _stash_code(m: re.Match[str]) -> str:
        code_slots.append(f"<code>{html.escape(m.group(1))}</code>")
        return f"\x00CODE{len(code_slots) - 1}\x00"

    s = re.sub(r"`([^`\n]+)`", _stash_code, text)
    s = html.escape(s)

    # Links [text](url) — keep http(s)/# links clickable; map compiled .md docs;
    # turn other relative links into inline code to guarantee 0 broken/raw-.md links.
    def _rep_link(m: re.Match[str]) -> str:
        lbl = m.group(1)
        url = html.unescape(m.group(2)).strip()
        if url.startswith(("http://", "https://")):
            return f'<a href="{html.escape(url)}" target="_blank" rel="noopener">{lbl}</a>'
        if url.startswith("#"):
            return f'<a href="{html.escape(url)}">{lbl}</a>'
        base_name = Path(url.split("#", 1)[0]).name.lower()
        if base_name in doc_href_map:
            return f'<a href="{html.escape(doc_href_map[base_name])}">{lbl}</a>'
        return f"{lbl} (<code>{html.escape(url)}</code>)"

    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", _rep_link, s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"__([^_]+)__", r"<strong>\1</strong>", s)
    s = re.sub(r"~~([^~]+)~~", r"<del>\1</del>", s)
    s = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", s)

    for i, slot in enumerate(code_slots):
        s = s.replace(f"\x00CODE{i}\x00", slot)
    return s


def render_markdown(
    md_text: str,
    doc_href_map: dict[str, str] | None = None,
) -> tuple[str, list[tuple[int, str, str]]]:
    """Convert Markdown text into clean, styled HTML + TOC entries [(level, id, title)]."""
    lines = md_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    toc: list[tuple[int, str, str]] = []
    i = 0
    n = len(lines)
    sec_counter = 0

    def _is_table_sep(line: str) -> bool:
        s = line.strip()
        if "|" not in s:
            return False
        parts = [p.strip() for p in s.strip("|").split("|")]
        return bool(parts) and all(re.match(r"^:?-{2,}:?$", p) for p in parts)

    def _split_table_row(line: str) -> list[str]:
        return [c.strip() for c in line.strip().strip("|").split("|")]

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Fenced code block
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            code_lines: list[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
            lang_badge = f'<div class="code-lang">{html.escape(lang)}</div>' if lang else ""
            out.append(
                f'<div class="code-block">{lang_badge}'
                f'<pre><code>{html.escape(chr(10).join(code_lines))}</code></pre></div>'
            )
            continue

        # Horizontal rule
        if re.match(r"^(?:-{3,}|\*{3,}|_{3,})$", stripped):
            out.append("<hr>")
            i += 1
            continue

        # Heading
        hm = re.match(r"^(#{1,4})\s+(.+)$", stripped)
        if hm:
            lvl = len(hm.group(1))
            raw_title = hm.group(2).strip().rstrip("#").strip()
            sec_counter += 1
            hid = f"sec-{sec_counter}"
            if lvl in (2, 3):
                toc.append((lvl, hid, raw_title))
            out.append(f'<h{lvl} id="{hid}">{_render_inline_md(raw_title, doc_href_map)}</h{lvl}>')
            i += 1
            continue

        # Blockquote
        if stripped.startswith(">"):
            q_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                q_lines.append(re.sub(r"^>\s?", "", lines[i].strip()))
                i += 1
            q_html = "<br>".join(_render_inline_md(ql, doc_href_map) for ql in q_lines if ql)
            out.append(f"<blockquote>{q_html}</blockquote>")
            continue

        # Table
        if "|" in stripped and i + 1 < n and _is_table_sep(lines[i + 1]):
            hdr_cells = _split_table_row(lines[i])
            i += 2
            body_rows: list[list[str]] = []
            while i < n and lines[i].strip() and "|" in lines[i]:
                body_rows.append(_split_table_row(lines[i]))
                i += 1
            th_html = "".join(f"<th>{_render_inline_md(c, doc_href_map)}</th>" for c in hdr_cells)
            tb_html = "".join(
                "<tr>" + "".join(f"<td>{_render_inline_md(c, doc_href_map)}</td>" for c in r) + "</tr>"
                for r in body_rows
            )
            out.append(
                f'<div class="table-wrap"><table><thead><tr>{th_html}</tr></thead>'
                f"<tbody>{tb_html}</tbody></table></div>"
            )
            continue

        # Unordered / Task list
        if re.match(r"^[-*+]\s+", stripped):
            items: list[str] = []
            while i < n and re.match(r"^\s*[-*+]\s+", lines[i]):
                item_txt = re.sub(r"^\s*[-*+]\s+", "", lines[i]).strip()
                chk_m = re.match(r"^\[(x|X| )\]\s+(.+)$", item_txt)
                if chk_m:
                    checked = chk_m.group(1).lower() == "x"
                    mark = "☑" if checked else "☐"
                    cls = "task-done" if checked else "task-open"
                    items.append(
                        f'<li class="task-li {cls}"><span class="task-box">{mark}</span>'
                        f'{_render_inline_md(chk_m.group(2), doc_href_map)}</li>'
                    )
                else:
                    items.append(f"<li>{_render_inline_md(item_txt, doc_href_map)}</li>")
                i += 1
            out.append(f"<ul>{''.join(items)}</ul>")
            continue

        # Ordered list
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\s*\d+\.\s+", lines[i]):
                item_txt = re.sub(r"^\s*\d+\.\s+", "", lines[i]).strip()
                items.append(f"<li>{_render_inline_md(item_txt, doc_href_map)}</li>")
                i += 1
            out.append(f"<ol>{''.join(items)}</ol>")
            continue

        # Paragraph
        p_lines: list[str] = []
        while i < n:
            cur = lines[i].strip()
            if (
                not cur
                or cur.startswith(("```", ">", "#"))
                or re.match(r"^(?:-{3,}|\*{3,}|_{3,})$", cur)
                or re.match(r"^[-*+]\s+", cur)
                or re.match(r"^\d+\.\s+", cur)
                or ("|" in cur and i + 1 < n and _is_table_sep(lines[i + 1]))
            ):
                break
            p_lines.append(cur)
            i += 1
        if p_lines:
            out.append(f"<p>{_render_inline_md(' '.join(p_lines), doc_href_map)}</p>")

    return "\n".join(out), toc


def _is_pcb_reference_part(p: dict[str, Any]) -> bool:
    """Detect non-printable PCB/reference STLs so they are separated from FDM print jobs."""
    cat = str(p.get("category", "")).lower()
    href = str(p.get("href", "")).lower()
    fname = str(p.get("file", "")).lower()
    proc = str(p.get("process", "")).lower()
    if cat in ("pcb", "electronics", "fasteners", "reference"):
        return True
    if "/boards/" in href or "reference-models/" in href or fname.startswith("pcb-"):
        return True
    if "参考" in proc or "fr-4" in proc or "fr4" in proc:
        return True
    return False


def _is_laser_part(p: dict[str, Any]) -> bool:
    """Detect laser-cut sheet parts represented as 3D preview STLs."""
    cat = str(p.get("category", "")).lower()
    proc = str(p.get("process", "")).lower()
    if cat == "laser":
        return True
    if "激光" in proc or "laser" in proc:
        return True
    return False


def _is_laser_cutting_svg(href: str, label: str = "", kind: str = "") -> bool:
    """Identify 1:1 color-coded laser cutting sheet SVGs (excluding PCB/wiring/section/concept SVGs)."""
    h = href.lower()
    if not h.endswith(".svg"):
        return False
    if any(tok in h for tok in ("schematic", "blueprint", "fcu", "bcu", "wiring", "section", "concept")):
        return False
    k = kind.lower()
    if k in ("laser", "laser_svg", "cutting", "sheet"):
        return True
    combined = f"{h} {label.lower()}"
    return any(tok in combined for tok in ("sheet", "laser", "cut", "切割", "排料", "拼板"))


def _strip_svg_prolog(txt: str) -> str:
    s = txt.strip()
    if s.startswith("<?xml"):
        end = s.find("?>")
        if end != -1:
            s = s[end + 2 :].strip()
    if s.startswith("<!DOCTYPE"):
        end = s.find(">")
        if end != -1:
            s = s[end + 1 :].strip()
    return s


def detect_project_process(
    manifest: dict[str, Any],
    parts_payload: list[dict[str, Any]],
    laser_sheets: list[dict[str, Any]] | None = None,
) -> str:
    """Determine primary fabrication process: 'laser_cut' | 'hybrid' | 'fdm_3d_print'."""
    explicit = str(manifest.get("process", "")).strip().lower()
    if explicit in ("laser_cut", "hybrid", "fdm_3d_print"):
        return explicit

    laser_cnt = 0
    fdm_cnt = 0
    for p in parts_payload:
        if _is_pcb_reference_part(p):
            continue
        if _is_laser_part(p):
            laser_cnt += 1
        else:
            fdm_cnt += 1

    if laser_cnt > 0 and fdm_cnt == 0:
        return "laser_cut"
    if laser_cnt > 0 and fdm_cnt > 0:
        return "hybrid"
    if laser_sheets:
        msum = manifest.get("maker_summary") if isinstance(manifest.get("maker_summary"), dict) else {}
        equip_txt = " ".join(str(x) for x in (msum.get("equipment") or [])).lower()
        if any(tok in equip_txt for tok in ("fdm", "3d 打印", "3d打印", "3d print")):
            return "hybrid"
        return "laser_cut"
    return "fdm_3d_print"


def collect_laser_sheets(
    manifest: dict[str, Any],
    guide_dir: Path,
    resolve_asset_fn: Any,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Collect & analyze 1:1 laser cutting sheet SVGs and compute multi-bed nesting plans."""
    raw_entries: list[dict[str, Any]] = []
    if isinstance(manifest.get("laser_sheets"), list) and manifest.get("laser_sheets"):
        for item in manifest["laser_sheets"]:
            if isinstance(item, dict) and (item.get("svg") or item.get("href")):
                raw_entries.append({
                    "href": str(item.get("svg") or item.get("href")),
                    "label": str(item.get("label") or item.get("title") or ""),
                    "material": str(item.get("material") or ""),
                    "thickness_mm": item.get("thickness_mm"),
                    "note": str(item.get("note") or ""),
                })
    else:
        for d in list(manifest.get("downloads", [])):
            if not isinstance(d, dict):
                continue
            href = str(d.get("href") or d.get("path") or "").strip()
            lbl = str(d.get("label") or d.get("title") or "")
            kind = str(d.get("kind") or "")
            if _is_laser_cutting_svg(href, lbl, kind):
                raw_entries.append({"href": href, "label": lbl, "material": "", "thickness_mm": None, "note": ""})

    if not raw_entries:
        return [], []

    repo_root = Path(__file__).resolve().parents[2]
    tools_dir = str(repo_root / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    analyze_nesting_svg = None
    compute_sheet_nesting_plan = None
    try:
        from fab_gates.laser_gate import analyze_nesting_svg as _ans
        analyze_nesting_svg = _ans
    except Exception:
        pass
    try:
        from fab_cad.laser_primitives import compute_sheet_nesting_plan as _csnp
        compute_sheet_nesting_plan = _csnp
    except Exception:
        pass

    sheets: list[dict[str, Any]] = []
    seen: set[Path] = set()
    all_panels: list[dict[str, Any]] = []
    for idx, entry in enumerate(raw_entries):
        tgt, safe_href = resolve_asset_fn(guide_dir, entry["href"])
        if not tgt.exists():
            continue
        rp = tgt.resolve()
        if rp in seen:
            continue
        seen.add(rp)
        svg_raw = _strip_svg_prolog(tgt.read_text(encoding="utf-8", errors="ignore"))
        if not svg_raw:
            continue

        t_mm = entry.get("thickness_mm")
        try:
            t_val = float(t_mm) if t_mm is not None else None
        except Exception:
            t_val = None

        analysis: dict[str, Any] = {}
        if analyze_nesting_svg is not None:
            try:
                analysis = analyze_nesting_svg(tgt, thickness_mm=t_val)
            except Exception:
                analysis = {}

        bed_mm = analysis.get("svg_bed_mm") or [300.0, 200.0]
        panel_names = list(analysis.get("panel_names") or [])
        panel_boxes = analysis.get("panel_boxes") if isinstance(analysis.get("panel_boxes"), dict) else {}
        subasm_map: dict[str, str] = {}
        for m_sa in re.finditer(r'data-panel="([^"]+)"[^>]*data-subassembly="([^"]+)"', svg_raw):
            subasm_map[html.unescape(m_sa.group(1))] = html.unescape(m_sa.group(2))
        for pname, box in panel_boxes.items():
            if isinstance(box, (list, tuple)) and len(box) == 4:
                w = max(1.0, float(box[2]) - float(box[0]))
                h = max(1.0, float(box[3]) - float(box[1]))
                p_entry: dict[str, Any] = {"name": str(pname), "width_mm": round(w, 2), "height_mm": round(h, 2)}
                if str(pname) in subasm_map:
                    p_entry["subassembly"] = subasm_map[str(pname)]
                all_panels.append(p_entry)

        sheets.append({
            "index": idx + 1,
            "label": entry["label"] or f"切割图 Sheet-{idx + 1} ({tgt.name})",
            "filename": tgt.name,
            "href": safe_href,
            "material": entry["material"],
            "thickness_mm": t_val,
            "note": entry["note"],
            "svg": svg_raw,
            "bed_mm": bed_mm,
            "panel_count": int(analysis.get("panel_count") or len(panel_names)),
            "panel_names": panel_names,
            "parts_area_mm2": float(analysis.get("parts_area_mm2") or 0.0),
            "sheet_area_mm2": float(analysis.get("sheet_area_mm2") or 0.0),
            "utilization_pct": float(analysis.get("utilization_pct") or 0.0),
            "cut_length_mm": float(analysis.get("cut_length_mm") or 0.0),
            "counts": dict(analysis.get("counts") or {}),
        })

    nesting_plans: list[dict[str, Any]] = []
    if all_panels and compute_sheet_nesting_plan is not None:
        try:
            nesting_plans = compute_sheet_nesting_plan(
                all_panels,
                beds=((300.0, 200.0), (600.0, 400.0)),
                margin_mm=10.0,
                spacing_mm=2.5,
                allow_rotate=True,
            )
        except Exception:
            nesting_plans = []

    return sheets, nesting_plans


def render_laser_cutting_section_html(
    laser_sheets: list[dict[str, Any]],
    nesting_plans: list[dict[str, Any]],
    manifest: dict[str, Any],
    *,
    sec_num: str = "02B",
    include_job_card: bool = False,
) -> str:
    """Render the offline 1:1 Laser Cutting Sheets & Multi-Bed Nesting Plan section."""
    if not laser_sheets:
        return ""

    total_sheets = len(laser_sheets)
    total_panels = sum(int(s.get("panel_count", 0)) for s in laser_sheets)
    total_cut_mm = sum(float(s.get("cut_length_mm", 0.0)) for s in laser_sheets)
    total_parts_area = sum(float(s.get("parts_area_mm2", 0.0)) for s in laser_sheets)
    total_sheet_area = sum(float(s.get("sheet_area_mm2", 0.0)) for s in laser_sheets)
    avg_util = (total_parts_area / total_sheet_area * 100.0) if total_sheet_area > 0 else (
        sum(float(s.get("utilization_pct", 0.0)) for s in laser_sheets) / max(1, total_sheets)
    )
    bed0 = laser_sheets[0].get("bed_mm") or [300.0, 200.0]
    bed_lbl = f"{bed0[0]:.0f}×{bed0[1]:.0f} mm"

    kpi_html = f"""
    <div class="laser-kpi-grid">
      <div class="laser-kpi"><div class="laser-kpi-k">当前排料整板数</div><div class="laser-kpi-v">{total_sheets} 张（{html.escape(bed_lbl)}）</div></div>
      <div class="laser-kpi"><div class="laser-kpi-k">板件轮廓总数</div><div class="laser-kpi-v">{total_panels} 件</div></div>
      <div class="laser-kpi"><div class="laser-kpi-k">平均板材利用率</div><div class="laser-kpi-v">{avg_util:.1f}%</div></div>
      <div class="laser-kpi"><div class="laser-kpi-k">总切割路径长度</div><div class="laser-kpi-v">{total_cut_mm:.1f} mm（{total_cut_mm / 1000.0:.2f} m）</div></div>
    </div>
    <div class="laser-legend">
      <span class="laser-legend-lbl">加工顺序与分色图例：</span>
      <span><i class="laser-dot" style="background:#00AA00;"></i> 1. 绿 <code>#00FF00</code> 表面雕刻 / 编号（最先）</span>
      <span><i class="laser-dot" style="background:#0000FF;"></i> 2. 蓝 <code>#0000FF</code> 内孔 / 榫槽 / 透光缝（先切）</span>
      <span><i class="laser-dot" style="background:#FF0000;"></i> 3. 红 <code>#FF0000</code> 外轮廓全切（最后落料）</span>
      <span class="laser-hint">💡 点击 2D 板件轮廓或标签，与 3D 视口双向高亮</span>
    </div>
    """

    nesting_html = ""
    if nesting_plans:
        bed_names = {
            (300, 200): "桌面级机台（300×200 mm）",
            (600, 400): "创客空间标准机（600×400 mm）",
        }
        plan_rows = []
        for pl in nesting_plans:
            bw, bh = pl.get("bed_mm", [0, 0])
            bname = bed_names.get((int(round(bw)), int(round(bh))), f"{bw:.0f}×{bh:.0f} mm 机台")
            scnt = int(pl.get("sheet_count", 0))
            util = float(pl.get("utilization_pct", 0.0))
            fits = bool(pl.get("fits_all", True))
            oversized = pl.get("oversized_panels") or []
            per_sheet_desc = " · ".join(
                f"第 {sh['sheet_index']} 张 {sh['panel_count']} 件 ({sh['utilization_pct']:.1f}%)"
                for sh in (pl.get("sheets") or [])
            )
            fit_str = "✅ 全部板件可排下" if fits else f"⚠️ {len(oversized)} 件超幅面：{', '.join(str(x) for x in oversized)}"
            plan_rows.append(
                "<tr>"
                f"<td><strong>{html.escape(bname)}</strong></td>"
                f"<td><strong>{scnt} 张整板</strong></td>"
                f"<td>{util:.1f}%</td>"
                f"<td>{html.escape(per_sheet_desc or '—')}</td>"
                f"<td>{html.escape(fit_str)}</td>"
                "</tr>"
            )
        subasm_bar_html = ""
        ref_plan = next(
            (pl for pl in nesting_plans if pl.get("grouping_mode") == "subassembly" and pl.get("subassembly_summary")),
            None,
        )
        if ref_plan:
            pills = []
            for sa_name, sa_info in ref_plan["subassembly_summary"].items():
                coloc = bool(sa_info.get("colocated"))
                sh_list = ",".join(str(x) for x in (sa_info.get("sheets") or []))
                cls = "ok" if coloc else "split"
                mark = "✅" if coloc else "⚠️"
                loc_lbl = f"同板 Sheet {sh_list}" if coloc else f"跨板 Sheet {sh_list}"
                pills.append(
                    f'<span class="laser-subasm-pill {cls}">{mark} <strong>{html.escape(str(sa_name))}</strong>'
                    f' · {int(sa_info.get("panel_count", 0))} 件（{html.escape(loc_lbl)}）</span>'
                )
            if pills:
                subasm_bar_html = (
                    '<div class="laser-subasm-bar">'
                    '<span style="font-size:11.5px;font-weight:700;color:var(--muted);">Roadkill 子装配就近排料：</span>'
                    + "".join(pills)
                    + "</div>"
                )
        nesting_html = f"""
        <div style="margin:14px 0 16px;">
          <h4 style="margin:0 0 8px;font-size:13.5px;color:var(--muted);">多幅面自动拼板方案对比（10 mm 边距 · 2.5 mm 间距 · 允许 90° 旋转）</h4>
          {subasm_bar_html}
          <div class="table-wrap"><table>
            <thead><tr><th>目标激光机幅面</th><th>所需整板数</th><th>整体板材利用率</th><th>分板排布建议</th><th>幅面适配</th></tr></thead>
            <tbody>{"".join(plan_rows)}</tbody>
          </table></div>
        </div>
        """

    sheet_cards = []
    for sh in laser_sheets:
        bw, bh = sh.get("bed_mm") or [300.0, 200.0]
        cnts = sh.get("counts") or {}
        meta_bits = [
            f"幅面 {bw:.0f}×{bh:.0f} mm",
            f"{sh['panel_count']} 件",
            f"利用率 {sh['utilization_pct']:.2f}%",
            f"路径 {sh['cut_length_mm']:.1f} mm",
            f"外切 {cnts.get('outer_cut', 0)} / 内切 {cnts.get('inner_cut', 0)} / 雕刻 {cnts.get('engrave', 0)}",
        ]
        if sh.get("material"):
            meta_bits.insert(0, str(sh["material"]))
        chips = "".join(
            f'<button type="button" class="laser-chip" data-laser-part="{html.escape(str(n))}" '
            f'title="点击在 2D 切割图与 3D 视口中双向高亮">{html.escape(str(n))}</button>'
            for n in (sh.get("panel_names") or [])
        )
        chips_html = f'<div class="laser-part-chips"><span style="font-size:11.5px;color:var(--muted);">本板含件：</span>{chips}</div>' if chips else ""
        sheet_cards.append(
            '<div class="laser-sheet-card">'
            '<div class="laser-sheet-head">'
            f'<div><strong>Sheet {sh["index"]}｜{html.escape(str(sh["label"]))}</strong>'
            f'<div class="laser-sheet-meta">{html.escape(" · ".join(meta_bits))}</div></div>'
            f'<a class="dl-btn" href="{html.escape(str(sh["href"]))}" download>下载 1:1 SVG</a>'
            '</div>'
            f'<div class="laser-svg-stage">{sh["svg"]}</div>'
            f'{chips_html}'
            '</div>'
        )

    job_card_html = ""
    if include_job_card:
        mplan = manifest.get("manufacturing_plan") if isinstance(manifest.get("manufacturing_plan"), dict) else {}
        laser_jobs = mplan.get("laser_jobs") if isinstance(mplan.get("laser_jobs"), list) else []
        if laser_jobs:
            j_rows = "".join(
                "<tr>"
                f"<td><strong>{html.escape(str(j.get('sheet', '')))}</strong></td>"
                f"<td>{html.escape(str(j.get('material', '3mm 椴木层板')))}</td>"
                f"<td>{html.escape(str(j.get('power_speed', '先切试片标定')))}</td>"
                f"<td>{html.escape(str(j.get('kerf_mm', '0.15 mm')))}</td>"
                f"<td>{html.escape(str(j.get('note', '绿刻 → 蓝内切 → 红全切')))}</td>"
                "</tr>"
                for j in laser_jobs
            )
        else:
            j_rows = "".join(
                "<tr>"
                f"<td><strong>{html.escape(str(sh['filename']))}</strong>（{sh['panel_count']} 件）</td>"
                f"<td>{html.escape(str(sh.get('material') or '3mm 椴木 / 桦木胶合板（实测厚度后微调）'))}</td>"
                "<td>CO₂ 60W 参考：全切 22–28 mm/s @ 65–75%，雕刻 250 mm/s @ 18%（务必先切试片）</td>"
                "<td>0.12–0.18 mm（用试片梳实测确认）</td>"
                "<td>开吹气与排风 · 严格按 绿刻 → 蓝内切 → 红全切 顺序加工</td>"
                "</tr>"
                for sh in laser_sheets
            )
        job_card_html = f"""
        <div style="margin-top:16px;">
          <h4 style="margin:0 0 8px;font-size:13.5px;color:var(--muted);">激光切割工艺卡与试片校准参考（上机前务必先切试片梳验证卡槽松紧）</h4>
          <div class="table-wrap"><table>
            <thead><tr><th>切割文件</th><th>板材与厚度</th><th>参考功率/速度</th><th>Kerf 切缝补偿</th><th>上机要点</th></tr></thead>
            <tbody>{j_rows}</tbody>
          </table></div>
        </div>
        """

    return f"""
    <section class="sec">
      <div class="sec-h">
        <h2 class="sec-title"><span class="sec-num">{html.escape(sec_num)}</span> 激光切割图与拼板方案（1:1 分色矢量 SVG）</h2>
        <span style="font-size:12px;color:var(--muted);">共 {total_sheets} 张切割整板 · {total_panels} 个板件 · 平均利用率 {avg_util:.1f}%</span>
      </div>
      {kpi_html}
      {nesting_html}
      <div class="laser-sheets-wrap">{"".join(sheet_cards)}</div>
      {job_card_html}
    </section>
    """


def compute_manufacturing_readiness(
    cur_stage: int,
    norm_actions: list[dict[str, Any]],
    parts_payload: list[dict[str, Any]],
    pcb_boards: list[dict[str, Any]],
    manifest: dict[str, Any],
    *,
    project_process: str = "fdm_3d_print",
    laser_sheets: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Derive authoritative Go / Conditional / No-Go manufacturing readiness state."""
    blockers = [a for a in norm_actions if str(a.get("kind", "")).lower() == "blocker"]
    verifies = [a for a in norm_actions if str(a.get("kind", "")).lower() == "verify"]
    procures = [a for a in norm_actions if str(a.get("kind", "")).lower() == "procurement"]
    decisions = [a for a in norm_actions if str(a.get("kind", "")).lower() == "decision"]
    caveats = verifies + procures + decisions
    is_laser = project_process == "laser_cut"
    is_hybrid = project_process == "hybrid"
    hardware_mode = str(manifest.get("hardware_mode") or "").strip().lower()
    is_cots_modular = hardware_mode == "cots-modular"

    if cur_stage < 5 or blockers:
        status = "blocked"
        badge = "🔴 暂不可进入制造 · NOT READY"
        headline = "当前存在未清零阻塞项或未到 Stage 5，请先完成门禁闭环"
        reasons = []
        if cur_stage < 5:
            reasons.append(f"当前处于 Stage {cur_stage}/5，尚未完成全部硬门禁")
        if blockers:
            reasons.append(f"{len(blockers)} 项硬阻塞待修复")
        summary = "；".join(reasons) + "。"
    elif caveats:
        status = "conditional"
        badge = "🟡 可分批启动制造 · CONDITIONAL GO"
        if is_laser:
            headline = "设计硬门禁已通过，可先切试片区校准切缝并分批激光切割；部分项需等实物核验后定稿"
        elif is_hybrid:
            headline = "设计硬门禁已通过，可先启动非阻塞激光切割与 3D 打印件；部分件需等实物核验后定稿"
        elif is_cots_modular:
            headline = "设计硬门禁已通过，可先启动 3D 打印与免焊模块采购；部分项需等实物核验后定稿"
        else:
            headline = "设计硬门禁已通过，可先打板/打印非阻塞件；部分件需等实物核验后定稿"
        bits = []
        if procures:
            bits.append(f"{len(procures)} 项待采购/试片")
        if verifies:
            bits.append(f"{len(verifies)} 项待实物卡尺复核")
        if decisions:
            bits.append(f"{len(decisions)} 项待人工确认")
        summary = "当前剩余 " + "、".join(bits) + "，建议按《制造计划》分批次启动。"
    else:
        status = "ready"
        badge = "🟢 可全面进入制造 · READY TO MANUFACTURE"
        if is_laser:
            headline = "Stage 5 全部门禁与前置核验已闭环，可直接试片校准并上机激光切割"
            summary = "0 阻塞、0 待实测、0 未采购项，请直接按《制造计划与工艺卡》执行激光试片校准、分色切割与总装。"
        elif is_hybrid:
            headline = (
                "Stage 5 全部门禁与前置核验已闭环，可直接启动激光切割、3D 打印与免焊模块总装"
                if is_cots_modular
                else "Stage 5 全部门禁与前置核验已闭环，可直接启动激光切割、3D 打印与制板"
            )
            summary = "0 阻塞、0 待实测、0 未采购项，请直接按《制造计划与工艺卡》执行激光切割、切片打印与总装。"
        elif is_cots_modular:
            headline = "Stage 5 全部门禁与前置核验已闭环，可直接启动 3D 打印与免焊模块总装"
            summary = "0 阻塞、0 待实测、0 未采购项，免焊积木版无需打板焊接，请直接按《制造计划与工艺卡》执行备料、切片打印与即插即用总装。"
        else:
            headline = "Stage 5 全部门禁与前置核验已闭环，可直接下单制板与 3D 打印"
            summary = "0 阻塞、0 待实测、0 未采购项，请直接按《制造计划与工艺卡》执行下单、切片与总装。"

    # Determine Batch A (can start now) vs Batch B (gated)
    mplan = manifest.get("manufacturing_plan") if isinstance(manifest.get("manufacturing_plan"), dict) else {}
    can_start_now: list[str] = list(mplan.get("can_start_now") or [])
    gated_items: list[str] = list(mplan.get("gated_items") or [])

    if not gated_items and caveats:
        for a in caveats:
            ttl = str(a.get("title", "")).strip()
            blk = str(a.get("blocks", "")).strip()
            gated_items.append(f"{ttl}（影响：{blk}）" if blk else ttl)

    if not can_start_now and status in ("ready", "conditional"):
        blocked_text = " ".join(
            f"{a.get('title', '')} {a.get('blocks', '')} {a.get('detail', '')}"
            for a in (blockers + verifies + procures)
        ).lower()
        is_cots_pcb = str((manifest.get("pcb") or {}).get("mode", "")).strip().lower() in ("cots_reference", "cots", "reference")
        if pcb_boards and not is_cots_pcb and not is_cots_modular:
            b_names = " / ".join(b["name"] for b in pcb_boards if b.get("name")) or f"{len(pcb_boards)} 块 PCB"
            can_start_now.append(f"PCB 制板打样：{b_names}（Gerber 已通过 DRC 0 错误）")
        if laser_sheets:
            s_names = " / ".join(str(s.get("filename", "")) for s in laser_sheets if s.get("filename"))
            can_start_now.append(
                f"激光切割 1:1 分色矢量图：共 {len(laser_sheets)} 张整板（{s_names}），先切试片区校核切缝 kerf 后按 绿刻→蓝内切→红全切 加工"
            )
        if not is_laser:
            raw_plates = mplan.get("print_plates") if isinstance(mplan.get("print_plates"), list) else (
                manifest.get("print_plates") if isinstance(manifest.get("print_plates"), list) else []
            )
            if raw_plates:
                pl_names = "、".join(str(pl.get("name") or f"Plate {i + 1}") for i, pl in enumerate(raw_plates))
                can_start_now.append(f"3D 打印原生多色 .3mf 按盘任务（共 {len(raw_plates)} 盘）：{pl_names}")
            printable = [p for p in parts_payload if not _is_pcb_reference_part(p) and not _is_laser_part(p)]
            unblocked_parts = []
            for p in printable:
                pname = str(p.get("name", ""))
                pid = str(p.get("id", "")).lower()
                is_gated = False
                for token in (pid, pname.split("（")[0].split("(")[0].strip().lower()):
                    if token and len(token) >= 2 and token in blocked_text:
                        is_gated = True
                        break
                if not is_gated:
                    unblocked_parts.append(pname)
            if unblocked_parts:
                can_start_now.append(f"3D 打印非阻塞结构件：{'、'.join(unblocked_parts)}")
            elif printable and status == "ready":
                can_start_now.append(f"3D 打印全部 {len(printable)} 件结构 STL")
        if manifest.get("bom_csv"):
            can_start_now.append("按 BOM 采购全部标准电子件、五金紧固件与板材耗材" if (is_laser or is_hybrid) else "按 BOM 采购全部标准电子件、五金紧固件与耗材")

    return {
        "status": status,
        "badge": badge,
        "headline": headline,
        "summary": summary,
        "blockers_count": len(blockers),
        "caveats_count": len(caveats),
        "can_start_now": can_start_now,
        "gated_items": gated_items,
    }


DELIVERY_GROUPS: list[tuple[str, str, str]] = [
    ("laser_svg", "01 · 激光切割矢量图（1:1 分色 SVG）", "直接导入 LightBurn / LaserBox / RDWorks 按红蓝绿分色切割"),
    ("print_stl", "01 · 3D 打印件（.3mf 装配体 / STL）", "优先双击 .3mf 直接导入切片器保留多色与摆盘，或导入单件 STL"),
    ("pcb_fab", "02 · PCB 制板包（Gerber）", "直接上传嘉立创 / PCB 板厂下单"),
    ("pcb_src", "03 · 电子工程源文件与蓝图", "KiCad 原理图 / PCB / 规则与矢量蓝图"),
    ("firmware", "04 · 固件源码与烧录指引", "PlatformIO 编译、烧录与串口自检"),
    ("ref_bom", "05 · BOM 与 3D 装配参考模型（⚠️ 勿直接打印）", "采购清单及装配预览参考模型，请勿拖入切片打印"),
    ("docs", "06 · 工程文档、制造计划与避坑账本", "独立阅读子页、设计约束、剖面图与复盘账本"),
]


def _classify_download(
    href: str,
    label: str,
    kind: str,
    explicit_group: str = "",
    explicit_role: str = "",
    project_process: str = "fdm_3d_print",
) -> tuple[str, str]:
    """Assign canonical delivery group + clear action/purpose hint."""
    if explicit_group in {g[0] for g in DELIVERY_GROUPS}:
        return explicit_group, explicit_role or "工程交付文件"

    h = href.lower()
    l = label.lower()
    k = kind.lower()

    if h.endswith(".html"):
        if "firmware" in h:
            return "firmware", explicit_role or "在线阅读：固件架构、引脚映射与烧录命令"
        return "docs", explicit_role or "独立格式化页面阅读"

    if k == "gerber" or ("gerber" in h and h.endswith(".zip")) or "gerber" in l:
        return "pcb_fab", explicit_role or "直接上传板厂下单（2 层 FR-4 制板包）"

    if k == "firmware" or "firmware" in h or "固件" in label:
        return "firmware", explicit_role or "解压后用 PlatformIO 编译并烧录至主控"

    if h.endswith(".3mf") or k == "3mf":
        return "print_stl", explicit_role or "推荐：原生多色/多件装配体 .3mf（双击直接导入切片器，保留相对坐标与料槽映射）"

    if h.endswith(".stl"):
        if k == "laser_ref" or project_process == "laser_cut":
            return "ref_bom", explicit_role or "⚠️ 仅 3D 装配预览参考模型（实际零件由激光切割 SVG 产出，勿 3D 打印）"
        if "/boards/" in h or "reference-models/" in h or Path(h).name.startswith("pcb-") or "参考" in label or k == "pcb_ref":
            return "ref_bom", explicit_role or "⚠️ 仅 3D 装配参考模型，勿直接 3D 打印"
        return "print_stl", explicit_role or "导入切片软件进行 FDM 3D 打印"

    if h.endswith(".csv") or k == "bom" or "bom" in Path(h).name:
        return "ref_bom", explicit_role or "1:1 物料采购与备料清单（表格可用 Excel/Numbers 打开）"

    if h.endswith((".kicad_sch", ".kicad_pcb", ".kicad_dru")):
        if h.endswith(".kicad_sch"):
            return "pcb_src", explicit_role or "KiCad 9 原理图源文件"
        if h.endswith(".kicad_dru"):
            return "pcb_src", explicit_role or "KiCad 9 板厂工艺 DRC 规则"
        return "pcb_src", explicit_role or "KiCad 9 PCB 布线源文件"

    if h.endswith(".svg"):
        if any(tok in h for tok in ("schematic", "blueprint", "fcu", "bcu", "wiring")) or k == "pcb":
            return "pcb_src", explicit_role or "矢量电路 / PCB 覆铜蓝图（可无损缩放核查）"
        if _is_laser_cutting_svg(href, label, kind):
            return "laser_svg", explicit_role or "1:1 分色激光切割矢量图（绿刻 → 蓝内切 → 红全切）"
        return "docs", explicit_role or "1:1 工程剖面 / 概念矢量图"

    if h.endswith((".yaml", ".yml", ".json")):
        if "pitfall" in h:
            return "docs", explicit_role or "项目避坑账本（改版必读与门禁回归依据）"
        if "constraint" in h:
            return "docs", explicit_role or "机电单一真相源参数约束文件"
        return "docs", explicit_role or "结构化工程配置文件"

    if h.endswith(".zip"):
        return "docs", explicit_role or "归档交付压缩包"

    return "docs", explicit_role or "工程参考文件"


def render_delivery_matrix_html(
    entries: list[dict[str, Any]],
    *,
    project_process: str = "fdm_3d_print",
) -> str:
    """Render grouped, role-indexed file delivery matrix replacing flat .dl-chip soup."""
    buckets: dict[str, list[dict[str, Any]]] = {g[0]: [] for g in DELIVERY_GROUPS}
    for e in entries:
        grp = e["group"]
        if grp not in buckets:
            grp = "docs"
        buckets[grp].append(e)

    blocks: list[str] = []
    for g_key, g_title, g_desc in DELIVERY_GROUPS:
        rows = buckets[g_key]
        if not rows:
            continue
        if project_process == "hybrid":
            if g_key == "laser_svg":
                g_title = "01A · 激光切割矢量图（1:1 分色 SVG）"
            elif g_key == "print_stl":
                g_title = "01B · 3D 打印件 STL"
        elif project_process == "laser_cut" and g_key == "ref_bom":
            g_title = "05 · BOM 与 3D 装配预览参考模型（⚠️ 勿 3D 打印）"
        def _build_tr(r: dict[str, Any]) -> str:
            is_page = bool(r.get("is_page"))
            warn_cls = " dl-role-warn" if "勿" in r["role"] else ""
            if is_page:
                act_btn = f'<a class="dl-btn dl-btn-page" href="{html.escape(r["href"])}">打开阅读 →</a>'
            else:
                act_btn = f'<a class="dl-btn" href="{html.escape(r["href"])}" download>下载</a>'
            return (
                "<tr>"
                f'<td class="dl-col-name"><strong>{html.escape(r["label"])}</strong>'
                f'<div class="dl-path"><code>{html.escape(r["display_path"])}</code></div></td>'
                f'<td class="dl-col-role"><span class="dl-role{warn_cls}">{html.escape(r["role"])}</span></td>'
                f'<td class="dl-col-size">{html.escape(r["size"])}</td>'
                f'<td class="dl-col-act">{act_btn}</td>'
                "</tr>"
            )

        thead_html = '<thead><tr><th>文件与相对路径</th><th>用途与去向</th><th>大小</th><th>操作</th></tr></thead>'
        if len(rows) > 10:
            pinned = [r for r in rows if str(r.get("href", "")).lower().endswith(".3mf") or r.get("is_page")]
            rest = [r for r in rows if r not in pinned]
            if pinned and len(rest) > 8:
                pinned_trs = "".join(_build_tr(r) for r in pinned)
                rest_trs = "".join(_build_tr(r) for r in rest)
                blocks.append(
                    f'<div class="dl-group" data-group="{g_key}">'
                    f'<div class="dl-group-h"><strong>{html.escape(g_title)}</strong>'
                    f'<span>{html.escape(g_desc)} · {len(rows)} 项</span></div>'
                    f'<div class="table-wrap"><table class="dl-table">{thead_html}'
                    f'<tbody>{pinned_trs}</tbody></table></div>'
                    f'<details class="dl-fold"><summary>展开其余 {len(rest)} 个单件文件（按需下载）</summary>'
                    f'<div class="table-wrap"><table class="dl-table">{thead_html}'
                    f'<tbody>{rest_trs}</tbody></table></div></details></div>'
                )
            else:
                all_trs = "".join(_build_tr(r) for r in rows)
                blocks.append(
                    f'<details class="dl-group dl-collapsible" data-group="{g_key}">'
                    f'<summary class="dl-group-h"><strong>{html.escape(g_title)}</strong>'
                    f'<span>{html.escape(g_desc)} · {len(rows)} 项 · 点击展开</span></summary>'
                    f'<div class="table-wrap"><table class="dl-table">{thead_html}'
                    f'<tbody>{all_trs}</tbody></table></div></details>'
                )
        else:
            tr_list = [_build_tr(r) for r in rows]
            blocks.append(
                f'<div class="dl-group" data-group="{g_key}">'
                f'<div class="dl-group-h"><strong>{html.escape(g_title)}</strong>'
                f'<span>{html.escape(g_desc)} · {len(rows)} 项</span></div>'
                f'<div class="table-wrap"><table class="dl-table">{thead_html}'
                f'<tbody>{"".join(tr_list)}</tbody></table></div></div>'
            )
    return "".join(blocks)


SUBPAGE_SHARED_CSS = """
:root {
  --bg: #F8F6F1; --card: #FFFFFF; --surface: #FFFFFF; --ink: #18181B; --muted: #52525B;
  --line: #E4E4E7; --border-strong: #D4D4D8; --brand: #0F766E;
  --accent: #D97706; --accent-soft: #FEF3C7;
  --green: #059669; --green-soft: #ECFDF5; --teal: #0F766E;
  --red: #DC2626; --red-soft: #FEF2F2;
  --surface-soft: #F4F2EC; --code-bg: #F4F4F5;
  --shadow-sm: 0 1px 2px rgba(24,24,27,0.04), 0 4px 12px rgba(24,24,27,0.03);
  --shadow-md: 0 2px 6px rgba(24,24,27,0.05), 0 12px 28px rgba(24,24,27,0.06);
  --font-mono: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace;
}
html[data-theme="dark"] {
  --bg: #0B0F14; --card: #131922; --surface: #131922; --ink: #E6EDF3; --muted: #8B949E;
  --line: #262E3A; --border-strong: #364152; --brand: #2DD4BF;
  --accent: #F59E0B; --accent-soft: rgba(245, 158, 11, 0.14);
  --green: #34D399; --green-soft: rgba(52, 211, 153, 0.12); --teal: #2DD4BF;
  --red: #F87171; --red-soft: rgba(248, 113, 113, 0.13);
  --surface-soft: #1A222D; --code-bg: #1F2733;
  --shadow-sm: 0 1px 2px rgba(0,0,0,0.28), 0 4px 14px rgba(0,0,0,0.22);
  --shadow-md: 0 4px 16px rgba(0,0,0,0.36), 0 14px 32px rgba(0,0,0,0.28);
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans SC", "Inter", sans-serif;
  background: var(--bg); color: var(--ink); line-height: 1.68;
  -webkit-font-smoothing: antialiased;
}
#fabThemeBtn {
  position: fixed; top: 10px; right: 112px; z-index: 9998;
  height: 30px; display: inline-flex; align-items: center; gap: 4px;
  border: 1px solid var(--border-strong); border-radius: 999px;
  background: var(--card); color: var(--ink);
  padding: 0 11px; font-size: 12px; font-weight: 600;
  cursor: pointer; box-shadow: var(--shadow-sm); line-height: 1;
  transition: border-color .15s, background .15s, color .15s;
}
#fabThemeBtn:hover { border-color: var(--accent); color: var(--accent); }
.topbar {
  position: sticky; top: 0; z-index: 900; min-height: 50px;
  background: rgba(255,255,255,0.84); backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
  border-bottom: 1px solid var(--line);
  padding: 8px 214px 8px 20px; display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
}
html[data-theme="dark"] .topbar { background: rgba(11,15,20,0.82); }
.nav-back {
  text-decoration: none; color: var(--ink); background: var(--surface-soft);
  border: 1px solid var(--border-strong); border-radius: 999px;
  padding: 4px 12px; font-size: 12px; font-weight: 700;
  transition: border-color .15s, background .15s, color .15s;
}
.nav-back:hover { border-color: var(--accent); background: var(--accent-soft); color: var(--ink); }
.nav-pills { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.nav-pill {
  text-decoration: none; color: var(--muted); background: transparent;
  border: 1px solid transparent; border-radius: 999px;
  padding: 4px 11px; font-size: 12px; font-weight: 600;
  transition: background .15s, color .15s, border-color .15s;
}
.nav-pill:hover { background: var(--surface-soft); color: var(--ink); }
.nav-pill.active { background: var(--teal); color: #FFFFFF; border-color: var(--teal); }
.wrap { max-width: 1100px; margin: 0 auto; padding: 24px 20px 72px; }
.page-hero {
  position: relative; overflow: hidden;
  background: var(--card); border: 1px solid var(--line); border-radius: 16px;
  padding: 24px 28px; box-shadow: var(--shadow-md); margin-bottom: 22px;
}
.page-hero::before {
  content: ""; position: absolute; left: 0; right: 0; top: 0; height: 3px;
  background: linear-gradient(90deg, var(--accent), var(--teal));
}
.kicker { font-size: 11.5px; font-weight: 700; letter-spacing: 0.06em; color: var(--accent); text-transform: uppercase; }
.page-hero h1 { margin: 6px 0 6px; font-size: 25px; line-height: 1.28; letter-spacing: -0.015em; }
.page-hero .sub { margin: 0; font-size: 14px; color: var(--muted); }
.toc-bar {
  display: flex; flex-wrap: wrap; gap: 6px; margin-top: 14px; padding-top: 12px;
  border-top: 1px solid var(--line);
}
.toc-bar a {
  text-decoration: none; font-size: 12px; font-weight: 600; color: var(--teal);
  background: var(--surface-soft); border: 1px solid var(--line); border-radius: 7px;
  padding: 3px 9px; transition: border-color .15s, background .15s;
}
.toc-bar a:hover { border-color: var(--teal); background: var(--card); }
.doc-card, .sec {
  background: var(--card); border: 1px solid var(--line); border-radius: 16px;
  padding: 22px 26px; margin-bottom: 20px; box-shadow: var(--shadow-sm);
}
.doc-card h1 { font-size: 21px; margin: 22px 0 10px; padding-bottom: 6px; border-bottom: 1px solid var(--line); }
.doc-card h2 { font-size: 17.5px; margin: 22px 0 10px; padding-bottom: 6px; border-bottom: 1px solid var(--line); color: var(--ink); }
.doc-card h3 { font-size: 15px; margin: 16px 0 8px; color: var(--teal); }
.doc-card h4 { font-size: 14px; margin: 12px 0 6px; }
.doc-card p { margin: 8px 0; font-size: 14px; }
.doc-card ul, .doc-card ol { margin: 8px 0 12px; padding-left: 22px; font-size: 14px; }
.doc-card li { margin: 5px 0; }
.doc-card li.task-li { list-style: none; margin-left: -18px; }
.doc-card .task-box { display: inline-block; width: 18px; font-weight: 700; color: var(--teal); }
.doc-card li.task-done { color: var(--muted); }
.doc-card blockquote {
  margin: 12px 0; padding: 10px 14px; border-left: 3px solid var(--accent);
  background: var(--surface-soft); border-radius: 0 10px 10px 0; font-size: 13.5px;
}
.doc-card hr { border: 0; border-top: 1px solid var(--line); margin: 18px 0; }
.code-block { margin: 12px 0; border: 1px solid var(--line); border-radius: 10px; overflow: hidden; background: var(--surface-soft); }
.code-lang { font-size: 11px; font-weight: 700; color: var(--muted); padding: 4px 12px; border-bottom: 1px solid var(--line); text-transform: uppercase; font-family: var(--font-mono); }
.code-block pre { margin: 0; padding: 12px 14px; overflow-x: auto; font-size: 12.5px; line-height: 1.55; }
code { background: var(--code-bg); padding: 1px 5px; border-radius: 5px; font-size: 12.5px; font-family: var(--font-mono); }
.code-block pre code { background: transparent; padding: 0; }
.table-wrap { overflow-x: auto; margin: 10px 0; border: 1px solid var(--line); border-radius: 10px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }
th, td { border-bottom: 1px solid var(--line); padding: 9px 12px; text-align: left; vertical-align: top; }
tbody tr:last-child td { border-bottom: 0; }
tbody tr:hover { background: var(--surface-soft); }
th { background: var(--surface-soft); font-weight: 700; white-space: nowrap; font-size: 12px; color: var(--muted); }
.sec-h { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 14px; }
.sec-title { margin: 0; font-size: 17px; font-weight: 800; display: flex; align-items: center; gap: 9px; letter-spacing: -0.01em; }
.sec-num {
  background: var(--accent-soft); color: #92400E; border: 1px solid rgba(217,119,6,0.32);
  border-radius: 7px; padding: 2px 8px; font-size: 11.5px; font-family: var(--font-mono); font-variant-numeric: tabular-nums;
}
.verdict-box { border-radius: 14px; padding: 18px 22px; border: 1px solid var(--line); border-left: 5px solid var(--teal); margin-bottom: 20px; box-shadow: var(--shadow-sm); }
.verdict-ready { background: var(--green-soft); border-color: rgba(5,150,105,0.28); border-left-color: var(--green); }
.verdict-conditional { background: var(--accent-soft); border-color: rgba(217,119,6,0.3); border-left-color: var(--accent); }
.verdict-blocked { background: var(--red-soft); border-color: rgba(220,38,38,0.3); border-left-color: var(--red); }
.verdict-badge { display: inline-block; font-size: 12px; font-weight: 800; padding: 3px 10px; border-radius: 999px; background: var(--card); border: 1px solid currentColor; margin-bottom: 6px; }
.verdict-ready .verdict-badge { color: var(--green); }
.verdict-conditional .verdict-badge { color: #92400E; }
.verdict-blocked .verdict-badge { color: var(--red); }
.batch-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 14px; }
.batch-card { background: var(--surface-soft); border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px; }
.batch-card.batch-go { border-left: 4px solid var(--green); }
.batch-card.batch-wait { border-left: 4px solid var(--accent); }
.batch-card h4 { margin: 0 0 8px; font-size: 14px; }
.batch-card ul { margin: 0; padding-left: 18px; font-size: 13px; }
.batch-card li { margin: 4px 0; }
.dl-btn {
  display: inline-block; text-decoration: none; font-size: 12px; font-weight: 700;
  color: var(--ink); background: var(--surface-soft); border: 1px solid var(--border-strong);
  border-radius: 7px; padding: 4px 10px; white-space: nowrap; transition: border-color .15s, background .15s;
}
.dl-btn:hover { border-color: var(--accent); background: var(--accent-soft); }
.chk-progress { display: flex; align-items: center; gap: 12px; margin-bottom: 12px; padding: 9px 14px; border-radius: 10px; background: var(--surface-soft); border: 1px solid var(--line); font-size: 12.5px; }
.chk-prog-bar { flex: 1; height: 7px; border-radius: 999px; background: var(--line); overflow: hidden; }
.chk-prog-fill { height: 100%; width: 0%; background: linear-gradient(90deg, var(--teal), var(--green)); border-radius: 999px; transition: width .22s ease; }
.chk-prog-txt { font-weight: 700; font-variant-numeric: tabular-nums; color: var(--ink); white-space: nowrap; }
.chk-list { display: flex; flex-direction: column; gap: 8px; }
.chk-row { display: flex; align-items: center; gap: 10px; padding: 10px 14px; border: 1px solid var(--line); border-radius: 10px; cursor: pointer; background: var(--surface-soft); font-size: 13px; transition: border-color .15s, background .15s; }
.chk-row:hover { border-color: var(--border-strong); }
.chk-row.is-done { border-color: rgba(5,150,105,0.35); background: var(--green-soft); }
.chk-row.is-done span:last-child { color: var(--muted); text-decoration: line-through; }
.chk-gate { font-weight: 800; background: var(--ink); color: #FFF; padding: 2px 7px; border-radius: 6px; font-size: 11px; font-family: var(--font-mono); }
html[data-theme="dark"] .page-hero, html[data-theme="dark"] .doc-card, html[data-theme="dark"] .sec { border-color: var(--line); box-shadow: inset 0 1px 0 rgba(255,255,255,0.04), var(--shadow-sm); }
html[data-theme="dark"] .verdict-conditional .verdict-badge { color: #FCD34D; }
html[data-theme="dark"] .nav-back { border-color: var(--border-strong); color: var(--ink); }
html[data-theme="dark"] .nav-back:hover { border-color: var(--accent); color: #FCD34D; }
html[data-theme="dark"] .nav-pill.active { background: var(--teal); color: #0B1117; }
html[data-theme="dark"] .sec-num { background: var(--accent-soft); color: #FCD34D; border-color: rgba(245,158,11,0.35); }
.laser-kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 10px; margin-bottom: 12px; }
.laser-kpi { background: var(--surface-soft); border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; }
.laser-kpi-k { font-size: 11px; color: var(--muted); font-weight: 700; }
.laser-kpi-v { font-size: 14.5px; font-weight: 800; margin-top: 2px; color: var(--ink); font-variant-numeric: tabular-nums; }
.laser-legend { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 16px; background: var(--surface-soft); border: 1px solid var(--line); border-radius: 10px; padding: 8px 12px; font-size: 12px; margin-bottom: 14px; }
.laser-legend-lbl { font-weight: 800; color: var(--ink); }
.laser-dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; vertical-align: -1px; margin-right: 4px; }
.laser-sheets-wrap { display: flex; flex-direction: column; gap: 14px; }
.laser-sheet-card { border: 1px solid var(--line); border-radius: 12px; overflow: hidden; background: var(--card); }
.laser-sheet-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; padding: 10px 14px; background: var(--surface-soft); border-bottom: 1px solid var(--line); font-size: 13.5px; }
.laser-sheet-meta { font-size: 11.5px; color: var(--muted); margin-top: 2px; }
.laser-svg-stage { background: #FFFFFF; padding: 12px; text-align: center; overflow: auto; }
.laser-svg-stage svg { max-width: 100%; height: auto; display: inline-block; }
.laser-part-chips { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 9px 14px; border-top: 1px dashed var(--line); background: var(--surface-soft); }
.laser-chip { font-size: 11.5px; font-family: var(--font-mono); background: var(--card); border: 1px solid var(--line); border-radius: 6px; padding: 2px 8px; color: var(--ink); cursor: pointer; transition: border-color .15s, background .15s, color .15s; }
.laser-chip:hover { border-color: var(--accent); background: var(--accent-soft); }
.laser-chip.active { background: var(--teal); color: #FFFFFF; border-color: var(--teal); font-weight: 700; }
.laser-hint { margin-left: auto; font-size: 11.5px; color: var(--teal); font-weight: 700; }
.laser-subasm-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-bottom: 10px; }
.laser-subasm-pill { font-size: 11.5px; padding: 2px 9px; border-radius: 999px; border: 1px solid var(--line); background: var(--surface-soft); color: var(--ink); }
.laser-subasm-pill.ok { background: var(--green-soft); border-color: var(--green); color: #065F46; }
.laser-subasm-pill.split { background: var(--accent-soft); border-color: var(--accent); color: #92400E; }
.laser-svg-stage [data-panel] { cursor: pointer; transition: opacity .15s ease; }
.laser-svg-stage.has-laser-hl [data-panel] { opacity: 0.24; }
.laser-svg-stage [data-panel].laser-hl { opacity: 1 !important; filter: drop-shadow(0 0 1.4px rgba(15, 118, 110, 0.95)); }
.laser-svg-stage [data-panel].laser-hl path, .laser-svg-stage [data-panel].laser-hl circle, .laser-svg-stage [data-panel].laser-hl line, .laser-svg-stage [data-panel].laser-hl rect { stroke-width: 0.75 !important; }
html[data-theme="dark"] .chk-gate { background: var(--accent); color: #111827; }
html[data-theme="dark"] .dl-btn { border-color: var(--border-strong); }
html[data-theme="dark"] code { color: #FDE68A; }
html[data-theme="dark"] .laser-svg-stage { background: #FFFFFF; }
html[data-theme="dark"] .laser-chip.active { background: var(--teal); color: #0B1117; border-color: var(--teal); }
html[data-theme="dark"] .laser-subasm-pill.ok { color: var(--green); }
html[data-theme="dark"] .laser-subasm-pill.split { color: #FCD34D; }
.slice-summary-bar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 14px; padding: 10px 14px; margin-bottom: 12px; border: 1px solid var(--line); border-radius: 10px; background: var(--surface-soft); font-size: 13px; }
.slice-summary-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 14px; color: var(--ink); font-variant-numeric: tabular-nums; }
.slice-summary-meta span { color: var(--muted); }
.slice-pill { display: inline-flex; align-items: center; padding: 2px 9px; border-radius: 999px; font-size: 11.5px; font-weight: 600; }
.slice-pill-cli { background: rgba(16,185,129,.14); color: #047857; border: 1px solid rgba(16,185,129,.35); }
.slice-pill-e2 { background: rgba(245,158,11,.14); color: #B45309; border: 1px solid rgba(245,158,11,.35); }
.slice-sup-warn { display: inline-block; margin-left: 6px; padding: 1px 6px; border-radius: 999px; font-size: 11px; font-weight: 600; background: rgba(245,158,11,.16); color: #B45309; }
.slice-total-row td { font-weight: 700; border-top: 2px solid var(--line); background: rgba(128,128,128,.06); }
html[data-theme="dark"] .slice-pill-cli { background: rgba(16,185,129,.2); color: #6EE7B7; border-color: rgba(16,185,129,.4); }
html[data-theme="dark"] .slice-pill-e2 { background: rgba(245,158,11,.2); color: #FCD34D; border-color: rgba(245,158,11,.4); }
html[data-theme="dark"] .slice-sup-warn { background: rgba(245,158,11,.22); color: #FCD34D; }
html[data-theme="dark"] .slice-total-row td { background: rgba(255,255,255,.04); }
.printer-wb { border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px; margin-bottom: 16px; background: var(--surface-soft); }
.printer-wb-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 14px; margin-bottom: 10px; }
.printer-wb-meta { display: flex; flex-wrap: wrap; gap: 6px 10px; font-size: 12px; color: var(--muted); }
.printer-wb-pill { display: inline-flex; align-items: center; gap: 4px; padding: 2px 9px; border-radius: 999px; font-size: 11.5px; font-weight: 700; background: var(--card); border: 1px solid var(--line); color: var(--ink); }
.spool-rack { display: flex; flex-wrap: wrap; gap: 8px; margin: 10px 0 12px; }
.spool-chip { display: inline-flex; align-items: center; gap: 7px; padding: 5px 10px; border-radius: 10px; border: 1px solid var(--line); background: var(--card); font-size: 12px; }
.spool-dot { display: inline-block; width: 13px; height: 13px; border-radius: 50%; border: 1.5px solid rgba(24,24,27,0.35); flex-shrink: 0; }
.spool-slot-num { font-weight: 800; font-size: 11px; color: var(--muted); font-family: var(--font-mono); }
.spool-tag { font-size: 10.5px; padding: 1px 6px; border-radius: 999px; background: var(--accent-soft); color: #92400E; font-weight: 700; }
.plate-slot-dots { display: inline-flex; align-items: center; gap: 4px; vertical-align: middle; }
.dfm-tip-box { margin-top: 10px; padding: 10px 14px; border-left: 3px solid var(--teal); border-radius: 0 8px 8px 0; background: var(--card); font-size: 12.5px; }
.dfm-tip-box ul { margin: 4px 0 0; padding-left: 18px; }
html[data-theme="dark"] .spool-tag { color: #FCD34D; }
html[data-theme="dark"] .spool-dot { border-color: rgba(255,255,255,0.4); }
@media print { #fabThemeBtn, #fabLangBar, .topbar { display: none !important; } .wrap { max-width: 100%; padding: 0; } }
"""

SUBPAGE_THEME_JS = """
<script>
(function initSubpageTheme() {
  const btn = document.getElementById('fabThemeBtn');
  if (!btn) return;
  function applyTheme(t) {
    const isDk = t === 'dark';
    document.documentElement.dataset.theme = isDk ? 'dark' : 'light';
    btn.textContent = isDk ? '☀ 浅色' : '🌙 暗房';
    try { localStorage.setItem('fab_theme', t); } catch (e) {}
  }
  btn.onclick = () => applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
  const q = new URLSearchParams(window.location.search).get('theme');
  let savedT = null;
  try { savedT = localStorage.getItem('fab_theme'); } catch (e) {}
  if (q === 'dark' || (!q && savedT === 'dark')) applyTheme('dark');
})();
</script>
"""


def render_subpage_shell(
    *,
    page_title: str,
    project_title: str,
    version: str,
    subtitle: str,
    index_href: str,
    nav_items: list[tuple[str, str, bool]],
    body_html: str,
    toc_html: str = "",
    extra_js: str = "",
    lang: str = "zh-CN",
) -> str:
    """Wrap subpage content in the shared offline Cockpit v1.5 chrome."""
    pills = "".join(
        f'<a class="nav-pill{" active" if is_cur else ""}" href="{html.escape(href)}">{html.escape(lbl)}</a>'
        for lbl, href, is_cur in nav_items
    )
    return f"""<!DOCTYPE html>
<!-- fab-cockpit-subpage:v1.5 -->
<html lang="{html.escape(lang)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(page_title)} · {html.escape(project_title)}</title>
<style>{SUBPAGE_SHARED_CSS}</style>
</head>
<body>
<button id="fabThemeBtn" type="button" title="切换浅色图纸 / 深色暗房模式">🌙 暗房</button>
<header class="topbar">
  <a class="nav-back" href="{html.escape(index_href)}">← 返回驾驶舱主页</a>
  <nav class="nav-pills" aria-label="Companion Pages">{pills}</nav>
</header>
<main class="wrap">
  <section class="page-hero">
    <div class="kicker">{html.escape(project_title)} ({html.escape(version)}) · 独立离线工程子页</div>
    <h1>{html.escape(page_title)}</h1>
    <p class="sub">{html.escape(subtitle)}</p>
    {toc_html}
  </section>
  {body_html}
</main>
{SUBPAGE_THEME_JS}
{extra_js}
</body>
</html>
"""


def build_markdown_subpage_html(
    *,
    doc_label: str,
    src_display_path: str,
    md_text: str,
    project_title: str,
    version: str,
    index_href: str,
    nav_items: list[tuple[str, str, bool]],
    doc_href_map: dict[str, str],
    lang: str = "zh-CN",
) -> str:
    """Compile a Markdown file into a standalone styled offline HTML page."""
    body_md, toc = render_markdown(md_text, doc_href_map=doc_href_map)
    toc_html = ""
    if toc:
        links = "".join(f'<a href="#{hid}">{html.escape(t)}</a>' for _, hid, t in toc[:14])
        toc_html = f'<div class="toc-bar" aria-label="Table of Contents">{links}</div>'
    return render_subpage_shell(
        page_title=doc_label,
        project_title=project_title,
        version=version,
        subtitle=f"源文件相对路径：{src_display_path} · 已由驾驶舱编译器转为离线阅读页面",
        index_href=index_href,
        nav_items=nav_items,
        body_html=f'<article class="doc-card">{body_md}</article>',
        toc_html=toc_html,
        lang=lang,
    )


def _render_multicolor_3mf_workbench_html(
    manifest: dict[str, Any],
    mplan: dict[str, Any],
) -> str:
    """Render Stage 5 Printer Profile, AMS/Toolchanger Spool Rack & .3mf Plate Workbench."""
    raw_prof = manifest.get("printer_profile") if isinstance(manifest.get("printer_profile"), dict) else {}
    raw_plates = mplan.get("print_plates") if isinstance(mplan.get("print_plates"), list) else (
        manifest.get("print_plates") if isinstance(manifest.get("print_plates"), list) else []
    )
    if not raw_prof and not raw_plates:
        return ""

    preset_key = str(raw_prof.get("preset") or raw_prof.get("printer_preset") or "").strip()
    resolved_prof = None
    if preset_key:
        repo_root = Path(__file__).resolve().parents[2]
        tools_dir = str(repo_root / "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        try:
            from fab_cad.export_multicolor_3mf import get_printer_profile as _get_pp
            resolved_prof = _get_pp(preset_key)
        except Exception:
            resolved_prof = None

    model_name = str(
        raw_prof.get("printer_model")
        or (resolved_prof.printer_model if resolved_prof else "")
        or preset_key
        or "FDM 3D 打印机"
    )
    bed_xyz = raw_prof.get("bed_xyz_mm") or (list(resolved_prof.bed_xyz_mm) if resolved_prof else None)
    bed_str = (
        f"{float(bed_xyz[0]):.0f}×{float(bed_xyz[1]):.0f}×{float(bed_xyz[2]):.0f} mm"
        if isinstance(bed_xyz, (list, tuple)) and len(bed_xyz) == 3
        else "—"
    )
    cap = str(raw_prof.get("multicolor_capability") or (resolved_prof.multicolor_capability if resolved_prof else ""))
    max_slots = raw_prof.get("max_slots") or (resolved_prof.max_slots if resolved_prof else None)
    dialect = str(raw_prof.get("three_mf_dialect") or (resolved_prof.three_mf_dialect if resolved_prof else "bambu_bbs"))
    pause_code = str(raw_prof.get("pause_gcode") or (resolved_prof.pause_gcode if resolved_prof else "M400 U1"))
    strategy = str(raw_prof.get("strategy") or "")
    exclusion_note = str(raw_prof.get("exclusion_note") or (resolved_prof.exclusion_note if resolved_prof else ""))

    raw_spools = raw_prof.get("spools") if isinstance(raw_prof.get("spools"), list) else []
    spools: list[dict[str, Any]] = []
    for idx, sp in enumerate(raw_spools, start=1):
        if isinstance(sp, dict):
            spools.append({
                "slot": int(sp.get("slot", idx)),
                "name": str(sp.get("name") or f"Slot {idx}"),
                "material": str(sp.get("material") or "PLA").upper(),
                "color_hex": str(sp.get("color_hex") or sp.get("color") or "#CCCCCC"),
                "opacity": str(sp.get("opacity") or "opaque").lower(),
            })
    if not spools and resolved_prof is not None and raw_plates:
        for sp in resolved_prof.spools:
            spools.append({
                "slot": sp.slot,
                "name": sp.name or f"Slot {sp.slot}",
                "material": sp.material.upper(),
                "color_hex": sp.normalized_hex(),
                "opacity": sp.opacity.lower(),
            })

    spool_by_num = {int(sp["slot"]): sp for sp in spools}
    has_translucent = any(sp.get("opacity") in ("translucent", "transparent") for sp in spools)

    meta_pills = [f'<span class="printer-wb-pill">🖨️ {html.escape(model_name)}</span>']
    if bed_str != "—":
        meta_pills.append(f'<span class="printer-wb-pill">热床 {html.escape(bed_str)}</span>')
    if cap:
        slot_txt = f" · {int(max_slots)} 槽上限" if max_slots else ""
        meta_pills.append(f'<span class="printer-wb-pill">多色 {html.escape(cap)}{html.escape(slot_txt)}</span>')
    meta_pills.append(f'<span class="printer-wb-pill">.3mf 方言 <code>{html.escape(dialect)}</code></span>')
    meta_pills.append(f'<span class="printer-wb-pill">暂停码 <code>{html.escape(pause_code)}</code></span>')
    if strategy:
        meta_pills.append(f'<span class="printer-wb-pill">工艺路线 {html.escape(strategy)}</span>')

    spool_rack_html = ""
    if spools:
        chips = []
        for sp in sorted(spools, key=lambda x: x["slot"]):
            hex_c = html.escape(str(sp["color_hex"]))
            op_badge = '<span class="spool-tag">半透明</span>' if sp["opacity"] in ("translucent", "transparent") else ""
            chips.append(
                f'<div class="spool-chip" data-spool-slot="{sp["slot"]}">'
                f'<span class="spool-slot-num">#{sp["slot"]}</span>'
                f'<span class="spool-dot" style="background:{hex_c};"></span>'
                f'<strong>{html.escape(sp["name"])}</strong>'
                f'<span style="color:var(--muted);">{html.escape(sp["material"])}</span>'
                f'{op_badge}</div>'
            )
        spool_rack_html = '<div class="spool-rack">' + "".join(chips) + "</div>"

    plates_html = ""
    if raw_plates:
        p_rows = []
        for idx, pl in enumerate(raw_plates, start=1):
            if not isinstance(pl, dict):
                continue
            p_num = pl.get("plate", idx)
            p_name = str(pl.get("name") or f"Plate {p_num}")
            p_strat = str(pl.get("strategy") or strategy or "")
            p_file = str(pl.get("file_3mf") or pl.get("href") or "")
            slots_used = pl.get("slots_used") if isinstance(pl.get("slots_used"), list) else []
            dot_bits = []
            for sl in slots_used:
                sp = spool_by_num.get(int(sl)) if isinstance(sl, (int, float, str)) and str(sl).isdigit() else None
                c_hex = sp["color_hex"] if sp else "#94A3B8"
                lbl = f"#{sl} {sp['name']}" if sp else f"#{sl}"
                dot_bits.append(
                    f'<span class="spool-dot" style="background:{html.escape(str(c_hex))};" title="{html.escape(lbl)}"></span>'
                )
            slots_cell = f'<span class="plate-slot-dots">{"".join(dot_bits)}</span>' if dot_bits else "—"
            fg = pl.get("filament_g")
            pw = pl.get("purge_waste_g")
            sw = pl.get("swaps")
            metric_bits = []
            if isinstance(fg, (int, float)):
                metric_bits.append(f"主料 {float(fg):.1f} g")
            if isinstance(pw, (int, float)):
                metric_bits.append(f"冲刷 {float(pw):.1f} g")
            if isinstance(sw, (int, float)):
                metric_bits.append(f"{int(sw)} 次换色")
            t_str = str(pl.get("print_time") or "—")
            seq = str(pl.get("first_layer_sequence") or "")
            note = str(pl.get("note") or "")
            tip_html = ""
            if seq:
                tip_html += f"<div><strong>首层顺序：</strong>{html.escape(seq)}</div>"
            if note:
                tip_html += f"<div style='color:var(--muted);'>{html.escape(note)}</div>"
            dl_btn = f'<a class="dl-btn" href="{html.escape(p_file)}" download>下载 .3mf</a>' if p_file else "—"
            strat_sub = f"<div style='font-size:11.5px;color:var(--muted);'>{html.escape(p_strat)}</div>" if p_strat else ""
            p_rows.append(
                "<tr>"
                f"<td><strong>Plate {html.escape(str(p_num))}｜{html.escape(p_name)}</strong>{strat_sub}</td>"
                f"<td>{slots_cell}</td>"
                f"<td>{html.escape(' · '.join(metric_bits) or '—')}</td>"
                f"<td>{html.escape(t_str)}</td>"
                f"<td>{tip_html or '—'}</td>"
                f"<td>{dl_btn}</td>"
                "</tr>"
            )
        plates_html = (
            '<div class="table-wrap"><table class="plate-table">'
            '<thead><tr><th>盘面与工艺</th><th>料槽</th><th>耗材 / 换色</th><th>预计耗时</th><th>切片与首层要点</th><th>.3mf 装配体</th></tr></thead>'
            f'<tbody>{"".join(p_rows)}</tbody></table></div>'
        )

    tips: list[str] = [str(x) for x in (raw_prof.get("dfm_checklist") or []) if str(x).strip()]
    if has_translucent and not any("infill" in t.lower() or "填充" in t for t in tips):
        tips.append("检测到半透明料槽：切片时务必关闭 'Flush into objects\' infill'，并设首层浅色/半透明色先打、黑色最后打防串色。")
    if exclusion_note:
        tips.append(f"机型说明（{model_name}）：{exclusion_note}")
    tips_html = ""
    if tips:
        tips_li = "".join(f"<li>{html.escape(t)}</li>" for t in tips)
        tips_html = f'<div class="dfm-tip-box"><strong>多色切片与上机核对清单（双击 .3mf 直接在切片器打开）：</strong><ul>{tips_li}</ul></div>'

    return (
        '<div class="printer-wb" data-workbench="multicolor-3mf">'
        '<div class="printer-wb-head">'
        '<strong>🎨 目标打印机画像与 .3mf 多色按盘工作台</strong>'
        f'<div class="printer-wb-meta">{"".join(meta_pills)}</div>'
        '</div>'
        f'{spool_rack_html}'
        f'{plates_html}'
        f'{tips_html}'
        '</div>'
    )


def build_manufacturing_plan_html(
    *,
    project_title: str,
    version: str,
    manifest: dict[str, Any],
    readiness: dict[str, Any],
    parts_payload: list[dict[str, Any]],
    pcb_boards: list[dict[str, Any]],
    bom_hdr: list[str],
    bom_rows: list[list[str]],
    hardware_items: list[dict[str, Any]],
    assembly_steps: list[dict[str, Any]],
    checklist: list[dict[str, Any]],
    storage_key: str,
    index_href: str,
    nav_items: list[tuple[str, str, bool]],
    firmware_doc_href: str = "",
    project_process: str = "fdm_3d_print",
    laser_sheets: list[dict[str, Any]] | None = None,
    nesting_plans: list[dict[str, Any]] | None = None,
    slice_estimates: dict[str, Any] | None = None,
    lang: str = "zh-CN",
) -> str:
    """Compile the standalone Manufacturing Plan & Fabrication Playbook (`manufacturing.html`)."""
    mplan = manifest.get("manufacturing_plan") if isinstance(manifest.get("manufacturing_plan"), dict) else {}
    msum = manifest.get("maker_summary") if isinstance(manifest.get("maker_summary"), dict) else {}
    is_laser = project_process == "laser_cut"
    is_hybrid = project_process == "hybrid"
    hardware_mode = str(manifest.get("hardware_mode") or "").strip().lower()
    is_cots_modular = hardware_mode == "cots-modular"
    equip_default = (
        "激光切割机（300×200mm / 600×400mm）"
        if is_laser
        else (
            "激光切割机 / FDM 3D 打印"
            if is_hybrid
            else ("FDM 3D 打印 / 免焊 Grove 模块接线（0 焊接）" if is_cots_modular else "FDM 3D 打印 / 2 层 PCB 打样")
        )
    )

    # 1. Verdict & Batch Roadmap
    v_cls = f"verdict-{readiness['status']}"
    go_items = "".join(f"<li>{html.escape(x)}</li>" for x in readiness["can_start_now"]) or "<li>请先清零阻塞项后启动制造。</li>"
    wait_items = "".join(f"<li>{html.escape(x)}</li>" for x in readiness["gated_items"]) or "<li>无待核验阻塞项，可一次性全量启动。</li>"
    sec1_html = f"""
    <section class="verdict-box {v_cls}">
      <span class="verdict-badge">{html.escape(readiness['badge'])}</span>
      <h2 style="margin:4px 0 6px;font-size:19px;">{html.escape(readiness['headline'])}</h2>
      <p style="margin:0;font-size:13.5px;">{html.escape(readiness['summary'])}</p>
    </section>
    <section class="sec">
      <div class="sec-h">
        <h2 class="sec-title"><span class="sec-num">01</span> 分批启动路线图</h2>
        <span style="font-size:12px;color:var(--muted);">设备需求：{html.escape(' · '.join(str(x) for x in msum.get('equipment', [])) or equip_default)}</span>
      </div>
      <div class="batch-grid">
        <div class="batch-card batch-go">
          <h4>✅ 批次 A｜现在即可启动</h4>
          <ul>{go_items}</ul>
        </div>
        <div class="batch-card batch-wait">
          <h4>⏳ 批次 B｜需等实物核验 / 采购后定稿</h4>
          <ul>{wait_items}</ul>
        </div>
      </div>
    </section>
    """

    # 2. Primary Fabrication Section: Laser Cutting / Hybrid / 3D Printing
    laser_sec_html = ""
    if laser_sheets:
        laser_sec_html = render_laser_cutting_section_html(
            laser_sheets,
            nesting_plans or [],
            manifest,
            sec_num="02" if is_laser else "02A",
            include_job_card=True,
        )

    if is_laser:
        sec2_html = laser_sec_html or (
            '<section class="sec"><div class="sec-h">'
            '<h2 class="sec-title"><span class="sec-num">02</span> 激光切割工艺卡与拼板方案</h2></div>'
            '<p style="color:var(--muted);font-size:13px;">当前阶段尚未生成 1:1 分色激光切割 SVG。</p></section>'
        )
    else:
        printable_parts = [p for p in parts_payload if not _is_pcb_reference_part(p) and not _is_laser_part(p)]
        custom_print_jobs = mplan.get("print_jobs") if isinstance(mplan.get("print_jobs"), list) else []

        s_parts_raw = [sp for sp in (slice_estimates.get("parts") or []) if isinstance(sp, dict)] if isinstance(slice_estimates, dict) else []
        has_slice = isinstance(slice_estimates, dict) and (
            len(s_parts_raw) > 0
            or slice_estimates.get("total_filament_g") is not None
            or bool(slice_estimates.get("total_time_str"))
        )
        slice_by_file: dict[str, dict[str, Any]] = {}
        for sp in s_parts_raw:
            fname = str(sp.get("file", "")).replace("\\", "/").rsplit("/", 1)[-1].lower()
            if fname:
                slice_by_file[fname] = sp

        def _slice_cell(stl_path: str) -> str:
            fname = str(stl_path).replace("\\", "/").rsplit("/", 1)[-1].lower()
            sp = slice_by_file.get(fname)
            if not sp:
                return '<span style="color:var(--muted);">—</span>'
            fg = sp.get("filament_g")
            fg_s = f"{float(fg):.1f} g" if isinstance(fg, (int, float)) else "—"
            t_s = html.escape(str(sp.get("time_str") or "—"))
            sub_bits: list[str] = []
            lc = sp.get("layer_count")
            if isinstance(lc, (int, float)) and int(lc) > 0:
                sub_bits.append(f"{int(lc)} 层")
            sup_html = '<span class="slice-sup-warn">⚠️ 需支撑</span>' if sp.get("support_detected") else ""
            sub_line = f"<div style='font-size:11.5px;color:var(--muted);'>{' · '.join(sub_bits)}{sup_html}</div>" if (sub_bits or sup_html) else ""
            return f"<strong>{fg_s}</strong> · {t_s}{sub_line}"

        slice_bar_html = ""
        tot_fg_s = "—"
        tot_time_s = "—"
        if has_slice and slice_estimates:
            s_src = str(slice_estimates.get("source", "")).strip().lower()
            s_flv = str(slice_estimates.get("slicer_flavor", "")).strip().lower()
            flv_map = {"orca": "OrcaSlicer", "bambu": "Bambu Studio", "prusa": "PrusaSlicer"}
            flv_lbl = flv_map.get(s_flv, s_flv.upper() if s_flv and s_flv != "none" else "")
            if s_src == "slicer_cli":
                s_pill_lbl = f"slicer_cli · {flv_lbl} 真实切片" if flv_lbl else "slicer_cli 真实切片"
                s_pill_cls = "slice-pill-cli"
            elif s_src == "mixed":
                s_pill_lbl = "混合估算（部分 slicer_cli / 部分 E2 回退）"
                s_pill_cls = "slice-pill-e2"
            else:
                s_pill_lbl = "E2 几何回退估算（geometry_fallback_e2）"
                s_pill_cls = "slice-pill-e2"
            tot_fg = slice_estimates.get("total_filament_g")
            tot_fg_s = f"{float(tot_fg):.1f} g" if isinstance(tot_fg, (int, float)) else "—"
            tot_time_s = str(slice_estimates.get("total_time_str") or "—")
            s_mat = str(slice_estimates.get("material", "")).strip().upper() or "—"
            s_inf = slice_estimates.get("infill_pct")
            s_lh = slice_estimates.get("layer_height_mm")
            param_bits = [html.escape(s_mat)]
            if isinstance(s_inf, (int, float)):
                param_bits.append(f"{int(s_inf)}% 填充")
            if isinstance(s_lh, (int, float)):
                param_bits.append(f"{float(s_lh):.2f} mm 层高")
            slice_bar_html = (
                '<div class="slice-summary-bar">'
                '<div class="slice-summary-meta">'
                f'<div><span>总估算耗材：</span><strong>{tot_fg_s}</strong></div>'
                f'<div><span>总预计耗时：</span><strong>{html.escape(tot_time_s)}</strong></div>'
                f'<div><span>基准参数：</span>{" · ".join(param_bits)}</div>'
                '</div>'
                f'<span class="slice-pill {s_pill_cls}">{html.escape(s_pill_lbl)}</span>'
                '</div>'
            )

        print_rows_html = []
        if custom_print_jobs:
            for j in custom_print_jobs:
                s_td = f"<td>{_slice_cell(str(j.get('stl', '')))}</td>" if has_slice else ""
                print_rows_html.append(
                    "<tr>"
                    f"<td><strong>{html.escape(str(j.get('name', '')))}</strong></td>"
                    f"<td><code>{html.escape(str(j.get('stl', '')))}</code></td>"
                    f"<td>{html.escape(str(j.get('material', 'PLA / PETG')))}</td>"
                    f"<td>{html.escape(str(j.get('orientation', '底面平放')))}</td>"
                    f"<td>{html.escape(str(j.get('settings', '0.2mm 层高 · 3 墙 · 15–20% 填充')))}</td>"
                    f"<td>{html.escape(str(j.get('qty', 1)))}</td>"
                    f"{s_td}"
                    "</tr>"
                )
            if has_slice and print_rows_html:
                print_rows_html.append(
                    '<tr class="slice-total-row">'
                    f'<td colspan="6">合计估算（共 {len(custom_print_jobs)} 项）</td>'
                    f'<td>{tot_fg_s} · {html.escape(tot_time_s)}</td>'
                    '</tr>'
                )
        else:
            for p in printable_parts:
                b = p["bbox"]
                dims = f"{b[1]-b[0]:.1f}×{b[3]-b[2]:.1f}×{b[5]-b[4]:.1f} mm"
                s_td = f"<td>{_slice_cell(str(p.get('href', '')))}</td>" if has_slice else ""
                print_rows_html.append(
                    "<tr>"
                    f"<td><strong>{html.escape(str(p['name']))}</strong><div style='font-size:11.5px;color:var(--muted);'>{dims}</div></td>"
                    f"<td><code>{html.escape(str(p['href']))}</code></td>"
                    f"<td>{html.escape(str(p.get('process', 'FDM PLA')))}</td>"
                    f"<td>{html.escape(str(p.get('note') or '默认平放，按 DFM 无悬空打印'))}</td>"
                    f"<td>×{html.escape(str(p.get('qty', 1)))}</td>"
                    f"{s_td}"
                    f'<td><a class="dl-btn" href="{html.escape(str(p["href"]))}" download>下载 STL</a></td>'
                    "</tr>"
                )
            if has_slice and print_rows_html:
                print_rows_html.append(
                    '<tr class="slice-total-row">'
                    f'<td colspan="5">合计估算（共 {len(printable_parts)} 件）</td>'
                    f'<td>{tot_fg_s} · {html.escape(tot_time_s)}</td>'
                    '<td>—</td>'
                    '</tr>'
                )
        if custom_print_jobs:
            s_th = "<th>切片估算（耗材/耗时）</th>" if has_slice else ""
            print_thead = f"<tr><th>零件</th><th>STL 路径</th><th>材料/颜色</th><th>摆放朝向</th><th>切片参数</th><th>数量</th>{s_th}</tr>"
        else:
            s_th = "<th>切片估算（耗材/耗时）</th>" if has_slice else ""
            print_thead = f"<tr><th>零件与尺寸</th><th>STL 相对路径</th><th>材料/工艺</th><th>打印说明</th><th>数量</th>{s_th}<th>文件</th></tr>"
        sec2_num = "02B" if laser_sec_html else "02"
        wb_3mf_html = _render_multicolor_3mf_workbench_html(manifest, mplan)
        fdm_sec_html = f"""
        <section class="sec">
          <div class="sec-h">
            <h2 class="sec-title"><span class="sec-num">{sec2_num}</span> 3D 打印工艺卡（仅含可打印件 · 已隔离参考模型）</h2>
            <span style="font-size:12px;color:var(--muted);">共 {len(custom_print_jobs) or len(printable_parts)} 件可打印 STL</span>
          </div>
          {wb_3mf_html}
          {slice_bar_html}
          {f'<div class="table-wrap"><table><thead>{print_thead}</thead><tbody>{"".join(print_rows_html)}</tbody></table></div>' if print_rows_html else '<p style="color:var(--muted);font-size:13px;">当前阶段尚未生成可打印 STL。</p>'}
        </section>
        """
        sec2_html = laser_sec_html + fdm_sec_html

    # 3. PCB Ordering Spec Cards (trimmed automatically for cots-modular unless explicit pcb_orders provided)
    custom_pcb_orders = mplan.get("pcb_orders") if isinstance(mplan.get("pcb_orders"), list) else []
    if is_cots_modular and not custom_pcb_orders:
        sec3_html = """
    <section class="sec" data-hardware-mode="cots-modular">
      <div class="sec-h">
        <h2 class="sec-title"><span class="sec-num">03</span> 电子硬件路线 · 免焊积木版（cots-modular）</h2>
        <span style="font-size:12px;color:var(--muted);">0 焊接 · 免打板 · 即插即用</span>
      </div>
      <div class="doc-card" style="margin:0;padding:12px 16px;font-size:13.5px;">
        <strong>无需下单 Gerber / SMT 打板：</strong>本项目采用 <code>cots-modular</code> 免焊积木硬件路线，全部电子功能由现成模块化开发板与 Grove / 标准接插件模块组成。请直接按下方第 04 节 1:1 BOM 备料并按接线图直插装配。
      </div>
    </section>
    """
    else:
        pcb_rows_html = []
        if custom_pcb_orders:
            for o in custom_pcb_orders:
                gz = str(o.get("gerber_zip", ""))
                dl = f'<a class="dl-btn" href="{html.escape(gz)}" download>下载 Gerber</a>' if gz else "—"
                pcb_rows_html.append(
                    "<tr>"
                    f"<td><strong>{html.escape(str(o.get('name', '')))}</strong></td>"
                    f"<td>{html.escape(str(o.get('spec', '2 层 · 1.6mm · 1oz · FR-4')))}</td>"
                    f"<td>{html.escape(str(o.get('qty', '5 片（板厂起订）')))}</td>"
                    f"<td><code>{html.escape(gz or '—')}</code></td>"
                    f"<td>{dl}</td>"
                    "</tr>"
                )
        else:
            for b in pcb_boards:
                braw = b.get("raw", {}) if isinstance(b.get("raw"), dict) else {}
                gz = str(braw.get("gerber_zip", "") or manifest.get("pcb", {}).get("gerber_zip", ""))
                dl = f'<a class="dl-btn" href="{html.escape(gz)}" download>下载 Gerber</a>' if gz else "—"
                pcb_rows_html.append(
                    "<tr>"
                    f"<td><strong>{html.escape(str(b.get('name') or '主控 PCB'))}</strong></td>"
                    f"<td>{html.escape(str(b.get('desc') or '2 层 FR-4 · 1.6mm · 1oz 铜厚 · 喷锡/沉金'))}</td>"
                    f"<td>5 片（板厂起订）</td>"
                    f"<td><code>{html.escape(gz or '—')}</code></td>"
                    f"<td>{dl}</td>"
                    "</tr>"
                )
        sec3_html = f"""
    <section class="sec">
      <div class="sec-h">
        <h2 class="sec-title"><span class="sec-num">03</span> PCB 制板下单参数卡</h2>
        <span style="font-size:12px;color:var(--muted);">上传 Gerber ZIP 至嘉立创 / PCB 板厂即可打样</span>
      </div>
      {f'<div class="table-wrap"><table><thead><tr><th>板卡名称</th><th>工艺规格</th><th>建议数量</th><th>Gerber 相对路径</th><th>下载</th></tr></thead><tbody>{"".join(pcb_rows_html)}</tbody></table></div>' if pcb_rows_html else '<p style="color:var(--muted);font-size:13px;">当前项目无自制 PCB 制板任务。</p>'}
    </section>
    """

    # 4. Procurement & BOM Overview
    if bom_hdr and bom_rows:
        bom_thead = "".join(f"<th>{html.escape(c)}</th>" for c in bom_hdr)
        bom_tbody = "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in r) + "</tr>" for r in bom_rows)
        proc_body = f'<div class="table-wrap"><table><thead><tr>{bom_thead}</tr></thead><tbody>{bom_tbody}</tbody></table></div>'
    elif hardware_items:
        hw_rows = "".join(
            f"<tr><td><strong>{html.escape(str(h.get('name','')))}</strong></td>"
            f"<td>{html.escape(str(h.get('spec','')))}</td>"
            f"<td>×{html.escape(str(h.get('qty',1)))}</td>"
            f"<td>{html.escape(str(h.get('category','')))}</td></tr>"
            for h in hardware_items
        )
        proc_body = f'<div class="table-wrap"><table><thead><tr><th>物料</th><th>规格</th><th>数量</th><th>分类</th></tr></thead><tbody>{hw_rows}</tbody></table></div>'
    else:
        proc_body = '<p style="color:var(--muted);font-size:13px;">暂无 BOM 数据。</p>'

    sec4_html = f"""
    <section class="sec">
      <div class="sec-h">
        <h2 class="sec-title"><span class="sec-num">04</span> 采购与备料清单（1:1 BOM）</h2>
        <span style="font-size:12px;color:var(--muted);">按清单备齐外购电子料、接插件、紧固件与耗材</span>
      </div>
      {proc_body}
    </section>
    """

    # 5. Soldering, Flashing & Safe Bring-up (or Solderless Grove/COTS bring-up for cots-modular)
    bringup_steps = mplan.get("bringup_steps") if isinstance(mplan.get("bringup_steps"), list) else []
    use_solderless_bringup = is_cots_modular and not bringup_steps
    if not bringup_steps:
        if is_cots_modular:
            bringup_steps = [
                "核对所有 COTS / Grove 模块 SKU 与供电电压（3.3V / 5V），确认防呆卡扣方向与端口标签一一对应。",
                "在断电状态下按接线图依次插接 Grove 线缆与传感器模块（全程 0 焊接），轻拉确认卡扣锁紧无松动。",
                "通过 USB-C 连接电脑，使用 Arduino IDE / PlatformIO / MicroPython 烧录固件并确认电源指示灯正常点亮。",
                "打开串口监视器执行最小功能自检（I2C 扫描、传感器读数与执行器响应），验证全部外设在线。",
            ]
        else:
            bringup_steps = [
                "空板目检与万用表蜂鸣档测 5V / 3V3 与 GND 间无短路，再开始焊接。",
                "先焊低矮贴片/电阻/电容，再焊排母、接插件与开发板/编码器；焊后复测电源对地阻值。",
                "首次上电务必使用带限流保护的 5V 电源或 USB 电流表，确认静态电流正常、无器件异常发热。",
                "通过 USB-C 编译并烧录固件，按串口日志与最小功能测试逐项验证输入输出。",
            ]
    sec5_title = "模块接线、USB-C 烧录与上电自检" if use_solderless_bringup else "焊接、烧录与首次限流通电顺序"
    fw_btn = (
        f'<a class="dl-btn" href="{html.escape(firmware_doc_href)}">打开固件烧录指引 →</a>'
        if firmware_doc_href
        else ""
    )
    bringup_ol = "<ol>" + "".join(f"<li>{html.escape(str(s))}</li>" for s in bringup_steps) + "</ol>"
    sec5_html = f"""
    <section class="sec">
      <div class="sec-h">
        <h2 class="sec-title"><span class="sec-num">05</span> {sec5_title}</h2>
        {fw_btn}
      </div>
      <div class="doc-card" style="border:0;padding:0;margin:0;box-shadow:none;">{bringup_ol}</div>
    </section>
    """

    # 6. Assembly & G1-G5 Checklist (synced with homepage localStorage)
    asm_html = ""
    if assembly_steps:
        asm_rows = "".join(
            f"<li><strong>第 {html.escape(str(st.get('step', idx + 1)))} 步｜{html.escape(str(st.get('title', '')))}</strong>"
            f"：{html.escape(str(st.get('desc', '')))}</li>"
            for idx, st in enumerate(assembly_steps)
        )
        asm_html = f'<div class="doc-card" style="border:0;padding:0;margin:0 0 14px;box-shadow:none;"><ol>{asm_rows}</ol></div>'
    chk_html = "".join(
        f'<label class="chk-row"><input type="checkbox" data-chk="{i}">'
        f'<span class="chk-gate">{html.escape(str(c.get("gate", f"G{i+1}")))}</span>'
        f'<span>{html.escape(str(c.get("item", "")))}</span></label>'
        for i, c in enumerate(checklist)
    )
    chk_total = len(checklist)
    sec6_html = f"""
    <section class="sec">
      <div class="sec-h">
        <h2 class="sec-title"><span class="sec-num">06</span> 总装顺序与 G1–G5 现场验收闭环</h2>
        <span style="font-size:12px;color:var(--muted);">勾选进度与驾驶舱主页自动同步</span>
      </div>
      {asm_html}
      <div class="chk-progress">
        <span class="chk-prog-txt" id="chkProgTxt">验收进度 0 / {chk_total} (0%)</span>
        <div class="chk-prog-bar"><div class="chk-prog-fill" id="chkProgFill"></div></div>
      </div>
      <div class="chk-list">{chk_html}</div>
    </section>
    """

    chk_js = f"""
<script>
(function syncChecklist() {{
  const key = {json.dumps(storage_key)};
  const saved = JSON.parse(localStorage.getItem(key) || '{{}}');
  const boxes = Array.from(document.querySelectorAll('[data-chk]'));
  const txt = document.getElementById('chkProgTxt');
  const fill = document.getElementById('chkProgFill');
  function refreshProg() {{
    const done = boxes.filter(b => b.checked).length;
    const total = boxes.length;
    const pct = total ? Math.round((done / total) * 100) : 0;
    if (txt) txt.textContent = `验收进度 ${{done}} / ${{total}} (${{pct}}%)`;
    if (fill) fill.style.width = pct + '%';
    boxes.forEach(b => {{
      const row = b.closest('.chk-row');
      if (row) row.classList.toggle('is-done', b.checked);
    }});
  }}
  boxes.forEach(cb => {{
    const k = cb.dataset.chk;
    if (saved[k]) cb.checked = true;
    cb.onchange = () => {{
      saved[k] = cb.checked;
      localStorage.setItem(key, JSON.stringify(saved));
      refreshProg();
    }};
  }});
  refreshProg();
}})();
</script>
"""

    mfg_subtitle = (
        "分批启动建议 · 激光切割工艺卡与拼板方案 · 采购备料 · 限流通电与 G1–G5 验收"
        if is_laser
        else (
            "分批启动建议 · 激光切割与 3D 打印工艺卡 · 采购备料与 G1–G5 验收"
            if (is_hybrid and is_cots_modular)
            else (
                "分批启动建议 · 激光切割与 3D 打印工艺卡 · PCB 下单参数 · 采购备料与 G1–G5 验收"
                if is_hybrid
                else (
                    "分批启动建议 · 3D 打印工艺表 · 免焊模块采购备料 · USB-C 烧录自检与 G1–G5 验收"
                    if is_cots_modular
                    else "分批启动建议 · 3D 打印工艺表 · PCB 下单参数 · 采购备料 · 限流通电与 G1–G5 验收"
                )
            )
        )
    )
    return render_subpage_shell(
        page_title="制造计划与工艺卡（Manufacturing Plan）",
        project_title=project_title,
        version=version,
        subtitle=mfg_subtitle,
        index_href=index_href,
        nav_items=nav_items,
        body_html=sec1_html + sec2_html + sec3_html + sec4_html + sec5_html + sec6_html,
        extra_js=chk_js,
        lang=lang,
    )
