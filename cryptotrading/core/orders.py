# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""下单请求模型与三所下单参数构造（纯函数，便于测试）。"""
from __future__ import annotations
from ..i18n import tr

import json
from dataclasses import dataclass


@dataclass
class OrderRequest:
    symbol: str                 # 交易所原生交易对，如 OKX: BTC-USDT-SWAP, Binance/Bybit: BTCUSDT
    side: str                   # buy / sell
    type: str = "limit"         # limit / market
    qty: float = 0.0
    price: float = 0.0
    leverage: int = 1
    margin_mode: str = "cross"  # cross / isolated
    take_profit: float = 0.0    # 0 = 不设置
    stop_loss: float = 0.0
    reduce_only: bool = False


def validate(req: OrderRequest) -> str | None:
    """返回错误文案，None 表示通过。"""
    if req.side not in ("buy", "sell"):
        return tr("方向必须为买入或卖出")
    if req.type not in ("limit", "market"):
        return tr("订单类型必须为限价或市价")
    if req.qty <= 0:
        return tr("数量必须大于 0")
    if req.type == "limit" and req.price <= 0:
        return tr("限价单必须填写价格")
    if not 1 <= req.leverage <= 125:
        return tr("杠杆范围 1-125")
    ref = req.price
    if req.take_profit and ref:
        if (req.side == "buy" and req.take_profit <= ref) or (req.side == "sell" and req.take_profit >= ref):
            return tr("止盈价方向不正确")
    if req.stop_loss and ref:
        if (req.side == "buy" and req.stop_loss >= ref) or (req.side == "sell" and req.stop_loss <= ref):
            return tr("止损价方向不正确")
    return None


def _n(x: float) -> str:
    return f"{x:.10f}".rstrip("0").rstrip(".")


def build_order(exchange: str, r: OrderRequest) -> dict:
    """返回 {path, method, params, body, base_kind}；body 为 JSON 字符串（OKX/Bybit），Binance 用 params。"""
    if exchange == "okx":
        b = {"instId": r.symbol, "tdMode": r.margin_mode, "side": r.side,
             "ordType": r.type, "sz": _n(r.qty)}
        if r.type == "limit":
            b["px"] = _n(r.price)
        if r.reduce_only:
            b["reduceOnly"] = True
        algo = {}
        if r.take_profit:
            algo.update(tpTriggerPx=_n(r.take_profit), tpOrdPx="-1")
        if r.stop_loss:
            algo.update(slTriggerPx=_n(r.stop_loss), slOrdPx="-1")
        if algo:
            b["attachAlgoOrds"] = [algo]
        return {"path": "/api/v5/trade/order", "params": {}, "body": json.dumps(b), "base_kind": "spot"}
    if exchange == "binance":
        p = {"symbol": r.symbol, "side": r.side.upper(), "type": r.type.upper(), "quantity": _n(r.qty)}
        if r.type == "limit":
            p.update(price=_n(r.price), timeInForce="GTC")
        return {"path": "/api/v3/order", "params": p, "body": "", "base_kind": "spot"}
    if exchange == "bybit":
        b = {"category": "linear", "symbol": r.symbol, "side": r.side.capitalize(),
             "orderType": r.type.capitalize(), "qty": _n(r.qty)}
        if r.type == "limit":
            b.update(price=_n(r.price), timeInForce="GTC")
        if r.take_profit:
            b["takeProfit"] = _n(r.take_profit)
        if r.stop_loss:
            b["stopLoss"] = _n(r.stop_loss)
        if r.reduce_only:
            b["reduceOnly"] = True
        return {"path": "/v5/order/create", "params": {}, "body": json.dumps(b), "base_kind": "spot"}
    if exchange == "bitget":
        b = {"symbol": r.symbol, "marginMode": "crossed" if r.margin_mode == "cross" else "isolated",
             "marginCoin": "SUSDT" if r.symbol.startswith("S") else "USDT",
             "size": _n(r.qty), "side": r.side, "orderType": r.type,
             "tradeSide": "close" if r.reduce_only else "open"}
        if r.type == "limit":
            b.update(price=_n(r.price), force="gtc")
        if r.take_profit:
            b["presetStopSurplusPrice"] = _n(r.take_profit)
        if r.stop_loss:
            b["presetStopLossPrice"] = _n(r.stop_loss)
        return {"path": "/api/v2/mix/order/place-order", "params": {}, "body": json.dumps(b), "base_kind": "spot"}
    raise ValueError(exchange)


def build_leverage(exchange: str, symbol: str, leverage: int, margin_mode: str) -> dict | None:
    if exchange == "okx":
        return {"path": "/api/v5/account/set-leverage", "params": {},
                "body": json.dumps({"instId": symbol, "lever": str(leverage), "mgnMode": margin_mode})}
    if exchange == "bitget":
        coin = "SUSDT" if symbol.startswith("S") else "USDT"
        return {"path": "/api/v2/mix/account/set-leverage", "params": {},
                "body": json.dumps({"symbol": symbol, "productType": "SUSDT-FUTURES" if coin == "SUSDT" else "USDT-FUTURES",
                                    "marginCoin": coin, "leverage": str(leverage)})}
    if exchange == "bybit":
        return {"path": "/v5/position/set-leverage", "params": {},
                "body": json.dumps({"category": "linear", "symbol": symbol,
                                    "buyLeverage": str(leverage), "sellLeverage": str(leverage)})}
    return None


def summarize(exchange: str, acc_name: str, testnet: bool, r: OrderRequest) -> str:
    env = tr("测试网") if testnet else tr("⚠实盘")
    side = tr("买入") if r.side == "buy" else tr("卖出")
    t = tr("市价") if r.type == "market" else tr('限价 {v0}', v0=_n(r.price))
    s = tr('[{v0}] {v1}/{v2}\n{v3} {v4} {v5} 数量 {v6}\n杠杆 {v7}x {v8}', v0=env, v1=exchange, v2=acc_name, v3=side, v4=r.symbol, v5=t, v6=_n(r.qty), v7=r.leverage, v8=r.margin_mode)
    if r.take_profit:
        s += tr('\n止盈 {v0}', v0=_n(r.take_profit))
    if r.stop_loss:
        s += tr('\n止损 {v0}', v0=_n(r.stop_loss))
    return s
