"""Tool 05 - Brand Colour Extractor.

Reads the colours that are really in an image or SVG logo: dominant, secondary,
accent and background, with HEX, RGB, an estimated CMYK, WCAG contrast, suggested
use, harmony combinations and (only when really present) a detected gradient.
Outputs a preview card (PNG), PALETTE.json and PALETTE.csv.

Honesty notes: CMYK is a naive estimate with no ICC profile, and is labelled so.
Gradients are reported as "detected" only when the pixels show a smooth ramp;
otherwise a gradient between two palette colours is shown as a "suggestion".
"""
from __future__ import annotations

import colorsys
import csv
import json
import os
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .common import validation
from .common.palette import (analogous, complementary, contrast_ratio,
                             rgb_to_cmyk_estimate, rgb_to_hex)

TOOL = {
    "number": 5, "key": "colour_extractor",
    "name_en": "Brand Colour Extractor", "name_ar": "استخراج ألوان البراند",
    "desc_en": "Reads the real colours of your logo or image: dominant, secondary, accent and "
               "background, with HEX, RGB, CMYK estimate, contrast, suggested use and matching palettes.",
    "desc_ar": "يستخرج الألوان الحقيقية من شعارك أو صورتك: الأساسي والثانوي واللون المميز والخلفية، "
               "مع HEX وRGB وتقدير CMYK والتباين واستخدام مقترح وألوان متناسقة.",
    "category": 1, "accepts": ["svg", "image"], "multi_file": False, "options": [],
}

FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "assets", "fonts", "dejavu")
RGB = Tuple[int, int, int]


def _font(size: int, bold=False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    try:
        return ImageFont.truetype(os.path.join(FONT_DIR, name), size)
    except Exception:
        return ImageFont.load_default()


def _dist(a, b) -> float:
    return float(np.linalg.norm(np.array(a, float) - np.array(b, float)))


# ------------------------------------------------------------------ loading
def _load(src: str, warnings: List[str]) -> np.ndarray:
    if src.lower().endswith(".svg"):
        from .tool_03_logo_refinement import load_svg
        from .tool_04_logo_variations import Piece, _bbox, _doc, _paths_for
        from .common import raster
        W, H, items, w0 = load_svg(src)
        warnings += w0
        if not items:
            raise ValueError("the SVG has no vector shapes to read colours from")
        pcs = [Piece(i, s, _bbox(s["pts"])) for i, it in enumerate(items)
               for s in it["subs"] if len(s["pts"]) >= 2]
        doc = _doc(_paths_for(pcs, items), margin_frac=0.0)
        img = raster.render(doc, out_size=(800, 800))
        return np.array(img.convert("RGBA"))
    return validation.load_rgba(src, max_side=900)


# --------------------------------------------------------------- extraction
def _kmeans(pix: np.ndarray, k: int):
    import cv2
    sample = pix
    if len(sample) > 60000:
        sample = sample[np.random.default_rng(7).choice(len(sample), 60000, replace=False)]
    k = max(1, min(k, len(np.unique(sample, axis=0))))
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.5)
    _, lab, cen = cv2.kmeans(sample.astype(np.float32), k, None, crit, 3, cv2.KMEANS_PP_CENTERS)
    cnt = np.bincount(lab.flatten(), minlength=k).astype(float)
    return [(tuple(int(round(v)) for v in cen[i]), cnt[i] / cnt.sum()) for i in range(k)]


def _flat_colours(pix: np.ndarray, merge: float = 26.0, min_share: float = 0.008):
    """Exact-colour mode for flat artwork: count 5-bit bins, drop anti-alias bins,
    merge near duplicates (weighted mean)."""
    q = (pix >> 3).astype(np.int32)
    key = q[:, 0] * 1024 + q[:, 1] * 32 + q[:, 2]
    vals, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
    means = np.zeros((len(vals), 3))
    for ch in range(3):
        means[:, ch] = np.bincount(inv, weights=pix[:, ch].astype(float)) / cnt
    order = np.argsort(-cnt)
    groups: List[list] = []   # [mean(3), count]
    for i in order:
        for g in groups:
            if _dist(g[0], means[i]) < merge:
                tot = g[1] + cnt[i]
                g[0] = (g[0] * g[1] + means[i] * cnt[i]) / tot
                g[1] = tot
                break
        else:
            groups.append([means[i].copy(), float(cnt[i])])
    total = float(cnt.sum())
    res = [(tuple(int(round(v)) for v in g[0]), g[1] / total) for g in groups
           if g[1] / total >= min_share]
    res.sort(key=lambda t: -t[1])
    # drop anti-alias blends: small colours lying on the line between two bigger ones
    keep = []
    for i, (c, sh) in enumerate(res):
        blend = False
        if sh < 0.02:
            big = [r for r in res if r[1] > sh * 2]
            for a in range(len(big)):
                for b in range(a + 1, len(big)):
                    A, B, C = np.array(big[a][0], float), np.array(big[b][0], float), np.array(c, float)
                    d = B - A
                    if not d.any():
                        continue
                    t = np.clip(np.dot(C - A, d) / np.dot(d, d), 0, 1)
                    if np.linalg.norm(A + t * d - C) < 24 and 0.1 < t < 0.9:
                        blend = True
        if not blend:
            keep.append((c, sh))
    return keep, len(vals)


def _sat(c: RGB) -> float:
    return colorsys.rgb_to_hsv(*(v / 255 for v in c))[1]


def _classify(cols, bg_rgb, bg_transparent):
    """cols: [(rgb, share)] by share desc -> list of dict with roles."""
    out = []
    bg_idx = None
    if bg_rgb is not None and not bg_transparent:
        for i, (c, s) in enumerate(cols):
            if _dist(c, bg_rgb) < 30 and s > 0.15:
                bg_idx = i
                break
    fg = [i for i in range(len(cols)) if i != bg_idx]
    roles = {}
    if bg_idx is not None:
        roles[bg_idx] = "background"
    for n, i in enumerate(fg):
        c, s = cols[i]
        if n == 0:
            roles[i] = "dominant"
        elif s < 0.12 and (_sat(c) > 0.45 or n >= 3):
            roles[i] = "accent"
        else:
            roles[i] = "secondary"
    use = {
        "dominant": "Main brand colour: logo, headlines, key buttons and large surfaces.",
        "secondary": "Supporting colour: sections, icons, secondary buttons, text on light backgrounds.",
        "accent": "Highlights only: calls to action, small details, links. Keep it small.",
        "background": "Page or canvas background behind the logo.",
    }
    for i, (c, s) in enumerate(cols):
        w = contrast_ratio(c, (255, 255, 255))
        k = contrast_ratio(c, (0, 0, 0))
        best, ratio = ("white", w) if w >= k else ("black", k)
        out.append({
            "hex": rgb_to_hex(c), "rgb": list(c), "cmyk_estimate": list(rgb_to_cmyk_estimate(c)),
            "share_percent": round(s * 100, 1), "role": roles[i], "suggested_use": use[roles[i]],
            "text_on_it": best, "contrast_ratio": round(ratio, 2),
            "wcag": "AAA" if ratio >= 7 else "AA" if ratio >= 4.5 else "AA large text only" if ratio >= 3 else "fails",
        })
    return out


# ------------------------------------------------------------ combinations
def _hsv_shift(c: RGB, dh=0.0, ds=1.0, dv=1.0) -> RGB:
    h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in c))
    r, g, b = colorsys.hsv_to_rgb((h + dh) % 1.0, min(1, s * ds), min(1, v * dv))
    return (round(r * 255), round(g * 255), round(b * 255))


def _combos(base: RGB) -> Dict[str, List[RGB]]:
    return {
        "complementary": [base, complementary(base)],
        "analogous": [analogous(base)[0], base, analogous(base)[1]],
        "triadic": [base, _hsv_shift(base, 1 / 3), _hsv_shift(base, 2 / 3)],
        "split_complementary": [base, _hsv_shift(base, 150 / 360), _hsv_shift(base, 210 / 360)],
        "tints_and_shades": [_hsv_shift(base, 0, 1, 0.55), _hsv_shift(base, 0, 1, 0.8), base,
                             _hsv_shift(base, 0, 0.6, 1.0), _hsv_shift(base, 0, 0.25, 1.0)],
    }


# ---------------------------------------------------------------- gradient
def _detect_gradient(rgb: np.ndarray, alpha: np.ndarray):
    """Look for a smooth monotone ramp along x, y or diagonal. Returns dict or None."""
    h, w = alpha.shape
    mask = alpha > 200
    if mask.mean() < 0.2:
        return None
    best = None
    for name, coord in (("horizontal", np.tile(np.linspace(0, 1, w), (h, 1))),
                        ("vertical", np.tile(np.linspace(0, 1, h)[:, None], (1, w))),
                        ("diagonal", (np.tile(np.linspace(0, 1, w), (h, 1)) +
                                      np.tile(np.linspace(0, 1, h)[:, None], (1, w))) / 2)):
        means, ok = [], True
        for b in range(8):
            sel = mask & (coord >= b / 8) & (coord < (b + 1) / 8 + (1e-9 if b == 7 else 0))
            if sel.sum() < 40:
                ok = False
                break
            means.append(rgb[sel].mean(axis=0))
        if not ok:
            continue
        means = np.array(means)
        steps = np.linalg.norm(np.diff(means, axis=0), axis=1)
        total = _dist(means[0], means[-1])
        # smooth ramp: big overall change, spread over many steps (not one jump)
        if total > 60 and steps.max() < 0.45 * steps.sum() and (steps > 4).sum() >= 5:
            # direction consistency
            if best is None or total > best[1]:
                best = (name, total, means[0], means[-1])
    if best is None:
        return None
    return {"status": "detected", "direction": best[0],
            "from": rgb_to_hex(tuple(int(v) for v in best[2])),
            "to": rgb_to_hex(tuple(int(v) for v in best[3]))}


# ----------------------------------------------------------------- preview
def _text_col(c):
    return (255, 255, 255) if contrast_ratio(tuple(c), (255, 255, 255)) >= contrast_ratio(tuple(c), (0, 0, 0)) else (0, 0, 0)


def _preview(colours, combos, gradient, src_img: Image.Image, path: str, transparent_bg: bool):
    W = 1600
    rows = len(colours)
    rowh = 150
    top = 330
    H = top + rows * rowh + 60 + 4 * 150 + 120
    im = Image.new("RGB", (W, H), (246, 246, 248))
    d = ImageDraw.Draw(im)
    d.text((50, 36), "Brand Colour Palette", font=_font(46, True), fill=(20, 20, 30))
    d.text((50, 100), "Colours read from the file. CMYK values are estimates (no colour profile).",
           font=_font(22), fill=(90, 90, 100))
    # source thumbnail on checkerboard
    thumb = src_img.copy()
    thumb.thumbnail((300, 140))
    tx, ty = W - 50 - thumb.size[0], 30
    cb = Image.new("RGB", thumb.size, (255, 255, 255))
    cbd = ImageDraw.Draw(cb)
    for yy in range(0, thumb.size[1], 16):
        for xx in range(0, thumb.size[0], 16):
            if (xx // 16 + yy // 16) % 2:
                cbd.rectangle([xx, yy, xx + 15, yy + 15], fill=(225, 225, 225))
    cb.paste(thumb, mask=thumb.split()[3] if thumb.mode == "RGBA" else None)
    im.paste(cb, (tx, ty))
    # wide bar of proportions
    bx, by, bw, bh = 50, 190, W - 100, 70
    x = bx
    tot = sum(c["share_percent"] for c in colours) or 1
    for c in colours:
        w = max(4, int(bw * c["share_percent"] / tot))
        d.rectangle([x, by, min(bx + bw, x + w), by + bh], fill=tuple(c["rgb"]))
        x += w
    d.text((50, 272), "Proportion of the artwork" + ("  (transparent background not counted)" if transparent_bg else ""),
           font=_font(18), fill=(110, 110, 120))
    y = top
    for c in colours:
        d.rounded_rectangle([50, y, 50 + 260, y + rowh - 20], 18, fill=tuple(c["rgb"]), outline=(210, 210, 215))
        d.text((70, y + 20), c["role"].upper(), font=_font(24, True), fill=_text_col(c["rgb"]))
        d.text((70, y + 60), f'{c["share_percent"]}%', font=_font(22), fill=_text_col(c["rgb"]))
        d.text((340, y + 8), c["hex"], font=_font(40, True), fill=(20, 20, 30))
        r, g, b = c["rgb"]
        k = c["cmyk_estimate"]
        d.text((340, y + 62), f"RGB {r}, {g}, {b}     CMYK~ {k[0]} {k[1]} {k[2]} {k[3]}", font=_font(24), fill=(50, 50, 60))
        d.text((340, y + 98), f'Text on it: {c["text_on_it"]}  ({c["contrast_ratio"]}:1, {c["wcag"]})',
               font=_font(20), fill=(90, 90, 100))
        use = c["suggested_use"]
        d.text((900, y + 20), _wrap(use, 38), font=_font(22), fill=(40, 40, 50), spacing=6)
        y += rowh
    y += 20
    d.text((50, y), "Matching palettes from the main colour", font=_font(30, True), fill=(20, 20, 30))
    y += 60
    for name, cl in combos.items():
        if name == "tints_and_shades":
            continue
        d.text((50, y + 12), name.replace("_", " ").title(), font=_font(22), fill=(60, 60, 70))
        for i, c in enumerate(cl):
            d.rectangle([380 + i * 150, y, 380 + i * 150 + 140, y + 56], fill=tuple(c))
            d.text((385 + i * 150, y + 60), rgb_to_hex(tuple(c)), font=_font(16), fill=(70, 70, 80))
        y += 100
    d.text((50, y + 12), "Tints and shades", font=_font(22), fill=(60, 60, 70))
    for i, c in enumerate(combos["tints_and_shades"]):
        d.rectangle([380 + i * 150, y, 380 + i * 150 + 140, y + 56], fill=tuple(c))
        d.text((385 + i * 150, y + 60), rgb_to_hex(tuple(c)), font=_font(16), fill=(70, 70, 80))
    y += 110
    if gradient:
        label = "Gradient detected in the artwork" if gradient["status"] == "detected" else "Gradient suggestion (not in the file)"
        d.text((50, y), f'{label}: {gradient["from"]} to {gradient["to"]}', font=_font(22), fill=(60, 60, 70))
        a, b = _h2r(gradient["from"]), _h2r(gradient["to"])
        for xx in range(700):
            t = xx / 699
            col = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
            d.line([(50 + xx, y + 40), (50 + xx, y + 90)], fill=col)
    im.crop((0, 0, W, min(H, y + 120))).save(path)


def _h2r(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _wrap(t, n):
    words, lines, cur = t.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > n:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    lines.append(cur)
    return "\n".join(lines)


# --------------------------------------------------------------------- run
def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    if not input_paths:
        raise ValueError("no input file")
    os.makedirs(workdir, exist_ok=True)
    warnings: List[str] = []
    arr = _load(input_paths[0], warnings)
    rgb, alpha = arr[..., :3], arr[..., 3]
    opaque = alpha > 16
    transparent_bg = bool((alpha <= 16).mean() > 0.05)
    pix = rgb[opaque]
    if len(pix) < 20:
        raise ValueError("the image is empty or fully transparent")

    cols, nuniq = _flat_colours(pix)
    mode = "exact (flat artwork)"
    if len(cols) > 8 or sum(s for _, s in cols) < 0.9:
        # photo / gradient artwork: cluster instead of counting exact colours
        cols = sorted(_kmeans(pix, 6), key=lambda t: -t[1])
        mode = "clustered (image has many shades)"
        warnings.append("This image has many shades, so the palette is a clustered summary, not exact brand colours.")
    cols = cols[:8]
    if not cols:
        raise ValueError("could not read any colours")
    bg_rgb = None
    if not transparent_bg:
        ring = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
        med = np.median(ring, axis=0)
        if (np.linalg.norm(ring - med, axis=1) < 30).mean() > 0.9:
            bg_rgb = tuple(int(v) for v in med)
    colours = _classify(cols, bg_rgb, transparent_bg)
    base_rgb = tuple((next((c for c in colours if c["role"] == "dominant"), colours[0]))["rgb"])
    combos = _combos(base_rgb)

    gradient = _detect_gradient(rgb, alpha) if nuniq > 12 else None
    fg = [c for c in colours if c["role"] != "background"]
    if gradient is None and len(fg) >= 2:
        gradient = {"status": "suggestion", "direction": "diagonal",
                    "from": fg[0]["hex"], "to": fg[1]["hex"]}

    if transparent_bg:
        warnings.append("The image has a transparent background, so no background colour was reported.")
    if len(colours) == 1:
        warnings.append("Only one colour was found.")
    low = [c["hex"] for c in colours if c["wcag"] in ("fails", "AA large text only")]
    if low:
        warnings.append("Low contrast for text on: " + ", ".join(low) + ". Use these for large shapes, not small text.")

    preview = os.path.join(workdir, "PALETTE_PREVIEW.png")
    src_img = Image.fromarray(arr, "RGBA")
    _preview(colours, combos, gradient, src_img, preview, transparent_bg)

    data = {"mode": mode, "cmyk_note": "CMYK is a naive estimate without an ICC profile; do not use it for print proofing.",
            "colours": colours, "combinations": {k: [rgb_to_hex(tuple(c)) for c in v] for k, v in combos.items()},
            "gradient": gradient}
    jpath = os.path.join(workdir, "PALETTE.json")
    with open(jpath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    cpath = os.path.join(workdir, "PALETTE.csv")
    with open(cpath, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["role", "hex", "r", "g", "b", "c_est", "m_est", "y_est", "k_est", "share_percent",
                     "text_on_it", "contrast", "wcag", "suggested_use"])
        for c in colours:
            wr.writerow([c["role"], c["hex"], *c["rgb"], *c["cmyk_estimate"], c["share_percent"],
                         c["text_on_it"], c["contrast_ratio"], c["wcag"], c["suggested_use"]])
    files = [{"path": preview, "label": "PALETTE_PREVIEW.png", "kind": "png"},
             {"path": jpath, "label": "PALETTE.json", "kind": "json"},
             {"path": cpath, "label": "PALETTE.csv", "kind": "csv"}]
    return {"files": files, "preview": preview,
            "report": {"status": "ok" if not warnings else "ok_with_warnings", "warnings": warnings,
                       "metrics": {"mode": mode, "colours": [f'{c["role"]} {c["hex"]} {c["share_percent"]}%' for c in colours],
                                   "gradient": (gradient or {}).get("status", "none")}}}
