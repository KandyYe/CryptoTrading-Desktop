# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F17t 交易对弹框：无边框自绘标题栏随主题、Windows 原生标题栏变暗兜底、表格铺满宽度。"""
import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPalette


@pytest.fixture(autouse=True)
def _demo(monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")
    yield
    from qfluentwidgets import Theme, setTheme
    setTheme(Theme.DARK)


def _lum(c: QColor) -> float:
    return (0.2126 * c.red() + 0.7152 * c.green() + 0.0722 * c.blue()) / 255


def _title_pixel(dlg):
    img = dlg.grab().toImage()
    tb = dlg.titleBar
    p = tb.mapTo(dlg, tb.rect().center())
    return QColor(img.pixel(p.x() - 60, p.y()))    # 标题栏中部空白处（避开文字与按钮）


def _show(qapp, dlg):
    dlg.resize(560, 600)
    dlg.show()
    qapp.processEvents()


def test_dark_title_bar_and_theme_switch(qapp):
    from qfluentwidgets import Theme, setTheme
    from cryptotrading.ui.pages.symbol_picker import SymbolPicker
    setTheme(Theme.DARK)
    dlg = SymbolPicker("okx")
    _show(qapp, dlg)
    assert dlg.windowFlags() & Qt.WindowType.FramelessWindowHint       # 不再用原生标题栏
    assert dlg.titleBar.titleLabel.text() == "选择交易对"
    assert not dlg.titleBar.iconLabel.pixmap().isNull()                 # logo 小图标
    assert _lum(_title_pixel(dlg)) < 0.2                                 # 深色标题栏背景
    fg = dlg.titleBar.titleLabel.palette().color(QPalette.ColorRole.WindowText)
    assert _lum(fg) > 0.7 and _lum(QColor(dlg.title_fg)) > 0.7          # 浅色标题文字
    assert "dialogCloseBtn:hover{background:#e81123" in dlg.styleSheet()  # 关闭按钮悬停红色
    setTheme(Theme.LIGHT)                                                # 切换主题实时同步
    qapp.processEvents()
    assert _lum(_title_pixel(dlg)) > 0.8
    fg = dlg.titleBar.titleLabel.palette().color(QPalette.ColorRole.WindowText)
    assert _lum(fg) < 0.3
    dlg.close()


def test_multichart_picker_also_frameless(qapp):
    from qfluentwidgets import Theme, setTheme
    from cryptotrading.ui.pages.multi_chart import MultiChartPage
    from cryptotrading.ui.pages.symbol_picker import SymbolPicker
    setTheme(Theme.DARK)
    page = MultiChartPage()
    dlg = SymbolPicker("okx", page.cells[1])
    _show(qapp, dlg)
    assert dlg.isWindow() and dlg.windowFlags() & Qt.WindowType.FramelessWindowHint
    assert _lum(_title_pixel(dlg)) < 0.2
    dlg.close()


def test_table_fills_width(qapp):
    from cryptotrading.ui.pages.symbol_picker import SymbolPicker
    dlg = SymbolPicker("okx")
    for w in (520, 760):
        dlg.resize(w, 600)
        dlg.show()
        qapp.processEvents()
        t = dlg.table
        total = sum(t.columnWidth(c) for c in range(t.columnCount()))
        assert abs(total - t.viewport().width()) <= 1, (total, t.viewport().width())
    dlg.close()


def test_title_bar_drag_moves_window(qapp, monkeypatch):
    from cryptotrading.ui.pages.symbol_picker import SymbolPicker
    dlg = SymbolPicker("okx")
    _show(qapp, dlg)
    wh = dlg.windowHandle()
    monkeypatch.setattr(type(wh), "startSystemMove", lambda self: False)   # 回退到手动拖动
    tb = dlg.titleBar
    start = dlg.pos()
    g0 = QPointF(tb.mapToGlobal(tb.rect().center()))
    L, NB = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    tb.mousePressEvent(QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(5, 5), g0, L, L, Qt.KeyboardModifier.NoModifier))
    tb.mouseMoveEvent(QMouseEvent(QEvent.Type.MouseMove, QPointF(45, 35), g0 + QPointF(40, 30), NB, L,
                                  Qt.KeyboardModifier.NoModifier))
    tb.mouseReleaseEvent(QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(45, 35), g0 + QPointF(40, 30), L, NB,
                                     Qt.KeyboardModifier.NoModifier))
    assert dlg.pos() - start == type(start)(40, 30)
    dlg.titleBar.closeBtn.click()
    assert not dlg.isVisible()


def test_dwm_dark_titlebar_calls(qapp, monkeypatch):
    from PySide6.QtWidgets import QWidget
    from cryptotrading.ui import win_titlebar as wt
    calls = []
    w = QWidget()
    # 非 Windows：跳过，不调用
    monkeypatch.setattr(wt, "_dwm_set", lambda h, a, v: calls.append((h, a, v)) or 0)
    monkeypatch.setattr(wt.sys, "platform", "linux")
    assert wt.set_dark_title_bar(w, True) is False and calls == []
    # Windows：属性 20，值 1/0
    monkeypatch.setattr(wt.sys, "platform", "win32")
    assert wt.set_dark_title_bar(w, True) is True
    assert calls[-1] == (int(w.winId()), 20, 1)
    wt.set_dark_title_bar(w, False)
    assert calls[-1] == (int(w.winId()), 20, 0)
    # 旧版 Windows：20 失败则回退 19
    calls.clear()
    monkeypatch.setattr(wt, "_dwm_set", lambda h, a, v: calls.append((h, a, v)) or (0 if a == 19 else -2147024809))
    assert wt.set_dark_title_bar(w, True) is True
    assert [c[1] for c in calls] == [20, 19]


def test_dwm_applied_on_show_and_theme_switch(qapp, monkeypatch):
    from qfluentwidgets import Theme, setTheme
    from cryptotrading.ui import win_titlebar as wt
    from cryptotrading.ui.pages.symbol_picker import SymbolPicker
    calls = []
    monkeypatch.setattr(wt, "_dwm_set", lambda h, a, v: calls.append((h, a, v)) or 0)
    monkeypatch.setattr(wt.sys, "platform", "win32")
    monkeypatch.setattr(wt, "_installed", None)
    setTheme(Theme.DARK)
    try:
        assert wt.install(qapp) is True
        dlg = SymbolPicker("okx")
        _show(qapp, dlg)
        hwnd = int(dlg.winId())
        assert (hwnd, 20, 1) in calls                       # 显示时按深色设置
        calls.clear()
        setTheme(Theme.LIGHT)                               # 切换主题对所有顶层窗口重设
        qapp.processEvents()
        assert (hwnd, 20, 0) in calls
        dlg.close()
    finally:
        qapp.removeEventFilter(wt._installed)
