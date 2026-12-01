# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.ui.charts import gallery_data as G


def test_data_builders():
    tk = G.get_demo_tickers(24)
    assert len(G.top_volume(tk)["series"][0]["data"]) == 20
    assert len(G.change_hist(tk)["series"][0]["data"]) == len(tk)
    cl = G.demo_closes()
    h = G.corr_heatmap(cl)
    n = len(cl)
    assert len(h["series"][0]["data"]) == n * n
    assert all(d[2] == 1.0 for d in h["series"][0]["data"] if d[0] == d[1])
    assert G.corr([1, 2, 3, 4], [2, 4, 6, 8]) > 0.999 and G.corr([1, 1, 1], [1, 2, 3]) == 0.0
    nl = G.normalized_lines(cl)
    assert all(abs(s["data"][0] - 100) < 1e-6 for s in nl["series"])


def test_page(qapp, tmp_path):
    from cryptotrading.ui.main_window import MainWindow
    w = MainWindow(); w.resize(1300, 820)
    p = w.chartGalleryPage
    assert len(p.cards) >= 14
    p.catList.setCurrentRow(4)
    assert sum(c.isVisibleTo(p.body) for c in p.cards) == 8
    p.catList.setCurrentRow(0)
    w.switchTo(p); w.grab()
    for c in p.cards:
        assert c.chart.export_png(str(tmp_path / f"{c.cls_name}.png"))
    d = p.card("fg").zoom(); assert d.isVisible(); d.close()
    w.close()
