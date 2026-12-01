"""Least-squares cubic Bezier fitting (Schneider) + geometry helpers.

Used by the refinement tool: take a dense polyline of an existing shape and
rebuild it with the fewest smooth nodes that stay within a tolerance of the
original. Sharp corners are kept; near-straight runs become real lines.
"""
from __future__ import annotations

import math
from typing import List, Optional, Tuple

import numpy as np


def _unit(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def _bez(c: np.ndarray, t):
    t = np.asarray(t)[:, None]
    mt = 1 - t
    return (mt ** 3) * c[0] + 3 * (mt ** 2) * t * c[1] + 3 * mt * (t ** 2) * c[2] + (t ** 3) * c[3]


def _bez_d1(c, t):
    t = np.asarray(t)[:, None]
    mt = 1 - t
    return 3 * (mt ** 2) * (c[1] - c[0]) + 6 * mt * t * (c[2] - c[1]) + 3 * (t ** 2) * (c[3] - c[2])


def _bez_d2(c, t):
    t = np.asarray(t)[:, None]
    return 6 * (1 - t) * (c[2] - 2 * c[1] + c[0]) + 6 * t * (c[3] - 2 * c[2] + c[1])


def _chord_params(pts):
    d = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
    return d / d[-1] if d[-1] > 0 else np.linspace(0, 1, len(pts))


def _generate(pts, u, t1, t2):
    p0, p3 = pts[0], pts[-1]
    a1 = 3 * (1 - u) ** 2 * u
    a2 = 3 * (1 - u) * u ** 2
    A1 = a1[:, None] * t1
    A2 = a2[:, None] * t2
    C = np.array([[np.sum(A1 * A1), np.sum(A1 * A2)], [np.sum(A1 * A2), np.sum(A2 * A2)]])
    base = _bez(np.array([p0, p0, p3, p3]), u)
    tmp = pts - base
    X = np.array([np.sum(A1 * tmp), np.sum(A2 * tmp)])
    det = C[0, 0] * C[1, 1] - C[0, 1] * C[1, 0]
    seg = np.linalg.norm(p3 - p0)
    if abs(det) > 1e-12:
        al = (X[0] * C[1, 1] - X[1] * C[0, 1]) / det
        ar = (C[0, 0] * X[1] - C[1, 0] * X[0]) / det
    else:
        al = ar = 0.0
    eps = 1e-6 * seg
    if al < eps or ar < eps:
        al = ar = seg / 3.0
    return np.array([p0, p0 + t1 * al, p3 + t2 * ar, p3])


def _reparam(c, pts, u):
    d = _bez(c, u) - pts
    d1, d2 = _bez_d1(c, u), _bez_d2(c, u)
    num = np.sum(d * d1, axis=1)
    den = np.sum(d1 * d1, axis=1) + np.sum(d * d2, axis=1)
    out = u.copy()
    ok = np.abs(den) > 1e-12
    out[ok] = u[ok] - num[ok] / den[ok]
    return np.clip(out, 0, 1)


def _max_err(c, pts, u):
    d = np.linalg.norm(_bez(c, u) - pts, axis=1)
    i = int(np.argmax(d))
    return float(d[i]), i


def fit_cubics(pts: np.ndarray, t1: np.ndarray, t2: np.ndarray, tol: float,
               depth: int = 0) -> List[np.ndarray]:
    """Fit an open run of points with as few cubics as needed. t1 points away
    from the start along the curve, t2 points away from the end back along it."""
    n = len(pts)
    if n == 2:
        d = np.linalg.norm(pts[1] - pts[0]) / 3
        return [np.array([pts[0], pts[0] + t1 * d, pts[1] + t2 * d, pts[1]])]
    u = _chord_params(pts)
    c = _generate(pts, u, t1, t2)
    err, split = _max_err(c, pts, u)
    if err < tol:
        return [c]
    if err < tol * 6:
        for _ in range(6):
            u = _reparam(c, pts, u)
            c = _generate(pts, u, t1, t2)
            err, split = _max_err(c, pts, u)
            if err < tol:
                return [c]
    if depth > 14:
        return [c]
    split = min(max(split, 1), n - 2)
    tc = _unit(pts[split - 1] - pts[split + 1])
    left = fit_cubics(pts[:split + 1], t1, tc, tol, depth + 1)
    right = fit_cubics(pts[split:], -tc, t2, tol, depth + 1)
    return left + right


def straight_dev(pts: np.ndarray) -> float:
    """Max distance of points from the chord between the first and last."""
    a, b = pts[0], pts[-1]
    ab = b - a
    L = np.linalg.norm(ab)
    if L < 1e-9:
        return float(np.max(np.linalg.norm(pts - a, axis=1)))
    n = np.array([-ab[1], ab[0]]) / L
    return float(np.max(np.abs((pts - a) @ n)))


def turning_angles(pts: np.ndarray, closed: bool, step: int = 1) -> np.ndarray:
    """Turning angle (degrees) at every point, neighbours `step` away."""
    n = len(pts)
    ang = np.zeros(n)
    for i in range(n):
        if not closed and (i - step < 0 or i + step >= n):
            continue
        a = pts[i] - pts[(i - step) % n]
        b = pts[(i + step) % n] - pts[i]
        na, nb = np.linalg.norm(a), np.linalg.norm(b)
        if na < 1e-9 or nb < 1e-9:
            continue
        ang[i] = math.degrees(math.acos(float(np.clip(np.dot(a, b) / (na * nb), -1, 1))))
    return ang


def hausdorff(a: np.ndarray, b: np.ndarray, chunk: int = 600) -> float:
    """Symmetric Hausdorff distance between two point sets (chunked brute force)."""
    def one_way(p, q):
        worst = 0.0
        for i in range(0, len(p), chunk):
            d = np.linalg.norm(p[i:i + chunk, None, :] - q[None, :, :], axis=2).min(axis=1)
            worst = max(worst, float(d.max()))
        return worst
    return max(one_way(a, b), one_way(b, a))


def fit_circle(pts: np.ndarray) -> Optional[Tuple[float, float, float, float]]:
    """Algebraic circle fit. Returns (cx, cy, r, max_rel_err)."""
    x, y = pts[:, 0], pts[:, 1]
    A = np.c_[2 * x, 2 * y, np.ones(len(x))]
    b = x ** 2 + y ** 2
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    cx, cy = sol[0], sol[1]
    r2 = sol[2] + cx ** 2 + cy ** 2
    if r2 <= 0:
        return None
    r = math.sqrt(r2)
    err = float(np.max(np.abs(np.hypot(x - cx, y - cy) - r))) / r
    return cx, cy, r, err
