# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import os
os.environ["CRYPTOTRADING_DEMO"] = "1"
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout

from cryptotrading.ui.theme import ElidedCaption
from cryptotrading.ui.theme.flow import CARD_H, CardFlow, compute_columns


def _views(pg):
    return [pg.squareView, pg.aiGridView, pg.dcaView, pg.indicatorView]


def test_flow_grows_to_content(qapp):
    f = CardFlow()
    c = QFrame(); v = QVBoxLayout(c)
    for _ in range(12):
        lab = QLabel("x"); lab.setFixedHeight(30); v.addWidget(lab)
    f.addWidget(c); f.addWidget(QFrame())
    f.resize(1000, 800); f.reflow()
    assert f.effective_height() >= 12 * 30 > CARD_H
    assert all(x.height() == f.effective_height() for x in f.cards())
    small = CardFlow(); small.addWidget(QFrame()); small.resize(1000, 500); small.reflow()
    assert small.cards()[0].height() == CARD_H


def test_cards_fit_in_both_widths(qapp):
    from cryptotrading.ui.pages.strategy_page import StrategyPage
    pg = StrategyPage(favorites={"BTC-USDT"})
    for v in _views(pg):
        assert v.cards, v
        for width in (300, 420):
            f = v.grid
            f.resize(width * 2 + 16, 900); f.reflow()
            ch = f.effective_height(width)
            for c in v.cards:
                assert CardFlow.content_height(c, width) <= ch
        for c in v.cards:
            c.resize(300, v.grid.effective_height(300))
            lay = c.layout(); lay.activate()
            assert lay.totalMinimumSize().height() <= c.height()


def test_ret_label_not_truncated(qapp):
    from cryptotrading.ui.pages.strategy_page import StrategyPage
    pg = StrategyPage(favorites={"BTC-USDT"})
    for v in _views(pg):
        for c in v.cards:
            fm = QFontMetrics(c.retLabel.font())
            need = fm.horizontalAdvance("+999.99%")
            assert c.retLabel.minimumWidth() >= need
            c.resize(300, 300); c.layout().activate()
            assert c.retLabel.width() >= max(need, fm.horizontalAdvance(c.retLabel.text()))


def test_elided_caption(qapp):
    lab = ElidedCaption("间距 2% · 倍数 1.5× · 最多加仓 5 次 · 止盈 1.5% · 止损 10%")
    lab.show(); lab.resize(80, 20)
    assert lab.text().endswith("…") and lab.toolTip() == lab.fullText()
    lab.resize(900, 20)
    assert lab.text() == lab.fullText()


def test_dca_card_has_elided_params(qapp):
    from cryptotrading.ui.pages.strategy_page import StrategyPage
    pg = StrategyPage(favorites={"BTC-USDT"})
    c = pg.dcaView.cards[0]
    assert c.paramLabel.toolTip() and c.statLabel.toolTip()
