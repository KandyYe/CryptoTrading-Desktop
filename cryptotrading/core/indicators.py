# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""技术指标（numpy 实现）：MA/EMA/BOLL 主图，MACD/RSI/KDJ 副图。输入为收盘价等一维数组，输出等长数组（不足周期处为 nan）。"""
from __future__ import annotations
from ..i18n import tr

import numpy as np


def ma(close, n: int) -> np.ndarray:
    x = np.asarray(close, float)
    out = np.full(len(x), np.nan)
    if n <= 0 or len(x) < n:
        return out
    cs = np.cumsum(np.insert(x, 0, 0.0))
    out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


def ema(close, n: int) -> np.ndarray:
    x = np.asarray(close, float)
    out = np.full(len(x), np.nan)
    if len(x) == 0:
        return out
    a = 2.0 / (n + 1)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def boll(close, n: int = 20, k: float = 2.0):
    """返回 (中轨, 上轨, 下轨)，标准差用总体标准差。"""
    x = np.asarray(close, float)
    mid = ma(x, n)
    std = np.full(len(x), np.nan)
    for i in range(n - 1, len(x)):
        std[i] = x[i - n + 1:i + 1].std()
    return mid, mid + k * std, mid - k * std


def macd(close, fast: int = 12, slow: int = 26, signal: int = 9):
    """返回 (DIF, DEA, 柱=2*(DIF-DEA))。"""
    x = np.asarray(close, float)
    dif = ema(x, fast) - ema(x, slow)
    dea = ema(dif, signal)
    return dif, dea, 2 * (dif - dea)


def rsi(close, n: int = 14) -> np.ndarray:
    """Wilder RSI。"""
    x = np.asarray(close, float)
    out = np.full(len(x), np.nan)
    if len(x) <= n:
        return out
    d = np.diff(x)
    gain, loss = np.maximum(d, 0), np.maximum(-d, 0)
    ag, al = gain[:n].mean(), loss[:n].mean()
    for i in range(n, len(x)):
        if i > n:
            ag = (ag * (n - 1) + gain[i - 1]) / n
            al = (al * (n - 1) + loss[i - 1]) / n
        out[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def kdj(high, low, close, n: int = 9, m1: int = 3, m2: int = 3):
    """返回 (K, D, J)，K/D 以 50 起步分别按 1/m1、1/m2 平滑（默认 9/3/3）。"""
    h, l, c = (np.asarray(v, float) for v in (high, low, close))
    k = np.full(len(c), np.nan)
    d = np.full(len(c), np.nan)
    pk = pd_ = 50.0
    for i in range(len(c)):
        a = max(0, i - n + 1)
        hh, ll = h[a:i + 1].max(), l[a:i + 1].min()
        rsv = 50.0 if hh == ll else (c[i] - ll) / (hh - ll) * 100
        pk = ((m1 - 1) * pk + rsv) / m1
        pd_ = ((m2 - 1) * pd_ + pk) / m2
        k[i], d[i] = pk, pd_
    return k, d, 3 * k - 2 * d


MAIN_INDICATORS = [tr("无"), "MA", "EMA", "BOLL", "VEGAS", "DC"]
SUB_INDICATORS = ["MACD", "RSI", "KDJ"]


def ema_seeded(close, n: int) -> np.ndarray:
    """EMA，以前 n 根的简单均值为种子：前 n-1 根为 NaN（Vegas 通道用）。"""
    x = np.asarray(close, float)
    out = np.full(len(x), np.nan)
    if n <= 0 or len(x) < n:
        return out
    a = 2.0 / (n + 1)
    out[n - 1] = x[:n].mean()
    for i in range(n, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def vegas(close, filter_n: int = 12, t1a: int = 144, t1b: int = 169, t2a: int = 576, t2b: int = 676,
          tunnel2: bool = False) -> dict:
    """维加斯通道：过滤线 EMA12 + 隧道 EMA144/169（+ 可选第二隧道 EMA576/676）。返回 {键: 数组}。"""
    out = {"FILTER": ema_seeded(close, filter_n), "T1A": ema_seeded(close, t1a), "T1B": ema_seeded(close, t1b)}
    if tunnel2:
        out["T2A"], out["T2B"] = ema_seeded(close, t2a), ema_seeded(close, t2b)
    return out


def donchian(high, low, n: int = 20):
    """唐奇安通道：返回 (上轨=N 周期最高, 中轨=(上+下)/2, 下轨=N 周期最低)，前 N-1 根为 NaN。"""
    h, l = np.asarray(high, float), np.asarray(low, float)
    up, lo = np.full(len(h), np.nan), np.full(len(h), np.nan)
    if n <= 0 or len(h) < n:
        return up, (up + lo) / 2, lo
    from numpy.lib.stride_tricks import sliding_window_view
    up[n - 1:] = sliding_window_view(h, n).max(axis=1)
    lo[n - 1:] = sliding_window_view(l, n).min(axis=1)
    return up, (up + lo) / 2, lo
