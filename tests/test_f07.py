# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.core.models import OrderBook
from cryptotrading.core.orderbook import BookState, aggregate, cumulative


def test_snapshot_and_delta():
    s = BookState()
    s.apply(OrderBook("BTC/USDT", [(100, 1), (99, 2)], [(101, 1), (102, 3)]))
    s.apply(OrderBook("BTC/USDT", [(100, 0), (98, 5)], [(101, 2)], snapshot=False))
    b, a = s.top()
    assert b == [(99, 2), (98, 5)] and a == [(101, 2), (102, 3)]
    s.apply(OrderBook("BTC/USDT", [(50, 1)], [(60, 1)]))
    assert s.top() == ([(50, 1)], [(60, 1)])


def test_aggregate_and_cum():
    bids = [(100.7, 1), (100.2, 1), (99.9, 2)]
    assert aggregate(bids, 1, True) == [(100, 2), (99, 2)]
    asks = [(101.1, 1), (101.9, 1), (102.0, 1)]
    assert aggregate(asks, 1, False)[0] == (102, 3) or aggregate(asks, 1, False)[0][0] == 102
    assert cumulative([(1, 1), (2, 2)]) == [1, 3]


def test_panel(qapp):
    from cryptotrading.ui.pages.orderbook_panel import OrderBookPanel
    from cryptotrading.core.datahub import demo_book
    p = OrderBookPanel()
    p.on_book(demo_book("BTC/USDT", 60000))
    p.stepBox.setCurrentIndex(2)
    assert p.view.asks and p.view.bids
