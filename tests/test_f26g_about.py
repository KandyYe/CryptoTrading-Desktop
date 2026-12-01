# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from PySide6.QtGui import QGuiApplication
from cryptotrading import donate
from cryptotrading.ui import about_section as a


def test_empty_hidden(qapp, monkeypatch):
    monkeypatch.setattr(donate, "DONATE_ADDRESSES", [("BTC", "Bitcoin", ""), ("ETH", "Ethereum", "  ")])
    s = a.DonateSection()
    assert s.cards == [] and hasattr(s, "emptyLabel")


def test_cards_copy_qr(qapp, monkeypatch):
    monkeypatch.setattr(donate, "DONATE_ADDRESSES", [("USDT", "TRC20", "TXyz123"), ("BTC", "Bitcoin", "")])
    s = a.DonateSection()
    assert len(s.cards) == 1
    s.cards[0].copy()
    assert QGuiApplication.clipboard().text() == "TXyz123"
    import segno
    assert [[bool(v) for v in r] for r in segno.make("TXyz123", error="m").matrix] == donate.qr_matrix("TXyz123")
    assert not s.cards[0].qr.pixmap().isNull()


def test_setting_page_has_groups(qapp):
    from cryptotrading.ui.pages.setting_page import SettingPage
    p = SettingPage()
    assert len(p.aboutExtraCards) == 5 and p.donateGroup is not None
