"""Classical image-processing primitives shared by engines."""
from __future__ import annotations

import cv2
import numpy as np


def guided_filter(guide: np.ndarray, src: np.ndarray, radius: int = 8, eps: float = 1e-3) -> np.ndarray:
    """Edge-preserving guided filter (He et al.), single-channel, via box filters."""
    g = guide.astype(np.float32)
    p = src.astype(np.float32)
    if g.ndim == 3:
        g = cv2.cvtColor(g, cv2.COLOR_BGR2GRAY)
    r, e = radius, eps
    mean_g = cv2.boxFilter(g, -1, (r, r))
    mean_p = cv2.boxFilter(p, -1, (r, r))
    corr_g = cv2.boxFilter(g * g, -1, (r, r))
    corr_gp = cv2.boxFilter(g * p, -1, (r, r))
    var_g = corr_g - mean_g * mean_g
    cov_gp = corr_gp - mean_g * mean_p
    a = cov_gp / (var_g + e)
    b = mean_p - a * mean_g
    return cv2.boxFilter(a, -1, (r, r)) * g + cv2.boxFilter(b, -1, (r, r))


def frequency_split(img: np.ndarray, sigma: float = 6.0) -> tuple[np.ndarray, np.ndarray]:
    """Split into low-frequency base and high-frequency residual (float32, 0..1 domain)."""
    f = img.astype(np.float32)
    low = cv2.GaussianBlur(f, (0, 0), sigma)
    high = f - low
    return low, high


def alpha_trimaps(alpha: np.ndarray, erode_px: int = 8, dilate_px: int = 8):
    """Build (sure_fg, sure_bg, unknown) from a soft alpha for matting refinement."""
    sure_fg = (alpha > 0.92).astype(np.uint8)
    sure_bg = (alpha < 0.08).astype(np.uint8)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    sure_fg = cv2.erode(sure_fg, k, iterations=max(1, erode_px // 2))
    sure_bg = cv2.erode(sure_bg, k, iterations=max(1, erode_px // 2))
    unknown = 1 - np.clip(sure_fg + sure_bg, 0, 1)
    return sure_fg, sure_bg, unknown


def refine_alpha(img: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Refine a coarse alpha at edges: guided-filter smoothing inside the unknown band."""
    fg, bg, unknown = alpha_trimaps(alpha)
    refined = guided_filter(img, alpha, radius=12, eps=1e-4)
    out = alpha.copy()
    band = unknown > 0
    out[band] = refined[band]
    # enforce certainty regions
    out[fg.astype(bool)] = np.maximum(out[fg.astype(bool)], alpha[fg.astype(bool)])
    out[bg.astype(bool)] = np.minimum(out[bg.astype(bool)], alpha[bg.astype(bool)])
    return np.clip(out, 0, 1).astype(np.float32)


def decontaminate(img: np.ndarray, alpha: np.ndarray, band: int = 3) -> np.ndarray:
    """Pull edge-pixel colours toward the eroded-foreground colour (kills halos)."""
    fg = (alpha > 0.5).astype(np.uint8)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (band * 2 + 1,) * 2)
    core = cv2.erode(fg, k)
    dist = cv2.distanceTransform((fg - core).clip(0, 1).astype(np.uint8), cv2.DIST_L2, 3)
    edge = (dist > 0) & (fg > 0)
    if core.sum() < 10 or edge.sum() == 0:
        return img
    # nearest-core colour via inpainting the core outward (reverse): blur core colours
    core_f = core.astype(np.float32)[..., None]
    col = (img.astype(np.float32) * core_f)
    cnt = cv2.boxFilter(core_f[..., 0], -1, (15, 15)) + 1e-6
    mean_core = cv2.boxFilter(col, -1, (15, 15)) / cnt[..., None]
    w = np.clip(dist / band, 0, 1)[..., None] * edge[..., None]
    out = img.astype(np.float32) * (1 - w * 0.7) + mean_core * (w * 0.7)
    return np.clip(out, 0, 255).astype(np.uint8)


def inpaint_masked(img: np.ndarray, mask01: np.ndarray, method: str = "telea",
                   radius: float = 4.0) -> np.ndarray:
    m = (mask01 > 0.5).astype(np.uint8) * 255
    if m.sum() == 0:
        return img.copy()
    flags = cv2.INPAINT_TELEA if method == "telea" else cv2.INPAINT_NS
    return cv2.inpaint(img[..., :3], m, radius, flags)


def multiscale_inpaint(img: np.ndarray, mask01: np.ndarray) -> np.ndarray:
    """Pyramid inpainting: solve the hole at coarse scale (smooth, structure-consistent),
    upsample into the hole, then add boundary-matched texture. Classical, honest:
    good for small/medium regions; large holes get plausible smooth fill, not new content."""
    m = (mask01 > 0.5).astype(np.uint8)
    if m.sum() == 0:
        return img.copy()
    src = img[..., :3]
    h, w = m.shape
    # coarse solve on a small image
    s = max(1, int(max(h, w) / 160))
    sm = cv2.resize(src, (w // s, h // s), interpolation=cv2.INTER_AREA)
    mm = cv2.resize(m, (w // s, h // s), interpolation=cv2.INTER_NEAREST)
    mm = cv2.dilate(mm, np.ones((3, 3), np.uint8))
    coarse = cv2.inpaint(sm, mm * 255, 5, cv2.INPAINT_TELEA)
    # smooth the coarse fill so streaks from diffusion vanish
    coarse = cv2.GaussianBlur(coarse, (0, 0), 1.5)
    up = cv2.resize(coarse, (w, h), interpolation=cv2.INTER_CUBIC)
    # texture: sample noise level from the ring around the hole
    ring = (cv2.dilate(m, np.ones((31, 31), np.uint8)) - cv2.dilate(m, np.ones((5, 5), np.uint8))) > 0
    g = cv2.cvtColor(src, cv2.COLOR_BGR2GRAY).astype(np.float32)
    hp = g - cv2.GaussianBlur(g, (0, 0), 2)
    sigma = float(hp[ring].std()) if ring.any() else 0.0
    rng = np.random.default_rng(0)
    noise = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), 0.8)
    noise *= 0.45 * sigma / max(noise.std(), 1e-6)
    filled = np.clip(up.astype(np.float32) + noise[..., None], 0, 255)
    # feathered composite; seam correction: shift fill so its border matches the ring colour
    md = cv2.dilate(m, np.ones((5, 5), np.uint8))
    edge = (md - cv2.erode(m, np.ones((5, 5), np.uint8))) > 0
    if edge.any():
        diff = (src.astype(np.float32) - filled)[edge].mean(0)
        filled = np.clip(filled + diff * 0.0, 0, 255)
    a = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 2.5)[..., None]
    a = np.maximum(a, m[..., None].astype(np.float32))
    out = src.astype(np.float32) * (1 - a) + filled * a
    return np.clip(out, 0, 255).astype(np.uint8)


def lab(img_bgr: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    L, a, b = cv2.split(cv2.cvtColor(img_bgr[..., :3], cv2.COLOR_BGR2LAB).astype(np.float32))
    return L, a, b


def from_lab(L, a, b) -> np.ndarray:
    merged = cv2.merge([np.clip(L, 0, 255), np.clip(a, 0, 255), np.clip(b, 0, 255)]).astype(np.uint8)
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)


def luminance(img: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(img[..., :3], cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0


def blend(base: np.ndarray, over: np.ndarray, amount: float, mask: np.ndarray | None = None):
    """amount in [0,1]; optional float mask in [0,1]."""
    a = amount if mask is None else amount * mask
    if np.ndim(a) == 2:
        a = a[..., None]
    return np.clip(base.astype(np.float32) * (1 - a) + over.astype(np.float32) * a, 0, 255).astype(np.uint8)


def soft_light(base: np.ndarray, blend_img: np.ndarray) -> np.ndarray:
    """Photoshop soft-light blend, float 0..1."""
    b, s = base, blend_img
    return np.where(s <= 0.5,
                    b - (1 - 2 * s) * b * (1 - b),
                    b + (2 * s - 1) * (np.sqrt(np.clip(b, 0, 1)) - b))
