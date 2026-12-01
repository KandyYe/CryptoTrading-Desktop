# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""策略页（F20c）：策略广场 + 我的机器人。回测收益仅来自本地回测。"""
from __future__ import annotations
from cryptotrading.i18n import tr

import threading
import time

from PySide6.QtCore import Qt, QTimer, QPointF
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF, QIntValidator
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import QSizePolicy
from PySide6.QtWidgets import (QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QStackedWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget, QHeaderView, QAbstractItemView)
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, ComboBox, ListWidget, MessageBox, PlainTextEdit,
                            TableWidget, qconfig,
                            PrimaryPushButton, PushButton, SegmentedWidget, StrongBodyLabel, SubtitleLabel, InfoBar, LineEdit)

from ...config.paths import demo_enabled
from ...core.datahub import demo_candles
from ...core.strategy_exec import ExecItem
from ...core.strategy.catalog import (BotManager, CATEGORIES, DISCLAIMER, PLATFORMS, StrategyTemplate, recommend)
from ..charts import LineChart
from ..theme.flow import CardFlow
from ..widgets import DangerButton, EmptyState, TableWithEmpty, make_scroll, plot_box_qss
from .assets_table import pnl_colors
from ..theme import ElidedCaption, PAGE_MARGINS, mono_font, page_title, tokens as T, updown_colors

def strategy_qss() -> str:
    """策略页卡片样式：全部取自设计令牌（F21d），随深浅主题重新生成。"""
    p = T.palette()
    return (f"QFrame#stratCard,QFrame#botPanel{{border-radius:{T.RADIUS_LG}px;border:1px solid {p.border};"
            f"background:{p.card};}}"
            f"QFrame#stratCard:hover{{border:1px solid {p.accent};background:{p.card_hover};}}")


def _updown() -> tuple[str, str]:
    return updown_colors()


class _Amount(LineEdit):
    """金额输入（整数 USDT），接口兼容 SpinBox 的 setRange/setValue/value。"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setValidator(QIntValidator(1, 10**9, self))
        self.setText("1000")

    def setRange(self, lo, hi): ...

    def setValue(self, v): self.setText(str(int(v)))

    def value(self) -> int:
        try:
            return max(1, int(self.text()))
        except ValueError:
            return 1


class Sparkline(QWidget):
    def __init__(self, data, parent=None):
        super().__init__(parent)
        self.data = list(data); self.setFixedHeight(64); self.setMinimumWidth(120)

    def paintEvent(self, _):
        if len(self.data) < 2:
            return
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        lo, hi = min(self.data), max(self.data); span = (hi - lo) or 1.0
        w, h = self.width() - 4, self.height() - 8
        pts = [QPointF(2 + i * w / (len(self.data) - 1), 4 + h - (v - lo) / span * h) for i, v in enumerate(self.data)]
        up, down = _updown()
        col = QColor(up if self.data[-1] >= self.data[0] else down)
        fill = QColor(col); fill.setAlpha(40)
        poly = QPolygonF(pts + [QPointF(pts[-1].x(), self.height()), QPointF(pts[0].x(), self.height())])
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(fill); p.drawPolygon(poly)
        p.setPen(QPen(col, 2)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawPolyline(QPolygonF(pts))


def pct(v: float) -> str:
    return f"{v * 100:+.2f}%"


def color_for(v: float) -> str:
    up, down = pnl_colors()
    return up if v >= 0 else down


def style_ret(label, v: float):
    """大号等宽收益率（28px，涨跌色），推荐卡/策略卡共用。"""
    f = mono_font(T.FS_DISPLAY, True)
    label.setFont(f)
    label.setStyleSheet(f"color:{color_for(v)};background:transparent;")
    # F22e：宽度不得小于最宽收益率文本，Sparkline 只取剩余宽度，不挤压/覆盖文字
    label.setMinimumWidth(QFontMetrics(f).horizontalAdvance("+999.99%") + 4)
    label.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred)


class RunDialog(QDialog):
    """“我要投入 N USDT”：选账户、风险协议；模式默认模拟，实盘需勾选协议且本阶段未接入。"""

    def __init__(self, tpl: StrategyTemplate, invest: float, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr('运行：{v0}', v0=tpl.title))
        self.setMinimumWidth(380)
        v = QVBoxLayout(self); v.setSpacing(10)
        v.addWidget(StrongBodyLabel(f"{tpl.title}（{tpl.symbol}）", self))
        v.addWidget(CaptionLabel(tpl.desc, self))
        row = QHBoxLayout(); row.addWidget(BodyLabel(tr("我要投入"), self))
        self.investSpin = _Amount(self); self.investSpin.setRange(1, 10**9); self.investSpin.setValue(int(invest))
        row.addWidget(self.investSpin, 1); row.addWidget(BodyLabel("USDT", self)); v.addLayout(row)
        row = QHBoxLayout(); row.addWidget(BodyLabel(tr("运行账户"), self))
        self.accountBox = ComboBox(self); self.accountBox.addItems([tr("纸面模拟（本地撮合）")])
        row.addWidget(self.accountBox, 1); v.addLayout(row)
        row = QHBoxLayout(); row.addWidget(BodyLabel(tr("运行模式"), self))
        self.modeBox = ComboBox(self); self.modeBox.addItems([tr("模拟（默认）"), tr("实盘（尚未开放）")])
        row.addWidget(self.modeBox, 1); v.addLayout(row)
        self.riskCheck = CheckBox(tr("我已阅读并同意风险协议：策略可能亏损，回测不代表实盘"), self)
        v.addWidget(self.riskCheck)
        v.addWidget(CaptionLabel(DISCLAIMER + tr("；程序需保持运行，建议关闭系统休眠。"), self))
        btns = QHBoxLayout(); btns.addStretch(1)
        self.cancelBtn = PushButton(tr("取消"), self); self.okBtn = PrimaryPushButton(tr("运行"), self)
        self.cancelBtn.clicked.connect(self.reject); self.okBtn.clicked.connect(self._ok)
        btns.addWidget(self.cancelBtn); btns.addWidget(self.okBtn); v.addLayout(btns)

    def _ok(self):
        if not self.riskCheck.isChecked():
            InfoBar.warning("请先同意风险协议", "", parent=self, duration=2000)
            return
        if self.modeBox.currentIndex() == 1:
            InfoBar.warning("实盘尚未开放", "当前仅支持模拟运行", parent=self, duration=2500)
            return
        self.accept()

    def values(self) -> tuple[float, str]:
        return self.investSpin.value(), tr("纸面模拟")


class StrategyCard(QFrame):
    def __init__(self, card: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("stratCard"); self.card = card
        t: StrategyTemplate = card["tpl"]
        v = QVBoxLayout(self); v.setContentsMargins(T.SP_MD, T.SP_MD, T.SP_MD, T.SP_MD); v.setSpacing(T.SP_SM)
        head = QHBoxLayout()
        head.addWidget(StrongBodyLabel(t.title, self)); head.addStretch(1)
        tag = CaptionLabel(" · ".join(t.tags), self); head.addWidget(tag)
        v.addLayout(head)
        v.addWidget(ElidedCaption(f"{t.symbol} · {t.category}", self))
        mid = QHBoxLayout()
        col = QVBoxLayout()
        self.retLabel = QLabel(pct(card["month_return"]), self)
        style_ret(self.retLabel, card["month_return"])
        col.addWidget(self.retLabel); col.addWidget(CaptionLabel(tr("回测月化收益"), self))
        mid.addLayout(col)
        eq = card["equity"][::max(1, len(card["equity"]) // 80)]
        self.chart = Sparkline(eq, self)
        mid.addWidget(self.chart, 1); v.addLayout(mid)
        v.addWidget(ElidedCaption(tr('胜率 {v0:.0f}% · 最大回撤 {v1:.1f}% · 回测 {v2:.0f} 天', v0=card['win_rate'] * 100, v1=card['max_drawdown'] * 100, v2=card['days']), self))
        foot = QHBoxLayout()
        foot.addWidget(CaptionLabel(DISCLAIMER, self)); foot.addStretch(1)
        self.runBtn = PrimaryPushButton(tr("运行"), self); foot.addWidget(self.runBtn)
        v.addLayout(foot)


class SquareView(QWidget):
    def __init__(self, page: "StrategyPage"):
        super().__init__()
        self.page = page
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(10)
        row = QHBoxLayout()
        row.addWidget(BodyLabel(tr("我要投入"), self))
        self.investSpin = _Amount(self); self.investSpin.setRange(1, 10**9); self.investSpin.setValue(1000)
        self.investSpin.setFixedWidth(200)
        row.addWidget(self.investSpin); row.addWidget(BodyLabel("USDT", self)); row.addStretch(1)
        self.favCheck = CheckBox(tr("仅看自选"), self); row.addWidget(self.favCheck)
        self.platBox = ComboBox(self); self.platBox.addItems([tr("全部平台")] + PLATFORMS)
        row.addWidget(self.platBox)
        v.addLayout(row)
        self.catSeg = SegmentedWidget(self)
        self.catSeg.addItem("", tr("全部")); self.catSeg.items[""].setText(tr("全部"))
        for c in CATEGORIES:
            self.catSeg.addItem(c, c)
        self.catSeg.setCurrentItem(""); self.category = ""
        self.catSeg.currentItemChanged.connect(self._on_cat)
        v.addWidget(self.catSeg)
        self.grid = CardFlow(); holder = self.grid
        self.scroll = make_scroll(self); self.scroll.setWidget(holder)
        v.addWidget(self.scroll, 1)
        self.emptyLabel = BodyLabel(tr("没有符合条件的策略"), self); self.emptyLabel.hide()
        v.addWidget(self.emptyLabel)
        self.favCheck.stateChanged.connect(lambda *_: self.refresh())
        self.platBox.currentIndexChanged.connect(lambda *_: self.refresh())
        self.cards: list[StrategyCard] = []
        self.refresh()

    def _on_cat(self, key):
        self.category = key or ""
        self.refresh()

    def refresh(self):
        for c in self.cards:
            c.setParent(None); c.deleteLater()
        self.cards = []
        favs = self.page.favorite_symbols() if self.favCheck.isChecked() else None
        data = recommend(self.page.candles_for, 1000.0, self.category, favs)
        for i, d in enumerate(data):
            c = StrategyCard(d, self)
            c.runBtn.clicked.connect(lambda _=False, d=d: self.page.run_template(d["tpl"], self.investSpin.value()))
            self.grid.addWidget(c, i // 3, i % 3)
            self.cards.append(c)
        for col in range(3):
            self.grid.setColumnStretch(col, 1)
        self.emptyLabel.setVisible(not data)


class BotsView(QWidget):
    HEAD = [tr("策略"), tr("交易对"), tr("状态"), tr("投入"), tr("盈亏"), tr("收益率")]
    DETAIL_H = 180

    def __init__(self, page: "StrategyPage"):
        super().__init__()
        self.page = page
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(10)
        self.seg = SegmentedWidget(self)
        self.seg.addItem("all", tr("全部")); self.seg.addItem("running", tr("运行中")); self.seg.addItem("stopped", tr("已停止"))
        self.seg.setCurrentItem("all"); self.filter = "all"
        self.seg.currentItemChanged.connect(self._on_filter)
        v.addWidget(self.seg)
        self.table = TableWidget(self)
        self.table.setColumnCount(len(self.HEAD)); self.table.setHorizontalHeaderLabels(self.HEAD)
        self.table.setBorderVisible(True); self.table.setBorderRadius(8)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide(); self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._show_detail)
        self.empty = EmptyState(tr("暂无机器人"), tr("去策略广场创建"), self)
        self.tableBox = TableWithEmpty(self.table, self.empty, self)
        v.addWidget(self.tableBox, 3)
        self.execLabel = CaptionLabel("", self); v.addWidget(self.execLabel)
        panel = QFrame(self); panel.setObjectName("botPanel")
        pv = QVBoxLayout(panel); pv.setContentsMargins(T.SP_MD, T.SP_MD, T.SP_MD, T.SP_MD); pv.setSpacing(T.SP_SM)
        self.detailTitle = StrongBodyLabel(tr("选择一个机器人查看详情"), panel); pv.addWidget(self.detailTitle)
        self.paramLabel = CaptionLabel("", panel); pv.addWidget(self.paramLabel)
        body = QHBoxLayout(); body.setSpacing(16)
        self.plotBox = QFrame(panel); self.plotBox.setObjectName("plotBox"); self.plotBox.setFixedHeight(self.DETAIL_H)
        pb = QVBoxLayout(self.plotBox); pb.setContentsMargins(1, 1, 1, 1)
        self.chart = LineChart({"series": [], "backgroundColor": "transparent"}, self.plotBox); pb.addWidget(self.chart)
        self._style_plot(); qconfig.themeChanged.connect(lambda *_: self._style_plot())
        body.addWidget(self.plotBox, 3)
        self.logBox = PlainTextEdit(panel); self.logBox.setReadOnly(True); self.logBox.setFixedHeight(self.DETAIL_H)
        self.logBox.setPlaceholderText(tr("暂无日志"))
        body.addWidget(self.logBox, 2); pv.addLayout(body)
        btns = QHBoxLayout(); btns.setSpacing(8); btns.addStretch(1)
        self.pauseBtn = PushButton(tr("暂停"), panel); self.stopBtn = PushButton(tr("停止"), panel)
        self.flatBtn = DangerButton(tr("停止并平仓"), panel); self.delBtn = DangerButton(tr("删除"), panel)
        for b in (self.pauseBtn, self.stopBtn, self.flatBtn, self.delBtn):
            btns.addWidget(b)
        pv.addLayout(btns); v.addWidget(panel, 2)
        self.pauseBtn.clicked.connect(self.toggle_pause)
        self.stopBtn.clicked.connect(lambda: self._act(False))
        self.flatBtn.clicked.connect(self.ask_flatten)
        self.delBtn.clicked.connect(self.ask_delete)
        self.shown = []
        self.refresh()

    def _style_plot(self):
        self.plotBox.setStyleSheet(plot_box_qss("plotBox"))

    def _on_filter(self, key):
        self.filter = key; self.refresh()

    def exec_items(self):
        try:
            return list(self.page.execStore.items)
        except AttributeError:
            return []

    def visible_bots(self):
        bots = self.page.manager.bots
        ex = self.exec_items()
        if self.filter == "running":
            return [b for b in bots if b.runner.state in ("running", "paused")] + [i for i in ex if i.status != "stopped"]
        if self.filter == "stopped":
            return [b for b in bots if b.runner.state not in ("running", "paused")] + [i for i in ex if i.status == "stopped"]
        return list(bots) + ex

    @staticmethod
    def exec_row(i):
        from ...strategies import load_all
        try:
            name = load_all()[i.strategy].name
        except Exception:  # noqa: BLE001
            name = i.strategy
        env = tr("模拟盘") if i.testnet else tr("实盘")
        stat = {"running": tr("运行中"), "paused": tr("已暂停"), "stopped": tr("已停止")}.get(i.status, i.status)
        pnl = i.realized + i.floating
        return [tr('{v0}（内置）', v0=name), f"{i.symbol} {i.period.upper()}", f"{stat} · {env}", f"{i.capital:,.2f}",
                f"{pnl:+,.2f}", pct(pnl / i.capital * 100 if i.capital else 0)], pnl

    def refresh(self):
        sel = self.selected()
        self.shown = self.visible_bots()
        self.table.setRowCount(len(self.shown))
        up, down = pnl_colors()
        mono = QFont("Consolas"); mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSizeF(self.table.font().pointSizeF() if self.table.font().pointSizeF() > 0 else 10)
        for r, b in enumerate(self.shown):
            if isinstance(b, ExecItem):
                vals, bpnl = self.exec_row(b)
            else:
                vals, bpnl = [b.title, b.runner.symbol, b.state, f"{b.invest:,.2f}", f"{b.pnl:+,.2f}", pct(b.pnl_pct)], b.pnl
            for c, s in enumerate(vals):
                it = QTableWidgetItem(s)
                it.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
                if c >= 3:
                    it.setFont(mono)
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if c >= 4:
                    it.setForeground(QColor(up if bpnl >= 0 else down))
                self.table.setItem(r, c, it)
            if b is sel:
                self.table.selectRow(r)
        self.tableBox.update_state()
        self._show_detail()
        self.execLabel.setText("")

    def selected(self):
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if rows and rows[0].row() < len(self.shown):
            return self.shown[rows[0].row()]
        return None

    def _show_detail(self):
        b = self.selected()
        has = b is not None
        for w in (self.pauseBtn, self.stopBtn, self.flatBtn, self.delBtn):
            w.setEnabled(has)
        if not has:
            self.detailTitle.setText(tr("选择一个机器人查看详情")); self.paramLabel.setText("")
            self.chart.set_option({"series": [], "backgroundColor": "transparent"}); self.logBox.clear()
            return
        if isinstance(b, ExecItem):
            return self._show_exec_detail(b)
        self.detailTitle.setText(f"{b.title} · {b.state} · {b.account}")
        self.paramLabel.setText(tr("参数：") + "，".join(f"{k}={v}" for k, v in b.runner.params.items()))
        self.pauseBtn.setText(tr("继续") if b.runner.state == "paused" else tr("暂停"))
        eq = b.equity[-200:] or [b.invest]
        self.chart.set_option({"backgroundColor": "transparent",
                               "xAxis": {"type": "category", "data": list(range(len(eq)))},
                               "series": [{"name": tr("资金曲线"), "data": eq, "smooth": True, "areaStyle": {}}]})
        self.logBox.setPlainText("\n".join(b.logs[-50:]))

    def _show_exec_detail(self, i):
        vals, _ = self.exec_row(i)
        side = {1: tr("多"), -1: tr("空"), 0: tr("空仓")}[i.pos]
        self.detailTitle.setText(f"{vals[0]} · {vals[2]} · {i.account_id}")
        sig = time.strftime("%m-%d %H:%M", time.localtime(i.last_signal_ts / 1000)) if i.last_signal_ts else tr("无")
        run = tr('{v0:.1f} 小时', v0=(time.time() - i.started_at) / 3600) if i.started_at else "-"
        self.paramLabel.setText(tr('参数：资金={v0}，杠杆={v1}x，{v2}，止损={v3}% ｜ 持仓：{v4} 数量 {v5:.6f} 均价 {v6} ｜ 已实现 {v7:+.2f} 浮动 {v8:+.2f} ｜ 运行 {v9} ｜ 最近信号 {v10}', v0=i.capital, v1=i.leverage, v2=i.margin_mode, v3=i.stop_loss_pct, v4=side, v5=i.held_qty, v6=i.entry or '-', v7=i.realized, v8=i.floating, v9=run, v10=sig))
        self.pauseBtn.setText(tr("继续") if i.status == "paused" else tr("暂停"))
        self.chart.set_option({"series": [], "backgroundColor": "transparent"})
        self.logBox.setPlainText("\n".join(self.page.execRunner.read_log(i, 200)))

    def toggle_pause(self):
        b = self.selected()
        if isinstance(b, ExecItem):
            r = self.page.execRunner
            (r.resume if b.status == "paused" else r.pause)(b)
            self.refresh(); return
        if b:
            (self.page.manager.resume if b.runner.state == "paused" else self.page.manager.pause)(b)
            self.refresh()

    def _act(self, flatten: bool):
        b = self.selected()
        if isinstance(b, ExecItem):
            self.page.execRunner.stop(b, flatten); self.refresh(); return
        if b:
            self.page.manager.stop(b, flatten); self.refresh()

    def confirm(self, title: str, text: str) -> bool:
        """危险操作二次确认（测试可替换）。"""
        box = MessageBox(title, text, self.window())
        box.yesButton.setText(tr("确认")); box.cancelButton.setText(tr("取消"))
        return bool(box.exec())

    def ask_flatten(self):
        b = self.selected()
        if b and self.confirm(tr("停止并平仓"), tr('确认停止“{v0}”并平掉全部持仓？', v0=b.title)):
            self._act(True)

    def ask_delete(self):
        b = self.selected()
        if b and self.confirm(tr("删除机器人"), tr('确认删除“{v0}”？删除后不可恢复。', v0=b.title)):
            self.delete_selected()

    def delete_selected(self):
        b = self.selected()
        if isinstance(b, ExecItem):
            self.page.execRunner.delete(b); self.refresh(); return
        if b:
            self.page.manager.remove(b); self.refresh()


def _lazy_view(i: int):
    return property(lambda self: self._ensure_view(i))


class StrategyPage(QFrame):
    MENU = [tr("策略广场"), tr("我的机器人"), tr("AI 网格"), tr("全币种 DCA"), tr("指标策略"), tr("智能套利"), tr("跟单·CEX"), tr("跟单·DEX"), tr("内置策略")]
    VIEW_NAMES = ["squareView", "botsView", "aiGridView", "dcaView", "indicatorView", "arbView",
                  "copyView", "dexView", "builtinView"]
    squareView, botsView, aiGridView, dcaView, indicatorView, arbView, copyView, dexView, builtinView = (
        _lazy_view(i) for i in range(9))

    def __init__(self, parent=None, manager: BotManager | None = None, favorites=None):
        super().__init__(parent)
        self.setObjectName("strategyPage")
        self.setStyleSheet(strategy_qss())
        qconfig.themeChanged.connect(lambda *_: self.setStyleSheet(strategy_qss()))
        self.manager = manager or BotManager()
        self._favorites = favorites
        self._cache: dict[str, list] = {}
        root = QHBoxLayout(self); root.setContentsMargins(*PAGE_MARGINS); root.setSpacing(T.SP_MD)
        left = QVBoxLayout()
        left.setSpacing(T.SP_SM); left.addWidget(page_title(tr("策略"), self))
        self.menu = ListWidget(self); self.menu.setFixedWidth(160)
        self.menu.addItems(self.MENU)
        from ...edition import builtin_strategies_enabled
        if not builtin_strategies_enabled():   # 精简版：隐藏「内置策略」（最后一项，不影响其他序号）
            self.menu.setRowHidden(self.MENU.index(tr("内置策略")), True)
        left.addWidget(self.menu, 1)
        root.addLayout(left)
        self.stack = QStackedWidget(self)
        # 子页懒加载：先放占位，选中菜单或后台空闲时再创建（进入策略页不再一次性创建 9 个子页）
        from ...core.strategy_exec import ExecStore
        self.execStore = ExecStore()
        self._views: dict[int, QWidget] = {}
        for _ in self.VIEW_NAMES:
            self.stack.addWidget(QWidget(self.stack))
        self.execRunner = self._make_runner()
        self.execRunner.resume_all()
        self._exec_busy = False
        self._prebuild_started = False
        root.addWidget(self.stack, 1)
        self.menu.currentRowChanged.connect(self.show_view)
        self.menu.setCurrentRow(0)
        self.timer = QTimer(self); self.timer.setInterval(2000)
        self.timer.timeout.connect(self.tick)

    def _make_runner(self):
        from ...core.exec_runner import ExecRunner, LiveGateway, PaperGateway
        from ...core.accounts import shared_store
        from ...exchanges.base import create_adapter
        from ...config import cfg

        def paper_candles(item):
            if demo_enabled():
                return demo_candles(item.symbol, item.period, 300)
            import asyncio
            return asyncio.run(create_adapter(item.exchange, cfg.proxy_url()).fetch_candles(item.symbol, item.period, 300))

        paper, live = PaperGateway(paper_candles), LiveGateway(shared_store().get, create_adapter, cfg.proxy_url())

        def notify(title, content):
            from ...core.notify_center import NotifyCenter
            NotifyCenter().send_notification(title, content, "warning" if "异常" in title else "info")  # i18n-ok 逻辑键/演示/日志

        return ExecRunner(self.execStore, lambda i: paper if i.account_id == "okx-demo" else live,
                          notify=notify)

    def _create_view(self, i: int):
        name = self.VIEW_NAMES[i]
        if name == "squareView":
            return SquareView(self)
        if name == "botsView":
            return BotsView(self)
        if name == "aiGridView":
            from .ai_grid_view import AiGridView
            return AiGridView(self)
        if name == "dcaView":
            from .dca_view import DcaView
            return DcaView(self)
        if name == "indicatorView":
            from .indicator_view import IndicatorView
            return IndicatorView(self)
        if name == "arbView":
            from .arbitrage_view import ArbitrageView
            return ArbitrageView(self)
        if name == "copyView":
            from .copy_view import CopyView
            return CopyView(self)
        if name == "dexView":
            from .dex_view import DexView
            return DexView(self)
        from ...edition import builtin_strategies_enabled
        if not builtin_strategies_enabled():
            return QWidget(self.stack)   # 精简版不含内置策略
        from .builtin_view import BuiltinView
        return BuiltinView(self, exec_store=self.execStore)

    def _ensure_view(self, i: int):
        w = self._views.get(i)
        if w is None:
            w = self._create_view(i)
            self._views[i] = w
            cur = self.stack.currentIndex()
            ph = self.stack.widget(i)
            self.stack.insertWidget(i, w)
            self.stack.removeWidget(ph)
            ph.deleteLater()
            self.stack.setCurrentIndex(cur)
        return w

    def _peek_view(self, name: str):
        """已创建的子页；未创建返回 None（不触发创建）。"""
        return self._views.get(self.VIEW_NAMES.index(name))

    def _prebuild_next(self):
        """进入策略页后，空闲时逐个创建其余子页（每次一个，界面保持可响应）。"""
        for i in range(len(self.VIEW_NAMES)):
            if i not in self._views:
                self._ensure_view(i)
                QTimer.singleShot(40, self._prebuild_next)
                return

    def exec_tick(self):
        """在工作线程里调度机器人，不阻塞界面。"""
        if self._exec_busy or not any(i.status == "running" for i in self.execStore.items):
            return
        self._exec_busy = True

        def work():
            try:
                self.execRunner.tick()
            finally:
                self._exec_busy = False
        threading.Thread(target=work, daemon=True).start()

    def showEvent(self, e):
        super().showEvent(e)
        self.timer.start()
        if not self._prebuild_started:
            self._prebuild_started = True
            QTimer.singleShot(150, self._prebuild_next)

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()

    def show_view(self, i: int):
        i = max(0, i)
        self._ensure_view(i)
        self.stack.setCurrentIndex(i)
        if i == 1:
            self.botsView.refresh()

    def candles_for(self, symbol: str):
        if symbol not in self._cache:
            self._cache[symbol] = demo_candles(symbol, "1h", 400)
        return self._cache[symbol]

    def favorite_symbols(self) -> set[str]:
        if self._favorites is not None:
            return set(self._favorites)
        try:
            from ...core.watchlist import WatchlistStore
            return {s.replace("/", "-") for s in WatchlistStore().symbols()}
        except Exception:
            return {"BTC-USDT", "ETH-USDT"}

    def run_template(self, tpl: StrategyTemplate, invest: float, dialog: bool = True):
        if dialog:
            dlg = RunDialog(tpl, invest, self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return None
            invest, account = dlg.values()
        else:
            account = tr("纸面模拟")
        bot = self.manager.create(tpl, invest, account)
        self.menu.setCurrentRow(1)
        return bot

    def tick(self):
        """纸面模式用演示/最新 K 线收盘价推进，真实行情接线随后续项目。（只推进已创建的子页）"""
        arb = self._peek_view("arbView")
        if arb is not None and (self.stack.currentWidget() is arb or arb.manager.positions):
            arb.tick()             # 套利页自带实时/演示数据，不依赖演示开关
        self.exec_tick()
        copy = self._peek_view("copyView")
        if copy is not None and copy.engine.follows:
            copy.tick()
        dex = self._peek_view("dexView")
        if dex is not None and dex.engine.follows:
            dex.tick()
        if not demo_enabled():
            return
        for b in self.manager.bots:
            if b.runner.state == "running":
                cs = self.candles_for(b.runner.symbol)
                i = len(b.equity) % len(cs)
                self.manager.feed(b.runner.symbol, cs[i].close, cs[i].ts)
        bots = self._peek_view("botsView")
        if bots is not None and self.stack.currentIndex() == 1:
            bots.refresh()
        grid = self._peek_view("aiGridView")
        if grid is not None and grid.manager.bots:
            def price_for(sym):
                cs = self.candles_for(sym)
                return cs[(int(len(cs) * 0.5) + self._gtick) % len(cs)].close
            self._gtick = getattr(self, "_gtick", 0) + 1
            grid.tick(price_for)
        dca = self._peek_view("dcaView")
        if dca is not None and dca.manager.bots:
            def dca_price(sym):
                cs = self.candles_for(sym)
                return cs[(int(len(cs) * 0.5) + getattr(self, "_gtick", 0) + 1) % len(cs)].close
            self._gtick = getattr(self, "_gtick", 0) + 1
            dca.tick(dca_price)
        ind = self._peek_view("indicatorView")
        if ind is not None and ind.manager.bots and demo_enabled():
            ind.tick()