# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import pytest


@pytest.fixture(autouse=True)
def _demo(monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")


from cryptotrading.core.layout_state import LayoutState
from cryptotrading.core.models import Ticker
from cryptotrading.ui.pages.symbol_picker import filter_tickers, SymbolPicker


def test_layout_state_persist(tmp_path):
    p = tmp_path / "l.json"
    a = LayoutState(p)
    assert a.get("dock")
    a.set("dock", False)
    assert LayoutState(p).get("dock") is False


def test_filter():
    ts = [Ticker("BTC/USDT", 1), Ticker("ETH/USDT", 1)]
    assert [t.symbol for t in filter_tickers(ts, "eth")] == ["ETH/USDT"]


def test_panels_collapse_and_switch(qapp):
    from cryptotrading.ui.pages.chart_page import ChartPage
    pg = ChartPage()
    pg.show()
    pg.set_panel_visible("right", False)
    pg.set_panel_visible("dock", False)
    assert not pg.rightPanel.isVisible() and not pg.positionDock.isVisible()
    assert LayoutState().get("right") is False
    pg.set_panel_visible("right", True)
    pg.switch_symbol("okx", "ETH/USDT")
    assert pg.symbol == "ETH/USDT" and pg.tradePanel.symbol == "ETH/USDT"


def test_picker(qapp):
    d = SymbolPicker("okx")
    assert d.table.rowCount() > 0
    d.search.setText("sol")
    assert all("SOL" in r.symbol for r in d.rows)
    d.choose(d.rows[0].symbol)
    assert d.chosen[1].startswith("SOL")
