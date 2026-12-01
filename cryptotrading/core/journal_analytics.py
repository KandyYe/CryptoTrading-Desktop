# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F24d：复盘统计。按维度分组统计、错误成本排行、计划执行率、评分与盈亏散点、权益曲线与回撤。

纯函数，输入为已平仓 Trade 列表与 {trade_key: ReviewNote}。
"""
from __future__ import annotations
from ..i18n import tr

import random
from dataclasses import dataclass
from datetime import datetime

from .journal import Trade
from .journal_review import DEFAULT_ERRORS, EMOTION_TAGS, REASON_TAGS, ReviewNote

BJ = __import__("zoneinfo").ZoneInfo("Asia/Shanghai")
WEEKDAYS = [tr("周一"), tr("周二"), tr("周三"), tr("周四"), tr("周五"), tr("周六"), tr("周日")]
DIMENSIONS = [("tag", tr("标签")), ("strategy", tr("策略")), ("source", tr("来源")), ("symbol", tr("币种")), ("direction", tr("方向")),
              ("weekday", tr("星期")), ("hour", tr("时段")), ("duration", tr("持仓时长"))]


@dataclass
class GroupRow:
    name: str
    count: int = 0
    wins: int = 0
    win_rate: float = 0.0
    payoff: float | None = None
    expectancy: float = 0.0
    total_pnl: float = 0.0


def _closed(trades):
    return [t for t in trades if t.closed]


def duration_bucket(ms: int) -> str:
    h = ms / 3_600_000
    if h < 1:
        return tr("1小时内")
    if h < 4:
        return tr("1-4小时")
    if h < 24:
        return tr("4-24小时")
    if h < 72:
        return tr("1-3天")
    return tr("3天以上")


DURATION_ORDER = [tr("1小时内"), tr("1-4小时"), tr("4-24小时"), tr("1-3天"), tr("3天以上")]


def hour_bucket(ts: int) -> str:
    h = datetime.fromtimestamp(ts / 1000, BJ).hour
    a = h // 4 * 4
    return tr('{v0:02d}-{v1:02d}时', v0=a, v1=a + 4)


def keys_for(t: Trade, dim: str, notes: dict, reviews: dict | None = None) -> list[str]:
    if dim == "tag":
        tags = set((reviews or {}).get(t.key, (False, []))[1])
        n = notes.get(t.key)
        if n:
            tags |= set(n.reasons)
        return sorted(tags) or [tr("未标记")]
    if dim == "strategy":
        return [t.strategy or tr("手动")]
    if dim == "source":
        return [t.source or tr("未知")]
    if dim == "symbol":
        return [t.symbol]
    if dim == "direction":
        return [tr("多") if t.direction == "long" else tr("空")]
    if dim == "weekday":
        return [WEEKDAYS[datetime.fromtimestamp(t.open_ts / 1000, BJ).weekday()]]
    if dim == "hour":
        return [hour_bucket(t.open_ts)]
    if dim == "duration":
        return [duration_bucket(t.duration_ms)]
    raise ValueError(dim)


def _row(name: str, pn: list[float]) -> GroupRow:
    wins = [x for x in pn if x > 0]
    losses = [x for x in pn if x < 0]
    r = GroupRow(name, len(pn), len(wins), len(wins) / len(pn) * 100 if pn else 0.0,
                 None, sum(pn) / len(pn) if pn else 0.0, sum(pn))
    if wins and losses:
        r.payoff = (sum(wins) / len(wins)) / (-sum(losses) / len(losses))
    return r


def group_stats(trades: list[Trade], dim: str, notes: dict | None = None, reviews: dict | None = None) -> list[GroupRow]:
    notes = notes or {}
    g: dict[str, list[float]] = {}
    for t in _closed(trades):
        for k in keys_for(t, dim, notes, reviews):
            g.setdefault(k, []).append(t.net_pnl)
    rows = [_row(k, v) for k, v in g.items()]
    if dim == "weekday":
        rows.sort(key=lambda r: WEEKDAYS.index(r.name))
    elif dim == "duration":
        rows.sort(key=lambda r: DURATION_ORDER.index(r.name))
    elif dim == "hour":
        rows.sort(key=lambda r: r.name)
    else:
        rows.sort(key=lambda r: r.total_pnl, reverse=True)
    return rows


@dataclass
class ErrorCost:
    name: str
    count: int
    total_pnl: float   # 含该错误的交易盈亏合计
    loss: float        # 其中亏损合计（<=0）
    avg_pnl: float


def error_costs(trades: list[Trade], notes: dict) -> list[ErrorCost]:
    g: dict[str, list[float]] = {}
    for t in _closed(trades):
        n = notes.get(t.key)
        for e in (n.errors if n else []):
            g.setdefault(e, []).append(t.net_pnl)
    out = [ErrorCost(k, len(v), sum(v), sum(x for x in v if x < 0), sum(v) / len(v)) for k, v in g.items()]
    out.sort(key=lambda e: (e.loss, e.total_pnl))   # 亏得最多的排前
    return out


@dataclass
class PlanExec:
    followed: int = 0
    broke: int = 0
    unknown: int = 0
    followed_pnl: float = 0.0
    broke_pnl: float = 0.0
    followed_win: float = 0.0
    broke_win: float = 0.0

    @property
    def rate(self) -> float:
        n = self.followed + self.broke
        return self.followed / n * 100 if n else 0.0


def plan_execution(trades: list[Trade], notes: dict) -> PlanExec:
    p = PlanExec()
    fw = bw = 0
    for t in _closed(trades):
        n = notes.get(t.key)
        v = n.followed_plan if n else -1
        if v == 1:
            p.followed += 1; p.followed_pnl += t.net_pnl; fw += t.net_pnl > 0
        elif v == 0:
            p.broke += 1; p.broke_pnl += t.net_pnl; bw += t.net_pnl > 0
        else:
            p.unknown += 1
    p.followed_win = fw / p.followed * 100 if p.followed else 0.0
    p.broke_win = bw / p.broke * 100 if p.broke else 0.0
    return p


def score_points(trades: list[Trade], notes: dict, field: str = "exec_score") -> list[tuple[int, float]]:
    """(评分 1-5, 净盈亏)；未评分的不计。"""
    out = []
    for t in _closed(trades):
        n = notes.get(t.key)
        s = getattr(n, field, 0) if n else 0
        if s:
            out.append((s, t.net_pnl))
    return out


def score_correlation(points: list[tuple[int, float]]) -> float | None:
    if len(points) < 3:
        return None
    xs = [p[0] for p in points]; ys = [p[1] for p in points]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sx = sum((x - mx) ** 2 for x in xs); sy = sum((y - my) ** 2 for y in ys)
    if sx == 0 or sy == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy) ** 0.5


def equity_curve(trades: list[Trade]) -> tuple[list[int], list[float], list[float]]:
    """按平仓时间累计净盈亏：(时间 ms, 权益, 回撤<=0)。"""
    ts, eq, dd = [], [], []
    cur = peak = 0.0
    for t in sorted(_closed(trades), key=lambda x: x.close_ts):
        cur += t.net_pnl
        peak = max(peak, cur)
        ts.append(t.close_ts); eq.append(cur); dd.append(cur - peak)
    return ts, eq, dd


def demo_notes(trades: list[Trade], seed: int = 11) -> dict:
    """演示模式下为交易生成确定性的复盘笔记（评分与盈亏正相关、亏损多带错误）。"""
    rnd = random.Random(seed)
    out = {}
    for t in _closed(trades):
        win = t.net_pnl > 0
        followed = rnd.random() < (0.8 if win else 0.4)
        errs = [] if win and rnd.random() < 0.85 else rnd.sample(DEFAULT_ERRORS, rnd.choice([1, 1, 2]))
        out[t.key] = ReviewNote(
            reasons=[rnd.choice(REASON_TAGS)], followed_plan=1 if followed else 0,
            exec_score=min(5, max(1, (4 if followed else 2) + rnd.choice([-1, 0, 1]))),
            result_score=min(5, max(1, (4 if win else 2) + rnd.choice([-1, 0, 1]))),
            emotions=[rnd.choice(EMOTION_TAGS)], errors=errs)
    return out
