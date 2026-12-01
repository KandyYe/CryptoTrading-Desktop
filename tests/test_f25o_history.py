# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio
import sqlite3
from types import SimpleNamespace

from cryptotrading.core import journal as J
from cryptotrading.core import journal_sync as S
from cryptotrading.core.journal_candles import fetch_trade_candles, window
from cryptotrading.core.models import Candle

A = SimpleNamespace(exchange="okx", name="主账户", testnet=False)
T0 = 1_700_000_000_000


def hist_row(**kw):
    d = dict(instId="CL-USDT-SWAP", posSide="long", direction="long", openAvgPx="87.7919", closeAvgPx="82.1612",
             closeTotalPos="1110", openMaxPos="1110", pnl="-6200", realizedPnl="-6250", fee="-50.9",
             fundingFee="0.9", pnlRatio="-1.2827", lever="20", cTime=str(T0), uTime=str(T0 + 3 * 86400_000),
             type="2", posId="p1", instType="SWAP")
    d.update(kw)
    return d


def test_parse_pos_hist_merge():
    # 同一轮仓位（posId+cTime 相同）的更新记录只保留最新一条，不累加
    rows, last = S.parse_okx_pos_hist(A, {"data": [hist_row(uTime=str(T0 + 4 * 86400_000), pnl="-6210"), hist_row()]})
    assert len(rows) == 1 and rows[0]["pnl"] == -6210 and last == T0 + 3 * 86400_000


def test_pos_hist_reused_posid_not_merged(tmp_path):
    # OKX 双向持仓复用 posId：同 posId 不同开仓时间是不同交易，必须分开
    data = [hist_row(cTime=str(T0 + 10 * 86400_000), uTime=str(T0 + 11 * 86400_000), pnl="-100"),
            hist_row(cTime=str(T0 + 5 * 86400_000), uTime=str(T0 + 6 * 86400_000), pnl="300"),
            hist_row()]
    rows, _ = S.parse_okx_pos_hist(A, {"data": data})
    assert len(rows) == 3 and sorted(r["pnl"] for r in rows) == [-6200, -100, 300]
    j = J.Journal(str(tmp_path / "j.sqlite"))
    label = S.account_label(A)
    j.add_pos_hist(label, rows)
    j.add_pos_hist(label, rows)   # 重复同步不重复
    ts = j.trades()
    assert len(ts) == 3 and round(sum(t.pnl for t in ts)) == -6000


def test_schema_v3_clears_old_pos_hist(tmp_path):
    p = str(tmp_path / "j.sqlite")
    j = J.Journal(p)
    rows, _ = S.parse_okx_pos_hist(A, {"data": [hist_row()]})
    j.add_pos_hist("x", rows)
    j.db.execute("PRAGMA user_version=2"); j.db.commit(); j.close()
    j2 = J.Journal(p)
    assert j2.db.execute("SELECT COUNT(*) FROM pos_hist").fetchone()[0] == 0


def mk_db(tmp_path):
    return J.Journal(str(tmp_path / "j.sqlite"))


def test_hist_authoritative_and_no_open(tmp_path):
    j = mk_db(tmp_path)
    label = S.account_label(A)
    fills = [J.Fill(label, "okx", "CL-USDT-SWAP", "buy", 999, 87.79, T0 + 1000, 1, market="swap", pos_side="long"),
             J.Fill(label, "okx", "CL-USDT-SWAP", "buy", 111, 87.8, T0 + 2000, 1, market="swap", pos_side="long"),
             J.Fill(label, "okx", "CL-USDT-SWAP", "sell", 1110, 82.1612, T0 + 3 * 86400_000, 1, market="swap",
                    pos_side="long"),
             # 窗口外的残缺空单与旧持仓
             J.Fill(label, "okx", "CL-USDT-SWAP", "sell", 5, 80, T0 - 10 * 86400_000, 0, market="swap", pos_side="long"),
             J.Fill(label, "okx", "BTC-USDT-SWAP", "buy", 5, 80, T0 - 9 * 86400_000, 0, market="swap", pos_side="long")]
    j.add_fills(fills)
    rows, _ = S.parse_okx_pos_hist(A, {"data": [hist_row()]})
    j.add_pos_hist(label, rows)
    j.set_open_positions(label, [])
    ts = j.trades()
    assert len(ts) == 1
    t = ts[0]
    assert abs(t.net_pnl + 6250) < 1.5 or abs(t.net_pnl + 6249.1) < 2
    assert len(t.fills) == 3 and t.closed and not any(x.direction == "short" for x in ts)
    assert abs(t.return_pct) > 100
    assert len(j.trades(include_truncated=True)) == 2
    j.set_open_positions(label, [("BTC-USDT-SWAP", "long")])
    assert any(x.symbol == "BTC-USDT-SWAP" and not x.closed for x in j.trades())


def test_net_mode_reverses():
    f = lambda side, q, ts: J.Fill("a", "okx", "X-USDT-SWAP", side, q, 10, ts, market="swap", pos_side="net")  # noqa: E731
    ts = J.aggregate([f("buy", 2, 1), f("sell", 3, 2), f("buy", 1, 3)])
    assert [t.direction for t in ts] == ["long", "short"] and all(t.closed for t in ts)


def test_upgrade_clears_cursor(tmp_path):
    p = str(tmp_path / "o.sqlite")
    db = sqlite3.connect(p)
    db.execute("CREATE TABLE sync_cursor(account TEXT PRIMARY KEY, ts INTEGER)")
    db.execute("INSERT INTO sync_cursor VALUES('a', 5)")
    db.execute("PRAGMA user_version=1")
    db.commit()
    db.close()
    j = J.Journal(p)
    assert j.get_cursor("a") == 0
    j.set_cursor("a", 7)
    j.close()
    assert J.Journal(p).get_cursor("a") == 7   # 版本已升级，不再清空


def test_key_migration(tmp_path):
    j = mk_db(tmp_path)
    label = S.account_label(A)
    j.add_fills([J.Fill(label, "okx", "CL-USDT-SWAP", "buy", 1, 10, T0 + 30_000, market="swap", pos_side="long"),
                 J.Fill(label, "okx", "CL-USDT-SWAP", "sell", 1, 11, T0 + 5000_000, market="swap", pos_side="long")])
    old = j.trades()[0].key
    j.set_review(old, True)
    rows, _ = S.parse_okx_pos_hist(A, {"data": [hist_row(uTime=str(T0 + 5000_000))]})
    S._store(j, [], label, rows, [])
    new = [t for t in j.trades()][0].key
    assert new != old and j.reviews().get(new, (False,))[0] is True


class FakeAd:
    def __init__(self):
        self.calls = []

    async def fetch_candles(self, sym, per, limit, before):
        self.calls.append(before)
        step = 3600_000
        return [Candle(before - step * i, 1, 2, 0.5, 1.5, 1) for i in range(300, 0, -1)]


def test_candle_window():
    ad = FakeAd()
    o, c = T0, T0 + 5 * 3600_000
    cs = asyncio.run(fetch_trade_candles(ad, "CL-USDT-SWAP", "1h", o, c))
    s, e = window(o, c, "1h")
    assert cs[0].ts >= s and cs[-1].ts <= e and len(cs) >= 54 and ad.calls[0] == e


def test_spot_sell_without_buy_not_short():
    fs = [J.Fill("a", "okx", "BTC-USDT", "sell", 1, 90000, T0, 0, market="spot"),
          J.Fill("a", "okx", "BTC-USDT", "buy", 0.5, 80000, T0 + 1000, 0, market="spot"),
          J.Fill("a", "okx", "BTC-USDT", "sell", 2, 81000, T0 + 2000, 0, market="spot")]
    ts = J.aggregate(fs)
    assert len(ts) == 1 and ts[0].direction == "long" and ts[0].closed and round(ts[0].pnl) == 500
