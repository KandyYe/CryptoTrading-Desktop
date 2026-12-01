# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""SQLite K线缓存（CRYPTOTRADING_HOME/candles.db）。"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from .models import Candle


def default_path() -> Path:
    from ..config.paths import resolve_home
    return resolve_home() / "candles.db"


class CandleCache:
    def __init__(self, path=None):
        self.db = sqlite3.connect(str(path or default_path()))
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS candles(ex TEXT, sym TEXT, per TEXT, ts INTEGER,"
            "o REAL, h REAL, l REAL, c REAL, v REAL, PRIMARY KEY(ex,sym,per,ts))")
        self.db.commit()

    def save(self, ex: str, sym: str, per: str, candles: list[Candle]):
        rows = [(ex, sym, per, c.ts, c.open, c.high, c.low, c.close, c.volume)
                for c in candles if c.confirmed]
        self.db.executemany("INSERT OR REPLACE INTO candles VALUES(?,?,?,?,?,?,?,?,?)", rows)
        self.db.commit()

    def load(self, ex: str, sym: str, per: str, limit: int = 300,
             before: int | None = None) -> list[Candle]:
        """取最近 limit 根（可指定 before：只取 ts<before），按时间升序返回。"""
        q = "SELECT ts,o,h,l,c,v FROM candles WHERE ex=? AND sym=? AND per=?"
        args: list = [ex, sym, per]
        if before is not None:
            q += " AND ts<?"
            args.append(before)
        q += " ORDER BY ts DESC LIMIT ?"
        args.append(limit)
        rows = self.db.execute(q, args).fetchall()
        return [Candle(*r) for r in reversed(rows)]

    def close(self):
        self.db.close()
