# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.ui.pages.multi_chart import MultiChartPage, grid_positions


def test_positions():
    assert grid_positions("1") == [(0, 0)]
    assert grid_positions("2") == [(0, 0), (0, 1)]
    assert grid_positions("4") == [(0, 0), (0, 1), (1, 0), (1, 1)]


def test_multi(qapp, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")
    p = MultiChartPage()
    assert len(p.visible_cells()) == 4
    assert len({c.symbol for c in p.cells}) == 4
    p.set_layout("2")
    assert len(p.visible_cells()) == 2
    p.set_layout("1")
    assert len(p.visible_cells()) == 1
    p.close()
