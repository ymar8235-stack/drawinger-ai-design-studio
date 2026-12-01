"""Registry shim for Worker B's tool 18 (implementation in engines.cat2)."""
from __future__ import annotations

from typing import Dict, List

from .cat2 import tool_18_upscaler as _impl

TOOL = {'accepts': ['image'],
 'category': 2,
 'desc_ar': 'بيكبّر الصورة 2 أو 4 مرات بـ Real-ESRGAN مع مقارنة تفاصيل. أقصى حجم للدخل 1024 بكسل على الضلع '
            'الأطول.',
 'desc_en': 'Enlarges a photo 2x or 4x with Real-ESRGAN, with a 1:1 detail comparison. Input is limited to '
            '1024 px on the long side.',
 'key': 'upscaler',
 'multi_file': False,
 'name_ar': 'تكبير الصور',
 'name_en': 'Upscaler',
 'number': 18,
 'options': [{'choices': [('2', '2x', '2×'), ('4', '4x', '4×')],
              'default': '4',
              'key': 'scale',
              'label_ar': 'التكبير',
              'label_en': 'Scale'}]}


def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    return _impl.run(input_paths, options, workdir)
