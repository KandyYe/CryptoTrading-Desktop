# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""Binance 行情适配器（现货 + U本位合约，公共接口）。"""
from __future__ import annotations
from ..i18n import tr

import json

import aiohttp

from ..core.models import Candle, OrderBook, Symbol, Ticker, Trade
from .base import ExchangeAdapter, register

REST = {"spot": "https://api.binance.com/api/v3", "swap": "https://fapi.binance.com/fapi/v1"}
WS = {"spot": "wss://stream.binance.com:9443/ws/", "swap": "wss://fstream.binance.com/ws/"}
QUOTES = ("USDT", "USDC", "FDUSD", "BUSD", "BTC", "ETH", "BNB", "TRY", "EUR")
INTERVAL = {"1m": "1m", "3m": "3m", "5m": "5m", "15m": "15m", "30m": "30m", "1h": "1h", "2h": "2h",
            "4h": "4h", "6h": "6h", "12h": "12h", "1d": "1d", "1w": "1w", "1M": "1M"}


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


def parse_ticker(d: dict) -> Ticker:
    """兼容 REST 24hr 与 WS 24hrTicker（字段名不同）。"""
    if "e" in d:  # WS
        return Ticker(symbol=split_symbol(d["s"]), last=_f(d["c"]), open24h=_f(d["o"]),
                      high24h=_f(d["h"]), low24h=_f(d["l"]), vol24h=_f(d["v"]),
                      quote_vol24h=_f(d["q"]), bid=_f(d.get("b")), ask=_f(d.get("a")), ts=int(d["E"]))
    return Ticker(symbol=split_symbol(d["symbol"]), last=_f(d["lastPrice"]), open24h=_f(d["openPrice"]),
                  high24h=_f(d["highPrice"]), low24h=_f(d["lowPrice"]), vol24h=_f(d["volume"]),
                  quote_vol24h=_f(d["quoteVolume"]), bid=_f(d.get("bidPrice")),
                  ask=_f(d.get("askPrice")), ts=int(_f(d.get("closeTime"))))


def parse_candle(row: list) -> Candle:
    return Candle(ts=int(row[0]), open=_f(row[1]), high=_f(row[2]), low=_f(row[3]),
                  close=_f(row[4]), volume=_f(row[5]), confirmed=True)


def parse_ws_kline(d: dict) -> Candle:
    k = d["k"]
    return Candle(ts=int(k["t"]), open=_f(k["o"]), high=_f(k["h"]), low=_f(k["l"]),
                  close=_f(k["c"]), volume=_f(k["v"]), confirmed=bool(k["x"]))


@register
class BinanceAdapter(ExchangeAdapter):
    name = "binance"

    def __init__(self, proxy=None, market="spot"):
        super().__init__(proxy)
        self.market = market

    async def _get(self, market: str, path: str, params: dict | None = None):
        async with aiohttp.ClientSession() as s:
            async with s.get(REST[market] + path, params=params, proxy=self.proxy,
                             timeout=aiohttp.ClientTimeout(total=15)) as r:
                j = await r.json()
        if isinstance(j, dict) and "code" in j and "msg" in j:
            raise RuntimeError(tr('Binance 错误：{v0} {v1}', v0=j['code'], v1=j['msg']))
        return j

    async def fetch_symbols(self, market="spot"):
        j = await self._get(market, "/exchangeInfo")
        out = []
        for d in j["symbols"]:
            if d.get("status") not in ("TRADING", None):
                continue
            if market == "swap" and d.get("contractType") != "PERPETUAL":
                continue
            out.append(Symbol("binance", f"{d['baseAsset']}/{d['quoteAsset']}", d["symbol"],
                              d["baseAsset"], d["quoteAsset"], market))
        return out

    async def fetch_tickers(self, market="spot"):
        return [parse_ticker(d) for d in await self._get(market, "/ticker/24hr")]

    async def fetch_candles(self, symbol, period, limit=300, before=None):
        params = {"symbol": self.to_inst_id(symbol), "interval": INTERVAL[period],
                  "limit": str(min(limit, 1000))}
        if before:
            params["endTime"] = str(before - 1)
        rows = await self._get(self.market, "/klines", params)
        return sorted((parse_candle(r) for r in rows), key=lambda c: c.ts)

    @staticmethod
    def to_inst_id(symbol: str) -> str:
        return symbol.replace("/", "").replace("-", "")

    def stream_name(self, channel: str, symbol: str, period: str = "1m") -> str:
        s = self.to_inst_id(symbol).lower()
        return {"ticker": f"{s}@ticker", "trades": f"{s}@trade", "books": f"{s}@depth20@100ms",
                "candle": f"{s}@kline_{INTERVAL[period]}"}[channel]

    async def stream(self, channel, symbol, period="1m"):
        url = WS[self.market] + self.stream_name(channel, symbol, period)
        async with aiohttp.ClientSession() as s:
            async with s.ws_connect(url, proxy=self.proxy, heartbeat=20) as ws:
                async for msg in ws:
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        for obj in self.parse_ws(channel, msg.data, symbol):
                            yield obj

    def parse_ws(self, channel: str, text: str, symbol: str = "") -> list:
        j = json.loads(text)
        if channel == "ticker" and "e" in j:
            return [parse_ticker(j)]
        if channel == "candle" and "k" in j:
            return [parse_ws_kline(j)]
        if channel == "trades" and "p" in j:
            return [Trade(symbol=split_symbol(j["s"]), price=_f(j["p"]), size=_f(j["q"]),
                          side="sell" if j.get("m") else "buy", ts=int(j["T"]), trade_id=str(j.get("t", "")))]
        if channel == "books" and ("bids" in j or "b" in j):
            bids, asks = j.get("bids", j.get("b", [])), j.get("asks", j.get("a", []))
            return [OrderBook(symbol=symbol, bids=[(_f(p), _f(q)) for p, q in bids],
                              asks=[(_f(p), _f(q)) for p, q in asks], ts=int(j.get("E", 0)))]
        return []
