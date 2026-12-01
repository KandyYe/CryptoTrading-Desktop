# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""OKX 行情适配器（公共接口，无需 API Key）。"""
from __future__ import annotations
from ..i18n import tr

import json

import aiohttp

from ..core.models import Candle, OrderBook, Symbol, Ticker, Trade
from .base import ExchangeAdapter, register

REST = "https://www.okx.com"
WS_PUBLIC = "wss://ws.okx.com/ws/v5/public"
WS_BUSINESS = "wss://ws.okx.com/ws/v5/business"
BAR = {"1m": "1m", "3m": "3m", "5m": "5m", "15m": "15m", "30m": "30m", "1h": "1H",
       "2h": "2H", "4h": "4H", "6h": "6H", "12h": "12H", "1d": "1D", "1w": "1W", "1M": "1M"}


def _f(x, d=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def parse_ticker(d: dict) -> Ticker:
    return Ticker(symbol=d["instId"].replace("-", "/"), last=_f(d.get("last")),
                  open24h=_f(d.get("open24h")), high24h=_f(d.get("high24h")),
                  low24h=_f(d.get("low24h")), vol24h=_f(d.get("vol24h")),
                  quote_vol24h=_f(d.get("volCcy24h")), bid=_f(d.get("bidPx")),
                  ask=_f(d.get("askPx")), ts=int(_f(d.get("ts"))))


def parse_candle(row: list) -> Candle:
    return Candle(ts=int(row[0]), open=_f(row[1]), high=_f(row[2]), low=_f(row[3]),
                  close=_f(row[4]), volume=_f(row[5]),
                  confirmed=(row[8] == "1") if len(row) > 8 else True)


def parse_trade(d: dict) -> Trade:
    return Trade(symbol=d["instId"].replace("-", "/"), price=_f(d["px"]), size=_f(d["sz"]),
                 side=d["side"], ts=int(d["ts"]), trade_id=d.get("tradeId", ""))


def parse_book(arg: dict, d: dict, action: str = "snapshot") -> OrderBook:
    lv = lambda rows: [(_f(r[0]), _f(r[1])) for r in rows]
    return OrderBook(symbol=arg["instId"].replace("-", "/"), bids=lv(d.get("bids", [])),
                     asks=lv(d.get("asks", [])), ts=int(_f(d.get("ts"))),
                     snapshot=(action != "update"))


@register
class OkxAdapter(ExchangeAdapter):
    name = "okx"

    async def _get(self, path: str, params: dict) -> list:
        async with aiohttp.ClientSession() as s:
            async with s.get(REST + path, params=params, proxy=self.proxy,
                             timeout=aiohttp.ClientTimeout(total=15)) as r:
                j = await r.json()
        if j.get("code") != "0":
            raise RuntimeError(tr('OKX 错误：{v0} {v1}', v0=j.get('code'), v1=j.get('msg')))
        return j["data"]

    @staticmethod
    def _inst_type(market: str) -> str:
        return "SWAP" if market == "swap" else "SPOT"

    async def fetch_symbols(self, market="spot"):
        data = await self._get("/api/v5/public/instruments", {"instType": self._inst_type(market)})
        out = []
        for d in data:
            if d.get("state") != "live":
                continue
            base, quote = d.get("baseCcy") or d["instId"].split("-")[0], d.get("quoteCcy") or d["instId"].split("-")[1]
            out.append(Symbol("okx", f"{base}/{quote}", d["instId"], base, quote, market))
        return out

    async def fetch_tickers(self, market="spot"):
        data = await self._get("/api/v5/market/tickers", {"instType": self._inst_type(market)})
        return [parse_ticker(d) for d in data]

    async def fetch_candles(self, symbol, period, limit=300, before=None):
        """返回按时间升序的K线；before 为毫秒时间戳，取其之前的历史。"""
        params = {"instId": self.to_inst_id(symbol), "bar": BAR[period], "limit": str(min(limit, 300))}
        if before:
            params["after"] = str(before)
        path = "/api/v5/market/history-candles" if before else "/api/v5/market/candles"
        rows = await self._get(path, params)
        return sorted((parse_candle(r) for r in rows), key=lambda c: c.ts)

    async def stream(self, channel, symbol, period="1m"):
        """channel: ticker / candle / trades / books。产出解析后的模型对象。"""
        inst = self.to_inst_id(symbol)
        ch = {"ticker": "tickers", "trades": "trades", "books": "books"}.get(channel)
        if channel == "candle":
            ch, url = "candle" + BAR[period], WS_BUSINESS
        else:
            url = WS_PUBLIC
        sub = {"op": "subscribe", "args": [{"channel": ch, "instId": inst}]}
        async with aiohttp.ClientSession() as s:
            async with s.ws_connect(url, proxy=self.proxy, heartbeat=20) as ws:
                await ws.send_str(json.dumps(sub))
                async for msg in ws:
                    if msg.type != aiohttp.WSMsgType.TEXT:
                        continue
                    for obj in self.parse_ws(channel, msg.data):
                        yield obj

    def parse_ws(self, channel: str, text: str) -> list:
        j = json.loads(text)
        if "data" not in j:
            return []
        arg = j["arg"]
        if channel == "ticker":
            return [parse_ticker(d) for d in j["data"]]
        if channel == "candle":
            return [parse_candle(r) for r in j["data"]]
        if channel == "trades":
            return [parse_trade(d) for d in j["data"]]
        if channel == "books":
            return [parse_book(arg, d, j.get("action", "snapshot")) for d in j["data"]]
        return []
