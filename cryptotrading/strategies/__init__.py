# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""内置策略注册表（公开版不含任何内置策略，注册表恒为空；保留接口供界面与机器人模块调用）。"""
from __future__ import annotations

import importlib
import re
from dataclasses import dataclass
from pathlib import Path

from ..i18n import tr

DEFAULT_TIMEFRAME = "4h"
MAX_OVERLAY = 5

# (类名, 中文名, README 排名, TradingView 编号)
_LUX: list = []


@dataclass
class StrategyInfo:
    key: str
    group: str          # blackcat / luxalgo
    name: str
    rule: str
    rank: int
    number: int
    timeframe: str = DEFAULT_TIMEFRAME
    cls: type | None = None
    error: str = ""

    @property
    def en_name(self) -> str:
        return self.key

    @property
    def display_name(self) -> str:
        return f"{self.name} {self.key}"

    @property
    def summary_cn(self) -> str:
        """中文简述（卡片显示）；英文规则原文放在提示里。"""
        return (f"基于「{self.name}」的多空翻转策略：信号转多开多，转空反手做空，"  # i18n-ok
                f"默认 {self.timeframe.upper()} 周期。")  # i18n-ok

    @property
    def group_label(self) -> str:
        return tr("BlackCat 精选") if self.group == "blackcat" else tr("LuxAlgo 精选")  # i18n-ok


_REG: dict[str, StrategyInfo] = {}


def _lux_rule(cls) -> str:
    doc = (cls.__doc__ or importlib.import_module(cls.__module__).__doc__ or "").strip()
    body = [x.strip() for x in doc.splitlines()[1:] if x.strip()]
    return re.sub(r"\s+", " ", " ".join(body))[:300]


# 打包后（Nuitka 编译）源码 .py 不在磁盘上，glob 会为空：依次回退到 pkgutil 与静态清单
_BC_STEMS: tuple = ()


def _bc_stems() -> list[str]:
    found = {p.stem for p in Path(__file__).parent.glob("BC_*.py")}
    if not found:
        try:
            import pkgutil
            found = {m.name for m in pkgutil.iter_modules(__path__) if m.name.startswith("BC_")}
        except Exception:  # noqa: BLE001
            found = set()
    return sorted(found or _BC_STEMS)


def load_all(force: bool = False) -> dict[str, StrategyInfo]:
    if _REG and not force:
        return _REG
    _REG.clear()
    from ..edition import builtin_strategies_enabled
    if not builtin_strategies_enabled():   # 编译时未打包内置策略：注册表为空
        return _REG
    pkg = __name__
    bc_files = _bc_stems()
    bc: list[StrategyInfo] = []
    for stem in bc_files:
        try:
            mod = importlib.import_module(f"{pkg}.{stem}")
            cls = getattr(mod, stem)
            cls.timeframe = DEFAULT_TIMEFRAME
            rule = getattr(cls, "BC_RULE", "")
            name = re.split(r"[(（：:]", rule, 1)[0].strip() or stem
            bc.append(StrategyInfo(stem, "blackcat", tr(name), tr(rule), 0, int(getattr(cls, "BC_ORDER", 0)), cls=cls))
        except Exception as e:  # noqa: BLE001
            bc.append(StrategyInfo(stem, "blackcat", stem, "", 0, 0, error=repr(e)[:200]))
    bc.sort(key=lambda s: s.number)
    for i, s in enumerate(bc, 1):
        s.rank = i
        _REG[s.key] = s
    for stem, name, rank, num in _LUX:
        try:
            mod = importlib.import_module(f"{pkg}.{stem}")
            cls = getattr(mod, stem)
            cls.timeframe = DEFAULT_TIMEFRAME
            _REG[stem] = StrategyInfo(stem, "luxalgo", tr(name), _lux_rule(cls), rank, num, cls=cls)
        except Exception as e:  # noqa: BLE001
            _REG[stem] = StrategyInfo(stem, "luxalgo", tr(name), "", rank, num, error=repr(e)[:200])
    return _REG


def list_strategies(group: str | None = None) -> list[StrategyInfo]:
    return [s for s in load_all().values() if group is None or s.group == group]


def create(key: str, config: dict | None = None):
    info = load_all().get(key)
    if info is None or info.cls is None:
        raise KeyError(f"策略不可用: {key} {info.error if info else ''}")  # i18n-ok
    return info.cls(config)


def compute_signal(key: str, df):
    """返回 numpy 信号数组（+1/-1/0），与 df 等长。"""
    import numpy as np
    return np.nan_to_num(np.asarray(create(key).compute_signal(df), float))
