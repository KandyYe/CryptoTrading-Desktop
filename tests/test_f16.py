# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import json

from cryptotrading.core.derivatives import parse_bitget
from cryptotrading.exchanges.base import create_adapter
from cryptotrading.exchanges.bitget import BitgetAdapter, parse_candle, parse_ticker, split_symbol
from cryptotrading.config.config import EXCHANGES


def test_registered():
    assert "bitget" in EXCHANGES and create_adapter("bitget").name == "bitget"


def test_ticker_and_candle():
    t = parse_ticker({"symbol": "BTCUSDT", "lastPr": "110", "open24h": "100", "high24h": "120",
                      "low24h": "90", "baseVolume": "5", "quoteVolume": "500", "ts": "1"})
    assert t.symbol == "BTC/USDT" and abs(t.change_pct - 10) < 1e-9
    t2 = parse_ticker({"symbol": "ETHUSDT", "lastPr": "110", "change24h": "0.1"})
    assert abs(t2.change_pct - 10) < 1e-6
    c = parse_candle(["1700000000000", "1", "2", "0.5", "1.5", "10", "15"])
    assert c.high == 2 and c.volume == 10 and split_symbol("SOLUSDC") == "SOL/USDC"


def test_sub_arg_and_ws():
    a = BitgetAdapter(market="swap")
    assert a.sub_arg("candle", "BTC/USDT", "1h") == {"instType": "USDT-FUTURES", "channel": "candle1H", "instId": "BTCUSDT"}
    assert BitgetAdapter().sub_arg("trades", "BTC/USDT")["instType"] == "SPOT"
    tr = a.parse_ws("trades", json.dumps({"arg": {"instId": "ETHUSDT"}, "ts": 1, "data": [
        {"ts": "5", "price": "10", "size": "2", "side": "Buy", "tradeId": "9"}]}))[0]
    assert tr.symbol == "ETH/USDT" and tr.side == "buy"
    bk = a.parse_ws("books", json.dumps({"action": "snapshot", "arg": {"instId": "ETHUSDT"}, "data": [
        {"bids": [["9", "1"]], "asks": [["11", "2"]], "ts": "3"}]}))[0]
    assert bk.bids == [(9.0, 1.0)] and bk.snapshot
    assert a.parse_ws("ticker", '{"event":"subscribe"}') == [] and a.parse_ws("ticker", "pong") == []


def test_derivatives():
    d = parse_bitget({"data": [{"fundingRate": "0.0001"}]},
                     {"data": [{"fundingRate": "0.0002", "fundingTime": "5"}]},
                     {"data": {"openInterestList": [{"size": "100"}], "ts": "7"}})
    assert d.funding_rate == 0.0001 and d.funding_hist == [(5, 0.0002)] and d.oi_hist == [(7, 100.0)]
