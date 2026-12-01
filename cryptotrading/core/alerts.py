# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""价格预警：规则持久化（CRYPTOTRADING_HOME/alerts.json）与触发判断。"""
from __future__ import annotations
from ..i18n import tr

import json
import time
import uuid
from dataclasses import asdict, dataclass, field

from ..config import config_dir

ABOVE, BELOW = "above", "below"


@dataclass
class AlertRule:
    exchange: str
    symbol: str
    direction: str          # above：价格上穿/达到；below：下穿/跌至
    price: float
    repeat: bool = False    # False：触发一次后停用
    enabled: bool = True
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    last_triggered: int = 0

    def hit(self, last: float) -> bool:
        if not self.enabled:
            return False
        return last >= self.price if self.direction == ABOVE else last <= self.price

    def text(self, last: float) -> str:
        word = tr("上破") if self.direction == ABOVE else tr("跌破")
        return tr('{v0} {v1} {v2} {v3:g}（现价 {v4:g}）', v0=self.exchange, v1=self.symbol, v2=word, v3=self.price, v4=last)


class AlertStore:
    def __init__(self, path=None):
        self.path = path or config_dir() / "alerts.json"
        self.rules: list[AlertRule] = []
        self.load()

    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.rules = [AlertRule(**d) for d in data]
        except Exception:
            self.rules = []

    def save(self):
        self.path.write_text(json.dumps([asdict(r) for r in self.rules], ensure_ascii=False), encoding="utf-8")

    def add(self, rule: AlertRule) -> AlertRule:
        self.rules.append(rule)
        self.save()
        return rule

    def remove(self, rid: str):
        self.rules = [r for r in self.rules if r.id != rid]
        self.save()

    def check(self, exchange: str, symbol: str, last: float) -> list[AlertRule]:
        """返回本次触发的规则；一次性规则触发后自动停用。"""
        fired = []
        for r in self.rules:
            if r.exchange == exchange and r.symbol == symbol and r.hit(last):
                r.last_triggered = int(time.time())
                if not r.repeat:
                    r.enabled = False
                fired.append(r)
        if fired:
            self.save()
        return fired
