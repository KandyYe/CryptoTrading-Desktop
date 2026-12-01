# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F25o：单笔复盘的真实 K 线加载——开仓前 30 根到平仓后 20 根，走交易所公共行情（按时间回溯分页）。"""
from __future__ import annotations

from .datahub import PERIOD_MS

PRE, POST, MAX_PAGES = 30, 20, 12


def window(open_ts: int, close_ts: int, period: str) -> tuple[int, int]:
    p = PERIOD_MS[period]
    return open_ts - PRE * p, (close_ts or open_ts) + POST * p


async def fetch_trade_candles(adapter, symbol: str, period: str, open_ts: int, close_ts: int) -> list:
    """adapter.fetch_candles(symbol, period, limit, before)；before 取其之前的历史。"""
    start, end = window(open_ts, close_ts, period)
    got: dict[int, object] = {}
    before = end
    for _ in range(MAX_PAGES):
        rows = await adapter.fetch_candles(symbol, period, 300, before)
        if not rows:
            break
        for c in rows:
            got[c.ts] = c
        first = min(c.ts for c in rows)
        if first <= start or first >= before:
            break
        before = first
    return sorted((c for c in got.values() if start <= c.ts <= end), key=lambda c: c.ts)
