# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""盈亏日历组件（F25r）：复盘页与资产页共用的按日盈亏热力月历。"""
from __future__ import annotations
from ...i18n import tr

from datetime import datetime

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ...core import journal_stats as JS
from ..theme import mono_font, tokens as T, updown_colors


class PnlCalendar(QWidget):
    """按日盈亏热力图（周一开头月历），点击某天发出 dayClicked(YYYY-MM-DD)，再点取消。"""

    dayClicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        now = datetime.now(JS.BJ)
        self.year, self.month = now.year, now.month
        self.data: dict[str, float] = {}
        self.selected = ""
        self._cells: list[tuple[QRectF, str]] = []
        self.setMinimumSize(260, 230)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_data(self, data: dict[str, float], jump_latest: bool = False):
        self.data = data
        if jump_latest and data:
            y, m, _ = max(data).split("-")
            self.year, self.month = int(y), int(m)
        self.update()

    def shift(self, delta: int):
        m = self.month - 1 + delta
        self.year, self.month = self.year + m // 12, m % 12 + 1
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = T.palette()
        up, down = updown_colors()
        grid = JS.month_grid(self.year, self.month)
        top, gap = 22, 4
        cw = (self.width() - 6 * gap) / 7
        ch = min(40.0, (self.height() - top - (len(grid) - 1) * gap) / len(grid))
        p.setFont(QFont(self.font().family(), 9))
        p.setPen(QColor(pal.text_mute))
        for i, n in enumerate(tr(c) for c in tr("一二三四五六日")):
            p.drawText(QRectF(i * (cw + gap), 0, cw, top), Qt.AlignmentFlag.AlignCenter, n)
        mx = max([abs(v) for v in self.data.values()] + [1e-9])
        self._cells = []
        for r, wk in enumerate(grid):
            for c, day in enumerate(wk):
                if not day:
                    continue
                rect = QRectF(c * (cw + gap), top + r * (ch + gap), cw, ch)
                self._cells.append((rect, day))
                v = self.data.get(day)
                if v is None:
                    bg = QColor(pal.border)
                    bg.setAlpha(90)
                else:
                    bg = QColor(up if v > 0 else down if v < 0 else pal.border)
                    bg.setAlpha(int(70 + 185 * min(1.0, abs(v) / mx)))
                p.setPen(QPen(QColor(pal.accent), 2) if day == self.selected else Qt.PenStyle.NoPen)
                p.setBrush(QBrush(bg))
                p.drawRoundedRect(rect, T.RADIUS_SM, T.RADIUS_SM)
                p.setPen(QColor(pal.text if v is not None else pal.text_mute))
                p.setFont(QFont(self.font().family(), 8))
                p.drawText(rect.adjusted(4, 2, -4, -2), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft, str(int(day[-2:])))
                if v is not None:
                    p.setFont(mono_font(9))
                    p.drawText(rect.adjusted(2, 0, -4, -2), Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight,
                               f"{v:+.0f}")

    def mousePressEvent(self, e):
        for rect, day in self._cells:
            if rect.contains(e.position()):
                self.selected = "" if self.selected == day else day
                self.dayClicked.emit(self.selected)
                self.update()
                return
