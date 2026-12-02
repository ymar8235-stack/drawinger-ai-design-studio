"""Tool 09 - Typography Assistant.

Rule-based, curated recommendations (not AI): picks an Arabic and/or Latin font
pairing for the brand's personality, shows the user's own text in the chosen fonts
(real HarfBuzz-shaped outlines, so Arabic letters stay connected and nothing is
stretched), gives a type scale (sizes, weights, line height, tracking) and a
measured size match between the Arabic and Latin fonts.

Outputs: TYPOGRAPHY_SHEET.png / .pdf / .svg (vector) and TYPOGRAPHY.json.
Every font is bundled and free for commercial use (assets/fonts/LICENSES.md).
"""
from __future__ import annotations

import json
import os
from typing import Dict, List, Tuple

from .common import export, fonts
from .common.vecdoc import VecDoc, rect_path

TONES = [("modern", "Modern / tech", "عصري / تقني"), ("luxury", "Luxury / elegant", "فخم / أنيق"),
         ("friendly", "Friendly / playful", "ودود / مرح"), ("corporate", "Corporate / trust", "شركات / ثقة"),
         ("bold", "Bold / impact", "قوي / جريء"), ("traditional", "Traditional / heritage", "تراثي / كلاسيكي")]
LANGS = [("both", "Arabic + Latin", "عربي + إنجليزي"), ("arabic", "Arabic only", "عربي بس"),
         ("latin", "Latin only", "إنجليزي بس")]

TOOL = {
    "number": 6, "key": "typography_assistant",
    "name_en": "Typography Assistant", "name_ar": "مساعد الخطوط",
    "desc_en": "Recommends Arabic and Latin fonts that fit your brand, shows your own text in them, and gives a "
               "type scale (sizes, weights, spacing). Curated rules, not AI. All fonts are free for commercial use.",
    "desc_ar": "بيرشّحلك خطوط عربي وإنجليزي مناسبة لشخصية البراند، ويعرض كلامك بيها، ويدّيك سلّم أحجام ووزن وتباعد. "
               "اختيارات مدروسة بقواعد مش ذكاء اصطناعي. كل الخطوط مجانية للاستخدام التجاري.",
    "category": 1, "accepts": ["brief"], "multi_file": False, "options": [],
    "wizard": [
        {"key": "text", "kind": "text",
         "prompt_en": "Type your brand name or a sample line. For both scripts use Arabic | English, e.g. مكتبة الأمل | Al Amal Books",
         "prompt_ar": "اكتب اسم البراند أو جملة تجريبية. لو عايز الاتنين اكتبهم كده: عربي | English"},
        {"key": "tone", "kind": "choice", "choices": TONES,
         "prompt_en": "Pick the brand personality.", "prompt_ar": "اختار شخصية البراند."},
        {"key": "lang", "kind": "choice", "choices": LANGS,
         "prompt_en": "Which scripts do you need?", "prompt_ar": "محتاج أنهي كتابة؟"},
    ],
}

# tone -> (arabic display, arabic body, latin display, latin body, why, arabic alternative, latin alternative)
PAIRS = {
    "modern": ("almarai-bold", "almarai-regular", "poppins-semibold", "poppins-regular",
               "Clean geometric sans in both scripts: same modern feel, even stroke contrast.",
               "plex-arabic-bold", "poppins-bold"),
    "luxury": ("amiri-bold", "amiri-regular", "dm-serif-display", "pt-serif-regular",
               "High-contrast serif display with a calm serif body. Amiri is a classic Naskh with a refined rhythm.",
               "noto-naskh", "pt-serif-bold"),
    "friendly": ("tajawal-bold", "tajawal-regular", "poppins-bold", "poppins-regular",
                 "Rounded, open shapes and generous counters read warm and approachable.",
                 "almarai-bold", "poppins-semibold"),
    "corporate": ("plex-arabic-bold", "plex-arabic-regular", "poppins-semibold", "pt-serif-regular",
                  "Neutral, sturdy sans for headings with a readable serif body text. Reads as stable and trustworthy.",
                  "noto-sans-arabic", "liberation-sans"),
    "bold": ("noto-kufi", "tajawal-regular", "bebas-neue", "poppins-regular",
             "Heavy Kufi and a tall condensed Latin display for impact. Keep the body in a light, plain sans.",
             "tajawal-bold", "poppins-bold"),
    "traditional": ("noto-naskh", "amiri-regular", "pt-serif-bold", "pt-serif-regular",
                    "Naskh and serif forms carry a calligraphic, heritage feel.",
                    "amiri-bold", "dm-serif-display"),
}

AR_BODY = "الخط الجيد يخلّي الكلام واضح وسهل القراءة، ويعبّر عن شخصية البراند."
LA_BODY = "Good type makes words clear and easy to read, and carries the brand's character."
AR_ALPHA = "أ ب ت ث ج ح خ د ذ ر ز س ش ص ض ط ظ ع غ ف ق ك ل م ن ه و ي"
LA_ALPHA = "Aa Bb Cc Dd Ee Ff Gg Hh Ii Jj Kk Ll Mm 0123456789"
INK = (24, 26, 34, 255)
MUTED = (110, 114, 126, 255)
ACCENT = (70, 80, 200, 255)

W = 1600.0


def _has_arabic(s: str) -> bool:
    return any("\u0600" <= c <= "\u06FF" for c in s)


def _text(doc, txt, key, size, x, y, color=INK, anchor="left", max_w=None):
    """Draw one shaped line. Shrinks the size so it fits max_w. Returns (size, height)."""
    if max_w:
        w = fonts.measure(txt, key, size)
        if w > max_w:
            size = size * max_w / w
    paths, w, h = fonts.text_outlines(txt, key, size, fill=color, x=x, y=y, anchor=anchor)
    for p in paths:
        doc.add(p)
    return size, w


def _glyph_check(text: str, key: str) -> List[str]:
    from .tool_01_logo_builder import verify_text
    try:
        return verify_text(text, key)
    except Exception as e:  # noqa: BLE001
        return [str(e)[:80]]


def _metric(key: str, ch: str, size=200.0) -> float:
    paths, _, _ = fonts.text_outlines(ch, key, size)
    if not paths:
        return size * 0.7
    b0 = min(p.bounds()[1] for p in paths)
    b1 = max(p.bounds()[3] for p in paths)
    return b1 - b0


def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    options = options or {}
    raw = (options.get("text") or "").strip()
    if not raw:
        raise ValueError("write a brand name or sample line first")
    tone = options.get("tone", "modern")
    if tone not in PAIRS:
        tone = "modern"
    lang = options.get("lang", "both")
    os.makedirs(workdir, exist_ok=True)
    warnings: List[str] = []

    parts = [p.strip() for p in raw.split("|") if p.strip()]
    ar_txt = next((p for p in parts if _has_arabic(p)), None)
    la_txt = next((p for p in parts if not _has_arabic(p)), None)
    if lang in ("both", "arabic") and not ar_txt:
        ar_txt = "اسم البراند"
        warnings.append("No Arabic text was given, so a placeholder Arabic line is shown.")
    if lang in ("both", "latin") and not la_txt:
        la_txt = "Brand Name"
        warnings.append("No Latin text was given, so a placeholder Latin line is shown.")
    if lang == "arabic":
        la_txt = None
    if lang == "latin":
        ar_txt = None

    ad, ab, ld, lb, why, a_alt, l_alt = PAIRS[tone]
    info = {k: fonts.get(k) for k in {ad, ab, ld, lb, a_alt, l_alt}}
    missing = [k for k in (ad, ab, ld, lb) if not any(f.key == k for f in fonts.registry())]
    if missing:
        raise RuntimeError("font files missing: " + ", ".join(missing))

    # glyph coverage of the user's own text in the display fonts
    if ar_txt:
        for pr in _glyph_check(ar_txt, ad):
            warnings.append(f"Arabic display font: {pr}")
    if la_txt:
        for pr in _glyph_check(la_txt, ld):
            warnings.append(f"Latin display font: {pr}")

    # measured size match: Arabic alif height vs Latin cap height
    match = None
    if ar_txt and la_txt:
        alif = _metric(ab, "ا")
        cap = _metric(lb, "H")
        match = round(alif / cap, 2) if cap else None

    # ---- layout
    doc = VecDoc(W, 3000.0, label="TYPOGRAPHY")
    doc.background = (255, 255, 255, 255)
    y = 120.0
    L, R = 100.0, W - 100.0
    _text(doc, "Typography Recommendation", "poppins-bold", 52, L, y, INK)
    y += 50
    tone_name = next(e for v, e, a in TONES if v == tone)
    _text(doc, f"Personality: {tone_name}", "poppins-regular", 24, L, y, MUTED)
    y += 36
    for line in _wrap(why, 105):
        _text(doc, line, "poppins-regular", 22, L, y, MUTED)
        y += 32
    y += 30
    scale = [("Heading 1", 1.0, 64, "Bold", 1.15, "0"), ("Heading 2", 0.62, 40, "Bold", 1.2, "0"),
             ("Body", 0.31, 22, "Regular", 1.55, "0"), ("Caption", 0.22, 15, "Regular", 1.4, "+1%")]

    def block(title, txt, dkey, bkey, body_sample, alpha, is_ar):
        nonlocal y
        doc.add(rect_path(L, y, R - L, 4, ACCENT))
        y += 50
        _text(doc, title, "poppins-semibold", 26, L, y, ACCENT)
        di, bi = info[dkey], info[bkey]
        _text(doc, f"Display: {di.family} {di.weight}     Body: {bi.family} {bi.weight}", "poppins-regular", 20, R, y, MUTED, anchor="right")
        y += 40
        if is_ar:
            _text(doc, txt, dkey, 130, R, y + 130, INK, anchor="right", max_w=R - L)
            y += 245
            _text(doc, body_sample, bkey, 34, R, y, INK, anchor="right", max_w=R - L)
            y += 60
            _text(doc, alpha, bkey, 32, R, y, MUTED, anchor="right", max_w=R - L)
            y += 70
        else:
            _text(doc, txt, dkey, 130, L, y + 110, INK, max_w=R - L)
            y += 170
            _text(doc, body_sample, bkey, 30, L, y, INK, max_w=R - L)
            y += 56
            _text(doc, alpha, bkey, 30, L, y, MUTED, max_w=R - L)
            y += 66
        # type scale table
        _text(doc, "Type scale (relative to a 16 px base)", "poppins-semibold", 20, L, y, INK)
        y += 22
        for name, rel, px, wt, lh, trk in scale:
            key = dkey if name.startswith("Heading") else bkey
            wt = info[key].weight.capitalize()
            sample = "Aa" if not is_ar else "أب"
            sz = min(px * 1.0, 56)
            base = y + max(sz, 26) * 0.85 + (sz * 0.25 if is_ar else 0)
            _text(doc, sample, key, sz, L + 10, base, INK)
            tr = trk if not is_ar else "0 (never letter-space Arabic)"
            _text(doc, f"{name}   {px} px   {wt}   line height {lh}   tracking {tr}",
                  "poppins-regular", 19, L + 150, base - 4, MUTED)
            y = base + (sz * 0.3 if is_ar else 8) + 22
        y += 20

    if ar_txt:
        block("ARABIC", ar_txt, ad, ab, AR_BODY, AR_ALPHA, True)
    if la_txt:
        block("LATIN", la_txt, ld, lb, LA_BODY, LA_ALPHA, False)

    # pairing note and alternatives
    doc.add(rect_path(L, y, R - L, 4, ACCENT))
    y += 50
    _text(doc, "Pairing and alternatives", "poppins-semibold", 26, L, y, ACCENT)
    y += 44
    notes: List[str] = []
    if match:
        notes.append(f"Size match: set the Latin text at about {int(round(100 / match))}% of the Arabic size "
                     f"(measured: Arabic alif is {match}x the Latin capital height at equal point size).")
    if ar_txt:
        notes.append(f"Arabic alternative: {info[a_alt].family} {info[a_alt].weight}.")
    if la_txt:
        notes.append(f"Latin alternative: {info[l_alt].family} {info[l_alt].weight}.")
    notes += ["Arabic: do not add letter spacing, do not slant it (no fake italics), do not stretch it; letters must stay connected.",
              "Use at most two weights per script, and keep Heading 1 and Body at least 2 steps apart in weight or size.",
              "All fonts are free for commercial use (SIL OFL or equivalent). See assets/fonts/LICENSES.md."]
    for n in notes:
        for line in _wrap(n, 112):
            _text(doc, line, "poppins-regular", 21, L, y, INK)
            y += 31
        y += 8
    doc.height = y + 60

    files = export.export_all(doc, workdir, "TYPOGRAPHY_SHEET", formats=("svg", "pdf", "png"),
                              png_px=2400, title="Typography Recommendation")
    rec = {"tone": tone, "languages": lang, "text": raw,
           "arabic": None if not ar_txt else {"display": _fi(info[ad]), "body": _fi(info[ab]), "alternative": _fi(info[a_alt])},
           "latin": None if not la_txt else {"display": _fi(info[ld]), "body": _fi(info[lb]), "alternative": _fi(info[l_alt])},
           "latin_to_arabic_size_percent": None if not match else int(round(100 / match)),
           "reason": why, "method": "curated rules by personality, not AI"}
    jpath = os.path.join(workdir, "TYPOGRAPHY.json")
    with open(jpath, "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=2)
    files.append({"path": jpath, "label": "TYPOGRAPHY.json", "kind": "json"})
    qa = export.qa_exports([f for f in files if f["kind"] == "svg"])
    status = "ok" if not warnings and qa.get("ok", True) else "ok_with_warnings"
    png = next(f["path"] for f in files if f["kind"] == "png")
    return {"files": files, "preview": png,
            "report": {"status": status, "warnings": warnings,
                       "metrics": {"tone": tone, "arabic_display": ad if ar_txt else None,
                                   "latin_display": ld if la_txt else None, "size_match": match}}}


def _fi(f) -> dict:
    return {"family": f.family, "weight": f.weight, "style": f.style, "licence": f.license}


def _wrap(t: str, n: int) -> List[str]:
    words, lines, cur = t.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > n:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    return lines
