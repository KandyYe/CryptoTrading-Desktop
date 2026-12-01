# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio
import json

from PySide6.QtWidgets import QApplication

from cryptotrading.exchanges.okx import parse_book
from cryptotrading.ui.pages.chart_page import ChartPage
from cryptotrading.ui.pages.orderbook_panel import OrderBookPanel
from cryptotrading.core.datahub import demo_book


def test_okx_book_incremental_flag():
    arg = {"instId": "BTC-USDT"}
    d = {"bids": [["1", "2"]], "asks": [], "ts": "1"}
    assert parse_book(arg, d, "update").snapshot is False
    assert parse_book(arg, d, "snapshot").snapshot is True
    assert parse_book(arg, d).snapshot is True


def test_book_rows_follow_height(qapp):
    p = OrderBookPanel()
    p.show()
    p.resize(250, 400)
    qapp.processEvents()
    a = p.view.rows()
    p.resize(250, 900)
    qapp.processEvents()
    assert p.view.rows() > a


def test_autoload_when_loop_starts_later(qapp, monkeypatch):
    monkeypatch.delenv("CRYPTOTRADING_DEMO", raising=False)
    pg = ChartPage()
    pg.load()
    assert pg._pendingLoad is True   # 无事件循环：标记待加载，显示时重试


def test_collapse_tabs_and_splitter(qapp, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")
    pg = ChartPage()
    pg.resize(1300, 800)
    pg.show()
    qapp.processEvents()
    assert not any(b.isVisible() for b in pg.panelBtns.values())
    t = pg.collapseTabs["right"]
    assert t.width() == 12 and t.height() == 48
    t.onClick()
    assert not pg.rightPanel.isVisibleTo(pg) and t.arrow() == "left"
    t.onClick()
    assert pg.rightPanel.isVisibleTo(pg) and t.arrow() == "right"
    t.set_hover(True)
    assert t.hovered
    pg.bodySplit.setSizes([36, 600, 300, 260])
    assert pg.rightPanel.width() >= 200


def test_symbol_picker_dark(qapp, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")
    from qfluentwidgets import Theme, setTheme
    from cryptotrading.ui.pages.symbol_picker import SymbolPicker
    setTheme(Theme.DARK)
    dlg = SymbolPicker("okx")
    assert "#202124" in dlg.styleSheet()
    setTheme(Theme.LIGHT)
    dlg._on_theme()
    assert "#ffffff" in dlg.styleSheet()
    dlg.close()


def test_multi_cell_compact_period(qapp, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")
    pg = ChartPage()
    pg.enable_split_layout(False, 0.7)
    assert pg.periodCombo.isVisibleTo(pg) or not pg.periodBar.isVisibleTo(pg)
    pg.periodCombo.setCurrentText("1h")
    assert pg.period == "1h"
