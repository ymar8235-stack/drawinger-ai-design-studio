"""Tool 01 - AI Logo Builder (procedural, real vector construction).

Honest scope: a rule-based design generator, not an image model. The logo is
built directly as vector geometry (circles, polygons, beziers) plus real font
outlines (HarfBuzz shaping, so Arabic letters connect correctly). Nothing is
raster. Three concepts come from one brief; concept 1 gets the full exports.
"""
from __future__ import annotations

import math
import os
import random
import re
import tempfile
from typing import Dict, List, Optional, Tuple

from .common import export, fonts, raster
from .common.palette import relative_luminance
from .common.vecdoc import (VecDoc, VPath, circle_path,
                            polygon_path, rect_path, regular_polygon)

STYLES = [
    ("geometric", "Geometric", "هندسي"),
    ("monogram", "Monogram", "حرف أول"),
    ("abstract", "Abstract", "تجريدي"),
    ("typographic", "Typographic", "نصي"),
    ("arabic", "Arabic type", "خط عربي"),
    ("combination", "Combination", "رمز + اسم"),
    ("negative", "Negative space", "مساحة سالبة"),
    ("minimal", "Minimal", "بسيط"),
]
INDUSTRIES = [
    ("tech", "Tech", "تقنية"), ("food", "Food", "طعام"), ("health", "Health", "صحة"),
    ("fashion", "Fashion", "أزياء"), ("finance", "Finance", "مال وأعمال"),
    ("education", "Education", "تعليم"), ("realestate", "Real estate", "عقارات"),
    ("creative", "Creative", "إبداع"),
]
# primary, secondary, accent, dark, light
PALETTES = {
    "tech": ("#1F4FD8", "#12B5CB", "#FFB703", "#0B1B3F", "#F4F7FF"),
    "food": ("#D62828", "#F77F00", "#FCBF49", "#3D1A0B", "#FFF6E5"),
    "health": ("#0F9D8A", "#3FC1B0", "#F2C14E", "#0B3B36", "#EFFAF7"),
    "fashion": ("#1A1A1A", "#B08968", "#E6CCB2", "#000000", "#FAF6F1"),
    "finance": ("#0B3C5D", "#328CC1", "#D9B310", "#061826", "#F1F6FA"),
    "education": ("#5B3FD0", "#FF8FAB", "#FFC857", "#231A4F", "#F6F3FF"),
    "realestate": ("#2F5D50", "#A47148", "#E9C46A", "#1B2F2A", "#F4F1EA"),
    "creative": ("#E63946", "#1D3557", "#F1C453", "#14213D", "#FBFBF8"),
    "warm": ("#C8372D", "#F28C28", "#FFD166", "#3A1510", "#FFF4E6"),
    "cool": ("#1D5FA8", "#3AB0C8", "#9BE3D4", "#0A2540", "#F0F8FF"),
    "earth": ("#6B4F3A", "#A7B58A", "#D9A441", "#2A1F17", "#F6F0E6"),
    "mono": ("#111111", "#444444", "#888888", "#000000", "#FFFFFF"),
}
TOOL = {
    "number": 1, "key": "logo_builder",
    "name_en": "AI Logo Builder", "name_ar": "منشئ الشعارات",
    "desc_en": "Builds a real vector logo from your brand name: 3 concepts, SVG + PDF + "
               "transparent PNG + black & white. Arabic and English, exact spelling.",
    "desc_ar": "ينشئ شعارًا فكتور حقيقيًا من اسم علامتك: 3 أفكار، SVG وPDF وPNG شفاف ونسخة أبيض وأسود. "
               "عربي وإنجليزي بنفس الإملاء الذي تكتبه.",
    "category": 1, "accepts": ["brief"], "multi_file": False, "options": [],
    "wizard": [
        {"key": "name", "kind": "text",
         "prompt_en": "Type the brand name exactly as it should be spelled (English, Arabic, or both separated by |).",
         "prompt_ar": "اكتب اسم العلامة بالإملاء المطلوب بالضبط (عربي أو إنجليزي أو الاتنين بينهم |)."},
        {"key": "industry", "kind": "choice", "choices": INDUSTRIES,
         "prompt_en": "Pick the industry (sets the colour palette).", "prompt_ar": "اختار المجال (بيحدد الألوان)."},
        {"key": "style", "kind": "choice", "choices": STYLES,
         "prompt_en": "Pick the logo style.", "prompt_ar": "اختار نوع الشعار."},
        {"key": "colour_hex", "kind": "text", "optional": True,
         "prompt_en": "Want your own main colour? Type a hex code like #FF6600, or tap Skip.",
         "prompt_ar": "عايز لون أساسي من عندك؟ اكتب كود مثل #FF6600 أو اضغط تخطي."},
    ],
}

_HEX = re.compile(r"#?([0-9a-fA-F]{6})\b")


def _rgba(h: str):
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)


def _has_ar(s: str) -> bool:
    return any("\u0600" <= c <= "\u06FF" or "\u0750" <= c <= "\u077F" for c in s)


def split_name(raw: str) -> Tuple[str, str]:
    """(latin_name, arabic_name) from one input line; spelling kept exactly."""
    words = raw.replace("|", " ").split()
    return (" ".join(w for w in words if not _has_ar(w)),
            " ".join(w for w in words if _has_ar(w)))


# ---------------------------------------------------------------- text checks
def verify_text(text: str, font_key: Optional[str]) -> List[str]:
    """Every character must exist in the font, shape to a real glyph, and be
    covered by the shaped output. Returns problems (empty = ok)."""
    import uharfbuzz as hb
    info = fonts.get(font_key, "auto", text)
    tt, hb_font = fonts._load(info.path)
    cmap = tt.getBestCmap()
    problems = []
    for ch in text:
        if not ch.isspace() and ord(ch) not in cmap:
            problems.append(f"character U+{ord(ch):04X} missing in {info.family}")
    buf = hb.Buffer(); buf.add_str(text); buf.guess_segment_properties()
    hb.shape(hb_font, buf, {})
    if any(g.codepoint == 0 for g in buf.glyph_infos):
        problems.append("a letter shaped to the missing-glyph box")
    if not buf.glyph_infos:
        problems.append("nothing was shaped")
    # every non-space glyph must actually produce an outline (catches dropped
    # composite glyphs such as dotted Arabic letters)
    n_vis = sum(1 for g in buf.glyph_infos
                if not text[min(g.cluster, len(text) - 1)].isspace())
    paths, _, _ = fonts.text_outlines(text, font_key, 100)
    if len(paths) < n_vis:
        problems.append(f"{n_vis - len(paths)} glyph(s) came out empty")
    return problems


# ---------------------------------------------------------------- text paths
def _merge(paths: List[VPath], fill, label) -> VPath:
    out = VPath(fill=fill, label=label)
    for p in paths:
        out.segments.extend(p.segments)
    return out


def _text_path(text, font_key, fill, label, size=200) -> Optional[VPath]:
    if not text:
        return None
    paths, _, _ = fonts.text_outlines(text, font_key, size, fill=fill, x=0, y=0)
    return _merge(paths, fill, label) if paths else None


def _fit(p: VPath, cx, cy, max_w, max_h) -> VPath:
    x0, y0, x1, y1 = p.bounds()
    w, h = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
    s = min(max_w / w, max_h / h)
    return p.transformed(s, s, cx - s * (x0 + x1) / 2, cy - s * (y0 + y1) / 2)


def _knockout(outers, holes, fill, label) -> VPath:
    """Outer contours positive area, hole contours negative area (nonzero rule)."""
    out = VPath(fill=fill, label=label)
    for subs, want_pos in ((outers, True), (holes, False)):
        for sp in subs:
            v = VPath(list(sp))
            if (v.signed_area() > 0) != want_pos:
                v = v.reversed()
            out.segments.extend(v.segments)
    return out


def _petal(fill) -> VPath:
    p = VPath(fill=fill, label="petal")
    p.move_to(0, 0)
    p.curve_to(34, -30, 34, -80, 0, -100)
    p.curve_to(-34, -80, -34, -30, 0, 0)
    p.close()
    return p


# ---------------------------------------------------------------- symbols
def _symbol(style: str, seed: int, pal, initial: str, font_key) -> List[VPath]:
    """Symbol centred at (0,0), radius about 100."""
    P, S, A, D, L = [_rgba(c) for c in pal]
    out: List[VPath] = []
    glyph = _text_path(initial, font_key, L, "initial") if initial else None

    if style == "geometric":
        v = seed % 3
        if v == 0:
            out += [circle_path(0, 0, 100, P, "disc"),
                    regular_polygon(0, 0, 62, 3, S, -90, "triangle"),
                    circle_path(0, 8, 22, A, "dot")]
        elif v == 1:
            out += [rect_path(-90, -90, 180, 180, P, rx=28, label="tile"),
                    circle_path(-20, -20, 52, S, "disc"),
                    polygon_path([(-10, 90), (90, 90), (90, -10)], A, "wedge")]
        else:
            out += [regular_polygon(0, 0, 100, 6, P, -90, "hexagon"),
                    regular_polygon(0, 0, 58, 6, S, -60, "hexagon-inner"),
                    circle_path(0, 0, 24, A, "core")]
    elif style in ("monogram", "combination"):
        v = seed % 3
        if v == 0:
            out.append(circle_path(0, 0, 100, P, "badge"))
        elif v == 1:
            out.append(rect_path(-90, -90, 180, 180, P, rx=36, label="badge"))
        else:
            out.append(regular_polygon(0, 0, 104, 6, P, -90, "badge"))
        if glyph is not None:
            out.append(_fit(glyph, 0, 0, 100, 100))
    elif style == "abstract":
        n = [5, 6, 8][seed % 3]
        cols = [P, S, A]
        for i in range(n):
            col = cols[i % 3] if seed % 2 else (P if i % 2 == 0 else S)
            out.append(_petal(col).transformed(1, 1, 0, 0, 360.0 * i / n, 0, 0))
        out.append(circle_path(0, 0, 14, D, "centre"))
    elif style == "negative":
        base = (circle_path(0, 0, 100, P) if seed % 2 == 0
                else rect_path(-92, -92, 184, 184, P, rx=30))
        if glyph is not None:
            g = _fit(glyph, 0, 0, 120, 120)
            out.append(_knockout(base.subpaths(), g.subpaths(), P, "negative-space mark"))
        else:
            out.append(base)
    elif style == "minimal":
        if seed % 2 == 0:
            out.append(circle_path(0, 0, 18, P, "dot"))
        else:
            out += [rect_path(-60, -4, 120, 8, P, rx=4, label="bar"),
                    circle_path(60, 0, 10, A, "dot")]
    elif style == "arabic":
        out += [polygon_path([(0, -100), (100, 0), (0, 100), (-100, 0)], P, "diamond"),
                polygon_path([(-70, -70), (70, -70), (70, 70), (-70, 70)], S, "square"),
                regular_polygon(0, 0, 36, 8, A, -90, "core")]
    return [o for o in out if o is not None and o.segments]


# ---------------------------------------------------------------- concepts
def _pick_font(cands, seed):
    keys = {f.key for f in fonts.registry()}
    cands = [c for c in cands if c in keys]
    if not cands:
        return None
    return cands[seed % len(cands)]


def _latin_font(style, seed):
    return _pick_font({"typographic": ["dejavu-serif", "dejavu-sans", "liberation-sans"],
                       "minimal": ["liberation-sans", "dejavu-sans"]}.get(
        style, ["dejavu-sans", "liberation-sans", "dejavu-serif"]), seed)


def _arabic_font(style, seed):
    c = ["noto-naskh", "noto-kufi", "noto-sans-arabic"] if style == "arabic" \
        else ["noto-kufi", "noto-naskh", "noto-sans-arabic"]
    return _pick_font(c, seed)


def build_concept(style: str, seed: int, latin: str, arabic: str, pal) -> Tuple[VecDoc, dict]:
    P, S, A, D, L = [_rgba(c) for c in pal]
    lf, af = _latin_font(style, seed), _arabic_font(style, seed)
    initial = (latin or arabic)[:1]
    sym_font = lf if latin else af
    upper = style in ("typographic", "minimal", "geometric", "combination")
    word = []
    if latin:
        word.append(("latin", _text_path(latin.upper() if upper else latin, lf, D, "wordmark")))
    if arabic:
        word.append(("arabic", _text_path(arabic, af, D, "wordmark-ar")))
    word = [(k, p) for k, p in word if p is not None]

    W, H = 1400, 1000
    doc = VecDoc(W, H, label=f"{style}-{seed}")
    sym = [] if style == "typographic" else _symbol(style, seed, pal, initial, sym_font)

    def place_symbol(cx, cy, size):
        k = size / 200.0
        for p in sym:
            doc.add(p.transformed(k, k, cx, cy))

    def place_words(cx, y, max_w, max_h):
        for kind, p in word:
            cap = max_h * (0.62 if (latin and arabic and kind == "arabic") else 1.0)
            f = _fit(p, cx, 0, max_w, cap)
            _, y0, _, y1 = f.bounds()
            doc.add(f.transformed(1, 1, 0, y - y0))
            y += (y1 - y0) + 40

    if not sym:
        place_words(W / 2, 380, 1100, 230)
    elif style == "combination":
        place_symbol(330, H / 2, 420)
        n_sym = len(doc.paths)
        place_words(960, 330 if len(word) > 1 else 420, 640, 170)
        tw = doc.paths[n_sym:]
        ys0 = min(q.bounds()[1] for q in tw); ys1 = max(q.bounds()[3] for q in tw)
        dy = H / 2 - (ys0 + ys1) / 2
        doc.paths[n_sym:] = [q.transformed(1, 1, 0, dy) for q in tw]
    else:
        size = 220 if style == "minimal" else 440
        place_symbol(W / 2, 330, size)
        place_words(W / 2, 330 + size / 2 + 70, 1000, 170)
    if style == "typographic":
        x0, y0, x1, y1 = doc.bounds()
        doc.add(rect_path(x0, y1 + 36, (x1 - x0) * 0.28, 16, A, rx=8, label="accent-rule"))
    x0, y0, x1, y1 = doc.bounds()
    m = 90
    out = VecDoc(x1 - x0 + 2 * m, y1 - y0 + 2 * m, label=doc.label)
    for p in doc.paths:
        out.add(p.transformed(1, 1, m - x0, m - y0))
    return out, {"latin_font": lf, "arabic_font": af,
                 "nodes": out.node_count(), "paths": len(out.paths)}


def _bw(doc: VecDoc) -> VecDoc:
    out = VecDoc(doc.width, doc.height, label=doc.label + "-bw")
    for p in doc.paths:
        lum = relative_luminance(tuple(p.fill[:3])) if p.fill else 0
        out.add(VPath(segments=list(p.segments),
                      fill=(0, 0, 0, 255) if lum < 0.75 else (255, 255, 255, 255),
                      label=p.label))
    return out


def _sheet(docs: List[VecDoc], path: str, labels: List[str]):
    from PIL import Image, ImageDraw
    tiles = []
    for i, d in enumerate(docs):
        tmp = os.path.join(tempfile.gettempdir(), f"_sheet_{os.getpid()}_{i}.jpg")
        raster.render_to(d, tmp, max_px=640, background=(255, 255, 255))
        tiles.append(Image.open(tmp).convert("RGB"))
    th = max(t.size[1] for t in tiles)
    sheet = Image.new("RGB", (sum(t.size[0] + 20 for t in tiles) + 20, th + 80), (245, 245, 245))
    dr = ImageDraw.Draw(sheet)
    x = 20
    for t, lab in zip(tiles, labels):
        sheet.paste(t, (x, 60 + (th - t.size[1]) // 2))
        dr.text((x + 8, 20), lab, fill=(40, 40, 40))
        x += t.size[0] + 20
    sheet.save(path, quality=92)
    return path


# ---------------------------------------------------------------- run
def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    options = options or {}
    raw = (options.get("name") or "").strip()
    if not raw:
        raise ValueError("brand name is missing")
    latin, arabic = split_name(raw)
    raw2 = (options.get("name2") or "").strip()
    if raw2:
        l2, a2 = split_name(raw2)
        latin, arabic = latin or l2, arabic or a2
    style = options.get("style", "combination")
    if style == "arabic" and not arabic:
        style = "combination"
    pal = PALETTES.get(options.get("industry", "creative"), PALETTES["creative"])
    if options.get("colour") in PALETTES:
        pal = PALETTES[options["colour"]]
    custom = _HEX.search(str(options.get("colour_hex", "") or ""))
    if custom:
        pal = ("#" + custom.group(1),) + tuple(pal[1:])

    warnings: List[str] = []
    for txt, k in ((latin, _latin_font(style, 0)), (arabic, _arabic_font(style, 0))):
        if txt:
            warnings += [f"{txt}: {m}" for m in verify_text(txt, k)]
    out_dir = os.path.join(workdir, "output")
    os.makedirs(out_dir, exist_ok=True)

    concepts = [build_concept(style, s, latin, arabic, pal) for s in range(3)]
    main, meta = concepts[0]
    title = (latin + " " + arabic).strip()
    files = export.export_all(main, out_dir, "AI_LOGO_FINAL", formats=("svg", "pdf"), title=title)
    png = os.path.join(out_dir, "AI_LOGO_TRANSPARENT.png")
    raster.render_to(main, png, max_px=3000, background=None)
    files.append({"path": png, "label": "AI_LOGO_TRANSPARENT.png", "kind": "png"})
    files += export.export_all(_bw(main), out_dir, "AI_LOGO_BW", formats=("svg",), title=title + " B&W")
    for i, (d, _) in enumerate(concepts[1:], start=2):
        files += export.export_all(d, out_dir, f"AI_LOGO_ALT{i}", formats=("svg",), title=title)
    sheet = _sheet([d for d, _ in concepts], os.path.join(out_dir, "AI_LOGO_PREVIEW.jpg"),
                   ["1 (main)", "2 (alt)", "3 (alt)"])
    qa = export.qa_exports([f for f in files if f["kind"] in ("svg", "pdf")])
    warnings += qa["warnings"]
    metrics = dict(qa["metrics"])
    metrics.update({"style": style, "latin_name": latin, "arabic_name": arabic,
                    "paths": meta["paths"], "nodes": meta["nodes"]})
    return {"files": files, "preview": sheet,
            "report": {"status": "ok" if not warnings else "ok_with_warnings",
                       "warnings": warnings, "metrics": metrics}}
