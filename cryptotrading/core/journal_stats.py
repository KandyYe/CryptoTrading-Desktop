# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""复盘页数据处理（F24b）：筛选、概览统计、盈亏日历、演示数据。纯函数，无 Qt 依赖。"""
from __future__ import annotations
from ..i18n import tr

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .journal import Fill, Trade

BJ = timezone(timedelta(hours=8))
SOURCE_NAMES = {"exchange": tr("交易所"), "chart": tr("看盘下单"), "multi": tr("多账户"), "bot": tr("机器人"), "dca": "DCA",
                "grid": tr("网格"), "csv": "CSV", "manual": tr("手工")}


@dataclass
class Filters:
    start_ts: int = 0            # ms，0 不限
    end_ts: int = 0
    account: str = ""
    exchange: str = ""
    symbol: str = ""             # 子串匹配，不分大小写
    direction: str = ""          # long / short
    source: str = ""
    strategy: str = ""
    pnl: str = ""                # win / loss
    status: str = ""             # pending / done
    tag: str = ""
    day: str = ""                # YYYY-MM-DD（盈亏日历点选，按平仓日）


def day_of(ts: int) -> str:
    return datetime.fromtimestamp(ts / 1000, BJ).strftime("%Y-%m-%d")


def filter_trades(trades: list[Trade], f: Filters, reviews: dict | None = None) -> list[Trade]:
    reviews = reviews or {}
    out = []
    for t in trades:
        ref = t.close_ts or t.open_ts
        rv, tags = reviews.get(t.key, (False, []))
        if f.start_ts and ref < f.start_ts or f.end_ts and ref > f.end_ts:
            continue
        if f.account and t.account != f.account or f.exchange and t.exchange != f.exchange:
            continue
        if f.symbol and f.symbol.lower() not in t.symbol.lower():
            continue
        if f.direction and t.direction != f.direction or f.source and t.source != f.source:
            continue
        if f.strategy and t.strategy != f.strategy:
            continue
        if f.pnl == "win" and t.net_pnl <= 0 or f.pnl == "loss" and t.net_pnl >= 0:
            continue
        if f.status == "pending" and rv or f.status == "done" and not rv:
            continue
        if f.tag and f.tag not in tags:
            continue
        if f.day and day_of(ref) != f.day:
            continue
        out.append(t)
    return out


@dataclass
class Summary:
    count: int = 0
    wins: int = 0
    total_pnl: float = 0.0
    win_rate: float = 0.0
    profit_factor: float | None = None   # 总盈利 / 总亏损
    payoff: float | None = None          # 平均盈 / 平均亏（盈亏比）
    expectancy: float = 0.0
    max_drawdown: float = 0.0
    pending: int = 0


def summarize(trades: list[Trade], reviews: dict | None = None) -> Summary:
    reviews = reviews or {}
    closed = sorted([t for t in trades if t.closed], key=lambda t: t.close_ts)
    s = Summary(count=len(closed))
    s.pending = sum(1 for t in closed if not reviews.get(t.key, (False, []))[0])
    if not closed:
        return s
    pn = [t.net_pnl for t in closed]
    wins = [x for x in pn if x > 0]
    losses = [x for x in pn if x < 0]
    s.wins, s.total_pnl = len(wins), sum(pn)
    s.win_rate = len(wins) / len(pn) * 100
    s.expectancy = s.total_pnl / len(pn)
    if losses:
        s.profit_factor = sum(wins) / -sum(losses)
        if wins:
            s.payoff = (sum(wins) / len(wins)) / (-sum(losses) / len(losses))
    eq = peak = dd = 0.0
    for x in pn:
        eq += x
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    s.max_drawdown = dd
    return s


def pnl_by_day(trades: list[Trade]) -> dict[str, float]:
    out: dict[str, float] = {}
    for t in trades:
        if t.closed:
            d = day_of(t.close_ts)
            out[d] = out.get(d, 0.0) + t.net_pnl
    return out


def month_grid(year: int, month: int) -> list[list[str | None]]:
    """周一开头的月历，每周 7 格，None 为空格。"""
    import calendar
    return [[f"{year:04d}-{month:02d}-{d:02d}" if d else None for d in wk]
            for wk in calendar.Calendar(0).monthdayscalendar(year, month)]


def option_values(trades: list[Trade]) -> dict[str, list[str]]:
    return {"account": sorted({t.account for t in trades}), "exchange": sorted({t.exchange for t in trades}),
            "source": sorted({t.source for t in trades if t.source}),
            "strategy": sorted({t.strategy for t in trades if t.strategy})}


def demo_fills(now_ms: int | None = None, n: int = 60, seed: int = 7) -> list[Fill]:
    """演示成交：近 60 天、4 个币种、多种来源与策略，可复现。"""
    rnd = random.Random(seed)
    now = now_ms or int(datetime.now(tz=timezone.utc).timestamp() * 1000)
    base = {"BTC-USDT": 90000, "ETH-USDT": 3100, "SOL-USDT": 150, "DOGE-USDT": 0.18}
    srcs = [("exchange", ""), ("chart", ""), ("bot", "Lux_DonchianMABands"), ("bot", "BC_VFI"), ("multi", "")]
    out: list[Fill] = []
    for i in range(n):
        sym = rnd.choice(list(base))
        src, strat = rnd.choice(srcs)
        long = rnd.random() < 0.6
        t0 = now - int(rnd.uniform(0.2, 60) * 86400_000)
        px = base[sym] * rnd.uniform(0.9, 1.1)
        move = rnd.gauss(0.004, 0.03)
        qty = round(rnd.uniform(0.2, 2) * (1 if px > 1000 else 10 if px > 10 else 1000), 3)
        ex = "okx" if i % 3 else "binance"
        acc = tr("OKX模拟盘") if ex == "okx" else tr("Binance测试网")
        exit_px = px * (1 + move * (1 if long else -1))
        hold = int(rnd.uniform(0.1, 3) * 86400_000)
        sd, ed = ("buy", "sell") if long else ("sell", "buy")
        out.append(Fill(acc, ex, sym, sd, qty, px, t0, px * qty * 0.0005, 0.0, "swap", src, strat, f"d{i}o"))
        out.append(Fill(acc, ex, sym, ed, qty, exit_px, t0 + hold, exit_px * qty * 0.0005, 0.0, "swap", src, strat, f"d{i}c"))
    return out
