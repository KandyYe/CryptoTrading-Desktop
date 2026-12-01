# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F20a 本地策略引擎：策略基类、事件总线、订单管理、风控、纸面撮合、回测、持久化。

实盘网关只通过 Gateway 协议接入（真实账户绝不在测试中使用）；默认纸面撮合。
"""
from __future__ import annotations
from ...i18n import tr

import json
import math
import sqlite3
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

# ---------------------------------------------------------------- 事件总线


class EventBus:
    def __init__(self):
        self._subs: dict[str, list[Callable]] = {}

    def subscribe(self, topic: str, fn: Callable) -> None:
        self._subs.setdefault(topic, []).append(fn)

    def publish(self, topic: str, payload: Any = None) -> None:
        for fn in list(self._subs.get(topic, [])) + list(self._subs.get("*", [])):
            try:
                fn(topic, payload) if fn in self._subs.get("*", []) else fn(payload)
            except Exception:  # 订阅者异常不影响引擎
                pass


# ---------------------------------------------------------------- 数据模型

@dataclass
class OrderReq:
    symbol: str
    side: str            # buy / sell
    qty: float
    price: float | None = None   # None = 市价
    client_id: str = ""
    strategy_id: str = ""


@dataclass
class Order:
    req: OrderReq
    status: str = "new"  # new / partial / filled / canceled / rejected
    filled: float = 0.0
    avg_price: float = 0.0
    reason: str = ""

    @property
    def client_id(self) -> str:
        return self.req.client_id


@dataclass
class Trade:
    client_id: str
    symbol: str
    side: str
    qty: float
    price: float
    fee: float
    ts: int


class ParamError(ValueError):
    pass


# ---------------------------------------------------------------- 策略基类

class StrategyBase:
    """策略基类。params 声明：{名: {"type": float|int|str|bool, "default": x, "min":, "max":}}"""
    name = "base"
    params: dict[str, dict] = {}

    def __init__(self, ctx: "StrategyContext", **kwargs):
        self.ctx = ctx
        self.p = self.validate_params(kwargs)

    @classmethod
    def validate_params(cls, given: dict) -> dict:
        out = {}
        for k, spec in cls.params.items():
            v = given.get(k, spec.get("default"))
            if v is None:
                raise ParamError(tr('缺少参数 {v0}', v0=k))
            t = spec.get("type", float)
            try:
                v = t(v)
            except (TypeError, ValueError):
                raise ParamError(tr('参数 {v0} 类型错误', v0=k))
            if t in (int, float):
                if "min" in spec and v < spec["min"]:
                    raise ParamError(tr('参数 {v0} 不能小于 {v1}', v0=k, v1=spec['min']))
                if "max" in spec and v > spec["max"]:
                    raise ParamError(tr('参数 {v0} 不能大于 {v1}', v0=k, v1=spec['max']))
            out[k] = v
        extra = set(given) - set(cls.params)
        if extra:
            raise ParamError(tr('未知参数 {v0}', v0=sorted(extra)))
        return out

    def on_init(self): ...
    def on_start(self): ...
    def on_bar(self, bar): ...
    def on_tick(self, symbol: str, price: float): ...
    def on_order(self, order: Order): ...
    def on_trade(self, trade: Trade): ...
    def on_stop(self): ...

    # 便捷下单
    def buy(self, qty, price=None, symbol=None):
        return self.ctx.send(OrderReq(symbol or self.ctx.symbol, "buy", qty, price))

    def sell(self, qty, price=None, symbol=None):
        return self.ctx.send(OrderReq(symbol or self.ctx.symbol, "sell", qty, price))


# ---------------------------------------------------------------- 风控

@dataclass
class RiskConfig:
    max_position_value: float = 1000.0   # 单策略最大持仓价值（投入上限）
    max_daily_loss: float = 100.0        # 日亏损熔断（USDT）
    max_orders_per_min: int = 30


class RiskManager:
    def __init__(self, cfg: RiskConfig | None = None, clock: Callable[[], float] = time.time):
        self.cfg = cfg or RiskConfig()
        self.clock = clock
        self.halted = False
        self.halt_reason = ""
        self.daily_pnl = 0.0
        self._times: list[float] = []

    def record_pnl(self, delta: float) -> None:
        self.daily_pnl += delta
        if self.daily_pnl <= -abs(self.cfg.max_daily_loss):
            self.halt(tr("日亏损熔断"))

    def halt(self, reason: str) -> None:
        self.halted, self.halt_reason = True, reason

    def reset(self) -> None:
        self.halted, self.halt_reason, self.daily_pnl = False, "", 0.0

    def check(self, req: OrderReq, position_value: float, price: float) -> str:
        """返回空串=通过，否则为拒绝原因。"""
        if self.halted:
            return tr('风控已停止：{v0}', v0=self.halt_reason)
        now = self.clock()
        self._times = [t for t in self._times if now - t < 60]
        if len(self._times) >= self.cfg.max_orders_per_min:
            return tr("下单频率超限")
        if req.side == "buy" and position_value + req.qty * (req.price or price) > self.cfg.max_position_value:
            return tr("超过单策略最大持仓/投入")
        self._times.append(now)
        return ""


# ---------------------------------------------------------------- 纸面撮合

class Gateway(Protocol):
    def submit(self, req: OrderReq, price: float, ts: int) -> tuple[Order, list[Trade]]: ...
    def cancel(self, client_id: str) -> bool: ...


class PaperBroker:
    """纸面撮合：市价单按最新价加滑点成交；限价单挂单，价格穿越时成交；可设单笔最大成交比例模拟部分成交。"""

    def __init__(self, fee_rate=0.0005, slippage=0.0002, max_fill_qty: float | None = None):
        self.fee_rate, self.slippage, self.max_fill_qty = fee_rate, slippage, max_fill_qty
        self.open: dict[str, Order] = {}

    def _fill(self, o: Order, px: float, ts: int, qty: float) -> Trade:
        q = qty if self.max_fill_qty is None else min(qty, self.max_fill_qty)
        tot = o.avg_price * o.filled + px * q
        o.filled += q
        o.avg_price = tot / o.filled
        o.status = "filled" if o.filled >= o.req.qty - 1e-12 else "partial"
        return Trade(o.client_id, o.req.symbol, o.req.side, q, px, q * px * self.fee_rate, ts)

    def submit(self, req, price, ts):
        o = Order(req)
        if req.price is None:
            px = price * (1 + self.slippage if req.side == "buy" else 1 - self.slippage)
            t = self._fill(o, px, ts, req.qty)
            if o.status == "partial":
                self.open[req.client_id] = o
            return o, [t]
        crossed = price <= req.price if req.side == "buy" else price >= req.price
        if crossed:
            t = self._fill(o, req.price, ts, req.qty)
            if o.status == "partial":
                self.open[req.client_id] = o
            return o, [t]
        self.open[req.client_id] = o
        return o, []

    def on_price(self, price: float, ts: int) -> list[tuple[Order, Trade]]:
        out = []
        for cid, o in list(self.open.items()):
            r = o.req
            crossed = r.price is None or (price <= r.price if r.side == "buy" else price >= r.price)
            if crossed:
                t = self._fill(o, r.price or price, ts, r.qty - o.filled)
                out.append((o, t))
                if o.status == "filled":
                    del self.open[cid]
        return out

    def cancel(self, client_id):
        o = self.open.pop(client_id, None)
        if o:
            o.status = "canceled"
        return o is not None


# ---------------------------------------------------------------- 订单管理 / 上下文

class OrderManager:
    """统一下单/撤单/查询；client id 幂等（同 id 重复提交返回原订单）。"""

    def __init__(self, gateway: Gateway, risk: RiskManager, bus: EventBus):
        self.gw, self.risk, self.bus = gateway, risk, bus
        self.orders: dict[str, Order] = {}
        self.trades: list[Trade] = []
        self.position = 0.0
        self.cost = 0.0           # 持仓成本价值
        self.realized = 0.0
        self.fees = 0.0
        self.last_price = 0.0

    def position_value(self) -> float:
        return abs(self.position) * self.last_price

    def place(self, req: OrderReq, price: float, ts: int = 0) -> Order:
        if not req.client_id:
            req.client_id = uuid.uuid4().hex[:16]
        if req.client_id in self.orders:
            return self.orders[req.client_id]
        self.last_price = price
        why = self.risk.check(req, self.position_value(), price)
        if why:
            o = Order(req, "rejected", reason=why)
            self.orders[req.client_id] = o
            self.bus.publish("order", o)
            return o
        o, trades = self.gw.submit(req, price, ts)
        self.orders[req.client_id] = o
        self.bus.publish("order", o)
        for t in trades:
            self._on_trade(t)
        return o

    def _on_trade(self, t: Trade) -> None:
        signed = t.qty if t.side == "buy" else -t.qty
        before = self.realized
        if self.position * signed >= 0:  # 加仓
            self.cost += t.qty * t.price * (1 if signed > 0 else -1)
            self.position += signed
        else:  # 减仓/反手
            avg = self.cost / self.position if self.position else t.price
            closed = min(abs(signed), abs(self.position))
            self.realized += (t.price - avg) * closed * (1 if self.position > 0 else -1)
            self.position += signed
            self.cost = avg * self.position
        self.fees += t.fee
        self.realized -= t.fee
        self.trades.append(t)
        self.risk.record_pnl(self.realized - before)
        self.bus.publish("trade", t)

    def on_price(self, price: float, ts: int) -> None:
        self.last_price = price
        if hasattr(self.gw, "on_price"):
            for o, t in self.gw.on_price(price, ts):
                self.bus.publish("order", o)
                self._on_trade(t)

    def cancel(self, client_id: str) -> bool:
        ok = self.gw.cancel(client_id)
        if ok and client_id in self.orders:
            self.orders[client_id].status = "canceled"
            self.bus.publish("order", self.orders[client_id])
        return ok

    def get(self, client_id: str) -> Order | None:
        return self.orders.get(client_id)

    def open_orders(self) -> list[Order]:
        return [o for o in self.orders.values() if o.status in ("new", "partial")]

    def equity_pnl(self) -> float:
        unreal = (self.last_price * self.position - self.cost) if self.position else 0.0
        return self.realized + unreal


class StrategyContext:
    def __init__(self, symbol: str, om: OrderManager, bus: EventBus):
        self.symbol, self.om, self.bus = symbol, om, bus
        self.price = 0.0
        self.ts = 0

    def send(self, req: OrderReq) -> Order:
        return self.om.place(req, self.price, self.ts)

    @property
    def position(self) -> float:
        return self.om.position


# ---------------------------------------------------------------- 引擎（运行/停止/一键平仓）

class StrategyRunner:
    def __init__(self, strat_cls: type[StrategyBase], symbol: str, params: dict | None = None,
                 gateway: Gateway | None = None, risk: RiskConfig | None = None, bus: EventBus | None = None,
                 strategy_id: str = "", mode: str = "paper"):
        self.id = strategy_id or uuid.uuid4().hex[:8]
        self.cls, self.symbol, self.mode = strat_cls, symbol, mode
        self.bus = bus or EventBus()
        self.risk = RiskManager(risk)
        self.om = OrderManager(gateway or PaperBroker(), self.risk, self.bus)
        self.ctx = StrategyContext(symbol, self.om, self.bus)
        self.strategy = strat_cls(self.ctx, **(params or {}))
        self.params = self.strategy.p
        self.state = "created"
        self.bus.subscribe("order", lambda o: self.strategy.on_order(o))
        self.bus.subscribe("trade", lambda t: self.strategy.on_trade(t))

    def start(self):
        if self.state == "created":
            self.strategy.on_init()
        self.strategy.on_start()
        self.state = "running"
        self.bus.publish("strategy_start", self.id)

    def stop(self, reason: str = ""):
        if self.state == "running":
            self.strategy.on_stop()
        self.state = "stopped"
        self.bus.publish("strategy_stop", (self.id, reason))

    def feed_tick(self, price: float, ts: int = 0):
        if self.state != "running":
            return
        self.ctx.price, self.ctx.ts = price, ts
        self.om.on_price(price, ts)
        try:
            self.strategy.on_tick(self.symbol, price)
        except Exception as e:
            self.bus.publish("strategy_error", (self.id, str(e)))
            self.stop(tr('异常：{v0}', v0=e))
            return
        if self.risk.halted:
            self.stop(self.risk.halt_reason)

    def feed_bar(self, bar):
        if self.state != "running":
            return
        self.ctx.price, self.ctx.ts = bar.close, bar.ts
        self.om.on_price(bar.close, bar.ts)
        try:
            self.strategy.on_bar(bar)
        except Exception as e:
            self.bus.publish("strategy_error", (self.id, str(e)))
            self.stop(tr('异常：{v0}', v0=e))
            return
        if self.risk.halted:
            self.stop(self.risk.halt_reason)

    def stop_and_flatten(self):
        """一键停止并平仓：撤销所有挂单、市价平掉持仓。"""
        for o in self.om.open_orders():
            self.om.cancel(o.client_id)
        pos = self.om.position
        if abs(pos) > 1e-12:
            self.risk.halted = False  # 平仓单不被熔断拦截
            side = "sell" if pos > 0 else "buy"
            self.om.risk.cfg.max_orders_per_min += 1
            self.om.place(OrderReq(self.symbol, side, abs(pos), None, strategy_id=self.id), self.ctx.price, self.ctx.ts)
        self.stop(tr("一键停止并平仓"))


# ---------------------------------------------------------------- 回测

@dataclass
class BacktestResult:
    total_return: float
    annual_return: float
    max_drawdown: float
    win_rate: float
    sharpe: float
    equity: list[tuple[int, float]]
    trades: list[Trade]


def backtest(strat_cls, candles, params=None, capital=1000.0, symbol="BTC-USDT", fee_rate=0.0005,
             slippage=0.0002, risk: RiskConfig | None = None, bar_ms: int | None = None) -> BacktestResult:
    risk = risk or RiskConfig(max_position_value=capital, max_daily_loss=capital, max_orders_per_min=10**6)
    r = StrategyRunner(strat_cls, symbol, params, PaperBroker(fee_rate, slippage), risk)
    r.start()
    equity: list[tuple[int, float]] = []
    for c in candles:
        r.feed_bar(c)
        equity.append((c.ts, capital + r.om.equity_pnl()))
    r.stop()
    eq = [e for _, e in equity] or [capital]
    peak, mdd = eq[0], 0.0
    for v in eq:
        peak = max(peak, v)
        mdd = max(mdd, (peak - v) / peak if peak else 0)
    rets = [(b / a - 1) for a, b in zip(eq, eq[1:]) if a]
    if len(rets) > 1:
        m = sum(rets) / len(rets)
        sd = math.sqrt(sum((x - m) ** 2 for x in rets) / (len(rets) - 1))
        bpy = 365 * 86400000 / (bar_ms or (candles[1].ts - candles[0].ts if len(candles) > 1 else 86400000))
        sharpe = m / sd * math.sqrt(bpy) if sd else 0.0
    else:
        sharpe, bpy = 0.0, 365
    total = eq[-1] / capital - 1
    days = (candles[-1].ts - candles[0].ts) / 86400000 if len(candles) > 1 else 0
    annual = (1 + total) ** (365 / days) - 1 if days > 0 and total > -1 else total
    # 胜率：按平仓回合统计（卖出价高于持仓均价）
    wins = losses = 0
    pos = cost = 0.0
    for t in r.om.trades:
        s = t.qty if t.side == "buy" else -t.qty
        if pos * s >= 0:
            cost += t.qty * t.price * (1 if s > 0 else -1)
            pos += s
        else:
            avg = cost / pos
            pnl = (t.price - avg) * (1 if pos > 0 else -1)
            wins, losses = (wins + 1, losses) if pnl > 0 else (wins, losses + 1)
            pos += s
            cost = avg * pos
    wr = wins / (wins + losses) if wins + losses else 0.0
    return BacktestResult(total, annual, mdd, wr, sharpe, equity, list(r.om.trades))


# ---------------------------------------------------------------- 持久化 / 重启恢复 / 对账

class StrategyStore:
    def __init__(self, path):
        self.db = sqlite3.connect(str(path))
        self.db.execute("CREATE TABLE IF NOT EXISTS strategies(id TEXT PRIMARY KEY, cls TEXT, symbol TEXT, "
                        "params TEXT, mode TEXT, state TEXT, position REAL, cost REAL, realized REAL, updated INTEGER)")
        self.db.commit()

    def save(self, r: StrategyRunner) -> None:
        self.db.execute("INSERT OR REPLACE INTO strategies VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (r.id, r.cls.__name__, r.symbol, json.dumps(r.params), r.mode, r.state,
                         r.om.position, r.om.cost, r.om.realized, int(time.time())))
        self.db.commit()

    def load_all(self) -> list[dict]:
        cur = self.db.execute("SELECT id,cls,symbol,params,mode,state,position,cost,realized FROM strategies")
        keys = ["id", "cls", "symbol", "params", "mode", "state", "position", "cost", "realized"]
        out = []
        for row in cur.fetchall():
            d = dict(zip(keys, row))
            d["params"] = json.loads(d["params"])
            out.append(d)
        return out

    def delete(self, sid: str) -> None:
        self.db.execute("DELETE FROM strategies WHERE id=?", (sid,))
        self.db.commit()

    def close(self):
        self.db.close()

    def restore(self, registry: dict[str, type[StrategyBase]], gateway_factory: Callable[[dict], Gateway] | None = None,
                exchange_position: Callable[[dict], float | None] | None = None) -> list[StrategyRunner]:
        """重启恢复：运行中的策略重建并继续；用 exchange_position 对账，偏差则以交易所为准并标记 reconciled。"""
        out = []
        for d in self.load_all():
            cls = registry.get(d["cls"])
            if cls is None:
                continue
            r = StrategyRunner(cls, d["symbol"], d["params"], gateway_factory(d) if gateway_factory else None,
                               strategy_id=d["id"], mode=d["mode"])
            r.om.position, r.om.cost, r.om.realized = d["position"], d["cost"], d["realized"]
            r.reconciled = False
            if exchange_position:
                real = exchange_position(d)
                if real is not None and abs(real - r.om.position) > 1e-9:
                    r.om.cost = (r.om.cost / r.om.position * real) if r.om.position else 0.0
                    r.om.position = real
                    r.reconciled = True
            r.state = "created"
            if d["state"] == "running":
                r.start()
            else:
                r.state = "stopped"
            out.append(r)
        return out
