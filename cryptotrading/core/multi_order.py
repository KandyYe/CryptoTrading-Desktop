# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""一键多账户下单：账户组、数量分配、并发执行与汇总、一键撤单/平仓。"""
from __future__ import annotations
from ..i18n import tr

import asyncio
import json
from dataclasses import dataclass, replace

from ..config import config_dir
from .orders import OrderRequest, validate


class GroupStore:
    """账户组：名称 -> 账户 id 列表，存本地 groups.json（不含密钥）。"""

    def __init__(self, path=None):
        self.path = path or config_dir() / "groups.json"
        self.groups: dict[str, list[str]] = {}
        try:
            self.groups = json.loads(self.path.read_text("utf-8"))
        except Exception:
            self.groups = {}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.groups, ensure_ascii=False, indent=1), "utf-8")

    def set(self, name: str, ids: list[str]):
        self.groups[name] = list(ids)
        self.save()

    def remove(self, name: str):
        self.groups.pop(name, None)
        self.save()


def allocate(total_qty: float, weights: list[float], mode: str = "ratio") -> list[float]:
    """mode=ratio：total_qty 按权重比例拆分；mode=fixed：每个账户都下 total_qty。"""
    n = len(weights)
    if n == 0:
        return []
    if mode == "fixed":
        return [total_qty] * n
    s = sum(weights)
    if s <= 0:
        raise ValueError(tr("权重之和必须大于 0"))
    return [round(total_qty * w / s, 8) for w in weights]


@dataclass
class OrderResult:
    account: str
    ok: bool
    detail: str


def summarize_results(results: list[OrderResult]) -> str:
    ok = sum(r.ok for r in results)
    lines = [tr('成功 {v0} / 失败 {v1}', v0=ok, v1=len(results) - ok)]
    lines += [f"{'✓' if r.ok else '✗'} {r.account}: {r.detail[:80]}" for r in results]
    return "\n".join(lines)


async def _run(accounts, fn, client_factory) -> list[OrderResult]:
    async def one(acc):
        label = f"{acc.exchange}·{acc.name}"
        try:
            r = await fn(client_factory(acc))
            return OrderResult(label, True, str(r))
        except Exception as e:  # noqa: BLE001
            return OrderResult(label, False, str(e))
    return list(await asyncio.gather(*(one(a) for a in accounts)))


async def place_group(accounts, req: OrderRequest, qtys: list[float], client_factory) -> list[OrderResult]:
    """并发下单；每个账户的数量不同。参数不合法的账户直接记为失败，不影响其他账户。"""
    pairs = list(zip(accounts, qtys))
    results: dict[str, OrderResult] = {}
    valid = []
    for acc, q in pairs:
        r = replace(req, qty=q)
        err = validate(r)
        if err:
            results[acc.id] = OrderResult(f"{acc.exchange}·{acc.name}", False, err)
        else:
            valid.append((acc, r))
    reqs = {a.id: r for a, r in valid}
    out = await _run([a for a, _ in valid], lambda c: c.place_order(reqs[c.acc.id]), client_factory)
    for (a, _), res in zip(valid, out):
        results[a.id] = res
    return [results[a.id] for a, _ in pairs]


async def cancel_all(accounts, client_factory) -> list[OrderResult]:
    return await _run(accounts, lambda c: c.cancel_all_orders(), client_factory)


async def close_all(accounts, client_factory) -> list[OrderResult]:
    return await _run(accounts, lambda c: c.close_all_positions(), client_factory)
