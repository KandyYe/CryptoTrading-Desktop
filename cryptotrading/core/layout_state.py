# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""看盘页面板折叠状态的本地持久化（config_dir()/chart_layout.json）。"""
from __future__ import annotations

import json

from ..config.config import config_dir

PANELS = ("tools", "right", "trade", "dock")
DEFAULT = {k: True for k in PANELS}  # True = 展开


class LayoutState:
    def __init__(self, path=None):
        self.path = path or config_dir() / "chart_layout.json"
        self.state = dict(DEFAULT)
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            for k in PANELS:
                if isinstance(data.get(k), bool):
                    self.state[k] = data[k]
        except Exception:
            pass

    def get(self, k: str) -> bool:
        return self.state.get(k, True)

    def set(self, k: str, v: bool):
        self.state[k] = bool(v)
        try:
            self.path.write_text(json.dumps(self.state), encoding="utf-8")
        except OSError:
            pass
