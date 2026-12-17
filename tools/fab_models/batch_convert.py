#!/usr/bin/env python3
"""Batch COTS 3D Model Compliance Pipeline & Offline Audit Contact Sheet Generator (MIT License).

Scans a source directory of raw CAD archives (`.zip`) or CAD files (`.step/.stp/.igs/.iges/.stl/.glb`),
normalizes every model into `catalog/models/<vendor>/<slug>/` (`<slug>.glb`, `<slug>.envelope.stl`,
`<slug>.meta.json`), updates `catalog/models/manifest.json`, and generates a self-contained offline
HTML audit contact sheet for rapid visual orientation & quality sign-off.

Usage:
  python3 tools/fab_models/batch_convert.py \\
    --source-dir "/Users/leonfeng/Baiduyun/aks/3D-M/seeed-models" \\
    --out-root "catalog/models" \\
    --vendor "seeed" \\
    --contact-sheet "/tmp/seeed-models-audit.html"
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Support direct execution as `python3 tools/fab_models/batch_convert.py`
_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from convert_model import convert_single_model  # noqa: E402

SUPPORTED_INPUT_EXTS = {".zip", ".step", ".stp", ".igs", ".iges", ".stl", ".glb"}


def normalize_slug(raw_name: str) -> str:
    """Turn a GrabCAD folder/file name into a clean, stable ai-df slug."""
    s = raw_name.lower()
    # Strip trailing GrabCAD numeric revision suffix like "-1", "-2"
    s = re.sub(r"-\d+$", "", s)
    s = s.replace("seeed-studio-", "")
    s = s.replace("for-seeed-studio-xiao", "xiao")
    s = s.replace("for-xiao", "xiao")
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    s = re.sub(r"-+", "-", s)
    return s


def infer_category(slug: str) -> str:
    if "opendisplay" in slug or "casing" in slug or "table-stand" in slug or "kit" in slug:
        return "kit"
    if "epaper-display" in slug or "eink" in slug or "round-display" in slug:
        return "display"
    if "grove-" in slug and "shield" not in slug:
        return "grove"
    if any(k in slug for k in (
        "shield", "expansion", "breakout", "driver", "relay", "matrix",
        "gnss", "mmwave", "halow", "wio-", "ov5640", "logger", "can-bus", "rs485", "bus-servo",
    )):
        return "shield"
    if "xiao" in slug:
        return "xiao"
    return "module"


def discover_inputs(source_dir: Path) -> list[tuple[str, Path]]:
    """Discover all raw model files (either `<dir>/<subdir>/*.zip` or flat CAD files)."""
    items: list[tuple[str, Path]] = []
    # 1. Subdirectory zip archives (GrabCAD export layout)
    sub_zips = sorted(source_dir.glob("*/*.zip"))
    if sub_zips:
        seen_slugs: set[str] = set()
        for zp in sub_zips:
            slug = normalize_slug(zp.parent.name)
            if slug in seen_slugs:
                slug = f"{slug}-{len(seen_slugs)}"
            seen_slugs.add(slug)
            items.append((slug, zp))
        return items

    # 2. Flat directory of CAD files or zips
    seen_slugs = set()
    for p in sorted(source_dir.iterdir()):
        if p.is_file() and p.suffix.lower() in SUPPORTED_INPUT_EXTS:
            slug = normalize_slug(p.stem)
            if slug in seen_slugs:
                slug = f"{slug}-{len(seen_slugs)}"
            seen_slugs.add(slug)
            items.append((slug, p))
    return items


def build_contact_sheet_html(
    entries: list[dict[str, Any]],
    previews_b64: dict[str, str],
    out_html: Path,
    vendor: str,
) -> None:
    """Build a 100% offline self-contained HTML contact sheet for batch visual audit."""
    pass_cnt = sum(1 for e in entries if e.get("compliance", {}).get("status") == "PASS")
    warn_cnt = sum(1 for e in entries if e.get("compliance", {}).get("status") == "WARN")
    fail_cnt = sum(1 for e in entries if e.get("compliance", {}).get("status") == "FAIL")
    total_glb_mb = round(sum(float(e.get("glb_size_kb", 0.0)) for e in entries) / 1024.0, 2)
    total_stl_mb = round(sum(float(e.get("envelope_stl_kb", 0.0)) for e in entries) / 1024.0, 2)

    cards_html: list[str] = []
    for e in entries:
        slug = e["id"]
        st = e.get("compliance", {}).get("status", "FAIL")
        cat = e.get("category", "module")
        bbox = e.get("bbox_zup_mm", [0, 0, 0])
        img_b64 = previews_b64.get(slug, "")
        img_tag = (
            f'<img src="data:image/png;base64,{img_b64}" alt="{html.escape(slug)}" loading="lazy"/>'
            if img_b64 else '<div class="no-img">No Preview</div>'
        )
        swatches = "".join(
            f'<span class="swatch" style="background:{html.escape(m["hex"])}" title="{html.escape(m["hex"])} ({m["tris"]} tris)"></span>'
            for m in e.get("material_breakdown", [])[:8]
        )
        warns = e.get("compliance", {}).get("warnings", [])
        warn_html = (
            '<div class="warns">' + "<br/>".join(html.escape(w) for w in warns) + "</div>"
            if warns else ""
        )
        sku_badge = f'<span class="sku">SKU {html.escape(e["sku"])}</span>' if e.get("sku") else ""
        cards_html.append(
            f'<div class="card" data-status="{st}" data-cat="{html.escape(cat)}" data-q="{html.escape(slug.lower())} {html.escape(str(e.get("sku","")))}">'
            f'  <div class="thumb">{img_tag}<span class="badge st-{st}">{st}</span><span class="cat">{html.escape(cat)}</span></div>'
            f'  <div class="meta">'
            f'    <div class="title" title="{html.escape(slug)}">{html.escape(slug)}</div>'
            f'    <div class="sub">{sku_badge}<span>{bbox[0]}×{bbox[1]}×{bbox[2]} mm (Z-Up)</span></div>'
            f'    <div class="stats">GLB: <b>{e.get("glb_size_kb", 0)} KB</b> ({e.get("glb_tris", 0):,} tris) · STL: {e.get("envelope_stl_kb", 0)} KB</div>'
            f'    <div class="swatches">{swatches}</div>'
            f'    {warn_html}'
            f'  </div>'
            f'</div>'
        )

    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>ai-df 3D COTS Model Audit — {html.escape(vendor)} ({len(entries)} models)</title>
<style>
  :root {{ --bg:#f8fafc; --card:#fff; --ink:#0f172a; --muted:#64748b; --line:#e2e8f0; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; background:var(--bg); color:var(--ink); }}
  header {{ position:sticky; top:0; z-index:10; background:#fff; border-bottom:1px solid var(--line); padding:14px 20px; display:flex; flex-wrap:wrap; gap:12px; align-items:center; justify-content:space-between; }}
  h1 {{ margin:0; font-size:18px; }}
  .summary {{ font-size:13px; color:var(--muted); display:flex; gap:14px; flex-wrap:wrap; }}
  .summary b {{ color:var(--ink); }}
  .controls {{ display:flex; gap:8px; flex-wrap:wrap; align-items:center; }}
  input[type=search], select {{ padding:6px 10px; border:1px solid var(--line); border-radius:6px; font-size:13px; }}
  main {{ padding:18px 20px; display:grid; grid-template-columns:repeat(auto-fill,minmax(265px,1fr)); gap:14px; }}
  .card {{ background:var(--card); border:1px solid var(--line); border-radius:10px; overflow:hidden; display:flex; flex-direction:column; }}
  .thumb {{ position:relative; background:#f4f6f9; aspect-ratio:480/340; display:flex; align-items:center; justify-content:center; }}
  .thumb img {{ width:100%; height:100%; object-fit:contain; }}
  .badge {{ position:absolute; top:8px; left:8px; font-size:11px; font-weight:700; padding:2px 7px; border-radius:999px; color:#fff; }}
  .st-PASS {{ background:#059669; }} .st-WARN {{ background:#d97706; }} .st-FAIL {{ background:#dc2626; }}
  .cat {{ position:absolute; top:8px; right:8px; font-size:11px; font-weight:600; padding:2px 7px; border-radius:6px; background:rgba(15,23,42,.72); color:#fff; }}
  .meta {{ padding:10px 12px; font-size:12px; display:flex; flex-direction:column; gap:5px; }}
  .title {{ font-weight:700; font-size:13px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
  .sub {{ color:var(--muted); display:flex; gap:6px; flex-wrap:wrap; align-items:center; }}
  .sku {{ background:#e0f2fe; color:#0369a1; padding:1px 5px; border-radius:4px; font-family:monospace; font-size:11px; }}
  .stats {{ color:#334155; font-family:ui-monospace,monospace; font-size:11.5px; }}
  .swatches {{ display:flex; gap:4px; align-items:center; min-height:14px; }}
  .swatch {{ width:14px; height:14px; border-radius:3px; border:1px solid rgba(0,0,0,.18); display:inline-block; }}
  .warns {{ background:#fef3c7; color:#92400e; padding:5px 7px; border-radius:6px; font-size:11px; line-height:1.35; }}
</style>
</head>
<body>
<header>
  <div>
    <h1>ai-df 3D COTS Model Compliance Audit · {html.escape(vendor)}</h1>
    <div class="summary">
      <span>Total: <b>{len(entries)}</b></span>
      <span style="color:#059669">PASS: <b>{pass_cnt}</b></span>
      <span style="color:#d97706">WARN: <b>{warn_cnt}</b></span>
      <span style="color:#dc2626">FAIL: <b>{fail_cnt}</b></span>
      <span>GLB Total: <b>{total_glb_mb} MB</b></span>
      <span>Envelope STL Total: <b>{total_stl_mb} MB</b></span>
    </div>
  </div>
  <div class="controls">
    <input id="q" type="search" placeholder="Search slug or SKU..."/>
    <select id="st"><option value="">All Status</option><option value="PASS">PASS</option><option value="WARN">WARN</option><option value="FAIL">FAIL</option></select>
    <select id="cat"><option value="">All Categories</option><option value="xiao">xiao</option><option value="shield">shield</option><option value="display">display</option><option value="grove">grove</option><option value="kit">kit</option><option value="module">module</option></select>
  </div>
</header>
<main id="grid">{''.join(cards_html)}</main>
<script>
const q=document.getElementById('q'), st=document.getElementById('st'), cat=document.getElementById('cat');
function filter(){{
  const qv=q.value.trim().toLowerCase(), sv=st.value, cv=cat.value;
  document.querySelectorAll('.card').forEach(c=>{{
    const ok=(!qv || c.dataset.q.includes(qv)) && (!sv || c.dataset.status===sv) && (!cv || c.dataset.cat===cv);
    c.style.display=ok?'':'none';
  }});
}}
q.oninput=st.onchange=cat.onchange=filter;
</script>
</body>
</html>
"""
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(doc, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="Batch convert COTS 3D models into ai-df catalog/models/")
    ap.add_argument("--source-dir", required=True, help="Source folder containing raw model zips or CAD files")
    ap.add_argument("--out-root", default="catalog/models", help="Root models directory (default: catalog/models)")
    ap.add_argument("--vendor", default="seeed", help="Vendor subfolder under out-root (default: seeed)")
    ap.add_argument("--overrides", default="", help="Optional JSON file with per-slug rotation/port/skip overrides")
    ap.add_argument("--contact-sheet", default="", help="Optional output path for offline audit HTML contact sheet")
    ap.add_argument("--source-url", default="https://grabcad.com/seeed.studio-2/models", help="Default source URL")
    ap.add_argument("--target-kb", type=float, default=150.0, help="Target max GLB size in KB (default: 150)")
    ap.add_argument("--max-tris", type=int, default=8000, help="Target max GLB triangles (default: 8000)")
    ap.add_argument("--limit", type=int, default=0, help="Optional cap on number of models to process (0 = all)")
    args = ap.parse_args()

    source_dir = Path(args.source_dir).resolve()
    out_root = Path(args.out_root).resolve()
    vendor_dir = out_root / args.vendor

    overrides: dict[str, dict[str, Any]] = {}
    if args.overrides and Path(args.overrides).exists():
        overrides = json.loads(Path(args.overrides).read_text(encoding="utf-8"))

    inputs = discover_inputs(source_dir)
    if args.limit > 0:
        inputs = inputs[:args.limit]
    if not inputs:
        print(f"[FAB-MODELS][ERROR] No supported models found under {source_dir}", file=sys.stderr)
        return 1

    print(f"[FAB-MODELS] Discovered {len(inputs)} raw model(s) under {source_dir}")
    t0 = time.time()
    entries: list[dict[str, Any]] = []
    previews_b64: dict[str, str] = {}

    with tempfile.TemporaryDirectory(prefix="fab_previews_") as prev_tmp:
        prev_dir = Path(prev_tmp)
        for idx, (slug, in_path) in enumerate(inputs, 1):
            ov = overrides.get(slug, {})
            if ov.get("skip"):
                print(f"[{idx:02d}/{len(inputs):02d}] SKIP {slug} (override)")
                continue
            cat = ov.get("category") or infer_category(slug)
            rot = ov.get("rotate_deg", [0.0, 0.0, 0.0])
            auto_flat = bool(ov.get("auto_flat", True))
            prev_png = (prev_dir / f"{slug}.png") if args.contact_sheet else None
            t_item = time.time()
            try:
                meta = convert_single_model(
                    input_path=in_path,
                    out_dir=vendor_dir / slug,
                    slug=slug,
                    target_kb=float(ov.get("target_kb", args.target_kb)),
                    max_tris=int(ov.get("max_tris", args.max_tris)),
                    rx_deg=float(rot[0]),
                    ry_deg=float(rot[1]),
                    rz_deg=float(rot[2]),
                    auto_flat=auto_flat,
                    preview_path=prev_png,
                    ports=ov.get("ports"),
                    source_url=str(ov.get("source_url", args.source_url)),
                    sku=str(ov.get("sku", "")),
                    category=cat,
                )
                meta["rel_glb"] = f"{args.vendor}/{slug}/{slug}.glb"
                meta["rel_envelope_stl"] = f"{args.vendor}/{slug}/{slug}.envelope.stl"
                meta["rel_meta"] = f"{args.vendor}/{slug}/{slug}.meta.json"
                entries.append(meta)
                if prev_png and prev_png.exists():
                    previews_b64[slug] = base64.b64encode(prev_png.read_bytes()).decode("ascii")
                dt = time.time() - t_item
                print(
                    f"[{idx:02d}/{len(inputs):02d}] {meta['compliance']['status']:4s} {slug:<42s} "
                    f"GLB={meta['glb_size_kb']:6.1f}KB ({meta['glb_tris']:5d}t) "
                    f"STL={meta['envelope_stl_kb']:5.1f}KB bbox={meta['bbox_zup_mm']} ({dt:.1f}s)"
                )
            except Exception as exc:
                dt = time.time() - t_item
                print(f"[{idx:02d}/{len(inputs):02d}] FAIL {slug}: {exc} ({dt:.1f}s)", file=sys.stderr)
                entries.append({
                    "id": slug,
                    "category": cat,
                    "source_file": in_path.name,
                    "compliance": {"status": "FAIL", "warnings": [str(exc)]},
                })

    # Merge into or create catalog/models/manifest.json
    manifest_path = out_root / "manifest.json"
    existing_models: dict[str, dict[str, Any]] = {}
    if manifest_path.exists():
        try:
            old = json.loads(manifest_path.read_text(encoding="utf-8"))
            for m in old.get("models", []):
                if m.get("id"):
                    existing_models[m["id"]] = m
        except Exception:
            pass

    for e in entries:
        if e.get("compliance", {}).get("status") != "FAIL":
            existing_models[e["id"]] = {
                "id": e["id"],
                "vendor": args.vendor,
                "category": e["category"],
                "sku": e.get("sku", ""),
                "glb": e["rel_glb"],
                "envelope_stl": e["rel_envelope_stl"],
                "meta": e["rel_meta"],
                "bbox_zup_mm": e["bbox_zup_mm"],
                "glb_size_kb": e["glb_size_kb"],
                "glb_tris": e["glb_tris"],
                "envelope_stl_kb": e["envelope_stl_kb"],
                "materials": e["materials"],
                "ports": e.get("ports", []),
                "compliance_status": e["compliance"]["status"],
            }

    all_models = [existing_models[k] for k in sorted(existing_models.keys())]
    manifest = {
        "schema_version": "1.0",
        "coordinate_system": {
            "glb": "gltf_y_up_bottom_center_mm",
            "envelope_stl": "aidf_z_up_bottom_center_mm",
        },
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(all_models),
        "models": all_models,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if args.contact_sheet:
        build_contact_sheet_html(entries, previews_b64, Path(args.contact_sheet).resolve(), args.vendor)
        print(f"[FAB-MODELS] Wrote offline audit contact sheet: {args.contact_sheet}")

    elapsed = time.time() - t0
    pass_cnt = sum(1 for e in entries if e.get("compliance", {}).get("status") == "PASS")
    warn_cnt = sum(1 for e in entries if e.get("compliance", {}).get("status") == "WARN")
    fail_cnt = sum(1 for e in entries if e.get("compliance", {}).get("status") == "FAIL")
    print(
        f"[FAB-MODELS] DONE in {elapsed:.1f}s — {len(entries)} processed "
        f"(PASS={pass_cnt}, WARN={warn_cnt}, FAIL={fail_cnt}) -> {manifest_path}"
    )
    return 0 if fail_cnt == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
