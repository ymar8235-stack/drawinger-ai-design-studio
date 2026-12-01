"""Registry shim for Worker B's tool 20 (implementation in engines.cat2)."""
from __future__ import annotations

from typing import Dict, List

from .cat2 import tool_20_compositor as _impl

TOOL = {'accepts': ['image'],
 'category': 2,
 'desc_ar': 'بيحط العنصر على خلفية جديدة مع مطابقة الألوان وظل ناعم. جزئي: دمج 2D بس مش 3D حقيقي. اتجرب على '
            'بورتريه واحد، ودمج أكتر من عنصر لسه مش متأكد منه بالكامل.',
 'desc_en': 'Puts a subject onto a new background with matched colour and a soft shadow. Partial: 2D '
            'composite only, not true 3D. Tested on one portrait; several subjects are not fully verified.',
 'key': 'compositor',
 'max_files': 3,
 'multi_file': True,
 'name_ar': 'دمج الصور (جزئي)',
 'name_en': 'Image Compositor (partial)',
 'note_ar': 'ابعت صورة العنصر الأول. ولو عايز خلفية ابعتها تاني (آخر صورة بتتاخد كخلفية). من غير خلفية '
            'بيتعمل ستوديو تلقائي.',
 'note_en': 'Send the subject photo first. Optionally send a background photo second (the LAST photo is used '
            'as the background). Without a background, a studio backdrop is generated.',
 'number': 20,
 'options': [{'choices': [('0.6', 'Small', 'صغير'), ('0.85', 'Medium', 'متوسط'), ('1.0', 'Large', 'كبير')],
              'default': '0.85',
              'key': 'scale',
              'label_ar': 'الحجم',
              'label_en': 'Size'},
             {'choices': [('top-left', 'Top left', 'فوق شمال'),
                          ('top', 'Top', 'فوق'),
                          ('top-right', 'Top right', 'فوق يمين')],
              'default': 'top-left',
              'key': 'light_from',
              'label_ar': 'الإضاءة من',
              'label_en': 'Light from'}]}


def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    return _impl.run(input_paths, options, workdir)
