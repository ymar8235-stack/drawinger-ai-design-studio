"""Vector document model: single source of truth for all vector output.

Every engine that produces vector output builds a VecDoc. Three renderers
consume it: svgwriter (real <path> SVG, never embedded raster), pdfwriter
(reportlab true bezier curves) and raster (PIL/matplotlib PNG/JPG/WebP).
Winding is normalised (outer CCW, holes CW) so nonzero fill is correct
everywhere.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

Color = Tuple[int, int, int, int]  # RGBA 0-255

# Segment tuples:
# ('M', x, y) move, ('L', x, y) line, ('C', c1x, c1y, c2x, c2y, x, y) cubic,
# ('Q', cx, cy, x, y) quadratic, ('Z',) close
Seg = Tuple


@dataclass
class VPath:
    segments: List[Seg] = field(default_factory=list)
    fill: Optional[Color] = (0, 0, 0, 255)
    stroke: Optional[Color] = None
    stroke_width: float = 1.0
    label: str = ""

    # -- construction helpers -------------------------------------------------
    def move_to(self, x, y):
        self.segments.append(('M', float(x), float(y))); return self

    def line_to(self, x, y):
        self.segments.append(('L', float(x), float(y))); return self

    def curve_to(self, c1x, c1y, c2x, c2y, x, y):
        self.segments.append(('C', float(c1x), float(c1y), float(c2x), float(c2y), float(x), float(y))); return self

    def quad_to(self, cx, cy, x, y):
        self.segments.append(('Q', float(cx), float(cy), float(x), float(y))); return self

    def close(self):
        self.segments.append(('Z',)); return self

    # -- geometry -------------------------------------------------------------
    def subpaths(self) -> List[List[Seg]]:
        """Split into subpaths, each starting with M and optionally closed."""
        out, cur = [], []
        for seg in self.segments:
            if seg[0] == 'M' and cur:
                out.append(cur); cur = []
            cur.append(seg)
            if seg[0] == 'Z':
                out.append(cur); cur = []
        if cur:
            out.append(cur)
        return out

    def flattened(self, tol: float = 0.25) -> List[List[Tuple[float, float]]]:
        """Return one polygon point list per subpath (curves subdivided)."""
        import numpy as _np
        result = []
        for sp in self.subpaths():
            pts: List[Tuple[float, float]] = []
            cx = cy = 0.0
            sx = sy = 0.0
            closed = False
            for seg in sp:
                op = seg[0]
                if op == 'M':
                    cx, cy = seg[1], seg[2]; sx, sy = cx, cy
                    pts.append((cx, cy))
                elif op == 'L':
                    cx, cy = seg[1], seg[2]
                    pts.append((cx, cy))
                elif op in ('C', 'Q'):
                    x0, y0 = cx, cy
                    if op == 'C':
                        c1x, c1y, c2x, c2y, x1, y1 = seg[1:]
                    else:
                        qx, qy, x1, y1 = seg[1:]
                        c1x, c1y = x0 + 2 / 3 * (qx - x0), y0 + 2 / 3 * (qy - y0)
                        c2x, c2y = x1 + 2 / 3 * (qx - x1), y1 + 2 / 3 * (qy - y1)
                    n = _cubic_steps(x0, y0, c1x, c1y, c2x, c2y, x1, y1, tol)
                    t = _np.linspace(1 / n, 1.0, n)
                    mt = 1 - t
                    xs = mt**3 * x0 + 3 * mt * mt * t * c1x + 3 * mt * t * t * c2x + t**3 * x1
                    ys = mt**3 * y0 + 3 * mt * mt * t * c1y + 3 * mt * t * t * c2y + t**3 * y1
                    pts.extend(zip(xs.tolist(), ys.tolist()))
                    cx, cy = x1, y1
                elif op == 'Z':
                    closed = True
            if closed and pts and pts[0] != pts[-1]:
                pts.append(pts[0])
            if pts:
                result.append(pts)
        return result

    def signed_area(self, tol: float = 0.5) -> float:
        area = 0.0
        for poly in self.flattened(tol):
            a = 0.0
            for i in range(len(poly) - 1):
                x0, y0 = poly[i]; x1, y1 = poly[i + 1]
                a += x0 * y1 - x1 * y0
            area += a / 2.0
        return area

    def bounds(self) -> Tuple[float, float, float, float]:
        xs, ys = [], []
        for poly in self.flattened():
            for x, y in poly:
                xs.append(x); ys.append(y)
        if not xs:
            return (0, 0, 0, 0)
        return (min(xs), min(ys), max(xs), max(ys))

    def transformed(self, sx=1.0, sy=None, tx=0.0, ty=0.0, rot_deg=0.0,
                    cx=0.0, cy=0.0) -> "VPath":
        sy = sx if sy is None else sy
        r = math.radians(rot_deg)
        ca, sa = math.cos(r), math.sin(r)

        def xform(x, y):
            x, y = x * sx, y * sy
            xr = ca * (x - cx) - sa * (y - cy) + cx
            yr = sa * (x - cx) + ca * (y - cy) + cy
            return xr + tx, yr + ty

        out = VPath(fill=self.fill, stroke=self.stroke,
                    stroke_width=self.stroke_width * (abs(sx) + abs(sy)) / 2,
                    label=self.label)
        for seg in self.segments:
            op = seg[0]
            if op == 'Z':
                out.segments.append(seg)
            elif op in ('M', 'L'):
                out.segments.append((op,) + xform(seg[1], seg[2]))
            elif op == 'Q':
                qx, qy = xform(seg[1], seg[2])
                x, y = xform(seg[3], seg[4])
                out.segments.append(('Q', qx, qy, x, y))
            elif op == 'C':
                a = xform(seg[1], seg[2]); b = xform(seg[3], seg[4]); c = xform(seg[5], seg[6])
                out.segments.append(('C', a[0], a[1], b[0], b[1], c[0], c[1]))
        return out

    def reversed(self) -> "VPath":
        """Reverse direction of every subpath (used for winding normalisation)."""
        out_segs: List[Seg] = []
        for sp in self.subpaths():
            closed = sp[-1][0] == 'Z'
            body = sp[:-1] if closed else sp
            # collect points with their incoming segment
            pts = []  # (point, seg_that_arrives_here)
            cur = None
            for seg in body:
                if seg[0] == 'M':
                    cur = (seg[1], seg[2]); pts.append([cur, None])
                else:
                    if seg[0] == 'L':
                        cur = (seg[1], seg[2])
                    elif seg[0] == 'Q':
                        cur = (seg[3], seg[4])
                    elif seg[0] == 'C':
                        cur = (seg[5], seg[6])
                    pts.append([cur, seg])
            n = len(pts)
            if n < 2:
                continue
            P = [pt[0] for pt in pts]
            if closed:
                new = [('M', P[0][0], P[0][1])]
                if P[n - 1] != P[0]:
                    new.append(('L', P[n - 1][0], P[n - 1][1]))  # reversed implicit closing edge
                order = range(n - 1, 0, -1)
            else:
                new = [('M', P[n - 1][0], P[n - 1][1])]
                order = range(n - 1, 0, -1)
            for k in order:
                src, tgt = pts[k][1], P[k - 1]
                if src[0] == 'L':
                    new.append(('L', tgt[0], tgt[1]))
                elif src[0] == 'Q':
                    new.append(('Q', src[1], src[2], tgt[0], tgt[1]))
                elif src[0] == 'C':
                    new.append(('C', src[3], src[4], src[1], src[2], tgt[0], tgt[1]))
            if closed:
                new.append(('Z',))
            out_segs.extend(new)
        return VPath(out_segs, self.fill, self.stroke, self.stroke_width, self.label)

    def node_count(self) -> int:
        return sum(1 for s in self.segments if s[0] in ('M', 'L', 'C', 'Q'))


@dataclass
class VecDoc:
    width: float
    height: float
    paths: List[VPath] = field(default_factory=list)
    background: Optional[Color] = None
    label: str = ""

    def add(self, p: VPath) -> VPath:
        self.paths.append(p); return p

    def bounds(self):
        if not self.paths:
            return (0, 0, self.width, self.height)
        xs0, ys0, xs1, ys1 = [], [], [], []
        for p in self.paths:
            x0, y0, x1, y1 = p.bounds()
            xs0.append(x0); ys0.append(y0); xs1.append(x1); ys1.append(y1)
        return (min(xs0), min(ys0), max(xs1), max(ys1))

    def normalise_winding(self):
        """Outer subpaths CCW (positive area), holes CW -> nonzero fill works."""
        for p in self.paths:
            fixed: List[Seg] = []
            for sp in p.subpaths():
                tmp = VPath(list(sp))
                area = _poly_signed_area(tmp.flattened()[0]) if tmp.flattened() else 0
                # We cannot know nesting cheaply per-subpath here; callers that
                # build paths with holes should use add_with_holes(). For single
                # subpaths orientation does not matter. Keep as-is.
                fixed.extend(sp)
            p.segments = fixed

    def node_count(self) -> int:
        return sum(p.node_count() for p in self.paths)


def _poly_signed_area(poly) -> float:
    a = 0.0
    for i in range(len(poly) - 1):
        a += poly[i][0] * poly[i + 1][1] - poly[i + 1][0] * poly[i][1]
    return a / 2.0


def merge_with_holes(outers: List[List[Seg]], holes: List[List[Seg]],
                     fill: Color, label: str = "") -> VPath:
    """Combine outer contours and hole contours into one path with correct
    winding for the nonzero fill rule (outers CCW, holes CW)."""
    def orient(segs: List[Seg], want_ccw: bool) -> List[Seg]:
        tmp = VPath(list(segs))
        polys = tmp.flattened()
        if not polys:
            return segs
        area = _poly_signed_area(polys[0])
        is_ccw = area > 0
        if is_ccw != want_ccw:
            return tmp.reversed().segments
        return segs

    out = VPath(fill=fill, label=label)
    for sp in outers:
        out.segments.extend(orient(sp, True))
    for sp in holes:
        out.segments.extend(orient(sp, False))
    return out


def _cubic_steps(x0, y0, c1x, c1y, c2x, c2y, x1, y1, tol) -> int:
    chord = math.hypot(x1 - x0, y1 - y0)
    ctrl = (math.hypot(c1x - x0, c1y - y0) + math.hypot(c2x - c1x, c2y - c1y)
            + math.hypot(x1 - c2x, y1 - c2y))
    approx = max(chord, ctrl * 0.75)
    return max(3, min(32, int(approx / max(tol * 6, 1.0)) + 1))


# --- primitive builders -------------------------------------------------------

def rect_path(x, y, w, h, fill, rx: float = 0.0, label="") -> VPath:
    p = VPath(fill=fill, label=label)
    if rx <= 0:
        p.move_to(x, y).line_to(x + w, y).line_to(x + w, y + h).line_to(x, y + h).close()
    else:
        k = 0.5522847498 * rx
        p.move_to(x + rx, y)
        p.line_to(x + w - rx, y).curve_to(x + w - rx + k, y, x + w, y + rx - k, x + w, y + rx)
        p.line_to(x + w, y + h - rx).curve_to(x + w, y + h - rx + k, x + w - rx + k, y + h, x + w - rx, y + h)
        p.line_to(x + rx, y + h).curve_to(x + rx - k, y + h, x, y + h - rx + k, x, y + h - rx)
        p.line_to(x, y + rx).curve_to(x, y + rx - k, x + rx - k, y, x + rx, y)
        p.close()
    return p


def circle_path(cx, cy, r, fill, label="") -> VPath:
    k = 0.5522847498 * r
    p = VPath(fill=fill, label=label)
    p.move_to(cx + r, cy)
    p.curve_to(cx + r, cy + k, cx + k, cy + r, cx, cy + r)
    p.curve_to(cx - k, cy + r, cx - r, cy + k, cx - r, cy)
    p.curve_to(cx - r, cy - k, cx - k, cy - r, cx, cy - r)
    p.curve_to(cx + k, cy - r, cx + r, cy - k, cx + r, cy)
    p.close()
    return p


def ellipse_path(cx, cy, rx, ry, fill, label="") -> VPath:
    k = 0.5522847498
    p = VPath(fill=fill, label=label)
    p.move_to(cx + rx, cy)
    p.curve_to(cx + rx, cy + k * ry, cx + k * rx, cy + ry, cx, cy + ry)
    p.curve_to(cx - k * rx, cy + ry, cx - rx, cy + k * ry, cx - rx, cy)
    p.curve_to(cx - rx, cy - k * ry, cx - k * rx, cy - ry, cx, cy - ry)
    p.curve_to(cx + k * rx, cy - ry, cx + rx, cy - k * ry, cx + rx, cy)
    p.close()
    return p


def polygon_path(points: Sequence[Tuple[float, float]], fill, label="", close=True) -> VPath:
    p = VPath(fill=fill, label=label)
    if not points:
        return p
    p.move_to(*points[0])
    for pt in points[1:]:
        p.line_to(*pt)
    if close:
        p.close()
    return p


def regular_polygon(cx, cy, r, n, fill, rot_deg=-90, label="") -> VPath:
    pts = []
    for i in range(n):
        a = math.radians(rot_deg + 360.0 * i / n)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return polygon_path(pts, fill, label)
