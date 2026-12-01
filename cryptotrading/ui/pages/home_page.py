# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""首页：市场概览仪表盘（F22b）。

顶部 4 个指标磁贴（总市值 / BTC 占比 / 恐惧贪婪 / 24h 成交额）→ 图表卡片（恐惧贪婪、占比走势、稳定币、TVL、
合约数据、山寨季）→ 涨幅/跌幅/成交额榜。每张卡片标注数据来源与更新时间；失败显示错误态与重试，有缓存时先显示缓存。
卡片固定高度、不随窗口拉伸（docs/design.md）。
"""
from __future__ import annotations
from cryptotrading.i18n import tr

import asyncio
import time
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QStackedLayout, QTableWidget,
                               QVBoxLayout, QWidget)
from qfluentwidgets import PushButton, TableWidget

from ...config import cfg
from ...config.paths import demo_enabled
from ...core import market_overview as MO
from ..charts.cartesian import LineChart
from ..charts.gauge import GaugeChart, PRESETS
from ..theme import (PAGE_MARGINS, Badge, Card, EmptyState, PillTabs, StatTile, label_qss, mono_font, page_title,
                     style_table, tokens as T, updown_colors)
from ..theme.table import LEFT, RIGHT, align_headers
from ..widgets import make_scroll

CARD_H = 300
TALL_H = 380
RANK_H = 12 * T.ROW_H + 2 * T.SP_MD + 36
RANK_HEADERS = [tr("币种"), tr("最新价"), tr("涨跌幅")]
VOL_HEADERS = [tr("币种"), tr("最新价"), tr("成交额")]


# ------------------------------------------------------------------ 格式化
def fmt_usd(v: float | None) -> str:
    if v is None:
        return "--"
    a = abs(v)
    for unit, d in (("T", 1e12), ("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if a >= d:
            return f"${v / d:,.2f}{unit}"
    return f"${v:,.2f}"


def fmt_num(v: float | None) -> str:
    if v is None:
        return "--"
    a = abs(v)
    for unit, d in (("T", 1e12), ("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if a >= d:
            return f"{v / d:,.2f}{unit}"
    return f"{v:,.2f}"


def fmt_price(v: float) -> str:
    """>=1000 两位小数；>=1 最多四位（至少两位）；更小最多八位有效小数，去掉多余的 0。"""
    if v >= 1000:
        return f"{v:,.2f}"
    if v >= 1:
        t = f"{v:,.4f}".rstrip("0")
        return t + "0" * (2 - len(t.split(".")[1])) if "." in t else t
    t = f"{v:.8f}".rstrip("0")
    return t + "0" * (2 - len(t.split(".")[1])) if len(t.split(".")[1]) < 2 else t


def fmt_pct(v: float | None, signed: bool = True) -> str:
    if v is None:
        return "--"
    return f"{v:+.2f}%" if signed else f"{v:.2f}%"


def fmt_time(ts: float | int | None) -> str:
    return datetime.fromtimestamp(ts).strftime("%m-%d %H:%M") if ts else "--"


def date_labels(rows: list[list], fmt: str = "%m-%d") -> list[str]:
    return [datetime.fromtimestamp(r[0]).strftime(fmt) for r in rows]


def line_option(rows: list[list], name: str, color: str, scale: float = 1.0, area: bool = True, decimals: int = 2) -> dict:
    return {"backgroundColor": "transparent", "color": [color],
            "xAxis": {"type": "category", "data": date_labels(rows)},
            "series": [{"name": name, "smooth": True, "showSymbol": False,
                        "data": [round(r[1] / scale, decimals) for r in rows],
                        **({"areaStyle": {}} if area else {})}]}


def fng_option(rows: list[list], days: int, color: str) -> dict:
    return line_option(rows[-days:], tr("恐惧贪婪"), color, 1.0, True, 0)


def share_option(snaps: list[list]) -> dict:
    """本地快照 -> BTC / ETH 占比折线（snaps: [hour, btc, eth, cap, vol]）。"""
    span = (snaps[-1][0] - snaps[0][0]) if snaps else 0
    fmt = "%m-%d" if span > 72 * 3600 else tr("%d日%H时")
    return {"backgroundColor": "transparent", "legend": {}, "color": ["#fac858", "#5470c6"],
            "xAxis": {"type": "category", "data": date_labels(snaps, fmt)},
            "series": [{"name": tr("BTC 占比%"), "smooth": True, "showSymbol": False,
                        "data": [round(r[1], 2) if r[1] is not None else 0 for r in snaps]},
                       {"name": tr("ETH 占比%"), "smooth": True, "showSymbol": False,
                        "data": [round(r[2], 2) if r[2] is not None else 0 for r in snaps]}]}


def altseason_option(v: float) -> dict:
    return {"series": [{"type": "gauge", "min": 0, "max": 100, "splitNumber": 4, "startAngle": 180, "endAngle": 0,
                        "axisLine": {"colors": [[0.25, "#fac858"], [0.75, "#9a9ea8"], [1, "#5470c6"]]},
                        "data": [{"name": tr("山寨季指数"), "value": v}]}]}


# ------------------------------------------------------------------ 卡片
class DataCard(Card):
    """带标题、来源/更新时间、错误态与重试的数据卡片，固定高度。"""

    retry = Signal(str)

    def __init__(self, key: str, title: str, content: QWidget, parent=None, height: int | None = CARD_H, source: str = ""):
        super().__init__(parent)
        self.key, self.source, self.content = key, source or MO.SOURCES.get(key, ""), content
        if height:
            self.setFixedHeight(height)
        head = QHBoxLayout(); head.setSpacing(T.SP_SM)
        self.titleLabel = QLabel(title, self)
        self.badge = Badge(tr("更新失败 · 显示缓存"), "warning", self); self.badge.hide()
        head.addWidget(self.titleLabel); head.addWidget(self.badge); head.addStretch(1)
        self.extra = QHBoxLayout(); head.addLayout(self.extra)
        self.body.addLayout(head)
        self.err = EmptyState(tr("暂时无法获取数据"), "", kind="error", action=self._retry_btn(), parent=self)
        self.stack = QStackedLayout()
        self.stack.addWidget(content); self.stack.addWidget(self.err)
        self.body.addLayout(self.stack, 1)
        self.footer = QLabel("", self)
        self.body.addWidget(self.footer)
        self._style()
        from ..theme.components import _on_theme
        _on_theme(self, lambda *_: self._style())

    def _retry_btn(self) -> QWidget:
        b = PushButton(tr("重试"), self)
        b.clicked.connect(lambda: self.retry.emit(self.key))
        return b

    def _style(self):
        self.titleLabel.setStyleSheet(label_qss("subtitle"))
        self.footer.setStyleSheet(label_qss("caption_mute"))

    def set_state(self, has_data: bool, ts: int | None, error: str | None, source: str | None = None):
        if source:
            self.source = source
        if has_data:
            self.stack.setCurrentWidget(self.content)
        else:
            self.err.titleLabel.setText(tr("暂时无法获取数据") if error else tr("加载中…"))
            self.err.hintLabel.setText((error or "")[:120]); self.err.hintLabel.setVisible(bool(error))
            self.stack.setCurrentWidget(self.err)
        self.badge.setVisible(bool(has_data and error))
        self.footer.setText(tr('来源：{v0} · 更新 {v1}', v0=self.source, v1=fmt_time(ts)) if ts else tr('来源：{v0}', v0=self.source))
        self.footer.setToolTip(error or "")

    def add_action(self, w: QWidget):
        self.extra.addWidget(w)


class RankTable(TableWidget):
    def __init__(self, headers: list[str], parent=None):
        super().__init__(parent)
        self.headers = headers
        self.setColumnCount(len(headers))
        self.setHorizontalHeaderLabels(headers)
        style_table(self, stretch=True)
        align_headers(self, headers)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_rows(self, rows: list[list], last_col: str):
        from PySide6.QtGui import QBrush, QColor
        from PySide6.QtWidgets import QTableWidgetItem
        up, down = updown_colors()
        self.setRowCount(len(rows))
        for i, (sym, price, chg, qv) in enumerate(rows):
            vals = [sym.replace("/USDT", ""), fmt_price(price), fmt_pct(chg) if last_col == "chg" else fmt_usd(qv)]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setData(Qt.ItemDataRole.UserRole, sym)
                if c == 0:
                    it.setTextAlignment(LEFT)
                else:
                    it.setTextAlignment(RIGHT); it.setFont(mono_font(T.FS_BODY))
                if c == 2 and last_col == "chg":
                    it.setForeground(QBrush(QColor(up if chg >= 0 else down)))
                self.setItem(i, c, it)


# ------------------------------------------------------------------ 页面
class HomePage(QFrame):
    symbolActivated = Signal(str, str, str)      # exchange, symbol, market

    def __init__(self, parent=None, store: MO.OverviewStore | None = None):
        super().__init__(parent)
        self.setObjectName("homePage")
        self.store = store
        self.exchange = cfg.defaultExchange.value
        self.data: dict = {}
        self._loading = False
        self._demo = False
        self._first_show = True
        root = QVBoxLayout(self); root.setContentsMargins(0, 0, 0, 0)
        self.scroll = make_scroll(self)
        root.addWidget(self.scroll)
        body = QWidget(); body.setStyleSheet("background: transparent;")
        self.scroll.setWidget(body)
        v = QVBoxLayout(body); v.setContentsMargins(*PAGE_MARGINS); v.setSpacing(T.SP_MD)

        head = QHBoxLayout()
        self.title = page_title(tr("市场概览"), self)
        self.sub = QLabel("", self)
        head.addWidget(self.title); head.addSpacing(T.SP_SM); head.addWidget(self.sub, 0, Qt.AlignmentFlag.AlignBottom)
        head.addStretch(1)
        self.refreshBtn = PushButton(tr("刷新"), self); self.refreshBtn.clicked.connect(lambda: self.refresh(force=True))
        head.addWidget(self.refreshBtn)
        v.addLayout(head)

        tiles = QHBoxLayout(); tiles.setSpacing(T.SP_MD)
        self.capTile = StatTile(tr("加密总市值"), parent=self)
        self.btcTile = StatTile(tr("BTC 市值占比"), parent=self)
        self.fngTile = StatTile(tr("恐惧贪婪指数"), parent=self)
        self.volTile = StatTile(tr("24h 成交额"), parent=self)
        for t in (self.capTile, self.btcTile, self.fngTile, self.volTile):
            t.setFixedHeight(104); tiles.addWidget(t, 1)
        v.addLayout(tiles)

        self.grid = QGridLayout(); self.grid.setSpacing(T.SP_MD)
        self.grid.setColumnStretch(0, 1); self.grid.setColumnStretch(1, 1)
        v.addLayout(self.grid)
        self.cards: dict[str, DataCard] = {}
        self._build_fng(); self._build_share(); self._build_stable(); self._build_tvl(); self._build_deriv(); self._build_alt()
        self.grid.addWidget(self.cards["fng"], 0, 0); self.grid.addWidget(self.cards["share"], 0, 1)
        self.grid.addWidget(self.cards["stable"], 1, 0); self.grid.addWidget(self.cards["tvl"], 1, 1)
        self.grid.addWidget(self.cards["deriv"], 2, 0); self.grid.addWidget(self.cards["altseason"], 2, 1)

        ranks = QHBoxLayout(); ranks.setSpacing(T.SP_MD)
        self.tables: dict[str, RankTable] = {}
        for key, title, hd in (("gainers", tr("涨幅榜 Top 10"), RANK_HEADERS), ("losers", tr("跌幅榜 Top 10"), RANK_HEADERS),
                               ("volume", tr("成交额榜 Top 10"), VOL_HEADERS)):
            tb = RankTable(hd, self); tb.cellDoubleClicked.connect(lambda r, c, t=tb: self._open_row(t, r))
            self.tables[key] = tb
            card = DataCard("tickers", title, tb, self, height=RANK_H)
            card.retry.connect(lambda k: self.refresh(force=True, sections=(k,)))
            self.cards[key] = card; ranks.addWidget(card, 1)
        v.addLayout(ranks)
        v.addStretch(1)
        self._style()
        from ..theme.components import _on_theme
        _on_theme(self, lambda *_: self._restyle())

    # ---- 构建各卡片 ----
    def _mk(self, key: str, title: str, content: QWidget, height: int | None = CARD_H) -> DataCard:
        c = DataCard(key, title, content, self, height=height)
        c.retry.connect(lambda k: self.refresh(force=True, sections=(k,)))
        self.cards[key] = c
        return c

    def _build_fng(self):
        w = QWidget(); h = QHBoxLayout(w); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(T.SP_MD)
        left = QVBoxLayout(); left.setSpacing(0)
        self.fngGauge = GaugeChart(PRESETS["fear_greed"](0), w)
        self.fngGauge.option["backgroundColor"] = "transparent"
        self.fngGauge.setFixedWidth(220)
        self.fngLabel = QLabel("--", w); self.fngLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left.addWidget(self.fngGauge, 1); left.addWidget(self.fngLabel)
        h.addLayout(left)
        right = QVBoxLayout(); right.setSpacing(T.SP_SM)
        self.fngTabs = PillTabs([("30", tr("30 天")), ("90", tr("90 天")), ("365", tr("1 年"))], w)
        self.fngTabs.currentChanged.connect(lambda _: self._fill_fng())
        self.fngLine = LineChart(None, w)
        self.fngLine.setMinimumSize(200, 120)
        right.addWidget(self.fngTabs, 0, Qt.AlignmentFlag.AlignLeft); right.addWidget(self.fngLine, 1)
        h.addLayout(right, 1)
        self._mk("fng", tr("恐惧贪婪指数"), w)

    def _build_share(self):
        w = QWidget(); l = QVBoxLayout(w); l.setContentsMargins(0, 0, 0, 0)
        self.shareLine = LineChart(None, w); self.shareLine.setMinimumSize(200, 120)
        self.shareHint = QLabel("", w); self.shareHint.setWordWrap(True)
        l.addWidget(self.shareLine, 1); l.addWidget(self.shareHint)
        self._mk("global", tr("BTC / ETH 市值占比"), w)
        self.cards["share"] = self.cards.pop("global")

    def _build_stable(self):
        w = QWidget(); l = QVBoxLayout(w); l.setContentsMargins(0, 0, 0, 0)
        self.stableLine = LineChart(None, w); self.stableLine.setMinimumSize(200, 120)
        l.addWidget(self.stableLine)
        self._mk("stable", tr("稳定币总市值（十亿美元，近 1 年）"), w)

    def _build_tvl(self):
        w = QWidget(); l = QVBoxLayout(w); l.setContentsMargins(0, 0, 0, 0)
        self.tvlLine = LineChart(None, w); self.tvlLine.setMinimumSize(200, 120)
        l.addWidget(self.tvlLine)
        self._mk("tvl", tr("DeFi 总锁仓 TVL（十亿美元，近 1 年）"), w)

    def _build_deriv(self):
        hd = [tr("币种"), tr("资金费率"), tr("持仓量"), tr("24h 变化"), tr("多空比")]
        self.derivTable = TableWidget(self)
        self.derivTable.setRowCount(2); self.derivTable.setColumnCount(len(hd))
        self.derivTable.setHorizontalHeaderLabels(hd)
        style_table(self.derivTable, stretch=True); self.derivTable.setFrameShape(QFrame.Shape.NoFrame)
        for c in range(1, len(hd)):
            self.derivTable.horizontalHeaderItem(c).setTextAlignment(RIGHT)
        self.derivTable.setFixedHeight(3 * T.ROW_H + 4)
        w = QWidget(); l = QVBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.setSpacing(T.SP_SM)
        self.fundChart = LineChart(None, w); self.fundChart.setMinimumSize(200, 80)
        self.derivHint = QLabel("", w); self.derivHint.setWordWrap(True)
        l.addWidget(self.derivTable); l.addWidget(self.fundChart, 1); l.addWidget(self.derivHint)
        self._mk("deriv", tr("BTC / ETH 合约数据"), w, TALL_H)

    def _build_alt(self):
        w = QWidget(); h = QHBoxLayout(w); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(T.SP_MD)
        self.altGauge = GaugeChart(altseason_option(0), w)
        self.altGauge.option["backgroundColor"] = "transparent"
        self.altGauge.setFixedWidth(220)
        col = QVBoxLayout(); col.setSpacing(T.SP_SM)
        self.altLabel = QLabel("--", w); self.altNote = QLabel("", w); self.altNote.setWordWrap(True)
        col.addStretch(1); col.addWidget(self.altLabel); col.addWidget(self.altNote); col.addStretch(1)
        h.addWidget(self.altGauge); h.addLayout(col, 1)
        self._mk("altseason", tr("山寨季指数"), w, TALL_H)

    # ---- 样式 ----
    def _style(self):
        self.sub.setStyleSheet(label_qss("caption_sub"))
        self.shareHint.setStyleSheet(label_qss("caption_sub"))
        self.derivHint.setStyleSheet(label_qss("caption_sub"))
        self.altNote.setStyleSheet(label_qss("caption_sub"))
        self.altLabel.setStyleSheet(label_qss("title"))
        self.fngLabel.setStyleSheet(label_qss("subtitle"))
        self._color_fng()

    def _restyle(self):
        self._style()
        self._fill_all()

    def _color_fng(self):
        v = getattr(self, "_fng_now", None)
        if v is None:
            return
        c = "#ee6666" if v < 25 else "#fc8452" if v < 45 else "#fac858" if v < 55 else "#91cc75" if v < 75 else "#3ba272"
        self.fngLabel.setStyleSheet(f"color:{c};font-size:{T.FS_SUBTITLE}px;font-weight:600;background:transparent;")

    # ---- 数据 ----
    def showEvent(self, e):
        super().showEvent(e)
        if self._first_show:
            self._first_show = False
            self.load()

    def load(self):
        """先显示缓存/演示数据，再后台刷新。"""
        self.exchange = cfg.defaultExchange.value
        self.sub.setText(tr('数据交易所：{v0}', v0=self.exchange.upper()))
        if demo_enabled():
            self._demo = True
            self.data = MO.demo_overview()
            self._fill_all(demo=True)
            return
        if self.store is None:
            self.store = MO.OverviewStore()
        self._read_cache()
        self._fill_all()
        self.refresh()

    def _read_cache(self):
        self.meta: dict[str, dict] = {}
        for name in MO.SECTIONS:
            r = self.store.get(MO.section_key(name, self.exchange))
            self.meta[name] = r or {"ts": 0, "data": None, "error": None}
        self.data = {n: m["data"] for n, m in self.meta.items()}
        self.data["snapshots"] = self.store.snapshots(int(time.time()) - 7 * 86400)

    def refresh(self, force: bool = False, sections=MO.SECTIONS):
        if demo_enabled() or self._loading or self.store is None:
            return
        self._loading = True
        self.refreshBtn.setEnabled(False)
        try:
            asyncio.ensure_future(self._refresh(force, sections))
        except RuntimeError:                     # 无事件循环（测试）
            self._loading = False
            self.refreshBtn.setEnabled(True)

    async def _refresh(self, force, sections):
        from ...config import cfg as _cfg
        try:
            await MO.refresh(self.store, _cfg.proxy_url(), self.exchange, force=force, sections=sections)
        finally:
            self._loading = False
            try:
                self.refreshBtn.setEnabled(True)
                self._read_cache()
                self._fill_all()
            except RuntimeError:                 # 窗口已销毁
                pass

    def _open_row(self, table: RankTable, row: int):
        it = table.item(row, 0)
        if it is not None:
            self.symbolActivated.emit(self.exchange, it.data(Qt.ItemDataRole.UserRole), "spot")

    # ---- 填充 ----
    def _meta(self, name: str, demo: bool = False) -> tuple[bool, int | None, str | None]:
        if demo:
            return True, int(time.time()), None
        m = self.meta.get(name, {})
        return bool(m.get("data")), m.get("ts") or None, m.get("error")

    def _fill_all(self, demo: bool | None = None):
        if demo is None:
            demo = self._demo
        self._fill_tiles(demo)
        self._fill_fng(demo)
        self._fill_share(demo)
        self._fill_series(self.stableLine, "stable", tr("稳定币"), "#3ba272", 1e9, demo)
        self._fill_series(self.tvlLine, "tvl", "TVL", "#5470c6", 1e9, demo)
        self._fill_deriv(demo)
        self._fill_alt(demo)
        self._fill_ranks(demo)

    def _fill_tiles(self, demo=False):
        g = self.data.get("global"); fng = self.data.get("fng")
        up, down = updown_colors()
        if g:
            chg = g.get("cap_chg")
            self.capTile.set_value(fmt_usd(g["cap"]), f"24h {fmt_pct(chg)}" if chg is not None else "",
                                   "up" if (chg or 0) >= 0 else "down")
            self.btcTile.set_value(fmt_pct(g["btc"], False), f"ETH {fmt_pct(g['eth'], False)}" if g.get("eth") is not None else "ETH --")
            self.volTile.set_value(fmt_usd(g.get("vol")), tr("全市场"))
        else:
            for t in (self.capTile, self.btcTile, self.volTile):
                t.set_value("--", tr("暂无数据"))
        if fng:
            v = fng[-1][1]
            self.fngTile.set_value(f"{v:.0f}", MO.fng_label(v), "neutral")
        else:
            self.fngTile.set_value("--", tr("暂无数据"))

    def _fill_fng(self, demo=False):
        rows = self.data.get("fng")
        ok, ts, err = self._meta("fng", demo)
        self.cards["fng"].set_state(bool(rows) and ok, ts, err)
        if not rows:
            return
        v = rows[-1][1]; self._fng_now = v
        self.fngGauge.set_option({**PRESETS["fear_greed"](v), "backgroundColor": "transparent"})
        self.fngLabel.setText(f"{MO.fng_label(v)} · {v:.0f}")
        self._color_fng()
        days = int(self.fngTabs.current() or 30)
        self.fngLine.set_option({**fng_option(rows, days, "#fac858"), "yAxis": {"min": 0, "max": 100}})

    def _fill_share(self, demo=False):
        snaps = [s for s in (self.data.get("snapshots") or []) if s[1] is not None]
        g = self.data.get("global")
        card = self.cards["share"]
        ok, ts, err = self._meta("global", demo)
        card.set_state(bool(g or snaps), ts, err)
        if len(snaps) >= 2:
            self.shareLine.set_option(share_option(snaps))
            self.shareLine.setVisible(True)
            self.shareHint.setText(tr("历史为本地每小时快照（累计中），仅反映本机运行期间的变化"))
        else:
            self.shareLine.setVisible(False)
            now = ""
            if g:
                now = tr('当前 BTC {v0}', v0=fmt_pct(g['btc'], False)) + (f"，ETH {fmt_pct(g['eth'], False)}" if g.get("eth") is not None else "")
            self.shareHint.setText(tr('{v0}\n本地快照累计中（每小时记录一次），攒够 2 个点后显示走势。', v0=now))

    def _fill_series(self, chart: LineChart, key: str, name: str, color: str, scale: float, demo=False):
        rows = self.data.get(key)
        ok, ts, err = self._meta(key, demo)
        self.cards[key].set_state(bool(rows) and ok, ts, err)
        if rows:
            chart.set_option(line_option(rows, name, color, scale, True, 1))

    def _fill_deriv(self, demo=False):
        from PySide6.QtWidgets import QTableWidgetItem
        from PySide6.QtGui import QBrush, QColor
        d = self.data.get("deriv")
        key = "deriv"
        ok, ts, err = self._meta(key, demo)
        self.cards["deriv"].set_state(bool(d) and ok, ts, err, tr('{v0} 公开接口', v0=self.exchange.upper()))
        if not d:
            return
        up, down = updown_colors()
        unit = "USD" if self.exchange == "okx" else tr("币本位数量")
        self.derivHint.setText(tr('近 30 期资金费率（%，柱：BTC 金 / ETH 蓝）。持仓量单位：{v0}；多空比 >1 表示多头账户占优。', v0=unit))
        b, e = (d.get("BTC") or {}).get("fhist") or [], (d.get("ETH") or {}).get("fhist") or []
        if b:
            n = min(len(b), len(e)) if e else len(b)
            self.fundChart.set_option({
                "backgroundColor": "transparent", "color": ["#fac858", "#5470c6"],
                "xAxis": {"type": "category", "data": [datetime.fromtimestamp(r[0]).strftime("%m-%d") for r in b[-n:]]},
                "series": [{"name": "BTC", "type": "bar", "data": [r[1] for r in b[-n:]]}] +
                          ([{"name": "ETH", "type": "bar", "data": [r[1] for r in e[-n:]]}] if e else [])})
        for r, base in enumerate(("BTC", "ETH")):
            s = d.get(base) or {}
            vals = [base, f"{s['funding']:+.4f}%" if s.get("funding") is not None else "--",
                    fmt_num(s.get("oi")), fmt_pct(s.get("oi_chg")), f"{s['ls']:.2f}" if s.get("ls") is not None else "--"]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setTextAlignment(LEFT if c == 0 else RIGHT)
                if c:
                    it.setFont(mono_font(T.FS_BODY))
                if c in (1, 3) and v not in ("--",) and v[0] in "+-" and any(ch in "123456789" for ch in v):
                    it.setForeground(QBrush(QColor(up if v[0] == "+" else down)))
                self.derivTable.setItem(r, c, it)

    def _fill_alt(self, demo=False):
        a = self.data.get("altseason")
        ok, ts, err = self._meta("altseason", demo)
        self.cards["altseason"].set_state(bool(a) and ok, ts, err)
        if not a:
            return
        v = a["value"]
        self.altGauge.set_option({**altseason_option(v), "backgroundColor": "transparent"})
        self.altLabel.setText(f"{MO.altseason_label(v)} · {v:.0f}")
        self.altNote.setText(tr('口径（本地计算）：成交额前 {v0} 个币（剔除稳定币）中，近 {v1} 天涨幅跑赢 BTC （{v2:+.1f}%）的有 {v3} 个。≥75 山寨季，≤25 比特币季。', v0=a['total'], v1=a['window'], v2=a['btc_ret'], v3=a['beat']))

    def _fill_ranks(self, demo=False):
        t = self.data.get("tickers")
        ok, ts, err = self._meta("tickers", demo)
        for key in ("gainers", "losers", "volume"):
            card = self.cards[key]
            card.set_state(bool(t) and ok, ts, err, tr('{v0} 现货 USDT 对', v0=self.exchange.upper()))
            if t:
                self.tables[key].set_rows(t.get(key, []), "vol" if key == "volume" else "chg")
