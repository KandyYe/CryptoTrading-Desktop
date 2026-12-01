# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio

import pytest

from cryptotrading.core import screener as S
from cryptotrading.core.models import Candle, Ticker


def cs(closes, vols=None, spread=0.5):
    out = []
    for i, c in enumerate(closes):
        out.append(Candle(i * 3600_000, c, c + spread, c - spread, c, (vols[i] if vols else 10.0)))
    return out


def val(field, candles, **kw):
    return S.kline_value(S.Condition(field, kw.pop("op", ">"), kw.pop("value", 0), kw.pop("period", "1h"), kw.pop("n", 0)), candles)


def test_condition_validation_and_label():
    with pytest.raises(ValueError):
        S.Condition("nope")
    with pytest.raises(ValueError):
        S.Condition("price", "~")
    with pytest.raises(ValueError):
        S.Condition("price", ">", 1, "5m")
    c = S.Condition("ret_n", ">", 10, n=7)
    assert c.label() == "7 日涨跌幅 > 10%" and c.n == 7
    assert S.Condition("rsi", "<", 30).label() == "[1h] RSI(14) < 30"


def test_compare_and_combine():
    c1, c2 = S.Condition("price", ">", 10), S.Condition("macd_golden")
    assert S.compare(11, c1) and not S.compare(None, c1) and S.compare(True, c2) and not S.compare(False, c2)
    assert S.combine([True, False], [c1, c2], "and") == (False, 50.0)
    assert S.combine([True, False], [c1, c2], "or") == (True, 50.0)
    c3 = S.Condition("price", ">", 1, weight=3)
    assert S.combine([True, False], [c3, c2], "or") == (True, 75.0)
    assert S.combine([], [], "and") == (False, 0.0)


def test_kline_signals_known_series():
    up = cs([100 + i for i in range(80)])
    assert val("ma_bull", up) is True and val("ema_bull", up) is True
    assert val("new_high", up, n=20) is True and val("new_low", up, n=20) is False
    down = cs([200 - i for i in range(80)])
    assert val("ma_bull", down) is False and val("new_low", down, n=20) is True
    # 上穿 MA：先横盘再跳涨
    base = [100.0] * 30 + [110.0]
    assert val("cross_up_ma", cs(base), n=20) is True and val("cross_down_ma", cs(base), n=20) is False
    assert val("cross_down_ma", cs([100.0] * 30 + [90.0]), n=20) is True
    assert val("new_high", cs([1, 2, 3]), n=20) is None            # K 线不足


def test_kline_numeric_known():
    flat = cs([100.0] * 40, spread=0.0)
    assert val("rsi", cs([100 + i for i in range(40)])) == pytest.approx(100.0)
    assert val("boll_squeeze", flat, n=20) == pytest.approx(0.0)
    assert val("boll_up", cs([100.0] * 25 + [120.0]), n=20) is True
    assert val("boll_down", cs([100.0] * 25 + [80.0]), n=20) is True
    vols = [10.0] * 30 + [50.0]
    assert val("vol_ratio", cs([100.0] * 31, vols), n=20) == pytest.approx(5.0)
    d = cs([100, 110, 120, 105] + [105] * 6)                       # 日线口径
    assert val("ret_n", d, n=3) == pytest.approx((105 / 105 - 1) * 100)
    c = cs([100.0] * 9 + [80.0], spread=0.0)
    assert val("dist_high", c, n=10) == pytest.approx(20.0)
    c2 = cs([100.0] * 9 + [120.0], spread=0.0)
    assert val("dist_low", c2, n=10) == pytest.approx(20.0)
    assert val("donchian_up", cs([100.0] * 25 + [101.0], spread=0.0), n=20) is True
    assert val("vegas_above", cs([100 + i * 0.5 for i in range(200)])) is True
    assert val("vegas_above", cs([100.0] * 50)) is None


def test_macd_golden_cross():
    closes = [100 - i * 0.5 for i in range(40)] + [80 + i * 3 for i in range(8)]
    hit = [S.kline_value(S.Condition("macd_golden", period="1h"), cs(closes[:k])) for k in range(36, len(closes) + 1)]
    assert any(hit) and hit.count(True) == 1                      # 恰好在转折处出现一次金叉


def tk(sym, last, open_, qv, hi=None, lo=None):
    return Ticker(sym, last, open_, high24h=hi or max(last, open_) * 1.01, low24h=lo or min(last, open_) * 0.99, quote_vol24h=qv)


def test_prefilter():
    tks = [tk("AAA/USDT", 105, 100, 6e7), tk("BBB/USDT", 100, 100, 6e7), tk("USDC/USDT", 1, 1, 9e9),
           tk("CCC/BTC", 1, 1, 9e9), tk("DDD/USDT", 110, 100, 1e5), tk("EEE/USDT/SWAP", 120, 100, 9e9), tk("FFF/USDT", 120, 100, 9e7)]
    sc = S.Scheme("t", [S.Condition("change24", ">", 3), S.Condition("macd_golden")], "and", min_qvol=1e7)
    r = S.prefilter(tks, sc)
    assert [t.symbol for t in r] == ["FFF/USDT", "AAA/USDT"]        # 稳定币/非 USDT/低成交额/永续/涨幅不足被剔除，按成交额排序
    sc.logic = "or"
    assert len(S.prefilter(tks, sc)) == 3                           # OR 且含非 ticker 条件：不按 ticker 条件粗筛
    sw = S.Scheme("s", [S.Condition("price", ">", 0)], market="swap", min_qvol=1)
    assert [t.symbol for t in S.prefilter(tks, sw)] == ["EEE/USDT/SWAP"]
    assert S.adjusted_qvol(tk("X/USDT/SWAP", 10, 10, 5), "okx") == 50 and S.adjusted_qvol(tk("X/USDT/SWAP", 10, 10, 5), "bybit") == 5
    assert len(S.prefilter(tks, S.Scheme("m", [], min_qvol=1), max_candidates=2)) == 2


def test_run_screen_end_to_end_and_cache():
    tks = [tk("UP/USDT", 130, 100, 9e7), tk("DOWN/USDT", 80, 100, 8e7), tk("BAD/USDT", 120, 100, 7e7), tk("MID/USDT", 102, 100, 6e7)]
    series = {"UP/USDT": cs([100 + i for i in range(80)]), "DOWN/USDT": cs([200 - i for i in range(80)]),
              "MID/USDT": cs([100 + i for i in range(80)])}
    calls = []

    async def get_c(sym, period, limit):
        calls.append((sym, period))
        if sym == "BAD/USDT":
            raise RuntimeError("limit")
        return series[sym]

    sc = S.Scheme("t", [S.Condition("change24", ">", 3), S.Condition("ma_bull", period="1h")], "and", min_qvol=1e6)
    prog = []
    cache = S.KlineCache()
    res = asyncio.run(S.run_screen(sc, tks, get_c, progress=lambda d, t, s: prog.append((d, t)), cache=cache, delay=0))
    assert [h.symbol for h in res] == ["UP/USDT"] and res[0].score == 100.0 and len(res[0].spark) == 30
    assert "ma_bull" not in res[0].hits[0] and "均线多头" in res[0].hits[1]
    assert prog[-1][0] == prog[-1][1] == 2                        # BAD 失败被跳过，进度仍走完（候选 UP、BAD）
    n = len(calls)
    asyncio.run(S.run_screen(sc, tks, get_c, cache=cache, delay=0))
    assert len(calls) <= n + 1                                    # 命中缓存不重复请求（BAD 失败未缓存，最多多一次）
    # OR + 得分：MID 只满足 ma_bull
    sc2 = S.Scheme("o", [S.Condition("change24", ">", 20), S.Condition("ma_bull", period="1h")], "or", min_qvol=1e6)
    res2 = asyncio.run(S.run_screen(sc2, tks, get_c, delay=0))
    byname = {h.symbol: h.score for h in res2}
    assert byname["UP/USDT"] == 100.0 and byname["MID/USDT"] == 50.0 and "DOWN/USDT" not in byname


def test_run_screen_contract_and_spark_fill():
    tks = [tk("A/USDT", 105, 100, 9e7), tk("B/USDT", 105, 100, 8e7)]

    async def get_c(sym, period, limit):
        return cs([100 + i for i in range(limit)])

    async def get_k(sym):
        return {"funding": 0.08 if sym.startswith("A") else 0.01, "oi_chg": 12.0, "ls": 1.2}

    sc = S.Scheme("f", [S.Condition("funding", ">", 0.05), S.Condition("change24", ">", 3)], "and", min_qvol=1e6)
    res = asyncio.run(S.run_screen(sc, tks, get_c, get_k, delay=0))
    assert [h.symbol for h in res] == ["A/USDT"]
    sc2 = S.Scheme("p", [S.Condition("price", ">", 1)], min_qvol=1e6)                 # 纯 ticker 条件 -> 补迷你走势
    res2 = asyncio.run(S.run_screen(sc2, tks, get_c, delay=0))
    assert len(res2) == 2 and all(len(h.spark) == 30 for h in res2)


def test_scheme_store_roundtrip(tmp_path):
    st = S.SchemeStore(tmp_path / "s.json")
    assert len(st.all()) == len(S.PRESETS) == 7 and all(s.builtin for s in S.PRESETS)
    s = S.Scheme("我的", [S.Condition("rsi", "<", 25, "4h", 10, 2.0)], "or", "bybit", "swap")
    st.upsert(s)
    st2 = S.SchemeStore(tmp_path / "s.json")
    got = st2.custom[0]
    assert got.name == "我的" and got.exchange == "bybit" and got.market == "swap" and got.conditions[0].period == "4h"
    assert got.conditions[0].n == 10 and got.conditions[0].weight == 2.0
    s2 = S.Scheme("我的", [S.Condition("price", ">", 1)])
    st2.upsert(s2)
    assert len(st2.custom) == 1 and st2.custom[0].id == got.id              # 同名覆盖
    with pytest.raises(ValueError):
        st2.upsert(S.PRESETS[0])
    assert st2.remove(got.id) and not st2.remove("zzz") and S.SchemeStore(tmp_path / "s.json").custom == []
    (tmp_path / "bad.json").write_text("{not json")
    assert S.SchemeStore(tmp_path / "bad.json").custom == []
