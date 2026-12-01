# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import pytest
from cryptotrading.core.models import Candle
from cryptotrading.core.strategy.engine import (StrategyBase, StrategyRunner, PaperBroker, RiskConfig, OrderReq,
                                                 ParamError, backtest, StrategyStore)


class Dip(StrategyBase):
    params = {"n": {"type": int, "default": 1, "min": 1, "max": 5}, "qty": {"type": float, "default": 1.0}}

    def on_bar(self, bar):
        if bar.close < bar.open and self.ctx.position == 0:
            self.buy(self.p["qty"])
        elif bar.close > bar.open and self.ctx.position > 0:
            self.sell(self.ctx.position)


def bars(closes):
    return [Candle(i * 86400000, c - 1 if i % 2 == 0 else c + 1, c, c, c, 1) for i, c in enumerate(closes)]


def test_params():
    with pytest.raises(ParamError):
        Dip(None, n=9)
    with pytest.raises(ParamError):
        Dip(None, zzz=1)
    assert Dip(None).p["n"] == 1


def test_idempotent_and_risk():
    r = StrategyRunner(Dip, "BTC", risk=RiskConfig(max_position_value=100, max_orders_per_min=2))
    r.start(); r.ctx.price = 50
    o1 = r.om.place(OrderReq("BTC", "buy", 1, client_id="x"), 50)
    assert r.om.place(OrderReq("BTC", "buy", 1, client_id="x"), 50) is o1 and len(r.om.trades) == 1
    o2 = r.om.place(OrderReq("BTC", "buy", 5, client_id="y"), 50)
    assert o2.status == "rejected" and "持仓" in o2.reason
    r.om.place(OrderReq("BTC", "sell", 1), 50)
    assert r.om.place(OrderReq("BTC", "sell", 1), 50).status == "rejected"


def test_daily_loss_halt_and_flatten():
    r = StrategyRunner(Dip, "BTC", risk=RiskConfig(1e6, max_daily_loss=5, max_orders_per_min=99),
                       gateway=PaperBroker(0, 0))
    r.start(); r.ctx.price = 100
    r.om.place(OrderReq("BTC", "buy", 1), 100)
    r.ctx.price = 90
    r.om.place(OrderReq("BTC", "sell", 1), 90)
    assert r.risk.halted
    r2 = StrategyRunner(Dip, "BTC", gateway=PaperBroker(0, 0)); r2.start(); r2.ctx.price = 10
    r2.om.place(OrderReq("BTC", "buy", 2), 10)
    r2.om.place(OrderReq("BTC", "buy", 1, 9.0), 10.0)  # 价格不穿越挂单
    r2.stop_and_flatten()
    assert r2.om.position == 0 and r2.state == "stopped" and not r2.om.open_orders()


def test_limit_partial():
    b = PaperBroker(0, 0, max_fill_qty=1)
    r = StrategyRunner(Dip, "BTC", gateway=b); r.start(); r.ctx.price = 10
    o = r.om.place(OrderReq("BTC", "buy", 3, 9.0), 10)
    assert o.status == "new"
    r.feed_tick(9.0)
    assert o.status == "partial" and o.filled == 1
    r.feed_tick(9.0); r.feed_tick(9.0)
    assert o.status == "filled" and r.om.position == 3


def test_backtest():
    res = backtest(Dip, bars([100, 98, 103, 99, 105, 101, 108]), capital=1000, fee_rate=0, slippage=0)
    assert len(res.equity) == 7 and res.max_drawdown >= 0
    assert 0 <= res.win_rate <= 1 and res.trades


def test_persist_restore(tmp_path):
    r = StrategyRunner(Dip, "BTC", {"qty": 2}, gateway=PaperBroker(0, 0)); r.start(); r.ctx.price = 10
    r.om.place(OrderReq("BTC", "buy", 2), 10)
    st = StrategyStore(tmp_path / "s.sqlite"); st.save(r)
    out = st.restore({"Dip": Dip}, exchange_position=lambda d: 1.0)
    assert out[0].state == "running" and out[0].om.position == 1.0 and out[0].reconciled
    assert out[0].params["qty"] == 2.0
