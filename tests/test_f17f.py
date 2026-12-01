# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F17f 合约数据页十字光标与悬停数值。"""
from datetime import datetime

import pytest
from PySide6.QtCore import QEvent, QPointF

from cryptotrading.ui.pages.chart_hover import abbr, fmt_abbr, fmt_pct4, fmt_ratio2, fmt_time


def _page(qapp, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")
    from cryptotrading.ui.pages.derivatives_page import DerivativesPage
    p = DerivativesPage()
    p.resize(1000, 900)
    p.show()
    p.load()
    for _ in range(5):
        qapp.processEvents()
    return p


def _move_to(qapp, plot, x, y):
    vb = plot.getPlotItem().getViewBox()
    plot.scene().sigMouseMoved.emit(vb.mapViewToScene(QPointF(x, y)))
    qapp.processEvents()


def test_formatters():
    assert abbr(82345.12) == "82.35K"
    assert abbr(1_234_567) == "1.23M"
    assert abbr(512.5) == "512.50"
    assert fmt_abbr("BTC")(82345.12) == "82.35K BTC（82,345.12）"
    assert fmt_pct4(0.0123456) == "+0.0123%"
    assert fmt_ratio2(1.256) == "1.26"
    ts = 1731200000
    assert fmt_time(ts) == datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


@pytest.mark.parametrize("key", ["funding", "oi", "ls"])
def test_hover_shows_time_and_value(qapp, monkeypatch, key):
    from cryptotrading.ui.pages.derivatives_page import oi_unit
    p = _page(qapp, monkeypatch)
    d = p.data
    hist = {"funding": d.funding_hist, "oi": d.oi_hist, "ls": d.ls_hist}[key]
    i = len(hist) // 2
    t_ms, v = hist[i]
    x = t_ms / 1000
    plot, hover = p.plots[key], p.hovers[key]
    # 鼠标略偏离数据点 → 应吸附到最近点
    _move_to(qapp, plot, x + 60, 0 if key == "funding" else v)
    txt = hover.text()
    assert fmt_time(x) in txt
    expect = {"funding": fmt_pct4(v * 100), "oi": fmt_abbr(oi_unit(d.exchange, d.symbol))(v), "ls": fmt_ratio2(v)}[key]
    assert expect in txt
    assert hover.index == i
    assert hover.vLine.isVisible() and hover.hLine.isVisible() and hover.label.isVisible()
    assert hover.vLine.value() == pytest.approx(x)
    # 高亮点在该数据点
    spot = hover.spots.data[0]
    assert spot["x"] == pytest.approx(x)
    # 鼠标离开 → 隐藏
    qapp.sendEvent(plot.viewport(), QEvent(QEvent.Type.Leave))
    assert not hover.label.isVisible() and not hover.vLine.isVisible() and hover.text() == ""


def test_hover_outside_plot_hides(qapp, monkeypatch):
    p = _page(qapp, monkeypatch)
    h = p.hovers["oi"]
    h.hover_index(3)
    assert h.label.isVisible()
    p.plots["oi"].scene().sigMouseMoved.emit(QPointF(-500, -500))
    assert not h.label.isVisible()


def test_axes_and_theme(qapp, monkeypatch):
    import pyqtgraph as pg
    from qfluentwidgets import Theme, setTheme
    p = _page(qapp, monkeypatch)
    assert isinstance(p.plots["oi"].getAxis("bottom"), pg.DateAxisItem)
    assert p.plots["oi"].getAxis("left").tickStrings([82000], 1, 1000) == ["82.0K"]
    assert p.plots["funding"].getAxis("left").tickStrings([0.01], 1, 0.001) == ["0.010%"]
    setTheme(Theme.DARK)
    p.apply_theme()
    assert p.hovers["oi"].theme["text"].lower() == "#e6e8eb"
    setTheme(Theme.LIGHT)
    p.apply_theme()
    assert p.hovers["oi"].theme["text"].lower() == "#1f2328"


def test_oi_unit():
    from cryptotrading.ui.pages.derivatives_page import oi_unit
    assert oi_unit("binance", "ETH/USDT") == "ETH"
    assert oi_unit("okx", "BTC/USDT") == "USD"
