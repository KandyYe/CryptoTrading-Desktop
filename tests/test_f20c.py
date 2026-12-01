# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import os
os.environ["CRYPTOTRADING_DEMO"] = "1"
import pytest
from cryptotrading.core.datahub import demo_candles
from cryptotrading.core.strategy.catalog import BotManager, TEMPLATES, recommend, DISCLAIMER, run_backtest
from cryptotrading.ui.pages.strategy_page import StrategyPage


def cs(s):
    return demo_candles(s, "1h", 300)


def test_recommend_filters():
    allc = recommend(cs)
    assert len(allc) == len(TEMPLATES) and all(c["note"] == DISCLAIMER for c in allc)
    assert {c["tpl"].category for c in recommend(cs, category="震荡赚差价")} == {"震荡赚差价"}
    fav = recommend(cs, favorites={"ETH-USDT"})
    assert fav and all(c["tpl"].symbol == "ETH-USDT" for c in fav)


def test_manager_lifecycle():
    m = BotManager()
    t = TEMPLATES[0]
    with pytest.raises(PermissionError):
        m.create(t, 100, live=True)
    with pytest.raises(NotImplementedError):
        m.create(t, 100, live=True, agree_risk=True)
    with pytest.raises(ValueError):
        m.create(t, 0)
    b = m.create(t, 1000)
    for c in cs(t.symbol):
        m.feed(t.symbol, c.close, c.ts)
    assert b.equity and b.logs
    m.pause(b); assert b.state == "已暂停"
    m.resume(b); m.stop(b, flatten=True)
    assert b.state == "已停止" and abs(b.runner.om.position) < 1e-9
    m.remove(b); assert not m.bots


def test_page(qapp):
    p = StrategyPage(None, favorites={"BTC-USDT"})
    assert len(p.squareView.cards) == len(TEMPLATES)
    p.squareView.favCheck.setChecked(True)
    assert all(c.card["tpl"].symbol == "BTC-USDT" for c in p.squareView.cards)
    p.squareView.favCheck.setChecked(False)
    bot = p.run_template(TEMPLATES[2], 500, dialog=False)
    assert p.stack.currentIndex() == 1 and len(p.botsView.shown) == 1
    p.tick(); p.tick()
    p.botsView.table.selectRow(0)
    assert p.botsView.selected() is bot
    p.botsView.toggle_pause(); assert bot.state == "已暂停"
    p.botsView._act(True); p.botsView.seg.setCurrentItem("running")
    assert p.botsView.shown == []
