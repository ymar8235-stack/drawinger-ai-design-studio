"""Tool 15 — Photo Enhancer (classical, no invented detail).

denoise -> white balance -> local contrast (CLAHE on L) -> halo-controlled
unsharp (bilateral base) -> optional detail boost. Never hallucinates content.
"""
from __future__ import annotations

import os
import cv2
import numpy as np

from .common import io, ops, qa
from .common import export

STEM = "PHOTO_ENHANCED"


def enhance(img: np.ndarray, strength: float = 0.6, denoise: float = 0.6):
    bgr = img[..., :3]
    warnings: list[str] = []

    # 1) denoise (luminance-mostly, keeps edges)
    h_l = 3 + 6 * denoise
    dn = cv2.fastNlMeansDenoisingColored(bgr, None, h_l, h_l, 7, 21)
    work = ops.blend(bgr, dn, 0.55 * denoise + 0.15)

    # 2) white balance (shades of gray)
    f = work.astype(np.float32)
    p = 6
    means = np.power(np.power(f, p).reshape(-1, 3).mean(0), 1.0 / p)
    gray = float(np.mean(means))
    gains = np.clip(gray / np.maximum(means, 1e-3), 0.75, 1.33)
    work = np.clip(f * gains, 0, 255).astype(np.uint8)

    # 3) local contrast via CLAHE on L
    L, a, b = ops.lab(work)
    clahe = cv2.createCLAHE(clipLimit=1.5 + 1.5 * strength, tileGridSize=(8, 8))
    L2 = clahe.apply(np.clip(L, 0, 255).astype(np.uint8)).astype(np.float32)
    work = ops.from_lab(L * (1 - 0.5 * strength) + L2 * (0.5 * strength), a, b)

    # 4) halo-controlled sharpening: high-pass from bilateral base
    base = cv2.bilateralFilter(work, 0, 18, 7).astype(np.float32)
    high = work.astype(np.float32) - base
    high = np.clip(high, -12, 12)                      # clip kills halos/overshoot
    sharp = np.clip(work.astype(np.float32) + high * (0.8 * strength), 0, 255).astype(np.uint8)

    out = ops.blend(bgr, sharp, 0.4 + 0.6 * strength)

    metrics = {
        "sharpness_gain": round(qa.hf_energy(out) / max(qa.hf_energy(bgr), 1e-6), 3),
        "texture_retention": round(qa.texture_retention(bgr, out), 3),
        "psnr_vs_input": round(qa.psnr(bgr, out), 2),
        "strength": strength,
    }
    if metrics["sharpness_gain"] > 2.5:
        warnings.append("large sharpness gain — inspect for over-processing")
    return out, warnings, metrics


def run(input_paths: list[str], options: dict, workdir: str) -> dict:
    if not input_paths:
        raise io.InputError("no input image")
    options = options or {}
    strength = float(options.get("strength", 60)) / 100 if float(options.get("strength", 60)) > 1 else float(options.get("strength", 0.6))
    img, _ = io.load_image(input_paths[0])
    out, warnings, metrics = enhance(img, strength=strength)
    preview = io.contact_sheet([img, out], labels=["ORIGINAL", "ENHANCED"])
    files = export.export(os.path.join(workdir, "output"), STEM, out, preview, extra_formats=["jpg"])
    return {"files": files, "preview": files[1]["path"],
            "report": {"status": "ok" if not warnings else "ok_with_warnings",
                       "warnings": warnings, "metrics": metrics}}


if __name__ == "__main__":
    import sys, json
    r = run([sys.argv[1]], {}, "/tmp/t15")
    print(json.dumps(r["report"], indent=1))
