# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""资产估值价格源（F25q）：实时公共行情 → 回退 OKX → 回退本地缓存，60 秒缓存。"""
from __future__ import annotations

import time

import aiohttp

from .assets import STABLES

_TICKER_URLS = {
    "okx": ("https://www.okx.com/api/v5/market/tickers?instType=SPOT", "okx"),
    "binance": ("https://api.binance.com/api/v3/ticker/price", "binance"),
    "bybit": ("https://api.bybit.com/v5/market/tickers?category=spot", "bybit"),
    "bitget": ("https://api.bitget.com/api/v2/spot/market/tickers", "bitget"),
}
_cache: dict[str, tuple[float, dict]] = {}


def parse_tickers(exchange: str, data) -> dict[str, float]:
    """把各所的行情 JSON 解析为 {币种: USDT 价}。"""
    out: dict[str, float] = {}

    def put(sym: str, px):
        try:
            v = float(px)
        except (TypeError, ValueError):
            return
        if sym.endswith("USDT") and v > 0:
            out[sym[:-4].replace("-", "").replace("_", "")] = v

    if exchange == "okx":
        for t in (data or {}).get("data", []):
            put(str(t.get("instId", "")), t.get("last"))
    elif exchange == "binance":
        for t in data or []:
            put(str(t.get("symbol", "")), t.get("price"))
    elif exchange == "bybit":
        for t in ((data or {}).get("result") or {}).get("list", []):
            put(str(t.get("symbol", "")), t.get("lastPrice"))
    elif exchange == "bitget":
        for t in (data or {}).get("data", []):
            put(str(t.get("symbol", "")), t.get("lastPr"))
    return out


async def _fetch(exchange: str, proxy: str | None) -> dict[str, float]:
    url = _TICKER_URLS[exchange][0]
    async with aiohttp.ClientSession() as s:
        async with s.get(url, proxy=proxy or None, timeout=aiohttp.ClientTimeout(total=10)) as r:
            return parse_tickers(exchange, await r.json(content_type=None))


def _local_cache() -> dict[str, float]:
    try:
        from .ticker_cache import TickerCache
        tc = TickerCache().load("okx", "spot")
    except Exception:
        return {}
    out = {}
    for t in (tc[0] if tc else []):
        sym = str(getattr(t, "symbol", ""))
        if sym.endswith("USDT"):
            out[sym[:-4].replace("-", "")] = float(getattr(t, "last", 0) or 0)
    return out


async def load_prices(exchanges, proxy: str | None = None, fetch=None, local=None,
                      ttl: float = 60.0, now=None) -> dict[str, float]:
    """按账户所属交易所取价；失败回退 OKX，再回退本地缓存。fetch/local 便于测试注入。"""
    fetch = fetch or _fetch
    local = local or _local_cache
    now = now or time.time
    order: list[str] = []
    for ex in list(exchanges) + ["okx"]:
        if ex in _TICKER_URLS and ex not in order:
            order.append(ex)
    merged: dict[str, float] = {}
    for ex in order:
        hit = _cache.get(ex)
        if hit and now() - hit[0] < ttl:
            px = hit[1]
        else:
            try:
                px = await fetch(ex, proxy)
            except Exception:
                px = {}
            if px:
                _cache[ex] = (now(), px)
        for k, v in px.items():
            merged.setdefault(k, v)
    if not merged:
        merged = {k: v for k, v in local().items() if v > 0}
    for s in STABLES:
        merged[s] = 1.0
    return merged
