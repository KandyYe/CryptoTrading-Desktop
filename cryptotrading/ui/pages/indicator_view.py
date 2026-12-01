# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""指标策略视图（F20f）：策略库卡片 / 条件编辑与回测 / 纸面运行。收益仅来自本地回测，不代表实盘。"""
from __future__ import annotations
from cryptotrading.i18n import tr

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QStackedWidget, QTableWidgetItem, QVBoxLayout, QWidget)
from qfluentwidgets import (BodyLabel, CaptionLabel, ComboBox, InfoBar, LineEdit, MessageBox, PlainTextEdit,
                            PrimaryPushButton, PushButton, SegmentedWidget, StrongBodyLabel, TableWidget,
                            ToolButton, FluentIcon as FIF, isDarkTheme, qconfig)

from ...core.strategy.indicator_strategy import (DISCLAIMER, INDICATORS, LOGICS, OPS, SCRIPT_TEMPLATE, Cond, Group,
                                                 IndicatorBotManager, IndicatorStrategy, Operand, ScriptError,
                                                 StrategyLibrary, backtest, const, op_of)
from ..charts import LineChart
from ..theme.components import StatTile
from ..theme.flow import CardFlow
from ..theme import ElidedCaption
from ..widgets import DangerButton, EmptyState, TableWithEmpty, make_scroll, plot_box_qss
from .assets_table import pnl_colors
from .strategy_page import Sparkline, color_for, pct, style_ret

SYMBOLS = ["BTC-USDT", "ETH-USDT", "SOL-USDT", "XRP-USDT", "DOGE-USDT", "BNB-USDT"]
BUY_COLOR, SELL_COLOR = "#3b82f6", "#f59e0b"
IND_KEYS = ["PRICE", "CONST"] + [k for k in INDICATORS if k != "PRICE"]
IND_TITLE = {**{k: v["title"] for k, v in INDICATORS.items()}, "CONST": tr("常数")}
OP_KEYS = list(OPS)
PRICE_LINES = {"close": tr("收盘价"), "open": tr("开盘价"), "high": tr("最高价"), "low": tr("最低价")}


def parse_params(text: str) -> tuple[dict, int]:
    """'n=20,k=2' -> ({'n': 20, 'k': 2.0}, shift)；shift= 另取。非法输入抛 ValueError。"""
    out, shift = {}, 0
    for part in text.replace("，", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise ValueError(tr('参数格式应为 名称=数值：{v0}', v0=part))
        k, v = (x.strip() for x in part.split("=", 1))
        f = float(v)
        if k == "shift":
            shift = int(f)
        else:
            out[k] = int(f) if f == int(f) and k != "k" else f
    return out, shift


def params_text(op: Operand) -> str:
    if op.ind == "CONST":
        return f"{op.value:g}"
    p = {**INDICATORS[op.ind]["params"], **op.params}
    s = ",".join(f"{k}={v:g}" for k, v in p.items())
    if op.shift:
        s = (s + "," if s else "") + f"shift={op.shift}"
    return s


class OperandEdit(QWidget):
    """一个操作数：指标/价格/常数 + 线 + 参数。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(8)
        self.indBox = ComboBox(self); self.indBox.addItems([IND_TITLE[k] for k in IND_KEYS]); self.indBox.setFixedWidth(112)
        self.lineBox = ComboBox(self); self.lineBox.setFixedWidth(88)
        self.paramEdit = LineEdit(self); self.paramEdit.setFixedWidth(204)
        self.paramEdit.setToolTip(tr("参数，如 n=20；shift=1 表示取前 1 根的值；常数直接填数值"))
        for w in (self.indBox, self.lineBox, self.paramEdit):
            h.addWidget(w)
        self.indBox.currentIndexChanged.connect(lambda *_: self._ind_changed(True))
        self._ind_changed(True)

    def key(self) -> str:
        return IND_KEYS[self.indBox.currentIndex()]

    def _ind_changed(self, reset: bool):
        k = self.key()
        self.lineBox.blockSignals(True); self.lineBox.clear()
        if k == "PRICE":
            self.lineBox.addItems(list(PRICE_LINES.values()))
        elif k != "CONST":
            self.lineBox.addItems(INDICATORS[k]["lines"])
        self.lineBox.setVisible(k != "CONST" and (k == "PRICE" or len(INDICATORS[k]["lines"]) > 1))
        self.lineBox.blockSignals(False)
        self.paramEdit.setVisible(k != "PRICE")
        if reset:
            self.paramEdit.setText("0" if k == "CONST" else ",".join(f"{a}={b:g}" for a, b in
                                                                   INDICATORS.get(k, {"params": {}})["params"].items()))

    def get(self) -> Operand:
        k = self.key()
        if k == "CONST":
            return const(float(self.paramEdit.text() or 0))
        if k == "PRICE":
            return Operand("PRICE", {}, list(PRICE_LINES)[max(0, self.lineBox.currentIndex())])
        p, sh = parse_params(self.paramEdit.text())
        lines = INDICATORS[k]["lines"]
        return Operand(k, p, lines[max(0, self.lineBox.currentIndex())], shift=sh)

    def set(self, op: Operand):
        self.indBox.setCurrentIndex(IND_KEYS.index(op.ind))
        self._ind_changed(False)
        if op.ind == "PRICE":
            self.lineBox.setCurrentIndex(list(PRICE_LINES).index(op.line) if op.line in PRICE_LINES else 0)
        elif op.ind != "CONST":
            lines = INDICATORS[op.ind]["lines"]
            self.lineBox.setCurrentIndex(lines.index(op.line) if op.line in lines else 0)
        self.paramEdit.setText(params_text(op) if op.ind != "PRICE" else "")


class CondRow(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(8)
        self.left, self.right = OperandEdit(self), OperandEdit(self)
        self.opBox = ComboBox(self); self.opBox.addItems(list(OPS.values())); self.opBox.setFixedWidth(84)
        self.delBtn = ToolButton(FIF.DELETE, self); self.delBtn.setToolTip(tr("删除条件"))
        h.addWidget(self.left); h.addWidget(self.opBox); h.addWidget(self.right); h.addWidget(self.delBtn); h.addStretch(1)

    def get(self) -> Cond:
        return Cond(self.left.get(), OP_KEYS[self.opBox.currentIndex()], self.right.get())

    def set(self, c: Cond):
        self.left.set(c.left); self.right.set(c.right); self.opBox.setCurrentIndex(OP_KEYS.index(c.op))


class GroupEditor(QFrame):
    """一组条件：与/或 + 若干 CondRow。"""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setObjectName("botPanel")
        v = QVBoxLayout(self); v.setContentsMargins(16, 16, 16, 16); v.setSpacing(8)
        head = QHBoxLayout(); head.setSpacing(8)
        head.addWidget(StrongBodyLabel(title, self))
        self.logicBox = ComboBox(self); self.logicBox.addItems(list(LOGICS.values())); self.logicBox.setFixedWidth(150)
        head.addWidget(self.logicBox); head.addStretch(1)
        self.addBtn = PushButton(tr("添加条件"), self); self.addBtn.setIcon(FIF.ADD); head.addWidget(self.addBtn)
        v.addLayout(head)
        self.rowsBox = QVBoxLayout(); self.rowsBox.setSpacing(8); v.addLayout(self.rowsBox)
        self.rows: list[CondRow] = []
        self.addBtn.clicked.connect(lambda: self.add_row())

    def add_row(self, c: Cond | None = None) -> CondRow:
        r = CondRow(self)
        if c:
            r.set(c)
        r.delBtn.clicked.connect(lambda _=False, row=r: self.remove_row(row))
        self.rowsBox.addWidget(r); self.rows.append(r)
        return r

    def remove_row(self, r: CondRow):
        self.rows.remove(r); r.setParent(None); r.deleteLater()

    def clear(self):
        for r in list(self.rows):
            self.remove_row(r)

    def get(self) -> Group:
        return Group(list(LOGICS)[self.logicBox.currentIndex()], [r.get() for r in self.rows])

    def set(self, g: Group):
        self.clear()
        self.logicBox.setCurrentIndex(list(LOGICS).index(g.logic))
        for c in g.conds:
            self.add_row(c)


class SignalChart(QWidget):
    """K 线 + 买卖信号标注（自绘）。显示最近 N 根；买入蓝色 ▲，卖出橙色 ▼。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.candles, self.marks = [], []
        self.setMinimumHeight(240)
        qconfig.themeChanged.connect(lambda *_: self.update())

    def set_data(self, candles, marks, last: int = 160):
        off = max(0, len(candles) - last)
        self.candles = list(candles[off:])
        self.marks = [{**m, "i": m["i"] - off} for m in marks if m["i"] >= off]
        self.update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = isDarkTheme()
        fg = QColor(200, 205, 215) if dark else QColor(70, 75, 85)
        grid = QColor(255, 255, 255, 22) if dark else QColor(0, 0, 0, 22)
        r = QRectF(self.rect()).adjusted(8, 8, -64, -22)
        if not self.candles:
            p.setPen(fg); p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, tr("点击“运行回测”查看信号")); return
        lo = min(c.low for c in self.candles); hi = max(c.high for c in self.candles)
        pad = (hi - lo) * 0.06 or 1.0
        lo, hi = lo - pad, hi + pad
        n = len(self.candles); step = r.width() / n
        y = lambda v: r.bottom() - (v - lo) / (hi - lo) * r.height()
        f = p.font(); f.setPixelSize(11); p.setFont(f)
        for k in range(5):
            v = lo + (hi - lo) * k / 4
            p.setPen(QPen(grid, 1)); p.drawLine(QPointF(r.left(), y(v)), QPointF(r.right(), y(v)))
            p.setPen(fg); p.drawText(QRectF(r.right() + 6, y(v) - 8, 58, 16), Qt.AlignmentFlag.AlignVCenter, f"{v:,.2f}")
        up, down = pnl_colors()
        for i, c in enumerate(self.candles):
            x = r.left() + step * (i + 0.5)
            col = QColor(up if c.close >= c.open else down)
            p.setPen(QPen(col, 1)); p.drawLine(QPointF(x, y(c.high)), QPointF(x, y(c.low)))
            top, bot = y(max(c.open, c.close)), y(min(c.open, c.close))
            p.setBrush(col); p.drawRect(QRectF(x - max(1.0, step * 0.32), top, max(2.0, step * 0.64), max(1.0, bot - top)))
        s = 6.0
        for m in self.marks:
            if not (0 <= m["i"] < n):
                continue
            x = r.left() + step * (m["i"] + 0.5)
            buy = m["type"] == "buy"; c = self.candles[m["i"]]
            col = QColor(BUY_COLOR if buy else SELL_COLOR)
            ty = y(c.low) + 4 if buy else y(c.high) - 4
            pts = ([QPointF(x, ty), QPointF(x - s, ty + s * 1.6), QPointF(x + s, ty + s * 1.6)] if buy else
                   [QPointF(x, ty), QPointF(x - s, ty - s * 1.6), QPointF(x + s, ty - s * 1.6)])
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(col); p.drawPolygon(QPolygonF(pts))
        # 图例
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(BUY_COLOR)); p.drawPolygon(QPolygonF([QPointF(r.left() + 6, r.bottom() + 6), QPointF(r.left(), r.bottom() + 16), QPointF(r.left() + 12, r.bottom() + 16)]))
        p.setPen(fg); p.drawText(QPointF(r.left() + 18, r.bottom() + 16), tr("买入"))
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(SELL_COLOR))
        p.drawPolygon(QPolygonF([QPointF(r.left() + 66, r.bottom() + 16), QPointF(r.left() + 60, r.bottom() + 6), QPointF(r.left() + 72, r.bottom() + 6)]))
        p.setPen(fg); p.drawText(QPointF(r.left() + 78, r.bottom() + 16), tr("卖出"))


DETAIL_TILES = [("invest", tr("本金")), ("final", tr("期末权益")), ("pnl", tr("总盈亏")), ("annual", tr("年化收益")), ("mdd", tr("最大回撤")),
                ("sharpe", tr("夏普比率")), ("sortino", tr("索提诺比率")), ("calmar", tr("卡玛比率")), ("win", tr("胜率")), ("pf", tr("盈亏比")),
                ("n", tr("交易次数")), ("hold", tr("平均持仓时长")), ("streak", tr("最大连续亏损")), ("fees", tr("手续费合计"))]


def fmt_hours(h: float) -> tuple[str, str]:
    if h <= 0:
        return "--", ""
    return (f"{h:.1f}", tr("小时")) if h < 48 else (f"{h / 24:.1f}", tr("天"))


def fmt_detail(d: dict, win_rate: float | None = None, n_trades: int | None = None) -> dict[str, tuple[str, str]]:
    """回测详情 → {tile: (主值, 副值)}；纯函数，便于测试。"""
    def ratio(v):
        return "--" if v is None else f"{v:.2f}"
    ann = d["annual"]
    return {
        "invest": (f"{d['invest']:,.2f}", "USDT"), "final": (f"{d['final']:,.2f}", "USDT"),
        "pnl": (f"{d['pnl']:+,.2f}", pct(d["pnl_pct"])), "annual": (pct(ann) if ann == ann and abs(ann) != float("inf") else "--", ""),
        "mdd": (f"-{d['mdd_abs']:,.2f}", f"-{d['mdd_pct'] * 100:.2f}%"),
        "sharpe": (ratio(d["sharpe"]), ""), "sortino": (ratio(d["sortino"]), ""), "calmar": (ratio(d["calmar"]), ""),
        "win": (f"{win_rate * 100:.0f}%" if win_rate is not None else "--", ""), "pf": (ratio(d["profit_factor"]), ""),
        "n": (str(n_trades) if n_trades is not None else "--", ""), "hold": fmt_hours(d["avg_hold_h"]),
        "streak": (str(d["max_consec_loss"]), tr("次")), "fees": (f"{d['fees']:,.2f}", "USDT"),
    }


class IndCard(QFrame):
    def __init__(self, st: IndicatorStrategy, res: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("stratCard"); self.st = st
        v = QVBoxLayout(self); v.setContentsMargins(16, 16, 16, 16); v.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(StrongBodyLabel(st.name, self)); head.addStretch(1)
        head.addWidget(CaptionLabel(f"{tr('内置') if st.builtin else tr('我的')} · {st.mode} · {tr('做多') if st.side == 'long' else tr('做空')}", self))
        v.addLayout(head)
        d = CaptionLabel(st.desc or (tr("脚本策略") if st.script.strip() else tr('开仓：{v0}', v0=st.entry.label())), self)
        d.setWordWrap(True); v.addWidget(d)
        mid = QHBoxLayout(); col = QVBoxLayout()
        self.retLabel = QLabel(pct(res["month_return"]), self)
        style_ret(self.retLabel, res['month_return'])
        col.addWidget(self.retLabel); col.addWidget(CaptionLabel(tr("回测月化收益"), self)); mid.addLayout(col)
        eq = res["equity"][::max(1, len(res["equity"]) // 80)]
        mid.addWidget(Sparkline(eq, self), 1); v.addLayout(mid)
        v.addWidget(ElidedCaption(tr('{v0} · 交易 {v1} 次 · 胜率 {v2:.0f}% · 回撤 {v3:.1f}%', v0=st.symbol, v1=res['n_trades'], v2=res['win_rate'] * 100, v3=res['max_drawdown'] * 100), self))
        foot = QHBoxLayout(); foot.setSpacing(8)
        foot.addWidget(CaptionLabel(tr("本地回测，不代表实盘"), self)); foot.addStretch(1)
        self.delBtn = DangerButton(tr("删除"), self); self.delBtn.setVisible(not st.builtin)
        self.detailBtn = PushButton(tr("详情"), self); self.paperBtn = PrimaryPushButton(tr("模拟运行"), self)
        self.liveBtn = PushButton(tr("实盘运行"), self)
        for b in (self.delBtn, self.detailBtn, self.liveBtn, self.paperBtn):
            foot.addWidget(b)
        v.addLayout(foot)


class IndicatorView(QWidget):
    HEAD = [tr("策略"), tr("交易对"), tr("投入"), tr("盈亏"), tr("状态"), tr("最近事件")]

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.lib = StrategyLibrary()
        self.manager = IndicatorBotManager()
        self.cards: list[IndCard] = []
        self.shown = []
        self.editing: IndicatorStrategy | None = None
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(16)
        top = QHBoxLayout(); top.setSpacing(8)
        top.addWidget(StrongBodyLabel(tr("指标策略"), self))
        self.seg = SegmentedWidget(self)
        for k, t in (("lib", tr("策略库")), ("edit", tr("编辑与回测")), ("run", tr("我的运行"))):
            self.seg.addItem(k, t)
        self.seg.setCurrentItem("lib"); top.addWidget(self.seg); top.addStretch(1)
        top.addWidget(BodyLabel(tr("投入 USDT"), self))
        self.investEdit = LineEdit(self); self.investEdit.setText("1000"); self.investEdit.setFixedWidth(100)
        top.addWidget(self.investEdit)
        self.newBtn = PrimaryPushButton(tr("新建策略"), self); self.newBtn.setIcon(FIF.ADD); top.addWidget(self.newBtn)
        v.addLayout(top)
        self.stack = QStackedWidget(self); v.addWidget(self.stack, 1)
        self._build_lib(); self._build_edit(); self._build_run()
        self.seg.currentItemChanged.connect(self._on_seg)
        self.newBtn.clicked.connect(self.new_strategy)
        self.refresh_lib()

    def invest(self) -> float:
        try:
            return float(self.investEdit.text())
        except ValueError:
            return 0.0

    def _on_seg(self, key):
        self.stack.setCurrentIndex(["lib", "edit", "run"].index(key))
        if key == "run":
            self.refresh_table()

    def show_tab(self, key: str):
        self.seg.setCurrentItem(key); self._on_seg(key)

    # ---------------- 策略库 ----------------
    def _build_lib(self):
        self.grid = CardFlow(); holder = self.grid
        sc = make_scroll(self); sc.setWidget(holder); sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        w = QWidget(); lv = QVBoxLayout(w); lv.setContentsMargins(0, 0, 0, 0); lv.setSpacing(8)
        lv.addWidget(sc, 1)
        lv.addWidget(CaptionLabel(DISCLAIMER, w))
        self.stack.addWidget(w)

    def refresh_lib(self):
        for c in self.cards:
            c.setParent(None); c.deleteLater()
        self.cards = []
        for i, st in enumerate(self.lib.all()):
            try:
                res = backtest(st, self.page.candles_for(st.symbol), 1000.0)
            except (ValueError, ScriptError):
                continue
            c = IndCard(st, res, self)
            c.detailBtn.clicked.connect(lambda _=False, s=st: self.open_detail(s))
            c.paperBtn.clicked.connect(lambda _=False, s=st: self.run_strategy(s, live=False))
            c.liveBtn.clicked.connect(lambda _=False, s=st: self.run_strategy(s, live=True))
            c.delBtn.clicked.connect(lambda _=False, s=st: self.delete_strategy(s))
            self.grid.addWidget(c, i // 2, i % 2); self.cards.append(c)
        for col in range(2):
            self.grid.setColumnStretch(col, 1)

    def delete_strategy(self, st: IndicatorStrategy):
        if self.confirm(tr("删除策略"), tr('确认从策略库删除“{v0}”？', v0=st.name)):
            self.lib.delete(st.name); self.refresh_lib()

    def confirm(self, title: str, text: str) -> bool:
        """二次确认（测试可替换）。"""
        box = MessageBox(title, text, self.window())
        box.yesButton.setText(tr("确认")); box.cancelButton.setText(tr("取消"))
        return bool(box.exec())

    def run_strategy(self, st: IndicatorStrategy, live: bool = False):
        if live:
            if not self.confirm(tr("实盘运行风险提示"), tr('“{v0}”将用真实资金自动下单，可能亏损全部投入。回测与历史收益不代表实盘结果。是否同意并继续？', v0=st.name)):
                return None
        try:
            bot = self.manager.create(st, self.invest(), live=live, agree_risk=live)
        except NotImplementedError as e:
            InfoBar.warning("实盘暂未开放", str(e), parent=self, duration=3500); return None
        except (ValueError, PermissionError) as e:
            InfoBar.error("无法运行", str(e), parent=self, duration=3000); return None
        bot.advance(self.page.candles_for(st.symbol), 0)
        self.show_tab("run"); self.refresh_table()
        return bot

    # ---------------- 编辑与回测 ----------------
    def _build_edit(self):
        body = QWidget(); body.setObjectName("indBody"); body.setStyleSheet("QWidget#indBody{background:transparent;}")
        bv = QVBoxLayout(body); bv.setContentsMargins(0, 0, 8, 0); bv.setSpacing(16)
        info = QFrame(body); info.setObjectName("botPanel")
        iv = QVBoxLayout(info); iv.setContentsMargins(16, 16, 16, 16); iv.setSpacing(8)
        r1 = QHBoxLayout(); r1.setSpacing(8)
        self.nameEdit = LineEdit(info); self.nameEdit.setPlaceholderText(tr("策略名称")); self.nameEdit.setFixedWidth(200)
        self.symBox = ComboBox(info); self.symBox.addItems(SYMBOLS); self.symBox.setFixedWidth(120)
        self.sideBox = ComboBox(info); self.sideBox.addItems([tr("做多"), tr("做空")]); self.sideBox.setFixedWidth(80)
        self.tpEdit = LineEdit(info); self.tpEdit.setText("0"); self.tpEdit.setFixedWidth(70)
        self.slEdit = LineEdit(info); self.slEdit.setText("0"); self.slEdit.setFixedWidth(70)
        self.modeSeg = SegmentedWidget(info); self.modeSeg.addItem("cond", tr("条件编辑")); self.modeSeg.addItem("script", tr("Python 脚本"))
        self.modeSeg.setCurrentItem("cond")
        for lab, w in ((tr("名称"), self.nameEdit), (tr("交易对"), self.symBox), (tr("方向"), self.sideBox),
                       (tr("止盈%"), self.tpEdit), (tr("止损%"), self.slEdit)):
            r1.addWidget(BodyLabel(lab, info)); r1.addWidget(w)
        r1.addStretch(1); r1.addWidget(self.modeSeg); iv.addLayout(r1)
        bv.addWidget(info)
        self.entryEd = GroupEditor(tr("开仓条件"), body); self.exitEd = GroupEditor(tr("平仓条件"), body)
        bv.addWidget(self.entryEd); bv.addWidget(self.exitEd)
        self.scriptEdit = PlainTextEdit(body); self.scriptEdit.setPlainText(SCRIPT_TEMPLATE)
        self.scriptEdit.setMinimumHeight(220); self.scriptEdit.hide()
        bv.addWidget(self.scriptEdit)
        self.scriptHint = CaptionLabel(tr("脚本在受限环境运行：不允许 import / while / 下划线属性；on_bar(ctx) 返回 'buy'、'sell' 或 None"), body)
        self.scriptHint.hide(); bv.addWidget(self.scriptHint)
        btns = QHBoxLayout(); btns.setSpacing(8); btns.addStretch(1)
        self.btBtn = PrimaryPushButton(tr("运行回测"), body); self.saveBtn = PushButton(tr("保存到策略库"), body)
        self.runBtn = PushButton(tr("模拟运行"), body)
        for b in (self.btBtn, self.saveBtn, self.runBtn):
            btns.addWidget(b)
        bv.addLayout(btns)
        # 结果
        res = QFrame(body); res.setObjectName("botPanel")
        rv = QVBoxLayout(res); rv.setContentsMargins(16, 16, 16, 16); rv.setSpacing(8)
        self.statLabel = BodyLabel(tr("尚未回测"), res); rv.addWidget(self.statLabel)
        self.detailGrid = QGridLayout(); self.detailGrid.setSpacing(12)
        self.tiles: dict[str, StatTile] = {}
        for i, (k, title) in enumerate(DETAIL_TILES):
            t = StatTile(title, "--", "\u00a0", parent=res); self.tiles[k] = t
            self.detailGrid.addWidget(t, i // 5, i % 5)
        for c in range(5):
            self.detailGrid.setColumnStretch(c, 1)
        rv.addLayout(self.detailGrid)
        self.detailNote = CaptionLabel(tr("夏普/索提诺按K线周期年化（24×7，无风险利率 0）；回测与历史收益不代表实盘结果"), res)
        rv.addWidget(self.detailNote)
        self.signalChart = SignalChart(res); rv.addWidget(self.signalChart)
        self.eqBox = QFrame(res); self.eqBox.setObjectName("eqBox"); self.eqBox.setFixedHeight(150)
        eb = QVBoxLayout(self.eqBox); eb.setContentsMargins(1, 1, 1, 1)
        self.eqChart = LineChart({"series": [], "backgroundColor": "transparent"}, self.eqBox); eb.addWidget(self.eqChart)
        self._style_eq(); qconfig.themeChanged.connect(lambda *_: self._style_eq())
        rv.addWidget(self.eqBox)
        self.tradeTable = TableWidget(res)
        self.tradeTable.setColumnCount(5); self.tradeTable.setHorizontalHeaderLabels(["#", tr("开仓价"), tr("平仓价"), tr("收益"), tr("原因")])
        self.tradeTable.setBorderVisible(True); self.tradeTable.setBorderRadius(8)
        self.tradeTable.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tradeTable.verticalHeader().hide(); self.tradeTable.verticalHeader().setDefaultSectionSize(32)
        self.tradeTable.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tradeTable.setMinimumHeight(180)
        rv.addWidget(self.tradeTable)
        bv.addWidget(res)
        sc = make_scroll(self); sc.setWidget(body); sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.stack.addWidget(sc)
        self.modeSeg.currentItemChanged.connect(self._on_mode)
        self.btBtn.clicked.connect(self.run_backtest)
        self.saveBtn.clicked.connect(self.save_strategy)
        self.runBtn.clicked.connect(lambda: self.run_strategy(self.read_strategy()) if self._valid_read() else None)
        self.new_strategy(switch=False)

    def _style_eq(self):
        self.eqBox.setStyleSheet(plot_box_qss("eqBox"))

    def _on_mode(self, key):
        script = key == "script"
        self.entryEd.setVisible(not script); self.exitEd.setVisible(not script)
        self.scriptEdit.setVisible(script); self.scriptHint.setVisible(script)

    def new_strategy(self, switch: bool = True):
        self.editing = None
        self.nameEdit.setText(tr("我的策略")); self.symBox.setCurrentIndex(0); self.sideBox.setCurrentIndex(0)
        self.tpEdit.setText("0"); self.slEdit.setText("5")
        self.entryEd.set(Group("and", [Cond(op_of("MA", n=10), "cross_up", op_of("MA", n=30))]))
        self.exitEd.set(Group("and", [Cond(op_of("MA", n=10), "cross_down", op_of("MA", n=30))]))
        self.scriptEdit.setPlainText(SCRIPT_TEMPLATE); self.modeSeg.setCurrentItem("cond"); self._on_mode("cond")
        if switch:
            self.show_tab("edit")

    def load_strategy(self, st: IndicatorStrategy):
        self.editing = st
        self.nameEdit.setText(st.name + (tr("（副本）") if st.builtin else ""))
        self.symBox.setCurrentIndex(SYMBOLS.index(st.symbol) if st.symbol in SYMBOLS else 0)
        self.sideBox.setCurrentIndex(0 if st.side == "long" else 1)
        self.tpEdit.setText(f"{st.tp:g}"); self.slEdit.setText(f"{st.sl:g}")
        self.entryEd.set(st.entry); self.exitEd.set(st.exit)
        if st.script.strip():
            self.scriptEdit.setPlainText(st.script); self.modeSeg.setCurrentItem("script"); self._on_mode("script")
        else:
            self.modeSeg.setCurrentItem("cond"); self._on_mode("cond")

    def open_detail(self, st: IndicatorStrategy):
        self.load_strategy(st); self.show_tab("edit"); self.run_backtest()

    def read_strategy(self) -> IndicatorStrategy:
        script = self.scriptEdit.toPlainText() if self.modeSeg.currentRouteKey() == "script" else ""
        st = IndicatorStrategy(self.nameEdit.text().strip(), SYMBOLS[self.symBox.currentIndex()],
                               "long" if self.sideBox.currentIndex() == 0 else "short",
                               self.entryEd.get(), self.exitEd.get(), float(self.tpEdit.text() or 0),
                               float(self.slEdit.text() or 0), script)
        return st.validate()

    def _valid_read(self) -> bool:
        try:
            self.read_strategy(); return True
        except (ValueError, ScriptError) as e:
            InfoBar.error("策略无效", str(e), parent=self, duration=4000); return False

    def run_backtest(self):
        try:
            st = self.read_strategy()
            cs = self.page.candles_for(st.symbol)
            r = backtest(st, cs, self.invest() or 1000.0)
        except (ValueError, ScriptError) as e:
            self.statLabel.setText(tr('策略无效：{v0}', v0=e))
            InfoBar.error("策略无效", str(e), parent=self, duration=4000); return None
        self.last_result = r
        self.statLabel.setText(tr('收益率 {v0} · 月化 {v1} · 胜率 {v2:.0f}% · 最大回撤 {v3:.1f}% · 交易 {v4} 次 · 手续费 {v5:,.2f}\u3000（{v6}）', v0=pct(r['return']), v1=pct(r['month_return']), v2=r['win_rate'] * 100, v3=r['max_drawdown'] * 100, v4=r['n_trades'], v5=r['fees'], v6=DISCLAIMER))
        self._win, self._n = r["win_rate"], r["n_trades"]
        self.fill_detail(r["detail"])
        self.signalChart.set_data(cs, r["marks"])
        eq = r["equity"]
        self.eqChart.set_option({"backgroundColor": "transparent",
                                 "xAxis": {"type": "category", "data": list(range(len(eq)))},
                                 "yAxis": {"min": min(eq) * 0.995, "max": max(eq) * 1.005},
                                 "series": [{"name": tr("资金曲线"), "data": eq, "smooth": True, "areaStyle": {}}]})
        self.tradeTable.setRowCount(len(r["trades"]))
        for i, t in enumerate(r["trades"]):
            vals = [str(i + 1), f"{t['entry']:,.4f}", f"{t['exit']:,.4f}", pct(t["pnl_pct"]), t["why"]]
            for c, s in enumerate(vals):
                it = QTableWidgetItem(s)
                if c in (1, 2, 3):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if c == 3:
                    it.setForeground(QColor(color_for(t["pnl_pct"])))
                self.tradeTable.setItem(i, c, it)
        return r

    def fill_detail(self, d: dict):
        """回测详情磁贴：金额类按 USDT 显示，盈亏/回撤带百分比，涨跌色随设置。"""
        def tone(v):
            return "up" if v > 0 else "down" if v < 0 else "neutral"
        f = fmt_detail(d, getattr(self, '_win', None), getattr(self, '_n', None))
        for k, t in self.tiles.items():
            val, sub = f[k]
            t.set_value(val, sub or "\u00a0", {"pnl": tone(d["pnl"]), "annual": tone(d["annual"]), "mdd": "down" if d["mdd_abs"] > 0 else "neutral",
                                   "sharpe": tone(d["sharpe"]), "sortino": tone(d["sortino"])}.get(k, "neutral"))

    def save_strategy(self):
        try:
            st = self.read_strategy()
            self.lib.save(st)
        except (ValueError, ScriptError) as e:
            InfoBar.error("无法保存", str(e), parent=self, duration=4000); return None
        InfoBar.success(tr("已保存到策略库"), st.name, parent=self, duration=2000)
        self.refresh_lib()
        return st

    # ---------------- 我的运行 ----------------
    def _build_run(self):
        w = QWidget(); v = QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(8)
        self.table = TableWidget(w); self.table.setColumnCount(len(self.HEAD)); self.table.setHorizontalHeaderLabels(self.HEAD)
        self.table.setBorderVisible(True); self.table.setBorderRadius(8)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide(); self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.empty = EmptyState(tr("暂无运行中的指标策略"), tr("在策略库点“模拟运行”"), w)
        self.tableBox = TableWithEmpty(self.table, self.empty, w)
        v.addWidget(self.tableBox, 1)
        btns = QHBoxLayout(); btns.addStretch(1)
        self.stopBtn = PushButton(tr("停止"), w); self.delBtn = DangerButton(tr("删除"), w)
        btns.addWidget(self.stopBtn); btns.addWidget(self.delBtn); v.addLayout(btns)
        self.stopBtn.clicked.connect(self.stop_selected); self.delBtn.clicked.connect(self.delete_selected)
        self.stack.addWidget(w)

    def refresh_table(self):
        self.shown = list(self.manager.bots)
        self.table.setRowCount(len(self.shown))
        for r, b in enumerate(self.shown):
            vals = [b.strategy.name, b.strategy.symbol, f"{b.invest:,.2f}", f"{b.pnl:+,.2f}",
                    tr("运行中") if b.state == "running" else tr("已停止"), b.logs[-1] if b.logs else ""]
            for c, s in enumerate(vals):
                it = QTableWidgetItem(s)
                if c in (2, 3):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if c == 3:
                    it.setForeground(QColor(color_for(b.pnl)))
                self.table.setItem(r, c, it)
        self.tableBox.update_state()

    def _selected(self):
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        return self.shown[rows[0].row()] if rows and rows[0].row() < len(self.shown) else None

    def stop_selected(self):
        b = self._selected()
        if b:
            self.manager.stop(b); self.refresh_table()

    def delete_selected(self):
        b = self._selected()
        if b and self.confirm(tr("删除运行"), tr('确认删除“{v0}”？', v0=b.title)):
            self.manager.remove(b); self.refresh_table()

    def tick(self):
        for b in self.manager.bots:
            if b.state == "running":
                b.advance(self.page.candles_for(b.strategy.symbol), 1)
        if self.stack.currentIndex() == 2:
            self.refresh_table()
