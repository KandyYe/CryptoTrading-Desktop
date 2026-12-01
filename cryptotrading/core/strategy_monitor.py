# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F23c 策略监控提醒：币种×策略×周期，收盘计算，新信号按 K 线去重后经通知中心推送。"""
from __future__ import annotations
from ..i18n import tr

import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Callable

from ..config import config_dir
from .strategy_signals import SignalEngine, SignalEvent, kind_text, position_state


@dataclass
class MonitorItem:
    symbol: str
    strategy: str
    period: str = "4h"
    exchange: str = "okx"

    @property
    def key(self) -> str:
        return f"{self.exchange}|{self.symbol}|{self.strategy}|{self.period}"


class MonitorStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else Path(config_dir()) / "strategy_monitor.json"
        d = self._read()
        self.items: list[MonitorItem] = [MonitorItem(**i) for i in d.get("items", [])]
        self.last_ts: dict[str, int] = d.get("last_ts", {})

    def _read(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return {}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"items": [asdict(i) for i in self.items], "last_ts": self.last_ts},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def add(self, item: MonitorItem) -> bool:
        if any(i.key == item.key for i in self.items):
            return False
        self.items.append(item)
        self.save()
        return True

    def remove(self, key: str):
        self.items = [i for i in self.items if i.key != key]
        self.last_ts.pop(key, None)
        self.save()


@dataclass
class Found:
    item: MonitorItem
    event: SignalEvent
    holding: int = 0
    bars_ago: int = 0


def latest_event(engine: SignalEngine, item: MonitorItem, candles) -> Found | None:
    sig, events = engine.compute(item.strategy, candles)
    if not events:
        return None
    pos, ago = position_state(sig)
    return Found(item, events[-1], pos, ago)


def check_items(store: MonitorStore, get_candles: Callable[[MonitorItem], list],
                engine: SignalEngine | None = None, first_run_silent: bool = True) -> list[Found]:
    """返回需要推送的新信号（同一根 K 线只推一次）。首次监控的组合只记录基线，不推历史信号。"""
    engine = engine or SignalEngine()
    fresh: list[Found] = []
    for it in store.items:
        try:
            f = latest_event(engine, it, get_candles(it))
        except Exception:
            continue
        if not f:
            continue
        prev = store.last_ts.get(it.key)
        if prev is None and first_run_silent:
            store.last_ts[it.key] = f.event.ts
            continue
        if prev is None or f.event.ts > prev:
            store.last_ts[it.key] = f.event.ts
            fresh.append(f)
    store.save()
    return fresh


def scan_recent(symbols: list[str], strategies: list[str], get_candles: Callable[[str, str], list],
                period: str = "4h", engine: SignalEngine | None = None) -> list[Found]:
    """全策略扫描：币种×策略，列出各自最近一次信号，按信号新近程度排序（越新越前）。"""
    engine = engine or SignalEngine()
    out: list[Found] = []
    for sym in symbols:
        try:
            cs = get_candles(sym, period)
        except Exception:
            continue
        for s in strategies:
            f = latest_event(engine, MonitorItem(sym, s, period), cs)
            if f:
                out.append(f)
    out.sort(key=lambda f: -f.event.ts)
    return out


def format_alert(found: list[Found], names: dict[str, str] | None = None, limit: int = 8) -> tuple[str, str]:
    names = names or {}
    lines = []
    for f in found[:limit]:
        n = names.get(f.item.strategy, f.item.strategy)
        lines.append(tr('{v0} {v1} {v2}：{v3}（收盘价 {v4:g}，{v5}）', v0=f.item.symbol, v1=f.item.period, v2=n, v3=kind_text(f.event.kind), v4=f.event.price, v5=f.event.fill_note))
    if len(found) > limit:
        lines.append(tr('…等共 {v0} 条', v0=len(found)))
    return tr('策略信号 {v0} 条', v0=len(found)), "\n".join(lines)
