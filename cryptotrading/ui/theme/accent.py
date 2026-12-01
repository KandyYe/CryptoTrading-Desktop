# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""品牌强调色（F21d）：未自定义主题色时，深色用亮金、浅色用深金（白字按钮对比度 ≥4.5:1）。"""
from __future__ import annotations

from PySide6.QtGui import QColor

ACCENT_DARK = "#d4a20a"
ACCENT_LIGHT = "#8a5d00"
_LEGACY_DEFAULT = "#009faa"     # qfluentwidgets 内置默认色


def is_brand_or_default(color) -> bool:
    c = QColor(color).name().lower()
    return c in (ACCENT_DARK, ACCENT_LIGHT, _LEGACY_DEFAULT)


def brand_accent(dark: bool) -> QColor:
    return QColor(ACCENT_DARK if dark else ACCENT_LIGHT)


def apply_brand_accent(dark: bool, force: bool = False) -> bool:
    """当前主题色仍是品牌色/默认色（或 force）时按深浅主题套用品牌金；返回是否已应用。"""
    from qfluentwidgets import qconfig, setThemeColor
    if not force and not is_brand_or_default(qconfig.get(qconfig.themeColor)):
        return False
    setThemeColor(brand_accent(dark), save=False)
    return True
