"""Input validation, EXIF-aware loading, and saving helpers."""
from __future__ import annotations

import os
import cv2
import numpy as np
from PIL import Image, ImageOps

MAX_PIXELS = 40_000_000          # hard cap (~40 MP) to protect 2 GB RAM
import os as _os
WORK_MAX_SIDE = int(_os.environ.get("DRAWINGER_WORK_MAX_SIDE", "2048"))  # engines downscale beyond this for processing
SUPPORTED = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


class InputError(ValueError):
    """Raised for any user-facing validation failure (bad format, corrupt, ...)."""


def validate_path(path: str) -> str:
    if not isinstance(path, str) or not os.path.isfile(path):
        raise InputError(f"file not found: {path}")
    ext = os.path.splitext(path)[1].lower()
    if ext not in SUPPORTED:
        raise InputError(f"unsupported format '{ext}'; supported: {sorted(SUPPORTED)}")
    if os.path.getsize(path) == 0:
        raise InputError("file is empty")
    if os.path.getsize(path) > 200 * 1024 * 1024:
        raise InputError("file too large (>200 MB)")
    return path


def load_image(path: str, max_side: int = WORK_MAX_SIDE) -> tuple[np.ndarray, dict]:
    """Load BGR (alpha preserved as 4th channel). Returns (image, meta)."""
    validate_path(path)
    try:
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)          # honour orientation
            has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
            im = im.convert("RGBA" if has_alpha else "RGB")
            arr = np.asarray(im)
    except Exception as e:                            # corrupt / truncated
        raise InputError(f"cannot decode image: {e}")
    if arr.size == 0:
        raise InputError("image has no pixels")
    bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR) if arr.shape[2] == 3 else cv2.cvtColor(arr, cv2.COLOR_RGBA2BGRA)
    h, w = bgr.shape[:2]
    if h * w > MAX_PIXELS:
        raise InputError(f"image too large ({w}x{h}); max {MAX_PIXELS} pixels")
    meta = {"orig_size": (w, h), "has_alpha": bgr.shape[2] == 4, "path": path}
    if max(h, w) > max_side:
        s = max_side / max(h, w)
        bgr = cv2.resize(bgr, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA)
        meta["resized_to"] = (bgr.shape[1], bgr.shape[0])
    return bgr, meta


def to_bgr(img: np.ndarray) -> np.ndarray:
    return img[..., :3] if img.shape[2] == 4 else img


def save_png(path: str, img: np.ndarray) -> str:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    if not cv2.imwrite(path, img, [cv2.IMWRITE_PNG_COMPRESSION, 6]):
        raise IOError(f"failed writing {path}")
    return path


def save_jpg(path: str, img: np.ndarray, quality: int = 95) -> str:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    if not cv2.imwrite(path, to_bgr(img), [cv2.IMWRITE_JPEG_QUALITY, quality]):
        raise IOError(f"failed writing {path}")
    return path


def save_webp(path: str, img: np.ndarray, quality: int = 95) -> str:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    if not cv2.imwrite(path, img, [cv2.IMWRITE_WEBP_QUALITY, quality]):
        raise IOError(f"failed writing {path}")
    return path


def contact_sheet(images: list[np.ndarray], labels: list[str] | None = None,
                  cell_w: int = 640) -> np.ndarray:
    """Side-by-side preview sheet (before/after, grids)."""
    cells = []
    for i, im in enumerate(images):
        im = to_bgr(im)
        h, w = im.shape[:2]
        s = cell_w / w
        c = cv2.resize(im, (cell_w, round(h * s)))
        if labels:
            bar = np.full((40, cell_w, 3), 32, np.uint8)
            cv2.putText(bar, labels[i], (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                        (255, 255, 255), 2, cv2.LINE_AA)
            c = np.vstack([bar, c])
        cells.append(c)
    maxh = max(c.shape[0] for c in cells)
    cells = [np.pad(c, ((0, maxh - c.shape[0]), (0, 0), (0, 0)), constant_values=48) for c in cells]
    return np.hstack(cells)
