"""Tool 13 — Background Generator (procedural studio/commercial backdrops).

Real rendered backgrounds, not samples: seamless sweep gradients, spotlight,
vignette, colour-temperature control, bokeh texture, perspective floor.
Styles: studio, commercial, product, architectural, outdoor, cinematic,
minimalist, corporate. If a subject image is supplied, the subject is extracted
(U^2-Net) and composited with matched colour temperature + contact shadow.

PARTIAL (honest): free-text generative scenes ("a beach at sunset") need a GPU
diffusion model (SD 1.5, OpenRAIL-M, commercial OK) — not available in this
CPU sandbox. The text prompt currently selects palette/mood keywords only.
"""
from __future__ import annotations

import os
import cv2
import numpy as np

from .common import io, ops
from .common.models import u2net_alpha
from .common import export

STEM = "BACKGROUND"

PALETTES = {
    "studio":      ((52, 52, 56), (190, 190, 196)),
    "commercial":  ((30, 36, 48), (140, 160, 185)),
    "product":     ((245, 245, 247), (215, 218, 224)),
    "architectural": ((38, 42, 50), (150, 158, 172)),
    "outdoor":     ((70, 110, 150), (200, 225, 240)),
    "cinematic":   ((12, 16, 24), (60, 90, 120)),
    "minimalist":  ((250, 250, 250), (232, 232, 234)),
    "corporate":   ((22, 40, 70), (120, 150, 190)),
}

KEYWORD_MOOD = {
    "warm": ((60, 60, 30), (240, 220, 180)), "sunset": ((40, 50, 90), (230, 180, 130)),
    "beach": ((90, 150, 190), (240, 235, 200)), "night": ((8, 10, 18), (50, 70, 110)),
    "green": ((30, 60, 40), (160, 210, 170)), "red": ((40, 30, 90), (210, 170, 190)),
    "blue": ((90, 60, 30), (200, 220, 245)),
}


def _sweep(w: int, h: int, c_dark, c_light, spotlight: float, vignette: float,
           floor: bool, seed: int = 0) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = yy / h
    base = (1 - t[..., None]) * np.array(c_light, np.float32) + t[..., None] * np.array(c_dark, np.float32)
    if spotlight > 0:
        d = np.hypot((xx / w - 0.5) * 1.6, (yy / h - 0.38) * 1.2)
        spot = np.clip(1 - d, 0, 1) ** 1.5 * spotlight
        base += spot[..., None] * 90
    if floor:  # perspective floor line at 72% height
        floor_t = np.clip((t - 0.72) / 0.28, 0, 1)
        base *= (1 - 0.25 * floor_t[..., None])
        line = np.exp(-((t - 0.72) ** 2) / 0.0004) * 18
        base += line[..., None]
    if vignette > 0:
        d = np.hypot((xx / w - 0.5), (yy / h - 0.5)) * 1.9
        base *= (1 - vignette * np.clip(d - 0.55, 0, 1) ** 1.5)[..., None]
    # fine film grain (subtle, avoids banding)
    rng = np.random.default_rng(seed)
    base += rng.normal(0, 1.2, (h, w, 1))
    return np.clip(base, 0, 255).astype(np.uint8)


def _bokeh(bg: np.ndarray, n: int = 40, seed: int = 1) -> np.ndarray:
    h, w = bg.shape[:2]
    rng = np.random.default_rng(seed)
    over = np.zeros((h, w), np.float32)
    for _ in range(n):
        x, y = rng.integers(0, w), rng.integers(0, int(h * 0.7))
        r = int(rng.integers(8, max(9, w // 14)))
        a = float(rng.uniform(0.05, 0.22))
        cv2.circle(over, (x, y), r, float(a), -1)
    over = cv2.GaussianBlur(over, (0, 0), 6)
    # brighten the background where bokeh discs land (channel-safe)
    gain = (1.0 + over * 1.8)[..., None]               # (h,w,1)
    out = np.clip(bg.astype(np.float32) * gain, 0, 255)
    return out.astype(np.uint8)


def generate(options: dict, subject_img: np.ndarray | None = None):
    options = options or {}
    style = str(options.get("style", "studio")).lower()
    w = int(options.get("width", 1200))
    h = int(options.get("height", 1200))
    w = min(max(w, 256), 4096)
    h = min(max(h, 256), 4096)
    warnings: list[str] = []

    prompt = str(options.get("prompt", "")).lower()
    c_dark, c_light = PALETTES.get(style, PALETTES["studio"])
    for kw, pal in KEYWORD_MOOD.items():
        if kw in prompt:
            c_dark, c_light = pal
            break
    if prompt:
        warnings.append("text prompt mapped to palette/mood keywords only; free-form generative scenes need the GPU diffusion add-on (partial feature)")

    spotlight = float(options.get("spotlight", 0.5 if style in ("studio", "product", "commercial") else 0.2))
    vignette = float(options.get("vignette", 0.5 if style in ("cinematic", "studio") else 0.25))
    floor = style in ("product", "studio", "commercial", "architectural")
    c_dark, c_light = tuple(c_dark[::-1]), tuple(c_light[::-1])   # palettes are RGB, OpenCV is BGR
    bg = _sweep(w, h, c_dark, c_light, spotlight, vignette, floor)
    if style in ("cinematic", "outdoor") or "bokeh" in prompt:
        bg = _bokeh(bg)

    metrics = {"style": style, "size": [w, h], "prompt": prompt or None,
               "subject_composited": False}
    out = bg
    if subject_img is not None:
        subj = cv2.resize(subject_img[..., :3], (w, h)) if subject_img.shape[:2] != (h, w) else subject_img[..., :3]
        alpha = u2net_alpha(subj, human=True)
        if (alpha > 0.5).mean() < 0.01:
            alpha = u2net_alpha(subj, human=False)
        # colour-temperature match: scale subject channels toward bg means
        m_bg = bg.reshape(-1, 3).mean(0)
        fg_mask = alpha > 0.5
        if fg_mask.sum() > 50:
            m_fg = subj[fg_mask].mean(0)
            gain = np.clip(m_bg / np.maximum(m_fg, 1e-3), 0.7, 1.4)
            subj = np.clip(subj.astype(np.float32) * ((gain[None, None, :] - 1) * 0.5 + 1), 0, 255).astype(np.uint8)
        # contact shadow: blurred alpha darkening near bottom of subject
        ys = np.where(alpha > 0.5)[0]
        if len(ys):
            bottom = ys.max()
            shadow = np.zeros((h, w), np.float32)
            band = alpha.copy()
            band[:bottom] = 0
            band = cv2.GaussianBlur(np.clip(band, 0, 1), (0, 0), 12)
            shadow = band
            bg = np.clip(bg.astype(np.float32) * (1 - 0.35 * shadow[..., None]), 0, 255).astype(np.uint8)
        a = cv2.GaussianBlur(alpha, (0, 0), 1.2)[..., None]
        out = np.clip(subj.astype(np.float32) * a + bg.astype(np.float32) * (1 - a), 0, 255).astype(np.uint8)
        metrics["subject_composited"] = True
    return out, warnings, metrics


def run(input_paths: list[str], options: dict, workdir: str) -> dict:
    subj = None
    if input_paths:
        subj, _ = io.load_image(input_paths[0])
    out, warnings, metrics = generate(options or {}, subject_img=subj)
    files = export.export(os.path.join(workdir, "output"), STEM, out, out, extra_formats=["jpg"])
    return {"files": files, "preview": files[1]["path"],
            "report": {"status": "ok" if not warnings else "ok_with_warnings",
                       "warnings": warnings, "metrics": metrics}}


if __name__ == "__main__":
    import sys, json
    r = run([sys.argv[1]] if len(sys.argv) > 1 else [], {"style": "product"}, "/tmp/t13")
    print(json.dumps(r["report"], indent=1))
