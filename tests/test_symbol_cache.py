# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio
import time

from cryptotrading.core.models import Symbol
from cryptotrading.core.symbol_cache import SymbolCache, cached_symbols, symbols_differ


def S(i):
    return Symbol("okx", f"{i}/USDT", f"{i}-USDT", i, "USDT", "spot")


class Ad:
    name = "okx"

    def __init__(self, syms):
        self.syms = syms

    async def fetch_symbols(self, market="spot"):
        return self.syms


def test_roundtrip_and_stale(tmp_path):
    c = SymbolCache(tmp_path)
    assert c.load("okx", "spot") is None
    c.save("okx", "spot", [S("BTC")], ts=1000)
    syms, ts = c.load("okx", "spot")
    assert syms[0].inst_id == "BTC-USDT" and ts == 1000
    assert c.is_stale(ts) and not c.is_stale(int(time.time() * 1000))
    assert not list(tmp_path.glob("*.tmp"))


def test_cache_first_and_diff(tmp_path):
    c = SymbolCache(tmp_path)
    c.save("okx", "spot", [S("BTC")])
    got, upd = [], []
    asyncio.run(cached_symbols(Ad([S("BTC")]), "spot", c, got.append, upd.append))
    assert len(got) == 1 and upd == []          # 无差异不更新
    asyncio.run(cached_symbols(Ad([S("BTC"), S("ETH")]), "spot", c, got.append, upd.append))
    assert len(upd) == 1 and len(c.load("okx", "spot")[0]) == 2
    assert symbols_differ([S("A")], [S("B")])


def test_picker_set_tickers_no_rebuild(qapp):
    from cryptotrading.core.models import Ticker
    from cryptotrading.ui.pages.symbol_picker import SymbolPicker
    d = SymbolPicker("okx")
    ts = [Ticker(symbol=f"A{i}/USDT", last=1.0 + i, quote_vol24h=100 - i) for i in range(5)]
    t0 = time.perf_counter()
    d.set_tickers(ts)
    ms = (time.perf_counter() - t0) * 1000
    assert d.table.rowCount() == 5 and ms < 200
    d.table.setItem(0, 1, d.table.item(0, 1).__class__("keep"))
    d.set_tickers(ts)                       # 无差异：不重建
    assert d.table.item(0, 1).text() == "keep"
