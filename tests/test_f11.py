# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from types import SimpleNamespace

from cryptotrading.core.alerts import ABOVE, BELOW, AlertRule, AlertStore


def test_rules_and_persist(tmp_path):
    p = tmp_path / "a.json"
    s = AlertStore(p)
    s.add(AlertRule("OKX", "BTC-USDT", ABOVE, 100))
    s.add(AlertRule("OKX", "BTC-USDT", BELOW, 50, repeat=True))
    assert s.check("OKX", "BTC-USDT", 80) == []
    assert len(s.check("OKX", "BTC-USDT", 101)) == 1
    assert s.check("OKX", "BTC-USDT", 102) == []      # 一次性已停用
    assert len(s.check("OKX", "BTC-USDT", 49)) == 1
    assert len(s.check("OKX", "BTC-USDT", 48)) == 1   # 重复
    assert s.check("OKX", "ETH-USDT", 1) == []
    assert len(AlertStore(p).rules) == 2


def test_page(qapp, tmp_path):
    from cryptotrading.ui.pages.alert_page import AlertPage
    pg = AlertPage(store=AlertStore(tmp_path / "b.json"))
    pg.add_rule(AlertRule("OKX", "BTC-USDT", ABOVE, 100))
    assert pg.table.rowCount() == 1
    pg.notify = lambda t: pg.notified.append(t)
    pg.on_ticker("OKX", "BTC-USDT", SimpleNamespace(last=150))
    assert len(pg.notified) == 1
    pg.remove_rule(pg.store.rules[0].id)
    assert pg.table.rowCount() == 0
