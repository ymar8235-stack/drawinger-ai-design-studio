"""Engine registry: discovers tool modules and exposes them to the bot.

Category 2 (tools 11-20) plug in here with zero bot changes: drop in
engines/tool_11_*.py ... engines/tool_20_*.py implementing the same contract
and they appear in the menus automatically.
"""
from __future__ import annotations

import importlib
import os
import pkgutil
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional


@dataclass
class ToolSpec:
    number: int
    key: str
    name_en: str
    name_ar: str
    desc_en: str
    desc_ar: str
    category: int            # 1 = BRANDING & VECTOR, 2 = PHOTOSHOP & AI IMAGING
    accepts: List[str]       # input kinds: image, svg, brief, logo
    multi_file: bool
    module: object
    options: list
    run: Callable
    wizard: list = None      # guided text/choice steps for tools with no upload


_registry: Optional[Dict[str, ToolSpec]] = None


def discover(force: bool = False) -> Dict[str, ToolSpec]:
    global _registry
    if _registry is not None and not force:
        return _registry
    reg: Dict[str, ToolSpec] = {}
    pkg_dir = os.path.dirname(__file__)
    for mod in pkgutil.iter_modules([pkg_dir]):
        if not mod.name.startswith("tool_"):
            continue
        try:
            module = importlib.import_module(f"engines.{mod.name}")
        except Exception as exc:  # missing optional dependency on this host
            import logging
            logging.getLogger("drawinger.engines").warning(
                "skipping %s: %s", mod.name, exc)
            continue
        meta = getattr(module, "TOOL", None)
        if meta is None or not hasattr(module, "run"):
            continue
        spec = ToolSpec(
            number=meta["number"], key=meta["key"],
            name_en=meta["name_en"], name_ar=meta["name_ar"],
            desc_en=meta["desc_en"], desc_ar=meta["desc_ar"],
            category=meta["category"], accepts=meta.get("accepts", ["image"]),
            multi_file=meta.get("multi_file", False),
            options=meta.get("options", []), module=module, run=module.run,
            wizard=meta.get("wizard"))
        reg[spec.key] = spec
    _registry = reg
    return reg


def by_category(cat: int) -> List[ToolSpec]:
    return sorted((s for s in discover().values() if s.category == cat),
                  key=lambda s: s.number)


def get(key: str) -> Optional[ToolSpec]:
    return discover().get(key)
