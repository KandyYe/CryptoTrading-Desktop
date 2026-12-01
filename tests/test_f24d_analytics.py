# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.core import journal as J
from cryptotrading.core import journal_analytics as A
from cryptotrading.core.journal_review import ReviewNote


def _t(i, pnl, strat="s1", direction="long", dur=1800_000):
    return J.Trade("a", "okx", "BTC-USDT", "spot", direction, 1_700_000_000_000 + i * 86_400_000,
                   1_700_000_000_000 + i * 86_400_000 + dur, pnl=pnl, closed=True, strategy=strat,
                   entry_avg=100, max_qty=1)


def test_group_and_buckets():
    ts = [_t(0, 10), _t(1, -5), _t(2, 20, "s2"), _t(3, -10, "s2", "short", 5 * 3600_000)]
    rows = {r.name: r for r in A.group_stats(ts, "strategy")}
    assert rows["s1"].count == 2 and rows["s1"].win_rate == 50 and rows["s1"].total_pnl == 5
    assert rows["s2"].payoff == 2.0
    assert {r.name for r in A.group_stats(ts, "duration")} == {"1小时内", "4-24小时"}
    assert len(A.group_stats(ts, "weekday")) >= 2


def test_errors_plan_scores_equity():
    ts = [_t(0, 10), _t(1, -5), _t(2, -20), _t(3, 30)]
    notes = {ts[1].key: ReviewNote(errors=["追涨杀跌"], followed_plan=0, exec_score=2),
             ts[2].key: ReviewNote(errors=["追涨杀跌", "未设止损"], followed_plan=0, exec_score=1),
             ts[3].key: ReviewNote(followed_plan=1, exec_score=5),
             ts[0].key: ReviewNote(followed_plan=1, exec_score=4)}
    ec = A.error_costs(ts, notes)
    assert ec[0].name == "追涨杀跌" and ec[0].count == 2 and ec[0].loss == -25
    pe = A.plan_execution(ts, notes)
    assert pe.rate == 50 and pe.followed_pnl == 40 and pe.broke_pnl == -25
    assert A.score_correlation(A.score_points(ts, notes)) > 0.9
    _x, eq, dd = A.equity_curve(ts)
    assert eq == [10, 5, -15, 15] and dd == [0, -5, -25, 0]


def test_page_stats(qapp, tmp_path):
    from cryptotrading.ui.pages.review_page import ReviewPage
    p = ReviewPage(journal=J.Journal(tmp_path / "j.sqlite"), demo=True)
    assert p.statsPanel.groupTable.rowCount() > 0
    assert p.statsPanel.errTable.rowCount() > 0
    p.statsPanel.tabs.set_current("hour")
    assert p.statsPanel.groupTable.rowCount() > 0
