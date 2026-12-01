# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""Bitget v2 行情适配器（现货 + USDT-FUTURES 永续，公共接口）。"""
from __future__ import annotations
from ..i18n import tr

import asyncio
import json

import aiohttp

from ..core.models import Candle, OrderBook, Symbol, Ticker, Trade
from .base import ExchangeAdapter, register

REST = "https://api.bitget.com"
WS = "wss://ws.bitget.com/v2/ws/public"
PRODUCT = "USDT-FUTURES"
GRAN_SPOT = {"1m": "1min", "5m": "5min", "15m": "15min", "30m": "30min", "1h": "1h", "4h": "4h",
             "6h": "6h", "12h": "12h", "1d": "1day", "1w": "1week", "1M": "1M"}
GRAN_SWAP = {"1m": "1m", "3m": "3m", "5m": "5m", "15m": "15m", "30m": "30m", "1h": "1H", "2h": "2H",
             "4h": "4H", "6h": "6H", "12h": "12H", "1d": "1D", "1w": "1W", "1M": "1M"}
WS_CANDLE = {"1m": "candle1m", "5m": "candle5m", "15m": "candle15m", "30m": "candle30m", "1h": "candle1H",
             "4h": "candle4H", "6h": "candle6H", "12h": "candle12H", "1d": "candle1D", "1w": "candle1W",
             "3m": "candle3m", "2h": "candle2H", "1M": "candle1M"}
QUOTES = ("USDT", "USDC", "BTC", "ETH", "EUR")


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
    last = _f(d.get("lastPr"))
    open24 = _f(d.get("open24h")) or _f(d.get("open"))
    if not open24:
        chg = _f(d.get("change24h"))
        open24 = last / (1 + chg) if last and chg != -1 else 0.0
    return Ticker(symbol=split_symbol(d.get("symbol") or d.get("instId", "")), last=last, open24h=open24,
                  high24h=_f(d.get("high24h")), low24h=_f(d.get("low24h")),
                  vol24h=_f(d.get("baseVolume")), quote_vol24h=_f(d.get("quoteVolume") or d.get("usdtVolume")),
                  bid=_f(d.get("bidPr")), ask=_f(d.get("askPr")), ts=ts or int(_f(d.get("ts"))))


def parse_candle(row: list, confirmed: bool = True) -> Candle:
    return Candle(ts=int(_f(row[0])), open=_f(row[1]), high=_f(row[2]), low=_f(row[3]),
                  close=_f(row[4]), volume=_f(row[5]), confirmed=confirmed)


@register
class BitgetAdapter(ExchangeAdapter):
    name = "bitget"

    def __init__(self, proxy=None, market="spot"):
        super().__init__(proxy)
        self.market = market

    async def _get(self, path: str, params: dict):
        async with aiohttp.ClientSession() as s:
            async with s.get(REST + path, params=params, proxy=self.proxy,
                             timeout=aiohttp.ClientTimeout(total=15)) as r:
                j = await r.json()
        if j.get("code") != "00000":
            raise RuntimeError(tr('Bitget 错误：{v0} {v1}', v0=j.get('code'), v1=j.get('msg')))
        return j["data"]

    async def fetch_symbols(self, market="spot"):
        if market == "swap":
            rows = await self._get("/api/v2/mix/market/contracts", {"productType": PRODUCT})
            return [Symbol("bitget", f"{d['baseCoin']}/{d['quoteCoin']}", d["symbol"], d["baseCoin"],
                           d["quoteCoin"], "swap") for d in rows if d.get("symbolStatus", "normal") == "normal"]
        rows = await self._get("/api/v2/spot/public/symbols", {})
        return [Symbol("bitget", f"{d['baseCoin']}/{d['quoteCoin']}", d["symbol"], d["baseCoin"],
                       d["quoteCoin"], "spot") for d in rows if d.get("status") == "online"]

    async def fetch_tickers(self, market="spot"):
        if market == "swap":
            rows = await self._get("/api/v2/mix/market/tickers", {"productType": PRODUCT})
        else:
            rows = await self._get("/api/v2/spot/market/tickers", {})
        return [parse_ticker(d) for d in rows]

    async def fetch_candles(self, symbol, period, limit=300, before=None):
        sym = self.to_inst_id(symbol)
        if self.market == "swap":
            params = {"symbol": sym, "productType": PRODUCT, "granularity": GRAN_SWAP[period],
                      "limit": str(min(limit, 1000))}
            path = "/api/v2/mix/market/candles"
        else:
            if period not in GRAN_SPOT:
                raise ValueError(tr('Bitget 现货不支持周期 {v0}', v0=period))
            params = {"symbol": sym, "granularity": GRAN_SPOT[period], "limit": str(min(limit, 1000))}
            path = "/api/v2/spot/market/candles"
        if before:
            params["endTime"] = str(before - 1)
        rows = await self._get(path, params)
        return sorted((parse_candle(r) for r in rows), key=lambda c: c.ts)

    @staticmethod
    def to_inst_id(symbol: str) -> str:
        return symbol.replace("/", "").replace("-", "")

    def inst_type(self) -> str:
        return PRODUCT if self.market == "swap" else "SPOT"

    def sub_arg(self, channel: str, symbol: str, period: str = "1m") -> dict:
        ch = {"ticker": "ticker", "trades": "trade", "books": "books", "candle": WS_CANDLE[period]}[channel]
        return {"instType": self.inst_type(), "channel": ch, "instId": self.to_inst_id(symbol)}

    async def stream(self, channel, symbol, period="1m"):
        sub = {"op": "subscribe", "args": [self.sub_arg(channel, symbol, period)]}
        async with aiohttp.ClientSession() as s:
            async with s.ws_connect(WS, proxy=self.proxy) as ws:
                await ws.send_str(json.dumps(sub))
                while True:
                    try:
                        msg = await ws.receive(timeout=25)
                    except asyncio.TimeoutError:
                        await ws.send_str("ping")  # Bitget 要求 30s 内发送文本 ping
                        continue
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        for obj in self.parse_ws(channel, msg.data):
                            yield obj
                    elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                        return

    def parse_ws(self, channel: str, text: str) -> list:
        if text == "pong":
            return []
        j = json.loads(text)
        if "data" not in j or "arg" not in j:
            return []
        inst = j["arg"].get("instId", "")
        ts = int(_f(j.get("ts")))
        d = j["data"]
        if channel == "ticker":
            return [parse_ticker(x, ts) for x in d]
        if channel == "candle":
            return [parse_candle(r, confirmed=False) for r in d]
        if channel == "trades":
            return [Trade(symbol=split_symbol(inst), price=_f(t["price"]), size=_f(t["size"]),
                          side=str(t["side"]).lower(), ts=int(_f(t["ts"])), trade_id=str(t.get("tradeId", "")))
                    for t in d]
        if channel == "books":
            return [OrderBook(symbol=split_symbol(inst), bids=[(_f(r[0]), _f(r[1])) for r in x.get("bids", [])],
                              asks=[(_f(r[0]), _f(r[1])) for r in x.get("asks", [])],
                              ts=int(_f(x.get("ts"))) or ts, snapshot=j.get("action") == "snapshot")
                    for x in d]
        return []
