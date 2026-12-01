# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""交易对列表缓存（F17v）：按 交易所+市场 缓存 instruments 元数据到
<数据目录>/symbols_cache/<交易所>_<市场>.json（带毫秒时间戳，原子写入）。
与 F17m 的行情快照缓存（ticker_cache）区分，二者共用原子写入工具 atomic_write_json。"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, fields
from pathlib import Path

from ..config import config_dir
from .models import Symbol

_FIELDS = {f.name for f in fields(Symbol)}
STALE_MS = 24 * 3600 * 1000


def atomic_write_json(p: Path, obj) -> bool:
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
        return True
    except OSError:
        return False


class SymbolCache:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else config_dir() / "symbols_cache"

    def path(self, exchange: str, market: str = "spot") -> Path:
        return self.root / f"{exchange.lower()}_{market}.json"

    def save(self, exchange: str, market: str, symbols: list[Symbol], ts: int | None = None) -> int:
        ts = int(ts if ts is not None else time.time() * 1000)
        atomic_write_json(self.path(exchange, market), {"ts": ts, "symbols": [asdict(s) for s in symbols]})
        return ts

    def load(self, exchange: str, market: str = "spot") -> tuple[list[Symbol], int] | None:
        try:
            d = json.loads(self.path(exchange, market).read_text(encoding="utf-8"))
            return [Symbol(**{k: v for k, v in x.items() if k in _FIELDS}) for x in d["symbols"]], int(d["ts"])
        except Exception:
            return None

    @staticmethod
    def is_stale(ts: int, now_ms: int | None = None) -> bool:
        return (now_ms if now_ms is not None else time.time() * 1000) - ts > STALE_MS


def symbols_differ(a: list[Symbol], b: list[Symbol]) -> bool:
    """交易对集合是否有差异（只比较 inst_id 集合）。"""
    return {s.inst_id for s in a} != {s.inst_id for s in b}


async def cached_symbols(adapter, market: str, cache: SymbolCache | None = None, on_cached=None, on_update=None):
    """缓存优先：有缓存立即回调 on_cached；随后后台拉取，有差异才写缓存并回调 on_update。返回最新列表。"""
    cache = cache or SymbolCache()
    hit = cache.load(adapter.name if hasattr(adapter, "name") else "", market)
    cached = hit[0] if hit else None
    if cached and on_cached:
        on_cached(cached)
    fresh = await adapter.fetch_symbols(market)
    if cached is None or symbols_differ(cached, fresh):
        cache.save(adapter.name, market, fresh)
        if on_update:
            on_update(fresh)
    elif hit and cache.is_stale(hit[1]):
        cache.save(adapter.name, market, fresh)
    return fresh
