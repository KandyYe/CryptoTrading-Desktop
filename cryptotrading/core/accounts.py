# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""交易账户管理：API Key/Secret 用 Fernet 加密后存本地（CRYPTOTRADING_HOME），绝不入库。"""
from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass, field

from cryptography.fernet import Fernet

from ..config import config_dir


@dataclass
class Account:
    exchange: str
    name: str
    api_key: str = ""
    api_secret: str = ""
    passphrase: str = ""     # OKX 需要
    testnet: bool = True     # 默认测试网/模拟盘
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    status: str = ""         # ""未验证 / verified / failed
    perms: str = ""          # 读取,交易,提现
    status_msg: str = ""

    def masked(self) -> str:
        k = self.api_key
        return k[:4] + "****" + k[-4:] if len(k) > 8 else "****"


class AccountStore:
    SECRET_FIELDS = ("api_key", "api_secret", "passphrase")

    def __init__(self, path=None, key_path=None):
        d = config_dir()
        self.path = path or d / "accounts.enc.json"
        self.key_path = key_path or d / "accounts.key"
        self.accounts: list[Account] = []
        self._listeners: list = []
        self._fernet = Fernet(self._load_key())
        self.load()

    def _load_key(self) -> bytes:
        if self.key_path.exists():
            return self.key_path.read_bytes()
        key = Fernet.generate_key()
        self.key_path.parent.mkdir(parents=True, exist_ok=True)
        self.key_path.write_bytes(key)
        try:
            os.chmod(self.key_path, 0o600)
        except OSError:
            pass
        return key

    def _enc(self, s: str) -> str:
        return self._fernet.encrypt(s.encode()).decode() if s else ""

    def _dec(self, s: str) -> str:
        return self._fernet.decrypt(s.encode()).decode() if s else ""

    def load(self):
        self.accounts = []
        if not self.path.exists():
            return
        try:
            for d in json.loads(self.path.read_text("utf-8")):
                for f in self.SECRET_FIELDS:
                    d[f] = self._dec(d.get(f, ""))
                self.accounts.append(Account(**d))
        except Exception:
            self.accounts = []

    def save(self):
        out = []
        for a in self.accounts:
            d = dict(a.__dict__)
            for f in self.SECRET_FIELDS:
                d[f] = self._enc(d[f])
            out.append(d)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8")

    def subscribe(self, cb):
        """账户变化（增/删/改）时回调 cb()；全局共享，各页据此立即刷新。"""
        if cb not in self._listeners:
            self._listeners.append(cb)

    def _notify(self):
        for cb in list(self._listeners):
            try:
                cb()
            except RuntimeError:  # 对应 Qt 对象已销毁
                self._listeners.remove(cb)
            except Exception:  # noqa: BLE001
                pass

    def add(self, acc: Account) -> Account:
        self.accounts.append(acc)
        self.save()
        self._notify()
        return acc

    def remove(self, acc_id: str):
        self.accounts = [a for a in self.accounts if a.id != acc_id]
        self.save()
        self._notify()

    def update(self, acc: Account):
        for i, a in enumerate(self.accounts):
            if a.id == acc.id:
                self.accounts[i] = acc
        self.save()
        self._notify()

    def get(self, acc_id: str):
        return next((a for a in self.accounts if a.id == acc_id), None)

    def by_exchange(self, exchange: str) -> list[Account]:
        return [a for a in self.accounts if a.exchange == exchange]


_SHARED: dict = {}


def shared_store() -> AccountStore:
    """全局唯一 AccountStore（按存储路径区分，测试切换 CRYPTOTRADING_HOME 时自动换新）。"""
    key = str(config_dir() / "accounts.enc.json")
    if key not in _SHARED:
        _SHARED[key] = AccountStore()
    return _SHARED[key]
