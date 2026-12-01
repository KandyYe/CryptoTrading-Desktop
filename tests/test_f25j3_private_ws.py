# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio
import json

import pytest

from cryptotrading.exchanges.private import Balance, OpenOrder, Position
from cryptotrading.exchanges.private_ws import AccountState, PrivateStream, apply_message


class Acc:
    exchange, name, testnet = "okx", "t", True
    api_key, api_secret, passphrase = "k", "s", "p"


def base_state():
    st = AccountState()
    st.load_snapshot([Position("BTC-USDT-SWAP", "long", 1, 100, 0)],
                     [OpenOrder("BTC-USDT-SWAP", "1", "buy", "limit", 90, 1, 0, "live")],
                     [Balance("USDT", 10, 0)])
    return st


def test_okx_order_and_position_merge():
    st = base_state()
    apply_message("okx", st, {"arg": {"channel": "orders"}, "data": [
        {"instId": "ETH", "ordId": "2", "side": "sell", "ordType": "limit", "px": "5", "sz": "1", "accFillSz": "0", "state": "live"}]})
    assert set(st.orders) == {"1", "2"}
    apply_message("okx", st, {"arg": {"channel": "orders"}, "data": [
        {"instId": "BTC-USDT-SWAP", "ordId": "1", "side": "buy", "ordType": "limit", "px": "90", "sz": "1", "accFillSz": "1", "state": "filled"}]})
    assert set(st.orders) == {"2"}
    apply_message("okx", st, {"arg": {"channel": "positions"}, "data": [
        {"instId": "BTC-USDT-SWAP", "posSide": "long", "pos": "2", "avgPx": "100"}]})
    assert st.positions[("BTC-USDT-SWAP", "long")].size == 2
    apply_message("okx", st, {"arg": {"channel": "positions"}, "data": [
        {"instId": "BTC-USDT-SWAP", "posSide": "long", "pos": "0"}]})
    assert not st.positions
    apply_message("okx", st, {"arg": {"channel": "account"}, "data": [
        {"details": [{"ccy": "USDT", "availBal": "5", "frozenBal": "1"}]}]})
    assert st.balances["USDT"].total == 6


def test_bybit_and_binance():
    st = base_state()
    apply_message("bybit", st, {"topic": "order", "data": [
        {"symbol": "X", "orderId": "9", "side": "Buy", "orderType": "Limit", "price": "1", "qty": "1", "cumExecQty": "0", "orderStatus": "New"}]})
    assert "9" in st.orders
    apply_message("bybit", st, {"topic": "order", "data": [
        {"symbol": "X", "orderId": "9", "side": "Buy", "orderType": "Limit", "price": "1", "qty": "1", "cumExecQty": "1", "orderStatus": "Filled"}]})
    assert "9" not in st.orders
    apply_message("binance", st, {"e": "ACCOUNT_UPDATE", "a": {"B": [], "P": [{"s": "BTC-USDT-SWAP", "pa": "0"}]}})
    assert not st.positions


class FakeWS:
    def __init__(self, replies):
        self.q = asyncio.Queue()
        for r in replies:
            self.q.put_nowait(r)
        self.sent = []

    async def send(self, m):
        self.sent.append(json.loads(m) if m != "ping" else m)

    async def recv(self):
        return await self.q.get()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class FakeClient:
    def __init__(self):
        self.snaps = 0

    async def fetch_positions(self):
        self.snaps += 1
        return []

    async def fetch_open_orders(self):
        return []

    async def fetch_balances(self):
        return []

    def ws_auth_message(self):
        return {"op": "login"}


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def test_login_subscribe_and_push():
    async def go():
        ws = FakeWS([json.dumps({"event": "login", "code": "0"}),
                     json.dumps({"arg": {"channel": "orders"}, "data": [
                         {"instId": "A", "ordId": "7", "side": "buy", "ordType": "limit", "px": "1", "sz": "1", "accFillSz": "0", "state": "live"}]})])
        st, cli = AccountState(), FakeClient()
        ps = PrivateStream(Acc(), cli, st, connect=lambda url: ws)
        ps.start()
        await asyncio.sleep(0.3)
        assert ps.mode == "实时" and "7" in st.orders
        assert ws.sent[1]["op"] == "subscribe"
        await ps.stop()
    run(go())


def test_auth_failure_falls_back_to_polling():
    async def go():
        ws = FakeWS([json.dumps({"event": "error", "code": "60009"})])
        modes = []
        ps = PrivateStream(Acc(), FakeClient(), AccountState(), lambda a, m, w="": modes.append(m),
                           connect=lambda url: ws)
        ps.start()
        await asyncio.sleep(0.3)
        assert modes[-1] == "轮询"
    run(go())


def test_reconnect_resnapshots():
    async def go():
        calls = {"n": 0}

        def conn(url):
            calls["n"] += 1
            if calls["n"] == 1:
                raise ConnectionError("down")
            return FakeWS([json.dumps({"event": "login", "code": "0"})])
        cli = FakeClient()
        ps = PrivateStream(Acc(), cli, AccountState(), connect=conn, backoff=(0.01,))
        ps.start()
        await asyncio.sleep(0.4)
        assert calls["n"] >= 2 and cli.snaps >= 2 and ps.mode == "实时"
        await ps.stop()
    run(go())
