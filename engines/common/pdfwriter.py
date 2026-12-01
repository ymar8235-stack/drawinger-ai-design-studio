"""PDF writer for VecDoc using reportlab — true vector bezier curves, no raster."""
from __future__ import annotations

from reportlab.pdfgen import canvas as _canvas

from .vecdoc import VecDoc


def _set_fill(c, color):
    r, g, b, a = color
    c.setFillColorRGB(r / 255, g / 255, b / 255)
    if a < 255:
        try:
            c.setFillAlpha(a / 255)
        except Exception:
            pass


def _set_stroke(c, color, width):
    r, g, b, a = color
    c.setStrokeColorRGB(r / 255, g / 255, b / 255)
    c.setLineWidth(width)
    c.setLineJoin(1)  # round
    c.setLineCap(1)
    if a < 255:
        try:
            c.setStrokeAlpha(a / 255)
        except Exception:
            pass


def write_pdf(doc: VecDoc, file_path: str, title: str = "") -> str:
    """One-page vector PDF sized to the document (points = doc units)."""
    c = _canvas.Canvas(file_path, pagesize=(doc.width, doc.height))
    if title:
        c.setTitle(title)
    _draw_page(c, doc)
    c.save()
    return file_path


def write_pdf_pages(pages, file_path: str, title: str = "") -> str:
    """Multi-page PDF. Each page is a VecDoc (vector) or ('image', png_path) for a raster page."""
    c = None
    for pg in pages:
        if isinstance(pg, tuple):
            from PIL import Image
            w, hh = Image.open(pg[1]).size
            size = (w, hh)
        else:
            size = (pg.width, pg.height)
        if c is None:
            c = _canvas.Canvas(file_path, pagesize=size)
            if title:
                c.setTitle(title)
        c.setPageSize(size)
        if isinstance(pg, tuple):
            c.drawImage(pg[1], 0, 0, width=size[0], height=size[1])
            c.showPage()
        else:
            _draw_page(c, pg)
    c.save()
    return file_path


def _draw_page(c, doc):
    h = doc.height
    if doc.background is not None:
        _set_fill(c, doc.background)
        c.rect(0, 0, doc.width, doc.height, stroke=0, fill=1)
    for p in doc.paths:
        if not p.segments:
            continue
        path = c.beginPath()
        cx = cy = 0.0  # current point in doc coords
        for seg in p.segments:
            op = seg[0]
            if op == 'M':
                cx, cy = seg[1], seg[2]
                path.moveTo(cx, h - cy)
            elif op == 'L':
                cx, cy = seg[1], seg[2]
                path.lineTo(cx, h - cy)
            elif op == 'C':
                path.curveTo(seg[1], h - seg[2], seg[3], h - seg[4], seg[5], h - seg[6])
                cx, cy = seg[5], seg[6]
            elif op == 'Q':
                # elevate quadratic to cubic around current point
                qx, qy, x1, y1 = seg[1], seg[2], seg[3], seg[4]
                c1x, c1y = cx + 2 / 3 * (qx - cx), cy + 2 / 3 * (qy - cy)
                c2x, c2y = x1 + 2 / 3 * (qx - x1), y1 + 2 / 3 * (qy - y1)
                path.curveTo(c1x, h - c1y, c2x, h - c2y, x1, h - y1)
                cx, cy = x1, y1
            elif op == 'Z':
                path.close()
        do_fill = 1 if p.fill is not None else 0
        do_stroke = 1 if p.stroke is not None else 0
        if p.fill is not None:
            _set_fill(c, p.fill)
        if p.stroke is not None:
            _set_stroke(c, p.stroke, p.stroke_width)
        c.drawPath(path, stroke=do_stroke, fill=do_fill)
    c.showPage()
