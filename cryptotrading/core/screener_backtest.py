# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""选币方案回看（F22d）：把方案放到历史日线上逐日回放，统计入选后 1/3/7 天的平均涨跌与胜率。

口径（务必随结果展示）：
- 只用本地已获取的日线回放：所有 K 线条件的周期统一按 1d；行情条件由当日日线推算（24h 涨跌=当日收盘/前收，
  成交额=成交量×收盘价，振幅=(高-低)/低）；合约类条件（资金费率/持仓量/多空比）无历史数据，回放时忽略并提示。
- 同一币连续多日满足只记第一天（新入选），避免重复计数；买入价=入选当日收盘价，不含手续费与滑点。
- 基准 = 回放范围内所有币所有日期的同期平均涨跌。回测与历史收益不代表实盘结果。
"""
from __future__ import annotations
from ..i18n import tr

import statistics
from dataclasses import dataclass, field, replace
from types import SimpleNamespace as NS

from . import screener as S

HORIZONS = (1, 3, 7)
NOTE = tr("回测与历史收益不代表实盘结果；按日线口径回放，未计手续费与滑点")


@dataclass
class BacktestResult:
    scheme: str
    symbols: int
    days: int
    signals: int = 0
    stats: dict[int, dict] = field(default_factory=dict)        # h -> {n, avg, win, median}
    baseline: dict[int, float] = field(default_factory=dict)    # h -> 基准平均涨跌%
    dropped: list[str] = field(default_factory=list)            # 被忽略的条件
    events: list[tuple] = field(default_factory=list)           # (symbol, ts, {h: ret%})
    note: str = NOTE


def _daily_conditions(scheme: S.Scheme) -> tuple[list[S.Condition], list[str]]:
    keep, dropped = [], []
    for c in scheme.conditions:
        if S.field_kind(c.field) == "contract":
            dropped.append(c.label())
        else:
            keep.append(replace(c, period="1d"))
    return keep, dropped


def _evaluate_day(conds: list[S.Condition], logic: str, min_qvol: float, candles, i: int) -> bool:
    cur, prev = candles[i], candles[i - 1]
    if cur.volume * cur.close < min_qvol:
        return False
    t = NS(last=cur.close, open24h=prev.close, high24h=cur.high, low24h=cur.low, quote_vol24h=cur.volume * cur.close,
           change_pct=(cur.close / prev.close - 1) * 100 if prev.close else 0.0)
    window = candles[: i + 1]
    results = []
    for c in conds:
        kind = S.field_kind(c.field)
        val = S.ticker_value(c.field, t) if kind == "ticker" else S.kline_value(c, window)
        results.append(S.compare(val, c))
    return S.combine(results, conds, logic)[0]


def replay(scheme: S.Scheme, series: dict[str, list], horizons=HORIZONS, warmup: int = 60, max_days: int = 180) -> BacktestResult:
    """series: {symbol: 日线升序}。只在 [len-max_days, len-1] 范围内取入选日；未来不足 h 天的不计入该 h。"""
    conds, dropped = _daily_conditions(scheme)
    res = BacktestResult(scheme.name, len(series), max_days, dropped=dropped)
    if not conds:
        return res
    rets: dict[int, list[float]] = {h: [] for h in horizons}
    base: dict[int, list[float]] = {h: [] for h in horizons}
    for sym, cs in series.items():
        n = len(cs)
        start = max(warmup, n - max_days)
        was = False
        for i in range(start, n):
            for h in horizons:                                   # 基准：该币每一天的 h 日后涨跌
                if i + h < n and cs[i].close:
                    base[h].append((cs[i + h].close / cs[i].close - 1) * 100)
            hit = _evaluate_day(conds, scheme.logic, scheme.min_qvol, cs, i)
            if hit and not was:
                fr = {h: (cs[i + h].close / cs[i].close - 1) * 100 for h in horizons if i + h < n and cs[i].close}
                res.events.append((sym, cs[i].ts, fr))
                for h, r in fr.items():
                    rets[h].append(r)
            was = hit
    res.signals = len(res.events)
    for h in horizons:
        r = rets[h]
        res.stats[h] = {"n": len(r), "avg": sum(r) / len(r) if r else None,
                        "win": sum(x > 0 for x in r) / len(r) * 100 if r else None,
                        "median": statistics.median(r) if r else None}
        res.baseline[h] = sum(base[h]) / len(base[h]) if base[h] else None
    return res


async def run_backtest(scheme: S.Scheme, tickers, get_candles, universe: int = 30, days: int = 180, progress=None,
                       concurrency: int = 4) -> BacktestResult:
    """取成交额前 universe 个币的日线（300 根）后回放；回放计算放到线程里，不卡界面。"""
    import asyncio
    pool = S.prefilter(tickers, replace(scheme, conditions=[], min_qvol=scheme.min_qvol), universe)
    sem = asyncio.Semaphore(concurrency)
    series: dict[str, list] = {}
    done = 0

    async def one(t):
        nonlocal done
        try:
            async with sem:
                series[t.symbol] = await get_candles(t.symbol, "1d", 300)
        except Exception:  # noqa: BLE001
            pass
        done += 1
        if progress:
            progress(done, len(pool), t.symbol)

    await asyncio.gather(*(one(t) for t in pool))
    return await asyncio.to_thread(replay, scheme, series, HORIZONS, 60, days)
