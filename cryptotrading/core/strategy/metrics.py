# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""回测绩效指标（F22a1）：夏普/索提诺/卡玛/最大回撤/盈亏比/连续亏损/平均持仓。纯函数，便于用已知序列校验。

约定：加密市场 24×7，年化周期数 = 365 天 / K 线周期；无风险利率 0；收益率为相邻权益的简单收益。
"""
from __future__ import annotations

import math

import numpy as np


def bar_ms(ts: list[int]) -> float:
    """K 线周期（毫秒，取相邻时间差中位数）；不足两根返回 0。"""
    if len(ts) < 2:
        return 0.0
    return float(np.median(np.diff(np.asarray(ts, float))))


def periods_per_year(interval_ms: float) -> float:
    return 365 * 86400000.0 / interval_ms if interval_ms > 0 else 365.0


def returns(eq) -> np.ndarray:
    a = np.asarray(eq, float)
    if len(a) < 2:
        return np.zeros(0)
    prev = a[:-1]
    return np.divide(a[1:] - prev, prev, out=np.zeros(len(prev)), where=prev != 0)


def sharpe(eq, ppy: float) -> float:
    r = returns(eq)
    if len(r) < 2:
        return 0.0
    sd = float(np.std(r, ddof=1))
    return float(np.mean(r) / sd * math.sqrt(ppy)) if sd > 1e-15 else 0.0


def sortino(eq, ppy: float) -> float:
    r = returns(eq)
    if len(r) < 2:
        return 0.0
    dd = math.sqrt(float(np.mean(np.minimum(r, 0.0) ** 2)))
    return float(np.mean(r) / dd * math.sqrt(ppy)) if dd > 1e-15 else 0.0


def max_drawdown(eq) -> tuple[float, float]:
    """返回 (最大回撤金额, 最大回撤比例)，比例基于回撤发生前的峰值。"""
    peak, best_abs, best_pct = -math.inf, 0.0, 0.0
    for v in eq:
        peak = max(peak, v)
        d = peak - v
        if d > best_abs:
            best_abs = d
        if peak > 0:
            best_pct = max(best_pct, d / peak)
    return best_abs, best_pct


def annual_return(final: float, invest: float, days: float) -> float:
    """年化收益；期限不足 7 天或结果异常（溢出/超过 1e6 倍）返回 nan（界面显示“—”）。"""
    if invest <= 0 or days < 7:
        return float("nan")
    if final <= 0:
        return -1.0
    try:
        v = (final / invest) ** (365.0 / days) - 1
    except OverflowError:
        return float("nan")
    return v if math.isfinite(v) and v < 1e6 else float("nan")


def max_consecutive_losses(pnls: list[float]) -> int:
    best = cur = 0
    for p in pnls:
        cur = cur + 1 if p < 0 else 0
        best = max(best, cur)
    return best


def profit_factor(pnls: list[float]) -> float | None:
    """总盈利 / 总亏损绝对值；无亏损返回 None（展示为“--”）。"""
    loss = -sum(p for p in pnls if p < 0)
    win = sum(p for p in pnls if p > 0)
    return win / loss if loss > 0 else None


def detail_metrics(eq, invest: float, days: float, trades: list[dict], interval_ms: float, fees: float) -> dict:
    ppy = periods_per_year(interval_ms)
    final = float(eq[-1]) if len(eq) else invest
    dd_abs, dd_pct = max_drawdown(eq)
    ann = annual_return(final, invest, days)
    pnls = [t.get("pnl", t["pnl_pct"]) for t in trades]
    holds = [(t["close_i"] - t["open_i"]) * interval_ms / 3.6e6 for t in trades]
    return {
        "invest": invest, "final": final, "pnl": final - invest, "pnl_pct": final / invest - 1 if invest else 0.0,
        "annual": ann, "mdd_abs": dd_abs, "mdd_pct": dd_pct, "sharpe": sharpe(eq, ppy), "sortino": sortino(eq, ppy),
        "calmar": ann / dd_pct if dd_pct > 1e-12 and math.isfinite(ann) else None,
        "profit_factor": profit_factor(pnls), "avg_hold_h": float(np.mean(holds)) if holds else 0.0,
        "max_consec_loss": max_consecutive_losses(pnls), "fees": fees, "interval_ms": interval_ms,
    }
