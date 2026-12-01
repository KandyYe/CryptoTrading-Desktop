# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from PySide6.QtCore import QPointF
from cryptotrading.ui.charts import RadarChart, HeatmapChart, BoxplotChart, FunnelChart
from cryptotrading.ui.charts.stats import box_stats, color_scale


def mk(cls, opt):
    w = cls({"legend": {}, **opt}, dark=True); w.resize(520, 380); return w


def test_radar(qapp, tmp_path):
    w = mk(RadarChart, {"radar": {"indicator": [{"name": n, "max": 100} for n in "ABCDE"]},
                        "series": [{"data": [{"name": "x", "value": [80, 60, 90, 40, 70]}, {"name": "y", "value": [50, 70, 30, 80, 60]}]}]})
    w.grab(); cx, cy, r = w._geo
    poly = w.polygon([100] * 5, cx, cy, r)
    assert poly.size() == 5
    w._hover = w.point(cx, cy, r, 0, 5, 1); assert w.tooltip_lines()[0] == "A"
    w.hidden_series = {0}; w.grab(); assert w.export_png(str(tmp_path / "r.png"))


def test_heatmap(qapp):
    data = [[x, y, x * y] for x in range(4) for y in range(3)]
    w = mk(HeatmapChart, {"xAxis": {"data": list("abcd")}, "yAxis": {"data": list("xyz")},
                          "visualMap": {"min": 0, "max": 6}, "series": [{"data": data, "label": {"show": True}}]})
    w.grab()
    assert w.vrange() == (0.0, 6.0)
    assert color_scale(0).name() == "#313695" and color_scale(1).name() == "#a50026"
    assert color_scale(-5).name() == color_scale(0).name()
    p = QPointF(w._plot.left() + 2, w._plot.bottom() - 2)
    assert w.cell_at(p) == (0, 0)
    w._hover = p; assert w.tooltip_lines() is not None


def test_boxplot(qapp):
    s = box_stats([1, 2, 3, 4, 5, 6, 7, 8, 9, 100])
    assert s[2] == 5.5 and s[5] == [100.0] and s[4] == 9.0
    w = mk(BoxplotChart, {"xAxis": {"data": ["a", "b"]}, "series": [{"data": [[1, 2, 3, 4, 5, 50], [2, 3, 4, 5, 6]]}]})
    w.grab(); x0, x1, _ = w._boxes[0]
    w._hover = QPointF((x0 + x1) / 2, 100); assert w.tooltip_lines() is not None


def test_funnel(qapp):
    w = mk(FunnelChart, {"series": [{"data": [{"name": "a", "value": 30}, {"name": "b", "value": 100}, {"name": "c", "value": 60}]}]})
    assert [d["name"] for d in w.items()] == ["b", "c", "a"]
    w.grab(); assert len(w._rows) == 3
    w.hidden_series = {0}; w.grab(); assert len(w._rows) == 2
    w._hover = QPointF(260, w._rows[0][1] + 2); assert w.tooltip_lines() is not None
