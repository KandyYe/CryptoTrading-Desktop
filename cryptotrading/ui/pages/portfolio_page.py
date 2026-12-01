# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""持仓/委托/成交/资产面板：选择账户后读取私有接口只读数据；演示模式使用模拟数据。"""
from __future__ import annotations
from ...i18n import tr

import asyncio
from datetime import datetime

from PySide6.QtWidgets import QFrame, QHBoxLayout, QStackedLayout, QTableWidgetItem, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, ComboBox, InfoBar, Pivot, PrimaryPushButton, TableWidget,
                            TitleLabel)

from ...config import cfg
from ...core.accounts import Account, AccountStore, shared_store
from ...core.datahub import demo_enabled
from ...exchanges.private import Balance, Fill, OpenOrder, Position, PrivateClient

HEADERS = {
    "positions": [tr("交易对"), tr("方向"), tr("数量"), tr("开仓价"), tr("未实现盈亏"), tr("杠杆")],
    "orders": [tr("交易对"), tr("方向"), tr("类型"), tr("价格"), tr("数量"), tr("已成交"), tr("状态")],
    "fills": [tr("时间"), tr("交易对"), tr("方向"), tr("价格"), tr("数量"), tr("手续费")],
    "balances": [tr("币种"), tr("可用"), tr("冻结"), tr("合计")],
}
EMPTY_HINT = {"positions": tr("当前没有持仓"), "orders": tr("当前没有委托"), "fills": tr("暂无成交记录"), "balances": tr("暂无资产")}
DEMO_ACCOUNT = tr("演示账户 · OKX（模拟盘）")
TITLES = {"positions": tr("持仓"), "orders": tr("当前委托"), "fills": tr("成交记录"), "balances": tr("资产")}


def demo_data():
    return dict(
        positions=[Position("BTC-USDT-SWAP", "long", 0.5, 67210.5, 312.4, 10),
                   Position("ETH-USDT-SWAP", "short", 4.0, 3520.2, -85.7, 5)],
        orders=[OpenOrder("BTC-USDT", "1001", "buy", "limit", 66000, 0.2, 0.0, "live"),
                OpenOrder("SOL-USDT", "1002", "sell", "limit", 190, 10, 2.0, "partially_filled")],
        fills=[Fill("BTC-USDT-SWAP", "buy", 67210.5, 0.5, 1.68, 1731200000000),
               Fill("ETH-USDT-SWAP", "sell", 3520.2, 4.0, 0.7, 1731203600000)],
        balances=[Balance("USDT", 10234.5, 500.0), Balance("BTC", 0.35, 0.0)],
    )


def rows_of(kind: str, items) -> list[list[str]]:
    out = []
    for x in items:
        if kind == "positions":
            out.append([x.symbol, tr("多") if x.side == "long" else tr("空"), f"{x.size:g}", f"{x.entry:g}",
                        f"{x.upl:+.2f}", f"{x.leverage:g}x"])
        elif kind == "orders":
            out.append([x.symbol, x.side, x.type, f"{x.price:g}", f"{x.size:g}", f"{x.filled:g}", x.status])
        elif kind == "fills":
            t = datetime.fromtimestamp(x.time / 1000).strftime("%m-%d %H:%M:%S") if x.time else "-"
            out.append([t, x.symbol, x.side, f"{x.price:g}", f"{x.size:g}", f"{x.fee:g}"])
        else:
            out.append([x.asset, f"{x.free:g}", f"{x.locked:g}", f"{x.total:g}"])
    return out


from ..theme import PAGE_MARGINS, page_title
from ..theme.components import EmptyState as PlaceholderState
from ..widgets import EmptyState as TableEmpty, TableWithEmpty

class PortfolioPage(QFrame):
    def __init__(self, parent=None, store: AccountStore | None = None):
        super().__init__(parent)
        self.setObjectName("portfolioPage")
        self.store = store or shared_store()
        self._loaded = False
        self._sig: list[str] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(*PAGE_MARGINS)
        lay.setSpacing(12)
        lay.addWidget(page_title(tr("持仓与委托"), self))
        # F22a：无账户（且非演示）→ 占位 + “去添加账户”；有账户 → 正常内容
        self.addBtn = PrimaryPushButton(tr("去添加账户"), self)
        self.addBtn.clicked.connect(self.go_accounts)
        self.placeholder = PlaceholderState(tr("未添加账户"), tr("添加交易所 API 账户后，这里会显示持仓、委托、成交与资产"),
                                            action=self.addBtn, parent=self)
        self.content = QWidget(self)
        cl = QVBoxLayout(self.content); cl.setContentsMargins(0, 0, 0, 0); cl.setSpacing(12)
        self.stack = QStackedLayout(); self.stack.addWidget(self.content); self.stack.addWidget(self.placeholder)
        lay.addLayout(self.stack, 1)
        lay = cl
        row = QHBoxLayout()
        self.accountBox = ComboBox(self)
        self.refreshBtn = PrimaryPushButton(tr("刷新"), self)
        self.refreshBtn.clicked.connect(self.refresh)
        self.statusLabel = BodyLabel("", self)
        row.addWidget(self.accountBox)
        row.addWidget(self.refreshBtn)
        row.addWidget(self.statusLabel, 1)
        lay.addLayout(row)
        self.pivot = Pivot(self)
        lay.addWidget(self.pivot)
        self.tables: dict[str, TableWidget] = {}
        self.boxes: dict[str, TableWithEmpty] = {}
        for k in HEADERS:
            t = TableWidget(self)
            t.setColumnCount(len(HEADERS[k]))
            t.setHorizontalHeaderLabels(HEADERS[k])
            t.verticalHeader().hide()
            t.horizontalHeader().setStretchLastSection(True)
            t.setEditTriggers(TableWidget.EditTrigger.NoEditTriggers)
            for c in range(len(HEADERS[k]) - 1):
                t.setColumnWidth(c, 170 if HEADERS[k][c] in (tr("交易对"), tr("时间")) else 120)
            self.tables[k] = t
            box = TableWithEmpty(t, TableEmpty(tr("暂无数据"), EMPTY_HINT[k]), self)
            self.boxes[k] = box
            box.setVisible(False)
            lay.addWidget(box, 1)
            self.pivot.addItem(k, TITLES[k], lambda _=False, k=k: self.show_tab(k))
        self.show_tab("positions")
        self.accountBox.currentIndexChanged.connect(self._on_account_changed)
        self.reload_accounts()
        if demo_enabled():
            self.set_data(demo_data())

    def go_accounts(self):
        w = self.window()
        if hasattr(w, "accountPage") and hasattr(w, "switchTo"):
            w.switchTo(w.accountPage)

    def show_tab(self, k: str):
        for n, b in self.boxes.items():
            b.setVisible(n == k)
        self.pivot.setCurrentItem(k)

    def has_accounts(self) -> bool:
        return bool(self.store.accounts)

    def reload_accounts(self):
        """有账户默认选第一个并自动加载；无账户：演示模式显示演示账户，否则显示占位。"""
        self.store.load()
        self.accountBox.blockSignals(True)
        self.accountBox.clear()
        self.accountBox.addItems([f"{a.exchange} · {a.name}" for a in self.store.accounts])
        if not self.store.accounts and demo_enabled():
            self.accountBox.addItem(DEMO_ACCOUNT)
        self.accountBox.blockSignals(False)
        if self.accountBox.count():
            self.accountBox.setCurrentIndex(0)
        self.stack.setCurrentWidget(self.content if (self.has_accounts() or demo_enabled()) else self.placeholder)
        self.refreshBtn.setEnabled(self.has_accounts())
        self._sig = [a.id for a in self.store.accounts]

    def showEvent(self, e):
        """页面显示时：账户列表有变化则重建；首次显示/账户变化后自动加载第一个账户的数据。"""
        super().showEvent(e)
        changed = [a.id for a in self._reloaded_accounts()] != self._sig
        if changed:
            self.reload_accounts()
        if self.has_accounts() and not demo_enabled() and (changed or not self._loaded):
            self._loaded = True
            self.refresh()

    def _reloaded_accounts(self):
        self.store.load()
        return self.store.accounts

    def _on_account_changed(self, *_):
        if self.has_accounts() and self.isVisible():
            self.refresh()

    def current_account(self) -> Account | None:
        i = self.accountBox.currentIndex()
        return self.store.accounts[i] if 0 <= i < len(self.store.accounts) else None

    def set_data(self, data: dict):
        for k, t in self.tables.items():
            rows = rows_of(k, data.get(k, []))
            t.setRowCount(len(rows))
            self.boxes[k].update_state()
            for r, vals in enumerate(rows):
                for c, v in enumerate(vals):
                    t.setItem(r, c, QTableWidgetItem(v))
        self.statusLabel.setText(tr("演示数据") if demo_enabled() else tr("已更新"))

    def refresh(self):
        acc = self.current_account()
        if acc is None:
            if not demo_enabled():
                InfoBar.warning("没有账户", "请先在「账户」页添加账户", parent=self)
            return
        self.statusLabel.setText(tr("读取中…"))
        asyncio.ensure_future(self._load(acc))

    async def _load(self, acc: Account):
        cli = PrivateClient(acc, cfg.proxy_url())
        try:
            res = await asyncio.gather(cli.fetch_positions(), cli.fetch_open_orders(),
                                       cli.fetch_fills(), cli.fetch_balances())
            self.set_data(dict(zip(("positions", "orders", "fills", "balances"), res)))
        except Exception as e:  # noqa: BLE001
            self.statusLabel.setText(tr("读取失败"))
            InfoBar.error("读取失败", str(e)[:120], parent=self)
