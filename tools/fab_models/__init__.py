"""ai-digital-fabrication COTS 3D Model Ingestion & Compliance Toolkit (MIT License).

Provides:
  - `glb_io`: Zero-dependency pure-stdlib GLB 2.0 parser (Y-Up -> ai-df Z-Up).
  - `convert_model`: Single-model normalizer (STEP/IGES/STL/GLB/ZIP -> .glb + Z-Up .envelope.stl + .meta.json).
  - `batch_convert`: Batch ingestion & compliance audit pipeline + offline HTML contact sheet.
"""

from .glb_io import inspect_glb_summary, parse_glb_to_zup_submeshes

__all__ = ["inspect_glb_summary", "parse_glb_to_zup_submeshes"]
