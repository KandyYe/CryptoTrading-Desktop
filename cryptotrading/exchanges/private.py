# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""三所私有 REST 接口：签名、余额、持仓、当前委托。

只读接口；默认测试网/模拟盘（Account.testnet）。传输层可注入（测试用），
私有 WS 提供鉴权消息构造 ws_auth_message()，供后续订阅账户推送使用。
"""
from __future__ import annotations
from ..i18n import tr

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlencode

import aiohttp

from ..core.accounts import Account


@dataclass(slots=True)
class Balance:
    asset: str
    free: float
    locked: float
    value_usd: float | None = None   # 交易所自带折合 USDT，None=无

    @property
    def total(self) -> float:
        return self.free + self.locked


@dataclass(slots=True)
class Position:
    symbol: str
    side: str        # long / short
    size: float
    entry: float
    upl: float
    leverage: float = 0.0
    mark: float = 0.0
    margin: float = 0.0
    liq: float = 0.0


@dataclass(slots=True)
class OpenOrder:
    symbol: str
    order_id: str
    side: str
    type: str
    price: float
    size: float
    filled: float
    status: str


@dataclass(slots=True)
class Fill:
    symbol: str
    side: str
    price: float
    size: float
    fee: float
    time: int  # 毫秒


def _f(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def hmac_sha256(secret: str, msg: str, b64: bool = False) -> str:
    d = hmac.new(secret.encode(), msg.encode(), hashlib.sha256).digest()
    return base64.b64encode(d).decode() if b64 else d.hex()


class PrivateClient:
    """name: okx/binance/bybit。transport(method, url, headers, body) -> dict 可注入。"""

    def __init__(self, acc: Account, proxy: str | None = None, transport=None, now=None):
        self.acc = acc
        self.proxy = proxy
        self._transport = transport or self._http
        self._now = now or time.time
        self._session = None
        self.keep_session = False   # 同步期间复用连接池，结束后 aclose()

    # ---- 基础 ----
    @property
    def base(self) -> str:
        t = self.acc.testnet
        return {
            "okx": "https://www.okx.com",
            "binance": "https://testnet.binance.vision" if t else "https://api.binance.com",
            "bybit": "https://api-testnet.bybit.com" if t else "https://api.bybit.com",
            "bitget": "https://api.bitget.com",
        }[self.acc.exchange]

    @property
    def futures_base(self) -> str:
        return "https://testnet.binancefuture.com" if self.acc.testnet else "https://fapi.binance.com"

    async def aclose(self):
        if self._session is not None:
            try:
                await self._session.close()
            finally:
                self._session = None

    async def _http(self, method, url, headers, body):
        if self.keep_session:
            if self._session is None or self._session.closed:
                self._session = aiohttp.ClientSession()
            async with self._session.request(method, url, headers=headers, data=body or None,
                                             proxy=self.proxy, timeout=aiohttp.ClientTimeout(total=15)) as r:
                return await r.json(content_type=None)
        async with aiohttp.ClientSession() as s:
            async with s.request(method, url, headers=headers, data=body or None,
                                 proxy=self.proxy, timeout=aiohttp.ClientTimeout(total=15)) as r:
                return await r.json(content_type=None)

    def sign_request(self, method: str, path: str, params: dict | None = None,
                     body: str = "", base: str | None = None):
        """返回 (url, headers)。"""
        a, ex = self.acc, self.acc.exchange
        base = base or self.base
        params = params or {}
        ts = self._now()
        if ex == "okx":
            q = ("?" + urlencode(params)) if params else ""
            iso = datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") \
                + f"{int(ts * 1000) % 1000:03d}Z"
            h = {"OK-ACCESS-KEY": a.api_key,
                 "OK-ACCESS-SIGN": hmac_sha256(a.api_secret, iso + method + path + q + body, True),
                 "OK-ACCESS-TIMESTAMP": iso, "OK-ACCESS-PASSPHRASE": a.passphrase,
                 "Content-Type": "application/json"}
            if a.testnet:
                h["x-simulated-trading"] = "1"
            return base + path + q, h
        if ex == "binance":
            p = dict(params, timestamp=int(ts * 1000), recvWindow=5000)
            q = urlencode(p)
            q += "&signature=" + hmac_sha256(a.api_secret, q)
            return f"{base}{path}?{q}", {"X-MBX-APIKEY": a.api_key}
        if ex == "bybit":
            q = urlencode(params)
            t = str(int(ts * 1000))
            sig = hmac_sha256(a.api_secret, t + a.api_key + "5000" + (q if method == "GET" else body))
            h = {"X-BAPI-API-KEY": a.api_key, "X-BAPI-TIMESTAMP": t,
                 "X-BAPI-SIGN": sig, "X-BAPI-RECV-WINDOW": "5000",
                 "Content-Type": "application/json"}
            return f"{base}{path}" + (f"?{q}" if q else ""), h
        if ex == "bitget":
            q = ("?" + urlencode(params)) if params else ""
            t = str(int(ts * 1000))
            h = {"ACCESS-KEY": a.api_key,
                 "ACCESS-SIGN": hmac_sha256(a.api_secret, t + method + path + q + body, True),
                 "ACCESS-TIMESTAMP": t, "ACCESS-PASSPHRASE": a.passphrase,
                 "Content-Type": "application/json", "locale": "zh-CN"}
            if a.testnet:
                h["paptrading"] = "1"
            return base + path + q, h
        raise ValueError(ex)

    @property
    def bitget_product(self) -> str:
        return "SUSDT-FUTURES" if self.acc.testnet else "USDT-FUTURES"

    async def _get(self, path, params=None, base=None):
        url, h = self.sign_request("GET", path, params, base=base)
        return await self._transport("GET", url, h, "")

    async def _post(self, path, params=None, body=""):
        url, h = self.sign_request("POST", path, params, body=body)
        return await self._transport("POST", url, h, body)

    async def place_order(self, req) -> dict:
        """下单（含杠杆设置）。默认账户为测试网；实盘需由 UI 二次确认后调用。"""
        from ..core.orders import build_order, build_leverage, validate
        err = validate(req)
        if err:
            raise ValueError(err)
        ex = self.acc.exchange
        lv = build_leverage(ex, req.symbol, req.leverage, req.margin_mode)
        if lv:
            await self._post(lv["path"], lv["params"], lv["body"])
        o = build_order(ex, req)
        if ex == "bitget":
            b = json.loads(o["body"])
            b["productType"] = self.bitget_product
            o["body"] = json.dumps(b)
        return await self._post(o["path"], o["params"], o["body"])

    async def cancel_order(self, o) -> None:
        """撤销单个委托。"""
        ex = self.acc.exchange
        if ex == "okx":
            await self._post("/api/v5/trade/cancel-order", {},
                             json.dumps({"instId": o.symbol, "ordId": o.order_id}))
        elif ex == "bitget":
            await self._post("/api/v2/mix/order/cancel-order", {}, json.dumps(
                {"symbol": o.symbol, "productType": self.bitget_product, "orderId": o.order_id}))
        elif ex == "binance":
            await self._delete("/api/v3/order", {"symbol": o.symbol, "orderId": o.order_id})
        else:
            await self._post("/v5/order/cancel", {}, json.dumps(
                {"category": "linear", "symbol": o.symbol, "orderId": o.order_id}))

    async def cancel_all_orders(self) -> str:
        """撤销全部当前委托（逐单撤销，返回撤单数）。"""
        orders = await self.fetch_open_orders()
        for o in orders:
            await self.cancel_order(o)
        return tr('已撤 {v0} 单', v0=len(orders))

    async def close_position(self, p) -> None:
        """市价 reduce-only 反向单平掉单个持仓。"""
        from ..core.orders import OrderRequest, build_order
        req = OrderRequest(symbol=p.symbol, side="sell" if p.side == "long" else "buy",
                           type="market", qty=abs(p.size), reduce_only=True)
        o = build_order(self.acc.exchange, req)
        if self.acc.exchange == "bitget":
            b = json.loads(o["body"])
            b["productType"] = self.bitget_product
            o["body"] = json.dumps(b)
        await self._post(o["path"], o["params"], o["body"])

    async def close_all_positions(self) -> str:
        """市价 reduce-only 反向单平掉全部持仓（Binance 现货无持仓概念，仅处理合约持仓）。"""
        pos = [p for p in await self.fetch_positions() if p.size]
        for p in pos:
            await self.close_position(p)
        return tr('已平 {v0} 个持仓', v0=len(pos))

    async def _delete(self, path, params=None):
        url, h = self.sign_request("DELETE", path, params)
        return await self._transport("DELETE", url, h, "")

    def ws_auth_message(self) -> dict | str:
        """私有 WS 登录消息（OKX/Bybit）；Binance 使用 listenKey，无需签名消息。"""
        a, ex, ts = self.acc, self.acc.exchange, self._now()
        if ex == "okx":
            t = str(int(ts))
            return {"op": "login", "args": [{"apiKey": a.api_key, "passphrase": a.passphrase,
                    "timestamp": t, "sign": hmac_sha256(a.api_secret, t + "GET/users/self/verify", True)}]}
        if ex == "bitget":
            t = str(int(ts))
            return {"op": "login", "args": [{"apiKey": a.api_key, "passphrase": a.passphrase,
                    "timestamp": t, "sign": hmac_sha256(a.api_secret, t + "GET/user/verify", True)}]}
        if ex == "bybit":
            exp = int(ts * 1000) + 10000
            return {"op": "auth", "args": [a.api_key, exp,
                    hmac_sha256(a.api_secret, f"GET/realtime{exp}")]}
        return {}

    # ---- 余额 ----
    async def fetch_balances(self) -> list[Balance]:
        ex = self.acc.exchange
        if ex == "okx":
            r = await self._get("/api/v5/account/balance")
            return parse_okx_balances(r)
        if ex == "binance":
            r = await self._get("/api/v3/account")
            return parse_binance_balances(r)
        if ex == "bitget":
            return parse_bitget_balances(await self._get(
                "/api/v2/mix/account/accounts", {"productType": self.bitget_product}))
        r = await self._get("/v5/account/wallet-balance", {"accountType": "UNIFIED"})
        return parse_bybit_balances(r)

    async def fetch_positions(self) -> list[Position]:
        ex = self.acc.exchange
        if ex == "okx":
            return parse_okx_positions(await self._get("/api/v5/account/positions"))
        if ex == "binance":
            return parse_binance_positions(
                await self._get("/fapi/v2/positionRisk", base=self.futures_base))
        if ex == "bitget":
            return parse_bitget_positions(await self._get(
                "/api/v2/mix/position/all-position",
                {"productType": self.bitget_product, "marginCoin": "SUSDT" if self.acc.testnet else "USDT"}))
        return parse_bybit_positions(await self._get(
            "/v5/position/list", {"category": "linear", "settleCoin": "USDT"}))

    async def fetch_open_orders(self) -> list[OpenOrder]:
        ex = self.acc.exchange
        if ex == "okx":
            return parse_okx_orders(await self._get("/api/v5/trade/orders-pending"))
        if ex == "binance":
            return parse_binance_orders(await self._get("/api/v3/openOrders"))
        if ex == "bitget":
            return parse_bitget_orders(await self._get(
                "/api/v2/mix/order/orders-pending", {"productType": self.bitget_product}))
        return parse_bybit_orders(await self._get(
            "/v5/order/realtime", {"category": "linear", "settleCoin": "USDT"}))

    async def fetch_fills(self) -> list[Fill]:
        """最近成交记录。Binance 接口必须按交易对查询，这里不支持，返回空。"""
        ex = self.acc.exchange
        if ex == "okx":
            return parse_okx_fills(await self._get("/api/v5/trade/fills"))
        if ex == "bitget":
            return parse_bitget_fills(await self._get(
                "/api/v2/mix/order/fills", {"productType": self.bitget_product}))
        if ex == "bybit":
            return parse_bybit_fills(await self._get(
                "/v5/execution/list", {"category": "linear"}))
        return []


def parse_okx_fills(r) -> list[Fill]:
    return [Fill(d.get("instId", ""), d.get("side", ""), _f(d.get("fillPx")), _f(d.get("fillSz")),
                 abs(_f(d.get("fee"))), int(_f(d.get("ts"))))
            for d in (r or {}).get("data", [])]


def parse_bybit_fills(r) -> list[Fill]:
    lst = ((r or {}).get("result") or {}).get("list", [])
    return [Fill(d.get("symbol", ""), str(d.get("side", "")).lower(), _f(d.get("execPrice")),
                 _f(d.get("execQty")), abs(_f(d.get("execFee"))), int(_f(d.get("execTime"))))
            for d in lst]


# ---- 解析（纯函数，便于单测）----
def parse_okx_balances(r) -> list[Balance]:
    out = []
    for d in (r.get("data") or [{}])[0].get("details", []):
        out.append(Balance(d["ccy"], _f(d.get("availBal")), _f(d.get("frozenBal")),
                           _f(d["eqUsd"]) if d.get("eqUsd") not in (None, "") else None))
    return [b for b in out if b.total > 0]


def parse_binance_balances(r) -> list[Balance]:
    out = [Balance(b["asset"], _f(b["free"]), _f(b["locked"])) for b in r.get("balances", [])]
    return [b for b in out if b.total > 0]


def parse_bybit_balances(r) -> list[Balance]:
    out = []
    for acct in (r.get("result") or {}).get("list", []):
        for c in acct.get("coin", []):
            wb, lk = _f(c.get("walletBalance")), _f(c.get("locked"))
            out.append(Balance(c["coin"], wb - lk, lk,
                               _f(c["usdValue"]) if c.get("usdValue") not in (None, "") else None))
    return [b for b in out if b.total > 0]


def parse_okx_positions(r) -> list[Position]:
    out = []
    for d in r.get("data", []):
        n = _f(d.get("pos"))
        if not n:
            continue
        side = d.get("posSide")
        if side not in ("long", "short"):
            side = "long" if n > 0 else "short"
        out.append(Position(d["instId"], side, abs(n), _f(d.get("avgPx")),
                            _f(d.get("upl")), _f(d.get("lever")),
                            _f(d.get("markPx")), _f(d.get("margin") or d.get("imr")), _f(d.get("liqPx"))))
    return out


def parse_binance_positions(r) -> list[Position]:
    out = []
    for d in r if isinstance(r, list) else []:
        n = _f(d.get("positionAmt"))
        if n:
            out.append(Position(d["symbol"], "long" if n > 0 else "short", abs(n),
                                _f(d.get("entryPrice")), _f(d.get("unRealizedProfit")),
                                _f(d.get("leverage")), _f(d.get("markPrice")),
                                _f(d.get("isolatedMargin")), _f(d.get("liquidationPrice"))))
    return out


def parse_bybit_positions(r) -> list[Position]:
    out = []
    for d in (r.get("result") or {}).get("list", []):
        n = _f(d.get("size"))
        if n:
            out.append(Position(d["symbol"], "long" if d.get("side") == "Buy" else "short", n,
                                _f(d.get("avgPrice")), _f(d.get("unrealisedPnl")),
                                _f(d.get("leverage")), _f(d.get("markPrice")),
                                _f(d.get("positionIM")), _f(d.get("liqPrice"))))
    return out


def parse_okx_orders(r) -> list[OpenOrder]:
    return [OpenOrder(d["instId"], d["ordId"], d["side"], d.get("ordType", ""), _f(d.get("px")),
                      _f(d.get("sz")), _f(d.get("accFillSz")), d.get("state", ""))
            for d in r.get("data", [])]


def parse_binance_orders(r) -> list[OpenOrder]:
    return [OpenOrder(d["symbol"], str(d["orderId"]), d["side"].lower(), d.get("type", "").lower(),
                      _f(d.get("price")), _f(d.get("origQty")), _f(d.get("executedQty")),
                      d.get("status", "")) for d in (r if isinstance(r, list) else [])]


def parse_bybit_orders(r) -> list[OpenOrder]:
    return [OpenOrder(d["symbol"], d["orderId"], d["side"].lower(), d.get("orderType", "").lower(),
                      _f(d.get("price")), _f(d.get("qty")), _f(d.get("cumExecQty")),
                      d.get("orderStatus", "")) for d in (r.get("result") or {}).get("list", [])]


# ---- Bitget（v2 合约接口）----
def parse_bitget_balances(r) -> list[Balance]:
    out = [Balance(d.get("marginCoin", ""), _f(d.get("available")),
                   max(_f(d.get("locked")), 0.0),
                   None) for d in (r or {}).get("data") or []]
    return [b for b in out if b.total > 0]


def parse_bitget_positions(r) -> list[Position]:
    out = []
    for d in (r or {}).get("data") or []:
        n = _f(d.get("total"))
        if n:
            out.append(Position(d.get("symbol", ""), d.get("holdSide", "long"), n,
                                _f(d.get("openPriceAvg")), _f(d.get("unrealizedPL")),
                                _f(d.get("leverage")), _f(d.get("markPrice")),
                                _f(d.get("marginSize")), _f(d.get("liquidationPrice"))))
    return out


def parse_bitget_orders(r) -> list[OpenOrder]:
    lst = ((r or {}).get("data") or {}).get("entrustedList") or []
    return [OpenOrder(d.get("symbol", ""), str(d.get("orderId", "")), d.get("side", ""),
                      d.get("orderType", ""), _f(d.get("price")), _f(d.get("size")),
                      _f(d.get("baseVolume")), d.get("status", "")) for d in lst]


def parse_bitget_fills(r) -> list[Fill]:
    lst = ((r or {}).get("data") or {}).get("fillList") or []
    return [Fill(d.get("symbol", ""), d.get("side", ""), _f(d.get("price")),
                 _f(d.get("baseVolume")), abs(_f(d.get("fee"))) if "fee" in d else 0.0,
                 int(_f(d.get("cTime")))) for d in lst]


# ---- F19a：资金账户 / 流水（只读）----
@dataclass(slots=True)
class LedgerEntry:
    ts: float          # 秒
    account: str       # trading / funding
    asset: str
    type: str
    amount: float
    balance: float


def parse_okx_funding_balances(r) -> list[Balance]:
    out = [Balance(d["ccy"], _f(d.get("availBal")), _f(d.get("frozenBal"))) for d in r.get("data") or []]
    return [b for b in out if b.total > 0]


def parse_okx_bills(r) -> list[LedgerEntry]:
    return [LedgerEntry(_f(d.get("ts")) / 1000, "trading", d.get("ccy", ""), str(d.get("type", "")),
                        _f(d.get("balChg")), _f(d.get("bal"))) for d in r.get("data") or []]


def parse_bybit_ledger(r) -> list[LedgerEntry]:
    return [LedgerEntry(_f(d.get("transactionTime")) / 1000, "trading", d.get("currency", ""),
                        str(d.get("type", "")), _f(d.get("change")), _f(d.get("cashBalance")))
            for d in (r.get("result") or {}).get("list", [])]


async def _fetch_funding_balances(self) -> list[Balance]:
    """资金账户余额；交易所无此账户返回空。"""
    if self.acc.exchange == "okx":
        return parse_okx_funding_balances(await self._get("/api/v5/asset/balances"))
    return []


async def _fetch_ledger(self) -> list[LedgerEntry]:
    if self.acc.exchange == "okx":
        return parse_okx_bills(await self._get("/api/v5/account/bills", {"limit": "100"}))
    if self.acc.exchange == "bybit":
        return parse_bybit_ledger(await self._get(
            "/v5/account/transaction-log", {"accountType": "UNIFIED", "limit": "50"}))
    return []


PrivateClient.fetch_funding_balances = _fetch_funding_balances
PrivateClient.fetch_ledger = _fetch_ledger
