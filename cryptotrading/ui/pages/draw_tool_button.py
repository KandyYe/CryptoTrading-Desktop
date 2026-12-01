# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""画线栏图标按钮（F17l）：自绘背景与图标，区分 未选中 / 悬停 / 按下 / 选中 / 选中+悬停。

- 选中：主题色半透明背景 + 左侧 3px 主题色竖条 + 图标着主题色
- 未选中：透明背景 + 常规图标色；悬停为淡灰（深色主题淡白）背景，与选中态可区分
- 每次绘制都按当前主题（isDarkTheme / themeColor）取色，主题切换后 update() 即实时生效
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QToolButton
from qfluentwidgets import isDarkTheme, themeColor

from ..icons import draw_icon, icon_color


def _with_alpha(c: QColor, a: float) -> QColor:
    c = QColor(c)
    c.setAlphaF(a)
    return c


class DrawToolButton(QToolButton):
    """画线栏按钮。iconName 为 icons.draw_icon 的图标名；checkable 决定是否为可勾选工具。"""

    def __init__(self, icon_name: str, parent=None, checkable: bool = False, size: int = 34):
        super().__init__(parent)
        self.setProperty("iconName", icon_name)
        self.setCheckable(checkable)
        self.setFixedSize(size, size)
        self.setIconSize(QSize(20, 20))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoRaise(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # 不抢焦点，Esc/快捷键仍由看盘页处理
        self._hover = False
        self.toggled.connect(lambda *_: self.update())
        self.refresh_icon()

    # ---- 状态配色 ----
    def state(self) -> str:
        if self.isChecked():
            return "checked_hover" if self._hover else "checked"
        if self.isDown():
            return "pressed"
        return "hover" if self._hover else "normal"

    def background_color(self, state: str | None = None) -> QColor:
        state = state or self.state()
        dark = isDarkTheme()
        tc = themeColor()
        if state == "checked":
            return _with_alpha(tc, 0.30 if dark else 0.18)
        if state == "checked_hover":
            return _with_alpha(tc, 0.40 if dark else 0.26)
        if state == "pressed":
            return QColor(255, 255, 255, 36) if dark else QColor(0, 0, 0, 28)
        if state == "hover":
            return QColor(255, 255, 255, 20) if dark else QColor(0, 0, 0, 15)
        return QColor(0, 0, 0, 0)

    def icon_tint(self) -> QColor:
        if self.isChecked():
            tc = themeColor()
            return tc.lighter(135) if isDarkTheme() else tc
        return icon_color()

    def refresh_icon(self):
        """按当前主题与选中态重绘图标（供主题切换调用）。"""
        self.setIcon(draw_icon(self.property("iconName"), self.icon_tint()))
        self.update()

    # ---- 事件 ----
    def enterEvent(self, e):
        self._hover = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        bg = self.background_color()
        if bg.alpha():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(r, 5, 5)
        if self.isChecked():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(themeColor())
            p.drawRoundedRect(QRectF(1, r.top() + 6, 3, r.height() - 12), 1.5, 1.5)
        ic = draw_icon(self.property("iconName"), self.icon_tint())
        s = self.iconSize()
        x = (self.width() - s.width()) // 2
        y = (self.height() - s.height()) // 2
        ic.paint(p, x, y, s.width(), s.height())
        p.end()
