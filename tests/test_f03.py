# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from PySide6.QtCore import Qt

from cryptotrading.core.models import Ticker
from cryptotrading.core.watchlist import Watchlist
from cryptotrading.ui.pages.market_table import MarketTablePage, fmt_price, fmt_vol


def tk():
    return [Ticker("BTC/USDT", 100, 90, 110, 80, 1, 5e9), Ticker("ETH/USDT", 50, 60, 70, 40, 1, 2e6),
            Ticker("SOL/USDT", 10, 10, 11, 9, 1, 3e3)]


def test_watchlist_persist(tmp_path):
    p = tmp_path / "w.json"
    w = Watchlist(p)
    assert w.toggle("okx:BTC/USDT") is True
    assert "okx:BTC/USDT" in Watchlist(p)
    assert w.toggle("okx:BTC/USDT") is False
    assert Watchlist(p).items() == []


def test_search_sort_fav(qapp, tmp_path):
    pg = MarketTablePage("m", "市场", False)
    pg.watchlist = pg.model.watchlist = Watchlist(tmp_path / "w2.json")
    pg.set_tickers(tk())
    pg.proxy.set_filter(keyword="eth")
    assert pg.proxy.rowCount() == 1
    pg.proxy.set_filter(keyword="")
    pg.proxy.sort(3, Qt.SortOrder.DescendingOrder)
    assert pg.proxy.index(0, 1).data() == "BTC/USDT"
    assert pg.proxy.index(0, 3).data() == "+11.11%"
    assert pg.toggle_fav(1) is True
    pg.proxy.set_filter(only_fav=True)
    assert pg.proxy.rowCount() == 1


def test_fmt():
    assert fmt_price(12345.678) == "12,345.68"
    assert fmt_vol(2.5e9) == "2.50B"
