# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import pytest


@pytest.fixture(autouse=True)
def _demo(monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")


from PySide6.QtGui import QColor
from cryptotrading.ui.pages.multi_chart import MultiChartPage
from cryptotrading.ui.pages.symbol_picker import SymbolPicker


def _lum(c):
    def f(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(c.red()) + 0.7152 * f(c.green()) + 0.0722 * f(c.blue())


def _contrast(a, b):
    la, lb = sorted((_lum(QColor(a)), _lum(QColor(b))), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_picker_contrast_both_themes(qapp):
    from qfluentwidgets import Theme, setTheme
    page = MultiChartPage()
    for th in (Theme.DARK, Theme.LIGHT):
        setTheme(th)
        dlg = SymbolPicker("okx", page.cells[1])
        assert _contrast(dlg.bg, dlg.fg) > 7
        assert "QTableWidget" in dlg.styleSheet() and "QLineEdit" in dlg.styleSheet()
        it = dlg.table.item(0, 1)
        assert _contrast(it.foreground().color(), dlg.bg) > 7
        dlg.close()
    setTheme(Theme.DARK)


def test_multi_cells_all_have_data(qapp):
    page = MultiChartPage()
    page.ensure_data()
    assert len(page.visible_cells()) == 4
    assert all(cp.candles for cp in page.visible_cells())
