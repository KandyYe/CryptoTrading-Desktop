# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""启动/实时刷新性能（第二轮）：K线推送节流 + 指标就地更新、市场页隐藏时不填表、启动日志。"""
import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _wait(cond, timeout=2.0):
    import time
    from PySide6.QtWidgets import QApplication
    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if cond():
            return
        time.sleep(0.01)
    raise AssertionError("timeout")


_keep = []


@pytest.fixture
def chart(qapp):
    from cryptotrading.ui.pages.chart_page import ChartPage
    from cryptotrading.core.datahub import demo_candles
    p = ChartPage()
    _keep.append(p)
    p.mainEnabled = ["MA", "VEGAS", "DC"]
    p.subIndicator = "MACD"
    p.set_candles(demo_candles("BTC/USDT", "1h", 300))
    return p


def _curve_ys(items):
    out = []
    for it in items:
        if hasattr(it, "getData"):
            y = it.getData()[1]
            out.append(np.nan_to_num(np.asarray(y, dtype=float)))
    return out


def test_fast_update_reuses_items_and_matches_full_rebuild(chart):
    from cryptotrading.core.models import Candle
    items_before = list(chart.mainItems) + list(chart.subItems)
    last = chart.candles[-1]
    chart.on_candle(Candle(last.ts, last.open, last.high * 1.05, last.low, last.high * 1.04, last.volume + 5))
    _wait(lambda: not chart._tickTimer.isActive())
    # 同一根K线：图元复用，不重建
    assert list(chart.mainItems) + list(chart.subItems) == items_before
    fast = _curve_ys(chart.mainItems) + _curve_ys(chart.subItems)
    chart._update_indicators()   # 强制完整重建
    full = _curve_ys(chart.mainItems) + _curve_ys(chart.subItems)
    assert len(fast) == len(full)
    for a, b in zip(fast, full):
        assert np.allclose(a, b)


def test_ticks_are_coalesced(chart):
    from cryptotrading.core.models import Candle
    calls = []
    orig = chart._update_indicators
    chart._update_indicators = lambda fast=False: (calls.append(fast), orig(fast))
    last = chart.candles[-1]
    for i in range(20):
        chart.on_candle(Candle(last.ts, last.open, last.high, last.low, last.close + i, last.volume))
    _wait(lambda: not chart._tickTimer.isActive())
    assert len(calls) == 1
    assert chart.candles[-1].close == last.close + 19


def test_new_bar_triggers_full_refresh(chart):
    from cryptotrading.core.models import Candle
    last = chart.candles[-1]
    n = len(chart.candles)
    step = last.ts - chart.candles[-2].ts
    chart.on_candle(Candle(last.ts + step, last.close, last.close, last.close, last.close, 1))
    _wait(lambda: not chart._tickTimer.isActive())
    assert len(chart.candles) == n + 1
    assert len(chart.mainItems[0].getData()[0]) == n + 1


def test_settings_change_rebuilds(chart):
    chart._update_indicators(fast=True)
    plan = chart._indPlan
    chart.subIndicator = "RSI"
    chart._update_indicators(fast=True)   # 结构变了：必须完整重建
    assert chart._indPlan is not plan
    assert chart._indPlan["hist"] is None


def test_market_page_hidden_does_not_fill_table(qapp, monkeypatch):
    from cryptotrading.ui.pages.market_table import MarketTablePage
    p = MarketTablePage("m", "市场", False)
    _keep.append(p)
    loads = []
    monkeypatch.setattr(p, "load", lambda: loads.append(1))
    p.load_when_visible(prefetch_delay_ms=-1)
    assert loads == [] and p._loadOnShow
    p.show()
    _wait(lambda: loads == [1])
    assert not p._loadOnShow


def test_startup_log_marks(tmp_path, monkeypatch):
    from cryptotrading import startup_log
    monkeypatch.setattr(startup_log, "_path", lambda: tmp_path / "startup.log")
    startup_log.mark("阶段A")
    startup_log.mark("阶段B")
    startup_log.flush_marks()
    text = (tmp_path / "startup.log").read_text(encoding="utf-8")
    assert "阶段A" in text and "阶段B" in text
