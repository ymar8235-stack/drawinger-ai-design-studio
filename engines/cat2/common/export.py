"""Uniform export helper: writes FINAL + PREVIEW files with spec naming."""
from __future__ import annotations

import os
import numpy as np
from . import io


def export(outputs_dir: str, stem: str, final: np.ndarray, preview: np.ndarray | None = None,
           extra_formats: list[str] | None = None, jpg_quality: int = 95) -> list[dict]:
    """Save <stem>_FINAL.png (alpha preserved) + <stem>_PREVIEW.jpg (+ optional formats)."""
    os.makedirs(outputs_dir, exist_ok=True)
    files = []
    p = os.path.join(outputs_dir, f"{stem}_FINAL.png")
    io.save_png(p, final)
    files.append({"path": p, "label": "final (PNG, lossless)", "kind": "final"})
    if preview is not None:
        p = os.path.join(outputs_dir, f"{stem}_PREVIEW.jpg")
        io.save_jpg(p, preview, quality=92)
        files.append({"path": p, "label": "preview", "kind": "preview"})
    for fmt in (extra_formats or []):
        fmt = fmt.lower().lstrip(".")
        p = os.path.join(outputs_dir, f"{stem}_FINAL.{fmt}")
        if fmt in ("jpg", "jpeg"):
            io.save_jpg(p, final, quality=jpg_quality)
        elif fmt == "webp":
            io.save_webp(p, final, quality=jpg_quality)
        elif fmt == "png":
            io.save_png(p, final)
        else:
            continue
        files.append({"path": p, "label": f"final ({fmt.upper()})", "kind": "final"})
    return files
