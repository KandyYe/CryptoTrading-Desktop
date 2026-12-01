# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""复盘页（F24b）：筛选、概览磁贴、交易列表（未复盘高亮）、盈亏日历热力图。

数据来自 core/journal（本地 journal.sqlite，只读成交归集）；无数据且演示模式下显示演示成交。
"""
from __future__ import annotations
from ...i18n import tr

import asyncio
import threading
from datetime import datetime

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)
from qfluentwidgets import ComboBox, InfoBar, LineEdit, PushButton, ToolButton, FluentIcon as FIF

from ...config.paths import demo_enabled
from ...core import journal as J
from ...core import journal_sync as SY
from ...core.accounts import AccountStore, shared_store
from ...core import journal_stats as JS
from ..theme import (PAGE_MARGINS, Card, SectionHeader, StatTile, TableCard, label_qss, mono_font, page_title,
                     tokens as T, updown_colors)
from ..theme.table import LEFT, RIGHT, align_headers
from ..widgets import make_scroll
from ..widgets.pnl_calendar import PnlCalendar

HEADERS = [tr("开仓时间"), tr("币种"), tr("方向"), tr("来源"), tr("持仓时长"), tr("盈亏"), tr("手续费"), tr("收益率"), "R", tr("标签"), tr("状态")]
RANGES = [("all", tr("全部时间")), ("7", tr("近 7 天")), ("30", tr("近 30 天")), ("90", tr("近 90 天"))]
DIRS = [("", tr("全部方向")), ("long", tr("多")), ("short", tr("空"))]
PNLS = [("", tr("全部盈亏")), ("win", tr("盈利")), ("loss", tr("亏损"))]
STATUSES = [("", tr("全部状态")), ("pending", tr("未复盘")), ("done", tr("已复盘"))]


def fmt_money(v: float, sign: bool = True) -> str:
    s = f"{abs(v):,.2f}"
    return ("+" if v > 0 and sign else "-" if v < 0 else "") + s


def fmt_dur(ms: int) -> str:
    m = ms // 60000
    if m < 60:
        return tr("{m}分", m=m)
    if m < 1440:
        return tr("{h}时{m}分", h=m // 60, m=m % 60)
    return tr("{d}天{h}时", d=m // 1440, h=(m % 1440) // 60)


class ReviewPage(QFrame):
    tradeActivated = Signal(str)   # trade key（F24c 单笔复盘使用）
    syncDone = Signal(object)
    _sigProgress = Signal(str)
    _sigDone = Signal(object)
    _sigDue = Signal(int)

    def __init__(self, parent=None, journal: J.Journal | None = None, demo: bool | None = None,
                 store: AccountStore | None = None, client_factory=None):
        super().__init__(parent)
        self.setObjectName("reviewPage")
        self.store = store or shared_store()
        self.client_factory = client_factory
        self.syncing = False
        self._dirty = False
        self._notes_all: dict = {}
        self._sigProgress.connect(self._on_sync_progress)
        self._sigDone.connect(self._on_sync_done)
        self._sigDue.connect(self._on_due)
        self._synced_once = False
        self.syncText = ""
        self.journal = journal or J.Journal()
        self.demo = demo_enabled() if demo is None else demo
        self.trades: list[J.Trade] = []
        self.shown: list[J.Trade] = []
        self.reviews: dict = {}
        self.filters = JS.Filters()
        self.usingDemo = False
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        scroll = make_scroll(self)
        root.addWidget(scroll)
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        scroll.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(*PAGE_MARGINS)
        v.setSpacing(T.SP_MD)

        head = QHBoxLayout()
        head.addWidget(page_title(tr("复盘"), self))
        head.addSpacing(T.SP_SM)
        self.sub = QLabel(tr("把每一笔交易归集起来，逐笔复盘，找出赚钱的做法和最费钱的错误"), self)
        self.sub.setStyleSheet(label_qss("caption_sub"))
        head.addWidget(self.sub, 0, Qt.AlignmentFlag.AlignBottom)
        head.addStretch(1)
        self.importBtn = PushButton(FIF.FOLDER_ADD, tr("导入 CSV"), self)
        self.importBtn.clicked.connect(self.import_csv)
        self.exportBtn = PushButton(FIF.SAVE, tr("导出"), self)
        self.exportBtn.clicked.connect(self.export_report)
        self.refreshBtn = ToolButton(FIF.SYNC, self)
        self.refreshBtn.setToolTip(tr("从交易所同步成交"))
        self.refreshBtn.clicked.connect(lambda *_: self.start_sync())
        head.addWidget(self.importBtn)
        head.addWidget(self.exportBtn)
        head.addWidget(self.refreshBtn)
        v.addLayout(head)

        # 筛选
        fc = Card(self)
        fl = QHBoxLayout()
        fl.setSpacing(T.SP_SM)
        fl2 = QHBoxLayout()
        fl2.setSpacing(T.SP_SM)
        self.rangeBox = self._combo(RANGES, 110)
        self.accountBox = self._combo([("", tr("全部账户"))], 130)
        self.exchangeBox = self._combo([("", tr("全部交易所"))], 120)
        self.symbolEdit = LineEdit(self)
        self.symbolEdit.setPlaceholderText(tr("币种，如 BTC"))
        self.symbolEdit.setFixedWidth(110)
        self.symbolEdit.textChanged.connect(self._on_filter)
        self.dirBox = self._combo(DIRS, 100)
        self.sourceBox = self._combo([("", tr("全部来源"))], 110)
        self.strategyBox = self._combo([("", tr("全部策略"))], 160)
        self.pnlBox = self._combo(PNLS, 100)
        self.statusBox = self._combo(STATUSES, 100)
        self.tagBox = self._combo([("", tr("全部标签"))], 110)
        for w in (self.rangeBox, self.accountBox, self.exchangeBox, self.symbolEdit, self.dirBox, self.sourceBox):
            fl.addWidget(w)
        for w in (self.strategyBox, self.pnlBox, self.statusBox, self.tagBox):
            fl2.addWidget(w)
        fl.addStretch(1)
        fl2.addStretch(1)
        self.clearBtn = PushButton(tr("清除筛选"), self)
        self.clearBtn.clicked.connect(self.clear_filters)
        fl2.addWidget(self.clearBtn)
        fc.body.addLayout(fl)
        fc.body.addLayout(fl2)
        v.addWidget(fc)

        # 概览磁贴
        tl = QHBoxLayout()
        tl.setSpacing(T.SP_MD)
        self.tiles = {k: StatTile(t, parent=self) for k, t in (("pnl", tr("总盈亏 (USDT)")), ("win", tr("胜率")),
                      ("payoff", tr("盈亏比")), ("exp", tr("期望值 (每笔)")), ("dd", tr("最大回撤 (USDT)")), ("pending", tr("未复盘笔数")))}
        for t in self.tiles.values():
            tl.addWidget(t, 1)
        v.addLayout(tl)

        # 列表 + 日历
        main = QHBoxLayout()
        main.setSpacing(T.SP_MD)
        from qfluentwidgets import TableWidget
        self.table = TableWidget(self)
        self.table.setColumnCount(len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.setFrameShape(QFrame.Shape.NoFrame)
        self.table.setCursor(Qt.CursorShape.PointingHandCursor)
        self.panel = TableCard(self.table, tr("还没有交易记录"), tr("导入 CSV、手工补录，或连接账户后自动归集成交"), self)
        self.panel.setMinimumHeight(11 * T.ROW_H)
        hv = self.table.horizontalHeader()
        for c in range(len(HEADERS)):
            hv.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        hv.setSectionResizeMode(8, QHeaderView.ResizeMode.Stretch)
        hv.setMinimumSectionSize(48)
        for _c in range(len(HEADERS)):
            _it = self.table.horizontalHeaderItem(_c)
            if _it is not None:
                _it.setTextAlignment(RIGHT if _c in (4, 5, 6, 7, 8) else LEFT)
        self.table.cellDoubleClicked.connect(self._on_dbl)
        main.addWidget(self.panel, 1)
        cal = Card(self)
        cal.setFixedWidth(296)
        hdr = QHBoxLayout()
        self.calTitle = QLabel("", cal)
        self.calTitle.setStyleSheet(label_qss("title"))
        prev, nxt = ToolButton(FIF.LEFT_ARROW, cal), ToolButton(FIF.RIGHT_ARROW, cal)
        prev.clicked.connect(lambda: self._shift(-1))
        nxt.clicked.connect(lambda: self._shift(1))
        hdr.addWidget(self.calTitle)
        hdr.addStretch(1)
        hdr.addWidget(prev)
        hdr.addWidget(nxt)
        cal.body.addWidget(SectionHeader(tr("盈亏日历"), tr("按平仓日汇总，点某天筛选当日交易"), cal))
        cal.body.addLayout(hdr)
        self.calendar = PnlCalendar(cal)
        self.calendar.dayClicked.connect(self._on_day)
        cal.body.addWidget(self.calendar)
        self.hint = QLabel("", cal)
        self.hint.setStyleSheet(label_qss("caption_sub"))
        cal.body.addWidget(self.hint)
        cal.body.addStretch(1)
        main.addWidget(cal, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(main)
        from .review_stats import ReviewStatsPanel
        self.statsPanel = ReviewStatsPanel(self)
        v.addWidget(self.statsPanel)
        self._loading = False
        self.reload()
        self.store.subscribe(self._on_accounts)
        self._timer = QTimer(self)
        self._timer.setInterval(5 * 60 * 1000)
        self._timer.timeout.connect(lambda: self.isVisible() and not self.syncing and self.start_sync())
        self._timer.start()

    def _on_accounts(self, *_):
        self.reload()
        self._synced_once = False
        if self.isVisible():
            self.showEvent(None)

    def showEvent(self, e):
        if e is not None:
            super().showEvent(e)
        if self._dirty:
            p, self._dirty = self._dirty, False
            self.reload(p)
        if not self._synced_once and not self.demo and self.store.accounts:
            self._synced_once = True
            self.start_sync()

    def start_sync(self):
        """后台线程同步成交（网络+解析+入库+归集全在线程内）；进行中重复调用无效。返回线程对象。"""
        if self.syncing:
            return None
        accs = list(self.store.accounts)
        if not accs:
            self.sub.setText(tr("暂无账户，请先在“账户”页添加"))
            return None
        self.syncing = True
        self.refreshBtn.setEnabled(False)
        self.sub.setText(tr("同步中 0/{n} 账户…", n=len(accs)))
        self._syncThread = threading.Thread(target=self._sync_worker, args=(accs,), daemon=True,
                                            name="review-sync")
        self._syncThread.start()
        return self._syncThread

    def _sync_worker(self, accs):
        """工作线程：自己的事件循环与 sqlite 连接。"""
        import time as _t
        tm: dict = {}
        res, payload = None, None
        try:
            own = self.journal.path != ":memory:"
            j = J.Journal(self.journal.path) if own else self.journal
            try:
                res = asyncio.run(SY.sync_accounts(
                    j, accs, self.client_factory,
                    lambda i, n, p: self._sigProgress.emit(
                        tr("同步中 {i}/{n} 账户", i=i, n=n) + (tr(" · 第 {p} 页", p=p) if p else "") + "…"), tm))
                t0 = _t.perf_counter()
                payload = self._compute(j)
                tm["agg"] = (_t.perf_counter() - t0) * 1000
            finally:
                if own:
                    j.close()
        except Exception as e:  # noqa: BLE001
            res = {"new": 0, "errors": {tr("同步"): SY.explain(e)}, "total": len(accs)}
        self._sigDone.emit((res, payload, tm))

    @staticmethod
    def _compute(j) -> dict:
        """后台可算的全部数据：复盘标记、归集交易、全部笔记（一次 SELECT）。"""
        from ...core import journal_review as JR
        return {"reviews": j.reviews(), "trades": j.trades(), "notes": JR.load_all_notes(j)}

    def _on_sync_progress(self, text: str):
        if self.syncing:
            self.sub.setText(text)

    def _on_sync_done(self, packed):
        import time as _t
        res, payload, tm = packed
        self.syncing = False
        self.refreshBtn.setEnabled(True)
        msg = tr("已同步 {n} 笔新成交 · {t}", n=res['new'], t=datetime.now().strftime('%H:%M'))
        if res["errors"]:
            msg += tr("；失败：") + "，".join(f"{k} {v}" for k, v in res["errors"].items())
        self.syncText = msg
        t0 = _t.perf_counter()
        if self.isVisible() or payload is None:
            self.reload(payload)
        else:
            self._dirty = payload   # 页面不可见：只记脏标记，显示时再刷新
        tm["ui"] = (_t.perf_counter() - t0) * 1000
        self._log_timing(res, tm)
        self.sub.setText(msg)
        self.syncDone.emit(res)

    @staticmethod
    def _log_timing(res, tm):
        try:
            from ...crash import log_dir
            with open(log_dir() / "review_sync.log", "a", encoding="utf-8") as f:
                f.write(f"{datetime.now():%F %T} new={res['new']} err={len(res['errors'])} "  # i18n-ok 逻辑键/演示/日志
                        f"网络={tm.get('net', 0):.0f}ms 入库={tm.get('db', 0):.0f}ms "  # i18n-ok 逻辑键/演示/日志
                        f"归集={tm.get('agg', 0):.0f}ms UI填充={tm.get('ui', 0):.0f}ms\n")  # i18n-ok 逻辑键/演示/日志
        except Exception:  # noqa: BLE001
            pass

    # ---- 构建
    def _combo(self, items, width):
        b = ComboBox(self)
        for k, t in items:
            b.addItem(t, userData=k)
        b.setFixedWidth(width)
        b.currentIndexChanged.connect(self._on_filter)
        return b

    def _fill_combo(self, box, first, values):
        cur = box.currentData()
        box.blockSignals(True)
        box.clear()
        box.addItem(first, userData="")
        for x in values:
            box.addItem(tr(JS.SOURCE_NAMES.get(x, x)) if box is self.sourceBox else x, userData=x)
        idx = max(0, box.findData(cur))
        box.setCurrentIndex(idx)
        box.blockSignals(False)

    # ---- 数据
    def reload(self, payload: dict | None = None):
        if payload is None:
            payload = self._compute(self.journal)
        self.reviews = payload["reviews"]
        self.trades = payload["trades"]
        self._notes_all = payload["notes"]
        self.usingDemo = False
        if not self.trades and self.demo:
            self.trades = J.aggregate(JS.demo_fills())
            self.usingDemo = True
        opts = JS.option_values(self.trades)
        opts["account"] = sorted(set(opts["account"]) | {SY.account_label(a) for a in self.store.accounts})
        alltags = sorted({t for _r, tg in self.reviews.values() for t in tg})
        self._loading = True
        self._fill_combo(self.accountBox, tr("全部账户"), opts["account"])
        self._fill_combo(self.exchangeBox, tr("全部交易所"), opts["exchange"])
        self._fill_combo(self.sourceBox, tr("全部来源"), opts["source"])
        self._fill_combo(self.strategyBox, tr("全部策略"), opts["strategy"])
        self._fill_combo(self.tagBox, tr("全部标签"), alltags)
        self._loading = False
        if not self.syncing:
            self.sub.setText(tr("演示数据（连接账户或导入 CSV 后显示真实交易）") if self.usingDemo else
                             self.syncText or tr("把每一笔交易归集起来，逐笔复盘，找出赚钱的做法和最费钱的错误"))
        self.calendar.set_data(JS.pnl_by_day(self.trades), jump_latest=True)
        self._on_filter()
        if not self.usingDemo:
            self._check_reminders()

    def _on_filter(self, *_):
        if self._loading:
            return
        f = JS.Filters(day=self.calendar.selected)
        rng = self.rangeBox.currentData()
        if rng and rng != "all":
            now = int(datetime.now().timestamp() * 1000)
            f.start_ts = now - int(rng) * 86400_000
        f.account, f.exchange = self.accountBox.currentData() or "", self.exchangeBox.currentData() or ""
        f.symbol = self.symbolEdit.text().strip()
        f.direction, f.source = self.dirBox.currentData() or "", self.sourceBox.currentData() or ""
        f.strategy, f.pnl = self.strategyBox.currentData() or "", self.pnlBox.currentData() or ""
        f.status, f.tag = self.statusBox.currentData() or "", self.tagBox.currentData() or ""
        self.filters = f
        self.refresh_view()

    def _on_day(self, day: str):
        self._on_filter()

    def _shift(self, d):
        self.calendar.shift(d)
        self._update_cal_title()

    def _update_cal_title(self):
        self.calTitle.setText(tr("{y} 年 {m} 月", y=self.calendar.year, m=self.calendar.month))

    def clear_filters(self):
        self._loading = True
        for b in (self.rangeBox, self.accountBox, self.exchangeBox, self.dirBox, self.sourceBox, self.strategyBox,
                  self.pnlBox, self.statusBox, self.tagBox):
            b.setCurrentIndex(0)
        self.symbolEdit.clear()
        self.calendar.selected = ""
        self.calendar.update()
        self._loading = False
        self._on_filter()

    def refresh_view(self):
        self.shown = JS.filter_trades(self.trades, self.filters, self.reviews)
        s = JS.summarize(self.shown, self.reviews)
        tone = "up" if s.total_pnl > 0 else "down" if s.total_pnl < 0 else "neutral"
        T_ = self.tiles
        T_["pnl"].set_value(fmt_money(s.total_pnl) if s.count else "--", tr("共 {n} 笔已平仓", n=s.count), tone)
        T_["win"].set_value(f"{s.win_rate:.1f}%" if s.count else "--", tr("盈利 {w} / 亏损 {l}", w=s.wins, l=s.count - s.wins))
        T_["payoff"].set_value(f"{s.payoff:.2f}" if s.payoff else "--",
                               tr("利润因子 {v:.2f}", v=s.profit_factor) if s.profit_factor else "")
        T_["exp"].set_value(fmt_money(s.expectancy) if s.count else "--", "", "up" if s.expectancy > 0 else "down" if s.expectancy < 0 else "neutral")
        T_["dd"].set_value(f"{s.max_drawdown:,.2f}" if s.count else "--", tr("按平仓顺序累计"), "down" if s.max_drawdown else "neutral")
        T_["pending"].set_value(str(s.pending), tr("待复盘") if s.pending else tr("全部已复盘"))
        self._fill_table()
        self._update_stats()
        self._update_cal_title()
        n = len(self.shown)
        self.hint.setText(tr("当前列表 {n} 笔", n=n) + (f"（{self.filters.day}）" if self.filters.day else ""))

    def _update_stats(self):
        from ...core import journal_analytics as A
        from ...core import journal_review as JR
        if self.usingDemo:
            notes = A.demo_notes(self.trades)
        else:
            notes = {t.key: self._notes_all[t.key] for t in self.shown if t.closed and t.key in self._notes_all}
        self.statsPanel.set_data(self.shown, notes, self.reviews)

    def _fill_table(self):
        up, down = updown_colors()
        pal = T.palette()
        rows = sorted(self.shown, key=lambda t: t.open_ts, reverse=True)
        self.shown = rows
        from ..theme.table import bulk_update
        with bulk_update(self.table):
            self._fill_rows(rows, up, down, pal)
        self.panel.update_state()

    def _fill_rows(self, rows, up, down, pal):
        self.table.setRowCount(len(rows))
        for r, t in enumerate(rows):
            rv, tags = self.reviews.get(t.key, (False, []))
            rr = t.r_multiple
            vals = [datetime.fromtimestamp(t.open_ts / 1000, JS.BJ).strftime("%m-%d %H:%M"), t.symbol,
                    tr("多") if t.direction == "long" else tr("空"), tr(JS.SOURCE_NAMES.get(t.source, t.source)), fmt_dur(t.duration_ms) if t.closed else tr("持仓中"),
                    fmt_money(t.net_pnl) if t.closed else "--", f"-{t.fee:.2f}" if t.fee else "--", f"{t.return_pct:+.2f}%" if t.closed else "--",
                    f"{rr:+.1f}" if rr is not None and t.closed else "--", " ".join(tags) or t.strategy,
                    tr("已复盘") if rv else tr("未复盘")]
            for c, val in enumerate(vals):
                it = QTableWidgetItem(val)
                it.setToolTip(val + ("\n"+tr("策略：{s}", s=t.strategy) if c == 3 and t.strategy else "")
                              + ("\n"+tr("保证金收益率；名义收益率 {v:+.2f}%", v=t.notional_return_pct) if c == 7 and t.closed else ""))
                num = c in (0, 4, 5, 6, 7, 8)
                it.setTextAlignment(RIGHT if c in (4, 5, 6, 7, 8) else LEFT)
                if num:
                    it.setFont(mono_font(T.FS_BODY))
                if c in (5, 7, 8) and t.closed and t.net_pnl:
                    it.setForeground(QBrush(QColor(up if t.net_pnl > 0 else down)))
                if c == 2:
                    it.setForeground(QBrush(QColor(up if t.direction == "long" else down)))
                if c == 10 and not rv:
                    it.setForeground(QBrush(QColor(pal.accent)))
                self.table.setItem(r, c, it)

    def _on_dbl(self, row, _col):
        if 0 <= row < len(self.shown):
            self.tradeActivated.emit(self.shown[row].key)
            self.open_trade(row)

    def open_trade(self, row: int = 0):
        from .trade_review_dialog import TradeReviewDialog
        if not self.shown:
            return None
        self.tradeDialog = TradeReviewDialog(self.journal, self.shown, row, self.usingDemo or self.demo, self.window())
        self.tradeDialog.finished.connect(lambda *_: self.reload())
        self.tradeDialog.show()
        return self.tradeDialog

    def import_csv(self, path: str | None = None):
        if not isinstance(path, str) or not path:
            path, _ = QFileDialog.getOpenFileName(self, tr("导入成交 CSV"), "", "CSV (*.csv)")
        if not path:
            return 0
        try:
            n = self.journal.import_csv(path)
        except Exception as e:  # noqa: BLE001
            InfoBar.error("导入失败", f"{e}", parent=self.window())
            return 0
        self.reload()
        InfoBar.success(tr("导入完成"), tr("新增 {n} 条成交", n=n), parent=self.window())
        return n

    def export_report(self, path: str | None = None):
        """导出当前列表为 CSV / Markdown / PDF（按扩展名）。"""
        from ...core import journal_report as R
        if not isinstance(path, str) or not path:
            path, _ = QFileDialog.getSaveFileName(self, tr("导出复盘报告"), tr("复盘报告.pdf"),
                                                  "PDF (*.pdf);;Markdown (*.md);;CSV (*.csv)")
        if not path:
            return False
        ext = path.rsplit(".", 1)[-1].lower()
        try:
            {"csv": R.export_csv, "md": R.export_markdown}.get(ext, R.export_pdf)(self.shown, path, self.reviews)
        except Exception as e:  # noqa: BLE001
            InfoBar.error("导出失败", f"{e}", parent=self.window())
            return False
        InfoBar.success(tr("导出完成"), path, parent=self.window())
        return True

    def _check_reminders(self):
        """提醒与周报放后台线程，只把条数回传 UI。"""
        trades, reviews = self.trades, self.reviews
        threading.Thread(target=self._reminder_worker, args=(trades, reviews), daemon=True).start()

    def _reminder_worker(self, trades, reviews):
        from ...core import journal_report as R
        try:
            due = R.due_reminders(trades, reviews)
            R.send_weekly_if_due(trades, reviews)
            if due:
                self._sigDue.emit(len(due))
        except Exception:  # noqa: BLE001
            pass

    def _on_due(self, n: int):
        InfoBar.info("有新平仓待复盘", f"{n} 笔交易已平仓，去复盘吧", parent=self.window())
