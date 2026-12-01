# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.core.models import Ticker, Trade
from cryptotrading.ui.pages.trades_depth import DepthChart, TickerBar, TradesView


def test_depth_points():
    b, a = DepthChart.build_points([(100, 1), (99, 2)], [(101, 1), (102, 3)])
    assert b == [(100, 1), (99, 3)] and a == [(101, 1), (102, 4)]


def test_trades_and_ticker(qapp):
    v = TradesView()
    v.on_trade([Trade("BTC/USDT", 1, 1, "buy", 1000)] * 70)
    assert len(v.trades) == v.MAX
    t = TickerBar()
    t.on_ticker(Ticker("BTC/USDT", 110, 100, 120, 90, 5, 2e6))
    assert "+10.00%" in t.labels["change"].text() and "2.00M" in t.labels["qvol"].text()


def test_chart_has_panels(qapp):
    from cryptotrading.ui.pages.chart_page import ChartPage
    c = ChartPage()
    assert c.tradesView and c.depthChart and c.tickerBar
