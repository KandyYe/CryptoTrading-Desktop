# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import os
os.environ["CRYPTOTRADING_DEMO"] = "1"
import json
import pytest
from cryptotrading.core.strategy.copytrade import CopySettings
from cryptotrading.core.strategy.dex_copy import (DemoGateway, DexEngine, DexFollow, HLWallet, HyperliquidGateway,
                                                  WalletStore, demo_fills, demo_leaders, fetch_fills, fetch_leaderboard,
                                                  fetch_mids, fills_to_events, parse_leaderboard, valid_address,
                                                  valid_private_key)

ADDR = "0x" + "ab" * 20
KEY = "0x" + "12" * 32
T0 = 1_700_000_000_000


def fill(d, sz="1", px="100", coin="BTC", t=T0 + 1000, oid=1, tid=None, start="0"):
    return {"coin": coin, "px": px, "sz": sz, "side": "B", "time": t, "startPosition": start, "dir": d, "oid": oid,
            "tid": tid if tid is not None else t + oid, "hash": f"0x{oid}"}


def S(**kw):
    base = dict(mode="ratio", ratio=1.0, max_per_trade=10000, max_position=50000)
    base.update(kw)
    return CopySettings(**base)


def eng(tmp_path):
    return DexEngine(tmp_path / "d.json")


def test_validators():
    assert valid_address(ADDR) and not valid_address("0x12") and not valid_address("0x" + "zz" * 20) and not valid_address("")
    assert valid_private_key(KEY) and valid_private_key("12" * 32) and not valid_private_key("12" * 31)


def test_parse_leaderboard_filters_and_sorts():
    def row(a, av, m_roi, name=None):
        return {"ethAddress": a, "accountValue": str(av), "displayName": name, "windowPerformances": [
            ["day", {"pnl": "1", "roi": "0.01", "vlm": "5"}], ["week", {"pnl": "100", "roi": "0.05", "vlm": "5"}],
            ["month", {"pnl": "300", "roi": str(m_roi), "vlm": "5"}], ["allTime", {"pnl": "900", "roi": "1", "vlm": "5"}]]}
    a2, a3, a4 = "0x" + "02" * 20, "0x" + "03" * 20, "0x" + "04" * 20
    d = {"leaderboardRows": [row(ADDR, 50000, 0.2, "鲸鱼"), row(a2, 50000, 0.5), row(a3, 500, 0.9), row(a4, 50000, -0.1),
                             {"ethAddress": "bad"}, row("0x" + "05" * 20, 50000, None)]}
    ls = parse_leaderboard(d)
    assert [x.address for x in ls] == [a2, ADDR]                       # 账户价值过小/负收益/坏地址被滤掉
    assert ls[1].name == "鲸鱼" and ls[0].name.startswith("0x0202") and ls[1].week_roi == 0.05 and ls[1].month_pnl == 300
    assert len(parse_leaderboard(d, limit=1)) == 1
    assert fetch_leaderboard(fetch=lambda u: d)[0].address == a2
    with pytest.raises(ConnectionError):
        fetch_leaderboard(fetch=lambda u: {"leaderboardRows": []})


def test_fetch_helpers_post_bodies():
    calls = []

    def fake(url, body=None):
        calls.append((url, body))
        return [{"coin": "BTC"}] if body["type"] == "userFills" else {"BTC": "100.5", "@5": "1", "#1": "2", "ETH": "x"}
    assert fetch_fills(ADDR, False, fetch=fake) == [{"coin": "BTC"}]
    assert calls[0] == ("https://api.hyperliquid.xyz/info", {"type": "userFills", "user": ADDR})
    assert fetch_mids(True, fetch=fake) == {"BTC": 100.5}
    assert calls[1][0] == "https://api.hyperliquid-testnet.xyz/info"
    with pytest.raises(ConnectionError):
        fetch_fills(ADDR, fetch=lambda u, b: {"err": 1})


def test_fills_to_events_aggregate_filter_and_flip():
    fs = [fill("Open Long", "1", "100", oid=1, t=T0 + 1, tid=11), fill("Open Long", "3", "104", oid=1, t=T0 + 2, tid=12),
          fill("Close Long", "2", "110", oid=2, t=T0 + 3, tid=13, start="4"),
          fill("Open Long", "1", "100", coin="@107", oid=3, t=T0 + 4, tid=14),           # 现货忽略
          fill("Settlement", "1", "100", oid=4, t=T0 + 5, tid=15),                          # 非开平忽略
          fill("Long > Short", "5", "120", oid=5, t=T0 + 6, tid=16, start="2")]           # 平 2 多、开 3 空
    ev = fills_to_events(fs, since_ms=T0)
    assert [(e["action"], e["side"]) for e in ev] == [("open", "long"), ("close", "long"), ("close", "long"), ("open", "short")]
    assert ev[0]["size"] == 4 and ev[0]["price"] == pytest.approx((100 + 312) / 4) and ev[0]["tids"] == [11, 12]
    assert ev[1]["close_frac"] == pytest.approx(0.5)
    assert ev[2]["close_frac"] == 1.0 and ev[3]["size"] == pytest.approx(3)
    assert fills_to_events(fs, since_ms=T0 + 3)[0]["action"] == "close"              # since 之前的忽略
    assert len(fills_to_events(fs, since_ms=T0, seen={11, 12})) == 3                  # 已处理 tid 忽略


def test_follow_validation_and_duplicates(tmp_path):
    e = eng(tmp_path)
    with pytest.raises(ValueError, match="地址"):
        e.follow_address("0x1", "x", S())
    with pytest.raises(PermissionError):
        e.follow_address(ADDR, "x", S(), live=True)
    with pytest.raises(ValueError, match="API 钱包"):
        e.follow_address(ADDR, "x", S(), live=True, agree_risk=True)
    f = e.follow_address(ADDR, "鲸鱼", S(), start_ms=T0)
    assert f.mode_name == "模拟" and f.trader.name == "鲸鱼" and f.trader.exchange == "Hyperliquid"
    with pytest.raises(ValueError, match="已在跟单"):
        e.follow_address(ADDR.upper().replace("0X", "0x"), "x", S())
    w = HLWallet("t", ADDR, KEY, True)
    f2 = e.follow_address(ADDR, "鲸鱼", S(), live=True, agree_risk=True, wallet=w)     # 真实与模拟可并存
    assert f2.live and f2.testnet and f2.wallet_id == w.id and f2.mode_name == "真实"


def test_paper_mirror_open_partial_close_and_stats(tmp_path):
    e = eng(tmp_path)
    f = e.follow_address(ADDR, "鲸鱼", S(), start_ms=T0)
    r = e.process_fills(f, [fill("Open Long", "4", "100", t=T0 + 1000, oid=1, tid=1)], now_ms=T0 + 1800)
    assert r == ["opened"] and f.positions[0].qty == pytest.approx(4) and f.today_trades == 1 and f.latencies == [800]
    assert e.process_fills(f, [fill("Open Long", "4", "100", t=T0 + 1000, oid=1, tid=1)], now_ms=T0 + 2000) == []   # 重复成交不重复跟
    r = e.process_fills(f, [fill("Close Long", "2", "110", t=T0 + 3000, oid=2, tid=2, start="4")], now_ms=T0 + 3500)
    assert r == ["closed"] and f.positions[0].qty == pytest.approx(2) and f.positions[0].notional == pytest.approx(200)
    assert f.realized == pytest.approx(20.0)
    e.on_price(f, {"BTC": 120}); assert f.unrealized() == pytest.approx(40.0)
    r = e.process_fills(f, [fill("Close Long", "2", "120", t=T0 + 4000, oid=3, tid=3, start="2")])
    assert r == ["closed"] and f.positions == [] and f.realized == pytest.approx(60.0)
    st = e.stats()
    assert st["running"] == 1 and st["today_trades"] == 3 and st["addresses"] == 1 and st["latency"] is not None
    assert st["pnl"] == pytest.approx(60.0 - f.fees) and st["capital"] == 50000
    assert f.today_pnl == pytest.approx(f.pnl)
    # 停止后不跟；恢复后不补停止期间的成交
    e.stop(f)
    assert e.process_fills(f, [fill("Open Long", "1", "100", t=T0 + 5000, oid=4, tid=4)]) == []
    e.resume(f)
    assert e.process_fills(f, [fill("Open Long", "1", "100", t=T0 + 5000, oid=4, tid=4)]) == []


def test_limits_and_fixed_mode(tmp_path):
    e = eng(tmp_path)
    f = e.follow_address(ADDR, "x", CopySettings(mode="fixed", amount=100, max_per_trade=100, max_position=250), start_ms=T0)
    rs = [e.process_fills(f, [fill("Open Long", "50", "100", t=T0 + 1000 * i, oid=i, tid=i)])[0] for i in (1, 2, 3)]
    assert rs == ["opened", "opened", "skipped:超过最大持仓"] and f.skipped == 1
    assert all(p.notional == 100 for p in f.positions)


def test_live_orders_and_rollback(tmp_path):
    e = eng(tmp_path)
    w = HLWallet("t", ADDR, KEY, True)
    f = e.follow_address(ADDR, "x", S(ratio=0.5), live=True, agree_risk=True, wallet=w, start_ms=T0)
    gw = DemoGateway()
    assert e.process_fills(f, [fill("Open Short", "4", "100", t=T0 + 1000, oid=1, tid=1)], gw) == ["opened"]
    assert gw.calls == [("open", "BTC", "short", pytest.approx(2.0))]
    assert e.process_fills(f, [fill("Close Short", "4", "90", t=T0 + 2000, oid=2, tid=2, start="-4")], gw) == ["closed"]
    assert gw.calls[1] == ("close", "BTC", "short", pytest.approx(2.0)) and f.realized == pytest.approx(20.0)
    # 开仓下单失败：本地镜像回滚、不计入今日跟单
    bad = DemoGateway(fail=True); n = f.today_trades; tr = f.trades
    r = e.process_fills(f, [fill("Open Long", "4", "100", t=T0 + 3000, oid=3, tid=3)], bad)
    assert r[0].startswith("failed") and f.positions == [] and f.today_trades == n and f.trades == tr
    assert any("下单失败" in x for x in f.logs)
    # 没有网关（钱包被删）同样失败而不是崩溃
    r = e.process_fills(f, [fill("Open Long", "4", "100", t=T0 + 4000, oid=4, tid=4)], None)
    assert r[0].startswith("failed") and f.positions == []


def test_persist_and_no_secret_in_json(tmp_path):
    e = eng(tmp_path)
    w = HLWallet("t", ADDR, KEY, True)
    f = e.follow_address(ADDR, "鲸鱼", S(), live=True, agree_risk=True, wallet=w, start_ms=T0)
    e.process_fills(f, [fill("Open Long", "4", "100", t=T0 + 1000, oid=1, tid=1)], DemoGateway())
    txt = (tmp_path / "d.json").read_text("utf-8")
    assert KEY[2:] not in txt and "agent_key" not in txt
    e2 = eng(tmp_path)
    g = e2.follows[0]
    assert isinstance(g, DexFollow) and g.live and g.address == ADDR and g.positions[0].qty == pytest.approx(4)
    assert g.seen_tids == [1]
    assert g.wallet_id == w.id and g.last_fill_ms == T0 + 1000 and g.today_trades == 1
    (tmp_path / "d.json").write_text("{坏", "utf-8")
    assert eng(tmp_path).follows == []


def test_wallet_store_encrypts(tmp_path):
    s = WalletStore(tmp_path / "w.enc.json", tmp_path / "k.key")
    with pytest.raises(ValueError):
        s.add(HLWallet("", ADDR, KEY))
    with pytest.raises(ValueError):
        s.add(HLWallet("a", "0x12", KEY))
    with pytest.raises(ValueError):
        s.add(HLWallet("a", ADDR, "123"))
    w = s.add(HLWallet("测试网钱包", ADDR, KEY, True))
    raw = (tmp_path / "w.enc.json").read_text("utf-8")
    assert KEY[2:] not in raw and "测试网钱包" in raw
    assert w.masked().startswith("0x12") is False and "****" in w.masked() and KEY[8:60] not in w.masked()
    s2 = WalletStore(tmp_path / "w.enc.json", tmp_path / "k.key")
    assert s2.wallets[0].agent_key == KEY and s2.get(w.id).testnet is True
    s2.remove(w.id); assert WalletStore(tmp_path / "w.enc.json", tmp_path / "k.key").wallets == []
    assert oct((tmp_path / "k.key").stat().st_mode)[-3:] == "600"


def test_gateway_with_fake_exchange_and_errors():
    class Info:
        asset_to_sz_decimals = {0: 3}
        def name_to_asset(self, c): return 0

    class Ex:
        info = Info()
        def __init__(self): self.calls = []
        def market_open(self, *a): self.calls.append(("open", a)); return {"status": "ok", "response": {"data": {"statuses": [{"filled": {}}]}}}
        def market_close(self, *a): self.calls.append(("close", a)); return {"status": "ok", "response": {"data": {"statuses": [{"error": "no pos"}]}}}
    ex = Ex(); gw = HyperliquidGateway(HLWallet("t", ADDR, KEY, True), ex)
    gw.open("BTC", "long", 0.123456)
    assert ex.calls[0] == ("open", ("BTC", True, 0.123, None, 0.05))
    with pytest.raises(RuntimeError, match="拒绝"):
        gw.close("BTC", "long", 1)
    with pytest.raises(RuntimeError, match="舍入"):
        gw.open("BTC", "long", 0.0001)
    assert HyperliquidGateway._check({"status": "ok", "response": {"data": {"statuses": ["x"]}}})
    with pytest.raises(RuntimeError):
        HyperliquidGateway._check({"status": "err"})


def test_demo_data_deterministic():
    ls = demo_leaders()
    assert len(ls) >= 20 and all(valid_address(x.address) for x in ls) and len({x.address for x in ls}) == len(ls)
    assert [x.month_roi for x in ls] == sorted((x.month_roi for x in ls), reverse=True)
    px = lambda s, k: 100.0 + k
    a = [demo_fills(ADDR, k, px) for k in range(80)]
    got = [x for x in a if x]
    assert got and {x[0]["dir"].split()[0] for x in got} == {"Open", "Close"}
    assert [[{k: v for k, v in f.items() if k != "time"} for f in x] for x in a] == \
        [[{k: v for k, v in f.items() if k != "time"} for f in demo_fills(ADDR, k, px)] for k in range(80)]


def test_ui_flow(qapp, tmp_path, monkeypatch):
    from qfluentwidgets import setTheme, Theme
    setTheme(Theme.DARK)
    from cryptotrading.ui.pages.strategy_page import StrategyPage
    from cryptotrading.ui.pages.dex_view import NewFollowDialog
    page = StrategyPage(favorites={"BTC-USDT"})
    assert page.menu.count() >= 8 and page.menu.item(7).text() == "跟单·DEX"
    v = page.dexView
    v.engine = DexEngine(tmp_path / "ui.json"); v.wallets = WalletStore(tmp_path / "w.json", tmp_path / "k.key")
    v.refresh_all()
    assert v.myTable.rowCount() == 0 and v.myBox.stack.currentWidget() is v.myEmpty and v.tAddr.value.text() == "0"
    v.seg.setCurrentItem("board"); v._on_seg()
    assert v.lbTable.rowCount() > 0 and v.stack.currentIndex() == 1
    v.search.setText("zzz无"); v.refresh_board(); assert v.lbTable.rowCount() == 0 and v.lbBox.stack.currentWidget() is v.lbEmpty
    v.search.setText(""); v.sortBox.setCurrentIndex(3); v.refresh_board()
    assert [x.account_value for x in v.lb_rows] == sorted((x.account_value for x in v.lb_rows), reverse=True)
    # 账户授权
    v.seg.setCurrentItem("auth"); v._on_seg()
    assert v.save_wallet(HLWallet("", ADDR, KEY)) is None
    w = v.save_wallet(HLWallet("测试网", ADDR, KEY, True))
    assert w and v.wlTable.rowCount() == 1 and KEY[2:] not in v.wlTable.item(0, 2).text()
    # 对话框校验与开始跟单
    d = NewFollowDialog(v.wallets.wallets, ADDR, "鲸鱼")
    assert not d.walletBox.isEnabled(); d.modeBox.setCurrentIndex(1); assert d.walletBox.isEnabled() and d.wallet() == w
    d.maxEdit.setText("900"); d.capEdit.setText("300")
    f = v.start_follow(ADDR, "鲸鱼", d.settings())
    assert f and v.seg.currentRouteKey() == "mine" and v.myTable.rowCount() == 1
    assert v.start_follow(ADDR, "鲸鱼", d.settings()) is None
    assert v.start_follow(ADDR, "鲸鱼", d.settings(), live=True, wallet=None) is None
    fl = v.start_follow(ADDR, "鲸鱼", d.settings(), live=True, wallet=w)
    assert fl and fl.live
    for _ in range(150):
        page.tick()
    assert f.logs and (f.trades > 0 or fl.trades > 0) and len(v.engine.history) > 10
    assert v.modeSeg.items["live"].text() == "真实 1" and v.modeSeg.items["paper"].text() == "模拟 1"
    v.modeSeg.setCurrentItem("live"); v.refresh_my(); assert v.myTable.rowCount() == 1
    v.modeSeg.setCurrentItem("all")
    monkeypatch.setattr(v, "confirm", lambda *a: True)
    v.myTable.selectRow(0); v.toggle_selected(); v.flatten_selected()
    v.stateSeg.setCurrentItem("stopped"); v.refresh_my(); assert v.myTable.rowCount() >= 1
    v.myTable.selectRow(0); v.delete_selected()
    # 钱包被运行中的真实跟单占用时不能删
    v.stateSeg.setCurrentItem("running"); v.refresh_my()
    v.seg.setCurrentItem("auth"); v._on_seg(); v.wlTable.selectRow(0)
    n = len(v.wallets.wallets); v.delete_wallet()
    assert len(v.wallets.wallets) == n or not any(x.live and x.state == "running" for x in v.engine.follows)
    setTheme(Theme.LIGHT)
