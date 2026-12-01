# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations
from ...i18n import tr

import asyncio

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QTableWidgetItem, QVBoxLayout
from qfluentwidgets import (BodyLabel, ComboBox, InfoBar, InfoBarPosition, PrimaryPushButton,
                            PushButton, TableWidget, CheckBox)
from ..theme import Card, PAGE_MARGINS, TableCard, align_headers, fill_row, page_title

from .num_edit import NumEdit
from ...config import EXCHANGES, cfg
from ...core.alerts import ABOVE, BELOW, AlertRule, AlertStore
from ...core.datahub import DataHub

SYMBOLS = ["BTC-USDT", "ETH-USDT", "SOL-USDT", "XRP-USDT", "DOGE-USDT"]


class AlertPage(QFrame):
    """价格预警：增删规则，订阅 ticker，触发时弹出应用内通知 + 系统托盘通知。"""

    def __init__(self, parent=None, store: AlertStore | None = None):
        super().__init__(parent)
        self.setObjectName("alertPage")
        self.store = store or AlertStore()
        self.hub: DataHub | None = None
        self._tokens: dict[tuple, tuple] = {}
        self.tray = None
        self.notified: list[str] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(*PAGE_MARGINS)
        lay.setSpacing(16)
        lay.addWidget(page_title(tr("价格预警"), self))

        formCard = Card(self)
        row = QHBoxLayout(); row.setSpacing(8)
        self.exchangeBox = ComboBox(self)
        self.exchangeBox.addItems([str(e) for e in EXCHANGES])
        self.symbolBox = ComboBox(self)
        self.symbolBox.addItems(SYMBOLS)
        self.dirBox = ComboBox(self)
        self.dirBox.addItems([tr("上破（≥）"), tr("跌破（≤）")])
        self.priceSpin = NumEdit(self, 4)
        self.priceSpin.setRange(0, 10_000_000)
        self.priceSpin.setDecimals(4)
        self.priceSpin.setValue(100000)
        self.priceSpin.setFixedWidth(190)
        self.repeatCheck = CheckBox(tr("重复提醒"), self)
        self.addBtn = PrimaryPushButton(tr("添加预警"), self)
        self.addBtn.clicked.connect(self.add_from_form)
        for w in (BodyLabel(tr("交易所"), self), self.exchangeBox, self.symbolBox, self.dirBox,
                  BodyLabel(tr("价格"), self), self.priceSpin, self.repeatCheck, self.addBtn):
            row.addWidget(w)
        row.addStretch(1)
        formCard.body.addLayout(row)
        lay.addWidget(formCard)

        self.table = TableWidget(self)
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels([tr("交易所"), tr("交易对"), tr("条件"), tr("价格"), tr("状态"), tr("操作")])
        self.heads = [tr("交易所"), tr("交易对"), tr("条件"), tr("价格"), tr("状态"), tr("操作")]
        self.panel = TableCard(self.table, tr("还没有价格预警"), tr("在上方选择交易对与价格，点“添加预警”即可"), self)
        align_headers(self.table, self.heads)
        lay.addWidget(self.panel, 1)
        self.refresh()
        self._subscribe_all()

    # ---- 规则管理
    def add_from_form(self):
        rule = AlertRule(self.exchangeBox.currentText(), self.symbolBox.currentText(),
                         ABOVE if self.dirBox.currentIndex() == 0 else BELOW,
                         self.priceSpin.value(), self.repeatCheck.isChecked())
        self.add_rule(rule)

    def add_rule(self, rule: AlertRule):
        self.store.add(rule)
        self.refresh()
        self._subscribe_all()

    def remove_rule(self, rid: str):
        self.store.remove(rid)
        self.refresh()

    def refresh(self):
        self.table.setRowCount(len(self.store.rules))
        for i, r in enumerate(self.store.rules):
            vals = [r.exchange.upper(), r.symbol, tr("上破 ≥") if r.direction == ABOVE else tr("跌破 ≤"), f"{r.price:g}",
                    (tr("监控中") if r.enabled else tr("已触发")) + (tr("（重复）") if r.repeat else "")]
            fill_row(self.table, i, vals, self.heads)
            btn = PushButton(tr("删除"), self)
            btn.clicked.connect(lambda _=False, rid=r.id: self.remove_rule(rid))
            self.table.setCellWidget(i, 5, btn)
        self.panel.update_state()

    # ---- 行情与触发
    def _subscribe_all(self):
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        if self.hub is None:
            from ...exchanges import create_adapter
            self.hub = DataHub(lambda n: create_adapter(n, cfg.proxy_url()))
        for r in self.store.rules:
            key = (r.exchange, r.symbol)
            if r.enabled and key not in self._tokens:
                self._tokens[key] = self.hub.subscribe(
                    r.exchange, "ticker", r.symbol, lambda t, k=key: self.on_ticker(k[0], k[1], t))

    def on_ticker(self, exchange: str, symbol: str, ticker):
        for r in self.store.check(exchange, symbol, ticker.last):
            self.notify(r.text(ticker.last))
        self.refresh()

    def notify(self, text: str):
        self.notified.append(text)
        InfoBar.warning("价格预警", text, duration=8000, position=InfoBarPosition.TOP_RIGHT, parent=self.window())
        if self.tray is not None:
            self.tray.showMessage(tr("价格预警"), text)
