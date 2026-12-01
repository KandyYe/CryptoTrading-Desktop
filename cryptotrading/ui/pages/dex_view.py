# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""跟单·DEX（Hyperliquid）视图（F20i）：我的跟单 / 排行榜 / 账户授权。

版式遵循统一规范：8px 栅格（间距 8/12/16）、卡片圆角 8、标题 16/数字 28 / 说明 12。
业绩不代表未来收益；真实跟单只用 API(agent) 钱包，仅授权交易、不授权提现。
"""
from __future__ import annotations
from cryptotrading.i18n import tr

import threading
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QDoubleValidator, QFont
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
                               QStackedWidget, QTableWidgetItem, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, ComboBox, FluentIcon as FIF, InfoBar, LineEdit,
                            MessageBox, PasswordLineEdit, PrimaryPushButton, PushButton, SearchLineEdit,
                            SegmentedWidget, SimpleCardWidget, StrongBodyLabel, SubtitleLabel, TableWidget)

from ...config.paths import demo_enabled
from ...core.strategy.copytrade import CopySettings
from ...core.strategy.dex_copy import (AUTH_TIP, DISCLAIMER, DemoGateway, DexEngine, DexFollow, DexLeader, HLWallet,
                                       HyperliquidGateway, WalletStore, demo_fills, demo_leaders, fetch_fills,
                                       fetch_leaderboard, fetch_mids, short_addr, valid_address)
from ..theme.table import bulk_fill
from ..widgets import DangerButton, EmptyState, TableWithEmpty
from .arbitrage_view import MiniSpark, fmt_usd, pct
from .assets_table import pnl_colors

MY_HEAD = [tr("带单地址"), tr("模式"), tr("状态"), tr("总盈亏"), tr("已实现"), tr("未实现"), tr("持仓数/金额"), tr("今日跟单"), tr("延迟"), tr("最近事件")]
LB_HEAD = [tr("带单地址"), tr("账户价值"), tr("7天盈亏"), tr("7天收益率"), tr("30天盈亏"), tr("30天收益率"), tr("操作")]
WL_HEAD = [tr("名称"), tr("主账户地址"), tr("API 钱包私钥"), tr("网络")]
LB_SORTS = [("month_roi", tr("30天收益率")), ("week_roi", tr("7天收益率")), ("month_pnl", tr("30天盈亏")), ("account_value", tr("账户价值"))]
POLL_SECONDS = 8


def money(v, signed=True) -> str:
    return "—" if v is None else (f"{v:+,.2f}" if signed else f"{v:,.2f}")


def _row_style(t: TableWidget, row_h: int):
    t.setBorderVisible(True); t.setBorderRadius(8); t.setWordWrap(False)
    t.verticalHeader().hide(); t.verticalHeader().setDefaultSectionSize(row_h)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)


def set_color(label, color: str | None):
    """给 Fluent 标签设置涨跌色；None 恢复随主题的默认文字色（不用样式表，避免深色下变黑）。"""
    if color:
        label.setTextColor(QColor(color), QColor(color))
    else:
        label.setTextColor(QColor(0, 0, 0), QColor(255, 255, 255))


class StatTile(QWidget):
    """小标题 + 数字（今日盈亏/今日跟单/跟单延迟/活跃地址）。"""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(4)
        self.title = CaptionLabel(title, self); self.value = SubtitleLabel("—", self)
        v.addWidget(self.title); v.addWidget(self.value)

    def set(self, text: str, color: str | None = None):
        self.value.setText(text)
        set_color(self.value, color)


class NewFollowDialog(QDialog):
    """新增跟单：地址 + 模式（模拟/真实·选钱包）+ 跟单设置。"""

    def __init__(self, wallets: list[HLWallet], address: str = "", name: str = "", parent=None):
        super().__init__(parent)
        self.wallets = wallets
        self.setWindowTitle(tr("新增跟单（Hyperliquid）")); self.setMinimumWidth(440)
        v = QVBoxLayout(self); v.setSpacing(16)
        form = QFormLayout(); form.setSpacing(8)
        dv = QDoubleValidator(0, 1e9, 4, self)
        self.addrEdit = LineEdit(self); self.addrEdit.setPlaceholderText(tr("0x… 42 位地址")); self.addrEdit.setText(address)
        self.nameEdit = LineEdit(self); self.nameEdit.setPlaceholderText(tr("备注名（可选）")); self.nameEdit.setText(name)
        self.modeBox = ComboBox(self); self.modeBox.addItems([tr("模拟（本地纸面）"), tr("真实（经 API 钱包下单）")])
        self.walletBox = ComboBox(self)
        for w in wallets:
            self.walletBox.addItem(f"{w.name}（{tr('测试网') if w.testnet else tr('主网')}）")
        self.fixedBox = ComboBox(self); self.fixedBox.addItems([tr("固定金额（每笔带单订单）"), tr("按比例（×带单金额）")])
        self.amountEdit = LineEdit(self); self.amountEdit.setText("100")
        self.ratioEdit = LineEdit(self); self.ratioEdit.setText("0.01")
        self.capEdit = LineEdit(self); self.capEdit.setText("500")
        self.maxEdit = LineEdit(self); self.maxEdit.setText("1000")
        self.tpEdit = LineEdit(self); self.tpEdit.setText("0")
        self.slEdit = LineEdit(self); self.slEdit.setText("0")
        self.levEdit = LineEdit(self); self.levEdit.setText("3")
        for e in (self.amountEdit, self.ratioEdit, self.capEdit, self.maxEdit, self.tpEdit, self.slEdit, self.levEdit):
            e.setValidator(dv)
        for lab, w in ((tr("带单地址"), self.addrEdit), (tr("备注名"), self.nameEdit), (tr("跟单模式"), self.modeBox),
                       (tr("API 钱包"), self.walletBox), (tr("跟单方式"), self.fixedBox), (tr("每笔金额 USDC"), self.amountEdit),
                       (tr("比例"), self.ratioEdit), (tr("单笔上限 USDC"), self.capEdit), (tr("本金上限（最大持仓）USDC"), self.maxEdit),
                       (tr("止盈 %（0=不设）"), self.tpEdit), (tr("止损 %（0=不设）"), self.slEdit), (tr("杠杆"), self.levEdit)):
            form.addRow(BodyLabel(lab, self), w)
        v.addLayout(form)
        self.riskCheck = CheckBox(tr("我已阅读并同意风险协议（真实模式会在 Hyperliquid 实际下单）"), self); v.addWidget(self.riskCheck)
        tip = CaptionLabel(DISCLAIMER, self); tip.setWordWrap(True); v.addWidget(tip)
        row = QHBoxLayout(); row.addStretch(1)
        self.cancelBtn = PushButton(tr("取消"), self); self.okBtn = PrimaryPushButton(tr("开始跟单"), self)
        row.addWidget(self.cancelBtn); row.addWidget(self.okBtn); v.addLayout(row)
        self.cancelBtn.clicked.connect(self.reject); self.okBtn.clicked.connect(self._ok)
        self.modeBox.currentIndexChanged.connect(self._sync); self.fixedBox.currentIndexChanged.connect(self._sync)
        self._sync()

    @property
    def live(self) -> bool:
        return self.modeBox.currentIndex() == 1

    def _sync(self, *_):
        self.walletBox.setEnabled(self.live and bool(self.wallets))
        fixed = self.fixedBox.currentIndex() == 0
        self.amountEdit.setEnabled(fixed); self.ratioEdit.setEnabled(not fixed)

    def settings(self) -> CopySettings:
        f = lambda e: float(e.text() or 0)
        return CopySettings("fixed" if self.fixedBox.currentIndex() == 0 else "ratio", f(self.amountEdit), f(self.ratioEdit),
                            f(self.capEdit), f(self.tpEdit), f(self.slEdit), f(self.maxEdit), f(self.levEdit) or 1.0)

    def wallet(self) -> HLWallet | None:
        i = self.walletBox.currentIndex()
        return self.wallets[i] if self.live and 0 <= i < len(self.wallets) else None

    def _ok(self):
        if not valid_address(self.addrEdit.text()):
            InfoBar.error("地址无效", "请输入 0x 开头的 42 位地址", parent=self, duration=3000); return
        try:
            self.settings().validate()
        except ValueError as e:
            InfoBar.error("设置无效", str(e), parent=self, duration=3000); return
        if self.live and self.wallet() is None:
            InfoBar.error("缺少 API 钱包", "请先在“账户授权”添加并选择 API 钱包", parent=self, duration=3000); return
        if not self.riskCheck.isChecked():
            InfoBar.warning("请先同意风险协议", "", parent=self, duration=2000); return
        self.accept()


class WalletDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("添加 API 钱包授权")); self.setMinimumWidth(460)
        v = QVBoxLayout(self); v.setSpacing(16)
        tip = CaptionLabel(AUTH_TIP, self); tip.setWordWrap(True); v.addWidget(tip)
        form = QFormLayout(); form.setSpacing(8)
        self.nameEdit = LineEdit(self); self.nameEdit.setPlaceholderText(tr("例如：测试网钱包"))
        self.addrEdit = LineEdit(self); self.addrEdit.setPlaceholderText(tr("主账户地址 0x…（持仓所在账户）"))
        self.keyEdit = PasswordLineEdit(self); self.keyEdit.setPlaceholderText(tr("API 钱包私钥（64 位十六进制）"))
        self.testBox = ComboBox(self); self.testBox.addItems([tr("测试网（推荐）"), tr("主网")])
        for lab, w in ((tr("名称"), self.nameEdit), (tr("主账户地址"), self.addrEdit), (tr("API 钱包私钥"), self.keyEdit),
                       (tr("网络"), self.testBox)):
            form.addRow(BodyLabel(lab, self), w)
        v.addLayout(form)
        row = QHBoxLayout(); row.addStretch(1)
        self.cancelBtn = PushButton(tr("取消"), self); self.okBtn = PrimaryPushButton(tr("保存（本地加密）"), self)
        row.addWidget(self.cancelBtn); row.addWidget(self.okBtn); v.addLayout(row)
        self.cancelBtn.clicked.connect(self.reject); self.okBtn.clicked.connect(self.accept)

    def wallet(self) -> HLWallet:
        return HLWallet(self.nameEdit.text(), self.addrEdit.text(), self.keyEdit.text(), self.testBox.currentIndex() == 0)


class DexView(QWidget):
    dataReady = Signal(object, str)          # 排行榜, 错误
    polled = Signal(str)                     # 后台轮询完成，错误文本（空=成功）

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.engine = DexEngine()
        self.wallets = WalletStore()
        self.demo = demo_enabled()
        self.leaders: list[DexLeader] = []
        self.lb_rows: list[DexLeader] = []
        self.my_shown: list[DexFollow] = []
        self._k = 0
        self._loading = False
        self._polling = False
        self._last_poll = 0.0
        self._gws: dict = {}
        self._demo_gw = DemoGateway()
        root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(16)
        head = QHBoxLayout(); head.setSpacing(8)
        title = StrongBodyLabel(tr("跟单·DEX（Hyperliquid）"), self)
        self.seg = SegmentedWidget(self)
        for k, t in (("mine", tr("我的跟单")), ("board", tr("排行榜")), ("auth", tr("账户授权"))):
            self.seg.addItem(k, t)
        self.seg.setCurrentItem("mine")
        head.addWidget(title); head.addWidget(self.seg); head.addStretch(1)
        self.addBtn = PrimaryPushButton(tr("新增跟单"), self); self.addBtn.setIcon(FIF.ADD); head.addWidget(self.addBtn)
        root.addLayout(head)
        self.stack = QStackedWidget(self)
        self.stack.addWidget(self._build_mine()); self.stack.addWidget(self._build_board()); self.stack.addWidget(self._build_auth())
        root.addWidget(self.stack, 1)
        note = CaptionLabel(DISCLAIMER, self); note.setWordWrap(True); root.addWidget(note)
        self.seg.currentItemChanged.connect(lambda *_: self._on_seg())
        self.addBtn.clicked.connect(lambda: self.open_follow())
        self.dataReady.connect(self._on_board); self.polled.connect(self._on_polled)
        self.refresh_all()

    # ------------------------------------------------------------ 构建
    def _build_mine(self) -> QWidget:
        w = QWidget(self); v = QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(16)
        self.stateSeg = SegmentedWidget(w)
        for k, t in (("running", tr("运行中 0")), ("stopped", tr("已停止 0"))):
            self.stateSeg.addItem(k, t)
        self.stateSeg.setCurrentItem("running")
        bar = QHBoxLayout(); bar.addWidget(self.stateSeg); bar.addStretch(1); v.addLayout(bar)
        card = SimpleCardWidget(w); card.setBorderRadius(8)
        c = QHBoxLayout(card); c.setContentsMargins(20, 16, 20, 16); c.setSpacing(24)
        left = QVBoxLayout(); left.setSpacing(8)
        self.cardTitle = CaptionLabel(tr("运行中跟单"), card)
        self.totalLabel = SubtitleLabel("—", card)
        f = QFont(self.totalLabel.font()); f.setPixelSize(28); f.setBold(True); self.totalLabel.setFont(f)
        self.subLabel = BodyLabel(tr("总盈亏（含浮动） 已实现 — · 未实现 —  ｜  本金（投入上限） —"), card)
        left.addWidget(self.cardTitle); left.addWidget(self.totalLabel); left.addWidget(self.subLabel)
        tiles = QHBoxLayout(); tiles.setSpacing(32)
        self.tDay = StatTile(tr("今日盈亏"), card); self.tTrades = StatTile(tr("今日跟单"), card)
        self.tLat = StatTile(tr("跟单延迟"), card); self.tAddr = StatTile(tr("活跃地址"), card)
        for t in (self.tDay, self.tTrades, self.tLat, self.tAddr):
            tiles.addWidget(t, 0, Qt.AlignmentFlag.AlignTop)
        tiles.addStretch(1); left.addSpacing(4); left.addLayout(tiles)
        c.addLayout(left, 3)
        self.curveBox = QVBoxLayout(); self.curveBox.setSpacing(4)
        self.curveTitle = CaptionLabel(tr("我的组合（总盈亏曲线）"), card)
        self.spark = MiniSpark([], card); self.spark.setMinimumHeight(90)
        self.sparkEmpty = CaptionLabel(tr("尚未开始跟单"), card); self.sparkEmpty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.curveBox.addWidget(self.curveTitle); self.curveBox.addWidget(self.spark, 1); self.curveBox.addWidget(self.sparkEmpty)
        c.addLayout(self.curveBox, 2)
        v.addWidget(card)
        lh = QHBoxLayout(); lh.setSpacing(8)
        self.listTitle = StrongBodyLabel(tr("跟单列表 0 条"), w)
        self.modeSeg = SegmentedWidget(w)
        for k, t in (("all", tr("全部 0")), ("live", tr("真实 0")), ("paper", tr("模拟 0"))):
            self.modeSeg.addItem(k, t)
        self.modeSeg.setCurrentItem("all")
        lh.addWidget(self.listTitle); lh.addStretch(1); lh.addWidget(self.modeSeg)
        v.addLayout(lh)
        self.myTable = TableWidget(w); self.myTable.setColumnCount(len(MY_HEAD)); self.myTable.setHorizontalHeaderLabels(MY_HEAD)
        _row_style(self.myTable, 38)
        mh = self.myTable.horizontalHeader()
        for c_ in range(len(MY_HEAD)):
            mh.setSectionResizeMode(c_, QHeaderView.ResizeMode.Stretch if c_ == len(MY_HEAD) - 1
                                    else QHeaderView.ResizeMode.ResizeToContents)
        self.myEmpty = EmptyState(tr("暂无跟单"), tr("点击右上角“新增跟单”，或到排行榜选择带单地址"), w)
        self.myBox = TableWithEmpty(self.myTable, self.myEmpty, w)
        v.addWidget(self.myBox, 1)
        btns = QHBoxLayout(); btns.setSpacing(8); btns.addStretch(1)
        self.toggleBtn = PushButton(tr("停止/继续"), w); self.flatBtn = DangerButton(tr("停止并平仓"), w)
        self.delBtn = DangerButton(tr("删除"), w)
        for b in (self.toggleBtn, self.flatBtn, self.delBtn):
            btns.addWidget(b)
        v.addLayout(btns)
        self.stateSeg.currentItemChanged.connect(lambda *_: self.refresh_my())
        self.modeSeg.currentItemChanged.connect(lambda *_: self.refresh_my())
        self.toggleBtn.clicked.connect(self.toggle_selected); self.flatBtn.clicked.connect(self.flatten_selected)
        self.delBtn.clicked.connect(self.delete_selected)
        return w

    def _build_board(self) -> QWidget:
        w = QWidget(self); v = QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(16)
        fr = QHBoxLayout(); fr.setSpacing(8)
        self.search = SearchLineEdit(w); self.search.setPlaceholderText(tr("搜索名称/地址")); self.search.setFixedWidth(200)
        self.sortBox = ComboBox(w); self.sortBox.addItems([t for _, t in LB_SORTS]); self.sortBox.setFixedWidth(130)
        self.sourceLabel = CaptionLabel("", w)
        self.refreshBtn = PushButton(tr("刷新"), w); self.refreshBtn.setIcon(FIF.SYNC)
        fr.addWidget(self.search); fr.addWidget(self.sortBox); fr.addStretch(1); fr.addWidget(self.sourceLabel); fr.addWidget(self.refreshBtn)
        v.addLayout(fr)
        self.lbTable = TableWidget(w); self.lbTable.setColumnCount(len(LB_HEAD)); self.lbTable.setHorizontalHeaderLabels(LB_HEAD)
        _row_style(self.lbTable, 40)
        hh = self.lbTable.horizontalHeader()
        for c_, wd in enumerate([0, 110, 150, 110, 150, 120, 100]):
            if c_ == 0:
                hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            else:
                hh.setSectionResizeMode(c_, QHeaderView.ResizeMode.Interactive); self.lbTable.setColumnWidth(c_, wd)
        self.lbEmpty = EmptyState(tr("暂无排行数据"), tr("点击刷新获取 Hyperliquid 公开排行榜"), w)
        self.lbBox = TableWithEmpty(self.lbTable, self.lbEmpty, w)
        v.addWidget(self.lbBox, 1)
        self.search.textChanged.connect(lambda *_: self.refresh_board()); self.sortBox.currentIndexChanged.connect(lambda *_: self.refresh_board())
        self.refreshBtn.clicked.connect(self.reload_board)
        return w

    def _build_auth(self) -> QWidget:
        w = QWidget(self); v = QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(16)
        card = SimpleCardWidget(w); card.setBorderRadius(8)
        cv = QVBoxLayout(card); cv.setContentsMargins(20, 16, 20, 16); cv.setSpacing(8)
        cv.addWidget(StrongBodyLabel(tr("账户授权"), card))
        tip = CaptionLabel(AUTH_TIP, card); tip.setWordWrap(True); cv.addWidget(tip)
        v.addWidget(card)
        self.wlTable = TableWidget(w); self.wlTable.setColumnCount(len(WL_HEAD)); self.wlTable.setHorizontalHeaderLabels(WL_HEAD)
        _row_style(self.wlTable, 38)
        wh = self.wlTable.horizontalHeader()
        for c_ in range(len(WL_HEAD)):
            wh.setSectionResizeMode(c_, QHeaderView.ResizeMode.Stretch)
        self.wlEmpty = EmptyState(tr("尚未添加 API 钱包"), tr("真实跟单需要先授权一个只能交易的 API 钱包"), w)
        self.wlBox = TableWithEmpty(self.wlTable, self.wlEmpty, w)
        v.addWidget(self.wlBox, 1)
        btns = QHBoxLayout(); btns.setSpacing(8); btns.addStretch(1)
        self.addWalletBtn = PrimaryPushButton(tr("添加授权"), w); self.delWalletBtn = DangerButton(tr("删除授权"), w)
        btns.addWidget(self.addWalletBtn); btns.addWidget(self.delWalletBtn); v.addLayout(btns)
        self.addWalletBtn.clicked.connect(self.add_wallet); self.delWalletBtn.clicked.connect(self.delete_wallet)
        return w

    # ------------------------------------------------------------ 切换/刷新
    def _on_seg(self):
        k = self.seg.currentRouteKey()
        self.stack.setCurrentIndex({"mine": 0, "board": 1, "auth": 2}[k])
        self.addBtn.setVisible(k != "auth")
        if k == "board" and not self.leaders:
            self.reload_board()
        self.refresh_all()

    def refresh_all(self):
        self.refresh_my(); self.refresh_board(); self.refresh_wallets()

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh_my()

    # ------------------------------------------------------------ 我的跟单
    @bulk_fill("myTable")
    def refresh_my(self):
        fs = [f for f in self.engine.follows if isinstance(f, DexFollow)]
        run = [f for f in fs if f.state == "running"]
        self.stateSeg.items["running"].setText(tr('运行中 {v0}', v0=len(run)))
        self.stateSeg.items["stopped"].setText(tr('已停止 {v0}', v0=len(fs) - len(run)))
        want = self.stateSeg.currentRouteKey() or "running"
        pool = [f for f in fs if f.state == want]
        live_n, paper_n = sum(f.live for f in pool), sum(not f.live for f in pool)
        self.modeSeg.items["all"].setText(tr('全部 {v0}', v0=len(pool)))
        self.modeSeg.items["live"].setText(tr('真实 {v0}', v0=live_n))
        self.modeSeg.items["paper"].setText(tr('模拟 {v0}', v0=paper_n))
        mk = self.modeSeg.currentRouteKey() or "all"
        self.my_shown = [f for f in reversed(pool) if mk == "all" or (mk == "live") == f.live]
        self.listTitle.setText(tr('跟单列表 {v0} 条', v0=len(self.my_shown)))
        self.cardTitle.setText(tr("运行中跟单") if want == "running" else tr("已停止跟单"))
        up, down = pnl_colors()
        st = self.engine.stats()
        col = (up if st["pnl"] >= 0 else down) if fs else None
        self.totalLabel.setText(money(st["pnl"]) if fs else "—")
        set_color(self.totalLabel, col)
        self.subLabel.setText(tr('总盈亏（含浮动） 已实现 {v0} · 未实现 {v1}  ｜  本金（投入上限） {v2}', v0=money(st['realized']) if fs else '—', v1=money(st['unrealized']) if fs else '—', v2=fmt_usd(st['capital']) if run else '—'))
        self.tDay.set(money(st["today_pnl"]) if fs else "$0.00", (up if st["today_pnl"] >= 0 else down) if fs else None)
        self.tTrades.set(tr('{v0} 单', v0=st['today_trades']))
        self.tLat.set("--" if st["latency"] is None else tr('{v0:.1f} 秒', v0=st['latency'] / 1000) if st["latency"] >= 1000
                      else f"{st['latency']:.0f} ms")
        self.tAddr.set(str(st["addresses"]))
        hist = self.engine.history
        self.spark.data = list(hist); self.spark.update()
        self.sparkEmpty.setVisible(len(hist) < 2); self.spark.setVisible(len(hist) >= 2)
        names = {"running": tr("跟单中"), "stopped": tr("已停止")}
        self.myTable.setRowCount(len(self.my_shown))
        for r, f in enumerate(self.my_shown):
            un = f.unrealized()
            lat = f.avg_latency
            vals = [f"{f.trader.name}  {short_addr(f.address)}" if f.trader.name != short_addr(f.address) else short_addr(f.address),
                    f"{f.mode_name}·{tr('测试网') if f.testnet else tr('主网')}" if f.live else tr("模拟"), names[f.state], money(f.pnl),
                    money(f.realized), money(un), f"{len(f.positions)} / {f.open_notional:,.0f}", str(f.today_trades),
                    "—" if lat is None else f"{lat:.0f} ms", f.logs[-1] if f.logs else ""]
            for c_, s in enumerate(vals):
                it = QTableWidgetItem(s); it.setToolTip(s if c_ != 0 else f.address)
                if c_ in (3, 4, 5, 6, 7, 8):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if c_ == 3:
                    it.setForeground(QColor(up if f.pnl >= 0 else down))
                self.myTable.setItem(r, c_, it)
        self.myBox.update_state()

    def _selected(self):
        sm = self.myTable.selectionModel()
        rows = sm.selectedRows() if sm else []
        return self.my_shown[rows[0].row()] if rows and rows[0].row() < len(self.my_shown) else None

    def confirm(self, title: str, text: str) -> bool:
        box = MessageBox(title, text, self.window())
        box.yesButton.setText(tr("确认")); box.cancelButton.setText(tr("取消"))
        return bool(box.exec())

    def toggle_selected(self):
        f = self._selected()
        if f:
            (self.engine.resume if f.state == "stopped" else self.engine.stop)(f); self.refresh_my()

    def flatten_selected(self):
        f = self._selected()
        if f and self.confirm(tr("停止并平仓"), tr('停止跟单“{v0}”并平掉本地镜像的全部持仓？', v0=f.trader.name)
                                            + (tr("\n真实模式的链上仓位请到 Hyperliquid 手动平仓。") if f.live else "")):
            self.engine.stop(f, close_all=True); self.refresh_my()

    def delete_selected(self):
        f = self._selected()
        if f and self.confirm(tr("删除跟单"), tr('确认删除对“{v0}”的跟单记录？', v0=f.trader.name)):
            try:
                self.engine.remove(f)
            except ValueError as e:
                InfoBar.warning("无法删除", str(e), parent=self, duration=2500)
            self.refresh_my()

    # ------------------------------------------------------------ 新增跟单
    def open_follow(self, address: str = "", name: str = ""):
        dlg = NewFollowDialog(self.wallets.wallets, address, name, self.window())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return self.start_follow(dlg.addrEdit.text(), dlg.nameEdit.text(), dlg.settings(), dlg.live, dlg.wallet())

    def start_follow(self, address: str, name: str, s: CopySettings, live: bool = False, wallet: HLWallet | None = None):
        try:
            f = self.engine.follow_address(address, name, s, live=live, agree_risk=live, wallet=wallet)
        except (ValueError, PermissionError) as e:
            InfoBar.error("无法跟单", str(e), parent=self, duration=3500); return None
        InfoBar.success(tr("已开始跟单"), f"{f.trader.name}（{f.mode_name}）", parent=self, duration=2000)
        self.seg.setCurrentItem("mine"); self._on_seg()
        return f

    # ------------------------------------------------------------ 排行榜
    def reload_board(self):
        if self.demo:
            self._apply_board(demo_leaders(), tr("演示数据")); return
        if self._loading:
            return
        self._loading = True; self.refreshBtn.setEnabled(False)
        self.sourceLabel.setText(tr("正在获取 Hyperliquid 排行榜（文件较大，请稍候）…"))
        proxy = self._proxy()

        def work():
            try:
                self.dataReady.emit(fetch_leaderboard(proxy), "")
            except Exception as e:                       # noqa: BLE001
                self.dataReady.emit([], str(e))
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def _proxy() -> str:
        try:
            from ...config.config import cfg
            return cfg.proxy_url() or ""
        except Exception:                                # noqa: BLE001
            return ""

    def _on_board(self, ls, err):
        self._loading = False; self.refreshBtn.setEnabled(True)
        if err:
            self.sourceLabel.setText(tr("获取排行榜失败"))
            InfoBar.warning("获取 Hyperliquid 排行榜失败", err, parent=self, duration=4000); return
        self._apply_board(ls, tr("Hyperliquid 公开排行榜"))

    def _apply_board(self, ls, name):
        self.leaders = ls
        self.sourceLabel.setText(tr('数据源：{v0} · {v1}', v0=name, v1=time.strftime('%H:%M:%S')))
        self.refresh_board()

    @bulk_fill("lbTable")
    def refresh_board(self):
        key = LB_SORTS[self.sortBox.currentIndex()][0]
        q = self.search.text().strip().lower()
        rows = [x for x in self.leaders if not q or q in x.name.lower() or q in x.address.lower()]
        rows.sort(key=lambda x: -(getattr(x, key) or 0))
        self.lb_rows = rows[:100]
        self.lbTable.setRowCount(len(self.lb_rows))
        up, down = pnl_colors()
        for r, x in enumerate(self.lb_rows):
            vals = [x.name if x.name == short_addr(x.address) else f"{x.name}  {short_addr(x.address)}", fmt_usd(x.account_value),
                    money(x.week_pnl), pct(x.week_roi, 2, True), money(x.month_pnl), pct(x.month_roi, 2, True), ""]
            for c_, s in enumerate(vals):
                it = QTableWidgetItem(s); it.setToolTip(x.address if c_ == 0 else s)
                if 1 <= c_ <= 5:
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if c_ in (2, 3, 4, 5):
                    v = {2: x.week_pnl, 3: x.week_roi, 4: x.month_pnl, 5: x.month_roi}[c_]
                    if v is not None:
                        it.setForeground(QColor(up if v >= 0 else down))
                self.lbTable.setItem(r, c_, it)
            go = PrimaryPushButton(tr("跟单"), self.lbTable); go.setFixedHeight(28)
            go.clicked.connect(lambda _=False, a=x.address, n=x.name: self.open_follow(a, n if n != short_addr(a) else ""))
            cell = QWidget(self.lbTable); h = QHBoxLayout(cell); h.setContentsMargins(8, 2, 8, 2); h.addWidget(go)
            self.lbTable.setCellWidget(r, 6, cell)
        self.lbBox.update_state()

    # ------------------------------------------------------------ 账户授权
    @bulk_fill("wlTable")
    def refresh_wallets(self):
        ws = self.wallets.wallets
        self.wlTable.setRowCount(len(ws))
        for r, w in enumerate(ws):
            for c_, s in enumerate([w.name, short_addr(w.account_address), w.masked(), tr("测试网") if w.testnet else tr("主网")]):
                it = QTableWidgetItem(s); it.setToolTip(w.account_address if c_ == 1 else s)
                self.wlTable.setItem(r, c_, it)
        self.wlBox.update_state()

    def add_wallet(self):
        dlg = WalletDialog(self.window())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return self.save_wallet(dlg.wallet())

    def save_wallet(self, w: HLWallet):
        try:
            self.wallets.add(w)
        except ValueError as e:
            InfoBar.error("无法保存授权", str(e), parent=self, duration=3500); return None
        InfoBar.success(tr("已保存（本地加密）"), w.name, parent=self, duration=2000)
        self.refresh_wallets()
        return w

    def delete_wallet(self):
        sm = self.wlTable.selectionModel()
        rows = sm.selectedRows() if sm else []
        if not rows or rows[0].row() >= len(self.wallets.wallets):
            return
        w = self.wallets.wallets[rows[0].row()]
        if any(f.wallet_id == w.id and f.state == "running" for f in self.engine.follows if isinstance(f, DexFollow)):
            InfoBar.warning("无法删除", "有运行中的真实跟单在使用该钱包，请先停止", parent=self, duration=3000); return
        if self.confirm(tr("删除授权"), tr('确认删除“{v0}”？本机保存的私钥将被清除。', v0=w.name)):
            self.wallets.remove(w.id); self.refresh_wallets()

    # ------------------------------------------------------------ 定时
    def _gateway(self, f: DexFollow):
        if self.demo:
            return self._demo_gw
        w = self.wallets.get(f.wallet_id)
        if w is None:
            return None
        if w.id not in self._gws:
            self._gws[w.id] = HyperliquidGateway(w)
        return self._gws[w.id]

    def tick(self):
        run = [f for f in self.engine.follows if isinstance(f, DexFollow) and f.state == "running"]
        if not run:
            self.refresh_my() if self.isVisible() else None
            return
        if self.demo:
            self._k += 1

            def price_for(sym, k):
                cs = self.page.candles_for(f"{sym}-USDT")
                return cs[(int(len(cs) * 0.4) + k) % len(cs)].close
            for f in run:
                self.engine.process_fills(f, demo_fills(f.address, self._k, price_for), self._gateway(f))
                self.engine.on_price(f, {s: price_for(s, self._k) for s in ("BTC", "ETH", "SOL")})
            self.engine.record_history(); self.refresh_my(); return
        if self._polling or time.time() - self._last_poll < POLL_SECONDS:
            return
        self._polling = True; self._last_poll = time.time()
        proxy = self._proxy()
        gws = {f.id: self._gateway(f) for f in run}

        def work():
            err = ""
            try:
                mids = fetch_mids(False, proxy)
                for f in run:
                    try:
                        self.engine.process_fills(f, fetch_fills(f.address, False, proxy), gws.get(f.id))
                        self.engine.on_price(f, {s: mids[s] for s in {p.symbol for p in f.positions} if s in mids})
                    except Exception as e:               # noqa: BLE001
                        err = f"{f.trader.name}：{e}"
            except Exception as e:                       # noqa: BLE001
                err = str(e)
            self.polled.emit(err)
        threading.Thread(target=work, daemon=True).start()

    def _on_polled(self, err: str):
        self._polling = False
        self.engine.record_history()
        if err:
            self.sourceLabel.setText(tr("最近一次轮询失败：") + err[:60])
        self.refresh_my()
