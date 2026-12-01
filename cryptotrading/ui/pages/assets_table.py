# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""资产页币种分布表（F19c）：表格、迷你走势、划转弹框、去交易菜单。"""
from __future__ import annotations
from ...i18n import tr

import asyncio

from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QHeaderView, QLabel, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget, QAbstractItemView)
from qfluentwidgets import (CheckBox, ComboBox, LineEdit, PrimaryPushButton, PushButton,
                            RoundMenu, Action, TableWidget, HyperlinkButton, InfoBar, BodyLabel, CaptionLabel, isDarkTheme)

from ...config import cfg
from ..theme import mono_font

COLS = [tr("币种"), tr("数量"), tr("折合"), tr("今日盈亏"), tr("可用/冻结"), tr("负债"), tr("币数日变化"), tr("价值走势"), tr("操作")]
SUB_LABELS = {"trading": tr("交易账户"), "funding": tr("资金账户"), "earn": tr("理财")}
EXCHANGE_SITES = {"okx": "https://www.okx.com", "binance": "https://www.binance.com",
                  "bybit": "https://www.bybit.com", "bitget": "https://www.bitget.com"}


def pnl_colors() -> tuple[str, str]:
    """(涨色, 跌色)，随设置。"""
    from ..theme import updown_colors
    return updown_colors()


class SparkLine(QWidget):
    def __init__(self, values=None, parent=None):
        super().__init__(parent)
        self.values = list(values or [])
        self.setMinimumSize(90, 28)

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(4, 4, -4, -4)
        v = self.values
        if len(v) < 2:
            p.setPen(QColor("#94a3b8")); p.drawText(self.rect(), Qt.AlignCenter, tr("暂无")); return
        lo, hi = min(v), max(v); span = (hi - lo) or 1.0
        up, down = pnl_colors()
        p.setPen(QPen(QColor(up if v[-1] >= v[0] else down), 1.6))
        pts = [(r.left() + r.width() * i / (len(v) - 1), r.bottom() - r.height() * (x - lo) / span)
               for i, x in enumerate(v)]
        for a, b in zip(pts, pts[1:]):
            p.drawLine(int(a[0]), int(a[1]), int(b[0]), int(b[1]))


class PctBar(QWidget):
    def __init__(self, text: str, pct: float, parent=None):
        super().__init__(parent)
        self.text, self.pct = text, pct
        self.setMinimumHeight(38)
        self.amount, _, rest = text.partition("  (")
        self.pctText = ("(" + rest) if rest else ""

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        from ..theme import mono_font, palette, qcolor
        pal = palette()
        p.setFont(mono_font(12))
        w = self.width() - 16
        p.setPen(QColor(pal.text))
        fm = p.fontMetrics()
        pw = fm.horizontalAdvance(self.pctText) + 4 if self.pctText else 0
        p.drawText(QRectF(8, 3, max(w - pw, 10), 18), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(self.amount, Qt.ElideRight, int(max(w - pw, 10))))
        if self.pctText:
            p.setPen(QColor(pal.text_sub))
            p.drawText(QRectF(8, 3, w, 18), Qt.AlignRight | Qt.AlignVCenter, self.pctText)
        y = self.height() - 12
        p.setPen(Qt.NoPen); p.setBrush(qcolor(pal.text, 0.12))
        p.drawRoundedRect(QRectF(8, y, w, 5), 2.5, 2.5)
        p.setBrush(QColor(pal.info))
        p.drawRoundedRect(QRectF(8, y, w * min(self.pct, 100) / 100, 5), 2.5, 2.5)


class TransferDialog(QDialog):
    """账户内划转弹框，确认后才执行。"""
    def __init__(self, asset: str, available: float, subs: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("划转 {a}", a=asset))
        self.setMinimumWidth(360)
        v = QVBoxLayout(self); v.setSpacing(10)
        names = [SUB_LABELS.get(s, s) for s in subs]
        self.subs = subs
        row = QHBoxLayout()
        self.srcBox, self.dstBox = ComboBox(self), ComboBox(self)
        self.srcBox.addItems(names); self.dstBox.addItems(names)
        if len(names) > 1:
            self.dstBox.setCurrentIndex(1)
        row.addWidget(BodyLabel(tr("从"), self)); row.addWidget(self.srcBox, 1)
        row.addWidget(BodyLabel(tr("到"), self)); row.addWidget(self.dstBox, 1)
        v.addLayout(row)
        qrow = QHBoxLayout()
        self.qtyEdit = LineEdit(self); self.qtyEdit.setPlaceholderText(tr("数量"))
        self.allBtn = PushButton(tr("全部"), self)
        self.available = available
        self.allBtn.clicked.connect(lambda: self.qtyEdit.setText(f"{self.available:.8f}".rstrip("0").rstrip(".")))
        qrow.addWidget(self.qtyEdit, 1); qrow.addWidget(self.allBtn)
        v.addLayout(qrow)
        self.hint = CaptionLabel(tr("可用 {v:g} {a}", v=available, a=asset), self); v.addWidget(self.hint)
        self.confirmBox = CheckBox(tr("我确认执行这笔划转（真实资金操作）"), self); v.addWidget(self.confirmBox)
        b = QHBoxLayout(); ok, no = PrimaryPushButton(tr("划转"), self), PushButton(tr("取消"), self)
        self.okBtn = ok
        ok.clicked.connect(self._accept); no.clicked.connect(self.reject)
        b.addStretch(1); b.addWidget(no); b.addWidget(ok); v.addLayout(b)

    def _accept(self):
        if self.validate() is None:
            self.accept()
        else:
            self.hint.setText(self.validate())

    def validate(self):
        try:
            q = float(self.qtyEdit.text())
        except ValueError:
            return tr("请输入数量")
        if q <= 0 or q > self.available + 1e-12:
            return tr("数量超出可用范围")
        if self.srcBox.currentIndex() == self.dstBox.currentIndex():
            return tr("转出与转入账户相同")
        if not self.confirmBox.isChecked():
            return tr("请先勾选确认")
        return None

    def result_data(self):
        return (float(self.qtyEdit.text()), self.subs[self.srcBox.currentIndex()],
                self.subs[self.dstBox.currentIndex()])


class CoinTable(TableWidget):
    transferRequested = Signal(str)
    tradeRequested = Signal(str, str)   # asset, market(spot/swap)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRowCount(0); self.setColumnCount(len(COLS))
        self.setHorizontalHeaderLabels(COLS)
        from ..theme import align_headers, style_table, tokens as _T
        self.setBorderVisible(True)
        style_table(self, row_h=46, radius=8); self.horizontalHeader().setFixedHeight(_T.ROW_H)
        self.setAlternatingRowColors(False)
        align_headers(self, COLS)
        h = self.horizontalHeader(); h.setSectionResizeMode(QHeaderView.Stretch)
        h.setSectionResizeMode(2, QHeaderView.Fixed); self.setColumnWidth(2, 190)
        h.setSectionResizeMode(8, QHeaderView.Fixed); self.setColumnWidth(8, 170)
        h.setSectionResizeMode(7, QHeaderView.Fixed); self.setColumnWidth(7, 110)
        self.setSortingEnabled(True)
        self.rows: list[dict] = []

    def fill(self, rows, fmt, series_fn, tooltip_fn=None):
        up, down = pnl_colors()
        self.setSortingEnabled(False)
        self.clearContents(); self.setRowCount(len(rows)); self.rows = rows
        for i, r in enumerate(rows):
            def item(text, key=None, align=Qt.AlignRight | Qt.AlignVCenter):
                it = QTableWidgetItem(text); it.setTextAlignment(align); it.setFont(mono_font(12))
                it.setData(Qt.UserRole, key if key is not None else text)
                return it
            nm = item(r["asset"], r["asset"], Qt.AlignLeft | Qt.AlignVCenter); nm.setFont(self.font()); nm.setToolTip(tooltip_fn(r["asset"]) if tooltip_fn else "")
            self.setItem(i, 0, nm)
            q = item(f"{r['qty']:,.6f}".rstrip("0").rstrip("."))
            self.setItem(i, 1, q)
            self.setItem(i, 2, QTableWidgetItem(""))
            self.setCellWidget(i, 2, PctBar(f"{fmt(r['value'])}  ({r['pct']:.1f}%)", r["pct"]))
            base = r["value"] - r["pnl"]
            pct = r["pnl"] / base * 100 if base > 0 else 0.0
            pi = item(f"{'+' if r['pnl'] >= 0 else ''}{fmt(r['pnl'])}\n{pct:+.2f}%")
            pi.setForeground(QColor(up if r["pnl"] >= 0 else down))
            self.setItem(i, 3, pi)
            self.setItem(i, 4, item(f"{r['free']:g} / {r['locked']:g}"))
            self.setItem(i, 5, item(f"{r['debt']:g}" if r["debt"] else "--"))
            ci = item(f"{r['pnl']:+.2f}")
            ci.setForeground(QColor(up if r["pnl"] >= 0 else down))
            self.setItem(i, 6, ci)
            self.setCellWidget(i, 7, SparkLine(series_fn(r["asset"])))
            box = QWidget(); hb = QHBoxLayout(box); hb.setContentsMargins(4, 4, 4, 4); hb.setSpacing(6)
            tb = HyperlinkButton("", tr("划转"), box); tb.setCursor(Qt.PointingHandCursor)
            tb.clicked.connect(lambda _=False, a=r["asset"]: self.transferRequested.emit(a))
            gb = PushButton(tr("去交易"), box); gb.setFixedHeight(28)
            gb.clicked.connect(lambda _=False, a=r["asset"], b=gb: self.show_trade_menu(a, b))
            hb.addWidget(tb); hb.addWidget(gb)
            self.setCellWidget(i, 8, box)
        self.setSortingEnabled(True)

    def show_trade_menu(self, asset, btn):
        m = RoundMenu(parent=self)
        for label, market in ((f"{asset}/USDT "+tr("现货"), "spot"), (f"{asset}/USDT "+tr("永续合约"), "swap")):
            m.addAction(Action(label, triggered=lambda _=False, mk=market: self.tradeRequested.emit(asset, mk)))
        m.exec(btn.mapToGlobal(btn.rect().bottomLeft()))
