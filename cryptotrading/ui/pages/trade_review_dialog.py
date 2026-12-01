# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F24c：单笔复盘窗口——K 线（B/S 三角）+ 成交明细 + 复盘表单（自动保存、上一笔/下一笔）。"""
from __future__ import annotations
from ...i18n import tr

from dataclasses import dataclass
from datetime import datetime

import pyqtgraph as pg
import asyncio
import threading

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPlainTextEdit,
                               QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QDoubleSpinBox,
                               QSpinBox)
from qfluentwidgets import ComboBox, PushButton, PrimaryPushButton, TableWidget

from ...config.paths import demo_enabled
from ...core import journal as J
from ...core import journal_review as R
from ...core.datahub import PERIOD_MS, demo_candles
from .. import signal_markers as SM
from ..themed_dialog import ThemedDialog
from ..theme import Card, SectionHeader, label_qss, palette
from ..theme import tokens as T


@dataclass
class _Ev:
    index: int
    kind: str
    price: float = 0.0
    qty: float = 0.0
    ts: int = 0


def events_for(trade: J.Trade, candles) -> list[_Ev]:
    """成交 → 标记事件：开多/加多/平空 = 买(▲B)，开空/加空/平多 = 卖(▼S)。"""
    out = []
    if not candles:
        return out
    ts0 = [c.ts for c in candles]
    for f in trade.fills:
        idx = max(0, min(len(candles) - 1, sum(1 for t in ts0 if t <= f.ts) - 1))
        out.append(_Ev(idx, "open_long" if f.side == "buy" else "open_short", f.price, f.qty, f.ts))
    return out


class _Chips(QWidget):
    """多选标签（可勾选）。"""

    def __init__(self, items, on_change, parent=None):
        super().__init__(parent)
        self.on_change = on_change
        self.lay = QGridLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.boxes: dict[str, QCheckBox] = {}
        self.set_items(items)

    def set_items(self, items):
        sel = self.value() if self.boxes else []
        for b in self.boxes.values():
            b.deleteLater()
        self.boxes = {}
        for i, t in enumerate(items):
            b = QCheckBox(t, self)
            b.setChecked(t in sel)
            b.toggled.connect(lambda *_: self.on_change())
            self.lay.addWidget(b, i // 4, i % 4)
            self.boxes[t] = b

    def value(self):
        return [t for t, b in self.boxes.items() if b.isChecked()]

    def set_value(self, vals):
        for t, b in self.boxes.items():
            b.blockSignals(True)
            b.setChecked(t in vals)
            b.blockSignals(False)


class TradeReviewDialog(ThemedDialog):
    candlesReady = Signal(int, object, str)   # 请求序号, K 线, 错误

    def __init__(self, journal: J.Journal, trades: list[J.Trade], index: int = 0, demo: bool | None = None,
                 parent=None):
        super().__init__(tr("单笔复盘"), parent, "tradeReviewDialog")
        self.resize(1180, 760)
        self._req = 0
        self._cs: list = []
        self._cs_err = ""
        self._loading_cs = False
        self.candlesReady.connect(self._on_candles)
        self.journal, self.trades, self.i = journal, trades, index
        self.demo = demo_enabled() if demo is None else demo
        self._loading = False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(600)
        self.timer.timeout.connect(self.save)

        root = self.bodyLayout
        root.setContentsMargins(T.SP_LG, T.SP_LG, T.SP_LG, T.SP_LG)
        root.setSpacing(T.SP_MD)
        top = QHBoxLayout()
        self.title = QLabel(self)
        self.title.setStyleSheet(label_qss("title"))
        self.prevBtn = PushButton(tr("◀ 上一笔"), self)
        self.nextBtn = PushButton(tr("下一笔 ▶"), self)
        self.doneBtn = PrimaryPushButton(tr("标记已复盘"), self)
        self.prevBtn.clicked.connect(lambda: self.go(-1))
        self.nextBtn.clicked.connect(lambda: self.go(1))
        self.doneBtn.clicked.connect(self.mark_done)
        for w in (self.title,):
            top.addWidget(w)
        top.addStretch(1)
        for w in (self.prevBtn, self.nextBtn, self.doneBtn):
            top.addWidget(w)
        root.addLayout(top)
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, activated=lambda: self.go(-1))
        QShortcut(QKeySequence(Qt.Key.Key_Right), self, activated=lambda: self.go(1))

        body = QHBoxLayout()
        body.setSpacing(T.SP_MD)
        root.addLayout(body, 1)
        left = QVBoxLayout()
        body.addLayout(left, 3)
        chartCard = Card(self)
        cl = chartCard.body
        self.periodLabel = QLabel(self)
        self.periodLabel.setStyleSheet(label_qss("caption_sub"))
        cl.addWidget(self.periodLabel)
        self.plot = pg.PlotWidget()
        self.plot.showGrid(x=True, y=True, alpha=0.15)
        cl.addWidget(self.plot, 1)
        left.addWidget(chartCard, 3)
        self.fillTable = TableWidget(self)
        self.fillTable.setColumnCount(5)
        self.fillTable.setHorizontalHeaderLabels([tr("时间"), tr("方向"), tr("数量"), tr("价格"), tr("手续费")])
        self.fillTable.horizontalHeader().setStretchLastSection(True)
        self.fillTable.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        from ..theme.table import style_table
        style_table(self.fillTable, radius=8)
        self.fillTable.verticalHeader().setVisible(False)
        from PySide6.QtWidgets import QHeaderView
        self.fillTable.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        left.addWidget(self.fillTable, 1)
        self.fillSummary = QLabel(self)
        self.fillSummary.setStyleSheet(label_qss("caption_sub"))
        self.fillSummary.setWordWrap(True)
        left.addWidget(self.fillSummary)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea{background:transparent;}")
        form = QWidget()
        form.setObjectName('reviewForm')
        form.setStyleSheet('QWidget#reviewForm{background:transparent;}')
        scroll.setWidget(form)
        body.addWidget(scroll, 2)
        f = QVBoxLayout(form)
        f.setSpacing(T.SP_SM)
        f.addWidget(SectionHeader(tr("开仓理由"), "", form))
        self.reasons = _Chips(R.REASON_TAGS, self.touch, form)
        f.addWidget(self.reasons)
        f.addWidget(SectionHeader(tr("交易计划"), "", form))
        g = QGridLayout()
        self.spins = {}
        for n, (k, name) in enumerate((("plan_entry", tr("计划入场")), ("plan_stop", tr("止损")), ("plan_take", tr("止盈")),
                                       ("plan_size", tr("仓位")))):
            sp = QDoubleSpinBox(form)
            sp.setDecimals(4)
            sp.setRange(0, 1e9)
            sp.valueChanged.connect(self.touch)
            self.spins[k] = sp
            g.addWidget(QLabel(name, form), n // 2, (n % 2) * 2)
            g.addWidget(sp, n // 2, (n % 2) * 2 + 1)
        f.addLayout(g)
        self.followBox = ComboBox(form)
        self.followBox.addItems([tr("是否按计划：未填"), tr("是否按计划：是"), tr("是否按计划：否")])
        self.followBox.currentIndexChanged.connect(self.touch)
        f.addWidget(self.followBox)
        sc = QHBoxLayout()
        self.execScore, self.resScore = QSpinBox(form), QSpinBox(form)
        for sp, n in ((self.execScore, tr("执行评分")), (self.resScore, tr("结果评分"))):
            sp.setRange(0, 5)
            sp.valueChanged.connect(self.touch)
            sc.addWidget(QLabel(n + "(1-5)", form))
            sc.addWidget(sp)
        f.addLayout(sc)
        f.addWidget(SectionHeader(tr("情绪"), "", form))
        self.emotions = _Chips(R.EMOTION_TAGS, self.touch, form)
        f.addWidget(self.emotions)
        f.addWidget(SectionHeader(tr("错误清单"), "", form))
        self.errors = _Chips(R.custom_errors(journal), self.touch, form)
        f.addWidget(self.errors)
        self.envBox = ComboBox(form)
        self.envBox.addItems([e or tr("市场环境：未选") for e in R.ENVIRONMENTS])
        self.envBox.currentIndexChanged.connect(self.touch)
        f.addWidget(self.envBox)
        f.addWidget(SectionHeader(tr("心得"), "", form))
        self.notes = QPlainTextEdit(form)
        self.notes.setMinimumHeight(110)
        self.notes.textChanged.connect(self.touch)
        f.addWidget(self.notes)
        self.status = QLabel("", form)
        self.status.setStyleSheet(label_qss("caption_sub"))
        f.addWidget(self.status)
        f.addStretch(1)
        self.load(index)

    # ---- 数据 ----
    @property
    def trade(self) -> J.Trade:
        return self.trades[self.i]

    def go(self, d: int):
        self.save()
        j = self.i + d
        if 0 <= j < len(self.trades):
            self.load(j)

    def touch(self, *_):
        if not self._loading:
            self.status.setText(tr("编辑中…"))
            self.timer.start()

    def current_note(self) -> R.ReviewNote:
        return R.ReviewNote(
            reasons=self.reasons.value(), plan_entry=self.spins["plan_entry"].value(),
            plan_stop=self.spins["plan_stop"].value(), plan_take=self.spins["plan_take"].value(),
            plan_size=self.spins["plan_size"].value(), followed_plan=self.followBox.currentIndex() - 1 if
            self.followBox.currentIndex() != 2 else 0, exec_score=self.execScore.value(),
            result_score=self.resScore.value(), emotions=self.emotions.value(), errors=self.errors.value(),
            env=R.ENVIRONMENTS[self.envBox.currentIndex()], notes=self.notes.toPlainText())

    def save(self):
        self.timer.stop()
        if self._loading or not self.trades:
            return
        note = self.current_note()
        if note.is_empty() and not R.load_note(self.journal, self.trade.key).notes:
            return
        R.save_note(self.journal, self.trade.key, note)
        self.journal.set_review(self.trade.key, None, note.errors + note.reasons)
        self.status.setText(tr("已自动保存"))

    def mark_done(self):
        self.save()
        self.journal.set_review(self.trade.key, True)
        self.status.setText(tr("已标记为已复盘"))

    def load(self, i: int):
        self._loading = True
        self.i = i
        t = self.trade
        n = R.load_note(self.journal, t.key)
        self.reasons.set_value(n.reasons)
        for k, sp in self.spins.items():
            sp.setValue(getattr(n, k))
        self.followBox.setCurrentIndex({-1: 0, 1: 1, 0: 2}[n.followed_plan])
        self.execScore.setValue(n.exec_score)
        self.resScore.setValue(n.result_score)
        self.emotions.set_value(n.emotions)
        self.errors.set_value(n.errors)
        self.envBox.setCurrentIndex(R.ENVIRONMENTS.index(n.env) if n.env in R.ENVIRONMENTS else 0)
        self.notes.setPlainText(n.notes)
        self._loading = False
        d = tr("多") if t.direction == "long" else tr("空")
        self.title.setText(tr("{s}  {d}  净盈亏 {v:+.2f}   ({i}/{n})", s=t.symbol, d=d, v=t.net_pnl, i=i + 1, n=len(self.trades)))
        self.prevBtn.setEnabled(i > 0)
        self.nextBtn.setEnabled(i < len(self.trades) - 1)
        self.status.setText("")
        self.candles()
        if not self.demo:
            self.request_candles()
        self.draw_chart()
        self.fill_table()

    def candles(self):
        t = self.trade
        per = R.pick_period(t.duration_ms or PERIOD_MS["1h"])
        self.period = per
        if self.demo:
            end = (t.close_ts or t.open_ts) + 25 * PERIOD_MS[per]
            cs = demo_candles(t.symbol, per, 120, end_ts=end)
            ref = next((c for c in cs if c.ts >= t.open_ts), cs[-1]).close
            k = (t.entry_avg / ref) if ref and t.entry_avg else 1.0  # 演示数据：缩放到成交价附近
            return [type(c)(c.ts, c.open * k, c.high * k, c.low * k, c.close * k, c.volume) for c in cs]
        return self._cs

    def request_candles(self):
        """后台线程拉真实 K 线；切换交易时序号递增，旧请求的结果丢弃。"""
        self._req += 1
        req, t = self._req, self.trade
        self._cs, self._cs_err = [], ""
        self._loading_cs = True

        def work():
            try:
                from ...config import cfg
                from ...core.journal_candles import fetch_trade_candles
                from ...exchanges.base import create_adapter
                ad = create_adapter(t.exchange, cfg.proxy_url())
                sym = t.symbol if t.market == "swap" or "-" in t.symbol else t.symbol
                cs = asyncio.run(fetch_trade_candles(ad, sym, self.period, t.open_ts, t.close_ts))
                self.candlesReady.emit(req, cs, "")
            except Exception as e:  # noqa: BLE001
                self.candlesReady.emit(req, [], f"{type(e).__name__} {str(e)[:60]}")
        threading.Thread(target=work, daemon=True).start()

    def _on_candles(self, req: int, cs, err: str):
        if req != self._req:
            return
        self._loading_cs, self._cs, self._cs_err = False, list(cs), err
        self.draw_chart()

    def draw_chart(self):
        self.plot.clear()
        self.apply_dialog_theme()
        pal = palette()
        self.plot.setBackground(pal.card)
        for ax in ("left", "bottom"):
            self.plot.getAxis(ax).setPen(pg.mkPen(pal.border))
            self.plot.getAxis(ax).setTextPen(pg.mkPen(pal.text_sub))
        cs = self.candles()
        note = "" if cs else (tr("  · 加载中…") if self._loading_cs else tr("  · 暂无 K 线数据") + (': ' + self._cs_err if self._cs_err else ''))
        self.periodLabel.setText(tr("周期 {p}（按持仓时长自动选择）", p=self.period) + note)
        if not cs:
            return
        up, down = SM.BUY_COLOR, SM.SELL_COLOR
        for k, c in enumerate(cs):
            col = up if c.close >= c.open else down
            self.plot.addItem(pg.PlotDataItem([k, k], [c.low, c.high], pen=pg.mkPen(col, width=1)))
            self.plot.addItem(pg.BarGraphItem(x=[k], height=[abs(c.close - c.open) or c.close * 1e-5],
                                              y0=[min(c.open, c.close)], width=0.6, brush=col, pen=col))
        for it in SM.build_markers(events_for(self.trade, cs), cs):
            self.plot.addItem(it)
        for price, col in ((self.trade.entry_avg, "#f0b90b"), (self.trade.exit_avg, "#8a8f98")):
            if price:
                self.plot.addItem(pg.InfiniteLine(price, angle=0, pen=pg.mkPen(col, style=Qt.PenStyle.DashLine)))
        self.plot.autoRange()

    def fill_table(self):
        from ..theme.table import bulk_update
        fs = self.trade.fills
        sm = J.trade_summary(self.trade)
        self.fillSummary.setText(
            tr("开仓均价 {a:g} · 平仓均价 {b:g} · 最大持仓 {c:g} · ", a=sm['entry_avg'], b=sm['exit_avg'], c=sm['max_qty'])+
            tr("手续费 {a:g} · 资金费 {b:g}", a=sm['fee'], b=sm['funding'])
            + ("" if fs else tr("　｜　交易所只保留近 3 个月成交明细")))
        with bulk_update(self.fillTable):
            self.fillTable.setRowCount(len(fs))
            for r, f in enumerate(fs):
                vals = [datetime.fromtimestamp(f.ts / 1000).strftime("%m-%d %H:%M:%S"), tr("买入") if f.side == "buy" else tr("卖出"),
                        f"{f.qty:g}", f"{f.price:g}", f"{f.fee:g}"]
                for c, v in enumerate(vals):
                    self.fillTable.setItem(r, c, QTableWidgetItem(v))

    def done(self, r):
        self.save()
        super().done(r)
