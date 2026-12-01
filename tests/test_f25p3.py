# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio
from types import SimpleNamespace
from cryptotrading.core import journal as J
from cryptotrading.core import journal_sync as S


def T(o, c, ps="long"):
    return J.Trade("a", "okx", "X-SWAP", "swap", ps, o, c, pos_side=ps, closed=True)


def test_adjacent_trades_no_steal():
    old, new = T(0, 600_000), T(600_000, 1_200_000)
    sell = J.Fill("a", "okx", "X-SWAP", "sell", 1, 1, 600_000, pos_side="long")
    buy = J.Fill("a", "okx", "X-SWAP", "buy", 1, 1, 600_000, pos_side="long")
    assert J.match_trade(sell, [old, new]) is old
    assert J.match_trade(buy, [old, new]) is new


def test_posside_exact():
    t = T(0, 1000, "short")
    f = J.Fill("a", "okx", "X-SWAP", "buy", 1, 1, 500, pos_side="long")
    assert J.match_trade(f, [t]) is None


def test_summary():
    t = T(0, 1); t.entry_avg = 2
    assert J.trade_summary(t)["entry_avg"] == 2


class Cli:
    def __init__(s, data): s.data = data
    async def _get(s, path, p): return {"code": "0", "data": s.data}


def test_fetch_empty_hint_and_archive():
    a = SimpleNamespace(exchange="okx", name="a", testnet=False, label="a", note="")
    t = T(1_000, 2_000)
    fl, msg = asyncio.run(S.fetch_trade_fills(a, Cli([]), t, now_ms=200 * 86400_000))
    assert fl == [] and "3 个月" in msg
    d = [{"instId": "X-SWAP", "side": "buy", "accFillSz": "2", "avgPx": "5", "uTime": "1500", "fee": "-0.1",
          "posSide": "long", "ordId": "9"}]
    fl, msg = asyncio.run(S.fetch_trade_fills(a, Cli(d), t, now_ms=200 * 86400_000))
    assert len(fl) == 1 and fl[0].price == 5, msg
