# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""选币页（F22c）：左侧方案（预设 + 我的），右侧条件编辑 + 结果表（得分、命中条件、迷你走势）。

只读行情数据，不涉及下单。双击结果进看盘，可加自选、批量设预警（现价 ±5%）。
"""
from __future__ import annotations
from cryptotrading.i18n import tr

import asyncio
from datetime import datetime

from PySide6.QtCore import QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QDoubleValidator, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout, QLabel, QListWidgetItem, QTableWidgetItem,
                               QVBoxLayout, QWidget)
from qfluentwidgets import (ComboBox, InfoBar, LineEdit, ListWidget, PrimaryPushButton, ProgressBar, PushButton,
                            SwitchButton, ToolButton, FluentIcon as FIF)

from ...config import cfg
from ...config.paths import demo_enabled
from ...core import screener as S
from ...core import screener_backtest as B
from ...core import screener_scan as N
from ...core.watchlist import Watchlist, shared_watchlist
from ..theme import (PAGE_MARGINS, Card, SectionHeader, TableCard, label_qss, mono_font, page_title, tokens as T,
                     updown_colors)
from ..theme.table import LEFT, RIGHT, align_headers
from ..widgets import make_scroll
from .home_page import fmt_pct, fmt_price, fmt_usd

HEADERS = [tr("币种"), tr("价格"), tr("24h涨跌"), tr("24h成交额"), tr("得分"), tr("命中条件"), tr("走势")]
EXCHANGES = ["okx", "binance", "bybit", "bitget"]
MARKETS = [("spot", tr("现货")), ("swap", tr("永续合约"))]
LOGICS = [("and", tr("满足全部条件（与）")), ("or", tr("满足任一条件（或）"))]
RESULT_H = 9 * T.ROW_H + 64


class MiniSpark(QWidget):
    """单元格内迷你走势：收盘价折线，涨红/跌色随设置。"""

    def __init__(self, data, parent=None):
        super().__init__(parent)
        self.data = list(data)
        self.setFixedHeight(T.ROW_H - 4)

    def paintEvent(self, _):
        if len(self.data) < 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        lo, hi = min(self.data), max(self.data)
        span = (hi - lo) or 1.0
        w, h = self.width() - 8, self.height() - 8
        pts = [QPointF(4 + i * w / (len(self.data) - 1), 4 + h - (v - lo) / span * h) for i, v in enumerate(self.data)]
        up, down = updown_colors()
        p.setPen(QPen(QColor(up if self.data[-1] >= self.data[0] else down), 1.6))
        p.drawPolyline(QPolygonF(pts))


class ConditionRow(QWidget):
    """一行条件：字段 | 比较符 | 数值+单位 | 周期 | N | 权重 | 删除。"""

    removed = Signal(object)

    def __init__(self, cond: S.Condition | None = None, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(T.SP_SM)
        self.fieldBox = ComboBox(self)
        self.fieldBox.setFixedWidth(330)
        for key, spec in S.FIELDS.items():
            self.fieldBox.addItem(f"{ {'ticker': tr('行情'), 'kline': tr('技术'), 'contract': tr('合约')}[spec[1]] } · {spec[0]}", userData=key)
        self.opBox = ComboBox(self)
        self.opBox.addItems(S.OPS)
        self.opBox.setFixedWidth(72)
        self.valueEdit = LineEdit(self)
        self.valueEdit.setValidator(QDoubleValidator(-1e15, 1e15, 6, self))
        self.valueEdit.setFixedWidth(110)
        self.valueEdit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.unitLabel = QLabel("", self)
        self.unitLabel.setFixedWidth(44)
        self.periodBox = ComboBox(self)
        self.periodBox.addItems(S.PERIODS)
        self.periodBox.setFixedWidth(80)
        self.nLabel = QLabel("N", self)
        self.nEdit = LineEdit(self)
        self.nEdit.setValidator(QDoubleValidator(1, 9999, 0, self))
        self.nEdit.setFixedWidth(64)
        self.nEdit.setAlignment(Qt.AlignmentFlag.AlignRight)
        wl = QLabel(tr("权重"), self)
        self.weightEdit = LineEdit(self)
        self.weightEdit.setValidator(QDoubleValidator(0.1, 100, 1, self))
        self.weightEdit.setFixedWidth(56)
        self.weightEdit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.delBtn = ToolButton(FIF.DELETE, self)
        self.delBtn.setToolTip(tr("删除该条件"))
        self.delBtn.clicked.connect(lambda: self.removed.emit(self))
        for w in (self.fieldBox, self.opBox, self.valueEdit, self.unitLabel, self.periodBox, self.nLabel, self.nEdit, wl,
                  self.weightEdit):
            h.addWidget(w)
        h.addWidget(self.delBtn)
        h.addStretch(1)
        self._wl = wl
        from PySide6.QtWidgets import QSizePolicy
        for w in (self.opBox, self.valueEdit, self.unitLabel, self.periodBox, self.nLabel, self.nEdit):   # 隐藏时保留位置，各行列对齐
            sp = w.sizePolicy()
            sp.setRetainSizeWhenHidden(True)
            w.setSizePolicy(sp)
        self.fieldBox.currentIndexChanged.connect(lambda _: self._on_field(reset=True))
        self.set_condition(cond or S.Condition("change24", ">", 5.0))
        self._style()

    def _style(self):
        for w in (self.unitLabel, self.nLabel, self._wl):
            w.setStyleSheet(label_qss("caption_sub"))

    def key(self) -> str:
        return self.fieldBox.currentData()

    def _on_field(self, reset: bool = False):
        k = self.key()
        spec = S.FIELDS[k]
        sig = spec[2] == "sig"
        for w in (self.opBox, self.valueEdit, self.unitLabel):
            w.setVisible(not sig)
        self.periodBox.setVisible(bool(spec[5]))
        self.nLabel.setVisible(bool(spec[6]))
        self.nEdit.setVisible(bool(spec[6]))
        self.nLabel.setText(spec[6] or "")
        self.unitLabel.setText(spec[3])
        if reset:
            self.valueEdit.setText(f"{spec[4]:g}")
            self.nEdit.setText(str(spec[7]) if spec[7] else "")

    def set_condition(self, c: S.Condition):
        i = self.fieldBox.findData(c.field)
        self.fieldBox.blockSignals(True)
        self.fieldBox.setCurrentIndex(max(i, 0))
        self.fieldBox.blockSignals(False)
        self._on_field()
        self.opBox.setCurrentText(c.op if c.op in S.OPS else ">")
        self.valueEdit.setText(f"{c.value:g}")
        self.periodBox.setCurrentText(c.period)
        self.nEdit.setText(str(c.n) if c.n else "")
        self.weightEdit.setText(f"{c.weight:g}")

    def condition(self) -> S.Condition:
        k = self.key()
        try:
            val = float(self.valueEdit.text() or 0)
            n = int(float(self.nEdit.text())) if self.nEdit.text() else 0
            w = float(self.weightEdit.text() or 1)
        except ValueError as e:
            raise ValueError(tr('「{v0}」的数值无效', v0=S.field_name(k))) from e
        return S.Condition(k, self.opBox.currentText() if S.FIELDS[k][2] == "num" else ">", val,
                           self.periodBox.currentText(), n, max(w, 0.1))


class LiveProvider:
    """真实行情：tickers / candles / contract（只读公开接口）。"""

    def __init__(self, exchange: str, market: str, proxy: str | None):
        from ...exchanges import create_adapter
        self.exchange, self.market, self.proxy = exchange, market, proxy
        self.ad = create_adapter(exchange, proxy)

    async def tickers(self):
        return await self.ad.fetch_tickers(self.market)

    async def candles(self, symbol, period, limit):
        return await self.ad.fetch_candles(symbol, period, limit=limit)

    async def contract(self, symbol):
        from ...core.derivatives import fetch_derivatives
        from ...core.market_overview import deriv_summary
        base = symbol.split("/")[0]
        return deriv_summary(await fetch_derivatives(self.exchange, f"{base}/USDT", self.proxy, "1h"))


class DemoProvider:
    """演示模式：确定性模拟行情，不联网。"""

    def __init__(self, exchange="okx", market="spot", proxy=None):
        from ..charts import gallery_data as G
        self.exchange, self.market = exchange, market
        self._tk = G.get_demo_tickers(60)

    async def tickers(self):
        from ...core.models import Ticker
        out = []
        for t in self._tk:
            sym = t.symbol + ("/SWAP" if self.market == "swap" else "")
            out.append(Ticker(sym, t.last, t.open24h, t.high24h, t.low24h, t.vol24h,
                              max(t.quote_vol24h, 3e7) * (1 if self.market == "spot" else 1 / max(t.last, 1e-9)), ts=t.ts))
        return out

    async def candles(self, symbol, period, limit):
        from ...core.datahub import demo_candles
        return demo_candles(symbol.replace("/SWAP", ""), period, limit)

    async def contract(self, symbol):
        import random
        r = random.Random(symbol)
        return {"funding": r.uniform(-0.05, 0.1), "oi_chg": r.uniform(-8, 20), "ls": r.uniform(0.7, 2.2)}


class ScreenerPage(QFrame):
    symbolActivated = Signal(str, str, str)      # exchange, symbol, market
    alertsRequested = Signal(list)               # [(exchange, symbol, price)]

    def __init__(self, parent=None, store: S.SchemeStore | None = None, provider_factory=None,
                 scan_store: N.ScanStore | None = None, notifier=None):
        super().__init__(parent)
        self.setObjectName("screenerPage")
        self.store = store or S.SchemeStore()
        self.scanStore = scan_store or N.ScanStore()
        self.notifier = notifier or _default_notifier
        self.lastScanNew: list[S.Hit] = []
        self.btResult: B.BacktestResult | None = None
        self.provider_factory = provider_factory or self._default_provider
        self.scheme: S.Scheme | None = None
        self.hits: list[S.Hit] = []
        self._result_scheme: S.Scheme | None = None
        self.rows: list[ConditionRow] = []
        self._running = False
        self.cache = S.KlineCache()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        scroll = make_scroll(self)
        root.addWidget(scroll)
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        scroll.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(*PAGE_MARGINS)
        v.setSpacing(T.SP_MD)
        head = QHBoxLayout()
        self.title = page_title(tr("选币"), self)
        self.sub = QLabel(tr("按行情、技术、合约条件筛选币种，仅读取公开行情，不涉及下单"), self)
        head.addWidget(self.title)
        head.addSpacing(T.SP_SM)
        head.addWidget(self.sub, 0, Qt.AlignmentFlag.AlignBottom)
        head.addStretch(1)
        v.addLayout(head)
        main = QHBoxLayout()
        main.setSpacing(T.SP_MD)
        v.addLayout(main, 1)

        # ---- 左：方案列表
        left = Card(self)
        left.setFixedWidth(232)
        left.body.addWidget(SectionHeader(tr("方案"), tr("预设与我的方案"), left))
        self.schemeList = ListWidget(left)
        self.schemeList.setMinimumHeight(360)
        self.schemeList.currentRowChanged.connect(self._on_pick)
        left.body.addWidget(self.schemeList, 1)
        self.deleteBtn = PushButton(tr("删除所选方案"), left)
        self.deleteBtn.clicked.connect(self.delete_scheme)
        left.body.addWidget(self.deleteBtn)
        main.addWidget(left, 0, Qt.AlignmentFlag.AlignTop)

        # ---- 右：条件 + 结果
        right = QVBoxLayout()
        right.setSpacing(T.SP_MD)
        main.addLayout(right, 1)
        cond = Card(self)
        cond.body.addWidget(SectionHeader(tr("筛选条件"), tr("条件可混合行情 / 技术 / 合约；得分 = 命中条件权重占比"), cond))
        top = QHBoxLayout()
        top.setSpacing(T.SP_SM)
        self.exBox = ComboBox(cond)
        self.exBox.addItems([e.upper() for e in EXCHANGES])
        self.marketBox = ComboBox(cond)
        for k, t in MARKETS:
            self.marketBox.addItem(t, userData=k)
        self.logicBox = ComboBox(cond)
        for k, t in LOGICS:
            self.logicBox.addItem(t, userData=k)
        self.qvolEdit = LineEdit(cond)
        self.qvolEdit.setValidator(QDoubleValidator(0, 1e15, 0, self))
        self.qvolEdit.setFixedWidth(120)
        self.qvolEdit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.qvolEdit.setToolTip(tr("24h 成交额低于该值的币不参与筛选（USDT）"))
        for lab, w in ((tr("交易所"), self.exBox), (tr("市场"), self.marketBox), (tr("逻辑"), self.logicBox), (tr("最低成交额(USDT)"), self.qvolEdit)):
            cap = QLabel(lab, cond)
            cap.setStyleSheet(label_qss("caption_sub"))
            top.addWidget(cap)
            top.addWidget(w)
        top.addStretch(1)
        cond.body.addLayout(top)
        self.rowsLay = QVBoxLayout()
        self.rowsLay.setSpacing(T.SP_SM)
        cond.body.addLayout(self.rowsLay)
        act = QHBoxLayout()
        act.setSpacing(T.SP_SM)
        self.addBtn = PushButton(FIF.ADD, tr("添加条件"), cond)
        self.addBtn.clicked.connect(lambda: self.add_row())
        self.runBtn = PrimaryPushButton(FIF.SEARCH, tr("开始筛选"), cond)
        self.runBtn.clicked.connect(self.run)
        self.nameEdit = LineEdit(cond)
        self.nameEdit.setPlaceholderText(tr("方案名称"))
        self.nameEdit.setFixedWidth(160)
        self.saveBtn = PushButton(tr("另存为我的方案"), cond)
        self.saveBtn.clicked.connect(self.save_scheme)
        for w in (self.addBtn, self.runBtn):
            act.addWidget(w)
        act.addStretch(1)
        act.addWidget(self.nameEdit)
        act.addWidget(self.saveBtn)
        cond.body.addLayout(act)
        self.progress = ProgressBar(cond)
        self.progress.setFixedHeight(4)
        self.progress.setRange(0, 100)
        self.progress.hide()
        self.status = QLabel(tr("选择左侧方案或自行添加条件后点击“开始筛选”"), cond)
        cond.body.addWidget(self.progress)
        cond.body.addWidget(self.status)
        right.addWidget(cond)

        self.table = _make_table()
        self.panel = TableCard(self.table, tr("还没有筛选结果"), tr("选择方案并点击“开始筛选”"), self)
        self.panel.setFixedHeight(RESULT_H)
        from PySide6.QtWidgets import QHeaderView
        hv = self.table.horizontalHeader()
        for c, w in enumerate((110, 110, 100, 120, 64, 0, 150)):
            if w:
                hv.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
                self.table.setColumnWidth(c, w)
        hv.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        for c, name in enumerate(HEADERS):
            it = self.table.horizontalHeaderItem(c)
            it.setTextAlignment(RIGHT if c in (1, 2, 3, 4) else LEFT)
        self.table.cellDoubleClicked.connect(lambda r, c: self._open_row(r))
        res_head = QHBoxLayout()
        self.resultTitle = QLabel(tr("筛选结果"), self)
        self.watchBtn = PushButton(FIF.HEART, tr("加自选"), self)
        self.watchBtn.clicked.connect(self.add_watchlist)
        self.alertBtn = PushButton(FIF.RINGER, tr("批量预警（现价±5%）"), self)
        self.alertBtn.clicked.connect(self.batch_alerts)
        res_head.addWidget(self.resultTitle)
        res_head.addStretch(1)
        res_head.addWidget(self.watchBtn)
        res_head.addWidget(self.alertBtn)
        right.addLayout(res_head)
        right.addWidget(self.panel)
        right.addWidget(self._build_scan_card())
        right.addWidget(self._build_backtest_card())
        right.addStretch(1)
        self.scanTimer = QTimer(self)
        self.scanTimer.timeout.connect(self._on_scan_timer)
        self._restore_scan()
        self._style()
        from ..theme.components import _on_theme
        _on_theme(self, lambda *_: self._style())
        self.reload_schemes()
        self.schemeList.setCurrentRow(1)

    # ---- 定时扫描 ----
    def _build_scan_card(self) -> Card:
        c = Card(self)
        c.body.addWidget(SectionHeader(tr("定时扫描"), tr("按当前条件定时筛选，新入选的币经通知中心推送；同一币 24 小时内不重复提醒（需保持应用运行）"), c))
        row = QHBoxLayout()
        row.setSpacing(T.SP_SM)
        self.scanSwitch = SwitchButton(c)
        self.scanSwitch.setOnText(tr("已开启"))
        self.scanSwitch.setOffText(tr("已关闭"))
        self.scanSwitch.checkedChanged.connect(self._on_scan_toggle)
        self.scanIntervalBox = ComboBox(c)
        for m, t in N.INTERVALS.items():
            self.scanIntervalBox.addItem(t, userData=m)
        self.scanIntervalBox.currentIndexChanged.connect(lambda _: self._on_scan_interval())
        self.scanNowBtn = PushButton(FIF.SYNC, tr("立即扫描一次"), c)
        self.scanNowBtn.clicked.connect(self.scan_now)
        self.scanStatus = QLabel("", c)
        row.addWidget(self.scanSwitch)
        row.addWidget(self.scanIntervalBox)
        row.addWidget(self.scanNowBtn)
        row.addSpacing(T.SP_SM)
        row.addWidget(self.scanStatus, 1)
        c.body.addLayout(row)
        self.scanCard = c
        return c

    def _restore_scan(self):
        cfg_ = self.scanStore.config
        self.scanIntervalBox.blockSignals(True)
        self.scanIntervalBox.setCurrentIndex(max(0, self.scanIntervalBox.findData(cfg_.interval_min)))
        self.scanIntervalBox.blockSignals(False)
        self.scanSwitch.blockSignals(True)
        self.scanSwitch.setChecked(bool(cfg_.enabled and cfg_.scheme))
        self.scanSwitch.blockSignals(False)
        self._refresh_scan_status()
        if cfg_.enabled and cfg_.scheme:
            self.scanTimer.start(cfg_.interval_min * 60000)

    def _scan_scheme(self) -> S.Scheme:
        """扫描方案快照：id 由方案 id + 条件内容哈希组成，条件一改去重状态自然独立。"""
        import hashlib, json
        s = self.current_scheme()
        base = self.scheme.id if self.scheme else "tmp"
        h = hashlib.md5(json.dumps(s.to_dict(), sort_keys=True, default=str).encode()).hexdigest()[:6]
        s.id = f"{base}-{h}"
        return s

    def _on_scan_toggle(self, on: bool):
        if on:
            try:
                sc = self._scan_scheme()
            except ValueError as e:
                self.scanSwitch.setChecked(False)
                InfoBar.warning("条件无效", str(e), parent=self.window())
                return
            if not sc.conditions:
                self.scanSwitch.setChecked(False)
                InfoBar.warning("没有条件", "请至少添加一个条件", parent=self.window())
                return
            self.scanStore.save_config(True, self.scanIntervalBox.currentData(), sc)
            self.scanTimer.start(self.scanIntervalBox.currentData() * 60000)
        else:
            self.scanStore.save_config(False)
            self.scanTimer.stop()
        self._refresh_scan_status()

    def _on_scan_interval(self):
        m = self.scanIntervalBox.currentData()
        self.scanStore.save_config(interval_min=m)
        if self.scanTimer.isActive():
            self.scanTimer.start(m * 60000)
        self._refresh_scan_status()

    def _refresh_scan_status(self, extra: str = ""):
        c = self.scanStore.config
        sc = c.scheme_obj()
        if c.enabled and sc:
            txt = tr('扫描方案：{v0}（{v1}，{v2}）', v0=sc.name, v1=sc.exchange.upper(), v2=N.INTERVALS[c.interval_min])
        else:
            txt = tr("未开启。开启后以当前条件为扫描方案")
        self.scanStatus.setText(txt + (f" · {extra}" if extra else ""))
        self.scanStatus.setStyleSheet(label_qss("caption_sub"))

    def _on_scan_timer(self):
        try:
            asyncio.ensure_future(self.scan_once())
        except RuntimeError:
            pass

    def scan_now(self):
        if not self.scanStore.config.scheme:
            try:
                asyncio.ensure_future(self.scan_once(self._scan_scheme()))
            except RuntimeError:
                pass
            return
        self._on_scan_timer()

    async def scan_once(self, scheme: S.Scheme | None = None) -> list[S.Hit]:
        """扫描一次并推送新入选的币；返回本次推送的币。失败只更新状态，不抛出。"""
        sc = scheme or self.scanStore.config.scheme_obj()
        if sc is None or self._running:
            return []
        try:
            prov = self.provider_factory(sc)
            tickers = await prov.tickers()
            hits = await S.run_screen(sc, tickers, prov.candles,
                                      prov.contract if any(S.field_kind(c.field) == "contract" for c in sc.conditions) else None,
                                      cache=self.cache)
        except Exception as e:  # noqa: BLE001
            self._refresh_scan_status(tr('{v0:%H:%M} 扫描失败：{v1}', v0=datetime.now(), v1=type(e).__name__))
            return []
        new = self.scanStore.diff_new(sc.id, hits)
        self.lastScanNew = new
        if new:
            title, body = N.format_message(sc, new)
            try:
                self.notifier(title, body)
            except Exception:  # noqa: BLE001 推送失败不影响扫描
                pass
        self._refresh_scan_status(tr('{v0:%H:%M} 扫描完成：入选 {v1} 个，新入选 {v2} 个', v0=datetime.now(), v1=len(hits), v2=len(new)))
        return new

    # ---- 方案回看 ----
    def _build_backtest_card(self) -> Card:
        c = Card(self)
        c.body.addWidget(SectionHeader(tr("方案回看"), tr("把当前方案放到历史日线上逐日回放，统计入选后 1/3/7 天的平均涨跌与胜率"), c))
        row = QHBoxLayout()
        row.setSpacing(T.SP_SM)
        self.btUniverse = ComboBox(c)
        for n in (20, 30, 50):
            self.btUniverse.addItem(tr('成交额前 {v0} 个币', v0=n), userData=n)
        self.btUniverse.setCurrentIndex(1)
        self.btDays = ComboBox(c)
        for d in (90, 180, 270):
            self.btDays.addItem(tr('回放近 {v0} 天', v0=d), userData=d)
        self.btDays.setCurrentIndex(1)
        self.btBtn = PrimaryPushButton(FIF.HISTORY, tr("回看当前方案"), c)
        self.btBtn.clicked.connect(self.backtest)
        row.addWidget(self.btUniverse)
        row.addWidget(self.btDays)
        row.addWidget(self.btBtn)
        row.addStretch(1)
        c.body.addLayout(row)
        from qfluentwidgets import TableWidget
        from ..theme import style_table
        self.btTable = TableWidget(c)
        heads = [tr("持有天数"), tr("样本数"), tr("平均涨跌"), tr("中位数"), tr("胜率"), tr("同期基准")]
        self.btTable.setColumnCount(len(heads))
        self.btTable.setHorizontalHeaderLabels(heads)
        self.btTable.setRowCount(len(B.HORIZONS))
        style_table(self.btTable, stretch=True)
        self.btTable.setFrameShape(QFrame.Shape.NoFrame)
        self.btTable.setFixedHeight((len(B.HORIZONS) + 1) * T.ROW_H + 4)
        for col in range(1, len(heads)):
            self.btTable.horizontalHeaderItem(col).setTextAlignment(RIGHT)
        c.body.addWidget(self.btTable)
        self.btStatus = QLabel(B.NOTE + tr("。点击“回看当前方案”开始。"), c)
        self.btStatus.setWordWrap(True)
        self.btStatus.setStyleSheet(label_qss("caption_sub"))
        c.body.addWidget(self.btStatus)
        self.btCard = c
        return c

    def backtest(self):
        try:
            asyncio.ensure_future(self.backtest_async())
        except RuntimeError:
            pass

    async def backtest_async(self) -> B.BacktestResult | None:
        try:
            sc = self.current_scheme()
        except ValueError as e:
            InfoBar.warning("条件无效", str(e), parent=self.window())
            return None
        if not sc.conditions:
            InfoBar.warning("没有条件", "请至少添加一个条件", parent=self.window())
            return None
        self.btBtn.setEnabled(False)
        self.btStatus.setText(tr("正在获取日线并回放…"))
        res = None
        try:
            prov = self.provider_factory(sc)
            tickers = await prov.tickers()
            res = await B.run_backtest(sc, tickers, prov.candles, self.btUniverse.currentData(), self.btDays.currentData(),
                                       progress=lambda d, t, s: self.btStatus.setText(tr('获取日线 {v0}/{v1} · {v2}', v0=d, v1=t, v2=s)))
        except Exception as e:  # noqa: BLE001
            self.btStatus.setText(tr('回看失败：{v0}: {v1}', v0=type(e).__name__, v1=str(e)[:100]))
        finally:
            try:
                self.btBtn.setEnabled(True)
            except RuntimeError:
                pass
        if res is not None:
            self.set_backtest(res)
        return res

    def set_backtest(self, res: B.BacktestResult):
        self.btResult = res
        up, down = updown_colors()

        def pct(v, color=True):
            return "--" if v is None else f"{v:+.2f}%"
        for r, h in enumerate(B.HORIZONS):
            st, base = res.stats.get(h, {}), res.baseline.get(h)
            vals = [tr('{v0} 天', v0=h), str(st.get("n", 0)), pct(st.get("avg")), pct(st.get("median")),
                    "--" if st.get("win") is None else f"{st['win']:.1f}%", pct(base)]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setTextAlignment(LEFT if c == 0 else RIGHT)
                if c:
                    it.setFont(mono_font(T.FS_BODY))
                if c in (2, 3) and v not in ("--",):
                    it.setForeground(QBrush(QColor(up if v.startswith("+") else down)))
                self.btTable.setItem(r, c, it)
        msg = tr('回放 {v0} 个币 · 近 {v1} 天 · 共 {v2} 次新入选信号。', v0=res.symbols, v1=res.days, v2=res.signals)
        if res.dropped:
            msg += tr(' 已忽略无历史数据的合约条件：{v0}。', v0='；'.join(res.dropped))
        if res.signals == 0:
            msg += tr(" 区间内没有信号，可放宽条件。")
        self.btStatus.setText(msg + " " + res.note + "。")

    # ---- 样式 ----
    def _style(self):
        self.sub.setStyleSheet(label_qss("caption_sub"))
        self.status.setStyleSheet(label_qss("caption_sub"))
        self.resultTitle.setStyleSheet(label_qss("subtitle"))

    # ---- 方案 ----
    def reload_schemes(self, select: str | None = None):
        self.schemeList.blockSignals(True)
        self.schemeList.clear()
        self._items: list[S.Scheme | None] = []
        for title, items in ((tr("预设方案"), S.PRESETS), (tr("我的方案"), self.store.custom)):
            hdr = QListWidgetItem(f"— {title} —")
            hdr.setFlags(Qt.ItemFlag.NoItemFlags)
            self.schemeList.addItem(hdr)
            self._items.append(None)
            for s in items:
                it = QListWidgetItem(s.name)
                it.setToolTip(s.desc or "；".join(c.label() for c in s.conditions))
                self.schemeList.addItem(it)
                self._items.append(s)
        self.schemeList.blockSignals(False)
        if select:
            for i, s in enumerate(self._items):
                if s is not None and s.id == select:
                    self.schemeList.setCurrentRow(i)
                    return

    def _on_pick(self, row: int):
        if 0 <= row < len(self._items) and self._items[row] is not None:
            self.load_scheme(self._items[row])

    def load_scheme(self, s: S.Scheme):
        self.scheme = s
        self.exBox.setCurrentText(s.exchange.upper())
        self.marketBox.setCurrentIndex(max(0, self.marketBox.findData(s.market)))
        self.logicBox.setCurrentIndex(max(0, self.logicBox.findData(s.logic)))
        self.qvolEdit.setText(f"{s.min_qvol:.0f}")
        self.nameEdit.setText("" if s.builtin else s.name)
        while self.rows:
            self._remove_row(self.rows[0], keep_one=False)
        for c in s.conditions:
            self.add_row(c)
        self.deleteBtn.setEnabled(not s.builtin)

    def add_row(self, cond: S.Condition | None = None) -> ConditionRow:
        r = ConditionRow(cond, self)
        r.removed.connect(self._remove_row)
        self.rows.append(r)
        self.rowsLay.addWidget(r)
        return r

    def _remove_row(self, r: ConditionRow, keep_one: bool = True):
        if r in self.rows:
            self.rows.remove(r)
            self.rowsLay.removeWidget(r)
            r.setParent(None)
            r.deleteLater()

    def current_scheme(self) -> S.Scheme:
        """由界面状态组装方案；条件数值无效抛 ValueError。"""
        conds = [r.condition() for r in self.rows]
        try:
            qv = float(self.qvolEdit.text() or 0)
        except ValueError:
            qv = 0.0
        base = self.scheme
        return S.Scheme(name=self.nameEdit.text().strip() or (base.name if base else tr("临时方案")), conditions=conds,
                        logic=self.logicBox.currentData(), exchange=self.exBox.currentText().lower(),
                        market=self.marketBox.currentData(), min_qvol=qv,
                        desc=base.desc if base and not base.builtin else "")

    def save_scheme(self):
        name = self.nameEdit.text().strip()
        if not name:
            InfoBar.warning("请输入方案名称", "在“方案名称”框填写后再保存", parent=self.window())
            return
        try:
            s = self.current_scheme()
        except ValueError as e:
            InfoBar.warning("条件无效", str(e), parent=self.window())
            return
        if not s.conditions:
            InfoBar.warning("没有条件", "请至少添加一个条件", parent=self.window())
            return
        if base := self.scheme:
            if not base.builtin and base.name == name:
                s.id = base.id
        saved = self.store.upsert(s)
        self.reload_schemes(select=saved.id)
        InfoBar.success(tr("已保存"), tr('方案「{v0}」已保存到我的方案', v0=name), parent=self.window())

    def delete_scheme(self):
        if self.scheme is None or self.scheme.builtin:
            return
        sid = self.scheme.id
        self.store.remove(sid)
        self.scheme = None
        self.reload_schemes()
        self.schemeList.setCurrentRow(1)

    # ---- 运行 ----
    def _default_provider(self, scheme: S.Scheme):
        if demo_enabled():
            return DemoProvider(scheme.exchange, scheme.market)
        return LiveProvider(scheme.exchange, scheme.market, cfg.proxy_url())

    def run(self):
        if self._running:
            return
        try:
            asyncio.ensure_future(self.run_async())
        except RuntimeError:                      # 无事件循环（测试里直接 await run_async）
            pass

    async def run_async(self) -> list[S.Hit]:
        try:
            scheme = self.current_scheme()
        except ValueError as e:
            InfoBar.warning("条件无效", str(e), parent=self.window())
            return []
        if not scheme.conditions:
            InfoBar.warning("没有条件", "请至少添加一个条件", parent=self.window())
            return []
        self._running = True
        self.runBtn.setEnabled(False)
        self.progress.setValue(0)
        self.progress.show()
        self.status.setText(tr("正在获取行情…"))
        hits: list[S.Hit] = []
        try:
            prov = self.provider_factory(scheme)
            tickers = await prov.tickers()
            self.status.setText(tr('已获取 {v0} 个行情，开始筛选…', v0=len(tickers)))

            def prog(done, total, sym):
                self.progress.setValue(int(done / max(total, 1) * 100))
                self.status.setText(tr('筛选中 {v0}/{v1} · {v2}', v0=done, v1=total, v2=sym))
            hits = await S.run_screen(scheme, tickers, prov.candles,
                                      prov.contract if any(S.field_kind(c.field) == "contract" for c in scheme.conditions) else None,
                                      progress=prog, cache=self.cache)
            self.status.setText(tr('完成：{v0} 个币入选（{v1:%H:%M:%S}）· 数据来自 {v2} 公开接口', v0=len(hits), v1=datetime.now(), v2=scheme.exchange.upper()))
        except Exception as e:  # noqa: BLE001
            self.status.setText(tr('筛选失败：{v0}: {v1}', v0=type(e).__name__, v1=str(e)[:100]))
            InfoBar.error("筛选失败", f"{type(e).__name__}: {str(e)[:100]}", parent=self.window())
        finally:
            self._running = False
            try:
                self.runBtn.setEnabled(True)
                self.progress.hide()
            except RuntimeError:
                pass
        self.set_results(hits, scheme)
        return hits

    # ---- 结果 ----
    def set_results(self, hits: list[S.Hit], scheme: S.Scheme | None = None):
        self.hits = hits
        self._result_scheme = scheme or self.current_scheme()
        up, down = updown_colors()
        t = self.table
        t.setRowCount(len(hits))
        for i, h in enumerate(hits):
            sym = h.symbol.replace("/SWAP", "")
            vals = [sym.replace("/USDT", "") + (tr(" 永续") if h.market == "swap" else ""), fmt_price(h.price), fmt_pct(h.change24),
                    fmt_usd(h.qvol), f"{h.score:.0f}", "；".join(h.hits) or "—", ""]
            for c, val in enumerate(vals):
                it = QTableWidgetItem(val)
                it.setData(Qt.ItemDataRole.UserRole, h.symbol)
                it.setTextAlignment(RIGHT if c in (1, 2, 3, 4) else LEFT)
                if c in (1, 2, 3, 4):
                    it.setFont(mono_font(T.FS_BODY))
                if c == 2:
                    it.setForeground(QBrush(QColor(up if h.change24 >= 0 else down)))
                if c == 5:
                    it.setToolTip("\n".join(h.hits))
                t.setItem(i, c, it)
            t.setCellWidget(i, 6, MiniSpark(h.spark, t))
        self.panel.update_state()
        self.resultTitle.setText(tr('筛选结果 · {v0} 个', v0=len(hits)))

    def _open_row(self, row: int):
        if 0 <= row < len(self.hits):
            h = self.hits[row]
            self.symbolActivated.emit(self._result_scheme.exchange, h.symbol.replace("/SWAP", ""), h.market)

    def selected_hits(self) -> list[S.Hit]:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return [self.hits[r] for r in rows if r < len(self.hits)]

    def add_watchlist(self) -> int:
        sel = self.selected_hits() or self.hits
        if not sel:
            InfoBar.info("没有可添加的币种", "请先筛选", parent=self.window())
            return 0
        wl, n = shared_watchlist(), 0
        for h in sel:
            if not wl.has(self._result_scheme.exchange, h.symbol, h.market):
                wl.add(Watchlist.key(self._result_scheme.exchange, h.symbol, h.market))
                n += 1
        InfoBar.success(tr("已加入自选"), tr('新增 {v0} 个（已选 {v1} 个）', v0=n, v1=len(sel)), parent=self.window())
        return n

    def batch_alerts(self) -> list[tuple[str, str, float]]:
        sel = self.selected_hits() or self.hits
        if not sel:
            InfoBar.info("没有可设置的币种", "请先筛选", parent=self.window())
            return []
        ex = self._result_scheme.exchange
        req = [(ex, h.symbol.replace("/SWAP", ""), h.price) for h in sel]
        self.alertsRequested.emit(req)
        InfoBar.success(tr("已创建预警"), tr('{v0} 个币种各设置了上破 +5% / 下破 -5% 预警', v0=len(req)), parent=self.window())
        return req


def _default_notifier(title: str, content: str):
    from ...core.notify_center import send_notification
    send_notification(title, content, "info")     # 不带 event 过滤：用户开启扫描即视为愿意接收


def _make_table():
    from qfluentwidgets import TableWidget
    t = TableWidget()
    t.setColumnCount(len(HEADERS))
    t.setHorizontalHeaderLabels(HEADERS)
    t.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    t.setFrameShape(QFrame.Shape.NoFrame)
    t.setCursor(Qt.CursorShape.PointingHandCursor)
    return t
