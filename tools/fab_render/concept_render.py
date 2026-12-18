#!/usr/bin/env python3
"""Stage 1 Concept Render CLI — Capability Probe, Guided I2I & Graceful Clay Fallback.

Implements the v0.12.0 Single-Backbone Massing-First rendering contract:
  - Startup check (`--check`): probes configured image-generation credentials
    (GEMINI_API_KEY / OPENAI_API_KEY / FAB_IMAGE_API_KEY+BASE / FAL_KEY).
  - Guided I2I (`--greybox ... --prompt ... --out ...`): when a provider is
    configured, feeds the 3/4 CAD clay PNG as a strict structural reference so
    AI only applies photoreal materials, lighting, and desk context.
  - Graceful fallback (`clay_fallback`): when NO image-generation API is
    configured, never crashes or blocks Stage 1 — cleanly preserves the 1:1
    CAD clay render and records upgrade metadata for the cockpit banner.
  - One-command upgrade (`--upgrade-project projects/<slug>`): once a user adds
    an API key later, upgrades all `clay_image` entries in `cockpit-manifest.json`
    to photoreal renders in place and recompiles `guide/index.html`.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


ROOT = Path(__file__).resolve().parents[2]

DEFAULT_SYSTEM_GUARD = (
    "CRITICAL STRUCTURAL CONSTRAINT: Use the attached 3/4 greybox clay CAD render "
    "as an EXACT geometric and proportional reference. Preserve every silhouette step, "
    "chamfer, height-to-diameter ratio, part seam, and opening position verbatim. "
    "Only apply photorealistic studio materials, realistic warm lighting, and subtle "
    "desktop environment context. Do not add, remove, thicken, or reshape any structural part."
)


def detect_image_capability() -> Dict[str, Any]:
    """Probe environment variables for supported image-to-image providers."""
    gemini_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if gemini_key:
        model = os.environ.get("FAB_GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image-preview")
        return {
            "available": True,
            "mode": "guided_i2i",
            "provider": "gemini",
            "model": model,
            "env_var": "GEMINI_API_KEY" if os.environ.get("GEMINI_API_KEY") else "GOOGLE_API_KEY",
            "reason": f"Detected Gemini image API ({model})",
            "setup_hint": "",
        }

    openai_key = os.environ.get("OPENAI_API_KEY")
    if openai_key:
        model = os.environ.get("FAB_OPENAI_IMAGE_MODEL", "gpt-image-1")
        return {
            "available": True,
            "mode": "guided_i2i",
            "provider": "openai",
            "model": model,
            "env_var": "OPENAI_API_KEY",
            "reason": f"Detected OpenAI image API ({model})",
            "setup_hint": "",
        }

    custom_key = os.environ.get("FAB_IMAGE_API_KEY")
    custom_base = os.environ.get("FAB_IMAGE_API_BASE")
    if custom_key and custom_base:
        model = os.environ.get("FAB_IMAGE_MODEL", "gpt-image-1")
        return {
            "available": True,
            "mode": "guided_i2i",
            "provider": "openai_compatible",
            "model": model,
            "env_var": "FAB_IMAGE_API_KEY",
            "reason": f"Detected custom OpenAI-compatible image endpoint ({custom_base})",
            "setup_hint": "",
        }

    if os.environ.get("FAL_KEY"):
        model = os.environ.get("FAB_FAL_MODEL", "fal-ai/flux-pro/kontext")
        return {
            "available": True,
            "mode": "guided_i2i",
            "provider": "fal",
            "model": model,
            "env_var": "FAL_KEY",
            "reason": f"Detected Fal image API ({model})",
            "setup_hint": "",
        }

    return {
        "available": False,
        "mode": "clay_fallback",
        "provider": None,
        "model": None,
        "env_var": None,
        "reason": "未检测到生图 API Key（GEMINI_API_KEY / OPENAI_API_KEY / FAB_IMAGE_API_KEY+BASE / FAL_KEY），自动降级为 1:1 工业灰模（clay_fallback）",
        "setup_hint": (
            "配置 export GEMINI_API_KEY=<key>（或 OPENAI_API_KEY）后，运行 "
            "python3 tools/fab_render/concept_render.py --upgrade-project projects/<slug> "
            "即可原地升级为材质级写实效果图。"
        ),
    }


def _call_gemini_i2i(greybox_path: Path, prompt: str, out_path: Path, model: str) -> None:
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    b64_img = base64.b64encode(greybox_path.read_bytes()).decode("ascii")
    mime = "image/png" if greybox_path.suffix.lower() == ".png" else "image/jpeg"
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": f"{DEFAULT_SYSTEM_GUARD}\n\n{prompt}"},
                    {"inline_data": {"mime_type": mime, "data": b64_img}},
                ]
            }
        ],
        "generationConfig": {"responseModalities": ["IMAGE"]},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    for cand in data.get("candidates", []):
        for part in cand.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(base64.b64decode(inline["data"]))
                return
    raise RuntimeError(f"Gemini response contained no image data: {json.dumps(data)[:400]}")


def _call_openai_i2i(
    greybox_path: Path,
    prompt: str,
    out_path: Path,
    model: str,
    api_key: str,
    base_url: str = "https://api.openai.com/v1",
) -> None:
    boundary = f"----FabRenderBoundary{uuid.uuid4().hex}"
    fields = {
        "model": model,
        "prompt": f"{DEFAULT_SYSTEM_GUARD}\n\n{prompt}",
        "size": "1536x1024",
    }
    chunks: List[bytes] = []
    for k, v in fields.items():
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8")
        )
    img_bytes = greybox_path.read_bytes()
    chunks.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{greybox_path.name}\"\r\n"
        f"Content-Type: image/png\r\n\r\n".encode("utf-8")
    )
    chunks.append(img_bytes + b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(chunks)

    url = base_url.rstrip("/") + "/images/edits"
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    item = (data.get("data") or [{}])[0]
    if item.get("b64_json"):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(base64.b64decode(item["b64_json"]))
        return
    if item.get("url"):
        with urllib.request.urlopen(item["url"], timeout=60) as img_resp:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(img_resp.read())
            return
    raise RuntimeError(f"OpenAI image edit response missing image payload: {json.dumps(data)[:400]}")


def _call_fal_i2i(greybox_path: Path, prompt: str, out_path: Path, model: str) -> None:
    api_key = os.environ.get("FAL_KEY", "")
    b64_img = base64.b64encode(greybox_path.read_bytes()).decode("ascii")
    mime = "image/png" if greybox_path.suffix.lower() == ".png" else "image/jpeg"
    payload = {
        "prompt": f"{DEFAULT_SYSTEM_GUARD}\n\n{prompt}",
        "image_url": f"data:{mime};base64,{b64_img}",
    }
    url = f"https://fal.run/{model.lstrip('/')}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Key {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    images = data.get("images") or []
    if images and images[0].get("url"):
        with urllib.request.urlopen(images[0]["url"], timeout=60) as img_resp:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(img_resp.read())
            return
    raise RuntimeError(f"Fal response missing images[0].url: {json.dumps(data)[:400]}")


def render_concept(
    greybox_path: Path,
    prompt: str,
    out_path: Path,
    force_clay: bool = False,
) -> Dict[str, Any]:
    """Render photoreal concept via guided_i2i, or cleanly fall back to clay."""
    if not greybox_path.is_file():
        raise FileNotFoundError(f"Greybox reference image not found: {greybox_path}")

    cap = detect_image_capability()
    if force_clay or not cap["available"]:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if greybox_path.resolve() != out_path.resolve():
            shutil.copy2(greybox_path, out_path)
        return {
            "ok": True,
            "mode": "clay_fallback",
            "provider": None,
            "out": str(out_path),
            "greybox": str(greybox_path),
            "reason": "force_clay requested" if force_clay else cap["reason"],
            "setup_hint": cap["setup_hint"],
        }

    provider = cap["provider"]
    model = cap["model"]
    if provider == "gemini":
        _call_gemini_i2i(greybox_path, prompt, out_path, model)
    elif provider == "openai":
        _call_openai_i2i(greybox_path, prompt, out_path, model, os.environ["OPENAI_API_KEY"])
    elif provider == "openai_compatible":
        _call_openai_i2i(
            greybox_path, prompt, out_path, model,
            os.environ["FAB_IMAGE_API_KEY"],
            os.environ["FAB_IMAGE_API_BASE"],
        )
    elif provider == "fal":
        _call_fal_i2i(greybox_path, prompt, out_path, model)
    else:
        raise ValueError(f"Unsupported provider: {provider}")

    return {
        "ok": True,
        "mode": "guided_i2i",
        "provider": provider,
        "model": model,
        "out": str(out_path),
        "greybox": str(greybox_path),
    }


def upgrade_project(project_dir: Path) -> Dict[str, Any]:
    """Upgrade all clay_fallback concept options in a project to guided_i2i photoreal renders."""
    cap = detect_image_capability()
    if not cap["available"]:
        raise RuntimeError(
            "无法升级效果图：未检测到可用的生图 API Key。\n"
            "请先配置 export GEMINI_API_KEY=<your_key>（或 OPENAI_API_KEY / FAB_IMAGE_API_KEY+FAB_IMAGE_API_BASE / FAL_KEY）后重试。"
        )

    manifest_path = project_dir / "guide" / "cockpit-manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    options = manifest.get("concept_options") or []
    upgraded: List[str] = []

    for idx, opt in enumerate(options):
        clay_rel = opt.get("clay_image") or opt.get("image")
        if not clay_rel:
            continue
        clay_abs = (project_dir / clay_rel).resolve()
        if not clay_abs.is_file():
            continue

        stem = clay_abs.stem
        if stem.endswith("-clay"):
            target_name = stem[:-5] + "-render.png"
        else:
            target_name = stem + "-render.png"
        out_abs = clay_abs.parent / target_name
        out_rel = str(out_abs.relative_to(project_dir.resolve()))

        prompt = (
            opt.get("render_prompt")
            or f"Industrial design studio product photograph of {opt.get('name', f'Option {idx+1}')}. "
               f"{opt.get('summary', '')} Clean warm lighting, realistic matte PLA and wood/metal finishes, desktop scene."
        )
        render_concept(clay_abs, prompt, out_abs, force_clay=False)
        opt["clay_image"] = clay_rel
        opt["image"] = out_rel
        upgraded.append(out_rel)

    manifest["concept_render"] = {
        "mode": "guided_i2i",
        "provider": cap["provider"],
        "model": cap["model"],
        "note": f"已由 {cap['provider']} ({cap['model']}) 基于 1:1 灰模升级为材质写实效果图。",
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Recompile cockpit HTML if build_cockpit.py exists
    builder = ROOT / "tools" / "fab_cockpit" / "build_cockpit.py"
    if builder.is_file():
        subprocess.run(
            [sys.executable, str(builder), str(manifest_path)],
            check=True,
        )

    return {
        "ok": True,
        "mode": "guided_i2i",
        "provider": cap["provider"],
        "upgraded_count": len(upgraded),
        "upgraded_images": upgraded,
        "manifest": str(manifest_path),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Stage 1 concept rendering CLI: capability probe, guided I2I, clay fallback, and project upgrade."
    )
    parser.add_argument("--check", action="store_true", help="Probe image-generation capability and exit 0")
    parser.add_argument("--json", action="store_true", help="Force JSON output")
    parser.add_argument("--greybox", help="Path to 3/4 CAD clay/greybox PNG reference")
    parser.add_argument("--prompt", default="", help="Material, lighting, and desktop context prompt")
    parser.add_argument("--out", help="Output PNG path")
    parser.add_argument("--force-clay", action="store_true", help="Skip API call and emit clay_fallback directly")
    parser.add_argument("--upgrade-project", help="Upgrade a clay_fallback project directory in place")
    args = parser.parse_args(argv)

    if args.check:
        cap = detect_image_capability()
        if args.json:
            print(json.dumps(cap, ensure_ascii=False, indent=2))
        else:
            status = "PASS (guided_i2i)" if cap["available"] else "FALLBACK (clay_fallback)"
            print(f"[fab_render] {status}: {cap['reason']}")
            if cap["setup_hint"]:
                print(f"  hint: {cap['setup_hint']}")
        return 0

    if args.upgrade_project:
        try:
            res = upgrade_project(Path(args.upgrade_project))
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        except Exception as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
            return 1

    if args.greybox and args.out:
        try:
            res = render_concept(
                Path(args.greybox),
                args.prompt,
                Path(args.out),
                force_clay=args.force_clay,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="ignore")[:300]
            print(json.dumps({"ok": False, "http_status": exc.code, "error": err_body}, ensure_ascii=False), file=sys.stderr)
            return 1
        except Exception as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
            return 1

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
