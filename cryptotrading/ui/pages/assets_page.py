# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""资产管理页（F19b）：组合列表、账户标签、总资产/走势/持仓饼图三张卡。"""
from __future__ import annotations
from cryptotrading.i18n import tr

import asyncio
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, ComboBox, LineEdit, ListWidget,
                            PrimaryPushButton, PushButton, HyperlinkButton, SegmentedWidget, StrongBodyLabel,
                            ToolButton, FluentIcon as FIF, Pivot, RoundMenu, Action, InfoBar)

from ...config import cfg
from ...config.paths import demo_enabled
from ...core.accounts import Account, AccountStore, shared_store
from ...core.assets import AssetLine, AssetService, QUOTES, SnapshotDB, convert, local_midnight
from ..charts import LineChart, PieChart
from ..charts.gallery_data import asset_pie_items, asset_pie_option
from .assets_tabs import AccountsTab, CalendarTab, LedgerTab, ReportTab
from ...core import asset_tabs as AT
from .assets_table import CoinTable, TransferDialog, EXCHANGE_SITES, SUB_LABELS

BODY_TABS = {"coins": tr("币种分布"), "accounts": tr("账户分布"),
             "calendar": tr("盈亏日历"), "ledger": tr("流水"), "report": tr("资产日报")}

SUB_NAMES = {"overview": tr("账号总览"), "trading": tr("交易账户"), "funding": tr("资金账户"), "earn": tr("理财")}
RANGES = {"7天": 7, "30天": 30, "3月": 90, "半年": 180}  # i18n-ok 逻辑键/演示/日志
SYMBOL = {"USDT": "$", "USD": "$", "BTC": "₿", "CNY": "¥"}


def demo_service(tmp_db=None, groups_path=None) -> AssetService:
    """演示数据：两个账户，若干币种，近半年模拟快照。"""
    accs = [Account("okx", tr("OKX主账户"), id="demo1"), Account("binance", tr("币安现货"), id="demo2")]
    svc = AssetService(accs, lambda a: None, None, SnapshotDB(tmp_db) if tmp_db else SnapshotDB(),
                       groups_path)
    svc.prices = {"BTC": 98000.0, "ETH": 3400.0, "SOL": 210.0, "DOGE": 0.38}
    spec = [("demo1", "trading", "USDT", 8200, 300), ("demo1", "trading", "BTC", 0.12, 0),
            ("demo1", "funding", "USDT", 2500, 0), ("demo1", "trading", "ETH", 1.8, 0),
            ("demo2", "trading", "SOL", 22, 0), ("demo2", "trading", "USDT", 3100, 0),
            ("demo2", "funding", "DOGE", 4000, 0), ("demo2", "trading", "BTC", 0.05, 0)]
    for aid, sub, asset, free, locked in spec:
        ex = "okx" if aid == "demo1" else "binance"
        ln = AssetLine(aid, ex, sub, asset, free, locked)
        ln.value_usdt = svc._value(asset, ln.total)
        svc.lines.append(ln)
    svc.updated_at = time.time()
    if not svc.db.last():
        tot, now = svc.total_usdt(), time.time()
        import math
        for i in range(180, 0, -1):
            f = 0.85 + 0.15 * (1 - i / 180) + 0.03 * math.sin(i / 5)
            svc.db.add(tot * f, {"USDT": tot * f * 0.4}, now - i * 86400)
        svc.db.add(tot * 0.99, {a: d['value'] * 0.99 for a, d in svc.by_asset().items()}, local_midnight(now) + 60)
        svc.db.set_principal(tot * 0.8)
    return svc


class GroupDialog(QDialog):
    def __init__(self, accounts, name="", selected=(), parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("组合"))
        v = QVBoxLayout(self)
        self.nameEdit = LineEdit(self); self.nameEdit.setText(name)
        self.nameEdit.setPlaceholderText(tr("组合名称"))
        v.addWidget(self.nameEdit)
        self.checks = {}
        for a in accounts:
            cb = CheckBox(f"{a.exchange.upper()} · {a.name}", self)
            cb.setChecked(a.id in selected)
            self.checks[a.id] = cb
            v.addWidget(cb)
        row = QHBoxLayout()
        ok, no = PrimaryPushButton(tr("确定"), self), PushButton(tr("取消"), self)
        ok.clicked.connect(self.accept); no.clicked.connect(self.reject)
        row.addStretch(1); row.addWidget(no); row.addWidget(ok); v.addLayout(row)

    def result_data(self):
        return self.nameEdit.text().strip(), [i for i, c in self.checks.items() if c.isChecked()]


class TotalCard(QFrame):
    """总资产卡（F25s 重做）：圆角 16 柔和渐变，大号等宽主数字，盈亏红绿胶囊并排，右下弱化本金与刷新时间。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("totalCard")
        self.setStyleSheet("#totalCard{border-radius:16px;border:1px solid rgba(255,255,255,0.14);background:qlineargradient("
                           "x1:0,y1:0,x2:1,y2:1,stop:0 #2f5fd0,stop:0.6 #25479f,stop:1 #1c2f6b);}"
                           "#totalCard QLabel{color:white;background:transparent;}")
        v = QVBoxLayout(self); v.setContentsMargins(22, 18, 22, 16); v.setSpacing(8)
        top = QHBoxLayout(); top.setSpacing(8)
        cap = QLabel(tr("总资产折合"), self); cap.setStyleSheet("font-size:13px;color:rgba(255,255,255,0.78);")
        self.quoteBox = ComboBox(self); self.quoteBox.addItems(list(QUOTES)); self.quoteBox.setFixedWidth(84)
        self.eyeBtn = ToolButton(FIF.VIEW, self); self.eyeBtn.setProperty("btnKind", "glass")
        self.eyeBtn.setFixedSize(32, 32); self.eyeBtn.setToolTip(tr("显示/隐藏金额"))
        top.addWidget(cap); top.addWidget(self.quoteBox); top.addWidget(self.eyeBtn); top.addStretch(1)
        v.addLayout(top)
        v.addStretch(1)
        self.amountLabel = QLabel("--", self)
        self.amountLabel.setStyleSheet("font-size:34px;font-weight:700;font-family:Consolas,'SF Mono',Menlo,'DejaVu Sans Mono',monospace;")
        v.addWidget(self.amountLabel)
        pills = QHBoxLayout(); pills.setSpacing(6)
        self.todayLabel = QLabel("", self); self.histLabel = QLabel("", self)
        for l in (self.todayLabel, self.histLabel):
            l.setStyleSheet("font-size:11px;font-weight:600;padding:4px 7px;border-radius:12px;background:rgba(255,255,255,0.16);")
            pills.addWidget(l)
        pills.addStretch(1)
        v.addLayout(pills)
        v.addStretch(1)
        row = QHBoxLayout(); row.setSpacing(8); row.addStretch(1)
        self.timeLabel = QLabel("", self); self.timeLabel.setStyleSheet("font-size:11px;color:rgba(255,255,255,0.6);")
        self.principalBtn = PushButton(tr("编辑本金"), self); self.principalBtn.setProperty("btnKind", "glass")
        self.principalBtn.setFixedHeight(28)
        row.addWidget(self.timeLabel); row.addWidget(self.principalBtn)
        v.addLayout(row)

    def set_pnl_tone(self, label: QLabel, value: float | None):
        """盈亏胶囊：盈利浅绿底、亏损浅红底（白字在渐变上保持对比）。"""
        if value is None:
            bg = "rgba(255,255,255,0.16)"
        elif value >= 0:
            bg = "rgba(34,197,94,0.45)"
        else:
            bg = "rgba(239,68,68,0.50)"
        label.setStyleSheet(f"font-size:11px;font-weight:600;padding:4px 7px;border-radius:12px;background:{bg};")


class AssetsPage(QFrame):
    def __init__(self, parent=None, service: AssetService | None = None, store: AccountStore | None = None):
        super().__init__(parent)
        self.setObjectName("assetsPage")
        self.store = store
        self._service_given = service is not None
        self.service = service
        self.quote = "USDT"
        self.hidden = False
        self.days = 30
        self.group_id = "all"
        self.account_tab = "overview"   # overview 或账户 id
        self.sub_tab = "overview"
        self._risk_sent: set = set()
        self.risk_sender = None   # 测试可注入：sender(title, content, level, event)
        self._build()
        self.reload_service()

    # ---- 构建 ----
    def _build(self):
        root = QHBoxLayout(self); root.setContentsMargins(16, 16, 16, 16); root.setSpacing(12)
        left = QVBoxLayout()
        self.groupList = ListWidget(self); self.groupList.setFixedWidth(170)
        self.groupList.currentRowChanged.connect(self._on_group)
        self.addGroupBtn = PushButton(tr("+ 添加组合"), self); self.addGroupBtn.setProperty("btnKind", "primary")
        self.addGroupBtn.clicked.connect(self.add_group_dialog)
        self.editGroupBtn = PushButton(tr("编辑/删除"), self)
        self.editGroupBtn.clicked.connect(self.edit_group_dialog)
        left.addWidget(StrongBodyLabel(tr("资产组合"), self)); left.addWidget(self.groupList, 1)
        left.addWidget(self.addGroupBtn); left.addWidget(self.editGroupBtn)
        root.addLayout(left)
        right = QVBoxLayout(); right.setSpacing(10)
        tabrow = QHBoxLayout()
        self.accountPivot = Pivot(self)
        self.accountPivot.setFixedHeight(40); self.accountPivot.setMaximumWidth(760)
        tabrow.addWidget(self.accountPivot); tabrow.addStretch(1)
        self.addAccountBtn = ToolButton(FIF.ADD, self)
        self.addAccountBtn.clicked.connect(self.goto_accounts)
        self.menuBtn = ToolButton(FIF.MORE, self); self.menuBtn.clicked.connect(self._show_menu)
        self.refreshBtn = ToolButton(FIF.SYNC, self); self.refreshBtn.clicked.connect(self.refresh)
        for w, tip in ((self.menuBtn, tr("更多")), (self.refreshBtn, tr("刷新")), (self.addAccountBtn, tr("添加账户"))):
            w.setToolTip(tip); tabrow.addWidget(w)
        right.addLayout(tabrow)
        self.subPivot = Pivot(self)
        self.subPivot.setFixedHeight(36); self.subPivot.setMaximumWidth(480)
        right.addWidget(self.subPivot, 0, Qt.AlignLeft)
        cards = QHBoxLayout(); cards.setSpacing(12)
        self.totalCard = TotalCard(self)
        self.totalCard.quoteBox.currentTextChanged.connect(self.set_quote)
        self.totalCard.eyeBtn.clicked.connect(self.toggle_hidden)
        self.totalCard.principalBtn.clicked.connect(self.edit_principal)
        cards.addWidget(self.totalCard, 4)
        trendCard = QFrame(self); trendCard.setObjectName("trendCard")
        tv = QVBoxLayout(trendCard); tv.setContentsMargins(12, 10, 12, 10)
        th = QHBoxLayout(); th.addWidget(StrongBodyLabel(tr("资产走势"), trendCard))
        self.hoverLabel = CaptionLabel("", trendCard); th.addWidget(self.hoverLabel); th.addStretch(1)
        self.rangeSeg = SegmentedWidget(trendCard)
        for k in RANGES:
            self.rangeSeg.addItem(k, tr(k), lambda _=False, k=k: self.set_range(k))
        self.rangeSeg.setCurrentItem(tr("30天"))
        self.rangeSeg.setFixedHeight(30); self.rangeSeg.setFixedWidth(280)
        th.addWidget(self.rangeSeg); tv.addLayout(th)
        self.trendChart = LineChart({"series": []}, trendCard); self.trendChart.setMinimumHeight(170)
        tv.addWidget(self.trendChart)
        cards.addWidget(trendCard, 5)
        pieCard = QFrame(self); pieCard.setObjectName("pieCard")
        pv = QVBoxLayout(pieCard); pv.setContentsMargins(12, 10, 12, 6); pv.setSpacing(2)
        phd = QHBoxLayout(); phd.setSpacing(8)
        phd.addWidget(StrongBodyLabel(tr("账户资产分布"), pieCard))
        self.holdLabel = CaptionLabel(tr("持有 0 币种"), pieCard); phd.addWidget(self.holdLabel)
        phd.addStretch(1); pv.addLayout(phd)
        # 与图表页「账户资产分布」同款：顶部彩色图例（可点击隐藏）+ 环形 + 外侧百分比
        self.pieChart = PieChart({"series": []}, pieCard); self.pieChart.setMinimumHeight(180)
        pv.addWidget(self.pieChart, 1)
        cards.addWidget(pieCard, 4)
        cardsW = QWidget(self); cardsW.setLayout(cards); cardsW.setFixedHeight(250)
        cards.setContentsMargins(0, 0, 0, 0)
        right.addWidget(cardsW)
        self.hide_small = False
        self.small_threshold = 1.0
        self.body_tab = "coins"
        bodyCard = QFrame(self); bodyCard.setObjectName("bodyCard")
        bv = QVBoxLayout(bodyCard); bv.setContentsMargins(12, 8, 12, 10); bv.setSpacing(6)
        bt = QHBoxLayout()
        self.bodyPivot = Pivot(bodyCard); self.bodyPivot.setFixedHeight(36)
        for k, name in BODY_TABS.items():
            self.bodyPivot.addItem(k, name, lambda *_, k=k: self.set_body_tab(k))
        self.bodyPivot.setCurrentItem("coins")
        bt.addWidget(self.bodyPivot); bt.addStretch(1)
        self.hideSmallBox = CheckBox(tr("隐藏小额资产"), bodyCard)
        self.hideSmallBox.toggled.connect(self.set_hide_small)
        self.siteLink = HyperlinkButton("https://www.okx.com", tr("交易所官网"), bodyCard)
        bt.addWidget(self.hideSmallBox); bt.addWidget(self.siteLink)
        bv.addLayout(bt)
        self.coinTable = CoinTable(bodyCard)
        self.coinTable.transferRequested.connect(self.transfer_dialog)
        self.coinTable.tradeRequested.connect(self.go_trade)
        bv.addWidget(self.coinTable, 1)
        self.tabWidgets = {"accounts": AccountsTab(bodyCard),
                           "calendar": CalendarTab(bodyCard), "ledger": LedgerTab(bodyCard),
                           "report": ReportTab(bodyCard)}
        for w in self.tabWidgets.values():
            w.setVisible(False); bv.addWidget(w, 1)
        self.ledger_rows = AT.demo_ledger() if demo_enabled() else []
        self.bodyHint = CaptionLabel("", bodyCard); bv.addWidget(self.bodyHint)
        right.addWidget(bodyCard, 1)
        self.statusLabel = CaptionLabel("", self); right.addWidget(self.statusLabel)
        root.addLayout(right, 1)

    # ---- 数据 ----
    def reload_service(self):
        if not self._service_given:
            if demo_enabled():
                self.service = demo_service()
            else:
                self.store = self.store or shared_store()
                self.service = self._real_service()
        self.rebuild_groups()
        self.rebuild_account_tabs()
        self.update_cards()

    def _real_service(self):
        from ...exchanges.private import PrivateClient
        from ...core.ticker_cache import TickerCache
        self.store.load()
        accs = list(self.store.accounts)

        from ...core.asset_prices import load_prices

        async def prices():
            return await load_prices({a.exchange for a in accs}, cfg.proxy_url())
        return AssetService(accs, lambda a: PrivateClient(a, cfg.proxy_url()), prices)

    def refresh(self):
        if demo_enabled() or not self.service.accounts:
            self.update_cards(); return
        self.statusLabel.setText(tr("读取中…"))
        asyncio.ensure_future(self._refresh())

    async def _refresh(self):
        await self.service.refresh()
        self.update_cards()

    def selected_ids(self):
        if self.account_tab != "overview":
            return [self.account_tab]
        for g in self.service.groups():
            if g.id == self.group_id:
                return g.account_ids
        return [a.id for a in self.service.accounts]

    def sub(self):
        return None if self.sub_tab == "overview" else self.sub_tab

    # ---- 左侧组合 ----
    def rebuild_groups(self):
        self.groupList.blockSignals(True)
        self.groupList.clear()
        self._groups = self.service.groups()
        for g in self._groups:
            self.groupList.addItem(tr(g.name))
        idx = next((i for i, g in enumerate(self._groups) if g.id == self.group_id), 0)
        self.groupList.setCurrentRow(idx)
        self.groupList.blockSignals(False)
        self.group_id = self._groups[idx].id

    def _on_group(self, row):
        if 0 <= row < len(self._groups):
            self.group_id = self._groups[row].id
            self.account_tab = "overview"; self.sub_tab = "overview"
            self.rebuild_account_tabs(); self.update_cards()

    def add_group_dialog(self, auto_accept=None):
        dlg = GroupDialog(self.service.accounts, parent=self.window())
        self.groupDialog = dlg
        if auto_accept is not None or dlg.exec():
            name, ids = dlg.result_data()
            if name and ids:
                self.service.add_group(name, ids); self.rebuild_groups()

    def edit_group_dialog(self):
        g = self._groups[self.groupList.currentRow()]
        if g.builtin:
            InfoBar.info("提示", "内置组合不可编辑", parent=self); return
        dlg = GroupDialog(self.service.accounts, g.name, g.account_ids, self.window())
        if dlg.exec():
            name, ids = dlg.result_data()
            self.service.update_group(g.id, name, ids)
        else:
            self.service.remove_group(g.id)
        self.rebuild_groups(); self.update_cards()

    # ---- 标签 ----
    def rebuild_account_tabs(self):
        self.accountPivot.clear()
        self.accountPivot.addItem("overview", tr("总览"), lambda: self.set_account_tab("overview"))
        ids = next((g.account_ids for g in self._groups if g.id == self.group_id), [])
        for a in self.service.accounts:
            if a.id in ids:
                self.accountPivot.addItem(a.id, f"{a.exchange.upper()} · {a.name}",
                                          lambda *_, a=a: self.set_account_tab(a.id))
        self.accountPivot.setCurrentItem(self.account_tab)
        self.rebuild_sub_tabs()

    def rebuild_sub_tabs(self):
        self.subPivot.clear()
        self.subPivot.setVisible(self.account_tab != "overview")
        if self.account_tab == "overview":
            return
        have = {l.sub for l in self.service.lines if l.account_id == self.account_tab}
        for k, name in SUB_NAMES.items():
            if k == "overview" or k in have or k == "trading":
                self.subPivot.addItem(k, name, lambda *_, k=k: self.set_sub_tab(k))
        self.subPivot.setCurrentItem(self.sub_tab)

    def set_account_tab(self, key):
        self.account_tab = key; self.sub_tab = "overview"
        self.rebuild_sub_tabs(); self.update_cards()

    def set_sub_tab(self, key):
        self.sub_tab = key; self.update_cards()

    def _show_menu(self):
        if self.account_tab == "overview":
            return
        m = RoundMenu(parent=self)
        m.addAction(Action(FIF.SYNC, tr("刷新"), triggered=self.refresh))
        m.addAction(Action(FIF.CLOSE, tr("移除"), triggered=self.remove_current_account))
        m.exec(self.menuBtn.mapToGlobal(self.menuBtn.rect().bottomLeft()))

    def remove_current_account(self):
        aid = self.account_tab
        self.service.accounts = [a for a in self.service.accounts if a.id != aid]
        if self.store is not None and hasattr(self.store, "remove") and not demo_enabled():
            self.store.remove(aid)
        self.account_tab = "overview"
        self.rebuild_groups(); self.rebuild_account_tabs(); self.update_cards()

    def goto_accounts(self):
        w = self.window()
        if hasattr(w, "switchTo") and hasattr(w, "accountPage"):
            w.switchTo(w.accountPage)

    # ---- 风控（后台检查，经通知中心推送，不在界面显示）----
    def check_risk(self) -> list[dict]:
        """按风控规则检查当前资产，返回本次新触发的告警；同一条告警只推送一次，恢复正常后可再次触发。"""
        s = self.service
        if s is None:
            return []
        alerts = AT.evaluate_risk(s, AT.load_risk())
        keys = {(a["rule"], a["msg"]) for a in alerts}
        new = [a for a in alerts if (a["rule"], a["msg"]) not in self._risk_sent]
        self._risk_sent = keys
        sender = self.risk_sender
        if sender is None and not demo_enabled():
            from ...core.notify_center import send_notification as sender
        for a in new:
            if sender:
                try:
                    sender(tr("资产风控"), a["msg"], "error" if a["level"] == "high" else "warning", "risk")
                except Exception:
                    pass
        return new

    # ---- 卡片 ----
    def money(self, v: float) -> str:
        if self.hidden:
            return "****"
        d = 6 if self.quote == "BTC" else 2
        return f"{SYMBOL[self.quote]}{v:,.{d}f}"

    def set_quote(self, q):
        if q in QUOTES and q != self.quote:
            self.quote = q; self.update_cards()

    def toggle_hidden(self):
        self.hidden = not self.hidden
        self.totalCard.eyeBtn.setIcon(FIF.HIDE if self.hidden else FIF.VIEW)
        self.update_cards()

    def set_range(self, k):
        self.days = RANGES[k]; self.update_trend()

    def edit_principal(self, value: float | None = None):
        if value is None:
            dlg = GroupDialog([], "", (), self.window()); dlg.setWindowTitle(tr("本金（USDT）"))
            dlg.nameEdit.setPlaceholderText(tr("输入本金（USDT）"))
            if not dlg.exec():
                return
            try:
                value = float(dlg.nameEdit.text())
            except ValueError:
                return
        self.service.db.set_principal(float(value)); self.update_cards()

    def update_cards(self):
        s = self.service
        ids, sub = self.selected_ids(), self.sub()
        total = s.total_usdt(ids, sub)
        btc = s.prices.get("BTC", 0.0)
        p = s.pnl(self.quote)
        c = lambda v: convert(v, self.quote, btc)
        tc = self.totalCard
        tc.amountLabel.setText(self.money(c(total)))
        sign = lambda v: ("+" if v >= 0 else "") + self.money(v) if not self.hidden else "****"
        tc.todayLabel.setText(tr("今日 {v}  ({p:+.2f}%)", v=sign(p['today']), p=p['today_pct']))
        if p["history"] is None:
            tc.histLabel.setText(tr("历史 --（设本金）"))
        else:
            tc.histLabel.setText(tr("历史 {v}  ({p:+.2f}%)", v=sign(p['history']), p=p['history_pct']))
        tc.set_pnl_tone(tc.todayLabel, p["today"]); tc.set_pnl_tone(tc.histLabel, p["history"])
        tc.timeLabel.setText(tr("刷新于 ") + (time.strftime("%H:%M:%S", time.localtime(s.updated_at)) if s.updated_at else "--"))
        self.update_trend()
        self.update_pie(ids, sub)
        self.update_body(ids, sub)
        miss = sorted(s.unpriced())
        self.statusLabel.setText(tr("演示数据") if demo_enabled() else
                                 (tr("无报价：") + "、".join(miss[:6]) if miss else ""))
        self.check_risk()

    def update_trend(self):
        s = self.service
        series = s.trend(self.days)
        btc = s.prices.get("BTC", 0.0)
        xs = [time.strftime("%m-%d", time.localtime(r[0])) for r in series]
        ys = [round(convert(r[1], self.quote, btc), 2) for r in series]
        self.trend_data = list(zip(xs, ys))
        self.trendChart.set_option({"xAxis": {"type": "category", "data": xs},
                                    "series": [{"name": tr("总资产"), "data": ys, "smooth": True, "areaStyle": {}}]})
        if ys:
            self.hoverLabel.setText(f"{xs[-1]}  {self.money(ys[-1])}")

    def update_pie(self, ids, sub):
        data = self.service.by_asset(ids, sub)
        items = sorted(((a, d["value"]) for a, d in data.items() if d["value"] > 0),
                       key=lambda x: x[1], reverse=True)
        self.holdLabel.setText(tr("持有 {n} 币种", n=len(items)))
        self.pie_items = asset_pie_items(items)
        self.pieChart.set_option(asset_pie_option(self.pie_items))

    # ---- 表格（F19c）----
    def set_body_tab(self, key):
        self.body_tab = key
        self.coinTable.setVisible(key == "coins")
        for k, w in self.tabWidgets.items():
            w.setVisible(k == key)
        self.hideSmallBox.setVisible(key == "coins")
        self.bodyHint.setText("")
        self.update_body(self.selected_ids(), self.sub())

    def set_hide_small(self, on: bool):
        self.hide_small = bool(on); self.update_body(self.selected_ids(), self.sub())

    def update_body(self, ids, sub):
        s = self.service
        btc = s.prices.get("BTC", 0.0)
        rows = s.coin_rows(ids, sub, self.hide_small, self.small_threshold)
        fmt = lambda v: self.money(convert(v, self.quote, btc))
        tip = lambda a: "\n".join(f"{n}: {self.money(convert(v, self.quote, btc))}"
                                  for n, v in s.account_breakdown(a, ids))
        self.coinTable.fill(rows, fmt, lambda a: s.coin_series(a, self.days), tip)
        exs = {a.exchange for a in s.accounts if a.id in ids}
        ex = next(iter(exs)) if len(exs) == 1 else "okx"
        self.siteLink.setUrl(EXCHANGE_SITES.get(ex, "https://www.okx.com"))
        money = lambda v: self.money(convert(v, self.quote, btc))
        k, tw = self.body_tab, self.tabWidgets
        if k == "accounts": tw[k].load(s, ids, money)
        elif k == "calendar": tw[k].load(s, money)
        elif k == "ledger": tw[k].load(self.ledger_rows)
        elif k == "report": tw[k].load(s, money)
        self.bodyHint.setText(tr("共 {n} 个币种", n=len(rows)) if k == "coins" else "")

    def transfer_dialog(self, asset: str, auto=None):
        ids = self.selected_ids()
        accs = [a for a in self.service.accounts if a.id in ids]
        if not accs:
            return
        lines = [l for l in self.service._sel(ids) if l.asset == asset]
        subs = sorted({l.sub for l in lines} | {"trading", "funding"}, key=["trading", "funding", "earn"].index)
        avail = sum(l.free for l in lines if l.sub == "trading") or sum(l.free for l in lines)
        dlg = TransferDialog(asset, avail, subs, self.window())
        self.transferDialog = dlg
        if auto is not None:
            return dlg
        if dlg.exec():
            qty, src, dst = dlg.result_data()
            asyncio.ensure_future(self._do_transfer(accs[0].id, asset, qty, src, dst))

    async def _do_transfer(self, aid, asset, qty, src, dst):
        try:
            await self.service.transfer(aid, asset, qty, src, dst)
            InfoBar.success(tr("划转成功"), f"{qty:g} {asset}", parent=self)
            await self._refresh()
        except Exception as e:
            InfoBar.error("划转失败", str(e), parent=self)

    def go_trade(self, asset: str, market: str):
        w = self.window()
        if hasattr(w, "openChart"):
            w.openChart(self.service.accounts[0].exchange if self.service.accounts else "okx",
                        f"{asset}USDT", market)
