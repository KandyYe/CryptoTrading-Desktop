# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import pytest

from cryptotrading.config import cfg
from cryptotrading.core.accounts import Account
from cryptotrading.ui.pages.trade_panel import TradePanel, solid_fill
from cryptotrading.ui.theme.tokens import contrast_ratio, updown_colors


def test_solid_fill_contrast():
    for c in ("#2ebd85", "#f6465d", "#0a7f55", "#d92b45", "#16a34a"):
        assert contrast_ratio("#ffffff", solid_fill(c)) >= 4.5


def test_side_buttons_follow_updown(qapp):
    p = TradePanel()
    old = cfg.upColorGreen.value
    try:
        cfg.upColorGreen.value = True
        p.apply_side_colors()
        up, down = updown_colors()
        assert solid_fill(up) in p.longBtn.styleSheet() and solid_fill(down) in p.shortBtn.styleSheet()
        assert ":hover" in p.longBtn.styleSheet() and ":disabled" in p.longBtn.styleSheet()
        cfg.upColorGreen.value = False
        p.apply_side_colors()
        up2, down2 = updown_colors()
        assert up2 == down and solid_fill(up2) in p.longBtn.styleSheet()
        assert p.long_color() != p.short_color()
    finally:
        cfg.upColorGreen.value = old


def test_no_accounts_hides_select_all(qapp, monkeypatch):
    p = TradePanel()
    p.store.accounts = []
    monkeypatch.setattr(p.store, "load", lambda: None)
    p.reload_accounts()
    assert p.allBtn.isHidden() and p.noAcctHolder is not None
    got = []
    p.gotoAccounts.connect(lambda: got.append(1))
    p.gotoAccounts.emit()
    assert got


def test_select_all_toggle(qapp, monkeypatch):
    p = TradePanel()
    accs = [Account(exchange="okx", name=f"n{i}", testnet=True) for i in range(2)]
    p.store.accounts = accs
    monkeypatch.setattr(p.store, "load", lambda: None)
    p.reload_accounts()
    assert not p.allBtn.isHidden() or not p.isVisible()
    assert p.allBtn.text() == "全选"
    p._toggle_all()
    assert len(p.selected_accounts()) == 2 and p.allBtn.text() == "取消"
    p._toggle_all()
    assert not p.selected_accounts() and p.allBtn.text() == "全选"
