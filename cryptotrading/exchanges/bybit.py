# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""Bybit v5 行情适配器（现货 + USDT 永续，公共接口）。"""
from __future__ import annotations
from ..i18n import tr

import json

import aiohttp

from ..core.models import Candle, OrderBook, Symbol, Ticker, Trade
from .base import ExchangeAdapter, register

REST = "https://api.bybit.com"
WS = {"spot": "wss://stream.bybit.com/v5/public/spot", "swap": "wss://stream.bybit.com/v5/public/linear"}
INTERVAL = {"1m": "1", "3m": "3", "5m": "5", "15m": "15", "30m": "30", "1h": "60", "2h": "120",
            "4h": "240", "6h": "360", "12h": "720", "1d": "D", "1w": "W", "1M": "M"}
QUOTES = ("USDT", "USDC", "BTC", "ETH", "EUR", "DAI")


def _f(x, d=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def split_symbol(raw: str) -> str:
    for q in QUOTES:
        if raw.endswith(q) and len(raw) > len(q):
            return f"{raw[:-len(q)]}/{q}"
    return raw


def parse_ticker(d: dict, ts: int = 0) -> Ticker:
    last = _f(d.get("lastPrice"))
    pct = _f(d.get("price24hPcnt"))
    open24 = last / (1 + pct) if pct != -1 and last else 0.0
    return Ticker(symbol=split_symbol(d["symbol"]), last=last, open24h=open24,
                  high24h=_f(d.get("highPrice24h")), low24h=_f(d.get("lowPrice24h")),
                  vol24h=_f(d.get("volume24h")), quote_vol24h=_f(d.get("turnover24h")),
                  bid=_f(d.get("bid1Price")), ask=_f(d.get("ask1Price")), ts=ts)


def parse_candle(row: list) -> Candle:
    return Candle(ts=int(row[0]), open=_f(row[1]), high=_f(row[2]), low=_f(row[3]),
                  close=_f(row[4]), volume=_f(row[5]), confirmed=True)


@register
class BybitAdapter(ExchangeAdapter):
    name = "bybit"

    def __init__(self, proxy=None, market="spot"):
        super().__init__(proxy)
        self.market = market

    @staticmethod
    def _category(market: str) -> str:
        return "linear" if market == "swap" else "spot"

    async def _get(self, path: str, params: dict) -> dict:
        async with aiohttp.ClientSession() as s:
            async with s.get(REST + path, params=params, proxy=self.proxy,
                             timeout=aiohttp.ClientTimeout(total=15)) as r:
                j = await r.json()
        if j.get("retCode") != 0:
            raise RuntimeError(tr('Bybit 错误：{v0} {v1}', v0=j.get('retCode'), v1=j.get('retMsg')))
        return j["result"]

    async def fetch_symbols(self, market="spot"):
        res = await self._get("/v5/market/instruments-info",
                              {"category": self._category(market), "limit": "1000"})
        return [Symbol("bybit", f"{d['baseCoin']}/{d['quoteCoin']}", d["symbol"], d["baseCoin"],
                       d["quoteCoin"], market) for d in res["list"] if d.get("status") == "Trading"]

    async def fetch_tickers(self, market="spot"):
        res = await self._get("/v5/market/tickers", {"category": self._category(market)})
        return [parse_ticker(d) for d in res["list"]]

    async def fetch_candles(self, symbol, period, limit=300, before=None):
        params = {"category": self._category(self.market), "symbol": self.to_inst_id(symbol),
                  "interval": INTERVAL[period], "limit": str(min(limit, 1000))}
        if before:
            params["end"] = str(before - 1)
        res = await self._get("/v5/market/kline", params)
        return sorted((parse_candle(r) for r in res["list"]), key=lambda c: c.ts)

    @staticmethod
    def to_inst_id(symbol: str) -> str:
        return symbol.replace("/", "").replace("-", "")

    def topic(self, channel: str, symbol: str, period: str = "1m") -> str:
        s = self.to_inst_id(symbol)
        return {"ticker": f"tickers.{s}", "trades": f"publicTrade.{s}", "books": f"orderbook.50.{s}",
                "candle": f"kline.{INTERVAL[period]}.{s}"}[channel]

    async def stream(self, channel, symbol, period="1m"):
        sub = {"op": "subscribe", "args": [self.topic(channel, symbol, period)]}
        async with aiohttp.ClientSession() as s:
            async with s.ws_connect(WS[self.market], proxy=self.proxy, heartbeat=20) as ws:
                await ws.send_str(json.dumps(sub))
                async for msg in ws:
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        for obj in self.parse_ws(channel, msg.data):
                            yield obj

    def parse_ws(self, channel: str, text: str) -> list:
        j = json.loads(text)
        if "data" not in j or "topic" not in j:
            return []
        d, ts = j["data"], int(j.get("ts", 0))
        if channel == "ticker":
            return [parse_ticker(d, ts)]
        if channel == "candle":
            return [Candle(ts=int(k["start"]), open=_f(k["open"]), high=_f(k["high"]), low=_f(k["low"]),
                           close=_f(k["close"]), volume=_f(k["volume"]), confirmed=bool(k["confirm"]))
                    for k in d]
        if channel == "trades":
            return [Trade(symbol=split_symbol(t["s"]), price=_f(t["p"]), size=_f(t["v"]),
                          side=t["S"].lower(), ts=int(t["T"]), trade_id=t.get("i", "")) for t in d]
        if channel == "books":
            return [OrderBook(symbol=split_symbol(d["s"]), bids=[(_f(p), _f(q)) for p, q in d.get("b", [])],
                              asks=[(_f(p), _f(q)) for p, q in d.get("a", [])], ts=ts,
                              snapshot=j.get("type") != "delta")]
        return []
