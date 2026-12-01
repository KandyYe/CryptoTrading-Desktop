# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""多图布局：1/2/4 图并排，每格是独立的 ChartPage（独立交易对/周期/指标）。

F17d：每格主图优先——副图约占格子 K 线区 18%、成交量更矮；4 图默认不显示副图（顶栏“副图”可开关）；
主图与副图之间有可拖动分隔条，比例与副图开关按“布局 + 格子”保存在 multi_chart.json。"""
from __future__ import annotations
from cryptotrading.i18n import tr

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QVBoxLayout
from qfluentwidgets import BodyLabel, SegmentedWidget

from ...core.multi_layout import MultiChartState
from .chart_page import ChartPage

LAYOUTS = {"1": (1, 1), "2": (1, 2), "4": (2, 2)}
DEFAULT_SYMBOLS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT"]


def grid_positions(n: str) -> list[tuple[int, int]]:
    rows, cols = LAYOUTS[n]
    return [(r, c) for r in range(rows) for c in range(cols)]


class MultiChartPage(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("multiChartPage")
        self.cells: list[ChartPage] = []
        self.state = MultiChartState()
        self.layoutKey = self.state.layout
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(6)
        bar = QHBoxLayout()
        bar.addWidget(BodyLabel(tr("多图布局"), self))
        self.seg = SegmentedWidget(self)
        for k, t in (("1", tr("1 图")), ("2", tr("2 图")), ("4", tr("4 图"))):
            self.seg.addItem(k, t, lambda _=False, k=k: self.set_layout(k))
        bar.addWidget(self.seg)
        bar.addStretch(1)
        lay.addLayout(bar)
        self.gridHost = QFrame(self)
        self.grid = QGridLayout(self.gridHost)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(6)
        lay.addWidget(self.gridHost, 1)
        self.set_layout(self.layoutKey)

    def _ensure(self, n: int):
        while len(self.cells) < n:
            cp = ChartPage(self.gridHost)
            cp.setObjectName(f"multiCell{len(self.cells)}")
            cp.setMinimumSize(0, 0)
            for k in list(cp.panels):
                cp.set_panel_visible(k, False, save=False)
            for b in cp.panelBtns.values():
                b.hide()
            cp.setCollapseTabsEnabled(False)
            cp.shotBtn.hide()   # 小格顶栏紧凑：截屏/全屏留给单图看盘页
            cp.fullBtn.hide()
            cp.layout().setContentsMargins(6, 4, 6, 4)
            idx = len(self.cells)
            cp.onSplitChanged = lambda sub, ratio, idx=idx: self.state.set_cell(self.layoutKey, idx, sub, ratio)
            st = self.state.cell(self.layoutKey, idx)
            cp.enable_split_layout(st["sub"], st["ratio"])
            cp.load(cp.exchange, DEFAULT_SYMBOLS[len(self.cells)])
            self.cells.append(cp)

    def set_layout(self, key: str):
        if key not in LAYOUTS:
            return
        self.layoutKey = key
        self.state.set_layout(key)
        self.seg.setCurrentItem(key)
        pos = grid_positions(key)
        self._ensure(len(pos))
        for i, cp in enumerate(self.cells[:len(pos)]):
            st = self.state.cell(key, i)
            cp.enable_split_layout(st["sub"], st["ratio"])
        for cp in self.cells:
            self.grid.removeWidget(cp)
            cp.hide()
        for cp, (r, c) in zip(self.cells, pos):
            self.grid.addWidget(cp, r, c)
            cp.show()

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self.ensure_data)

    def ensure_data(self):
        """进入多图页时，没数据的格子按各自交易对错开加载 K 线与 24h 行情。"""
        for i, cp in enumerate(self.visible_cells()):
            if getattr(cp, "_pendingLoad", False) or not cp.candles:
                QTimer.singleShot(150 * i, lambda cp=cp: cp.load())

    def visible_cells(self) -> list[ChartPage]:
        return self.cells[:len(grid_positions(self.layoutKey))]

    def apply_theme(self):
        for cp in self.cells:
            cp.apply_theme()

    def closeEvent(self, e):
        for cp in self.cells:
            cp.close()
        super().closeEvent(e)
