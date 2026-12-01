# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.core.candle_cache import CandleCache
from cryptotrading.core.models import Candle
from cryptotrading.ui.pages.chart_page import ChartPage


def mk(n0, n1):
    return [Candle(i * 60000, 1, 2, 0.5, 1.5, 10) for i in range(n0, n1)]


def test_cache_roundtrip(tmp_path):
    c = CandleCache(tmp_path / "c.db")
    c.save("okx", "BTC/USDT", "1m", mk(0, 50))
    c.save("okx", "BTC/USDT", "1m", mk(40, 60))  # 重叠去重
    got = c.load("okx", "BTC/USDT", "1m", 10)
    assert [x.ts for x in got] == [i * 60000 for i in range(50, 60)]
    older = c.load("okx", "BTC/USDT", "1m", 5, before=20 * 60000)
    assert [x.ts // 60000 for x in older] == [15, 16, 17, 18, 19]
    assert c.load("okx", "ETH/USDT", "1m") == []


def test_merge_history(qapp):
    p = ChartPage()
    p.candles = mk(100, 120)
    assert p._merge_history(mk(80, 105)) == 20
    assert len(p.candles) == 40 and p.candles[0].ts == 80 * 60000
    assert p._merge_history(mk(80, 90)) == 0
