# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import os
os.environ["CRYPTOTRADING_DEMO"] = "1"
import pytest
from cryptotrading.core.models import Candle
from cryptotrading.core.datahub import demo_candles
from cryptotrading.core.strategy.ai_grid import (make_levels, GridEngine, simulate, recommend_grid, ai_cards,
                                                 GridManager, KINDS, pick_direction, atr_pct)


def C(ts, o, h, l, c):
    return Candle(ts, o, h, l, c, 1.0)


def osc(n=200, base=100.0, amp=5.0):
    import math
    out = []; p = base
    for i in range(n):
        c = base + amp * math.sin(i / 3)
        out.append(C(i * 3600000, p, max(p, c) + 0.3, min(p, c) - 0.3, c)); p = c
    return out


def test_levels():
    a = make_levels(100, 200, 10, "arith"); g = make_levels(100, 200, 10, "geo")
    assert len(a) == 11 and a[1] - a[0] == pytest.approx(10)
    assert g[1] / g[0] == pytest.approx(g[2] / g[1]) and g[-1] == pytest.approx(200)
    with pytest.raises(ValueError):
        make_levels(200, 100, 10)


def test_long_grid_profits_in_range():
    r = simulate(osc(190), 90, 110, 20, "spot", "arith", 1000)
    assert r["return"] > 0 and r["arbs"] > 10 and not r["liquidated"]


def test_directions_trend():
    up = [C(i * 3600000, 100 + i, 101 + i, 99 + i, 100 + i) for i in range(100)]
    long_ = simulate(up, 90, 220, 20, "long", "arith", 1000, 1)["return"]
    short = simulate(up, 90, 220, 20, "short", "arith", 1000, 1)["return"]
    assert long_ > 0 > short
    assert pick_direction(up) == "long"
    dn = list(reversed(up))
    for i, c in enumerate(dn):
        c.ts = i * 3600000
    assert pick_direction(dn) == "short"


def test_neutral_hedge_and_leverage():
    cs = osc()
    for k in ("neutral", "hedge", "leverage", "short"):
        r = simulate(cs, 90, 110, 20, k, "geo", 1000)
        assert r["equity"] and r["max_drawdown"] >= 0
    crash = [C(i * 3600000, 100 - i, 101 - i, 99 - i, 100 - i) for i in range(60)]
    assert simulate(crash, 40, 110, 10, "long", "arith", 1000, 10)["liquidated"]


def test_recommend_and_cards():
    cs = demo_candles("BTC-USDT", "1h", 300)
    rec = recommend_grid(cs, "neutral", 1000)
    assert rec["lo"] < cs[-1].close < rec["hi"] and rec["n"] >= 8
    assert rec["profit_per_grid"] > 0 and 1 <= rec["runtime_days"] <= 60 and rec["term"] in ("短期", "中期")
    assert atr_pct(cs) > 0
    cards = ai_cards(lambda s: demo_candles(s, "1h", 300))
    assert len(cards) == 4 and all(c["kind"] in KINDS for c in cards)
    assert len(ai_cards(lambda s: demo_candles(s, "1h", 300), kind="spot", symbols=["ETH-USDT"])) == 1


def test_manager():
    m = GridManager()
    with pytest.raises(PermissionError):
        m.create("BTC-USDT", "spot", 90, 110, 10, "arith", 100, live=True)
    with pytest.raises(NotImplementedError):
        m.create("BTC-USDT", "spot", 90, 110, 10, "arith", 100, live=True, agree_risk=True)
    b = m.create("BTC-USDT", "hedge", 90, 110, 10, "arith", 1000, start_price=100)
    for c in osc(60):
        m.feed("BTC-USDT", c.close)
    assert b.equity and b.logs and "对冲" in b.title
    m.stop(b); assert b.state == "stopped"
    m.remove(b); assert not m.bots


def test_page_view(qapp):
    from cryptotrading.ui.pages.strategy_page import StrategyPage
    p = StrategyPage(None, favorites={"BTC-USDT"})
    v = p.aiGridView
    assert len(v.cards) == 4 and p.menu.count() >= 4
    assert v.create_from_form() is None  # 未同意风险协议
    v.riskCheck.setChecked(True)
    v.kindBox.setCurrentIndex(4)  # 对冲
    b = v.create_from_form()
    assert b and v.table.rowCount() == 1
    p.tick(); p.tick()
    v.table.selectRow(0); v.stop_selected()
    assert v.manager.bots[0].state == "stopped"
    v.use_rec(v.cards[1].rec); assert v.symbol() == v.cards[1].rec["symbol"]
    v.delete_selected(); assert not v.manager.bots
