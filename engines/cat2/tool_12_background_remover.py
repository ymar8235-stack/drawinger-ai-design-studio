"""Tool 12 — Background Remover.

U^2-Net (Apache-2.0) foreground probability -> trimap -> guided-filter matting
refinement -> edge decontamination -> transparent PNG (+ optional white/custom bg).
Soft alpha is kept everywhere: hair strands survive, no hard-threshold halos.
"""
from __future__ import annotations

import os
import cv2
import numpy as np

from .common import io, ops, qa
from .common.models import u2net_alpha
from .common import export

STEM = "BG_REMOVED"


def remove_background(img: np.ndarray, human_hint: bool | None = None,
                      bg: tuple[int, int, int] | None = None):
    bgr = img[..., :3]
    human = human_hint if human_hint is not None else _looks_like_person(bgr)
    alpha = u2net_alpha(bgr, human=human)
    alpha = ops.refine_alpha(bgr, alpha)
    fg = ops.decontaminate(bgr, alpha)
    rgba = np.dstack([fg, (alpha * 255).astype(np.uint8)])
    warnings: list[str] = []
    cov = float((alpha > 0.5).mean())
    if cov < 0.01:
        warnings.append("almost no foreground detected — subject may be too small or low-contrast")
    elif cov > 0.98:
        warnings.append("model kept almost the whole frame — background may be too similar to subject")
    metrics = {"foreground_coverage": round(cov, 4),
               "halo_score": round(qa.halo_score(fg, alpha), 3),
               **qa.edge_alpha_quality(alpha),
               "model": "u2net_human_seg" if human else "u2net"}
    composite = None
    if bg is not None:
        canvas = np.full_like(bgr, bg, np.uint8)
        a = alpha[..., None]
        composite = np.clip(fg.astype(np.float32) * a + canvas.astype(np.float32) * (1 - a), 0, 255).astype(np.uint8)
    return rgba, composite, alpha, warnings, metrics


def _looks_like_person(bgr: np.ndarray) -> bool:
    """Cheap probe: run the general model; if unsure also run human model and
    pick the one with the more decisive (less flat) alpha."""
    from .common import models as _m
    if _m.LOW_MEM:
        return False  # mediapipe path handles people and objects alike
    a = u2net_alpha(bgr, human=False)
    if a.std() > 0.30:
        return False
    ah = u2net_alpha(bgr, human=True)
    return ah.std() >= a.std()


def run(input_paths: list[str], options: dict, workdir: str) -> dict:
    if not input_paths:
        raise io.InputError("no input image")
    options = options or {}
    img, _ = io.load_image(input_paths[0])
    bg_opt = options.get("background")
    bg = None
    if bg_opt == "white":
        bg = (255, 255, 255)
    elif isinstance(bg_opt, (list, tuple)) and len(bg_opt) == 3:
        bg = tuple(int(c) for c in bg_opt)
    rgba, composite, alpha, warnings, metrics = remove_background(img, bg=bg)

    outdir = os.path.join(workdir, "output")
    os.makedirs(outdir, exist_ok=True)
    files = []
    p = os.path.join(outdir, f"{STEM}_FINAL.png")
    io.save_png(p, rgba)
    files.append({"path": p, "label": "transparent PNG (hi-res)", "kind": "final"})
    shown = composite if composite is not None else rgba
    checker = _checker_preview(rgba)
    preview = io.contact_sheet([img, checker] + ([composite] if composite is not None else []),
                               labels=["ORIGINAL", "CUTOUT (transparency)"] + (["ON NEW BG"] if composite is not None else []))
    pv = os.path.join(outdir, f"{STEM}_PREVIEW.jpg")
    io.save_jpg(pv, preview, quality=92)
    files.append({"path": pv, "label": "preview", "kind": "preview"})
    return {"files": files, "preview": pv,
            "report": {"status": "ok" if not warnings else "ok_with_warnings",
                       "warnings": warnings, "metrics": metrics}}


def _checker_preview(rgba: np.ndarray, cell: int = 24) -> np.ndarray:
    h, w = rgba.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    checker = (((xx // cell) + (yy // cell)) % 2 * 60 + 120).astype(np.uint8)
    bg = cv2.cvtColor(checker, cv2.COLOR_GRAY2BGR).astype(np.float32)
    a = (rgba[..., 3:4].astype(np.float32) / 255)
    return np.clip(rgba[..., :3].astype(np.float32) * a + bg * (1 - a), 0, 255).astype(np.uint8)


if __name__ == "__main__":
    import sys, json
    r = run([sys.argv[1]], {}, "/tmp/t12")
    print(json.dumps(r["report"], indent=1))
