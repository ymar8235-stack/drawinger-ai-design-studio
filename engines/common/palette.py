"""Colour palette extraction and classification (OpenCV k-means on CPU)."""
from __future__ import annotations

import colorsys
from dataclasses import dataclass, asdict
from typing import List, Tuple

import numpy as np

RGB = Tuple[int, int, int]


@dataclass
class PaletteColor:
    hex: str
    rgb: RGB
    cmyk_estimate: Tuple[int, int, int, int]
    share: float           # 0..1 of pixels
    role: str              # dominant|secondary|accent|background
    suggested_use: str


def rgb_to_hex(c: RGB) -> str:
    return "#{:02X}{:02X}{:02X}".format(*c)


def rgb_to_cmyk_estimate(c: RGB) -> Tuple[int, int, int, int]:
    """Naive RGB->CMYK estimate (no ICC profile; labelled as estimate)."""
    r, g, b = [v / 255.0 for v in c]
    k = 1 - max(r, g, b)
    if k >= 1.0:
        return (0, 0, 0, 100)
    c_ = (1 - r - k) / (1 - k)
    m = (1 - g - k) / (1 - k)
    y = (1 - b - k) / (1 - k)
    return tuple(round(v * 100) for v in (c_, m, y, k))


def relative_luminance(c: RGB) -> float:
    def f(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = f(c[0]), f(c[1]), f(c[2])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a: RGB, b: RGB) -> float:
    la, lb = relative_luminance(a), relative_luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def complementary(c: RGB) -> RGB:
    h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in c))
    h = (h + 0.5) % 1.0
    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return (round(r * 255), round(g * 255), round(b * 255))


def analogous(c: RGB) -> List[RGB]:
    h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in c))
    out = []
    for dh in (-30 / 360, 30 / 360):
        r, g, b = colorsys.hsv_to_rgb((h + dh) % 1.0, s, v)
        out.append((round(r * 255), round(g * 255), round(b * 255)))
    return out


def extract(img_rgb: np.ndarray, n_colors: int = 6,
            alpha: np.ndarray = None) -> List[Tuple[RGB, float]]:
    """k-means palette. Returns [(rgb, share)] sorted by share desc."""
    import cv2

    pixels = img_rgb.reshape(-1, 3).astype(np.float32)
    if alpha is not None:
        mask = (alpha.reshape(-1) > 16)
        pixels = pixels[mask]
    if len(pixels) == 0:
        return [((0, 0, 0), 1.0)]
    # subsample for CPU
    if len(pixels) > 60_000:
        idx = np.random.default_rng(7).choice(len(pixels), 60_000, replace=False)
        sample = pixels[idx]
    else:
        sample = pixels
    k = max(1, min(n_colors, len(np.unique(sample.view([('', sample.dtype)] * 3)))))
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.5)
    _, labels, centers = cv2.kmeans(sample, k, None, criteria, 3,
                                    cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.flatten(), minlength=k).astype(float)
    shares = counts / counts.sum()
    order = np.argsort(-shares)
    return [(tuple(int(round(v)) for v in centers[i]), float(shares[i])) for i in order]


def classify(palette: List[Tuple[RGB, float]], img_shape=None,
             border_rgb: RGB = None) -> List[PaletteColor]:
    out: List[PaletteColor] = []
    n = len(palette)
    for i, (rgb, share) in enumerate(palette):
        if i == 0:
            role = "dominant"
        elif border_rgb is not None and _dist(rgb, border_rgb) < 24:
            role = "background"
        elif i < max(2, n // 2):
            role = "secondary"
        else:
            role = "accent"
        use = {
            "dominant": "Primary brand colour — logo, headlines, key surfaces",
            "secondary": "Supporting surfaces, backgrounds of sections, secondary elements",
            "accent": "Calls to action, highlights, small details",
            "background": "Canvas / page background",
        }[role]
        out.append(PaletteColor(rgb_to_hex(rgb), rgb, rgb_to_cmyk_estimate(rgb),
                                round(share, 4), role, use))
    return out


def border_colour(img_rgb: np.ndarray, alpha: np.ndarray = None) -> RGB:
    h, w = img_rgb.shape[:2]
    edges = np.concatenate([
        img_rgb[0, :, :].reshape(-1, 3), img_rgb[-1, :, :].reshape(-1, 3),
        img_rgb[:, 0, :].reshape(-1, 3), img_rgb[:, -1, :].reshape(-1, 3)])
    if alpha is not None:
        aedges = np.concatenate([alpha[0, :], alpha[-1, :], alpha[:, 0], alpha[:, -1]])
        edges = edges[aedges > 16]
    if len(edges) == 0:
        return (255, 255, 255)
    return tuple(int(v) for v in np.median(edges, axis=0))


def _dist(a: RGB, b: RGB) -> float:
    return float(np.linalg.norm(np.array(a, dtype=float) - np.array(b, dtype=float)))


def to_jsonable(colors: List[PaletteColor]) -> List[dict]:
    return [asdict(c) for c in colors]
