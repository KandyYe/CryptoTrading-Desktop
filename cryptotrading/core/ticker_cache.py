# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""行情快照缓存（F17m）：每次成功拉到 tickers 后按 交易所+市场 写入
CRYPTOTRADING_HOME/tickers_cache/<exchange>_<market>.json（含毫秒时间戳），
打开市场页/自选页时先显示缓存，再后台更新。"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, fields
from pathlib import Path

from ..config import config_dir
from .models import Ticker

_FIELDS = {f.name for f in fields(Ticker)}


class TickerCache:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else config_dir() / "tickers_cache"

    def path(self, exchange: str, market: str = "spot") -> Path:
        return self.root / f"{exchange.lower()}_{market}.json"

    def save(self, exchange: str, market: str, tickers: list[Ticker], ts: int | None = None) -> int:
        ts = int(ts if ts is not None else time.time() * 1000)
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            p = self.path(exchange, market)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps({"ts": ts, "tickers": [asdict(t) for t in tickers]},
                                      ensure_ascii=False), encoding="utf-8")
            tmp.replace(p)   # 原子替换，避免半写文件
        except OSError:
            pass
        return ts

    def load(self, exchange: str, market: str = "spot") -> tuple[list[Ticker], int] | None:
        try:
            d = json.loads(self.path(exchange, market).read_text(encoding="utf-8"))
            ts = int(d["ts"])
            rows = [Ticker(**{k: v for k, v in x.items() if k in _FIELDS}) for x in d["tickers"]]
        except Exception:
            return None
        return rows, ts
