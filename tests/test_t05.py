# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.exchanges.private import parse_okx_fills, parse_bybit_fills, Position
from cryptotrading.ui.pages.portfolio_page import PortfolioPage, demo_data, rows_of


def test_fill_parsers():
    f = parse_okx_fills({"data": [{"instId": "BTC-USDT", "side": "buy", "fillPx": "1", "fillSz": "2", "fee": "-0.1", "ts": "1000"}]})
    assert f[0].fee == 0.1 and f[0].size == 2
    g = parse_bybit_fills({"result": {"list": [{"symbol": "BTCUSDT", "side": "Sell", "execPrice": "5", "execQty": "1", "execFee": "0.2", "execTime": "9"}]}})
    assert g[0].side == "sell" and g[0].price == 5


def test_rows_and_page(qapp, tmp_path):
    assert rows_of("positions", [Position("X", "short", 1, 2, -3, 5)])[0][1] == "空"
    from cryptotrading.core.accounts import AccountStore
    p = PortfolioPage(store=AccountStore(tmp_path / "a.json", tmp_path / "k"))
    p.set_data(demo_data())
    assert p.tables["positions"].rowCount() == 2 and p.tables["balances"].rowCount() == 2
