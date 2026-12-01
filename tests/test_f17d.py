# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F17d 多图页主图优先：副图压缩、小格默认无副图、可拖动分隔比例按格子保存。"""
from PySide6.QtTest import QTest


def _page(qapp):
    from cryptotrading.ui.pages.multi_chart import MultiChartPage
    m = MultiChartPage()
    m.set_layout("4")
    m.resize(1400, 860)
    m.show()
    QTest.qWait(200)
    return m


def test_four_grid_main_first(qapp):
    m = _page(qapp)
    for cp in m.visible_cells():
        assert cp.splitMode and cp.subToggleBtn.isVisible()
        assert not cp.subVisible  # 4 图默认不显示副图
        H = cp.glw.height()
        main_h = cp.pricePlot.geometry().height()
        assert main_h / H >= 0.60, (main_h, H)
        assert cp.volPlot.geometry().height() < main_h / 3
    # 打开一个副图后主图仍 ≥ 60%，副图（含时间轴）不超过格子 K 线区 35%
    cp = m.cells[0]
    cp.subToggleBtn.click()
    QTest.qWait(100)
    assert cp.subVisible and cp.subPlot.isVisible()
    H = cp.glw.height()
    assert cp.pricePlot.geometry().height() / H >= 0.60
    assert cp.subPlot.geometry().height() / H <= 0.35
    assert cp.volPlot.geometry().height() < cp.subPlot.geometry().height()
    m.close()


def test_split_ratio_saved_and_restored(qapp):
    from cryptotrading.core.multi_layout import MultiChartState
    from cryptotrading.ui.pages.multi_chart import MultiChartPage
    m = _page(qapp)
    cp = m.cells[2]
    cp.set_sub_visible(True)
    cp.set_main_ratio(0.66)
    st = MultiChartState().cell("4", 2)
    assert st["sub"] is True and abs(st["ratio"] - 0.66) < 1e-6
    # 1 图布局的格子 0 不受影响，仍为默认（显示副图）
    assert MultiChartState().cell("1", 0)["sub"] is True
    m.close()
    m2 = MultiChartPage()
    m2.set_layout("4")
    c2 = m2.cells[2]
    assert c2.subVisible and abs(c2.mainRatio - 0.66) < 1e-6
    assert not m2.cells[1].subVisible
    m2.close()


def test_drag_handle_changes_ratio(qapp):
    from PySide6.QtCore import QPoint, Qt
    m = _page(qapp)
    cp = m.cells[3]
    h = cp.splitHandle
    before = cp.mainRatio
    QTest.mousePress(h, Qt.MouseButton.LeftButton, pos=QPoint(10, 3))
    QTest.mouseMove(h, QPoint(10, -40))
    QTest.mouseRelease(h, Qt.MouseButton.LeftButton, pos=QPoint(10, -40))
    assert cp.mainRatio < before
    m.close()


def test_single_chart_unchanged(qapp):
    from cryptotrading.ui.pages.chart_page import ChartPage
    c = ChartPage()
    assert not c.splitMode and c.subToggleBtn.isHidden()
    lay = c.glw.ci.layout
    assert [lay.rowStretchFactor(i) for i in range(3)] == [4, 1, 2]
    assert c.subPlot.isVisible()
    c.close()
