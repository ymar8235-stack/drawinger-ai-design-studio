"""Font registry + text-to-real-vector outlines via uharfbuzz + fontTools.

Arabic shaping is done with HarfBuzz (uharfbuzz wheels), so connected Arabic
letters come out as correctly joined glyph outlines — real editable vector
paths, never raster text. All bundled fonts are OFL (commercial use allowed).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import uharfbuzz as hb
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.recordingPen import DecomposingRecordingPen, RecordingPen
from fontTools.ttLib import TTFont

from .vecdoc import Seg, VPath

_FONT_DIRS = [
    "/usr/share/fonts", "/usr/share/fonts/truetype",
    os.path.expanduser("~/.fonts"),
    os.path.join(os.path.dirname(__file__), "..", "..", "assets", "fonts"),
]


@dataclass
class FontInfo:
    key: str
    family: str
    path: str
    script: str  # 'arabic' | 'latin' | 'both'
    style: str   # 'kufi' | 'naskh' | 'sans' | 'serif' | 'display'
    weight: str
    license: str = "OFL-1.1"


_CANDIDATES = [
    FontInfo("noto-kufi", "Noto Kufi Arabic", "noto/NotoKufiArabic-Bold.ttf", "arabic", "kufi", "bold"),
    FontInfo("noto-kufi-regular", "Noto Kufi Arabic", "noto/NotoKufiArabic-Regular.ttf", "arabic", "kufi", "regular"),
    FontInfo("noto-naskh", "Noto Naskh Arabic", "noto/NotoNaskhArabic-Bold.ttf", "arabic", "naskh", "bold"),
    FontInfo("noto-naskh-regular", "Noto Naskh Arabic", "noto/NotoNaskhArabic-Regular.ttf", "arabic", "naskh", "regular"),
    FontInfo("noto-sans-arabic", "Noto Sans Arabic", "noto/NotoSansArabic-Bold.ttf", "arabic", "sans", "bold"),
    FontInfo("noto-sans-arabic-regular", "Noto Sans Arabic", "noto/NotoSansArabic-Regular.ttf", "arabic", "sans", "regular"),
    FontInfo("dejavu-sans", "DejaVu Sans", "dejavu/DejaVuSans-Bold.ttf", "latin", "sans", "bold"),
    FontInfo("dejavu-sans-regular", "DejaVu Sans", "dejavu/DejaVuSans.ttf", "latin", "sans", "regular"),
    FontInfo("dejavu-serif", "DejaVu Serif", "dejavu/DejaVuSerif-Bold.ttf", "latin", "serif", "bold"),
    FontInfo("liberation-sans", "Liberation Sans", "liberation/LiberationSans-Bold.ttf", "latin", "sans", "bold"),
    FontInfo("poppins-regular", "Poppins", "google/Poppins-Regular.ttf", "latin", "sans", "regular"),
    FontInfo("poppins-semibold", "Poppins", "google/Poppins-SemiBold.ttf", "latin", "sans", "semibold"),
    FontInfo("poppins-bold", "Poppins", "google/Poppins-Bold.ttf", "latin", "sans", "bold"),
    FontInfo("dm-serif-display", "DM Serif Display", "google/DMSerifDisplay-Regular.ttf", "latin", "serif", "regular"),
    FontInfo("pt-serif-regular", "PT Serif", "google/PT_Serif-Web-Regular.ttf", "latin", "serif", "regular"),
    FontInfo("pt-serif-bold", "PT Serif", "google/PT_Serif-Web-Bold.ttf", "latin", "serif", "bold"),
    FontInfo("bebas-neue", "Bebas Neue", "google/BebasNeue-Regular.ttf", "latin", "display", "regular"),
    FontInfo("tajawal-regular", "Tajawal", "google/Tajawal-Regular.ttf", "arabic", "sans", "regular"),
    FontInfo("tajawal-medium", "Tajawal", "google/Tajawal-Medium.ttf", "arabic", "sans", "medium"),
    FontInfo("tajawal-bold", "Tajawal", "google/Tajawal-Bold.ttf", "arabic", "sans", "bold"),
    FontInfo("amiri-regular", "Amiri", "google/Amiri-Regular.ttf", "arabic", "naskh", "regular"),
    FontInfo("amiri-bold", "Amiri", "google/Amiri-Bold.ttf", "arabic", "naskh", "bold"),
    FontInfo("almarai-regular", "Almarai", "google/Almarai-Regular.ttf", "arabic", "sans", "regular"),
    FontInfo("almarai-bold", "Almarai", "google/Almarai-Bold.ttf", "arabic", "sans", "bold"),
    FontInfo("plex-arabic-regular", "IBM Plex Sans Arabic", "google/IBMPlexSansArabic-Regular.ttf", "arabic", "sans", "regular"),
    FontInfo("plex-arabic-bold", "IBM Plex Sans Arabic", "google/IBMPlexSansArabic-Bold.ttf", "arabic", "sans", "bold"),
]

_cache: Dict[str, Tuple[TTFont, object]] = {}
_registry: Optional[List[FontInfo]] = None


def registry() -> List[FontInfo]:
    global _registry
    if _registry is not None:
        return _registry
    found = []
    for info in _CANDIDATES:
        for d in _FONT_DIRS:
            p = os.path.join(d, info.path)
            if os.path.isfile(p):
                found.append(FontInfo(info.key, info.family, p, info.script,
                                      info.style, info.weight, info.license))
                break
    _registry = found
    return found


def get(key_or_none: Optional[str], script: str = "auto", text: str = "") -> FontInfo:
    reg = registry()
    if not reg:
        raise RuntimeError("No usable fonts found on system")
    if key_or_none:
        for f in reg:
            if f.key == key_or_none:
                return f
    if script == "auto":
        script = "arabic" if any('\u0600' <= ch <= '\u06FF' for ch in text) else "latin"
    for f in reg:
        if f.script in (script, "both"):
            return f
    return reg[0]


def _load(path: str):
    if path in _cache:
        return _cache[path]
    tt = TTFont(path, fontNumber=0)
    with open(path, "rb") as fh:
        hb_font = hb.Font(hb.Face(fh.read()))
    _cache[path] = (tt, hb_font)
    return _cache[path]


class _OutlineRecorder:
    """Records glyph outline as pure cubic segments (TrueType quadratics are
    converted by Cu2QuPen), mapped into doc units (y-down)."""

    def __init__(self, glyph_set=None):
        # Decompose composite glyphs (Arabic dots/hamza are components)
        self.rec = DecomposingRecordingPen(glyph_set) if glyph_set is not None else RecordingPen()
        self.pen = Cu2QuPen(self.rec, max_err=1.0)

    def to_segments(self, scale: float, ox: float, oy: float) -> List[Seg]:
        segs: List[Seg] = []
        cur = start = (0, 0)
        for op, args in self.rec.value:
            if op == "moveTo":
                (x, y), = args
                segs.append(('M', ox + x * scale, oy - y * scale))
            elif op == "lineTo":
                (x, y), = args
                segs.append(('L', ox + x * scale, oy - y * scale))
            elif op == "curveTo":
                (c1x, c1y), (c2x, c2y), (x, y) = args
                segs.append(('C', ox + c1x * scale, oy - c1y * scale,
                             ox + c2x * scale, oy - c2y * scale,
                             ox + x * scale, oy - y * scale))
            elif op == "qCurveTo":
                segs.extend(self._quad_run(args, cur, start, scale, ox, oy))
            elif op == "closePath":
                segs.append(('Z',))
            if op == "moveTo":
                cur = start = args[0]
            elif op in ("lineTo",):
                cur = args[0]
            elif op == "curveTo":
                cur = args[-1]
            elif op == "qCurveTo":
                cur = args[-1] if args[-1] is not None else start
        return segs

    @staticmethod
    def _quad_run(args, cur, start, scale, ox, oy):
        """TrueType qCurveTo: off-curve points with implied on-curve midpoints."""
        pts = list(args)
        if pts[-1] is None:  # closed contour with no on-curve point
            offs = pts[:-1]
            first_on = ((offs[-1][0] + offs[0][0]) / 2, (offs[-1][1] + offs[0][1]) / 2)
            cur = first_on
            end = first_on
        else:
            offs, end = pts[:-1], pts[-1]
        out = []

        def conv(pt):
            return (ox + pt[0] * scale, oy - pt[1] * scale)
        seq = []
        for i, o in enumerate(offs):
            seq.append((o, ((o[0] + offs[i + 1][0]) / 2, (o[1] + offs[i + 1][1]) / 2)
                        if i + 1 < len(offs) else end))
        c = cur
        for ctrl, on in seq:
            q1 = (c[0] + 2 / 3 * (ctrl[0] - c[0]), c[1] + 2 / 3 * (ctrl[1] - c[1]))
            q2 = (on[0] + 2 / 3 * (ctrl[0] - on[0]), on[1] + 2 / 3 * (ctrl[1] - on[1]))
            a, b, d = conv(q1), conv(q2), conv(on)
            out.append(('C', a[0], a[1], b[0], b[1], d[0], d[1]))
            c = on
        return out


def text_outlines(text: str, font_key: Optional[str], size: float,
                  fill=(0, 0, 0, 255), x: float = 0.0, y: float = 0.0,
                  anchor: str = "left") -> Tuple[List[VPath], float, float]:
    """Shape text and return (paths, width, height) in doc units.

    y is the baseline. Arabic is shaped by HarfBuzz so letters connect
    correctly. anchor: left|center|right on x.
    """
    info = get(font_key, "auto", text)
    tt, hb_font = _load(info.path)
    upem = tt["head"].unitsPerEm
    scale = size / upem

    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(hb_font, buf, {})
    infos = buf.glyph_infos
    poss = buf.glyph_positions

    glyph_set = tt.getGlyphSet()
    cmap = tt.getBestCmap()

    # total advance for anchoring
    total_adv = sum(p.x_advance for p in poss) * scale
    start_x = x
    if anchor == "center":
        start_x = x - total_adv / 2
    elif anchor == "right":
        start_x = x - total_adv

    paths: List[VPath] = []
    pen_x = start_x
    min_y = 0.0
    max_y = 0.0
    for ginfo, gpos in zip(infos, poss):
        gid = ginfo.codepoint
        try:
            gname = tt.getGlyphName(gid)
        except Exception:
            gname = None
        if gname and gname in glyph_set:
            glyph = glyph_set[gname]
            rec = _OutlineRecorder(glyph_set)
            try:
                glyph.draw(rec.pen)
            except Exception:
                rec = None
            if rec is not None and rec.rec.value:
                ox = pen_x + gpos.x_offset * scale
                oy = y + gpos.y_offset * scale
                segs = rec.to_segments(scale, ox, oy)
                if segs:
                    vp = VPath(segments=segs, fill=fill, label=f"glyph:{gname}")
                    paths.append(vp)
                    b = vp.bounds()
                    min_y = min(min_y, b[1]); max_y = max(max_y, b[3])
        pen_x += gpos.x_advance * scale
    if not paths:
        max_y = y; min_y = y - size
    return paths, total_adv, (max_y - min_y)


def measure(text: str, font_key: Optional[str], size: float) -> float:
    info = get(font_key, "auto", text)
    tt, hb_font = _load(info.path)
    upem = tt["head"].unitsPerEm
    buf = hb.Buffer(); buf.add_str(text); buf.guess_segment_properties()
    hb.shape(hb_font, buf, {})
    return sum(p.x_advance for p in buf.glyph_positions) * size / upem
