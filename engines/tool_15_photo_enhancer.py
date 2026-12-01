"""Registry shim for Worker B's tool 15 (implementation in engines.cat2)."""
from __future__ import annotations

from typing import Dict, List

from .cat2 import tool_15_photo_enhancer as _impl

TOOL = {
    "number": 15, "key": "photo_enhancer",
    "name_en": "Photo Enhancer", "name_ar": "تحسين الصور",
    "desc_en": "Denoise, fix colour cast, add local contrast and clean sharpening. "
               "Classical processing: it never invents detail.",
    "desc_ar": "إزالة الضوضاء، تصحيح ألوان الصورة، تباين موضعي وحدة نظيفة. "
               "معالجة كلاسيكية: لا تخترع تفاصيل غير موجودة.",
    "category": 2, "accepts": ["image"], "multi_file": False,
    "options": [
        {"key": "strength", "default": "60", "label_en": "Strength", "label_ar": "القوة",
         "choices": [("35", "Light", "خفيفة"), ("60", "Medium", "متوسطة"), ("85", "Strong", "قوية")]},
    ],
}


def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    return _impl.run(input_paths, options, workdir)
