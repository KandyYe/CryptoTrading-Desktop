# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F17j：深色模式面板分隔条改为随主题的细线；标题文字随主题；盘口左边距。"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from qfluentwidgets import Theme, setTheme

from cryptotrading.ui.pages.chart_page import ChartPage
from cryptotrading.ui.pages.themed_splitter import ThemedSplitterHandle


def _make_page(qapp, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")
    pg = ChartPage()
    pg.resize(1300, 800)
    pg.show()
    qapp.processEvents()
    return pg


def _handles(pg):
    hs = []
    for sp in (pg.bodySplit, pg.mainSplit):
        for i in range(1, sp.count()):
            hs.append(sp.handle(i))
    return hs


def _line_and_side_pixels(h):
    img = h.grab().toImage()
    r = h.line_rect()
    dpr = img.devicePixelRatio() or 1
    if h.orientation() == Qt.Horizontal:
        line = img.pixelColor(int(r.x() * dpr), int(img.height() / 2))
        side = img.pixelColor(0, int(img.height() / 2))
    else:
        line = img.pixelColor(int(img.width() / 2), int(r.y() * dpr))
        side = img.pixelColor(int(img.width() / 2), 0)
    return line, side


def test_all_handles_are_themed(qapp, monkeypatch):
    pg = _make_page(qapp, monkeypatch)
    hs = _handles(pg)
    assert len(hs) == 4
    assert all(isinstance(h, ThemedSplitterHandle) for h in hs)
    assert 4 <= pg.bodySplit.handleWidth() <= 6 and 4 <= pg.mainSplit.handleWidth() <= 6
    for h in hs:   # 只画 1px 线
        r = h.line_rect()
        assert (r.width() if h.orientation() == Qt.Horizontal else r.height()) == 1


def test_dark_handle_not_white(qapp, monkeypatch):
    setTheme(Theme.DARK)
    try:
        pg = _make_page(qapp, monkeypatch)
        for h in _handles(pg):
            line, side = _line_and_side_pixels(h)
            assert line.lightness() < 90, line.name()
            assert side.lightness() < 90 or side.alpha() < 30, side.name()   # 两侧不是白条
    finally:
        setTheme(Theme.LIGHT)


def test_light_handle_not_dark(qapp, monkeypatch):
    setTheme(Theme.LIGHT)
    pg = _make_page(qapp, monkeypatch)
    for h in _handles(pg):
        line, _ = _line_and_side_pixels(h)
        assert line.lightness() > 180, line.name()


def test_theme_switch_live(qapp, monkeypatch):
    setTheme(Theme.LIGHT)
    pg = _make_page(qapp, monkeypatch)
    h = _handles(pg)[0]
    light, _ = _line_and_side_pixels(h)
    setTheme(Theme.DARK)
    qapp.processEvents()
    try:
        dark, _ = _line_and_side_pixels(h)
        assert dark.lightness() < light.lightness()
    finally:
        setTheme(Theme.LIGHT)


def _title_ss_has(pg):
    return QColor(pg.title_color()).name(QColor.HexArgb).lower() in pg.titleLabel.styleSheet().lower()


def test_title_color_follows_theme(qapp, monkeypatch):
    pg = _make_page(qapp, monkeypatch)
    assert pg.titleLabel.font().pixelSize() == 18
    setTheme(Theme.DARK)
    qapp.processEvents()
    try:
        assert QColor(pg.title_color()).lightness() > 180
        assert _title_ss_has(pg)
    finally:
        setTheme(Theme.LIGHT)
    qapp.processEvents()
    assert QColor(pg.title_color()).lightness() < 80
    assert _title_ss_has(pg)
    assert pg.titleLabel.font().pixelSize() == 18   # 主题切换后字号不丢


def test_orderbook_left_padding(qapp):
    from cryptotrading.ui.pages.orderbook_panel import PAD_L
    assert PAD_L >= 6
