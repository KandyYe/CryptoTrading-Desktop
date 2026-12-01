# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import os
os.environ["CRYPTOTRADING_DEMO"] = "1"
import time
from cryptotrading.core import asset_tabs as T
from cryptotrading.ui.pages.assets_page import AssetsPage, demo_service


def svc(tmp_path):
    return demo_service(tmp_path / "a.db", tmp_path / "g.json")


def test_distribution(tmp_path):
    rows = T.account_distribution(svc(tmp_path))
    assert len(rows) == 2 and abs(sum(r["pct"] for r in rows) - 100) < 1e-6
    assert T.exchange_distribution(rows)[0]["exchange"] in ("okx", "binance")


def test_calendar(tmp_path):
    s = svc(tmp_path)
    pnl = T.daily_pnl(s.trend(60))
    assert pnl
    d = time.localtime()
    g = T.month_grid(d.tm_year, d.tm_mon, pnl)
    assert all(len(w) == 7 for w in g["weeks"])


def test_strategy_and_ledger():
    rows = T.demo_ledger()
    sp = T.strategy_pnl(rows)
    assert all(abs(e["net"] - e["pnl"] - e["fee"] - e["funding"]) < 1e-9 for e in sp)
    assert len(T.filter_ledger(rows, typ="fee")) < len(rows)
    page, pages = T.paginate(rows, 2, 10)
    assert pages == 4 and len(page) == 10
    assert T.ledger_csv(rows).startswith("时间")


def test_risk_and_report(tmp_path, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_HOME", str(tmp_path))
    s = svc(tmp_path)
    assert any(a["rule"] == "coin" for a in T.evaluate_risk(s, {"coin_pct": 1}))
    s.errors["x"] = "boom"
    assert any(a["rule"] == "conn" for a in T.evaluate_risk(s))
    rep = T.build_report(s)
    assert "close" in rep and T.save_report(rep)[0]["date"] == rep["date"]


def test_page_tabs(qapp, tmp_path):
    p = AssetsPage(None, service=svc(tmp_path))
    for k in ("accounts", "calendar", "ledger", "report"):
        p.set_body_tab(k)
        assert p.tabWidgets[k].isVisibleTo(p)
    p.set_body_tab("ledger")
    out = tmp_path / "l.csv"
    p.tabWidgets["ledger"].export(str(out))
    assert out.exists()
    assert set(p.tabWidgets) == {"accounts", "calendar", "ledger", "report"}
    assert "strategy" not in p.bodyPivot.items and "risk" not in p.bodyPivot.items
    assert not hasattr(p.totalCard, "statusBtns")


def test_risk_background_push(qapp, tmp_path, monkeypatch):
    """风控不在界面显示，后台检查并推送；同一告警只推一次。"""
    p = AssetsPage(None, service=svc(tmp_path))
    sent = []
    p.risk_sender = lambda *a: sent.append(a)
    p._risk_sent = set()
    p.service.errors["x"] = "boom"
    new = p.check_risk()
    assert any(a["rule"] == "conn" for a in new) and sent and sent[0][3] == "risk"
    n = len(sent)
    assert p.check_risk() == [] and len(sent) == n
    del p.service.errors["x"]; p.check_risk()
    p.service.errors["x"] = "boom"
    assert p.check_risk() and len(sent) > n
