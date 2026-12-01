# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import os
os.environ["CRYPTOTRADING_DEMO"] = "1"
import pytest
from PySide6.QtWidgets import QAbstractItemView, QPlainTextEdit, QTextEdit
from qfluentwidgets import Theme, setTheme

from cryptotrading.core.strategy.catalog import TEMPLATES
from cryptotrading.ui.pages.assets_page import AssetsPage, demo_service
from cryptotrading.ui.pages.strategy_page import StrategyPage
from cryptotrading.ui.widgets import DangerButton, WalletIcon


@pytest.fixture
def dark(qapp):
    setTheme(Theme.DARK)
    yield
    setTheme(Theme.LIGHT)


def _bright(w, page) -> float:
    """在页面整体渲染结果里取该控件视口内的像素（包含父级绘制的背景）。"""
    from PySide6.QtCore import QPoint
    pos = w.viewport().mapTo(page, QPoint(6, 6))
    return page.grab().toImage().pixelColor(pos).lightnessF()


def _scroll_widgets(page):
    for cls in (QAbstractItemView, QPlainTextEdit, QTextEdit):
        for w in page.findChildren(cls):
            if hasattr(w, "viewport"):
                yield w


def test_dark_no_white_background(qapp, dark):
    from cryptotrading.app import create_window
    win = create_window()
    setTheme(Theme.DARK)   # create_window 会按配置重设主题（前序测试可能把配置切成浅色）
    win.resize(1400, 860); win.show(); qapp.processEvents()
    sp = win.strategyPage
    sp.run_template(TEMPLATES[1], 500, dialog=False)
    sp.tick(); sp.tick()
    sp.botsView.table.selectRow(0)
    bad = []
    for page in (sp, win.assetsPage):
        win.switchTo(page); qapp.processEvents()
        if page is sp:
            sp.menu.setCurrentRow(1); qapp.processEvents()
        for w in _scroll_widgets(page):
            if w.isVisible() and w.viewport().width() > 20:
                br = _bright(w, win)
                if br >= 0.3:
                    bad.append((type(w).__name__, w.objectName(), round(br, 2)))
    win.close()
    assert not bad, bad
    assert sp.botsView.table.__class__.__name__ == "TableWidget"
    assert sp.botsView.logBox.__class__.__name__ == "PlainTextEdit"


def test_bots_empty_and_confirm(qapp):
    p = StrategyPage(None)
    v = p.botsView
    assert v.tableBox.stack.currentWidget() is v.empty and v.empty.titleLabel.text() == "暂无机器人"
    assert v.logBox.placeholderText() == "暂无日志"
    bot = p.run_template(TEMPLATES[0], 500, dialog=False)
    assert v.tableBox.stack.currentWidget() is v.table
    v.table.selectRow(0)
    assert isinstance(v.flatBtn, DangerButton) and isinstance(v.delBtn, DangerButton)
    v.confirm = lambda *a: False
    v.ask_delete(); assert p.manager.bots
    v.ask_flatten(); assert bot.state != "已停止"
    v.confirm = lambda *a: True
    v.ask_flatten(); assert bot.state == "已停止"
    v.ask_delete(); assert not p.manager.bots
    assert v.tableBox.stack.currentWidget() is v.empty


def test_detail_same_height(qapp):
    v = StrategyPage(None).botsView
    assert v.plotBox.height() == v.logBox.height() == v.DETAIL_H


def test_wallet_icon_differs_from_cart(qapp):
    from qfluentwidgets import FluentIcon as FIF
    ic = WalletIcon()
    assert os.path.exists(ic.path(Theme.DARK)) and os.path.exists(ic.path(Theme.LIGHT))
    assert not ic.icon().isNull()
    assert ic.path(Theme.DARK) != FIF.SHOPPING_CART.path(Theme.DARK)


def test_nav_items_do_not_overlap(qapp):
    """主导航项放入滚动区：窗口较矮时滚动而不是互相重叠遮挡文字。"""
    from cryptotrading.app import create_window
    win = create_window()
    win.resize(1400, 860); win.show(); qapp.processEvents()
    nb = win.navigationInterface
    ys = sorted((i.mapTo(win, i.rect().topLeft()).y(), i.height()) for k, i in nb.items.items()
                if k not in ("themeToggle", "settingPage") and i.isVisible())
    for (y1, h1), (y2, _) in zip(ys, ys[1:]):
        assert y1 + h1 <= y2, (y1, h1, y2)
    win.switchTo(win.strategyPage)
    for _ in range(3):
        qapp.processEvents()
    it, sa = nb.items["strategyPage"], nb.scrollArea
    top = it.mapTo(sa.viewport(), it.rect().topLeft()).y()
    assert 0 <= top and top + it.height() <= sa.viewport().height() + 1, (top, sa.viewport().height())
    assert nb.items["assetsPage"]._icon is not nb.items["portfolioPage"]._icon
    win.close()
