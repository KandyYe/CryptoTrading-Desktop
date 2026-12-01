# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.core.journal import Fill, Journal, aggregate
from cryptotrading.core.journal_sync import apply_okx_meta, parse_okx


def F(side, qty, px, ts, ps="", **kw):
    return Fill("a", "okx", "CL-USDT-SWAP", side, qty, px, ts, market="swap", pos_side=ps, **kw)


def test_screenshot_case():
    fs = [F("buy", 999, 87.7919, 1, "long"), F("buy", 111, 87.7919, 2, "long"),
          F("sell", 1110, 82.1612, 3, "long", pnl=-6250.0, fee=50.9, ct_val=1.0, leverage=20.0)]
    ts = aggregate(fs)
    assert len(ts) == 1 and ts[0].closed and ts[0].direction == "long"
    assert abs(ts[0].pnl + 6250) < 1
    assert abs(ts[0].return_pct - (-6250 - 50.9) / (87.7919 * 1110 / 20) * 100) < 0.1
    assert ts[0].margin < ts[0].notional


def test_hedge_overlap_no_reverse():
    fs = [F("buy", 10, 100, 1, "long"), F("sell", 5, 100, 2, "short"),
          F("sell", 10, 110, 3, "long"), F("buy", 5, 90, 4, "short")]
    ts = aggregate(fs)
    assert len(ts) == 2 and all(t.closed for t in ts)
    d = {t.direction: t for t in ts}
    assert abs(d["long"].pnl - 100) < 1e-9 and abs(d["short"].pnl - 50) < 1e-9


def test_net_mode_reverse_and_ctval():
    fs = [F("buy", 10, 100, 1), F("sell", 15, 110, 2), F("buy", 5, 100, 3)]
    ts = aggregate(fs)
    assert [t.direction for t in ts] == ["long", "short"]
    ts2 = aggregate([F("buy", 10, 100, 1, ct_val=0.01), F("sell", 10, 110, 2, ct_val=0.01)])
    assert abs(ts2[0].pnl - 1.0) < 1e-9


def test_parse_okx_and_meta_and_db(tmp_path):
    class A:
        exchange = "okx"; name = "x"; label = "x"; testnet = False
    r = {"data": [{"instId": "CL-USDT-SWAP", "side": "sell", "fillSz": "10", "fillPx": "82", "ts": "5",
                   "fee": "-1.5", "fillPnl": "-60", "posSide": "long", "ordId": "9", "execType": "T",
                   "tradeId": "t1", "billId": "b1"}]}
    fl, _ = parse_okx(A(), r, "SWAP")
    assert fl[0].pos_side == "long" and fl[0].pnl == -60 and fl[0].order_id == "9"
    apply_okx_meta(fl, {"CL-USDT-SWAP": 1.0}, {("CL-USDT-SWAP", "long"): [(10, 20.0)]})
    assert fl[0].leverage == 20.0
    j = Journal(tmp_path / "j.sqlite")
    j.add_fills(fl)
    g = j.fills()[0]
    assert g.pos_side == "long" and g.leverage == 20.0 and g.pnl == -60
    fl[0].leverage = 10.0
    j.add_fills(fl)
    assert j.fills()[0].leverage == 10.0
