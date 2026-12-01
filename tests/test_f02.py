# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio
import json

from cryptotrading.core.datahub import DataHub, demo_candles
from cryptotrading.exchanges.base import ExchangeAdapter
from cryptotrading.exchanges.okx import OkxAdapter, parse_candle, parse_ticker


def test_parse_ticker():
    t = parse_ticker({"instId": "BTC-USDT", "last": "110", "open24h": "100", "high24h": "120",
                      "low24h": "90", "vol24h": "5", "volCcy24h": "500", "ts": "1"})
    assert t.symbol == "BTC/USDT" and abs(t.change_pct - 10) < 1e-9


def test_parse_candle():
    c = parse_candle(["1700000000000", "1", "2", "0.5", "1.5", "10", "0", "0", "1"])
    assert c.high == 2 and c.confirmed


def test_parse_ws():
    a = OkxAdapter()
    msg = json.dumps({"arg": {"channel": "trades", "instId": "ETH-USDT"},
                      "data": [{"instId": "ETH-USDT", "px": "10", "sz": "2", "side": "buy",
                                "ts": "5", "tradeId": "9"}]})
    tr = a.parse_ws("trades", msg)[0]
    assert tr.symbol == "ETH/USDT" and tr.side == "buy"
    bk = a.parse_ws("books", json.dumps({"arg": {"instId": "ETH-USDT"},
                                         "data": [{"bids": [["9", "1", "0", "1"]], "asks": [["11", "2", "0", "1"]], "ts": "1"}]}))[0]
    assert bk.bids == [(9.0, 1.0)] and bk.asks == [(11.0, 2.0)]
    assert a.parse_ws("ticker", '{"event":"subscribe"}') == []


def test_demo_candles_deterministic():
    a, b = demo_candles("BTC/USDT", "1h", 50, 10**12), demo_candles("BTC/USDT", "1h", 50, 10**12)
    assert a == b and len(a) == 50 and all(c.high >= c.low for c in a)


class Flaky(ExchangeAdapter):
    name = "flaky"
    calls = 0

    async def fetch_symbols(self, market="spot"): return []
    async def fetch_tickers(self, market="spot"): return []
    async def fetch_candles(self, *a, **k): return []

    async def stream(self, channel, symbol, period="1m"):
        Flaky.calls += 1
        if Flaky.calls == 1:
            raise ConnectionError("断线")
        yield "tick"


def test_datahub_reconnect():
    async def go():
        hub = DataHub(lambda ex: Flaky(), max_backoff=0.05)
        got = []
        hub.subscribe("flaky", "ticker", "BTC/USDT", got.append)
        for _ in range(60):
            await asyncio.sleep(0.05)
            if got:
                break
        await hub.close()
        return got
    assert asyncio.run(go()) == ["tick"] and Flaky.calls >= 2
