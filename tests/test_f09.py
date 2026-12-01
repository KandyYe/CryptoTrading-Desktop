# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.core import drawings as dw
from cryptotrading.core.datahub import demo_candles
from cryptotrading.ui.pages.chart_page import ChartPage


def test_fib_and_mapping():
    r = dict(dw.fib_prices(100, 200))
    assert r[0.0] == 200 and r[1.0] == 100 and abs(r[0.5] - 150) < 1e-9
    ts = [1000, 2000, 3000]
    assert dw.ts_to_x(ts, 2000, 1000) == 1.0
    assert dw.ts_to_x(ts, 4000, 1000) == 3.0
    assert dw.ts_to_x(ts, 2500, 1000) == 1.5
    assert dw.x_to_ts(ts, 1.5, 1000) == 2500
    assert dw.x_to_ts(ts, 4, 1000) == 5000


def test_store_roundtrip(tmp_path):
    st = dw.DrawingStore(tmp_path / "d.json")
    st.set("okx", "BTC/USDT", [dw.Drawing("trend", [(1, 2.0), (3, 4.0)])])
    got = dw.DrawingStore(tmp_path / "d.json").get("okx", "BTC/USDT")
    assert got[0].kind == "trend" and got[0].points == [(1, 2.0), (3, 4.0)]


def test_chart_drawing(qapp):
    pg = ChartPage()
    pg.set_candles(demo_candles("BTC/USDT", "15m", 200))
    pg.set_tool("trend")
    pg.add_point(50, 100.0)
    assert not pg.drawings and len(pg.pending) == 1
    pg.add_point(80, 120.0)
    assert len(pg.drawings) == 1
    pg.set_tool("hline"); pg.add_point(60, 110.0)
    pg.set_tool("fib"); pg.add_point(10, 100.0); pg.add_point(90, 130.0)
    assert len(pg.drawings) == 3 and pg.drawItems
    pg.undo_drawing()
    assert len(pg.drawings) == 2
    pg.clear_drawings()
    assert not pg.drawings
