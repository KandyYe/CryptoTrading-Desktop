# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.core.datahub import demo_candles
from cryptotrading.core.models import Candle
from cryptotrading.ui.pages.chart_page import ChartPage, merge_candle


def test_merge_candle():
    d = [Candle(1000, 1, 2, 0.5, 1.5, 1)]
    merge_candle(d, Candle(1000, 1, 3, 0.5, 2, 2))
    assert len(d) == 1 and d[0].high == 3
    merge_candle(d, Candle(2000, 2, 2, 2, 2, 1))
    assert len(d) == 2
    merge_candle(d, Candle(500, 2, 2, 2, 2, 1))
    assert len(d) == 2


def test_chart_page(qapp):
    pg = ChartPage()
    pg.set_candles(demo_candles("BTC/USDT", "15m", 200))
    assert len(pg.candleItem.candles) == 200
    pg.move_crosshair(10.2, 100.0)
    assert "开" in pg.infoLabel.text()
    pg.on_candle(Candle(pg.candles[-1].ts + 900000, 1, 2, 1, 2, 3))
    assert len(pg.candles) == 201
    pg.period = "1h"
    pg.set_period("1h")
    assert pg.period == "1h"
    assert pg.visible_range()[1] <= 201
