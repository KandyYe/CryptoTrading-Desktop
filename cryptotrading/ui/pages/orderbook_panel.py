# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""盘口面板：卖盘（上）/ 买盘（下）+ 累计深度条 + 档位合并选择。"""
from __future__ import annotations
from cryptotrading.i18n import tr

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import BodyLabel, ComboBox, isDarkTheme

from ...core.models import OrderBook
from ...core.orderbook import BookState, aggregate, cumulative
from .chart_page import up_down_colors

ROW_H = 20     # 每档像素高度
MAX_ROWS = 60


def fmt_price(p: float) -> str:
    return f"{p:,.2f}" if p >= 1 else f"{p:.6f}"


def fmt_qty(q: float) -> str:
    return f"{q:,.4f}" if q < 100 else f"{q:,.1f}"


PAD_L, PAD_R = 8, 6   # F17j：左右留白，避免价格/表头首字被裁


class _BookView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.asks: list[tuple[float, float]] = []   # 价低→高
        self.bids: list[tuple[float, float]] = []   # 价高→低
        self.setMinimumSize(200, 120)

    def set_levels(self, asks, bids):
        self.asks, self.bids = asks, bids
        self.update()

    def rows(self) -> int:
        """按可用高度计算买卖各显示的档位数（中间一行价差）。"""
        return max(3, min(MAX_ROWS, int((self.height() / ROW_H - 1) // 2)))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        dark = isDarkTheme()
        fg = QColor("#dddddd" if dark else "#333333")
        up, down = up_down_colors()
        f = QFont(self.font())
        f.setPixelSize(12)
        p.setFont(f)
        ROWS = self.rows()
        h = self.height() / (ROWS * 2 + 1)
        asks, bids = self.asks[:ROWS], self.bids[:ROWS]
        w = self.width()
        asks_disp = list(reversed(asks))   # 最高卖价在最上
        acum = list(reversed(cumulative(asks)))
        bcum = cumulative(bids)
        mx = max([*acum, *bcum, 1e-12])

        def draw(rows, cums, y0, color):
            for i, ((pr, q), c) in enumerate(zip(rows, cums)):
                y = y0 + i * h
                bg = QColor(color)
                bg.setAlpha(60)
                bw = w * c / mx
                p.fillRect(QRectF(w - bw, y + 1, bw, h - 2), bg)
                p.setPen(color)
                p.drawText(QRectF(PAD_L, y, w * 0.45, h), Qt.AlignVCenter | Qt.AlignLeft, fmt_price(pr))
                p.setPen(fg)
                p.drawText(QRectF(w * 0.4, y, w * 0.28, h), Qt.AlignVCenter | Qt.AlignRight, fmt_qty(q))
                p.drawText(QRectF(w * 0.68, y, w * 0.32 - PAD_R, h), Qt.AlignVCenter | Qt.AlignRight, fmt_qty(c))

        # 卖盘在上，不足 ROWS 行时靠中间对齐
        draw(asks_disp, acum, (ROWS - len(asks_disp)) * h, down)
        mid_y = ROWS * h
        if self.asks and self.bids:
            spread = self.asks[0][0] - self.bids[0][0]
            p.setPen(fg)
            p.drawText(QRectF(6, mid_y, w - 12, h), Qt.AlignCenter,
                       tr("价差") + f" {fmt_price(spread)}  ({spread / self.bids[0][0] * 100:.3f}%)")
        draw(bids, bcum, mid_y + h, up)


class OrderBookPanel(QWidget):
    STEPS = [tr("原始"), "0.1", "1", "10", "100"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = BookState()
        self.step = 0.0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        head.setContentsMargins(PAD_L, 0, PAD_R, 0)
        head.addWidget(BodyLabel(tr("盘口"), self))
        self.stepBox = ComboBox(self)
        self.stepBox.addItems([tr(s) for s in self.STEPS])
        self.stepBox.currentIndexChanged.connect(self._on_step)
        head.addStretch(1)
        head.addWidget(BodyLabel(tr("合并"), self))
        head.addWidget(self.stepBox)
        lay.addLayout(head)
        cols = QHBoxLayout()
        cols.setContentsMargins(PAD_L, 0, PAD_R, 0)
        for t, a in ((tr("价格"), Qt.AlignLeft), (tr("数量"), Qt.AlignRight), (tr("累计"), Qt.AlignRight)):
            l = BodyLabel(t, self)
            cols.addWidget(l, 1)
            l.setAlignment(a | Qt.AlignVCenter)
        lay.addLayout(cols)
        self.view = _BookView(self)
        lay.addWidget(self.view, 1)

    def _on_step(self, i: int):
        self.step = 0.0 if i == 0 else float(self.STEPS[i])
        self.refresh()

    def clear(self):
        self.state = BookState()
        self.refresh()

    def on_book(self, b: OrderBook):
        self.state.apply(b)
        self.refresh()

    def refresh(self):
        bids, asks = self.state.top(600)
        bids, asks = aggregate(bids, self.step, True), aggregate(asks, self.step, False)
        self.view.set_levels(asks, bids)
