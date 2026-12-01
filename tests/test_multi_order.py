# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio
import json

from cryptotrading.core.accounts import Account
from cryptotrading.core.multi_order import (GroupStore, allocate, cancel_all, close_all, place_group,
                                         summarize_results)
from cryptotrading.core.orders import OrderRequest
from cryptotrading.exchanges.private import PrivateClient


def test_allocate():
    assert allocate(10, [1, 1]) == [5, 5]
    assert allocate(10, [1, 3]) == [2.5, 7.5]
    assert allocate(2, [1, 5, 9], "fixed") == [2, 2, 2]


def test_group_store(tmp_path):
    g = GroupStore(tmp_path / "g.json")
    g.set("A", ["x", "y"])
    assert GroupStore(tmp_path / "g.json").groups == {"A": ["x", "y"]}


def _factory(log, fail_name=None):
    async def transport(method, url, headers, body):
        log.append((method, url, body))
        if "orders-pending" in url:
            return {"code": "0", "data": [{"instId": "BTC-USDT-SWAP", "ordId": "1", "side": "buy",
                                           "ordType": "limit", "px": "1", "sz": "1", "accFillSz": "0", "state": "live"}]}
        if "positions" in url:
            return {"code": "0", "data": [{"instId": "BTC-USDT-SWAP", "posSide": "long", "pos": "2",
                                           "avgPx": "1", "upl": "0", "lever": "3"}]}
        return {"code": "0", "data": []}

    def f(acc):
        if acc.name == fail_name:
            async def bad(*a):
                raise RuntimeError("网络错误")
            return PrivateClient(acc, transport=bad)
        return PrivateClient(acc, transport=transport)
    return f


def test_place_group_partial_failure():
    accs = [Account("okx", "a", "k", "s", "p"), Account("okx", "b", "k", "s", "p")]
    log = []
    req = OrderRequest(symbol="BTC-USDT-SWAP", side="buy", type="market")
    res = asyncio.run(place_group(accs, req, [1.0, 2.0], _factory(log, "b")))
    assert [r.ok for r in res] == [True, False]
    assert "成功 1 / 失败 1" in summarize_results(res)
    res = asyncio.run(place_group(accs, req, [0, 1.0], _factory(log)))
    assert not res[0].ok and res[1].ok


def test_cancel_and_close():
    accs = [Account("okx", "a", "k", "s", "p")]
    log = []
    r = asyncio.run(cancel_all(accs, _factory(log)))
    assert r[0].ok and any("cancel-order" in u for _, u, _ in log)
    r = asyncio.run(close_all(accs, _factory(log)))
    body = [json.loads(b) for m, u, b in log if u.endswith("/trade/order")][-1]
    assert r[0].ok and body["side"] == "sell" and body["reduceOnly"] is True
