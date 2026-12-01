# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio
from cryptotrading.core.accounts import Account
from cryptotrading.exchanges.private import PrivateClient, hmac_sha256


def test_binance_signature_known_vector():
    # Binance 官方文档示例
    secret = "NhqPtmdSJYdKjVHjA7PZj4Mge3R5YNiP1e3UZjInClVN65XAbvqqM6A7H5fATj0j"
    q = ("symbol=LTCBTC&side=BUY&type=LIMIT&timeInForce=GTC&quantity=1&price=0.1"
         "&recvWindow=5000&timestamp=1499827319559")
    assert hmac_sha256(secret, q) == "c8db56825ae71d6d79447849e617115f4a920fa2acdcab2b053c4b2838bd6b71"


def test_okx_headers_simulated():
    c = PrivateClient(Account("okx", "t", "k", "s", "p", True), now=lambda: 1700000000.123)
    url, h = c.sign_request("GET", "/api/v5/account/balance")
    assert h["x-simulated-trading"] == "1" and h["OK-ACCESS-TIMESTAMP"].endswith(".123Z")
    assert url.endswith("/api/v5/account/balance")


def test_testnet_bases():
    assert "testnet" in PrivateClient(Account("binance", "t", testnet=True)).base
    assert "testnet" in PrivateClient(Account("bybit", "t", testnet=True)).base


def test_fetch_with_mock_transport():
    async def tr(method, url, headers, body):
        if "positions" in url:
            return {"data": [{"instId": "BTC-USDT-SWAP", "pos": "-2", "avgPx": "100", "upl": "3", "lever": "5"}]}
        if "orders-pending" in url:
            return {"data": [{"instId": "BTC-USDT", "ordId": "1", "side": "buy", "ordType": "limit",
                              "px": "9", "sz": "1", "accFillSz": "0", "state": "live"}]}
        return {"data": [{"details": [{"ccy": "USDT", "availBal": "10", "frozenBal": "2"},
                                      {"ccy": "BTC", "availBal": "0", "frozenBal": "0"}]}]}
    c = PrivateClient(Account("okx", "t", "k", "s", "p"), transport=tr)
    b = asyncio.run(c.fetch_balances())
    assert len(b) == 1 and b[0].total == 12
    p = asyncio.run(c.fetch_positions())
    assert p[0].side == "short" and p[0].size == 2
    assert asyncio.run(c.fetch_open_orders())[0].order_id == "1"


def test_bybit_parse_and_ws_auth():
    async def tr(method, url, headers, body):
        return {"result": {"list": [{"symbol": "BTCUSDT", "side": "Buy", "size": "1",
                "avgPrice": "5", "unrealisedPnl": "1", "leverage": "3"}]}}
    c = PrivateClient(Account("bybit", "t", "k", "s"), transport=tr)
    assert asyncio.run(c.fetch_positions())[0].side == "long"
    assert c.ws_auth_message()["op"] == "auth"
