# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio
from types import SimpleNamespace as NS
from cryptotrading.ui.pages.position_dock import PositionDock


class Store:
    accounts = [NS(exchange="OKX", name="a")]
    def load(self): pass


class Cli:
    async def fetch_positions(self): raise RuntimeError("403 forbidden")
    async def fetch_open_orders(self): return []
    async def fetch_balances(self): return [NS(asset="USDT", free=1, locked=0, total=1)]


def test_partial_failure(qapp, monkeypatch):
    monkeypatch.delenv("CRYPTOTRADING_DEMO", raising=False)
    d = PositionDock(None, Store(), lambda a: Cli())
    asyncio.run(d._load())
    assert "权限不足" in d._errors["positions"]
    assert "当前持仓" in d.pivot.items["positions"].text()
    d.set_symbol_filter("BTC/USDT")
    assert not d.filterBox.isChecked()
