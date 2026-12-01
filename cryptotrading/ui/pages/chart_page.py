# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""看盘页：pyqtgraph 原生自绘K线主图 + 成交量副图 + 十字光标 + 信息浮层 + 周期切换 + 实时更新。"""
from __future__ import annotations
from ...i18n import tr

import asyncio
import time
from datetime import datetime

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout
from qfluentwidgets import BodyLabel, ComboBox, SegmentedWidget, isDarkTheme, qconfig

from ...config import cfg
from ...core.datahub import DataHub, PERIOD_MS, demo_candles, demo_enabled
from ...core import indicators as ind
from ...core import indicator_settings as isx
from ...core.models import Candle
from ...core.candle_cache import CandleCache
from ...core import drawings as dw

def FIF_CAMERA():
    from qfluentwidgets import FluentIcon
    return FluentIcon.CAMERA


def FIF_FULL():
    from qfluentwidgets import FluentIcon
    return FluentIcon.FULL_SCREEN


LINE_COLORS = ['#f59e0b', '#3b82f6', '#a855f7', '#10b981', '#ec4899']
CHART_PERIODS = ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"]


def up_down_colors() -> tuple[QColor, QColor]:
    """返回 (涨色, 跌色)，随设置“绿涨红跌/红涨绿跌”。"""
    green, red = QColor("#26a69a"), QColor("#ef5350")
    return (green, red) if cfg.upColorGreen.value else (red, green)


def merge_candle(data: list[Candle], c: Candle) -> list[Candle]:
    """把实时K线并入序列：同开盘时间则替换最后一根，更新则追加，过旧忽略。"""
    if not data or c.ts > data[-1].ts:
        data.append(c)
    elif c.ts == data[-1].ts:
        data[-1] = c
    return data


class CandleItem(pg.GraphicsObject):
    """自绘蜡烛图（影线+实体），数据为 Candle 列表，x 轴为K线序号。"""

    def __init__(self):
        super().__init__()
        self.candles: list[Candle] = []
        self.up, self.down = up_down_colors()

    def set_data(self, candles: list[Candle]):
        self.prepareGeometryChange()
        self.candles = candles
        self.up, self.down = up_down_colors()
        self.update()

    def boundingRect(self):
        if not self.candles:
            return QRectF()
        lo = min(c.low for c in self.candles)
        hi = max(c.high for c in self.candles)
        return QRectF(-1, lo, len(self.candles) + 1, max(hi - lo, 1e-9))

    def paint(self, p: QPainter, *args):
        w = 0.35
        for i, c in enumerate(self.candles):
            col = self.up if c.close >= c.open else self.down
            p.setPen(QPen(col, 0))
            p.setBrush(col)
            p.drawLine(QPointF(i, c.low), QPointF(i, c.high))
            top, bot = max(c.open, c.close), min(c.open, c.close)
            p.drawRect(QRectF(i - w, bot, 2 * w, max(top - bot, 1e-9)))


class VolumeItem(pg.GraphicsObject):
    def __init__(self):
        super().__init__()
        self.candles: list[Candle] = []
        self.up, self.down = up_down_colors()

    def set_data(self, candles: list[Candle]):
        self.prepareGeometryChange()
        self.candles = candles
        self.up, self.down = up_down_colors()
        self.update()

    def boundingRect(self):
        if not self.candles:
            return QRectF()
        return QRectF(-1, 0, len(self.candles) + 1, max(max(c.volume for c in self.candles), 1e-9))

    def paint(self, p: QPainter, *args):
        for i, c in enumerate(self.candles):
            col = self.up if c.close >= c.open else self.down
            p.setPen(QPen(col, 0))
            p.setBrush(col)
            p.drawRect(QRectF(i - 0.35, 0, 0.7, c.volume))


class TimeAxis(pg.AxisItem):
    def __init__(self, owner):
        super().__init__(orientation="bottom")
        self.owner = owner

    def tickStrings(self, values, scale, spacing):
        out = []
        data, period = self.owner.candles, self.owner.period
        fmt = "%m-%d" if period in ("1d", "1w") else "%m-%d %H:%M"
        for v in values:
            i = int(round(v))
            out.append(datetime.fromtimestamp(data[i].ts / 1000).strftime(fmt) if 0 <= i < len(data) else "")
        return out


class ChartPage(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("chartPage")
        self.exchange = cfg.defaultExchange.value
        self.symbol = cfg.defaultSymbol.value
        self.market = "swap" if str(self.symbol).upper().endswith("/SWAP") else "spot"
        self.period = cfg.defaultPeriod.value if cfg.defaultPeriod.value in CHART_PERIODS else "15m"
        self.candles: list[Candle] = []
        self.hub: DataHub | None = None
        self._token = None
        self._task = None
        self._pendingLoad = False
        self._loading_more = False
        self._no_more = False
        self.cache = CandleCache()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(6)
        bar = QHBoxLayout()
        self.titleLabel = BodyLabel("", self)
        self.priceLabel = BodyLabel("", self)
        self.priceLabel.setStyleSheet("font-size:18px;font-weight:600;")
        self.periodBar = SegmentedWidget(self)
        for p in CHART_PERIODS:
            self.periodBar.addItem(p, p, lambda _=False, p=p: self.set_period(p))
        self.periodBar.setCurrentItem(self.period)
        self.periodBar.setStyleSheet("SegmentedWidget{font-size:12px;}")
        from qfluentwidgets import PushButton as _PB, ToolButton as _TB
        from ...core.layout_state import LayoutState
        self.layoutState = LayoutState()
        self.symbolBtn = _PB(tr("选择交易对 ▾"), self)
        self.symbolBtn.clicked.connect(self.pick_symbol)
        bar.addWidget(self.symbolBtn)
        # F17k：当前交易对自选星标，与自选页/市场页/交易对弹框共用同一自选存储
        from ...core.watchlist import shared_watchlist
        self.watchlist = shared_watchlist()
        self.favBtn = _TB(self)
        self.favBtn.setFixedSize(32, 32)
        self.favBtn.clicked.connect(self.toggle_fav)
        self.watchlist.changed.connect(self._on_watchlist_changed)
        bar.addWidget(self.favBtn)
        bar.addWidget(self.titleLabel)
        bar.addSpacing(16)
        bar.addWidget(self.priceLabel)
        bar.addStretch(1)
        # F17p：顶栏“指标”按钮 → 弹出面板（主图多选 / 副图单选，每项带齿轮设置）
        from qfluentwidgets import FluentIcon as _FI, TransparentPushButton as _TPushB
        self.mainEnabled: list[str] = ["MA"]
        self.subIndicator = "MACD"
        self.indBtn = _TPushB(_FI.MARKET, tr("指标"), self)
        self.indBtn.setToolTip(tr("选择指标 / 设置指标参数"))
        self.indBtn.clicked.connect(self.show_indicator_menu)
        self.indMenu = None
        bar.addWidget(self.indBtn)
        from .strategy_overlay import StrategyOverlay
        self.strategyOverlay = StrategyOverlay(self)
        bar.addWidget(self.strategyOverlay.btn)
        from ...edition import builtin_strategies_enabled
        self.strategyOverlay.btn.setVisible(builtin_strategies_enabled())
        # 副图开关：仅多图紧凑模式（enable_split_layout）下显示，单图看盘页不出现
        from qfluentwidgets import TogglePushButton as _TPB
        self.subToggleBtn = _TPB(tr("副图"), self)
        self.subToggleBtn.setToolTip(tr("显示 / 隐藏副图指标"))
        self.subToggleBtn.setFixedWidth(56)
        self.subToggleBtn.setChecked(True)
        self.subToggleBtn.hide()
        self.subToggleBtn.clicked.connect(lambda: self.set_sub_visible(self.subToggleBtn.isChecked()))
        bar.addWidget(self.subToggleBtn)
        self.splitMode = False
        self.subVisible = True
        self.mainRatio = 4 / 7
        self.onSplitChanged = None  # 回调 (sub_visible, main_ratio)，多图页用来保存
        bar.addSpacing(8)
        self.periodCombo = ComboBox(self)   # 多图小格用：周期下拉，代替分段按钮
        self.periodCombo.addItems(CHART_PERIODS)
        self.periodCombo.setCurrentText(self.period)
        self.periodCombo.setFixedWidth(72)
        self.periodCombo.currentTextChanged.connect(self.set_period)
        self.periodCombo.hide()
        bar.addWidget(self.periodCombo)
        bar.addWidget(self.periodBar)
        bar.addSpacing(8)
        from ..icons import draw_icon
        self.panelBtns: dict[str, _TB] = {}
        for k, name, ic in (("tools", tr("画线"), "trend"), ("right", tr("盘口"), "fib"),
                            ("trade", tr("下单"), "rect"), ("dock", tr("持仓"), "undo")):
            b = _TB(self)
            b.setCheckable(True)
            b.setToolTip(tr("折叠/展开{name}面板", name=name))
            b.setProperty("iconName", ic)
            b.setFixedSize(32, 32)
            b.clicked.connect(lambda _=False, k=k: self.set_panel_visible(k, self.panelBtns[k].isChecked()))
            self.panelBtns[k] = b
            b.hide()
        self.shotBtn = _TB(FIF_CAMERA(), self)
        self.shotBtn.setToolTip(tr("截屏（复制K线图到剪贴板）"))
        self.shotBtn.clicked.connect(self.screenshot_to_clipboard)
        self.fullBtn = _TB(FIF_FULL(), self)
        self.fullBtn.setToolTip(tr("全屏 / 退出全屏 (F11)"))
        self.fullBtn.clicked.connect(self.toggle_fullscreen)
        bar.addWidget(self.shotBtn)
        bar.addWidget(self.fullBtn)
        lay.addLayout(bar)

        from ..theme import ThemedLabel
        self.infoLabel = ThemedLabel("", "caption_sub", mono=True, parent=self)
        lay.addWidget(self.infoLabel)
        from qfluentwidgets import PushButton
        # 左侧竖排画线工具栏
        tools = QVBoxLayout()
        tools.setContentsMargins(0, 0, 0, 0)
        tools.setSpacing(2)
        from PySide6.QtCore import QSize
        self._iconSize = QSize(20, 20)
        # F17l：画线工具按钮可勾选、互斥（QButtonGroup exclusive），默认光标选中；选中/悬停态由 DrawToolButton 自绘
        from PySide6.QtWidgets import QButtonGroup
        from .draw_tool_button import DrawToolButton
        self.toolButtons: dict[str, DrawToolButton] = {}
        self.toolTips: dict[str, str] = {}
        self.toolGroup = QButtonGroup(self)
        self.toolGroup.setExclusive(True)
        for k, name, key in [("none", tr("光标"), "Esc"), *[(k, dw.KIND_NAMES[k], dw.SHORTCUTS[k]) for k in dw.KINDS]]:
            btn = DrawToolButton(k if k != "none" else "cursor", self, checkable=True)
            self.toolTips[k] = f"{name} ({key})"
            btn.setToolTip(self.toolTips[k])
            btn.clicked.connect(lambda _=False, k=k: self._pick_tool(k))
            btn.toggled.connect(lambda *_, b=btn: b.refresh_icon())
            self.toolGroup.addButton(btn)
            self.toolButtons[k] = btn
            tools.addWidget(btn)
        self.toolButtons["none"].setChecked(True)
        tools.addSpacing(6)
        # 撤销/清除是一次性动作（不可勾选）；锁定/隐藏是开关（可勾选，独立于工具组）
        self.undoBtn = DrawToolButton("undo", self)
        self.clearBtn = DrawToolButton("clear", self)
        self.lockBtn = DrawToolButton("lock", self, checkable=True)
        self.hideBtn = DrawToolButton("hide", self, checkable=True)
        for b_, tip in ((self.undoBtn, tr("撤销上一笔画线 (Ctrl+Z)")), (self.clearBtn, tr("清除全部画线")),
                        (self.lockBtn, tr("锁定画线（不再落点）")), (self.hideBtn, tr("隐藏 / 显示画线"))):
            b_.setToolTip(tip)
            b_.toggled.connect(lambda *_, b=b_: b.refresh_icon())
            tools.addWidget(b_)
        self.undoBtn.clicked.connect(self.undo_drawing)
        self.clearBtn.clicked.connect(self.clear_drawings)
        self.lockBtn.clicked.connect(lambda: self.set_drawings_locked(self.lockBtn.isChecked()))
        self.hideBtn.clicked.connect(lambda: self.set_drawings_hidden(self.hideBtn.isChecked()))
        self.drawingsLocked = False
        self.drawingsHidden = False
        tools.addStretch(1)
        self.tool: str | None = None
        self.continuousDraw = False  # 连续画线（预留）：为 True 时画完不回光标
        self.drawings: list[dw.Drawing] = []
        self.pending: list[tuple[int, float]] = []
        self.drawItems: list = []
        self.drawStore = dw.DrawingStore()

        self.glw = pg.GraphicsLayoutWidget(self)
        from PySide6.QtWidgets import QWidget as _W
        from .themed_splitter import ThemedSplitter
        self.toolsPanel = _W(self)
        self.toolsPanel.setLayout(tools)
        self.toolsPanel.setFixedWidth(36)
        from .orderbook_panel import OrderBookPanel
        from PySide6.QtWidgets import QStackedWidget, QWidget
        from .trades_depth import DepthChart, TickerBar, TradesView
        self.bookPanel = OrderBookPanel(self)
        self.tradesView = TradesView(self)
        self.depthChart = DepthChart(self)
        self.tickerBar = TickerBar(self)
        lay.insertWidget(1, self.tickerBar)
        _sr = QHBoxLayout()
        _sr.setContentsMargins(4, 0, 4, 0)
        _sr.addWidget(self.strategyOverlay.chips)
        _sr.addWidget(self.strategyOverlay.status)
        _sr.addWidget(self.strategyOverlay.switchBtn)
        _sr.addStretch(1)
        lay.insertLayout(2, _sr)
        right = QWidget(self)
        self.rightPanel = right
        right.setMinimumWidth(200)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.rightTabs = SegmentedWidget(right)
        self.rightStack = QStackedWidget(right)
        for key, name, w in (("book", tr("盘口"), self.bookPanel), ("trades", tr("成交"), self.tradesView),
                             ("depth", tr("深度"), self.depthChart)):
            self.rightStack.addWidget(w)
            self.rightTabs.addItem(key, name, lambda _=False, w=w: self.rightStack.setCurrentWidget(w))
        self.rightTabs.setCurrentItem("book")
        rl.addWidget(self.rightTabs)
        rl.addWidget(self.rightStack, 1)
        from .position_dock import PositionDock
        from .trade_panel import TradePanel
        self.tradePanel = TradePanel(self)
        self.tradePanel.setMinimumWidth(220)
        self.positionDock = PositionDock(self)
        self.positionDock.setMinimumHeight(60)
        self.positionDock.setMaximumHeight(600)
        self.bodySplit = ThemedSplitter(Qt.Horizontal, self)
        self.bodySplit.setHandleWidth(5)
        self.bodySplit.setChildrenCollapsible(False)
        for w in (self.toolsPanel, self.glw, right, self.tradePanel):
            self.bodySplit.addWidget(w)
        self.bodySplit.setStretchFactor(1, 1)
        self.bodySplit.setSizes([36, 800, 250, 260])
        self.mainSplit = ThemedSplitter(Qt.Vertical, self)
        self.mainSplit.setHandleWidth(5)
        self.mainSplit.setChildrenCollapsible(False)
        self.mainSplit.addWidget(self.bodySplit)
        self.mainSplit.addWidget(self.positionDock)
        self.mainSplit.setStretchFactor(0, 1)
        self.mainSplit.setSizes([600, 190])
        lay.addWidget(self.mainSplit, 1)
        self.panels = {"tools": self.toolsPanel, "right": self.rightPanel,
                       "trade": self.tradePanel, "dock": self.positionDock}
        from .collapse_tab import CollapseTab
        self.tabsEnabled = True
        self.collapseTabs: dict[str, CollapseTab] = {}
        for k, host, arrow, horiz in (("tools", self.bodySplit, "left", True), ("right", self.bodySplit, "right", True),
                                      ("trade", self.bodySplit, "right", True), ("dock", self.mainSplit, "down", False)):
            t = CollapseTab(self, k, arrow, horiz, lambda *_, k=k: self.set_panel_visible(k, not self.panels[k].isVisibleTo(self)))
            t.raise_()
            self.collapseTabs[k] = t
        self.bodySplit.splitterMoved.connect(lambda *_: self._place_tabs())
        self.mainSplit.splitterMoved.connect(lambda *_: self._place_tabs())
        self.bodySplit.installEventFilter(self)
        self.mainSplit.installEventFilter(self)
        for k in self.panels:
            self.set_panel_visible(k, self.layoutState.get(k), save=False)
        self.timeAxis = TimeAxis(self)
        self.pricePlot = self.glw.addPlot(row=0, col=0)
        self.volPlot = self.glw.addPlot(row=1, col=0)
        self.subPlot = self.glw.addPlot(row=2, col=0)
        self.glw.ci.layout.setRowStretchFactor(0, 4)
        self.glw.ci.layout.setRowStretchFactor(1, 1)
        self.glw.ci.layout.setRowStretchFactor(2, 2)
        self.subItems: list = []
        self.mainItems: list = []
        for pl in (self.pricePlot, self.volPlot, self.subPlot):
            pl.showGrid(x=True, y=True, alpha=0.06)
            pl.setMenuEnabled(False)
            pl.hideButtons()
            pl.getAxis("right").show()
            pl.getAxis("left").hide()
            pl.getAxis("right").setWidth(70)
        self.pricePlot.getAxis("bottom").hide()
        self.volPlot.setXLink(self.pricePlot)
        self.subPlot.setXLink(self.pricePlot)
        self.volPlot.getAxis("bottom").hide()
        self.subPlot.setAxisItems({"bottom": TimeAxis(self)})
        self.subPlot.getAxis("bottom").show()
        self.subPlot.getAxis("right").show()
        self.subPlot.getAxis("left").hide()
        self.subPlot.getAxis("right").setWidth(70)
        self.candleItem = CandleItem()
        self.volItem = VolumeItem()
        self.pricePlot.addItem(self.candleItem)
        self.volPlot.addItem(self.volItem)
        self.pricePlot.setMouseEnabled(x=True, y=False)  # 横向拖拽/缩放，价格自适应
        self.volPlot.setMouseEnabled(x=True, y=False)
        self.subPlot.setMouseEnabled(x=True, y=False)
        self.pricePlot.sigXRangeChanged.connect(self._autoscale_y)
        self.pricePlot.vb.sigResized.connect(lambda *_: self._place_legends())
        self.subPlot.vb.sigResized.connect(lambda *_: self._place_legends())

        self.vLines = [pg.InfiniteLine(angle=90, movable=False) for _ in range(3)]
        self.hLine = pg.InfiniteLine(angle=0, movable=False)
        for ln in (*self.vLines, self.hLine):
            ln.setPen(pg.mkPen((128, 128, 128), style=Qt.PenStyle.DashLine))
        self.pricePlot.addItem(self.vLines[0], ignoreBounds=True)
        self.volPlot.addItem(self.vLines[1], ignoreBounds=True)
        self.subPlot.addItem(self.vLines[2], ignoreBounds=True)
        self.pricePlot.addItem(self.hLine, ignoreBounds=True)
        self._proxy = pg.SignalProxy(self.glw.scene().sigMouseMoved, rateLimit=60, slot=self._on_mouse)
        self.glw.scene().sigMouseClicked.connect(self._on_click)
        self._init_legends()
        isx.settings().subscribe(self._on_indicator_settings)
        self.apply_theme()
        self._init_price_line()
        qconfig.themeChanged.connect(lambda *_: self.apply_theme())
        qconfig.themeColorChanged.connect(lambda *_: self._refresh_icons())
        self._update_title()

    # ---- 面板折叠 / 标的选择 ----
    def set_panel_visible(self, key: str, visible: bool, save: bool = True):
        self.panels[key].setVisible(visible)
        self.panelBtns[key].setChecked(visible)
        if hasattr(self, "collapseTabs"):
            self.collapseTabs[key].open = visible
            self._place_tabs()
        if save:
            self.layoutState.set(key, visible)

    def setCollapseTabsEnabled(self, on: bool):
        self.tabsEnabled = on
        self._place_tabs()

    def _place_tabs(self):
        """把折叠按钮放到相邻面板之间的分隔条中部（面板折叠后停在边缘）。"""
        if not hasattr(self, "collapseTabs"):
            return
        bs, ms = self.bodySplit, self.mainSplit
        vis = lambda w: w.isVisibleTo(self)
        W, H = bs.width(), bs.height()
        edges = {}
        edges["tools"] = self.glw.x() - 3 if vis(self.toolsPanel) else 0
        edges["right"] = self.rightPanel.x() - 3 if vis(self.rightPanel) else (self.tradePanel.x() - 3 if vis(self.tradePanel) else W)
        edges["trade"] = self.tradePanel.x() - 3 if vis(self.tradePanel) else W
        for k in ("tools", "right", "trade"):
            t = self.collapseTabs[k]
            t.setVisible(self.tabsEnabled)
            x = min(max(edges[k] - t.width() // 2 + (3 if k == "tools" and not vis(self.toolsPanel) else 0), 0), W - t.width())
            if k == "right" and not vis(self.rightPanel) and vis(self.tradePanel):
                x -= t.width()
            o = bs.mapTo(self, QPoint(0, 0))
            t.move(o.x() + x, o.y() + max((H - t.height()) // 2, 0) + (0 if k != "trade" else 60))
            t.raise_()
        t = self.collapseTabs["dock"]
        t.setVisible(self.tabsEnabled)
        y = self.positionDock.y() - 3 if vis(self.positionDock) else ms.height()
        o = ms.mapTo(self, QPoint(0, 0))
        t.move(o.x() + max((ms.width() - t.width()) // 2, 0), o.y() + min(max(y - t.height() // 2, 0), ms.height() - t.height()))
        t.raise_()

    def pick_symbol(self):
        from .symbol_picker import SymbolPicker
        dlg = SymbolPicker(self.exchange, self.window(), watchlist=self.watchlist)
        if dlg.exec() and dlg.chosen:
            self.switch_symbol(*dlg.chosen)

    # ---- 自选星标（F17k） ----
    def fav_key(self) -> str:
        return self.watchlist.key(self.exchange, self.symbol, self.market)

    def is_fav(self) -> bool:
        return self.fav_key() in self.watchlist

    def toggle_fav(self) -> bool:
        on = self.watchlist.toggle(self.fav_key())   # 发 changed，所有页面同步
        self._update_star()
        return on

    def _on_watchlist_changed(self):
        try:
            self._update_star()
        except RuntimeError:   # 页面已销毁
            pass

    def _update_star(self):
        on = self.is_fav()
        self.favBtn.setText("★" if on else "☆")
        self.favBtn.setToolTip(tr("取消自选") if on else tr("加入自选"))
        col = "#F5B301" if on else ("#9aa0a6" if isDarkTheme() else "#8A8A8A")
        self.favBtn.setStyleSheet(f"ToolButton{{font-size:18px;color:{col};}}")

    def switch_symbol(self, exchange: str, symbol: str, market: str | None = None):
        """切换标的：K线、盘口、成交、下单面板、持仓过滤同步。"""
        self.candles = []
        self.load(exchange, symbol, market)
        if hasattr(self, "tradePanel"):
            self.tradePanel.set_market(exchange, symbol)
        self.positionDock.set_symbol_filter(symbol)

    # ---- 主题 ----
    def apply_theme(self):
        dark = isDarkTheme()
        self.glw.setBackground("#1e1e1e" if dark else "#ffffff")
        fg = "#9aa0a6" if dark else "#555555"
        self.glw.setBackground("#151821" if dark else "#ffffff")
        if hasattr(self, "mainLegends"):
            self._update_legends(self._legendIdx)
        self._refresh_icons()
        self._style_price_line()
        self._style_title()
        self._update_star()
        for pl in (self.pricePlot, self.volPlot, self.subPlot):
            for ax in ("bottom", "right"):
                pl.getAxis(ax).setTextPen(fg)
                pl.getAxis(ax).setPen(fg)

    def title_color(self) -> str:
        """标题文字色随主题（F17j：深色下原来是深色字看不清）。"""
        return "#e6e8eb" if isDarkTheme() else "#1f2329"

    def _style_title(self):
        # 不用 setStyleSheet（会覆盖 qfluentwidgets 的主题样式，深色下变成深色字）；
        # 字号用 setFont，颜色用 setTextColor(浅色, 深色)，主题切换时由组件自动应用。
        f = QFont(self.titleLabel.font())
        f.setPixelSize(18)
        f.setWeight(QFont.DemiBold)
        self.titleLabel.setFont(f)
        self.titleLabel.setTextColor(QColor("#1f2329"), QColor("#e6e8eb"))

    def _refresh_icons(self):
        from ..icons import draw_icon
        for b in self.panelBtns.values():
            b.setIcon(draw_icon(b.property("iconName")))
        for b in (*self.toolButtons.values(), self.undoBtn, self.clearBtn, self.lockBtn, self.hideBtn):
            b.refresh_icon()

    # ---- 最新价虚线 + 右侧价格标签 ----
    def _init_price_line(self):
        self.priceLine = pg.InfiniteLine(angle=0, movable=False)
        self.priceTag = pg.TextItem(anchor=(1, 0.5))
        self.pricePlot.addItem(self.priceLine, ignoreBounds=True)
        self.pricePlot.addItem(self.priceTag, ignoreBounds=True)
        self.pricePlot.sigXRangeChanged.connect(lambda *_: self._update_price_line())
        self._style_price_line()

    def _style_price_line(self):
        if not hasattr(self, "priceLine"):
            return
        col = self._last_color().name()
        self.priceLine.setPen(pg.mkPen(col, width=1, style=Qt.PenStyle.DashLine))
        self.priceTag.fill = pg.mkBrush(col)
        self.priceTag.setColor("#ffffff")

    def _last_color(self) -> QColor:
        up, down = up_down_colors()
        if self.candles and self.candles[-1].close < self.candles[-1].open:
            return down
        return up

    def _update_price_line(self):
        if not hasattr(self, "priceLine") or not self.candles:
            return
        last = self.candles[-1].close
        self.priceLine.setPos(last)
        self._style_price_line()
        self.priceTag.setText(f" {last:,.2f} ")
        x1 = self.pricePlot.viewRange()[0][1]
        self.priceTag.setPos(x1, last)

    # ---- 截屏 / 全屏 / 画线锁定隐藏 ----
    def screenshot_to_clipboard(self):
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.clipboard().setPixmap(self.glw.grab())
        self.infoLabel.setText(tr("已复制K线图到剪贴板"))

    def toggle_fullscreen(self):
        w = self.window()
        w.showNormal() if w.isFullScreen() else w.showFullScreen()

    def set_drawings_locked(self, locked: bool):
        self.drawingsLocked = locked
        self.lockBtn.setChecked(locked)
        if locked:
            self.set_tool(None)

    def set_drawings_hidden(self, hidden: bool):
        self.drawingsHidden = hidden
        self.hideBtn.setChecked(hidden)
        self.redraw_drawings()

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key.Key_Escape:
            self.set_tool(None)
        elif k == Qt.Key.Key_F11:
            self.toggle_fullscreen()
        elif k == Qt.Key.Key_Z and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.undo_drawing()
        else:
            for kind, key in dw.SHORTCUTS.items():
                if e.text().upper() == key and not self.drawingsLocked:
                    self.set_tool(kind)
                    return
            super().keyPressEvent(e)

    # ---- 数据 ----
    def load(self, exchange: str | None = None, symbol: str | None = None, market: str | None = None):
        if exchange:
            self.exchange = exchange
        if symbol:
            self.symbol = symbol
            if market is None:
                market = "swap" if symbol.upper().endswith("/SWAP") else "spot"
        if market:
            self.market = market
        self._update_title()
        self._update_star()
        self._unsubscribe()
        self.pending = []
        self.drawings = self.drawStore.get(self.exchange, self.symbol)
        self._no_more = False
        self._loading_more = False
        if demo_enabled():
            self.set_candles(demo_candles(self.symbol, self.period, 300))
            if not self.drawings:  # 演示模式放示例画线（不持久化）
                cs = self.candles
                seg = cs[-90:]
                lo = min(seg, key=lambda c: c.low)
                hi = max(seg, key=lambda c: c.high)
                self.drawings = [dw.Drawing("fib", [(lo.ts, lo.low), (hi.ts, hi.high)]),
                                 dw.Drawing("hline", [(cs[-1].ts, cs[-1].close)])]
                self.redraw_drawings()
            from ...core.datahub import demo_book
            self.tradePanel.set_available(10234.5)
            self.bookPanel.clear()
            bk = demo_book(self.symbol, self.candles[-1].close)
            self.bookPanel.on_book(bk)
            self.depthChart.on_book(bk)
            import random, time as _t
            from ...core.datahub import demo_tickers
            from ...core.models import Trade
            self.tickerBar.on_ticker(demo_tickers([self.symbol])[0])
            now = int(_t.time() * 1000)
            mid = self.candles[-1].close
            self.tradesView.clear()
            self.tradesView.on_trade([Trade(self.symbol, mid * (1 + random.uniform(-3e-4, 3e-4)),
                                            random.uniform(0.001, 2), random.choice(["buy", "sell"]),
                                            now - i * 1500) for i in range(40)])
            self._subscribe()
            return
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            self._pendingLoad = True   # 事件循环还没启动：首次显示时自动重试
            return
        self._pendingLoad = False
        if self._task:
            self._task.cancel()
        cached = self.cache.load(self.exchange, self.symbol, self.period, 300)
        if cached:
            self.set_candles(cached)  # 先显示缓存，再拉取最新
        self._task = asyncio.ensure_future(self._fetch())

    def _merge_history(self, older: list[Candle]) -> int:
        """把更早的K线并到前面（去重），返回实际新增根数。"""
        have = {c.ts for c in self.candles}
        add = sorted((c for c in older if c.ts not in have), key=lambda c: c.ts)
        if add:
            self.candles = add + self.candles
        return len(add)

    def maybe_load_more(self):
        if self._loading_more or self._no_more or not self.candles or demo_enabled():
            return
        if self.visible_range()[0] > 20:
            return
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        self._loading_more = True
        asyncio.ensure_future(self._fetch_more())

    async def _fetch_more(self):
        first = self.candles[0].ts
        key = (self.exchange, self.symbol, self.period)
        try:
            older = self.cache.load(*key, 300, before=first)
            if len(older) < 100:
                from ...exchanges import create_adapter
                ad = create_adapter(self.exchange, cfg.proxy_url())
                older = await ad.fetch_candles(self.symbol, self.period, 300, before=first)
                self.cache.save(*key, older)
        except Exception as e:
            self.infoLabel.setText(tr("加载更早K线失败：{e}", e=e))
            self._loading_more = False
            return
        if key != (self.exchange, self.symbol, self.period) or not self.candles or self.candles[0].ts != first:
            self._loading_more = False
            return
        n = self._merge_history([c for c in older if c.ts < first])
        if n == 0:
            self._no_more = True
        else:
            x0, x1 = self.pricePlot.viewRange()[0]
            self._refresh_items(keep_view=True)
            self.pricePlot.setXRange(x0 + n, x1 + n, padding=0)  # 保持视图不跳
        self._loading_more = False

    async def _fetch(self):
        from ...exchanges import create_adapter
        try:
            ad = create_adapter(self.exchange, cfg.proxy_url())
            data = await ad.fetch_candles(self.symbol, self.period, 300)
        except Exception as e:  # 网络失败：保留旧图并提示
            self.infoLabel.setText(tr("加载K线失败：{e}", e=e))
            return
        data = sorted(data, key=lambda c: c.ts)
        self.cache.save(self.exchange, self.symbol, self.period, data)
        self.set_candles(data)
        self._subscribe()

    def _subscribe(self):
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        if self.hub is None:
            from ...exchanges import create_adapter
            self.hub = DataHub(lambda n: create_adapter(n, cfg.proxy_url()))
        self._token = self.hub.subscribe(self.exchange, "candle", self.symbol, self.on_candle, self.period)
        self._book_token = self.hub.subscribe(self.exchange, "books", self.symbol, self._on_book)
        self._trade_token = self.hub.subscribe(self.exchange, "trades", self.symbol, self.tradesView.on_trade)
        self._tick_token = self.hub.subscribe(self.exchange, "ticker", self.symbol, self.tickerBar.on_ticker)
        self.bookPanel.clear()
        self.depthChart.clear()
        self.tradesView.clear()
        self.tickerBar.clear()

    def _unsubscribe(self):
        if self.hub and self._token:
            self.hub.unsubscribe(self._token)
        self._token = None
        if self.hub and getattr(self, "_book_token", None):
            self.hub.unsubscribe(self._book_token)
        self._book_token = None
        for n in ("_trade_token", "_tick_token"):
            if self.hub and getattr(self, n, None):
                self.hub.unsubscribe(getattr(self, n))
            setattr(self, n, None)

    def _on_book(self, b):
        self.bookPanel.on_book(b)
        self.depthChart.on_book(b)

    def on_candle(self, c: Candle):
        """实时K线推送：合并后节流重绘（最多约 4 次/秒），避免每个推送都重建全部图元卡住界面。"""
        merge_candle(self.candles, c)
        t = getattr(self, "_tickTimer", None)
        if t is None:
            t = self._tickTimer = QTimer(self)
            t.setSingleShot(True)
            t.setInterval(250)
            t.timeout.connect(self._flush_tick)
        if not t.isActive():
            t.start()

    def _flush_tick(self):
        n = len(self.candles)
        if n != getattr(self, "_tickN", -1):   # 新开一根K线：完整刷新（策略信号、画线等）
            self._tickN = n
            self._refresh_items(keep_view=True)
            return
        # 同一根K线内的价格变动：只更新K线/成交量/指标数据和价格线
        self.candleItem.set_data(self.candles)
        self.volItem.set_data(self.candles)
        self._update_indicators(fast=True)
        self._autoscale_y()
        self._update_title()
        self._show_info(n - 1)
        self._update_price_line()

    def set_candles(self, candles: list[Candle]):
        self.candles = list(candles)
        self._refresh_items(keep_view=False)

    def set_period(self, p: str):
        if p == self.period:
            return
        self.period = p
        self.periodBar.setCurrentItem(p)
        if self.periodCombo.currentText() != p:
            self.periodCombo.setCurrentText(p)
        self.load()

    def _refresh_items(self, keep_view: bool):
        self.candleItem.set_data(self.candles)
        self.volItem.set_data(self.candles)
        n = len(self.candles)
        self._tickN = n
        if n and not keep_view:
            self.pricePlot.setXRange(max(-1, n - 120), n + 5, padding=0)
        self._update_indicators(fast=True)
        self._autoscale_y()
        self._update_title()
        self._show_info(n - 1)
        self._update_price_line()
        self.redraw_drawings()
        if hasattr(self, "strategyOverlay"):
            self.strategyOverlay.refresh()

    def visible_range(self) -> tuple[int, int]:
        x0, x1 = self.pricePlot.viewRange()[0]
        return max(0, int(x0)), min(len(self.candles), int(x1) + 2)

    def _autoscale_y(self, *_):
        self.maybe_load_more()
        a, b = self.visible_range()
        seg = self.candles[a:b]
        if not seg:
            return
        lo, hi = min(c.low for c in seg), max(c.high for c in seg)
        pad = (hi - lo) * 0.08 or hi * 0.01
        self.pricePlot.setYRange(lo - pad, hi + pad, padding=0)
        self.volPlot.setYRange(0, max(c.volume for c in seg) * 1.15, padding=0)

    # ---- 指标（F17p 参数可设置 / F17q Vegas、唐奇安通道）----
    @property
    def mainIndicator(self) -> str:
        """兼容旧接口：第一个启用的主图指标，没有则“无”。"""
        return self.mainEnabled[0] if self.mainEnabled else tr("无")

    def set_main_indicator(self, name: str):
        """兼容旧接口：只启用这一个主图指标（“无”= 全部关闭）。"""
        self.mainEnabled = [name] if name in isx.MAIN_KEYS else []
        self._update_indicators()

    def set_main_enabled(self, key: str, on: bool):
        """勾选/取消某个主图指标（可多选，按 MAIN_KEYS 顺序叠加）。"""
        cur = set(self.mainEnabled)
        cur.add(key) if on else cur.discard(key)
        self.mainEnabled = [k for k in isx.MAIN_KEYS if k in cur]
        self._update_indicators()

    def set_sub_indicator(self, name: str):
        if name not in isx.SUB_KEYS:
            return
        self.subIndicator = name
        self._update_indicators()
        self.subPlot.enableAutoRange(axis="y")

    def show_indicator_menu(self):
        from .indicator_dialog import IndicatorMenu
        if self.indMenu is None:
            self.indMenu = IndicatorMenu(self)
        self.indMenu.popup_at(self.indBtn.mapToGlobal(QPoint(0, self.indBtn.height() + 2)))

    def make_indicator_dialog(self, key: str):
        from .indicator_dialog import IndicatorSettingsDialog
        return IndicatorSettingsDialog(key, self.window())

    def open_indicator_settings(self, key: str) -> bool:
        """打开某指标的参数设置；确定后写入全局设置，所有图表（含多图各格）由订阅回调重算重绘。"""
        dlg = self.make_indicator_dialog(key)
        ok = bool(dlg.exec()) and dlg.cfg is not None
        if ok:
            isx.settings().update(key, dlg.cfg)
        dlg.deleteLater()
        return ok

    def _on_indicator_settings(self, _key=None):
        self._update_indicators()
        self._update_legends(self._legendIdx)

    def _series(self, key: str) -> list[dict]:
        """计算一个指标的全部线：[{key, name, arr, color, visible}]（含隐藏线，绘制时跳过）。"""
        st = isx.settings()[key]
        c = np.array([x.close for x in self.candles])
        p = st["params"]
        out = []

        def put(lk, name, arr, ln):
            out.append({"key": lk, "name": name, "arr": arr, "color": ln["color"], "visible": ln["visible"]})

        if key in ("MA", "EMA", "RSI"):
            f = {"MA": ind.ma, "EMA": ind.ema, "RSI": ind.rsi}[key]
            for ln in st["lines"]:
                put(str(ln["period"]), f"{key}{ln['period']}", f(c, ln["period"]), ln)
            return out
        lines = {ln["key"]: ln for ln in st["lines"]}
        if key == "BOLL":
            mid, up, lo = ind.boll(c, p["period"], p["mult"])
            for k, arr in (("MID", mid), ("UP", up), ("LOW", lo)):
                put(k, k, arr, lines[k])
        elif key == "VEGAS":
            v = ind.vegas(c, p["filter"], p["t1a"], p["t1b"], p["t2a"], p["t2b"], p["tunnel2"])
            per = {"FILTER": p["filter"], "T1A": p["t1a"], "T1B": p["t1b"], "T2A": p["t2a"], "T2B": p["t2b"]}
            for k, arr in v.items():
                put(k, f"EMA{per[k]}", arr, lines[k])
        elif key == "DC":
            h = np.array([x.high for x in self.candles])
            l = np.array([x.low for x in self.candles])
            up, mid, lo = ind.donchian(h, l, p["period"])
            for k, arr, nm in (("UPPER", up, tr("上")), ("MID", mid, tr("中")), ("LOWER", lo, tr("下"))):
                put(k, f"DC{nm}", arr, lines[k])
        elif key == "MACD":
            dif, dea, hist = ind.macd(c, p["fast"], p["slow"], p["signal"])
            put("DIF", "DIF", dif, lines["DIF"])
            put("DEA", "DEA", dea, lines["DEA"])
            out.append({"key": "HIST", "name": "MACD", "arr": hist, "color": None, "visible": True})
        elif key == "KDJ":
            h = np.array([x.high for x in self.candles])
            l = np.array([x.low for x in self.candles])
            k_, d_, j_ = ind.kdj(h, l, c, p["n"], p["m1"], p["m2"])
            for k, arr in (("K", k_), ("D", d_), ("J", j_)):
                put(k, k, arr, lines[k])
        return out

    def main_lines(self) -> list[tuple[str, np.ndarray]]:
        """主图可见指标线 [(名称, 数组)]。"""
        if not self.candles:
            return []
        return [(s["name"], s["arr"]) for k in self.mainEnabled for s in self._series(k) if s["visible"]]

    def sub_lines(self) -> list[tuple[str, np.ndarray]]:
        if not self.candles:
            return []
        return [(s["name"], s["arr"]) for s in self._series(self.subIndicator) if s["visible"] and s["color"]]

    def _fill(self, plot, x, a, b, color: str, alpha: float):
        """两条线之间半透明填充（只取两者都有值的区间，避开前 N-1 根 NaN）。"""
        ok = np.isfinite(a) & np.isfinite(b)
        if alpha <= 0 or ok.sum() < 2:
            return None
        s0 = int(np.argmax(ok))
        c1 = pg.PlotCurveItem(x[s0:], np.nan_to_num(a[s0:]))
        c2 = pg.PlotCurveItem(x[s0:], np.nan_to_num(b[s0:]))
        col = QColor(color)
        col.setAlphaF(float(alpha))
        f = pg.FillBetweenItem(c1, c2, brush=col)
        f.setZValue(-10)
        plot.addItem(f)
        self.fillItems.append(f)
        return f

    def _ind_signature(self):
        return (tuple(self.mainEnabled), self.subIndicator, isDarkTheme(),
                repr([isx.settings()[k] for k in list(self.mainEnabled) + [self.subIndicator]]))

    def _update_indicators_fast(self) -> bool:
        """指标结构没变（同样的指标/参数/主题）时就地 setData，不重建图元。成功返回 True。"""
        plan = getattr(self, "_indPlan", None)
        if not plan or not self.candles or plan["sig"] != self._ind_signature():
            return False
        x = np.arange(len(self.candles), dtype=float)
        main = {k: self._series(k) for k in self.mainEnabled}
        sub = self._series(self.subIndicator)
        try:
            for it, k, sk in plan["main"]:
                arr = next(s["arr"] for s in main[k] if s["key"] == sk)
                it.setData(x, arr, connect="finite")
            for c1, c2, k, ka, kb in plan["fill"]:
                by = {s["key"]: s["arr"] for s in main[k]}
                a, b = by[ka], by[kb]
                ok = np.isfinite(a) & np.isfinite(b)
                s0 = int(np.argmax(ok)) if ok.any() else 0
                c1.setData(x[s0:], np.nan_to_num(a[s0:]))
                c2.setData(x[s0:], np.nan_to_num(b[s0:]))
            by_sub = {s["key"]: s["arr"] for s in sub}
            for it, sk in plan["sub"]:
                it.setData(x, by_sub[sk], connect="finite")
            if plan["hist"] is not None:
                pos, neg = plan["hist"]
                h = np.nan_to_num(by_sub["HIST"])
                pos.setOpts(x=x, height=np.where(h >= 0, h, 0.0))
                neg.setOpts(x=x, height=np.where(h < 0, h, 0.0))
        except (StopIteration, KeyError):
            return False
        self._mainSeries, self._subSeries = main, sub
        self._update_legends(len(self.candles) - 1)
        return True

    def _update_indicators(self, fast: bool = False):
        if fast and self._update_indicators_fast():
            return
        self._indPlan = None
        for it in self.mainItems + getattr(self, "fillItems", []):
            self.pricePlot.removeItem(it)
        for it in self.subItems:
            self.subPlot.removeItem(it)
        self.mainItems, self.subItems, self.fillItems = [], [], []
        self._mainSeries: dict[str, list[dict]] = {}
        self._subSeries: list[dict] = []
        if not self.candles:
            self._update_legends(-1)
            return
        x = np.arange(len(self.candles), dtype=float)
        plan = {"sig": self._ind_signature(), "main": [], "fill": [], "sub": [], "hist": None}
        for key in self.mainEnabled:
            st = isx.settings()[key]
            ser = self._series(key)
            self._mainSeries[key] = ser
            for s in ser:
                if s["visible"]:
                    it = pg.PlotDataItem(x, s["arr"], pen=pg.mkPen(s["color"], width=st["width"]), connect="finite")
                    self.pricePlot.addItem(it)
                    self.mainItems.append(it)
                    plan["main"].append((it, key, s["key"]))
            by = {s["key"]: s for s in ser}
            p = st["params"]
            pairs = []
            if key == "VEGAS":
                pairs.append(("T1A", "T1B"))
                if p["tunnel2"]:
                    pairs.append(("T2A", "T2B"))
            elif key == "DC":
                pairs.append(("UPPER", "LOWER"))
            for ka, kb in pairs:
                f = self._fill(self.pricePlot, x, by[ka]["arr"], by[kb]["arr"], by[ka]["color"], p["alpha"])
                if f is not None:
                    plan["fill"].append((f.curves[0], f.curves[1], key, ka, kb))
                elif p["alpha"] > 0:
                    plan = None if plan is None else {**plan, "sig": None}   # 数据不足没画出填充：下次完整重建
        st = isx.settings()[self.subIndicator]
        self._subSeries = self._series(self.subIndicator)
        for s in self._subSeries:
            if s["key"] == "HIST":
                # 红绿柱各用一个 BarGraphItem（单一画刷），避免每根柱子单独建 QPen/QBrush
                up, down = up_down_colors()
                h = np.nan_to_num(s["arr"])
                pos = pg.BarGraphItem(x=x, height=np.where(h >= 0, h, 0.0), width=0.6, brush=up, pen=pg.mkPen(None))
                neg = pg.BarGraphItem(x=x, height=np.where(h < 0, h, 0.0), width=0.6, brush=down, pen=pg.mkPen(None))
                for bars in (pos, neg):
                    self.subPlot.addItem(bars)
                    self.subItems.append(bars)
                if plan is not None:
                    plan["hist"] = (pos, neg)
        for s in self._subSeries:
            if s["color"] and s["visible"]:
                it = pg.PlotDataItem(x, s["arr"], pen=pg.mkPen(s["color"], width=st["width"]), connect="finite")
                self.subPlot.addItem(it)
                self.subItems.append(it)
                if plan is not None:
                    plan["sub"].append((it, s["key"]))
        self._indPlan = plan
        if self.subIndicator == "RSI":
            for v in (30, 70):
                ln = pg.InfiniteLine(pos=v, angle=0, pen=pg.mkPen((128, 128, 128), style=Qt.PenStyle.DotLine))
                self.subPlot.addItem(ln, ignoreBounds=True)
                self.subItems.append(ln)
        self._update_legends(len(self.candles) - 1)

    def indicator_text(self, i: int) -> str:
        parts = []
        for name, arr in self.main_lines() + self.sub_lines():
            if 0 <= i < len(arr) and not np.isnan(arr[i]):
                parts.append(f"{name} {arr[i]:,.2f}")
        return "   ".join(parts)

    # ---- 图例（主图/副图左上角，带参数；单击打开设置）----
    def _init_legends(self):
        from .indicator_dialog import LegendLabel
        self._legendIdx = -1
        self.mainLegendBox = QFrame(self.glw)
        self.mainLegendBox.setObjectName("mainLegendBox")
        self.mainLegendBox.setStyleSheet("#mainLegendBox{background:transparent;}")
        v = QVBoxLayout(self.mainLegendBox)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.mainLegends: dict[str, LegendLabel] = {}
        for k in isx.MAIN_KEYS:
            lb = LegendLabel(k, self.mainLegendBox)
            lb.clicked.connect(self.open_indicator_settings)
            v.addWidget(lb)
            self.mainLegends[k] = lb
        self.subLegend = LegendLabel(self.subIndicator, self.glw)
        self.subLegend.clicked.connect(lambda _k: self.open_indicator_settings(self.subIndicator))

    def legend_text(self, key: str, i: int, series: list[dict] | None = None) -> str:
        """图例纯文本，如 “BOLL(20,2)  MID 1.00  UP 2.00 …”。"""
        ser = series if series is not None else (self._mainSeries.get(key) if key in isx.MAIN_KEYS
                                                 else self._subSeries) or []
        parts = [isx.settings().label(key)]
        for s in ser:
            if s["visible"] and 0 <= i < len(s["arr"]) and np.isfinite(s["arr"][i]):
                parts.append(f"{s['name']} {s['arr'][i]:,.2f}")
        return "  ".join(parts)

    def _legend_html(self, key: str, i: int, ser: list[dict]) -> str:
        fg = "#c9ccd1" if isDarkTheme() else "#3c4043"
        out = [f"<span style='color:{fg};font-weight:600'>{isx.settings().label(key)}</span>"]
        for s in ser:
            if not s["visible"]:
                continue
            val = s["arr"][i] if 0 <= i < len(s["arr"]) else np.nan
            txt = f"{val:,.2f}" if np.isfinite(val) else "--"
            col = s["color"] or (up_down_colors()[0 if np.isfinite(val) and val >= 0 else 1].name())
            out.append(f"<span style='color:{col}'>{s['name']} {txt}</span>")
        return "&nbsp;&nbsp;".join(out)

    def _update_legends(self, i: int):
        if not hasattr(self, "mainLegends"):
            return
        if i < 0 or i >= len(self.candles):
            i = len(self.candles) - 1
        self._legendIdx = i
        has = bool(self.candles)
        for k, lb in self.mainLegends.items():
            on = has and k in self.mainEnabled
            lb.setVisible(on)
            if on:
                lb.setText(self._legend_html(k, i, getattr(self, "_mainSeries", {}).get(k, [])))
                lb.adjustSize()
        self.mainLegendBox.adjustSize()
        self.subLegend.key = self.subIndicator
        self.subLegend.setToolTip(tr("单击设置 {n} 参数", n=isx.display_name(self.subIndicator)))
        self.subLegend.setVisible(has and (not self.splitMode or self.subVisible))
        if has:
            self.subLegend.setText(self._legend_html(self.subIndicator, i, getattr(self, "_subSeries", [])))
            self.subLegend.adjustSize()
        self._place_legends()

    def _place_legends(self):
        if not hasattr(self, "mainLegends"):
            return
        r = self.glw.mapFromScene(self.pricePlot.vb.sceneBoundingRect().topLeft())
        self.mainLegendBox.move(r.x() + 6, r.y() + 4)
        self.mainLegendBox.raise_()
        r2 = self.glw.mapFromScene(self.subPlot.vb.sceneBoundingRect().topLeft())
        self.subLegend.move(r2.x() + 6, r2.y() + 2)
        self.subLegend.raise_()

    # ---- 显示 ----
    def _update_title(self):
        self.titleLabel.setText(f"{self.symbol}  ·  {self.exchange.upper()}  ·  {self.period}")
        if self.candles:
            c, up = self.candles[-1], up_down_colors()[0]
            first = self.candles[max(0, len(self.candles) - 1)]
            col = up if c.close >= c.open else up_down_colors()[1]
            self.priceLabel.setText(f"{c.close:,.2f}")
            if hasattr(self, "tradePanel"):
                self.tradePanel.set_market(self.exchange, self.symbol, c.close)
            self.priceLabel.setStyleSheet(f"font-size:18px;font-weight:600;color:{col.name()};")

    def _show_info(self, i: int):
        if not (0 <= i < len(self.candles)):
            return
        c = self.candles[i]
        prev = self.candles[i - 1].close if i > 0 else c.open
        chg = (c.close / prev - 1) * 100 if prev else 0
        t = datetime.fromtimestamp(c.ts / 1000).strftime("%Y-%m-%d %H:%M")
        self.infoLabel.setText(
            f"{t}   " + tr("开") + f" {c.open:,.2f}   " + tr("高") + f" {c.high:,.2f}   " + tr("低") + f" {c.low:,.2f}   " + tr("收") + f" {c.close:,.2f}   "
            + tr("涨跌") + f" {chg:+.2f}%   " + tr("量") + f" {c.volume:,.2f}")
        self._update_legends(i)

    def _on_mouse(self, evt):
        pos = evt[0]
        for pl in (self.pricePlot, self.volPlot, self.subPlot):
            if pl.sceneBoundingRect().contains(pos):
                pt = pl.vb.mapSceneToView(pos)
                self.move_crosshair(pt.x(), pt.y() if pl is self.pricePlot else None)
                return

    # ---- 画线 ----
    def _period_ms(self) -> int:
        return PERIOD_MS.get(self.period, 60000)

    def _pick_tool(self, k: str):
        """点击工具按钮：再次点击已选中的工具回到光标；锁定时不进入画线模式。"""
        if k == "none" or k == self.tool or self.drawingsLocked:
            self.set_tool(None)
        else:
            self.set_tool(k)

    def set_tool(self, kind: str | None):
        """切换画线模式，并同步按钮选中状态（程序内部切换也走这里，保证一致）。"""
        self.tool = kind
        self.pending = []
        self.toolButtons[kind or "none"].setChecked(True)  # 互斥组自动取消其他按钮
        self.redraw_drawings()

    def add_point(self, x: float, y: float):
        """画线模式下落一个锚点；锚点够数则生成并保存图形。"""
        if not self.tool or not self.candles or self.drawingsLocked:
            return
        ts = dw.x_to_ts([c.ts for c in self.candles], x, self._period_ms())
        self.pending.append((ts, float(y)))
        if len(self.pending) >= dw.POINTS_NEEDED[self.tool]:
            self.drawings.append(dw.Drawing(self.tool, list(self.pending)))
            self.pending = []
            self.drawStore.set(self.exchange, self.symbol, self.drawings)
            if not self.continuousDraw:  # 与 TradingView 一致：画完一条自动回到光标模式
                self.set_tool(None)
                return
        self.redraw_drawings()

    def undo_drawing(self):
        if self.pending:
            self.pending = []
        elif self.drawings:
            self.drawings.pop()
            self.drawStore.set(self.exchange, self.symbol, self.drawings)
        self.redraw_drawings()

    def clear_drawings(self):
        self.drawings, self.pending = [], []
        self.drawStore.set(self.exchange, self.symbol, [])
        self.redraw_drawings()

    def _on_click(self, ev):
        if not self.tool or ev.button() != Qt.MouseButton.LeftButton:
            return
        if not self.pricePlot.sceneBoundingRect().contains(ev.scenePos()):
            return
        pt = self.pricePlot.vb.mapSceneToView(ev.scenePos())
        self.add_point(pt.x(), pt.y())
        ev.accept()

    def redraw_drawings(self):
        for it in self.drawItems:
            self.pricePlot.removeItem(it)
        self.drawItems = []
        if not self.candles or self.drawingsHidden:
            return
        tss, pm = [c.ts for c in self.candles], self._period_ms()
        n = len(self.candles)
        col = "#f59e0b"

        def add(it):
            self.pricePlot.addItem(it, ignoreBounds=True)
            self.drawItems.append(it)

        def line(xs, ys, color=col, style=Qt.PenStyle.SolidLine):
            add(pg.PlotCurveItem(xs, ys, pen=pg.mkPen(color, width=1.5, style=style)))

        for d in self.drawings:
            pts = [(dw.ts_to_x(tss, t, pm), p) for t, p in d.points]
            if d.kind == "hline":
                add(pg.InfiniteLine(pos=pts[0][1], angle=0, pen=pg.mkPen(col, width=1.5)))
            elif d.kind == "trend" and len(pts) == 2:
                (x1, y1), (x2, y2) = pts
                line([x1, x2], [y1, y2])
                for x, y in pts:
                    add(pg.ScatterPlotItem([x], [y], size=6, brush=col, pen=None))
            elif d.kind == "ray" and len(pts) == 2:
                (x1, y1), (x2, y2) = pts
                if x2 != x1:
                    far = max(n + 200, x1, x2) if x2 > x1 else min(-200, x1, x2)
                    line([x1, far], [y1, y1 + (y2 - y1) / (x2 - x1) * (far - x1)])
                add(pg.ScatterPlotItem([x1], [y1], size=6, brush=col, pen=None))
            elif d.kind == "rect" and len(pts) == 2:
                (x1, y1), (x2, y2) = pts
                r = pg.QtWidgets.QGraphicsRectItem(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1))
                r.setPen(pg.mkPen(col, width=1.2))
                r.setBrush(pg.mkBrush(245, 158, 11, 40))
                add(r)
            elif d.kind == "fib" and len(pts) == 2:
                (x1, y1), (x2, y2) = pts
                xa, xb = min(x1, x2), max(max(x1, x2), n + 2)
                line([x1, x2], [y1, y2], "#888888", Qt.PenStyle.DashLine)
                for r, price in dw.fib_prices(y1, y2):
                    line([xa, xb], [price, price], col if r in (0.0, 0.5, 1.0) else "#3b82f6")
                    lab = pg.TextItem(f"{r:g}  {price:,.2f}", color=col, anchor=(0, 1))
                    lab.setPos(xa, price)
                    add(lab)
        for t, p in self.pending:
            add(pg.ScatterPlotItem([dw.ts_to_x(tss, t, pm)], [p], size=8, brush="#ef4444", pen=None))

    def move_crosshair(self, x: float, y: float | None):
        i = int(round(x))
        for ln in self.vLines:
            ln.setPos(i)
        if y is not None:
            self.hLine.setPos(y)
        self._show_info(i)

    # ---- 多图紧凑模式：主图优先 + 可拖动分隔条 ----
    def enable_split_layout(self, sub_visible: bool, main_ratio: float):
        """多图格子专用：主图按比例占满，成交量与副图压缩为固定高度，主图下方加可拖动分隔条。
        单图看盘页不调用，保持原有 4:1:2 行比例。"""
        from ...core.multi_layout import clamp_ratio
        if not self.splitMode:
            self.splitMode = True
            self.volTimeAxis = TimeAxis(self)
            self.volPlot.setAxisItems({"bottom": self.volTimeAxis})
            self.volTimeAxis.setHeight(SPLIT_AXIS_H)
            self.subPlot.getAxis("bottom").setHeight(SPLIT_AXIS_H)
            self.apply_theme()
            for pl in (self.volPlot, self.subPlot):
                pl.setMinimumHeight(0)
            self.splitHandle = SplitHandle(self)
            self.glw.installEventFilter(self)
            self.subToggleBtn.show()
            self.periodBar.hide()
            self.periodCombo.show()
            self.symbolBtn.setText(tr("交易对 ▾"))
        self.subVisible = bool(sub_visible)
        self.mainRatio = clamp_ratio(main_ratio, self.subVisible)
        self.subToggleBtn.setChecked(self.subVisible)
        self._apply_split()

    def set_sub_visible(self, visible: bool, save: bool = True):
        from ...core.multi_layout import clamp_ratio, default_ratio
        if not self.splitMode:
            return
        if bool(visible) != self.subVisible:
            self.subVisible = bool(visible)
            self.mainRatio = default_ratio(self.subVisible)
        self.mainRatio = clamp_ratio(self.mainRatio, self.subVisible)
        self.subToggleBtn.setChecked(self.subVisible)
        self._apply_split()
        if save and self.onSplitChanged:
            self.onSplitChanged(self.subVisible, self.mainRatio)

    def set_main_ratio(self, ratio: float, save: bool = True):
        from ...core.multi_layout import clamp_ratio
        if not self.splitMode:
            return
        self.mainRatio = clamp_ratio(ratio, self.subVisible)
        self._apply_split()
        if save and self.onSplitChanged:
            self.onSplitChanged(self.subVisible, self.mainRatio)

    def split_heights(self, total: float | None = None) -> tuple[int, int, int]:
        """按当前比例计算 (主图, 成交量, 副图) 高度（像素）。"""
        from ...core.multi_layout import SUB_SHARE
        H = total if total is not None else self._plot_area_height()
        eff = max(0.0, H - SPLIT_AXIS_H)  # 时间轴高度单独留出，比例只按绘图区计算
        rest = eff * (1 - self.mainRatio)
        if self.subVisible:
            sub_h = int(round(rest * SUB_SHARE))
            vol_h = int(round(rest - sub_h))
            sub_h += SPLIT_AXIS_H
        else:
            sub_h, vol_h = 0, int(round(rest)) + SPLIT_AXIS_H
        return int(H) - vol_h - sub_h, vol_h, sub_h

    def _plot_area_height(self) -> float:
        lay = self.glw.ci.layout
        m = lay.getContentsMargins()
        n = 3 if self.subVisible else 2
        return max(0.0, self.glw.viewport().height() - m[1] - m[3] - lay.verticalSpacing() * (n - 1))

    def _apply_split(self):
        lay = self.glw.ci.layout
        _, vol_h, sub_h = self.split_heights()
        self.subPlot.setVisible(self.subVisible)
        self.subPlot.getAxis("bottom").setVisible(self.subVisible)
        self.volPlot.getAxis("bottom").setVisible(not self.subVisible)
        lay.setRowStretchFactor(0, 1)
        lay.setRowStretchFactor(1, 0)
        lay.setRowStretchFactor(2, 0)
        lay.setRowFixedHeight(1, vol_h)
        self.volPlot.setFixedHeight(vol_h)
        lay.setRowFixedHeight(2, sub_h)
        self.subPlot.setFixedHeight(sub_h)
        lay.setRowSpacing(1, 0 if not self.subVisible else lay.verticalSpacing())
        if hasattr(self, "mainLegends"):
            self._update_legends(self._legendIdx)
        lay.invalidate()
        lay.activate()
        self._place_handle()

    def _place_handle(self):
        if not self.splitMode:
            return
        g = self.pricePlot.geometry()
        y = int(g.bottom()) - SplitHandle.H // 2
        self.splitHandle.setGeometry(0, max(0, y), self.glw.width(), SplitHandle.H)
        self.splitHandle.raise_()
        self.splitHandle.show()

    def eventFilter(self, obj, e):
        if obj in (getattr(self, "bodySplit", None), getattr(self, "mainSplit", None)) and e.type() in (
                QEvent.Resize, QEvent.Show, QEvent.LayoutRequest):
            QTimer.singleShot(0, self._place_tabs)
        if self.splitMode and obj is self.glw and e.type() == QEvent.Type.Resize:
            QTimer.singleShot(0, self._apply_split)
        return super().eventFilter(obj, e)

    def showEvent(self, e):
        super().showEvent(e)
        if getattr(self, "_pendingLoad", False):
            QTimer.singleShot(0, self.load)
        if not getattr(self, "_sizesInit", False) and self.bodySplit.width() > 600:
            self._sizesInit = True
            self._init_sizes()
        QTimer.singleShot(0, self._place_tabs)

    def _init_sizes(self):
        W, H = self.bodySplit.width(), self.mainSplit.height()
        r = 250 if self.rightPanel.isVisibleTo(self) else 0
        t = 260 if self.tradePanel.isVisibleTo(self) else 0
        tl = 36 if self.toolsPanel.isVisibleTo(self) else 0
        self.bodySplit.setSizes([tl, max(W - tl - r - t - 10, 300), r, t])
        if self.positionDock.isVisibleTo(self):
            self.mainSplit.setSizes([max(H - 190, 200), 190])

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not getattr(self, "_sizesInit", False) and self.isVisible() and self.bodySplit.width() > 600:
            self._sizesInit = True
            QTimer.singleShot(0, self._init_sizes)

    def closeEvent(self, e):
        self._unsubscribe()
        super().closeEvent(e)


SPLIT_AXIS_H = 24  # 多图紧凑模式下时间轴高度


class SplitHandle(QFrame):
    """主图与成交量/副图之间的可拖动分隔条（多图格子用）。"""
    H = 6

    def __init__(self, owner: "ChartPage"):
        super().__init__(owner.glw)
        self.owner = owner
        self.setObjectName("splitHandle")
        self.setCursor(Qt.CursorShape.SplitVCursor)
        self.setToolTip(tr("拖动调整主图 / 副图高度"))
        self.setStyleSheet("#splitHandle{background:transparent;}"
                           "#splitHandle:hover{background:rgba(128,128,128,90);}")
        self._drag = False

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = True
            e.accept()

    def mouseMoveEvent(self, e):
        if not self._drag:
            return
        o = self.owner
        y = self.mapTo(o.glw, e.position().toPoint()).y()
        top = o.pricePlot.geometry().top()
        H = o._plot_area_height()
        if H > 0:
            o.set_main_ratio((y - top) / H, save=False)

    def mouseReleaseEvent(self, e):
        if self._drag:
            self._drag = False
            o = self.owner
            if o.onSplitChanged:
                o.onSplitChanged(o.subVisible, o.mainRatio)
