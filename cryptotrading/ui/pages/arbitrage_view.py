# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""智能套利视图（F20g）：机会表 + 立即套利（双腿同时下单、一腿失败回滚）+ 我的套利。收益为理论计算，仅供参考。"""
from __future__ import annotations
from cryptotrading.i18n import tr

import threading
import time

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QDoubleValidator, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QTableWidgetItem, QVBoxLayout,
                               QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, ComboBox, FluentIcon as FIF, InfoBar, LineEdit,
                            MessageBox, PrimaryPushButton, PushButton, SearchLineEdit, SegmentedWidget,
                            StrongBodyLabel, TableWidget, ToolButton)

from ...config.paths import demo_enabled
from ...core.strategy.arbitrage import (DISCLAIMER, EXCHANGES, KINDS, ArbManager, DemoProvider, LegFailed,
                                        LiveProvider, Opportunity, build_opportunities, filter_opps, leg_price)
from ..theme.table import bulk_fill
from ..widgets import DangerButton, EmptyState, TableWithEmpty
from .assets_table import pnl_colors

MAX_ROWS = 120
HEAD = [tr("币种"), tr("费率组合"), tr("当前年化"), tr("当前/预测费率"), tr("价差率"), tr("持仓价值"), tr("预估回本"), tr("7日年化"), tr("7日费率走势"), tr("下次结算"), tr("操作")]
POS_HEAD = [tr("套利"), tr("两腿"), tr("投入"), tr("开仓价差"), tr("累计资金费"), tr("浮动盈亏"), tr("状态"), tr("说明")]
COL_W = [112, 190, 80, 160, 96, 80, 80, 84, 82, 90, 150]
SHORT = {"forward": tr("正向"), "reverse": tr("反向"), "cross_perp": tr("跨所")}
CONTRACTS = [("", tr("全部合约")), ("perp", tr("永续")), ("future", tr("交割"))]


def pct(v, d=2, sign=False):
    return "—" if v is None else f"{v * 100:{'+' if sign else ''}.{d}f}%"


def fmt_usd(v):
    if v is None:
        return "—"
    return f"{v / 1e6:,.2f}M" if abs(v) >= 1e6 else f"{v / 1e3:,.1f}K" if abs(v) >= 1e3 else f"{v:,.0f}"


def countdown(ts: float, now: float | None = None) -> str:
    d = int(ts - (time.time() if now is None else now))
    if d <= 0:
        return tr("即将结算")
    return f"{d // 3600:02d}:{d % 3600 // 60:02d}:{d % 60:02d}"


class MiniSpark(QWidget):
    """表格内的 7 日费率迷你折线；无数据显示“暂无”。"""

    def __init__(self, data, parent=None):
        super().__init__(parent)
        self.data = list(data); self.setMinimumSize(96, 28)

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if len(self.data) < 2:
            p.setPen(QColor(140, 140, 140)); p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, tr("暂无")); return
        lo, hi = min(self.data), max(self.data); span = (hi - lo) or 1.0
        w, h = self.width() - 8, self.height() - 10
        pts = [QPointF(4 + i * w / (len(self.data) - 1), 5 + h - (v - lo) / span * h) for i, v in enumerate(self.data)]
        up, down = pnl_colors()
        col = QColor(up if self.data[-1] >= 0 else down)
        p.setPen(QPen(col, 1.6)); p.drawPolyline(QPolygonF(pts))


class ArbitrageView(QWidget):
    dataReady = Signal(object, str, str)      # snaps, 数据源名, 错误信息

    TABS = [("auto", tr("自动赚币")), ("forward", tr("正向")), ("reverse", tr("反向")), ("cross_perp", tr("跨所永续")),
            ("perp_future", tr("永续-期货")), ("spot_future", tr("价差-期现")), ("future_future", tr("价差-期期")), ("fav", tr("收藏"))]

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.manager = ArbManager()
        self.demo = demo_enabled()
        self.provider = DemoProvider() if self.demo else LiveProvider(self._proxy())
        self.snaps: dict = {}
        self.opps: list[Opportunity] = []
        self.rows: list[Opportunity] = []
        self.source = ""
        self.pos_shown = []
        self._loading = False
        self._loaded_once = False
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(8)
        top = QHBoxLayout(); top.setSpacing(8)
        top.addWidget(StrongBodyLabel(tr("智能套利"), self))
        self.seg = SegmentedWidget(self)
        for k, t in self.TABS:
            self.seg.addItem(k, t)
        self.seg.setCurrentItem("auto"); top.addWidget(self.seg); top.addStretch(1)
        v.addLayout(top)
        fr = QHBoxLayout(); fr.setSpacing(8)
        self.search = SearchLineEdit(self); self.search.setPlaceholderText(tr("搜索币种")); self.search.setFixedWidth(150)
        self.platBox = ComboBox(self); self.platBox.addItems([tr("全部平台")] + EXCHANGES); self.platBox.setFixedWidth(120)
        self.ctBox = ComboBox(self); self.ctBox.addItems([t for _, t in CONTRACTS]); self.ctBox.setFixedWidth(110)
        for w in (self.search, self.platBox, self.ctBox):
            fr.addWidget(w)
        fr.addStretch(1)
        self.sourceLabel = CaptionLabel("", self); fr.addWidget(self.sourceLabel)
        fr.addWidget(BodyLabel(tr("每次投入 USDT"), self))
        self.investEdit = LineEdit(self); self.investEdit.setText("1000"); self.investEdit.setFixedWidth(100)
        self.investEdit.setValidator(QDoubleValidator(0, 1e9, 2, self)); fr.addWidget(self.investEdit)
        self.refreshBtn = PushButton(tr("刷新"), self); self.refreshBtn.setIcon(FIF.SYNC); fr.addWidget(self.refreshBtn)
        v.addLayout(fr)
        self.table = TableWidget(self); self.table.setColumnCount(len(HEAD)); self.table.setHorizontalHeaderLabels(HEAD)
        self.table.setBorderVisible(True); self.table.setBorderRadius(8)
        hh = self.table.horizontalHeader(); hh.setMinimumSectionSize(60); hh.setStretchLastSection(False)
        for c, w in enumerate(COL_W):          # 固定列宽，保证“操作”列在常见窗口宽度下可见；更窄时出现横向滚动条
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.Interactive); self.table.setColumnWidth(c, w)
        self.table.setWordWrap(False)
        self.cellFont = self.table.font(); self.cellFont.setPixelSize(12)      # 12px 数据字号，保证 11 列同屏
        self.table.verticalHeader().hide(); self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.empty = EmptyState(tr("暂无符合条件的套利机会"), tr("调整筛选条件或点击刷新"), self)
        self.tableBox = TableWithEmpty(self.table, self.empty, self)
        v.addWidget(self.tableBox, 3)
        # 我的套利
        head = QHBoxLayout(); head.setSpacing(8)
        head.addWidget(StrongBodyLabel(tr("我的套利"), self)); head.addStretch(1)
        self.negCheck = CheckBox(tr("费率转负自动平仓"), self); self.negCheck.setChecked(self.manager.cfg.stop_on_negative)
        self.convCheck = CheckBox(tr("价差收敛自动平仓"), self); self.convCheck.setChecked(self.manager.cfg.stop_on_converge)
        self.riskCheck = CheckBox(tr("我已阅读并同意风险协议（当前仅模拟运行）"), self)
        for w in (self.negCheck, self.convCheck):
            head.addWidget(w)
        v.addLayout(head)
        self.posTable = TableWidget(self); self.posTable.setColumnCount(len(POS_HEAD))
        self.posTable.setHorizontalHeaderLabels(POS_HEAD)
        self.posTable.setBorderVisible(True); self.posTable.setBorderRadius(8)
        ph = self.posTable.horizontalHeader()
        for c in range(len(POS_HEAD)):
            ph.setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch if c == len(POS_HEAD) - 1 else QHeaderView.ResizeMode.ResizeToContents)
        self.posTable.setWordWrap(False)
        self.posTable.verticalHeader().hide(); self.posTable.verticalHeader().setDefaultSectionSize(36)
        self.posTable.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.posTable.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.posEmpty = EmptyState(tr("暂无套利持仓"), tr("在上方机会表点“立即套利”"), self)
        self.posBox = TableWithEmpty(self.posTable, self.posEmpty, self)
        v.addWidget(self.posBox, 2)
        foot = QHBoxLayout(); foot.setSpacing(8)
        self.noteLabel = CaptionLabel(DISCLAIMER, self); foot.addWidget(self.noteLabel); foot.addWidget(CaptionLabel(tr("↑ 做多腿　↓ 做空腿"), self))
        foot.addStretch(1); foot.addWidget(self.riskCheck)
        self.closeBtn = DangerButton(tr("平仓"), self); self.delBtn = PushButton(tr("删除记录"), self)
        foot.addWidget(self.closeBtn); foot.addWidget(self.delBtn)
        v.addLayout(foot)
        # 事件
        self.seg.currentItemChanged.connect(self._on_seg)
        self.search.textChanged.connect(lambda *_: self.refresh_table())
        self.platBox.currentIndexChanged.connect(self._on_platform)
        self.ctBox.currentIndexChanged.connect(lambda *_: self.refresh_table())
        self.refreshBtn.clicked.connect(self.reload)
        self.closeBtn.clicked.connect(self.close_selected); self.delBtn.clicked.connect(self.delete_selected_position)
        self.negCheck.stateChanged.connect(lambda *_: setattr(self.manager.cfg, "stop_on_negative", self.negCheck.isChecked()))
        self.convCheck.stateChanged.connect(lambda *_: setattr(self.manager.cfg, "stop_on_converge", self.convCheck.isChecked()))
        self.dataReady.connect(self._on_data)
        self.reload()
        self.refresh_positions()

    def _on_platform(self, *_):
        """选择 Binance 等未默认请求的平台时，才把它加入实时数据源并刷新。"""
        ex = self.platBox.currentText()
        if not self.demo and isinstance(self.provider, LiveProvider) and self.provider.enable(ex):
            self.reload()
        else:
            self.refresh_table()

    @staticmethod
    def _proxy() -> str:
        try:
            from ...config.config import cfg
            return cfg.proxy_url() or ""
        except Exception:
            return ""

    # ---------------- 数据 ----------------
    def reload(self):
        """演示模式同步生成；实时模式在后台线程请求公开接口，失败时提示且保持原数据。"""
        if self.demo:
            self._apply(self.provider.snapshot(), self.provider.name)
            return
        if self._loading:
            return
        self._loading = True; self.refreshBtn.setEnabled(False); self.sourceLabel.setText(tr("正在获取实时数据…"))

        def work():
            try:
                self.dataReady.emit(self.provider.snapshot(), self.provider.name, "")
            except Exception as e:                        # noqa: BLE001
                self.dataReady.emit({}, "", str(e))
        threading.Thread(target=work, daemon=True).start()

    def _on_data(self, snaps, name, err):
        self._loading = False; self.refreshBtn.setEnabled(True)
        if err:
            self.sourceLabel.setText(tr("实时数据获取失败"))
            InfoBar.warning("获取实时数据失败", err, parent=self, duration=4000)
            self.refresh_table(); return
        self._apply(snaps, name)

    def _apply(self, snaps, name):
        self.snaps, self.source = snaps, name
        self.opps = build_opportunities(snaps)
        self.sourceLabel.setText(tr('数据源：{v0} · {v1}', v0=name, v1=time.strftime('%H:%M:%S')))
        self.refresh_table()

    def showEvent(self, e):
        super().showEvent(e)
        if not self.demo and not self._loaded_once:
            self._loaded_once = True; self.reload()

    # ---------------- 机会表 ----------------
    def kind(self) -> str:
        return self.seg.currentRouteKey() or "auto"

    def _on_seg(self, _key):
        self.refresh_table()

    @bulk_fill("table")
    def refresh_table(self):
        k = self.kind()
        ex = self.platBox.currentText() if self.platBox.currentIndex() > 0 else ""
        rows = filter_opps(self.opps, "" if k == "fav" else k, self.search.text(), ex,
                           CONTRACTS[self.ctBox.currentIndex()][0], self.manager.favorites, k == "fav")
        self.rows = rows[:MAX_ROWS]
        self.table.setRowCount(len(self.rows))
        up, down = pnl_colors()
        for r, o in enumerate(self.rows):
            kind_name = SHORT[o.sub_kind] if o.kind == "auto" else ""
            coin = o.coin + (f"·{kind_name}" if kind_name else "")
            vals = [coin, o.combo, pct(o.annual), self._rates(o), pct(o.spread, 3, True), fmt_usd(o.capacity),
                    "—" if o.payback_days is None else tr('{v0:.1f} 天', v0=o.payback_days), pct(o.annual7), "", countdown(o.next_ts), ""]
            for c, s in enumerate(vals):
                it = QTableWidgetItem(s); it.setFont(self.cellFont); it.setToolTip(s)
                if c in (2, 3, 4, 5, 6, 7):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if c == 2:
                    it.setForeground(QColor(up if o.annual >= 0 else down))
                if c == 7 and o.annual7 is not None:
                    it.setForeground(QColor(up if o.annual7 >= 0 else down))
                self.table.setItem(r, c, it)
            self.table.setCellWidget(r, 8, MiniSpark(o.trend, self.table))
            self.table.setCellWidget(r, 10, self._ops_cell(o))
        self.tableBox.update_state()

    @staticmethod
    def _rates(o: Opportunity) -> str:
        if o.funding_now is None:
            return "—"
        return f"{pct(o.funding_now, 4, True)}/{pct(o.funding_pred, 4, True)}"

    def _ops_cell(self, o: Opportunity) -> QWidget:
        w = QWidget(self.table); h = QHBoxLayout(w); h.setContentsMargins(4, 2, 4, 2); h.setSpacing(8)
        star = ToolButton(FIF.HEART if self.manager.is_favorite(o) else FIF.ADD_TO, w)
        star.setToolTip(tr("取消收藏") if self.manager.is_favorite(o) else tr("收藏"))
        star.clicked.connect(lambda _=False, op=o: self.toggle_fav(op))
        go = PrimaryPushButton(tr("立即套利"), w); go.setFixedHeight(28); go.setMinimumWidth(78)
        go.clicked.connect(lambda _=False, op=o: self.arbitrage(op))
        h.addWidget(star); h.addWidget(go)
        return w

    def toggle_fav(self, o: Opportunity):
        self.manager.toggle_favorite(o)
        self.refresh_table()

    # ---------------- 套利 ----------------
    def invest(self) -> float:
        try:
            return float(self.investEdit.text())
        except ValueError:
            return 0.0

    def confirm(self, title: str, text: str) -> bool:
        box = MessageBox(title, text, self.window())
        box.yesButton.setText(tr("确认")); box.cancelButton.setText(tr("取消"))
        return bool(box.exec())

    def arbitrage(self, o: Opportunity, live: bool = False):
        amt = self.invest()
        if live:
            if not self.riskCheck.isChecked() and not self.confirm(tr("实盘风险提示"), tr("实盘套利将用真实资金下单，存在单腿风险与爆仓风险，是否继续？")):
                return None
        txt = (tr('{v0} {v1}\n多：{v2}  空：{v3}\n投入 {v4:,.2f} USDT（两腿各一半，同时下单；一腿失败自动回滚）\n理论年化 {v5}，{v6}', v0=o.coin, v1=KINDS[o.sub_kind] if o.kind == 'auto' else KINDS[o.kind], v2=o.long_leg.label(), v3=o.short_leg.label(), v4=amt, v5=pct(o.annual), v6=DISCLAIMER))
        if not self.confirm(tr("确认套利"), txt):
            return None
        try:
            pos = self.manager.open(o, amt, live=live, agree_risk=live)
        except LegFailed as e:
            InfoBar.error("套利未成功", str(e), parent=self, duration=5000); self.refresh_positions(); return None
        except NotImplementedError as e:
            InfoBar.warning("实盘暂未开放", str(e), parent=self, duration=3500); return None
        except (ValueError, PermissionError) as e:
            InfoBar.error("无法套利", str(e), parent=self, duration=4000); return None
        InfoBar.success(tr("套利已开仓（纸面）"), f"{o.coin} · {amt:,.2f} USDT", parent=self, duration=2500)
        self.refresh_positions()
        return pos

    # ---------------- 我的套利 ----------------
    @bulk_fill("posTable")
    def refresh_positions(self):
        self.pos_shown = list(reversed(self.manager.positions))
        self.posTable.setRowCount(len(self.pos_shown))
        up, down = pnl_colors()
        names = {"open": tr("持仓中"), "closed": tr("已平仓"), "error": tr("异常")}
        for r, p in enumerate(self.pos_shown):
            pnl = self.manager.mark(p, self.snaps) if p.state == "open" else p.pnl()
            vals = [p.title, f"{p.long_leg.label()}↑ / {p.short_leg.label()}↓", f"{p.notional:,.2f}",
                    pct(p.open_spread, 3, True), f"{p.funding:+,.4f}", f"{pnl:+,.2f}", names[p.state],
                    p.note or p.reason]
            for c, s in enumerate(vals):
                it = QTableWidgetItem(s)
                if c in (2, 3, 4, 5):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if c == 5:
                    it.setForeground(QColor(up if pnl >= 0 else down))
                self.posTable.setItem(r, c, it)
        self.posBox.update_state()

    def _selected(self):
        sm = self.posTable.selectionModel()
        rows = sm.selectedRows() if sm else []
        return self.pos_shown[rows[0].row()] if rows and rows[0].row() < len(self.pos_shown) else None

    def close_selected(self):
        p = self._selected()
        if not p or p.state != "open":
            return None
        if not self.confirm(tr("确认平仓"), tr('同时平掉“{v0}”的两条腿？', v0=p.title)):
            return None
        try:
            self.manager.close(p, self.snaps)
        except LegFailed as e:
            InfoBar.error("平仓失败", str(e), parent=self, duration=5000)
        self.refresh_positions()
        return p

    def delete_selected_position(self):
        p = self._selected()
        if not p:
            return
        try:
            self.manager.remove(p)
        except ValueError as e:
            InfoBar.warning("无法删除", str(e), parent=self, duration=2500)
        self.refresh_positions()

    # ---------------- 定时 ----------------
    def tick(self):
        """每 2 秒：更新倒计时与持仓盈亏；演示模式推进数据并按 1 小时/次累计资金费，自动平仓检查。"""
        if self.demo:
            self.provider.t += 1
            self.snaps = self.provider.snapshot()
        if self.snaps and self.manager.positions:
            if self.demo:
                self.manager.accrue(self.snaps, 1.0)
            for p, why in self.manager.check(self.snaps):
                InfoBar.info("自动平仓", f"{p.title}：{why}", parent=self, duration=4000)
        now = time.time()
        for r, o in enumerate(self.rows[: self.table.rowCount()]):
            it = self.table.item(r, 9)
            if it:
                it.setText(countdown(o.next_ts, now))
        self.refresh_positions()
