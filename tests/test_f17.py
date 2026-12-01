# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.core import drawings as dw
from cryptotrading.core.models import Candle
from cryptotrading.ui.pages.chart_page import ChartPage, up_down_colors


def _page(qapp):
    p = ChartPage()
    p.set_candles([Candle(ts=i * 60000, open=100 + i, high=105 + i, low=95 + i, close=102 + i, volume=1) for i in range(50)])
    return p


def test_icon_toolbar_and_tooltips(qapp):
    p = _page(qapp)
    for k in dw.KINDS:
        b = p.toolButtons[k]
        assert dw.KIND_NAMES[k] in b.toolTip() and dw.SHORTCUTS[k] in b.toolTip()
        assert not b.text() and not b.icon().isNull()
    assert p.toolButtons["none"].width() <= 36 and p.toolsPanel.width() <= 40


def test_new_tools_ray_rect(qapp):
    p = _page(qapp)
    for kind in ("ray", "rect"):
        p.set_tool(kind)
        assert p.toolButtons[kind].isChecked()
        p.add_point(10, 110); p.add_point(20, 120)
    assert [d.kind for d in p.drawings][-2:] == ["ray", "rect"]
    n = len(p.drawItems)
    assert n > 0
    p.set_drawings_hidden(True)
    assert len(p.drawItems) == 0
    p.set_drawings_hidden(False)
    p.set_drawings_locked(True)
    cnt = len(p.drawings)
    p.set_tool("trend")
    p.add_point(1, 1)
    assert len(p.drawings) == cnt
    p.clear_drawings()


def test_price_line_and_colors(qapp):
    p = _page(qapp)
    assert abs(p.priceLine.value() - 151) < 1e-6
    assert "151" in p.priceTag.textItem.toPlainText()
    up, down = up_down_colors()
    assert up.name() != down.name()
