# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F23h：内置策略回测的数据与参数（纯逻辑）。K 线分页拉取（OKX 每页 300 根）。"""
from __future__ import annotations
from ..i18n import tr

from .ft_backtest import FtConfig, backtest_strategy

PERIODS = ["15m", "1h", "4h", "1d"]
PERIOD_MIN = {"15m": 15, "1h": 60, "4h": 240, "1d": 1440}
RANGES = [(tr("近 30 天"), 30), (tr("近 90 天"), 90), (tr("近 180 天"), 180), (tr("近 365 天"), 365)]
MAX_BARS = 3000


def bars_for(period: str, days: int) -> int:
    return max(60, min(MAX_BARS, int(days * 1440 / PERIOD_MIN.get(period, 240))))


async def fetch_history(adapter, symbol: str, period: str, bars: int) -> list:
    """向前分页拉取最近 bars 根 K 线，升序、去重。失败抛出异常由界面显示错误态。"""
    out: dict[int, object] = {}
    before = None
    while len(out) < bars:
        page = await adapter.fetch_candles(symbol, period, limit=300, before=before)
        if not page:
            break
        new = [c for c in page if c.ts not in out]
        if not new:
            break
        for c in new:
            out[c.ts] = c
        before = min(c.ts for c in page)
    cs = sorted(out.values(), key=lambda c: c.ts)
    return cs[-bars:]


def parse_cfg(invest: str, fee_pct: str, slip_pct: str, sl_pct: str, tp_pct: str) -> FtConfig:
    def f(s, name, lo=0.0, hi=None, allow_zero=True):
        try:
            v = float(s) if str(s).strip() else 0.0
        except ValueError as e:
            raise ValueError(tr('「{v0}」不是有效数字', v0=name)) from e
        if v < lo or (hi is not None and v > hi) or (not allow_zero and v == 0):
            raise ValueError(tr('「{v0}」超出范围', v0=name))
        return v
    return FtConfig(invest=f(invest, tr("本金"), 1e-9, None, False), fee=f(fee_pct, tr("手续费"), 0, 5) / 100,
                    slippage=f(slip_pct, tr("滑点"), 0, 5) / 100, stop_loss=f(sl_pct, tr("止损"), 0, 99) / 100,
                    take_profit=f(tp_pct, tr("止盈"), 0, 1000) / 100)


def markers_from_trades(trades: list[dict]):
    """回测交易 -> 信号标记事件（做多开仓=B，做空开仓=S；用于 signal_markers.build_markers）。"""
    from .strategy_signals import SignalEvent
    return [SignalEvent(t["open_i"], t["open_ts"], "open_long" if t["side"] > 0 else "open_short",
                        t["entry"]) for t in trades]


def run(key: str, df, cfg: FtConfig) -> dict:
    return backtest_strategy(key, df, cfg)
