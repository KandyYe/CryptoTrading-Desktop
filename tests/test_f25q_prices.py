# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio
from types import SimpleNamespace as NS
from cryptotrading.core import asset_prices as ap
from cryptotrading.core.assets import AssetService, SnapshotDB


def run(c):
    return asyncio.new_event_loop().run_until_complete(c)


def test_parse_okx():
    d = {"data": [{"instId": "BTC-USDT", "last": "90000"}, {"instId": "ETH-BTC", "last": "1"}]}
    assert ap.parse_tickers("okx", d) == {"BTC": 90000.0}


def test_fallback_order():
    ap._cache.clear()
    calls = []

    async def fetch(ex, proxy):
        calls.append(ex)
        if ex == "bybit":
            raise RuntimeError("x")
        return {"BTC": 90000.0}
    px = run(ap.load_prices(["bybit"], fetch=fetch, local=lambda: {}))
    assert calls == ["bybit", "okx"] and px["BTC"] == 90000.0 and px["USDT"] == 1.0
    ap._cache.clear()

    async def bad(e, p):
        raise RuntimeError()
    px = run(ap.load_prices(["bybit"], fetch=bad, local=lambda: {"ETH": 3000.0}))
    assert px["ETH"] == 3000.0
    ap._cache.clear()


class FC:
    def __init__(self, a): pass
    async def fetch_balances(self):
        return [NS(asset="BTC", free=2.5, locked=0, debt=0), NS(asset="USDT", free=100, locked=0, debt=0),
                NS(asset="XYZ", free=5, locked=0, debt=0)]


def test_valuation_and_history(tmp_path):
    async def prices():
        return {"BTC": 90000.0, "USDT": 1.0}
    svc = AssetService([NS(id="a", exchange="okx", name="n")], FC, prices, SnapshotDB(tmp_path / "a.db"),
                       groups_path=tmp_path / "g.json")
    run(svc.refresh())
    assert svc.total_usdt() == 225100
    assert svc.unpriced() == {"XYZ"}
    assert svc.db.last() is None
    assert [r["noquote"] for r in svc.coin_rows() if r["asset"] == "XYZ"] == [True]
    assert svc.pnl()["history"] is None
    svc.db.add(0, {}, 1)
    assert svc.db.principal() == 0.0
    svc.db.add(200000, {}, 2)
    assert round(svc.pnl()["history_pct"], 2) == 12.55


def test_exchange_valuation_preferred(tmp_path):
    from cryptotrading.exchanges.private import parse_okx_balances, parse_bybit_balances
    r = {"data": [{"details": [{"ccy": "BTC", "availBal": "1", "frozenBal": "0", "eqUsd": "91234.5"},
                               {"ccy": "XYZ", "availBal": "5", "frozenBal": "0", "eqUsd": "10"}]}]}
    bs = parse_okx_balances(r)
    assert bs[0].value_usd == 91234.5
    by = parse_bybit_balances({"result": {"list": [{"coin": [{"coin": "ETH", "walletBalance": "2", "locked": "0", "usdValue": "6000"}]}]}})
    assert by[0].value_usd == 6000.0

    class C:
        def __init__(s, a): pass
        async def fetch_balances(s): return bs + [NS(asset="ETH", free=1, locked=0, debt=0)]

    async def prices(): return {"ETH": 3000.0, "BTC": 1.0}
    svc = AssetService([NS(id="a", exchange="okx", name="n")], C, prices, SnapshotDB(tmp_path / "b.db"),
                       groups_path=tmp_path / "g.json")
    run(svc.refresh())
    assert svc.total_usdt() == 91234.5 + 10 + 3000
    assert svc.unpriced() == set()
