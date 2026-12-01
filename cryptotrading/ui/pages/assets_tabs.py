# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""资产页其余标签（F19d）：账户分布 / 盈亏日历 / 策略收益 / 流水 / 风控 / 日报。"""
from __future__ import annotations
from ...i18n import tr

import time
from datetime import date, datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QTableWidgetItem, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, ComboBox, DoubleSpinBox, InfoBar,
                            PushButton, TableWidget, ToolButton, FluentIcon as FIF, isDarkTheme)

from ...core import asset_tabs as T
from ...core.assets import convert
from ..charts import LineChart, PieChart
from .assets_table import pnl_colors
from ..widgets.pnl_calendar import PnlCalendar


def make_table(cols: list[str], parent=None) -> TableWidget:
    t = TableWidget(parent)
    t.setColumnCount(len(cols)); t.setHorizontalHeaderLabels(cols)
    t.verticalHeader().hide(); t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionMode(QAbstractItemView.NoSelection)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    t.setBorderVisible(False)
    return t


def fill_table(t: TableWidget, rows: list[list[str]], colors: dict | None = None):
    t.setRowCount(len(rows))
    for i, r in enumerate(rows):
        t.setRowHeight(i, 40)
        for j, v in enumerate(r):
            it = QTableWidgetItem(str(v))
            it.setTextAlignment(Qt.AlignVCenter | (Qt.AlignLeft if j == 0 else Qt.AlignRight))
            c = (colors or {}).get((i, j))
            if c:
                it.setForeground(QColor(c))
            t.setItem(i, j, it)


def signed_color(v: float) -> str:
    up, down = pnl_colors()
    return up if v >= 0 else down


class AccountsTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(12)
        self.pie = PieChart({"series": []}, self); self.pie.setFixedWidth(280)
        self.table = make_table([tr("账户"), tr("交易所"), tr("折合"), tr("占比")], self)
        h.addWidget(self.pie); h.addWidget(self.table, 1)
        self.rows: list[dict] = []

    def load(self, service, ids, money):
        self.rows = T.account_distribution(service, ids)
        self.pie.set_option({"series": [{"type": "pie", "radius": ["50%", "78%"],
                                         "data": [{"name": r["name"], "value": r["value"]} for r in self.rows]}]})
        fill_table(self.table, [[r["name"], r["exchange"].upper(), money(r["value"]), f"{r['pct']:.1f}%"]
                                for r in self.rows])


class CalendarTab(QWidget):
    """资产盈亏日历：复用复盘页的 PnlCalendar（F25r），数据为每日资产快照差值。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(6)
        top = QHBoxLayout()
        self.prev = ToolButton(FIF.LEFT_ARROW, self); self.next = ToolButton(FIF.RIGHT_ARROW, self)
        self.title = BodyLabel("", self); self.total = BodyLabel("", self)
        top.addWidget(self.prev); top.addWidget(self.title); top.addWidget(self.next)
        top.addStretch(1); top.addWidget(self.total)
        v.addLayout(top)
        self.calendar = PnlCalendar(self)
        self.calendar.setMinimumHeight(260)
        v.addWidget(self.calendar, 1)
        self.year, self.month = self.calendar.year, self.calendar.month
        self.pnl: dict[str, float] = {}
        self.money = lambda x: f"{x:,.2f}"
        self.prev.clicked.connect(lambda: self.shift(-1)); self.next.clicked.connect(lambda: self.shift(1))
        self.render_month()

    def shift(self, d: int):
        self.calendar.shift(d)
        self.render_month()

    def load(self, service, money, days=400):
        self.money = money
        self.pnl = T.daily_pnl(service.trend(days))
        self.calendar.set_data(self.pnl)
        self.render_month()

    def render_month(self):
        self.year, self.month = self.calendar.year, self.calendar.month
        g = T.month_grid(self.year, self.month, self.pnl)
        self.title.setText(tr("{y} 年 {m} 月", y=self.year, m=self.month))
        self.total.setText(tr("月度合计  {v}", v=('+' if g['total'] >= 0 else '')+self.money(g['total'])))
        self.total.setStyleSheet(f"color:{signed_color(g['total'])}")


class StrategyTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(12)
        self.chart = LineChart({"series": []}, self); self.chart.setFixedWidth(360)
        self.table = make_table([tr("交易对"), tr("已实现盈亏"), tr("手续费"), tr("资金费"), tr("净收益")], self)
        h.addWidget(self.chart); h.addWidget(self.table, 1)
        self.rows: list[dict] = []

    def load(self, rows):
        self.rows = T.strategy_pnl(rows)
        self.chart.set_option({"xAxis": {"type": "category", "data": [r["symbol"] for r in self.rows]},
                               "series": [{"name": tr("净收益"), "type": "bar", "data": [round(r["net"], 2) for r in self.rows]}]})
        colors = {}
        for i, r in enumerate(self.rows):
            for j, k in ((1, "pnl"), (2, "fee"), (3, "funding"), (4, "net")):
                colors[(i, j)] = signed_color(r[k])
        fill_table(self.table, [[r["symbol"], f"{r['pnl']:+.2f}", f"{r['fee']:+.2f}", f"{r['funding']:+.2f}",
                                 f"{r['net']:+.2f}"] for r in self.rows], colors)


class LedgerTab(QWidget):
    SIZE = 15

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(6)
        f = QHBoxLayout()
        self.accBox, self.assetBox, self.typeBox = ComboBox(self), ComboBox(self), ComboBox(self)
        self.rangeBox = ComboBox(self); self.rangeBox.addItems([tr("全部时间"), tr("近 24 小时"), tr("近 7 天"), tr("近 30 天")])
        for w in (self.accBox, self.assetBox, self.typeBox, self.rangeBox):
            w.setMinimumWidth(110); f.addWidget(w)
        f.addStretch(1)
        self.exportBtn = PushButton(tr("导出 CSV"), self)
        f.addWidget(self.exportBtn); v.addLayout(f)
        self.table = make_table([tr("时间"), tr("账户"), tr("币种"), tr("类型"), tr("数量"), tr("余额")], self)
        v.addWidget(self.table, 1)
        p = QHBoxLayout()
        self.prevBtn = PushButton(tr("上一页"), self); self.nextBtn = PushButton(tr("下一页"), self)
        self.pageLabel = CaptionLabel("", self)
        p.addStretch(1); p.addWidget(self.prevBtn); p.addWidget(self.pageLabel); p.addWidget(self.nextBtn)
        v.addLayout(p)
        self.all: list[dict] = []; self.page = 1; self.view: list[dict] = []
        for b in (self.accBox, self.assetBox, self.typeBox, self.rangeBox):
            b.currentIndexChanged.connect(lambda *_: self.apply(1))
        self.prevBtn.clicked.connect(lambda: self.apply(self.page - 1))
        self.nextBtn.clicked.connect(lambda: self.apply(self.page + 1))
        self.exportBtn.clicked.connect(self.export)

    def load(self, rows):
        self.all = rows
        for box, key, allname in ((self.accBox, "account", tr("全部账户")), (self.assetBox, "asset", tr("全部币种")),
                                  (self.typeBox, "type", tr("全部类型"))):
            box.blockSignals(True); box.clear()
            box.addItems([allname] + sorted({r[key] for r in rows})); box.blockSignals(False)
        self.apply(1)

    def filtered(self):
        sel = lambda b: b.currentText() if b.currentIndex() > 0 else None
        days = {0: None, 1: 1, 2: 7, 3: 30}[self.rangeBox.currentIndex()]
        since = time.time() - days * 86400 if days else None
        return T.filter_ledger(self.all, sel(self.accBox), sel(self.assetBox), sel(self.typeBox), since)

    def apply(self, page: int):
        self.view = self.filtered()
        rows, pages = T.paginate(self.view, page, self.SIZE)
        self.page = min(max(page, 1), pages)
        self.pageLabel.setText(tr("第 {p}/{n} 页，共 {t} 条", p=self.page, n=pages, t=len(self.view)))
        fill_table(self.table, [[datetime.fromtimestamp(r["ts"]).strftime("%m-%d %H:%M"), r["account"], r["asset"],
                                 r["type"], f"{r['amount']:+.4f}", f"{r['balance']:.2f}"] for r in rows])

    def export(self, path: str | None = None):
        path = path or QFileDialog.getSaveFileName(self, tr("导出流水"), "ledger.csv", "CSV (*.csv)")[0]
        if path:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                f.write(T.ledger_csv(self.view))
            InfoBar.success(tr("已导出"), path, parent=self.window(), duration=2500)
        return path


class RiskTab(QWidget):
    FIELDS = [("drop_pct", tr("单日跌幅 ≥ (%)")), ("coin_pct", tr("单币占比 ≥ (%)")),
              ("margin_rate", tr("保证金率 < (%)")), ("key_expire_days", tr("Key 到期提醒 (天)"))]

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(6)
        f = QHBoxLayout()
        self.spins = {}
        rules = T.load_risk()
        for k, name in self.FIELDS:
            f.addWidget(CaptionLabel(name, self))
            s = DoubleSpinBox(self); s.setRange(0, 100000); s.setValue(rules[k]); s.setFixedWidth(110)
            s.valueChanged.connect(lambda *_: T.save_risk(self.rules()))
            self.spins[k] = s; f.addWidget(s)
        self.tgBox = CheckBox(tr("触发时 Telegram 提醒"), self)
        f.addStretch(1); f.addWidget(self.tgBox); v.addLayout(f)
        self.table = make_table([tr("级别"), tr("规则"), tr("详情")], self)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        v.addWidget(self.table, 1)
        self.alerts: list[dict] = []

    def rules(self) -> dict:
        return {k: s.value() for k, s in self.spins.items()}

    def load(self, service):
        self.alerts = T.evaluate_risk(service, self.rules())
        names = {"drop": tr("跌幅"), "coin": tr("占比"), "margin": tr("保证金"), "key_withdraw": tr("Key 权限"),
                 "key_expire": tr("Key 过期"), "conn": tr("连接")}
        colors = {(i, 0): ("#dc2626" if a["level"] == "high" else "#f59e0b") for i, a in enumerate(self.alerts)}
        rows = [[tr("高") if a["level"] == "high" else tr("中"), names.get(a["rule"], a["rule"]), a["msg"]] for a in self.alerts]
        fill_table(self.table, rows or [[tr("正常"), "-", tr("未触发任何风控规则")]], colors)


class ReportTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(6)
        top = QHBoxLayout()
        self.genBtn = PushButton(tr("生成昨日日报"), self)
        top.addWidget(self.genBtn); top.addStretch(1); v.addLayout(top)
        self.table = make_table([tr("日期"), tr("期末总资产"), tr("当日盈亏"), tr("涨跌幅"), tr("占比前三")], self)
        v.addWidget(self.table, 1)
        self.service = None

    def load(self, service, money):
        self.service, self.money = service, money
        self.generate(auto=True)

    def generate(self, auto=False):
        reps = T.load_reports()
        yd = (date.today().toordinal() - 1)
        if not (auto and any(r["date"] == date.fromordinal(yd).isoformat() for r in reps)) and self.service:
            reps = T.save_report(T.build_report(self.service))
        colors = {}
        rows = []
        for i, r in enumerate(reps):
            colors[(i, 2)] = colors[(i, 3)] = signed_color(r["pnl"])
            rows.append([r["date"], self.money(r["close"]), f"{r['pnl']:+,.2f}", f"{r['pct']:+.2f}%",
                         " / ".join(f"{t['asset']} {t['pct']:.0f}%" for t in r["top"])])
        fill_table(self.table, rows, colors)
        return reps
