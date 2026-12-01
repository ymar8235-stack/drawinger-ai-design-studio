"""SVG writer for VecDoc. Emits real <path> elements only — never embeds raster."""
from __future__ import annotations

from xml.sax.saxutils import escape

from .vecdoc import Color, VecDoc, VPath


def _col(c: Color) -> str:
    r, g, b, a = c
    if a >= 255:
        return f"rgb({r},{g},{b})"
    return f"rgba({r},{g},{b},{a/255:.3f})"


def _fmt(v: float) -> str:
    s = f"{v:.2f}".rstrip('0').rstrip('.')
    return s if s not in ('-0', '') else '0'


def path_d(p: VPath) -> str:
    parts = []
    for seg in p.segments:
        op = seg[0]
        if op == 'Z':
            parts.append('Z')
        elif op == 'M':
            parts.append(f"M {_fmt(seg[1])} {_fmt(seg[2])}")
        elif op == 'L':
            parts.append(f"L {_fmt(seg[1])} {_fmt(seg[2])}")
        elif op == 'C':
            parts.append("C " + " ".join(_fmt(v) for v in seg[1:]))
        elif op == 'Q':
            parts.append("Q " + " ".join(_fmt(v) for v in seg[1:]))
    return " ".join(parts)


def write_svg(doc: VecDoc, file_path: str, title: str = "", desc: str = "") -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{_fmt(doc.width)}" height="{_fmt(doc.height)}" '
        f'viewBox="0 0 {_fmt(doc.width)} {_fmt(doc.height)}" version="1.1">',
    ]
    if title:
        lines.append(f"  <title>{escape(title)}</title>")
    if desc:
        lines.append(f"  <desc>{escape(desc)}</desc>")
    if doc.background is not None:
        r, g, b, a = doc.background
        lines.append(
            f'  <rect x="0" y="0" width="{_fmt(doc.width)}" height="{_fmt(doc.height)}" '
            f'fill="rgb({r},{g},{b})" fill-opacity="{a/255:.3f}"/>')
    for p in doc.paths:
        if not p.segments:
            continue
        attrs = [f'd="{path_d(p)}"']
        if p.fill is not None:
            attrs.append(f'fill="{_col(p.fill)}"')
        else:
            attrs.append('fill="none"')
        if p.stroke is not None:
            attrs.append(f'stroke="{_col(p.stroke)}"')
            attrs.append(f'stroke-width="{_fmt(p.stroke_width)}"')
            attrs.append('stroke-linejoin="round" stroke-linecap="round"')
        if p.label:
            attrs.append(f'data-label="{escape(p.label)}"')
        lines.append("  <path " + " ".join(attrs) + "/>")
    lines.append("</svg>")
    data = "\n".join(lines) + "\n"
    with open(file_path, "w", encoding="utf-8") as fh:
        fh.write(data)
    return file_path
