# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from PySide6.QtWidgets import QPushButton
from qfluentwidgets import PrimaryPushButton, PushButton, ToolButton, FluentIcon as FIF

from cryptotrading.ui.theme import buttons as B


def test_kind_inference(qapp):
    assert B.kind_of(PrimaryPushButton("a")) == "primary"
    assert B.kind_of(ToolButton(FIF.ADD)) == "icon"
    assert B.kind_of(PushButton("a")) == "secondary"
    b = PushButton("x"); b.setProperty("btnKind", "danger")
    assert B.kind_of(b) == "danger"


def test_qss_all_kinds_both_themes(qapp):
    for k in B.KINDS:
        for d in (True, False):
            q = B.button_qss(k, d)
            assert "border-radius" in q or k == "link"
            assert "hover" in q and "disabled" in q


def test_style_and_show_filter(qapp):
    B.install(qapp)
    b = PushButton("ok"); b.show(); qapp.processEvents()
    assert b.property("btnStyled") and "border-radius" in b.styleSheet()
    s = PushButton("skip"); s.setProperty("btnSkip", True); s.show(); qapp.processEvents()
    assert not s.property("btnStyled")
    B.restyle_all()


def test_total_card_pills(qapp):
    from cryptotrading.ui.pages.assets_page import TotalCard
    c = TotalCard(); c.set_pnl_tone(c.todayLabel, 5.0); assert "34,197,94" in c.todayLabel.styleSheet()
    c.set_pnl_tone(c.histLabel, -1.0); assert "239,68,68" in c.histLabel.styleSheet()
