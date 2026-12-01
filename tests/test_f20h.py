# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import os
os.environ["CRYPTOTRADING_DEMO"] = "1"
import pytest
from cryptotrading.core.strategy.copytrade import (CopyEngine, CopySettings, Trader, demo_signal, demo_traders,
                                                   fetch_okx, filter_traders, parse_okx_lead_traders)

DAY = 86400000


def trader(i="t1", market="swap", name="老K"):
    return Trader(i, name, "OKX", market, 0.1, 0.6, 1e5, 1000.0, 10, [0.0, 0.1], ["BTC-USDT"])


def ev(action="open", side="long", px=100.0, sym="BTC-USDT", n=1000.0):
    return {"action": action, "symbol": sym, "side": side, "price": px, "trader_notional": n, "k": 1}


def eng(tmp_path):
    return CopyEngine(tmp_path / "c.json")


def test_demo_traders_and_filters():
    ts = demo_traders()
    assert len(ts) > 20 and len({t.id for t in ts}) == len(ts)
    assert {t.market for t in ts} == {"swap", "spot"} and {t.exchange for t in ts} >= {"OKX", "Binance"}
    sw = filter_traders(ts, "swap")
    assert sw and all(t.market == "swap" for t in sw)
    assert [t.ret7 for t in sw] == sorted((t.ret7 for t in sw), reverse=True)
    assert all(t.exchange == "Bybit" for t in filter_traders(ts, "", "Bybit"))
    assert all("老" in t.name for t in filter_traders(ts, "", "", "老"))
    wr = filter_traders(ts, "swap", sort="win"); assert [t.win_rate for t in wr] == sorted((t.win_rate for t in wr), reverse=True)
    assert filter_traders(ts, "", "", "", {ts[3].id}, True) == [ts[3]]
    assert filter_traders(ts, "", "", "", None, True) == []


def test_parse_okx_and_missing_fields():
    pts = [{"beginTs": str(1700000000000 + i * DAY), "pnlRatio": str(0.01 * i)} for i in range(10)]
    resp = {"code": "0", "data": [{"dataVer": "1", "ranks": [
        {"uniqueCode": "ABC", "nickName": "老王", "winRatio": "0.65", "aum": "60688.5", "copyTraderNum": "9",
         "pnlRatios": pts, "traderInsts": ["BTC-USDT-SWAP"]},
        {"uniqueCode": "XYZ", "pnlRatios": pts[:3]}, {"nickName": "无编码"}]}]}
    ts = parse_okx_lead_traders(resp)
    assert [t.id for t in ts] == ["okx-ABC", "okx-XYZ"]
    a = ts[0]
    assert a.name == "老王" and a.win_rate == 0.65 and a.lead_size == 60688.5 and a.followers == 9
    assert a.ret7 == pytest.approx((1 + 0.09) / (1 + 0.02) - 1) and a.followers_pnl is None and len(a.curve) == 10
    assert ts[1].ret7 is None and ts[1].name == "XYZ" and ts[1].win_rate is None
    assert fetch_okx(fetch=lambda u: resp)[0].exchange == "OKX"
    with pytest.raises(ConnectionError):
        fetch_okx(fetch=lambda u: {"code": "50011", "msg": "rate limit", "data": []})
    with pytest.raises(ConnectionError):
        fetch_okx(fetch=lambda u: {"code": "0", "data": []})


def test_settings_validate():
    for bad in (dict(mode="x"), dict(amount=0), dict(mode="ratio", ratio=0), dict(max_per_trade=0),
                dict(max_per_trade=500, max_position=100), dict(tp=-1), dict(leverage=0.5), dict(leverage=200)):
        with pytest.raises(ValueError):
            CopySettings(**bad).validate()
    assert CopySettings().validate().mode == "fixed"


def test_fixed_and_ratio_sizing_caps(tmp_path):
    e = eng(tmp_path)
    f = e.follow(trader(), CopySettings(mode="fixed", amount=100, max_per_trade=60, max_position=1000))
    assert e.on_signal(f, ev()) == "opened" and f.positions[0].notional == 60       # 单笔上限
    f2 = e.follow(trader("t2"), CopySettings(mode="ratio", ratio=0.1, max_per_trade=500, max_position=1000))
    assert e.on_signal(f2, ev(n=2000)) == "opened" and f2.positions[0].notional == 200  # 2000×0.1
    assert f2.positions[0].qty == pytest.approx(2.0)


def test_max_position_skips(tmp_path):
    e = eng(tmp_path)
    f = e.follow(trader(), CopySettings(amount=100, max_per_trade=100, max_position=250))
    assert [e.on_signal(f, ev()) for _ in range(3)] == ["opened", "opened", "skipped:超过最大持仓"]
    assert len(f.positions) == 2 and f.skipped == 1 and "超过最大持仓" in f.logs[-1]


def test_close_pnl_long_short_and_fees(tmp_path):
    e = eng(tmp_path)
    f = e.follow(trader(), CopySettings(amount=1000, max_per_trade=1000, max_position=5000))
    e.on_signal(f, ev("open", "long", 100)); assert e.on_signal(f, ev("close", "long", 110)) == "closed"
    assert f.realized == pytest.approx(100.0) and f.positions == [] and f.fees == pytest.approx(1000 * 0.0005 + 1100 * 0.0005)
    e.on_signal(f, ev("open", "short", 100)); e.on_signal(f, ev("close", "short", 90))
    assert f.realized == pytest.approx(200.0)
    assert e.on_signal(f, ev("close", "long", 90)) == "ignored"       # 无对应持仓
    assert f.pnl == pytest.approx(f.realized - f.fees) and f.trades == 2


def test_leverage_scales_notional(tmp_path):
    e = eng(tmp_path)
    f = e.follow(trader(), CopySettings(amount=100, max_per_trade=100, max_position=1000, leverage=5))
    e.on_signal(f, ev("open", "long", 100))
    assert f.positions[0].qty == pytest.approx(5.0) and f.positions[0].notional == 500
    e.on_price(f, {"BTC-USDT": 110}); assert f.unrealized() == pytest.approx(50.0)


def test_tp_sl(tmp_path):
    e = eng(tmp_path)
    f = e.follow(trader(), CopySettings(amount=100, max_per_trade=100, max_position=1000, tp=5, sl=2))
    e.on_signal(f, ev("open", "long", 100)); e.on_signal(f, ev("open", "short", 100))
    assert e.on_price(f, {"BTC-USDT": 101}) == []
    hits = e.on_price(f, {"BTC-USDT": 98})        # 多头 -2% 止损；空头 +2% 止盈未到
    assert hits == [("BTC-USDT", "止损")] and len(f.positions) == 1 and f.positions[0].side == "short"
    hits = e.on_price(f, {"BTC-USDT": 94})        # 空头 +6% 止盈
    assert hits == [("BTC-USDT", "止盈")] and f.positions == []


def test_stop_resume_flatten_remove_and_duplicates(tmp_path):
    e = eng(tmp_path)
    t = trader()
    f = e.follow(t, CopySettings())
    with pytest.raises(ValueError, match="已在跟单"):
        e.follow(t, CopySettings())
    e.on_signal(f, ev("open", "long", 100))
    with pytest.raises(ValueError, match="先停止"):
        e.remove(f)
    f.last_price["BTC-USDT"] = 105
    e.stop(f, close_all=True)
    assert f.state == "stopped" and f.positions == [] and f.realized > 0
    assert e.on_signal(f, ev()) == "ignored" and e.on_price(f, {"BTC-USDT": 1}) == []
    e.resume(f); assert f.state == "running"
    e.stop(f); e.remove(f); assert e.follows == []
    e.follow(t, CopySettings())            # 停止后可再次跟单


def test_live_rejected_and_persist(tmp_path):
    e = eng(tmp_path)
    with pytest.raises(PermissionError):
        e.follow(trader(), CopySettings(), live=True)
    with pytest.raises(NotImplementedError):
        e.follow(trader(), CopySettings(), live=True, agree_risk=True)
    assert e.follows == []
    f = e.follow(trader(), CopySettings(amount=100, max_per_trade=100))
    e.on_signal(f, ev("open", "long", 100)); e.toggle_favorite(trader("t9"))
    e2 = eng(tmp_path)
    assert len(e2.follows) == 1 and e2.follows[0].positions[0].entry == 100 and e2.favorites == {"t9"}
    assert e2.follows[0].trader.name == "老K" and e2.follows[0].settings.amount == 100
    (tmp_path / "c.json").write_text("{坏", "utf-8")
    assert eng(tmp_path).follows == []
    # 文件中不应出现任何密钥字段
    assert "secret" not in (tmp_path / "c.json").read_text("utf-8").lower() if (tmp_path / "c.json").exists() else True


def test_demo_signal_deterministic():
    t = demo_traders()[0]
    px = lambda s, k: 100.0 + k
    a = [demo_signal(t, k, px) for k in range(60)]
    assert a == [demo_signal(t, k, px) for k in range(60)]
    got = [x for x in a if x]
    assert got and {x["action"] for x in got} == {"open", "close"} and all(x["symbol"] in t.symbols for x in got)
    spot = next(x for x in demo_traders() if x.market == "spot")
    assert all(x["side"] == "long" for x in (demo_signal(spot, k, px) for k in range(200)) if x)


def test_ui_flow(qapp, tmp_path, monkeypatch):
    from qfluentwidgets import setTheme, Theme
    setTheme(Theme.DARK)
    from cryptotrading.ui.pages.strategy_page import StrategyPage
    from cryptotrading.ui.pages.copy_view import FollowDialog
    page = StrategyPage(favorites={"BTC-USDT"})
    v = page.copyView
    v.engine = CopyEngine(tmp_path / "ui.json"); v.reload(); v.refresh_my()
    assert page.menu.count() >= 7 and v.table.rowCount() > 0 and all(t.market == "swap" for t in v.rows)
    v.seg.setCurrentItem("spot"); v._on_seg()
    assert v.table.rowCount() > 0 and all(t.market == "spot" for t in v.rows)
    v.search.setText("zzz无"); v.refresh_table(); assert v.table.rowCount() == 0 and v.tableBox.stack.currentWidget() is v.empty
    v.search.setText(""); v.platBox.setCurrentIndex(2); v.refresh_table()
    assert all(t.exchange == "Binance" for t in v.rows)
    v.platBox.setCurrentIndex(0); v.refresh_table()
    t0 = v.rows[0]; v.toggle_fav(t0); v.favCheck.setChecked(True)
    assert v.rows == [t0]; v.favCheck.setChecked(False)
    # 对话框校验
    d = FollowDialog(t0)
    d.amountEdit.setText("0"); s = d.settings()
    with pytest.raises(ValueError):
        s.validate()
    d.amountEdit.setText("200"); d.capEdit.setText("300"); d.maxEdit.setText("900")
    assert d.settings().validate().amount == 200
    f = v.start_follow(t0, d.settings())
    assert f and v.seg.currentRouteKey() == "mine" and v.myTable.rowCount() == 1
    assert v.start_follow(t0, d.settings()) is None            # 重复
    assert v.start_follow(trader("zz"), CopySettings(), live=True) is None
    for _ in range(120):
        v.tick()
    assert f.trades > 0 or f.logs
    monkeypatch.setattr(v, "confirm", lambda *a: True)
    v.myTable.selectRow(0); v.toggle_selected(); assert f.state == "stopped"
    v.flatten_selected(); v.delete_selected(); assert v.myTable.rowCount() == 0
    setTheme(Theme.LIGHT)
