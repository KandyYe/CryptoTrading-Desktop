# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""启动画面与窗口尺寸自适应（F21d）。"""
from __future__ import annotations

from ..i18n import tr

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QSplashScreen

from .. import APP_NAME, __version__, app_icon
from .theme import tokens as T

DESIGN_SIZE = QSize(1280, 720)    # 设计基准：该尺寸下全部页面不得截断
MIN_SIZE = QSize(1100, 660)       # 小屏/高缩放下的下限


def adaptive_sizes(avail: QSize) -> tuple[QSize, QSize]:
    """按可用屏幕区域（已含系统缩放，逻辑像素）返回 (初始尺寸, 最小尺寸)。
    初始尺寸取屏幕的 90% 且不超过 1600×960；最小尺寸取 1280×720，屏幕放不下时缩到屏幕的 96% 但不低于 MIN_SIZE。"""
    w, h = max(avail.width(), 1), max(avail.height(), 1)
    mw = min(DESIGN_SIZE.width(), int(w * 0.96)); mh = min(DESIGN_SIZE.height(), int(h * 0.96))
    mn = QSize(max(MIN_SIZE.width(), mw) if w >= MIN_SIZE.width() else mw,
               max(MIN_SIZE.height(), mh) if h >= MIN_SIZE.height() else mh)
    iw = min(1600, max(mn.width(), int(w * 0.9))); ih = min(960, max(mn.height(), int(h * 0.9)))
    return QSize(iw, ih), mn


def apply_adaptive_size(win) -> None:
    scr = win.screen() or QGuiApplication.primaryScreen()
    avail = scr.availableGeometry().size() if scr else QSize(1920, 1080)
    init, mn = adaptive_sizes(avail)
    win.setMinimumSize(mn)
    win.resize(init)


def make_splash_pixmap(text: str | None = None, dark: bool = True, size: QSize = QSize(480, 280)) -> QPixmap:
    text = text if text is not None else tr("正在启动…")
    p = T.palette(dark)
    pm = QPixmap(size); pm.fill(Qt.GlobalColor.transparent)
    q = QPainter(pm); q.setRenderHint(QPainter.RenderHint.Antialiasing); q.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    r = QRectF(0.5, 0.5, size.width() - 1, size.height() - 1)
    g = QLinearGradient(0, 0, 0, size.height()); g.setColorAt(0, QColor(p.card_hover)); g.setColorAt(1, QColor(p.bg))
    q.setBrush(g); q.setPen(QPen(QColor(p.border), 1)); q.drawRoundedRect(r, T.RADIUS_LG, T.RADIUS_LG)
    ico = app_icon().pixmap(88, 88)
    q.drawPixmap((size.width() - 88) // 2, 40, ico)
    f = QFont(); f.setPixelSize(T.FS_DISPLAY); f.setBold(True); q.setFont(f); q.setPen(QColor(p.text))
    q.drawText(QRectF(0, 140, size.width(), 40), Qt.AlignmentFlag.AlignCenter, APP_NAME)
    f = QFont(); f.setPixelSize(T.FS_CAPTION); q.setFont(f); q.setPen(QColor(p.text_sub))
    q.drawText(QRectF(0, 182, size.width(), 20), Qt.AlignmentFlag.AlignCenter, tr("专业数字货币看盘 · v{v}", v=__version__))
    q.setPen(QColor(p.text_mute))
    q.drawText(QRectF(0, size.height() - 56, size.width(), 20), Qt.AlignmentFlag.AlignCenter, text)
    # 底部进度条（不定长占位，强调色）
    bar = QRectF(size.width() * 0.3, size.height() - 28, size.width() * 0.4, 4)
    q.setPen(Qt.PenStyle.NoPen); q.setBrush(QColor(p.skeleton)); q.drawRoundedRect(bar, 2, 2)
    q.setBrush(QColor(p.accent)); q.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * 0.45, 4), 2, 2)
    q.end()
    return pm


def show_splash(dark: bool = True) -> QSplashScreen | None:
    if QApplication.instance() is None:
        return None
    sp = QSplashScreen(make_splash_pixmap(dark=dark))
    sp.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
    sp.show(); QApplication.processEvents()
    return sp
