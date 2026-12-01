# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F23g：买卖信号三角标记（绿▲B / 红▼S，固定色，不随红涨绿跌设置）。看盘图与回测图共用。"""
from __future__ import annotations

import pyqtgraph as pg

BUY_COLOR = "#2ebd85"
SELL_COLOR = "#f6465d"
MARK_SIZE = 14
BUY_KINDS = ("open_long", "reverse_long")


def is_buy(kind: str) -> bool:
    return kind in BUY_KINDS


def marker_offsets(events, slot_of: dict | None = None):
    """同一根 K 线上多个策略的标记错开：返回 {id(event): 第几层}。"""
    seen: dict[tuple[int, bool], int] = {}
    out = {}
    for e in events:
        k = (e.index, is_buy(e.kind))
        out[id(e)] = seen.get(k, 0)
        seen[k] = out[id(e)] + 1
    return out


def build_markers(events, candles, info=None, tip=None, z=30):
    """返回要加入 pricePlot 的 item 列表（散点三角 + B/S 文字）。"""
    items = []
    layers = marker_offsets(events)
    buys, sells, texts = [], [], []
    for e in events:
        c = candles[e.index]
        rng = max(c.high - c.low, c.close * 0.002)
        n = layers[id(e)]
        if is_buy(e.kind):
            y = c.low - rng * (0.5 + 0.6 * n)
            buys.append({"pos": (e.index, y), "data": (info, e)})
            texts.append((e.index, y, "B"))
        else:
            y = c.high + rng * (0.5 + 0.6 * n)
            sells.append({"pos": (e.index, y), "data": (info, e)})
            texts.append((e.index, y, "S"))
    for pts, sym, col in ((buys, "t1", BUY_COLOR), (sells, "t", SELL_COLOR)):
        if pts:
            it = pg.ScatterPlotItem(pts, symbol=sym, size=MARK_SIZE, brush=pg.mkBrush(col),
                                    pen=pg.mkPen("#ffffff", width=0.6), hoverable=True, tip=tip)
            it.setZValue(z)
            items.append(it)
    for x, y, t in texts:
        ti = pg.TextItem(t, color="#ffffff", anchor=(0.5, 0.35 if t == "B" else 0.65))
        ti.setPos(x, y)
        ti.setZValue(z + 1)
        f = ti.textItem.font()
        f.setPixelSize(8)
        f.setBold(True)
        ti.textItem.setFont(f)
        items.append(ti)
    return items
