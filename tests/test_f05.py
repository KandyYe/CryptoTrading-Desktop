# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import numpy as np
from cryptotrading.core import indicators as ind
from cryptotrading.core.datahub import demo_candles
from cryptotrading.ui.pages.chart_page import ChartPage


def test_ma_ema():
    x = np.arange(1, 11, dtype=float)
    m = ind.ma(x, 3)
    assert np.isnan(m[1]) and m[2] == 2 and m[-1] == 9
    assert ind.ema(x, 3)[0] == 1


def test_boll_macd_rsi_kdj():
    x = np.cumsum(np.random.default_rng(1).normal(size=100)) + 100
    mid, up, lo = ind.boll(x)
    assert (up[19:] >= mid[19:]).all() and (lo[19:] <= mid[19:]).all()
    dif, dea, h = ind.macd(x)
    assert np.allclose(h, 2 * (dif - dea))
    r = ind.rsi(x)
    assert np.nanmin(r) >= 0 and np.nanmax(r) <= 100
    assert ind.rsi(np.arange(30.0))[-1] == 100
    k, d, j = ind.kdj(x + 1, x - 1, x)
    assert np.allclose(j, 3 * k - 2 * d)


def test_chart_indicators(qapp):
    pg = ChartPage()
    pg.set_candles(demo_candles("BTC/USDT", "15m", 200))
    for m in ("无", "MA", "EMA", "BOLL"):
        pg.set_main_indicator(m)
        assert len(pg.mainItems) == {"无": 0, "MA": 5, "EMA": 2, "BOLL": 3}[m]   # F17p 默认 MA5/10/20/30/60、EMA12/26
    for s in ("MACD", "RSI", "KDJ"):
        pg.set_sub_indicator(s)
        assert pg.subItems
    assert "K " in pg.indicator_text(150)
