# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F20e 全币种 DCA：按市值前 N 或自选篮子，现货/合约、做多/做空。

参数：首单、加仓间距%、加仓倍数、最大次数、止盈%、止损%。收益只来自本地回测，不代表实盘；运行仅限纸面。
"""
from __future__ import annotations
from ...i18n import tr

import time
from dataclasses import dataclass, field, asdict

DISCLAIMER = tr("DCA 收益来自本地回测，不代表实盘；加仓会放大单币敞口")
FEE = 0.0005
# 市值前 50 的静态名单（用于篮子选择，非实时榜单）
TOP_COINS = ["BTC", "ETH", "XRP", "BNB", "SOL", "DOGE", "TRX", "ADA", "LINK", "AVAX",
             "XLM", "SUI", "BCH", "HBAR", "LTC", "TON", "DOT", "UNI", "AAVE", "PEPE",
             "NEAR", "APT", "ICP", "ETC", "ONDO", "POL", "ATOM", "FIL", "ARB", "OP",
             "INJ", "TIA", "SEI", "RUNE", "IMX", "STX", "ALGO", "VET", "MKR", "GRT",
             "LDO", "SAND", "MANA", "THETA", "EGLD", "FLOW", "AXS", "XTZ", "EOS", "KAS"]
TOP_CHOICES = (10, 20, 50)
MARKETS = {"spot": tr("现货"), "swap": tr("合约")}
SIDES = {"long": tr("做多"), "short": tr("做空")}


@dataclass
class DcaConfig:
    first: float = 20.0       # 首单金额 USDT（保证金口径，合约乘杠杆）
    gap: float = 2.0          # 加仓间距 %
    mult: float = 1.5         # 加仓倍数
    max_times: int = 5        # 最大加仓次数（不含首单）
    tp: float = 1.5           # 止盈 %（相对均价）
    sl: float = 0.0           # 止损 %（相对均价，0 = 不止损）
    side: str = "long"
    market: str = "spot"
    leverage: float = 1.0

    def validate(self) -> "DcaConfig":
        if self.first <= 0:
            raise ValueError(tr("首单金额必须大于 0"))
        if not 0.1 <= self.gap <= 50:
            raise ValueError(tr("加仓间距需在 0.1%~50%"))
        if not 1.0 <= self.mult <= 5:
            raise ValueError(tr("加仓倍数需在 1~5"))
        if not 0 <= self.max_times <= 30:
            raise ValueError(tr("最大次数需在 0~30"))
        if not 0.1 <= self.tp <= 100:
            raise ValueError(tr("止盈需在 0.1%~100%"))
        if self.sl < 0 or self.sl > 100:
            raise ValueError(tr("止损需在 0~100%"))
        if self.side not in SIDES or self.market not in MARKETS:
            raise ValueError(tr("类型或方向无效"))
        if self.market == "spot":
            if self.side == "short":
                raise ValueError(tr("现货不支持做空"))
            self.leverage = 1.0
        elif not 1 <= self.leverage <= 125:
            raise ValueError(tr("杠杆需在 1~125"))
        return self

    def max_invest(self) -> float:
        """单币种最坏情况占用保证金：首单 + 各次加仓。"""
        return self.first * (1 + sum(self.mult ** k for k in range(1, self.max_times + 1)))


def basket(top: int = 0, custom: list[str] | None = None) -> list[str]:
    """top 为 10/20/50 取市值前 N；否则用自选列表（BTC-USDT 形式或 BTC）。"""
    if custom:
        return [(c if "-" in c else f"{c}-USDT").upper() for c in custom]
    if top not in TOP_CHOICES:
        raise ValueError(tr("篮子需为前 10/20/50 或自选"))
    return [f"{c}-USDT" for c in TOP_COINS[:top]]


class DcaCycle:
    """单币种 DCA 状态机：首单 → 逆势加仓 → 止盈/止损 → 重新开仓。"""

    def __init__(self, cfg: DcaConfig, budget: float):
        self.cfg, self.budget = cfg, budget  # budget：分配给该币的资金
        self.sign = 1 if cfg.side == "long" else -1
        self.cash = budget
        self.qty = 0.0       # 带符号数量
        self.cost = 0.0      # 累计名义成本（正值）
        self.last = 0.0
        self.times = 0
        self.cycles = 0
        self.wins = 0
        self.fees = 0.0
        self.last_price = 0.0
        self.closed: list[float] = []

    @property
    def avg(self) -> float:
        return self.cost / abs(self.qty) if self.qty else 0.0

    def _order_amount(self) -> float:
        return self.cfg.first * (self.cfg.mult ** self.times)

    def _open(self, price: float, margin: float) -> None:
        margin = min(margin, self.cash)
        if margin <= 0:
            return
        notional = margin * self.cfg.leverage
        q = notional / price
        fee = notional * FEE
        self.cash -= margin + fee
        self.fees += fee
        self.qty += q * self.sign
        self.cost += notional
        self.last = price
        self.margin = getattr(self, "margin", 0.0) + margin

    def _close(self, price: float) -> None:
        pnl = (price - self.avg) * self.qty
        notional = abs(self.qty) * price
        fee = notional * FEE
        self.cash += self.margin + pnl - fee
        self.fees += fee
        self.closed.append(pnl - fee)
        self.cycles += 1
        self.wins += pnl - fee > 0
        self.qty = self.cost = self.margin = 0.0
        self.times = 0

    def equity(self, price: float | None = None) -> float:
        p = price if price is not None else self.last_price
        if not self.qty:
            return self.cash
        return self.cash + self.margin + (p - self.avg) * self.qty

    def on_price(self, price: float) -> str | None:
        """推进一个价格，返回事件：open/add/tp/sl/None。"""
        self.last_price = price
        c = self.cfg
        if not self.qty:
            if self.cash > 0:
                self.times = 0
                self._open(price, c.first)
                return "open"
            return None
        move = (price / self.avg - 1) * self.sign  # 相对均价的盈亏比例
        if move >= c.tp / 100:
            self._close(price); return "tp"
        if c.sl > 0 and move <= -c.sl / 100:
            self._close(price); return "sl"
        if c.leverage > 1 and move <= -0.9 / c.leverage:  # 近似强平
            self.cash += 0.0
            self.margin = 0.0
            self.closed.append(-self.cost / c.leverage)
            self.cycles += 1
            self.qty = self.cost = 0.0
            self.times = 0
            return "liq"
        if self.times < c.max_times and (price / self.last - 1) * self.sign <= -c.gap / 100:
            self.times += 1
            self._open(price, self._order_amount())
            return "add"
        return None


def simulate_dca(candles, cfg: DcaConfig, invest: float) -> dict:
    cfg.validate()
    cyc = DcaCycle(cfg, invest)
    eq = []
    for c in candles:
        # 先看 K 线的不利极值（做多看最低价），再用收盘价推进，使加仓/止损更贴近实际
        adverse = c.low if cfg.side == "long" else c.high
        cyc.on_price(adverse)
        cyc.on_price(c.close)
        eq.append(cyc.equity(c.close))
    return _stats(eq, candles, invest, cyc.cycles, cyc.wins, cyc.fees)


def _stats(eq, candles, invest, cycles, wins, fees) -> dict:
    eq = eq or [invest]
    peak, mdd = eq[0], 0.0
    for v in eq:
        peak = max(peak, v)
        mdd = max(mdd, (peak - v) / peak if peak else 0)
    days = max(1.0, (candles[-1].ts - candles[0].ts) / 86400000) if len(candles) > 1 else 1.0
    total = eq[-1] / invest - 1
    return {"return": total, "month_return": total / days * 30, "max_drawdown": mdd, "equity": eq,
            "days": days, "cycles": cycles, "win_rate": wins / cycles if cycles else 0.0, "fees": fees}


def simulate_basket(candles_for, symbols: list[str], cfg: DcaConfig, invest: float) -> dict:
    """篮子回测：资金平均分给各币种，权益逐根相加。"""
    cfg.validate()
    per = invest / len(symbols)
    series, cycles, wins, fees, ref = [], 0, 0, 0.0, None
    for s in symbols:
        cs = candles_for(s)
        r = simulate_dca(cs, DcaConfig(**asdict(cfg)), per)
        series.append(r["equity"]); cycles += r["cycles"]; wins += round(r["win_rate"] * r["cycles"]); fees += r["fees"]
        ref = ref or cs
    n = min(len(x) for x in series)
    eq = [sum(x[i] for x in series) for i in range(n)]
    out = _stats(eq, ref[-n:], invest, cycles, wins, fees)
    out["symbols"] = list(symbols)
    return out


def dca_cards(candles_for, invest: float = 1000.0, market: str = "", side: str = "", coin: str = "") -> list[dict]:
    """推荐卡：预置若干篮子 × 方向/类型；可按类型、多空、币种筛选。"""
    presets = [(tr("前10 现货定投"), 10, "spot", "long", 1.0, DcaConfig(first=20, gap=2, mult=1.5, max_times=4, tp=1.5)),
               (tr("前20 现货稳健"), 20, "spot", "long", 1.0, DcaConfig(first=10, gap=3, mult=1.3, max_times=5, tp=2)),
               (tr("前10 合约做多"), 10, "swap", "long", 3.0, DcaConfig(first=10, gap=2, mult=1.5, max_times=4, tp=1.2, sl=15)),
               (tr("前10 合约做空"), 10, "swap", "short", 3.0, DcaConfig(first=10, gap=2, mult=1.5, max_times=4, tp=1.2, sl=15)),
               (tr("前50 现货分散"), 50, "spot", "long", 1.0, DcaConfig(first=4, gap=2.5, mult=1.4, max_times=4, tp=1.5))]
    cards = []
    for title, top, mk, sd, lev, cfg in presets:
        cfg.market, cfg.side, cfg.leverage = mk, sd, lev
        if market and mk != market or side and sd != side:
            continue
        syms = basket(top)
        if coin and coin.upper() not in [s.split("-")[0] for s in syms]:
            continue
        r = simulate_basket(candles_for, syms, cfg, invest)
        cards.append({"title": title, "top": top, "symbols": syms, "cfg": cfg, "market": mk, "side": sd,
                      **{k: r[k] for k in ("return", "month_return", "win_rate", "max_drawdown", "equity", "days",
                                           "cycles")}, "note": DISCLAIMER})
    return cards


@dataclass
class DcaBot:
    symbols: list[str]
    cfg: DcaConfig
    invest: float
    cycles: dict = field(default_factory=dict)
    state: str = "running"
    equity: list[float] = field(default_factory=list)
    logs: list[str] = field(default_factory=list)
    started: float = field(default_factory=time.time)

    @property
    def title(self) -> str:
        n = len(self.symbols)
        name = self.symbols[0].split("-")[0] if n == 1 else tr('{v0} 币篮子', v0=n)
        return f"{name} DCA {MARKETS[self.cfg.market]}{SIDES[self.cfg.side]}"

    @property
    def pnl(self) -> float:
        return sum(c.equity() for c in self.cycles.values()) - self.invest

    def log(self, msg: str) -> None:
        self.logs.append(time.strftime("%H:%M:%S ") + msg); del self.logs[:-200]

    def feed(self, symbol: str, price: float) -> None:
        if self.state != "running" or symbol not in self.cycles:
            return
        ev = self.cycles[symbol].on_price(price)
        if ev:
            self.log(f"{symbol} {dict(open=tr('首单'), add=tr('加仓'), tp=tr('止盈'), sl=tr('止损'), liq=tr('强平'))[ev]} @ {price:,.4f}")
        self.equity.append(self.pnl + self.invest)


class DcaManager:
    """DCA 机器人管理：仅纸面；实盘需协议且本阶段拒绝。"""

    def __init__(self):
        self.bots: list[DcaBot] = []

    def create(self, symbols: list[str], cfg: DcaConfig, invest: float,
               live: bool = False, agree_risk: bool = False) -> DcaBot:
        if invest <= 0:
            raise ValueError(tr("投入金额必须大于 0"))
        if not symbols:
            raise ValueError(tr("请至少选择一个币种"))
        cfg.validate()
        if live:
            if not agree_risk:
                raise PermissionError(tr("实盘需先勾选风险协议"))
            raise NotImplementedError(tr("实盘网关尚未接入，仅支持模拟/纸面"))
        per = invest / len(symbols)
        if cfg.first > per:
            raise ValueError(tr('首单 {v0:g} 超过每币分配资金 {v1:g}', v0=cfg.first, v1=per))
        bot = DcaBot(list(symbols), cfg, invest,
                     {s: DcaCycle(DcaConfig(**asdict(cfg)), per) for s in symbols})
        bot.log(tr('启动（纸面）：{v0} 个币种，每币 {v1:,.2f} USDT', v0=len(symbols), v1=per))
        self.bots.append(bot)
        return bot

    def feed(self, symbol: str, price: float) -> None:
        for b in self.bots:
            b.feed(symbol, price)

    def stop(self, bot: DcaBot) -> None:
        bot.state = "stopped"; bot.log(tr("手动停止"))

    def remove(self, bot: DcaBot) -> None:
        self.bots.remove(bot)
