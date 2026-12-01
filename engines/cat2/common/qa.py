"""QA metrics used by every engine's report."""
from __future__ import annotations

import cv2
import numpy as np


def psnr(a: np.ndarray, b: np.ndarray) -> float:
    a = a[..., :3].astype(np.float32)
    b = b[..., :3].astype(np.float32)
    mse = np.mean((a - b) ** 2)
    return 99.0 if mse < 1e-9 else float(10 * np.log10(255.0 ** 2 / mse))


def ssim(a: np.ndarray, b: np.ndarray) -> float:
    from skimage.metrics import structural_similarity
    ga = cv2.cvtColor(a[..., :3], cv2.COLOR_BGR2GRAY)
    gb = cv2.cvtColor(b[..., :3], cv2.COLOR_BGR2GRAY)
    return float(structural_similarity(ga, gb))


def hf_energy(img: np.ndarray, mask: np.ndarray | None = None) -> float:
    """High-frequency (texture) energy; used to prove pores/texture survived."""
    g = cv2.cvtColor(img[..., :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
    low = cv2.GaussianBlur(g, (0, 0), 4)
    hf = g - low
    if mask is not None:
        m = mask > 0.5
        return float(np.mean(np.abs(hf[m]))) if m.any() else 0.0
    return float(np.mean(np.abs(hf)))


def texture_retention(before: np.ndarray, after: np.ndarray, mask: np.ndarray | None = None) -> float:
    """Ratio of after/before texture energy. 1.0 = perfectly preserved."""
    e0 = hf_energy(before, mask)
    e1 = hf_energy(after, mask)
    return 1.0 if e0 < 1e-6 else float(e1 / e0)


def identity_check(pts_before: np.ndarray | None, img_after: np.ndarray, face_landmarks_fn) -> dict:
    """Re-detect landmarks on the output and measure geometric drift (px, normalised)."""
    if pts_before is None:
        return {"checked": False, "reason": "no face in input"}
    pts_after = face_landmarks_fn(img_after)
    if pts_after is None:
        return {"checked": False, "reason": "face not re-detected in output", "drift_px": None}
    h, w = img_after.shape[:2]
    diag = float(np.hypot(h, w))
    drift = float(np.mean(np.linalg.norm(pts_after - pts_before, axis=1)))
    return {"checked": True, "drift_px": round(drift, 3),
            "drift_rel": round(drift / diag, 6),
            "identity_preserved": drift / diag < 0.01}


def halo_score(img: np.ndarray, alpha: np.ndarray, band: int = 4) -> float:
    """Mean colour discontinuity along the matte edge (lower = cleaner cutout)."""
    a = (alpha > 0.5).astype(np.uint8)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (band * 2 + 1,) * 2)
    ring = cv2.dilate(a, k) - cv2.erode(a, k)
    if ring.sum() == 0:
        return 0.0
    g = cv2.cvtColor(img[..., :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1)
    mag = np.hypot(gx, gy)
    return float(np.mean(mag[ring > 0]))


def edge_alpha_quality(alpha: np.ndarray) -> dict:
    """Fraction of semi-transparent edge pixels (hair strands) kept."""
    semi = ((alpha > 0.05) & (alpha < 0.95)).mean()
    return {"semi_transparent_edge_ratio": round(float(semi), 4)}


def file_ok(path: str, expect_alpha: bool = False) -> dict:
    img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    ok = img is not None and img.size > 0
    return {"path": path, "readable": bool(ok),
            "shape": list(img.shape) if ok else None,
            "has_alpha": bool(ok and img.ndim == 3 and img.shape[2] == 4)}
