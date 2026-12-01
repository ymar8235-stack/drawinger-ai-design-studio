"""Tool 17 — AI Relighting (2.5D shading-ratio relighting, honest classical).

Estimates the existing illumination as a large-scale luminance field (Retinex
idea), removes part of it, and re-applies a synthetic light: directional key,
soft studio, dramatic, or rim light from the subject's alpha edge. Geometry is
never touched — only luminance ratios are re-multiplied. True normal-map /
3D-aware relighting would need a GPU diffusion model (flagged partial).
"""
from __future__ import annotations

import os
import cv2
import numpy as np

from .common import io, ops, qa
from .common.models import u2net_alpha, face_landmarks, LM, region_mask
from .common import export

STEM = "RELIT"


def _shading_field(img: np.ndarray, sigma: float = 60.0) -> np.ndarray:
    g = cv2.cvtColor(img[..., :3], cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    return cv2.GaussianBlur(g, (0, 0), sigma) + 1e-3


def _key_light(shape, direction: str, softness: float = 0.5) -> np.ndarray:
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xx /= w
    yy /= h
    d = {
        "left": 1 - xx, "right": xx, "top": 1 - yy,
        "top-left": 1 - (xx + yy) / 2, "top-right": 1 - (yy + (1 - xx)),
        "front": 1 - np.hypot(xx - 0.5, (yy - 0.45) * 1.2) * 1.3,
    }.get(direction, 1 - (xx + yy) / 2)
    d = np.clip(d, 0, None)
    d = d / (d.max() + 1e-6)
    return cv2.GaussianBlur(d, (0, 0), max(5, int(min(h, w) * 0.06 * (1 + softness))))


def relight(img: np.ndarray, style: str = "soft studio", direction: str = "top-left",
            intensity: float = 0.6, shadow_strength: float = 0.5):
    bgr = img[..., :3]
    style = (style or "soft studio").lower()
    h, w = bgr.shape[:2]
    warnings: list[str] = []

    alpha = u2net_alpha(bgr, human=True)
    if (alpha > 0.5).mean() < 0.01:
        alpha = u2net_alpha(bgr, human=False)
    subj = alpha[..., None]

    shading = _shading_field(bgr)
    L, a, bch = ops.lab(bgr)
    Ln = L / 255.0

    # flatten existing lighting a bit inside the subject
    flat = Ln / (1 + intensity * 0.6 * (shading / shading.mean() - 1))

    key = _key_light((h, w), direction, softness=0.5 if style != "dramatic" else 0.15)
    if style == "soft studio":
        light = 0.85 + 0.45 * key
    elif style == "dramatic":
        light = 0.55 + 1.1 * key
    elif style == "rim":
        edge = (alpha - cv2.erode(alpha, np.ones((9, 9), np.uint8))) * (1.0 - cv2.GaussianBlur(_key_light((h, w), direction), (0, 0), 1) * 0)
        rim = cv2.GaussianBlur(np.clip(edge, 0, 1), (0, 0), 4)
        light = 0.95 + 0.7 * rim
    else:  # facial illumination / environment fallback
        light = 0.8 + 0.5 * key

    # shadow side: darken opposite of key, scaled by shadow_strength
    shadow = 1 - shadow_strength * 0.5 * (1 - key) * (1 if style != "rim" else 0.3)
    subj2 = subj[..., 0]
    relit = flat * (1 - intensity * subj2) + flat * light * shadow * (intensity * subj2)

    out_L = np.clip(relit * 255, 0, 255)
    out = ops.from_lab(out_L, a, bch)
    out = ops.blend(bgr, out, 0.35 + 0.65 * intensity)

    metrics = {"style": style, "direction": direction, "intensity": intensity,
               "subject_coverage": round(float((alpha > 0.5).mean()), 4),
               "identity": qa.identity_check(face_landmarks(bgr), out, face_landmarks),
               "texture_retention": round(qa.texture_retention(bgr, out), 3)}
    if metrics["subject_coverage"] < 0.01:
        warnings.append("no clear subject found — relight applied globally, result may look flat")
    return out, warnings, metrics


def run(input_paths: list[str], options: dict, workdir: str) -> dict:
    if not input_paths:
        raise io.InputError("no input image")
    options = options or {}
    inten = float(options.get("intensity", 60))
    inten = inten / 100 if inten > 1 else inten
    img, _ = io.load_image(input_paths[0])
    out, warnings, metrics = relight(
        img, style=str(options.get("style", "soft studio")),
        direction=str(options.get("direction", "top-left")),
        intensity=inten,
        shadow_strength=float(options.get("shadow_strength", 0.5)))
    preview = io.contact_sheet([img, out], labels=["ORIGINAL", f"RELIT ({metrics['style']}, {metrics['direction']})"])
    files = export.export(os.path.join(workdir, "output"), STEM, out, preview, extra_formats=["jpg"])
    return {"files": files, "preview": files[1]["path"],
            "report": {"status": "ok" if not warnings else "ok_with_warnings",
                       "warnings": warnings, "metrics": metrics}}


if __name__ == "__main__":
    import sys, json
    r = run([sys.argv[1]], {"style": "soft studio", "direction": "top-left"}, "/tmp/t17")
    print(json.dumps(r["report"], indent=1))
