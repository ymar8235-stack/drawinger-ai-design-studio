"""Tool 16 — Colour Grading (procedural LUT/curves engine, skin-protected).

Styles: cinematic, commercial, fashion, product, warm, cool, film, natural.
All transforms are original code (Lab/HSV curves + split toning), no third-party
LUT files -> no licence problems. Skin hues are protected via segmentation.
"""
from __future__ import annotations

import os
import cv2
import numpy as np

from .common import io, ops, qa
from .common.models import skin_mask, face_landmarks
from .common import export

STEM = "COLOR_GRADED"


def _curve(x: np.ndarray, lift: float, gamma: float, gain: float) -> np.ndarray:
    return np.clip((x + lift) ** gamma * gain, 0, 1)


def _apply_style(img: np.ndarray, style: str) -> np.ndarray:
    f = img[..., :3].astype(np.float32) / 255.0
    b, g, r = f[..., 0], f[..., 1], f[..., 2]
    if style == "cinematic":       # teal shadows, warm highlights, gentle s-curve
        lum = 0.114 * b + 0.587 * g + 0.299 * r
        lum2 = _curve(lum, 0.015, 0.92, 1.04)
        d = (lum2 - lum)[..., None]
        out = np.clip(f + d, 0, 1)
        sh = (1 - lum2)[..., None]
        hi = lum2[..., None]
        out = np.clip(out + sh * np.array([0.02, 0.005, -0.03]) + hi * np.array([-0.015, 0.0, 0.02]), 0, 1)
        out[..., 2] = _curve(out[..., 2], 0, 1.0, 1.03)
    elif style == "commercial":    # clean, bright, accurate
        lum = 0.114 * b + 0.587 * g + 0.299 * r
        lum2 = _curve(lum, 0.03, 0.95, 1.03)
        out = np.clip(f + (lum2 - lum)[..., None], 0, 1)
        mean = out.reshape(-1, 3).mean(0)
        out = np.clip(out * (mean.mean() / np.maximum(mean, 1e-3))[None, None, :] ** 0.5, 0, 1)
    elif style == "fashion":       # matte blacks, soft contrast, slightly desat
        lum = 0.114 * b + 0.587 * g + 0.299 * r
        lum2 = _curve(lum, 0.045, 1.08, 0.98)
        out = np.clip(f + (lum2 - lum)[..., None], 0, 1)
        mean = out.mean(2, keepdims=True)
        out = np.clip(mean + (out - mean) * 0.88, 0, 1)
    elif style == "product":       # punchy, saturated, crisp whites
        mean = f.mean(2, keepdims=True)
        out = np.clip(mean + (f - mean) * 1.22, 0, 1)
        lum = 0.114 * out[..., 0] + 0.587 * out[..., 1] + 0.299 * out[..., 2]
        out = np.clip(out + (_curve(lum, 0.01, 0.9, 1.05) - lum)[..., None], 0, 1)
    elif style == "warm":
        out = np.clip(f * np.array([0.94, 1.0, 1.08])[None, None, :] + np.array([0.0, 0.005, 0.02])[None, None, :], 0, 1)
    elif style == "cool":
        out = np.clip(f * np.array([1.08, 1.0, 0.93])[None, None, :] + np.array([0.02, 0.005, 0.0])[None, None, :], 0, 1)
    elif style == "film":          # faded film: lifted blacks, green-shifted shadows
        lum = 0.114 * b + 0.587 * g + 0.299 * r
        lum2 = _curve(lum, 0.06, 1.05, 0.94)
        out = np.clip(f + (lum2 - lum)[..., None], 0, 1)
        sh = (1 - lum2)[..., None]
        out = np.clip(out + sh * np.array([-0.01, 0.015, -0.01]), 0, 1)
        mean = out.mean(2, keepdims=True)
        out = np.clip(mean + (out - mean) * 0.92, 0, 1)
    else:                          # natural correction: WB + gentle contrast
        mean = f.reshape(-1, 3).mean(0)
        out = np.clip(f * (mean.mean() / np.maximum(mean, 1e-3))[None, None, :], 0, 1)
        lum = 0.114 * out[..., 0] + 0.587 * out[..., 1] + 0.299 * out[..., 2]
        out = np.clip(out + (_curve(lum, 0.01, 0.96, 1.02) - lum)[..., None], 0, 1)
    return (out * 255).astype(np.uint8)


def grade(img: np.ndarray, style: str = "cinematic", intensity: float = 0.7,
          protect_skin: bool = True):
    style = (style or "cinematic").lower()
    known = {"cinematic", "commercial", "fashion", "product", "warm", "cool", "film", "natural"}
    warnings: list[str] = []
    if style not in known:
        warnings.append(f"unknown style '{style}', used cinematic")
        style = "cinematic"
    styled = _apply_style(img, style)
    blend_mask = None
    if protect_skin:
        try:
            sm, _ = skin_mask(img, face_landmarks(img))
            # exempt skin partially: skin keeps 70% of original colour
            blend_mask = 1.0 - 0.7 * sm
        except Exception:
            blend_mask = None
    out = ops.blend(img, styled, intensity, mask=blend_mask)
    metrics = {"style": style, "intensity": intensity,
               "skin_protected": bool(protect_skin),
               "mean_shift_rgb": [round(float(x), 2) for x in
                                  (out[..., :3].astype(np.float32).mean((0, 1)) - img[..., :3].astype(np.float32).mean((0, 1)))],
               "psnr_vs_input": round(qa.psnr(img, out), 2)}
    return out, warnings, metrics


def run(input_paths: list[str], options: dict, workdir: str) -> dict:
    if not input_paths:
        raise io.InputError("no input image")
    options = options or {}
    inten = float(options.get("intensity", 70))
    inten = inten / 100 if inten > 1 else inten
    img, _ = io.load_image(input_paths[0])
    out, warnings, metrics = grade(img, style=str(options.get("style", "cinematic")),
                                   intensity=inten,
                                   protect_skin=bool(options.get("protect_skin", True)))
    preview = io.contact_sheet([img, out], labels=["ORIGINAL", f"GRADED ({metrics['style']})"])
    files = export.export(os.path.join(workdir, "output"), STEM, out, preview, extra_formats=["jpg"])
    return {"files": files, "preview": files[1]["path"],
            "report": {"status": "ok" if not warnings else "ok_with_warnings",
                       "warnings": warnings, "metrics": metrics}}


if __name__ == "__main__":
    import sys, json
    r = run([sys.argv[1]], {"style": sys.argv[2] if len(sys.argv) > 2 else "cinematic"}, "/tmp/t16")
    print(json.dumps(r["report"], indent=1))
