# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""回测页公共格式化助手（F23h 起批量排行页已移除，回测并入策略页“内置策略”）。
"""
from __future__ import annotations
from cryptotrading.i18n import tr

from datetime import datetime

import pandas as pd
import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget
from qfluentwidgets import ComboBox, PrimaryPushButton, TableWidget

from ...core import ft_backtest as B
from ...core.datahub import demo_candles
from ..theme import (PAGE_MARGINS, Card, SectionHeader, StatTile, TableCard, label_qss, page_title, tokens as T,
                     updown_colors)
from ..theme.table import RIGHT, align_headers, fill_row
from ..widgets import make_scroll

RANK_HEADERS = ["#", tr("策略"), tr("年化"), tr("最大回撤"), tr("夏普"), tr("收益率"), tr("胜率"), tr("交易数")]
TRADE_HEADERS = [tr("方向"), tr("开仓时间"), tr("平仓时间"), tr("开仓价"), tr("平仓价"), tr("盈亏"), tr("原因")]
SORTS = [("annual", tr("年化收益")), ("sharpe", tr("夏普")), ("pnl_pct", tr("总收益率")), ("mdd_pct", tr("最大回撤(小优先)"))]
SYMBOLS = ["BTC-USDT", "ETH-USDT", "SOL-USDT"]


def candles_to_df(candles) -> pd.DataFrame:
    return pd.DataFrame({"date": pd.to_datetime([c.ts for c in candles], unit="ms"),
                         "open": [c.open for c in candles], "high": [c.high for c in candles],
                         "low": [c.low for c in candles], "close": [c.close for c in candles],
                         "volume": [c.volume for c in candles]})


def _pct(v, d=1) -> str:
    return "--" if v is None or v != v or abs(v) == float("inf") else f"{v * 100:+.{d}f}%"


def QTableWidget(rows: int, cols: int) -> TableWidget:
    t = TableWidget(); t.setRowCount(rows); t.setColumnCount(cols)
    return t


def _dd(v) -> str:
    return "-" if v is None or v != v else f"-{abs(v) * 100:.1f}%"


def _num(v) -> str:
    return "-" if v is None or v != v else f"{v:.2f}"
