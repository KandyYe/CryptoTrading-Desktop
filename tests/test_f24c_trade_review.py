# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.core import journal as J, journal_review as R, journal_stats as JS


def _trades():
    return J.aggregate(JS.demo_fills(now_ms=1_800_000_000_000))


def test_note_roundtrip(tmp_path):
    j = J.Journal(tmp_path / "a.sqlite")
    assert R.load_note(j, "k").is_empty()
    n = R.ReviewNote(reasons=["突破"], exec_score=4, followed_plan=0, notes="心得", errors=["未设止损"])
    R.save_note(j, "k", n)
    assert R.load_note(j, "k") == n
    R.save_errors(j, ["自定义"])
    assert R.custom_errors(j) == ["自定义"]


def test_pick_period():
    assert R.pick_period(30 * 60000) == "1m"
    assert R.pick_period(2 * 86400000) == "1h"


def test_dialog(qapp, tmp_path):
    from cryptotrading.ui.pages.trade_review_dialog import TradeReviewDialog
    ts = _trades()[:3]
    j = J.Journal(tmp_path / "b.sqlite")
    d = TradeReviewDialog(j, ts, 0, demo=True)
    assert d.fillTable.rowCount() == len(ts[0].fills)
    d.notes.setPlainText("abc")
    d.go(1)
    assert d.i == 1 and R.load_note(j, ts[0].key).notes == "abc"
    d.go(-1)
    assert d.notes.toPlainText() == "abc"
    d.mark_done()
    assert j.reviews()[ts[0].key][0]
