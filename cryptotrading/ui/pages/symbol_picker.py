# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""标的选择器：交易所 / 现货·合约 / 搜索 / 最新价涨跌幅 / 自选星标。"""
from __future__ import annotations
from ...i18n import tr

import asyncio

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHBoxLayout, QHeaderView, QTableWidgetItem, QAbstractItemView
from qfluentwidgets import BodyLabel, SearchLineEdit, SegmentedWidget, TableWidget, isDarkTheme, qconfig

from ...config import cfg
from ...config.config import EXCHANGES
from ...core.datahub import demo_enabled, demo_tickers
from ...core.watchlist import Watchlist, shared_watchlist
from ..themed_dialog import ThemedDialog
from .market_table import DEMO_SYMBOLS, fmt_price, up_down_color


def filter_tickers(tickers, keyword: str = "", only_fav: bool = False, exchange: str = "",
                   wl: Watchlist | None = None, market: str = "spot"):
    kw = keyword.strip().upper().replace("-", "/")
    out = []
    for t in tickers:
        if kw and kw not in t.symbol.upper():
            continue
        if only_fav and wl is not None and wl.key(exchange, t.symbol, market) not in wl:
            continue
        out.append(t)
    return out


class SymbolPicker(ThemedDialog):
    """交易对选择弹框（看盘页与多图页共用）。F17t：无边框 + 自绘主题标题栏。"""

    def __init__(self, exchange: str, parent=None, watchlist: Watchlist | None = None):
        super().__init__(tr("选择交易对"), parent, "symbolPicker")
        self.resize(520, 560)
        self.exchange, self.market = exchange, "spot"
        self.chosen: tuple[str, str, str] | None = None  # (exchange, symbol, market)
        self.wl = watchlist or shared_watchlist()   # F17k：与自选页同一来源
        self.tickers = []
        self._task = None
        lay = self.bodyLayout
        self.exBar = SegmentedWidget(self)
        for e in EXCHANGES:
            self.exBar.addItem(e, e.upper(), lambda _=False, e=e: self.set_exchange(e))
        self.exBar.setCurrentItem(exchange if exchange in EXCHANGES else EXCHANGES[0])
        self.mkBar = SegmentedWidget(self)
        self.mkBar.addItem("spot", tr("现货"), lambda: self.set_market("spot"))
        self.mkBar.addItem("swap", tr("U本位合约"), lambda: self.set_market("swap"))
        self.mkBar.setCurrentItem("spot")
        self.favBar = SegmentedWidget(self)
        self.favBar.addItem("all", tr("全部"), lambda: self.set_only_fav(False))
        self.favBar.addItem("fav", tr("★ 自选"), lambda: self.set_only_fav(True))
        self.favBar.setCurrentItem("all")
        self.only_fav = False
        top = QHBoxLayout()
        top.addWidget(self.mkBar)
        top.addWidget(self.favBar)
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText(tr("搜索交易对，如 BTC"))
        self.search.textChanged.connect(self.refresh)
        self.status = BodyLabel("", self)
        self.table = TableWidget(self)
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["★", tr("交易对"), tr("最新价"), tr("24h涨跌")])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        # F17t：交易对列拉伸，表格铺满宽度，右侧不再留空白列
        hh = self.table.horizontalHeader()
        hh.setStretchLastSection(False)
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 40)
        self.table.setColumnWidth(2, 120)
        self.table.setColumnWidth(3, 100)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.cellClicked.connect(self._clicked)
        self.table.cellDoubleClicked.connect(self._double)
        for w in (self.exBar,):
            lay.addWidget(w)
        lay.addLayout(top)
        lay.addWidget(self.search)
        lay.addWidget(self.table, 1)
        lay.addWidget(self.status)
        self.apply_theme()
        qconfig.themeChanged.connect(self._on_theme)
        self.wl.changed.connect(self._on_wl)   # F17k：别处改自选时星标同步
        self.load()

    def _on_wl(self, *_):
        try:
            self.refresh()
        except RuntimeError:   # 对话框已销毁
            pass

    # ---- 主题 ----
    def _on_theme(self, *_):
        try:
            self.apply_theme()
        except RuntimeError:   # 对话框已销毁
            pass

    def apply_theme(self):
        dark = isDarkTheme()
        bg, fg = ("#202124", "#e8eaed") if dark else ("#ffffff", "#202124")
        sub, line = ("#2b2d31", "#3c4043") if dark else ("#f5f5f5", "#d0d0d0")
        self.bg, self.fg = bg, fg
        # 弹框是独立顶层窗口且可能挂在带样式表的看盘页/多图格子下：把所有子控件颜色显式写全
        self.setStyleSheet(
            f"QDialog#symbolPicker{{background:{bg};color:{fg};}}"
            f"QDialog#symbolPicker QLabel{{color:{fg};background:transparent;}}"
            f"QDialog#symbolPicker QLineEdit{{background:{sub};color:{fg};border:1px solid {line};}}"
            f"QDialog#symbolPicker QTableWidget{{background:{bg};color:{fg};gridline-color:{line};border:none;}}"
            f"QDialog#symbolPicker QTableWidget::item{{color:{fg};}}"
            f"QDialog#symbolPicker QHeaderView::section{{background:{sub};color:{fg};border:none;padding:4px;}}"
            f"QDialog#symbolPicker QTableCornerButton::section{{background:{sub};}}"
            + self.dialog_style(bg))   # F17t：自绘标题栏/边框随主题
        self.table.viewport().update()
        self.refresh()

    def done(self, r):
        try:
            qconfig.themeChanged.disconnect(self._on_theme)
        except (RuntimeError, TypeError):
            pass
        try:
            self.wl.changed.disconnect(self._on_wl)
        except (RuntimeError, TypeError):
            pass
        super().done(r)

    # ---- 状态 ----
    def set_exchange(self, e: str):
        self.exchange = e
        self.load()

    def set_market(self, m: str):
        self.market = m
        self.load()

    def set_only_fav(self, v: bool):
        self.only_fav = v
        self.refresh()

    def load(self):
        if demo_enabled():
            syms = DEMO_SYMBOLS if self.market == "spot" else [s + "/SWAP" for s in DEMO_SYMBOLS]
            self.set_tickers(demo_tickers(syms))
            return
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = asyncio.ensure_future(self._fetch())

    async def _fetch(self):
        from ...exchanges import create_adapter
        from ...core.ticker_cache import TickerCache
        tc, ex, mk = TickerCache(), self.exchange, self.market
        hit = tc.load(ex, mk)
        if hit:                      # F17v：缓存优先，立即显示
            self.set_tickers(hit[0])
        else:
            self.status.setText(tr("加载中…"))
        try:
            ad = create_adapter(ex, cfg.proxy_url())
            fresh = await ad.fetch_tickers(mk)
            tc.save(ex, mk, fresh)
            if (ex, mk) == (self.exchange, self.market):
                self.set_tickers(fresh)
        except Exception as e:  # noqa: BLE001
            self.status.setText(tr("加载失败：{e}", e=type(e).__name__))

    def set_tickers(self, tickers):
        new = sorted(tickers, key=lambda t: -t.quote_vol24h)
        if getattr(self, "_shown", None) == [(t.symbol, t.last) for t in new]:
            return                   # 无差异不重建
        self._shown = [(t.symbol, t.last) for t in new]
        self.tickers = new
        sb = self.table.verticalScrollBar()
        pos = sb.value()
        sel = self.table.currentRow()
        selsym = self.rows[sel].symbol if 0 <= sel < len(getattr(self, "rows", [])) else None
        self.refresh()               # 搜索词保持在输入框中
        if selsym:
            for i, t in enumerate(self.rows):
                if t.symbol == selsym:
                    self.table.selectRow(i)
                    break
        sb.setValue(pos)

    def refresh(self, *_):
        rows = filter_tickers(self.tickers, self.search.text(), self.only_fav, self.exchange, self.wl, self.market)[:300]
        self.rows = rows
        self.table.setRowCount(len(rows))
        for r, t in enumerate(rows):
            fav = self.wl.key(self.exchange, t.symbol, self.market) in self.wl
            pct = t.change_pct
            cells = ["★" if fav else "☆", t.symbol, fmt_price(t.last), f"{pct:+.2f}%"]
            for c, v in enumerate(cells):
                it = QTableWidgetItem(v)
                it.setForeground(QColor("#e8eaed" if isDarkTheme() else "#202124"))
                if c == 3:
                    it.setForeground(up_down_color(pct))
                if c == 0 and fav:
                    it.setForeground(QColor("#f59e0b"))
                self.table.setItem(r, c, it)
        self.status.setText(tr("{n} 个交易对", n=len(rows)))

    def _clicked(self, r: int, c: int):
        if c == 0 and r < len(self.rows):
            self.wl.toggle(self.wl.key(self.exchange, self.rows[r].symbol, self.market))
            self.refresh()

    def _double(self, r: int, c: int):
        if c != 0 and r < len(self.rows):
            self.choose(self.rows[r].symbol)

    def choose(self, symbol: str):
        self.chosen = (self.exchange, symbol, self.market)
        self.accept()
