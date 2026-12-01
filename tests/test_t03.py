# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio, json
from cryptotrading.core.accounts import Account
from cryptotrading.core.orders import OrderRequest, build_order, validate
from cryptotrading.exchanges.private import PrivateClient


def test_validate():
    assert validate(OrderRequest("X", "buy", "limit", 1, 0))
    assert validate(OrderRequest("X", "buy", "limit", 1, 100, take_profit=90))
    assert validate(OrderRequest("X", "buy", "limit", 1, 100, take_profit=110, stop_loss=95)) is None
    assert validate(OrderRequest("X", "sell", "market", 0))


def test_build():
    r = OrderRequest("BTC-USDT-SWAP", "buy", "limit", 2, 100, take_profit=110, stop_loss=95)
    b = json.loads(build_order("okx", r)["body"])
    assert b["px"] == "100" and b["attachAlgoOrds"][0]["tpTriggerPx"] == "110"
    assert build_order("binance", OrderRequest("BTCUSDT", "sell", "market", 1))["params"]["type"] == "MARKET"
    assert json.loads(build_order("bybit", r)["body"])["takeProfit"] == "110"


def test_place_order_mock():
    calls = []

    async def tr(m, url, h, body):
        calls.append((m, url, body))
        return {"code": "0"}
    c = PrivateClient(Account("okx", "t", "k", "s", "p", True), transport=tr)
    asyncio.run(c.place_order(OrderRequest("BTC-USDT-SWAP", "buy", "limit", 1, 100, leverage=5)))
    assert [x[1].split("/")[-1] for x in calls] == ["set-leverage", "order"]
