"""Shared SVG loading helpers (extracted from the retired tool_03)."""
from __future__ import annotations

from typing import List, Tuple

import numpy as np

from .vecdoc import VPath


def _color(c):
    if c is None or getattr(c, "value", None) is None:
        return None
    try:
        return (int(c.red), int(c.green), int(c.blue), int(c.alpha if c.alpha is not None else 255))
    except Exception:  # noqa: BLE001
        return None


def load_svg(path: str):
    """Returns (W, H, items, warnings). item = dict(subs, fill, stroke, sw, label)."""
    from svgelements import (SVG, Arc, Close, CubicBezier, Line, Move, Path,
                             QuadraticBezier, Shape)
    svg = SVG.parse(path, reify=True)
    W, H = float(svg.width or 0), float(svg.height or 0)
    if W <= 0 or H <= 0:
        vb = svg.viewbox
        W, H = (float(vb.width), float(vb.height)) if vb else (1000.0, 1000.0)
    items, warns = [], []
    for e in svg.elements():
        if getattr(e, "type", "") == "image":
            warns.append("The SVG contains an embedded raster image. It was left out; only vector shapes are used.")
            continue
        if not isinstance(e, Shape):
            continue
        p = Path(e)
        p.approximate_arcs_with_cubics()
        subs = []
        cur: List[Tuple[float, float]] = []
        hints: List[int] = []
        raw: list = []
        closed = False

        def flush():
            nonlocal cur, hints, closed, raw
            if len(cur) >= 2:
                subs.append({"pts": np.array(cur, dtype=float), "closed": closed,
                             "hints": hints, "raw": raw})
            cur, hints, closed, raw = [], [], False, []

        for seg in p:
            if isinstance(seg, Move):
                flush()
                cur = [(seg.end.x, seg.end.y)]
                raw = [("M", seg.end.x, seg.end.y)]
            elif isinstance(seg, Close):
                closed = True
                flush()
            elif isinstance(seg, Line):
                if not cur:
                    cur = [(seg.start.x, seg.start.y)]
                hints.append(len(cur) - 1)
                cur.append((seg.end.x, seg.end.y))
                raw.append(("L", seg.end.x, seg.end.y))
            elif isinstance(seg, (CubicBezier, QuadraticBezier, Arc)):
                if not cur:
                    cur = [(seg.start.x, seg.start.y)]
                hints.append(len(cur) - 1)
                if isinstance(seg, CubicBezier):
                    raw.append(("C", seg.control1.x, seg.control1.y, seg.control2.x, seg.control2.y,
                                seg.end.x, seg.end.y))
                elif isinstance(seg, QuadraticBezier):
                    raw.append(("Q", seg.control.x, seg.control.y, seg.end.x, seg.end.y))
                else:  # arcs are approximated by cubics above; fall back to a line
                    raw.append(("L", seg.end.x, seg.end.y))
                n = max(10, int(seg.length(error=1e-2) / 2))
                for t in np.linspace(0, 1, n + 1)[1:]:
                    q = seg.point(float(t))
                    cur.append((q.x, q.y))
        flush()
        if not subs:
            continue
        fill, stroke = _color(e.fill), _color(e.stroke)
        sw = float(e.stroke_width) if stroke else 0.0
        items.append({"subs": subs, "fill": fill, "stroke": stroke, "sw": sw,
                      "label": str(getattr(e, "id", "") or "shape")})
    return W, H, items, warns


def _orig_vpath(sub, fill, stroke, sw, label) -> VPath:
    pts = sub["pts"]
    p = VPath(fill=fill, stroke=stroke, stroke_width=sw, label=label)
    if sub.get("raw"):
        p.segments = [tuple(float(v) if not isinstance(v, str) else v for v in sg) for sg in sub["raw"]]
        if sub["closed"]:
            p.close()
        return p
    p.move_to(*pts[0])
    for q in pts[1:]:
        p.line_to(*q)
    if sub["closed"]:
        p.close()
    return p
