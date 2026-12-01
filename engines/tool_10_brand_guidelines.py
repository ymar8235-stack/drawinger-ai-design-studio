"""Tool 10 - Brand Guidelines Generator.

Builds a multi-page brand guidelines PDF with 16 sections from the user's own logo.
Every measurement (construction, clear space, minimum size) is taken from the logo's real bounds.
Pages are vector (real paths); the mockups page is raster by nature (rendered scenes from tool 08).
Reuses: tool 04 (variations), 05 (palette), 06 (identity layouts), 08 (mockups), 09 (type pairs).
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import zipfile
from typing import Dict, List

from PIL import Image

from .common import export, fonts
from .common.palette import rgb_to_hex
from .common.vecdoc import VecDoc, VPath, rect_path
from . import tool_06_brand_identity as t6
from .tool_06_brand_identity import _txt, _mix, _on, _embed
from .tool_04_logo_variations import _bounds, _fit_into, _recolor
from .tool_09_typography_assistant import TONES

TOOL = {
    "number": 10, "key": "brand_guidelines",
    "name_en": "Brand Guidelines Generator", "name_ar": "مولّد دليل الهوية",
    "desc_en": "Send your logo and get a brand guidelines PDF with 16 sections: overview, logo, construction, clear "
               "space, minimum size, variations, incorrect usage, palettes, typography, graphic elements, pattern, "
               "photography direction, social, stationery and mockups. Plus PNG previews and organised assets. "
               "Your logo is used unchanged. Photography direction is written guidance, no stock photos are included.",
    "desc_ar": "ابعت شعارك واستلم دليل هوية PDF فيه 16 قسم: نظرة عامة، الشعار، البناء، المساحة الآمنة، أقل حجم، "
               "النسخ، الاستخدام الغلط، الألوان، الخطوط، العناصر، النمط، اتجاه التصوير، السوشيال، المطبوعات والموك أب. "
               "مع معاينات PNG وملفات منظّمة. الشعار بيتستخدم زي ما هو. اتجاه التصوير إرشادات مكتوبة بدون صور.",
    "category": 1, "accepts": ["svg", "image"], "multi_file": False,
    "options": [
        {"key": "tone", "default": "modern", "choices": [(v, e, a) for v, e, a in TONES]},
        {"key": "lang", "default": "en", "choices": [("ar", "Arabic text", "نصوص عربي"), ("en", "English text", "نصوص إنجليزي")]},
    ],
}

PW, PH = 1600, 1130
GREY = (110, 114, 126, 255)
LINE = (214, 216, 222, 255)
RED = (214, 59, 59, 255)


def _t(c, ar, en):
    return ar if c.lang == "ar" else en


def new_page(c, title, num, sub=None):
    P = c.pal
    d = VecDoc(PW, PH)
    d.background = (255, 255, 255, 255)
    d.add(rect_path(0, 0, PW, 14, P["primary"]))
    _txt(d, title, "poppins-bold", 52, 100, 120, P["ink"], max_w=1100)
    if sub:
        _txt(d, sub, "poppins-regular", 21, 100, 162, GREY, max_w=1400)
    d.add(rect_path(100, PH - 70, 1400, 2, LINE))
    for p in t6._logo(c.horiz, 100, PH - 56, 150, 34):
        d.add(p)
    _txt(d, f"Brand Guidelines   {num}", "poppins-regular", 17, 1500, PH - 30, GREY, "right")
    return d


def sec(d, text, x, y, color, w=1400):
    d.add(rect_path(x, y, w, 3, color))
    _txt(d, text, "poppins-semibold", 26, x, y + 44, color)
    return y + 80


def label(d, text, x, y, size=18, color=GREY, anchor="left", max_w=None):
    if not text.strip():
        return
    _txt(d, text, "poppins-regular", size, x, y, color, anchor, max_w=max_w)


def para(d, lines, x, y, size=21, color=GREY, gap=34, max_w=640):
    for i, l in enumerate(lines):
        label(d, l, x, y + i * gap, size, color, max_w=max_w)
    return y + len(lines) * gap


def frame(d, x, y, w, h, fill=None):
    if fill is not None:
        d.add(rect_path(x, y, w, h, fill, rx=10))
    for (fx, fy, fw, fh) in ((x, y, w, 2), (x, y + h - 2, w, 2), (x, y, 2, h), (x + w - 2, y, 2, h)):
        d.add(rect_path(fx, fy, fw, fh, LINE))


def dashed(d, x, y, w, h, color, dash=14, th=3):
    for i in range(int(w // (dash * 2)) + 1):
        xx = x + i * dash * 2
        ww = min(dash, x + w - xx)
        if ww > 0:
            d.add(rect_path(xx, y, ww, th, color)); d.add(rect_path(xx, y + h - th, ww, th, color))
    for i in range(int(h // (dash * 2)) + 1):
        yy = y + i * dash * 2
        hh = min(dash, y + h - yy)
        if hh > 0:
            d.add(rect_path(x, yy, th, hh, color)); d.add(rect_path(x + w - th, yy, th, hh, color))


def logo_in(d, paths, x, y, w, h):
    placed = _fit_into(paths, x, y, w, h)
    for p in placed:
        d.add(p)
    return _bounds(placed)


# ---------------------------------------------------------------- pages
def page_cover(c, name):
    P = c.pal
    d = VecDoc(PW, PH); d.background = P["secondary"]
    d.add(rect_path(0, 0, 520, PH, P["primary"]))
    for p in _fit_into(c.sym_rev, 90, 380, 340, 340):
        d.add(p)
    _txt(d, "Brand Guidelines", "poppins-bold", 84, 600, 520, _on(P["secondary"]), max_w=900)
    _txt(d, "Logo, colour, type and usage rules", "poppins-regular", 30, 600, 580, _mix(_on(P["secondary"])[:3], P["secondary"][:3], 0.25), max_w=900)
    d.add(rect_path(600, 630, 160, 8, P["accent"], rx=4))
    return d


def page_overview_logo(c, tone_name, why):
    P = c.pal
    d = new_page(c, "Overview and Logo", 2, "Sections 1 and 2")
    y = sec(d, "1  Brand overview", 100, 210, P["primary"])
    para(d, [f"Personality: {tone_name}.", why[:84], why[84:170] if len(why) > 84 else "",
             "This guide shows how to use the logo, colours and type", "so every piece looks like one brand."], 100, y + 4, 22, GREY, 36, 800)
    y2 = sec(d, "2  The logo", 100, 520, P["primary"])
    frame(d, 100, y2, 640, 380, (255, 255, 255, 255))
    logo_in(d, c.full, 160, y2 + 60, 520, 260)
    label(d, "Primary logo. Use this version first.", 100, y2 + 420, 19)
    frame(d, 800, y2, 340, 380, (255, 255, 255, 255))
    logo_in(d, c.horiz, 820, y2 + 100, 300, 180)
    label(d, "Horizontal logo, for wide spaces.", 800, y2 + 420, 19)
    d.add(rect_path(1180, y2, 320, 380, P["primary"], rx=10))
    logo_in(d, c.sym_rev, 1230, y2 + 80, 220, 220)
    label(d, "Symbol only, for small spaces.", 1180, y2 + 420, 19)
    return d


def page_construction(c):
    P = c.pal
    d = new_page(c, "Construction and Clear space", 3, "Sections 3 and 4. Measured from your logo's real bounds.")
    y = sec(d, "3  Construction", 100, 210, P["primary"], 680)
    bx, by, bw, bh = 130, y + 30, 620, 330
    frame(d, 100, y, 680, 400)
    b = logo_in(d, c.full, bx, by, bw, bh)
    x0, y0, x1, y1 = b
    g = (214, 59, 120, 255)
    for (fx, fy, fw, fh) in ((x0, y0, x1 - x0, 2), (x0, y1, x1 - x0, 2), (x0, y0, 2, y1 - y0), (x1, y0, 2, y1 - y0)):
        d.add(rect_path(fx, fy, fw, fh, g))
    d.add(rect_path((x0 + x1) / 2 - 1, y0 - 20, 2, y1 - y0 + 40, P["accent"]))
    d.add(rect_path(x0 - 20, (y0 + y1) / 2 - 1, x1 - x0 + 40, 2, P["accent"]))
    for i in (1, 2):
        d.add(rect_path(x0 + (x1 - x0) * i / 3 - 0.5, y0, 1, y1 - y0, (160, 160, 170, 255)))
        d.add(rect_path(x0, y0 + (y1 - y0) * i / 3 - 0.5, x1 - x0, 1, (160, 160, 170, 255)))
    label(d, f"Bounds {int(x1 - x0)} x {int(y1 - y0)} units. Centre lines and thirds grid.", 100, y + 430, 18)
    # clear space
    y = sec(d, "4  Clear space", 820, 210, P["primary"], 680)
    sb = _bounds(c.sym)
    X = (sb[3] - sb[1]) * 0.5
    ix, iy, iw, ih = 960, y + 90, 400, 200
    placed = _fit_into(c.full, ix, iy, iw, ih)
    fb = _bounds(placed)
    # unit X in page pixels: proportional to the symbol height after fitting
    sc = (fb[3] - fb[1]) / max(1e-6, (_bounds(c.full)[3] - _bounds(c.full)[1]))
    Xp = X * sc
    frame(d, 840, y, 640, 400)
    ox, oy = fb[0] - Xp, fb[1] - Xp
    ow, oh = (fb[2] - fb[0]) + 2 * Xp, (fb[3] - fb[1]) + 2 * Xp
    shift = 840 + 320 - (ox + ow / 2)
    for p in placed:
        d.add(p.transformed(1, 1, shift, 0))
    dashed(d, ox + shift, oy, ow, oh, g)
    for (qx, qy) in ((ox, oy), (fb[2], oy), (ox, fb[3]), (fb[2], fb[3])):
        d.add(rect_path(qx + shift, qy, Xp, Xp, (214, 59, 120, 60)))
        _txt(d, "X", "poppins-bold", max(14, Xp * 0.5), qx + shift + Xp / 2, qy + Xp * 0.68, g, "center")
    label(d, "X = half the height of the symbol. Keep this space free on all sides.", 840, y + 430, 18, max_w=640)
    return d


def page_min_variations(c):
    P = c.pal
    d = new_page(c, "Minimum size and Variations", 4, "Sections 5 and 6")
    y = sec(d, "5  Minimum size", 100, 210, P["primary"])
    x = 100
    for w, lab in ((300, "Large 300 px"), (200, "Standard 200 px"), (140, "Small 140 px"), (96, "Minimum 96 px (full logo)")):
        pl = _fit_into(c.full, x, 0, w * 0.5, 1000)
        pl = [q.transformed(1, 1, 0, y + 20 - _bounds(pl)[1]) for q in pl]
        for p in pl:
            d.add(p)
        label(d, lab, x, y + 190, 17, max_w=320)
        x += w + 90
    sx = x - 40
    pl = _fit_into(c.sym, 1280, y + 20, 48, 48)
    for p in pl:
        d.add(p)
    label(d, "Symbol 32 px", 1280, y + 190, 17)
    para(d, ["Print: do not go below 25 mm wide for the full logo and 8 mm for the symbol.",
             "These limits are a recommended rule of thumb, check small print runs first."],
         100, y + 225, 19, GREY, 30, 1400)
    y = sec(d, "6  Logo variations", 100, 610, P["primary"])
    cards = [(c.full, (255, 255, 255, 255), "Primary"), (c.horiz, (255, 255, 255, 255), "Horizontal"),
             (c.sym_rev, P["primary"], "Symbol on brand colour"), (c.horiz_rev, P["secondary"], "Reversed")]
    x = 100
    for paths, bg, lab in cards:
        frame(d, x, y, 330, 250, bg)
        logo_in(d, paths, x + 40, y + 40, 250, 170)
        label(d, lab, x, y + 282, 18)
        x += 357
    return d


def page_incorrect(c):
    P = c.pal
    d = new_page(c, "Incorrect usage", 5, "Section 7. Do not change the logo in any of these ways.")
    items = []

    def stretched(x, y):
        pl = _fit_into(c.full, x + 60, y + 60, 190, 130)
        b = _bounds(pl)
        return [p.transformed(1.5, 0.6, (1 - 1.5) * ((b[0] + b[2]) / 2), (1 - 0.6) * ((b[1] + b[3]) / 2)) for p in pl]

    def rotated(x, y):
        pl = _fit_into(c.full, x + 50, y + 40, 230, 130)
        b = _bounds(pl)
        return [p.transformed(1, 1, 0, 0, 22, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for p in pl]

    def recoloured(x, y):
        return _recolor(_fit_into(c.full, x + 40, y + 40, 250, 170), lambda col: RED)

    def low_contrast(x, y):
        return _fit_into(c.full, x + 40, y + 40, 250, 170)

    def tiny_crowd(x, y):
        return _fit_into(c.full, x + 30, y + 80, 270, 90)

    def squeezed(x, y):
        pl = _fit_into(c.full, x + 70, y + 30, 190, 190)
        b = _bounds(pl)
        return [p.transformed(0.55, 1.2, (1 - 0.55) * ((b[0] + b[2]) / 2), (1 - 1.2) * ((b[1] + b[3]) / 2)) for p in pl]

    specs = [("Do not stretch", stretched, (255, 255, 255, 255)), ("Do not rotate", rotated, (255, 255, 255, 255)),
             ("Do not recolour", recoloured, (255, 255, 255, 255)),
             ("Do not use on a clashing background", low_contrast, P["primary"]),
             ("Do not crowd the logo", tiny_crowd, (255, 255, 255, 255)), ("Do not squeeze", squeezed, (255, 255, 255, 255))]
    x0, y0 = 100, 230
    for i, (lab, fn, bg) in enumerate(specs):
        x = x0 + (i % 3) * 470
        y = y0 + (i // 3) * 400
        frame(d, x, y, 330 + 80, 250, bg)
        if lab.endswith("background"):
            d.add(rect_path(x, y, 410, 250, bg, rx=10))
        if lab == "Do not crowd the logo":
            for k in range(7):
                d.add(rect_path(x + 12 + k * 56, y + 20, 40, 24, P["accent"], rx=4))
                d.add(rect_path(x + 12 + k * 56, y + 200, 40, 24, P["accent"], rx=4))
        for p in fn(x + 40, y):
            d.add(p)
        cr = VPath(fill=RED)
        for sgn in (1, -1):
            q = rect_path(x + 410 - 44, y + 18 + 12, 6, 28, RED, rx=3).transformed(1, 1, 0, 0, 45 * sgn, x + 410 - 41, y + 44)
            d.add(q)
        label(d, lab, x, y + 286, 19, max_w=410)
    return d


def page_palette(c):
    P = c.pal
    d = new_page(c, "Colour palettes", 6, "Sections 8 and 9. Read from your logo.")
    y = sec(d, "8  Primary palette", 100, 210, P["primary"])
    y = t6._swatch_row(c, d, y)
    y = sec(d, "9  Secondary palette (tints and shades of the primary colours)", 100, y + 40, P["primary"])
    names = ["primary", "secondary", "accent"]
    for r, k in enumerate(names):
        col = P[k]
        for i, t in enumerate((0.0, 0.2, 0.4, 0.6, 0.8)):
            sh = _mix(col[:3], (255, 255, 255), t)
            xx = 100 + i * 190
            yy = y + r * 135
            d.add(rect_path(xx, yy, 180, 110, sh, rx=10))
            frame_col = LINE
            _txt(d, rgb_to_hex(sh[:3]), "poppins-semibold", 17, xx + 14, yy + 95, _on(sh))
        for i, t in enumerate((0.25, 0.5)):
            sh = _mix(col[:3], (0, 0, 0), t)
            xx = 100 + (5 + i) * 190
            d.add(rect_path(xx, y + r * 135, 180, 110, sh, rx=10))
            _txt(d, rgb_to_hex(sh[:3]), "poppins-semibold", 17, xx + 14, y + r * 135 + 95, _on(sh))
    para(d, ["Use the primary colour for the most important elements. Accent is for small highlights only.",
             "Check text contrast before use: body text should keep at least 4.5:1."], 100, y + 430, 19, GREY, 30, 1400)
    return d


def page_type(c, pairs):
    P = c.pal
    ad, ab, ld, lb, why = pairs
    d = new_page(c, "Typography", 7, "Section 10")
    y = sec(d, "10  Typefaces", 100, 210, P["primary"])
    rows = [(ad, "Arabic display", "عنوان رئيسي", 90), (ab, "Arabic body", "نص أساسي واضح ومريح للقراءة", 40),
            (ld, "Latin display", "Brand headline", 90), (lb, "Latin body", "Clear, comfortable body text for reading", 36)]
    for i, (key, lab, txt, sz) in enumerate(rows):
        info = fonts.get(key)
        yy = y + i * 150
        label(d, f"{lab}: {info.family} {info.weight}", 100, yy, 18)
        if i < 2:
            _txt(d, txt, key, sz, 1500, yy + 90, P["ink"], "right", max_w=1000)
        else:
            _txt(d, txt, key, sz, 100, yy + 90, P["ink"], max_w=1000)
    y += 640
    para(d, [why[:110], why[110:]] if len(why) > 110 else [why], 100, y, 20, GREY, 30, 1400)
    label(d, "Scale: headline 48, subhead 28, body 16. Line height 1.4 for body, 1.15 for headlines.", 100, y + 80, 20, max_w=1400)
    return d


def page_elements(c, items):
    P = c.pal
    d = new_page(c, "Graphic elements and Pattern", 8, "Sections 11 and 12")
    y = sec(d, "11  Graphic elements", 100, 210, P["primary"])
    h = _embed(d, items["GRAPHIC_ELEMENTS"], 100, y, 820)
    y2 = sec(d, "12  Pattern", 960, 210, P["primary"], 540)
    _embed(d, items["PATTERN_SWATCH"], 960, y2, 540)
    para(d, ["Elements are built from your symbol.", "Use them as dividers, backgrounds and icons.",
             "Keep the logo clear of busy areas."], 960, y2 + 420, 19, GREY, 30, 540)
    return d


def page_photo(c):
    P = c.pal
    d = new_page(c, "Photography direction", 9, "Section 13. Written guidance. No stock photos are included.")
    y = sec(d, "13  Photography direction", 100, 210, P["primary"])
    dos = ["Natural light, real people and real places.", "One clear subject, plenty of calm space for text.",
           "Colour grade: gentle, keep skin tones natural.", "Use the brand colours in props and backgrounds."]
    donts = ["No heavy filters or strong colour casts.", "No cluttered backgrounds behind the logo.",
             "No images that fight the palette.", "No low-resolution or stretched photos."]
    d.add(rect_path(100, y, 680, 8, (46, 160, 90, 255), rx=4))
    _txt(d, "Do", "poppins-bold", 30, 100, y + 56, (46, 160, 90, 255))
    para(d, dos, 100, y + 110, 22, GREY, 46, 680)
    d.add(rect_path(820, y, 680, 8, RED, rx=4))
    _txt(d, "Do not", "poppins-bold", 30, 820, y + 56, RED)
    para(d, donts, 820, y + 110, 22, GREY, 46, 680)
    y += 380
    label(d, "Colour mood from the palette:", 100, y, 20)
    for i, k in enumerate(("primary", "secondary", "accent", "paper")):
        d.add(rect_path(100 + i * 250, y + 30, 230, 150, c.pal[k], rx=12))
    return d


def page_social_stationery(c, items):
    P = c.pal
    d = new_page(c, "Social and Stationery", 10, "Sections 14 and 15")
    y = sec(d, "14  Social", 100, 210, P["primary"])
    x = 100
    hs = []
    for nm, w in (("SOCIAL_AVATAR", 230), ("SOCIAL_POST_SQUARE", 300), ("SOCIAL_STORY", 170)):
        hs.append(_embed(d, items[nm], x, y, w))
        x += w + 40
    y2 = sec(d, "15  Stationery", 100, 210 + 80 + max(hs) + 40, P["primary"])
    hh = _embed(d, items["BUSINESS_CARD_FRONT"], 100, y2, 250)
    _embed(d, items["BUSINESS_CARD_BACK"], 100, y2 + hh + 20, 250)
    _embed(d, items["LETTERHEAD"], 400, y2, 220)
    _embed(d, items["ENVELOPE"], 670, y2, 330)
    # packaging at right of social
    _embed(d, items["PACKAGING_FRONT"], 1000, y, 420)
    return d


def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    if not input_paths:
        raise ValueError("no input file")
    options = options or {}
    tone = options.get("tone", "modern")
    lang = options.get("lang", "en")
    os.makedirs(workdir, exist_ok=True)
    opts = {"tone": tone, "lang": lang, "_return_ctx": True}
    c, items, warnings, pairs5, tone, sep = t6.run(input_paths, opts, os.path.join(workdir, "_build"))
    ad, ab, ld, lb, why = pairs5
    tone_name = next(e for v, e, a in TONES if v == tone)
    pages = [("01_COVER", page_cover(c, "")), ("02_OVERVIEW_LOGO", page_overview_logo(c, tone_name, why)),
             ("03_CONSTRUCTION_CLEARSPACE", page_construction(c)), ("04_MINSIZE_VARIATIONS", page_min_variations(c)),
             ("05_INCORRECT_USAGE", page_incorrect(c)), ("06_PALETTES", page_palette(c)),
             ("07_TYPOGRAPHY", page_type(c, pairs5)), ("08_ELEMENTS_PATTERN", page_elements(c, items)),
             ("09_PHOTOGRAPHY", page_photo(c)), ("10_SOCIAL_STATIONERY", page_social_stationery(c, items))]
    pdir = os.path.join(workdir, "pages")
    os.makedirs(pdir, exist_ok=True)
    page_pdfs, page_pngs = [], []
    for nm, pg in pages:
        fs = export.export_all(pg, pdir, nm, formats=("svg", "pdf", "png"), png_px=1800, title=nm)
        page_pdfs.append(next(f["path"] for f in fs if f["kind"] == "pdf"))
        page_pngs.append(next(f["path"] for f in fs if f["kind"] == "png"))
    # section 16: mockups (raster scenes from tool 08)
    from . import tool_08_mockup_generator as t8
    mdir = os.path.join(workdir, "_mockups")
    r8 = t8.run(input_paths, {"scene": "all"}, mdir)
    mock_png = os.path.join(pdir, "11_MOCKUPS_PREVIEW.png")
    sheet = Image.open(os.path.join(mdir, "MOCKUP_SHEET_PREVIEW.png")).convert("RGB")
    pg = Image.new("RGB", (1800, 1270), (255, 255, 255))
    from PIL import ImageDraw
    dr = ImageDraw.Draw(pg)
    sw = 1600
    sh = int(sheet.height * sw / sheet.width)
    pg.paste(sheet.resize((sw, sh), Image.LANCZOS), (100, 260))
    try:
        info = fonts.get("poppins-bold", "latin", "A")
        from PIL import ImageFont
        dr.text((100, 90), "Mockups", fill=tuple(c.pal["ink"][:3]), font=ImageFont.truetype(info.path, 58))
        dr.text((100, 170), "16  Rendered scenes with your logo placed unchanged. Not photos of real products.",
                fill=(110, 114, 126), font=ImageFont.truetype(fonts.get("poppins-regular", "latin", "A").path, 24))
    except Exception:
        pass
    pg.save(mock_png)
    mock_pdf = os.path.join(pdir, "11_MOCKUPS.pdf")
    pg.save(mock_pdf, "PDF", resolution=150)
    page_pdfs.append(mock_pdf)
    page_pngs.append(mock_png)
    final = os.path.join(workdir, "BRAND_GUIDELINES.pdf")
    if shutil.which("pdfunite"):
        subprocess.run(["pdfunite"] + page_pdfs + [final], check=True)
    else:
        raise RuntimeError("pdfunite is not available to join the pages")
    qa = export.qa_exports([{"path": final, "label": "BRAND_GUIDELINES.pdf", "kind": "pdf"}])
    warnings += qa["warnings"]
    P = c.pal
    data = {"tone": tone, "language": lang, "palette": {k: rgb_to_hex(v[:3]) for k, v in P.items()},
            "fonts": {"arabic_display": ad, "arabic_body": ab, "latin_display": ld, "latin_body": lb},
            "pages": len(page_pdfs), "sections": 16}
    jp = os.path.join(workdir, "BRAND_GUIDELINES.json")
    with open(jp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    zp = os.path.join(workdir, "BRAND_GUIDELINES_ASSETS.zip")
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(final, "BRAND_GUIDELINES.pdf")
        z.write(jp, "BRAND_GUIDELINES.json")
        for p in page_pngs:
            z.write(p, "previews/" + os.path.basename(p))
        for root, _, fl in os.walk(os.path.join(workdir, "_build")):
            for fn in fl:
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, os.path.join(workdir, "_build"))
                if rel.startswith(("identity", "_variations/variations", "_palette")):
                    z.write(full, "assets/" + rel)
        for fn in os.listdir(mdir):
            if fn.startswith("MOCKUP_") and fn.endswith(".png") and "SHEET" not in fn:
                z.write(os.path.join(mdir, fn), "mockups/" + fn)
    files = [{"path": final, "label": "BRAND_GUIDELINES.pdf", "kind": "pdf"},
             {"path": zp, "label": "BRAND_GUIDELINES_ASSETS.zip", "kind": "zip"}]
    # preview: contact sheet of pages
    thumbs = [Image.open(p).convert("RGB") for p in page_pngs]
    tw = 600
    ths = [t.resize((tw, int(t.height * tw / t.width)), Image.LANCZOS) for t in thumbs]
    rowh = max(t.height for t in ths)
    cols = 4
    rows = math.ceil(len(ths) / cols)
    sheet = Image.new("RGB", (cols * tw + (cols + 1) * 20, rows * rowh + (rows + 1) * 20), (236, 237, 240))
    for i, t in enumerate(ths):
        sheet.paste(t, (20 + (i % cols) * (tw + 20), 20 + (i // cols) * (rowh + 20)))
    pv = os.path.join(workdir, "BRAND_GUIDELINES_PREVIEW.png")
    sheet.save(pv)
    files.append({"path": pv, "label": "BRAND_GUIDELINES_PREVIEW.png", "kind": "png"})
    status = "ok_with_warnings" if warnings else "ok"
    return {"files": files, "preview": pv,
            "report": {"status": status, "warnings": warnings,
                       "metrics": {"pages": len(page_pdfs), "sections": 16, "tone": tone}}}
