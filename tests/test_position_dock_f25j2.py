# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio
from types import SimpleNamespace as NS
from cryptotrading.exchanges.private import Position, parse_okx_positions
from cryptotrading.ui.pages.position_dock import PositionDock, aggregate, usdt_value


class Store:
    accounts = [NS(exchange="OKX", name="a")]
    def load(self): pass


class Cli:
    closed, cancelled = [], []
    async def fetch_positions(self): return [Position("BTC-USDT-SWAP", "long", 1, 100, 5, 10, 110, 10, 90)]
    async def fetch_open_orders(self):
        return [NS(symbol="BTC-USDT-SWAP", order_id="1", side="buy", type="limit", price=1, size=1, filled=0, status="live")]
    async def fetch_balances(self):
        return [NS(asset="USDT", free=1, locked=0, total=1), NS(asset="BTC", free=2, locked=0, total=2)]
    async def close_position(self, p): Cli.closed.append(p.symbol)
    async def cancel_order(self, o): Cli.cancelled.append(o.order_id)


def test_parse_extra():
    r = {"data": [{"instId": "X", "pos": "1", "posSide": "long", "avgPx": "1", "upl": "0", "lever": "3",
                   "markPx": "2", "margin": "5", "liqPx": "0.5"}]}
    p = parse_okx_positions(r)[0]
    assert (p.mark, p.margin, p.liq) == (2, 5, 0.5)


def test_usdt_value():
    assert usdt_value("USDT", 3, {}) == "3.00"
    assert usdt_value("BTC", 2, {"BTC": 10}) == "20.00"
    assert usdt_value("ABC", 2, {}) == "-"


def test_rows_and_actions(qapp, monkeypatch):
    monkeypatch.delenv("CRYPTOTRADING_DEMO", raising=False)
    d = PositionDock(None, Store(), lambda a: Cli())
    asyncio.run(d._load())
    pos = d._agg["positions"][0]
    assert pos[6] == "110" or "110" in pos
    assert any("%" in c for c in pos)
    assert d._agg["balances"][1][-1] == "220.00"
    assert d.tables["positions"].cellWidget(0, len(pos) - 1) is not None
    asyncio.run(d._row_action("positions", Store.accounts[0], "BTC-USDT-SWAP"))
    asyncio.run(d._row_action("orders", Store.accounts[0], "BTC-USDT-SWAP"))
    assert Cli.closed == ["BTC-USDT-SWAP"] and Cli.cancelled == ["1"]
