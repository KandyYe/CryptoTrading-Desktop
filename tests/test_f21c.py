# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import tempfile, pathlib

from PySide6.QtCore import Qt

from cryptotrading.ui import theme as th
from cryptotrading.ui.theme import tokens as T


def test_page_title_and_margins(qapp):
    lab = th.page_title("价格预警")
    assert "font-size:20px" in lab.styleSheet() and th.PAGE_MARGINS == (24, 24, 24, 24)


def test_table_card_state(qapp):
    from PySide6.QtWidgets import QTableWidget
    t = QTableWidget(0, 2)
    card = th.TableCard(t, "没有数据", "提示")
    assert card.stack.currentWidget() is card.empty
    t.setRowCount(1); card.update_state()
    assert card.stack.currentWidget() is card.table
    assert t.verticalHeader().defaultSectionSize() == T.ROW_H


def test_alert_page_empty_and_rows(qapp):
    from cryptotrading.core.alerts import AlertRule, AlertStore, ABOVE
    from cryptotrading.ui.pages.alert_page import AlertPage
    st = AlertStore(pathlib.Path(tempfile.mkdtemp()) / "a.json")
    pg = AlertPage(None, st); pg.resize(900, 500); pg.show()
    assert pg.panel.stack.currentWidget() is pg.panel.empty
    pg.add_rule(AlertRule("okx", "BTC-USDT", ABOVE, 100000.0, False))
    assert pg.panel.stack.currentWidget() is pg.table
    assert pg.table.item(0, 0).text() == "OKX"
    assert pg.table.item(0, 3).textAlignment() & Qt.AlignmentFlag.AlignRight


def test_account_page_empty(qapp):
    from cryptotrading.core.accounts import AccountStore
    from cryptotrading.ui.pages.account_page import AccountPage
    import inspect
    sig = inspect.signature(AccountStore.__init__)
    st = AccountStore(pathlib.Path(tempfile.mkdtemp()) / "acc.json") if len(sig.parameters) > 1 else AccountStore()
    pg = AccountPage(None, st) if "store" in inspect.signature(AccountPage.__init__).parameters else AccountPage()
    assert pg.panel.stack.currentWidget() in (pg.panel.empty, pg.panel.table)


def test_assets_pctbar_and_colors(qapp):
    from cryptotrading.ui.pages.assets_table import PctBar, pnl_colors
    b = PctBar("$16,660.00  (38.7%)", 38.7); b.resize(180, 38); b.show(); b.grab()
    assert b.amount == "$16,660.00" and b.pctText == "(38.7%)"
    assert pnl_colors() == th.updown_colors()


def test_pages_use_unified_title(qapp):
    from cryptotrading.ui.pages.base import PlaceholderPage
    p = PlaceholderPage("x", "标题", "说明")
    assert "font-size:20px" in p.titleLabel.styleSheet()
