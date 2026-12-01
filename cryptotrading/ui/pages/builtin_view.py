# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""内置策略（F23h）：40 个策略卡片（搜索/分组）→ 单策略回测详情（K 线买卖点、权益曲线、指标、交易列表）→ 运行机器人。

回测不代表实盘；机器人默认 OKX 模拟盘 1x，实盘需风险确认（本版仅开放模拟盘）。
"""
from __future__ import annotations
from cryptotrading.i18n import tr

import asyncio
from datetime import datetime

import pyqtgraph as pg
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QPainter, QPicture
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QStackedWidget, QVBoxLayout, QWidget
from qfluentwidgets import (ComboBox, InfoBar, LineEdit, MessageBox, PrimaryPushButton, PushButton, SearchLineEdit,
                            StrongBodyLabel)

from ... import strategies as st
from ...config import cfg as app_cfg
from ...config.paths import demo_enabled
from ...core import builtin_backtest as BB
from ...core.ft_backtest import DISCLAIMER
from ...core.strategy_exec import ExecItem, ExecStore, check_item
from ..signal_markers import build_markers
from ..theme import (Card, ElidedCaption, SectionHeader, StatTile, TableCard, label_qss, tokens as T)
from ..theme.flow import CardFlow
from ..theme.table import RIGHT, align_headers, bulk_fill, fill_row
from ..widgets import make_scroll
from .ft_backtest_page import QTableWidget, _dd, _num, _pct, candles_to_df

TRADE_HEADERS = [tr("方向"), tr("开仓时间"), tr("平仓时间"), tr("开仓价"), tr("平仓价"), tr("盈亏"), tr("原因")]
SYMBOLS = ["BTC-USDT", "ETH-USDT", "SOL-USDT", "BNB-USDT", "XRP-USDT", "DOGE-USDT"]
GROUPS = [("", tr("全部")), ("blackcat", tr("BlackCat 精选")), ("luxalgo", tr("LuxAlgo 精选"))]


class IndexTimeAxis(pg.AxisItem):
    """以 K 线序号为 x，刻度显示真实时间。"""

    def __init__(self, *a, **k):
        super().__init__(*a, **k); self._ts: list[int] = []

    def set_times(self, ts):
        self._ts = list(ts)

    def tickStrings(self, values, scale, spacing):
        out = []
        for v in values:
            i = int(round(v))
            out.append(datetime.fromtimestamp(self._ts[i] / 1000).strftime("%m-%d %H:%M") if 0 <= i < len(self._ts) else "")
        return out


class CandleItem(pg.GraphicsObject):
    """真正的蜡烛图（涨绿跌红）。"""

    def __init__(self, candles):
        super().__init__(); self.c = candles; self.pic = QPicture(); self._gen()

    def _gen(self):
        p = QPainter(self.pic); up, down = pg.mkColor("#2ebd85"), pg.mkColor("#f6465d")
        for i, c in enumerate(self.c):
            col = up if c.close >= c.open else down
            p.setPen(pg.mkPen(col)); p.setBrush(pg.mkBrush(col))
            p.drawLine(pg.QtCore.QPointF(i, c.low), pg.QtCore.QPointF(i, c.high))
            top, bot = max(c.open, c.close), min(c.open, c.close)
            p.drawRect(QRectF(i - 0.35, bot, 0.7, max(top - bot, (c.high - c.low) * 0.002 or 1e-9)))
        p.end()

    def paint(self, p, *a):
        p.drawPicture(0, 0, self.pic)

    def boundingRect(self):
        if not self.c:
            return QRectF()
        return QRectF(-1, min(c.low for c in self.c), len(self.c) + 1, max(c.high for c in self.c) - min(c.low for c in self.c))


def filter_strategies(query: str = "", group: str = "") -> list:
    q = query.strip().lower()
    return [s for s in st.list_strategies(group or None)
            if not q or q in s.name.lower() or q in s.key.lower() or q in s.display_name.lower() or q in s.rule.lower()]


def tooltip_text(info, width: int = 30) -> str:
    """悬停提示：中文名+英文名、分组、默认周期、完整规则（自动换行）。"""
    import textwrap
    rule = "\n".join(textwrap.wrap(info.rule or tr("（暂无规则说明）"), width=width, break_long_words=True)) if " " in (info.rule or "") else (info.rule or tr("（暂无规则说明）"))
    if not rule.count("\n") and len(rule) > width:
        rule = "\n".join(rule[i:i + width] for i in range(0, len(rule), width))
    return (tr('{v0}\n{v1}\n分组：{v2}\u3000默认周期：{v3}\n\n规则说明：\n{v4}', v0=info.name, v1=info.en_name, v2=info.group_label, v3=info.timeframe.upper(), v4=rule))


class BuiltinCard(QFrame):
    def __init__(self, info, parent=None):
        super().__init__(parent)
        self.setObjectName("stratCard"); self.info = info
        v = QVBoxLayout(self); v.setContentsMargins(T.SP_MD, T.SP_MD, T.SP_MD, T.SP_MD); v.setSpacing(T.SP_SM)
        head = QHBoxLayout()
        head.addWidget(StrongBodyLabel(info.display_name, self)); head.addStretch(1)
        tag = QLabel(f"{info.group_label} · {info.timeframe.upper()}", self); tag.setStyleSheet(label_qss("caption_sub"))
        head.addWidget(tag); v.addLayout(head)
        self.rule = ElidedCaption(info.summary_cn, self); v.addWidget(self.rule)
        self.rule.setToolTip("")  # 卡片自身已有完整提示，避免两层提示叠加
        self.setToolTip(tooltip_text(info)); self.setToolTipDuration(15000)
        from qfluentwidgets import ToolTipFilter, ToolTipPosition
        self._ttf = ToolTipFilter(self, 300, ToolTipPosition.TOP); self.installEventFilter(self._ttf)
        foot = QHBoxLayout(); foot.setSpacing(T.SP_SM); foot.addStretch(1)
        self.btBtn = PushButton(tr("回测"), self); self.botBtn = PrimaryPushButton(tr("运行机器人"), self)
        foot.addWidget(self.btBtn); foot.addWidget(self.botBtn); v.addLayout(foot)
        if info.error:
            self.btBtn.setEnabled(False); self.botBtn.setEnabled(False)


class BuiltinView(QWidget):
    def __init__(self, page=None, candle_fn=None, exec_store: ExecStore | None = None):
        super().__init__()
        self.page = page
        self.candle_fn = candle_fn          # async (symbol, period, bars) -> list[Candle]
        self.execStore = exec_store or ExecStore()
        self.key: str | None = None
        self.df = None
        self.result: dict | None = None
        self.error = ""
        self._items: list = []
        self.stack = QStackedWidget(self)
        root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0); root.addWidget(self.stack)
        self._build_list(); self._build_detail()
        self.refresh()

    # ---- 列表 ----
    def _build_list(self):
        w = QWidget(); v = QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(T.SP_MD)
        v.addWidget(SectionHeader(tr("内置策略"), tr("40 个翻转策略 · 默认 4H · 点“回测”查看买卖点与绩效")))
        row = QHBoxLayout(); row.setSpacing(T.SP_SM)
        self.search = SearchLineEdit(); self.search.setPlaceholderText(tr("搜索策略名称或规则")); self.search.setFixedWidth(280)
        self.groupBox = ComboBox(); self.groupBox.addItems([n for _, n in GROUPS]); self.groupBox.setFixedWidth(160)
        self.countLabel = QLabel(""); self.countLabel.setStyleSheet(label_qss("caption_sub"))
        for x in (self.search, self.groupBox, self.countLabel):
            row.addWidget(x)
        row.addStretch(1); v.addLayout(row)
        self.flow = CardFlow(card_height=150)
        self.scroll = make_scroll(w); self.scroll.setWidget(self.flow); v.addWidget(self.scroll, 1)
        self.search.textChanged.connect(lambda *_: self.refresh())
        self.groupBox.currentIndexChanged.connect(lambda *_: self.refresh())
        self.stack.addWidget(w)

    def refresh(self):
        for c in self.flow.cards():
            c.setParent(None); c.deleteLater()
        self.flow._cards = []
        data = filter_strategies(self.search.text(), GROUPS[max(0, self.groupBox.currentIndex())][0])
        for i, info in enumerate(data):
            c = BuiltinCard(info)
            c.btBtn.clicked.connect(lambda _=False, k=info.key: self.open_strategy(k))
            c.botBtn.clicked.connect(lambda _=False, k=info.key: self.run_bot(k))
            self.flow.addWidget(c, i // 3, i % 3)
        self.countLabel.setText(tr('共 {v0} 个', v0=len(data)))

    # ---- 详情 ----
    def _build_detail(self):
        w = QWidget(); outer = QVBoxLayout(w); outer.setContentsMargins(0, 0, 0, 0)
        sc = make_scroll(w); outer.addWidget(sc)
        body = QWidget(); body.setStyleSheet("background: transparent;"); sc.setWidget(body)
        v = QVBoxLayout(body); v.setContentsMargins(0, 0, T.SP_SM, 0); v.setSpacing(T.SP_MD)
        top = QHBoxLayout()
        self.backBtn = PushButton(tr("← 返回列表")); self.backBtn.clicked.connect(lambda: self.stack.setCurrentIndex(0))
        self.title = SectionHeader(tr("回测"), "")
        top.addWidget(self.backBtn); top.addWidget(self.title, 1); v.addLayout(top)
        self.disclaimer = QLabel(DISCLAIMER); self.disclaimer.setWordWrap(True); self.disclaimer.setStyleSheet(label_qss("caption_sub"))
        v.addWidget(self.disclaimer)
        bar = Card(); g = QHBoxLayout(); g.setSpacing(T.SP_SM); g2 = QHBoxLayout(); g2.setSpacing(T.SP_SM)
        bar.body.addLayout(g); bar.body.addLayout(g2)
        self.symbolBox = ComboBox(); self.symbolBox.addItems(SYMBOLS); self.symbolBox.setFixedWidth(120)
        self.periodBox = ComboBox(); self.periodBox.addItems([p.upper() for p in BB.PERIODS]); self.periodBox.setFixedWidth(80)
        self.periodBox.setCurrentIndex(BB.PERIODS.index("4h"))
        self.rangeBox = ComboBox(); self.rangeBox.addItems([n for n, _ in BB.RANGES]); self.rangeBox.setFixedWidth(110)
        self.rangeBox.setCurrentIndex(2)
        self.edits = {}
        for lab, key, val in ((tr("本金"), "invest", "1000"), (tr("手续费%"), "fee", "0.05"), (tr("滑点%"), "slip", "0"),
                              (tr("止损%"), "sl", ""), (tr("止盈%"), "tp", "")):
            e = LineEdit(); e.setText(val); e.setFixedWidth(76); e.setPlaceholderText(tr("关") if key in ("sl", "tp") else "")
            self.edits[key] = e
        self.runBtn = PrimaryPushButton(tr("运行回测")); self.runBtn.setFixedWidth(100)
        self.runBtn.clicked.connect(self._on_run_clicked)
        for lab, wd in ((tr("币种"), self.symbolBox), (tr("周期"), self.periodBox), (tr("范围"), self.rangeBox)):
            g.addWidget(QLabel(lab)); g.addWidget(wd)
        g.addStretch(1)
        for lab, key in ((tr("本金"), "invest"), (tr("手续费%"), "fee"), (tr("滑点%"), "slip"), (tr("止损%"), "sl"), (tr("止盈%"), "tp")):
            g2.addWidget(QLabel(lab)); g2.addWidget(self.edits[key])
        g2.addStretch(1); g2.addWidget(self.runBtn); v.addWidget(bar)
        self.statusLabel = QLabel(""); self.statusLabel.setWordWrap(True); v.addWidget(self.statusLabel)

        tiles = QHBoxLayout(); tiles.setSpacing(T.SP_MD); tiles2 = QHBoxLayout(); tiles2.setSpacing(T.SP_MD)
        names = (("final", tr("期末权益")), ("pnl", tr("总收益率")), ("annual", tr("年化")), ("mdd", tr("最大回撤")), ("sharpe", tr("夏普")),
                 ("win", tr("胜率")), ("trades", tr("交易数")))
        self.tiles = {k: StatTile(t) for k, t in names}
        for i, t in enumerate(self.tiles.values()):
            (tiles if i < 4 else tiles2).addWidget(t)
        tiles2.addStretch(1) if False else None
        v.addLayout(tiles); v.addLayout(tiles2)
        self.klinePlot = pg.PlotWidget(axisItems={"bottom": IndexTimeAxis("bottom")}); self.klinePlot.setFixedHeight(300); self.klinePlot.showGrid(x=True, y=True, alpha=0.15)
        self.eqPlot = pg.PlotWidget(axisItems={"bottom": IndexTimeAxis("bottom")}); self.eqPlot.setFixedHeight(200); self.eqPlot.showGrid(x=True, y=True, alpha=0.15)
        self.eqCurve = self.eqPlot.plot([], pen=pg.mkPen(T.ECHARTS_COLORS[0], width=2))
        self._eqText = pg.TextItem(anchor=(0, 1), color=T.palette().text, fill=pg.mkBrush(T.palette().card), border=pg.mkPen(T.palette().text_mute))
        self._eqText.setVisible(False); self.eqPlot.addItem(self._eqText, ignoreBounds=True)
        self._eqLine = pg.InfiniteLine(angle=90, pen=pg.mkPen(T.palette().text_mute, style=Qt.DashLine)); self._eqLine.setVisible(False)
        self.eqPlot.addItem(self._eqLine, ignoreBounds=True)
        self._proxies = [pg.SignalProxy(self.klinePlot.scene().sigMouseMoved, rateLimit=40, slot=lambda a: self._on_move("k", a[0])),
                         pg.SignalProxy(self.eqPlot.scene().sigMouseMoved, rateLimit=40, slot=lambda a: self._on_move("e", a[0]))]
        v.addWidget(SectionHeader(tr("K 线与买卖点"), tr("绿 ▲B 做多开仓，红 ▼S 做空开仓")))
        kc = Card(padding=T.SP_SM); kc.body.addWidget(self.klinePlot); v.addWidget(kc)
        v.addWidget(SectionHeader(tr("权益曲线")))
        ec = Card(padding=T.SP_SM); ec.body.addWidget(self.eqPlot); v.addWidget(ec)
        self.tradeTable = QTableWidget(0, len(TRADE_HEADERS)); self.tradeTable.setHorizontalHeaderLabels(TRADE_HEADERS)
        self.tradeCard = TableCard(self.tradeTable, tr("暂无交易"), tr("运行回测后显示"))
        self.tradeCard.setFixedHeight(8 * T.ROW_H + 64); align_headers(self.tradeTable, TRADE_HEADERS)
        v.addWidget(SectionHeader(tr("交易列表"))); v.addWidget(self.tradeCard)
        foot = QHBoxLayout(); foot.addStretch(1)
        self.botBtn = PrimaryPushButton(tr("运行机器人（OKX 模拟盘 1x）")); self.botBtn.setMinimumWidth(260); self.botBtn.setMinimumHeight(36); self.botBtn.clicked.connect(lambda: self.run_bot(self.key))
        foot.addWidget(self.botBtn); v.addLayout(foot); v.addSpacing(T.SP_LG); v.addStretch(1)
        self.stack.addWidget(w)
        from ..theme.components import _on_theme
        self._style(); _on_theme(self, lambda *_: self._style())

    def _style(self):
        p = T.palette()
        for pl in (self.klinePlot, self.eqPlot):
            pl.setBackground(p.card)
            for ax in ("left", "bottom"):
                pl.getAxis(ax).setTextPen(p.text_sub)

    def clear_result(self):
        """清除上一次回测的全部数据（进入回测页、点击运行回测时都先调用）。"""
        self.df = None; self.result = None; self.error = ""
        self._candles = []; self._trades = []
        for t in self.tiles.values():
            t.valueLabel.setToolTip(""); t.set_value("--")
        self.eqCurve.setData([], [])
        self._eqText.setVisible(False); self._eqLine.setVisible(False)
        self.klinePlot.clear()
        self._hoverText = None
        for pw in (self.klinePlot, self.eqPlot):
            ax = pw.getAxis("bottom")
            if isinstance(ax, IndexTimeAxis):
                ax.set_times([])
        self.tradeTable.setRowCount(0); self.tradeCard.update_state()
        self.statusLabel.setText("")

    def open_strategy(self, key: str):
        self.key = key
        self.clear_result()
        info = st.load_all()[key]
        self.title.titleLabel.setText(info.display_name) if hasattr(self.title, "titleLabel") else None
        if hasattr(self.title, "subLabel"):
            self.title.subLabel.setText(f"{info.group_label} · {info.rule}"[:120]); self.title.subLabel.setVisible(True)
        self.stack.setCurrentIndex(1)

    def period(self) -> str:
        return BB.PERIODS[max(0, self.periodBox.currentIndex())]

    def symbol(self) -> str:
        return self.symbolBox.currentText()

    def bars(self) -> int:
        return BB.bars_for(self.period(), BB.RANGES[max(0, self.rangeBox.currentIndex())][1])

    def _on_run_clicked(self, _checked=False):
        asyncio.ensure_future(self.run_async())

    def _set_status(self, text: str, error: bool = False):
        self.error = text if error else ""
        self.statusLabel.setText(text)
        self.statusLabel.setStyleSheet("color:#f6465d;" if error else label_qss("caption_sub"))

    async def _load(self):
        if self.candle_fn:
            return await self.candle_fn(self.symbol(), self.period(), self.bars())
        if demo_enabled():
            from ...core.datahub import demo_candles
            return demo_candles(self.symbol(), self.period(), self.bars())
        from ...exchanges import create_adapter
        ad = create_adapter("okx", app_cfg.proxy_url())
        return await BB.fetch_history(ad, self.symbol(), self.period(), self.bars())

    async def run_async(self):
        if not self.key:
            return
        try:
            c = BB.parse_cfg(*(self.edits[k].text() for k in ("invest", "fee", "slip", "sl", "tp")))
        except ValueError as e:
            self._set_status(str(e), True); return
        self.clear_result()
        self.runBtn.setEnabled(False); self._set_status(tr("正在拉取 K 线…"))
        try:
            candles = await self._load()
            if len(candles) < 60:
                raise ValueError(tr('K 线不足（{v0} 根），无法回测', v0=len(candles)))
            self.show_result(candles, c)
        except Exception as e:  # noqa: BLE001
            self._set_status(tr('回测失败：{v0}', v0=e), True)
        finally:
            self.runBtn.setEnabled(True)

    @bulk_fill("tradeTable")
    def show_result(self, candles, cfg):
        self.df = candles_to_df(candles)
        res = BB.run(self.key, self.df, cfg)
        self.result = res; m = res["metrics"]
        self._set_status(tr('{v0} {v1} · {v2} 根 K 线 · 数据源 {v3}', v0=self.symbol(), v1=self.period().upper(), v2=len(candles), v3=tr('演示数据') if demo_enabled() and (not self.candle_fn) else 'OKX'))
        vals = {"final": f"{m['final']:.2f}", "pnl": _pct(m["pnl_pct"]), "annual": _pct(m["annual"], 1), "mdd": _dd(m["mdd_pct"]),
                "sharpe": _num(m["sharpe"]), "win": _pct(m["win_rate"], 0), "trades": str(m["trades"])}
        for k, t in self.tiles.items():
            v_ = vals[k]
            if len(v_) > 12:
                t.valueLabel.setToolTip(v_); v_ = v_[:11] + "…"
            t.set_value(v_)
        eq = res["equity"]; self.eqCurve.setData(list(range(len(eq))), list(eq))
        self._draw_kline(candles, res["trades"])
        self.eqPlot.addItem(self._eqText, ignoreBounds=True) if self._eqText.scene() is None else None
        t = self.tradeTable; t.setRowCount(0)
        fmt = lambda ms: datetime.fromtimestamp(ms / 1000).strftime("%m-%d %H:%M")
        for i, td in enumerate(res["trades"]):
            t.insertRow(i)
            fill_row(t, i, [tr("做多") if td["side"] > 0 else tr("做空"), fmt(td["open_ts"]), fmt(td["close_ts"]),
                            f"{td['entry']:.4f}", f"{td['exit']:.4f}", f"{td['pnl']:+.2f}", td["reason"]],
                     TRADE_HEADERS, color_cols=(tr("盈亏"),))
        from PySide6.QtWidgets import QHeaderView
        t.horizontalHeader().setSectionResizeMode(len(TRADE_HEADERS) - 1, QHeaderView.ResizeMode.ResizeToContents)
        self.tradeCard.update_state()

    def _draw_kline(self, candles, trades):
        pl = self.klinePlot; pl.clear()
        self._candles = list(candles); self._trades = list(trades)
        pl.addItem(CandleItem(self._candles))
        for it in build_markers(BB.markers_from_trades(trades), candles):
            pl.addItem(it)
        self._hoverText = pg.TextItem(anchor=(0, 0), color=T.palette().text, fill=pg.mkBrush(T.palette().card_alt if hasattr(T.palette(), "card_alt") else T.palette().card),
                                      border=pg.mkPen(T.palette().text_mute))
        self._hoverText.setZValue(100); self._hoverText.setVisible(False); pl.addItem(self._hoverText, ignoreBounds=True)
        for pw, axt in ((self.klinePlot, self._candles), (self.eqPlot, self._candles)):
            ax = pw.getAxis("bottom")
            if isinstance(ax, IndexTimeAxis):
                ax.set_times([c.ts for c in axt])
        pl.enableAutoRange()

    def hover_info(self, x: float) -> str:
        """K 线悬停文字（OHLC + 该根上的买卖点详情）。"""
        c_ = getattr(self, "_candles", None)
        if not c_:
            return ""
        i = int(round(x))
        if i < 0 or i >= len(c_):
            return ""
        c = c_[i]
        t = datetime.fromtimestamp(c.ts / 1000).strftime("%Y-%m-%d %H:%M")
        lines = [t, tr('开 {v0:.4f}  高 {v1:.4f}', v0=c.open, v1=c.high), tr('低 {v0:.4f}  收 {v1:.4f}', v0=c.low, v1=c.close)]
        for td in self._trades:
            if td["open_i"] == i:
                lines.append(tr('{v0} 开仓 @{v1:.4f}（反手信号）', v0=tr('▲B 做多') if td['side'] > 0 else tr('▼S 做空'), v1=td['entry']))
            if td["close_i"] == i and td["reason"] != "open":
                lines.append(tr('平仓 @{v0:.4f} 盈亏 {v1:+.2f}（{v2}）', v0=td['exit'], v1=td['pnl'], v2=td['reason']))
        return "\n".join(lines)

    def equity_hover(self, x: float) -> str:
        eq = getattr(self, "result", {}).get("equity") if getattr(self, "result", None) else None
        c_ = getattr(self, "_candles", None)
        if eq is None or not c_:
            return ""
        i = int(round(x))
        if i < 0 or i >= len(eq):
            return ""
        return tr('{v0}\n权益 {v1:.2f}', v0=datetime.fromtimestamp(c_[i].ts / 1000).strftime('%Y-%m-%d %H:%M'), v1=eq[i])

    def _on_move(self, which, pos):
        pw = self.klinePlot if which == "k" else self.eqPlot
        vb = pw.getPlotItem().vb
        if not pw.sceneBoundingRect().contains(pos):
            return
        pt = vb.mapSceneToView(pos)
        if which == "k":
            txt = self.hover_info(pt.x()); tip = self._hoverText
        else:
            txt = self.equity_hover(pt.x()); tip = self._eqText
            self._eqLine.setPos(pt.x()); self._eqLine.setVisible(bool(txt))
        if tip is None:
            return
        tip.setVisible(bool(txt))
        if txt:
            tip.setText(txt); tip.setPos(pt.x(), pt.y())

    # ---- 机器人 ----
    def _confirm(self, title: str, text: str) -> bool:
        return MessageBox(title, text, self.window()).exec()

    def run_bot(self, key: str | None, confirm: bool = True, item: ExecItem | None = None) -> ExecItem | None:
        if not key:
            return None
        info = st.load_all()[key]
        detail = self.stack.currentIndex() == 1
        if item is None and not confirm:
            from .bot_dialog import build_item
            item, err = build_item("okx-demo", key, self.symbol() if detail else "BTC-USDT", self.period() if detail else "4h",
                                   float(self.edits["invest"].text() or 100) if detail else 100.0)
            if err:
                InfoBar.error("无法运行", err, parent=self.window()); return None
        if item is None:
            from .bot_dialog import BotDialog
            dlg = BotDialog(info.name, SYMBOLS, self.symbol() if detail else "BTC-USDT", self.period() if detail else "4h",
                            float(self.edits["invest"].text() or 100) if detail else 100.0, self.window())
            dlg.strategy = key
            if not dlg.exec():
                return None
            item = dlg.item
        if item is None:
            return None
        if not self.execStore.add(item):
            InfoBar.warning("已在运行", "同账户同币种同策略的机器人已存在", parent=self.window()); return None
        if self.page is not None and hasattr(self.page, "execRunner"):
            self.page.execRunner.start(item)
        InfoBar.success(tr("已创建"), tr("机器人已出现在“我的机器人”"), parent=self.window())
        if self.page is not None:
            self.page.botsView.refresh()
            try:
                self.page.show_view(1)
            except Exception:  # noqa: BLE001
                pass
        return item
