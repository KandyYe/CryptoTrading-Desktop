# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import json

from cryptotrading.exchanges.base import create_adapter
from cryptotrading.exchanges import binance, bybit


def test_registry():
    assert create_adapter("binance").name == "binance" and create_adapter("bybit").name == "bybit"


def test_binance_ticker_and_split():
    t = binance.parse_ticker({"symbol": "BTCUSDT", "lastPrice": "110", "openPrice": "100", "highPrice": "120",
                              "lowPrice": "90", "volume": "5", "quoteVolume": "500", "closeTime": 1})
    assert t.symbol == "BTC/USDT" and abs(t.change_pct - 10) < 1e-9


def test_binance_ws():
    a = binance.BinanceAdapter()
    k = a.parse_ws("candle", json.dumps({"e": "kline", "k": {"t": 1, "o": "1", "h": "2", "l": "0.5", "c": "1.5", "v": "3", "x": True}}))[0]
    assert k.high == 2 and k.confirmed
    tr = a.parse_ws("trades", json.dumps({"e": "trade", "s": "ETHUSDT", "p": "10", "q": "2", "m": True, "T": 5, "t": 9}))[0]
    assert tr.side == "sell" and tr.symbol == "ETH/USDT"
    bk = a.parse_ws("books", json.dumps({"bids": [["9", "1"]], "asks": [["11", "2"]]}), "ETH/USDT")[0]
    assert bk.bids == [(9.0, 1.0)]
    assert a.stream_name("candle", "BTC/USDT", "1h") == "btcusdt@kline_1h"


def test_bybit_ws():
    a = bybit.BybitAdapter()
    t = a.parse_ws("ticker", json.dumps({"topic": "tickers.BTCUSDT", "ts": 7, "data": {"symbol": "BTCUSDT", "lastPrice": "110", "price24hPcnt": "0.1"}}))[0]
    assert t.symbol == "BTC/USDT" and abs(t.open24h - 100) < 1e-6
    tr = a.parse_ws("trades", json.dumps({"topic": "publicTrade.BTCUSDT", "data": [{"s": "BTCUSDT", "p": "1", "v": "2", "S": "Buy", "T": 3, "i": "x"}]}))[0]
    assert tr.side == "buy"
    bk = a.parse_ws("books", json.dumps({"topic": "orderbook.50.BTCUSDT", "ts": 1, "data": {"s": "BTCUSDT", "b": [["9", "1"]], "a": [["11", "2"]]}}))[0]
    assert bk.asks == [(11.0, 2.0)]
    assert a.topic("candle", "BTC/USDT", "1h") == "kline.60.BTCUSDT"
    assert bybit.parse_candle(["1", "1", "2", "0.5", "1.5", "3", "4"]).close == 1.5
