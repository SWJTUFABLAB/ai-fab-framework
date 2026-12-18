"""Stage 1 Massing-First Concept Rendering & Graceful Degradation Toolkit.

Single deterministic backbone:
  1. greybox_render.py  — Pure-Python (NumPy+PIL) 3/4 studio clay renderer &
                          exact 1:1 parallel orthographic 3-view exporter.
  2. concept_render.py  — Startup image-gen capability probe, greybox-guided
                          image-to-image (guided_i2i) renderer, graceful
                          clay_fallback, and one-command project upgrade.
"""

__all__ = ["greybox_render", "concept_render"]
