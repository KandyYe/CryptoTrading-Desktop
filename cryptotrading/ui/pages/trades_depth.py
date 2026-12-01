# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""最新成交列表、深度图、24h 行情头。"""
from __future__ import annotations
from ...i18n import tr

from collections import deque
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QWidget
from qfluentwidgets import BodyLabel, isDarkTheme

from ...core.models import OrderBook, Ticker, Trade
from ...core.orderbook import BookState, cumulative
from .chart_page import up_down_colors
from .orderbook_panel import fmt_price, fmt_qty


class TradesView(QWidget):
    """最新成交：时间 / 价格 / 数量，买绿卖红（随涨跌色设置）。"""
    MAX = 60

    def __init__(self, parent=None):
        super().__init__(parent)
        self.trades: deque[Trade] = deque(maxlen=self.MAX)
        self.setMinimumSize(230, 300)

    def clear(self):
        self.trades.clear()
        self.update()

    def on_trade(self, t):
        for x in (t if isinstance(t, list) else [t]):
            self.trades.appendleft(x)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        up, down = up_down_colors()
        fg = QColor("#dddddd" if isDarkTheme() else "#333333")
        f = QFont(self.font())
        f.setPixelSize(12)
        p.setFont(f)
        h, w = 20, self.width()
        for i, t in enumerate(self.trades):
            y = i * h
            if y > self.height():
                break
            p.setPen(fg)
            p.drawText(QRectF(6, y, w * 0.3, h), Qt.AlignVCenter | Qt.AlignLeft,
                       datetime.fromtimestamp(t.ts / 1000).strftime("%H:%M:%S"))
            p.setPen(up if t.side == "buy" else down)
            p.drawText(QRectF(w * 0.3, y, w * 0.36, h), Qt.AlignVCenter | Qt.AlignRight, fmt_price(t.price))
            p.setPen(fg)
            p.drawText(QRectF(w * 0.66, y, w * 0.32, h), Qt.AlignVCenter | Qt.AlignRight, fmt_qty(t.size))


class DepthChart(QWidget):
    """深度图：买盘累计（左）与卖盘累计（右）的阶梯面积图。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = BookState()
        self.setMinimumSize(230, 300)

    def clear(self):
        self.state = BookState()
        self.update()

    def on_book(self, b: OrderBook):
        self.state.apply(b)
        self.update()

    @staticmethod
    def build_points(bids, asks):
        """返回 (买盘点列, 卖盘点列)，点为 (价格, 累计量)。bids 价高→低，asks 价低→高。"""
        bc, ac = cumulative(bids), cumulative(asks)
        return ([(pr, c) for (pr, _), c in zip(bids, bc)], [(pr, c) for (pr, _), c in zip(asks, ac)])

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        bids, asks = self.state.top(100)
        if not bids or not asks:
            return
        bp, ap = self.build_points(bids, asks)
        lo, hi = bp[-1][0], ap[-1][0]
        mx = max(bp[-1][1], ap[-1][1]) or 1.0
        w, h = self.width(), self.height() - 22
        up, down = up_down_colors()
        fg = QColor("#aaaaaa" if isDarkTheme() else "#555555")

        def X(pr):
            return (pr - lo) / (hi - lo or 1) * w

        def Y(c):
            return h - c / mx * (h - 10)

        for pts, col in ((bp, up), (ap, down)):
            path = QPainterPath()
            x0 = X(pts[0][0])
            path.moveTo(x0, h)
            prev = 0.0
            for pr, c in pts:
                path.lineTo(X(pr), Y(prev))
                path.lineTo(X(pr), Y(c))
                prev = c
            path.lineTo(X(pts[-1][0]), h)
            path.closeSubpath()
            fill = QColor(col)
            fill.setAlpha(70)
            p.fillPath(path, fill)
            p.setPen(QPen(col, 1.5))
            p.drawPath(path)
        p.setPen(fg)
        f = QFont(self.font())
        f.setPixelSize(11)
        p.setFont(f)
        p.drawText(QRectF(2, h + 2, w / 3, 18), Qt.AlignLeft, fmt_price(lo))
        p.drawText(QRectF(w / 3, h + 2, w / 3, 18), Qt.AlignCenter, fmt_price((bids[0][0] + asks[0][0]) / 2))
        p.drawText(QRectF(2 * w / 3 - 2, h + 2, w / 3, 18), Qt.AlignRight, fmt_price(hi))


class TickerBar(QWidget):
    """24h 行情头：最新价、涨跌幅、最高、最低、成交量、成交额。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        self.labels: dict[str, BodyLabel] = {}
        for k in ("change", "high", "low", "vol", "qvol"):
            from ..theme import ThemedLabel
            l = ThemedLabel("", "caption_sub", mono=True, parent=self)
            self.labels[k] = l
            lay.addWidget(l)
        lay.addStretch(1)
        self.clear()

    def clear(self):
        self.on_ticker(None)

    def on_ticker(self, t: Ticker | None):
        L = self.labels
        if t is None or not t.last:
            L["change"].setText(tr("24h涨跌 --"))
            L["high"].setText(tr("24h最高 --"))
            L["low"].setText(tr("24h最低 --"))
            L["vol"].setText(tr("24h量 --"))
            L["qvol"].setText(tr("24h额 --"))
            return
        up, down = up_down_colors()
        pct = t.change_pct
        col = (up if pct >= 0 else down).name()
        L["change"].setText(tr("24h涨跌") + f" <span style='color:{col}'>{pct:+.2f}%</span>")
        L["high"].setText(tr("24h最高") + f" {fmt_price(t.high24h)}")
        L["low"].setText(tr("24h最低") + f" {fmt_price(t.low24h)}")
        L["vol"].setText(tr("24h量") + f" {fmt_qty(t.vol24h)}")
        L["qvol"].setText(tr("24h额") + f" {t.quote_vol24h / 1e6:,.2f}M" if t.quote_vol24h >= 1e6
                          else tr("24h额") + f" {t.quote_vol24h:,.0f}")
