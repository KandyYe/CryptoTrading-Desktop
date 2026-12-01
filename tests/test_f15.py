# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio

from cryptotrading.ui.pages.position_dock import aggregate
from cryptotrading.ui.pages.portfolio_page import demo_data
from cryptotrading.ui.pages.trade_panel import calc_qty, native_symbol


def test_native_symbol():
    assert native_symbol("bitget", "BTC/USDT") == "SBTCSUSDT" and native_symbol("bitget", "BTC/USDT", False) == "BTCUSDT"
    assert native_symbol("okx", "BTC/USDT") == "BTC-USDT-SWAP"
    assert native_symbol("binance", "ETH/USDT") == "ETHUSDT"


def test_calc_qty():
    assert calc_qty(1000, 100, 10, 50) == 50
    assert calc_qty(0, 100, 10, 50) == 0


def test_aggregate_has_account_column():
    agg = aggregate({"A": demo_data(), "B": demo_data()})
    assert len(agg["positions"]) == 4 and agg["positions"][0][0] == "A"


def test_chart_page_trade_ui(qapp, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")
    from cryptotrading.core.accounts import Account
    from cryptotrading.ui.main_window import MainWindow
    w = MainWindow()
    cp = w.chartPage
    cp.load()
    tp = cp.tradePanel
    assert tp.priceSpin.value() > 0
    for a in list(tp.store.accounts):
        tp.store.remove(a.id)
    tp.store.add(Account("okx", "t1"))
    tp.reload_accounts()
    assert tp.selected_accounts() == []
    tp.select_all(True)
    assert len(tp.selected_accounts()) == 1
    tp.slider.setValue(50)
    assert tp.qtySpin.value() > 0
    req = tp.build_request("buy")
    assert req.symbol == native_symbol(tp.exchange, tp.symbol) and req.leverage == 20
    cp.set_tool("trend") if "trend" in cp.toolButtons else None
    cp.set_tool(None)
    assert cp.toolButtons["none"].isChecked()
