# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""合约数据：资金费率 / 持仓量 / 多空比（三所公共接口，无需 API Key）。"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import aiohttp

Series = list  # [(ts_ms, value)]


@dataclass
class DerivData:
    exchange: str
    symbol: str
    funding_rate: float = 0.0
    funding_hist: Series = field(default_factory=list)
    oi_hist: Series = field(default_factory=list)
    ls_hist: Series = field(default_factory=list)


def _f(x, d=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def base_of(symbol: str) -> str:
    return symbol.replace("-", "/").split("/")[0]


# ---- 解析纯函数 ----
def parse_okx(funding, fhist, oi, ls) -> DerivData:
    d = DerivData("okx", "")
    d.funding_rate = _f((funding.get("data") or [{}])[0].get("fundingRate"))
    d.funding_hist = sorted((int(_f(r["fundingTime"])), _f(r["fundingRate"])) for r in fhist.get("data", []))
    d.oi_hist = sorted((int(_f(r[0])), _f(r[1])) for r in oi.get("data", []))
    d.ls_hist = sorted((int(_f(r[0])), _f(r[1])) for r in ls.get("data", []))
    return d


def parse_binance(prem, fhist, oihist, ls) -> DerivData:
    d = DerivData("binance", "")
    d.funding_rate = _f(prem.get("lastFundingRate"))
    d.funding_hist = [(int(r["fundingTime"]), _f(r["fundingRate"])) for r in fhist]
    d.oi_hist = [(int(r["timestamp"]), _f(r["sumOpenInterest"])) for r in oihist]
    d.ls_hist = [(int(r["timestamp"]), _f(r["longShortRatio"])) for r in ls]
    return d


def parse_bybit(tick, fhist, oi, ls) -> DerivData:
    d = DerivData("bybit", "")
    lst = tick.get("result", {}).get("list") or [{}]
    d.funding_rate = _f(lst[0].get("fundingRate"))
    d.funding_hist = sorted((int(_f(r["fundingRateTimestamp"])), _f(r["fundingRate"]))
                            for r in fhist.get("result", {}).get("list", []))
    d.oi_hist = sorted((int(_f(r["timestamp"])), _f(r["openInterest"]))
                       for r in oi.get("result", {}).get("list", []))
    d.ls_hist = sorted((int(_f(r["timestamp"])),
                        _f(r["buyRatio"]) / _f(r["sellRatio"], 1.0) if _f(r["sellRatio"]) else 0.0)
                       for r in ls.get("result", {}).get("list", []))
    return d


def parse_bitget(cur, fhist, oi) -> DerivData:
    d = DerivData("bitget", "")
    c = cur.get("data") or [{}]
    d.funding_rate = _f((c[0] if c else {}).get("fundingRate"))
    d.funding_hist = sorted((int(_f(r["fundingTime"])), _f(r["fundingRate"])) for r in fhist.get("data") or [])
    lst = ((oi.get("data") or {}).get("openInterestList")) or []
    ts = int(_f((oi.get("data") or {}).get("ts")))
    d.oi_hist = [(ts, _f(lst[0].get("size")))] if lst else []  # Bitget 无持仓量历史，仅当前值
    return d


async def _get(sess, url, **params):
    async with sess.get(url, params=params, timeout=aiohttp.ClientTimeout(total=15)) as r:
        return await r.json()


async def fetch_derivatives(exchange: str, symbol: str, proxy: str | None = None,
                            period: str = "1h") -> DerivData:
    """symbol 形如 BTC/USDT；统一取 USDT 永续。"""
    base = base_of(symbol)
    async with aiohttp.ClientSession() as s:
        async def g(url, **p):
            async with s.get(url, params=p, proxy=proxy or None,
                             timeout=aiohttp.ClientTimeout(total=15)) as r:
                return await r.json()
        if exchange == "okx":
            inst = f"{base}-USDT-SWAP"
            o = "https://www.okx.com/api/v5"
            d = parse_okx(
                await g(f"{o}/public/funding-rate", instId=inst),
                await g(f"{o}/public/funding-rate-history", instId=inst, limit=50),
                await g(f"{o}/rubik/stat/contracts/open-interest-volume", ccy=base, period=period.upper()),
                await g(f"{o}/rubik/stat/contracts/long-short-account-ratio", ccy=base, period=period.upper()))
        elif exchange == "binance":
            sym = f"{base}USDT"
            b = "https://fapi.binance.com"
            d = parse_binance(
                await g(f"{b}/fapi/v1/premiumIndex", symbol=sym),
                await g(f"{b}/fapi/v1/fundingRate", symbol=sym, limit=50),
                await g(f"{b}/futures/data/openInterestHist", symbol=sym, period=period, limit=48),
                await g(f"{b}/futures/data/globalLongShortAccountRatio", symbol=sym, period=period, limit=48))
        elif exchange == "bitget":
            sym = f"{base}USDT"
            t = "https://api.bitget.com/api/v2/mix/market"
            d = parse_bitget(
                await g(f"{t}/current-fund-rate", symbol=sym, productType="USDT-FUTURES"),
                await g(f"{t}/history-fund-rate", symbol=sym, productType="USDT-FUTURES", pageSize=50),
                await g(f"{t}/open-interest", symbol=sym, productType="USDT-FUTURES"))
        else:
            sym = f"{base}USDT"
            y = "https://api.bybit.com/v5/market"
            d = parse_bybit(
                await g(f"{y}/tickers", category="linear", symbol=sym),
                await g(f"{y}/funding/history", category="linear", symbol=sym, limit=50),
                await g(f"{y}/open-interest", category="linear", symbol=sym, intervalTime=period, limit=48),
                await g(f"{y}/account-ratio", category="linear", symbol=sym, period=period, limit=48))
    d.exchange, d.symbol = exchange, symbol
    return d


def demo_derivatives(exchange: str, symbol: str) -> DerivData:
    now = 1731200000000
    hour = 3600_000
    d = DerivData(exchange, symbol, funding_rate=0.0001)
    d.funding_hist = [(now - (50 - i) * 8 * hour, 0.0001 + 0.00008 * math.sin(i / 3.0)) for i in range(50)]
    d.oi_hist = [(now - (48 - i) * hour, 82000 + 2500 * math.sin(i / 5.0) + i * 40) for i in range(48)]
    d.ls_hist = [(now - (48 - i) * hour, 1.25 + 0.25 * math.sin(i / 4.0)) for i in range(48)]
    return d
