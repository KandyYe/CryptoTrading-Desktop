# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""面板分隔条上的悬停折叠按钮：平时透明，鼠标靠近才淡入；点击折叠/展开相邻面板。"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QPainter, QPolygonF
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget
from qfluentwidgets import isDarkTheme


class CollapseTab(QWidget):
    """horizontal=True：竖条 12×48（左右折叠）；False：横条 48×12（上下折叠）。
    arrow 取值 left/right/up/down，表示“展开状态下点击后面板移动的方向”。"""

    def __init__(self, parent, key: str, arrow_when_open: str, horizontal: bool, on_click):
        super().__init__(parent)
        self.key, self.arrowOpen, self.horizontal, self.onClick = key, arrow_when_open, horizontal, on_click
        self.open = True
        self.hovered = False
        self.setFixedSize(*((12, 48) if horizontal else (48, 12)))
        self.setCursor(Qt.PointingHandCursor)
        self.fx = QGraphicsOpacityEffect(self)
        self.fx.setOpacity(0.0)
        self.setGraphicsEffect(self.fx)
        self.anim = QPropertyAnimation(self.fx, b"opacity", self)
        self.anim.setDuration(150)
        self.timer = QTimer(self)
        self.timer.setInterval(120)
        self.timer.timeout.connect(self._poll)
        self.timer.start()

    def opacity(self) -> float:
        return self.fx.opacity()

    def set_hover(self, v: bool):
        if v == self.hovered:
            return
        self.hovered = v
        self.anim.stop()
        self.anim.setEndValue(0.95 if v else 0.0)
        self.anim.setStartValue(self.fx.opacity())
        self.anim.start()

    def _poll(self):
        if not self.isVisible():
            return
        c = self.mapFromGlobal(QCursor.pos())
        m = 28
        self.set_hover(-m <= c.x() <= self.width() + m and -m <= c.y() <= self.height() + m)

    def arrow(self) -> str:
        if self.open:
            return self.arrowOpen
        return {"left": "right", "right": "left", "up": "down", "down": "up"}[self.arrowOpen]

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.onClick()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        dark = isDarkTheme()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(70, 74, 84) if dark else QColor(210, 214, 222))
        p.drawRoundedRect(self.rect(), 4, 4)
        p.setBrush(QColor(225, 228, 235) if dark else QColor(70, 76, 90))
        cx, cy, s = self.width() / 2, self.height() / 2, 3.5
        a = self.arrow()
        pts = {"left": [(cx + s / 2, cy - s), (cx + s / 2, cy + s), (cx - s, cy)],
               "right": [(cx - s / 2, cy - s), (cx - s / 2, cy + s), (cx + s, cy)],
               "up": [(cx - s, cy + s / 2), (cx + s, cy + s / 2), (cx, cy - s)],
               "down": [(cx - s, cy - s / 2), (cx + s, cy - s / 2), (cx, cy + s)]}[a]
        p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
