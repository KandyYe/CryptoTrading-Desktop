# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableWidget
from qfluentwidgets import Theme, setTheme

from cryptotrading.ui import theme as th
from cryptotrading.ui.theme import tokens as T


def test_signed_color(qapp):
    setTheme(Theme.DARK)
    up, down = th.updown_colors()
    assert th.signed_color("+312.40").name() == up and th.signed_color("-85.70").name() == down
    assert th.signed_color("+0.00") is None and th.signed_color("10x") is None


def test_updown_light_contrast(qapp):
    setTheme(Theme.LIGHT)
    try:
        up, down = th.updown_colors()
        for c in (up, down):
            assert T.contrast_ratio(c, T.LIGHT.card) >= 4.5
    finally:
        setTheme(Theme.DARK)


def test_style_and_fill_row(qapp):
    t = QTableWidget(2, 3); heads = ["账户", "数量", "未实现盈亏"]
    t.setHorizontalHeaderLabels(heads)
    th.style_table(t); th.align_headers(t, heads)
    th.fill_row(t, 0, ["OKX", "0.5", "+12.3"], heads)
    assert t.verticalHeader().defaultSectionSize() == T.ROW_H and not t.showGrid()
    assert t.item(0, 1).textAlignment() & Qt.AlignmentFlag.AlignRight
    assert t.item(0, 0).textAlignment() & Qt.AlignmentFlag.AlignLeft
    assert t.item(0, 2).foreground().color().name() == th.updown_colors()[0]
    assert t.horizontalHeaderItem(1).textAlignment() & Qt.AlignmentFlag.AlignRight


def test_market_page_empty_state_and_header(qapp):
    from cryptotrading.core.models import Ticker
    from cryptotrading.ui.pages.market_table import MarketTablePage
    from cryptotrading.core.watchlist import Watchlist
    import tempfile, pathlib
    wl = Watchlist(pathlib.Path(tempfile.mkdtemp()) / "w.json")
    pg = MarketTablePage("tmpPage", "市场", False, None, watchlist=wl)
    pg.resize(900, 500); pg.show()
    assert pg.stack.currentWidget() is pg.empty
    pg.set_tickers([Ticker(symbol="BTC/USDT", last=101.2, open24h=100.0, high24h=101, low24h=99, vol24h=1, quote_vol24h=2e6)])
    assert pg.stack.currentWidget() is pg.table
    m = pg.model
    hd = m.headerData(2, Qt.Orientation.Horizontal, Qt.ItemDataRole.TextAlignmentRole)
    assert hd & Qt.AlignmentFlag.AlignRight
    assert m.data(m.index(0, 3), Qt.ItemDataRole.ForegroundRole).name() == th.updown_colors()[0]
    assert m.data(m.index(0, 2), Qt.ItemDataRole.FontRole) is not None
    pg.searchEdit.setText("ZZZ")
    assert pg.stack.currentWidget() is pg.empty
