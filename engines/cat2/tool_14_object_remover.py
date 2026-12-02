"""Tool 14 — Object Remover (context-aware inpainting, classical).

Input: image + mask. Mask sources (in bot flow the user brushes over a preview):
  - explicit mask image path (white = remove), or
  - options['mask_boxes'] list of [x0,y0,x1,y1] (normalized or pixels), or
  - options['auto'] = True: remove salient distractor blobs (U^2-Net negative
    regions near borders) — conservative.
Fill: multi-scale Navier-Stokes + Telea polish. Honest scope: small/medium
regions; very large removals would need a licensed diffusion/LaMa-class model
on GPU (flagged partial in the feature matrix).
"""
from __future__ import annotations

import os
import cv2
import numpy as np

from .common import io, ops, qa
from .common.models import u2net_alpha
from .common import export

STEM = "OBJECT_REMOVED"


def build_mask(img: np.ndarray, options: dict, mask_path: str | None = None) -> np.ndarray:
    h, w = img.shape[:2]
    mask = np.zeros((h, w), np.uint8)
    if mask_path:
        m = cv2.imread(mask_path, cv2.IMREAD_GRAYSCALE)
        if m is None:
            raise io.InputError(f"cannot read mask image: {mask_path}")
        mask = (cv2.resize(m, (w, h)) > 127).astype(np.uint8) * 255
    for box in options.get("mask_boxes", []) or []:
        x0, y0, x1, y1 = box
        if max(box) <= 1.0:  # normalized
            x0, x1 = x0 * w, x1 * w
            y0, y1 = y0 * h, y1 * h
        cv2.rectangle(mask, (int(x0), int(y0)), (int(x1), int(y1)), 255, -1)
    if options.get("auto") and mask.sum() == 0:
        alpha = u2net_alpha(img)
        # distractors: small foreground blobs disconnected from the main subject
        fg = (alpha > 0.6).astype(np.uint8)
        n, lab_m, stats, cents = cv2.connectedComponentsWithStats(fg, 8)
        if n > 1:
            areas = stats[1:, cv2.CC_STAT_AREA]
            main = 1 + int(np.argmax(areas))
            for i in range(1, n):
                if i != main and stats[i, cv2.CC_STAT_AREA] < 0.05 * h * w:
                    mask[lab_m == i] = 255
        mask = cv2.dilate(mask, np.ones((9, 9), np.uint8))
    if mask.sum() == 0:
        raise io.InputError("empty removal mask: brush the object to remove or pass mask_boxes")
    # slightly grow the mask so object edges are fully covered
    return cv2.dilate(mask, np.ones((5, 5), np.uint8))


def remove(img: np.ndarray, mask: np.ndarray):
    coverage = float((mask > 0).mean())
    warnings: list[str] = []
    if coverage > 0.25:
        warnings.append(f"removal covers {coverage:.0%} of the image — classical fill may blur; a GPU diffusion inpaint would handle this better")
    # busy-texture check: ring of pixels around the mask
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))
    ring = (cv2.dilate((mask > 0).astype(np.uint8), k) > 0) & ~(mask > 0)
    if ring.sum() > 50:
        gg = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        if float(gg[ring].std()) > 45:
            warnings.append("busy/high-contrast background around the object: classical fill may look smudged; check the preview")
    out = ops.multiscale_inpaint(img, mask)
    # QA: residual edge energy inside filled region vs surroundings
    g = cv2.cvtColor(out, cv2.COLOR_BGR2GRAY).astype(np.float32)
    lap = np.abs(cv2.Laplacian(g, cv2.CV_32F))
    inside = mask > 0
    ring = cv2.dilate(mask, np.ones((15, 15), np.uint8)) > 0
    ring = ring & ~inside
    metrics = {
        "mask_coverage": round(coverage, 4),
        "fill_smoothness_ratio": round(float(lap[inside].mean() / max(lap[ring].mean(), 1e-6)), 3) if ring.any() else None,
    }
    return out, warnings, metrics


def run(input_paths: list[str], options: dict, workdir: str) -> dict:
    if not input_paths:
        raise io.InputError("no input image")
    options = options or {}
    img, _ = io.load_image(input_paths[0])
    mask_path = input_paths[1] if len(input_paths) > 1 else options.get("mask_path")
    mask = build_mask(img, options, mask_path)
    out, warnings, metrics = remove(img, mask)
    vis = img.copy()
    vis[mask > 0] = (0, 0, 255)
    preview = io.contact_sheet([img, vis, out], labels=["ORIGINAL", "MASK", "RESULT"])
    files = export.export(os.path.join(workdir, "output"), STEM, out, preview, extra_formats=["jpg"])
    return {"files": files, "preview": files[1]["path"],
            "report": {"status": "ok" if not warnings else "ok_with_warnings",
                       "warnings": warnings, "metrics": metrics}}


if __name__ == "__main__":
    import sys, json
    opts = {"mask_boxes": [[0.4, 0.4, 0.6, 0.6]]}
    r = run([sys.argv[1]], opts, "/tmp/t14")
    print(json.dumps(r["report"], indent=1))
