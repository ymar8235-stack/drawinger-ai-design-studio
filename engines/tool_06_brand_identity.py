"""Tool 06 - Brand Identity Generator.

Takes the user's approved logo and builds one consistent identity around it:
logo use, colour system (read from the logo), typography pairing, graphic
elements, pattern, social templates, stationery (business card, letterhead,
envelope) and a packaging front. The logo is reused exactly: its own paths,
only scaled and recoloured to the reversed/white versions from tool 04.
No logo is redrawn or approximated.

Honest scope: stationery, social and packaging are flat vector layouts with
placeholder text, not photographic mockups (tool 08 does realistic scenes).

Outputs: BRAND_IDENTITY.zip (all assets), two board pages (PNG + vector PDF)
and the board preview. Every layout is a VecDoc, exported as SVG + PNG.
"""
from __future__ import annotations

import colorsys
import json
import math
import os
import zipfile
from typing import Dict, List, Tuple

from .common import export, fonts
from .common.palette import contrast_ratio, rgb_to_hex
from .common.vecdoc import VecDoc, VPath, circle_path, rect_path
from .tool_03_logo_refinement import load_svg
from .tool_04_logo_variations import Piece, _bbox, _bounds, _fit_into, _mono, _paths_for, _recolor
from .tool_09_typography_assistant import PAIRS, TONES

TOOL = {
    "number": 6, "key": "brand_identity",
    "name_en": "Brand Identity Generator", "name_ar": "مولّد هوية البراند",
    "desc_en": "Send your logo. It builds a full identity around it: colour system, typography, graphic elements, "
               "pattern, social templates, business card, letterhead, envelope and packaging front. "
               "Your logo is reused exactly. Layouts are flat designs with placeholder text, not photo mockups.",
    "desc_ar": "ابعت شعارك وهيتعمل حواليه هوية كاملة: نظام ألوان، خطوط، عناصر جرافيك، نمط، قوالب سوشيال، كارت، "
               "ورقة رسمية، ظرف وواجهة عبوة. الشعار بيتستخدم زي ما هو. التصاميم مسطّحة بنصوص مؤقتة، مش موك أب فوتو.",
    "category": 1, "accepts": ["svg", "image"], "multi_file": False,
    "options": [
        {"key": "tone", "default": "modern", "choices": [(v, e, a) for v, e, a in TONES]},
        {"key": "lang", "default": "ar", "choices": [("ar", "Arabic text", "نصوص عربي"), ("en", "English text", "نصوص إنجليزي")]},
    ],
}

WHITE = (255, 255, 255, 255)


def _rgba(c, a=255):
    return (int(c[0]), int(c[1]), int(c[2]), a)


def _mix(a, b, t):
    return tuple(int(round(a[i] * (1 - t) + b[i] * t)) for i in range(3)) + (255,)


def _lum(c):
    from .common.palette import relative_luminance
    return relative_luminance(tuple(c[:3]))


def _on(bg, light=WHITE, dark=None):
    dark = dark or (20, 22, 30, 255)
    return light if contrast_ratio(tuple(bg[:3]), (255, 255, 255)) >= contrast_ratio(tuple(bg[:3]), tuple(dark[:3])) else dark


# ------------------------------------------------------------------ context
class Ctx:
    pass


def _load_paths(svg: str) -> List[VPath]:
    W, H, items, _ = load_svg(svg)
    pcs = [Piece(i, s, _bbox(s["pts"])) for i, it in enumerate(items) for s in it["subs"] if len(s["pts"]) >= 2]
    return _paths_for(pcs, items)


def _palette(ctx: Ctx, workdir: str, src: str, warnings: List[str]):
    from . import tool_05_colour_extractor as t5
    r = t5.run([src], {}, os.path.join(workdir, "_palette"))
    with open(os.path.join(workdir, "_palette", "PALETTE.json"), encoding="utf-8") as f:
        data = json.load(f)
    cols = [c for c in data["colours"] if c["role"] != "background"] or data["colours"]
    prim = _rgba(cols[0]["rgb"])
    sec = _rgba(cols[1]["rgb"]) if len(cols) > 1 else None
    acc = _rgba(cols[-1]["rgb"]) if len(cols) > 2 else None
    h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in prim[:3]))
    if sec is None or _dist(sec, prim) < 40:
        r2, g2, b2 = colorsys.hsv_to_rgb(h, min(1, s * 0.9), max(0.15, v * 0.45))
        sec = (int(r2 * 255), int(g2 * 255), int(b2 * 255), 255)
        warnings.append("The logo has one main colour, so the secondary colour is a darker shade of it.")
    if acc is None or _dist(acc, prim) < 40 or _dist(acc, sec) < 40:
        r2, g2, b2 = colorsys.hsv_to_rgb((h + 0.08) % 1.0, min(1, max(s, 0.5)), min(1, max(v, 0.85)))
        acc = (int(r2 * 255), int(g2 * 255), int(b2 * 255), 255)
        warnings.append("The logo has no separate accent colour, so the accent is a nearby hue of the main colour.")
    darkest = min((_rgba(c["rgb"]) for c in data["colours"]), key=_lum)
    ink = _mix(darkest, (0, 0, 0), 0.5) if _lum(darkest) < 0.1 else _mix(sec, (0, 0, 0), 0.6)
    paper = _mix((255, 255, 255), prim, 0.05)
    ctx.pal = {"primary": prim, "secondary": sec, "accent": acc, "ink": ink, "paper": paper}
    ctx.pal_json = data


def _dist(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


# ------------------------------------------------------------------- helpers
def _logo(paths, x, y, w, h):
    return _fit_into(paths, x, y, w, h)


def _txt(doc, text, key, size, x, y, color, anchor="left", max_w=None):
    if max_w:
        wd = fonts.measure(text, key, size)
        if wd > max_w:
            size = size * max_w / wd
    ps, w, _ = fonts.text_outlines(text, key, size, fill=color, x=x, y=y, anchor=anchor)
    for p in ps:
        doc.add(p)
    return w


def _bar(doc, x, y, w, h, color):
    doc.add(rect_path(x, y, w, h, color, rx=h / 2))


def _lines(doc, x, y, w, n, color, h=7, gap=20, last=0.6, align="left"):
    for i in range(n):
        ww = w * (last if i == n - 1 else 1.0)
        xx = x if align == "left" else x + w - ww
        _bar(doc, xx, y + i * gap, ww, h, color)


def _tx(ctx, ar_text, en_text):
    return ar_text if ctx.lang == "ar" else en_text


def _align(ctx):
    return "right" if ctx.lang == "ar" else "left"


def _fill_region(doc, elem, x, y, w, h, cell, color_fn=None, offset=True, fill=0.55, avoid=None):
    """Fill a rect with complete (never cut) copies of elem on a half-drop lattice."""
    b = _bounds(elem)
    ew, eh = b[2] - b[0], b[3] - b[1]
    s = fill * cell / max(ew, eh)
    cols = int((w - cell * 0.3) // cell)
    rows = int((h - cell * 0.3) // cell)
    ox = x + (w - cols * cell) / 2
    oy = y + (h - rows * cell) / 2
    for i in range(cols):
        for j in range(rows):
            cx = ox + (i + 0.5) * cell
            cy = oy + (j + 0.5) * cell + (cell / 2 * 0.5 if (offset and i % 2) else 0)
            if cy + cell * 0.3 > y + h:
                continue
            if avoid and (cx + cell * 0.45 > avoid[0] and cx - cell * 0.45 < avoid[2]
                          and cy + cell * 0.45 > avoid[1] and cy - cell * 0.45 < avoid[3]):
                continue
            for p in elem:
                q = p.transformed(s, s, -((b[0] + b[2]) / 2) * s + cx, -((b[1] + b[3]) / 2) * s + cy)
                doc.add(q)


# ---------------------------------------------------------------- the layouts
def card_front(c: Ctx) -> VecDoc:
    d = VecDoc(1050, 600); d.background = c.pal["paper"]
    for p in _logo(c.horiz, 200, 180, 650, 240):
        d.add(p)
    return d


def card_back(c: Ctx) -> VecDoc:
    P = c.pal
    d = VecDoc(1050, 600); d.background = P["primary"]
    on = _on(P["primary"])
    for p in _logo(c.sym_rev, 80, 70, 110, 110):
        d.add(p)
    al, x = _align(c), (970 if c.lang == "ar" else 80)
    _txt(d, _tx(c, "الاسم الكامل", "Full Name"), c.disp_key, 54, x, 330, on, al, max_w=700)
    _txt(d, _tx(c, "المسمى الوظيفي", "Job Title"), c.body_key, 30, x, 385, _mix(on, P["primary"], 0.25), al, max_w=700)
    d.add(rect_path(x if al == "left" else x - 90, 430, 90, 6, P["accent"]))
    for i, t in enumerate(_tx(c, ["+00 000 000 0000", "hello@yourbrand.com", "www.yourbrand.com"],
                              ["+00 000 000 0000", "hello@yourbrand.com", "www.yourbrand.com"])):
        _txt(d, t, "poppins-regular", 24, x, 480 + i * 36, on, al)
    return d


def letterhead(c: Ctx) -> VecDoc:
    P = c.pal
    d = VecDoc(827, 1169); d.background = WHITE
    for p in _logo(c.horiz, 60, 60, 260, 100):
        d.add(p)
    d.add(rect_path(0, 0, 827, 14, P["primary"]))
    d.add(rect_path(60, 190, 707, 3, P["accent"]))
    _lines(d, 60, 280, 380, 3, (205, 208, 216, 255))
    _lines(d, 60, 420, 707, 12, (225, 227, 232, 255), gap=30)
    d.add(rect_path(0, 1100, 827, 69, P["primary"]))
    _txt(d, "yourbrand.com   |   hello@yourbrand.com   |   +00 000 000 0000", "poppins-regular", 15,
         413, 1141, _on(P["primary"]), "center", max_w=740)
    return d


def envelope(c: Ctx) -> VecDoc:
    P = c.pal
    d = VecDoc(1100, 550); d.background = WHITE
    for p in _logo(c.horiz, 50, 40, 280, 100):
        d.add(p)
    d.add(rect_path(0, 535, 1100, 15, P["primary"]))
    _lines(d, 560, 270, 380, 4, (205, 208, 216, 255), gap=30)
    d.add(rect_path(960, 40, 90, 110, (255, 255, 255, 255)))
    d.add(rect_path(960, 40, 90, 4, P["accent"])); d.add(rect_path(960, 146, 90, 4, P["accent"]))
    return d


def avatar(c: Ctx) -> VecDoc:
    d = VecDoc(1080, 1080); d.background = c.pal["primary"]
    for p in _logo(c.sym_rev, 270, 270, 540, 540):
        d.add(p)
    return d


def post(c: Ctx) -> VecDoc:
    P = c.pal
    d = VecDoc(1080, 1080); d.background = P["paper"]
    d.add(rect_path(0, 0, 1080, 360, P["primary"]))
    _fill_region(d, c.sym_rev, 40, 30, 1000, 300, 150, fill=0.5)
    al, x = _align(c), (1000 if c.lang == "ar" else 80)
    _txt(d, _tx(c, "عنوان رئيسي هنا", "Your headline here"), c.disp_key, 96, x, 560, P["ink"], al, max_w=920)
    _txt(d, _tx(c, "سطر توضيحي قصير للمنشور", "A short supporting line for the post"), c.body_key, 40, x, 640,
         _mix(P["ink"], WHITE, 0.4), al, max_w=920)
    d.add(rect_path(x if al == "left" else x - 140, 700, 140, 10, P["accent"]))
    for p in _logo(c.horiz, 80, 880, 380, 130):
        d.add(p)
    return d


def story(c: Ctx) -> VecDoc:
    P = c.pal
    d = VecDoc(1080, 1920); d.background = P["secondary"]
    on = _on(P["secondary"])
    _fill_region(d, c.sym_rev2, 60, 80, 960, 700, 160, fill=0.45)
    d.add(rect_path(80, 1000, 920, 560, P["paper"], rx=40))
    al, x = _align(c), (940 if c.lang == "ar" else 140)
    _txt(d, _tx(c, "عنوان القصة", "Story headline"), c.disp_key, 100, x, 1190, P["ink"], al, max_w=800)
    _txt(d, _tx(c, "تفاصيل قصيرة هنا", "Short details here"), c.body_key, 44, x, 1270, _mix(P["ink"], WHITE, 0.4), al, max_w=800)
    d.add(rect_path(140, 1390, 340, 100, P["accent"], rx=50))
    _txt(d, _tx(c, "اعرف أكتر", "Learn more"), c.body_key, 46, 310, 1452, _on(P["accent"]), "center", max_w=280)
    for p in _logo(c.horiz_rev, 340, 1680, 400, 130):
        d.add(p)
    return d


def pattern_card(c: Ctx) -> VecDoc:
    P = c.pal
    d = VecDoc(1200, 800); d.background = P["paper"]
    _fill_region(d, c.sym, 30, 30, 1140, 740, 170, fill=0.55)
    return d


def packaging(c: Ctx) -> VecDoc:
    P = c.pal
    d = VecDoc(1200, 800); d.background = P["primary"]
    _fill_region(d, c.sym_rev, 20, 20, 1160, 760, 130, fill=0.42, avoid=(250, 170, 950, 630))
    d.add(rect_path(250, 170, 700, 460, P["paper"], rx=36))
    for p in _logo(c.full, 340, 210, 520, 250):
        d.add(p)
    _txt(d, _tx(c, "اسم المنتج", "Product name"), c.disp_key, 54, 600, 540, P["ink"], "center", max_w=560)
    d.add(rect_path(520, 570, 160, 8, P["accent"]))
    _txt(d, "000 g", "poppins-regular", 26, 600, 612, _mix(P["ink"], WHITE, 0.4), "center")
    return d


def graphic_elements(c: Ctx) -> VecDoc:
    P = c.pal
    d = VecDoc(1500, 360); d.background = WHITE
    # 1 badge: circle + reversed symbol
    d.add(circle_path(180, 180, 150, P["primary"]))
    for p in _logo(c.sym_rev, 100, 100, 160, 160):
        d.add(p)
    # 2 symbol row
    for i in range(4):
        for p in _logo(c.sym, 400 + i * 120, 130, 90, 90):
            d.add(p)
    d.add(rect_path(400, 250, 450, 8, P["accent"], rx=4))
    # 3 block + symbol
    d.add(rect_path(940, 40, 220, 280, P["secondary"], rx=24))
    for p in _logo(c.sym_rev2, 980, 120, 140, 140):
        d.add(p)
    # 4 corner marks
    d.add(rect_path(1220, 40, 240, 280, P["paper"], rx=24))
    for p in _logo(c.sym, 1240, 60, 70, 70):
        d.add(p)
    d.add(rect_path(1240, 270, 200, 8, P["accent"], rx=4))
    d.add(rect_path(1240, 290, 120, 8, P["primary"], rx=4))
    return d


# ------------------------------------------------------------------ the board
def _embed(board: VecDoc, doc: VecDoc, x, y, w):
    s = w / doc.width
    h = doc.height * s
    if doc.background is not None:
        board.add(rect_path(x, y, w, h, doc.background))
    for p in doc.paths:
        board.add(p.transformed(s, s, x, y))
    # thin frame so light layouts stay visible on a light board
    for (fx, fy, fw, fh) in ((x, y, w, 2), (x, y + h - 2, w, 2), (x, y, 2, h), (x + w - 2, y, 2, h)):
        board.add(rect_path(fx, fy, fw, fh, (214, 216, 222, 255)))
    return h


def _header(board, text, y, ctxcol):
    board.add(rect_path(100, y, 1400, 4, ctxcol))
    _txt(board, text, "poppins-semibold", 28, 100, y + 52, ctxcol)
    return y + 90


def _swatch_row(c: Ctx, board: VecDoc, y: float) -> float:
    names = [("Primary", "primary"), ("Secondary", "secondary"), ("Accent", "accent"), ("Ink", "ink"), ("Paper", "paper")]
    x = 100
    for label, k in names:
        col = c.pal[k]
        board.add(rect_path(x, y, 256, 150, col, rx=16))
        board.add(rect_path(x, y, 256, 150, (214, 216, 222, 0), rx=16))
        on = _on(col)
        _txt(board, label.upper(), "poppins-semibold", 20, x + 20, y + 40, on)
        _txt(board, rgb_to_hex(col[:3]), "poppins-bold", 30, x + 20, y + 100, on)
        r, g, b = col[:3]
        _txt(board, f"RGB {r} {g} {b}", "poppins-regular", 17, x + 20, y + 130, on)
        # tints under the card
        for i, t in enumerate((0.25, 0.5, 0.75)):
            board.add(rect_path(x + i * 86, y + 160, 80, 34, _mix(col[:3], (255, 255, 255), t), rx=6))
        x += 288
    return y + 220


def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    if not input_paths:
        raise ValueError("no input file")
    options = options or {}
    tone = options.get("tone", "modern")
    if tone not in PAIRS:
        tone = "modern"
    lang = options.get("lang", "ar")
    os.makedirs(workdir, exist_ok=True)
    warnings: List[str] = []
    src = input_paths[0]

    # logo variants come from tool 04 (the user's own paths)
    from . import tool_04_logo_variations as t4
    vdir = os.path.join(workdir, "_variations")
    r4 = t4.run([src], {}, vdir)
    warnings += r4["report"]["warnings"]
    sep = r4["report"]["metrics"].get("separated_symbol_and_type")
    vp = os.path.join(vdir, "variations")
    c = Ctx()
    c.lang = lang
    c.full = _load_paths(os.path.join(vp, "LOGO_FULL.svg"))
    c.horiz = _load_paths(os.path.join(vp, "LOGO_HORIZONTAL.svg"))
    c.sym = _load_paths(os.path.join(vp, "LOGO_SYMBOL_ONLY.svg"))
    _palette(c, workdir, src, warnings)
    P = c.pal
    # reversed versions: white shapes, inner details in the brand colour
    c.sym_rev = _mono(c.sym, WHITE, P["primary"])
    c.sym_rev2 = _mono(c.sym, WHITE, P["secondary"])
    c.horiz_rev = _mono(c.horiz, WHITE, P["secondary"])
    ad, ab, ld, lb, why, _, _ = PAIRS[tone]
    c.disp_key, c.body_key = (ad, ab) if lang == "ar" else (ld, lb)
    if not sep:
        warnings.append("Symbol and type could not be separated, so the symbol-only layouts use the whole logo.")

    items = {
        "BUSINESS_CARD_FRONT": card_front(c), "BUSINESS_CARD_BACK": card_back(c),
        "LETTERHEAD": letterhead(c), "ENVELOPE": envelope(c),
        "SOCIAL_AVATAR": avatar(c), "SOCIAL_POST_SQUARE": post(c), "SOCIAL_STORY": story(c),
        "PATTERN_SWATCH": pattern_card(c), "PACKAGING_FRONT": packaging(c),
        "GRAPHIC_ELEMENTS": graphic_elements(c),
    }
    if options.get("_return_ctx"):
        return c, items, warnings, (ad, ab, ld, lb, why), tone, bool(sep)
    outdir = os.path.join(workdir, "identity")
    os.makedirs(outdir, exist_ok=True)
    files: List[dict] = []
    for name, d in items.items():
        files += export.export_all(d, outdir, name, formats=("svg", "png"), png_px=1600, title=name)

    # ---- boards
    primary_hex = P["primary"]
    pg1 = VecDoc(1600, 2200); pg1.background = WHITE
    y = 110.0
    _txt(pg1, "Brand Identity", "poppins-bold", 60, 100, y, P["ink"])
    tone_name = next(e for v, e, a in TONES if v == tone)
    _txt(pg1, f"Personality: {tone_name}   |   Built from your logo, unchanged", "poppins-regular", 24, 100, y + 46, (110, 114, 126, 255))
    y += 100
    y = _header(pg1, "1  Logo use", y, primary_hex)
    cards = [(c.full, WHITE, "Primary"), (c.horiz, WHITE, "Secondary (horizontal)"),
             (c.sym_rev, P["primary"], "Symbol on brand colour"), (c.horiz_rev, P["secondary"], "Reversed")]
    cx = 100
    for paths, bg, label in cards:
        pg1.add(rect_path(cx, y, 330, 250, bg, rx=14))
        pg1.add(rect_path(cx, y, 330, 250, (0, 0, 0, 0), rx=14))
        for p in _logo(paths, cx + 40, y + 40, 250, 170):
            pg1.add(p)
        _txt(pg1, label, "poppins-regular", 18, cx, y + 282, (90, 94, 106, 255))
        cx += 357
    y += 340
    y = _header(pg1, "2  Colour system (read from your logo)", y, primary_hex)
    y = _swatch_row(c, pg1, y)
    y = _header(pg1, "3  Typography", y + 10, primary_hex)
    for i, (key, label, txt, sz) in enumerate([
            (ad, "Arabic display", "عنوان رئيسي", 80), (ab, "Arabic body", "نص أساسي واضح ومريح للقراءة", 36),
            (ld, "Latin display", "Brand headline", 80), (lb, "Latin body", "Clear, comfortable body text for reading", 32)]):
        info = fonts.get(key)
        col = 100 if i < 2 else 860
        row = i % 2
        yy = y + row * 150
        _txt(pg1, f"{label}: {info.family} {info.weight}", "poppins-regular", 18, col, yy, (110, 114, 126, 255))
        if i < 2:
            _txt(pg1, txt, key, sz, 740, yy + 85, P["ink"], "right", max_w=620)
        else:
            _txt(pg1, txt, key, sz, col, yy + 85, P["ink"], max_w=640)
    y += 330
    _txt(pg1, why, "poppins-regular", 20, 100, y, (110, 114, 126, 255), max_w=1400)
    y += 60
    y = _header(pg1, "4  Graphic elements (made from your symbol)", y, primary_hex)
    h = _embed(pg1, items["GRAPHIC_ELEMENTS"], 100, y, 1400)
    y += h + 60
    y = _header(pg1, "5  Pattern direction", y, primary_hex)
    h = _embed(pg1, items["PATTERN_SWATCH"], 100, y, 900)
    _txt(pg1, "The symbol repeats on a half-drop grid.", "poppins-regular", 20, 1040, y + 40, (90, 94, 106, 255), max_w=460)
    _txt(pg1, "Use it on packaging, backgrounds and", "poppins-regular", 20, 1040, y + 72, (90, 94, 106, 255), max_w=460)
    _txt(pg1, "dividers. Keep the logo clear of it.", "poppins-regular", 20, 1040, y + 104, (90, 94, 106, 255), max_w=460)
    y += h + 50
    pg1.height = y + 40

    pg2 = VecDoc(1600, 2300); pg2.background = WHITE
    y = 110.0
    _txt(pg2, "Applications", "poppins-bold", 60, 100, y, P["ink"])
    _txt(pg2, "Flat layouts with placeholder text. Photo mockups come from the Mockup Generator.",
         "poppins-regular", 22, 100, y + 44, (110, 114, 126, 255), max_w=1400)
    y += 100
    y = _header(pg2, "6  Social templates", y, primary_hex)
    x = 100
    hs = []
    for nm, w in (("SOCIAL_AVATAR", 380), ("SOCIAL_POST_SQUARE", 480), ("SOCIAL_STORY", 270)):
        hs.append(_embed(pg2, items[nm], x, y, w))
        x += w + 60
    y += max(hs) + 60
    y = _header(pg2, "7  Stationery", y, primary_hex)
    hh = _embed(pg2, items["BUSINESS_CARD_FRONT"], 100, y, 460)
    _embed(pg2, items["BUSINESS_CARD_BACK"], 100, y + hh + 30, 460)
    h2 = _embed(pg2, items["LETTERHEAD"], 640, y, 400)
    h3 = _embed(pg2, items["ENVELOPE"], 1090, y, 410)
    y += max(hh * 2 + 30, h2, h3) + 60
    y = _header(pg2, "8  Packaging front", y, primary_hex)
    h = _embed(pg2, items["PACKAGING_FRONT"], 100, y, 900)
    y += h + 70
    pg2.height = y

    pdfs = []
    for nm, pg in (("BRAND_IDENTITY_PAGE_1", pg1), ("BRAND_IDENTITY_PAGE_2", pg2)):
        pdfs += export.export_all(pg, workdir, nm, formats=("svg", "pdf", "png"), png_px=2200, title=nm)
    board_pngs = [f["path"] for f in pdfs if f["kind"] == "png"]

    # unpack the palette and fonts as data
    data = {"tone": tone, "language": lang, "palette": {k: rgb_to_hex(v[:3]) for k, v in P.items()},
            "fonts": {"arabic_display": ad, "arabic_body": ab, "latin_display": ld, "latin_body": lb},
            "logo_symbol_separated": bool(sep), "note": "Layouts are flat designs with placeholder text."}
    jp = os.path.join(workdir, "BRAND_IDENTITY.json")
    with open(jp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    qa = export.qa_exports([f for f in files + pdfs if f["kind"] in ("svg", "pdf")])
    warnings += qa["warnings"]
    zpath = os.path.join(workdir, "BRAND_IDENTITY.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f["path"], "layouts/" + os.path.basename(f["path"]))
        for f in pdfs:
            z.write(f["path"], "board/" + os.path.basename(f["path"]))
        for f in os.listdir(os.path.join(vdir, "variations")):
            z.write(os.path.join(vdir, "variations", f), "logo/" + f)
        z.write(os.path.join(workdir, "_palette", "PALETTE.json"), "colours/PALETTE.json")
        z.write(os.path.join(workdir, "_palette", "PALETTE.csv"), "colours/PALETTE.csv")
        z.write(jp, "BRAND_IDENTITY.json")
    out = [{"path": zpath, "label": "BRAND_IDENTITY.zip", "kind": "zip"}]
    pdf1 = next(f for f in pdfs if f["kind"] == "pdf" and "PAGE_1" in f["label"])
    pdf2 = next(f for f in pdfs if f["kind"] == "pdf" and "PAGE_2" in f["label"])
    out += [pdf1, pdf2] + [{"path": pth, "label": os.path.basename(pth), "kind": "png"} for pth in board_pngs[1:]]
    return {"files": out, "preview": board_pngs[0],
            "report": {"status": "ok" if not warnings else "ok_with_warnings", "warnings": warnings,
                       "metrics": {"tone": tone, "palette": data["palette"], "layouts": len(items),
                                   "svg_files": sum(1 for f in files if f["kind"] == "svg"),
                                   "second_page": board_pngs[1] if len(board_pngs) > 1 else None}}}
