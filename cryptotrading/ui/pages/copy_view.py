# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""跟单·CEX 视图（F20h）：合约/现货带单员排行、跟单设置弹框、我的跟单。业绩不代表未来收益。"""
from __future__ import annotations
from cryptotrading.i18n import tr

import threading
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QDoubleValidator
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFormLayout, QHBoxLayout, QHeaderView, QTableWidgetItem,
                               QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, ComboBox, FluentIcon as FIF, InfoBar, LineEdit,
                            MessageBox, PrimaryPushButton, PushButton, SearchLineEdit, SegmentedWidget,
                            StrongBodyLabel, TableWidget, ToolButton)

from ...config.paths import demo_enabled
from ...core.strategy.copytrade import (DISCLAIMER, MARKETS, PLATFORMS, CopyEngine, CopySettings, Trader, demo_signal,
                                        demo_traders, fetch_okx, filter_traders)
from ..theme.table import bulk_fill
from ..widgets import DangerButton, EmptyState, TableWithEmpty
from .arbitrage_view import MiniSpark, fmt_usd, pct
from .assets_table import pnl_colors

HEAD = [tr("带单员"), tr("平台"), tr("7天收益率"), tr("胜率"), tr("带单规模"), tr("跟单者总收益"), tr("收益曲线"), tr("操作")]
COL_W = [150, 90, 100, 80, 110, 120, 130, 150]
MY_HEAD = [tr("带单员"), tr("平台·市场"), tr("状态"), tr("总盈亏"), tr("已实现"), tr("未实现"), tr("持仓数/金额"), tr("跟单次数"), tr("最近事件")]
SORTS = [("ret7", tr("7天收益率")), ("win", tr("胜率")), ("size", tr("带单规模")), ("pnl", tr("跟单者总收益"))]


class FollowDialog(QDialog):
    """跟单设置：固定金额/比例、单笔上限、止盈止损、最大持仓、杠杆；仅模拟。"""

    def __init__(self, trader: Trader, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr('跟单设置：{v0}', v0=trader.name))
        self.setMinimumWidth(400)
        v = QVBoxLayout(self); v.setSpacing(8)
        v.addWidget(StrongBodyLabel(f"{trader.name} · {trader.exchange} {MARKETS[trader.market]}", self))
        form = QFormLayout(); form.setSpacing(8)
        dv = QDoubleValidator(0, 1e9, 4, self)
        self.modeBox = ComboBox(self); self.modeBox.addItems([tr("固定金额"), tr("按比例")])
        self.amountEdit = LineEdit(self); self.amountEdit.setText("100"); self.amountEdit.setValidator(dv)
        self.ratioEdit = LineEdit(self); self.ratioEdit.setText("0.1"); self.ratioEdit.setValidator(dv)
        self.capEdit = LineEdit(self); self.capEdit.setText("500"); self.capEdit.setValidator(dv)
        self.maxEdit = LineEdit(self); self.maxEdit.setText("1000"); self.maxEdit.setValidator(dv)
        self.tpEdit = LineEdit(self); self.tpEdit.setText("0"); self.tpEdit.setValidator(dv)
        self.slEdit = LineEdit(self); self.slEdit.setText("0"); self.slEdit.setValidator(dv)
        self.levEdit = LineEdit(self); self.levEdit.setText("1" if trader.market == "spot" else "3"); self.levEdit.setValidator(dv)
        self.levEdit.setEnabled(trader.market != "spot")
        for lab, w in ((tr("跟单方式"), self.modeBox), (tr("每笔金额 USDT"), self.amountEdit), (tr("比例（×带单金额）"), self.ratioEdit),
                       (tr("单笔上限 USDT"), self.capEdit), (tr("最大持仓 USDT"), self.maxEdit), (tr("止盈 %（0=不设）"), self.tpEdit),
                       (tr("止损 %（0=不设）"), self.slEdit), (tr("杠杆"), self.levEdit)):
            form.addRow(BodyLabel(lab, self), w)
        v.addLayout(form)
        self.riskCheck = CheckBox(tr("我已阅读并同意风险协议（当前仅模拟跟单）"), self); v.addWidget(self.riskCheck)
        v.addWidget(CaptionLabel(DISCLAIMER, self))
        row = QHBoxLayout(); row.addStretch(1)
        self.cancelBtn = PushButton(tr("取消"), self); self.okBtn = PrimaryPushButton(tr("开始跟单"), self)
        row.addWidget(self.cancelBtn); row.addWidget(self.okBtn); v.addLayout(row)
        self.cancelBtn.clicked.connect(self.reject); self.okBtn.clicked.connect(self._ok)
        self.modeBox.currentIndexChanged.connect(self._mode)
        self._mode()

    def _mode(self, *_):
        fixed = self.modeBox.currentIndex() == 0
        self.amountEdit.setEnabled(fixed); self.ratioEdit.setEnabled(not fixed)

    def _ok(self):
        try:
            self.settings().validate()
        except ValueError as e:
            InfoBar.error("设置无效", str(e), parent=self, duration=3000); return
        if not self.riskCheck.isChecked():
            InfoBar.warning("请先同意风险协议", "", parent=self, duration=2000); return
        self.accept()

    def settings(self) -> CopySettings:
        f = lambda e: float(e.text() or 0)
        return CopySettings("fixed" if self.modeBox.currentIndex() == 0 else "ratio", f(self.amountEdit), f(self.ratioEdit),
                            f(self.capEdit), f(self.tpEdit), f(self.slEdit), f(self.maxEdit), f(self.levEdit) or 1.0)


class CopyView(QWidget):
    dataReady = Signal(object, str)          # traders, 错误信息

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.engine = CopyEngine()
        self.demo = demo_enabled()
        self.traders: list[Trader] = []
        self.rows: list[Trader] = []
        self.my_shown = []
        self.source = ""
        self._k = 0
        self._loading = False
        self._loaded_once = False
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(8)
        top = QHBoxLayout(); top.setSpacing(8)
        top.addWidget(StrongBodyLabel(tr("跟单·CEX"), self))
        self.seg = SegmentedWidget(self)
        for k, t in (("swap", tr("合约")), ("spot", tr("现货")), ("mine", tr("我的跟单"))):
            self.seg.addItem(k, t)
        self.seg.setCurrentItem("swap"); top.addWidget(self.seg); top.addStretch(1)
        v.addLayout(top)
        self.filterBar = QWidget(self); fr = QHBoxLayout(self.filterBar); fr.setContentsMargins(0, 0, 0, 0); fr.setSpacing(8)
        self.search = SearchLineEdit(self); self.search.setPlaceholderText(tr("搜索带单员")); self.search.setFixedWidth(150)
        self.platBox = ComboBox(self); self.platBox.addItems([tr("全部平台")] + PLATFORMS); self.platBox.setFixedWidth(120)
        self.sortBox = ComboBox(self); self.sortBox.addItems([t for _, t in SORTS]); self.sortBox.setFixedWidth(130)
        self.favCheck = CheckBox(tr("仅看收藏"), self)
        for w in (self.search, self.platBox, self.sortBox, self.favCheck):
            fr.addWidget(w)
        fr.addStretch(1)
        self.sourceLabel = CaptionLabel("", self); fr.addWidget(self.sourceLabel)
        self.refreshBtn = PushButton(tr("刷新"), self); self.refreshBtn.setIcon(FIF.SYNC); fr.addWidget(self.refreshBtn)
        v.addWidget(self.filterBar)
        self.table = TableWidget(self); self.table.setColumnCount(len(HEAD)); self.table.setHorizontalHeaderLabels(HEAD)
        self._style_table(self.table, 40)
        hh = self.table.horizontalHeader()
        for c, w in enumerate(COL_W):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.Interactive); self.table.setColumnWidth(c, w)
        hh.setStretchLastSection(False); hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.empty = EmptyState(tr("暂无符合条件的带单员"), tr("调整筛选条件或点击刷新"), self)
        self.tableBox = TableWithEmpty(self.table, self.empty, self)
        # 我的跟单
        self.myTable = TableWidget(self); self.myTable.setColumnCount(len(MY_HEAD)); self.myTable.setHorizontalHeaderLabels(MY_HEAD)
        self._style_table(self.myTable, 38)
        mh = self.myTable.horizontalHeader()
        for c in range(len(MY_HEAD)):
            mh.setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch if c == len(MY_HEAD) - 1 else QHeaderView.ResizeMode.ResizeToContents)
        self.myTable.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.myEmpty = EmptyState(tr("暂无跟单"), tr("在带单员排行中点“跟单”"), self)
        self.myBox = TableWithEmpty(self.myTable, self.myEmpty, self)
        self.listBox = QWidget(self); lb = QVBoxLayout(self.listBox); lb.setContentsMargins(0, 0, 0, 0)
        lb.addWidget(self.tableBox)
        self.myPanel = QWidget(self); mp = QVBoxLayout(self.myPanel); mp.setContentsMargins(0, 0, 0, 0); mp.setSpacing(8)
        mp.addWidget(self.myBox, 1)
        btns = QHBoxLayout(); btns.setSpacing(8); btns.addStretch(1)
        self.toggleBtn = PushButton(tr("停止/继续"), self); self.flatBtn = DangerButton(tr("停止并平仓"), self)
        self.delBtn = DangerButton(tr("删除"), self)
        for b in (self.toggleBtn, self.flatBtn, self.delBtn):
            btns.addWidget(b)
        mp.addLayout(btns)
        v.addWidget(self.listBox, 1); v.addWidget(self.myPanel, 1)
        self.noteLabel = CaptionLabel(DISCLAIMER + tr("。非演示模式下，带单信号需接入对应交易所的带单员持仓接口后才会镜像下单。"), self)
        self.noteLabel.setWordWrap(True); v.addWidget(self.noteLabel)
        self.seg.currentItemChanged.connect(lambda *_: self._on_seg())
        self.search.textChanged.connect(lambda *_: self.refresh_table())
        for b in (self.platBox, self.sortBox):
            b.currentIndexChanged.connect(lambda *_: self.refresh_table())
        self.favCheck.stateChanged.connect(lambda *_: self.refresh_table())
        self.refreshBtn.clicked.connect(self.reload)
        self.toggleBtn.clicked.connect(self.toggle_selected); self.flatBtn.clicked.connect(self.flatten_selected)
        self.delBtn.clicked.connect(self.delete_selected)
        self.dataReady.connect(self._on_data)
        self._on_seg(); self.reload(); self.refresh_my()

    @staticmethod
    def _style_table(t: TableWidget, row_h: int):
        t.setBorderVisible(True); t.setBorderRadius(8); t.setWordWrap(False)
        t.verticalHeader().hide(); t.verticalHeader().setDefaultSectionSize(row_h)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)

    # ---------------- 数据 ----------------
    def reload(self):
        if self.demo:
            self._apply(demo_traders(), tr("演示数据")); return
        if self._loading:
            return
        self._loading = True; self.refreshBtn.setEnabled(False); self.sourceLabel.setText(tr("正在获取 OKX 带单员榜单…"))
        proxy = ""
        try:
            from ...config.config import cfg
            proxy = cfg.proxy_url() or ""
        except Exception:
            pass

        def work():
            try:
                self.dataReady.emit(fetch_okx(proxy), "")
            except Exception as e:                       # noqa: BLE001
                self.dataReady.emit([], str(e))
        threading.Thread(target=work, daemon=True).start()

    def _on_data(self, ts, err):
        self._loading = False; self.refreshBtn.setEnabled(True)
        if err:
            self.sourceLabel.setText(tr("获取榜单失败"))
            InfoBar.warning("获取带单员榜单失败", err, parent=self, duration=4000); return
        self._apply(ts, tr("OKX 公开榜单（合约）"))

    def _apply(self, ts, name):
        self.traders, self.source = ts, name
        self.sourceLabel.setText(tr('数据源：{v0} · {v1}', v0=name, v1=time.strftime('%H:%M:%S')))
        self.refresh_table()

    def showEvent(self, e):
        super().showEvent(e)
        if not self.demo and not self._loaded_once:
            self._loaded_once = True; self.reload()

    # ---------------- 排行 ----------------
    def _on_seg(self):
        mine = self.seg.currentRouteKey() == "mine"
        self.listBox.setVisible(not mine); self.filterBar.setVisible(not mine); self.myPanel.setVisible(mine)
        if mine:
            self.refresh_my()
        else:
            self.refresh_table()

    @bulk_fill("table")
    def refresh_table(self):
        k = self.seg.currentRouteKey()
        if k == "mine":
            return
        ex = self.platBox.currentText() if self.platBox.currentIndex() > 0 else ""
        self.rows = filter_traders(self.traders, k, ex, self.search.text(), self.engine.favorites,
                                   self.favCheck.isChecked(), SORTS[self.sortBox.currentIndex()][0])[:200]
        self.table.setRowCount(len(self.rows))
        up, down = pnl_colors()
        f = self.table.font(); f.setPixelSize(13)
        for r, t in enumerate(self.rows):
            vals = [t.name, t.exchange, pct(t.ret7, 2, True), pct(t.win_rate, 1), fmt_usd(t.lead_size),
                    "—" if t.followers_pnl is None else f"{t.followers_pnl:+,.0f}", "", ""]
            for c, s in enumerate(vals):
                it = QTableWidgetItem(s); it.setFont(f); it.setToolTip(s)
                if c in (2, 3, 4, 5):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if c == 2 and t.ret7 is not None:
                    it.setForeground(QColor(up if t.ret7 >= 0 else down))
                if c == 5 and t.followers_pnl is not None:
                    it.setForeground(QColor(up if t.followers_pnl >= 0 else down))
                self.table.setItem(r, c, it)
            self.table.setCellWidget(r, 6, MiniSpark(t.curve, self.table))
            self.table.setCellWidget(r, 7, self._ops_cell(t))
        self.tableBox.update_state()

    def _ops_cell(self, t: Trader) -> QWidget:
        w = QWidget(self.table); h = QHBoxLayout(w); h.setContentsMargins(4, 2, 4, 2); h.setSpacing(8)
        fav = t.id in self.engine.favorites
        star = ToolButton(FIF.HEART if fav else FIF.ADD_TO, w); star.setToolTip(tr("取消收藏") if fav else tr("收藏"))
        star.clicked.connect(lambda _=False, tr=t: self.toggle_fav(tr))
        go = PrimaryPushButton(tr("跟单"), w); go.setFixedHeight(28); go.setMinimumWidth(64)
        go.clicked.connect(lambda _=False, tr=t: self.open_follow(tr))
        h.addWidget(star); h.addWidget(go)
        return w

    def toggle_fav(self, t: Trader):
        self.engine.toggle_favorite(t); self.refresh_table()

    def open_follow(self, t: Trader):
        dlg = FollowDialog(t, self.window())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return self.start_follow(t, dlg.settings())

    def start_follow(self, t: Trader, s: CopySettings, live: bool = False):
        try:
            f = self.engine.follow(t, s, live=live, agree_risk=live)
        except NotImplementedError as e:
            InfoBar.warning("实盘暂未开放", str(e), parent=self, duration=3500); return None
        except (ValueError, PermissionError) as e:
            InfoBar.error("无法跟单", str(e), parent=self, duration=3500); return None
        InfoBar.success(tr("已开始模拟跟单"), t.name, parent=self, duration=2000)
        self.seg.setCurrentItem("mine"); self._on_seg()
        return f

    # ---------------- 我的跟单 ----------------
    @bulk_fill("myTable")
    def refresh_my(self):
        self.my_shown = list(reversed(self.engine.follows))
        self.myTable.setRowCount(len(self.my_shown))
        up, down = pnl_colors()
        names = {"running": tr("跟单中"), "stopped": tr("已停止")}
        for r, f in enumerate(self.my_shown):
            un = f.unrealized()
            vals = [f.trader.name, f"{f.trader.exchange}·{MARKETS[f.trader.market]}", names[f.state], f"{f.pnl:+,.2f}",
                    f"{f.realized:+,.2f}", f"{un:+,.2f}", f"{len(f.positions)} / {f.open_notional:,.0f}", str(f.trades),
                    f.logs[-1] if f.logs else ""]
            for c, s in enumerate(vals):
                it = QTableWidgetItem(s); it.setToolTip(s)
                if c in (3, 4, 5, 6, 7):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if c == 3:
                    it.setForeground(QColor(up if f.pnl >= 0 else down))
                self.myTable.setItem(r, c, it)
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
        if f and self.confirm(tr("停止并平仓"), tr('停止跟单“{v0}”并平掉全部持仓？', v0=f.trader.name)):
            self.engine.stop(f, close_all=True); self.refresh_my()

    def delete_selected(self):
        f = self._selected()
        if f and self.confirm(tr("删除跟单"), tr('确认删除对“{v0}”的跟单记录？', v0=f.trader.name)):
            try:
                self.engine.remove(f)
            except ValueError as e:
                InfoBar.warning("无法删除", str(e), parent=self, duration=2500)
            self.refresh_my()

    # ---------------- 定时（仅演示信号） ----------------
    def tick(self):
        if not self.demo or not self.engine.follows:
            return
        self._k += 1
        hits = []
        for f in self.engine.follows:
            if f.state != "running":
                continue
            def price_for(sym, k):
                cs = self.page.candles_for(sym)
                return cs[(int(len(cs) * 0.4) + k) % len(cs)].close
            ev = demo_signal(f.trader, self._k, price_for)
            prices = {s: price_for(s, self._k) for s in (f.trader.symbols or ["BTC-USDT"])}
            if ev:
                self.engine.on_signal(f, ev)
            hits += [(f.trader.name, sym, why) for sym, why in self.engine.on_price(f, prices)]
        if hits:
            InfoBar.info("自动止盈止损", "；".join(f"{n}·{s} {w}" for n, s, w in hits[:3]) + ("…" if len(hits) > 3 else ""),
                         parent=self, duration=3000)
        self.refresh_my()
