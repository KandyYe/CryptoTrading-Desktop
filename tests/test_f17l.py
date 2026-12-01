# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F17l：画线栏按钮选中/未选中状态。"""
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, setTheme

from cryptotrading.core import drawings as dw
from cryptotrading.core.models import Candle
from cryptotrading.ui.pages.chart_page import ChartPage


def _page(qapp):
    p = ChartPage()
    p.set_candles([Candle(ts=i * 60000, open=100 + i, high=105 + i, low=95 + i, close=102 + i, volume=1) for i in range(50)])
    return p


def _checked(p):
    return [k for k, b in p.toolButtons.items() if b.isChecked()]


def _esc(p):
    p.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))


def test_default_cursor_checked(qapp):
    p = _page(qapp)
    first = p.toolsPanel.layout().itemAt(0).widget()
    assert first is p.toolButtons["none"]
    assert _checked(p) == ["none"] and p.tool is None
    assert p.toolGroup.exclusive()
    assert all(b.isCheckable() for b in p.toolButtons.values())


def test_pick_tool_exclusive(qapp):
    p = _page(qapp)
    p.toolButtons["trend"].click()
    assert p.tool == "trend" and _checked(p) == ["trend"]
    p.toolButtons["fib"].click()
    assert p.tool == "fib" and _checked(p) == ["fib"]
    # 程序内部切换也同步按钮
    p.set_tool("hline")
    assert _checked(p) == ["hline"]
    p.set_tool(None)
    assert _checked(p) == ["none"]


def test_click_again_and_esc_back_to_cursor(qapp):
    p = _page(qapp)
    p.toolButtons["trend"].click()
    p.toolButtons["trend"].click()
    assert p.tool is None and _checked(p) == ["none"]
    p.toolButtons["rect"].click()
    _esc(p)
    assert p.tool is None and _checked(p) == ["none"]
    # 点击光标按钮本身也停留在光标
    p.toolButtons["none"].click()
    assert p.tool is None and _checked(p) == ["none"]


def test_back_to_cursor_after_drawing(qapp):
    p = _page(qapp)
    p.toolButtons["trend"].click()
    p.add_point(5, 100); p.add_point(20, 120)
    assert len(p.drawings) == 1 and p.tool is None and _checked(p) == ["none"]
    p.toolButtons["hline"].click()
    p.add_point(10, 110)
    assert len(p.drawings) == 2 and p.tool is None and _checked(p) == ["none"]
    p.clear_drawings()


def test_one_shot_buttons_not_checkable(qapp):
    p = _page(qapp)
    assert not p.undoBtn.isCheckable() and not p.clearBtn.isCheckable()
    assert p.undoBtn.group() is None and p.clearBtn.group() is None
    p.toolButtons["trend"].click()
    p.clearBtn.click()
    assert not p.clearBtn.isChecked()
    # 锁定时点工具不进入画线模式，按钮停在光标
    p.set_drawings_locked(True)
    p.toolButtons["fib"].click()
    assert p.tool is None and _checked(p) == ["none"]
    p.set_drawings_locked(False)


def test_checked_vs_unchecked_colors_both_themes(qapp):
    p = _page(qapp)
    p.resize(1200, 800); p.show()
    try:
        for theme in (Theme.DARK, Theme.LIGHT):
            setTheme(theme)
            QApplication.processEvents()
            p.set_tool("trend")
            on, off = p.toolButtons["trend"], p.toolButtons["hline"]
            assert on.isChecked() and not off.isChecked()
            bon, boff = on.background_color(), off.background_color()
            assert bon.alpha() > 0 and boff.alpha() == 0 and bon != boff
            # 悬停与选中可区分
            assert off.background_color("hover") != bon
            assert on.icon_tint().name() != off.icon_tint().name()
            # 实际渲染像素也不同
            assert on.grab().toImage() != off.grab().toImage()
        # 深浅主题下选中背景随主题变化（切换后实时更新）
        setTheme(Theme.DARK); QApplication.processEvents()
        dark_bg = p.toolButtons["trend"].background_color()
        setTheme(Theme.LIGHT); QApplication.processEvents()
        assert p.toolButtons["trend"].background_color() != dark_bg
    finally:
        setTheme(Theme.LIGHT)
        p.set_tool(None)
        p.hide()
