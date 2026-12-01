# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""多图页配置的本地持久化（config_dir()/multi_chart.json）。

结构：{"layout": "4", "cells": {"4": {"0": {"sub": false, "ratio": 0.86}, ...}, "1": {...}}}
- layout：当前布局（1/2/4 图）
- cells[布局][格子序号]：该格是否显示副图、主图占 K 线绘图区高度的比例（拖动分隔条后保存）
"""
from __future__ import annotations

import json

from ..config.config import config_dir

LAYOUT_KEYS = ("1", "2", "4")
# 主图占 K 线绘图区比例：有副图时副图约 15%、成交量约 8%；无副图时成交量约 12%
DEFAULT_RATIO_WITH_SUB = 0.76
DEFAULT_RATIO_NO_SUB = 0.88
RATIO_RANGE_WITH_SUB = (0.60, 0.86)   # 副图+成交量合计 14%–40%，副图本身不超过 35%
RATIO_RANGE_NO_SUB = (0.70, 0.95)
SUB_SHARE = 0.65                      # 主图以外的部分里副图占 65%，成交量占 35%（成交量更矮）


def default_sub(layout: str) -> bool:
    """4 图等小格默认不显示副图；1/2 图默认显示一个副图。"""
    return layout in ("1", "2")


def clamp_ratio(ratio: float, sub: bool) -> float:
    lo, hi = RATIO_RANGE_WITH_SUB if sub else RATIO_RANGE_NO_SUB
    return max(lo, min(hi, float(ratio)))


def default_ratio(sub: bool) -> float:
    return DEFAULT_RATIO_WITH_SUB if sub else DEFAULT_RATIO_NO_SUB


class MultiChartState:
    def __init__(self, path=None):
        self.path = path or config_dir() / "multi_chart.json"
        self.layout = "4"
        self.cells: dict[str, dict[str, dict]] = {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if data.get("layout") in LAYOUT_KEYS:
                self.layout = data["layout"]
            cells = data.get("cells") or {}
            if isinstance(cells, dict):
                for lk, per in cells.items():
                    if lk in LAYOUT_KEYS and isinstance(per, dict):
                        self.cells[lk] = {str(i): dict(v) for i, v in per.items() if isinstance(v, dict)}
        except Exception:
            pass

    def cell(self, layout: str, idx: int) -> dict:
        """返回 {"sub": bool, "ratio": float}，缺省按布局给默认值。"""
        raw = self.cells.get(layout, {}).get(str(idx), {})
        sub = raw.get("sub")
        sub = default_sub(layout) if not isinstance(sub, bool) else sub
        ratio = raw.get("ratio")
        ratio = clamp_ratio(ratio, sub) if isinstance(ratio, (int, float)) else default_ratio(sub)
        return {"sub": sub, "ratio": ratio}

    def set_cell(self, layout: str, idx: int, sub: bool | None = None, ratio: float | None = None):
        cur = self.cell(layout, idx)
        if sub is not None:
            cur["sub"] = bool(sub)
        if ratio is not None:
            cur["ratio"] = clamp_ratio(ratio, cur["sub"])
        self.cells.setdefault(layout, {})[str(idx)] = cur
        self.save()

    def set_layout(self, layout: str):
        if layout in LAYOUT_KEYS:
            self.layout = layout
            self.save()

    def save(self):
        try:
            self.path.write_text(json.dumps({"layout": self.layout, "cells": self.cells}), encoding="utf-8")
        except OSError:
            pass
