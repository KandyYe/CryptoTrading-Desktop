# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.ui.charts import GaugeChart, GAUGE_PRESETS
from cryptotrading.ui.charts.gauge import value_to_angle, segment_color


def test_angle_mapping_and_clamp():
    assert value_to_angle(0, 0, 100, 225, -45) == 225
    assert value_to_angle(100, 0, 100, 225, -45) == -45
    assert value_to_angle(50, 0, 100, 225, -45) == 90
    assert value_to_angle(500, 0, 100, 225, -45) == -45
    assert value_to_angle(-5, 0, 100, 180, 0) == 180


def test_segment_color():
    cs = [[0.3, "a"], [0.7, "b"], [1, "c"]]
    assert segment_color(0.1, cs) == "a" and segment_color(0.5, cs) == "b"
    assert segment_color(1.5, cs) == "c" and segment_color(-1, cs) == "a"


def test_presets_render(qapp, tmp_path):
    for k, opt in {"standard": GAUGE_PRESETS["standard"](62), "progress": GAUGE_PRESETS["progress"](72),
                   "multi": GAUGE_PRESETS["multi"]([20, 55, 80]), "fg": GAUGE_PRESETS["fear_greed"](31)}.items():
        w = GaugeChart(opt, dark=True); w.resize(420, 320)
        assert w.export_png(str(tmp_path / f"{k}.png"))
        assert w.tooltip_lines() is not None


def test_animation_target(qapp):
    w = GaugeChart(GAUGE_PRESETS["standard"](10), dark=True)
    w.set_option(GAUGE_PRESETS["standard"](90))
    assert w._target == [90.0]
    w._anim.stop(); w._anim.setCurrentTime(500)
    assert abs(w._shown[0] - 90) < 1e-6
