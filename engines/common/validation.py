"""Input validation + security for uploads and vector files."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Optional, Tuple

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_DIMENSION = 8000
ALLOWED_RASTER = {"png", "jpg", "jpeg", "webp"}

_MAGIC = [
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpg"),
    (b"RIFF", "webp"),  # verified further: bytes 8-12 == WEBP
]


class ValidationError(Exception):
    pass


@dataclass
class FileInfo:
    kind: str            # png|jpg|webp|svg
    width: Optional[int]
    height: Optional[int]
    size_bytes: int
    has_alpha: bool = False


def sniff(path: str) -> FileInfo:
    size = os.path.getsize(path)
    if size == 0:
        raise ValidationError("File is empty")
    if size > MAX_UPLOAD_BYTES:
        raise ValidationError(
            f"File too large ({size/1e6:.1f} MB). Maximum is {MAX_UPLOAD_BYTES/1e6:.0f} MB.")
    with open(path, "rb") as fh:
        head = fh.read(512)
    kind = None
    for magic, k in _MAGIC:
        if head.startswith(magic):
            kind = k
            break
    if kind == "webp" and head[8:12] != b"WEBP":
        kind = None
    if kind is None:
        stripped = head.lstrip()
        if stripped[:5] == b"<?xml" or stripped[:4] == b"<svg":
            kind = "svg"
    if kind is None:
        raise ValidationError(
            "Unsupported file type. Send a PNG, JPG, JPEG, WebP or SVG file.")
    if kind == "svg":
        _validate_svg(path, size)
        return FileInfo("svg", None, None, size)
    return _raster_info(path, kind, size)


def _raster_info(path: str, kind: str, size: int) -> FileInfo:
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 60_000_000  # decompression-bomb guard
    try:
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            w, h = im.size
            has_alpha = im.mode in ("RGBA", "LA", "PA") or (
                im.mode == "P" and "transparency" in im.info)
    except Exception as exc:
        raise ValidationError(f"Corrupted or unreadable image file: {exc}")
    if w > MAX_DIMENSION or h > MAX_DIMENSION:
        raise ValidationError(
            f"Image too large ({w}x{h}). Maximum side is {MAX_DIMENSION}px.")
    return FileInfo(kind, w, h, size, has_alpha)


_SVG_BAD = re.compile(
    r"<\s*script|<\s*foreignObject|javascript:|data:text/html|"
    r"https?://|file://|<\s*iframe|<\s*embed|<\s*object", re.IGNORECASE)


def _validate_svg(path: str, size: int):
    from defusedxml import ElementTree as DET

    if size > 10 * 1024 * 1024:
        raise ValidationError("SVG file too large (max 10 MB).")
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    # standard namespace / DOCTYPE URIs are not external references
    scan = re.sub(r'https?://www\.w3\.org/[A-Za-z0-9_./#-]*', '', text)
    bad = _SVG_BAD.search(scan)
    if bad:
        raise ValidationError(
            "SVG contains scripts or external references, which are not allowed.")
    try:
        root = DET.fromstring(text)
    except Exception as exc:
        raise ValidationError(f"Invalid SVG: {exc}")
    tag = root.tag.lower().split("}")[-1]
    if tag != "svg":
        raise ValidationError("File is XML but not an SVG document.")


def safe_join(workdir: str, name: str) -> str:
    """Resolve a file name inside workdir; refuse escapes."""
    base = os.path.realpath(workdir)
    target = os.path.realpath(os.path.join(base, name))
    if not (target == base or target.startswith(base + os.sep)):
        raise ValidationError("Invalid file path")
    return target


def load_rgba(path: str, max_side: int = 1600):
    """Load image as RGBA numpy array, EXIF-orientation applied, alpha kept,
    downscaled to max_side for CPU processing."""
    import numpy as np
    from PIL import Image, ImageOps

    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        im = im.convert("RGBA")
        w, h = im.size
        if max(w, h) > max_side:
            s = max_side / max(w, h)
            im = im.resize((max(1, int(w * s)), max(1, int(h * s))),
                           Image.LANCZOS)
        arr = np.array(im)
    return arr
