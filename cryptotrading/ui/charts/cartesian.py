# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""直角坐标系图表：折线（平滑/面积/堆叠）、柱状（分组/堆叠/横向/正负）。"""
from __future__ import annotations
import math
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QPainter, QColor, QPen, QPainterPath, QLinearGradient, QBrush
from .base import ChartBase


def nice_ticks(lo: float, hi: float, n: int = 5) -> list[float]:
    if hi <= lo:
        hi = lo + 1
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = min((m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw), default=mag)
    start = math.floor(lo / step) * step
    out, v = [], start
    while v <= hi + step * 0.5 and len(out) < 50:
        out.append(round(v, 10)); v += step
    return out


def _fmt(v: float) -> str:
    return f"{v:g}" if abs(v) < 1e6 else f"{v:.3g}"


class CartesianChart(ChartBase):
    default_type = "line"

    def on_option(self):
        self._zoom = (0.0, 1.0)

    # ---- 数据 ----
    def horizontal(self) -> bool:
        xa = self.option.get("xAxis") or {}
        ya = self.option.get("yAxis") or {}
        return (ya.get("type") == "category") and xa.get("type") != "category"

    def categories(self) -> list[str]:
        for key in ("xAxis", "yAxis"):
            a = self.option.get(key) or {}
            if a.get("data"):
                return [str(c) for c in a["data"]]
        n = max((len(s.get("data", [])) for s in self.series()), default=0)
        return [str(i + 1) for i in range(n)]

    def _vals(self, s) -> list[float]:
        return [float(v) if v is not None else 0.0 for v in s.get("data", [])]

    def visible(self) -> list[int]:
        return [i for i in range(len(self.series())) if i not in self.hidden_series]

    def stacked(self) -> dict[int, tuple[list[float], list[float]]]:
        """返回 {系列索引: (base, top)}，按 stack 名累计；正负分开叠加。"""
        out, pos, neg = {}, {}, {}
        n = len(self.categories())
        for i in self.visible():
            s = self.series()[i]
            v = self._vals(s) + [0.0] * n
            st = s.get("stack")
            if st is None:
                out[i] = ([0.0] * n, v[:n])
                continue
            pp = pos.setdefault(st, [0.0] * n); nn = neg.setdefault(st, [0.0] * n)
            base, top = [], []
            for k in range(n):
                if v[k] >= 0:
                    base.append(pp[k]); pp[k] += v[k]; top.append(pp[k])
                else:
                    base.append(nn[k]); nn[k] += v[k]; top.append(nn[k])
            out[i] = (base, top)
        return out

    def value_range(self, st) -> tuple[float, float]:
        vals = [0.0] if any(self.series()[i].get("type", self.default_type) == "bar" for i in st) else []
        for b, t in st.values():
            vals += b + t
        lo, hi = min(vals, default=0.0), max(vals, default=1.0)
        for key in ("yAxis", "xAxis"):
            a = self.option.get(key) or {}
            if a.get("type") != "category":
                if "min" in a: lo = float(a["min"])
                if "max" in a: hi = float(a["max"])
        return lo, hi

    # ---- 绘制 ----
    def paint_body(self, p: QPainter, rect: QRectF, th: dict):
        st = self.stacked()
        cats = self.categories()
        n = max(len(cats), 1)
        lo, hi = self.value_range(st)
        ticks = nice_ticks(lo, hi)
        lo, hi = min(lo, ticks[0]), max(hi, ticks[-1])
        if hi == lo: hi = lo + 1
        horiz = self.horizontal()
        fm = p.fontMetrics()
        lab_w = max(fm.horizontalAdvance(_fmt(t)) for t in ticks) + 10
        cat_w = max(fm.horizontalAdvance(c) for c in cats) + 10
        left = (cat_w if horiz else lab_w) + 10
        plot = QRectF(rect.left() + left, rect.top() + 8, rect.width() - left - 20,
                      rect.height() - 8 - 28)
        self._plot = plot
        def vmap(v):
            f = (v - lo) / (hi - lo)
            return plot.left() + f * plot.width() if horiz else plot.bottom() - f * plot.height()
        def cmap(k):  # 类目中心
            f = (k + 0.5) / n
            return plot.top() + f * plot.height() if horiz else plot.left() + f * plot.width()
        self._vmap, self._cmap = vmap, cmap
        p.setFont(self.font())
        # 网格与数值轴
        for t in ticks:
            if t < lo or t > hi: continue
            pos = vmap(t)
            p.setPen(QPen(th["grid"], 1, Qt.DashLine))
            if horiz: p.drawLine(QPointF(pos, plot.top()), QPointF(pos, plot.bottom()))
            else: p.drawLine(QPointF(plot.left(), pos), QPointF(plot.right(), pos))
            p.setPen(th["sub"])
            if horiz:
                p.drawText(QRectF(pos - 30, plot.bottom() + 4, 60, 18), Qt.AlignCenter, _fmt(t))
            else:
                p.drawText(QRectF(plot.left() - lab_w - 4, pos - 9, lab_w, 18), Qt.AlignRight | Qt.AlignVCenter, _fmt(t))
        # 类目轴
        zero = vmap(0 if lo <= 0 <= hi else lo)
        p.setPen(QPen(th["axis"], 1))
        if horiz: p.drawLine(QPointF(zero, plot.top()), QPointF(zero, plot.bottom()))
        else: p.drawLine(QPointF(plot.left(), zero), QPointF(plot.right(), zero))
        step = max(1, math.ceil(n / max(1, int(plot.width() / 60)))) if not horiz else 1
        p.setPen(th["sub"])
        for k, c in enumerate(cats):
            if k % step: continue
            if horiz:
                p.drawText(QRectF(plot.left() - cat_w - 4, cmap(k) - 9, cat_w, 18), Qt.AlignRight | Qt.AlignVCenter, c)
            else:
                p.drawText(QRectF(cmap(k) - 40, plot.bottom() + 6, 80, 18), Qt.AlignCenter, c)
        # 系列
        p.save(); p.setClipRect(plot.adjusted(-2, -4, 2, 4))
        bars = [i for i in st if self.series()[i].get("type", self.default_type) == "bar"]
        groups = []  # 分组：无 stack 的各占一列，同 stack 共列
        for i in bars:
            key = self.series()[i].get("stack") or f"__{i}"
            if key not in groups: groups.append(key)
        slot = (plot.height() if horiz else plot.width()) / n
        bw = slot * 0.6 / max(len(groups), 1)
        for i in st:
            s = self.series()[i]; b, t = st[i]; col = self.color_of(i)
            if s.get("type", self.default_type) == "bar":
                gi = groups.index(s.get("stack") or f"__{i}")
                off = (gi - (len(groups) - 1) / 2) * bw
                for k in range(len(cats)):
                    if k >= len(b): break
                    a0, a1 = vmap(b[k]), vmap(t[k])
                    c = cmap(k) + off
                    r = QRectF(min(a0, a1), c - bw / 2, abs(a1 - a0), bw) if horiz else \
                        QRectF(c - bw / 2, min(a0, a1), bw, abs(a1 - a0))
                    p.setPen(Qt.NoPen); p.setBrush(col); p.drawRect(r)
            else:
                self._paint_line(p, s, b, t, col, vmap, cmap, len(cats), plot)
        p.restore()

    def _paint_line(self, p, s, base, top, col, vmap, cmap, n, plot):
        pts = [QPointF(cmap(k), vmap(top[k])) for k in range(min(n, len(top)))]
        if not pts: return
        path = self._path(pts, bool(s.get("smooth")))
        if s.get("areaStyle") is not None or s.get("area"):
            bp = [QPointF(cmap(k), vmap(base[k])) for k in range(len(pts))]
            area = QPainterPath(path)
            rev = self._path(bp[::-1], bool(s.get("smooth")))
            area.lineTo(rev.pointAtPercent(0)); area.connectPath(rev); area.closeSubpath()
            g = QLinearGradient(0, plot.top(), 0, plot.bottom())
            c1, c2 = QColor(col), QColor(col); c1.setAlpha(110); c2.setAlpha(15)
            g.setColorAt(0, c1); g.setColorAt(1, c2)
            p.setPen(Qt.NoPen); p.setBrush(QBrush(g)); p.drawPath(area)
        p.setPen(QPen(col, 2)); p.setBrush(Qt.NoBrush); p.drawPath(path)
        if s.get("showSymbol", len(pts) <= 40):
            p.setBrush(col)
            for q in pts: p.drawEllipse(q, 3, 3)

    @staticmethod
    def _path(pts, smooth):
        path = QPainterPath(pts[0])
        if not smooth or len(pts) < 3:
            for q in pts[1:]: path.lineTo(q)
            return path
        for k in range(len(pts) - 1):
            p0 = pts[k - 1] if k else pts[k]; p1 = pts[k]; p2 = pts[k + 1]
            p3 = pts[k + 2] if k + 2 < len(pts) else p2
            c1 = QPointF(p1.x() + (p2.x() - p0.x()) / 6, p1.y() + (p2.y() - p0.y()) / 6)
            c2 = QPointF(p2.x() - (p3.x() - p1.x()) / 6, p2.y() - (p3.y() - p1.y()) / 6)
            path.cubicTo(c1, c2, p2)
        return path

    # ---- tooltip ----
    def hover_index(self) -> int | None:
        if self._hover is None or not hasattr(self, "_plot") or not self._plot.contains(self._hover):
            return None
        n = len(self.categories())
        pl = self._plot
        f = (self._hover.y() - pl.top()) / pl.height() if self.horizontal() else (self._hover.x() - pl.left()) / pl.width()
        return max(0, min(n - 1, int(f * n)))

    def tooltip_lines(self):
        k = self.hover_index()
        if k is None: return None
        rows = []
        for i in self.visible():
            v = self._vals(self.series()[i])
            if k < len(v):
                rows.append((self.color_of(i), f"{self.legend_names()[i]}: {_fmt(v[k])}"))
        return self.categories()[k], rows


class LineChart(CartesianChart):
    default_type = "line"


class BarChart(CartesianChart):
    default_type = "bar"
