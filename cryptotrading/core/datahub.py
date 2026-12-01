# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""DataHub：按 (交易所, 频道, 交易对, 周期) 去重订阅，自动指数退避重连，演示模式产生模拟数据。"""
from __future__ import annotations

import asyncio
import math
import os
import random
import time
from typing import Callable

from .models import Candle, OrderBook, Ticker, Trade

PERIOD_MS = {"1m": 60000, "3m": 180000, "5m": 300000, "15m": 900000, "30m": 1800000,
             "1h": 3600000, "2h": 7200000, "4h": 14400000, "6h": 21600000,
             "12h": 43200000, "1d": 86400000, "1w": 604800000}


def demo_enabled() -> bool:
    from ..config.paths import demo_enabled as _demo
    return _demo()


def demo_candles(symbol: str, period: str, n: int = 300, end_ts: int | None = None) -> list[Candle]:
    """确定性的模拟K线（同一交易对结果一致）。"""
    step = PERIOD_MS.get(period, 60000)
    end = (end_ts or int(time.time() * 1000)) // step * step
    rnd = random.Random(symbol)
    price = 60000 * (0.5 + rnd.random()) if symbol.startswith("BTC") else 100 * (0.5 + rnd.random())
    out = []
    for i in range(n):
        ts = end - (n - 1 - i) * step
        o = price
        c = o * (1 + rnd.gauss(0, 0.004) + 0.001 * math.sin(i / 15))
        h, l = max(o, c) * (1 + abs(rnd.gauss(0, 0.002))), min(o, c) * (1 - abs(rnd.gauss(0, 0.002)))
        out.append(Candle(ts, o, h, l, c, rnd.uniform(10, 500)))
        price = c
    return out


def demo_book(symbol: str, mid: float | None = None, depth: int = 80) -> OrderBook:
    mid = mid or demo_candles(symbol, "1m", 1)[0].close
    rnd = random.Random(int(time.time()))
    tick = 10 ** (math.floor(math.log10(mid)) - 5)
    bids = [(mid - (i + 1) * tick * 3, rnd.uniform(0.05, 3)) for i in range(depth)]
    asks = [(mid + (i + 1) * tick * 3, rnd.uniform(0.05, 3)) for i in range(depth)]
    return OrderBook(symbol, bids, asks, int(time.time() * 1000))


def demo_tickers(symbols: list[str]) -> list[Ticker]:
    res = []
    for s in symbols:
        cs = demo_candles(s, "1d", 2)
        res.append(Ticker(s, cs[-1].close, cs[0].open, cs[-1].high, cs[-1].low, cs[-1].volume,
                          cs[-1].volume * cs[-1].close, ts=cs[-1].ts))
    return res


class DataHub:
    def __init__(self, adapter_factory: Callable[[str], object], max_backoff: float = 30.0):
        self._factory = adapter_factory
        self._subs: dict[tuple, dict] = {}
        self._max_backoff = max_backoff

    def subscribe(self, exchange: str, channel: str, symbol: str, callback, period: str = "1m"):
        key = (exchange, channel, symbol, period)
        sub = self._subs.get(key)
        if sub is None:
            sub = {"cbs": [], "task": None}
            self._subs[key] = sub
            sub["task"] = asyncio.ensure_future(self._run(key))
        sub["cbs"].append(callback)
        return key, callback

    def unsubscribe(self, token):
        key, cb = token
        sub = self._subs.get(key)
        if not sub:
            return
        if cb in sub["cbs"]:
            sub["cbs"].remove(cb)
        if not sub["cbs"]:
            sub["task"].cancel()
            del self._subs[key]

    def _dispatch(self, key, obj):
        for cb in list(self._subs.get(key, {}).get("cbs", [])):
            cb(obj)

    async def _run(self, key):
        exchange, channel, symbol, period = key
        backoff = 1.0
        while key in self._subs:
            try:
                if demo_enabled():
                    await self._demo_loop(key)
                    return
                adapter = self._factory(exchange)
                async for obj in adapter.stream(channel, symbol, period):
                    backoff = 1.0
                    self._dispatch(key, obj)
            except asyncio.CancelledError:
                raise
            except Exception:
                pass
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, self._max_backoff)

    async def _demo_loop(self, key):
        _, channel, symbol, period = key
        last = demo_candles(symbol, period, 1)[0]
        while key in self._subs:
            await asyncio.sleep(1)
            c = last.close * (1 + random.gauss(0, 0.0008))
            last = Candle(last.ts, last.open, max(last.high, c), min(last.low, c), c, last.volume + 1, False)
            if channel == "candle":
                self._dispatch(key, last)
            elif channel == "books":
                self._dispatch(key, demo_book(symbol, c))
            elif channel == "trades":
                self._dispatch(key, [Trade(symbol, c * (1 + random.gauss(0, 0.0002)), random.uniform(0.001, 2),
                                           random.choice(["buy", "sell"]), int(time.time() * 1000))
                                     for _ in range(random.randint(1, 4))])
            elif channel == "ticker":
                self._dispatch(key, Ticker(symbol, c, last.open, last.high, last.low, last.volume))

    async def close(self):
        for sub in self._subs.values():
            sub["task"].cancel()
        self._subs.clear()
