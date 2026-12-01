# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""雷达图、热力图、箱线图、漏斗图。"""
from __future__ import annotations
from cryptotrading.i18n import tr
import math
import numpy as np
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QPainter, QColor, QPen, QPolygonF
from .base import ChartBase
from .cartesian import nice_ticks, _fmt


class RadarChart(ChartBase):
    """radar.indicator=[{name,max}]；series[i].data=[{name,value:[...]}] 或 series[i].data=[[...]]。"""
    def rows(self):
        out = []
        for si, s in enumerate(self.series()):
            for d in s.get("data", []):
                v = d.get("value") if isinstance(d, dict) else d
                nm = d.get("name", s.get("name", f"s{si}")) if isinstance(d, dict) else s.get("name", f"s{si}")
                out.append((nm, [float(x) for x in v]))
        return out

    def legend_names(self): return [n for n, _ in self.rows()]
    def is_empty(self): return not self.rows() or not (self.option.get("radar") or {}).get("indicator")
    def indicators(self): return (self.option.get("radar") or {}).get("indicator", [])

    def point(self, cx, cy, r, k, n, frac):
        a = -math.pi / 2 + 2 * math.pi * k / n
        return QPointF(cx + math.cos(a) * r * frac, cy + math.sin(a) * r * frac)

    def polygon(self, vals, cx, cy, r):
        ind = self.indicators(); n = len(ind)
        pts = []
        for k in range(n):
            mx = float(ind[k].get("max") or 1)
            f = max(0.0, min(1.0, (vals[k] if k < len(vals) else 0) / mx))
            pts.append(self.point(cx, cy, r, k, n, f))
        return QPolygonF(pts)

    def paint_body(self, p, rect, th):
        ind = self.indicators(); n = len(ind)
        cx, cy = rect.center().x(), rect.center().y()
        r = min(rect.width(), rect.height()) / 2 - 30
        self._geo = (cx, cy, r)
        p.setFont(self.font())
        for lvl in range(1, 6):
            p.setPen(QPen(th["grid"])); p.setBrush(Qt.NoBrush)
            p.drawPolygon(QPolygonF([self.point(cx, cy, r, k, n, lvl / 5) for k in range(n)]))
        for k in range(n):
            p.setPen(QPen(th["grid"])); p.drawLine(QPointF(cx, cy), self.point(cx, cy, r, k, n, 1))
            q = self.point(cx, cy, r, k, n, 1.12)
            p.setPen(th["text"])
            p.drawText(QRectF(q.x() - 40, q.y() - 9, 80, 18), Qt.AlignCenter, str(ind[k].get("name", "")))
        area = self.option.get("fill", True)
        for i, (nm, vals) in enumerate(self.rows()):
            if i in self.hidden_series: continue
            c = self.color_of(i)
            poly = self.polygon(vals, cx, cy, r)
            fc = QColor(c); fc.setAlpha(70 if area else 0)
            p.setPen(QPen(c, 2)); p.setBrush(fc); p.drawPolygon(poly)
            p.setBrush(c)
            for j in range(poly.size()): p.drawEllipse(poly.at(j), 3, 3)

    def tooltip_lines(self):
        if self._hover is None or not hasattr(self, "_geo"): return None
        ind = self.indicators(); n = len(ind)
        cx, cy, r = self._geo
        best = None
        for k in range(n):
            q = self.point(cx, cy, r, k, n, 1)
            d = math.hypot(q.x() - self._hover.x(), q.y() - self._hover.y())
            if d < 40 and (best is None or d < best[0]): best = (d, k)
        if best is None: return None
        k = best[1]
        return str(ind[k].get("name", "")), [(self.color_of(i), f"{nm}: {_fmt(v[k])}")
                                            for i, (nm, v) in enumerate(self.rows()) if i not in self.hidden_series and k < len(v)]


def _lerp(c1: QColor, c2: QColor, t: float) -> QColor:
    return QColor(int(c1.red() + (c2.red() - c1.red()) * t), int(c1.green() + (c2.green() - c1.green()) * t),
                  int(c1.blue() + (c2.blue() - c1.blue()) * t))


DEFAULT_RANGE = ["#313695", "#74add1", "#ffffbf", "#f46d43", "#a50026"]


def color_scale(t: float, colors=None) -> QColor:
    cs = [QColor(c) for c in (colors or DEFAULT_RANGE)]
    t = max(0.0, min(1.0, t))
    if len(cs) == 1: return cs[0]
    x = t * (len(cs) - 1); i = min(int(x), len(cs) - 2)
    return _lerp(cs[i], cs[i + 1], x - i)


class HeatmapChart(ChartBase):
    """xAxis.data/yAxis.data 为类目；series[0].data=[[xi, yi, value]]；visualMap={min,max,inRange:{color:[..]}}；series[0].label.show 显示数值。"""
    def cells(self):
        s = self.series()
        return [d for d in s[0].get("data", []) if len(d) >= 3] if s else []

    def vrange(self):
        vm = self.option.get("visualMap") or {}
        vs = [float(d[2]) for d in self.cells()]
        lo = float(vm.get("min", min(vs) if vs else 0)); hi = float(vm.get("max", max(vs) if vs else 1))
        return lo, (hi if hi > lo else lo + 1)

    def color_for(self, v):
        lo, hi = self.vrange()
        vm = self.option.get("visualMap") or {}
        return color_scale((v - lo) / (hi - lo), (vm.get("inRange") or {}).get("color"))

    def paint_body(self, p, rect, th):
        xs = (self.option.get("xAxis") or {}).get("data", []); ys = (self.option.get("yAxis") or {}).get("data", [])
        nx = max(len(xs), 1 + max(int(d[0]) for d in self.cells())); ny = max(len(ys), 1 + max(int(d[1]) for d in self.cells()))
        p.setFont(self.font()); fm = p.fontMetrics()
        lw = max([fm.horizontalAdvance(str(y)) for y in ys] + [0]) + 10
        plot = QRectF(rect.left() + lw + 8, rect.top() + 6, rect.width() - lw - 60, rect.height() - 34)
        self._plot = plot; self._dims = (nx, ny)
        cw, ch = plot.width() / nx, plot.height() / ny
        show = (self.series()[0].get("label") or {}).get("show", False)
        for xi, yi, v in ((int(d[0]), int(d[1]), float(d[2])) for d in self.cells()):
            r = QRectF(plot.left() + xi * cw, plot.bottom() - (yi + 1) * ch, cw, ch)
            c = self.color_for(v)
            p.setPen(QPen(th["bg"], 1)); p.setBrush(c); p.drawRect(r)
            if show and cw > 28 and ch > 14:
                p.setPen(QColor("#000000") if c.lightness() > 140 else QColor("#ffffff"))
                p.drawText(r, Qt.AlignCenter, _fmt(round(v, 2)))
        p.setPen(th["sub"])
        for i, x in enumerate(xs):
            p.drawText(QRectF(plot.left() + i * cw, plot.bottom() + 4, cw, 18), Qt.AlignCenter, str(x))
        for j, y in enumerate(ys):
            p.drawText(QRectF(rect.left() + 4, plot.bottom() - (j + 1) * ch, lw, ch), Qt.AlignVCenter | Qt.AlignRight, str(y))
        # visualMap 色条
        lo, hi = self.vrange()
        bar = QRectF(plot.right() + 14, plot.top(), 12, plot.height())
        for k in range(40):
            seg = QRectF(bar.left(), bar.top() + bar.height() * k / 40, bar.width(), bar.height() / 40 + 1)
            p.fillRect(seg, self.color_for(hi - (hi - lo) * k / 39))
        p.setPen(th["sub"])
        p.drawText(QRectF(bar.right() + 3, bar.top() - 4, 40, 16), Qt.AlignLeft, _fmt(round(hi, 2)))
        p.drawText(QRectF(bar.right() + 3, bar.bottom() - 12, 40, 16), Qt.AlignLeft, _fmt(round(lo, 2)))

    def cell_at(self, pt):
        if not hasattr(self, "_plot") or not self._plot.contains(pt): return None
        nx, ny = self._dims
        xi = int((pt.x() - self._plot.left()) / (self._plot.width() / nx))
        yi = int((self._plot.bottom() - pt.y()) / (self._plot.height() / ny))
        return xi, yi

    def tooltip_lines(self):
        c = self.cell_at(self._hover)
        if c is None: return None
        for d in self.cells():
            if (int(d[0]), int(d[1])) == c:
                xs = (self.option.get("xAxis") or {}).get("data", []); ys = (self.option.get("yAxis") or {}).get("data", [])
                nm = f"{xs[c[0]] if c[0] < len(xs) else c[0]} / {ys[c[1]] if c[1] < len(ys) else c[1]}"
                return nm, [(self.color_for(float(d[2])), _fmt(round(float(d[2]), 4)))]
        return None


def box_stats(vals):
    """返回 (min_whisker, q1, median, q3, max_whisker, outliers)，须端点为 1.5*IQR 内最远值。"""
    a = np.sort(np.asarray([v for v in vals if v is not None and np.isfinite(v)], float))
    if a.size == 0: return None
    q1, med, q3 = np.percentile(a, [25, 50, 75])
    iqr = q3 - q1
    lo_f, hi_f = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    inside = a[(a >= lo_f) & (a <= hi_f)]
    out = a[(a < lo_f) | (a > hi_f)]
    return float(inside.min()), float(q1), float(med), float(q3), float(inside.max()), out.tolist()


class BoxplotChart(ChartBase):
    """xAxis.data 为类目；series[0].data=[原始数值列表,...]（每类一组）。"""
    def groups(self):
        s = self.series()
        return [box_stats(g) for g in (s[0].get("data", []) if s else [])]

    def paint_body(self, p, rect, th):
        gs = self.groups(); xs = (self.option.get("xAxis") or {}).get("data", [])
        vals = [v for g in gs if g for v in (g[0], g[4], *g[5])]
        lo, hi = min(vals), max(vals)
        t = nice_ticks(lo, hi); lo, hi = min(lo, t[0]), max(hi, t[-1])
        if hi <= lo: hi = lo + 1
        p.setFont(self.font()); fm = p.fontMetrics()
        lw = max(fm.horizontalAdvance(_fmt(v)) for v in t) + 10
        plot = QRectF(rect.left() + lw + 10, rect.top() + 8, rect.width() - lw - 30, rect.height() - 36)
        self._plot = plot
        my = lambda v: plot.bottom() - (v - lo) / (hi - lo) * plot.height()
        for v in t:
            p.setPen(QPen(th["grid"])); p.drawLine(QPointF(plot.left(), my(v)), QPointF(plot.right(), my(v)))
            p.setPen(th["sub"]); p.drawText(QRectF(rect.left(), my(v) - 9, lw + 4, 18), Qt.AlignRight | Qt.AlignVCenter, _fmt(v))
        n = len(gs); cw = plot.width() / max(n, 1); bw = min(cw * 0.5, 60)
        self._boxes = []
        for i, g in enumerate(gs):
            cx = plot.left() + cw * (i + 0.5)
            self._boxes.append((cx - bw / 2, cx + bw / 2, i))
            p.setPen(th["sub"])
            if i < len(xs): p.drawText(QRectF(cx - cw / 2, plot.bottom() + 4, cw, 18), Qt.AlignCenter, str(xs[i]))
            if not g: continue
            c = self.color_of(0)
            fc = QColor(c); fc.setAlpha(90)
            p.setPen(QPen(c, 1.5)); p.setBrush(fc)
            p.drawRect(QRectF(cx - bw / 2, my(g[3]), bw, my(g[1]) - my(g[3])))
            p.drawLine(QPointF(cx - bw / 2, my(g[2])), QPointF(cx + bw / 2, my(g[2])))
            p.drawLine(QPointF(cx, my(g[3])), QPointF(cx, my(g[4]))); p.drawLine(QPointF(cx, my(g[1])), QPointF(cx, my(g[0])))
            p.drawLine(QPointF(cx - bw / 4, my(g[4])), QPointF(cx + bw / 4, my(g[4])))
            p.drawLine(QPointF(cx - bw / 4, my(g[0])), QPointF(cx + bw / 4, my(g[0])))
            p.setBrush(Qt.NoBrush)
            for o in g[5]: p.drawEllipse(QPointF(cx, my(o)), 3, 3)

    def tooltip_lines(self):
        for x0, x1, i in getattr(self, "_boxes", []):
            if x0 <= self._hover.x() <= x1:
                g = self.groups()[i]
                if not g: return None
                xs = (self.option.get("xAxis") or {}).get("data", [])
                c = self.color_of(0)
                return str(xs[i] if i < len(xs) else i), [(c, f"{k}: {_fmt(round(v, 4))}") for k, v in
                        zip([tr("最大"), "Q3", tr("中位"), "Q1", tr("最小")], [g[4], g[3], g[2], g[1], g[0]])] + \
                       ([(c, tr('离群点: {v0}', v0=len(g[5])))] if g[5] else [])
        return None


class FunnelChart(ChartBase):
    """series[0].data=[{name,value}]，按值缩放宽度，居中排列；sort: descending(默认)/ascending/none。"""
    def items(self):
        s = self.series()
        d = [x for x in (s[0].get("data", []) if s else [])]
        sort = (s[0].get("sort", "descending") if s else "descending")
        if sort == "descending": d = sorted(d, key=lambda x: -float(x["value"]))
        elif sort == "ascending": d = sorted(d, key=lambda x: float(x["value"]))
        return d

    def is_empty(self): return not self.items()
    def legend_names(self): return [str(d.get("name", i)) for i, d in enumerate(self.items())]

    def color_of(self, i):
        c = self.items()[i].get("color") if i < len(self.items()) else None
        pal = self.palette()
        return QColor(c or pal[i % len(pal)])

    def layout(self, rect: QRectF):
        its = self.items(); vis = [i for i in range(len(its)) if i not in self.hidden_series]
        if not vis: return []
        mx = max(float(its[i]["value"]) for i in vis) or 1
        W = rect.width() * 0.8; left = rect.left() + rect.width() * 0.1
        gap = 3; h = (rect.height() - 16 - gap * (len(vis) - 1)) / len(vis)
        out = []
        for k, i in enumerate(vis):
            w0 = W * float(its[i]["value"]) / mx
            nxt = W * float(its[vis[k + 1]]["value"]) / mx if k + 1 < len(vis) else w0 * 0.7
            y = rect.top() + 8 + k * (h + gap)
            out.append((i, y, h, w0, nxt, left + W / 2))
        return out

    def paint_body(self, p, rect, th):
        self._rows = self.layout(rect)
        its = self.items(); p.setFont(self.font())
        for i, y, h, w0, w1, cx in self._rows:
            poly = QPolygonF([QPointF(cx - w0 / 2, y), QPointF(cx + w0 / 2, y), QPointF(cx + w1 / 2, y + h), QPointF(cx - w1 / 2, y + h)])
            p.setPen(Qt.NoPen); p.setBrush(self.color_of(i)); p.drawPolygon(poly)
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(cx - 100, y, 200, h), Qt.AlignCenter, f"{its[i].get('name', i)}  {_fmt(float(its[i]['value']))}")

    def tooltip_lines(self):
        its = self.items()
        for i, y, h, *_ in getattr(self, "_rows", []):
            if y <= self._hover.y() <= y + h:
                tot = float(its[0]["value"]) or 1
                v = float(its[i]["value"])
                return str(its[i].get("name", i)), [(self.color_of(i), f"{_fmt(v)} ({v / tot * 100:.1f}%)")]
        return None
