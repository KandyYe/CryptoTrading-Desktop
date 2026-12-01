# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""饼图（普通/环形/南丁格尔玫瑰）、直方图（自动分箱）、散点/气泡图。"""
from __future__ import annotations
import math
import numpy as np
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QPainter, QColor, QPen
from cryptotrading.i18n import tr
from .base import ChartBase
from .cartesian import BarChart, nice_ticks, _fmt


def _pct(v, base: float, default: float) -> float:
    if v is None: return default
    if isinstance(v, str) and v.endswith("%"): return float(v[:-1]) / 100 * base
    return float(v)


class PieChart(ChartBase):
    def on_option(self):
        self._hover_idx = None

    def items(self) -> list[dict]:
        s = self.series()
        return list(s[0].get("data", [])) if s else []

    def is_empty(self) -> bool:
        return not self.items()

    def legend_names(self):
        return [str(d.get("name", i)) for i, d in enumerate(self.items())]

    def color_of(self, i):
        d = self.items()
        c = d[i].get("color") if i < len(d) else None
        p = self.palette()
        return QColor(c or p[i % len(p)])

    def slices(self) -> list[tuple[int, float, float, float]]:
        """[(索引, 起始角度(度,顺时针自12点), 跨度, 占比)]，隐藏项不计。"""
        its = self.items()
        vis = [i for i in range(len(its)) if i not in self.hidden_series and float(its[i].get("value", 0)) > 0]
        tot = sum(float(its[i]["value"]) for i in vis)
        out, a = [], 0.0
        for i in vis:
            f = float(its[i]["value"]) / tot
            out.append((i, a, f * 360, f)); a += f * 360
        return out

    def geometry(self, rect: QRectF):
        s = self.series()[0]
        c = s.get("center", ["50%", "50%"])
        base = min(rect.width(), rect.height()) / 2 - 14
        cx = rect.left() + _pct(c[0], rect.width(), rect.width() / 2)
        cy = rect.top() + _pct(c[1], rect.height(), rect.height() / 2)
        r = s.get("radius", "70%")
        r0, r1 = (r if isinstance(r, (list, tuple)) else [0, r])
        return cx, cy, _pct(r0, base, 0), _pct(r1, base, base * 0.7), base

    def slice_radius(self, k: int, n: int, r0: float, r1: float) -> float:
        if self.series()[0].get("roseType") and n:
            vals = [float(self.items()[i]["value"]) for i, *_ in self.slices()]
            mx = max(vals)
            v = float(self.items()[self.slices()[k][0]]["value"])
            return r0 + (r1 - r0) * (math.sqrt(v / mx) if self.series()[0]["roseType"] == "area" or True else v / mx)
        return r1

    def paint_body(self, p, rect, th):
        cx, cy, r0, r1, base = self.geometry(rect)
        self._geo = (cx, cy, r0, r1)
        sl = self.slices()
        self._sl_cache = sl
        p.setFont(self.font())
        for k, (i, a, span, f) in enumerate(sl):
            r = self.slice_radius(k, len(sl), r0, r1)
            mid = math.radians(a + span / 2)
            dx, dy = (math.sin(mid), -math.cos(mid))
            off = 8 if i == self._hover_idx else 0
            c = QColor(self.color_of(i))
            ox, oy = cx + dx * off, cy + dy * off
            ring = QRectF(ox - r, oy - r, 2 * r, 2 * r)
            from PySide6.QtGui import QPainterPath
            path = QPainterPath()
            path.arcMoveTo(ring, 90 - a)
            path.arcTo(ring, 90 - a, -span)
            if r0 > 0:
                inner = QRectF(ox - r0, oy - r0, 2 * r0, 2 * r0)
                path.arcTo(inner, 90 - a - span, span)
            else:
                path.lineTo(ox, oy)
            path.closeSubpath()
            p.setPen(QPen(th["bg"], 1.5)); p.setBrush(c); p.drawPath(path)
            if span > 12:
                lr = (r + r0) / 2 if r0 > 0 and r < base * 0.5 else r + 14
                inside = lr < r
                tx, ty = ox + dx * (lr if inside else r + 12), oy + dy * (lr if inside else r + 12)
                p.setPen(QColor("#ffffff") if inside else th["text"])
                txt = f"{f * 100:.1f}%"
                w = p.fontMetrics().horizontalAdvance(txt) + 6
                p.drawText(QRectF(tx - w / 2 if inside or abs(dx) < .3 else (tx if dx > 0 else tx - w), ty - 9, w, 18),
                           Qt.AlignCenter, txt)

    def index_at(self, pt: QPointF):
        if not hasattr(self, "_geo"): return None
        cx, cy, r0, r1 = self._geo
        dx, dy = pt.x() - cx, pt.y() - cy
        d = math.hypot(dx, dy)
        if d > r1 + 1 or d < r0: return None
        ang = (math.degrees(math.atan2(dx, -dy)) + 360) % 360
        for i, a, span, _ in self._sl_cache:
            if a <= ang < a + span: return i
        return None

    def mouseMoveEvent(self, e):
        self._hover_idx = self.index_at(e.position())
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):
        self._hover_idx = None
        super().leaveEvent(e)

    def tooltip_lines(self):
        i = self._hover_idx
        if i is None: return None
        d = self.items()[i]
        f = next((x[3] for x in self._sl_cache if x[0] == i), 0)
        return str(self.series()[0].get("name", "")) or str(d.get("name", "")), \
            [(self.color_of(i), f"{d.get('name', i)}: {_fmt(float(d['value']))} ({f * 100:.1f}%)")]


def auto_bins(data, method: str = "sturges") -> int:
    a = np.asarray([x for x in data if x is not None and np.isfinite(x)], float)
    n = a.size
    if n < 2: return 1
    if method == "fd":
        iqr = np.subtract(*np.percentile(a, [75, 25]))
        h = 2 * iqr * n ** (-1 / 3)
        if h > 0 and a.max() > a.min():
            return max(1, int(math.ceil((a.max() - a.min()) / h)))
    return max(1, int(math.ceil(math.log2(n) + 1)))


def histogram(data, bins: int | str | None = None):
    a = np.asarray([x for x in data if x is not None and np.isfinite(x)], float)
    if a.size == 0: return [], []
    nb = bins if isinstance(bins, int) else auto_bins(a, "fd" if bins == "fd" else "sturges")
    counts, edges = np.histogram(a, bins=max(1, nb))
    return counts.tolist(), edges.tolist()


class Histogram(BarChart):
    """series[0].data 为原始数值；series[0].bins 为整数或 'sturges'/'fd'（默认 sturges）。"""
    def set_option(self, option: dict):
        self._raw_opt = dict(option or {})
        opt = dict(self._raw_opt)
        ss = opt.get("series") or []
        if ss:
            s0 = dict(ss[0] if isinstance(ss, list) else ss)
            counts, edges = histogram(s0.get("data", []), s0.get("bins"))
            self.counts, self.edges = counts, edges
            s0["data"] = counts; s0["type"] = "bar"
            opt["series"] = [s0]
            opt["xAxis"] = {"type": "category",
                            "data": [_fmt(round((edges[k] + edges[k + 1]) / 2, 2)) for k in range(len(counts))]}
        super().set_option(opt)

    def set_bins(self, bins):
        o = dict(self._raw_opt)
        ss = o["series"]; s0 = dict(ss[0] if isinstance(ss, list) else ss); s0["bins"] = bins
        o["series"] = [s0]
        self.set_option(o)


class ScatterChart(ChartBase):
    """series[i].data = [[x, y] 或 [x, y, size]]；有 size 时为气泡图（symbolSize 为最大半径）。"""
    def visible(self): return [i for i in range(len(self.series())) if i not in self.hidden_series]

    def points(self, i):
        return [d for d in self.series()[i].get("data", []) if len(d) >= 2]

    def ranges(self):
        xs, ys = [], []
        for i in self.visible():
            for d in self.points(i): xs.append(float(d[0])); ys.append(float(d[1]))
        def rg(v, key):
            lo, hi = (min(v), max(v)) if v else (0, 1)
            a = self.option.get(key) or {}
            lo = float(a.get("min", lo)); hi = float(a.get("max", hi))
            t = nice_ticks(lo, hi)
            return min(lo, t[0]), max(hi, t[-1]), t
        return rg(xs, "xAxis"), rg(ys, "yAxis")

    def paint_body(self, p, rect, th):
        (x0, x1, xt), (y0, y1, yt) = self.ranges()
        x1 = x1 if x1 > x0 else x0 + 1; y1 = y1 if y1 > y0 else y0 + 1
        fm = p.fontMetrics()
        lw = max(fm.horizontalAdvance(_fmt(t)) for t in yt) + 10
        plot = QRectF(rect.left() + lw + 10, rect.top() + 8, rect.width() - lw - 30, rect.height() - 36)
        self._plot = plot
        mx = lambda v: plot.left() + (v - x0) / (x1 - x0) * plot.width()
        my = lambda v: plot.bottom() - (v - y0) / (y1 - y0) * plot.height()
        self._mx, self._my = mx, my
        p.setFont(self.font())
        for t in yt:
            if t < y0 or t > y1: continue
            p.setPen(QPen(th["grid"], 1, Qt.DashLine)); p.drawLine(QPointF(plot.left(), my(t)), QPointF(plot.right(), my(t)))
            p.setPen(th["sub"]); p.drawText(QRectF(plot.left() - lw - 4, my(t) - 9, lw, 18), Qt.AlignRight | Qt.AlignVCenter, _fmt(t))
        for t in xt:
            if t < x0 or t > x1: continue
            p.setPen(th["sub"]); p.drawText(QRectF(mx(t) - 30, plot.bottom() + 6, 60, 18), Qt.AlignCenter, _fmt(t))
        p.setPen(QPen(th["axis"], 1)); p.drawLine(plot.bottomLeft(), plot.bottomRight())
        p.save(); p.setClipRect(plot.adjusted(-6, -6, 6, 6))
        for i in self.visible():
            pts = self.points(i); s = self.series()[i]
            maxsz = max([abs(float(d[2])) for d in pts if len(d) > 2] or [1]) or 1
            base = float(s.get("symbolSize", 18 if maxsz != 1 or any(len(d) > 2 for d in pts) else 5))
            c = QColor(self.color_of(i)); c.setAlpha(170 if any(len(d) > 2 for d in pts) else 220)
            p.setPen(QPen(self.color_of(i), 1)); p.setBrush(c)
            for d in pts:
                r = base * math.sqrt(abs(float(d[2])) / maxsz) if len(d) > 2 else base
                p.drawEllipse(QPointF(mx(float(d[0])), my(float(d[1]))), r, r)
        p.restore()

    def sizes(self, i, d):
        return d[2] if len(d) > 2 else None

    def nearest(self):
        if self._hover is None or not hasattr(self, "_mx"): return None
        best, bd = None, 18.0
        for i in self.visible():
            for d in self.points(i):
                dist = math.hypot(self._mx(float(d[0])) - self._hover.x(), self._my(float(d[1])) - self._hover.y())
                if dist < bd: best, bd = (i, d), dist
        return best

    def tooltip_lines(self):
        n = self.nearest()
        if not n: return None
        i, d = n
        rows = [(self.color_of(i), f"x: {_fmt(float(d[0]))}   y: {_fmt(float(d[1]))}")]
        if len(d) > 2: rows.append((self.color_of(i), tr('大小: {v0}', v0=_fmt(float(d[2])))))
        return self.legend_names()[i], rows
