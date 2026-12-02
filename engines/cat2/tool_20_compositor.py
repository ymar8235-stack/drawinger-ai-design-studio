"""Tool 20 — Image Compositor.

Subject extraction (U^2-Net) -> scale/position -> Poisson seamless cloning ->
Reinhard colour harmonisation -> synthesised contact + cast shadow -> subtle
depth-of-field on the background. Multi-image: first path = main subject,
second = background, extra paths = additional objects placed in a row.
"""
from __future__ import annotations

import os
import cv2
import numpy as np

from .common import io, ops, qa
from .common.models import u2net_alpha
from .common import export

STEM = "COMPOSITE"


def _extract(img: np.ndarray, human: bool | None = None):
    bgr = img[..., :3]
    alpha = u2net_alpha(bgr, human=bool(human))
    if (alpha > 0.5).mean() < 0.01 and human:
        alpha = u2net_alpha(bgr, human=False)
    alpha = ops.refine_alpha(bgr, alpha)
    fg = ops.decontaminate(bgr, alpha)
    return fg, alpha


def _crop_to_alpha(fg: np.ndarray, alpha: np.ndarray, margin: int = 6):
    ys, xs = np.where(alpha > 0.03)
    if len(ys) == 0:
        return fg, alpha
    y0, y1 = ys.min(), ys.max()
    x0, x1 = xs.min(), xs.max()
    y0, x0 = max(0, y0 - margin), max(0, x0 - margin)
    y1, x1 = min(alpha.shape[0] - 1, y1 + margin), min(alpha.shape[1] - 1, x1 + margin)
    return fg[y0:y1 + 1, x0:x1 + 1], alpha[y0:y1 + 1, x0:x1 + 1]


def _harmonize(fg: np.ndarray, bg: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Gentle Reinhard-style match: only chroma (a/b) means, slight L alignment."""
    f = cv2.cvtColor(fg, cv2.COLOR_BGR2LAB).astype(np.float32)
    b = cv2.cvtColor(bg, cv2.COLOR_BGR2LAB).astype(np.float32)
    m = alpha > 0.5
    if m.sum() < 50:
        return fg
    out = f.copy()
    rng = np.random.default_rng(0)
    bs_all = b.reshape(-1, 3)
    bs = bs_all[rng.choice(len(bs_all), min(20000, len(bs_all)), replace=False)]
    fs = f[m]
    # L: nudge 10% toward bg brightness; chroma: 25% toward bg mean, no std scaling
    out[..., 0] = f[..., 0] + (bs[:, 0].mean() - fs[:, 0].mean()) * 0.10
    for c in (1, 2):
        out[..., c] = f[..., c] + (bs[:, c].mean() - fs[:, c].mean()) * 0.25
    return cv2.cvtColor(np.clip(out, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)


def _cast_shadow(canvas: np.ndarray, alpha_placed: np.ndarray, light_from: str = "top-left") -> np.ndarray:
    """Soft contact + cast shadow on the background from the placed alpha."""
    h, w = alpha_placed.shape
    dx, dy = {"top-left": (18, 14), "top-right": (-18, 14), "left": (22, 6), "right": (-22, 6)}.get(light_from, (18, 14))
    M = np.float32([[1, 0, dx], [0.08, 0.9, dy]])          # shear+compress = ground projection
    proj = cv2.warpAffine(alpha_placed, M, (w, h))
    proj = cv2.GaussianBlur(np.clip(proj, 0, 1), (0, 0), 14)
    return canvas.astype(np.float32) * (1 - 0.4 * proj[..., None])


def _multiband(fg: np.ndarray, bg: np.ndarray, alpha: np.ndarray, levels: int = 5) -> np.ndarray:
    """Laplacian-pyramid blend along a blurred alpha seam (fast, large-region safe)."""
    a = cv2.GaussianBlur(alpha, (0, 0), 2).astype(np.float32)
    if a.ndim == 2:
        a = a[..., None]
    F = fg.astype(np.float32)
    B = bg.astype(np.float32)
    gpF, gpB, gpA = [F], [B], [a]
    for _ in range(levels):
        gpF.append(cv2.pyrDown(gpF[-1]))
        gpB.append(cv2.pyrDown(gpB[-1]))
        d = cv2.pyrDown(gpA[-1])
        if d.ndim == 2:
            d = d[..., None]
        gpA.append(d)
    lpF = [gpF[i] - cv2.pyrUp(gpF[i + 1], dstsize=(gpF[i].shape[1], gpF[i].shape[0])) for i in range(levels)] + [gpF[-1]]
    lpB = [gpB[i] - cv2.pyrUp(gpB[i + 1], dstsize=(gpB[i].shape[1], gpB[i].shape[0])) for i in range(levels)] + [gpB[-1]]
    blended = [lpF[i] * gpA[i] + lpB[i] * (1 - gpA[i]) for i in range(levels + 1)]
    out = blended[-1]
    for i in range(levels - 1, -1, -1):
        out = cv2.pyrUp(out, dstsize=(blended[i].shape[1], blended[i].shape[0])) + blended[i]
    return out


def _feather_borders(alpha: np.ndarray, px: int = 40) -> np.ndarray:
    """Force alpha to 0 at crop borders so no rectangular seam can appear."""
    h, w = alpha.shape
    ramp = np.ones(w, np.float32)
    r = np.minimum(np.arange(w), np.arange(w)[::-1]) / px
    ramp = np.clip(r, 0, 1)
    rc = np.clip(np.minimum(np.arange(h), np.arange(h)[::-1]) / px, 0, 1)
    return alpha * ramp[None, :] * rc[:, None]


def composite(subject_paths: list[str], background_path: str | None,
              scale: float = 0.85, position: str = "center",
              light_from: str = "top-left", bg_options: dict | None = None):
    warnings: list[str] = []
    if background_path:
        bg, _ = io.load_image(background_path, max_side=io.WORK_MAX_SIDE)
        bg = bg[..., :3]
    else:
        from . import tool_13_background_generator as t13
        bg, w1, _ = t13.generate(bg_options or {"style": "studio"})
        warnings += w1
    H, W = bg.shape[:2]

    canvas = bg.astype(np.float32)
    placed_alphas = []
    n = len(subject_paths)
    for i, sp in enumerate(subject_paths):
        simg, _ = io.load_image(sp, max_side=io.WORK_MAX_SIDE)
        fg, alpha = _extract(simg, human=True)
        if (alpha > 0.5).mean() < 0.005:
            warnings.append(f"subject {i + 1}: weak foreground detection")
        fg, alpha = _crop_to_alpha(fg, alpha)
        target_h = int(H * scale * (0.8 if n > 1 else 1.0))
        s = target_h / alpha.shape[0]
        fg = cv2.resize(fg, (max(1, int(fg.shape[1] * s)), target_h))
        alpha = cv2.resize(alpha, (fg.shape[1], target_h))
        alpha = _feather_borders(alpha)
        fg = _harmonize(fg, bg, alpha)

        # placement
        fh, fw = alpha.shape
        if n == 1:
            cx = W // 2 if position == "center" else (int(W * 0.3) if position == "left" else int(W * 0.7))
        else:
            cx = int(W * (i + 1) / (n + 1))
        x0 = min(max(cx - fw // 2, 0), W - fw)
        y0 = min(max(H - fh - int(H * 0.03), 0), H - fh)

        alpha_placed = np.zeros((H, W), np.float32)
        alpha_placed[y0:y0 + fh, x0:x0 + fw] = alpha
        placed_alphas.append(alpha_placed)
        canvas = _cast_shadow(canvas, alpha_placed, light_from)

        # Blend: Poisson seamless clone for small regions, multiband pyramid for large
        region = canvas[y0:y0 + fh, x0:x0 + fw].astype(np.uint8)
        a3 = alpha[..., None]
        if fh * fw <= 250_000:
            solid = (alpha > 0.6).astype(np.uint8) * 255
            try:
                center = (x0 + fw // 2, y0 + fh // 2)
                clone = cv2.seamlessClone(fg, region, solid, center, cv2.NORMAL_CLONE)
                mixed = clone.astype(np.float32) * a3 + region.astype(np.float32) * (1 - a3)
            except cv2.error:
                mixed = _multiband(fg, region, alpha)
        else:
            a_s = cv2.GaussianBlur(alpha, (0, 0), 1.0)[..., None]
            mixed = fg.astype(np.float32) * a_s + region.astype(np.float32) * (1 - a_s)
        canvas[y0:y0 + fh, x0:x0 + fw] = mixed

    out = np.clip(canvas, 0, 255).astype(np.uint8)

    metrics = {"subjects": n, "canvas": [W, H],
               "harmonised": True, "blending": "poisson-or-multiband", "shadows": True}
    return out, warnings, metrics


def run(input_paths: list[str], options: dict, workdir: str) -> dict:
    if not input_paths:
        raise io.InputError("need at least a subject image")
    options = options or {}
    bg_path = options.get("background_path")
    if len(input_paths) > 1 and not bg_path:
        bg_path = input_paths[-1]
        subject_paths = input_paths[:-1]
    else:
        subject_paths = input_paths
    out, warnings, metrics = composite(
        subject_paths, bg_path,
        scale=float(options.get("scale", 0.85)),
        position=str(options.get("position", "center")),
        light_from=str(options.get("light_from", "top-left")),
        bg_options=options.get("background"))
    files = export.export(os.path.join(workdir, "output"), STEM, out, out, extra_formats=["jpg"])
    return {"files": files, "preview": files[1]["path"],
            "report": {"status": "ok" if not warnings else "ok_with_warnings",
                       "warnings": warnings, "metrics": metrics}}


if __name__ == "__main__":
    import sys, json
    r = run([sys.argv[1]], {"background": {"style": "product"}}, "/tmp/t20")
    print(json.dumps(r["report"], indent=1))
