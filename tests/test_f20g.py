# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import os
os.environ["CRYPTOTRADING_DEMO"] = "1"
import pytest
from cryptotrading.core.strategy.arbitrage import (
    ArbConfig, ArbManager, ArbPosition, DemoProvider, LegFailed, LiveProvider, PaperGateway, Snap, KINDS,
    auto_earn, build_opportunities, current_annual, filter_opps, parse_binance_premium, parse_bybit_tickers)

NOW = 1_700_000_000


def snap(ex, coin="BTC", spot=100.0, perp=100.0, f=0.0001, interval=8.0, hist=None, futures=None):
    return Snap(ex, coin, spot, perp, f, None, interval, NOW + 3600, hist if hist is not None else [f] * 21,
                futures or [])


def by(ops, kind):
    return [o for o in ops if o.kind == kind]


def test_forward_and_reverse_formulas():
    ops = build_opportunities({("OKX", "BTC"): snap("OKX", f=0.0001, perp=100.1)})
    fw, rv = by(ops, "forward")[0], by(ops, "reverse")[0]
    assert fw.annual == pytest.approx(0.0001 * 3 * 365)
    assert fw.long_leg.market == "spot" and fw.short_leg.market == "perp"
    assert fw.spread == pytest.approx(0.001) and fw.annual7 == pytest.approx(fw.annual)
    assert rv.annual == pytest.approx(-fw.annual) and rv.long_leg.market == "perp"
    # 回本天数 = 开仓手续费(现货 0.1% + 永续 0.05%) / 日收益
    assert fw.payback_days == pytest.approx(0.0015 / (fw.annual / 365))
    assert rv.payback_days is None          # 年化为负不显示回本
    assert len(fw.trend) == 21 and fw.next_ts == NOW + 3600


def test_interval_changes_annual():
    a = build_opportunities({("OKX", "BTC"): snap("OKX", interval=4.0)})
    b = build_opportunities({("OKX", "BTC"): snap("OKX", interval=8.0)})
    assert by(a, "forward")[0].annual == pytest.approx(2 * by(b, "forward")[0].annual)


def test_cross_perp_picks_direction():
    s = {("OKX", "BTC"): snap("OKX", f=0.0003), ("Bybit", "BTC"): snap("Bybit", f=-0.0001)}
    o = by(build_opportunities(s), "cross_perp")
    assert len(o) == 1
    assert o[0].short_leg.exchange == "OKX" and o[0].long_leg.exchange == "Bybit"
    assert o[0].annual == pytest.approx(0.0004 * 3 * 365) and o[0].funding_now == pytest.approx(0.0004)
    assert o[0].annual7 == pytest.approx(o[0].annual)


def test_futures_basis_kinds():
    fut = [("BTC-USDT-近", 30.0, 101.0), ("BTC-USDT-远", 90.0, 104.0)]
    ops = build_opportunities({("OKX", "BTC"): snap("OKX", f=0.0, futures=fut)})
    sf = [o for o in by(ops, "spot_future") if o.short_leg.inst.endswith("近")][0]
    assert sf.annual == pytest.approx(0.01 * 365 / 30) and sf.spread == pytest.approx(0.01)
    ff = by(ops, "future_future")[0]
    assert ff.long_leg.inst.endswith("近") and ff.annual == pytest.approx((104 / 101 - 1) * 365 / 60)
    pf = [o for o in by(ops, "perp_future") if o.long_leg.market == "perp" and o.short_leg.inst.endswith("近")][0]
    assert pf.annual == pytest.approx(0.01 * 365 / 30)       # 资金费为 0 时只剩基差
    # 近月贴水：方向反过来，年化仍为正
    ops2 = build_opportunities({("OKX", "BTC"): snap("OKX", f=0.0, futures=[("n", 30.0, 99.0), ("f", 90.0, 98.0)])})
    f2 = by(ops2, "future_future")[0]
    assert f2.annual > 0 and f2.long_leg.inst == "f"


def test_invalid_prices_skipped():
    ops = build_opportunities({("OKX", "BTC"): snap("OKX", spot=0.0, futures=[("x", 0.0, 100.0)])})
    assert by(ops, "forward") == [] and by(ops, "spot_future") == []


def test_auto_earn_best_per_coin_and_filters():
    ops = build_opportunities(DemoProvider(NOW).snapshot())
    auto = auto_earn(ops)
    coins = [o.coin for o in auto]
    assert len(coins) == len(set(coins)) and all(o.annual > 0 and o.kind == "auto" and o.sub_kind for o in auto)
    assert [o.annual for o in auto] == sorted((o.annual for o in auto), reverse=True)
    assert filter_opps(ops, "forward", search="btc") and all(o.coin == "BTC" for o in filter_opps(ops, "forward", search="btc"))
    ex = filter_opps(ops, "cross_perp", exchange="Bitget")
    assert ex and all("Bitget" in o.exchanges for o in ex)
    fut = filter_opps(ops, "", contract="future")
    assert fut and all("future" in o.contract_types for o in fut)
    assert all(o.kind in KINDS for o in ops)


def test_demo_deterministic_and_drifts():
    a = DemoProvider(NOW).snapshot(); b = DemoProvider(NOW).snapshot()
    assert a[("OKX", "BTC")].funding == b[("OKX", "BTC")].funding
    p = DemoProvider(NOW); p.t = 20
    assert p.snapshot()[("OKX", "BTC")].funding != a[("OKX", "BTC")].funding


def test_parsers_and_live_provider():
    rows = [{"symbol": "BTCUSDT", "markPrice": "100.5", "indexPrice": "100", "lastFundingRate": "0.0001",
             "nextFundingTime": 1700003600000}, {"symbol": "BTCUSDT_240628", "markPrice": "1"}, {"symbol": "X"}]
    s = parse_binance_premium(rows)
    assert list(s) == [("Binance", "BTC")] and s[("Binance", "BTC")].next_ts == 1700003600
    by_ = parse_bybit_tickers({"result": {"list": [{"symbol": "ETHUSDT", "markPrice": "3000", "indexPrice": "2999",
                                                    "fundingRate": "-0.0002", "nextFundingTime": "1700003600000",
                                                    "turnover24h": "1000000"}, {"symbol": "BAD"}]}})
    assert by_[("Bybit", "ETH")].funding == -0.0002 and by_[("Bybit", "ETH")].volume == 1000000.0

    def fetch(url):
        if "binance" in url:
            return rows
        raise OSError("boom")
    lp = LiveProvider(fetch=fetch, exchanges=("Binance",))      # Binance 仅手动选择时请求
    assert ("Binance", "BTC") in lp.snapshot()
    with pytest.raises(ConnectionError):
        LiveProvider(fetch=lambda u: (_ for _ in ()).throw(OSError("x"))).snapshot()
    ops = build_opportunities(lp.snapshot())
    assert by(ops, "forward") and by(ops, "forward")[0].annual7 is None and by(ops, "forward")[0].trend == []


def mgr(tmp_path, **kw):
    return ArbManager(tmp_path / "arb.json", PaperGateway(), **kw)


def one(f=0.0003, futures=None, ex=("OKX",)):
    snaps = {(e, "BTC"): snap(e, f=f, perp=100.0, futures=futures) for e in ex}
    return snaps, build_opportunities(snaps)


def test_open_two_legs_and_pnl(tmp_path):
    m = mgr(tmp_path)
    snaps, ops = one()
    o = by(ops, "forward")[0]
    p = m.open(o, 1000.0)
    assert p.state == "open" and len(m.gw.orders) == 2 and p.qty_long == pytest.approx(5.0, rel=1e-3)
    assert p.fees == pytest.approx(sum(x["fee"] for x in m.gw.orders))
    m.accrue(snaps, 8.0)                          # 空永续收一期费率
    assert p.funding == pytest.approx(0.0003 * 100 * p.qty_short, rel=1e-6) and p.funding > 0
    assert m.mark(p, snaps) == pytest.approx(p.pnl(100.0, 100.0))
    m.close(p, snaps); assert p.state == "closed" and p.reason == "手动平仓"
    assert p.pnl() == pytest.approx(p.funding - p.fees + (p.exit_long - p.entry_long) * p.qty_long
                                    + (p.entry_short - p.exit_short) * p.qty_short)
    # 持久化
    m2 = mgr(tmp_path)
    assert len(m2.positions) == 1 and m2.positions[0].state == "closed" and m2.positions[0].long_leg.market == "spot"


@pytest.mark.parametrize("failing", ["OKX-spot-buy", "OKX-perp-sell"])
def test_one_leg_fails_rolls_back(tmp_path, failing):
    m = mgr(tmp_path)
    m.gw.fail = {failing}
    o = by(one()[1], "forward")[0]
    with pytest.raises(LegFailed, match="已自动回滚"):
        m.open(o, 1000.0)
    assert m.positions == []
    real = [x for x in m.gw.orders]
    assert len(real) == 2 and real[1]["reduce"] and real[0]["side"] != real[1]["side"] \
        and real[0]["qty"] == pytest.approx(real[1]["qty"])


def test_rollback_failure_marks_error(tmp_path):
    m = mgr(tmp_path)
    m.gw.fail = {"OKX-perp-sell"}; m.gw.fail_rollback = True
    with pytest.raises(LegFailed, match="手动"):
        m.open(by(one()[1], "forward")[0], 1000.0)
    assert len(m.positions) == 1 and m.positions[0].state == "error" and "手动" in m.positions[0].note
    with pytest.raises(ValueError):
        m.close(m.positions[0])
    m.remove(m.positions[0]); assert m.positions == []


def test_open_validation_and_live_rejected(tmp_path):
    m = mgr(tmp_path, cfg=ArbConfig(max_notional=500))
    o = by(one()[1], "forward")[0]
    with pytest.raises(ValueError):
        m.open(o, 0)
    with pytest.raises(ValueError, match="上限"):
        m.open(o, 501)
    with pytest.raises(PermissionError):
        m.open(o, 100, live=True)
    with pytest.raises(NotImplementedError):
        m.open(o, 100, live=True, agree_risk=True)
    assert m.positions == [] and m.gw.orders == []


def test_close_failure_keeps_hedge(tmp_path):
    m = mgr(tmp_path)
    p = m.open(by(one()[1], "forward")[0], 1000.0)
    n = len(m.gw.orders)
    orig = m.gw.place
    calls = {"n": 0}

    def flaky(leg, side, qty, price, reduce=False):
        if reduce and leg.market == "perp":
            raise LegFailed("perp 平仓失败")
        return orig(leg, side, qty, price, reduce)
    m.gw.place = flaky
    with pytest.raises(LegFailed, match="持仓保持不变"):
        m.close(p)
    assert p.state == "open"           # 先平的现货腿被重新建回，仍是对冲状态
    assert len(m.gw.orders) > n


def test_auto_close_on_negative_funding(tmp_path):
    m = mgr(tmp_path)
    snaps, ops = one(f=0.0003)
    p = m.open(by(ops, "forward")[0], 1000.0)
    assert current_annual(p, snaps) > 0 and m.check(snaps) == []
    snaps2, _ = one(f=-0.0001)
    done = m.check(snaps2)
    assert done and done[0][1] == "费率转负" and p.state == "closed"
    # 关闭开关则不平仓
    m2 = mgr(tmp_path / "x", cfg=ArbConfig(stop_on_negative=False))
    p2 = m2.open(by(ops, "forward")[0], 1000.0)
    assert m2.check(snaps2) == [] and p2.state == "open"


def test_auto_close_on_spread_converge(tmp_path):
    fut = [("BTC-USDT-近", 30.0, 101.0)]
    snaps, ops = one(f=0.0, futures=fut)
    o = [x for x in by(ops, "spot_future")][0]
    m = mgr(tmp_path)
    p = m.open(o, 1000.0)
    assert p.open_spread == pytest.approx(0.01) and m.check(snaps) == []
    conv = {("OKX", "BTC"): snap("OKX", f=0.0, futures=[("BTC-USDT-近", 5.0, 100.01)])}
    done = m.check(conv)
    assert done and done[0][1] == "价差收敛" and p.state == "closed"


def test_favorites_persist_and_auto_key(tmp_path):
    ops = build_opportunities(DemoProvider(NOW).snapshot())
    m = mgr(tmp_path)
    a = auto_earn(ops)[0]
    assert m.toggle_favorite(a) is True and m.is_favorite(a)
    base = [o for o in ops if o.kind == a.sub_kind and o.key.split(":", 1)[1] == a.key.split(":", 1)[1]][0]
    assert m.is_favorite(base)                                 # 与底层类型共用收藏
    assert filter_opps(ops, a.sub_kind, favorites=m.favorites, only_favorites=True) == [base]
    assert mgr(tmp_path).favorites == m.favorites
    assert m.toggle_favorite(a) is False and not mgr(tmp_path).favorites


# ---------------- UI ----------------
def test_ui_flow(qapp, tmp_path, monkeypatch):
    from qfluentwidgets import setTheme, Theme
    setTheme(Theme.DARK)
    from cryptotrading.ui.pages.strategy_page import StrategyPage
    page = StrategyPage(favorites={"BTC-USDT"})
    v = page.arbView
    v.manager = ArbManager(tmp_path / "a.json", PaperGateway()); v.reload()
    assert page.menu.count() >= 6 and v.table.rowCount() > 0
    assert "不含手续费" in v.noteLabel.text()
    for k, _ in v.TABS:
        if k == "fav":
            continue
        v.seg.setCurrentItem(k); v._on_seg(k)
        assert v.rows == filter_opps(v.opps, k, "", "", "", v.manager.favorites)[:120]
        assert v.table.rowCount() == len(v.rows) > 0
    v.seg.setCurrentItem("forward"); v._on_seg("forward")
    n = v.table.rowCount()
    v.search.setText("ETH"); v.refresh_table()
    assert 0 < v.table.rowCount() < n and all(o.coin == "ETH" for o in v.rows)
    v.search.setText(""); v.platBox.setCurrentIndex(2); v.refresh_table()
    assert all("Binance" in o.exchanges for o in v.rows)
    v.platBox.setCurrentIndex(0); v.refresh_table()
    # 收藏
    v.seg.setCurrentItem("forward"); v._on_seg("forward")
    v.toggle_fav(v.rows[0]); fav_key = v.rows[0].key
    v.seg.setCurrentItem("fav"); v._on_seg("fav")
    assert [o.key for o in v.rows] == [fav_key] and v.table.rowCount() == 1
    # 立即套利
    monkeypatch.setattr(v, "confirm", lambda *a: True)
    v.seg.setCurrentItem("forward"); v._on_seg("forward")
    v.investEdit.setText("1000")
    pos = v.arbitrage(v.rows[0])
    assert pos and v.posTable.rowCount() == 1
    # 一腿失败回滚
    v.manager.gw.fail = {f"{v.rows[1].short_leg.exchange}-{v.rows[1].short_leg.market}-sell"}
    assert v.arbitrage(v.rows[1]) is None and v.posTable.rowCount() == 1
    v.manager.gw.fail = set()
    # 实盘被拒
    assert v.arbitrage(v.rows[0], live=True) is None
    # 手动平仓
    v.posTable.selectRow(0); v.close_selected()
    assert v.manager.positions[0].state == "closed"
    v.tick()
    v.delete_selected_position()
    setTheme(Theme.LIGHT)


def test_okx_live_default_no_binance():
    from cryptotrading.core.strategy.arbitrage import parse_okx
    funding = {"data": [{"instId": "BTC-USDT-SWAP", "fundingRate": "0.0001", "nextFundingRate": "0.00012",
                         "fundingTime": "1700000000000", "nextFundingTime": "1700028800000"},
                        {"instId": "BTC-USD-SWAP", "fundingRate": "0.1", "fundingTime": "1", "nextFundingTime": "2"},
                        {"instId": "ETH-USDT-SWAP", "fundingRate": "bad"}]}
    marks = {"data": [{"instId": "BTC-USDT-SWAP", "markPx": "65010"}, {"instId": "ETH-USDT-SWAP", "markPx": "3000"}]}
    spots = {"data": [{"instId": "BTC-USDT", "last": "65000", "volCcy24h": "1234567"}]}
    s = parse_okx(funding, marks, spots)
    assert list(s) == [("OKX", "BTC")]
    x = s[("OKX", "BTC")]
    assert (x.spot, x.perp, x.funding, x.predicted, x.interval_h, x.volume) == (65000, 65010, 0.0001, 0.00012, 8.0, 1234567.0)
    urls = []

    def fetch(u):
        urls.append(u)
        if "funding-rate" in u:
            return funding
        return marks if "mark-price" in u else spots if "okx" in u else {"result": {"list": []}}
    lp = LiveProvider(fetch=fetch)
    assert ("OKX", "BTC") in lp.snapshot()
    assert not any("binance" in u for u in urls) and "OKX" in lp.name and "Binance" not in lp.name
    assert lp.enable("Binance") and "Binance" in lp.name and not lp.enable("Binance")
