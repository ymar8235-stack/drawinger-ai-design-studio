"""Tool 08 - Mockup Generator.

Places the user's own logo (never redrawn, never replaced) on 8 rendered scenes:
business cards, stationery, mug, tote bag, T-shirt, wall sign, phone screen, packaging box.

How it works (all CPU, no AI image model):
  * each object is built procedurally (geometry, material grain, lighting gradient, shadow);
  * the logo is printed onto the object's flat face, then the face is warped with a real
    perspective transform (cv2), a cylinder mapping (mug) or a fold displacement (cloth);
  * the logo's pixels come from the user's file: an SVG is rasterised at high resolution,
    a PNG/JPG is used as it is.
Honest limit: these are rendered scenes, not photographs of real products.
"""
from __future__ import annotations

import math
import os
import zipfile
from typing import Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .common import raster
from .common.palette import contrast_ratio

SCENES = [
    ("business_cards", "Business cards", "كروت شخصية"),
    ("stationery", "Letterhead + envelope", "ورق رسمي + ظرف"),
    ("mug", "Mug", "مج"),
    ("tote", "Tote bag", "شنطة قماش"),
    ("tshirt", "T-shirt", "تيشيرت"),
    ("sign", "Wall sign", "لافتة حيطة"),
    ("phone", "Phone screen", "شاشة موبايل"),
    ("box", "Packaging box", "علبة تغليف"),
]

TOOL = {
    "number": 8, "key": "mockup_generator",
    "name_en": "Mockup Generator", "name_ar": "مولّد الموك أب",
    "desc_en": "Send your logo and get it placed on 8 rendered scenes: business cards, stationery, mug, tote bag, "
              "T-shirt, wall sign, phone screen and a packaging box, with perspective, shadows and material grain. "
              "Your logo is placed as it is, never redrawn. These are rendered scenes, not photos of real products.",
    "desc_ar": "ابعت شعارك وهيتحط على 8 مشاهد: كروت، ورق رسمي، مج، شنطة قماش، تيشيرت، لافتة، شاشة موبايل وعلبة، "
               "بمنظور وظلال وملمس خامة. الشعار بيتحط زي ما هو من غير أي إعادة رسم. دي مشاهد مرسومة، مش صور منتجات حقيقية.",
    "category": 1, "accepts": ["svg", "image"], "multi_file": False,
    "options": [
        {"key": "scene", "default": "all",
         "choices": [("all", "All 8 scenes", "كل المشاهد (8)")] + [(k, e, a) for k, e, a in SCENES]},
    ],
}

W, H = 1800, 1350


# ----------------------------------------------------------------- logo loading
def load_logo(src: str, warnings: List[str]) -> Image.Image:
    """RGBA image of the user's logo, tightly cropped, long side ~1400 px."""
    if src.lower().endswith(".svg"):
        from .tool_03_logo_refinement import load_svg
        from .tool_04_logo_variations import Piece, _bbox, _doc, _paths_for
        w_, h_, items, w0 = load_svg(src)
        warnings += w0
        if not items:
            raise ValueError("the SVG has no vector shapes")
        pieces = [Piece(ii, sub, _bbox(sub["pts"])) for ii, it in enumerate(items)
                  for sub in it["subs"] if len(sub["pts"]) >= 2]
        doc = _doc(_paths_for(pieces, items), margin_frac=0.0)
        im = raster.render(doc, scale=1400 / max(doc.width, doc.height, 1)).convert("RGBA")
    else:
        im = Image.open(src)
        im = im.convert("RGBA")
        a = np.asarray(im)[..., 3]
        if a.min() > 250:  # opaque: key out a flat background taken from the corners
            rgb = np.asarray(im)[..., :3].astype(np.float32)
            corners = np.array([rgb[0, 0], rgb[0, -1], rgb[-1, 0], rgb[-1, -1]])
            if np.abs(corners - corners.mean(0)).max() < 14:
                bg = corners.mean(0)
                d = np.sqrt(((rgb - bg) ** 2).sum(-1))
                al = np.clip((d - 12) / 40.0, 0, 1)
                arr = np.asarray(im).copy()
                arr[..., 3] = (al * 255).astype(np.uint8)
                im = Image.fromarray(arr)
                warnings.append("The image had a plain background, which was removed so only the logo is placed.")
            else:
                warnings.append("The image has a busy or non-flat background, so it is placed as a rectangle. "
                                "A transparent PNG or an SVG gives better results.")
        s = 1400 / max(im.size)
        if s < 1:
            im = im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.LANCZOS)
        elif max(im.size) < 500:
            warnings.append("The logo image is small, so it will look soft on large items. Send a larger file or an SVG.")
    bb = im.split()[3].point(lambda v: 255 if v > 8 else 0).getbbox()
    if not bb:
        raise ValueError("the logo is empty or fully transparent")
    return im.crop(bb)


def logo_stats(logo: Image.Image):
    a = np.asarray(logo)
    op = a[..., 3] > 200
    rgb = a[..., :3][op].astype(np.float32)
    if len(rgb) == 0:
        return (60, 60, 60), (60, 60, 60), [(60, 60, 60)]
    mean = rgb.mean(0)
    # dominant colour: most frequent 32-level bin, ignoring near-white
    q = (rgb // 32).astype(int)
    keys = q[:, 0] * 64 + q[:, 1] * 8 + q[:, 2]
    nonwhite = rgb.min(1) < 225
    use = keys[nonwhite] if nonwhite.sum() > 50 else keys
    vals, cnt = np.unique(use, return_counts=True)
    k = vals[cnt.argmax()]
    dom = np.array([(k // 64) * 32 + 16, ((k // 8) % 8) * 32 + 16, (k % 8) * 32 + 16], dtype=np.float32)
    share = cnt / cnt.sum()
    sig = [np.array([(v // 64) * 32 + 16, ((v // 8) % 8) * 32 + 16, (v % 8) * 32 + 16]) for v, sh in zip(vals, share) if sh >= 0.04]
    return tuple(mean), tuple(dom), [tuple(c) for c in sig] or [tuple(dom)]


# ----------------------------------------------------------------- small helpers
def _lum(c):
    c = [x / 255 for x in c[:3]]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _contrast(a, b):
    la, lb = _lum(a), _lum(b)
    if la < lb:
        la, lb = lb, la
    return (la + 0.05) / (lb + 0.05)


def pick_surfaces(logo_mean, logo_dom, sig):
    """Two object colours that show the logo with good contrast (the logo itself is never recoloured)."""
    cands = [(250, 250, 248), (238, 232, 218), (28, 30, 36), (60, 66, 80),
             tuple(int(x) for x in logo_dom)]
    # a candidate equal to the logo's own colour is useless
    def sc(c):
        return min(_contrast(c, x) for x in sig)
    scored = sorted(cands, key=lambda c: -sc(c))
    best = scored[0]
    second = next((c for c in scored[1:] if sc(c) >= 2.0 and
                   sum(abs(x - y) for x, y in zip(c, best)) > 25), None)
    if second is None:
        second = (222, 218, 208) if _lum(best) > 0.5 else (60, 66, 80)
        if sc(second) < 2.0:
            second = best
    return best, second


def mix(a, b, t):
    return tuple(a[i] * (1 - t) + b[i] * t for i in range(3))


_rng = np.random.default_rng(7)


def smooth_noise(h, w, cells, seed=0):
    r = np.random.default_rng(seed)
    small = r.random((max(2, int(cells * h / max(w, h))) + 2, max(2, int(cells * w / max(w, h))) + 2)).astype(np.float32)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)


def grain(h, w, amount, seed=1):
    r = np.random.default_rng(seed)
    n = r.standard_normal((h, w)).astype(np.float32)
    n = cv2.GaussianBlur(n, (0, 0), 0.8)
    return 1.0 + n * amount


def background(color, kind="desk", seed=3):
    base = np.empty((H, W, 3), np.float32)
    base[:] = color
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    # light falls off from the upper left
    d = np.sqrt(((xx - W * 0.35) / W) ** 2 + ((yy - H * 0.25) / H) ** 2)
    light = 1.12 - 0.42 * d
    base *= light[..., None]
    if kind == "desk":
        base *= (grain(H, W, 0.018, seed) * (0.97 + 0.06 * smooth_noise(H, W, 6, seed)))[..., None]
    elif kind == "wall":
        n = smooth_noise(H, W, 40, seed) * 0.5 + smooth_noise(H, W, 8, seed + 1) * 0.5
        base *= (0.93 + 0.12 * n)[..., None] * grain(H, W, 0.03, seed)[..., None]
    return base


def shadow(canvas, polys, offset=(26, 34), blur=22, opacity=0.38, grow=0):
    m = np.zeros((H, W), np.uint8)
    for p in polys:
        cv2.fillPoly(m, [np.round(np.array(p) + offset).astype(np.int32)], 255)
    if grow:
        m = cv2.dilate(m, np.ones((grow, grow), np.uint8))
    m = cv2.GaussianBlur(m.astype(np.float32) / 255, (0, 0), blur)
    canvas *= (1 - opacity * m)[..., None]
    # tight contact shadow
    m2 = np.zeros((H, W), np.uint8)
    for p in polys:
        cv2.fillPoly(m2, [np.round(np.array(p) + (offset[0] * 0.2, offset[1] * 0.2)).astype(np.int32)], 255)
    m2 = cv2.GaussianBlur(m2.astype(np.float32) / 255, (0, 0), max(2, blur * 0.18))
    canvas *= (1 - opacity * 0.55 * m2)[..., None]


def make_face(w, h, base, logo, box, grain_amt=0.025, light=(0.0, 0.0), seed=1, paper=True):
    """Flat face with material grain, the logo printed in `box` (x,y,w,h), and a lighting gradient."""
    img = np.empty((h, w, 3), np.float32)
    img[:] = base
    g = grain(h, w, grain_amt, seed)
    if paper:
        g = g * (0.985 + 0.03 * smooth_noise(h, w, 30, seed + 5))
    img *= g[..., None]
    if logo is not None and box is not None:
        bx, by, bw, bh = box
        s = min(bw / logo.width, bh / logo.height)
        lw, lh = max(1, int(logo.width * s)), max(1, int(logo.height * s))
        lg = logo.resize((lw, lh), Image.LANCZOS)
        arr = np.asarray(lg).astype(np.float32)
        al = arr[..., 3:4] / 255.0
        x0 = int(bx + (bw - lw) / 2)
        y0 = int(by + (bh - lh) / 2)
        reg = img[y0:y0 + lh, x0:x0 + lw]
        tex = g[y0:y0 + lh, x0:x0 + lw, None]
        ink = arr[..., :3] * tex          # the print takes the material grain
        reg[:] = reg * (1 - al) + ink * al
    if light != (0.0, 0.0):
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        t = (xx / w) * light[0] + (yy / h) * light[1]
        img *= (1.0 + 0.26 * (0.5 - t))[..., None]
    return np.clip(img, 0, 255)


def warp_face(canvas, face, quad, edge=None, shade=1.0):
    """Perspective-warp `face` onto the canvas at `quad` (4 points TL, TR, BR, BL)."""
    h, w = face.shape[:2]
    q = np.array(quad, np.float32)
    qw = max(np.linalg.norm(q[1] - q[0]), np.linalg.norm(q[2] - q[3]))
    if qw * 1.4 < w:
        f = qw * 1.4 / w
        face = cv2.resize(face, (max(2, int(w * f)), max(2, int(h * f))), interpolation=cv2.INTER_AREA)
        h, w = face.shape[:2]
    src = np.array([[0, 0], [w, 0], [w, h], [0, h]], np.float32)
    M = cv2.getPerspectiveTransform(src, q)
    out = cv2.warpPerspective(face * shade, M, (W, H), flags=cv2.INTER_LINEAR)
    m = cv2.warpPerspective(np.ones((h, w), np.float32), M, (W, H), flags=cv2.INTER_LINEAR)
    inner = cv2.erode((m > 0.999).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(np.float32)
    m = np.clip(cv2.GaussianBlur((m > 0.5).astype(np.float32), (0, 0), 0.8), 0, 1)
    canvas[:] = canvas * (1 - m[..., None]) + out * m[..., None]
    return m


def rect_quad(cx, cy, w, h, rot=0.0, persp=(0, 0, 0, 0)):
    a = math.radians(rot)
    pts = []
    for (dx, dy), (px, py) in zip([(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)],
                                   [(persp[0], persp[1]), (persp[2], persp[3]), (0, 0), (0, 0)]):
        pts.append((cx + dx * math.cos(a) - dy * math.sin(a) + px, cy + dx * math.sin(a) + dy * math.cos(a) + py))
    return pts


def edge_line(canvas, p, q, color, th=2, alpha=0.5):
    ov = canvas.copy()
    cv2.line(ov, tuple(int(v) for v in p), tuple(int(v) for v in q), color, th, cv2.LINE_AA)
    canvas[:] = canvas * (1 - alpha) + ov * alpha


# ----------------------------------------------------------------- scenes
def scene_business_cards(logo, A, B, pal):
    cv = background(mix((226, 224, 220), pal["dom"], 0.10), "desk", 11)
    cw, ch = 700, 400
    # stack of cards (thickness) + front card, second card (back) tilted
    q_back = rect_quad(900, 690, cw * 1.5, ch * 1.5, -9, (8, -4, -6, 6))
    shadow(cv, [q_back], (30, 40), 26, 0.4)
    for i in range(6, 0, -1):
        qq = [(x + 0, y + i * 1.6) for x, y in q_back]
        edge = tuple(c * 0.78 for c in B)
        warp_face(cv, make_face(80, 50, edge, None, None, 0.02, seed=i), qq)
    f2 = make_face(1050, 600, B, logo, (365, 215, 320, 170), 0.02, light=(0.7, 0.5), seed=21)
    warp_face(cv, f2, q_back)
    q_front = rect_quad(700, 540, cw * 1.55, ch * 1.55, 7, (-6, 4, 8, -4))
    q_front = [(x - 120, y - 150) for x, y in q_front]
    shadow(cv, [q_front], (26, 34), 22, 0.42)
    for i in range(5, 0, -1):
        warp_face(cv, make_face(80, 50, tuple(c * 0.8 for c in A), None, None, 0.02, seed=i + 9),
                  [(x, y + i * 1.5) for x, y in q_front])
    f1 = make_face(1085, 620, A, logo, (180, 110, 725, 400), 0.02, light=(0.7, 0.5), seed=22)
    warp_face(cv, f1, q_front)
    return cv


def _lines(face, x, y, w, n, gap, color=(150, 150, 150), th=10, short=0.55):
    h = face.shape[0]
    for i in range(n):
        ww = w if i < n - 1 else int(w * short)
        face[y + i * gap:y + i * gap + th, x:x + ww] = color
    return face


def scene_stationery(logo, A, B, pal):
    cv = background(mix((222, 220, 216), pal["dom"], 0.10), "desk", 12)
    # letterhead
    lw, lh = 840, 1188
    sheet = make_face(lw, lh, (252, 252, 250), logo, (70, 70, 300, 120), 0.015, light=(0.6, 0.9), seed=31)
    sheet[320:330, 70:230] = (170, 170, 170)
    _lines(sheet, 70, 400, 700, 14, 38, (175, 175, 175), 9)
    _lines(sheet, 70, 1000, 300, 3, 26, (190, 190, 190), 7)
    q = [(150, 110), (880, 150), (850, 1230), (110, 1190)]
    q = [(150, 60), (880, 120), (860, 1290), (120, 1240)]
    shadow(cv, [q], (24, 32), 22, 0.38)
    warp_face(cv, sheet, q)
    # envelope (DL)
    ew, eh = 1100, 550
    env = make_face(ew, eh, (246, 244, 238), logo, (50, 50, 260, 100), 0.02, light=(0.6, 0.8), seed=32)
    _lines(env, 560, 280, 420, 3, 40, (160, 160, 160), 10, 0.7)
    # flap triangle hint
    ov = env.copy()
    pts = np.array([[0, 0], [ew, 0], [ew // 2, 250]], np.int32)
    cv2.fillPoly(ov, [pts], (232, 229, 222))
    env = ov
    cv2.line(env, (0, 0), (ew // 2, 250), (205, 202, 195), 3, cv2.LINE_AA)
    cv2.line(env, (ew, 0), (ew // 2, 250), (205, 202, 195), 3, cv2.LINE_AA)
    # logo drawn on the flap face is not changed, so redo it over the flap
    env = make_face(ew, eh, (246, 244, 238), None, None, 0.02, light=(0.6, 0.8), seed=32)
    env = _lines(env, 560, 300, 420, 3, 40, (160, 160, 160), 10, 0.7)
    s = min(260 / logo.width, 100 / logo.height)
    lg = np.asarray(logo.resize((max(1, int(logo.width * s)), max(1, int(logo.height * s))), Image.LANCZOS)).astype(np.float32)
    al = lg[..., 3:4] / 255
    env[60:60 + lg.shape[0], 60:60 + lg.shape[1]] = env[60:60 + lg.shape[0], 60:60 + lg.shape[1]] * (1 - al) + lg[..., :3] * al
    qe = rect_quad(1150, 930, 780, 390, -5, (0, 0, 0, 0))
    shadow(cv, [qe], (22, 30), 20, 0.4)
    warp_face(cv, env, qe)
    # small card on top
    cd = make_face(700, 400, B, logo, (150, 90, 400, 220), 0.02, light=(0.6, 0.8), seed=33)
    qc = rect_quad(1280, 640, 330, 190, 12, (0, 0, 0, 0))
    shadow(cv, [qc], (14, 20), 12, 0.45)
    warp_face(cv, cd, qc)
    return cv


def _cloth(h, w, seed, strength=7.0):
    n1 = smooth_noise(h, w, 3, seed) - 0.5
    n2 = smooth_noise(h, w, 6, seed + 1) - 0.5
    f = (n1 * 1.0 + n2 * 0.35) * strength * 4
    return f.astype(np.float32)


def _apply_folds(tex, mask, seed, strength=6.0, shade_gain=0.22):
    h, w = tex.shape[:2]
    f = _cloth(h, w, seed, strength)
    xx, yy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    mx, my = xx + f * 0.8, yy + np.roll(f, 37, 0) * 0.8
    out = cv2.remap(tex, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    gx = cv2.Sobel(cv2.GaussianBlur(f, (0, 0), 6), cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(cv2.GaussianBlur(f, (0, 0), 6), cv2.CV_32F, 0, 1, ksize=3)
    sh = 1.0 + shade_gain * np.clip((gx * 0.9 + gy * 0.5) / (np.abs(gx).max() + 1e-6) * 1.4, -1, 1)
    return out * sh[..., None]


def _weave(h, w, base, amt=0.05):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    wv = 1 + amt * (np.sin(xx * 1.9) * np.sin(yy * 1.9)) + amt * 0.6 * np.sin(xx * 0.7 + yy * 0.1)
    return wv


def scene_tote(logo, A, B, pal):
    cv = background(mix((232, 230, 226), pal["dom"], 0.12), "desk", 13)
    S = 1000
    tex = make_face(S, S, A, logo, (300, 470, 400, 330), 0.03, seed=41, paper=False)
    tex *= _weave(S, S, A, 0.045)[..., None]
    tex = _apply_folds(tex, None, 5, 3.5, 0.09)
    tex = np.clip(tex, 0, 255)
    mask = np.zeros((S, S), np.uint8)
    body = np.array([[190, 300], [810, 300], [830, 950], [170, 950]], np.int32)
    cv2.fillPoly(mask, [body], 255)
    hand = np.zeros((S, S), np.uint8)
    for cx in (330, 670):
        pts = np.array([(cx - 110 * math.cos(t), 300 - 230 * math.sin(t) * (1 if True else 1))
                        for t in np.linspace(0, math.pi, 40)], np.int32)
        pts = np.array([(cx + 0 + 0, 300)], np.int32)
    hmask = np.zeros((S, S), np.uint8)
    for (x0, x1) in ((260, 460), (540, 740)):
        pts = np.array([(x0 + (x1 - x0) * t / 40 if False else (x0 + x1) / 2 + ((x1 - x0) / 2) * math.cos(a),
                         300 - 170 * math.sin(a)) for a in np.linspace(0, math.pi, 50)], np.int32)
        cv2.polylines(hmask, [pts.reshape(-1, 1, 2)], False, 255, 34, cv2.LINE_AA)
    # handles behind bag top edge
    full = np.maximum(mask, hmask)
    # handle colour slightly darker
    hand_col = tuple(c * 0.9 for c in A)
    hand_img = np.empty((S, S, 3), np.float32)
    hand_img[:] = hand_col
    hand_img *= (grain(S, S, 0.03, 4) * _weave(S, S, A, 0.05))[..., None]
    # bag top hem
    img = np.where(mask[..., None] > 0, tex, hand_img)
    cv2.rectangle(img, (190, 300), (810, 340), tuple(float(c * 0.93) for c in A), -1)
    a = (full.astype(np.float32) / 255)
    a = cv2.GaussianBlur(a, (0, 0), 0.9)
    # vertical shading: darker bottom + sides
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    img *= (1.05 - 0.22 * ((xx - 480) / 500) ** 2 - 0.12 * (yy / S))[..., None]
    q = [(300, 150), (1500, 150), (1500, 1280), (300, 1280)]
    scale = 1.25
    flat_quad = [(450, 80), (1350, 80), (1350, 1280), (450, 1280)]
    # place flat tote with slight perspective on a canvas layer
    layer = cv.copy()
    lay = np.zeros((H, W, 3), np.float32)
    m = np.zeros((H, W), np.float32)
    quad = [(430, 70), (1380, 100), (1370, 1290), (440, 1270)]
    src = np.array([[0, 0], [S, 0], [S, S], [0, S]], np.float32)
    Mx = cv2.getPerspectiveTransform(src, np.array(quad, np.float32))
    lay = cv2.warpPerspective(img, Mx, (W, H), flags=cv2.INTER_AREA)
    m = cv2.warpPerspective(a, Mx, (W, H), flags=cv2.INTER_LINEAR)
    sh = np.clip((m * 255).astype(np.uint8), 0, 255)
    cnts = cv2.findContours((m > 0.5).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    shadow_polys = [c.reshape(-1, 2).astype(np.float32) for c in cnts if cv2.contourArea(c) > 500]
    shadow(cv, shadow_polys, (30, 38), 26, 0.35)
    cv[:] = cv * (1 - m[..., None]) + lay * m[..., None]
    return cv


def _shirt_mask(S):
    m = np.zeros((S, S), np.uint8)
    pts = [(400, 110), (250, 150), (70, 320), (140, 430), (265, 365), (262, 930), (738, 930), (735, 365),
           (860, 430), (930, 320), (750, 150), (600, 110)]
    # neckline curve
    neck = [(600 + (400 - 600) * t + 0, 110 + 190 * math.sin(math.pi * t)) for t in np.linspace(0, 1, 30)]
    poly = np.array(pts + neck[1:-1], np.int32)
    cv2.fillPoly(m, [poly], 255)
    return m, neck


def scene_tshirt(logo, A, B, pal):
    cv = background(mix((230, 229, 226), pal["dom"], 0.12), "desk", 14)
    S = 1000
    tex = make_face(S, S, A, logo, (340, 330, 320, 260), 0.03, seed=51, paper=False)
    tex *= _weave(S, S, A, 0.03)[..., None]
    tex = np.clip(_apply_folds(tex, None, 9, 4.0, 0.10), 0, 255)
    m, neck = _shirt_mask(S)
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    # side darkening and sleeve shading
    tex *= (1.04 - 0.28 * ((xx - 500) / 480) ** 2)[..., None]
    # collar rib
    rib = np.zeros((S, S), np.uint8)
    cv2.polylines(rib, [np.array(neck, np.int32).reshape(-1, 1, 2)], False, 255, 22, cv2.LINE_AA)
    rc = tuple(float(c * 0.82) for c in A)
    ribm = (cv2.GaussianBlur(rib.astype(np.float32) / 255, (0, 0), 1.0))[..., None]
    tex = tex * (1 - ribm) + np.array(rc, np.float32) * ribm
    a = cv2.GaussianBlur(m.astype(np.float32) / 255, (0, 0), 1.0)
    quad = [(260, 60), (1500, 60), (1500, 1300), (260, 1300)]
    quad = [(330, 60), (1470, 60), (1470, 1300), (330, 1300)]
    src = np.array([[0, 0], [S, 0], [S, S], [0, S]], np.float32)
    Mx = cv2.getPerspectiveTransform(src, np.array(quad, np.float32))
    lay = cv2.warpPerspective(tex, Mx, (W, H), flags=cv2.INTER_AREA)
    mm = cv2.warpPerspective(a, Mx, (W, H), flags=cv2.INTER_LINEAR)
    cnts = cv2.findContours((mm > 0.5).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    shadow(cv, [c.reshape(-1, 2).astype(np.float32) for c in cnts if cv2.contourArea(c) > 500], (24, 34), 28, 0.33)
    cv[:] = cv * (1 - mm[..., None]) + lay * mm[..., None]
    return cv


def scene_mug(logo, A, B, pal):
    cv = background(mix((228, 226, 222), pal["dom"], 0.12), "desk", 15)
    r, ry, top, bottom, cx = 330, 92, 330, 1050, 760
    tw, th = int(math.pi * r), bottom - top + 200
    tex = make_face(tw, th, A, logo, (tw * 0.2, 130, tw * 0.6, 430), 0.012, seed=61, paper=False)
    # handle (behind body)
    hm = np.zeros((H, W), np.uint8)
    cv2.ellipse(hm, (cx + r - 10, (top + bottom) // 2 + 20), (190, 210), 0, -80, 80, 255, 62, cv2.LINE_AA)
    hmf = cv2.GaussianBlur(hm.astype(np.float32) / 255, (0, 0), 0.8)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    hshade = 0.8 + 0.3 * np.clip(1 - np.abs(yy - (top + bottom) / 2) / 260, 0, 1) * 0
    hc = np.empty((H, W, 3), np.float32)
    hc[:] = tuple(c * 0.9 for c in A)
    # ground shadow
    shadow_ell = np.zeros((H, W), np.float32)
    cv2.ellipse(shadow_ell, (cx + 40, bottom + 25), (r + 130, ry + 40), 0, 0, 360, 1.0, -1, cv2.LINE_AA)
    shadow_ell = cv2.GaussianBlur(shadow_ell, (0, 0), 28)
    cv *= (1 - 0.45 * shadow_ell)[..., None]
    cv[:] = cv * (1 - hmf[..., None]) + hc * hmf[..., None]
    # body via cylinder mapping
    X = xx - cx
    inside = np.abs(X) < r
    s = np.sqrt(np.clip(1 - (X / r) ** 2, 0, 1))
    theta = np.arcsin(np.clip(X / r, -1, 1))
    top_edge = top + ry * s
    bot_edge = bottom + ry * s
    body = inside & (yy >= top_edge) & (yy <= bot_edge)
    map_x = (tw / 2 + r * theta).astype(np.float32)
    map_y = (yy - top - ry * s + 20).astype(np.float32)
    flat = cv2.remap(tex, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    # lighting: diffuse + specular band
    lit = 0.62 + 0.46 * np.cos(theta - 0.55)
    spec = 0.38 * np.power(np.clip(np.cos(theta - 0.62), 0, 1), 36)
    spec2 = 0.12 * np.power(np.clip(np.cos(theta + 0.9), 0, 1), 12)
    flat = flat * lit[..., None] + 255 * (spec + spec2)[..., None]
    bm = cv2.GaussianBlur(body.astype(np.float32), (0, 0), 0.8)
    cv[:] = cv * (1 - bm[..., None]) + np.clip(flat, 0, 255) * bm[..., None]
    # rim and interior
    rim = np.zeros((H, W), np.float32)
    cv2.ellipse(rim, (cx, top), (r, ry), 0, 180, 360, 1.0, -1, cv2.LINE_AA)
    cv2.ellipse(rim, (cx, top), (r, ry), 0, 0, 180, 1.0, -1, cv2.LINE_AA)
    inner = np.zeros((H, W), np.float32)
    cv2.ellipse(inner, (cx, top), (r - 16, ry - 7), 0, 0, 360, 1.0, -1, cv2.LINE_AA)
    rim = cv2.GaussianBlur(rim, (0, 0), 0.8) * (1 - bm)
    inner = cv2.GaussianBlur(inner, (0, 0), 0.8)
    rimc = np.array([min(255, c * 1.05) for c in A], np.float32)
    cv[:] = cv * (1 - rim[..., None]) + rimc * rim[..., None]
    inn_col = np.array([c * 0.45 for c in A], np.float32)
    gradient = 0.75 + 0.35 * np.clip((xx - (cx - r)) / (2 * r), 0, 1)
    cv[:] = cv * (1 - inner[..., None]) + (inn_col * gradient[..., None]) * inner[..., None]
    return cv


def scene_sign(logo, A, B, pal):
    cv = background(mix((214, 212, 208), pal["dom"], 0.08), "wall", 16)
    quad = [(260, 470), (1540, 400), (1540, 900), (260, 880)]
    # soft wall light above the sign
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    cone = np.exp(-(((xx - 900) / 900) ** 2 + ((yy - 380) / 420) ** 2))
    cv *= (0.85 + 0.30 * cone)[..., None]
    shadow(cv, [quad], (42, 56), 30, 0.42)
    thick = [(x + 10, y + 14) for x, y in quad]
    warp_face(cv, make_face(80, 50, tuple(c * 0.55 for c in A), None, None, 0.02, seed=3), thick)
    face = make_face(1600, 620, A, logo, (200, 90, 1200, 440), 0.02, light=(0.9, 0.5), seed=71, paper=False)
    # brushed look
    face *= (1 + 0.018 * np.sin(np.arange(1600) * 0.4)[None, :, None] * 0)
    warp_face(cv, face, quad)
    # standoff screws
    for (x, y) in ((quad[0][0] + 38, quad[0][1] + 38), (quad[1][0] - 38, quad[1][1] + 38),
                   (quad[2][0] - 38, quad[2][1] - 38), (quad[3][0] + 38, quad[3][1] - 38)):
        cv2.circle(cv, (int(x + 4), int(y + 6)), 12, (60, 60, 60), -1, cv2.LINE_AA)
        cv2.circle(cv, (int(x), int(y)), 11, (190, 190, 192), -1, cv2.LINE_AA)
        cv2.circle(cv, (int(x - 3), int(y - 3)), 4, (245, 245, 245), -1, cv2.LINE_AA)
    return cv


def scene_phone(logo, A, B, pal):
    cv = background(mix((226, 226, 230), pal["dom"], 0.16), "desk", 17)
    pw, ph = 560, 1140
    dev = np.zeros((ph, pw, 3), np.float32)
    dev[:] = (14, 14, 16)
    scr = make_face(pw - 44, ph - 44, B, logo, (110, 420, pw - 44 - 220, 250), 0.006, seed=81, paper=False)
    yy, xx = np.mgrid[0:ph - 44, 0:pw - 44].astype(np.float32)
    scr *= (1.03 - 0.12 * (yy / (ph - 44)))[..., None]
    dev[22:ph - 22, 22:pw - 22] = scr
    cv2.rectangle(dev, (pw // 2 - 70, 40), (pw // 2 + 70, 66), (8, 8, 9), -1, cv2.LINE_AA)
    # glare
    gl = np.zeros((ph, pw), np.float32)
    cv2.fillPoly(gl, [np.array([[22, 22], [320, 22], [22, 520]], np.int32)], 1.0)
    gl = cv2.GaussianBlur(gl, (0, 0), 20) * 0.10
    dev = dev * (1 - gl[..., None]) + 255 * gl[..., None]
    # rounded corners mask
    rm = np.zeros((ph, pw), np.uint8)
    cv2.rectangle(rm, (0, 0), (pw - 1, ph - 1), 255, -1)
    rr = 70
    mask = np.zeros((ph * 2, pw * 2), np.uint8)
    cv2.rectangle(mask, (rr * 2, 0), (pw * 2 - rr * 2, ph * 2), 255, -1)
    cv2.rectangle(mask, (0, rr * 2), (pw * 2, ph * 2 - rr * 2), 255, -1)
    for c in ((rr * 2, rr * 2), (pw * 2 - rr * 2, rr * 2), (rr * 2, ph * 2 - rr * 2), (pw * 2 - rr * 2, ph * 2 - rr * 2)):
        cv2.circle(mask, c, rr * 2, 255, -1, cv2.LINE_AA)
    mask = cv2.resize(mask, (pw, ph), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    quad = [(520, 150), (1190, 110), (1210, 1230), (500, 1190)]
    # side thickness
    sh_poly = [quad]
    shadow(cv, sh_poly, (50, 50), 34, 0.45)
    side = [(x + 14, y + 10) for x, y in quad]
    warp_face(cv, np.full((60, 40, 3), (70, 72, 78), np.float32), side)
    # warp device with rounded alpha
    src = np.array([[0, 0], [pw, 0], [pw, ph], [0, ph]], np.float32)
    Mx = cv2.getPerspectiveTransform(src, np.array(quad, np.float32))
    lay = cv2.warpPerspective(dev, Mx, (W, H), flags=cv2.INTER_AREA)
    mm = cv2.warpPerspective(mask, Mx, (W, H), flags=cv2.INTER_LINEAR)
    cv[:] = cv * (1 - mm[..., None]) + lay * mm[..., None]
    return cv


def scene_box(logo, A, B, pal):
    cv = background(mix((228, 226, 222), pal["dom"], 0.12), "desk", 18)
    Fq = [(300, 520), (990, 570), (990, 1130), (300, 1060)]
    Sq = [(990, 570), (1290, 510), (1290, 1030), (990, 1130)]
    Tq = [(300, 520), (990, 570), (1290, 510), (600, 460)]
    allp = [Fq, Sq, Tq]
    hull = cv2.convexHull(np.array(sum(allp, []), np.float32)).reshape(-1, 2)
    shadow(cv, [hull], (50, 40), 34, 0.45)
    ff = make_face(1100, 900, A, logo, (230, 220, 640, 460), 0.02, light=(0.6, 0.9), seed=91)
    warp_face(cv, ff, Fq, shade=1.0)
    sd = make_face(500, 900, B, logo, (110, 330, 280, 200), 0.02, light=(0.0, 0.8), seed=92)
    warp_face(cv, sd, Sq, shade=0.72)
    tp = make_face(1100, 480, A, logo, (390, 100, 320, 280), 0.02, light=(0.7, 0.2), seed=93)
    warp_face(cv, tp, Tq, shade=1.1)
    edge_line(cv, Tq[0], Tq[1], (255, 255, 255), 2, 0.5)
    edge_line(cv, Tq[1], Tq[2], (255, 255, 255), 2, 0.35)
    edge_line(cv, Fq[1], Fq[2], (0, 0, 0), 2, 0.25)
    return cv


FUNCS = {"business_cards": scene_business_cards, "stationery": scene_stationery, "mug": scene_mug,
         "tote": scene_tote, "tshirt": scene_tshirt, "sign": scene_sign, "phone": scene_phone, "box": scene_box}


def _label_font(size):
    try:
        from .common import fonts
        info = fonts.get("poppins-semibold", "latin", "A")
        return ImageFont.truetype(getattr(info, "path"), size)
    except Exception:
        return ImageFont.load_default()


def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    if not input_paths:
        raise ValueError("no input file")
    options = options or {}
    which = options.get("scene", "all")
    keys = [k for k, _, _ in SCENES] if which == "all" else [which]
    for k in keys:
        if k not in FUNCS:
            raise ValueError("unknown scene")
    os.makedirs(workdir, exist_ok=True)
    warnings: List[str] = []
    logo = load_logo(input_paths[0], warnings)
    mean, dom, sig = logo_stats(logo)
    A, B = pick_surfaces(mean, dom, sig)
    pal = {"dom": dom}
    qa = {"min_logo_contrast": round(float(min(_contrast(A, x) for x in sig)), 2),
          "logo_aspect": round(logo.width / logo.height, 3)}
    if qa["min_logo_contrast"] < 2.0:
        warnings.append("The logo has low contrast on the chosen object colour. It is placed unchanged.")
    ratio = logo.width / logo.height
    if ratio > 4.5 or ratio < 0.22:
        warnings.append("The logo is very wide or very tall, so it prints small on items with a square print area.")
    names = {k: n for k, n, _ in SCENES}
    outs: List[Tuple[str, str]] = []
    for k in keys:
        cv = FUNCS[k](logo, A, B, pal)
        # slight global grade and film grain so the render does not look flat
        cv = np.clip(cv * grain(H, W, 0.008, 5)[..., None], 0, 255).astype(np.uint8)
        p = os.path.join(workdir, f"MOCKUP_{k.upper()}.png")
        Image.fromarray(cv).save(p)
        outs.append((k, p))
    files = []
    if len(outs) == 1:
        k, p = outs[0]
        jp = p[:-4] + ".jpg"
        Image.open(p).convert("RGB").save(jp, quality=94)
        files += [{"path": p, "label": os.path.basename(p), "kind": "png"},
                  {"path": jp, "label": os.path.basename(jp), "kind": "jpg"}]
        preview = p
    else:
        tw, th, gap = 600, 450, 24
        sheet = Image.new("RGB", (4 * tw + 5 * gap, 2 * (th + 54) + gap), (245, 245, 243))
        d = ImageDraw.Draw(sheet)
        f = _label_font(26)
        for i, (k, p) in enumerate(outs):
            im = Image.open(p).convert("RGB").resize((tw, th), Image.LANCZOS)
            x = gap + (i % 4) * (tw + gap)
            y = gap + (i // 4) * (th + 54)
            sheet.paste(im, (x, y))
            d.text((x, y + th + 10), names[k], fill=(40, 40, 44), font=f)
        sp = os.path.join(workdir, "MOCKUP_SHEET_PREVIEW.png")
        sheet.save(sp)
        pdf = os.path.join(workdir, "MOCKUP_SHEET.pdf")
        sheet.save(pdf, "PDF", resolution=150)
        zp = os.path.join(workdir, "MOCKUPS.zip")
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            for k, p in outs:
                z.write(p, os.path.basename(p))
                jp = p[:-4] + ".jpg"
                Image.open(p).convert("RGB").save(jp, quality=94)
                z.write(jp, os.path.basename(jp))
            z.write(sp, os.path.basename(sp))
        files += [{"path": zp, "label": "MOCKUPS.zip", "kind": "zip"},
                  {"path": pdf, "label": "MOCKUP_SHEET.pdf", "kind": "pdf"}]
        preview = sp
    status = "ok_with_warnings" if warnings else "ok"
    return {"files": files, "preview": preview,
            "report": {"status": status, "warnings": warnings,
                       "metrics": {"scenes": keys, "object_colours": [[int(x) for x in A], [int(x) for x in B]], **qa,
                                   "logo_placed_unchanged": True}}}
