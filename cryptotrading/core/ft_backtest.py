# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F23d：freqtrade 翻转策略回测器（纯函数，numpy/pandas）。

规则（与这些策略在 freqtrade 中的设定一致）：OKX 永续 1x、多空单仓；信号在 K 线收盘产生，
下一根开盘成交；反向信号先平仓再在同一开盘价反手；手续费默认 0.05%（每边），可选滑点；
可选止损/止盈（默认关，按 K 线 high/low 触发，成交于触发价）。回测不代表实盘结果。
"""
from __future__ import annotations
from ..i18n import tr

from dataclasses import dataclass

import numpy as np

from .strategy import metrics as M

DISCLAIMER = tr("回测不代表实盘结果：未计资金费率、深度冲击与极端行情，仅供策略比较。")


@dataclass
class FtConfig:
    invest: float = 1000.0
    fee: float = 0.0005          # 每边
    slippage: float = 0.0        # 每边，相对价格
    stop_loss: float = 0.0       # 0 = 关；如 0.05 = 5%
    take_profit: float = 0.0


def _signal_array(signal) -> np.ndarray:
    return np.nan_to_num(np.asarray(signal, float))


def run_backtest(signal, o, h, l, c, ts, cfg: FtConfig | None = None) -> dict:
    cfg = cfg or FtConfig()
    sig = _signal_array(signal)
    o, h, l, c = (np.asarray(x, float) for x in (o, h, l, c))
    n = len(c)
    eq_cash = cfg.invest
    pos, entry, qty, open_i, fees = 0, 0.0, 0.0, 0, 0.0
    trades: list[dict] = []
    eq = np.full(n, cfg.invest, float)

    def fill(price: float, side: int, opening: bool) -> float:
        # 买入价上滑、卖出价下滑；开多/平空为买
        buy = (side > 0) == opening
        return price * (1 + cfg.slippage) if buy else price * (1 - cfg.slippage)

    def close_pos(i: int, price: float, reason: str):
        nonlocal eq_cash, pos, fees
        px = fill(price, pos, False)
        fee = qty * px * cfg.fee
        pnl = pos * qty * (px - entry) - fee
        fees += fee
        eq_cash += pos * qty * (px - entry) - fee
        trades.append({"side": pos, "open_i": open_i, "close_i": i, "open_ts": int(ts[open_i]),
                       "close_ts": int(ts[i]), "entry": entry, "exit": px, "pnl": pnl,
                       "pnl_pct": pnl / (qty * entry) if qty * entry else 0.0, "reason": reason})
        pos = 0

    def open_pos(i: int, price: float, side: int):
        nonlocal pos, entry, qty, open_i, eq_cash, fees
        px = fill(price, side, True)
        qty = eq_cash / (px * (1 + cfg.fee))
        fee = qty * px * cfg.fee
        fees += fee
        eq_cash -= fee
        pos, entry, open_i = side, px, i

    for i in range(n):
        # 上一根收盘信号 → 本根开盘成交
        if i > 0 and sig[i - 1] != 0 and int(sig[i - 1]) != pos:
            if pos != 0:
                close_pos(i, o[i], "reverse")
            if eq_cash > 0:
                open_pos(i, o[i], int(sig[i - 1]))
        if pos != 0 and (cfg.stop_loss > 0 or cfg.take_profit > 0):
            sl = entry * (1 - pos * cfg.stop_loss) if cfg.stop_loss > 0 else None
            tp = entry * (1 + pos * cfg.take_profit) if cfg.take_profit > 0 else None
            hit_sl = sl is not None and ((pos > 0 and l[i] <= sl) or (pos < 0 and h[i] >= sl))
            hit_tp = tp is not None and ((pos > 0 and h[i] >= tp) or (pos < 0 and l[i] <= tp))
            if hit_sl:                       # 同根都触发时保守按止损
                close_pos(i, sl, "stop_loss")
            elif hit_tp:
                close_pos(i, tp, "take_profit")
        eq[i] = eq_cash + (pos * qty * (c[i] - entry) if pos else 0.0)
    if pos != 0:  # 期末未平仓按最后收盘价计入统计（不再收平仓费），标记
        px = c[-1]
        pnl = pos * qty * (px - entry)
        trades.append({"side": pos, "open_i": open_i, "close_i": n - 1, "open_ts": int(ts[open_i]),
                       "close_ts": int(ts[-1]), "entry": entry, "exit": float(px), "pnl": pnl,
                       "pnl_pct": pnl / (qty * entry) if qty * entry else 0.0, "reason": "open"})
    ts_l = [int(x) for x in ts]
    ims = M.bar_ms(ts_l)
    days = (ts_l[-1] - ts_l[0]) / 86400000.0 if n > 1 else 0.0
    m = M.detail_metrics(eq, cfg.invest, days, trades, ims, fees)
    wins = [t for t in trades if t["pnl"] > 0]
    m.update({"trades": len(trades), "win_rate": len(wins) / len(trades) if trades else 0.0,
              "days": days})
    return {"equity": eq, "trades": trades, "metrics": m, "disclaimer": DISCLAIMER}


def backtest_strategy(key: str, df, cfg: FtConfig | None = None) -> dict:
    """df 含 open/high/low/close/volume/date 列；信号用完整 df 计算（策略无重绘）。"""
    from .. import strategies as st
    sig = st.compute_signal(key, df)
    ts = __import__("pandas").to_datetime(df["date"], utc=True).astype("datetime64[ms, UTC]").astype("int64").to_numpy() if "date" in df else np.arange(len(df))
    return run_backtest(sig, df["open"], df["high"], df["low"], df["close"], ts, cfg)


def rank_all(df, cfg: FtConfig | None = None, sort_by: str = "annual", keys: list[str] | None = None) -> list[dict]:
    """批量回测并排序；sort_by: annual / mdd_pct（升序）/ sharpe / pnl_pct。单个失败记录 error 不中断。"""
    from .. import strategies as st
    rows = []
    for info in st.list_strategies():
        if keys is not None and info.key not in keys:
            continue
        try:
            r = backtest_strategy(info.key, df, cfg)
            m = r["metrics"]
            rows.append({"key": info.key, "name": info.name, "group": info.group, "error": "",
                         **{k: m[k] for k in ("annual", "mdd_pct", "sharpe", "sortino", "pnl_pct", "win_rate",
                                              "trades", "fees", "profit_factor")}})
        except Exception as e:  # noqa: BLE001
            rows.append({"key": info.key, "name": info.name, "group": info.group, "error": str(e)[:80]})
    good = [r for r in rows if not r["error"]]
    bad = [r for r in rows if r["error"]]
    rev = sort_by != "mdd_pct"
    good.sort(key=lambda r: (r[sort_by] if r[sort_by] == r[sort_by] else -1e18), reverse=rev)
    return good + bad
