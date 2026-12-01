# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""卡片流式网格（F22a）：卡片统一高度（默认 220px，内容更高时按内容自动增高，F22e），宽度 300–420px，列数随窗口宽度在 2–4 列间变化。

不会随窗口高度拉伸；卡片按先后顺序排列，窗口变窄时自动换行。
用法：flow = CardFlow(); scroll.setWidget(flow); flow.addWidget(card)
（addWidget 兼容 QGridLayout 的 (row, col) 形参，会被忽略。）
"""
from __future__ import annotations

from PySide6.QtCore import QRect, QSize
from PySide6.QtWidgets import QWidget

CARD_H, CARD_MIN_W, CARD_MAX_W, MIN_COLS, MAX_COLS, GAP = 220, 300, 420, 2, 4, 16


def compute_columns(width: int, gap: int = GAP) -> tuple[int, int]:
    """返回 (列数, 单卡宽度)：优先使卡宽落在 [300, 420]，列数限制 2–4（窗口很窄时允许降到 1 列）。"""
    width = max(width, 1)
    cols = MAX_COLS
    while cols > MIN_COLS and (width - gap * (cols - 1)) / cols < CARD_MIN_W:
        cols -= 1
    cw = (width - gap * (cols - 1)) // cols
    if cw < CARD_MIN_W - 40 and cols > 1:      # 极窄窗口：1 列
        cols, cw = 1, width
    return cols, max(120, min(cw, CARD_MAX_W))


class CardFlow(QWidget):
    def __init__(self, parent=None, card_height: int = CARD_H, gap: int = GAP):
        super().__init__(parent)
        self.card_height, self.gap = card_height, gap
        self._cards: list[QWidget] = []
        self.setStyleSheet("background:transparent;")

    # --- QGridLayout 兼容接口 ---
    def addWidget(self, w: QWidget, *_):
        w.setParent(self)
        self._cards.append(w)
        w.show()
        self.reflow()

    def setColumnStretch(self, *_):
        pass

    def cards(self) -> list[QWidget]:
        self._cards = [c for c in self._cards if c.parent() is self]
        return self._cards

    def columns(self) -> int:
        return compute_columns(self.width(), self.gap)[0]

    @staticmethod
    def content_height(c: QWidget, width: int) -> int:
        """卡片在给定宽度下内容所需的最小高度（含自动换行的文字）。"""
        lay = c.layout()
        if lay is None:
            return 0
        h = lay.totalMinimumSize().height()
        if lay.hasHeightForWidth():
            h = max(h, lay.totalHeightForWidth(width))
        return h

    def effective_height(self, cw: int | None = None) -> int:
        """统一卡高：不小于 card_height，也不小于任一卡片的内容高度（避免内容被压缩而重叠）。"""
        if cw is None:
            cw = compute_columns(self.width() or 1000, self.gap)[1]
        return max([self.card_height] + [self.content_height(c, cw) for c in self.cards()])

    def reflow(self):
        cards = self.cards()
        cols, cw = compute_columns(self.width() or 1000, self.gap)
        ch = self.effective_height(cw)
        for i, c in enumerate(cards):
            r, k = divmod(i, cols)
            c.setGeometry(QRect(k * (cw + self.gap), r * (ch + self.gap), cw, ch))
        rows = (len(cards) + cols - 1) // cols
        self.setMinimumHeight(rows * (ch + self.gap) - (self.gap if rows else 0))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.reflow()

    def sizeHint(self) -> QSize:
        return QSize(CARD_MIN_W * MIN_COLS, self.minimumHeight())
