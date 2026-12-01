"""Tool 11 — AI Skin Retouch (highest priority).

Pipeline (all classical + MediaPipe, no generative model touches the face):
  1. face landmarks + skin segmentation -> skin mask with eyes/brows/lips/nostrils/hair protected
  2. blemish detection (local redness in Lab a*, local dark spots in L) -> localised Telea healing
  3. frequency separation -> smooth ONLY the low-frequency layer; texture layer added back at 100%
  4. dodge & burn: low-frequency luminance pulled toward its local median (dark patches lifted,
     hot spots lowered) — evens tone without touching geometry
  5. tone equalisation: redness reduction + skin a*/b* balance (never whitening)
  6. landmark-guided facial highlight lift (forehead/nose/cheekbones), subtle
Modes: natural / commercial. Intensity 0-100 scales every step.
"""
from __future__ import annotations

import os
import cv2
import numpy as np

from .common import io, ops, qa
from .common.models import face_landmarks, skin_mask, LM, region_mask

STEM = "SKIN_RETOUCH"


def _detect_blemishes(img: np.ndarray, skin: np.ndarray, face_scale: float) -> np.ndarray:
    """Candidate blemish mask (uint8 0/255): locally red and/or locally dark small spots."""
    L, a, b = ops.lab(img)
    k = max(9, int(face_scale * 0.045) | 1)
    a_mean = cv2.GaussianBlur(a, (0, 0), k)
    L_mean = cv2.GaussianBlur(L, (0, 0), k)
    redness = a - a_mean                       # pimples/scars are locally red
    darkness = L_mean - L                      # dark spots / comedones
    cand = ((redness > 2.2) | ((darkness > 6.0) & (redness > 0.8))).astype(np.uint8) * 255
    cand = cv2.bitwise_and(cand, (skin * 255).astype(np.uint8))
    # keep only small blobs (temporary marks), never large regions (birthmarks/features)
    n, lab_m, stats, _ = cv2.connectedComponentsWithStats(cand, 8)
    max_area = (face_scale * 0.055) ** 2
    out = np.zeros_like(cand)
    for i in range(1, n):
        if 2 <= stats[i, cv2.CC_STAT_AREA] <= max_area:
            out[lab_m == i] = 255
    out = cv2.dilate(out, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    return out


def _smooth_low_frequency(low: np.ndarray, skin: np.ndarray, strength: float) -> np.ndarray:
    """Even out the low-frequency (tone) layer inside skin only."""
    sm = cv2.bilateralFilter(low, 0, 22, 9)
    sm2 = cv2.GaussianBlur(sm, (0, 0), 3)
    a = (strength * skin)[..., None]
    return low * (1 - a) + sm2 * a


def _dodge_burn(L: np.ndarray, skin: np.ndarray, strength: float) -> np.ndarray:
    """Pull local luminance toward its broad local median (classic D&B, automated)."""
    med = cv2.medianBlur(np.clip(L, 0, 255).astype(np.uint8), 0 if False else 31).astype(np.float32)
    med = cv2.GaussianBlur(med, (0, 0), 15)
    delta = (med - L) * (strength * skin)
    return L + np.clip(delta, -18, 18)


def _tone_equalise(img: np.ndarray, skin: np.ndarray, strength: float) -> np.ndarray:
    """Reduce local redness and balance skin chroma. Never raises global L (no whitening)."""
    L, a, b = ops.lab(img)
    a_mean = cv2.GaussianBlur(a, (0, 0), 25)
    a_new = a - (a - a_mean) * (0.55 * strength * skin)     # calm local redness
    m = skin > 0.5
    if m.sum() > 200:
        a_med = float(np.median(a[m]))
        b_med = float(np.median(b[m]))
        a_new = a_new - (a_new - a_med) * (0.25 * strength * skin)
        b_new = b - (b - b_med) * (0.15 * strength * skin)  # gentle yellow-magenta balance
    return ops.from_lab(L, a_new, b_new)


def _highlight_lift(img: np.ndarray, pts: np.ndarray, skin: np.ndarray, strength: float) -> np.ndarray:
    h, w = img.shape[:2]
    lift = np.zeros((h, w), np.float32)
    for key, wt in (("forehead", 0.9), ("nose_tip", 1.0), ("left_cheek", 0.7), ("right_cheek", 0.7)):
        m = region_mask((h, w), pts, LM[key])
        lift += (m.astype(np.float32) / 255.0) * wt
    lift = cv2.GaussianBlur(np.clip(lift, 0, 1), (0, 0), max(6, h // 60))
    lift = lift * skin
    L, a, b = ops.lab(img)
    L2 = L + lift * (10.0 * strength)                     # soft key light, +10 L max
    return ops.from_lab(L2, a, b)


def retouch(img: np.ndarray, mode: str = "natural", intensity: float = 0.65,
            return_debug: bool = False):
    """Core pipeline on a BGR image. intensity in [0,1]."""
    mode = (mode or "natural").lower()
    commercial = mode == "commercial"
    base_strength = intensity * (1.0 if commercial else 0.72)

    warnings: list[str] = []
    pts = face_landmarks(img)
    skin, info = skin_mask(img, pts)
    if pts is None:
        warnings.append("no face detected; applied body-skin cleanup only, no feature protection/highlight")
    if skin.max() < 0.2:
        warnings.append("very little skin detected; output is near-identical to input")

    h, w = img.shape[:2]
    if pts is not None:
        ys = pts[:, 1]
        face_scale = float(ys.max() - ys.min())
    else:
        face_scale = float(min(h, w)) * 0.5

    work = img[..., :3].copy()
    metrics: dict = {}

    # 2) localised healing of blemishes
    blem = _detect_blemishes(work, skin, face_scale)
    metrics["blemish_spots_found"] = int((cv2.connectedComponents(blem)[0] - 1) if blem.any() else 0)
    if blem.any():
        healed = ops.inpaint_masked(work, blem, "telea", radius=max(2.0, face_scale * 0.01))
        work = ops.blend(work, healed, min(1.0, 0.45 + 0.55 * base_strength),
                         mask=cv2.GaussianBlur(blem.astype(np.float32) / 255, (0, 0), 1.5))

    # 3) frequency separation — smooth lows, keep highs at 100%
    sigma = max(3.0, face_scale / 45.0)
    low, high = ops.frequency_split(work.astype(np.float32), sigma)
    low_s = _smooth_low_frequency(low, skin, 0.55 * base_strength + (0.2 if commercial else 0.0))
    work = np.clip(low_s + high, 0, 255).astype(np.uint8)   # texture restored verbatim

    # 4) dodge & burn on the tone layer only
    L, a, b = ops.lab(work)
    L_db = _dodge_burn(L, skin, 0.5 * base_strength)
    work = ops.from_lab(L_db, a, b)

    # 5) tone equalisation
    work = _tone_equalise(work, skin, 0.6 * base_strength + (0.15 if commercial else 0.0))

    # 6) highlight lift (needs landmarks)
    if pts is not None:
        work = _highlight_lift(work, pts, skin, 0.5 * base_strength)

    # final intensity blend against original
    out = ops.blend(img[..., :3], work, 0.35 + 0.65 * intensity)

    # QA
    skin_bin = (skin > 0.5).astype(np.float32)
    metrics["texture_retention"] = round(qa.texture_retention(img, out, skin_bin), 4)
    ident = qa.identity_check(pts, out, face_landmarks)
    metrics["identity"] = ident
    L0, a0, _ = ops.lab(img)
    L1, a1, _ = ops.lab(out)
    m = skin_bin > 0.5
    if m.any():
        metrics["skin_redness_delta"] = round(float(np.median(a1[m]) - np.median(a0[m])), 3)
        metrics["skin_luminance_delta"] = round(float(np.median(L1[m]) - np.median(L0[m])), 3)
    if metrics["texture_retention"] < 0.75:
        warnings.append(f"texture retention {metrics['texture_retention']} below 0.75 — check for over-smoothing")
    if ident.get("checked") and not ident.get("identity_preserved"):
        warnings.append("identity drift above tolerance — output rejected by QA")

    dbg = {}
    if return_debug:
        dbg = {"skin_mask": (skin * 255).astype(np.uint8), "blemishes": blem}
    return out, warnings, metrics, dbg


def run(input_paths: list[str], options: dict, workdir: str) -> dict:
    """Contract entry point."""
    if not input_paths:
        raise io.InputError("no input image")
    options = options or {}
    mode = str(options.get("mode", "natural"))
    intensity = float(options.get("intensity", 65)) / 100.0 if float(options.get("intensity", 65)) > 1 else float(options.get("intensity", 0.65))
    img, meta = io.load_image(input_paths[0])

    out, warnings, metrics, _ = retouch(img, mode=mode, intensity=intensity)

    preview = io.contact_sheet([img, out], labels=["ORIGINAL", f"RETOUCHED ({mode})"])
    from .common import export
    files = export.export(os.path.join(workdir, "output"), STEM, out, preview,
                          extra_formats=["jpg"])
    status = "ok"
    if any("rejected" in w for w in warnings):
        status = "failed_qa"
    elif warnings:
        status = "ok_with_warnings"
    return {"files": files,
            "preview": files[1]["path"] if len(files) > 1 else files[0]["path"],
            "report": {"status": status, "warnings": warnings,
                       "metrics": {**metrics, "mode": mode, "intensity": intensity,
                                   "input": os.path.basename(input_paths[0])}}}


if __name__ == "__main__":
    import sys, json
    p = sys.argv[1]
    r = run([p], {"mode": sys.argv[2] if len(sys.argv) > 2 else "natural"}, "/tmp/t11")
    print(json.dumps(r["report"], indent=1))
