# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F20d AI 网格：合约（做多/做空/中性）、现货、对冲、杠杆网格，等差/等比。

“AI”= 按 ATR/波动率与本地回测寻优，推荐价格区间、格数、运行时长、每格利润。
所有收益只来自本地回测，不代表实盘；运行仅限纸面模拟。
"""
from __future__ import annotations
from ...i18n import tr

import bisect
import math
import time
from dataclasses import dataclass, field

DISCLAIMER = tr("AI 推荐来自本地回测与波动率估算，不代表实盘收益")
KINDS = {  # key: (名称, 方向列表, 默认杠杆)
    "spot": (tr("现货网格"), ["long"], 1),
    "long": (tr("合约网格·做多"), ["long"], 3),
    "short": (tr("合约网格·做空"), ["short"], 3),
    "neutral": (tr("合约网格·中性"), ["neutral"], 3),
    "hedge": (tr("对冲网格"), ["long", "short"], 2),
    "leverage": (tr("杠杆网格"), ["long"], 3),
}
SPACINGS = {"arith": tr("等差"), "geo": tr("等比")}
FEE = 0.0005


def make_levels(lo: float, hi: float, n: int, spacing: str = "arith") -> list[float]:
    if not (0 < lo < hi) or n < 2:
        raise ValueError(tr("价格区间或格数无效"))
    if spacing == "geo":
        r = (hi / lo) ** (1 / n)
        return [lo * r ** i for i in range(n + 1)]
    return [lo + (hi - lo) * i / n for i in range(n + 1)]


class GridEngine:
    """单方向网格状态机：按价格穿越网格线调整仓位（持仓为分区的函数），记录成交与权益。"""

    def __init__(self, direction: str, lo: float, hi: float, n: int, spacing: str, invest: float,
                 leverage: float = 1.0, fee: float = FEE, start_price: float | None = None):
        self.direction, self.n, self.fee = direction, n, fee
        self.levels = make_levels(lo, hi, n, spacing)
        self.lo, self.hi, self.invest, self.lev = lo, hi, invest, max(1.0, leverage)
        self.q = [invest * self.lev / n / self.levels[i] for i in range(n)]  # 每格数量
        p0 = start_price if start_price else (lo + hi) / 2
        self.zone = self._zone(p0)
        self.z0 = self.zone
        self.cash = invest
        self.pos = 0.0
        self.trades = 0
        self.arbs = 0  # 完成的套利次数（每次平掉一格）
        self.fees = 0.0
        self.price = p0
        self.liquidated = False
        d = direction
        self.long_ok = [d == "long" or (d == "neutral" and i < self.z0) for i in range(n)]
        self.short_ok = [d == "short" or (d == "neutral" and i >= self.z0) for i in range(n)]
        # held[i]: 第 i 格（买入线 L[i]、卖出线 L[i+1]）当前是否持有
        self.held = [False] * n
        for i in range(n):
            if d == "long" and i >= self.zone:
                self._trade(i, +1, p0)
            elif d == "short" and i < self.zone:
                self._trade(i, -1, p0)
        self.arbs = 0

    def _zone(self, p: float) -> int:
        return min(self.n - 1, max(0, bisect.bisect_right(self.levels, p) - 1))

    def _trade(self, i: int, sign: int, price: float, opening: bool = True) -> None:
        qty = self.q[i] * sign
        fee = abs(qty) * price * self.fee
        self.cash -= qty * price + fee
        self.fees += fee
        self.pos += qty
        self.trades += 1
        self.held[i] = opening

    def _cross_down(self, k: int) -> None:
        """价格下穿 L[k]：做多格 k 在 L[k] 买入；做空格 k 在 L[k] 回补。"""
        lv = self.levels[k]
        if k < self.n:
            if self.long_ok[k] and not self.held[k]:
                self._trade(k, +1, lv, True)
            elif self.short_ok[k] and self.held[k]:
                self._trade(k, +1, lv, False); self.arbs += 1

    def _cross_up(self, k: int) -> None:
        """价格上穿 L[k]：做多格 k-1 在 L[k] 卖出；做空格 k-1 在 L[k] 开空。"""
        lv = self.levels[k]
        j = k - 1
        if j >= 0:
            if self.long_ok[j] and self.held[j]:
                self._trade(j, -1, lv, False); self.arbs += 1
            elif self.short_ok[j] and not self.held[j]:
                self._trade(j, -1, lv, True)

    def equity(self, price: float | None = None) -> float:
        return self.cash + self.pos * (price if price is not None else self.price)

    def on_price(self, price: float) -> None:
        if self.liquidated:
            return
        prev = self.price
        if price < prev:
            while self.zone > 0 and price < self.levels[self.zone]:
                self._cross_down(self.zone); self.zone -= 1
        elif price > prev:
            while self.zone < self.n - 1 and price >= self.levels[self.zone + 1]:
                self.zone += 1; self._cross_up(self.zone)
        self.price = price
        if self.lev > 1 and self.equity(price) <= self.invest * (1 - 0.9 / self.lev):
            self.liquidated = True  # 简化的强平：保证金亏到 90%

    def on_candle(self, o: float, h: float, l: float, c: float) -> None:
        path = (o, l, h, c) if c >= o else (o, h, l, c)
        for p in path:
            self.on_price(p)


class MultiGrid:
    """一个或多个方向引擎的组合（对冲网格 = 多空各占一半资金）。"""

    def __init__(self, kind: str, lo: float, hi: float, n: int, spacing: str, invest: float,
                 leverage: float | None = None, start_price: float | None = None):
        if kind not in KINDS:
            raise ValueError(tr('未知网格类型 {v0}', v0=kind))
        _, dirs, dlev = KINDS[kind]
        lev = 1.0 if kind == "spot" else (leverage or dlev)
        self.kind, self.lev = kind, lev
        part = invest / len(dirs)
        self.engines = [GridEngine(d, lo, hi, n, spacing, part, lev, start_price=start_price) for d in dirs]
        self.invest = invest

    def on_candle(self, o, h, l, c):
        for e in self.engines:
            e.on_candle(o, h, l, c)

    def on_price(self, p):
        for e in self.engines:
            e.on_price(p)

    def equity(self) -> float:
        return sum(e.equity() for e in self.engines)

    @property
    def arbs(self) -> int:
        return sum(e.arbs for e in self.engines)

    @property
    def trades(self) -> int:
        return sum(e.trades for e in self.engines)

    @property
    def liquidated(self) -> bool:
        return any(e.liquidated for e in self.engines)


def simulate(candles, lo: float, hi: float, n: int, kind: str = "spot", spacing: str = "arith",
             invest: float = 1000.0, leverage: float | None = None) -> dict:
    if not candles:
        raise ValueError(tr("无 K 线"))
    g = MultiGrid(kind, lo, hi, n, spacing, invest, leverage, start_price=candles[0].open)
    eq = [g.equity()]
    peak, mdd = eq[0], 0.0
    for c in candles:
        g.on_candle(c.open, c.high, c.low, c.close)
        e = g.equity(); eq.append(e)
        peak = max(peak, e); mdd = max(mdd, (peak - e) / peak if peak > 0 else 0)
    days = max(1.0, (candles[-1].ts - candles[0].ts) / 86400000) if len(candles) > 1 else 1.0
    ret = (eq[-1] - invest) / invest
    return {"return": ret, "month_return": ret / days * 30, "max_drawdown": mdd, "equity": eq,
            "arbs": g.arbs, "trades": g.trades, "days": days, "liquidated": g.liquidated}


def atr_pct(candles, period: int = 14) -> float:
    """最近 period 根的平均真实波幅占收盘价的比例。"""
    cs = candles[-(period + 1):]
    if len(cs) < 2:
        return 0.01
    trs = [max(c.high - c.low, abs(c.high - p.close), abs(c.low - p.close)) / c.close
           for p, c in zip(cs, cs[1:])]
    return sum(trs) / len(trs)


def pick_direction(candles) -> str:
    """按均线斜率给合约网格选方向：上升做多、下降做空、否则中性。"""
    cl = [c.close for c in candles]
    if len(cl) < 60:
        return "neutral"
    ma20, ma60 = sum(cl[-20:]) / 20, sum(cl[-60:]) / 60
    d = ma20 / ma60 - 1
    return "long" if d > 0.01 else "short" if d < -0.01 else "neutral"


def recommend_grid(candles, kind: str = "spot", invest: float = 1000.0, spacing: str = "arith",
                   leverage: float | None = None) -> dict:
    """ATR 估区间 + 回测寻优格数/区间宽度，返回推荐参数与回测指标。"""
    last = candles[-1].close
    a = atr_pct(candles)
    bars_per_day = 24.0 if len(candles) < 2 or candles[1].ts - candles[0].ts >= 3000000 else 24.0
    if len(candles) > 1:
        bars_per_day = max(1.0, 86400000 / (candles[1].ts - candles[0].ts))
    sigma_day = a * math.sqrt(bars_per_day)
    best = None
    for wmul in (4, 6, 9, 13):
        half = min(0.45, max(0.01, a * wmul / 2))
        lo, hi = last * (1 - half), last * (1 + half)
        for n in (8, 15, 25, 40):
            spread = (hi - lo) / n / last
            if spread < 2.5 * FEE:  # 每格利润须覆盖双边手续费
                continue
            r = simulate(candles, lo, hi, n, kind, spacing, invest, leverage)
            if r["liquidated"]:
                continue
            score = r["return"] - 0.5 * r["max_drawdown"]
            if best is None or score > best[0]:
                best = (score, lo, hi, n, r, half)
    if best is None:  # 所有候选都被过滤：退回保守默认
        half = 0.1; lo, hi, n = last * (1 - half), last * (1 + half), 10
        r = simulate(candles, lo, hi, n, kind, spacing, invest, leverage)
        best = (0, lo, hi, n, r, half)
    _, lo, hi, n, r, half = best
    runtime = min(60.0, max(1.0, (half / max(sigma_day, 1e-6)) ** 2))
    spread = (hi - lo) / n / last
    return {"kind": kind, "spacing": spacing, "lo": lo, "hi": hi, "n": n,
            "leverage": 1.0 if kind == "spot" else (leverage or KINDS[kind][2]),
            "runtime_days": runtime, "profit_per_grid": spread - 2 * FEE,
            "month_return": r["month_return"], "win_rate": _win(r["equity"]),
            "max_drawdown": r["max_drawdown"], "equity": r["equity"], "days": r["days"],
            "arbs": r["arbs"], "term": tr("短期") if runtime < 7 else tr("中期"), "note": DISCLAIMER}


def _win(eq: list[float]) -> float:
    ups = [b > a for a, b in zip(eq, eq[1:]) if b != a]
    return sum(ups) / len(ups) if ups else 0.0


SYMBOLS = ["BTC-USDT", "ETH-USDT", "SOL-USDT", "DOGE-USDT"]


def ai_cards(candles_for, invest: float = 1000.0, kind: str = "", symbols=None) -> list[dict]:
    """推荐卡：每个交易对一张；kind 为空时合约类按趋势自动选方向。"""
    cards = []
    for s in (symbols or SYMBOLS):
        cs = candles_for(s)
        k = kind or {"long": "long", "short": "short", "neutral": "neutral"}[pick_direction(cs)]
        rec = recommend_grid(cs, k, invest, "geo" if s.startswith(("DOGE", "SOL")) else "arith")
        rec["symbol"] = s
        cards.append(rec)
    return cards


@dataclass
class GridBot:
    symbol: str
    grid: MultiGrid
    invest: float
    params: dict
    started: float = field(default_factory=time.time)
    state: str = "running"
    equity: list[float] = field(default_factory=list)
    logs: list[str] = field(default_factory=list)
    _arbs: int = 0

    @property
    def title(self) -> str:
        return f"{self.symbol} {KINDS[self.grid.kind][0]}"

    @property
    def pnl(self) -> float:
        return self.grid.equity() - self.invest

    def log(self, msg: str) -> None:
        self.logs.append(time.strftime("%H:%M:%S ") + msg); del self.logs[:-200]

    def feed(self, price: float) -> None:
        if self.state != "running":
            return
        self.grid.on_price(price)
        self.equity.append(self.grid.equity())
        if self.grid.arbs > self._arbs:
            self.log(tr('套利 +{v0} 次 @ {v1:,.2f}', v0=self.grid.arbs - self._arbs, v1=price))
            self._arbs = self.grid.arbs
        if self.grid.liquidated:
            self.state = "stopped"; self.log(tr("触发强平，已停止"))


class GridManager:
    """AI 网格机器人管理：仅纸面；实盘需协议且本阶段拒绝。"""

    def __init__(self):
        self.bots: list[GridBot] = []

    def create(self, symbol: str, kind: str, lo: float, hi: float, n: int, spacing: str, invest: float,
               leverage: float | None = None, start_price: float | None = None,
               live: bool = False, agree_risk: bool = False) -> GridBot:
        if invest <= 0:
            raise ValueError(tr("投入金额必须大于 0"))
        if live:
            if not agree_risk:
                raise PermissionError(tr("实盘需先勾选风险协议"))
            raise NotImplementedError(tr("实盘网关尚未接入，仅支持模拟/纸面"))
        g = MultiGrid(kind, lo, hi, n, spacing, invest, leverage, start_price)
        bot = GridBot(symbol, g, invest, {"kind": kind, "lo": lo, "hi": hi, "n": n, "spacing": spacing,
                                          "leverage": g.lev})
        bot.log(tr('启动（纸面）：{v0:,.2f}~{v1:,.2f}，{v2} 格，{v3}', v0=lo, v1=hi, v2=n, v3=SPACINGS[spacing]))
        self.bots.append(bot)
        return bot

    def feed(self, symbol: str, price: float) -> None:
        for b in self.bots:
            if b.symbol == symbol:
                b.feed(price)

    def stop(self, bot: GridBot) -> None:
        bot.state = "stopped"; bot.log(tr("手动停止"))

    def remove(self, bot: GridBot) -> None:
        self.bots.remove(bot)
