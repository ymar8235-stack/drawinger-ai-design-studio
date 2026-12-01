"""Tool 07 - Pattern Generator.

Builds a repeatable, seamless pattern from the user's own logo (symbol if it can
be separated, otherwise the whole logo). Real vector throughout: elements are the
logo's own paths, placed on a periodic lattice. Any element that crosses the tile
edge is duplicated on the opposite edge, so the tile repeats with no seam.

Outputs: PATTERN_TILE.svg + .pdf (vector, canvas = one tile), PATTERN_TILE.png
(hi-res seamless tile), PATTERN_PREVIEW_3x3.jpg (tile repeated 3x3).
QA: the 3x3 area is also rendered directly from the lattice (no tile copy) and its
centre is compared with the tile render, to prove the edges connect.
"""
from __future__ import annotations

import math
import os
import random
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image

from .common import export, raster
from .common.palette import rgb_to_hex
from .common.vecdoc import VecDoc, VPath
from .tool_03_logo_refinement import load_svg
from .tool_04_logo_variations import (Piece, _bbox, _bounds, _mono, _paths_for,
                                      _recolor, split_symbol_type)

TOOL = {
    "number": 7, "key": "pattern_generator",
    "name_en": "Pattern Generator", "name_ar": "مولّد الأنماط",
    "desc_en": "Turns your logo (or its symbol) into a seamless repeating pattern: SVG and PDF vector tile, "
               "hi-res PNG tile and a 3x3 preview. Choose layout, density, rotation and colours.",
    "desc_ar": "يحوّل شعارك (أو الرمز بتاعه) لنمط متكرر من غير فواصل: ملف SVG وPDF فيكتور وPNG عالي الجودة "
               "ومعاينة 3×3. تختار الشكل والكثافة والدوران والألوان.",
    "category": 1, "accepts": ["svg", "image"], "multi_file": False,
    "options": [
        {"key": "layout", "default": "halfdrop", "choices": [
            ("grid", "Grid", "شبكة"), ("halfdrop", "Half-drop", "نصف نزلة"),
            ("brick", "Brick", "طوب"), ("mirror", "Mirror", "مرايا"), ("scatter", "Scatter", "عشوائي")]},
        {"key": "density", "default": "normal", "choices": [
            ("sparse", "Sparse", "خفيف"), ("normal", "Normal", "متوسط"), ("dense", "Dense", "كثيف")]},
        {"key": "rotation", "default": "0", "choices": [
            ("0", "Upright", "مستقيم"), ("20", "Tilted", "مائل"), ("45", "Diagonal", "قُطري"),
            ("random", "Random", "عشوائي")]},
        {"key": "colour", "default": "original", "choices": [
            ("original", "Original colours", "ألوان الشعار"), ("mono", "One colour", "لون واحد"),
            ("reversed", "White on brand colour", "أبيض على لون البراند")]},
        {"key": "element", "default": "auto", "choices": [
            ("auto", "Symbol if possible", "الرمز لو أمكن"), ("full", "Whole logo", "الشعار كامل")]},
    ],
}

TILE = 1200.0
FILL = {"sparse": 0.7, "normal": 0.95, "dense": 1.2}


# ------------------------------------------------------------------ loading
def _logo_paths(src: str, element: str, warnings: List[str]) -> List[VPath]:
    if not src.lower().endswith(".svg"):
        from . import tool_02_image_trace as tr
        res = tr.run([src], {}, os.path.join(os.path.dirname(src), "pretrace_pattern"))
        svgs = [f["path"] for f in res["files"] if f["kind"] == "svg" and "FINAL" in f["label"]]
        if not svgs:
            raise ValueError("could not trace the image to vector first")
        src = svgs[0]
        warnings.append("The input was a raster image, so it was traced to vector first. "
                        "Patterns are cleaner from the original SVG.")
    W, H, items, w0 = load_svg(src)
    warnings += w0
    if not items:
        raise ValueError("the SVG has no vector shapes")
    allp = [Piece(i, s, _bbox(s["pts"])) for i, it in enumerate(items)
            for s in it["subs"] if len(s["pts"]) >= 2]
    full = _paths_for(allp, items)
    if element == "full":
        return full
    sym, typ, note = split_symbol_type(items, W, H)
    if sym and typ:
        return _paths_for(sym, items)
    warnings.append("Symbol and type could not be separated, so the whole logo is used as the pattern element.")
    return full


def _dominant_rgb(paths: List[VPath]):
    best, area = (40, 40, 40), -1.0
    for p in paths:
        if p.fill is None:
            continue
        b = p.bounds()
        a = (b[2] - b[0]) * (b[3] - b[1])
        if a > area:
            area, best = a, tuple(p.fill[:3])
    return best


# ------------------------------------------------------------------ lattice
def _instances(layout: str, density: str, rot_opt: str, seed: int):
    """List of (cx, cy, rotation_deg, mirror) inside one tile, plus cell size."""
    k = 4
    c = TILE / k
    rng = random.Random(seed)
    out = []
    base_rot = 0.0 if rot_opt == "random" else float(rot_opt)
    for j in range(k):
        for i in range(k):
            cx, cy = (i + 0.5) * c, (j + 0.5) * c
            rot, mir = base_rot, False
            if layout == "halfdrop" and i % 2 == 1:
                cy += c / 2
            elif layout == "brick" and j % 2 == 1:
                cx += c / 2
            elif layout == "scatter":
                cx += rng.uniform(-0.28, 0.28) * c
                cy += rng.uniform(-0.28, 0.28) * c
            if layout == "mirror":
                mir = (i + j) % 2 == 1
                if mir:
                    rot = -base_rot
            if rot_opt == "random":
                rot = rng.uniform(-180, 180)
            out.append((cx % TILE, cy % TILE, rot, mir))
    return out, c


def _place(element, inst, c, density, unit_r, wrap=True):
    """Return transformed copies (with wrap copies) for one instance."""
    cx, cy, rot, mir = inst
    s = FILL[density] * c / 2 / unit_r          # element radius -> fraction of half-cell
    b = _bounds(element)
    ex, ey = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    out = []
    offs = (-TILE, 0.0, TILE) if wrap else (0.0,)
    for dx in offs:
        for dy in offs:
            px, py = cx + dx, cy + dy
            if px + FILL[density] * c / 2 * 1.05 < 0 or px - FILL[density] * c / 2 * 1.05 > TILE:
                continue
            if py + FILL[density] * c / 2 * 1.05 < 0 or py - FILL[density] * c / 2 * 1.05 > TILE:
                continue
            for p in element:
                q = p.transformed(-s if mir else s, s, -ex * (-s if mir else s), -ey * s)  # centre on origin
                q = q.transformed(1, 1, 0, 0, rot, 0, 0) if rot else q
                q = q.transformed(1, 1, px, py)
                out.append(q)
    return out


def _colourise(element: List[VPath], mode: str):
    """Returns (paths, background or None)."""
    if mode == "mono":
        col = _dominant_rgb(element)
        return _mono(element, (col[0], col[1], col[2], 255), (255, 255, 255, 255)), None
    if mode == "reversed":
        col = _dominant_rgb(element)
        bg = (col[0], col[1], col[2], 255)
        return _mono(element, (255, 255, 255, 255), bg), bg
    return element, None


def _build_doc(element, layout, density, rot, seed, bg, extent=1) -> VecDoc:
    """extent=1: one tile (wrap copies included, canvas crops them).
    extent=3: 3x3 tiles rendered straight from the lattice (independent QA)."""
    insts, c = _instances(layout, density, rot, seed)
    b = _bounds(element)
    unit_r = math.hypot(b[2] - b[0], b[3] - b[1]) / 2
    doc = VecDoc(TILE * extent, TILE * extent, label="PATTERN")
    if bg is not None:
        doc.background = bg
    for ti in range(extent):
        for tj in range(extent):
            for inst in insts:
                for q in _place(element, inst, c, density, unit_r, wrap=(extent == 1)):
                    doc.add(q.transformed(1, 1, ti * TILE, tj * TILE))
    return doc


def _flatten(img: Image.Image, bg=(255, 255, 255)) -> np.ndarray:
    base = Image.new("RGB", img.size, bg)
    base.paste(img, mask=img.split()[3])
    return np.array(base).astype(float)


# ---------------------------------------------------------------------- run
def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    if not input_paths:
        raise ValueError("no input file")
    os.makedirs(workdir, exist_ok=True)
    layout = options.get("layout", "halfdrop")
    density = options.get("density", "normal")
    rot = str(options.get("rotation", "0"))
    colour = options.get("colour", "original")
    element_opt = options.get("element", "auto")
    seed = int(options.get("seed", 11))
    warnings: List[str] = []

    element = _logo_paths(input_paths[0], element_opt, warnings)
    element, bg = _colourise(element, colour)

    doc = _build_doc(element, layout, density, rot, seed, bg, 1)
    files = export.export_all(doc, workdir, "PATTERN_TILE", formats=("svg", "pdf"), title="Pattern tile")
    png = os.path.join(workdir, "PATTERN_TILE.png")
    raster.render_to(doc, png, max_px=2048)
    files.append({"path": png, "label": "PATTERN_TILE.png", "kind": "png"})

    # 3x3 preview built by repeating the rendered tile
    tile_img = Image.open(png).convert("RGBA")
    tw, th = tile_img.size
    big = Image.new("RGBA", (tw * 3, th * 3), (0, 0, 0, 0))
    for i in range(3):
        for j in range(3):
            big.paste(tile_img, (i * tw, j * th))
    flat_bg = (255, 255, 255) if bg is None else tuple(bg[:3])
    prev = Image.new("RGB", big.size, flat_bg)
    prev.paste(big, mask=big.split()[3])
    prev.thumbnail((1800, 1800), Image.LANCZOS)
    ppath = os.path.join(workdir, "PATTERN_PREVIEW_3x3.jpg")
    prev.save(ppath, quality=90)

    # QA 1: edges connect. Render the lattice directly over 3x3 tiles (no tile copy)
    # and compare its middle tile to the tile render.
    qa_scale = 512 / TILE
    d3 = _build_doc(element, layout, density, rot, seed, bg, 3)
    r3 = raster.render(d3, scale=qa_scale, ss=1)
    mid = r3.crop((int(TILE * qa_scale), int(TILE * qa_scale), int(2 * TILE * qa_scale), int(2 * TILE * qa_scale)))
    t1 = raster.render(doc, scale=qa_scale, ss=1)
    a = _flatten(mid, flat_bg)
    b_ = _flatten(t1.resize(mid.size), flat_bg)
    diff = float(np.abs(a - b_).mean())
    # QA 2: seam. Roll the tile by half and compare the centre cross against the
    # average gradient: a broken edge shows up as an abrupt line.
    arr = _flatten(t1, flat_bg).mean(axis=2)
    rolled = np.roll(arr, (arr.shape[0] // 2, arr.shape[1] // 2), axis=(0, 1))
    h2, w2 = rolled.shape
    seam_v = np.abs(rolled[:, w2 // 2] - rolled[:, w2 // 2 - 1]).mean()
    seam_h = np.abs(rolled[h2 // 2] - rolled[h2 // 2 - 1]).mean()
    typical = (np.abs(np.diff(rolled, axis=1)).mean() + np.abs(np.diff(rolled, axis=0)).mean()) / 2
    seamless = diff < 1.5 and max(seam_v, seam_h) <= max(3 * typical, 2.0)

    qa = export.qa_exports([f for f in files if f["kind"] == "svg"])
    status = "ok"
    if not seamless:
        status = "ok_with_warnings"
        warnings.append("Seam check was not clean for this combination; inspect the 3x3 preview before use.")
    if qa.get("ok") is False:
        status = "ok_with_warnings"
        warnings.append("SVG validation reported issues.")
    warnings.append("The vector tile's canvas crops the elements that cross its edge. "
                    "Repeat it as a pattern fill or use the PNG tile; the edges line up.")
    files.append({"path": ppath, "label": "PATTERN_PREVIEW_3x3.jpg", "kind": "jpg"})
    return {"files": files, "preview": ppath,
            "report": {"status": status, "warnings": warnings,
                       "metrics": {"layout": layout, "density": density, "rotation": rot, "colour": colour,
                                   "elements_in_tile": len(doc.paths),
                                   "tile_vs_direct_3x3_mean_diff": round(diff, 3),
                                   "seam_jump_vs_typical": [round(float(max(seam_v, seam_h)), 2), round(float(typical), 2)],
                                   "seamless_check": bool(seamless)}}}
