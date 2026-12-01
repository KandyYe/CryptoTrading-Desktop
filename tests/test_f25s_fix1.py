# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F25s 回归：带图标按钮文字不被图标压住；导航钱包图标选中态不被填实；省略标签用 Fluent 提示。"""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage, QPainter, QColor
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])


def test_icon_button_left_padding():
    from qfluentwidgets import PushButton, FluentIcon as FIF
    from cryptotrading.ui.theme.buttons import style_button
    b = PushButton(FIF.SAVE, "导出"); style_button(b)
    assert "padding-left:36px" in b.styleSheet()
    b2 = PushButton("回测"); style_button(b2)
    assert "padding-left:36px" not in b2.styleSheet()


def test_wallet_selected_not_filled():
    from cryptotrading.ui.widgets import WalletIcon
    img = QImage(48, 48, QImage.Format.Format_ARGB32); img.fill(QColor("white"))
    p = QPainter(img); WalletIcon().render(p, QRectF(0, 0, 48, 48), fill="#b8860b"); p.end()
    # 钱包内部（中心偏左）应保持白色，而不是被主题色填实
    c = img.pixelColor(14, 30)
    assert c.red() > 240 and c.green() > 240 and c.blue() > 240


def test_elided_caption_uses_fluent_tooltip():
    from cryptotrading.ui.theme.components import ElidedCaption
    w = ElidedCaption("很长的说明文字")
    assert getattr(w, "_ttf", None) is not None
