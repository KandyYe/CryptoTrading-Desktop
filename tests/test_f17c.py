# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt


def _type(w, txt):
    w.clear()
    w.setFocus()
    QTest.keyClicks(w, txt)


def test_alert_price_typing(qapp):
    from cryptotrading.ui.pages.alert_page import AlertPage
    p = AlertPage()
    _type(p.priceSpin, "65432.1")
    assert p.priceSpin.value() == 65432.1


def test_trade_panel_inputs(qapp):
    from cryptotrading.ui.pages.trade_panel import TradePanel
    p = TradePanel()
    _type(p.priceSpin, "5000.5")
    _type(p.qtySpin, "0.1")
    assert (p.priceSpin.value(), p.qtySpin.value()) == (5000.5, 0.1)
