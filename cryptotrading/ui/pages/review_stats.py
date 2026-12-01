# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""复盘统计面板（F24d）：分组统计表、权益曲线与回撤、评分散点、错误成本排行、计划执行率。"""
from __future__ import annotations
from ...i18n import tr

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QFrame, QHBoxLayout, QHeaderView, QTableWidgetItem, QVBoxLayout, QWidget
from qfluentwidgets import TableWidget

from ...core import journal_analytics as A
from ..theme import Card, PillTabs, SectionHeader, StatTile, TableCard, label_qss, mono_font, tokens as T, updown_colors
from ..theme.components import _on_theme
from ..theme.table import LEFT, RIGHT, align_headers

CENTER = Qt.AlignmentFlag.AlignCenter

GROUP_HEADERS = [tr("分组"), tr("笔数"), tr("胜率"), tr("盈亏比"), tr("期望值"), tr("总盈亏")]
ERR_HEADERS = [tr("错误"), tr("次数"), tr("亏损合计"), tr("平均盈亏")]


def _fmt(v: float) -> str:
    return f"{v:+,.2f}"


class ReviewStatsPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.trades, self.notes, self.reviews = [], {}, {}
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(T.SP_MD)

        # 分组统计
        gc = Card(self)
        gc.body.addWidget(SectionHeader(tr("分组统计"), tr("按维度看哪类交易赚钱、哪类最费钱"), gc))
        self.tabs = PillTabs(A.DIMENSIONS, gc)
        self.tabs.currentChanged.connect(lambda *_: self._fill_groups())
        row = QHBoxLayout(); row.addWidget(self.tabs); row.addStretch(1)
        gc.body.addLayout(row)
        self.groupTable = TableWidget(self)
        self.groupTable.setColumnCount(len(GROUP_HEADERS))
        self.groupTable.setHorizontalHeaderLabels(GROUP_HEADERS)
        self.groupPanel = TableCard(self.groupTable, tr("暂无已平仓交易"), tr("有交易后按维度汇总"), gc)
        self.groupPanel.setMinimumHeight(8 * T.ROW_H)
        self._hdr(self.groupTable, GROUP_HEADERS)
        gc.body.addWidget(self.groupPanel)
        v.addWidget(gc)

        # 计划执行 + 评分相关磁贴
        tl = QHBoxLayout(); tl.setSpacing(T.SP_MD)
        self.tiles = {k: StatTile(t, parent=self) for k, t in (
            ("rate", tr("计划执行率")), ("fpnl", tr("按计划 · 总盈亏")), ("bpnl", tr("违反计划 · 总盈亏")),
            ("ecorr", tr("执行评分与盈亏相关")), ("rcorr", tr("结果评分与盈亏相关")))}
        for t in self.tiles.values():
            tl.addWidget(t, 1)
        v.addLayout(tl)

        # 权益曲线 + 散点
        cl = QHBoxLayout(); cl.setSpacing(T.SP_MD)
        ec = Card(self)
        ec.body.addWidget(SectionHeader(tr("权益曲线与回撤"), tr("按平仓顺序累计净盈亏"), ec))
        self.eqPlot = self._plot()
        ec.body.addWidget(self.eqPlot)
        sc = Card(self)
        sc.body.addWidget(SectionHeader(tr("执行评分 vs 盈亏"), tr("横轴执行评分 1–5，纵轴单笔净盈亏"), sc))
        self.scPlot = self._plot()
        sc.body.addWidget(self.scPlot)
        cl.addWidget(ec, 3); cl.addWidget(sc, 2)
        v.addLayout(cl)

        # 错误成本
        er = Card(self)
        er.body.addWidget(SectionHeader(tr("错误成本排行"), tr("按亏损合计从大到小，先改最费钱的那个"), er))
        self.errTable = TableWidget(self)
        self.errTable.setColumnCount(len(ERR_HEADERS))
        self.errTable.setHorizontalHeaderLabels(ERR_HEADERS)
        self.errPanel = TableCard(self.errTable, tr("还没有记录错误"), tr("在单笔复盘里勾选错误清单后，这里会排出成本"), er)
        self.errPanel.setMinimumHeight(6 * T.ROW_H)
        self._hdr(self.errTable, ERR_HEADERS)
        er.body.addWidget(self.errPanel)
        v.addWidget(er)
        _on_theme(self, lambda *_: self._restyle())
        self._restyle()

    @staticmethod
    def _hdr(table, headers):
        table.setFrameShape(QFrame.Shape.NoFrame)
        table.verticalHeader().hide()
        hv = table.horizontalHeader()
        hv.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for c in range(len(headers)):
            it = table.horizontalHeaderItem(c)
            if it is not None:
                it.setTextAlignment(CENTER)
        table.horizontalHeader().setDefaultAlignment(CENTER)

    def _plot(self):
        w = pg.PlotWidget()
        w.setMinimumHeight(230)
        w.setMenuEnabled(False)
        w.showGrid(x=False, y=True, alpha=0.15)
        w.setMouseEnabled(False, False)
        return w

    def _restyle(self):
        p = T.palette()
        for w in (self.eqPlot, self.scPlot):
            w.setBackground(p.card)
            for ax in ("left", "bottom"):
                a = w.getAxis(ax)
                a.setPen(pg.mkPen(p.border)); a.setTextPen(pg.mkPen(p.text_sub))
        if self.trades:
            self._draw_charts()

    def set_data(self, trades, notes: dict, reviews: dict | None = None):
        self.trades, self.notes, self.reviews = [t for t in trades if t.closed], notes, reviews or {}
        self._fill_groups()
        pe = A.plan_execution(self.trades, self.notes)
        up, down = updown_colors()
        T_ = self.tiles
        judged = pe.followed + pe.broke
        T_["rate"].set_value(f"{pe.rate:.0f}%" if judged else "--", tr("按计划 {a} / 违反 {b} / 未填 {c}", a=pe.followed, b=pe.broke, c=pe.unknown))
        T_["fpnl"].set_value(_fmt(pe.followed_pnl) if pe.followed else "--", tr("胜率 {v:.0f}%", v=pe.followed_win) if pe.followed else "",
                             "up" if pe.followed_pnl > 0 else "down" if pe.followed_pnl < 0 else "neutral")
        T_["bpnl"].set_value(_fmt(pe.broke_pnl) if pe.broke else "--", tr("胜率 {v:.0f}%", v=pe.broke_win) if pe.broke else "",
                             "up" if pe.broke_pnl > 0 else "down" if pe.broke_pnl < 0 else "neutral")
        for key, fld in (("ecorr", "exec_score"), ("rcorr", "result_score")):
            pts = A.score_points(self.trades, self.notes, fld)
            c = A.score_correlation(pts)
            T_[key].set_value(f"{c:+.2f}" if c is not None else "--", tr("{n} 笔已评分", n=len(pts)) if pts else tr("评分不足 3 笔"))
        self._fill_errors()
        self._draw_charts()

    def _fill_groups(self):
        rows = A.group_stats(self.trades, self.tabs.current(), self.notes, self.reviews)
        up, down = updown_colors()
        t = self.groupTable
        t.setRowCount(len(rows))
        for r, g in enumerate(rows):
            vals = [g.name, str(g.count), f"{g.win_rate:.1f}%", f"{g.payoff:.2f}" if g.payoff else "--",
                    _fmt(g.expectancy), _fmt(g.total_pnl)]
            for c, s in enumerate(vals):
                it = QTableWidgetItem(s)
                it.setTextAlignment(CENTER)
                if c:
                    it.setFont(mono_font(T.FS_BODY))
                if c in (4, 5):
                    val = g.expectancy if c == 4 else g.total_pnl
                    if val:
                        it.setForeground(QBrush(QColor(up if val > 0 else down)))
                t.setItem(r, c, it)
        self.groupPanel.update_state()

    def _fill_errors(self):
        rows = A.error_costs(self.trades, self.notes)
        up, down = updown_colors()
        t = self.errTable
        t.setRowCount(len(rows))
        for r, e in enumerate(rows):
            for c, s in enumerate([e.name, str(e.count), _fmt(e.loss), _fmt(e.avg_pnl)]):
                it = QTableWidgetItem(s)
                it.setTextAlignment(CENTER)
                if c:
                    it.setFont(mono_font(T.FS_BODY))
                if c in (2, 3):
                    val = e.loss if c == 2 else e.avg_pnl
                    if val:
                        it.setForeground(QBrush(QColor(up if val > 0 else down)))
                t.setItem(r, c, it)
        self.errPanel.update_state()

    def _draw_charts(self):
        p = T.palette()
        up, down = updown_colors()
        ts, eq, dd = A.equity_curve(self.trades)
        w = self.eqPlot
        w.clear()
        if eq:
            x = list(range(1, len(eq) + 1))
            w.plot(x, eq, pen=pg.mkPen(p.accent, width=2))
            w.addLine(y=0, pen=pg.mkPen(p.border))
            fill = pg.PlotCurveItem(x, dd, pen=pg.mkPen(down, width=1))
            base = pg.PlotCurveItem(x, [0] * len(x))
            w.addItem(pg.FillBetweenItem(fill, base, brush=pg.mkBrush(QColor(down).darker(100).name() + "55")))
            w.addItem(fill)
            w.setLabel("bottom", tr("第 N 笔平仓"))
        s = self.scPlot
        s.clear()
        pts = A.score_points(self.trades, self.notes, "exec_score")
        if pts:
            import random
            rnd = random.Random(3)
            xs = [a + rnd.uniform(-0.18, 0.18) for a, _ in pts]
            s.addItem(pg.ScatterPlotItem(xs, [b for _, b in pts], size=8, pen=pg.mkPen(None),
                      brush=[pg.mkBrush(up if b > 0 else down) for _, b in pts]))
            s.addLine(y=0, pen=pg.mkPen(p.border))
            s.setXRange(0.4, 5.6)
            s.setLabel("bottom", tr("执行评分"))
