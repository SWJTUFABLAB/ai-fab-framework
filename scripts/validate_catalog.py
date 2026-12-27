#!/usr/bin/env python3
"""Zero-dependency validator for catalog/**/*.yaml and catalog/models/manifest.json.

Ensures:
1. Every COTS hardware card has verified official sources, evidence grading,
   mechanical envelope, mounting holes, connector keepout, electrical specs,
   KiCad footprint, and valid optional `model_3d.glb` references.
2. Every entry in `catalog/models/manifest.json` has existing `.glb` and `.meta.json`
   files, non-FAIL compliance status, and valid calibrated `ports` schema (`pos_mm`,
   `axis`, optional `pin_axis`).

Usage:
    python3 scripts/validate_catalog.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG_ROOT = ROOT / "catalog"
CATALOG_SUBDIRS = (
    "seeed-cots",
    "micro-uav",
    "power-battery",
    "laser-enclosure",
    "desktop-iot",
    "motion-mechanism",
    "acoustic-audio",
    "optics-light",
    "thermal-highpower",
    "outdoor-weatherproof",
    "cnc-milling-fixture",
)

VALID_EVIDENCE = {
    "E0_unverified",
    "E1_wiki_only",
    "E1_photo_proxy",
    "E2_cad_verified",
    "E3_physical_verified",
}

REQUIRED_TOP_KEYS = {
    "id",
    "name",
    "sku",
    "source_url",
    "verified_date",
    "evidence_level",
    "envelope_mm",
    "mounting_holes",
    "connector_keepout",
    "electrical",
    "kicad_footprint",
}

VALID_PORT_AXES = {"+x", "-x", "+y", "-y", "+z", "-z", "x", "y", "z"}


def _is_valid_port_axis(val: object) -> bool:
    if isinstance(val, str):
        return val.strip().lower() in VALID_PORT_AXES
    if isinstance(val, (list, tuple)) and len(val) == 3 and all(isinstance(v, (int, float)) for v in val):
        return (float(val[0]) ** 2 + float(val[1]) ** 2 + float(val[2]) ** 2) > 1e-12
    return False


def parse_top_level_yaml(text: str) -> dict[str, str]:
    """Minimal zero-dependency parser for top-level YAML keys & scalar values."""
    data: dict[str, str] = {}
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if not raw.startswith(" ") and ":" in raw:
            k, v = raw.split(":", 1)
            data[k.strip()] = v.strip().strip('"').strip("'")
    return data



def parse_yaml_section_floats(raw_text: str, section_name: str) -> dict[str, float]:
    """Extract indented numeric `key: value` pairs strictly inside a top-level YAML section."""
    out: dict[str, float] = {}
    in_sec = False
    for line in raw_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not line.startswith((" ", "\t")):
            in_sec = line.startswith(f"{section_name}:")
            continue
        if in_sec:
            m = re.match(r"^\s+([a-zA-Z0-9_]+):\s*([0-9]+(?:\.[0-9]+)?)", line)
            if m:
                out[m.group(1)] = float(m.group(2))
    return out


def extract_expected_3axis_mm(env_dims: dict[str, float]) -> list[float] | None:
    """Derive sorted descending 3-axis envelope [d_max, d_mid, d_min] from a YAML `envelope_mm` dict."""
    if not env_dims:
        return None

    # Circular components (bearings, steppers, round displays)
    circ_d = (
        env_dims.get("official_shell_cradle_diameter")
        or env_dims.get("outer_diameter")
        or env_dims.get("diameter")
        or env_dims.get("body_diameter")
    )
    if circ_d and not (env_dims.get("length") and env_dims.get("width") and env_dims.get("length") != env_dims.get("width")):
        hz = (
            env_dims.get("total_height_with_actuator")
            or env_dims.get("max_height_with_components")
            or (
                (env_dims["body_height"] + env_dims["shaft_length"])
                if ("body_height" in env_dims and "shaft_length" in env_dims)
                else None
            )
            or env_dims.get("thickness_bare_mm")
            or env_dims.get("body_height")
            or env_dims.get("height")
            or (env_dims.get("width") if "outer_diameter" in env_dims else None)
            or env_dims.get("thickness_pcb")
        )
        if hz and hz > 0:
            return sorted([float(circ_d), float(circ_d), float(hz)], reverse=True)

    # Rectangular / prismatic components
    lx_candidates = [
        env_dims.get("flange_total_length"),
        (
            (env_dims["body_length"] + env_dims["shaft_length"])
            if ("body_length" in env_dims and "shaft_length" in env_dims)
            else None
        ),
        env_dims.get("length"),
        env_dims.get("body_length"),
        env_dims.get("x"),
    ]
    lx_vals = [float(v) for v in lx_candidates if v is not None and v > 0]
    lx = max(lx_vals) if lx_vals else None

    ly = (
        env_dims.get("width")
        or env_dims.get("body_width")
        or env_dims.get("body_depth")
        or env_dims.get("y")
    )
    if ly is None and "body_width" in env_dims:
        ly = env_dims["body_width"]
    # For EC11-style cards where body_width + body_depth are both present without length
    if lx is None and "body_width" in env_dims and "body_depth" in env_dims:
        lx = env_dims["body_depth"]
        ly = env_dims["body_width"]

    lz = (
        env_dims.get("total_height_with_actuator")
        or (
            (env_dims["body_height_no_shaft"] + env_dims["shaft_length_above_mount_face"])
            if ("body_height_no_shaft" in env_dims and "shaft_length_above_mount_face" in env_dims)
            else None
        )
        or env_dims.get("max_height_with_components")
        or env_dims.get("body_height")
        or env_dims.get("height")
        or env_dims.get("thickness_pcb")
        or env_dims.get("z")
    )

    if lx and ly and lz:
        return sorted([float(lx), float(ly), float(lz)], reverse=True)
    return None


def check_yaml_glb_twin_parity(
    card_label: str,
    yaml_sku: str,
    env_dims: dict[str, float],
    glb_bbox_zup_mm: list[float],
    *,
    glb_vendor: str = "",
    glb_sku: str = "",
    override_reason: str = "",
    abs_fail_mm: float = 5.0,
    rel_fail_pct: float = 0.25,
    generic_abs_fail_mm: float = 2.0,
    generic_rel_fail_pct: float = 0.15,
) -> tuple[list[str], list[str]]:
    """Verify 3-axis bbox parity between a COTS YAML card and its bound `.glb` digital twin.

    Prevents silent 'wrong digital twin' errors (e.g. a 40x20x11.5 mm SKU card bound to a
    27.3x27.8x4.0 mm generic placeholder `.glb`).
    """
    errors: list[str] = []
    warnings: list[str] = []

    if override_reason:
        return errors, warnings
    if not (isinstance(glb_bbox_zup_mm, list) and len(glb_bbox_zup_mm) == 3):
        return errors, warnings

    expected = extract_expected_3axis_mm(env_dims)
    if not expected:
        return errors, warnings

    actual = sorted([float(v) for v in glb_bbox_zup_mm], reverse=True)
    deltas = [abs(a - e) for a, e in zip(actual, expected)]
    rels = [d / max(e, 1.0) for d, e in zip(deltas, expected)]
    max_abs = max(deltas)
    max_rel = max(rels)

    has_numeric_sku = bool(re.search(r"\b\d{6,}\b", yaml_sku or ""))
    is_generic_unmatched = (glb_vendor.lower() == "generic" and not (glb_sku or "").strip())

    # TWIN-SKU-01: SKU-specific card bound to a mismatched generic SKU-less GLB
    if has_numeric_sku and is_generic_unmatched and any(
        d > generic_abs_fail_mm and r > generic_rel_fail_pct for d, r in zip(deltas, rels)
    ):
        errors.append(
            f"[TWIN-SKU-01] {card_label} (SKU={yaml_sku}) binds generic SKU-less GLB with mismatched "
            f"3-axis bbox: YAML={[round(v, 2) for v in expected]} mm vs GLB={[round(v, 2) for v in actual]} mm "
            f"(max delta={max_abs:.2f} mm / {max_rel*100:.1f}%)."
        )
        return errors, warnings

    # TWIN-BBOX-01: Severe 3-axis geometry mismatch (>5mm AND >25% on any axis)
    # Note: compare top-2 footprint axes strictly; smallest Z axis may differ when CAD excludes pin headers
    # (allow Z-only smaller GLB if top-2 footprint axes match within 2mm & 15%).
    footprint_fail = any(
        deltas[i] > abs_fail_mm and rels[i] > rel_fail_pct for i in (0, 1)
    )
    z_severe_fail = deltas[2] > max(abs_fail_mm, 6.0) and rels[2] > 0.45
    if footprint_fail or z_severe_fail:
        errors.append(
            f"[TWIN-BBOX-01] {card_label} YAML envelope {[round(v, 2) for v in expected]} mm disagrees with "
            f"bound GLB bbox_zup_mm {[round(v, 2) for v in actual]} mm "
            f"(max delta={max_abs:.2f} mm / {max_rel*100:.1f}%). Verify procurement SKU or document model_3d.bbox_override_reason."
        )
    elif any(deltas[i] > 2.5 and rels[i] > 0.20 for i in (0, 1)):
        warnings.append(
            f"[TWIN-BBOX-WARN] {card_label} YAML envelope {[round(v, 2) for v in expected]} mm differs moderately "
            f"from bound GLB {[round(v, 2) for v in actual]} mm (max delta={max_abs:.2f} mm / {max_rel*100:.1f}%)."
        )
    return errors, warnings


def validate_catalog() -> tuple[int, list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    if not CATALOG_ROOT.exists():
        return 0, [f"Missing catalog directory: {CATALOG_ROOT}"], []

    models_by_glb: dict[str, dict] = {}
    mpath = CATALOG_ROOT / "models" / "manifest.json"
    if mpath.is_file():
        try:
            for m_entry in json.loads(mpath.read_text(encoding="utf-8")).get("models") or []:
                if isinstance(m_entry, dict) and m_entry.get("glb"):
                    models_by_glb[str(m_entry["glb"])] = m_entry
        except Exception:
            pass

    yaml_files: list[Path] = []
    for sub in CATALOG_SUBDIRS:
        sub_dir = CATALOG_ROOT / sub
        if sub_dir.exists():
            yaml_files.extend(sorted(sub_dir.glob("*.yaml")))
    if not yaml_files:
        return 0, [f"No COTS YAML files found under {CATALOG_ROOT}"], []

    for yf in yaml_files:
        rel = yf.relative_to(ROOT)
        raw_text = yf.read_text(encoding="utf-8")
        data = parse_top_level_yaml(raw_text)

        missing = REQUIRED_TOP_KEYS - set(data.keys())
        if missing:
            errors.append(f"[CATALOG] {rel} missing required key(s): {', '.join(sorted(missing))}")

        url = data.get("source_url", "")
        if url and not url.startswith(("http://", "https://")):
            errors.append(f"[CATALOG] {rel} invalid source_url: {url}")

        vdate = data.get("verified_date", "")
        if vdate and not re.match(r"^\d{4}-\d{2}-\d{2}$", vdate):
            errors.append(f"[CATALOG] {rel} verified_date must be YYYY-MM-DD, got: {vdate}")

        ev = data.get("evidence_level", "")
        if ev not in VALID_EVIDENCE:
            errors.append(f"[CATALOG] {rel} invalid evidence_level '{ev}' (allowed: {sorted(VALID_EVIDENCE)})")
        elif ev == "E0_unverified":
            warnings.append(f"[CATALOG] {rel} is E0_unverified — tight-fit 3D brackets are blocked until verified.")

        if "model_3d" in data:
            m_glb = re.search(r'(?m)^\s+glb:\s*["\x27]?([^"\x27\n#]+?)["\x27]?\s*$', raw_text)
            if not m_glb:
                errors.append(f"[CATALOG] {rel} declares model_3d but is missing model_3d.glb path")
            else:
                glb_rel = m_glb.group(1).strip()
                glb_path = (CATALOG_ROOT / "models" / glb_rel).resolve()
                if not glb_path.is_file():
                    errors.append(f"[CATALOG] {rel} references missing 3D model: catalog/models/{glb_rel}")
                else:
                    entry = models_by_glb.get(glb_rel)
                    if entry and isinstance(entry.get("bbox_zup_mm"), list):
                        env_dims = parse_yaml_section_floats(raw_text, "envelope_mm")
                        m_ovr = re.search(
                            r'(?m)^\s+bbox_override_reason:\s*["\x27]?([^"\x27\n#]+?)["\x27]?\s*$',
                            raw_text,
                        )
                        t_errs, t_warns = check_yaml_glb_twin_parity(
                            str(rel),
                            data.get("sku", ""),
                            env_dims,
                            entry["bbox_zup_mm"],
                            glb_vendor=str(entry.get("vendor") or ""),
                            glb_sku=str(entry.get("sku") or ""),
                            override_reason=m_ovr.group(1).strip() if m_ovr else "",
                        )
                        errors.extend(t_errs)
                        warnings.extend(t_warns)

        # MULTI-PART-01: Validate tethered_multi_part sub_parts and internal_harnesses
        if data.get("assembly_type") == "tethered_multi_part":
            sub_glbs = re.findall(r'(?m)^\s+glb:\s*["\x27]?([^"\x27\n#]+?)["\x27]?\s*$', raw_text)
            sub_glbs = list(dict.fromkeys(g.strip() for g in sub_glbs))
            if len(sub_glbs) < 2:
                errors.append(
                    f"[MULTI-PART-01] {rel} declares assembly_type=tethered_multi_part but lists fewer than 2 sub_parts GLBs."
                )
            sub_ports_by_id: dict[str, set[str]] = {}
            for g_rel in sub_glbs:
                g_path = (CATALOG_ROOT / "models" / g_rel).resolve()
                if not g_path.is_file():
                    errors.append(f"[MULTI-PART-01] {rel} missing sub_part GLB: catalog/models/{g_rel}")
                m_ent = models_by_glb.get(g_rel)
                if not m_ent:
                    errors.append(f"[MULTI-PART-01] {rel} sub_part GLB not registered in manifest.json: {g_rel}")
                else:
                    m_meta_rel = str(m_ent.get("meta") or "")
                    m_meta_p = (CATALOG_ROOT / "models" / m_meta_rel).resolve() if m_meta_rel else None
                    if m_meta_p and m_meta_p.is_file():
                        try:
                            m_meta = json.loads(m_meta_p.read_text(encoding="utf-8"))
                            pset: set[str] = set()
                            for p in m_meta.get("ports") or []:
                                if isinstance(p, dict) and p.get("id"):
                                    pset.add(str(p["id"]).lower())
                                    for al in p.get("aliases") or []:
                                        pset.add(str(al).lower())
                            sub_ports_by_id[str(m_ent.get("id") or "")] = pset
                        except Exception:
                            pass
            for ep_match in re.finditer(r'(?m)^\s+(?:-\s+)?(?:from|to):\s*["\x27]?([a-zA-Z0-9_-]+)\.([a-zA-Z0-9_-]+)["\x27]?\s*$', raw_text):
                part_id, port_id = ep_match.group(1), ep_match.group(2)
                if part_id not in sub_ports_by_id:
                    errors.append(
                        f"[MULTI-PART-01] {rel} internal_harnesses references unknown sub_part '{part_id}'."
                    )
                elif port_id.lower() not in sub_ports_by_id[part_id]:
                    errors.append(
                        f"[MULTI-PART-01] {rel} internal_harnesses references missing port '{port_id}' on sub_part '{part_id}'."
                    )

    return len(yaml_files), errors, warnings


def validate_models_catalog() -> tuple[int, int, list[str], list[str]]:
    """Validate `catalog/models/manifest.json`, GLB/meta pairs, compliance & calibrated ports."""
    errors: list[str] = []
    warnings: list[str] = []
    models_root = CATALOG_ROOT / "models"
    manifest_path = models_root / "manifest.json"
    if not manifest_path.is_file():
        return 0, 0, [f"[MODELS] Missing COTS 3D model manifest: {manifest_path.relative_to(ROOT)}"], []

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return 0, 0, [f"[MODELS] Invalid JSON in {manifest_path.relative_to(ROOT)}: {exc}"], []

    entries = manifest.get("models")
    if not isinstance(entries, list):
        return 0, 0, ["[MODELS] manifest.json 'models' must be a list"], []

    calibrated_models = 0
    seen_ids: set[str] = set()
    metas_by_id: dict[str, dict] = {}
    meta_dirs_by_id: dict[str, Path] = {}
    ports_by_id: dict[str, set[str]] = {}
    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append(f"[MODELS] Entry #{idx} is not an object")
            continue
        mid = str(entry.get("id") or "").strip()
        if not mid:
            errors.append(f"[MODELS] Entry #{idx} missing 'id'")
            continue
        if mid in seen_ids:
            errors.append(f"[MODELS] Duplicate model id in manifest.json: {mid}")
        seen_ids.add(mid)

        glb_rel = str(entry.get("glb") or "").strip()
        meta_rel = str(entry.get("meta") or "").strip()
        glb_path = (models_root / glb_rel).resolve() if glb_rel else None
        meta_path = (models_root / meta_rel).resolve() if meta_rel else None

        if not glb_rel or not glb_path or not glb_path.is_file():
            errors.append(f"[MODELS] {mid} missing GLB file: catalog/models/{glb_rel}")
        if not meta_rel or not meta_path or not meta_path.is_file():
            errors.append(f"[MODELS] {mid} missing meta file: catalog/models/{meta_rel}")
            continue

        if str(entry.get("status") or "").upper() == "FAIL":
            errors.append(f"[MODELS] {mid} has FAIL compliance status in manifest.json")

        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"[MODELS] {mid} invalid meta JSON: {exc}")
            continue

        metas_by_id[mid] = meta
        meta_dirs_by_id[mid] = meta_path.parent
        port_ids_lower: set[str] = set()
        for p in meta.get("ports") or []:
            if isinstance(p, dict) and p.get("id"):
                port_ids_lower.add(str(p["id"]).strip().lower())
                for al in p.get("aliases") or []:
                    port_ids_lower.add(str(al).strip().lower())
        ports_by_id[mid] = port_ids_lower

        # GLB-UNIT-01: Verify GLB vertex span matches mm scale (catches silent meter-vs-mm 0.001x bugs)
        if glb_path and glb_path.is_file() and isinstance(meta.get("bbox_zup_mm"), list) and len(meta["bbox_zup_mm"]) == 3:
            try:
                raw_glb = glb_path.read_bytes()
                if len(raw_glb) >= 20 and raw_glb[:4] == b"glTF":
                    c0_len = int.from_bytes(raw_glb[12:16], "little")
                    gltf_json = json.loads(raw_glb[20 : 20 + c0_len].decode("utf-8"))
                    pos_spans = []
                    for mesh in gltf_json.get("meshes") or []:
                        for prim in mesh.get("primitives") or []:
                            pi = (prim.get("attributes") or {}).get("POSITION")
                            if pi is not None and 0 <= pi < len(gltf_json.get("accessors") or []):
                                acc = gltf_json["accessors"][pi]
                                if isinstance(acc.get("min"), list) and isinstance(acc.get("max"), list) and len(acc["min"]) == 3:
                                    pos_spans.append(max(abs(float(acc["max"][k]) - float(acc["min"][k])) for k in range(3)))
                    if pos_spans:
                        actual_span = max(pos_spans)
                        expected_span = max(float(v) for v in meta["bbox_zup_mm"])
                        if expected_span >= 5.0 and actual_span < expected_span * 0.05:
                            errors.append(
                                f"[GLB-UNIT-01] {mid} GLB vertex span ({actual_span:.4f}) is ~1000x smaller than "
                                f"meta bbox_zup_mm ({expected_span:.2f} mm) — likely exported in meters instead of mm."
                            )
            except Exception:
                pass

        if str((meta.get("compliance") or {}).get("status") or "").upper() == "FAIL":
            errors.append(f"[MODELS] {mid} has FAIL compliance status in {meta_rel}")

        ports = meta.get("ports") or []
        if isinstance(ports, list) and len(ports) > 0:
            calibrated_models += 1
            for p_idx, p in enumerate(ports):
                if not isinstance(p, dict):
                    errors.append(f"[MODELS] {mid} port #{p_idx} must be an object")
                    continue
                if not str(p.get("id") or "").strip():
                    errors.append(f"[MODELS] {mid} port #{p_idx} missing 'id'")
                pos = p.get("pos_mm")
                if not (isinstance(pos, list) and len(pos) == 3 and all(isinstance(v, (int, float)) for v in pos)):
                    errors.append(f"[MODELS] {mid} port '{p.get('id')}' invalid pos_mm (must be 3 numbers)")
                ax = p.get("axis")
                if not _is_valid_port_axis(ax):
                    errors.append(f"[MODELS] {mid} port '{p.get('id')}' invalid axis '{ax}'")
                pax = p.get("pin_axis")
                if pax is not None and not _is_valid_port_axis(pax):
                    errors.append(f"[MODELS] {mid} port '{p.get('id')}' invalid pin_axis '{pax}'")

        # ACTUATOR-OUT-01: Validate mechanical_outputs[] schema when present
        mech_outputs = meta.get("mechanical_outputs")
        if mech_outputs is not None:
            if not isinstance(mech_outputs, list):
                errors.append(f"[ACTUATOR-OUT-01] {mid} mechanical_outputs must be a list")
            else:
                for mo_idx, mo in enumerate(mech_outputs):
                    if not isinstance(mo, dict):
                        errors.append(f"[ACTUATOR-OUT-01] {mid} mechanical_outputs[{mo_idx}] must be an object")
                        continue
                    if not str(mo.get("id") or "").strip():
                        errors.append(f"[ACTUATOR-OUT-01] {mid} mechanical_outputs[{mo_idx}] missing 'id'")
                    orig = mo.get("origin_mm")
                    if not (isinstance(orig, list) and len(orig) == 3 and all(isinstance(v, (int, float)) for v in orig)):
                        errors.append(f"[ACTUATOR-OUT-01] {mid} mechanical_outputs '{mo.get('id')}' invalid origin_mm (must be 3 numbers)")
                    if not _is_valid_port_axis(mo.get("axis")):
                        errors.append(f"[ACTUATOR-OUT-01] {mid} mechanical_outputs '{mo.get('id')}' invalid axis '{mo.get('axis')}'")

    # MULTI-PART-01 (meta.json pass): enforce canonical tethered_multi_part graph & harnesses
    for mid, meta in metas_by_id.items():
        role = str(meta.get("assembly_role") or "").strip()
        atype = str(meta.get("assembly_type") or "").strip()
        if "__" in mid:
            if role != "companion_part":
                errors.append(
                    f"[MULTI-PART-01] Companion model '{mid}' must declare assembly_role='companion_part' (got '{role or 'missing'}')."
                )
            parent_id = str(meta.get("parent_id") or "").strip()
            if not parent_id or parent_id not in metas_by_id:
                errors.append(
                    f"[MULTI-PART-01] Companion model '{mid}' must declare valid parent_id in manifest.json (got '{parent_id or 'missing'}')."
                )
            else:
                parent_comps = metas_by_id[parent_id].get("companion_parts") or []
                if mid not in parent_comps:
                    errors.append(
                        f"[MULTI-PART-01] Companion model '{mid}' declares parent_id='{parent_id}', "
                        f"but '{parent_id}' does not list '{mid}' in companion_parts."
                    )
            continue

        if atype == "tethered_multi_part" or meta.get("companion_parts"):
            if role != "primary_part":
                errors.append(
                    f"[MULTI-PART-01] Primary multi-body model '{mid}' must declare assembly_role='primary_part' (got '{role or 'missing'}')."
                )
            comp_parts = meta.get("companion_parts") or []
            sub_parts = meta.get("sub_parts") or []
            if not comp_parts and not sub_parts:
                errors.append(
                    f"[MULTI-PART-01] Primary multi-body model '{mid}' must declare non-empty companion_parts or sub_parts."
                )
            for comp_id in comp_parts:
                cid = str(comp_id).strip()
                if cid not in metas_by_id:
                    errors.append(
                        f"[MULTI-PART-01] Primary model '{mid}' references companion '{cid}' not found in manifest.json."
                    )
                else:
                    c_meta = metas_by_id[cid]
                    if str(c_meta.get("assembly_role") or "").strip() != "companion_part":
                        errors.append(
                            f"[MULTI-PART-01] Companion '{cid}' of '{mid}' must declare assembly_role='companion_part'."
                        )
                    if str(c_meta.get("parent_id") or "").strip() != mid:
                        errors.append(
                            f"[MULTI-PART-01] Companion '{cid}' must declare parent_id='{mid}'."
                        )
            for sp in sub_parts:
                if isinstance(sp, dict) and sp.get("glb"):
                    sp_glb = meta_dirs_by_id[mid] / str(sp["glb"])
                    if not sp_glb.is_file():
                        errors.append(
                            f"[MULTI-PART-01] Primary model '{mid}' sub_part '{sp.get('id')}' missing GLB: {sp['glb']}."
                        )
            for h_idx, h in enumerate(meta.get("internal_harnesses") or []):
                if not isinstance(h, dict):
                    errors.append(f"[MULTI-PART-01] '{mid}' internal_harnesses[{h_idx}] must be an object.")
                    continue
                max_len = h.get("max_length_mm", h.get("length_mm"))
                if not isinstance(max_len, (int, float)) or float(max_len) <= 0:
                    errors.append(
                        f"[MULTI-PART-01] '{mid}' internal_harnesses[{h_idx}] must declare positive max_length_mm."
                    )
                h_from = str(h.get("from") or "").strip()
                h_to = str(h.get("to") or "").strip()
                h_ends = h.get("ends")
                if h_from and h_to:
                    for ep_label, ep_val in (("from", h_from), ("to", h_to)):
                        if "." not in ep_val:
                            errors.append(
                                f"[MULTI-PART-01] '{mid}' internal_harnesses[{h_idx}].{ep_label} must use '<model_id>.<port_id>' format (got '{ep_val}')."
                            )
                            continue
                        ep_mod, ep_port = ep_val.split(".", 1)
                        if ep_mod not in ports_by_id:
                            errors.append(
                                f"[MULTI-PART-01] '{mid}' internal_harnesses[{h_idx}].{ep_label} references unknown model '{ep_mod}'."
                            )
                        elif ep_port.lower() not in ports_by_id[ep_mod]:
                            errors.append(
                                f"[MULTI-PART-01] '{mid}' internal_harnesses[{h_idx}].{ep_label} references missing port '{ep_port}' on '{ep_mod}'."
                            )
                elif isinstance(h_ends, list) and len(h_ends) == 2:
                    for ep_val in h_ends:
                        ep_s = str(ep_val).strip()
                        if "." not in ep_s:
                            errors.append(
                                f"[MULTI-PART-01] '{mid}' internal_harnesses[{h_idx}].ends entry must use '<sub_part>.<port_id>' format."
                            )
                            continue
                        _, ep_port = ep_s.split(".", 1)
                        if ep_port.lower() not in ports_by_id.get(mid, set()):
                            errors.append(
                                f"[MULTI-PART-01] '{mid}' internal_harnesses[{h_idx}].ends references missing port '{ep_port}' on '{mid}'."
                            )
                else:
                    errors.append(
                        f"[MULTI-PART-01] '{mid}' internal_harnesses[{h_idx}] must declare canonical 'from'/'to' (or 'ends' for embedded sub_parts)."
                    )

    return len(entries), calibrated_models, errors, warnings


def main() -> int:
    count, errors, warnings = validate_catalog()
    m_count, cal_count, m_errs, m_warns = validate_models_catalog()
    errors.extend(m_errs)
    warnings.extend(m_warns)
    print(f"Checked {count} COTS hardware catalog YAML file(s).")
    print(f"Checked {m_count} COTS 3D GLB model(s) ({cal_count} with calibrated ports).")
    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")
    if errors:
        print(f"Catalog validation FAILED with {len(errors)} error(s) and {len(warnings)} warning(s).")
        return 1
    print(f"Catalog validation PASSED with 0 errors and {len(warnings)} warning(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
