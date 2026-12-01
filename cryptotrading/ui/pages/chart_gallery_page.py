# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""图表页：左侧分类，右侧卡片网格，点击“放大”全屏查看。数据优先用行情缓存，离线回退演示数据。"""
from __future__ import annotations
from cryptotrading.i18n import tr
import asyncio
from PySide6.QtCore import Qt
from ..widgets import make_scroll
from PySide6.QtWidgets import (QDialog, QFrame, QGridLayout, QHBoxLayout, QScrollArea,
                               QVBoxLayout, QWidget)
from qfluentwidgets import ListWidget as QListWidget, PushButton, StrongBodyLabel, CaptionLabel

from ...config.paths import demo_enabled
from ...core.ticker_cache import TickerCache
from .. import charts as C
from ..charts import gallery_data as G

CATEGORIES = [tr("全部"), tr("行情分布"), tr("走势与相关性"), tr("情绪与仪表"), tr("组件样式")]


def _cls(name):
    return getattr(C, name)


class ChartCard(QFrame):
    def __init__(self, key, title, cls_name, option, cat, parent=None):
        super().__init__(parent)
        self.key, self.cat, self.cls_name, self.option = key, cat, cls_name, option
        lay = QVBoxLayout(self); lay.setContentsMargins(10, 8, 10, 10)
        head = QHBoxLayout()
        head.addWidget(StrongBodyLabel(title, self)); head.addStretch(1)
        self.zoomBtn = PushButton(tr("放大"), self); self.zoomBtn.setFixedHeight(26)
        self.zoomBtn.clicked.connect(self.zoom)
        head.addWidget(self.zoomBtn); lay.addLayout(head)
        self.chart = _cls(cls_name)(option, self)
        self.chart.setMinimumHeight(240)
        lay.addWidget(self.chart)

    def set_option(self, option):
        self.option = option
        self.chart.set_option(option)

    def zoom(self):
        dlg = QDialog(self.window())
        dlg.setWindowTitle(self.key)
        v = QVBoxLayout(dlg)
        ch = _cls(self.cls_name)(self.option, dlg)
        v.addWidget(ch)
        dlg.resize(1000, 640)
        self.zoomDialog = dlg
        dlg.show()
        return dlg


class ChartGalleryPage(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("chartGalleryPage")
        root = QHBoxLayout(self); root.setContentsMargins(16, 16, 16, 16); root.setSpacing(12)
        self.catList = QListWidget(self); self.catList.setFixedWidth(150)
        self.catList.addItems(CATEGORIES); self.catList.setCurrentRow(0)
        self.catList.currentRowChanged.connect(lambda _: self.apply_filter())
        root.addWidget(self.catList)
        self.scroll = make_scroll(self)
        self.body = QWidget(); self.body.setStyleSheet("background: transparent;")
        self.grid = QGridLayout(self.body); self.grid.setSpacing(12)
        self.scroll.setWidget(self.body)
        root.addWidget(self.scroll, 1)
        self.statusLabel = CaptionLabel("", self)
        self.cards: list[ChartCard] = []
        self._build()
        self.apply_filter()
        self.refresh()

    def _add(self, key, title, cls_name, option, cat):
        self.cards.append(ChartCard(key, title, cls_name, option, cat, self.body))

    def _build(self):
        tk = G.get_demo_tickers(); cl = G.demo_closes()
        self._add("asset", tr("账户资产分布"), "PieChart", G.asset_pie(), tr("行情分布"))
        self._add("hist", tr("24h 涨跌幅直方图"), "Histogram", G.change_hist(tk), tr("行情分布"))
        self._add("vol", tr("成交额前 20"), "BarChart", G.top_volume(tk), tr("行情分布"))
        self._add("corr", tr("价格相关性热力图"), "HeatmapChart", G.corr_heatmap(cl), tr("走势与相关性"))
        self._add("norm", tr("多币种归一化走势"), "LineChart", G.normalized_lines(cl), tr("走势与相关性"))
        from ..charts.gauge import PRESETS
        self._add("fg", tr("恐慌贪婪指数"), "GaugeChart", PRESETS["fear_greed"](55), tr("情绪与仪表"))
        self._add("ls", tr("多空比"), "GaugeChart", G.ls_gauge(1.2), tr("情绪与仪表"))
        for name, (cn, opt) in G.style_samples().items():
            if opt is None:
                opt = PRESETS["progress"](72)
            self._add(name, name, cn, opt, tr("组件样式"))

    def apply_filter(self):
        cat = CATEGORIES[max(0, self.catList.currentRow())]
        while self.grid.count():
            self.grid.takeAt(0)
        shown = [c for c in self.cards if cat == tr("全部") or c.cat == cat]
        for c in self.cards:
            c.setVisible(c in shown)
        for i, c in enumerate(shown):
            self.grid.addWidget(c, i // 2, i % 2)
        self.grid.setRowStretch(len(shown) // 2 + 1, 1)

    def card(self, key) -> ChartCard:
        return next(c for c in self.cards if c.key == key)

    def refresh(self):
        """优先行情缓存；无缓存或演示模式保留演示数据。"""
        if demo_enabled():
            return
        try:
            got = TickerCache().load("okx", "spot")
        except Exception:
            got = None
        if got and got[0]:
            tk = got[0]
            self.card("hist").set_option(G.change_hist(tk))
            self.card("vol").set_option(G.top_volume(tk))
