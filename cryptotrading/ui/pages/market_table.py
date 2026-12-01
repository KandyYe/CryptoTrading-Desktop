# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""行情列表：搜索、点击表头排序、涨跌着色、自选星标。市场页与自选页共用。"""
from __future__ import annotations
from cryptotrading.i18n import tr

import asyncio
from dataclasses import replace

import time
from datetime import datetime

from PySide6.QtCore import QItemSelectionModel, QModelIndex, Qt, QAbstractTableModel, QSortFilterProxyModel, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QStackedLayout, QLabel, QFrame, QHBoxLayout, QHeaderView, QTableView, QVBoxLayout
from qfluentwidgets import BodyLabel, CaptionLabel, ComboBox, PushButton, SearchLineEdit, TableView, TitleLabel

from ...config import EXCHANGES, cfg
from ...core.datahub import demo_enabled, demo_tickers
from ...core.models import Ticker
from ...core.ticker_cache import TickerCache
from ...core.watchlist import Watchlist, shared_watchlist
from ..theme import EmptyState, tokens as T, label_qss, mono_font, style_table, updown_colors

COLUMNS = ["★", tr("交易对"), tr("最新价"), tr("24h涨跌"), tr("24h最高"), tr("24h最低"), tr("24h成交额")]  # 显示时经 tr()
DEMO_SYMBOLS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT", "DOGE/USDT", "BNB/USDT",
                "ADA/USDT", "AVAX/USDT", "LINK/USDT", "TON/USDT", "DOT/USDT", "LTC/USDT"]


def chart_symbol(exchange: str, symbol: str, market: str) -> str:
    """自选里的 BASE/QUOTE + 市场类型 -> 看盘页使用的交易对写法（OKX 合约带 /SWAP）。"""
    if market == "swap" and (exchange == "okx" or demo_enabled()) and not symbol.endswith("/SWAP"):
        return symbol + "/SWAP"
    return symbol


def fmt_price(v: float) -> str:
    if v >= 1000:
        return f"{v:,.2f}"
    if v >= 1:
        return f"{v:.4f}"
    return f"{v:.8f}".rstrip("0")


def fmt_vol(v: float) -> str:
    for unit, d in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if v >= d:
            return f"{v / d:.2f}{unit}"
    return f"{v:.2f}"


class TickerModel(QAbstractTableModel):
    """行情表模型。每行带 (交易所, 市场类型, 是否已有行情)：
    市场页所有行同一交易所现货；自选页（F17k）每行可来自不同交易所/市场。"""

    def __init__(self, exchange: str, watchlist: Watchlist, parent=None):
        super().__init__(parent)
        self.exchange = exchange
        self.watchlist = watchlist
        self.rows: list[Ticker] = []
        self.meta: list[tuple[str, str, bool]] = []
        self.show_exchange = False   # 自选页在交易对列后标注交易所/合约

    def set_exchange(self, exchange: str):
        self.exchange = exchange
        self.set_tickers([])

    def set_tickers(self, tickers: list[Ticker], meta: list[tuple[str, str, bool]] | None = None):
        self.beginResetModel()
        self.rows = list(tickers)
        self.meta = list(meta) if meta is not None else [(self.exchange, "spot", True)] * len(self.rows)
        self.endResetModel()

    def keys(self) -> list[tuple]:
        return [(m[0], m[1], t.symbol) for t, m in zip(self.rows, self.meta)]

    def update_in_place(self, tickers: list[Ticker], meta) -> bool:
        """同一批交易对（顺序一致）时只更新数值并发 dataChanged，不重置模型（不闪烁、不丢选中/滚动）。"""
        meta = list(meta) if meta is not None else [(self.exchange, "spot", True)] * len(tickers)
        new_keys = [(m[0], m[1], t.symbol) for t, m in zip(tickers, meta)]
        if not self.rows or new_keys != self.keys():
            return False
        self.rows, self.meta = list(tickers), meta
        self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, len(COLUMNS) - 1))
        return True

    def refresh_stars(self):
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, 0))

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return tr(COLUMNS[section])
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.TextAlignmentRole:
            return int((Qt.AlignmentFlag.AlignRight if section >= 2 else Qt.AlignmentFlag.AlignLeft
                        if section else Qt.AlignmentFlag.AlignHCenter) | Qt.AlignmentFlag.AlignVCenter)

    def row_info(self, row: int) -> tuple[str, str, bool]:
        return self.meta[row] if row < len(self.meta) else (self.exchange, "spot", True)

    def row_key(self, row: int) -> str:
        ex, mk, _ = self.row_info(row)
        return self.watchlist.key(ex, self.rows[row].symbol, mk)

    def is_fav(self, t: Ticker, row: int | None = None) -> bool:
        if row is None:
            try:
                row = self.rows.index(t)
            except ValueError:
                return self.watchlist.key(self.exchange, t.symbol) in self.watchlist
        return self.row_key(row) in self.watchlist

    def label(self, row: int) -> str:
        t = self.rows[row]
        if not self.show_exchange:
            return t.symbol
        ex, mk, _ = self.row_info(row)
        return f"{t.symbol}  ·  {ex.upper()}" + (tr(" 合约") if mk == "swap" else "")

    def sort_value(self, row: int, col: int):
        t = self.rows[row]
        return (0 if self.is_fav(t, row) else 1, t.symbol) if col == 0 else (
            self.label(row) if col == 1 else
            t.last if col == 2 else t.change_pct if col == 3 else
            t.high24h if col == 4 else t.low24h if col == 5 else t.quote_vol24h)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        r, c = index.row(), index.column()
        t = self.rows[r]
        has = self.row_info(r)[2]
        if role == Qt.ItemDataRole.DisplayRole:
            if c == 0:
                return "★" if self.is_fav(t, r) else "☆"
            if c == 1:
                return self.label(r)
            if not has:
                return "--"
            return (fmt_price(t.last) if c == 2 else
                    f"{t.change_pct:+.2f}%" if c == 3 else fmt_price(t.high24h) if c == 4 else
                    fmt_price(t.low24h) if c == 5 else fmt_vol(t.quote_vol24h))
        if role == Qt.ItemDataRole.UserRole:
            return self.sort_value(r, c)
        if role == Qt.ItemDataRole.ForegroundRole:
            if c == 0:
                return QColor("#F5B301") if self.is_fav(t, r) else QColor("#8A8A8A")
            if c in (2, 3) and has:
                return up_down_color(t.change_pct)
        if role == Qt.ItemDataRole.TextAlignmentRole and c >= 2:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter) if c else int(Qt.AlignmentFlag.AlignCenter)
        if role == Qt.ItemDataRole.FontRole and c >= 2:
            return mono_font(T.FS_BODY)
        return None


def up_down_color(pct: float) -> QColor:
    up, down = updown_colors()
    return QColor(up if pct > 0 else down if pct < 0 else T.palette().text_mute)


class SortProxy(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.keyword = ""
        self.only_fav = False
        self.exchange = ""   # 自选页：按交易所筛选，空=全部
        self.setSortRole(Qt.ItemDataRole.UserRole)

    def set_filter(self, keyword: str | None = None, only_fav: bool | None = None,
                   exchange: str | None = None):
        if exchange is not None:
            self.exchange = exchange
        if keyword is not None:
            self.keyword = keyword.strip().upper()
        if only_fav is not None:
            self.only_fav = only_fav
        self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        m: TickerModel = self.sourceModel()
        t = m.rows[row]
        if self.exchange and m.row_info(row)[0] != self.exchange:
            return False
        if self.only_fav and not m.is_fav(t, row):
            return False
        return not self.keyword or self.keyword in t.symbol.upper().replace("/", "")  \
            or self.keyword in t.symbol.upper()

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        v = super().headerData(section, orientation, role)
        if (orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole
                and section == self.sortColumn() and section >= 1):
            return f"{v} {'▼' if self.sortOrder() == Qt.SortOrder.DescendingOrder else '▲'}"
        return v

    def lessThan(self, a, b):
        return a.data(Qt.ItemDataRole.UserRole) < b.data(Qt.ItemDataRole.UserRole)


class MarketTablePage(QFrame):
    """市场页（only_fav=False）：当前交易所现货行情。
    自选页（only_fav=True，F17k）：按自选里的 交易所+市场 分组分别拉行情，
    跨交易所/合约的自选也显示；行情未到时先以“--”占位显示。"""
    symbolActivated = Signal(str, str, str)  # exchange, symbol, market

    def __init__(self, object_name: str, title: str, only_fav: bool, parent=None,
                 watchlist: Watchlist | None = None):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.only_fav = only_fav
        self.watchlist = watchlist or shared_watchlist()
        self.model = TickerModel(cfg.get(cfg.defaultExchange), self.watchlist, self)
        self.model.show_exchange = only_fav
        self.proxy = SortProxy(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.set_filter(only_fav=only_fav)
        self._known: dict[str, Ticker] = {}   # 自选页：键 -> 最近一次行情
        self.cache = TickerCache()               # F17m：行情快照缓存
        self._pendingLoad = False
        self._loading = False
        self._data_ts: int | None = None         # 当前显示数据的时间（毫秒）
        self._data_cached = False                # 当前显示的是缓存
        self._group_ts: dict[tuple[str, str], tuple[int, bool]] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.SP_LG, T.SP_LG, T.SP_LG, T.SP_LG)
        lay.setSpacing(T.SP_SM)
        bar = QHBoxLayout()
        self.titleLabel = QLabel(tr(title), self)
        self.titleLabel.setStyleSheet(label_qss("title"))
        self.exchangeBox = ComboBox(self)
        if only_fav:
            self.exchangeBox.addItems([tr("全部交易所")] + [e.upper() for e in EXCHANGES])
            self.exchangeBox.setCurrentIndex(0)
        else:
            self.exchangeBox.addItems([e.upper() for e in EXCHANGES])
            self.exchangeBox.setCurrentIndex(EXCHANGES.index(self.model.exchange))
        self.searchEdit = SearchLineEdit(self)
        self.searchEdit.setPlaceholderText(tr("搜索交易对，如 BTC"))
        self.searchEdit.setFixedWidth(240)
        self.statusLabel = QLabel("", self)
        bar.addWidget(self.titleLabel)
        bar.addSpacing(T.SP_MD)
        bar.addWidget(self.exchangeBox)
        bar.addStretch(1)
        bar.addWidget(self.statusLabel)
        bar.addWidget(self.searchEdit)
        lay.addLayout(bar)

        # F17m：数据来源/更新时间小字 + 失败提示条（带“重试”）
        self.cacheLabel = QLabel("", self)
        self.cacheLabel.setStyleSheet(label_qss("caption_sub"))
        lay.addWidget(self.cacheLabel)
        self.errorBar = QFrame(self)
        self.errorBar.setObjectName("marketErrorBar")
        self.errorBar.setStyleSheet("QFrame#marketErrorBar{background:rgba(246,70,93,0.12);"
                                    "border:1px solid rgba(246,70,93,0.45);border-radius:8px;}")
        eb = QHBoxLayout(self.errorBar)
        eb.setContentsMargins(12, 6, 8, 6)
        self.errorLabel = BodyLabel("", self.errorBar)
        self.errorLabel.setTextColor(QColor("#B91C1C"), QColor("#F87171"))
        self.errorLabel.setWordWrap(True)
        self.retryBtn = PushButton(tr("重试"), self.errorBar)
        self.retryBtn.clicked.connect(self.retry)
        eb.addWidget(self.errorLabel, 1)
        eb.addWidget(self.retryBtn)
        self.errorBar.hide()
        lay.addWidget(self.errorBar)

        self.table = TableView(self)
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        style_table(self.table)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        pass
        self.table.setColumnWidth(0, 48)
        self.table.sortByColumn(6, Qt.SortOrder.DescendingOrder)
        self.empty = EmptyState(tr("还没有自选交易对") if only_fav else tr("暂无行情"),
                                tr("在市场页点击 ☆ 即可加入自选") if only_fav else tr("正在加载或没有匹配的交易对"), parent=self)
        self.stack = QStackedLayout(); self.stack.addWidget(self.table); self.stack.addWidget(self.empty)
        lay.addLayout(self.stack, 1)

        self.searchEdit.textChanged.connect(lambda s: (self.proxy.set_filter(keyword=s), self._update_status()))
        self.exchangeBox.currentIndexChanged.connect(self._on_exchange)
        self.table.clicked.connect(self._on_click)
        self.table.doubleClicked.connect(self._on_double)
        # 单一来源：任何地方改自选（看盘页星标、交易对弹框、另一页）都经此信号刷新
        self.watchlist.changed.connect(self._on_watchlist_changed)
        self._task = None
        self.statusLabel.setStyleSheet(label_qss("body_sub"))
        from qfluentwidgets import qconfig
        qconfig.themeChanged.connect(self._restyle)
        self._update_status()

    def _restyle(self, *_):
        """主题切换后按令牌重设文字色。"""
        self.titleLabel.setStyleSheet(label_qss("title"))
        self.cacheLabel.setStyleSheet(label_qss("caption_sub"))
        self.statusLabel.setStyleSheet(label_qss("body_sub"))
        self.model.refresh_stars()
        self.table.viewport().update()

    # 数据
    def set_tickers(self, tickers: list[Ticker], meta=None):
        """替换行情：同一批交易对就地更新；否则重置模型但保留排序、滚动位置和选中行（无闪烁）。"""
        if not self.model.update_in_place(tickers, meta):
            sel = self._selected_keys()
            vbar, hbar = self.table.verticalScrollBar(), self.table.horizontalScrollBar()
            pos = (vbar.value(), hbar.value())
            self.table.setUpdatesEnabled(False)
            try:
                self.model.set_tickers(tickers, meta)
                self._restore_selection(sel)
                vbar.setValue(pos[0])
                hbar.setValue(pos[1])
            finally:
                self.table.setUpdatesEnabled(True)
        self._update_status()

    def _selected_keys(self) -> list[tuple]:
        sm = self.table.selectionModel()
        if sm is None or not self.model.rows:
            return []
        keys = self.model.keys()
        rows = {self.proxy.mapToSource(i).row() for i in sm.selectedRows()}
        return [keys[r] for r in sorted(rows) if 0 <= r < len(keys)]

    def _restore_selection(self, keys: list[tuple]):
        sm = self.table.selectionModel()
        if not keys or sm is None:
            return
        want = set(keys)
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        for r, k in enumerate(self.model.keys()):
            if k in want:
                pi = self.proxy.mapFromSource(self.model.index(r, 0))
                if pi.isValid():
                    sm.select(pi, flags)

    def selected_symbols(self) -> list[str]:
        return [k[2] for k in self._selected_keys()]

    # ---- 缓存/状态提示（F17m） ----
    @staticmethod
    def _fmt_ts(ts: int) -> str:
        d = datetime.fromtimestamp(ts / 1000)
        return d.strftime("%H:%M") if d.date() == datetime.now().date() else d.strftime("%m-%d %H:%M")

    def _set_data_time(self, ts: int | None, cached: bool):
        self._data_ts, self._data_cached = ts, cached
        self._update_cache_label()

    def _update_cache_label(self):
        parts = []
        if self._data_ts:
            parts.append((tr("缓存数据 · 更新于 ") if self._data_cached else tr("更新于 ")) + self._fmt_ts(self._data_ts))
        if self._loading:
            parts.append(tr("正在刷新…"))
        elif self._pendingLoad:
            parts.append(tr("等待加载…"))
        self.cacheLabel.setText("  ·  ".join(parts))

    def show_error(self, msg: str):
        tail = tr("，已显示缓存数据") if self.model.rows and self._data_cached else (
            "" if self.model.rows else tr("，暂无可显示的行情"))
        self.errorLabel.setText(tr("行情加载失败：{msg}{tail}。请检查网络或设置里的代理后重试。", msg=msg, tail=tail))
        self.errorBar.show()

    def clear_error(self):
        self.errorBar.hide()
        self.errorLabel.setText("")

    def retry(self):
        self.clear_error()
        self.load()

    def _mark_pending(self):
        """事件循环还没启动（MainWindow 构造时）：标记待加载，循环启动/页面显示后自动重试。
        这是 F17m“市场页为空”的根因：原来这里直接 return，之后再也没有人触发加载。"""
        if not self._pendingLoad:
            self._pendingLoad = True
            QTimer.singleShot(0, self._retry_pending)
        self._update_cache_label()

    def _retry_pending(self):
        try:
            if not self._pendingLoad:
                return
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                return   # 仍无循环：等 showEvent 再试
            self._pendingLoad = False
            self.load()
        except RuntimeError:   # 页面已销毁
            pass

    def load_when_visible(self, prefetch_delay_ms: int = 2500):
        """启动优化：页面不可见时不填表（排序/重置几百行会卡主线程），首次显示时再加载。
        市场页在后台只预取行情写入缓存，打开页面时直接用最新缓存，不必再等网络。"""
        if self.isVisible():
            self.load()
            return
        self._loadOnShow = True
        if not self.only_fav and not demo_enabled() and prefetch_delay_ms >= 0:
            QTimer.singleShot(prefetch_delay_ms, self._prefetch_hidden)

    def _prefetch_hidden(self):
        if not getattr(self, "_loadOnShow", False) or self.isVisible():
            return
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        self._prefetchTask = asyncio.ensure_future(self._prefetch())

    async def _prefetch(self):
        from ...exchanges import create_adapter
        ex = self.model.exchange
        try:
            tickers = await create_adapter(ex, cfg.proxy_url()).fetch_tickers("spot")
            if tickers and ex == self.model.exchange:
                self.cache.save(ex, "spot", tickers)
        except asyncio.CancelledError:
            raise
        except Exception:
            pass   # 预取失败无所谓，打开页面时会正常加载并提示

    def showEvent(self, e):
        super().showEvent(e)
        if getattr(self, "_loadOnShow", False):
            self._loadOnShow = False
            t = getattr(self, "_prefetchTask", None)
            if t is not None and not t.done():
                t.cancel()
            QTimer.singleShot(0, self.load)   # 先让页面画出来再填表
        elif self._pendingLoad:
            self._retry_pending()

    def _update_status(self):
        n = self.proxy.rowCount()
        self.statusLabel.setText(tr("{n} 个交易对", n=n))
        self.stack.setCurrentWidget(self.table if n else self.empty)

    def refresh_filter(self):
        self.model.refresh_stars()
        self.proxy.invalidate()
        self._update_status()

    def _on_watchlist_changed(self):
        try:
            if self.only_fav:
                self.rebuild_watchlist()
                self._fetch_missing()
            else:
                self.refresh_filter()
        except RuntimeError:   # 页面已销毁
            pass

    # ---- 自选页：按自选条目构建行 ----
    def rebuild_watchlist(self):
        rows, meta = [], []
        for ex, sym, mk in self.watchlist.entries():
            t = self._known.get(self.watchlist.key(ex, sym, mk))
            rows.append(replace(t, symbol=sym) if t else Ticker(sym, 0.0))
            meta.append((ex, mk, t is not None))
        self.set_tickers(rows, meta)

    def _remember(self, exchange: str, market: str, tickers: list[Ticker]):
        wanted = set(self.watchlist.items())
        for t in tickers:
            k = self.watchlist.key(exchange, t.symbol, market)
            if k in wanted:
                self._known[k] = t

    def _groups(self, only_missing: bool = False) -> dict[tuple[str, str], list[str]]:
        g: dict[tuple[str, str], list[str]] = {}
        for ex, sym, mk in self.watchlist.entries():
            if only_missing and self.watchlist.key(ex, sym, mk) in self._known:
                continue
            g.setdefault((ex, mk), []).append(sym)
        return g

    def _fetch_missing(self):
        groups = self._groups(only_missing=True)
        if groups:
            self._load_groups(groups)

    def _load_cached_groups(self, groups):
        """自选页：先用各 交易所/市场 的行情缓存填充，立即显示。"""
        for ex, mk in groups:
            if (ex, mk) in self._group_ts:
                continue
            got = self.cache.load(ex, mk)
            if got:
                self._remember(ex, mk, got[0])
                self._group_ts[(ex, mk)] = (got[1], True)
        self._sync_group_time()

    def _sync_group_time(self):
        used = [v for k, v in self._group_ts.items() if k in self._groups()]
        if used:
            ts, cached = min(used)
            self._set_data_time(ts, any(c for _, c in used))
        else:
            self._update_cache_label()

    def _load_groups(self, groups):
        if demo_enabled():
            for (ex, mk), syms in groups.items():
                self._remember(ex, mk, [replace(t, symbol=s)
                                        for s, t in zip(syms, demo_tickers([chart_symbol(ex, s, mk) for s in syms]))])
            for g in groups:
                self._group_ts[g] = (int(time.time() * 1000), False)
            self.rebuild_watchlist()
            self._sync_group_time()
            return
        self._load_cached_groups(groups)
        self.rebuild_watchlist()
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            self._mark_pending()  # 无事件循环：先显示缓存/占位，循环启动后自动加载
            return
        asyncio.ensure_future(self._fetch_groups(groups))

    async def _fetch_groups(self, groups):
        from ...exchanges import create_adapter

        async def one(ex, mk):
            try:
                ad = create_adapter(ex, cfg.proxy_url())
                tickers = await ad.fetch_tickers(mk)
                self._group_ts[(ex, mk)] = (self.cache.save(ex, mk, tickers), False)
                self._remember(ex, mk, tickers)
                return None
            except Exception as e:  # 网络失败不崩溃，保留缓存
                return f"{ex.upper()} {type(e).__name__}"
        self._loading = True
        self._update_cache_label()
        errs = [e for e in await asyncio.gather(*(one(ex, mk) for ex, mk in groups)) if e]
        try:
            self._loading = False
            self.rebuild_watchlist()
            self._sync_group_time()
            if errs:
                self.show_error("，".join(errs))
            else:
                self.clear_error()
        except RuntimeError:
            pass

    def load(self):
        """拉取行情（演示模式用模拟数据）。自选页按自选条目分交易所/市场加载。"""
        if self.only_fav:
            self.rebuild_watchlist()
            self._load_groups(self._groups())
            return
        if demo_enabled():
            self.set_tickers(demo_tickers(DEMO_SYMBOLS))
            self._set_data_time(int(time.time() * 1000), False)
            return
        self.show_cached()   # F17m：先立即显示缓存
        if self._task and not self._task.done():
            self._task.cancel()
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            self._mark_pending()  # 根因修复：不再静默放弃，循环启动/显示时自动重试
            return
        self._pendingLoad = False
        self._task = asyncio.ensure_future(self._fetch())

    def show_cached(self) -> bool:
        """市场页：当前没有实时数据时，用该交易所的行情缓存立即填表。"""
        if self.model.rows and not self._data_cached:
            return False
        got = self.cache.load(self.model.exchange, "spot")
        if not got:
            return False
        self.set_tickers(got[0])
        self._set_data_time(got[1], True)
        return True

    async def _fetch(self):
        from ...exchanges import create_adapter
        ex = self.model.exchange
        self._loading = True
        self._update_cache_label()
        try:
            ad = create_adapter(ex, cfg.proxy_url())
            tickers = await ad.fetch_tickers("spot")
            if not tickers:
                raise RuntimeError(tr("交易所返回空列表"))
        except asyncio.CancelledError:
            raise
        except Exception as e:  # 网络失败不崩溃：保留缓存/旧数据并显示可见提示
            self._loading = False
            if ex == self.model.exchange:
                msg = str(e).strip()
                self.show_error(type(e).__name__ + (f"（{msg[:120]}）" if msg else ""))
                self._update_cache_label()
            return
        self._loading = False
        if ex != self.model.exchange:   # 期间切换了交易所
            return
        ts = self.cache.save(ex, "spot", tickers)
        self.set_tickers(tickers)
        self._set_data_time(ts, False)
        self.clear_error()

    def _on_exchange(self, i: int):
        if self.only_fav:
            self.proxy.set_filter(exchange="" if i <= 0 else EXCHANGES[i - 1])
            self._update_status()
            return
        self.model.set_exchange(EXCHANGES[i])
        self.clear_error()
        self._set_data_time(None, False)
        self.load()

    def _src(self, index):
        return self.proxy.mapToSource(index).row()

    def _on_click(self, index):
        if index.column() == 0:
            self.toggle_fav(self._src(index))

    def _on_double(self, index):
        if index.column() != 0:
            r = self._src(index)
            ex, mk, _ = self.model.row_info(r)
            self.symbolActivated.emit(ex, chart_symbol(ex, self.model.rows[r].symbol, mk), mk)

    def toggle_fav(self, src_row: int) -> bool:
        on = self.watchlist.toggle(self.model.row_key(src_row))
        self.refresh_filter()
        return on
