"""Registry shim for Worker B's tool 13 (implementation in engines.cat2)."""
from __future__ import annotations

from typing import Dict, List

from .cat2 import tool_13_background_generator as _impl

TOOL = {'accepts': ['brief'],
 'category': 2,
 'desc_ar': 'بيعمل خلفية بإحساس استوديو (تدرج وسبوت لايت وفينيت وبوكيه). جزئي: مش بيرسم مشاهد من النص، '
            'والكلمة اللي تكتبها بتغيّر ألوان الجو بس.',
 'desc_en': 'Makes a studio-style backdrop (gradient, spotlight, vignette, bokeh). Partial: it does not '
            'paint scenes from text; a text hint only changes the mood colours.',
 'key': 'bg_generator',
 'multi_file': False,
 'name_ar': 'مولّد الخلفيات (جزئي)',
 'name_en': 'Background Generator (partial)',
 'number': 13,
 'options': [],
 'wizard': [{'choices': [('studio', 'Studio', 'استوديو'),
                         ('commercial', 'Commercial', 'تجاري'),
                         ('product', 'Product', 'منتجات'),
                         ('architectural', 'Architectural', 'معماري'),
                         ('outdoor', 'Outdoor', 'خارجي'),
                         ('cinematic', 'Cinematic', 'سينمائي'),
                         ('minimalist', 'Minimalist', 'مينيمال'),
                         ('corporate', 'Corporate', 'شركات')],
             'key': 'style',
             'kind': 'choice',
             'prompt_ar': 'اختار نوع الخلفية.',
             'prompt_en': 'Pick the backdrop style.'},
            {'choices': [('square', 'Square 1200', 'مربع 1200'),
                         ('wide', 'Wide 1920x1080', 'عريض 1920×1080'),
                         ('story', 'Story 1080x1920', 'ستوري 1080×1920'),
                         ('big', 'Large 3000', 'كبير 3000')],
             'key': 'size',
             'kind': 'choice',
             'prompt_ar': 'اختار المقاس.',
             'prompt_en': 'Pick the size.'},
            {'key': 'prompt',
             'kind': 'text',
             'optional': True,
             'prompt_ar': 'كلمة جو اختيارية (warm, sunset, night, green, blue, red, beach, bokeh) أو تخطي.',
             'prompt_en': 'Optional mood word (warm, sunset, night, green, blue, red, beach, bokeh) or '
                          'skip.'}]}


def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    sizes = {"square": (1200, 1200), "wide": (1920, 1080), "story": (1080, 1920), "big": (3000, 3000)}
    o = dict(options or {})
    o["width"], o["height"] = sizes.get(o.pop("size", "square"), (1200, 1200))
    return _impl.run([], o, workdir)
