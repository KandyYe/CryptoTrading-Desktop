# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio, json
from cryptotrading.core.accounts import Account
from cryptotrading.core.orders import OrderRequest, build_order
from cryptotrading.exchanges.private import (PrivateClient, parse_bitget_balances,
    parse_bitget_positions, parse_bitget_orders, parse_bitget_fills, hmac_sha256)


def mk(testnet=True):
    return Account(exchange="bitget", name="t", api_key="k", api_secret="s", passphrase="p", testnet=testnet)


def test_sign_demo_header():
    c = PrivateClient(mk(), now=lambda: 1700000000.0)
    url, h = c.sign_request("GET", "/api/v2/mix/account/accounts", {"productType": "SUSDT-FUTURES"})
    assert h["paptrading"] == "1" and h["ACCESS-TIMESTAMP"] == "1700000000000"
    exp = hmac_sha256("s", "1700000000000GET/api/v2/mix/account/accounts?productType=SUSDT-FUTURES", True)
    assert h["ACCESS-SIGN"] == exp and url.startswith("https://api.bitget.com")


def test_live_no_paptrading():
    _, h = PrivateClient(mk(False)).sign_request("GET", "/x")
    assert "paptrading" not in h


def test_parsers():
    assert parse_bitget_balances({"data": [{"marginCoin": "SUSDT", "available": "100", "locked": "5"}]})[0].total == 105
    p = parse_bitget_positions({"data": [{"symbol": "SBTCSUSDT", "holdSide": "short", "total": "0.1",
                                          "openPriceAvg": "60000", "unrealizedPL": "3", "leverage": "10"}]})[0]
    assert p.side == "short" and p.size == 0.1
    assert parse_bitget_orders({"data": {"entrustedList": [{"symbol": "S", "orderId": 1, "side": "buy",
            "orderType": "limit", "price": "1", "size": "2", "baseVolume": "0", "status": "live"}]}})[0].order_id == "1"
    assert parse_bitget_fills({"data": {"fillList": [{"symbol": "S", "side": "buy", "price": "1",
            "baseVolume": "2", "cTime": "5"}]}})[0].size == 2


def test_place_order_adds_product_type():
    calls = []
    async def tr(m, url, h, body):
        calls.append((url, body)); return {"code": "00000"}
    c = PrivateClient(mk(), transport=tr)
    req = OrderRequest(symbol="SBTCSUSDT", side="buy", type="limit", qty=0.01, price=50000, leverage=5)
    asyncio.run(c.place_order(req))
    body = json.loads(calls[-1][1])
    assert body["productType"] == "SUSDT-FUTURES" and body["price"] == "50000"
    assert calls[0][0].endswith("set-leverage")
