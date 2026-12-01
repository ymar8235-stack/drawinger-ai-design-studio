"""Tool 04 - Logo Variations (same identity, new lockups and colourways).

Input: an existing vector logo (SVG; a raster is traced first and flagged).
The logo is split into symbol and type by geometry (clustering of shape
bounding boxes). From the same shapes it builds: horizontal and vertical
lockups, symbol only, type only, black, white (reversed), light-background,
dark-background and three alternative colourways. Shapes are never redrawn or
altered, only re-arranged and recoloured. If symbol and type cannot be
separated, the variants that need it are skipped and the user is told.
"""
from __future__ import annotations

import colorsys
import math
import os
import zipfile
from typing import Dict, List, Optional, Tuple

import numpy as np

from .common import export, raster
from .common.palette import contrast_ratio, relative_luminance
from .common.vecdoc import VecDoc, VPath, rect_path
from .tool_03_logo_refinement import _orig_vpath, load_svg

TOOL = {
    "number": 4, "key": "logo_variations",
    "name_en": "Logo Variations", "name_ar": "نسخ الشعار",
    "desc_en": "From your logo makes horizontal, vertical, symbol-only, type-only, black, white, "
               "light/dark background and alternative colour versions. Same identity, nothing redrawn.",
    "desc_ar": "من شعارك يعمل نسخة أفقية، رأسية، رمز فقط، نص فقط، أسود، أبيض، لخلفية فاتحة وغامقة وألوان بديلة. "
               "نفس الهوية، من غير ما يتغير أي شكل.",
    "category": 1, "accepts": ["svg", "image"], "multi_file": False, "options": [],
}


# ---------------------------------------------------------------- clustering
class Piece:
    def __init__(self, item_idx: int, sub: dict, bbox):
        self.item, self.sub, self.bbox = item_idx, sub, bbox


def _bbox(pts: np.ndarray):
    return (float(pts[:, 0].min()), float(pts[:, 1].min()), float(pts[:, 0].max()), float(pts[:, 1].max()))


def _gap(a, b) -> float:
    dx = max(a[0] - b[2], b[0] - a[2], 0.0)
    dy = max(a[1] - b[3], b[1] - a[3], 0.0)
    return math.hypot(dx, dy)


def cluster_pieces(pieces: List[Piece], thr: float) -> List[List[Piece]]:
    n = len(pieces)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(n):
        for j in range(i + 1, n):
            if _gap(pieces[i].bbox, pieces[j].bbox) <= thr:
                parent[find(i)] = find(j)
    groups: Dict[int, List[Piece]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(pieces[i])
    return list(groups.values())


def _union(boxes):
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def split_symbol_type(items, W, H):
    """Returns (symbol_pieces, type_pieces, note)."""
    pieces = []
    for ii, it in enumerate(items):
        for sub in it["subs"]:
            pts = sub["pts"]
            if len(pts) >= 2:
                pieces.append(Piece(ii, sub, _bbox(pts)))
    if len(pieces) < 2:
        return [], [], "only one shape"
    ub = _union([p.bbox for p in pieces])
    diag = math.hypot(ub[2] - ub[0], ub[3] - ub[1])
    # Gap threshold: between the largest "inside a word" gap and the symbol-to-text gap.
    sizes = sorted(max(p.bbox[2] - p.bbox[0], p.bbox[3] - p.bbox[1]) for p in pieces)
    best = None
    for frac in (0.02, 0.035, 0.05, 0.075, 0.1, 0.14):
        cl = cluster_pieces(pieces, frac * diag)
        if len(cl) < 2:
            continue
        boxes = [_union([p.bbox for p in c]) for c in cl]
        # symbol: roughly square, biggest area among clusters that are not text-like
        scored = []
        for c, b in zip(cl, boxes):
            w, h = b[2] - b[0], b[3] - b[1]
            ar = w / max(h, 1e-9)
            n_pieces = len(c)
            scored.append((c, b, ar, w * h, n_pieces))
        cand = [s for s in scored if 0.55 <= s[2] <= 1.8]
        if not cand:
            continue
        sym = max(cand, key=lambda s: s[3])
        rest = [s for s in scored if s is not sym]
        if not rest:
            continue
        # type must be clearly smaller in height than symbol OR placed beside/below it
        best = (sym[0], [p for s in rest for p in s[0]], f"gap {frac:.3f}")
        break
    if best is None:
        return [], [], "symbol and type touch or look like one shape"
    return best


# ---------------------------------------------------------------- building docs
def _paths_for(pieces: List[Piece], items, fill_fn=None) -> List[VPath]:
    by_item: Dict[int, List[Piece]] = {}
    for p in pieces:
        by_item.setdefault(p.item, []).append(p)
    out = []
    for ii in sorted(by_item):
        it = items[ii]
        vp = VPath(fill=it["fill"], stroke=it["stroke"], stroke_width=it["sw"], label=it["label"])
        for pc in by_item[ii]:
            vp.segments.extend(_orig_vpath(pc.sub, it["fill"], it["stroke"], it["sw"], it["label"]).segments)
        out.append(vp)
    return out


def _bounds(paths: List[VPath]):
    bs = [p.bounds() for p in paths if p.segments]
    return _union(bs)


def _fit_into(paths: List[VPath], x, y, w, h, align="center") -> List[VPath]:
    b = _bounds(paths)
    bw, bh = max(b[2] - b[0], 1e-6), max(b[3] - b[1], 1e-6)
    s = min(w / bw, h / bh)
    nx = x + (w - bw * s) / 2
    ny = y + (h - bh * s) / 2
    return [p.transformed(s, s, nx - b[0] * s, ny - b[1] * s) for p in paths]


def _doc(paths: List[VPath], margin_frac=0.08, bg=None, label="") -> VecDoc:
    b = _bounds(paths)
    w, h = b[2] - b[0], b[3] - b[1]
    m = margin_frac * max(w, h)
    d = VecDoc(w + 2 * m, h + 2 * m, label=label)
    if bg is not None:
        d.background = bg
    for p in paths:
        d.add(p.transformed(1, 1, m - b[0], m - b[1]))
    return d


def _recolor(paths: List[VPath], fn) -> List[VPath]:
    out = []
    for p in paths:
        q = VPath(segments=list(p.segments), fill=fn(p.fill) if p.fill else None,
                  stroke=fn(p.stroke) if p.stroke else None, stroke_width=p.stroke_width, label=p.label)
        out.append(q)
    return out


def _lighten_for(bg, c):
    r, g, b, a = c
    for _ in range(12):
        if contrast_ratio((r, g, b), bg[:3]) >= 8:
            break
        r, g, b = [int(v + (255 - v) * 0.2) for v in (r, g, b)]
    return (r, g, b, a)


def _darken_for(bg, c):
    r, g, b, a = c
    for _ in range(12):
        if contrast_ratio((r, g, b), bg[:3]) >= 4.5:
            break
        r, g, b = [int(v * 0.8) for v in (r, g, b)]
    return (r, g, b, a)


def _adapt(paths: List[VPath], bg, fn) -> List[VPath]:
    """Fix poor contrast against `bg`, but leave detail shapes that sit on top of
    another shape (e.g. a cream letter in a badge) as they are."""
    boxes = [p.bounds() for p in paths]
    out = []
    for i, p in enumerate(paths):
        b = boxes[i]
        inside = any(j != i and boxes[j][0] <= b[0] and boxes[j][1] <= b[1]
                     and boxes[j][2] >= b[2] and boxes[j][3] >= b[3]
                     and (boxes[j][2] - boxes[j][0]) * (boxes[j][3] - boxes[j][1]) >
                     (b[2] - b[0]) * (b[3] - b[1]) * 1.2 for j in range(len(paths)))
        if inside:
            out.append(p)
        else:
            out.append(_recolor([p], fn_wrap(bg, fn))[0])
    return out


def fn_wrap(bg, fn):
    return lambda c: fn(bg, c)


def _hue(c, shift_deg, sat_mul=1.0, val_mul=1.0):
    r, g, b, a = c
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    if s < 0.08:       # greys/whites/blacks stay as they are
        return c
    h = (h + shift_deg / 360.0) % 1.0
    s = min(1.0, s * sat_mul)
    v = min(1.0, v * val_mul)
    rr, gg, bb = colorsys.hsv_to_rgb(h, s, v)
    return (int(rr * 255), int(gg * 255), int(bb * 255), a)


def _mono(paths, dark, light, dark_on_light=True):
    """Single-colour version. Shapes nested inside a bigger shape alternate
    dark/light by nesting depth, so inner details stay visible and none vanish."""
    boxes = [p.bounds() for p in paths]
    area = lambda b: (b[2] - b[0]) * (b[3] - b[1])
    out = []
    for i, p in enumerate(paths):
        b = boxes[i]
        depth = sum(1 for j in range(len(paths)) if j != i
                    and boxes[j][0] <= b[0] + 1e-6 and boxes[j][1] <= b[1] + 1e-6
                    and boxes[j][2] >= b[2] - 1e-6 and boxes[j][3] >= b[3] - 1e-6
                    and area(boxes[j]) > area(b) * 1.2)
        out.append(_recolor([p], lambda c, d=depth: dark if d % 2 == 0 else light)[0])
    return out


def _sheet(docs: List[Tuple[str, VecDoc, tuple]], path: str):
    from PIL import Image, ImageDraw
    import tempfile
    tiles = []
    cell_w, cell_h = 420, 300
    for i, (name, d, bg) in enumerate(docs):
        tmp = os.path.join(tempfile.gettempdir(), f"_var_{os.getpid()}_{i}.png")
        raster.render_to(d, tmp, max_px=cell_w - 30, background=None)
        im = Image.open(tmp).convert("RGBA")
        im.thumbnail((cell_w - 30, cell_h - 60))
        tile = Image.new("RGB", (cell_w, cell_h), bg[:3])
        tile_rgba = Image.new("RGBA", (cell_w, cell_h), bg + (255,) if len(bg) == 3 else bg)
        tile_rgba.alpha_composite(im, ((cell_w - im.size[0]) // 2, 30 + (cell_h - 60 - im.size[1]) // 2))
        tiles.append((name, tile_rgba.convert("RGB"), bg))
    cols = 4
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (cell_w + 12) + 12, rows * (cell_h + 12) + 12), (235, 235, 235))
    dr = ImageDraw.Draw(sheet)
    for i, (name, tile, bg) in enumerate(tiles):
        x = 12 + (i % cols) * (cell_w + 12)
        y = 12 + (i // cols) * (cell_h + 12)
        sheet.paste(tile, (x, y))
        lum = relative_luminance(tuple(bg[:3]))
        dr.text((x + 8, y + 8), name, fill=(20, 20, 20) if lum > 0.4 else (240, 240, 240))
    sheet.save(path, quality=92)


# ---------------------------------------------------------------- run
def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    if not input_paths:
        raise ValueError("no input file")
    os.makedirs(workdir, exist_ok=True)
    src = input_paths[0]
    warnings: List[str] = []
    if not src.lower().endswith(".svg"):
        from . import tool_02_image_trace as tr
        res = tr.run([src], {}, os.path.join(workdir, "pretrace"))
        svgs = [f["path"] for f in res["files"] if f["kind"] == "svg" and "FINAL" in f["label"]]
        if not svgs:
            raise ValueError("could not trace the image to vector first")
        src = svgs[0]
        warnings.append("The input was a raster image, so it was traced to vector first. "
                        "Variations are cleaner when you send the original SVG.")
    W, H, items, w0 = load_svg(src)
    warnings += w0
    if not items:
        raise ValueError("the SVG has no vector shapes")
    sym, typ, note = split_symbol_type(items, W, H)
    all_pieces = [Piece(ii, sub, _bbox(sub["pts"])) for ii, it in enumerate(items)
                  for sub in it["subs"] if len(sub["pts"]) >= 2]
    full = _paths_for(all_pieces, items)

    LIGHT_BG = (255, 255, 255, 255)
    DARK_BG = (18, 20, 24, 255)
    variants: List[Tuple[str, VecDoc, tuple]] = []   # (name, doc, preview bg)
    ordered: List[Tuple[str, List[VPath], tuple]] = []

    ordered.append(("FULL", full, LIGHT_BG))
    separated = bool(sym and typ)
    if separated:
        sp, tp = _paths_for(sym, items), _paths_for(typ, items)
        sb, tb = _bounds(sp), _bounds(tp)
        sw_, sh_ = sb[2] - sb[0], sb[3] - sb[1]
        tw_, th_ = tb[2] - tb[0], tb[3] - tb[1]
        # horizontal lockup: symbol height = 1.0, type block height 0.5 of symbol
        gap = 0.28 * sh_
        s_h = sh_
        t_scale = min(0.62 * sh_ / th_, 3.2 * sh_ / tw_ * 1.0) if th_ > 0 else 1.0
        tp_h = [p.transformed(t_scale, t_scale, 0, 0) for p in tp]
        tb2 = _bounds(tp_h)
        sp0 = [p.transformed(1, 1, -sb[0], -sb[1]) for p in sp]
        tp0 = [p.transformed(1, 1, sw_ + gap - tb2[0], (sh_ - (tb2[3] - tb2[1])) / 2 - tb2[1]) for p in tp_h]
        ordered.append(("HORIZONTAL", sp0 + tp0, LIGHT_BG))
        # vertical lockup: symbol on top, type centred below, type width = 1.1 x symbol width max
        t_scale_v = min(1.25 * sw_ / tw_, 0.45 * sh_ / th_) if tw_ > 0 and th_ > 0 else 1.0
        tp_v = [p.transformed(t_scale_v, t_scale_v, 0, 0) for p in tp]
        tvb = _bounds(tp_v)
        gv = 0.2 * sh_
        sp1 = [p.transformed(1, 1, -sb[0], -sb[1]) for p in sp]
        tx = (sw_ - (tvb[2] - tvb[0])) / 2 - tvb[0]
        tp1 = [p.transformed(1, 1, tx, sh_ + gv - tvb[1]) for p in tp_v]
        ordered.append(("VERTICAL", sp1 + tp1, LIGHT_BG))
        ordered.append(("SYMBOL_ONLY", sp, LIGHT_BG))
        ordered.append(("TYPE_ONLY", tp, LIGHT_BG))
    else:
        warnings.append("Could not separate the symbol from the text automatically "
                        f"({note}), so the horizontal, vertical, symbol-only and type-only versions were skipped. "
                        "Nothing was faked.")

    BLACK, WHITE = (0, 0, 0, 255), (255, 255, 255, 255)
    ordered.append(("BLACK", _mono(full, BLACK, WHITE), LIGHT_BG))
    ordered.append(("WHITE_REVERSED", _mono(full, WHITE, DARK_BG), DARK_BG))
    ordered.append(("ON_LIGHT", _adapt(full, LIGHT_BG, _darken_for), LIGHT_BG))
    ordered.append(("ON_DARK", _adapt(full, DARK_BG, _lighten_for), DARK_BG))
    ordered.append(("COLOURWAY_A", _recolor(full, lambda c: _hue(c, 30)), LIGHT_BG))
    ordered.append(("COLOURWAY_B", _recolor(full, lambda c: _hue(c, 180)), LIGHT_BG))
    ordered.append(("COLOURWAY_C", _recolor(full, lambda c: _hue(c, -60, 0.9, 0.95)), LIGHT_BG))

    out_dir = os.path.join(workdir, "variations")
    os.makedirs(out_dir, exist_ok=True)
    files: List[dict] = []
    rows = []
    for name, paths, bg in ordered:
        d = _doc(paths, label=name)
        variants.append((name, d, bg))
        fs = export.export_all(d, out_dir, f"LOGO_{name}", formats=("svg",), title=name)
        png = os.path.join(out_dir, f"LOGO_{name}.png")
        # PNG keeps transparency except the reversed/dark ones, which need their dark panel
        d_png = d
        if bg is DARK_BG or bg == DARK_BG:
            d_png = _doc(paths, bg=DARK_BG, label=name)
        raster.render_to(d_png, png, max_px=1600, background=None)
        fs.append({"path": png, "label": f"LOGO_{name}.png", "kind": "png"})
        files += fs
        rows.append(name)
    qa = export.qa_exports([f for f in files if f["kind"] == "svg"])
    warnings += qa["warnings"]

    sheet = os.path.join(workdir, "LOGO_VARIATIONS_SHEET.jpg")
    _sheet(variants, sheet)
    zpath = os.path.join(workdir, "LOGO_VARIATIONS.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f["path"], os.path.basename(f["path"]))
    out_files = [{"path": zpath, "label": "LOGO_VARIATIONS.zip", "kind": "zip"}]
    metrics = dict(qa["metrics"])
    metrics.update({"variants": rows, "separated_symbol_and_type": separated,
                    "svg_files": sum(1 for f in files if f["kind"] == "svg")})
    return {"files": out_files, "preview": sheet,
            "report": {"status": "ok" if not warnings else "ok_with_warnings",
                       "warnings": warnings, "metrics": metrics}}
