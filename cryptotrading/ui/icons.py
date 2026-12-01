# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""自绘图标：画线工具与工具栏图标，按深浅主题取色（QPainter 绘制，无需外部资源）。"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from qfluentwidgets import FluentIcon, isDarkTheme

ICON_NAMES = ("cursor", "trend", "hline", "ray", "rect", "fib", "undo", "clear", "lock", "hide")


def icon_color() -> QColor:
    return QColor("#d0d0d0") if isDarkTheme() else QColor("#404040")


def draw_icon(name: str, color: QColor | None = None, size: int = 20) -> QIcon:
    """绘制名为 name 的线条图标。"""
    col = color or icon_color()
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(2, 2)
    pen = QPen(col, 1.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    s = size
    pt = lambda x, y: QPointF(x * s / 20, y * s / 20)
    dot = lambda x, y: (p.setBrush(col), p.drawEllipse(pt(x, y), 1.8, 1.8), p.setBrush(Qt.BrushStyle.NoBrush))
    p.setBrush(Qt.BrushStyle.NoBrush)
    if name == "cursor":
        p.drawLine(pt(10, 3), pt(10, 17)); p.drawLine(pt(3, 10), pt(17, 10))
    elif name == "trend":
        p.drawLine(pt(4, 16), pt(16, 4)); dot(4, 16); dot(16, 4)
    elif name == "hline":
        p.drawLine(pt(2, 10), pt(18, 10)); dot(10, 10)
    elif name == "ray":
        p.drawLine(pt(4, 15), pt(18, 6)); dot(4, 15)
    elif name == "rect":
        p.drawRect(QRectF(pt(3, 5), pt(17, 15)))
    elif name == "fib":
        for y in (4, 8, 12, 16):
            p.drawLine(pt(3, y), pt(17, y))
        p.drawLine(pt(3, 16), pt(17, 4))
    elif name == "undo":
        p.drawArc(QRectF(pt(4, 6), pt(16, 17)), 0 * 16, 180 * 16)
        p.drawLine(pt(4, 11), pt(2, 7)); p.drawLine(pt(4, 11), pt(7, 8))
    elif name == "clear":
        p.drawLine(pt(4, 6), pt(16, 6)); p.drawLine(pt(8, 6), pt(8, 3)); p.drawLine(pt(12, 6), pt(12, 3))
        p.drawLine(pt(8, 3), pt(12, 3)); p.drawRect(QRectF(pt(5, 6), pt(15, 17)))
    elif name == "lock":
        p.drawRect(QRectF(pt(4, 9), pt(16, 17))); p.drawArc(QRectF(pt(6.5, 3), pt(13.5, 12)), 0, 180 * 16)
    elif name == "hide":
        p.drawEllipse(QRectF(pt(2, 6), pt(18, 14))); dot(10, 10)
        p.drawLine(pt(3, 17), pt(17, 3))
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


def fluent(name: str):
    return getattr(FluentIcon, name)
