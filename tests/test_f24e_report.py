# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from datetime import datetime

from cryptotrading.core import journal as J, journal_report as R, journal_stats as JS


def _trades():
    return [t for t in J.aggregate(JS.demo_fills()) if t.closed]


def test_exports(tmp_path, qapp):
    tr = _trades()
    assert R.export_csv(tr, tmp_path / "a.csv") == len(tr)
    assert "总盈亏" in R.export_markdown(tr, tmp_path / "a.md")
    R.export_pdf(tr, tmp_path / "a.pdf")
    assert (tmp_path / "a.pdf").read_bytes()[:4] == b"%PDF"


def test_reminders_once():
    tr = _trades()
    st = {"remind_on_close": True, "seen": []}
    assert len(R.due_reminders(tr, {}, st)) == len(tr)
    assert R.due_reminders(tr, {}, {"remind_on_close": False}) == []


def test_weekly(monkeypatch):
    tr = _trades()
    sent = []
    now = datetime.fromtimestamp(max(t.close_ts for t in tr) / 1000)
    assert R.send_weekly_if_due(tr, {}, lambda *a: sent.append(a), now=now, force=True)
    assert sent and "小结" in sent[0][0]
    assert not R.send_weekly_if_due(tr, {}, lambda *a: sent.append(a), now=now)
