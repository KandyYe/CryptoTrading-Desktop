# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F20c 策略目录与机器人管理：内置策略、本地回测推荐卡、机器人生命周期（默认纸面撮合）。

推荐卡上的收益率、胜率只来自本地回测（演示/历史 K 线），不代表实盘。
"""
from __future__ import annotations
from ...i18n import tr

import time
from dataclasses import dataclass, field

from .engine import (StrategyBase, StrategyRunner, PaperBroker, RiskConfig, backtest, StrategyStore,
                     BacktestResult)

DISCLAIMER = tr("回测与历史收益不代表实盘结果")
CATEGORIES = [tr("震荡赚差价"), tr("下跌摊成本"), tr("跟高手"), tr("低风险套利")]
PLATFORMS = ["OKX", "Binance", "Bybit", "Bitget"]


class GridLite(StrategyBase):
    """简易网格：价格每下跌 step% 买入一格，上涨 step% 卖出一格。"""
    name = tr("网格")
    params = {"step": {"type": float, "default": 1.0, "min": 0.1, "max": 20},
              "qty": {"type": float, "default": 0.01, "min": 0.0}}

    def on_init(self):
        self.anchor = None

    def on_bar(self, bar):
        if self.anchor is None:
            self.anchor = bar.close
            return
        s = self.p["step"] / 100
        if bar.close <= self.anchor * (1 - s):
            self.buy(self.p["qty"]); self.anchor = bar.close
        elif bar.close >= self.anchor * (1 + s) and self.ctx.position > 1e-12:
            self.sell(min(self.p["qty"], self.ctx.position)); self.anchor = bar.close


class DcaLite(StrategyBase):
    """摊成本：下跌 gap% 加仓一次（倍数递增），回到均价 +tp% 止盈全部卖出。"""
    name = "DCA"
    params = {"gap": {"type": float, "default": 2.0, "min": 0.1, "max": 30},
              "tp": {"type": float, "default": 1.5, "min": 0.1, "max": 50},
              "qty": {"type": float, "default": 0.01, "min": 0.0},
              "max_times": {"type": int, "default": 5, "min": 1, "max": 20}}

    def on_init(self):
        self.last = None
        self.times = 0

    def on_bar(self, bar):
        pos = self.ctx.position
        if pos <= 1e-12:
            self.buy(self.p["qty"]); self.last, self.times = bar.close, 1
            return
        avg = self.ctx.om.cost / pos if pos else bar.close
        if bar.close >= avg * (1 + self.p["tp"] / 100):
            self.sell(pos); self.last, self.times = None, 0
        elif self.times < self.p["max_times"] and bar.close <= self.last * (1 - self.p["gap"] / 100):
            self.buy(self.p["qty"] * (1 + 0.5 * self.times)); self.last = bar.close; self.times += 1


class MaCross(StrategyBase):
    """均线交叉：快线上穿慢线买入，下穿卖出。"""
    name = tr("均线交叉")
    params = {"fast": {"type": int, "default": 5, "min": 2, "max": 100},
              "slow": {"type": int, "default": 20, "min": 3, "max": 300},
              "qty": {"type": float, "default": 0.01, "min": 0.0}}

    def on_init(self):
        self.buf = []
        self.prev = None

    def on_bar(self, bar):
        self.buf.append(bar.close)
        n = self.p["slow"]
        if len(self.buf) < n:
            return
        f = sum(self.buf[-self.p["fast"]:]) / self.p["fast"]
        s = sum(self.buf[-n:]) / n
        if self.prev is not None:
            if self.prev <= 0 < f - s and self.ctx.position <= 1e-12:
                self.buy(self.p["qty"])
            elif self.prev >= 0 > f - s and self.ctx.position > 1e-12:
                self.sell(self.ctx.position)
        self.prev = f - s


REGISTRY: dict[str, type[StrategyBase]] = {c.__name__: c for c in (GridLite, DcaLite, MaCross)}


@dataclass
class StrategyTemplate:
    key: str
    title: str
    category: str
    cls: type[StrategyBase]
    params: dict
    symbol: str = "BTC-USDT"
    desc: str = ""
    tags: list[str] = field(default_factory=list)


TEMPLATES: list[StrategyTemplate] = [
    StrategyTemplate("grid_btc", tr("BTC 震荡网格"), tr("震荡赚差价"), GridLite, {"step": 1.0, "qty": 0.01},
                     "BTC-USDT", tr("区间震荡中低买高卖，赚取每格差价"), [tr("现货"), tr("做多")]),
    StrategyTemplate("grid_eth", tr("ETH 窄幅网格"), tr("震荡赚差价"), GridLite, {"step": 0.6, "qty": 0.2},
                     "ETH-USDT", tr("更密的格距，适合波动较小的行情"), [tr("现货"), tr("做多")]),
    StrategyTemplate("dca_sol", tr("SOL 下跌摊成本"), tr("下跌摊成本"), DcaLite,
                     {"gap": 2.0, "tp": 1.5, "qty": 1.0, "max_times": 5}, "SOL-USDT",
                     tr("下跌分批加仓摊低均价，反弹止盈"), [tr("现货"), tr("做多")]),
    StrategyTemplate("dca_btc", tr("BTC 稳健定投"), tr("下跌摊成本"), DcaLite,
                     {"gap": 3.0, "tp": 2.0, "qty": 0.01, "max_times": 4}, "BTC-USDT",
                     tr("较大加仓间距，控制最大仓位"), [tr("现货"), tr("做多")]),
    StrategyTemplate("ma_eth", tr("ETH 均线趋势"), tr("跟高手"), MaCross, {"fast": 5, "slow": 20, "qty": 0.2},
                     "ETH-USDT", tr("快慢均线交叉跟随趋势（本地指标策略，非他人实盘）"), [tr("现货"), tr("趋势")]),
    StrategyTemplate("ma_btc", tr("BTC 均线趋势"), tr("跟高手"), MaCross, {"fast": 8, "slow": 30, "qty": 0.01},
                     "BTC-USDT", tr("中周期均线交叉，信号较少"), [tr("现货"), tr("趋势")]),
    StrategyTemplate("grid_low", tr("BTC 低波动小网格"), tr("低风险套利"), GridLite, {"step": 0.3, "qty": 0.005},
                     "BTC-USDT", tr("小仓位高频小格，回撤受限"), [tr("现货"), tr("低风险")]),
]


def run_backtest(tpl: StrategyTemplate, candles, capital: float = 1000.0) -> BacktestResult:
    return backtest(tpl.cls, candles, tpl.params, capital=capital, symbol=tpl.symbol,
                    risk=RiskConfig(max_position_value=capital * 100, max_daily_loss=capital,
                                    max_orders_per_min=10**6))


def recommend(candles_for, capital: float = 1000.0, category: str = "",
              favorites: set[str] | None = None) -> list[dict]:
    """生成推荐卡。candles_for(symbol)->K线；收益只来自本地回测。"""
    cards = []
    for t in TEMPLATES:
        if category and t.category != category:
            continue
        if favorites is not None and t.symbol not in favorites:
            continue
        cs = candles_for(t.symbol)
        res = run_backtest(t, cs, capital)
        days = max(1.0, (cs[-1].ts - cs[0].ts) / 86400000) if len(cs) > 1 else 1.0
        cards.append({"tpl": t, "return": res.total_return, "month_return": res.total_return / days * 30,
                      "win_rate": res.win_rate, "max_drawdown": res.max_drawdown,
                      "equity": [e for _, e in res.equity], "days": days, "note": DISCLAIMER})
    return cards


@dataclass
class Bot:
    runner: StrategyRunner
    title: str
    invest: float
    account: str
    started: float = field(default_factory=time.time)
    logs: list[str] = field(default_factory=list)
    equity: list[float] = field(default_factory=list)

    def log(self, msg: str) -> None:
        self.logs.append(time.strftime("%H:%M:%S ") + msg)
        del self.logs[:-200]

    @property
    def pnl(self) -> float:
        return self.runner.om.equity_pnl()

    @property
    def pnl_pct(self) -> float:
        return self.pnl / self.invest if self.invest else 0.0

    @property
    def state(self) -> str:
        return {"running": tr("运行中"), "paused": tr("已暂停")}.get(self.runner.state, tr("已停止"))


class BotManager:
    """我的机器人：默认纸面撮合；实盘需 live=True 且勾选风险协议（本阶段无真实网关，拒绝实盘）。"""

    def __init__(self, store: StrategyStore | None = None):
        self.store = store
        self.bots: list[Bot] = []

    def create(self, tpl: StrategyTemplate, invest: float, account: str = tr("纸面模拟"),
               live: bool = False, agree_risk: bool = False) -> Bot:
        if invest <= 0:
            raise ValueError(tr("投入金额必须大于 0"))
        if live:
            if not agree_risk:
                raise PermissionError(tr("实盘需先勾选风险协议"))
            raise NotImplementedError(tr("实盘网关尚未接入，仅支持模拟/纸面"))
        r = StrategyRunner(tpl.cls, tpl.symbol, tpl.params,
                           PaperBroker(),
                           RiskConfig(max_position_value=invest, max_daily_loss=invest * 0.5,
                                      max_orders_per_min=120), mode="paper")
        bot = Bot(r, tpl.title, invest, account)
        r.bus.subscribe("trade", lambda t, b=bot: b.log(tr('成交 {v0} {v1:g} @ {v2:,.2f}', v0=t.side, v1=t.qty, v2=t.price)))
        r.bus.subscribe("strategy_stop", lambda p, b=bot: b.log(tr('停止：{v0}', v0=p[1] or '手动')))
        r.start()
        bot.log(tr("策略启动（纸面撮合）"))
        self.bots.append(bot)
        if self.store:
            self.store.save(r)
        return bot

    def feed(self, symbol: str, price: float, ts: int = 0) -> None:
        for b in self.bots:
            if b.runner.symbol == symbol and b.runner.state == "running":
                b.runner.feed_tick(price, ts)
                b.equity.append(b.invest + b.pnl)

    def stop(self, bot: Bot, flatten: bool = False) -> None:
        bot.runner.stop_and_flatten() if flatten else bot.runner.stop(tr("手动停止"))
        if self.store:
            self.store.save(bot.runner)

    def pause(self, bot: Bot) -> None:
        if bot.runner.state == "running":
            bot.runner.state = "paused"; bot.log(tr("已暂停"))

    def resume(self, bot: Bot) -> None:
        if bot.runner.state == "paused":
            bot.runner.state = "running"; bot.log(tr("已继续"))

    def remove(self, bot: Bot) -> None:
        if bot.runner.state == "running":
            self.stop(bot)
        self.bots.remove(bot)
        if self.store:
            self.store.delete(bot.runner.id)
