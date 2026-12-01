# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.core import journal as J
from cryptotrading.core import journal_stats as JS


def _trades():
    return J.aggregate(JS.demo_fills(now_ms=1_800_000_000_000))


def test_filters_and_summary():
    ts = _trades()
    assert len(ts) >= 30
    wins = JS.filter_trades(ts, JS.Filters(pnl="win"))
    assert wins and all(t.net_pnl > 0 for t in wins)
    longs = JS.filter_trades(ts, JS.Filters(direction="long", symbol="btc"))
    assert all(t.direction == "long" and "BTC" in t.symbol for t in longs)
    s = JS.summarize(ts)
    assert s.count == sum(1 for t in ts if t.closed)
    assert abs(s.total_pnl - sum(t.net_pnl for t in ts if t.closed)) < 1e-6
    assert s.max_drawdown >= 0 and s.pending == s.count


def test_review_status_filter(tmp_path):
    j = J.Journal(tmp_path / "j.sqlite")
    j.add_fills(JS.demo_fills(now_ms=1_800_000_000_000))
    ts = j.trades()
    j.set_review(ts[0].key, True, ["追涨"])
    rv = j.reviews()
    assert len(JS.filter_trades(ts, JS.Filters(status="done"), rv)) == 1
    assert JS.filter_trades(ts, JS.Filters(tag="追涨"), rv)[0].key == ts[0].key
    assert JS.summarize(ts, rv).pending == sum(1 for t in ts if t.closed) - (1 if ts[0].closed else 0)


def test_calendar_grid_and_pnl_by_day():
    g = JS.month_grid(2026, 11)
    assert g[0][6] == "2026-11-01" and all(len(w) == 7 for w in g)
    d = JS.pnl_by_day(_trades())
    assert d and abs(sum(d.values()) - JS.summarize(_trades()).total_pnl) < 1e-6


def test_page(qapp, tmp_path):
    from cryptotrading.ui.pages.review_page import ReviewPage
    pg = ReviewPage(journal=J.Journal(tmp_path / "p.sqlite"), demo=True)
    assert pg.usingDemo and pg.table.rowCount() > 0
    n = pg.table.rowCount()
    pg.pnlBox.setCurrentIndex(1)
    assert 0 < pg.table.rowCount() < n
    pg.clear_filters()
    assert pg.table.rowCount() == n
    pg2 = ReviewPage(journal=J.Journal(tmp_path / "e.sqlite"), demo=False)
    assert pg2.table.rowCount() == 0 and pg2.tiles["pending"].valueLabel.text() == "0"
