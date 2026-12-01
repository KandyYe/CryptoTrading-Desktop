# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio

import pytest

from cryptotrading.core import screener as S
from cryptotrading.core import screener_backtest as B
from cryptotrading.core import screener_scan as N
from cryptotrading.core.models import Candle, Ticker


def hit(sym, price=1.0, chg=1.0, score=100.0):
    return S.Hit(sym, "spot", price, chg, 1e7, score, ["c"], [])


def test_scan_store_config_roundtrip(tmp_path):
    st = N.ScanStore(tmp_path / "c.json", tmp_path / "s.json")
    assert not st.config.enabled and st.config.interval_min == 60 and st.config.scheme_obj() is None
    sc = S.Scheme("我的", [S.Condition("rsi", "<", 25, "4h", 10, 2.0)], "or", "bybit", "swap")
    st.save_config(True, 15, sc)
    st2 = N.ScanStore(tmp_path / "c.json", tmp_path / "s.json")
    assert st2.config.enabled and st2.config.interval_min == 15
    o = st2.config.scheme_obj()
    assert o.name == "我的" and o.exchange == "bybit" and o.conditions[0].weight == 2.0
    st2.save_config(interval_min=7)                                   # 非法间隔被忽略
    assert st2.config.interval_min == 15
    (tmp_path / "bad.json").write_text("xx")
    assert N.ScanStore(tmp_path / "bad.json", tmp_path / "s.json").config.interval_min == 60


def test_diff_new_dedupe_and_cooldown(tmp_path):
    st = N.ScanStore(tmp_path / "c.json", tmp_path / "s.json")
    t0 = 1_000_000.0
    assert [h.symbol for h in st.diff_new("p1", [hit("A"), hit("B")], t0)] == ["A", "B"]      # 首次：全部为新
    assert [h.symbol for h in st.diff_new("p1", [hit("A"), hit("B"), hit("C")], t0 + 900)] == ["C"]     # 只推新增的 C
    assert [h.symbol for h in st.diff_new("p1", [hit("A"), hit("B"), hit("C")], t0 + 1800)] == []   # 同一批：无新增
    st.diff_new("p1", [hit("A")], t0 + 3600)                                                   # B、C 退出
    assert [h.symbol for h in st.diff_new("p1", [hit("A"), hit("B")], t0 + 7200)] == []        # B 重新入选但在冷却期内
    assert [h.symbol for h in st.diff_new("p1", [hit("A")], t0 + 8000)] == []
    assert [h.symbol for h in st.diff_new("p1", [hit("A"), hit("B")], t0 + 25 * 3600)] == ["B"]   # 冷却结束后再次提醒
    assert [h.symbol for h in st.diff_new("p2", [hit("A")], t0)] == ["A"]                      # 不同方案状态独立
    assert N.ScanStore(tmp_path / "c.json", tmp_path / "s.json").state["p1"]["last"] == ["A", "B"]   # 已持久化


def test_diff_new_prunes_old_records(tmp_path):
    st = N.ScanStore(tmp_path / "c.json", tmp_path / "s.json")
    st.diff_new("p", [hit("OLD")], 0.0)
    st.diff_new("p", [], 8 * 86400.0)
    assert "OLD" not in st.state["p"]["notified"]


def test_format_message():
    sc = S.Scheme("强势突破", [S.Condition("price", ">", 1)], exchange="okx", market="swap")
    hits = [hit(f"C{i}/USDT/SWAP", 1.5, 3.2, 100) for i in range(12)]
    title, body = N.format_message(sc, hits)
    assert title == "选币提醒 · 强势突破" and body.splitlines()[0] == "OKX 永续：12 个新入选"
    assert "C0/USDT 价 1.5 (+3.20%) 得分 100" in body and "…等 2 个" in body and body.endswith(N.DISCLAIMER)
    assert len(body.splitlines()) == 1 + 10 + 1 + 1


def daily(closes, vol=1e6):
    return [Candle(i * 86400_000, c, c * 1.01, c * 0.99, c, vol) for i, c in enumerate(closes)]


def test_replay_known_series():
    # 先横盘 100 共 70 天，第 70 天起每天 +1%：新入选只在第一次放量/上涨的那天计一次
    closes = [100.0] * 70 + [100 * 1.02 ** k for k in range(1, 31)]
    sc = S.Scheme("up", [S.Condition("change24", ">", 1.5)], min_qvol=1.0)
    res = B.replay(sc, {"X/USDT": daily(closes)}, warmup=60, max_days=100)
    assert res.signals == 1 and res.events[0][0] == "X/USDT" and res.events[0][1] == 70 * 86400_000
    s1 = res.stats[1]
    assert s1["n"] == 1 and s1["avg"] == pytest.approx(2.0) and s1["win"] == 100.0
    assert res.stats[3]["avg"] == pytest.approx((1.02 ** 3 - 1) * 100) and res.stats[7]["avg"] == pytest.approx((1.02 ** 7 - 1) * 100)
    assert res.baseline[1] is not None and res.dropped == [] and "不代表实盘" in res.note


def test_replay_horizon_truncation_and_dropped_contract():
    closes = [100.0] * 70 + [102.0, 104.04]                 # 信号日在倒数第 2 根：仅 1 日有后续
    sc = S.Scheme("t", [S.Condition("change24", ">", 1.5), S.Condition("funding", ">", 0.01)], logic="and", min_qvol=1.0)
    res = B.replay(sc, {"X/USDT": daily(closes)}, warmup=60, max_days=100)
    assert res.dropped and "资金费率" in res.dropped[0]    # 合约条件无历史，被忽略并提示
    assert res.signals == 1 and res.stats[1]["n"] == 1 and res.stats[3]["n"] == 0 and res.stats[3]["avg"] is None
    only_contract = S.Scheme("c", [S.Condition("funding", ">", 0.01)])
    r = B.replay(only_contract, {"X/USDT": daily(closes)})
    assert r.signals == 0 and r.dropped


def test_replay_win_rate_mixed():
    # 两个币：A 入选后涨，B 入选后跌
    a = [100.0] * 70 + [103.0, 106.0, 108.0, 110.0, 112.0, 113.0, 114.0, 115.0, 116.0]
    b = [100.0] * 70 + [103.0, 100.0, 98.0, 96.0, 95.0, 94.0, 93.0, 92.0, 91.0]
    sc = S.Scheme("m", [S.Condition("change24", ">", 2)], min_qvol=1.0)
    res = B.replay(sc, {"A/USDT": daily(a), "B/USDT": daily(b)}, warmup=60, max_days=100)
    assert res.signals == 2 and res.stats[1]["win"] == 50.0
    assert res.stats[1]["avg"] == pytest.approx(((106 / 103 - 1) + (100 / 103 - 1)) / 2 * 100)


def test_run_backtest_async():
    tks = [Ticker("A/USDT", 110, 100, 111, 99, 1, 9e7), Ticker("B/USDT", 90, 100, 101, 89, 1, 8e7)]
    calls = []

    async def get_c(sym, period, limit):
        calls.append((sym, period, limit))
        if sym.startswith("B"):
            raise RuntimeError("x")
        return daily([100.0] * 70 + [100 * 1.03 ** k for k in range(1, 20)])

    sc = S.Scheme("t", [S.Condition("change24", ">", 2)], min_qvol=1.0)
    prog = []
    res = asyncio.run(B.run_backtest(sc, tks, get_c, universe=5, days=100, progress=lambda d, t, s: prog.append((d, t))))
    assert res.symbols == 1 and res.signals == 1 and all(c[1:] == ("1d", 300) for c in calls) and prog[-1] == (2, 2)
