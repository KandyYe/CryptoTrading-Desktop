# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations
from ...i18n import tr

import asyncio

from PySide6.QtWidgets import QFrame, QHBoxLayout, QTableWidgetItem, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, CheckBox, ComboBox, InfoBar, LineEdit, PasswordLineEdit,
                            PrimaryPushButton, PushButton, TableWidget, TitleLabel)

from ...config import EXCHANGES
from ...core.accounts import Account, AccountStore, shared_store


from ..theme import PAGE_MARGINS, page_title

class AccountPage(QFrame):
    """账户管理：多交易所多账户，Key 本地加密，默认测试网。"""

    def __init__(self, parent=None, store: AccountStore | None = None, verifier=None):
        super().__init__(parent)
        self.setObjectName("accountPage")
        self.store = store or shared_store()
        self._verifier = verifier
        self._busy = False
        self.store.subscribe(self._on_store_changed)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(*PAGE_MARGINS)
        lay.setSpacing(16)
        lay.addWidget(page_title(tr("账户管理"), self))
        from ..theme import Card, TableCard, ThemedLabel, align_headers
        lay.addWidget(ThemedLabel(tr("API Key 仅加密保存在本机，不会上传或提交；建议只开通交易权限、关闭提现。"), "body_sub", parent=self))
        formCard = Card(self)
        row = QHBoxLayout(); row.setSpacing(8)
        self.exchangeBox = ComboBox(self)
        self.exchangeBox.addItems([str(e) for e in EXCHANGES])
        self.nameEdit = LineEdit(self)
        self.nameEdit.setPlaceholderText(tr("账户备注"))
        self.keyEdit = LineEdit(self)
        self.keyEdit.setPlaceholderText("API Key")
        self.secretEdit = PasswordLineEdit(self)
        self.secretEdit.setPlaceholderText("API Secret")
        self.passEdit = PasswordLineEdit(self)
        self.passEdit.setPlaceholderText("Passphrase（OKX/Bitget）")
        self.testCheck = CheckBox(tr("测试网/模拟盘"), self)
        self.testCheck.setChecked(True)
        self.addBtn = PrimaryPushButton(tr("添加账户"), self)
        self.addBtn.clicked.connect(self.add_from_form)
        for w in (self.exchangeBox, self.nameEdit, self.keyEdit, self.secretEdit, self.passEdit,
                  self.testCheck, self.addBtn):
            row.addWidget(w)
        formCard.body.addLayout(row)
        lay.addWidget(formCard)
        self.table = TableWidget(self)
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels([tr("交易所"), tr("备注"), "API Key", tr("环境"), tr("状态"), tr("权限"), tr("操作")])
        self.heads = [tr("交易所"), tr("备注"), "API Key", tr("环境"), tr("状态"), tr("权限"), tr("操作")]
        self.panel = TableCard(self.table, tr("还没有账户"), tr("在上方填写 API Key 添加；默认连接测试网/模拟盘"), self)
        align_headers(self.table, self.heads)
        lay.addWidget(self.panel, 1)
        self.refresh()

    def _on_store_changed(self):
        self.refresh()

    async def _verify(self, acc):
        if self._verifier is not None:
            return await self._verifier(acc)
        from ...config import cfg
        from ...core.account_verify import verify_account
        return await verify_account(acc, proxy=cfg.proxy_url())

    def add_from_form(self):
        if self._busy:
            return
        key, sec = self.keyEdit.text().strip(), self.secretEdit.text().strip()
        if not key or not sec:
            InfoBar.warning("信息不完整", "请填写 API Key 与 Secret", parent=self)
            return
        ex = self.exchangeBox.currentText()
        if ex in ("okx", "bitget") and not self.passEdit.text().strip():
            InfoBar.warning("信息不完整", f"{ex} 需要填写 Passphrase", parent=self)
            return
        if not self.testCheck.isChecked():
            from ..disclaimer_dialog import confirm_live_risk
            if not confirm_live_risk(self):
                return
        acc = Account(ex, self.nameEdit.text().strip() or tr("{ex}账户", ex=ex), key, sec,
                      self.passEdit.text().strip(), self.testCheck.isChecked())
        self._busy = True
        self.addBtn.setEnabled(False)
        self.addBtn.setText(tr("验证中…"))
        self._task = asyncio.ensure_future(self._add_verified(acc))

    async def _add_verified(self, acc):
        try:
            res = await self._verify(acc)
        except Exception as e:  # noqa: BLE001
            from ...core.account_verify import VerifyResult
            res = VerifyResult(False, tr("验证异常：{e}", e=e))
        self._busy = False
        self.addBtn.setEnabled(True)
        self.addBtn.setText(tr("添加账户"))
        self.last_result = res
        if not res.ok:
            InfoBar.error("验证失败，未保存", res.reason, duration=6000, parent=self)
            return
        self._apply(acc, res)
        self.store.add(acc)
        for e in (self.keyEdit, self.secretEdit, self.passEdit, self.nameEdit):
            e.clear()
        if res.warning:
            InfoBar.warning("已添加，但请注意", res.warning, duration=8000, parent=self)
        else:
            InfoBar.success(tr("验证通过"), tr("权限：") + "、".join(res.perms), parent=self)

    @staticmethod
    def _apply(acc, res):
        acc.status = "verified" if res.ok else "failed"
        acc.perms = "、".join(res.perms) if res.ok else acc.perms
        acc.status_msg = res.warning if res.ok else res.reason

    def reverify(self, acc_id: str):
        acc = self.store.get(acc_id)
        if acc is None:
            return
        acc.status, acc.status_msg = "checking", ""
        self.refresh()

        async def go():
            try:
                res = await self._verify(acc)
            except Exception as e:  # noqa: BLE001
                from ...core.account_verify import VerifyResult
                res = VerifyResult(False, tr("验证异常：{e}", e=e))
            self._apply(acc, res)
            self.store.update(acc)
        self._task = asyncio.ensure_future(go())

    def refresh(self):
        self.table.setRowCount(len(self.store.accounts))
        names = {"verified": tr("✓ 已验证"), "failed": tr("✗ 失败"), "checking": tr("验证中…"), "": tr("未验证")}
        for r, a in enumerate(self.store.accounts):
            st = names.get(a.status, tr("未验证"))
            for c, t in enumerate([a.exchange, a.name, a.masked(), tr("测试网") if a.testnet else tr("实盘"), st, a.perms or "-"]):
                it = QTableWidgetItem(t)
                if c == 4 and a.status_msg:
                    it.setToolTip(a.status_msg)
                self.table.setItem(r, c, it)
            w = QWidget(); h = QHBoxLayout(w); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(6)
            rb = PushButton(tr("重新验证")); rb.clicked.connect(lambda _=False, i=a.id: self.reverify(i))
            btn = PushButton(tr("删除"))
            btn.clicked.connect(lambda _=False, i=a.id: self.store.remove(i))
            h.addWidget(rb); h.addWidget(btn)
            self.table.setCellWidget(r, 6, w)
        self.panel.update_state()
