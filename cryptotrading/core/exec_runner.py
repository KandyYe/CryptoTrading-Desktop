# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F25i：内置策略机器人执行循环。

按周期收盘调度 -> 拉 K 线 -> strategy_exec.step -> 下单/对账 -> 日志(data/bots/<id>.log)。
网关为同步接口（UI 在工作线程里调用 tick，不阻塞界面）：
  candles(item)->list[Candle]；position(item)->(方向, 数量)；place(item, req)；flatten(item)
PaperGateway：OKX 模拟盘无密钥时的本地纸面撮合；LiveGateway：PrivateClient（账户 testnet 标志决定模拟盘）。
"""
from __future__ import annotations
from ..i18n import tr

import asyncio
import time
from pathlib import Path
from typing import Callable

from ..config import config_dir
from .orders import OrderRequest
from .strategy_exec import ExecItem, ExecStore, step

PERIOD_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "30m": 1_800_000, "1h": 3_600_000,
             "2h": 7_200_000, "4h": 14_400_000, "1d": 86_400_000}


def bar_index(period: str, now_ms: int) -> int:
    return int(now_ms // PERIOD_MS.get(period.lower(), 14_400_000))


class PaperGateway:
    """纸面撮合：以最新 K 线收盘价成交。"""

    def __init__(self, candle_fn: Callable[[ExecItem], list]):
        self.candle_fn = candle_fn

    def candles(self, item):
        return self.candle_fn(item)

    def position(self, item):
        return item.pos, item.held_qty

    def place(self, item, req: OrderRequest):
        px = item.last_price or req.price
        if req.reduce_only:
            item.realized += (px - item.entry) * req.qty * item.pos
            item.pos, item.held_qty, item.entry = 0, 0.0, 0.0
        else:
            item.held_qty, item.entry = req.qty, px

    def flatten(self, item):
        if item.pos and item.held_qty:
            self.place(item, OrderRequest(item.symbol, "sell" if item.pos > 0 else "buy", "market",
                                          item.held_qty, reduce_only=True))


class LiveGateway:
    """真实账户（模拟盘/实盘由账户 testnet 决定）；仅 OKX 模拟盘自动测试，实盘需 live_confirmed。"""

    def __init__(self, account_fn, adapter_fn, proxy=None):
        self.account_fn, self.adapter_fn, self.proxy = account_fn, adapter_fn, proxy

    def _run(self, coro):
        return asyncio.run(coro)

    def candles(self, item):
        ad = self.adapter_fn(item.exchange, self.proxy)
        return self._run(ad.fetch_candles(item.symbol, item.period, 300))

    def _client(self, item):
        from ..exchanges.private import PrivateClient
        acc = self.account_fn(item.account_id)
        if acc is None:
            raise RuntimeError(tr("找不到账户"))
        return PrivateClient(acc, proxy=self.proxy)

    def position(self, item):
        for p in self._run(self._client(item).fetch_positions()):
            if p.symbol == item.symbol and p.size:
                return (1 if p.side == "long" else -1), abs(p.size)
        return 0, 0.0

    def place(self, item, req):
        r = self._run(self._client(item).place_order(req))
        if isinstance(r, dict) and str(r.get("code", "0")) not in ("0", "200", "00000"):
            raise RuntimeError(str(r)[:200])
        self._last = r

    def flatten(self, item):
        pos, qty = self.position(item)
        if pos and qty:
            self.place(item, OrderRequest(item.symbol, "sell" if pos > 0 else "buy", "market", qty,
                                          leverage=item.leverage, margin_mode=item.margin_mode, reduce_only=True))


class ExecRunner:
    def __init__(self, store: ExecStore, gateway_fn: Callable[[ExecItem], object], log_dir: Path | None = None,
                 notify: Callable[[str, str], None] | None = None, clock: Callable[[], float] = time.time):
        self.store, self.gateway_fn, self.notify, self.clock = store, gateway_fn, notify, clock
        self.log_dir = Path(log_dir) if log_dir else Path(config_dir()) / "data" / "bots"

    # ---- 日志 ----
    def _path(self, item) -> Path:
        return self.log_dir / f"{item.bot_id}.log"

    def log(self, item, msg: str):
        self.log_dir.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%m-%d %H:%M:%S", time.localtime(self.clock()))
        with self._path(item).open("a", encoding="utf-8") as f:
            f.write(f"{ts}  {msg}\n")

    def read_log(self, item, n: int = 200) -> list[str]:
        try:
            return self._path(item).read_text(encoding="utf-8").splitlines()[-n:]
        except OSError:
            return []

    # ---- 调度 ----
    def start(self, item: ExecItem):
        item.status, item.enabled = "running", True
        if not item.started_at:
            item.started_at = self.clock()
        self.log(item, tr('启动：{v0} {v1} {v2} {v3} 资金 {v4} 杠杆 {v5}x', v0=item.strategy, v1=item.symbol, v2=item.period.upper(), v3='模拟盘' if item.testnet else '实盘', v4=item.capital, v5=item.leverage))
        self.store.save()

    def resume_all(self):
        """重启后对账恢复：运行中的机器人下一次 tick 以交易所持仓为准。"""
        from ..edition import builtin_strategies_enabled
        if not builtin_strategies_enabled():
            changed = False
            for i in self.store.items:
                if i.status == "running":
                    i.status, i.enabled = "paused", False
                    self.log(i, tr("此版本未包含内置策略，机器人已暂停（持仓不受影响，请到交易所自行处理）"))
                    changed = True
            if changed:
                self.store.save()
            return
        for i in self.store.items:
            if i.status == "running":
                self.log(i, tr("应用重启，自动恢复并将对账交易所持仓"))

    def tick(self, now: float | None = None) -> int:
        """对每个到期(新收盘K线)的运行中机器人执行一步；返回执行数量。"""
        now_ms = int((now if now is not None else self.clock()) * 1000)
        n = 0
        from ..edition import builtin_strategies_enabled
        if not builtin_strategies_enabled():
            return 0
        for item in list(self.store.items):
            if item.status != "running":
                continue
            idx = bar_index(item.period, now_ms)
            if idx <= item.last_bar:
                continue
            self.run_item(item, now_ms)
            item.last_bar = idx
            n += 1
        if n:
            self.store.save()
        return n

    def run_item(self, item: ExecItem, now_ms: int | None = None) -> str:
        now_ms = now_ms or int(self.clock() * 1000)
        gw = self.gateway_fn(item)
        try:
            cs = gw.candles(item)
        except Exception as e:  # noqa: BLE001
            self.log(item, tr('错误：拉取K线失败 {v0}', v0=e))
            self._notify(item, tr('策略机器人异常：{v0}', v0=item.strategy), tr('{v0} 拉取K线失败：{v1}', v0=item.symbol, v1=e))
            return tr("拉取K线失败")
        pm = PERIOD_MS.get(item.period.lower(), 14_400_000)
        cs = [c for c in cs if getattr(c, "confirmed", True) and c.ts + pm <= now_ms]
        if not cs:
            self.log(item, tr("无已收盘K线"))
            return tr("无数据")
        item.last_price = cs[-1].close
        had_pos = item.pos
        self.log(item, tr('K线收盘 {v0} 收 {v1}，开始计算', v0=time.strftime('%m-%d %H:%M', time.localtime(cs[-1].ts / 1000)), v1=cs[-1].close))

        def place(it, req):
            self.log(it, tr('下单请求：{v0} {v1} {v2} 数量 {v3:.6f}{v4}', v0=req.side, v1=req.type, v2=req.symbol, v3=req.qty, v4=' 只减仓' if req.reduce_only else ''))
            gw.place(it, req)
            self.log(it, tr("下单回报：成功"))

        res = step(item, cs, gw.position, place, lambda t, c: self._notify(item, t, c))
        item.last_signal_ts = cs[-1].ts if res == tr("已执行") else item.last_signal_ts
        if had_pos != item.pos:
            self.log(item, tr('持仓对账/变更：{v0} → {v1}', v0=had_pos, v1=item.pos))
        self.log(item, tr('结果：{v0}', v0=res) if not res.startswith((tr("下单失败"), tr("查仓失败"))) else tr('错误：{v0}', v0=res))
        return res

    def _notify(self, item, title, content):
        if self.notify:
            try:
                self.notify(title, content)
            except Exception as e:  # noqa: BLE001
                self.log(item, tr('通知失败：{v0}', v0=e))

    # ---- 控制 ----
    def pause(self, item):
        item.status, item.enabled = "paused", False
        self.log(item, tr("已暂停")); self.store.save()

    def resume(self, item):
        item.status, item.enabled = "running", True
        self.log(item, tr("已继续")); self.store.save()

    def stop(self, item, flatten: bool = False):
        if flatten:
            try:
                self.gateway_fn(item).flatten(item)
                self.log(item, tr("已平仓"))
                item.pos, item.held_qty, item.entry = 0, 0.0, 0.0
            except Exception as e:  # noqa: BLE001
                self.log(item, tr('错误：平仓失败 {v0}', v0=e))
                self._notify(item, tr('策略机器人异常：{v0}', v0=item.strategy), tr('{v0} 平仓失败：{v1}', v0=item.symbol, v1=e))
        item.status, item.enabled = "stopped", False
        self.log(item, tr("已停止")); self.store.save()

    def delete(self, item):
        self.log(item, tr("已删除"))
        self.store.remove(item.key)
