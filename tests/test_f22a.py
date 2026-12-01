# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from PySide6.QtWidgets import QFrame

from cryptotrading.core.accounts import Account, AccountStore
from cryptotrading.ui.theme.flow import CARD_H, CardFlow, compute_columns


def test_compute_columns():
    assert compute_columns(700)[0] == 2
    assert compute_columns(1000)[0] == 3
    assert compute_columns(1400)[0] == 4
    for w in (700, 900, 1100, 1300, 1800):
        cols, cw = compute_columns(w)
        assert 2 <= cols <= 4 and 300 <= cw <= 420
    assert compute_columns(280)[0] == 1          # 极窄窗口退化为 1 列


def test_card_flow_fixed_height_and_reflow(qapp):
    f = CardFlow()
    for _ in range(7):
        f.addWidget(QFrame())
    f.resize(1400, 900)
    f.reflow()
    cards = f.cards()
    assert all(c.height() == CARD_H for c in cards)
    assert len({c.y() for c in cards}) == 2 and f.columns() == 4
    f.resize(700, 900)
    f.reflow()
    assert f.columns() == 2 and len({c.y() for c in f.cards()}) == 4
    f.resize(700, 2000)                          # 窗口变高不拉伸卡片
    f.reflow()
    assert all(c.height() == CARD_H for c in f.cards())
    c0 = f.cards()[0]
    c0.setParent(None)
    assert c0 not in f.cards()


def test_main_window_nav_removed(qapp):
    from cryptotrading.ui.main_window import MainWindow
    w = MainWindow()
    assert not hasattr(w, "orderPage") and not hasattr(w, "multiOrderPage")
    assert "orderPage" not in w.navigationInterface.items and "multiOrderPage" not in w.navigationInterface.items
    w.close()


def test_portfolio_placeholder_and_default_account(qapp, tmp_path, monkeypatch):
    monkeypatch.delenv("CRYPTOTRADING_DEMO", raising=False)
    monkeypatch.delenv("CRYPTOVIEW_DEMO", raising=False)
    from cryptotrading.ui.pages.portfolio_page import PortfolioPage
    st = AccountStore(tmp_path / "a.json", tmp_path / "k")
    p = PortfolioPage(store=st)
    assert p.stack.currentWidget() is p.placeholder and p.addBtn.text() == "去添加账户"
    st.add(Account("okx", "a1", "k" * 10, "s", "p"))
    st.add(Account("bybit", "a2", "k" * 10, "s", "p"))
    p.reload_accounts()
    assert p.stack.currentWidget() is p.content and p.accountBox.currentIndex() == 0
    assert p.current_account().name == "a1"
    p.set_data({})
    assert all(b.stack.currentWidget() is b.empty for b in p.boxes.values())


def test_portfolio_demo_account(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")
    from cryptotrading.ui.pages.portfolio_page import DEMO_ACCOUNT, PortfolioPage
    p = PortfolioPage(store=AccountStore(tmp_path / "a.json", tmp_path / "k"))
    assert p.stack.currentWidget() is p.content and p.accountBox.currentText() == DEMO_ACCOUNT
    assert p.tables["positions"].rowCount() == 2


def test_trade_panel_exchange_filter_and_results(qapp, tmp_path):
    from cryptotrading.core.multi_order import OrderResult
    from cryptotrading.ui.pages.trade_panel import TradePanel, results_html
    st = AccountStore(tmp_path / "a.json", tmp_path / "k")
    for ex, n in (("okx", "a"), ("okx", "b"), ("bybit", "c")):
        st.add(Account(ex, n, "k" * 10, "s", "p"))
    p = TradePanel(store=st)
    assert [p.exBox.itemText(i) for i in range(p.exBox.count())] == ["全部交易所", "bybit", "okx"]
    p.exBox.setCurrentIndex(2)
    assert sorted(a.name for a in p.selected_accounts()) == ["a", "b"]
    p.exBox.setCurrentIndex(1)
    assert [a.name for a in p.selected_accounts()] == ["c"]
    p.exBox.setCurrentIndex(0)
    assert len(p.selected_accounts()) == 3
    html = results_html([OrderResult("okx·a", True, "ok"), OrderResult("bybit·c", False, "余额不足")])
    assert "成功 1 / 失败 1" in html and "✓ okx·a" in html and "✗ bybit·c" in html and "余额不足" in html


def test_strategy_square_cards_fixed_height(qapp):
    from cryptotrading.ui.pages.strategy_page import StrategyPage
    sp = StrategyPage()
    sq = sp.squareView
    sq.resize(1200, 900)
    sq.grid.resize(1100, 2000)
    sq.grid.reflow()
    cards = sq.grid.cards()
    assert cards and all(c.height() == CARD_H for c in cards)
