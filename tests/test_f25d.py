# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import math
import numpy as np
from cryptotrading.core.strategy import metrics as M
from cryptotrading.core import builtin_backtest as BB
from cryptotrading.core.ft_backtest import FtConfig
from cryptotrading.ui.pages.ft_backtest_page import candles_to_df


class C:
    def __init__(s, ts, o, h, l, c):
        s.ts, s.open, s.high, s.low, s.close, s.volume = ts, o, h, l, c, 1.0


def _candles(n=300):
    r = np.random.default_rng(1); p = 100 + np.cumsum(r.normal(0, 1, n))
    return [C(1700000000000 + i * 4 * 3600_000, p[i], p[i] + 1, p[i] - 1, p[i] + 0.3) for i in range(n)]


def test_timestamps_ms_and_annual_sane():
    cs = _candles()
    df = candles_to_df(cs)
    from cryptotrading import strategies as st
    key = next(iter(st.load_all()))
    r = BB.run(key, df, FtConfig())
    m = r["metrics"]
    assert abs(m["days"] - 299 * 4 / 24) < 0.01
    for t in r["trades"]:
        assert t["close_ts"] - t["open_ts"] >= 0
        assert t["open_ts"] >= 1700000000000
    assert math.isnan(m["annual"]) or abs(m["annual"]) < 1e6


def test_annual_short_period_nan():
    assert math.isnan(M.annual_return(2000, 1000, 1.0))
    assert math.isnan(M.annual_return(1e9, 1, 8))


def test_hover(qapp):
    from cryptotrading.ui.pages.builtin_view import BuiltinView
    from cryptotrading import strategies as st
    async def fn(sym, per, n):
        return _candles(300)
    v = BuiltinView(candle_fn=fn)
    v.key = next(iter(st.load_all()))
    v.show_result(_candles(300), FtConfig())
    assert "开" in v.hover_info(5)
    assert "权益" in v.equity_hover(5)
    assert v.botBtn.minimumWidth() >= 200
