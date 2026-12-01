# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F23b：看盘页 K 线策略信号叠加（工具栏按钮 + 菜单 + 标记 + 状态条）。"""
from __future__ import annotations
from cryptotrading.i18n import tr

import time
from datetime import datetime

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import QHBoxLayout, QWidget
from qfluentwidgets import BodyLabel, FluentIcon, RoundMenu, TransparentPushButton, PushButton

from ... import strategies as st
from ..signal_markers import build_markers


class _LazySS:
    """延迟导入 core.strategy_signals（依赖 pandas，冷启动约 0.3–1s），首次用到策略信号时才加载。"""

    def __getattr__(self, name):
        from ...core import strategy_signals as mod
        globals()["ss"] = mod
        return getattr(mod, name)


ss = _LazySS()


class StrategyOverlay:
    @property
    def engine(self):
        if self._engine is None:
            self._engine = ss.SignalEngine()
        return self._engine

    def __init__(self, chart):
        self.chart = chart
        self.selected: list[str] = []
        self._engine = None
        self.items: list = []
        self.states: dict[str, tuple[int, int]] = {}
        self.btn = TransparentPushButton(FluentIcon.ROBOT, tr("策略信号"), chart)
        self.btn.setToolTip(tr("在 K 线上叠加策略信号（最多 5 个）"))
        self.btn.clicked.connect(self.show_menu)
        self.status = BodyLabel("", chart)
        self.status.setStyleSheet("font-size:12px;")
        self.status.hide()
        self.switchBtn = PushButton(tr("切到 4h"), chart)
        self.switchBtn.hide()
        self.switchBtn.clicked.connect(self._switch_period)
        self.hint = ""
        self.chips = QWidget(chart)
        self._chipLay = QHBoxLayout(self.chips)
        self._chipLay.setContentsMargins(0, 0, 0, 0)
        self._chipLay.setSpacing(4)
        self.chips.hide()

    def _rebuild_chips(self):
        while self._chipLay.count():
            w = self._chipLay.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        self.chipBtns = {}
        for key in self.selected:
            b = PushButton(f"× {st.load_all()[key].display_name}", self.chips)
            b.setToolTip(tr("移除该策略信号（含 B/S 三角、指标线与副图）"))
            b.clicked.connect(lambda _=False, k=key: self.remove(k))
            self._chipLay.addWidget(b)
            self.chipBtns[key] = b
        self.chips.setVisible(bool(self.selected))

    def remove(self, key: str) -> bool:
        if key not in self.selected:
            return False
        self.selected.remove(key)
        self.hint = ""
        self.refresh()
        return True

    # ---- 选择 ----
    def show_menu(self):
        m = RoundMenu(parent=self.chart)
        for grp in ("blackcat", "luxalgo"):
            sub = RoundMenu(tr("BlackCat 精选") if grp == "blackcat" else tr("LuxAlgo 精选"), m)
            for s in st.list_strategies(grp):
                if s.cls is None:
                    continue
                a = QAction(f"{s.rank}. {s.display_name}", sub)
                a.setCheckable(True)
                a.setChecked(s.key in self.selected)
                a.triggered.connect(lambda _=False, k=s.key: self.toggle(k))
                sub.addAction(a)
            m.addMenu(sub)
        m.addSeparator()
        c = QAction(tr("清除全部策略信号"), m)
        c.triggered.connect(self.clear)
        m.addAction(c)
        pos = self.btn.mapToGlobal(self.btn.rect().bottomLeft())
        m.exec(pos)

    def toggle(self, key: str) -> bool:
        if key in self.selected:
            self.selected.remove(key)
        else:
            if len(self.selected) >= ss.MAX_SIGNALS:
                self.hint = tr('最多同时显示 {v0} 个策略，请先关闭一个', v0=ss.MAX_SIGNALS)
                self.refresh()
                return False
            self.selected.append(key)
        self.hint = ""
        self.refresh()
        return True

    def clear(self):
        self.selected.clear()
        self.hint = ""
        self.refresh()

    def _switch_period(self):
        tf = st.DEFAULT_TIMEFRAME
        if self.chart.period != tf:
            self.chart.set_period(tf)

    # ---- 绘制 ----
    PALETTE = ["#f0b90b", "#42a5f5", "#ab47bc", "#26c6da", "#ff7043"]

    def _clear_items(self):
        for it in self.items:
            self.chart.pricePlot.removeItem(it)
        self.items = []
        # F25c：副图面板保持不重建，只清掉其中的线；已取消选择的策略才移除面板
        if not hasattr(self, "sub_panes"):
            self.sub_panes = {}
        self._pane_items = getattr(self, "_pane_items", {})
        for key in list(self.sub_panes):
            pl = self.sub_panes[key]
            if key not in self.selected:
                try:
                    self.chart.glw.removeItem(pl)
                except Exception:
                    pass
                del self.sub_panes[key]
                self._pane_items.pop(key, None)
                continue
            for it in self._pane_items.get(key, []):
                pl.removeItem(it)
            self._pane_items[key] = []

    def refresh(self):
        self._clear_items()
        self.states = {}
        ch = self.chart
        cs = ch.candles
        self._rebuild_chips()
        if not self.selected:
            self.status.hide()
            self.switchBtn.hide()
            return
        tip_rows = []
        for n, key in enumerate(self.selected):
            info = st.load_all()[key]
            sig, evs = self.engine.compute(key, cs)
            self._draw_lines(key, cs)
            self.states[key] = ss.position_state(sig)
            for it in build_markers(evs, cs, info, self._tip):
                ch.pricePlot.addItem(it)
                self.items.append(it)
        parts = []
        for key in self.selected:
            d, ago = self.states[key]
            name = st.load_all()[key].name
            parts.append(f"{name}：{tr('持多') if d > 0 else tr('持空') if d < 0 else tr('无信号')}" + (tr('，自 {v0} 根前', v0=ago) if d else ""))
        bad = [k for k in self.selected if st.load_all()[k].timeframe != ch.period]
        text = "　".join(parts)
        if self.hint:
            text = self.hint + "　" + text
        if bad:
            tf = st.load_all()[bad[0]].timeframe
            text += tr('\u3000（策略默认周期 {v0}，当前 {v1}）', v0=tf, v1=ch.period)
            self.switchBtn.setText(tr('切到 {v0}', v0=tf))
            self.switchBtn.show()
        else:
            self.switchBtn.hide()
        self.status.setText(text)
        self.status.show()

    def _draw_lines(self, key, cs):
        try:
            inst = st.create(key)
            lines = inst.indicator_lines(ss.candles_to_df(ss.confirmed_only(cs)))
        except Exception:
            return
        for ln in lines:
            y = np.asarray(ln["values"], float)
            it = pg.PlotDataItem(np.arange(len(y)), y, pen=pg.mkPen(ln.get("color", "#f0b90b"), width=1), connect="finite")
            it.setZValue(20)
            if ln.get("pane") == "main":
                self.chart.pricePlot.addItem(it)
                self.items.append(it)
            else:
                self._sub_pane(key).addItem(it)
                self._pane_items.setdefault(key, []).append(it)

    def _sub_pane(self, key):
        """副图按策略分面板：每个策略一个独立 PlotItem，X 轴与主图联动。"""
        if not hasattr(self, "sub_panes"):
            self.sub_panes = {}
        if key in self.sub_panes:
            return self.sub_panes[key]
        ch = self.chart
        row = 3 + len(self.sub_panes)
        while row in getattr(self, "_rows", {}).values():
            row += 1
        self._rows = getattr(self, "_rows", {})
        self._rows[key] = row
        pl = ch.glw.addPlot(row=row, col=0)
        pl.setXLink(ch.pricePlot)
        pl.setMouseEnabled(x=True, y=False)
        pl.hideButtons()
        pl.getAxis("left").hide()
        pl.getAxis("right").show()
        pl.getAxis("right").setWidth(70)
        pl.getAxis("bottom").hide()
        pl.setTitle(st.load_all()[key].name, size="9pt")
        ch.glw.ci.layout.setRowStretchFactor(row, 2)
        self.sub_panes[key] = pl
        return pl

    def _y(self, e, kind):
        c = self.chart.candles[e.index]
        rng = max(c.high - c.low, c.close * 0.002)
        return c.low - rng * 0.6 if kind == "open_long" else c.high + rng * 0.6

    @staticmethod
    def _tip(x, y, data):
        info, e = data
        t = datetime.fromtimestamp(e.ts / 1000).strftime("%Y-%m-%d %H:%M")
        return tr('{v0}\n{v1}  信号价 {v2:g}\n{v3}\n{v4}\n{v5}', v0=info.display_name, v1=ss.kind_text(e.kind), v2=e.price, v3=t, v4=e.fill_note, v5=info.rule[:60])
