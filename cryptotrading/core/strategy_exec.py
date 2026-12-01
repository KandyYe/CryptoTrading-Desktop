# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F23e：策略自动执行核心（纯逻辑，下单/查仓/通知通过回调注入，便于测试）。

规则与回测一致：已收盘 K 线信号 -> 目标仓位(最后一个非零信号)，1x 逐仓，开/平/反手用市价单。
安全：默认模拟盘；实盘必须 live_confirmed=True；首次只建立基线不下单；重启按交易所实际持仓对账。
"""
from __future__ import annotations
from ..i18n import tr

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from .. import strategies as st
from ..config import config_dir
from .orders import OrderRequest, validate
from .strategy_signals import candles_to_df


@dataclass
class ExecItem:
    account_id: str
    exchange: str
    symbol: str            # 交易所原生合约名
    strategy: str
    period: str = "4h"
    capital: float = 100.0  # 单次投入保证金(USDT)
    leverage: int = 1
    margin_mode: str = "isolated"
    testnet: bool = True
    live_confirmed: bool = False
    stop_loss_pct: float = 0.0   # 0=不设
    enabled: bool = True
    pos: int = 0                 # 本地记录持仓 +1/-1/0
    last_ts: int = 0             # 已处理的最后收盘K线时间
    baseline: bool = False
    base_sig: int = 9            # 基线时已存在的信号方向（9=已失效），同向不追单
    status: str = "running"      # running / paused / stopped
    started_at: float = 0.0
    realized: float = 0.0        # 已实现盈亏(USDT)
    entry: float = 0.0           # 当前持仓均价
    held_qty: float = 0.0
    last_price: float = 0.0
    last_signal_ts: int = 0
    last_bar: int = 0            # 已调度的收盘K线序号

    @property
    def key(self) -> str:
        return f"{self.account_id}|{self.symbol}|{self.strategy}|{self.period}"

    @property
    def bot_id(self) -> str:
        import re
        return re.sub(r"[^A-Za-z0-9_.-]+", "_", self.key)

    @property
    def floating(self) -> float:
        if not self.pos or not self.entry or not self.last_price:
            return 0.0
        return (self.last_price - self.entry) * self.held_qty * self.pos


class ExecStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else Path(config_dir()) / "strategy_exec.json"
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        fields = ExecItem.__dataclass_fields__
        self.items = [ExecItem(**{k: v for k, v in i.items() if k in fields}) for i in d.get("items", [])]

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"items": [asdict(i) for i in self.items]}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        tmp.replace(self.path)

    def add(self, item: ExecItem) -> bool:
        if any(i.key == item.key for i in self.items):
            return False
        self.items.append(item)
        self.save()
        return True

    def remove(self, key: str):
        self.items = [i for i in self.items if i.key != key]
        self.save()


def check_item(item: ExecItem) -> str | None:
    if not item.testnet and not item.live_confirmed:
        return tr("实盘账户需先完成风险确认")
    if item.capital <= 0:
        return tr("资金必须大于 0")
    if not 1 <= item.leverage <= 125:
        return tr("杠杆范围 1-125")
    return None


def plan_orders(item: ExecItem, cur: int, target: int, price: float, held_qty: float) -> list[OrderRequest]:
    """由当前持仓 cur 到目标 target 的订单序列（先平后开）。"""
    out: list[OrderRequest] = []
    if cur == target:
        return out
    if cur != 0 and held_qty > 0:
        out.append(OrderRequest(item.symbol, "sell" if cur > 0 else "buy", "market", held_qty,
                                leverage=item.leverage, margin_mode=item.margin_mode, reduce_only=True))
    if target != 0 and price > 0:
        qty = item.capital * item.leverage / price
        sl = 0.0
        if item.stop_loss_pct > 0:
            sl = price * (1 - item.stop_loss_pct / 100) if target > 0 else price * (1 + item.stop_loss_pct / 100)
        out.append(OrderRequest(item.symbol, "buy" if target > 0 else "sell", "market", qty, price=price,
                                leverage=item.leverage, margin_mode=item.margin_mode, stop_loss=sl))
    return out


def step(item: ExecItem, candles: list, get_position: Callable[[ExecItem], tuple[int, float]],
         place: Callable[[ExecItem, OrderRequest], None], notify: Callable[[str, str], None] | None = None) -> str:
    """处理一个执行项；返回状态文案。candles 须已剔除未收盘 K 线。"""
    err = check_item(item)
    if err:
        return err
    if not item.enabled or len(candles) < 2:
        return tr("未启用或数据不足")
    try:
        real_pos, qty = get_position(item)
    except Exception as e:  # 查仓失败不下单
        if notify:
            notify(tr('策略执行异常：{v0}', v0=item.strategy), tr('{v0} 查询持仓失败：{v1}', v0=item.symbol, v1=e))
        return tr('查仓失败：{v0}', v0=e)
    if real_pos != item.pos:   # 重启/手动操作对账：以交易所为准
        item.pos = real_pos
    sig = np.nan_to_num(np.asarray(st.compute_signal(item.strategy, candles_to_df(candles)), float))
    nz = np.nonzero(sig)[0]
    target = int(np.sign(sig[nz[-1]])) if len(nz) else 0
    last_ts = candles[-1].ts
    if not item.baseline:      # 首次只建基线，等待下一次信号变化
        item.baseline, item.last_ts, item.base_sig = True, last_ts, target
        return tr("已建立基线")
    if target != item.base_sig:
        item.base_sig = 9
    if last_ts <= item.last_ts or target == 0 or target == item.pos or target == item.base_sig:
        item.last_ts = max(item.last_ts, last_ts)
        return tr("无新信号")
    try:
        for r in plan_orders(item, item.pos, target, candles[-1].close, qty):
            bad = validate(r)
            if bad:
                raise ValueError(bad)
            place(item, r)
    except Exception as e:
        if notify:
            notify(tr('策略执行异常：{v0}', v0=item.strategy), tr('{v0} 下单失败：{v1}', v0=item.symbol, v1=e))
        return tr('下单失败：{v0}', v0=e)
    old, item.pos, item.last_ts = item.pos, target, last_ts
    if notify:
        notify(tr('策略执行：{v0}', v0=item.strategy), tr('{v0} {v1} {v2}→{v3}，价格 {v4}', v0=item.symbol, v1='模拟盘' if item.testnet else '实盘', v2=old, v3=target, v4=candles[-1].close))
    return tr("已执行")
