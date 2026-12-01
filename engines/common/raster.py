"""Rasterizer for VecDoc -> PNG/JPG/WebP via PIL polygon masks (C speed).

Each VPath's subpaths are filled onto one mask and combined with XOR, which
matches even-odd filling; engines normalise hole winding so this matches the
SVG/PDF nonzero output for all pathological cases we generate (nested
outer/hole/island alternation). Strokes drawn last with ImageDraw.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

from .vecdoc import VecDoc


def _fill_mask(polys, w, h) -> np.ndarray:
    acc = np.zeros((h, w), dtype=np.int16)  # winding number (nonzero rule, same as SVG/PDF)
    for poly in polys:
        if len(poly) < 3:
            continue
        xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
        x0 = max(0, int(min(xs))); y0 = max(0, int(min(ys)))
        x1 = min(w, int(max(xs)) + 2); y1 = min(h, int(max(ys)) + 2)
        if x1 - x0 < 1 or y1 - y0 < 1:
            continue
        tmp = Image.new("L", (x1 - x0, y1 - y0), 0)
        dr = ImageDraw.Draw(tmp)
        dr.polygon([(float(x - x0), float(y - y0)) for x, y in poly], fill=255)
        area = 0.0
        for i in range(len(poly) - 1):
            area += poly[i][0] * poly[i + 1][1] - poly[i + 1][0] * poly[i][1]
        area += poly[-1][0] * poly[0][1] - poly[0][0] * poly[-1][1]
        acc[y0:y1, x0:x1] += (1 if area > 0 else -1) * np.array(tmp, dtype=np.int16) // 255
    return acc != 0


def render(doc: VecDoc, scale: float = 1.0, out_size=None, ss: int = None) -> Image.Image:
    """Render with 2x2 supersampling (anti-aliased edges) when the result is small
    enough for the 2 GB budget; premultiplied averaging keeps transparent edges clean."""
    if out_size is not None:
        W0, H0 = out_size
        scale = min(W0 / doc.width, H0 / doc.height)
    if ss is None:
        fw, fh = doc.width * scale, doc.height * scale
        ss = 2 if fw * fh <= 4_000_000 else 1
    if ss > 1:
        big = _render1(doc, scale * ss)
        a = np.asarray(big, dtype=np.float32)
        h2, w2 = (a.shape[0] // ss) * ss, (a.shape[1] // ss) * ss
        a = a[:h2, :w2]
        al = a[..., 3:4] / 255.0
        pm = np.concatenate([a[..., :3] * al, a[..., 3:4]], axis=2)
        pm = pm.reshape(h2 // ss, ss, w2 // ss, ss, 4).mean(axis=(1, 3))
        alpha = pm[..., 3:4]
        rgb = np.where(alpha > 0, pm[..., :3] / np.maximum(alpha / 255.0, 1e-6), 0)
        out = np.concatenate([np.clip(rgb, 0, 255), alpha], axis=2).astype(np.uint8)
        return Image.fromarray(out, "RGBA")
    return _render1(doc, scale)


def _render1(doc: VecDoc, scale: float = 1.0, out_size=None) -> Image.Image:
    if out_size is not None:
        W, H = out_size
        scale = min(W / doc.width, H / doc.height)
    W = max(1, int(round(doc.width * scale)))
    H = max(1, int(round(doc.height * scale)))
    if W * H > 40_000_000:
        f = (40_000_000 / (W * H)) ** 0.5
        W, H = int(W * f), int(H * f)
        scale *= f
    base = np.zeros((H, W, 4), dtype=np.float64)
    if doc.background is not None:
        r, g, b, a = doc.background
        base[..., 0] = r; base[..., 1] = g; base[..., 2] = b; base[..., 3] = a
    tol = max(0.2, 0.6 / scale)
    for p in doc.paths:
        if p.fill is None or not p.segments:
            continue
        polys = [[(x * scale, y * scale) for (x, y) in poly]
                 for poly in p.flattened(tol=tol)]
        mask = _fill_mask(polys, W, H)
        if not mask.any():
            continue
        r, g, b, a = p.fill
        alpha = (a / 255.0) * mask
        inv = 1.0 - alpha
        for ch, val in ((0, r), (1, g), (2, b)):
            base[..., ch] = base[..., ch] * inv + val * alpha
        base[..., 3] = base[..., 3] * inv + 255.0 * alpha
    img = Image.fromarray(base.astype(np.uint8), "RGBA")
    stroke_paths = [p for p in doc.paths if p.stroke is not None and p.segments]
    if stroke_paths:
        dr = ImageDraw.Draw(img)
        for p in stroke_paths:
            col = p.stroke
            width = max(1, int(round(p.stroke_width * scale)))
            for poly in p.flattened(tol=tol):
                pts = [(x * scale, y * scale) for x, y in poly]
                if len(pts) >= 2:
                    dr.line(pts, fill=col, width=width, joint="curve")
    return img


def render_to(doc: VecDoc, file_path: str, max_px: int = 2048,
              background=None) -> str:
    scale = max_px / max(doc.width, doc.height, 1)
    img = render(doc, scale=scale)
    ext = file_path.rsplit(".", 1)[-1].lower()
    if ext in ("jpg", "jpeg"):
        bg = background if background is not None else (255, 255, 255)
        flat = Image.new("RGB", img.size, bg)
        flat.paste(img, mask=img.split()[3])
        flat.save(file_path, quality=95)
    elif ext == "webp":
        img.save(file_path, quality=95, method=4)
    else:
        img.save(file_path)
    return file_path
