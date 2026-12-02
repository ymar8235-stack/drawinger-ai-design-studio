"""Registry shim for Worker B's tool 14 (implementation in engines.cat2). Shown as PARTIAL."""
from __future__ import annotations

from typing import Dict, List

from .cat2 import tool_14_object_remover as _impl

_CELLS = [("tl", "Top left", "فوق شمال"), ("tc", "Top centre", "فوق نص"), ("tr", "Top right", "فوق يمين"),
          ("ml", "Middle left", "نص شمال"), ("mc", "Centre", "المنتصف"), ("mr", "Middle right", "نص يمين"),
          ("bl", "Bottom left", "تحت شمال"), ("bc", "Bottom centre", "تحت نص"), ("br", "Bottom right", "تحت يمين")]

TOOL = {
    "number": 10, "key": "object_remover",
    "name_en": "Object Remover (partial)", "name_ar": "إزالة العناصر (جزئي)",
    "desc_en": "Removes a small object or distraction and fills the gap from the surrounding pixels. "
               "Partial: it works best on small areas (under about 10% of the photo) on plain or softly "
               "textured backgrounds. Busy backgrounds or large areas can look smudged. Send the photo. "
               "Optional: send a second image with the area to remove painted white on black, and it is used instead of the position you pick.",
    "desc_ar": "بيشيل عنصر صغير أو حاجة مشتتة ويملا المكان من اللي حواليه. جزئي: أحسن نتيجة مع المساحات الصغيرة "
               "(أقل من حوالي 10% من الصورة) والخلفيات الهادية. الخلفيات المزدحمة أو المساحات الكبيرة ممكن تطلع مطموسة. "
               "ابعت الصورة. اختياري: ابعت صورة تانية فيها المنطقة المراد إزالتها بالأبيض على أسود وهتتستخدم بدل المكان اللي اخترته.",
    "category": 2, "accepts": ["image"], "multi_file": True, "max_files": 2, "options": [],
    "note_en": "Partial tool. Check the preview: it shows original, mask and result side by side.",
    "note_ar": "أداة جزئية. راجع المعاينة: بتعرض الأصلية والقناع والنتيجة جنب بعض.",
    "wizard": [
        {"key": "where", "kind": "choice",
         "choices": [("auto", "Auto: small distractors near the edges", "تلقائي: عناصر صغيرة مشتتة")] + _CELLS,
         "prompt_en": "Where is the object? Pick the part of the photo (3x3 grid), or Auto.",
         "prompt_ar": "العنصر فين؟ اختار الجزء من الصورة (شبكة 3×3) أو تلقائي."},
    ],
}


def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    o = dict(options or {})
    where = o.pop("where", "auto")
    if len(input_paths) < 2:
        if where == "auto":
            o["auto"] = True
        else:
            r, c = {"t": 0, "m": 1, "b": 2}[where[0]], {"l": 0, "c": 1, "r": 2}[where[1]]
            o["mask_boxes"] = [[c / 3 + 0.04, r / 3 + 0.04, (c + 1) / 3 - 0.04, (r + 1) / 3 - 0.04]]
    return _impl.run(input_paths, o, workdir)
