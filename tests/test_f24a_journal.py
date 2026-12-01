# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.core.journal import Fill, Journal, aggregate, compute_mae_mfe


def F(side, q, p, ts, fee=0.0):
    return Fill("a", "okx", "BTC/USDT", side, q, p, ts, fee=fee, market="swap")


def test_add_and_close():
    t = aggregate([F("buy", 1, 100, 1, 0.1), F("buy", 1, 110, 2, 0.1), F("sell", 2, 120, 3, 0.2)])
    assert len(t) == 1 and t[0].closed and t[0].direction == "long"
    assert t[0].entry_avg == 105 and t[0].exit_avg == 120 and t[0].pnl == 30
    assert abs(t[0].fee - 0.4) < 1e-9 and t[0].max_qty == 2


def test_reverse_splits():
    t = aggregate([F("buy", 1, 100, 1), F("sell", 3, 110, 2), F("buy", 2, 100, 3)])
    assert len(t) == 2
    assert t[0].direction == "long" and t[0].pnl == 10 and t[0].closed
    assert t[1].direction == "short" and t[1].pnl == 20 and t[1].closed


def test_open_and_partial():
    t = aggregate([F("sell", 2, 100, 1), F("buy", 1, 90, 2)])
    assert len(t) == 1 and not t[0].closed and t[0].pnl == 10


def test_mae_mfe():
    t = aggregate([F("buy", 1, 100, 10), F("sell", 1, 110, 30)])[0]
    c = [(5, 0, 200, 1, 0), (10, 0, 105, 95, 0), (20, 0, 115, 98, 0), (30, 0, 112, 105, 0), (40, 0, 300, 0, 0)]
    assert compute_mae_mfe(t, c) == (5, 15)


def test_db_csv(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("ts,exchange,account,symbol,side,qty,price\n1,okx,a,eth/usdt,buy,1,10\n2,okx,a,eth/usdt,sell,1,12\n")
    j = Journal(tmp_path / "j.sqlite")
    assert j.import_csv(p) == 2 and j.import_csv(p) == 0
    j.add_manual(symbol="X", side="buy", qty=1, price=1, ts=5)
    ts = j.trades()
    assert len(ts) == 2 and ts[0].pnl == 2
