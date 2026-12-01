# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""随主题的细分隔条（F17j）：handle 宽 5px 便于拖动，只在中间画 1px 线，其余透明。"""
from __future__ import annotations

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QSplitter, QSplitterHandle
from qfluentwidgets import isDarkTheme, qconfig, themeColor

DARK_LINE = "#2a2e39"
LIGHT_LINE = "#e0e3eb"


def splitter_line_color(hovered: bool = False) -> QColor:
    """当前主题下分隔线颜色；悬停时用主题色（拖动更明显）。"""
    if hovered:
        return QColor(themeColor())
    return QColor(DARK_LINE if isDarkTheme() else LIGHT_LINE)


class ThemedSplitterHandle(QSplitterHandle):
    def __init__(self, orientation, parent):
        super().__init__(orientation, parent)
        self.hovered = False
        self.setAttribute(Qt.WA_Hover, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAutoFillBackground(False)

    def enterEvent(self, e):
        self.hovered = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.hovered = False
        self.update()
        super().leaveEvent(e)

    def line_rect(self) -> QRect:
        if self.orientation() == Qt.Horizontal:   # 竖线
            return QRect(self.width() // 2, 0, 1, self.height())
        return QRect(0, self.height() // 2, self.width(), 1)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.line_rect(), splitter_line_color(self.hovered))
        p.end()


class ThemedSplitter(QSplitter):
    """替代原生 QSplitter：handle 不再是系统浅色粗条，跟随 qconfig.themeChanged 实时重绘。"""

    def __init__(self, orientation, parent=None, handle_width: int = 5):
        super().__init__(orientation, parent)
        self.setHandleWidth(handle_width)
        qconfig.themeChanged.connect(self._on_theme)

    def createHandle(self):
        return ThemedSplitterHandle(self.orientation(), self)

    def _on_theme(self, *_):
        try:
            for i in range(self.count()):
                self.handle(i).update()
        except RuntimeError:   # 已销毁
            pass
