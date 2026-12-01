# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""统一数据模型。"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class Symbol:
    exchange: str
    symbol: str          # 统一格式 BTC/USDT
    inst_id: str         # 交易所原生 ID，如 BTC-USDT
    base: str
    quote: str
    market: str = "spot"  # spot / swap


@dataclass(slots=True)
class Ticker:
    symbol: str
    last: float
    open24h: float = 0.0
    high24h: float = 0.0
    low24h: float = 0.0
    vol24h: float = 0.0       # 基础币成交量
    quote_vol24h: float = 0.0
    bid: float = 0.0
    ask: float = 0.0
    ts: int = 0

    @property
    def change_pct(self) -> float:
        return (self.last / self.open24h - 1) * 100 if self.open24h else 0.0


@dataclass(slots=True)
class Candle:
    ts: int       # 开盘时间 ms
    open: float
    high: float
    low: float
    close: float
    volume: float
    confirmed: bool = True


@dataclass(slots=True)
class Trade:
    symbol: str
    price: float
    size: float
    side: str     # buy / sell
    ts: int
    trade_id: str = ""


@dataclass(slots=True)
class OrderBook:
    symbol: str
    bids: list[tuple[float, float]] = field(default_factory=list)
    asks: list[tuple[float, float]] = field(default_factory=list)
    ts: int = 0
    snapshot: bool = True   # False 表示增量（数量为0删除档位）
