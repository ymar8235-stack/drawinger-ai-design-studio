"""Tool 18 — AI Upscaler (Real-ESRGAN general x4v3, BSD-3, tiled ONNX on CPU).

2x / 4x native, 8x by chaining. Print-suitability is computed honestly from DPI.
"""
from __future__ import annotations

import os
import cv2
import numpy as np

from .common import io, ops, qa
from .common.models import upscale4_tiled
from .common import export

STEM = "UPSCALED"


def upscale(img: np.ndarray, scale: int = 4, progress=None):
    bgr = img[..., :3]
    warnings: list[str] = []
    if scale not in (2, 4, 8):
        warnings.append(f"requested scale {scale} unsupported; using 4x")
        scale = 4
    passes = {2: 1, 4: 1, 8: 2}[scale]
    out = bgr
    for p in range(passes):
        out = upscale4_tiled(out, progress=progress)
    if scale == 2:
        out = cv2.resize(out, (bgr.shape[1] * 2, bgr.shape[0] * 2), interpolation=cv2.INTER_AREA)
    oh, ow = out.shape[:2]
    # honest scale-aware metrics: consistency of the upscale with its source
    down = cv2.resize(out, (bgr.shape[1], bgr.shape[0]), interpolation=cv2.INTER_AREA)
    consistency = qa.ssim(bgr, down)
    hf_in = qa.hf_energy(bgr)
    hf_out = qa.hf_energy(out) / 4.0   # normalise per-source-pixel
    metrics = {
        "input_size": list(img.shape[:2]),
        "output_size": [ow, oh],
        "scale": scale,
        "source_consistency_ssim": round(consistency, 4),
        "detail_density_gain": round(hf_out / max(hf_in, 1e-6), 3),
        "print_300dpi_inches": [round(ow / 300, 2), round(oh / 300, 2)],
    }
    if ow * oh > 24_000_000:
        warnings.append("output exceeds 24 MP — beyond what most printers/screens need; RAM-safe but heavy to deliver")
    if consistency < 0.85:
        warnings.append(f"source consistency SSIM {consistency:.2f} below 0.85 — upscale drifted from source")
    return out, warnings, metrics


def run(input_paths: list[str], options: dict, workdir: str) -> dict:
    if not input_paths:
        raise io.InputError("no input image")
    options = options or {}
    scale = int(options.get("scale", 4))
    img, _ = io.load_image(input_paths[0], max_side=1024)   # 1024 -> 4096 out max
    out, warnings, metrics = upscale(img, scale)
    # preview: crop-match a 1:1 detail patch comparison
    h, w = img.shape[:2]
    patch = img[h // 4:h // 4 + h // 4, w // 4:w // 4 + w // 4]
    oh, ow = out.shape[:2]
    s = scale
    op = out[oh // 4:oh // 4 + (h // 4) * s, ow // 4:ow // 4 + (w // 4) * s]
    op_view = cv2.resize(op, (patch.shape[1] * 2, patch.shape[0] * 2), interpolation=cv2.INTER_AREA)
    preview = io.contact_sheet([cv2.resize(patch, (patch.shape[1] * 2, patch.shape[0] * 2), interpolation=cv2.INTER_NEAREST), op_view],
                               labels=["ORIGINAL 1:1 (nearest 2x view)", f"UPSCALED x{s} 1:1 detail"])
    files = export.export(os.path.join(workdir, "output"), STEM, out, preview, extra_formats=["jpg"])
    return {"files": files, "preview": files[1]["path"],
            "report": {"status": "ok" if not warnings else "ok_with_warnings",
                       "warnings": warnings, "metrics": metrics}}


if __name__ == "__main__":
    import sys, json
    r = run([sys.argv[1]], {"scale": 2}, "/tmp/t18")
    print(json.dumps(r["report"], indent=1))
