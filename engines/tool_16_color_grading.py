"""Registry shim for Worker B's tool 16 (implementation in engines.cat2)."""
from __future__ import annotations

from typing import Dict, List

from .cat2 import tool_16_color_grading as _impl

TOOL = {'accepts': ['image'],
 'category': 2,
 'desc_ar': 'تدريج ألوان سينمائي أو فيلم أو فاشون أو منتجات وغيره، مع حماية لون البشرة. المعاينة قبل وبعد. '
            'أكتر اللوكات اتجربت: سينمائي وفيلم وتجاري.',
 'desc_en': 'Cinematic, film, fashion, product and other looks with skin tones protected. Preview shows '
            'before and after. Tested most on cinematic, film and commercial.',
 'key': 'color_grading',
 'multi_file': False,
 'name_ar': 'تدريج الألوان',
 'name_en': 'Colour Grading',
 'number': 11,
 'options': [{'choices': [('cinematic', 'Cinematic', 'سينمائي'),
                          ('film', 'Film', 'فيلم'),
                          ('commercial', 'Commercial', 'تجاري'),
                          ('fashion', 'Fashion', 'فاشون'),
                          ('product', 'Product', 'منتجات'),
                          ('warm', 'Warm', 'دافئ'),
                          ('cool', 'Cool', 'بارد'),
                          ('natural', 'Natural', 'طبيعي')],
              'default': 'cinematic',
              'key': 'style',
              'label_ar': 'اللوك',
              'label_en': 'Style'},
             {'choices': [('40', 'Light', 'خفيفة'), ('70', 'Medium', 'متوسطة'), ('100', 'Strong', 'قوية')],
              'default': '70',
              'key': 'intensity',
              'label_ar': 'الشدة',
              'label_en': 'Intensity'}]}


def run(input_paths: List[str], options: Dict, workdir: str) -> dict:
    return _impl.run(input_paths, options, workdir)
