# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import os
os.environ["CRYPTOTRADING_DEMO"] = "1"
from cryptotrading.ui.pages.assets_page import AssetsPage, demo_service


def make(tmp_path):
    return AssetsPage(None, service=demo_service(tmp_path / "a.db", tmp_path / "g.json"))


def test_cards(qapp, tmp_path):
    p = make(tmp_path)
    assert p.totalCard.amountLabel.text().startswith("$")
    assert p.totalCard.todayLabel.text().startswith("今日")
    assert p.pie_items and p.holdLabel.text().startswith("持有")
    assert len(p.trend_data) > 20


def test_quote_hide_range(qapp, tmp_path):
    p = make(tmp_path)
    p.set_quote("CNY"); assert p.totalCard.amountLabel.text().startswith("¥")
    p.toggle_hidden(); assert p.totalCard.amountLabel.text() == "****"
    p.toggle_hidden()
    n30 = len(p.trend_data); p.set_range("7天"); assert len(p.trend_data) < n30


def test_groups_and_tabs(qapp, tmp_path):
    p = make(tmp_path)
    names = [g.name for g in p._groups]
    assert names[0] == "全部资产" and "OKX" in names
    total_all = p.service.total_usdt(p.selected_ids())
    p._on_group(names.index("OKX"))
    assert p.service.total_usdt(p.selected_ids()) < total_all
    p.set_account_tab("demo1"); assert p.selected_ids() == ["demo1"]
    p.set_sub_tab("funding")
    assert p.service.total_usdt(["demo1"], "funding") == 2500
    p.edit_principal(1000); assert p.service.pnl()["principal"] == 1000


def test_add_group(qapp, tmp_path):
    p = make(tmp_path)
    p.service.add_group("组A", ["demo1"]); p.rebuild_groups()
    assert any(g.name == "组A" for g in p._groups)
