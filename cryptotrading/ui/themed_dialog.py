# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F17t 无边框主题弹框：自绘标题栏（logo 小图标 + 标题 + 关闭按钮），随深浅主题切换。

替代原生 QDialog 标题栏（Windows 深色模式下仍是白底黑字）。可拖动（优先系统移动，
回退手动移动），关闭按钮悬停红色，右下角尺寸手柄可调整大小。
子类把内容放进 ``self.bodyLayout``，并在主题变化时调用 ``apply_dialog_theme()``。
"""
from __future__ import annotations
from ..i18n import tr

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QSizeGrip,
                               QVBoxLayout, QWidget)
from qfluentwidgets import isDarkTheme

TITLE_H = 36
CLOSE_HOVER = "#e81123"   # 与 Windows 原生关闭按钮悬停同色


def dialog_palette(dark: bool | None = None) -> dict[str, str]:
    dark = isDarkTheme() if dark is None else dark
    if dark:
        return {"title_bg": "#1b1c1f", "title_fg": "#e8eaed", "border": "#3c4043", "btn_fg": "#c4c7c5"}
    return {"title_bg": "#f3f3f3", "title_fg": "#1f2329", "border": "#d0d0d0", "btn_fg": "#444746"}


class DialogTitleBar(QFrame):
    def __init__(self, title: str, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("dialogTitleBar")
        self.setFixedHeight(TITLE_H)
        self._drag: QPoint | None = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 0, 0)
        lay.setSpacing(8)
        self.iconLabel = QLabel(self)
        self.iconLabel.setObjectName("dialogTitleIcon")
        self.iconLabel.setFixedSize(18, 18)
        from .. import app_icon
        self.iconLabel.setPixmap(app_icon().pixmap(QSize(18, 18)))
        self.iconLabel.setScaledContents(True)
        self.titleLabel = QLabel(title, self)
        self.titleLabel.setObjectName("dialogTitleLabel")
        self.closeBtn = QPushButton("✕", self)
        self.closeBtn.setObjectName("dialogCloseBtn")
        self.closeBtn.setFixedSize(46, TITLE_H)
        self.closeBtn.setToolTip(tr("关闭"))
        self.closeBtn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.closeBtn.clicked.connect(lambda: self.window().reject())
        lay.addWidget(self.iconLabel)
        lay.addWidget(self.titleLabel)
        lay.addStretch(1)
        lay.addWidget(self.closeBtn)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            wh = self.window().windowHandle()
            try:
                if wh is not None and wh.startSystemMove():
                    return
            except Exception:
                pass
            self._drag = e.globalPosition().toPoint() - self.window().frameGeometry().topLeft()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & Qt.MouseButton.LeftButton:
            self.window().move(e.globalPosition().toPoint() - self._drag)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._drag = None
        super().mouseReleaseEvent(e)


class ThemedDialog(QDialog):
    def __init__(self, title: str, parent=None, object_name: str = "themedDialog"):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setWindowTitle(title)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        try:
            from .. import app_icon
            self.setWindowIcon(app_icon())
        except Exception:   # pragma: no cover
            pass
        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)   # 1px 边框，深色背景下也能看清弹框边界
        outer.setSpacing(0)
        self.titleBar = DialogTitleBar(title, self)
        outer.addWidget(self.titleBar)
        self.body = QWidget(self)
        self.body.setObjectName("dialogBody")
        self.bodyLayout = QVBoxLayout(self.body)
        self.bodyLayout.setContentsMargins(12, 8, 12, 4)
        outer.addWidget(self.body, 1)
        grip_row = QHBoxLayout()
        grip_row.setContentsMargins(0, 0, 0, 0)
        grip_row.addStretch(1)
        self.sizeGrip = QSizeGrip(self)
        grip_row.addWidget(self.sizeGrip, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        outer.addLayout(grip_row)

    def setWindowTitle(self, title: str):
        super().setWindowTitle(title)
        if hasattr(self, "titleBar"):
            self.titleBar.titleLabel.setText(title)

    def dialog_style(self, bg: str) -> str:
        """标题栏与边框的样式表片段（子类拼进自己的样式表）。"""
        p = dialog_palette()
        self.title_bg, self.title_fg, self.border = p["title_bg"], p["title_fg"], p["border"]
        n = self.objectName()
        return (f"QDialog#{n}{{background:{bg};border:1px solid {p['border']};}}"
                f"QDialog#{n} QFrame#dialogTitleBar{{background:{p['title_bg']};border:none;}}"
                f"QDialog#{n} QLabel#dialogTitleLabel{{color:{p['title_fg']};background:transparent;font-size:13px;}}"
                f"QDialog#{n} QWidget#dialogBody{{background:{bg};}}"
                f"QDialog#{n} QPushButton#dialogCloseBtn{{background:transparent;color:{p['btn_fg']};"
                f"border:none;font-size:14px;}}"
                f"QDialog#{n} QPushButton#dialogCloseBtn:hover{{background:{CLOSE_HOVER};color:#ffffff;}}"
                f"QDialog#{n} QPushButton#dialogCloseBtn:pressed{{background:#c50f1f;color:#ffffff;}}")

    def apply_dialog_theme(self, bg: str | None = None):
        bg = bg or ("#202124" if isDarkTheme() else "#ffffff")
        self.setStyleSheet(self.dialog_style(bg))
