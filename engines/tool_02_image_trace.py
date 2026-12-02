"""Tool 02 — Image Trace: raster logo/image -> true vector (SVG/PDF/PNG).

Pipeline: validation -> analysis (colour count, edges, transparency) ->
colour quantisation (exact colours when few, k-means otherwise) ->
per-colour region extraction with hierarchy (holes preserved) ->
corner-preserving Bezier curve fitting -> node reduction -> VecDoc ->
export (SVG real paths, true vector PDF, transparent PNG, palette JSON,
optional B&W, optional colour layers).

Non-negotiables honoured: the bitmap is never embedded in the SVG; a quality
warning is emitted for very detailed images instead of pretending perfection.
"""
from __future__ import annotations

import json
import os
from typing import Dict, List

import numpy as np

from .common import bezier, palette as palette_mod, qa as qa_mod, validation
from .common.export import export_all, qa_exports
from .common.raster import render_to
from .common.vecdoc import VecDoc, VPath, merge_with_holes

TOOL = {
    "number": 2, "key": "image_trace",
    "name_en": "AI Image Trace", "name_ar": "تحويل الصورة إلى فيكتور",
    "desc_en": "Convert a PNG/JPG/WebP logo into a true editable vector: "
               "SVG, vector PDF, transparent PNG and the colour palette.",
    "desc_ar": "حوّل شعارك (PNG/JPG/WebP) إلى فيكتور حقيقي قابل للتعديل: "
               "ملف SVG وPDF فيكتور وPNG بخلفية شفافة مع لوحة الألوان.",
    "category": 1, "accepts": ["image"], "multi_file": False,
}

MAX_TRACE_SIDE = int(os.environ.get("DRAWINGER_MAX_TRACE_SIDE", "1000"))


def _quantize(img: np.ndarray, max_colors: int):
    """Return (label_map int32 HxW, colors list[(r,g,b,a)]). Colour 255 is
    reserved for fully-transparent background."""
    import cv2

    h, w = img.shape[:2]
    alpha = img[..., 3]
    rgb = img[..., :3]
    opaque = alpha > 16

    labels = np.full((h, w), 255, np.int32)
    colors: List[tuple] = []

    pix = rgb[opaque].astype(np.uint8)
    if len(pix) == 0:
        return labels, [(255, 255, 255, 0)]

    probe = pix[:: max(1, len(pix) // 20_000)]
    uniq = np.unique(probe.reshape(-1, 3), axis=0)
    if len(uniq) <= max_colors:
        # exact colour mode: no quantisation error at all
        palette_rgb = uniq
    else:
        sample = pix.astype(np.float32)
        if len(sample) > 60_000:
            idx = np.random.default_rng(11).choice(len(sample), 60_000, replace=False)
            fit = sample[idx]
        else:
            fit = sample
        criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.6)
        _, lab, centers = cv2.kmeans(fit, max_colors, None, criteria, 2,
                                     cv2.KMEANS_PP_CENTERS)
        palette_rgb = np.clip(centers, 0, 255).astype(np.uint8)

    # assign every opaque pixel to nearest palette colour (vectorised chunks)
    coords = np.argwhere(opaque)
    vals = rgb[opaque].astype(np.int32)
    pal = palette_rgb.astype(np.int32)
    best = np.zeros(len(vals), np.int32)
    bestd = np.full(len(vals), 1 << 30, np.int64)
    for ci, c in enumerate(pal):
        d = ((vals - c) ** 2).sum(axis=1)
        upd = d < bestd
        best[upd] = ci
        bestd[upd] = d[upd]
    labels[coords[:, 0], coords[:, 1]] = best

    for c in palette_rgb:
        colors.append((int(c[0]), int(c[1]), int(c[2]), 255))
    return labels, colors


def _layer_paths(mask: np.ndarray, color, smooth: bool, epsilon_frac: float,
                 corner_angle: float, min_area_frac: float, img_area: int,
                 label: str) -> List[VPath]:
    import cv2

    m = (mask.astype(np.uint8)) * 255
    # gentle open/close to kill 1px noise, keep geometry
    kernel = np.ones((2, 2), np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, kernel)
    contours, hierarchy = cv2.findContours(m, cv2.RETR_CCOMP,
                                           cv2.CHAIN_APPROX_NONE)
    if not contours:
        return []
    min_area = max(2.0, min_area_frac * img_area)
    out: List[VPath] = []
    hiers = hierarchy[0] if hierarchy is not None else None
    used = set()
    for i, cnt in enumerate(contours):
        if i in used:
            continue
        area = cv2.contourArea(cnt)
        if area < min_area:
            continue
        # gather this outer contour and its direct holes
        outer_seg = bezier.contour_to_segments(
            cnt, epsilon_frac, corner_angle, smooth=smooth)
        if not outer_seg:
            continue
        hole_segs = []
        if hiers is not None:
            child = hiers[i][2]
            while child != -1:
                hole = contours[child]
                if cv2.contourArea(hole) >= min_area:
                    hs = bezier.contour_to_segments(
                        hole, epsilon_frac, corner_angle, smooth=smooth)
                    if hs:
                        hole_segs.append(hs)
                        used.add(child)
                child = hiers[child][0]
        if hole_segs:
            out.append(merge_with_holes([outer_seg], hole_segs, color, label))
        else:
            out.append(VPath(outer_seg, fill=color, label=label))
    return out


def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    warnings: List[str] = []
    metrics: Dict = {}
    src = input_paths[0]
    info = validation.sniff(src)
    img = validation.load_rgba(src, max_side=MAX_TRACE_SIDE)
    h, w = img.shape[:2]
    metrics["input_size"] = f"{info.width}x{info.height}"
    metrics["working_size"] = f"{w}x{h}"
    real_alpha = bool((img[..., 3] < 250).any())
    metrics["had_transparency"] = real_alpha

    max_colors = int(options.get("max_colors", 10))
    max_colors = max(2, min(24, max_colors))
    smooth = bool(options.get("smooth", True))
    corner_angle = float(options.get("corner_angle_deg", 115))
    epsilon_frac = float(options.get("simplify", 0.0022))
    remove_bg = bool(options.get("remove_background", True))

    img_orig = img.copy()
    labels, colors = _quantize(img, max_colors)
    real_colors = [c for c in colors if c[3] > 0]

    # analysis: detail level -> honest warning (sampled)
    probe_img = img[::4, ::4, :3].reshape(-1, 3)
    uniq_total = len(np.unique(probe_img, axis=0)) * 16
    detail_score = uniq_total / max(1, (w * h) / 100)
    metrics["unique_input_colours_estimate"] = int(uniq_total)
    if uniq_total > 3000:
        warnings.append(
            "This image is very detailed (photo-like). The vector result is a "
            "stylised reconstruction with a limited colour count, not a perfect "
            "copy. For photos, expect a posterised look.")
        # pre-smooth so quantised regions are contiguous shapes, not speckles
        import cv2
        rgb_s = cv2.medianBlur(img[..., :3], 5)
        img = np.dstack([rgb_s, img[..., 3]])
        labels, colors = _quantize(img, max_colors)
    elif uniq_total > 800:
        import cv2
        rgb_s = cv2.medianBlur(img[..., :3], 3)
        img = np.dstack([rgb_s, img[..., 3]])
        labels, colors = _quantize(img, max_colors)
        warnings.append(
            "This image has many colours and fine detail; small features may be "
            "simplified. Increase the colour limit for more fidelity.")

    # order layers: largest region first (background shapes under details)
    counts = [(int((labels == i).sum()), i) for i in range(len(colors))]
    counts.sort(reverse=True)
    detail_mode = uniq_total > 3000
    min_area_frac = 0.0000015
    if detail_mode:
        min_area_frac = 0.00004  # drop speckle regions in photo-like inputs
    bg_rgb = None
    if remove_bg:
        bg_rgb = palette_mod.border_colour(img[..., :3], img[..., 3])
    doc = VecDoc(width=w, height=h, label="image_trace")
    total_paths = 0
    contour_budget = int(options.get("max_paths", 2500))
    dropped = 0
    removed_bg = False
    for area, ci in counts:
        color = colors[ci]
        if color[3] == 0:
            continue
        if bg_rgb is not None and not real_alpha and not removed_bg:
            if palette_mod._dist(color[:3], bg_rgb) < 14:
                removed_bg = True
                metrics["background_removed"] = palette_mod.rgb_to_hex(bg_rgb)
                continue
        mask = labels == ci
        paths = _layer_paths(mask, color, smooth, epsilon_frac, corner_angle,
                             min_area_frac=min_area_frac, img_area=w * h,
                             label=f"fill-{palette_mod.rgb_to_hex(color[:3])}")
        for p in paths:
            if total_paths >= contour_budget:
                dropped += 1
                continue
            doc.add(p)
            total_paths += 1
    if dropped:
        warnings.append(
            f"{dropped} tiny regions were dropped to keep the vector file usable "
            f"(path limit {contour_budget}). Raise max_paths in advanced options "
            "if you need every speck.")

    if total_paths == 0:
        return {"files": [], "preview": "",
                "report": {"status": "failed",
                           "warnings": ["No traceable content found in the image."],
                           "metrics": metrics}}

    files = export_all(doc, workdir, "AI_TRACE_FINAL",
                       formats=("svg", "pdf", "png"), png_px=1600,
                       title="AI Image Trace")

    # palette file (HEX + RGB + shares)
    pal_entries = []
    total_px = sum(c for c, _ in counts)
    for area, ci in counts:
        c = colors[ci]
        if c[3] == 0:
            continue
        pal_entries.append({
            "hex": palette_mod.rgb_to_hex(c[:3]), "rgb": list(c[:3]),
            "share": round(area / max(1, total_px), 4)})
    pal_path = os.path.join(workdir, "AI_TRACE_PALETTE.json")
    with open(pal_path, "w", encoding="utf-8") as fh:
        json.dump({"colours": pal_entries}, fh, ensure_ascii=False, indent=2)
    files.append({"path": pal_path, "label": "AI_TRACE_PALETTE.json", "kind": "json"})

    # optional B&W version
    if options.get("bw", True):
        bw = VecDoc(width=w, height=h, label="image_trace_bw")
        for p in doc.paths:
            bw.add(VPath(list(p.segments), fill=(0, 0, 0, 255), label=p.label))
        bw_files = export_all(bw, workdir, "AI_TRACE_BW", formats=("svg", "png"),
                              png_px=1600, title="AI Image Trace — Black")
        files.extend(bw_files)

    # optional per-colour layers SVG
    if options.get("layers", False):
        for p in doc.paths:
            single = VecDoc(width=w, height=h)
            single.add(p)
            nm = p.label.replace("fill-", "") or "layer"
            from .common.svgwriter import write_svg
            lp = os.path.join(workdir, f"AI_TRACE_LAYER_{nm}.svg")
            write_svg(single, lp, title=f"Layer {nm}")
            files.append({"path": lp, "label": f"AI_TRACE_LAYER_{nm}.svg", "kind": "svg"})

    # QA: validate exports and compare render with quantised source
    qa_res = qa_exports(files)
    warnings.extend(qa_res["warnings"])
    metrics.update(qa_res["metrics"])
    metrics["colours_used"] = len(real_colors)
    metrics["paths"] = total_paths

    qimg = np.zeros((h, w, 4), np.uint8)
    qimg[..., 3] = 0
    for ci, c in enumerate(colors):
        if c[3] == 0:
            continue
        m = labels == ci
        qimg[m] = c
    if removed_bg:
        # transparent where the removed background colour was
        for ci, c in enumerate(colors):
            if c[3] > 0 and palette_mod._dist(c[:3], bg_rgb) < 14:
                qimg[labels == ci] = (0, 0, 0, 0)
    from .common.raster import render as _render
    rendered = np.array(_render(doc, scale=1.0, ss=1))
    # independent QA: compare against the ORIGINAL pixels (both flattened on white)
    def _flat(a):
        al = a[..., 3:4].astype(float) / 255.0
        return (a[..., :3] * al + 255 * (1 - al)).astype(np.uint8)
    cmp_m = qa_mod.compare_rasters(_flat(img_orig), _flat(rendered))
    metrics["vector_vs_quantised"] = cmp_m
    if cmp_m["mean_abs_diff"] > 14:
        warnings.append(
            "The vector render differs noticeably from the source in places "
            "(very fine detail). Inspect the PNG preview before production use.")
    preview = next(f["path"] for f in files if f["kind"] == "png")
    return {
        "files": files,
        "preview": preview,
        "report": {"status": "ok", "warnings": warnings, "metrics": metrics},
    }
