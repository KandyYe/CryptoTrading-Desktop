# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""回归：表头不再单独设样式表（Windows 访问冲突崩溃），样式挂在表格自身。"""
from PySide6.QtWidgets import QTableWidget


def test_header_has_no_own_stylesheet(qapp):
    from qfluentwidgets import TableWidget
    from cryptotrading.ui.theme import style_table
    for t in (TableWidget(), QTableWidget()):
        style_table(t, radius=8 if hasattr(t, "setBorderRadius") else None)
        assert t.horizontalHeader().styleSheet() == ""
        assert "QHeaderView::section" in t.styleSheet()


def test_coin_table_builds(qapp):
    from cryptotrading.ui.pages.assets_table import CoinTable
    t = CoinTable()
    assert t.horizontalHeader().styleSheet() == ""
    assert "border-radius: 8px" in t.styleSheet()
