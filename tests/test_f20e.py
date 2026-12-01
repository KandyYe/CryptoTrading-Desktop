# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import os
os.environ["CRYPTOTRADING_DEMO"] = "1"
import pytest
from cryptotrading.core.models import Candle
from cryptotrading.core.datahub import demo_candles
from cryptotrading.core.strategy.dca import (DcaConfig, DcaCycle, basket, simulate_dca, simulate_basket,
                                             dca_cards, DcaManager)


def C(i, p):
    return Candle(i * 3600000, p, p, p, p, 1.0)


def test_basket():
    assert len(basket(10)) == 10 and basket(50)[0] == "BTC-USDT" and len(set(basket(50))) == 50
    assert basket(0, ["eth", "SOL-USDT"]) == ["ETH-USDT", "SOL-USDT"]
    with pytest.raises(ValueError):
        basket(7)


def test_validate():
    with pytest.raises(ValueError):
        DcaConfig(market="spot", side="short").validate()
    with pytest.raises(ValueError):
        DcaConfig(first=0).validate()
    assert DcaConfig(market="spot", leverage=5).validate().leverage == 1.0


def test_long_add_and_tp():
    c = DcaCycle(DcaConfig(first=100, gap=2, mult=2, max_times=2, tp=1).validate(), 1000)
    assert c.on_price(100) == "open"
    assert c.on_price(97) == "add"     # 加仓 200
    assert c.avg < 99 and c.avg > 97
    assert c.on_price(c.avg * 1.011) == "tp"
    assert c.cycles == 1 and c.wins == 1 and c.equity() > 1000


def test_max_times_and_stop_loss():
    c = DcaCycle(DcaConfig(first=10, gap=1, mult=1, max_times=1, tp=50, sl=5).validate(), 1000)
    c.on_price(100); assert c.on_price(98.9) == "add"
    assert c.on_price(97.5) is None   # 已到最大次数
    assert c.on_price(c.avg * 0.9) == "sl"
    assert c.equity() < 1000


def test_short_profits_on_drop():
    cfg = DcaConfig(first=100, gap=2, mult=1, max_times=0, tp=2, side="short", market="swap", leverage=2).validate()
    c = DcaCycle(cfg, 1000)
    c.on_price(100)
    assert c.on_price(97.9) == "tp" and c.equity() > 1000


def test_simulate_and_basket_deterministic():
    cs = demo_candles("ETH-USDT", "1h", 300)
    a = simulate_dca(cs, DcaConfig(), 1000); b = simulate_dca(cs, DcaConfig(), 1000)
    assert a["return"] == b["return"] and len(a["equity"]) == 300
    r = simulate_basket(lambda s: demo_candles(s, "1h", 200), basket(10), DcaConfig(first=10), 1000)
    assert len(r["symbols"]) == 10 and len(r["equity"]) == 200


def test_cards_filters():
    f = lambda s: demo_candles(s, "1h", 120)
    allc = dca_cards(f)
    assert len(allc) == 5 and all("不代表实盘" in c["note"] for c in allc)
    assert all(c["market"] == "swap" for c in dca_cards(f, market="swap"))
    assert [c["side"] for c in dca_cards(f, side="short")] == ["short"]
    assert dca_cards(f, coin="ZZZ") == []


def test_manager_paper_only():
    m = DcaManager()
    cfg = DcaConfig(first=10)
    with pytest.raises(PermissionError):
        m.create(["BTC-USDT"], cfg, 100, live=True)
    with pytest.raises(NotImplementedError):
        m.create(["BTC-USDT"], cfg, 100, live=True, agree_risk=True)
    with pytest.raises(ValueError):
        m.create(["BTC-USDT", "ETH-USDT"], DcaConfig(first=80), 100)
    b = m.create(["BTC-USDT", "ETH-USDT"], cfg, 100)
    m.feed("BTC-USDT", 100); m.feed("BTC-USDT", 90)
    assert b.logs and b.pnl != 0 or b.equity
    m.stop(b); m.feed("BTC-USDT", 50); n = len(b.equity); m.feed("BTC-USDT", 40)
    assert len(b.equity) == n
    m.remove(b); assert not m.bots


def test_dca_view(qapp):
    from cryptotrading.ui.pages.strategy_page import StrategyPage
    pg = StrategyPage(favorites={"BTC-USDT"})
    v = pg.dcaView
    assert "全币种 DCA" in pg.MENU and len(v.cards) == 5
    v.fMarket.setCurrentIndex(2); assert all(c.rec["market"] == "swap" for c in v.cards)
    v.fMarket.setCurrentIndex(0)
    assert v.create_from_form() is None  # 未勾选协议
    v.riskCheck.setChecked(True)
    b = v.create_from_form()
    assert b and len(b.symbols) == 10
    pg.menu.setCurrentRow(3); pg.tick(); pg.tick()
    assert v.table.rowCount() == 1
    assert v.preview()["cycles"] >= 0
