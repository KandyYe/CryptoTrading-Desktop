# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""交易所行情适配器基类。"""
from __future__ import annotations

import abc
from typing import AsyncIterator

from ..core.models import Candle, OrderBook, Symbol, Ticker, Trade


class ExchangeAdapter(abc.ABC):
    name = ""

    def __init__(self, proxy: str | None = None):
        self.proxy = proxy

    # REST
    @abc.abstractmethod
    async def fetch_symbols(self, market: str = "spot") -> list[Symbol]: ...
    @abc.abstractmethod
    async def fetch_tickers(self, market: str = "spot") -> list[Ticker]: ...
    @abc.abstractmethod
    async def fetch_candles(self, symbol: str, period: str, limit: int = 300,
                            before: int | None = None) -> list[Candle]: ...

    # WebSocket：异步迭代器，断线由 DataHub 重连
    @abc.abstractmethod
    def stream(self, channel: str, symbol: str, period: str = "1m") -> AsyncIterator: ...

    @staticmethod
    def to_inst_id(symbol: str) -> str:
        return symbol.replace("/", "-")


ADAPTERS: dict[str, type[ExchangeAdapter]] = {}


def register(cls):
    ADAPTERS[cls.name] = cls
    return cls


def create_adapter(name: str, proxy: str | None = None) -> ExchangeAdapter:
    from . import okx, binance, bybit, bitget  # noqa: F401  触发注册
    return ADAPTERS[name](proxy=proxy)
