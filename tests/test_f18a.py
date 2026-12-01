# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import pytest
from PySide6.QtGui import QColor
from PySide6.QtCore import QPointF
from cryptotrading.ui.charts import LineChart, BarChart, ECHARTS_COLORS
from cryptotrading.ui.charts.cartesian import nice_ticks

CATS = ["Mon", "Tue", "Wed", "Thu"]


def mk(cls, series, **kw):
    w = cls({"xAxis": {"type": "category", "data": CATS}, "series": series, "legend": {}, **kw}, dark=True)
    w.resize(500, 300)
    return w


def test_ticks():
    t = nice_ticks(0, 97)
    assert t[0] <= 0 and t[-1] >= 97


def test_empty_and_loading(qapp, tmp_path):
    w = LineChart({"series": []}); w.resize(300, 200)
    assert w.is_empty() and w.export_png(str(tmp_path / "a.png"))
    w.set_loading(True); w.grab()


def test_palette(qapp):
    w = mk(LineChart, [{"name": "a", "data": [1, 2, 3, 4]}, {"name": "b", "data": [2, 3, 4, 5]}])
    assert w.color_of(0).name() == ECHARTS_COLORS[0] and w.color_of(1).name() == ECHARTS_COLORS[1]


def test_line_smooth_area_stack(qapp, tmp_path):
    w = mk(LineChart, [{"name": "a", "data": [1, 2, 3, 4], "smooth": True, "areaStyle": {}, "stack": "t"},
                       {"name": "b", "data": [2, 1, 2, 1], "stack": "t"}])
    st = w.stacked()
    assert st[1][1] == [3, 3, 5, 5] and st[1][0] == [1, 2, 3, 4]
    assert w.export_png(str(tmp_path / "l.png"))


def test_bar_pos_neg_stack(qapp):
    w = mk(BarChart, [{"name": "a", "data": [1, -2, 3, 4], "stack": "s"}, {"name": "b", "data": [1, -1, -1, 2], "stack": "s"}])
    st = w.stacked()
    assert st[1][0] == [1, -2, 0, 4] and st[1][1] == [2, -3, -1, 6]
    w.grab()


def test_horizontal_and_toggle_and_tooltip(qapp):
    w = BarChart({"yAxis": {"type": "category", "data": CATS}, "xAxis": {}, "legend": {},
                  "series": [{"name": "a", "data": [3, 1, 2, 5]}]}, dark=False)
    w.resize(500, 300); assert w.horizontal(); w.grab()
    w._hover = QPointF(250, 150); w.grab()
    assert w.tooltip_lines() is not None
    w.hidden_series = {0}; assert w.visible() == []; w.grab()
