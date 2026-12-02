"""Export engine: one VecDoc -> SVG + vector PDF + PNG/JPG/WebP, with QA."""
from __future__ import annotations

import os
from typing import List, Optional

from . import pdfwriter, raster, svgwriter
from .qa import validate_svg_file
from .vecdoc import VecDoc


def export_all(doc: VecDoc, workdir: str, base: str,
               formats=("svg", "pdf", "png"), png_px: int = 2048,
               title: str = "", jpg_background=(255, 255, 255)) -> List[dict]:
    """Export a VecDoc to the requested formats. Returns file records."""
    out: List[dict] = []
    os.makedirs(workdir, exist_ok=True)
    if os.environ.get("DRAWINGER_LOW_MEM") == "1":
        png_px = min(png_px, int(os.environ.get("DRAWINGER_LOW_MEM_MAX_PX", "1200")))
    label_map = {
        "svg": f"{base}.svg", "pdf": f"{base}.pdf", "png": f"{base}_PREVIEW.png",
        "jpg": f"{base}.jpg", "jpeg": f"{base}.jpeg", "webp": f"{base}.webp",
    }
    for fmt in formats:
        name = label_map.get(fmt, f"{base}.{fmt}")
        path = os.path.join(workdir, name)
        if fmt == "svg":
            svgwriter.write_svg(doc, path, title=title)
        elif fmt == "pdf":
            pdfwriter.write_pdf(doc, path, title=title)
        elif fmt in ("png", "jpg", "jpeg", "webp"):
            raster.render_to(doc, path, max_px=png_px, background=jpg_background)
        else:
            continue
        out.append({"path": path, "label": name, "kind": fmt})
    return out


def qa_exports(files: List[dict]) -> dict:
    metrics = {}
    warnings: List[str] = []
    for f in files:
        if f["kind"] == "svg":
            qa = validate_svg_file(f["path"])
            metrics.update(qa.metrics)
            warnings.extend(qa.warnings)
        elif f["kind"] == "pdf":
            with open(f["path"], "rb") as fh:
                head = fh.read(5)
            if head != b"%PDF-":
                warnings.append(f"PDF file {f['label']} has a bad header")
            metrics["pdf_bytes"] = os.path.getsize(f["path"])
        elif f["kind"] in ("png", "jpg", "jpeg", "webp"):
            from PIL import Image
            with Image.open(f["path"]) as im:
                metrics[f"{f['kind']}_size"] = f"{im.size[0]}x{im.size[1]}"
    return {"warnings": warnings, "metrics": metrics}
