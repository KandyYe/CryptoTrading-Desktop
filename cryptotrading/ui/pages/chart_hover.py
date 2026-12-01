# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""可复用的 pyqtgraph 十字光标 + 悬停数值提示。

用法::

    hover = ChartHover(plot_widget)
    hover.set_series([HoverSeries("持仓量", xs, ys, "#3b82f6", fmt_abbr("BTC"))])

- 鼠标移入绘图区：竖线 + 横线十字光标，吸附到最近的数据点并高亮；
- 提示框显示该点本地时间（yyyy-MM-dd HH:mm）与各序列数值（多序列每行带颜色标记）；
- 鼠标离开绘图区时全部隐藏；
- ``apply_theme(dark)`` 切换深浅配色；``hover_at_x(x)`` 可程序化定位（截图/测试）。
x 轴单位为秒级 Unix 时间戳（与 pg.DateAxisItem 一致）。
"""
from __future__ import annotations

import bisect
import html
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Sequence

import pyqtgraph as pg
from PySide6.QtCore import QEvent, QObject, QPointF, Qt

Formatter = Callable[[float], str]


# ---------------- 数值格式 ----------------
def fmt_time(ts: float) -> str:
    """秒级时间戳 → 本地时间 yyyy-MM-dd HH:mm。"""
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def abbr(v: float, digits: int = 2) -> str:
    """千分位 / K / M / B 缩写：82345 → 82.35K。"""
    a = abs(v)
    for base, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if a >= base:
            return f"{v / base:,.{digits}f}{suf}"
    return f"{v:,.{digits}f}"


def fmt_pct4(v: float) -> str:
    """v 已是百分数（0.0123 表示 0.0123%）。"""
    return f"{v:+.4f}%"


def fmt_ratio2(v: float) -> str:
    return f"{v:.2f}"


def fmt_abbr(unit: str = "") -> Formatter:
    """缩写 + 千分位完整值，如 “82.35K BTC（82,345.12）”。"""
    def f(v: float) -> str:
        u = f" {unit}" if unit else ""
        short = abbr(v)
        full = f"{v:,.2f}"
        return f"{short}{u}" if short == full else f"{short}{u}（{full}）"
    return f


class ValueAxis(pg.AxisItem):
    """Y 轴刻度格式化（缩写或固定小数位）。"""

    def __init__(self, fmt: Formatter, orientation: str = "left", **kw):
        super().__init__(orientation, **kw)
        self._fmt = fmt

    def tickStrings(self, values, scale, spacing):  # noqa: N802 (pyqtgraph API)
        return [self._fmt(v * scale) for v in values]


def axis_abbr(v: float) -> str:
    return abbr(v, 1) if abs(v) >= 1e3 else f"{v:g}"


def axis_pct(v: float) -> str:
    return f"{v:.3f}%"


def axis_ratio(v: float) -> str:
    return f"{v:.2f}"


# ---------------- 悬停辅助 ----------------
@dataclass
class HoverSeries:
    name: str
    xs: Sequence[float]
    ys: Sequence[float]
    color: str = "#3b82f6"
    fmt: Formatter = field(default=lambda v: f"{v:,.4g}")


THEMES = {
    True: dict(line="#8b919c", bg=(32, 35, 43, 235), border="#4a4f5a", text="#e6e8eb", sub="#9aa0a6",
               spot_edge="#ffffff"),
    False: dict(line="#7a7f87", bg=(255, 255, 255, 240), border="#cfd3d9", text="#1f2328", sub="#5f6670",
                spot_edge="#1f2328"),
}


class ChartHover(QObject):
    def __init__(self, plot: pg.PlotWidget, dark: bool = False):
        super().__init__(plot)
        self.plot = plot
        self.vb = plot.getPlotItem().getViewBox()
        self.series: list[HoverSeries] = []
        self.index: int | None = None
        self._text = ""
        self.vLine = pg.InfiniteLine(angle=90, movable=False)
        self.hLine = pg.InfiniteLine(angle=0, movable=False)
        self.spots = pg.ScatterPlotItem(size=9, pxMode=True)
        self.label = pg.TextItem(anchor=(0, 0))
        for it in (self.vLine, self.hLine, self.spots, self.label):
            it.setZValue(1000)
        self.label.setZValue(1001)
        self._attach()
        self.apply_theme(dark)
        self.hide()
        plot.scene().sigMouseMoved.connect(self.on_mouse_moved)
        # 视图范围/尺寸变化（自动缩放、拖拽、窗口缩放）时重新摆放提示框
        self.vb.sigRangeChanged.connect(self._relayout)
        self.vb.sigResized.connect(self._relayout)
        plot.installEventFilter(self)
        plot.viewport().installEventFilter(self)

    # ---- 生命周期 ----
    def _attach(self):
        items = self.plot.getPlotItem().items
        for it in (self.vLine, self.hLine, self.spots, self.label):
            if it not in items:
                self.plot.addItem(it, ignoreBounds=True)

    def set_series(self, series: list[HoverSeries]):
        """设置可悬停的序列（plot.clear() 之后调用会自动重新挂载光标元素）。"""
        self.series = [s for s in series if len(s.xs)]
        self._attach()
        self.hide()

    def apply_theme(self, dark: bool):
        self.theme = THEMES[bool(dark)]
        pen = pg.mkPen(self.theme["line"], width=1, style=Qt.PenStyle.DashLine)
        self.vLine.setPen(pen)
        self.hLine.setPen(pen)
        self.label.fill = pg.mkBrush(*self.theme["bg"])
        self.label.border = pg.mkPen(self.theme["border"])
        if self.index is not None:
            self._update(self.index, None)

    def hide(self):
        self.index = None
        self._text = ""
        for it in (self.vLine, self.hLine, self.spots, self.label):
            it.setVisible(False)

    def eventFilter(self, obj, ev):  # noqa: N802
        if ev.type() == QEvent.Type.Leave:
            self.hide()
        return False

    # ---- 交互 ----
    def text(self) -> str:
        """当前提示的纯文本（测试用）。"""
        return self._text

    def nearest_index(self, x: float) -> int | None:
        if not self.series:
            return None
        xs = self.series[0].xs
        i = bisect.bisect_left(xs, x)
        if i <= 0:
            return 0
        if i >= len(xs):
            return len(xs) - 1
        return i if xs[i] - x < x - xs[i - 1] else i - 1

    def on_mouse_moved(self, pos):
        if isinstance(pos, (tuple, list)):  # SignalProxy 兼容
            pos = pos[0]
        if not self.series or not self.vb.sceneBoundingRect().contains(pos):
            self.hide()
            return
        p = self.vb.mapSceneToView(pos)
        i = self.nearest_index(p.x())
        if i is None:
            self.hide()
            return
        self._update(i, p.y())

    def hover_at_x(self, x: float):
        """把光标定位到最接近 x 的数据点（截图/测试用）。"""
        i = self.nearest_index(x)
        if i is not None:
            self._update(i, None)
        return i

    def hover_index(self, i: int):
        if self.series:
            self._update(max(0, min(i, len(self.series[0].xs) - 1)), None)

    def _update(self, i: int, mouse_y: float | None):
        self.index = i
        x0 = self.series[0].xs[i]
        pts, rows_html, rows_txt = [], [], []
        for s in self.series:
            j = i if s is self.series[0] else self._nearest_in(s.xs, x0)
            y = s.ys[j]
            pts.append({"pos": (s.xs[j], y), "brush": pg.mkBrush(s.color),
                        "pen": pg.mkPen(self.theme["spot_edge"], width=1.2)})
            val = s.fmt(y)
            rows_txt.append(f"{s.name}: {val}")
            rows_html.append(
                f'<span style="color:{s.color}">●</span> '
                f'<span style="color:{self.theme["sub"]}">{html.escape(s.name)}</span> '
                f'<b style="color:{self.theme["text"]}">{html.escape(val)}</b>')
        t = fmt_time(x0)
        self._text = "\n".join([t, *rows_txt])
        self.label.setHtml(
            f'<div style="color:{self.theme["text"]};font-size:9pt">{t}<br>' + "<br>".join(rows_html) + "</div>")
        self.spots.setData(pts)
        self.vLine.setPos(x0)
        self.hLine.setPos(mouse_y if mouse_y is not None else pts[0]["pos"][1])
        self._place_label(x0)
        for it in (self.vLine, self.hLine, self.spots, self.label):
            it.setVisible(True)

    @staticmethod
    def _nearest_in(xs, x) -> int:
        i = bisect.bisect_left(xs, x)
        if i <= 0:
            return 0
        if i >= len(xs):
            return len(xs) - 1
        return i if xs[i] - x < x - xs[i - 1] else i - 1

    def _relayout(self, *_):
        if self.index is not None and self.series:
            self._place_label(self.series[0].xs[self.index])

    def _place_label(self, x0: float):
        (xmin, xmax), (ymin, ymax) = self.vb.viewRange()
        # 光标在左半边 → 提示框放右上角，反之放左上角，避免遮挡
        dx, dy = self.vb.viewPixelSize()
        if x0 < (xmin + xmax) / 2:
            self.label.setAnchor((1, 0))
            self.label.setPos(QPointF(xmax - 6 * dx, ymax - 4 * dy))
        else:
            self.label.setAnchor((0, 0))
            self.label.setPos(QPointF(xmin + 6 * dx, ymax - 4 * dy))
