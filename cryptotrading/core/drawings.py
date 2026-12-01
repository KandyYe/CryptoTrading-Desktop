# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""画线工具数据：趋势线/水平线/斐波那契回撤，按 (交易所, 交易对) 本地 JSON 持久化。锚点用 (时间戳ms, 价格)。"""
from __future__ import annotations
from ..i18n import tr

import bisect
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

KINDS = ("trend", "hline", "ray", "rect", "fib")
KIND_NAMES = {"trend": tr("趋势线"), "hline": tr("水平线"), "ray": tr("射线"), "rect": tr("矩形"), "fib": tr("斐波那契")}
SHORTCUTS = {"trend": "T", "hline": "H", "ray": "R", "rect": "B", "fib": "F"}
POINTS_NEEDED = {"trend": 2, "hline": 1, "ray": 2, "rect": 2, "fib": 2}
FIB_LEVELS = (0.0, 0.236, 0.382, 0.5, 0.618, 0.786, 1.0)


@dataclass
class Drawing:
    kind: str
    points: list[tuple[int, float]] = field(default_factory=list)


def fib_prices(p1: float, p2: float) -> list[tuple[float, float]]:
    """斐波那契回撤：0 在终点 p2，1 在起点 p1。返回 [(比例, 价格)]。"""
    return [(r, p2 - (p2 - p1) * r) for r in FIB_LEVELS]


def ts_to_x(timestamps: list[int], ts: int, period_ms: int) -> float:
    """时间戳 → K线序号（浮点）；超出范围按周期外推。timestamps 升序。"""
    if not timestamps:
        return 0.0
    i = bisect.bisect_left(timestamps, ts)
    if i < len(timestamps) and timestamps[i] == ts:
        return float(i)
    if i == 0:
        return (ts - timestamps[0]) / period_ms
    if i >= len(timestamps):
        return len(timestamps) - 1 + (ts - timestamps[-1]) / period_ms
    a, b = timestamps[i - 1], timestamps[i]
    return (i - 1) + (ts - a) / (b - a)


def x_to_ts(timestamps: list[int], x: float, period_ms: int) -> int:
    if not timestamps:
        return 0
    n = len(timestamps)
    if x <= 0:
        return int(timestamps[0] + x * period_ms)
    if x >= n - 1:
        return int(timestamps[-1] + (x - (n - 1)) * period_ms)
    i = int(x)
    return int(timestamps[i] + (x - i) * (timestamps[i + 1] - timestamps[i]))


class DrawingStore:
    def __init__(self, path: str | Path | None = None):
        if path:
            self.path = Path(path)
        else:
            from ..config.paths import resolve_home
            self.path = resolve_home() / "drawings.json"
        self._data: dict[str, list[dict]] = {}
        try:
            self._data = json.loads(self.path.read_text("utf-8"))
        except Exception:
            self._data = {}

    @staticmethod
    def key(exchange: str, symbol: str) -> str:
        return f"{exchange}:{symbol}"

    def get(self, exchange: str, symbol: str) -> list[Drawing]:
        return [Drawing(d["kind"], [(int(t), float(p)) for t, p in d["points"]])
                for d in self._data.get(self.key(exchange, symbol), []) if d.get("kind") in KINDS]

    def set(self, exchange: str, symbol: str, items: list[Drawing]):
        self._data[self.key(exchange, symbol)] = [{"kind": d.kind, "points": [list(p) for p in d.points]} for d in items]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self._data, ensure_ascii=False), "utf-8")
        except OSError:
            pass
