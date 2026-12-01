# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F17k 自选同步：看盘页 / 交易对弹框 / 市场页 / 自选页共用同一自选存储并通过 changed 信号同步。"""
import json

import pytest

from cryptotrading.core.models import Ticker
from cryptotrading.core.watchlist import Watchlist, shared_watchlist


@pytest.fixture
def wl(qapp):
    w = shared_watchlist()
    for k in w.items():
        w.remove(k)
    yield w
    for k in w.items():
        w.remove(k)


def _labels(page):
    return [page.proxy.index(r, 1).data() for r in range(page.proxy.rowCount())]


def _row_of(page, text):
    for r in range(page.proxy.rowCount()):
        if page.proxy.index(r, 1).data() == text:
            return page.proxy.mapToSource(page.proxy.index(r, 1)).row()
    raise AssertionError(f"{text} not in {_labels(page)}")


def test_key_format_unified(tmp_path):
    assert Watchlist.key("OKX", "BTC-USDT") == "okx:BTC/USDT"
    assert Watchlist.key("okx", "BTC/USDT/SWAP") == "okx:BTC/USDT@swap"
    assert Watchlist.key("binance", "BTC/USDT", "swap") == "binance:BTC/USDT@swap"
    assert Watchlist.parse("okx:BTC/USDT@swap") == ("okx", "BTC/USDT", "swap")
    # 旧文件里的不同写法读入后归一化、去重
    p = tmp_path / "w.json"
    p.write_text(json.dumps(["okx:BTC/USDT", "OKX:BTC-USDT", "okx:ETH/USDT/SWAP"]), encoding="utf-8")
    w = Watchlist(p)
    assert w.items() == ["okx:BTC/USDT", "okx:ETH/USDT@swap"]
    assert "okx:ETH-USDT-SWAP" in w


def test_changed_signal_and_no_lost_update(tmp_path):
    p = tmp_path / "w.json"
    a, b = Watchlist(p), Watchlist(p)
    hits = []
    a.changed.connect(lambda: hits.append(1))
    a.toggle("okx:BTC/USDT")
    b.toggle("bybit:SOL/USDT")          # b 先读盘再改，不会覆盖 a 的修改
    assert set(Watchlist(p).items()) == {"okx:BTC/USDT", "bybit:SOL/USDT"}
    assert hits == [1]


def test_all_pages_share_one_store(qapp, wl):
    from cryptotrading.ui.pages.chart_page import ChartPage
    from cryptotrading.ui.pages.market_table import MarketTablePage
    from cryptotrading.ui.pages.symbol_picker import SymbolPicker
    chart, wpage, mpage = ChartPage(), MarketTablePage("w", "自选", True), MarketTablePage("m", "市场", False)
    dlg = SymbolPicker("okx")
    assert chart.watchlist is wpage.watchlist is mpage.watchlist is dlg.wl is wl
    dlg.close()


def test_chart_add_shows_in_watchlist_immediately(qapp, wl, monkeypatch):
    monkeypatch.delenv("CRYPTOTRADING_DEMO", raising=False)
    from cryptotrading.ui.pages.chart_page import ChartPage
    from cryptotrading.ui.pages.market_table import MarketTablePage
    wpage = MarketTablePage("w", "自选", True)
    mpage = MarketTablePage("m", "市场", False)
    mpage.model.set_exchange("okx")
    mpage.set_tickers([Ticker("ETH/USDT", 50, 49, 51, 48, 1, 1e6), Ticker("BTC/USDT", 1, 1, 1, 1, 1, 1)])
    wpage.load()
    assert wpage.proxy.rowCount() == 0
    chart = ChartPage()
    chart.switch_symbol("okx", "ETH/USDT")
    assert chart.favBtn.text() == "☆"
    assert chart.toggle_fav() is True
    # 无需切页/点击，自选页立即出现；市场页星标同步
    assert "ETH/USDT  ·  OKX" in _labels(wpage)
    assert wpage.statusLabel.text() == "1 个交易对"
    assert chart.favBtn.text() == "★"
    eth = [r for r in range(mpage.model.rowCount()) if mpage.model.rows[r].symbol == "ETH/USDT"][0]
    assert mpage.model.index(eth, 0).data() == "★"
    # 交易对弹框里加入（合约）同样立即出现
    from cryptotrading.ui.pages.symbol_picker import SymbolPicker
    dlg = SymbolPicker("okx")
    dlg.set_market("swap")
    dlg.set_tickers([Ticker("BTC/USDT/SWAP", 100, 99, 101, 98, 1, 1e9)])
    dlg._clicked(0, 0)
    assert "okx:BTC/USDT@swap" in wl
    assert "BTC/USDT  ·  OKX 合约" in _labels(wpage)
    dlg.close()


def test_watchlist_remove_syncs_chart_star(qapp, wl, monkeypatch):
    monkeypatch.delenv("CRYPTOTRADING_DEMO", raising=False)
    from cryptotrading.ui.pages.chart_page import ChartPage
    from cryptotrading.ui.pages.market_table import MarketTablePage
    from cryptotrading.ui.pages.symbol_picker import SymbolPicker
    chart = ChartPage()
    chart.switch_symbol("okx", "SOL/USDT")
    chart.toggle_fav()
    wpage = MarketTablePage("w", "自选", True)
    wpage.load()
    dlg = SymbolPicker("okx")
    dlg.set_tickers([Ticker("SOL/USDT", 10)])
    assert dlg.table.item(0, 0).text() == "★"
    assert chart.favBtn.text() == "★"
    row = _row_of(wpage, "SOL/USDT  ·  OKX")
    assert wpage.toggle_fav(row) is False
    assert wpage.proxy.rowCount() == 0
    assert chart.favBtn.text() == "☆" and not chart.is_fav()
    assert dlg.table.item(0, 0).text() == "☆"     # 打开中的弹框星标也同步
    dlg.close()


def test_cross_exchange_watchlist_shown(qapp, wl, monkeypatch):
    monkeypatch.delenv("CRYPTOTRADING_DEMO", raising=False)
    from cryptotrading.ui.pages.market_table import MarketTablePage
    from cryptotrading.ui.pages.chart_page import ChartPage
    wpage = MarketTablePage("w", "自选", True)
    chart = ChartPage()
    chart.switch_symbol("okx", "BTC/USDT")
    chart.toggle_fav()
    chart.switch_symbol("bybit", "DOGE/USDT")   # 另一个交易所，不在当前（OKX）行情列表里
    chart.toggle_fav()
    labels = _labels(wpage)
    assert "BTC/USDT  ·  OKX" in labels and "DOGE/USDT  ·  BYBIT" in labels
    # 行情未到时以 -- 占位，不会被过滤掉
    r = _row_of(wpage, "DOGE/USDT  ·  BYBIT")
    assert wpage.model.index(r, 2).data() == "--"
    # 按自选里的交易所分组加载行情
    assert set(wpage._groups()) == {("okx", "spot"), ("bybit", "spot")}
    wpage._remember("bybit", "spot", [Ticker("DOGE/USDT", 0.2, 0.1, 0.25, 0.1, 1, 5e6)])
    wpage.rebuild_watchlist()
    r = _row_of(wpage, "DOGE/USDT  ·  BYBIT")
    assert wpage.model.index(r, 3).data() == "+100.00%"
    # 交易所筛选
    wpage.exchangeBox.setCurrentIndex(1 + __import__("cryptotrading.config", fromlist=["EXCHANGES"]).EXCHANGES.index("bybit"))
    assert _labels(wpage) == ["DOGE/USDT  ·  BYBIT"]
    wpage.exchangeBox.setCurrentIndex(0)
    assert wpage.proxy.rowCount() == 2
    # 双击跳看盘带上交易所
    got = []
    wpage.symbolActivated.connect(lambda *a: got.append(a))
    wpage._on_double(wpage.proxy.index(wpage.proxy.mapFromSource(wpage.model.index(r, 1)).row(), 1))
    assert got == [("bybit", "DOGE/USDT", "spot")]


def test_cross_exchange_demo_prices(qapp, wl, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")
    from cryptotrading.ui.pages.market_table import MarketTablePage
    wl.add(Watchlist.key("bitget", "ETH/USDT"))
    wl.add(Watchlist.key("okx", "BTC/USDT", "swap"))
    wpage = MarketTablePage("w", "自选", True)
    wpage.load()
    assert wpage.proxy.rowCount() == 2
    for r in range(2):
        assert wpage.model.index(r, 2).data() != "--"


def test_main_window_sync(qapp, wl, monkeypatch):
    monkeypatch.delenv("CRYPTOTRADING_DEMO", raising=False)
    from cryptotrading.app import create_window
    w = create_window()
    w.chartPage.switch_symbol("binance", "XRP/USDT")
    w.chartPage.toggle_fav()
    assert "XRP/USDT  ·  BINANCE" in _labels(w.watchlistPage)
    row = _row_of(w.watchlistPage, "XRP/USDT  ·  BINANCE")
    w.watchlistPage.toggle_fav(row)
    assert w.chartPage.favBtn.text() == "☆"
    w.openChart("bybit", "DOGE/USDT", "spot")
    assert (w.chartPage.exchange, w.chartPage.symbol, w.chartPage.market) == ("bybit", "DOGE/USDT", "spot")
    w.close()
