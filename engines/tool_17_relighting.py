"""Registry shim for Worker B's tool 17 (implementation in engines.cat2)."""
from __future__ import annotations

from typing import Dict, List

from .cat2 import tool_17_relighting as _impl

TOOL = {'accepts': ['image'],
 'category': 2,
 'desc_ar': 'بيغير إحساس الإضاءة في الصورة بمعالجة 2D. جزئي: مش إعادة إضاءة 3D حقيقية، فتغيير الاتجاه بيبان '
            'خفيف. الاستوديو الناعم والدرامي أحسن نتيجة، والحافة خفيفة.',
 'desc_en': 'Changes the lighting look of a photo with 2D shading. Partial: this is not true 3D relighting, '
            'so direction changes look mild. Soft studio and dramatic work best; rim is subtle.',
 'key': 'relighting',
 'multi_file': False,
 'name_ar': 'إعادة الإضاءة (جزئي)',
 'name_en': 'Relighting (partial)',
 'number': 17,
 'options': [{'choices': [('soft studio', 'Soft studio', 'استوديو ناعم'),
                          ('dramatic', 'Dramatic', 'درامي'),
                          ('rim', 'Rim', 'حافة')],
              'default': 'soft studio',
              'key': 'style',
              'label_ar': 'النوع',
              'label_en': 'Style'},
             {'choices': [('top-left', 'Top left', 'فوق شمال'),
                          ('top-right', 'Top right', 'فوق يمين'),
                          ('left', 'Left', 'شمال'),
                          ('right', 'Right', 'يمين'),
                          ('front', 'Front', 'أمام')],
              'default': 'top-left',
              'key': 'direction',
              'label_ar': 'الاتجاه',
              'label_en': 'Direction'},
             {'choices': [('40', 'Light', 'خفيفة'), ('60', 'Medium', 'متوسطة'), ('90', 'Strong', 'قوية')],
              'default': '60',
              'key': 'intensity',
              'label_ar': 'الشدة',
              'label_en': 'Intensity'}]}


def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    return _impl.run(input_paths, options, workdir)
