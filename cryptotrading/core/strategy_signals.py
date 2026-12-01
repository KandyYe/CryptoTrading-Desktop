# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F23b：策略信号事件（看盘页叠加用）。

规则（与 freqtrade 一致）：只用已收盘 K 线；信号在收盘产生，下一根开盘成交。
持仓状态 pos = 最后一个非零信号；事件：
  open_long/open_short：由空仓开仓；reverse_long/reverse_short：反向信号，平旧仓并反手。
"""
from __future__ import annotations
from ..i18n import tr

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .. import strategies as st

MAX_SIGNALS = st.MAX_OVERLAY
PERIOD_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "30m": 1_800_000, "1h": 3_600_000,
             "4h": 14_400_000, "1d": 86_400_000, "1w": 604_800_000}


@dataclass
class SignalEvent:
    index: int
    ts: int
    kind: str        # open_long / open_short / reverse_long / reverse_short
    price: float     # 信号K线收盘价
    fill_note: str = tr("下一根开盘成交")

    @property
    def side(self) -> int:
        return 1 if self.kind.endswith("long") else -1


def candles_to_df(candles) -> pd.DataFrame:
    df = pd.DataFrame({
        "open": [c.open for c in candles], "high": [c.high for c in candles],
        "low": [c.low for c in candles], "close": [c.close for c in candles],
        "volume": [c.volume for c in candles],
    })
    df["date"] = pd.to_datetime([c.ts for c in candles], unit="ms", utc=True)
    return df


def events_from_signal(sig: np.ndarray, candles) -> list[SignalEvent]:
    out: list[SignalEvent] = []
    pos = 0
    for i, s in enumerate(np.nan_to_num(np.asarray(sig, float))):
        if s == 0 or s == pos:
            continue
        kind = ("open_" if pos == 0 else "reverse_") + ("long" if s > 0 else "short")
        out.append(SignalEvent(i, candles[i].ts, kind, candles[i].close))
        pos = int(s)
    return out


def position_state(sig: np.ndarray) -> tuple[int, int]:
    """(持仓方向 +1/-1/0, 自 X 根前)。X=0 表示最新一根收盘产生信号。"""
    s = np.nan_to_num(np.asarray(sig, float))
    nz = np.nonzero(s)[0]
    if len(nz) == 0:
        return 0, 0
    # 方向 = 最后一个非零；起点 = 该方向连续段的第一个信号
    pos = int(s[nz[-1]])
    first = nz[-1]
    for j in nz[::-1]:
        if int(s[j]) != pos:
            break
        first = j
    return pos, len(s) - 1 - int(first)


def confirmed_only(candles):
    return [c for c in candles if getattr(c, "confirmed", True)]


class SignalEngine:
    """按 (策略, 最后已收盘K线ts, 根数) 缓存，收盘才增量重算。"""

    def __init__(self):
        self._cache: dict[tuple, tuple[np.ndarray, list[SignalEvent]]] = {}

    def compute(self, key: str, candles) -> tuple[np.ndarray, list[SignalEvent]]:
        cs = confirmed_only(candles)
        if len(cs) < 30:
            return np.zeros(len(cs)), []
        ck = (key, cs[-1].ts, len(cs), cs[0].ts)
        hit = self._cache.get(ck)
        if hit:
            return hit
        sig = st.compute_signal(key, candles_to_df(cs))
        res = (sig, events_from_signal(sig, cs))
        for k in [k for k in self._cache if k[0] == key]:
            self._cache.pop(k)
        self._cache[ck] = res
        return res


def kind_text(kind: str) -> str:
    return {"open_long": tr("开多"), "open_short": tr("开空"),
            "reverse_long": tr("平空反手开多"), "reverse_short": tr("平多反手开空")}[kind]
