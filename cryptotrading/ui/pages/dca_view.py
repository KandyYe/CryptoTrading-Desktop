# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""全币种 DCA 视图（F20e）：筛选 + 推荐卡（币种头像组、回测曲线）+ 创建表单 + 我的 DCA。"""
from __future__ import annotations
from cryptotrading.i18n import tr

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QDoubleValidator, QIntValidator, QPainter
from PySide6.QtGui import QColor
from ..theme import ElidedCaption
from ..theme.flow import CardFlow
from ..widgets import make_scroll
from .assets_table import pnl_colors
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QScrollArea, QTableWidgetItem, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, ComboBox, InfoBar, LineEdit, PrimaryPushButton,
                            PushButton, StrongBodyLabel, TableWidget)

from ...core.strategy.dca import (DISCLAIMER, MARKETS, SIDES, TOP_CHOICES, DcaConfig, DcaManager, basket,
                                  dca_cards, simulate_basket)
from .strategy_page import Sparkline, color_for, pct, style_ret

PALETTE = ["#f7931a", "#627eea", "#2ebd85", "#e6b800", "#9945ff", "#0ea5e9", "#f6465d", "#14b8a6"]


class AvatarGroup(QWidget):
    """币种头像组：圆形彩色底 + 首字母，重叠排列，最多 5 个，其余显示 +N。"""
    def __init__(self, symbols: list[str], parent=None):
        super().__init__(parent)
        self.symbols = [s.split("-")[0] for s in symbols]
        self.setFixedHeight(28); self.setMinimumWidth(150)

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        shown = self.symbols[:5]
        for i, c in enumerate(shown):
            x = i * 20
            p.setPen(QColor("#1f2430")); p.setBrush(QColor(PALETTE[sum(map(ord, c)) % len(PALETTE)]))
            p.drawEllipse(x, 2, 24, 24)
            p.setPen(QColor("white")); p.drawText(x, 2, 24, 24, Qt.AlignmentFlag.AlignCenter, c[0])
        if len(self.symbols) > 5:
            p.setPen(QColor(150, 150, 150))
            p.drawText(5 * 20 + 8, 2, 50, 24, Qt.AlignmentFlag.AlignVCenter, f"+{len(self.symbols) - 5}")


class DcaCard(QFrame):
    def __init__(self, rec: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("stratCard"); self.rec = rec
        v = QVBoxLayout(self); v.setContentsMargins(16, 16, 16, 16); v.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(StrongBodyLabel(rec["title"], self)); head.addStretch(1)
        head.addWidget(CaptionLabel(f"{MARKETS[rec['market']]} · {SIDES[rec['side']]}", self))
        v.addLayout(head)
        v.addWidget(AvatarGroup(rec["symbols"], self))
        mid = QHBoxLayout(); col = QVBoxLayout()
        self.retLabel = QLabel(pct(rec["month_return"]), self)
        style_ret(self.retLabel, rec['month_return'])
        col.addWidget(self.retLabel); col.addWidget(CaptionLabel(tr("回测月化收益"), self)); mid.addLayout(col)
        eq = rec["equity"][::max(1, len(rec["equity"]) // 80)]
        mid.addWidget(Sparkline(eq, self), 1); v.addLayout(mid)
        c = rec["cfg"]
        self.paramLabel = ElidedCaption(tr('间距 {v0:g}% · 倍数 {v1:g}× · 最多加仓 {v2} 次 · 止盈 {v3:g}%{v4}', v0=c.gap, v1=c.mult, v2=c.max_times, v3=c.tp, v4=f' · 止损 {c.sl:g}%' if c.sl else ''), self)
        v.addWidget(self.paramLabel)
        self.statLabel = ElidedCaption(tr('回撤 {v0:.1f}% · 完成 {v1} 轮 · 胜率 {v2:.0f}%', v0=rec['max_drawdown'] * 100, v1=rec['cycles'], v2=rec['win_rate'] * 100), self)
        v.addWidget(self.statLabel)
        foot = QHBoxLayout(); foot.addWidget(CaptionLabel(tr("本地回测，不代表实盘"), self)); foot.addStretch(1)
        self.useBtn = PrimaryPushButton(tr("一键创建"), self); foot.addWidget(self.useBtn); v.addLayout(foot)


def _num(parent, text, width=80, validator=None):
    e = LineEdit(parent); e.setText(text); e.setFixedWidth(width)
    if validator:
        e.setValidator(validator)
    return e


class DcaView(QWidget):
    HEAD = [tr("名称"), tr("币种数"), tr("类型"), tr("投入"), tr("盈亏"), tr("状态"), tr("最近事件")]
    BASKETS = [tr("市值前 10"), tr("市值前 20"), tr("市值前 50"), tr("自选篮子")]

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.manager = DcaManager()
        self.shown = []
        self.cards: list[DcaCard] = []
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(16)
        # 筛选
        fr = QHBoxLayout(); fr.setSpacing(8)
        self.fMarket = ComboBox(self); self.fMarket.addItems([tr("全部类型"), tr("现货"), tr("合约")])
        self.fSide = ComboBox(self); self.fSide.addItems([tr("全部方向"), tr("做多"), tr("做空")])
        self.fPlat = ComboBox(self); self.fPlat.addItems([tr("全部平台"), "OKX", "Binance", "Bybit", "Bitget"])
        self.fCoin = LineEdit(self); self.fCoin.setPlaceholderText(tr("币种，如 SOL")); self.fCoin.setFixedWidth(130)
        fr.addWidget(StrongBodyLabel(tr("全币种 DCA"), self)); fr.addStretch(1)
        for w in (self.fMarket, self.fSide, self.fPlat, self.fCoin):
            fr.addWidget(w)
        v.addLayout(fr)
        # 推荐卡
        self.grid = CardFlow(); holder = self.grid
        sc = make_scroll(self); sc.setWidget(holder)
        sc.setMinimumHeight(280); sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        v.addWidget(sc, 3)
        self.emptyLabel = CaptionLabel(tr("没有符合筛选条件的推荐"), self); self.emptyLabel.hide(); v.addWidget(self.emptyLabel)
        # 创建表单
        form = QFrame(self); form.setObjectName("botPanel")
        fv = QVBoxLayout(form); fv.setContentsMargins(16, 16, 16, 16); fv.setSpacing(8)
        fv.addWidget(StrongBodyLabel(tr("创建 DCA"), form))
        r1 = QHBoxLayout(); r1.setSpacing(8)
        self.basketBox = ComboBox(form); self.basketBox.addItems(self.BASKETS)
        self.customEdit = LineEdit(form); self.customEdit.setPlaceholderText(tr("自选：BTC,ETH,SOL")); self.customEdit.setFixedWidth(180)
        self.marketBox = ComboBox(form); self.marketBox.addItems(list(MARKETS.values()))
        self.sideBox = ComboBox(form); self.sideBox.addItems(list(SIDES.values()))
        for lab, w in ((tr("篮子"), self.basketBox), ("", self.customEdit), (tr("类型"), self.marketBox), (tr("方向"), self.sideBox)):
            if lab:
                r1.addWidget(BodyLabel(lab, form))
            r1.addWidget(w)
        r1.addStretch(1); fv.addLayout(r1)
        dv, iv = QDoubleValidator(0, 1e9, 4, self), QIntValidator(0, 10**9, self)
        r2 = QHBoxLayout(); r2.setSpacing(8)
        self.investEdit = _num(form, "1000", 90, iv); self.firstEdit = _num(form, "20", 70, dv)
        self.gapEdit = _num(form, "2", 60, dv); self.multEdit = _num(form, "1.5", 60, dv)
        self.timesEdit = _num(form, "5", 50, iv); self.tpEdit = _num(form, "1.5", 60, dv)
        self.slEdit = _num(form, "0", 60, dv); self.levEdit = _num(form, "1", 50, iv)
        for lab, w in ((tr("投入"), self.investEdit), (tr("首单"), self.firstEdit), (tr("间距%"), self.gapEdit),
                       (tr("倍数"), self.multEdit), (tr("次数"), self.timesEdit), (tr("止盈%"), self.tpEdit),
                       (tr("止损%"), self.slEdit), (tr("杠杆"), self.levEdit)):
            r2.addWidget(BodyLabel(lab, form)); r2.addWidget(w)
        r2.addStretch(1); fv.addLayout(r2)
        r3 = QHBoxLayout(); r3.setSpacing(8)
        self.riskCheck = CheckBox(tr("我已阅读并同意风险协议（当前仅模拟运行）"), form); r3.addWidget(self.riskCheck)
        r3.addStretch(1)
        self.btBtn = PushButton(tr("回测预览"), form); self.createBtn = PrimaryPushButton(tr("创建并运行"), form)
        r3.addWidget(self.btBtn); r3.addWidget(self.createBtn); fv.addLayout(r3)
        self.hint = CaptionLabel(DISCLAIMER, form); fv.addWidget(self.hint)
        v.addWidget(form)
        # 我的 DCA
        v.addWidget(StrongBodyLabel(tr("我的 DCA"), self))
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
        for b in (self.fMarket, self.fSide, self.fPlat):
            b.currentIndexChanged.connect(lambda *_: self.refresh_cards())
        self.fCoin.editingFinished.connect(self.refresh_cards)
        self.marketBox.currentIndexChanged.connect(self._market_changed)
        self.btBtn.clicked.connect(self.preview)
        self.createBtn.clicked.connect(self.create_from_form)
        self.stopBtn.clicked.connect(self.stop_selected); self.delBtn.clicked.connect(self.delete_selected)
        self._market_changed(); self.refresh_cards()

    # ---- 表单 ----
    def market(self) -> str: return ["spot", "swap"][self.marketBox.currentIndex()]
    def side(self) -> str: return ["long", "short"][self.sideBox.currentIndex()]

    def _market_changed(self, *_):
        spot = self.market() == "spot"
        self.levEdit.setEnabled(not spot); self.levEdit.setText("1" if spot else "3")
        self.sideBox.setEnabled(not spot)
        if spot:
            self.sideBox.setCurrentIndex(0)

    def symbols(self) -> list[str]:
        i = self.basketBox.currentIndex()
        if i == 3:
            return basket(0, [x.strip() for x in self.customEdit.text().replace("，", ",").split(",") if x.strip()])
        return basket(TOP_CHOICES[i])

    def config(self) -> DcaConfig:
        return DcaConfig(float(self.firstEdit.text() or 0), float(self.gapEdit.text() or 0),
                         float(self.multEdit.text() or 0), int(self.timesEdit.text() or 0),
                         float(self.tpEdit.text() or 0), float(self.slEdit.text() or 0), self.side(),
                         self.market(), float(self.levEdit.text() or 1))

    def preview(self):
        try:
            r = simulate_basket(self.page.candles_for, self.symbols(), self.config(), float(self.investEdit.text()))
        except (ValueError, ZeroDivisionError) as e:
            InfoBar.error("参数无效", str(e), parent=self, duration=3000); return None
        self.hint.setText(tr('回测：月化 {v0}，最大回撤 {v1:.1f}%，完成 {v2} 轮。{v3}', v0=pct(r['month_return']), v1=r['max_drawdown'] * 100, v2=r['cycles'], v3=DISCLAIMER))
        return r

    def create_from_form(self):
        if not self.riskCheck.isChecked():
            InfoBar.warning("请先同意风险协议", "", parent=self, duration=2000); return None
        try:
            bot = self.manager.create(self.symbols(), self.config(), float(self.investEdit.text()))
        except (ValueError, ZeroDivisionError) as e:
            InfoBar.error("参数无效", str(e), parent=self, duration=3000); return None
        self.refresh_table()
        return bot

    # ---- 推荐卡 ----
    def refresh_cards(self):
        for c in self.cards:
            c.setParent(None); c.deleteLater()
        self.cards = []
        mk = ["", "spot", "swap"][self.fMarket.currentIndex()]
        sd = ["", "long", "short"][self.fSide.currentIndex()]
        recs = dca_cards(self.page.candles_for, 1000.0, mk, sd, self.fCoin.text().strip())
        for i, rec in enumerate(recs):
            c = DcaCard(rec, self)
            c.useBtn.clicked.connect(lambda _=False, r=rec: self.use_rec(r))
            self.grid.addWidget(c, i // 2, i % 2); self.cards.append(c)
        self.emptyLabel.setVisible(not recs)
        for col in range(2):
            self.grid.setColumnStretch(col, 1)

    def use_rec(self, rec: dict):
        c = rec["cfg"]
        self.basketBox.setCurrentIndex(TOP_CHOICES.index(rec["top"]))
        self.marketBox.setCurrentIndex(["spot", "swap"].index(rec["market"]))
        self.sideBox.setCurrentIndex(["long", "short"].index(rec["side"]))
        self.firstEdit.setText(f"{c.first:g}"); self.gapEdit.setText(f"{c.gap:g}"); self.multEdit.setText(f"{c.mult:g}")
        self.timesEdit.setText(str(c.max_times)); self.tpEdit.setText(f"{c.tp:g}"); self.slEdit.setText(f"{c.sl:g}")
        self.levEdit.setText(f"{c.leverage:g}")

    # ---- 我的 DCA ----
    def refresh_table(self):
        self.shown = list(self.manager.bots)
        self.table.setRowCount(len(self.shown))
        for r, b in enumerate(self.shown):
            vals = [b.title, str(len(b.symbols)), f"{MARKETS[b.cfg.market]}·{SIDES[b.cfg.side]}",
                    f"{b.invest:,.2f}", f"{b.pnl:+,.2f}", tr("运行中") if b.state == "running" else tr("已停止"),
                    b.logs[-1] if b.logs else ""]
            for c, s in enumerate(vals):
                it = QTableWidgetItem(s)
                if c in (3, 4):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if c == 4:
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
        syms = {s for b in self.manager.bots if b.state == "running" for s in b.symbols}
        for s in syms:
            self.manager.feed(s, price_for(s))
        self.refresh_table()
