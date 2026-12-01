"""Contour -> smooth cubic Bezier conversion with sharp-corner preservation.

Pipeline: polygon (from cv2.findContours) -> corner detection by turning
angle -> Catmull-Rom style cubic fitting between corners (uniform,
tension-limited) -> optional collinear node reduction.
"""
from __future__ import annotations

import math
from typing import List, Sequence, Tuple

import numpy as np

from .vecdoc import Seg, VPath

Point = Tuple[float, float]


def detect_corners(pts: np.ndarray, angle_thresh_deg: float = 100.0,
                   closed: bool = True) -> List[int]:
    """Indices of sharp corners. A corner is where the turning angle is
    smaller than angle_thresh_deg (i.e. a sharp direction change)."""
    n = len(pts)
    if n < 3:
        return []
    corners = []
    thresh = math.radians(angle_thresh_deg)
    rng = range(n) if closed else range(1, n - 1)
    for i in rng:
        p0 = pts[(i - 1) % n].astype(float)
        p1 = pts[i].astype(float)
        p2 = pts[(i + 1) % n].astype(float)
        v1 = p1 - p0
        v2 = p2 - p1
        n1 = np.hypot(*v1); n2 = np.hypot(*v2)
        if n1 < 1e-6 or n2 < 1e-6:
            continue
        cos_a = float(np.dot(v1, v2) / (n1 * n2))
        cos_a = max(-1.0, min(1.0, cos_a))
        ang = math.acos(cos_a)  # 0 = straight, pi = hairpin
        if math.pi - ang > math.pi - thresh:
            # interior angle (pi - turning) small -> sharp corner
            if ang < math.pi - thresh + (math.pi - thresh) * 0:  # placeholder
                pass
            corners.append(i)
    return corners


def smooth_closed(pts: Sequence[Point], corner_indices: List[int],
                  tension: float = 1.0) -> List[Seg]:
    """Build a closed cubic-Bezier subpath through pts. Points listed in
    corner_indices become on-curve corners (C1 discontinuity); other points
    get smooth Catmull-Rom-derived control points."""
    n = len(pts)
    if n == 0:
        return []
    if n == 1:
        return [('M', pts[0][0], pts[0][1]), ('Z',)]
    if n == 2:
        return [('M', pts[0][0], pts[0][1]), ('L', pts[1][0], pts[1][1]), ('Z',)]
    corner_set = set(corner_indices)
    segs: List[Seg] = [('M', float(pts[0][0]), float(pts[0][1]))]
    k = tension / 6.0  # Catmull-Rom scale
    for i in range(n):
        p0 = pts[(i - 1) % n]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n]
        if i in corner_set and ((i + 1) % n) in corner_set:
            segs.append(('L', float(p2[0]), float(p2[1])))
            continue
        # control points for segment p1 -> p2
        if i in corner_set:
            c1 = (p1[0], p1[1])
        else:
            c1 = (p1[0] + k * (p2[0] - p0[0]), p1[1] + k * (p2[1] - p0[1]))
        if ((i + 1) % n) in corner_set:
            c2 = (p2[0], p2[1])
        else:
            c2 = (p2[0] - k * (p3[0] - p1[0]), p2[1] - k * (p3[1] - p1[1]))
        segs.append(('C', float(c1[0]), float(c1[1]), float(c2[0]), float(c2[1]),
                     float(p2[0]), float(p2[1])))
    segs.append(('Z',))
    return segs


def contour_to_segments(contour: np.ndarray, epsilon_frac: float = 0.002,
                        corner_angle_deg: float = 115.0,
                        tension: float = 1.0,
                        smooth: bool = True) -> List[Seg]:
    """cv2 contour (N,1,2) -> closed Bezier subpath segments.

    epsilon_frac: Douglas-Peucker simplification as fraction of contour
    perimeter. corner_angle_deg: interior angle below which a point is a
    sharp corner (kept exact, connected with line/hard join).
    """
    import cv2

    pts = contour.reshape(-1, 2).astype(float)
    if len(pts) < 3:
        return []
    perim = cv2.arcLength(contour, True)
    eps = max(0.3, epsilon_frac * perim)
    approx = cv2.approxPolyDP(contour, eps, True).reshape(-1, 2).astype(float)
    if len(approx) < 3:
        approx = pts
    if not smooth:
        segs: List[Seg] = [('M', float(approx[0][0]), float(approx[0][1]))]
        for p in approx[1:]:
            segs.append(('L', float(p[0]), float(p[1])))
        segs.append(('Z',))
        return segs
    # dedupe consecutive near-identical points
    keep = [0]
    for i in range(1, len(approx)):
        if np.hypot(*(approx[i] - approx[keep[-1]])) > 0.5:
            keep.append(i)
    approx = approx[keep]
    if len(approx) < 3:
        return []
    corners = _corner_indices(approx, corner_angle_deg)
    return smooth_closed([tuple(p) for p in approx], corners, tension)


def _corner_indices(pts: np.ndarray, corner_angle_deg: float) -> List[int]:
    """Interior angle smaller than corner_angle_deg => sharp corner."""
    n = len(pts)
    out = []
    limit = math.radians(corner_angle_deg)
    for i in range(n):
        p0 = pts[(i - 1) % n]; p1 = pts[i]; p2 = pts[(i + 1) % n]
        v1 = p0 - p1; v2 = p2 - p1
        n1 = math.hypot(v1[0], v1[1]); n2 = math.hypot(v2[0], v2[1])
        if n1 < 1e-6 or n2 < 1e-6:
            continue
        cos_a = max(-1.0, min(1.0, float(np.dot(v1, v2) / (n1 * n2))))
        interior = math.acos(cos_a)
        if interior < limit:
            out.append(i)
    return out


def rdp(points: np.ndarray, epsilon: float) -> np.ndarray:
    """Ramer-Douglas-Peucker for open polylines (used by refinement tool)."""
    if len(points) < 3:
        return points
    start, end = points[0], points[-1]
    line = end - start
    denom = math.hypot(line[0], line[1])
    if denom < 1e-9:
        dists = np.linalg.norm(points - start, axis=1)
    else:
        dists = np.abs(np.cross(line, points - start) / denom)
    idx = int(np.argmax(dists))
    if dists[idx] > epsilon:
        left = rdp(points[: idx + 1], epsilon)
        right = rdp(points[idx:], epsilon)
        return np.vstack([left[:-1], right])
    return np.vstack([start, end])
