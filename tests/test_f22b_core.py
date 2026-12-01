# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio
import time

import pytest

from cryptotrading.core import market_overview as M
from cryptotrading.core.models import Ticker


def test_parse_fng():
    js = {"data": [{"value": "12", "timestamp": "200"}, {"value": "10", "timestamp": "100"}, {"value": "x", "timestamp": "1"}]}
    assert M.parse_fng(js) == [[100, 10.0], [200, 12.0]]
    with pytest.raises(ValueError):
        M.parse_fng({"data": []})
    assert M.fng_label(12) == "极度恐惧" and M.fng_label(50) == "中性" and M.fng_label(80) == "极度贪婪"


def test_parse_global_and_merge():
    p = M.parse_paprika({"market_cap_usd": 2.3e12, "volume_24h_usd": 3e11, "bitcoin_dominance_percentage": 56.7,
                         "market_cap_change_24h": -0.12})
    g = M.parse_gecko({"data": {"total_market_cap": {"usd": 2.2e12}, "total_volume": {"usd": 2.9e11},
                                "market_cap_percentage": {"btc": 56.0, "eth": 11.2},
                                "market_cap_change_percentage_24h_usd": 0.5}})
    m = M.merge_global(p, g)
    assert m["cap"] == 2.3e12 and m["btc"] == 56.7 and m["eth"] == 11.2 and "CoinGecko" in m["source"]
    assert M.merge_global(None, g)["btc"] == 56.0            # 备用源
    assert M.merge_global(p, None)["eth"] is None
    with pytest.raises(ValueError):
        M.merge_global(None, None)
    with pytest.raises(ValueError):
        M.parse_paprika({})


def test_parse_stable_tvl_and_downsample():
    st = M.parse_stable([{"date": str(i), "totalCirculatingUSD": {"peggedUSD": 100 + i}} for i in (3, 1, 2)])
    assert [r[0] for r in st] == [1, 2, 3] and st[-1][1] == 103
    tv = M.parse_tvl([{"date": i, "tvl": i * 2} for i in range(400)], days=365)
    assert len(tv) == 365 and tv[-1] == [399, 798]
    ds = M.downsample([[i, i] for i in range(1000)], 100)
    assert len(ds) <= 100 and ds[0][0] == 0 and ds[-1][0] == 999
    with pytest.raises(ValueError):
        M.parse_tvl([])


def _t(sym, last, open_, qv):
    return Ticker(sym, last, open_, quote_vol24h=qv)


def test_rank_tickers():
    tk = [_t("AAA/USDT", 110, 100, 5e6), _t("BBB/USDT", 90, 100, 4e6), _t("CCC/USDT", 100, 100, 9e9),
          _t("USDC/USDT", 1, 1, 9e10), _t("DDD/BTC", 1, 1, 1e12), _t("TINY/USDT", 200, 100, 10)]
    r = M.rank_tickers(tk, n=3)
    assert r["gainers"][0][0] == "AAA/USDT" and r["gainers"][0][2] == pytest.approx(10)
    assert r["losers"][0][0] == "BBB/USDT"
    assert all(x[0] not in ("USDC/USDT", "DDD/BTC", "TINY/USDT") for x in r["gainers"] + r["losers"])  # 稳定币/非USDT/低成交额被剔除
    assert r["volume"][0][0] == "CCC/USDT" and "USDC/USDT" not in [x[0] for x in r["volume"]]


def test_altseason_index_known():
    btc = [100.0] * 90 + [110.0]                  # BTC +10%
    coins = {f"A{i}/USDT": [100.0] * 90 + [v] for i, v in enumerate([120, 130, 105, 90, 115, 200, 100, 111])}
    coins["USDT/USDT"] = [1.0] * 91
    coins["SHORT/USDT"] = [1.0] * 10
    r = M.altseason_index(coins, btc)
    # 跑赢(>10%)：120,130,115,200,111 = 5 / 8
    assert r["total"] == 8 and r["beat"] == 5 and r["value"] == 62.5 and r["btc_ret"] == 10.0
    assert M.altseason_label(80) == "山寨季" and M.altseason_label(10) == "比特币季" and M.altseason_label(50) == "过渡期"
    with pytest.raises(ValueError):
        M.altseason_index({"A/USDT": [1.0] * 91}, btc)        # 币种不足
    with pytest.raises(ValueError):
        M.altseason_index(coins, [1.0] * 10)


def test_deriv_summary():
    from cryptotrading.core.derivatives import DerivData
    d = DerivData("okx", "BTC/USDT", funding_rate=0.0001, oi_hist=[(i, 100.0 + i) for i in range(30)],
                  ls_hist=[(1, 1.1), (2, 1.3)])
    s = M.deriv_summary(d)
    assert s["funding"] == pytest.approx(0.01) and s["oi"] == 129.0 and s["ls"] == 1.3
    assert s["oi_chg"] == pytest.approx((129 / 105 - 1) * 100)
    assert M.deriv_summary(DerivData("okx", "x"))["oi"] is None
    d.funding_hist = [(1_700_000_000_000 + i, 0.0001 * i) for i in range(40)]
    fh = M.deriv_summary(d)["fhist"]
    assert len(fh) == 30 and fh[-1] == [1_700_000_000, 0.39]


def test_store_cache_and_snapshots(tmp_path):
    st = M.OverviewStore(tmp_path / "o.sqlite")
    assert st.get("fng") is None and st.is_stale("fng")
    st.put("fng", [[1, 2.0]], ts=1000)
    assert st.get("fng")["data"] == [[1, 2.0]]
    assert not st.is_stale("fng", now=1000 + 100) and st.is_stale("fng", now=1000 + M.TTL["fng"] + 1)
    st.put_error("fng", "boom")                      # 出错保留旧数据与旧时间戳
    r = st.get("fng")
    assert r["data"] == [[1, 2.0]] and r["ts"] == 1000 and r["error"] == "boom" and st.is_stale("fng", now=1001)
    st.add_snapshot({"btc": 56.0, "eth": 11.0, "cap": 1.0, "vol": 2.0}, ts=7200 + 5)
    st.add_snapshot({"btc": 57.0, "eth": 11.5, "cap": 1.0, "vol": 2.0}, ts=7200 + 100)   # 同一小时覆盖
    st.add_snapshot({"btc": 58.0, "eth": 12.0, "cap": 1.0, "vol": 2.0}, ts=10800)
    assert st.snapshots() == [[7200, 57.0, 11.5, 1.0, 2.0], [10800, 58.0, 12.0, 1.0, 2.0]]
    assert st.snapshots(since=10000) == [[10800, 58.0, 12.0, 1.0, 2.0]]
    st.close()
    assert M.section_key("deriv", "okx") == "deriv:okx" and M.section_key("fng", "okx") == "fng"


def test_refresh_degrades_and_caches(tmp_path):
    st = M.OverviewStore(tmp_path / "o.sqlite")
    calls = []

    async def fetcher(name, proxy, ex):
        calls.append(name)
        if name == "tvl":
            raise RuntimeError("down")
        if name == "global":
            return {"cap": 1.0, "vol": 1.0, "btc": 55.0, "eth": 10.0, "source": "x"}
        return [[1, 1.0]]

    upd = []
    res = asyncio.run(M.refresh(st, None, "okx", sections=("fng", "global", "tvl"), fetcher=fetcher, on_update=upd.append))
    assert res["tvl"].startswith("RuntimeError") and res["fng"] is None
    assert st.get("tvl")["error"] and st.get("tvl")["data"] is None      # 失败不编造数据
    assert st.get("fng")["data"] and len(st.snapshots()) == 1 and sorted(upd) == ["fng", "global", "tvl"]
    calls.clear()
    asyncio.run(M.refresh(st, None, "okx", sections=("fng", "global", "tvl"), fetcher=fetcher))
    assert calls == ["tvl"]                                                # 未过期的分区不再请求
    asyncio.run(M.refresh(st, None, "okx", force=True, sections=("fng",), fetcher=fetcher))
    assert calls == ["tvl", "fng"]


def test_demo_overview_shape():
    d = M.demo_overview()
    assert set(M.SECTIONS) <= set(d) and len(d["fng"]) == 365 and d["tickers"]["gainers"][0][2] >= d["tickers"]["gainers"][-1][2]
