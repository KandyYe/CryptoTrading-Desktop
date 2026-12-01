# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading import strategies as st
from cryptotrading.ui.pages.builtin_view import BuiltinCard, tooltip_text


def test_tooltip_and_summary(qapp):
    info = st.list_strategies()[0]
    t = tooltip_text(info)
    assert info.en_name in t and info.name in t and "默认周期" in t and "规则说明" in t
    c = BuiltinCard(info)
    assert c.toolTip() == t
    assert "Category" not in c.rule.text() and "基于" in c.rule.text()
