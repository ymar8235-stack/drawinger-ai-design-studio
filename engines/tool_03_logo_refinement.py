"""Tool 03 - Logo Refinement (real geometry clean-up, never a redesign).

Takes an existing vector logo (SVG; a raster is traced first and flagged) and
rebuilds each shape with fewer, cleaner nodes: least-squares Bezier refit,
straight lines made truly straight, near-horizontal/vertical edges snapped,
near-circles and rectangles replaced by exact primitives, nodes aligned across
shapes, tiny specks removed, stroke widths unified. Every shape is compared
with its original (Hausdorff distance); if it moved more than the tolerance,
the original geometry is kept for that shape. Colours are never touched.
"""
from __future__ import annotations

import math
import os
from typing import Dict, List, Optional, Tuple

import numpy as np

from .common import export, raster
from .common.curvefit import (fit_circle, fit_cubics, hausdorff, straight_dev,
                              turning_angles)
from .common.vecdoc import VecDoc, VPath, circle_path, ellipse_path, rect_path

TOOL = {
    "number": 3, "key": "logo_refinement",
    "name_en": "Logo Refinement", "name_ar": "تنظيف وتحسين الشعار",
    "desc_en": "Cleans an existing vector logo: smoother curves, straighter lines, fewer nodes, "
               "exact circles and rectangles, aligned edges. Keeps your design, colours and shapes.",
    "desc_ar": "ينظف شعارك الفكتور: منحنيات أنعم، خطوط مستقيمة، نقاط أقل، دوائر ومستطيلات دقيقة وحواف متوازية. "
               "بيحافظ على تصميمك وألوانك وأشكالك.",
    "category": 1, "accepts": ["svg", "image"], "multi_file": False,
    "options": [
        {"key": "strength", "default": "standard", "label_en": "Strength", "label_ar": "القوة",
         "choices": [("light", "Light", "خفيفة"), ("standard", "Standard", "عادية"),
                     ("strong", "Strong", "قوية")]},
    ],
}

_K = {"light": 0.5, "standard": 1.0, "strong": 2.0}


# ------------------------------------------------------------------ loading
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
            warns.append("The SVG contains an embedded raster image. It was left out; refinement only works on vector shapes.")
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


# ------------------------------------------------------------------ helpers
def _densify(pts: np.ndarray, closed: bool, step: float) -> np.ndarray:
    q = np.vstack([pts, pts[:1]]) if closed else pts
    out = [q[0]]
    for a, b in zip(q[:-1], q[1:]):
        d = np.linalg.norm(b - a)
        n = max(1, int(math.ceil(d / step)))
        for k in range(1, n + 1):
            out.append(a + (b - a) * (k / n))
    out = np.array(out)
    return out[:-1] if closed else out


def _dedupe(pts: np.ndarray, closed: bool) -> np.ndarray:
    keep = [0]
    for i in range(1, len(pts)):
        if np.linalg.norm(pts[i] - pts[keep[-1]]) > 1e-6:
            keep.append(i)
    pts = pts[keep]
    if closed and len(pts) > 1 and np.linalg.norm(pts[0] - pts[-1]) < 1e-6:
        pts = pts[:-1]
    return pts


def _segs_to_vpath(segs, closed, fill, stroke, sw, label) -> VPath:
    p = VPath(fill=fill, stroke=stroke, stroke_width=sw, label=label)
    first = segs[0][1][0]
    p.move_to(*first)
    for kind, a in segs:
        if kind == "L":
            p.line_to(*a[1])
        else:
            p.curve_to(a[1][0], a[1][1], a[2][0], a[2][1], a[3][0], a[3][1])
    if closed:
        p.close()
    return p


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


def _segs_dense(segs, step=1.0) -> np.ndarray:
    out = []
    for kind, a in segs:
        if kind == "L":
            d = np.linalg.norm(a[1] - a[0])
            n = max(2, int(d / step))
            t = np.linspace(0, 1, n)[:, None]
            out.append(a[0] + (a[1] - a[0]) * t)
        else:
            d = np.linalg.norm(a[1] - a[0]) + np.linalg.norm(a[2] - a[1]) + np.linalg.norm(a[3] - a[2])
            n = max(8, int(d / step))
            t = np.linspace(0, 1, n)
            mt = (1 - t)[:, None]; tt = t[:, None]
            out.append(mt ** 3 * a[0] + 3 * mt ** 2 * tt * a[1] + 3 * mt * tt ** 2 * a[2] + tt ** 3 * a[3])
    return np.vstack(out)


def _sub(pts: np.ndarray, n=700) -> np.ndarray:
    if len(pts) <= n:
        return pts
    return pts[np.linspace(0, len(pts) - 1, n).astype(int)]


def _tangent(pts: np.ndarray, i: int, forward: bool, k: int = 4) -> np.ndarray:
    n = len(pts)
    if forward:
        j = min(n - 1, i + k)
        v = pts[j] - pts[i]
    else:
        j = max(0, i - k)
        v = pts[j] - pts[i]
    nv = np.linalg.norm(v)
    return v / nv if nv > 1e-12 else np.array([1.0, 0.0])


def _smooth_loop(pts: np.ndarray, w: int) -> np.ndarray:
    if w < 2 or len(pts) < 2 * w + 2:
        return pts
    k = np.ones(2 * w + 1) / (2 * w + 1)
    ext = np.vstack([pts[-w:], pts, pts[:w]])
    return np.c_[np.convolve(ext[:, 0], k, "valid"), np.convolve(ext[:, 1], k, "valid")]


def _smooth_run(run: np.ndarray, w: int) -> np.ndarray:
    """Moving average inside an open run; the window shrinks toward the ends so
    the end points stay exactly where they are."""
    n = len(run)
    out = run.copy()
    for i in range(1, n - 1):
        ww = min(w, i, n - 1 - i)
        if ww >= 1:
            out[i] = run[i - ww:i + ww + 1].mean(axis=0)
    return out


def _tls_line(pts: np.ndarray):
    c = pts.mean(axis=0)
    u, sv, vt = np.linalg.svd(pts - c, full_matrices=False)
    return c, vt[0]


def _intersect(c1, d1, c2, d2):
    A = np.array([d1, -d2]).T
    if abs(np.linalg.det(A)) < 1e-6:
        return None
    t = np.linalg.solve(A, c2 - c1)
    return c1 + d1 * t[0]


# ------------------------------------------------------------------ refit one subpath
def refine_sub(sub, tol_fit: float, tol_line: float, snap_deg: float, corner_deg: float,
               step: float, stren: float = 1.0):
    """Returns (kind, payload, stats) where kind in {'circle','ellipse','rect','segs'}."""
    closed = sub["closed"]
    pts = _dedupe(sub["pts"], closed)
    if len(pts) < 3:
        return None
    dense = _densify(pts, closed, step)
    n = len(dense)
    extent = math.hypot(*(dense.max(axis=0) - dense.min(axis=0)))
    tol_fit = min(tol_fit, 0.012 * extent * stren + 0.1)
    tol_line = min(tol_line, 0.012 * extent * stren + 0.08)
    perim = float(np.sum(np.linalg.norm(np.diff(dense, axis=0), axis=1)))
    arm_len = min(0.03 * extent + 2 * step, 0.06 * perim)
    arm = max(3, int(arm_len / step))
    sw_ = max(1, arm // 3) if n > 20 else 0
    ang = np.zeros(n)
    for i in range(n):
        if closed:
            pa, pb = dense[(i - arm) % n], dense[(i + arm) % n]
        elif i - arm >= 0 and i + arm < n:
            pa, pb = dense[i - arm], dense[i + arm]
        else:
            continue
        v1, v2 = dense[i] - pa, pb - dense[i]
        n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
        if n1 > 1e-9 and n2 > 1e-9:
            ang[i] = math.degrees(math.acos(float(np.clip(np.dot(v1, v2) / (n1 * n2), -1, 1))))
    corners = []
    cand = [i for i in range(n) if ang[i] >= corner_deg]
    used = set()
    for i in sorted(cand, key=lambda j: -ang[j]):
        if any(abs(((i - c) + n // 2) % n - n // 2) <= arm for c in used) if closed else any(abs(i - c) <= arm for c in used):
            continue
        used.add(i)
    for i in sorted(used):
        # tip = point in the window farthest from the chord of its arms
        idx = [(i + d) % n for d in range(-arm // 2, arm // 2 + 1)] if closed else \
            [j for j in range(i - arm // 2, i + arm // 2 + 1) if 0 <= j < n]
        pa = dense[(i - arm) % n] if closed else dense[max(0, i - arm)]
        pb = dense[(i + arm) % n] if closed else dense[min(n - 1, i + arm)]
        ch = pb - pa
        L = np.linalg.norm(ch)
        if L > 1e-9:
            nrm = np.array([-ch[1], ch[0]]) / L
            idx.sort(key=lambda j: -abs(np.dot(dense[j] - pa, nrm)))
        corners.append(idx[0])
    corners = sorted(set(corners))
    if not closed:
        for e in (0, n - 1):
            if e not in corners:
                corners.append(e)
        corners.sort()

    # primitives for smooth closed loops
    if closed:
        c = fit_circle(dense)
        if c and c[3] * c[2] < 1.3 * tol_fit:
            return "circle", (c[0], c[1], c[2]), {}
        try:
            import cv2
            (ecx, ecy), (ea, eb), eang = cv2.fitEllipse(dense.astype(np.float32))
            a, b = ea / 2, eb / 2
            th = math.radians(eang)
            ca, sa = math.cos(th), math.sin(th)
            x, y = dense[:, 0] - ecx, dense[:, 1] - ecy
            xr, yr = ca * x + sa * y, -sa * x + ca * y
            rr = np.sqrt((xr / a) ** 2 + (yr / b) ** 2)
            if a > 0 and b > 0 and np.max(np.abs(rr - 1)) * min(a, b) < 1.3 * tol_fit and abs(a - b) > 0.03 * max(a, b):
                return "ellipse", (ecx, ecy, a, b, eang), {}
        except Exception:  # noqa: BLE001
            pass

    segs: List[Tuple[str, np.ndarray]] = []
    lines_info = []
    stats = {"lines": 0, "snapped": 0}

    def add_run(run: np.ndarray, t1: Optional[np.ndarray], t2: Optional[np.ndarray]):
        if len(run) < 2:
            return
        if len(run) > 8:
            run = _smooth_run(run, max(2, sw_ + 1))
        if len(run) > 4:
            c0, d0 = _tls_line(run)
            nrm0 = np.array([-d0[1], d0[0]])
            dev_line = float(np.max(np.abs((run - c0) @ nrm0)))
        else:
            dev_line = straight_dev(run)
        if dev_line <= tol_line:
            if len(run) > 4:
                c, d = c0, d0
                a0 = c + d * np.dot(run[0] - c, d)
                a1 = c + d * np.dot(run[-1] - c, d)
                segs.append(("L", np.array([a0, a1])))
                lines_info.append((len(segs) - 1, c, d))
            else:
                segs.append(("L", np.array([run[0], run[-1]])))
            stats["lines"] += 1
            return
        tt1 = t1 if t1 is not None else _tangent(run, 0, True)
        tt2 = t2 if t2 is not None else _tangent(run, len(run) - 1, False)
        for c in fit_cubics(run, tt1, tt2, tol_fit):
            segs.append(("C", c))

    if closed and corners:
        m = len(corners)
        for k in range(m):
            i0, i1 = corners[k], corners[(k + 1) % m]
            run = dense[i0:i1 + 1] if i1 > i0 else np.vstack([dense[i0:], dense[:i1 + 1]])
            add_run(run, None, None)
    elif closed:
        dense = _smooth_loop(dense, max(2, sw_ + 1))
        h = n // 2
        t_a = _tangent_c(dense, 0)
        t_b = _tangent_c(dense, h)
        r1 = dense[0:h + 1]
        r2 = np.vstack([dense[h:], dense[:1]])
        for c in fit_cubics(r1, t_a, t_b, tol_fit):
            segs.append(("C", c))
        for c in fit_cubics(r2, -t_b, -t_a, tol_fit):
            segs.append(("C", c))
    else:
        for k in range(len(corners) - 1):
            run = dense[corners[k]:corners[k + 1] + 1]
            add_run(run, None, None)
    if not segs:
        return None

    # exact corners: where two straight edges meet, use the line intersection
    info = {i: (c, d) for i, c, d in lines_info}
    nseg = len(segs)
    for i in range(nseg):
        j = (i + 1) % nseg
        if (j == 0 and not closed) or i not in info or j not in info:
            continue
        pt = _intersect(info[i][0], info[i][1], info[j][0], info[j][1])
        if pt is not None and np.linalg.norm(pt - segs[i][1][-1]) < 6 * tol_fit:
            _move_node(segs, i, 1, pt, closed)

    # rectangle detection: 4 straight edges, right angles, axis aligned
    if closed and len(segs) == 4 and all(k == "L" for k, _ in segs):
        v = [a[1] - a[0] for _, a in segs]
        okang = all(abs(abs(math.degrees(math.atan2(v[i][1], v[i][0]) - math.atan2(v[(i + 1) % 4][1], v[(i + 1) % 4][0]))) % 180 - 90) < snap_deg * 2
                    for i in range(4))
        aligned = all(min(abs(math.degrees(math.atan2(x[1], x[0])) % 90), 90 - abs(math.degrees(math.atan2(x[1], x[0])) % 90)) < snap_deg * 2 for x in v)
        if okang and aligned:
            xs = [a[0][0] for _, a in segs]; ys = [a[0][1] for _, a in segs]
            return "rect", (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)), {}

    # snap near-horizontal/vertical lines
    for i, (kind, a) in enumerate(segs):
        if kind != "L":
            continue
        d = a[1] - a[0]
        if np.linalg.norm(d) < 1e-9:
            continue
        angd = math.degrees(math.atan2(d[1], d[0]))
        off_h = min(abs(angd % 180), 180 - abs(angd % 180))
        off_v = abs(abs(angd % 180) - 90)
        if 0 < off_h <= snap_deg:
            y = (a[0][1] + a[1][1]) / 2
            _move_node(segs, i, 0, np.array([a[0][0], y]), closed)
            _move_node(segs, i, 1, np.array([segs[i][1][1][0], y]), closed)
            stats["snapped"] += 1
        elif 0 < off_v <= snap_deg:
            x = (a[0][0] + a[1][0]) / 2
            _move_node(segs, i, 0, np.array([x, a[0][1]]), closed)
            _move_node(segs, i, 1, np.array([x, segs[i][1][1][1]]), closed)
            stats["snapped"] += 1
    return "segs", segs, stats


def _tangent_c(pts, i, k=3):
    n = len(pts)
    v = pts[(i + k) % n] - pts[(i - k) % n]
    nv = np.linalg.norm(v)
    return v / nv if nv > 1e-12 else np.array([1.0, 0.0])


def _move_node(segs, i, which, newp, closed):
    """Move start (which=0) or end (which=1) node of segment i, with the
    neighbouring segment's matching end and the handles that belong to it."""
    n = len(segs)
    if which == 0:
        a = segs[i][1]
        delta = newp - a[0]
        a[0] = newp
        if segs[i][0] == "C":
            a[1] = a[1] + delta
        j = i - 1
        if j >= 0 or closed:
            b = segs[j % n][1]
            b[-1] = newp.copy()
            if segs[j % n][0] == "C":
                b[2] = b[2] + delta
    else:
        a = segs[i][1]
        delta = newp - a[-1]
        a[-1] = newp
        if segs[i][0] == "C":
            a[2] = a[2] + delta
        j = i + 1
        if j < n or closed:
            b = segs[j % n][1]
            b[0] = newp.copy()
            if segs[j % n][0] == "C":
                b[1] = b[1] + delta


def _align_nodes(all_segs, tol: float) -> int:
    """Cluster corner/node x and y coordinates across shapes and snap close ones."""
    moved = 0
    for axis in (0, 1):
        refs = []  # (value, list_idx, seg_idx, which)
        for li, (segs, closed) in enumerate(all_segs):
            for si, (kind, a) in enumerate(segs):
                refs.append((a[0][axis], li, si, 0))
        refs.sort(key=lambda r: r[0])
        group = []
        for r in refs + [None]:
            if r is not None and (not group or r[0] - group[-1][0] <= tol):
                group.append(r); continue
            if len(group) > 1:
                mean = float(np.mean([g[0] for g in group]))
                for v, li, si, which in group:
                    if abs(v - mean) > 1e-9:
                        segs, closed = all_segs[li]
                        p = segs[si][1][0].copy(); p[axis] = mean
                        _move_node(segs, si, 0, p, closed)
                        moved += 1
            group = [r] if r is not None else []
    return moved


# ------------------------------------------------------------------ run
def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    if not input_paths:
        raise ValueError("no input file")
    options = options or {}
    k = _K.get(options.get("strength", "standard"), 1.0)
    os.makedirs(workdir, exist_ok=True)
    src = input_paths[0]
    warnings: List[str] = []
    if not src.lower().endswith(".svg"):
        from . import tool_02_image_trace as tr
        res = tr.run([src], {}, os.path.join(workdir, "pretrace"))
        svg_files = [f["path"] for f in res["files"] if f["kind"] == "svg" and "FINAL" in f["label"]]
        if not svg_files:
            raise ValueError("could not trace the image to vector first")
        src = svg_files[0]
        warnings.append("The input was a raster image, so it was traced to vector first and then refined. "
                        "Refinement works best on an original SVG.")
    W, H, items, w0 = load_svg(src)
    warnings += w0
    if not items:
        raise ValueError("the SVG has no vector shapes to refine")
    diag = math.hypot(W, H)
    step = max(0.4, diag / 700)
    if os.environ.get("DRAWINGER_LOW_MEM") == "1":
        # 512MB hosts: coarser densification keeps peak RSS inside the cgroup
        step = max(1.8, diag / 350)
    tol_fit = 0.0036 * diag * k + 0.15
    tol_line = 0.0036 * diag * k + 0.1
    snap_deg = 1.2 * k
    corner_deg = 38.0
    max_dev = 0.007 * diag * k + 0.4
    speck = 0.00003 * W * H * k

    before = VecDoc(W, H, label="before")
    after = VecDoc(W, H, label="after")
    all_segs: List[Tuple[list, bool]] = []
    seg_slots: List[Tuple[int, int]] = []  # (after path index, sub index) for aligned segs
    nodes_before = nodes_after = 0
    prim = snapped = kept_orig = removed = kept_clean = 0
    worst = 0.0
    built = []  # per item: list of ('orig'|'prim'|'segs', ...)
    for it in items:
        parts = []
        bp = VPath(fill=it["fill"], stroke=it["stroke"], stroke_width=it["sw"], label=it["label"])
        for sub in it["subs"]:
            bp.segments.extend(_orig_vpath(sub, it["fill"], it["stroke"], it["sw"], it["label"]).segments)
        before.add(bp)
        for sub in it["subs"]:
            area = 0.5 * abs(np.sum(sub["pts"][:, 0] * np.roll(sub["pts"][:, 1], -1)
                                    - np.roll(sub["pts"][:, 0], -1) * sub["pts"][:, 1])) if sub["closed"] else 1e9
            if sub["closed"] and area < speck and it["fill"] is not None:
                removed += 1
                continue
            res = refine_sub(sub, tol_fit, tol_line, snap_deg, corner_deg, step, k)
            if res is None:
                parts.append(("orig", sub)); kept_orig += 1
                continue
            kind, payload, st = res
            orig_dense = _sub(_densify(_dedupe(sub["pts"], sub["closed"]), sub["closed"], step))
            if kind == "circle":
                cx, cy, r = payload
                cand = _sub(_densify(np.array([[cx + r * math.cos(t), cy + r * math.sin(t)]
                                               for t in np.linspace(0, 2 * math.pi, 360, endpoint=False)]), True, step))
            elif kind == "ellipse":
                ecx, ecy, a, b, eang = payload
                th = math.radians(eang); ca, sa = math.cos(th), math.sin(th)
                tt = np.linspace(0, 2 * math.pi, 360, endpoint=False)
                cand = np.c_[ecx + a * np.cos(tt) * ca - b * np.sin(tt) * sa,
                             ecy + a * np.cos(tt) * sa + b * np.sin(tt) * ca]
            elif kind == "rect":
                x, y, w, h = payload
                cand = _sub(_densify(np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]]), True, step))
            else:
                cand = _sub(_segs_dense(payload, step))
            if kind == "segs":
                orig_n = len(sub["hints"]) + (0 if sub["closed"] else 1)
                if len(payload) >= orig_n:
                    parts.append(("orig", sub)); kept_clean += 1
                    continue
            dev = hausdorff(orig_dense, _sub(cand))
            ext_loc = math.hypot(*(orig_dense.max(axis=0) - orig_dense.min(axis=0)))
            if dev > min(max_dev, 0.02 * ext_loc * k + 0.3):
                parts.append(("orig", sub)); kept_orig += 1
                continue
            worst = max(worst, dev)
            parts.append((kind, payload, sub, st))
        built.append(parts)

    # alignment across all line/curve shapes
    for pi, parts in enumerate(built):
        for qi, part in enumerate(parts):
            if part[0] == "segs":
                all_segs.append((part[1], part[2]["closed"]))
    aligned = _align_nodes(all_segs, 0.0035 * diag * k) if len(all_segs) else 0

    # strokes: unify near-equal widths
    widths = [it["sw"] for it in items if it["sw"] > 0]
    unified = 0
    if len(widths) > 1:
        med = float(np.median(widths))
        if max(widths) - min(widths) <= 0.25 * med:
            unified = sum(1 for w in widths if abs(w - med) > 1e-6)
        else:
            med = None
    else:
        med = None

    for it, parts in zip(items, built):
        sw = med if (med and it["sw"] > 0) else it["sw"]
        vps: List[VPath] = []
        for part in parts:
            if part[0] == "orig":
                sub = part[1]
                vps.append(_orig_vpath(sub, it["fill"], it["stroke"], sw, it["label"]))
                continue
            kind, payload, sub, st = part
            snapped += st.get("snapped", 0)
            prim += kind in ("circle", "ellipse", "rect")
            if kind == "circle":
                vps.append(circle_path(*payload, it["fill"] or (0, 0, 0, 0), label=it["label"]))
            elif kind == "ellipse":
                ecx, ecy, a, b, eang = payload
                vps.append(ellipse_path(0, 0, a, b, it["fill"] or (0, 0, 0, 0), label=it["label"])
                           .transformed(1, 1, ecx, ecy, eang, 0, 0))
            elif kind == "rect":
                vps.append(rect_path(*payload, it["fill"] or (0, 0, 0, 0), label=it["label"]))
            else:
                vps.append(_segs_to_vpath(payload, sub["closed"], it["fill"], it["stroke"], sw, it["label"]))
        if not vps:
            continue
        # one path per shape, holes preserved (all subpaths merged, original winding rule is nonzero)
        merged = VPath(fill=it["fill"], stroke=it["stroke"], stroke_width=sw, label=it["label"])
        for v, part in zip(vps, [q for q in parts]):
            # keep each subpath's original direction so holes stay holes (nonzero fill)
            sub = part[1] if part[0] == "orig" else part[2]
            o = sub["pts"]
            osign = np.sum(o[:, 0] * np.roll(o[:, 1], -1) - np.roll(o[:, 0], -1) * o[:, 1])
            if sub["closed"] and (v.signed_area() > 0) != (osign > 0):
                v = v.reversed()
            merged.segments.extend(v.segments)
        after.add(merged)

    nodes_after_real = after.node_count()
    # the original vector node count is the number of path segment endpoints, not dense samples
    orig_nodes = sum(len(s["hints"]) + (0 if s["closed"] else 1) for it in items for s in it["subs"])

    files = export.export_all(after, workdir, "LOGO_REFINED", formats=("svg", "pdf", "png"),
                              png_px=2000, title="Refined logo", jpg_background=None)
    # before / after image
    from PIL import Image, ImageDraw
    pa, pb = os.path.join(workdir, "_before.png"), os.path.join(workdir, "_after.png")
    raster.render_to(before, pa, max_px=900, background=None)
    raster.render_to(after, pb, max_px=900, background=None)
    ia, ib = Image.open(pa).convert("RGBA"), Image.open(pb).convert("RGBA")
    sheet = Image.new("RGB", (ia.size[0] + ib.size[0] + 60, max(ia.size[1], ib.size[1]) + 90), (245, 245, 245))
    for im, x in ((ia, 20), (ib, ia.size[0] + 40)):
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255)); bg.alpha_composite(im)
        sheet.paste(bg.convert("RGB"), (x, 70))
    dr = ImageDraw.Draw(sheet)
    dr.text((20, 20), f"BEFORE  nodes: {orig_nodes}", fill=(30, 30, 30))
    dr.text((ia.size[0] + 40, 20), f"AFTER  nodes: {nodes_after_real}  (max shape change {worst:.2f}px)", fill=(30, 30, 30))
    cmp_path = os.path.join(workdir, "LOGO_BEFORE_AFTER.jpg")
    sheet.save(cmp_path, quality=92)
    files.append({"path": cmp_path, "label": "LOGO_BEFORE_AFTER.jpg", "kind": "jpg"})
    qa = export.qa_exports([f for f in files if f["kind"] in ("svg", "pdf")])
    warnings += qa["warnings"]
    if kept_orig:
        warnings.append(f"{kept_orig} shape(s) were left as they were because refining would have changed them too much.")
    sym = _symmetry(before)
    metrics = dict(qa["metrics"])
    metrics.update({"nodes_before": orig_nodes, "nodes_after": nodes_after_real,
                    "primitives": prim, "lines_snapped": snapped, "nodes_aligned": aligned,
                    "specks_removed": removed, "already_clean_kept": kept_clean, "strokes_unified": unified,
                    "max_shape_change_px": round(worst, 3), "vertical_symmetry_error_pct": sym})
    return {"files": [f for f in files if f["label"] != "LOGO_BEFORE_AFTER.jpg"],
            "preview": cmp_path,
            "report": {"status": "ok" if not warnings else "ok_with_warnings",
                       "warnings": warnings, "metrics": metrics}}


def _symmetry(doc: VecDoc) -> float:
    pts = []
    for p in doc.paths:
        for poly in p.flattened(tol=1.0):
            pts.extend(poly[::4])
    if len(pts) < 10:
        return 0.0
    a = np.array(pts)
    x0, y0, x1, y1 = doc.bounds()
    cx = (x0 + x1) / 2
    m = a.copy(); m[:, 0] = 2 * cx - m[:, 0]
    d = hausdorff(_sub(a, 500), _sub(m, 500))
    return round(100 * d / max(x1 - x0, 1e-6), 2)
