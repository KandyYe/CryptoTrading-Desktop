# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import numpy as np
from PySide6.QtCore import QPointF
from cryptotrading.ui.charts import PieChart, Histogram, ScatterChart
from cryptotrading.ui.charts.basic import auto_bins, histogram

DATA = [{"name": "BTC", "value": 50}, {"name": "ETH", "value": 30}, {"name": "SOL", "value": 20}]


def mk(cls, opt):
    w = cls({"legend": {}, **opt}, dark=True); w.resize(500, 360); return w


def test_pie_slices_and_hide(qapp, tmp_path):
    w = mk(PieChart, {"series": [{"type": "pie", "data": DATA}]})
    sl = w.slices()
    assert abs(sum(s[2] for s in sl) - 360) < 1e-6 and abs(sl[0][3] - 0.5) < 1e-9
    w.hidden_series = {0}
    assert abs(w.slices()[0][3] - 0.6) < 1e-9
    assert w.export_png(str(tmp_path / "p.png"))


def test_pie_donut_rose_hover(qapp):
    for extra in ({"radius": ["40%", "70%"]}, {"roseType": "radius", "radius": ["10%", "70%"]}):
        w = mk(PieChart, {"series": [{"type": "pie", "data": DATA, **extra}]})
        w.grab()
        cx, cy, r0, r1 = w._geo
        w._hover = QPointF(cx + (r0 + r1) / 2, cy - 1); w._hover_idx = w.index_at(w._hover)
        assert w._hover_idx == 0
        assert w.tooltip_lines() is not None
        w.grab()
        assert w.index_at(QPointF(0, 0)) is None


def test_bins():
    rng = np.random.default_rng(1)
    d = rng.normal(size=1000)
    assert auto_bins(d) == 11
    assert auto_bins(d, "fd") > 11
    c, e = histogram(d, 20)
    assert len(c) == 20 and sum(c) == 1000 and len(e) == 21
    assert histogram([], 5) == ([], [])


def test_histogram_widget(qapp, tmp_path):
    d = list(np.random.default_rng(2).normal(size=300))
    w = mk(Histogram, {"series": [{"data": d}]})
    assert len(w.counts) == auto_bins(d) and sum(w.counts) == 300
    w.set_bins(12); assert len(w.counts) == 12
    w.set_bins("fd"); assert w.counts
    assert w.export_png(str(tmp_path / "h.png"))


def test_scatter_bubble(qapp, tmp_path):
    w = mk(ScatterChart, {"series": [{"name": "a", "data": [[1, 2], [2, 3], [3, 5]]},
                                     {"name": "b", "data": [[1, 1, 5], [2, 4, 20]]}]})
    w.grab()
    assert w.nearest() is None
    w._hover = QPointF(w._mx(2), w._my(4)); assert w.nearest()[0] == 1
    assert w.tooltip_lines() and len(w.tooltip_lines()[1]) == 2
    w.hidden_series = {1}; w.grab()
    assert w.export_png(str(tmp_path / "s.png"))
    e = mk(ScatterChart, {"series": []}); assert e.is_empty(); e.grab()
