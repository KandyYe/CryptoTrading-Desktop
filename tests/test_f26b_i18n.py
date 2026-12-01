# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F26b：行情与交易页面英文化。"""
import os
import pytest
from cryptotrading import i18n
from cryptotrading.i18n import tr, source_text


@pytest.fixture
def en():
    i18n.set_language("en_US")
    yield
    i18n.set_language("zh_CN")


def test_f26b_keys_translated(en):
    assert tr("限价委托") == "Limit"
    assert tr("已撤 {s} {n} 单", s="BTC", n=2) == "Cancelled 2 order(s) for BTC"
    assert source_text("Limit") == "限价委托"


def test_f26b_no_missing_keys():
    import subprocess, sys
    files = ["ui/pages/chart_page.py", "ui/pages/trade_panel.py", "ui/pages/market_table.py", "ui/pages/alert_page.py",
             "ui/pages/symbol_picker.py", "ui/pages/trades_depth.py", "ui/pages/orderbook_panel.py", "ui/pages/indicator_dialog.py",
             "ui/pages/position_dock.py", "ui/pages/derivatives_page.py"]
    root = os.path.dirname(os.path.dirname(__file__))
    out = subprocess.check_output([sys.executable, "tools/i18n_missing.py"] + [f"cryptotrading/{f}" for f in files], cwd=root, text=True)
    assert out.splitlines()[0] == "0", out


def test_english_pages_build(qapp, en):
    from cryptotrading.ui.pages.alert_page import AlertPage
    from cryptotrading.ui.pages.trade_panel import TradePanel
    from cryptotrading.ui.pages.position_dock import PositionDock
    for cls in (AlertPage,):
        w = cls(); assert w is not None
