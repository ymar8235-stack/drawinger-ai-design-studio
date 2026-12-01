"""Generate the Category-1 test dataset: synthetic logos/images with known
properties (colours, transparency, shapes) so acceptance criteria are real."""
from __future__ import annotations

import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

OUT = os.path.join(os.path.dirname(__file__), "..", "assets", "testdata")
FONT_NASKH = "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf"
FONT_KUFI = "/usr/share/fonts/truetype/noto/NotoKufiArabic-Bold.ttf"
FONT_LATIN = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _save(img: Image.Image, name: str) -> str:
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, name)
    img.save(p)
    return p


def mono_logo() -> str:
    img = Image.new("RGBA", (600, 600), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([120, 120, 480, 480], fill=(17, 17, 17, 255))
    d.rectangle([270, 200, 330, 400], fill=(0, 0, 0, 0))  # punch bar
    return _save(img, "mono_logo.png")


def multicolour_logo() -> str:
    img = Image.new("RGBA", (800, 600), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle([60, 60, 360, 540], fill=(230, 57, 70, 255))
    d.ellipse([300, 60, 700, 460], fill=(29, 53, 87, 255))
    d.polygon([(500, 300), (740, 540), (420, 540)], fill=(241, 180, 76, 255))
    return _save(img, "multicolour_logo.png")


def ring_negative_space() -> str:
    img = Image.new("RGBA", (600, 600), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([100, 100, 500, 500], fill=(42, 111, 83, 255))
    d.ellipse([220, 220, 380, 380], fill=(0, 0, 0, 0))  # hole
    return _save(img, "ring_hole.png")


def arabic_wordmark() -> str:
    img = Image.new("RGBA", (900, 400), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT_NASKH, 150)
    d.text((60, 100), "الإبداع", font=f, fill=(20, 20, 20, 255))
    return _save(img, "arabic_wordmark.png")


def latin_wordmark() -> str:
    img = Image.new("RGBA", (900, 400), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT_LATIN, 150)
    d.text((60, 120), "VERTEX", font=f, fill=(13, 71, 161, 255))
    return _save(img, "latin_wordmark.png")


def lowres_logo() -> str:
    img = Image.new("RGBA", (64, 64), (255, 255, 255, 255))
    d = ImageDraw.Draw(img)
    d.rectangle([8, 8, 56, 56], fill=(200, 30, 30, 255))
    d.ellipse([20, 20, 44, 44], fill=(255, 255, 255, 255))
    img = img.resize((512, 512), Image.NEAREST)
    return _save(img, "lowres_logo.png")


def white_bg_logo() -> str:
    img = Image.new("RGBA", (700, 500), (255, 255, 255, 255))
    d = ImageDraw.Draw(img)
    d.ellipse([150, 50, 550, 450], fill=(255, 102, 0, 255))
    f = ImageFont.truetype(FONT_LATIN, 90)
    d.text((235, 190), "D", font=f, fill=(255, 255, 255, 255))
    return _save(img, "white_bg_logo.png")


def photo_like() -> str:
    rng = np.random.default_rng(3)
    y, x = np.mgrid[0:400, 0:600]
    base = np.stack([
        (x / 600 * 255).astype(np.uint8),
        (y / 400 * 255).astype(np.uint8),
        ((x + y) / 1000 * 255).astype(np.uint8)], axis=-1)
    noise = rng.integers(0, 60, base.shape, dtype=np.uint8)
    arr = np.clip(base.astype(int) + noise, 0, 255).astype(np.uint8)
    alpha = np.full(arr.shape[:2], 255, np.uint8)
    img = Image.fromarray(np.dstack([arr, alpha]), "RGBA")
    return _save(img, "photo_like.png")


def portrait_card() -> str:
    """Flat-shaded 'brand card' for mockup/variation tests."""
    img = Image.new("RGBA", (1000, 700), (245, 240, 232, 255))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 520, 1000, 700], fill=(29, 53, 87, 255))
    d.ellipse([80, 80, 380, 380], fill=(230, 57, 70, 255))
    f = ImageFont.truetype(FONT_LATIN, 110)
    d.text((430, 150), "NOVA", font=f, fill=(29, 53, 87, 255))
    f2 = ImageFont.truetype(FONT_LATIN, 42)
    d.text((430, 300), "design studio", font=f2, fill=(90, 90, 90, 255))
    return _save(img, "brand_card.png")


ALL = {
    "mono_logo": mono_logo, "multicolour_logo": multicolour_logo,
    "ring_hole": ring_negative_space, "arabic_wordmark": arabic_wordmark,
    "latin_wordmark": latin_wordmark, "lowres_logo": lowres_logo,
    "white_bg_logo": white_bg_logo, "photo_like": photo_like,
    "brand_card": portrait_card,
}


def build_all() -> dict:
    return {name: fn() for name, fn in ALL.items()}


if __name__ == "__main__":
    for name, path in build_all().items():
        print(name, "->", path)
