# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import math

import numpy as np
import pytest

from cryptotrading.core.models import Candle
from cryptotrading.core.strategy import metrics as M


def test_sharpe_known_series():
    # 收益率 +1%、+3%：均值 2%，样本标准差 sqrt(2)/100 → 单期夏普 √2；按小时线年化 × sqrt(8760)
    eq = [100, 101, 104.03]
    ppy = M.periods_per_year(3_600_000)
    assert ppy == pytest.approx(8760)
    assert M.sharpe(eq, ppy) == pytest.approx(math.sqrt(2) * math.sqrt(8760))
    assert M.sharpe([100, 100, 100], ppy) == 0.0          # 零波动


def test_sortino_known_series():
    eq = [100, 110, 99, 108.9]           # 收益 +10%、-10%、+10%
    r = M.returns(eq)
    assert list(np.round(r, 6)) == [0.1, -0.1, 0.1]
    dd = math.sqrt((0.1 ** 2) / 3)       # 下行偏差：仅 -10% 一项，除以样本数 3
    assert M.sortino(eq, 365) == pytest.approx(np.mean(r) / dd * math.sqrt(365))


def test_max_drawdown_known():
    ab, pc = M.max_drawdown([100, 120, 90, 110, 80, 130])
    assert ab == 40 and pc == pytest.approx(40 / 120)       # 120 → 80
    assert M.max_drawdown([1, 2, 3]) == (0.0, 0.0)


def test_streak_profit_factor_annual():
    assert M.max_consecutive_losses([1, -1, -2, -3, 4, -1]) == 3
    assert M.profit_factor([10, -5, -5, 20]) == 3.0 and M.profit_factor([1, 2]) is None
    assert M.annual_return(110, 100, 365) == pytest.approx(0.1)
    assert M.annual_return(121, 100, 182.5) == pytest.approx(1.1 ** 4 * 1.0 - 1 if False else (1.21 ** 2 - 1))
    assert M.annual_return(0, 100, 30) == -1.0


def _osc(n=400, step=3_600_000):
    rng = np.random.default_rng(7)
    px = 100 + 8 * np.sin(np.arange(n) / 6) + rng.normal(0, 0.5, n)
    return [Candle(i * step, float(px[i]), float(px[i] + 1), float(px[i] - 1), float(px[i]), 10.0) for i in range(n)]


def test_backtest_detail_fields(tmp_path):
    from cryptotrading.core.strategy.indicator_strategy import StrategyLibrary, backtest
    lib = StrategyLibrary(tmp_path / "s.json")
    cs = _osc()
    for st in lib.all():
        r = backtest(st, cs, 1000.0)
        d = r["detail"]
        assert d["invest"] == 1000 and d["final"] == pytest.approx(r["equity"][-1])
        assert d["pnl"] == pytest.approx(d["final"] - 1000) and d["pnl_pct"] == pytest.approx(r["return"])
        assert d["mdd_pct"] == pytest.approx(r["max_drawdown"]) and d["fees"] == r["fees"]
        assert d["interval_ms"] == 3_600_000
        assert all("pnl" in t for t in r["trades"])
        assert sum(t["pnl"] for t in r["trades"]) == pytest.approx(d["pnl"], rel=1e-6, abs=1e-6)
    assert any(backtest(st, cs, 1000.0)["n_trades"] > 0 for st in lib.all())


def test_fmt_and_tiles(qapp):
    from cryptotrading.ui.pages.indicator_view import DETAIL_TILES, fmt_detail
    d = M.detail_metrics([1000, 1100, 990, 1200], 1000, 10, [{"open_i": 0, "close_i": 5, "pnl_pct": 0.1, "pnl": 100},
                         {"open_i": 6, "close_i": 8, "pnl_pct": -0.1, "pnl": -110}], 3_600_000, 3.5)
    f = fmt_detail(d, 0.5, 2)
    assert set(f) == {k for k, _ in DETAIL_TILES} and f["pnl"][0] == "+200.00" and f["fees"][0] == "3.50"
    assert f["streak"] == ("1", "次") and f["hold"] == ("3.5", "小时") and f["mdd"][0] == "-110.00"
