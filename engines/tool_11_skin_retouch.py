"""Registry shim for Worker B's tool 11 (implementation in engines.cat2)."""
from __future__ import annotations

from typing import Dict, List

from .cat2 import tool_11_skin_retouch as _impl

TOOL = {
    "number": 11, "key": "skin_retouch",
    "name_en": "AI Skin Retouch", "name_ar": "رتوش البشرة بالذكاء الاصطناعي",
    "desc_en": "Professional portrait retouch: blemish cleanup, tone balance, "
               "texture preserved (never plastic skin), facial light enhancement. "
               "Natural or Commercial mode.",
    "desc_ar": "رتوش بورتريه احترافي: تنظيف الحبوب والبقع، توازن لون البشرة، "
               "الحفاظ الكامل على الملمس الطبيعي (من غير تأثير بلاستيكي)، "
               "وتحسين إضاءة الوجه. وضع طبيعي أو تجاري.",
    "category": 2, "accepts": ["image"], "multi_file": False,
    "options": [
        {"key": "mode", "default": "natural", "label_en": "Mode", "label_ar": "الوضع",
         "choices": [("natural", "Natural", "طبيعي"), ("commercial", "Commercial", "تجاري")]},
        {"key": "intensity", "default": 65, "label_en": "Intensity", "label_ar": "الشدة",
         "choices": [(35, "Light", "خفيف"), (65, "Medium", "متوسط"), (90, "Strong", "قوي")]},
    ],
}


def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    return _impl.run(input_paths, options, workdir)
