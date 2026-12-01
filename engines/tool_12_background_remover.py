"""Registry shim for Worker B's tool 12 (implementation in engines.cat2)."""
from __future__ import annotations

from typing import Dict, List

from .cat2 import tool_12_background_remover as _impl

TOOL = {
    "number": 12, "key": "bg_remover",
    "name_en": "Background Remover", "name_ar": "إزالة الخلفية",
    "desc_en": "Cut out the subject with soft edges that keep hair detail. "
               "Transparent PNG, or on a white background.",
    "desc_ar": "قص العنصر الأساسي بحواف ناعمة تحافظ على تفاصيل الشعر. "
               "ملف PNG شفاف أو على خلفية بيضاء.",
    "category": 2, "accepts": ["image"], "multi_file": False,
    "options": [
        {"key": "background", "default": "transparent", "label_en": "Background",
         "label_ar": "الخلفية",
         "choices": [("transparent", "Transparent", "شفافة"), ("white", "White", "بيضاء")]},
    ],
}


def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    res = _impl.run(input_paths, options, workdir)
    if (options or {}).get("background") == "white":
        import os
        from PIL import Image
        final = next(f["path"] for f in res["files"] if f["kind"] == "final")
        im = Image.open(final).convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        out = os.path.join(os.path.dirname(final), "BG_REMOVED_WHITE.jpg")
        bg.convert("RGB").save(out, quality=95)
        res["files"].append({"path": out, "label": "on white background", "kind": "white"})
    return res
