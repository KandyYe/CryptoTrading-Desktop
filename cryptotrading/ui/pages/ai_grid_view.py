# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""AI 网格视图（F20d）：推荐卡 + 手动创建 + 我的网格。回测收益仅来自本地回测。"""
from __future__ import annotations
from cryptotrading.i18n import tr

from PySide6.QtCore import Qt
from PySide6.QtGui import QDoubleValidator, QIntValidator
from PySide6.QtGui import QColor
from ..theme.flow import CardFlow
from ..theme import ElidedCaption
from ..widgets import make_scroll
from .assets_table import pnl_colors
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, ComboBox, InfoBar, LineEdit, PrimaryPushButton,
                            PushButton, StrongBodyLabel, TableWidget)

from ...core.strategy.ai_grid import (DISCLAIMER, KINDS, SPACINGS, SYMBOLS, GridManager, ai_cards, recommend_grid)
from .strategy_page import Sparkline, color_for, pct, style_ret

KIND_KEYS = list(KINDS)
SPACING_KEYS = list(SPACINGS)


def _field(parent, text, width=110):
    e = LineEdit(parent); e.setText(text); e.setFixedWidth(width)
    return e


class AiGridCard(QFrame):
    def __init__(self, rec: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("stratCard"); self.rec = rec
        v = QVBoxLayout(self); v.setContentsMargins(16, 16, 16, 16); v.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(StrongBodyLabel(rec["symbol"].replace("-", "/"), self)); head.addStretch(1)
        head.addWidget(CaptionLabel(f"{rec['term']} · {KINDS[rec['kind']][0]}", self))
        v.addLayout(head)
        mid = QHBoxLayout(); col = QVBoxLayout()
        self.retLabel = QLabel(pct(rec["month_return"]), self)
        style_ret(self.retLabel, rec['month_return'])
        col.addWidget(self.retLabel); col.addWidget(CaptionLabel(tr("回测月化收益"), self)); mid.addLayout(col)
        eq = rec["equity"][::max(1, len(rec["equity"]) // 80)]
        mid.addWidget(Sparkline(eq, self), 1); v.addLayout(mid)
        v.addWidget(ElidedCaption(tr('区间 {v0:,.2f} ~ {v1:,.2f} · {v2} 格 · {v3}', v0=rec['lo'], v1=rec['hi'], v2=rec['n'], v3=SPACINGS[rec['spacing']]), self))
        v.addWidget(ElidedCaption(tr('每格利润约 {v0:.2f}% · 推荐运行 {v1:.0f} 天 · 回撤 {v2:.1f}%', v0=rec['profit_per_grid'] * 100, v1=rec['runtime_days'], v2=rec['max_drawdown'] * 100), self))
        foot = QHBoxLayout(); foot.addWidget(CaptionLabel(tr("本地回测，不代表实盘"), self)); foot.addStretch(1)
        self.useBtn = PrimaryPushButton(tr("一键创建"), self); foot.addWidget(self.useBtn); v.addLayout(foot)


class AiGridView(QWidget):
    HEAD = [tr("交易对"), tr("类型"), tr("区间"), tr("格数"), tr("状态"), tr("投入"), tr("盈亏"), tr("套利次数")]

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.manager = GridManager()
        self.shown = []
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(16)
        # 手动创建表单
        form = QFrame(self); form.setObjectName("botPanel")
        fv = QVBoxLayout(form); fv.setContentsMargins(16, 16, 16, 16); fv.setSpacing(8)
        fv.addWidget(StrongBodyLabel(tr("创建网格"), form))
        r1 = QHBoxLayout(); r1.setSpacing(8)
        self.symbolBox = ComboBox(form); self.symbolBox.addItems([s.replace("-", "/") for s in SYMBOLS])
        self.kindBox = ComboBox(form); self.kindBox.addItems([KINDS[k][0] for k in KIND_KEYS])
        self.spacingBox = ComboBox(form); self.spacingBox.addItems(list(SPACINGS.values()))
        for lab, w in ((tr("交易对"), self.symbolBox), (tr("类型"), self.kindBox), (tr("间距"), self.spacingBox)):
            r1.addWidget(BodyLabel(lab, form)); r1.addWidget(w)
        r1.addStretch(1); fv.addLayout(r1)
        r2 = QHBoxLayout(); r2.setSpacing(8)
        self.loEdit, self.hiEdit = _field(form, "0"), _field(form, "0")
        self.nEdit, self.investEdit, self.levEdit = _field(form, "20", 70), _field(form, "1000", 90), _field(form, "3", 60)
        self.loEdit.setValidator(QDoubleValidator(0, 1e9, 6, self)); self.hiEdit.setValidator(QDoubleValidator(0, 1e9, 6, self))
        self.nEdit.setValidator(QIntValidator(2, 500, self)); self.investEdit.setValidator(QIntValidator(1, 10**9, self))
        self.levEdit.setValidator(QIntValidator(1, 125, self))
        for lab, w in ((tr("下限"), self.loEdit), (tr("上限"), self.hiEdit), (tr("格数"), self.nEdit),
                       (tr("投入 USDT"), self.investEdit), (tr("杠杆"), self.levEdit)):
            r2.addWidget(BodyLabel(lab, form)); r2.addWidget(w)
        r2.addStretch(1); fv.addLayout(r2)
        r3 = QHBoxLayout(); r3.setSpacing(8)
        self.riskCheck = CheckBox(tr("我已阅读并同意风险协议（当前仅模拟运行）"), form); r3.addWidget(self.riskCheck)
        r3.addStretch(1)
        self.aiBtn = PushButton(tr("AI 推荐填入"), form); self.createBtn = PrimaryPushButton(tr("创建并运行"), form)
        r3.addWidget(self.aiBtn); r3.addWidget(self.createBtn); fv.addLayout(r3)
        self.hint = CaptionLabel(DISCLAIMER, form); fv.addWidget(self.hint)
        v.addWidget(form)
        # 推荐卡
        v.addWidget(StrongBodyLabel(tr("AI 推荐"), self))
        self.grid = CardFlow(); holder = self.grid
        sc = make_scroll(self); sc.setWidget(holder)
        sc.setMinimumHeight(280); sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        v.addWidget(sc, 3)
        # 我的网格
        v.addWidget(StrongBodyLabel(tr("我的网格"), self))
        self.table = TableWidget(self); self.table.setColumnCount(len(self.HEAD))
        self.table.setHorizontalHeaderLabels(self.HEAD)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setMinimumHeight(110)
        v.addWidget(self.table, 2)
        btns = QHBoxLayout(); btns.addStretch(1)
        self.stopBtn = PushButton(tr("停止"), self); self.delBtn = PushButton(tr("删除"), self)
        btns.addWidget(self.stopBtn); btns.addWidget(self.delBtn); v.addLayout(btns)
        self.aiBtn.clicked.connect(self.fill_ai)
        self.createBtn.clicked.connect(self.create_from_form)
        self.stopBtn.clicked.connect(self.stop_selected); self.delBtn.clicked.connect(self.delete_selected)
        self.kindBox.currentIndexChanged.connect(self._kind_changed)
        self.symbolBox.currentIndexChanged.connect(lambda *_: self.fill_ai())
        self.cards: list[AiGridCard] = []
        self.refresh_cards(); self._kind_changed(); self.fill_ai()

    # ---- 表单 ----
    def symbol(self) -> str:
        return self.symbolBox.currentText().replace("/", "-")

    def kind(self) -> str:
        return KIND_KEYS[self.kindBox.currentIndex()]

    def spacing(self) -> str:
        return SPACING_KEYS[self.spacingBox.currentIndex()]

    def _kind_changed(self, *_):
        self.levEdit.setEnabled(self.kind() != "spot")
        self.levEdit.setText("1" if self.kind() == "spot" else str(KINDS[self.kind()][2]))

    def fill_ai(self):
        cs = self.page.candles_for(self.symbol())
        rec = recommend_grid(cs, self.kind(), float(self.investEdit.text() or 1000), self.spacing())
        self.apply_rec(rec)

    def apply_rec(self, rec: dict):
        self.loEdit.setText(f"{rec['lo']:.4f}".rstrip("0").rstrip(".")); self.hiEdit.setText(f"{rec['hi']:.4f}".rstrip("0").rstrip("."))
        self.nEdit.setText(str(rec["n"]))
        self.hint.setText(tr('AI 推荐：每格利润约 {v0:.2f}%，推荐运行 {v1:.0f} 天，回测月化 {v2}。{v3}', v0=rec['profit_per_grid'] * 100, v1=rec['runtime_days'], v2=pct(rec['month_return']), v3=DISCLAIMER))

    def create_from_form(self, dialog=True):
        if not self.riskCheck.isChecked():
            InfoBar.warning("请先同意风险协议", "", parent=self, duration=2000)
            return None
        try:
            cs = self.page.candles_for(self.symbol())
            bot = self.manager.create(self.symbol(), self.kind(), float(self.loEdit.text()), float(self.hiEdit.text()),
                                      int(self.nEdit.text()), self.spacing(), float(self.investEdit.text()),
                                      float(self.levEdit.text() or 1), start_price=cs[-1].close)
        except (ValueError, ZeroDivisionError) as e:
            InfoBar.error("参数无效", str(e), parent=self, duration=3000)
            return None
        self.refresh_table()
        return bot

    # ---- 推荐卡 ----
    def refresh_cards(self):
        for c in self.cards:
            c.setParent(None); c.deleteLater()
        self.cards = []
        for i, rec in enumerate(ai_cards(self.page.candles_for, 1000.0)):
            c = AiGridCard(rec, self)
            c.useBtn.clicked.connect(lambda _=False, r=rec: self.use_rec(r))
            self.grid.addWidget(c, i // 2, i % 2); self.cards.append(c)
        for col in range(2):
            self.grid.setColumnStretch(col, 1)

    def use_rec(self, rec: dict):
        self.symbolBox.setCurrentText(rec["symbol"].replace("-", "/"))
        self.kindBox.setCurrentIndex(KIND_KEYS.index(rec["kind"]))
        self.spacingBox.setCurrentIndex(SPACING_KEYS.index(rec["spacing"]))
        self.apply_rec(rec)

    # ---- 我的网格 ----
    def refresh_table(self):
        self.shown = list(self.manager.bots)
        self.table.setRowCount(len(self.shown))
        for r, b in enumerate(self.shown):
            p = b.params
            vals = [b.symbol, KINDS[p["kind"]][0], f"{p['lo']:,.2f}~{p['hi']:,.2f}", str(p["n"]),
                    tr("运行中") if b.state == "running" else tr("已停止"), f"{b.invest:,.2f}", f"{b.pnl:+,.2f}",
                    str(b.grid.arbs)]
            for c, s in enumerate(vals):
                it = QTableWidgetItem(s)
                if c in (5, 6, 7):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if c == 6:
                    it.setForeground(QColor(pnl_colors()[0] if b.pnl >= 0 else pnl_colors()[1]))
                self.table.setItem(r, c, it)

    def _selected(self):
        rows = self.table.selectionModel().selectedRows()
        return self.shown[rows[0].row()] if rows and rows[0].row() < len(self.shown) else None

    def stop_selected(self):
        b = self._selected()
        if b:
            self.manager.stop(b); self.refresh_table()

    def delete_selected(self):
        b = self._selected()
        if b:
            self.manager.remove(b); self.refresh_table()

    def tick(self, price_for):
        for b in self.manager.bots:
            if b.state == "running":
                self.manager.feed(b.symbol, price_for(b.symbol))
        self.refresh_table()
