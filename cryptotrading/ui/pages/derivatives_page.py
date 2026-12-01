# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""合约数据页：资金费率柱图、持仓量折线、多空比折线；演示模式使用模拟数据。

每张图带十字光标与悬停提示（时间 + 具体数值），见 chart_hover.ChartHover。
"""
from __future__ import annotations
from ...i18n import tr

import asyncio
import os

import pyqtgraph as pg
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout
from qfluentwidgets import qconfig, BodyLabel, ComboBox, InfoBar, PrimaryPushButton, TitleLabel, isDarkTheme

from ...config import cfg
from ...core.datahub import demo_enabled
from ...core.derivatives import DerivData, base_of, demo_derivatives, fetch_derivatives
from .chart_hover import (ChartHover, HoverSeries, ValueAxis, axis_abbr, axis_pct, axis_ratio, fmt_abbr,
                          fmt_pct4, fmt_ratio2)

SYMBOLS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT", "DOGE/USDT"]
EXCHANGES = ["okx", "binance", "bybit", "bitget"]
OI_COLOR, LS_COLOR = "#3b82f6", "#f59e0b"


def oi_unit(exchange: str, symbol: str) -> str:
    """持仓量单位：OKX 统计接口为 USD，其余交易所为币本位数量。"""
    return "USD" if exchange == "okx" else base_of(symbol)


from ..theme import PAGE_MARGINS, page_title

class DerivativesPage(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("derivativesPage")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(*PAGE_MARGINS)
        lay.setSpacing(10)
        lay.addWidget(page_title(tr("合约数据"), self))
        bar = QHBoxLayout()
        self.exBox = ComboBox(self)
        self.exBox.addItems(EXCHANGES)
        self.symBox = ComboBox(self)
        self.symBox.addItems(SYMBOLS)
        self.periodBox = ComboBox(self)
        self.periodBox.addItems(["5m", "1h", "4h"])
        self.periodBox.setCurrentText("1h")
        self.btn = PrimaryPushButton(tr("刷新"), self)
        self.btn.clicked.connect(self.refresh)
        self.summary = BodyLabel("", self)
        for w in (self.exBox, self.symBox, self.periodBox, self.btn, self.summary):
            bar.addWidget(w)
        bar.addStretch(1)
        lay.addLayout(bar)
        self.plots = {}
        self.hovers: dict[str, ChartHover] = {}
        for key, title, axfmt in (("funding", tr("资金费率 (%)"), axis_pct), ("oi", tr("持仓量"), axis_abbr),
                                  ("ls", tr("多空账户比"), axis_ratio)):
            p = pg.PlotWidget(axisItems={"bottom": pg.DateAxisItem(), "left": ValueAxis(axfmt)})
            p.setTitle(title)
            p.showGrid(x=True, y=True, alpha=0.2)
            p.setMouseTracking(True)
            self.plots[key] = p
            self.hovers[key] = ChartHover(p, isDarkTheme())
            lay.addWidget(p, 1)
        self.apply_theme()
        qconfig.themeChangedFinished.connect(self.apply_theme)
        self.data: DerivData | None = None
        self.exBox.setCurrentText(cfg.defaultExchange.value if hasattr(cfg, "defaultExchange") else "okx")

    def apply_theme(self):
        dark = isDarkTheme()
        for p in self.plots.values():
            p.setBackground("#1b1d23" if dark else "#ffffff")
            for ax in ("left", "bottom"):
                p.getAxis(ax).setPen("#9aa0a6" if dark else "#555")
                p.getAxis(ax).setTextPen("#9aa0a6" if dark else "#555")
        for h in getattr(self, "hovers", {}).values():
            h.apply_theme(dark)

    def set_data(self, d: DerivData):
        self.data = d
        up, down = cfg.upColor() if hasattr(cfg, "upColor") else "#16a34a", "#dc2626"
        for p in self.plots.values():
            p.clear()
        fx = [t / 1000 for t, _ in d.funding_hist]
        fy = [v * 100 for _, v in d.funding_hist]
        if fx:
            w = (fx[-1] - fx[0]) / max(len(fx), 1) * 0.7
            self.plots["funding"].addItem(pg.BarGraphItem(
                x=fx, height=fy, width=w, brushes=[up if v >= 0 else down for v in fy]))
        if d.oi_hist:
            self.plots["oi"].plot([t / 1000 for t, _ in d.oi_hist], [v for _, v in d.oi_hist],
                                  pen=pg.mkPen(OI_COLOR, width=2))
        if d.ls_hist:
            self.plots["ls"].plot([t / 1000 for t, _ in d.ls_hist], [v for _, v in d.ls_hist],
                                  pen=pg.mkPen(LS_COLOR, width=2))
            self.plots["ls"].addItem(pg.InfiniteLine(1.0, angle=0, pen=pg.mkPen("#888", style=pg.QtCore.Qt.DashLine)))
        self.hovers["funding"].set_series(
            [HoverSeries(tr("资金费率"), fx, fy, up, fmt_pct4)] if fx else [])
        unit = oi_unit(d.exchange, d.symbol)
        self.plots["oi"].setTitle(tr("持仓量 ({u})", u=unit))
        self.hovers["oi"].set_series(
            [HoverSeries(tr("持仓量"), [t / 1000 for t, _ in d.oi_hist], [v for _, v in d.oi_hist], OI_COLOR,
                         fmt_abbr(unit))] if d.oi_hist else [])
        self.hovers["ls"].set_series(
            [HoverSeries(tr("多空比"), [t / 1000 for t, _ in d.ls_hist], [v for _, v in d.ls_hist], LS_COLOR,
                         fmt_ratio2)] if d.ls_hist else [])
        if os.environ.get("CRYPTOTRADING_SHOT_HOVER") == "1":  # 仅截图用：把光标定位到持仓量图中间的数据点
            QTimer.singleShot(1200, lambda: self.hovers["oi"].hover_index(len(d.oi_hist) // 2))
        self.summary.setText(f"{d.exchange.upper()} {d.symbol}  " + tr("当前资金费率") + f" {d.funding_rate * 100:+.4f}%")

    def refresh(self):
        ex, sym = self.exBox.currentText(), self.symBox.currentText()
        if demo_enabled():
            self.set_data(demo_derivatives(ex, sym))
            return
        try:
            asyncio.ensure_future(self._load(ex, sym, self.periodBox.currentText()))
        except RuntimeError:  # 无事件循环（测试）
            pass

    async def _load(self, ex, sym, period):
        try:
            self.set_data(await fetch_derivatives(ex, sym, cfg.proxy_url() or None, period))
        except Exception as e:  # noqa: BLE001
            try:
                self.window()
            except RuntimeError:
                return
            InfoBar.error("合约数据获取失败", str(e)[:120], parent=self.window(), duration=4000)

    def load(self):
        self.refresh()
