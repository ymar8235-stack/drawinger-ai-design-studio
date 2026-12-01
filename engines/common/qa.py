"""QA helpers: validate SVG structure, compare renders, detect regressions."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np


@dataclass
class QAResult:
    ok: bool = True
    warnings: List[str] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)

    def warn(self, msg: str):
        self.warnings.append(msg)


def validate_svg_file(path: str) -> QAResult:
    """Structural SVG checks: parses, has paths, no embedded raster, sane bbox."""
    from defusedxml import ElementTree as DET

    qa = QAResult()
    try:
        tree = DET.parse(path)
    except Exception as exc:
        qa.ok = False
        qa.warn(f"SVG does not parse: {exc}")
        return qa
    root = tree.getroot()
    ns = "{http://www.w3.org/2000/svg}"
    paths = list(root.iter(f"{ns}path")) + list(root.iter("path"))
    images = list(root.iter(f"{ns}image")) + list(root.iter("image"))
    qa.metrics["path_count"] = len(paths)
    qa.metrics["node_count"] = sum(
        len(re.findall(r"[MLCQZ]", p.get("d", ""))) for p in paths)
    if images:
        qa.ok = False
        qa.warn("SVG embeds raster <image> elements — not a true vector file")
    if not paths:
        qa.ok = False
        qa.warn("SVG contains no vector paths")
    w = root.get("width", "")
    h = root.get("height", "")
    qa.metrics["declared_size"] = f"{w}x{h}"
    try:
        if w and float(re.sub(r"[^0-9.]", "", w) or 0) <= 0:
            qa.warn("SVG width is zero/invalid")
    except ValueError:
        qa.warn("SVG width not numeric")
    return qa


def compare_rasters(a: np.ndarray, b: np.ndarray) -> dict:
    """Mean abs diff + PSNR between two RGBA/RGB arrays (resized to match)."""
    from PIL import Image

    if a.shape[:2] != b.shape[:2]:
        b = np.array(Image.fromarray(b).resize((a.shape[1], a.shape[0]),
                                               Image.LANCZOS))
    a3 = a[..., :3].astype(float)
    b3 = b[..., :3].astype(float)
    mad = float(np.mean(np.abs(a3 - b3)))
    mse = float(np.mean((a3 - b3) ** 2)) + 1e-9
    psnr = 10 * np.log10(255 * 255 / mse)
    return {"mean_abs_diff": round(mad, 2), "psnr_db": round(psnr, 2)}
