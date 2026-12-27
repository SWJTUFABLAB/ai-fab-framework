#!/usr/bin/env python3
"""Visual QA Gate & Automatic 4-Shot Engineering Renderer (Zero-Dependency).

Renders key engineering visuals (KiCad F.Cu / B.Cu blueprints, wiring diagram,
concept sketch, and optional headless-Chrome cockpit screenshot) to PNGs under
`guide/_qa_shots/`, validates non-blank pixel variance with a pure-Python PNG
decoder, and checks `guide/index.html` for native KiCad SVG embedding & 3D STL
rendering.

Usage:
    python3 tools/fab_gates/visual_gate.py <workspace_dir>
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path
from typing import Any


def _find_chrome() -> str | None:
    for name in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    for app in (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    ):
        if os.path.isfile(app) and os.access(app, os.X_OK):
            return app
    return None


def _render_svg_to_png(svg_path: Path, out_png: Path, size: int = 1400) -> str:
    """Render an SVG to PNG using rsvg-convert (preferred), macOS qlmanage, or headless Chrome."""
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        res = subprocess.run([rsvg, "-w", str(size), "-o", str(out_png), str(svg_path)], capture_output=True)
        if res.returncode == 0 and out_png.exists():
            return "rsvg-convert"

    ql = shutil.which("qlmanage")
    if ql:
        with tempfile.TemporaryDirectory(prefix="fab_ql_") as td:
            res = subprocess.run([ql, "-t", "-s", str(size), "-o", td, str(svg_path)], capture_output=True)
            cand = Path(td) / f"{svg_path.name}.png"
            if res.returncode == 0 and cand.exists():
                shutil.copyfile(cand, out_png)
                return "qlmanage"

    chrome = _find_chrome()
    if chrome:
        try:
            out_png.unlink(missing_ok=True)
            with tempfile.TemporaryDirectory(prefix="fab_chrome_svg_") as td:
                profile = Path(td) / "profile"
                html_path = Path(td) / "view.html"
                html_path.write_text(
                    "<!doctype html><html><head><meta charset='utf-8'><style>"
                    "html,body{margin:0;width:100%;height:100%;background:#fff;}"
                    "body{display:flex;align-items:center;justify-content:center;}"
                    "img{max-width:100vw;max-height:100vh;width:100%;height:100%;object-fit:contain;}"
                    "</style></head><body><img src='" + svg_path.resolve().as_uri() + "'></body></html>",
                    encoding="utf-8",
                )
                res = subprocess.run(
                    [
                        chrome, "--headless=new", "--no-sandbox", "--disable-gpu",
                        "--allow-file-access-from-files", "--hide-scrollbars",
                        f"--user-data-dir={profile}",
                        f"--window-size={size},{size}", "--virtual-time-budget=2500",
                        f"--screenshot={out_png.resolve()}", html_path.resolve().as_uri(),
                    ],
                    capture_output=True, timeout=90,
                )
            if res.returncode == 0 and out_png.exists() and out_png.stat().st_size > 0:
                return "chrome-headless-svg"
        except Exception:
            pass

    return "unavailable"


def _unfilter_png_scanlines(raw: bytes, width: int, height: int, bpp: int, max_rows: int) -> list[bytearray]:
    """Pure-Python PNG scanline un-filter (filter types 0..4) up to `max_rows`."""
    stride = width * bpp
    rows: list[bytearray] = []
    prev = bytearray(stride)
    n_rows = min(height, max_rows)
    for y in range(n_rows):
        row_offset = y * (stride + 1)
        if row_offset + 1 + stride > len(raw):
            break
        ftype = raw[row_offset]
        src = raw[row_offset + 1 : row_offset + 1 + stride]
        cur = bytearray(stride)
        if ftype == 0:
            cur[:] = src
        elif ftype == 1:  # Sub
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (src[i] + left) & 0xFF
        elif ftype == 2:  # Up
            for i in range(stride):
                cur[i] = (src[i] + prev[i]) & 0xFF
        elif ftype == 3:  # Average
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (src[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:  # Paeth
            for i in range(stride):
                a = cur[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa = abs(p - a)
                pb = abs(p - b)
                pc = abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                cur[i] = (src[i] + pr) & 0xFF
        else:
            cur[:] = src
        rows.append(cur)
        prev = cur
    return rows


def _analyze_png_nonblank(png_path: Path) -> dict[str, Any]:
    """PNG header + decoded pixel variance check (PIL fast-path with pure-Python un-filter fallback)."""
    data = png_path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return {"valid_png": False, "non_blank": False, "error": "Invalid PNG signature"}

    width = height = bit_depth = color_type = 0
    idat_chunks: list[bytes] = []
    pos = 8
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        ctype = data[pos + 4 : pos + 8]
        cdata = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            width, height, bit_depth, color_type = struct.unpack(">IIBB", cdata[:10])
        elif ctype == b"IDAT":
            idat_chunks.append(cdata)
        elif ctype == b"IEND":
            break

    if width < 100 or height < 100 or bit_depth != 8:
        return {"valid_png": True, "width": width, "height": height, "non_blank": False, "std_dev": 0.0}

    samples: list[int] = []
    center_samples: list[int] = []
    step_y = max(1, height // 40)
    y_lo, y_hi = int(height * 0.2), int(height * 0.8)

    decoded_via_pil = False
    try:
        from PIL import Image  # type: ignore

        with Image.open(png_path) as im:
            rgb = im.convert("RGB")
            raw_rgb = rgb.tobytes()
        stride = width * 3
        step_x = max(1, stride // 60)
        x_lo, x_hi = int(stride * 0.2), int(stride * 0.8)
        for y in range(0, height, step_y):
            row_start = y * stride
            if row_start + stride > len(raw_rgb):
                break
            in_cy = y_lo <= y <= y_hi
            for x in range(0, stride, step_x):
                v = raw_rgb[row_start + x]
                samples.append(v)
                if in_cy and x_lo <= x <= x_hi:
                    center_samples.append(v)
        decoded_via_pil = True
    except Exception:
        decoded_via_pil = False

    if not decoded_via_pil:
        bpp = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type, 0)
        if bpp == 0:
            return {"valid_png": True, "width": width, "height": height, "non_blank": True, "std_dev": -1.0}
        try:
            raw = zlib.decompress(b"".join(idat_chunks))
        except Exception as exc:
            return {"valid_png": False, "non_blank": False, "error": str(exc)}

        stride = width * bpp
        step_x = max(1, stride // 60)
        x_lo, x_hi = int(stride * 0.2), int(stride * 0.8)
        unfiltered = _unfilter_png_scanlines(raw, width, height, bpp, height)
        for y in range(0, len(unfiltered), step_y):
            row = unfiltered[y]
            in_cy = y_lo <= y <= y_hi
            for x in range(0, stride, step_x):
                v = row[x]
                samples.append(v)
                if in_cy and x_lo <= x <= x_hi:
                    center_samples.append(v)

    if not samples:
        return {"valid_png": True, "width": width, "height": height, "non_blank": False, "std_dev": 0.0, "center_std_dev": 0.0}

    mean = sum(samples) / len(samples)
    var = sum((s - mean) ** 2 for s in samples) / len(samples)
    std = round(math.sqrt(var), 2)
    if center_samples:
        c_mean = sum(center_samples) / len(center_samples)
        c_var = sum((s - c_mean) ** 2 for s in center_samples) / len(center_samples)
        c_std = round(math.sqrt(c_var), 2)
    else:
        c_std = std
    non_blank = (std > 3.0) and (c_std > 2.5)
    return {
        "valid_png": True,
        "width": width,
        "height": height,
        "non_blank": non_blank,
        "std_dev": std,
        "center_std_dev": c_std,
    }


def _find_first(ws: Path, patterns: list[str]) -> Path | None:
    for pat in patterns:
        hits = sorted(ws.glob(pat))
        if hits:
            return hits[0]
    return None


def _cockpit_screenshot_uri(html_path: Path) -> str:
    """Return a file:// URI anchored to the 3D WebGL viewport section when present."""
    base_uri = html_path.as_uri()
    try:
        htxt = html_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return base_uri
    for anchor in ("sec-3d", "viewportGrid", "cad3d"):
        if f'id="{anchor}"' in htxt or f"id='{anchor}'" in htxt:
            return f"{base_uri}#{anchor}"
    return base_uri


def _screenshot_cockpit_playwright(uri: str, out_png: Path) -> bool:
    """Screenshot `uri` with Playwright's bundled Chromium (SwiftShader WebGL).

    Chrome CLI `--headless=new --screenshot file://...#anchor` composites the
    fragment-scrolled tiles at un-scrolled coordinates on some Chrome builds
    (seen on Chrome 159/macOS), producing a blank PNG whenever the anchor sits
    deeper than one viewport. Playwright performs a real scroll, so it is tried
    first; the caller falls back to the Chrome CLI when Playwright (or its
    Chromium) is not installed. Returns True when `out_png` was written.
    """
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except Exception:
        return False
    args = [
        "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
        "--enable-webgl", "--ignore-gpu-blocklist",
    ]
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, args=args)
            page = browser.new_page(viewport={"width": 1440, "height": 1080})
            page.goto(uri, wait_until="load", timeout=15000)
            page.wait_for_timeout(800)
            frag = uri.split("#", 1)[1] if "#" in uri else ""
            if frag:
                loc = page.locator(f"#{frag}")
                if loc.count() > 0:
                    loc.first.scroll_into_view_if_needed()
            page.wait_for_timeout(2800)
            page.screenshot(path=str(out_png))
            browser.close()
        return out_png.exists() and out_png.stat().st_size > 0
    except Exception:
        return False


def run_visual_gate(workspace_dir: Path) -> dict[str, Any]:
    """Render visual QA PNGs and inspect cockpit visual structural integrity."""
    ws = workspace_dir.resolve()
    qa_dir = ws / "guide" / "_qa_shots"
    qa_dir.mkdir(parents=True, exist_ok=True)

    targets = [
        ("schematic", "00-schematic.png", [
            "electronics/pcb/main/schematic.svg", "electronics/pcb/**/schematic.svg",
            "electronics/schematic/*.svg", "electronics/pcb/*schematic*.svg", "schematic/*schematic*.svg"]),
        ("pcb_fcu", "01-pcb-fcu.png", [
            "electronics/pcb/main/blueprint-top.svg",
            "electronics/pcb/*top*.svg", "electronics/pcb/*fcu*.svg", "electronics/pcb/*routing*.svg",
            "electronics/pcb/**/blueprint-top.svg"]),
        ("pcb_bcu", "02-pcb-bcu.png", [
            "electronics/pcb/main/blueprint-bottom.svg",
            "electronics/pcb/*bottom*.svg", "electronics/pcb/*bcu*.svg",
            "electronics/pcb/**/blueprint-bottom.svg"]),
        ("wiring", "03-wiring.png", ["schematic/*wiring*.svg", "design/*wiring*.svg"]),
        ("concept", "04-concept.png", ["design/*concept*.svg"]),
        ("section", "04b-section.png", ["design/*section*.svg"]),
    ]

    optional_keys = {"schematic", "section"}
    shots: dict[str, Any] = {}
    for key, out_name, pats in targets:
        src = _find_first(ws, pats)
        if not src and key == "concept":
            bmp = _find_first(ws, ["design/*concept*.png"])
            if bmp:
                out_png = qa_dir / out_name
                out_png.write_bytes(bmp.read_bytes())
                info = _analyze_png_nonblank(out_png)
                shots[key] = {
                    "status": "PASS" if info.get("non_blank") else "FAIL_BLANK",
                    "backend": "direct-png",
                    "source": str(bmp.relative_to(ws)),
                    "png": str(out_png.relative_to(ws)),
                    **info,
                }
                continue
        if not src:
            shots[key] = {"status": "MISSING_OPTIONAL" if key in optional_keys else "MISSING_SOURCE"}
            continue
        out_png = qa_dir / out_name
        backend = _render_svg_to_png(src, out_png)
        if backend == "unavailable":
            shots[key] = {"status": "SKIPPED_NO_RENDERER", "source": str(src.relative_to(ws))}
        else:
            info = _analyze_png_nonblank(out_png)
            shots[key] = {
                "status": "PASS" if info.get("non_blank") else "FAIL_BLANK",
                "backend": backend,
                "source": str(src.relative_to(ws)),
                "png": str(out_png.relative_to(ws)),
                **info,
            }

    # Optional Stage 1B orthographic 3-view sheet audit
    ortho_src = _find_first(ws, ["design/*ortho*.png", "design/*ortho*.jpg", "design/*ortho*.jpeg"])
    if ortho_src:
        if ortho_src.suffix.lower() == ".png":
            info = _analyze_png_nonblank(ortho_src)
            shots["ortho_sheet"] = {
                "status": "PASS" if info.get("non_blank") else "FAIL_BLANK",
                "source": str(ortho_src.relative_to(ws)),
                **info,
            }
        else:
            shots["ortho_sheet"] = {
                "status": "PRESENT",
                "source": str(ortho_src.relative_to(ws)),
            }
    else:
        shots["ortho_sheet"] = {"status": "MISSING_OPTIONAL"}

    # Zero-dependency 2x2 orthographic/iso STL multi-view render (works even without Chrome/Playwright)
    stl_files = sorted((ws / "design" / "exports").glob("*.stl")) if (ws / "design" / "exports").is_dir() else []
    if stl_files:
        try:
            gate_dir = str(Path(__file__).resolve().parent)
            if gate_dir not in sys.path:
                sys.path.insert(0, gate_dir)
            from dfm_gate import render_multiview_png  # type: ignore

            mv_png = qa_dir / "06-dfm-multiview.png"
            render_multiview_png(stl_files, mv_png)
            info = _analyze_png_nonblank(mv_png)
            shots["dfm_multiview"] = {
                "status": "PASS" if info.get("non_blank") else "FAIL_BLANK",
                "backend": "dfm_gate-zbuffer-ortho",
                "stl_count": len(stl_files),
                "png": str(mv_png.relative_to(ws)),
                **info,
            }
        except Exception as exc:
            shots["dfm_multiview"] = {"status": "FAIL_RENDER", "error": str(exc)}
    else:
        shots["dfm_multiview"] = {"status": "MISSING_OPTIONAL"}

    # Optional headless screenshot of guide/index.html (anchored to 3D viewport when present)
    # Backend order: Playwright bundled Chromium (real scroll, SwiftShader WebGL) -> system Chrome CLI.
    html_path = ws / "guide" / "index.html"
    chrome = _find_chrome()
    if html_path.exists():
        out_png = qa_dir / "05-cockpit-3d.png"
        target_uri = _cockpit_screenshot_uri(html_path)
        backend = None
        attempted = False
        if _screenshot_cockpit_playwright(target_uri, out_png):
            backend = "playwright-chromium-headless"
            attempted = True
        elif chrome:
            attempted = True
            subprocess.run(
                [
                    chrome, "--headless=new",
                    "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
                    "--enable-webgl", "--ignore-gpu-blocklist",
                    "--window-size=1440,1080", "--virtual-time-budget=8000",
                    f"--screenshot={out_png}", target_uri,
                ],
                capture_output=True,
            )
            if out_png.exists():
                backend = "chrome-headless"
        if backend and out_png.exists():
            info = _analyze_png_nonblank(out_png)
            shots["cockpit_3d"] = {
                "status": "PASS" if info.get("non_blank") else "FAIL_BLANK",
                "backend": backend,
                "target_uri": target_uri,
                "png": str(out_png.relative_to(ws)),
                **info,
            }
        elif attempted:
            shots["cockpit_3d"] = {"status": "FAIL_RENDER", "target_uri": target_uri}
        else:
            shots["cockpit_3d"] = {"status": "SKIPPED_NO_BROWSER"}
    else:
        shots["cockpit_3d"] = {"status": "SKIPPED_NO_BROWSER"}

    # Structural cockpit visual quality audit
    html_audit: dict[str, Any] = {"exists": html_path.exists()}
    if html_path.exists():
        htxt = html_path.read_text(encoding="utf-8", errors="ignore")
        has_kin = "const KINEMATICS = {" in htxt
        html_audit.update({
            "uses_standard_cockpit_builder": "fab-cockpit-builder:" in htxt,
            "has_embedded_svg": "<svg" in htxt,
            "has_3d_canvas": bool(re.search(r"<canvas\b|THREE\.|WebGL", htxt, re.IGNORECASE)),
            "has_kicad_svg_pcb": bool(re.search(r"F\.Cu|B\.Cu|kicad|KiCad", htxt)),
            "has_nan_svg_bug": bool(re.search(r'\b(?:x|y|width|height|d)="[^"]*NaN', htxt)),
            "has_kinematics": has_kin,
            "has_hud_stack_layout": ("hud-stack" in htxt) if has_kin else True,
        })

    # Overall status:
    # - FAIL if any rendered PNG is blank/broken, NaN SVG bug exists, or PCB project lacks pcb_fcu SVG
    # - PASS if pcb_fcu rendered cleanly OR (non-PCB project and dfm_multiview/cockpit_3d/section passed)
    # - SKIPPED_NO_RENDERER if source SVGs exist & pass static audit, but local rasterizer is unavailable
    has_pcb_project = bool(
        list((ws / "electronics" / "pcb").rglob("*.kicad_pcb"))
        if (ws / "electronics" / "pcb").is_dir()
        else []
    )
    failed = [k for k, v in shots.items() if str(v.get("status", "")).startswith("FAIL")]
    pcb_status = shots.get("pcb_fcu", {}).get("status")
    any_passed = any(v.get("status") == "PASS" for v in shots.values())
    if failed or html_audit.get("has_nan_svg_bug"):
        overall = "FAIL"
    elif pcb_status == "MISSING_SOURCE" and (has_pcb_project or not any_passed):
        overall = "FAIL"
    elif pcb_status == "PASS" or (not has_pcb_project and any_passed):
        overall = "PASS"
    else:
        overall = "SKIPPED_NO_RENDERER"

    report = {
        "status": overall,
        "shots": shots,
        "cockpit_audit": html_audit,
        "install_hint": "Install librsvg (`brew install librsvg`) or Google Chrome to enable automated PNG rasterization in headless environments.",
        "visual_self_check_required": [
            "1. 检查 01-pcb-fcu.png / 02-pcb-bcu.png：走线无锯齿阶梯、无丝印重叠糊块、器件有 F.SilkS 实体外框、覆铜完整。",
            "2. 检查 03-wiring.png & 04-concept.png：标注文字无越界、无压器件盒、引脚号清晰。",
            "3. 检查驾驶舱 3D 视口：零件装配完整可见、无黑屏/白屏、默认中文排版一致。",
        ],
    }
    (qa_dir / "visual_qa_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python3 tools/fab_gates/visual_gate.py <workspace_dir>", file=sys.stderr)
        return 2
    rep = run_visual_gate(Path(sys.argv[1]))
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["status"] in ("PASS", "SKIPPED_NO_RENDERER") else 1


if __name__ == "__main__":
    sys.exit(main())
