# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""通用小组件（F20c-fix）：空状态、危险按钮、透明滚动区、自带钱包图标。深浅主题通用。"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QStackedLayout, QVBoxLayout, QWidget
from qfluentwidgets import (CaptionLabel, FluentIconBase, PushButton, ScrollArea, StrongBodyLabel, Theme,
                            getIconColor)

DANGER = "#f6465d"


class WalletIcon(FluentIconBase):
    """导航栏“资产”图标：钱包线条图（FluentIcon 无自带钱包图标）。"""

    def path(self, theme=Theme.AUTO) -> str:
        from ... import asset_path
        return asset_path(f"wallet_{getIconColor(theme)}.svg")

    def render(self, painter, rect, theme=Theme.AUTO, indexes=None, **attributes):
        # 钱包是线条图标：导航选中时 Fluent 传 fill=主题色会把轮廓填实成一坨，改为用该颜色描边
        color = attributes.pop("fill", None)
        if color:
            from PySide6.QtCore import QRectF
            from PySide6.QtSvg import QSvgRenderer
            with open(self.path(theme), encoding="utf-8") as f:
                svg = f.read()
            import re
            svg = re.sub(r'(stroke|fill)="#(?:000000|ffffff)"', lambda m: f'{m.group(1)}="{color}"', svg, flags=re.I)
            QSvgRenderer(svg.encode()).render(painter, QRectF(rect))
            return
        return super().render(painter, rect, theme, indexes, **attributes)


class EmptyState(QWidget):
    """表格/列表无数据时的居中提示：标题 + 说明。"""

    def __init__(self, title: str, hint: str = "", parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self); v.setAlignment(Qt.AlignmentFlag.AlignCenter); v.setSpacing(6)
        self.titleLabel = StrongBodyLabel(title, self); self.hintLabel = CaptionLabel(hint, self)
        self.titleLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hintLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.titleLabel); v.addWidget(self.hintLabel)
        self.hintLabel.setVisible(bool(hint))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)


def plot_box_qss(name: str) -> str:
    """与 Fluent PlainTextEdit 同底色/边框/圆角的容器样式，用来包住图表，让图表和日志框视觉一致。"""
    from qfluentwidgets import isDarkTheme
    if isDarkTheme():
        bg, bd = "rgba(255,255,255,0.0605)", "rgba(255,255,255,0.0698)"
    else:
        bg, bd = "rgba(255,255,255,0.7)", "rgba(0,0,0,0.073)"
    return f"QFrame#{name}{{background:{bg};border:1px solid {bd};border-radius:5px;}}"


class TableWithEmpty(QWidget):
    """表格 + 空状态叠放：无数据显示空状态，有数据显示表格。"""

    def __init__(self, table, empty: EmptyState, parent=None):
        super().__init__(parent)
        self.table, self.empty = table, empty
        self.stack = QStackedLayout(self); self.stack.setContentsMargins(0, 0, 0, 0)
        self.stack.addWidget(table); self.stack.addWidget(empty)
        self.update_state()

    def update_state(self):
        self.stack.setCurrentWidget(self.empty if self.table.rowCount() == 0 else self.table)


class DangerButton(PushButton):
    """红色描边的危险操作按钮（停止并平仓、删除）；禁用态降低饱和度但仍可辨认。"""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent=parent)
        self.setText(text)
        self.setObjectName("dangerBtn")

    def paintEvent(self, _):
        """自绘（Fluent 按钮的样式表会随主题重设，覆盖不了）：红色描边、悬停/按下淡红底。"""
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isEnabled()
        col = QColor(DANGER); col.setAlphaF(1.0 if on else 0.42)
        fill = QColor(DANGER)
        fill.setAlphaF(0.24 if (on and self.isDown()) else 0.14 if (on and self.underMouse()) else 0.0)
        p.setBrush(fill); pen = QPen(col, 1); p.setPen(pen)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 5, 5)
        p.setPen(col); p.setFont(self.font())
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())


def make_scroll(parent=None) -> ScrollArea:
    """Fluent 滚动区：无边框、透明背景（深色主题下不出现白底）。"""
    sc = ScrollArea(parent)
    sc.setWidgetResizable(True); sc.setFrameShape(QFrame.Shape.NoFrame)
    sc.enableTransparentBackground()
    sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    return sc
