# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""自选列表：本地 JSON 持久化（CRYPTOTRADING_HOME/watchlist.json）。

F17k：全应用共用一个自选来源。
- 键格式统一为 ``交易所:BASE/QUOTE``（现货）或 ``交易所:BASE/QUOTE@swap``（U本位合约），
  交易所小写；OKX 合约行情里的 ``BTC/USDT/SWAP``、``BTC-USDT`` 等写法都会归一化。
- ``shared_watchlist()`` 返回全局唯一实例；任何地方 toggle/add/remove 后发出 ``changed`` 信号，
  看盘页星标、交易对弹框、市场页、自选页都订阅它刷新。
"""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from ..config import config_dir

MARKETS = ("spot", "swap")


def normalize_symbol(symbol: str, market: str = "spot") -> tuple[str, str]:
    """返回 (BASE/QUOTE, market)。``BTC-USDT-SWAP`` / ``BTC/USDT/SWAP`` 视为合约。"""
    s = str(symbol).strip().upper().replace("-", "/").replace("_", "/")
    if s.endswith("/SWAP"):
        s, market = s[: -len("/SWAP")], "swap"
    market = market if market in MARKETS else "spot"
    return s, market


class Watchlist(QObject):
    changed = Signal()

    def __init__(self, path=None, parent=None):
        super().__init__(parent)
        self.path = Path(path) if path else config_dir() / "watchlist.json"
        self._items: list[str] = []
        self.load()

    # ---- 键 ----
    @staticmethod
    def key(exchange: str, symbol: str, market: str = "spot") -> str:
        sym, mk = normalize_symbol(symbol, market)
        k = f"{str(exchange).strip().lower()}:{sym}"
        return k + "@swap" if mk == "swap" else k

    @staticmethod
    def parse(key: str) -> tuple[str, str, str]:
        """键 -> (exchange, BASE/QUOTE, market)。兼容旧格式。"""
        ex, _, rest = str(key).partition(":")
        market = "spot"
        if rest.endswith("@swap"):
            rest, market = rest[: -len("@swap")], "swap"
        sym, market = normalize_symbol(rest, market)
        return ex.strip().lower(), sym, market

    @classmethod
    def canon(cls, key: str) -> str:
        return cls.key(*cls.parse(key))

    # ---- 持久化 ----
    def _read(self) -> list[str]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return []
        out: list[str] = []
        for x in data if isinstance(data, list) else []:
            k = self.canon(str(x))
            if ":" in k and k not in out:
                out.append(k)
        return out

    def load(self):
        new = self._read()
        if new != self._items:
            self._items = new
            self.changed.emit()

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._items, ensure_ascii=False), encoding="utf-8")

    # ---- 查询 ----
    def __contains__(self, key: str) -> bool:
        return self.canon(key) in self._items

    def has(self, exchange: str, symbol: str, market: str = "spot") -> bool:
        return self.key(exchange, symbol, market) in self._items

    def items(self) -> list[str]:
        return list(self._items)

    def entries(self) -> list[tuple[str, str, str]]:
        return [self.parse(k) for k in self._items]

    # ---- 修改（都会发 changed） ----
    def _commit(self, items: list[str]):
        if items != self._items:
            self._items = items
            self.save()
            self.changed.emit()

    def toggle(self, key: str) -> bool:
        """切换，返回切换后是否在自选中。先读盘再改，避免覆盖其他实例的修改。"""
        k = self.canon(key)
        items = self._read() if self.path.exists() else list(self._items)
        if k in items:
            items.remove(k)
            on = False
        else:
            items.append(k)
            on = True
        self._commit(items)
        return on

    def set(self, key: str, on: bool) -> bool:
        if (self.canon(key) in self._items) != on:
            self.toggle(key)
        return on

    def add(self, key: str) -> bool:
        return self.set(key, True)

    def remove(self, key: str) -> bool:
        return self.set(key, False)


_shared: Watchlist | None = None


def shared_watchlist() -> Watchlist:
    """全局唯一的自选存储（CRYPTOTRADING_HOME 变化时重建，便于测试）。"""
    global _shared
    path = config_dir() / "watchlist.json"
    if _shared is None or _shared.path != path:
        _shared = Watchlist(path)
    return _shared
