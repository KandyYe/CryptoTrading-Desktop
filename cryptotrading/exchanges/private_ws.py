# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""私有 WS：REST 快照 + 增量合并（F25j3）。仅用于只读订阅（orders/positions/account），不下单。"""
from __future__ import annotations
from ..i18n import tr

import asyncio
import json
import logging
import time

from .private import (Balance, OpenOrder, Position, PrivateClient, _f, parse_bitget_positions,
                      parse_bybit_balances, parse_bybit_positions, parse_okx_balances,
                      parse_okx_positions)

log = logging.getLogger(__name__)
_DONE = {"filled", "canceled", "cancelled", "mmp_canceled", "rejected", "expired", "deactivated",
         "partiallyfilledcanceled", "full_fill", "cancelled_partial"}


def pos_key(p: Position) -> tuple:
    return (p.symbol, p.side)


class AccountState:
    """一个账户的持仓/委托/资产内存快照，按 ID 做增量合并。"""

    def __init__(self):
        self.positions: dict[tuple, Position] = {}
        self.orders: dict[str, OpenOrder] = {}
        self.balances: dict[str, Balance] = {}
        self.dirty = False

    def load_snapshot(self, positions=(), orders=(), balances=()):
        self.positions = {pos_key(p): p for p in positions}
        self.orders = {o.order_id: o for o in orders}
        self.balances = {b.asset: b for b in balances}
        self.dirty = True

    def upsert_order(self, o: OpenOrder):
        if o.status.lower() in _DONE or (o.size and o.filled >= o.size):
            self.orders.pop(o.order_id, None)
        else:
            self.orders[o.order_id] = o
        self.dirty = True

    def upsert_position(self, key: tuple, p: Position | None):
        if p is None or p.size == 0:
            self.positions.pop(key, None)
        else:
            self.positions[key] = p
        self.dirty = True

    def upsert_balance(self, b: Balance):
        if b.total <= 0:
            self.balances.pop(b.asset, None)
        else:
            self.balances[b.asset] = b
        self.dirty = True

    def snapshot(self) -> dict:
        return {"positions": list(self.positions.values()), "orders": list(self.orders.values()),
                "balances": list(self.balances.values())}


def apply_message(ex: str, st: AccountState, msg) -> bool:
    """把一条推送合并进 st；返回是否识别并处理。"""
    if not isinstance(msg, dict):
        return False
    if ex in ("okx", "bitget"):
        ch = (msg.get("arg") or {}).get("channel")
        data = msg.get("data") or []
        if ch == "orders":
            for d in data:
                if ex == "okx":
                    o = OpenOrder(d["instId"], d["ordId"], d.get("side", ""), d.get("ordType", ""),
                                  _f(d.get("px")), _f(d.get("sz")), _f(d.get("accFillSz")), d.get("state", ""))
                else:
                    o = OpenOrder(d.get("instId", ""), str(d.get("orderId", "")), d.get("side", ""),
                                  d.get("orderType", ""), _f(d.get("price")), _f(d.get("size")),
                                  _f(d.get("accBaseVolume")), d.get("status", ""))
                st.upsert_order(o)
            return True
        if ch == "positions":
            for d in data:
                if ex == "okx":
                    side = d.get("posSide")
                    n = _f(d.get("pos"))
                    if side not in ("long", "short"):
                        side = "long" if n > 0 else "short"
                    ps = parse_okx_positions({"data": [d]})
                    st.upsert_position((d.get("instId"), side), ps[0] if ps else None)
                else:
                    ps = parse_bitget_positions({"data": [{**d, "symbol": d.get("instId", ""),
                                                           "total": d.get("total"), "marginSize": d.get("marginSize")}]})
                    st.upsert_position((d.get("instId", ""), d.get("holdSide", "long")), ps[0] if ps else None)
            return True
        if ch == "account":
            if ex == "okx":
                for b in parse_okx_balances({"data": data}):
                    st.upsert_balance(b)
                for dd in (data[0].get("details", []) if data else []):
                    if _f(dd.get("availBal")) + _f(dd.get("frozenBal")) <= 0:
                        st.upsert_balance(Balance(dd["ccy"], 0, 0))
            else:
                for d in data:
                    st.upsert_balance(Balance(d.get("marginCoin", ""), _f(d.get("available")),
                                              max(_f(d.get("frozen")), 0.0)))
            return True
        return False
    if ex == "bybit":
        topic, data = msg.get("topic"), msg.get("data") or []
        if topic == "order":
            for d in data:
                st.upsert_order(OpenOrder(d["symbol"], d["orderId"], d.get("side", "").lower(),
                                          d.get("orderType", "").lower(), _f(d.get("price")), _f(d.get("qty")),
                                          _f(d.get("cumExecQty")), d.get("orderStatus", "")))
            return True
        if topic == "position":
            for d in data:
                side = "long" if d.get("side") == "Buy" else "short"
                ps = parse_bybit_positions({"result": {"list": [d]}})
                st.upsert_position((d["symbol"], side), ps[0] if ps else None)
            return True
        if topic == "wallet":
            for b in parse_bybit_balances({"result": {"list": data}}):
                st.upsert_balance(b)
            return True
        return False
    if ex == "binance":
        e = msg.get("e")
        if e == "executionReport":
            st.upsert_order(OpenOrder(msg["s"], str(msg["i"]), msg["S"].lower(), msg.get("o", "").lower(),
                                      _f(msg.get("p")), _f(msg.get("q")), _f(msg.get("z")), msg.get("X", "")))
            return True
        if e == "ORDER_TRADE_UPDATE":
            o = msg.get("o", {})
            st.upsert_order(OpenOrder(o["s"], str(o["i"]), o["S"].lower(), o.get("o", "").lower(),
                                      _f(o.get("p")), _f(o.get("q")), _f(o.get("z")), o.get("X", "")))
            return True
        if e == "outboundAccountPosition":
            for b in msg.get("B", []):
                st.upsert_balance(Balance(b["a"], _f(b["f"]), _f(b["l"])))
            return True
        if e == "ACCOUNT_UPDATE":
            a = msg.get("a", {})
            for b in a.get("B", []):
                st.upsert_balance(Balance(b["a"], _f(b.get("cw")), 0.0))
            for p in a.get("P", []):
                amt = _f(p.get("pa"))
                side = "long" if amt > 0 else "short"
                key = (p["s"], side)
                st.upsert_position(key, Position(p["s"], side, abs(amt), _f(p.get("ep")), _f(p.get("up"))) if amt else None)
                if not amt:
                    st.positions.pop((p["s"], "long" if side == "short" else "short"), None)
            return True
    return False


def ws_spec(acc) -> tuple[str, list[dict], str]:
    """(url, 订阅消息列表, 心跳文本)。Binance 的 URL 需 listenKey，由 stream 填充。"""
    ex = acc.exchange
    if ex == "okx":
        url = "wss://wspap.okx.com:8443/ws/v5/private" if acc.testnet else "wss://ws.okx.com:8443/ws/v5/private"
        subs = [{"op": "subscribe", "args": [{"channel": c, "instType": "ANY"} for c in ("orders", "positions")]
                 + [{"channel": "account"}]}]
        return url, subs, "ping"
    if ex == "bybit":
        url = "wss://stream-testnet.bybit.com/v5/private" if acc.testnet else "wss://stream.bybit.com/v5/private"
        return url, [{"op": "subscribe", "args": ["order", "position", "wallet"]}], json.dumps({"op": "ping"})
    if ex == "bitget":
        prod = "SUSDT-FUTURES" if acc.testnet else "USDT-FUTURES"
        args = [{"instType": prod, "channel": c, "instId": "default"} for c in ("orders", "positions")]
        args.append({"instType": prod, "channel": "account", "coin": "default"})
        return "wss://ws.bitget.com/v2/ws/private", [{"op": "subscribe", "args": args}], "ping"
    return "", [], ""


class PrivateStream:
    """每个账户一条私有 WS；connect 可注入（测试用假服务器）。"""

    def __init__(self, acc, client: PrivateClient, state: AccountState, on_status=None, on_update=None,
                 connect=None, backoff=(1, 2, 4, 8, 16, 30), max_fail=3):
        self.acc, self.client, self.state = acc, client, state
        self.on_status = on_status or (lambda *_: None)
        self.on_update = on_update or (lambda: None)
        self._connect = connect
        self.backoff, self.max_fail = backoff, max_fail
        self.mode = tr("断开")
        self._task: asyncio.Task | None = None
        self._stop = False
        self.skip_first = False

    def start(self):
        self._stop = False
        self._task = asyncio.ensure_future(self._run())

    async def stop(self):
        self._stop = True
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except BaseException:  # noqa: BLE001
                pass

    def _set(self, mode, why=""):
        self.mode = mode
        self.on_status(self.acc, mode, why)

    async def snapshot(self):
        c = self.client
        pos, orders, bal = await asyncio.gather(c.fetch_positions(), c.fetch_open_orders(),
                                                c.fetch_balances())
        self.state.load_snapshot(pos, orders, bal)
        self.on_update()

    async def _run(self):
        fails = 0
        while not self._stop:
            try:
                if self.skip_first:
                    self.skip_first = False
                else:
                    await self.snapshot()
                await self._session()
                fails = 0
            except asyncio.CancelledError:
                raise
            except AuthError as e:
                self._set(tr("轮询"), tr('鉴权失败：{v0}', v0=e))
                return
            except Exception as e:  # noqa: BLE001
                fails += 1
                self._set(tr("断开"), str(e)[:40])
                if fails >= self.max_fail:
                    self._set(tr("轮询"), tr("WS 不可用，回退 REST 轮询"))
                    return
                await asyncio.sleep(self.backoff[min(fails - 1, len(self.backoff) - 1)])

    async def _listen_key(self) -> str:
        url = self.client.base + "/api/v3/userDataStream"
        r = await self.client._transport("POST", url, {"X-MBX-APIKEY": self.acc.api_key}, "")
        return (r or {}).get("listenKey", "")

    async def _session(self):
        url, subs, ping = ws_spec(self.acc)
        if self.acc.exchange == "binance":
            key = await self._listen_key()
            url = f"wss://stream.binance.com:9443/ws/{key}"
        if not url:
            raise RuntimeError(tr("不支持的交易所"))
        connect = self._connect
        if connect is None:
            import websockets
            connect = websockets.connect
        async with connect(url) as ws:
            if self.acc.exchange != "binance":
                await ws.send(json.dumps(self.client.ws_auth_message()))
                reply = await asyncio.wait_for(ws.recv(), 10)
                if not _login_ok(reply):
                    raise AuthError(str(reply)[:60])
                for s in subs:
                    await ws.send(json.dumps(s))
            self._set(tr("实时"))
            last_ping = time.monotonic()
            while not self._stop:
                try:
                    raw = await asyncio.wait_for(ws.recv(), 5)
                except asyncio.TimeoutError:
                    raw = None
                if ping and time.monotonic() - last_ping > (25 if self.acc.exchange == "okx" else 20):
                    await ws.send(ping)
                    last_ping = time.monotonic()
                if raw in (None, "pong") or raw == b"pong":
                    continue
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if apply_message(self.acc.exchange, self.state, msg):
                    self.on_update()


class AuthError(Exception):
    pass


def _login_ok(reply) -> bool:
    try:
        m = json.loads(reply)
    except (ValueError, TypeError):
        return False
    if m.get("event") == "login":
        return str(m.get("code")) == "0"
    if m.get("op") == "auth":
        return bool(m.get("success"))
    if m.get("event") == "error":
        return False
    return str(m.get("code", "0")) == "0" and m.get("success", True) is not False
