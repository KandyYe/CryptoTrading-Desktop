# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from PySide6.QtGui import QGuiApplication

from cryptotrading.app import center_window


def test_center_window(qapp):
    from PySide6.QtWidgets import QWidget
    w = QWidget()
    w.resize(800, 600)
    w.move(-500, -500)
    center_window(w)
    area = QGuiApplication.primaryScreen().availableGeometry()
    assert abs(w.geometry().center().x() - area.center().x()) <= 2
    assert abs(w.geometry().center().y() - area.center().y()) <= 2
    w.resize(99999, 99999)
    center_window(w)
    assert w.width() <= area.width() and w.height() <= area.height()
