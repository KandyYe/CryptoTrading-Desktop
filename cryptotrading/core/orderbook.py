# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""盘口状态：快照/增量同步与档位合并。"""
from __future__ import annotations

import math

from .models import OrderBook


class BookState:
    """维护完整盘口。snapshot 覆盖；增量按价位更新，数量为 0 则删除。"""

    def __init__(self):
        self.bids: dict[float, float] = {}
        self.asks: dict[float, float] = {}
        self.symbol = ""

    def apply(self, b: OrderBook) -> None:
        self.symbol = b.symbol
        if b.snapshot:
            self.bids.clear()
            self.asks.clear()
        for side, lv in ((self.bids, b.bids), (self.asks, b.asks)):
            for p, q in lv:
                if q == 0:
                    side.pop(p, None)
                else:
                    side[p] = q

    def top(self, n: int = 20) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
        """返回 (买盘 价高→低, 卖盘 价低→高)。"""
        bids = sorted(self.bids.items(), key=lambda x: -x[0])[:n]
        asks = sorted(self.asks.items(), key=lambda x: x[0])[:n]
        return bids, asks


def aggregate(levels: list[tuple[float, float]], step: float, is_bid: bool) -> list[tuple[float, float]]:
    """按价格步长合并档位：买盘向下取整，卖盘向上取整。输出保持原排序方向。"""
    if step <= 0:
        return list(levels)
    acc: dict[float, float] = {}
    for p, q in levels:
        k = (math.floor(p / step + 1e-9) if is_bid else math.ceil(p / step - 1e-9)) * step
        k = round(k, 10)
        acc[k] = acc.get(k, 0.0) + q
    return sorted(acc.items(), key=lambda x: -x[0] if is_bid else x[0])


def cumulative(levels: list[tuple[float, float]]) -> list[float]:
    out, t = [], 0.0
    for _, q in levels:
        t += q
        out.append(t)
    return out
