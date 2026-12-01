# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""设计系统（F21a）：令牌 + QSS 生成 + 通用组件。规范见 docs/design.md。"""
from . import tokens
from .components import Badge, ElidedCaption, Card, EmptyState, PillTabs, SectionHeader, Skeleton, StatTile, ThemedLabel, TableCard, PAGE_MARGINS, page_title, mono_font
from .buttons import button_qss, style_button, install as install_buttons
from .qss import alpha, badge_qss, card_qss, label_qss, qcolor, table_qss
from .table import align_headers, fill_row, signed_color, style_table
from .tokens import Palette, contrast_ratio, palette, updown_colors

__all__ = ["button_qss", "style_button", "install_buttons", "tokens", "Badge", "ElidedCaption", "Card", "EmptyState", "PillTabs", "SectionHeader", "Skeleton", "StatTile", "ThemedLabel", "TableCard", "PAGE_MARGINS", "page_title",
           "mono_font", "alpha", "badge_qss", "card_qss", "label_qss", "qcolor", "table_qss", "Palette",
           "contrast_ratio", "align_headers", "fill_row", "signed_color", "style_table", "palette", "updown_colors"]
