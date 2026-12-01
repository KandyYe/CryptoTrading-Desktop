# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""看盘页底部：当前委托 / 当前持仓 / 资产，汇总所有账户（每行带账户名）。"""
from __future__ import annotations
from cryptotrading.i18n import tr

import asyncio

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QTableWidgetItem, QVBoxLayout
from qfluentwidgets import CaptionLabel, CheckBox, MessageBox, Pivot, PushButton, TableWidget

from ...config import cfg
from ...core.accounts import AccountStore, shared_store
from ...core.datahub import demo_enabled
from ...exchanges.private import PrivateClient
from ...core.multi_order import cancel_all, close_all, summarize_results
from ..theme import align_headers, fill_row, style_table
from .portfolio_page import demo_data, rows_of

TABS = {"orders": tr("当前委托"), "positions": tr("当前持仓"), "balances": tr("资产")}  # 显示时经 tr()
_HEAD = {
    "orders": [tr("账户"), tr("交易对"), tr("方向"), tr("类型"), tr("价格"), tr("数量"), tr("已成交"), tr("状态"), tr("操作")],
    "positions": [tr("账户"), tr("交易对"), tr("方向"), tr("数量"), tr("开仓价"), tr("标记价"), tr("未实现盈亏"), tr("收益率"), tr("保证金"), tr("强平价"), tr("杠杆"), tr("操作")],
    "balances": [tr("账户"), tr("币种"), tr("可用"), tr("冻结"), tr("合计"), tr("折合USDT")],
}


def _head(k: str) -> list[str]:
    return [tr(h) for h in _HEAD[k]]
STABLES = {"USDT", "USDC", "USD", "BUSD", "FDUSD", "DAI", "SUSDT"}


def _g(x: float) -> str:
    return f"{x:g}" if x else "-"


def position_row(x) -> list[str]:
    base = x.entry * x.size / (x.leverage or 1) if x.entry and x.size else 0
    m = getattr(x, "margin", 0.0) or base
    roi = f"{x.upl / m * 100:+.2f}%" if m else "-"
    return [x.symbol, tr("多") if x.side == "long" else tr("空"), f"{x.size:g}", f"{x.entry:g}",
            _g(getattr(x, "mark", 0.0)), f"{x.upl:+.2f}", roi, _g(m if m else 0),
            _g(getattr(x, "liq", 0.0)), f"{x.leverage:g}x", ""]


def usdt_value(asset: str, total: float, marks: dict[str, float]) -> str:
    a = asset.upper()
    if a in STABLES:
        return f"{total:.2f}"
    if a in marks:
        return f"{total * marks[a]:.2f}"
    return "-"


def rows_for(kind: str, items) -> list[list[str]]:
    items = list(items)
    if kind == "positions":
        return [position_row(x) for x in items]
    if kind == "orders":
        return [r + [""] for r in rows_of("orders", items)]
    return [r + [""] for r in rows_of(kind, items)]


def aggregate(per_account: dict[str, dict]) -> dict[str, list[list[str]]]:
    """per_account: {账户名: {kind: [items]}} -> {kind: [[账户名, ...行]]}"""
    out = {k: [] for k in TABS}
    for name, data in per_account.items():
        marks = {}
        for p in data.get("positions", []):
            mk = getattr(p, "mark", 0.0)
            if mk:
                marks[p.symbol.replace("-", "/").split("/")[0].replace("USDT", "").upper()] = mk
        for k in TABS:
            items = list(data.get(k, []))
            for i, r in enumerate(rows_for(k, items)):
                if k == "balances":
                    r = r[:-1] + [usdt_value(items[i].asset, items[i].total, marks)]
                out[k].append([name, *r])
    return out


class PositionDock(QFrame):
    def __init__(self, parent=None, store: AccountStore | None = None, client_factory=None,
                 ws_enabled: bool = True, stream_connect=None):
        self._stream_connect = stream_connect
        super().__init__(parent)
        self.setObjectName("positionDock")
        self.store = store or shared_store()
        self.client_factory = client_factory or (lambda a: PrivateClient(a, cfg.proxy_url()))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        head = QHBoxLayout()
        self.pivot = Pivot(self)
        head.addWidget(self.pivot)
        head.addStretch(1)
        self.statusLabel = CaptionLabel("", self)
        self._filter = None
        self._errors = {}
        self.filterBox = CheckBox(tr("仅当前币种"), self)
        self.filterBox.setChecked(False)
        self.filterBox.toggled.connect(lambda _=False: self.set_data(getattr(self, "_agg", {})))
        head.addWidget(self.filterBox)
        self.timer = QTimer(self)
        self.timer.setInterval(300000)  # 仅 5 分钟 REST 校准
        self.pollTimer = QTimer(self)
        self.pollTimer.setInterval(60000)  # WS 不可用账户的回退轮询
        self.pollTimer.timeout.connect(self._poll_tick)
        self.renderTimer = QTimer(self)
        self.renderTimer.setInterval(250)  # UI 节流 ≤4 次/秒
        self.renderTimer.timeout.connect(self._render_tick)
        self.states, self.streams, self.modes = {}, {}, {}
        self._ws_enabled = ws_enabled
        self.timer.timeout.connect(self._tick)
        self.refreshBtn = PushButton(tr("刷新"), self)
        self.refreshBtn.clicked.connect(self.refresh)
        self.cancelBtn = PushButton(tr("撤销全部委托"), self)
        self.closeBtn = PushButton(tr("全部平仓"), self)
        self.cancelBtn.clicked.connect(lambda: self.bulk("cancel"))
        self.closeBtn.clicked.connect(lambda: self.bulk("close"))
        head.addWidget(self.statusLabel)
        head.addWidget(self.cancelBtn)
        head.addWidget(self.closeBtn)
        head.addWidget(self.refreshBtn)
        lay.addLayout(head)
        self.tables: dict[str, TableWidget] = {}
        for k, title in TABS.items():
            t = TableWidget(self)
            t.setColumnCount(len(_head(k)))
            t.setHorizontalHeaderLabels(_head(k))
            style_table(t)
            align_headers(t, _head(k))
            t.setVisible(False)
            self.tables[k] = t
            lay.addWidget(t, 1)
            self.pivot.addItem(k, title, lambda _=False, k=k: self.show_tab(k))
        self.show_tab("positions")
        if demo_enabled():
            self.set_data(aggregate({"OKX·主账户": demo_data(),  # i18n-ok 逻辑键/演示/日志
                                     "Bybit·副账户": {"positions": demo_data()["positions"][:1],  # i18n-ok 逻辑键/演示/日志
                                                      "balances": demo_data()["balances"][:1]}}))
            self.statusLabel.setText(tr("演示数据"))

    def show_tab(self, k: str):
        for n, t in self.tables.items():
            t.setVisible(n == k)
        self.pivot.setCurrentItem(k)

    def showEvent(self, e):
        super().showEvent(e)
        if not demo_enabled():
            self.refresh()
            self.timer.start()
            self.pollTimer.start()
            self.renderTimer.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.renderTimer.stop()  # 隐藏时保持连接、暂停重绘

    def closeEvent(self, e):
        self.shutdown()
        super().closeEvent(e)

    def shutdown(self):
        self.timer.stop()
        self.pollTimer.stop()
        self.renderTimer.stop()
        for st in list(self.streams.values()):
            asyncio.ensure_future(st.stop())
        self.streams.clear()

    def _tick(self):
        if self.isVisible() and not getattr(self, "_loading", False):
            self.refresh()

    def _poll_tick(self):
        """仅对 WS 回退为“轮询”的账户（或尚无连接时）每 60 秒 REST 刷新。"""
        if self.isVisible() and not getattr(self, "_loading", False) and (
                not self.streams or any(m in (tr("轮询"), tr("轮询")) for m in self.modes.values())):
            self.refresh()

    def _on_status(self, acc, mode, why=""):
        self.modes[f"{acc.exchange}·{acc.name}"] = mode
        self._why = getattr(self, "_why", {})
        self._why[f"{acc.exchange}·{acc.name}"] = why
        self._show_modes()

    def _show_modes(self):
        if not self.modes:
            return
        self.statusLabel.setText(" ".join(
            f"{k}:{m}" + (f"({self._why.get(k)})" if self._why.get(k) and m not in (tr("实时"), tr("实时")) else "")
            for k, m in self.modes.items()))

    def _on_ws_update(self):
        self._pushed = True

    def _render_tick(self):
        if not self.isVisible() or not any(s.dirty for s in self.states.values()):
            return
        for s in self.states.values():
            s.dirty = False
        self.set_data(aggregate({k: s.snapshot() for k, s in self.states.items()}))

    def _sync_streams(self, accounts):
        """按账户列表启停 WS：新账户建连，已删除账户关闭。"""
        from ...exchanges.private_ws import AccountState, PrivateStream
        labels = {f"{a.exchange}·{a.name}": a for a in accounts}
        for k in list(self.streams):
            if k not in labels:
                asyncio.ensure_future(self.streams.pop(k).stop())
                self.states.pop(k, None)
                self.modes.pop(k, None)
        if not self._ws_enabled:
            return
        for k, a in labels.items():
            if k in self.streams and self.streams[k]._task and not self.streams[k]._task.done():
                continue
            st = self.states.setdefault(k, AccountState())
            ps = PrivateStream(a, self.client_factory(a), st, self._on_status, self._on_ws_update,
                               connect=self._stream_connect)
            ps.skip_first = True
            self.streams[k] = ps
            ps.start()

    def set_symbol_filter(self, symbol: str | None):
        """“仅当前币种”开启时显示含该标的基础币的行（资产页从不过滤）。"""
        self._filter = symbol.split("/")[0].upper() if symbol else None
        self.set_data(getattr(self, "_agg", {}))

    def set_data(self, agg: dict[str, list[list[str]]]):
        self._agg = agg
        flt = self._filter if self.filterBox.isChecked() else None
        empty = {"orders": tr("暂无委托"), "positions": tr("暂无持仓"), "balances": tr("暂无资产")}
        for k, t in self.tables.items():
            rows = agg.get(k, [])
            err = self._errors.get(k)
            self.pivot.setItemText(k, f"{tr(TABS[k])}({len(rows)})" + ("⚠" if err else ""))
            if flt and k != "balances":
                rows = [r for r in rows if any(flt in str(c).upper() for c in r[1:])]
            if not rows:
                msg = err or (empty[k] if self.store.accounts or demo_enabled() else tr("暂无账户，请先去账户页添加"))
                t.setRowCount(1)
                fill_row(t, 0, [msg] + [""] * (len(_head(k)) - 1), _head(k))
                continue
            t.setRowCount(len(rows))
            for r, vals in enumerate(rows):
                fill_row(t, r, vals, _head(k))
                if k in ("orders", "positions"):
                    self._add_action(t, r, k, vals)

    def _add_action(self, t, r, k, vals):
        b = PushButton(tr("平仓") if k == "positions" else tr("撤单"))
        b.setFixedHeight(26)
        key = (vals[0], vals[1])
        b.clicked.connect(lambda _=False, k=k, key=key: self.row_action(k, key))
        t.setCellWidget(r, len(_head(k)) - 1, b)

    def _account_of(self, label: str):
        for a in self.store.accounts:
            if f"{a.exchange}·{a.name}" == label:
                return a
        return None

    def row_action(self, kind: str, key: tuple, confirm: bool = True):
        """单行平仓 / 撤单（二次确认）。key=(账户标签, 交易对)。"""
        acc = self._account_of(key[0])
        if acc is None:
            self.statusLabel.setText(tr("账户不存在"))
            return
        name = tr("平仓") if kind == "positions" else tr("撤单")
        if confirm and not MessageBox(tr("确认{name}", name=name), f"{key[0]} · {key[1]}", self.window()).exec():
            return
        asyncio.ensure_future(self._row_action(kind, acc, key[1]))

    async def _row_action(self, kind, acc, symbol):
        cli = self.client_factory(acc)
        try:
            if kind == "positions":
                n = 0
                for p in await cli.fetch_positions():
                    if p.symbol == symbol and p.size:
                        await cli.close_position(p)
                        n += 1
                self.statusLabel.setText(tr("已平仓 {s}（{n} 个）", s=symbol, n=n))
            else:
                n = 0
                for o in await cli.fetch_open_orders():
                    if o.symbol == symbol:
                        await cli.cancel_order(o)
                        n += 1
                self.statusLabel.setText(tr("已撤 {s} {n} 单", s=symbol, n=n))
        except Exception as e:  # noqa: BLE001
            self.statusLabel.setText(tr("操作失败：{e}", e=self.explain(e)))
        if self.streams:  # 等推送；3 秒无推送再 REST 补一次
            self._pushed = False
            await asyncio.sleep(3)
            if self._pushed:
                return
        await self._load()

    def refresh(self):
        self.store.load()
        if not self.store.accounts:
            self.statusLabel.setText(tr("暂无账户"))
            return
        self.statusLabel.setText(tr("读取中…"))
        asyncio.ensure_future(self._load())

    @staticmethod
    def explain(e: Exception) -> str:
        m = str(e).lower()
        for keys, txt in ((("401", "invalid", "apikey", "api key", "signature"), tr("Key 错误")),
                          (("403", "permission", "forbidden"), tr("权限不足")),
                          (("whitelist", "ip"), tr("IP 白名单")),
                          (("simulated", "demo", "environment"), tr("环境不匹配")),
                          (("timeout", "connect", "network", "dns"), tr("网络异常"))):
            if any(x in m for x in keys):
                return txt
        return tr("读取失败：{e}", e=str(e)[:40])

    async def _load(self):
        self._loading = True
        per, errs = {}, {}
        try:
            for a in self.store.accounts:
                cli = self.client_factory(a)
                d = {}
                for k, fn in (("positions", "fetch_positions"), ("orders", "fetch_open_orders"),
                              ("balances", "fetch_balances")):
                    try:
                        d[k] = await getattr(cli, fn)()
                    except Exception as e:  # noqa: BLE001
                        d[k] = []
                        errs.setdefault(k, f"{a.exchange}·{a.name}：{self.explain(e)}")
                per[f"{a.exchange}·{a.name}"] = d
        finally:
            self._loading = False
        self._errors = errs
        from ...exchanges.private_ws import AccountState
        for k, d in per.items():
            self.states.setdefault(k, AccountState()).load_snapshot(d["positions"], d["orders"], d["balances"])
        for s_ in self.states.values():
            s_.dirty = False
        self.set_data(aggregate(per))
        self.statusLabel.setText(tr("已更新") + (tr("，{n} 项读取失败", n=len(errs)) if errs else ""))
        if not errs:
            self._sync_streams(self.store.accounts)
        self._show_modes()

    def bulk(self, kind: str):
        """对所有账户撤销全部委托 / 全部平仓（二次确认）。"""
        self.store.load()
        accs = self.store.accounts
        if not accs:
            self.statusLabel.setText(tr("暂无账户"))
            return
        name = tr("撤销全部委托") if kind == "cancel" else tr("全部平仓")
        if not MessageBox(tr("确认{name}", name=name), tr("将对 {n} 个账户执行：{name}", n=len(accs), name=name), self.window()).exec():
            return
        asyncio.ensure_future(self._bulk(kind, accs))

    async def _bulk(self, kind, accs):
        fn = cancel_all if kind == "cancel" else close_all
        res = await fn(accs, self.client_factory)
        self.statusLabel.setText(summarize_results(res)[:80])
        await self._load()
