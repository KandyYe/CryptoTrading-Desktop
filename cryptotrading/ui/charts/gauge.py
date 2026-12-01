# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""仪表盘 GaugeChart：起止角度、分段彩色轴线、刻度、多指针、进度环、数值动画。

option 示例（ECharts 子集）：
{"series":[{"type":"gauge","min":0,"max":100,"startAngle":225,"endAngle":-45,
  "splitNumber":10,"unit":"%","progress":False,
  "axisLine":{"colors":[[0.3,"#ee6666"],[0.7,"#fac858"],[1,"#91cc75"]]},
  "data":[{"name":"恐慌贪婪","value":55}]}]}
角度约定：与 ECharts 相同，0°为正右，逆时针为正；startAngle→endAngle 顺时针扫过。
"""
from __future__ import annotations
from cryptotrading.i18n import tr
import math
from PySide6.QtCore import Qt, QRectF, QPointF, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QPainter, QColor, QPen, QPainterPath, QFont
from .base import ChartBase

DEFAULT_COLORS = [[0.3, "#ee6666"], [0.7, "#fac858"], [1.0, "#91cc75"]]


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def value_to_angle(v: float, vmin: float, vmax: float, start: float, end: float) -> float:
    """数值 -> ECharts 角度（越界钳制）。"""
    if vmax == vmin:
        return start
    f = (clamp(v, min(vmin, vmax), max(vmin, vmax)) - vmin) / (vmax - vmin)
    return start + (end - start) * f


def segment_color(f: float, colors) -> str:
    """比例 f(0-1) 所在分段颜色；colors=[[上界, 颜色],...]。"""
    f = clamp(f, 0.0, 1.0)
    for ub, c in colors:
        if f <= ub:
            return c
    return colors[-1][1]


class GaugeChart(ChartBase):
    def on_option(self):
        s = self._s()
        vals = [float(d.get("value", 0)) for d in s.get("data", [])]
        self._anim_vals = list(getattr(self, "_shown", [])) if len(getattr(self, "_shown", [])) == len(vals) else list(vals)
        self._target = vals
        if getattr(self, "_shown", None) is not None and len(self._shown) == len(vals) and self._shown != vals \
                and s.get("animation", True):
            self._start_anim()
        else:
            self._shown = list(vals)

    def _s(self) -> dict:
        s = self.series()
        return s[0] if s else {}

    def is_empty(self) -> bool:
        return not self._s().get("data")

    def legend_names(self):
        return [str(d.get("name", i)) for i, d in enumerate(self._s().get("data", []))]

    def _start_anim(self):
        a0 = list(self._anim_vals); a1 = list(self._target)
        if hasattr(self, "_anim") and self._anim:
            self._anim.stop()
        an = QVariantAnimation(self)
        an.setStartValue(0.0); an.setEndValue(1.0); an.setDuration(500)
        an.setEasingCurve(QEasingCurve.OutCubic)

        def step(t):
            self._shown = [x + (y - x) * t for x, y in zip(a0, a1)]
            self.update()
        an.valueChanged.connect(step)
        an.finished.connect(lambda: setattr(self, "_shown", list(a1)))
        self._anim = an
        an.start()

    def params(self):
        s = self._s()
        return (float(s.get("min", 0)), float(s.get("max", 100)),
                float(s.get("startAngle", 225)), float(s.get("endAngle", -45)))

    def colors(self):
        return (self._s().get("axisLine") or {}).get("colors") or DEFAULT_COLORS

    def angle_of(self, v):
        return value_to_angle(v, *self.params())

    def paint_body(self, p: QPainter, rect: QRectF, th: dict):
        s = self._s()
        vmin, vmax, a0, a1 = self.params()
        shown = getattr(self, "_shown", [])
        data = s.get("data", [])
        half = abs(a1 - a0) <= 200
        c = QPointF(rect.center().x(), rect.center().y() if not half else rect.bottom() - 70)
        R = min(rect.width(), rect.height()) / 2 - 18
        if half:
            R = max(30.0, min(rect.width() / 2 - 18, rect.height() - 90))
        width = max(8.0, R * 0.14)
        r_mid = R - width / 2
        arc = QRectF(c.x() - r_mid, c.y() - r_mid, 2 * r_mid, 2 * r_mid)
        progress = bool(s.get("progress"))

        def draw_arc(f0, f1, col, w):
            pen = QPen(QColor(col), w, Qt.SolidLine, Qt.FlatCap if not progress else Qt.RoundCap)
            p.setPen(pen)
            sa = a0 + (a1 - a0) * f0
            span = (a1 - a0) * (f1 - f0)
            p.drawArc(arc, int(sa * 16), int(span * 16))

        if progress:
            draw_arc(0, 1, th["grid"], width)
            for i, v in enumerate(shown):
                f = (clamp(v, vmin, vmax) - vmin) / ((vmax - vmin) or 1)
                col = self.color_of(i) if not s.get("axisLine", {}).get("colors") else QColor(segment_color(f, self.colors()))
                if f > 0:
                    draw_arc(0, f, col, width)
        else:
            prev = 0.0
            for ub, col in self.colors():
                draw_arc(prev, ub, col, width)
                prev = ub
        # 刻度
        n = int(s.get("splitNumber", 10)); sub = int(s.get("subSplit", 5))
        p.setFont(self.font())
        fm = p.fontMetrics()
        for k in (range(n * sub + 1) if n > 0 and sub > 0 else []):
            f = k / (n * sub)
            ang = math.radians(a0 + (a1 - a0) * f)
            major = k % sub == 0
            ln = 9 if major else 4
            ro = R - width - 3
            ri = ro - ln
            dx, dy = math.cos(ang), -math.sin(ang)
            p.setPen(QPen(th["axis"], 2 if major else 1))
            p.drawLine(QPointF(c.x() + dx * ro, c.y() + dy * ro), QPointF(c.x() + dx * ri, c.y() + dy * ri))
            if major and s.get("axisLabel", True):
                val = vmin + (vmax - vmin) * f
                t = _fmtv(val)
                rl = ri - 12
                p.setPen(th["sub"])
                p.drawText(QRectF(c.x() + dx * rl - 20, c.y() + dy * rl - 8, 40, 16), Qt.AlignCenter, t)
        # 指针
        if not progress:
            for i, v in enumerate(shown):
                ang = math.radians(self.angle_of(v))
                L = R - width - 14
                dx, dy = math.cos(ang), -math.sin(ang)
                nx, ny = -dy, dx
                path = QPainterPath()
                path.moveTo(QPointF(c.x() + dx * L, c.y() + dy * L))
                path.lineTo(QPointF(c.x() + nx * 4, c.y() + ny * 4))
                path.lineTo(QPointF(c.x() - nx * 4, c.y() - ny * 4))
                path.closeSubpath()
                col = self.color_of(i) if len(shown) > 1 else th["text"]
                p.setPen(Qt.NoPen); p.setBrush(col)
                p.drawPath(path)
            p.setBrush(th["text"]); p.drawEllipse(c, 5, 5)
        # 中心数值
        unit = s.get("unit", "")
        f = QFont(self.font()); f.setPointSize(max(12, int(R / 6))); f.setBold(True)
        p.setFont(f)
        for i, v in enumerate(shown[:3]):
            col = self.color_of(i) if len(shown) > 1 else th["text"]
            if progress and len(shown) == 1:
                col = th["text"]
            y = c.y() + R * (0.30 if not progress else -0.12) * (0.0 if half and not progress else 1) + (14 if half and not progress else 0) + i * (R / 4.5)
            p.setPen(col)
            name = data[i].get("name", "")
            txt = f"{_fmtv(v, 1)}{unit}"
            p.drawText(QRectF(c.x() - R, y, 2 * R, R / 4.2), Qt.AlignCenter, txt)
        if data and data[0].get("name") and len(shown) == 1:
            p.setFont(self.font()); p.setPen(th["sub"])
            y = c.y() + R * (0.30 if not progress else -0.12) * (0.0 if half and not progress else 1) + (14 if half and not progress else 0) + R / 4.3
            p.drawText(QRectF(c.x() - R, y, 2 * R, 20), Qt.AlignCenter, str(data[0]["name"]))

    def tooltip_lines(self):
        data = self._s().get("data", [])
        if not data:
            return None
        return (str(self._s().get("name", "")), [(self.color_of(i), f"{d.get('name', '')}: {_fmtv(float(d.get('value', 0)), 2)}")
                                                  for i, d in enumerate(data)])


def _fmtv(v: float, nd: int = 0) -> str:
    if abs(v - round(v)) < 1e-9 and nd == 0:
        return str(int(round(v)))
    return f"{v:.{nd}f}".rstrip("0").rstrip(".") if nd else f"{v:.0f}"


PRESETS = {
    "standard": lambda v, name="BTC": {"series": [{"type": "gauge", "data": [{"name": name, "value": v}]}]},
    "progress": lambda v, name=tr("完成度"): {"series": [{"type": "gauge", "progress": True, "startAngle": 90, "endAngle": -270,
                                                  "splitNumber": 0, "axisLabel": False, "unit": "%",
                                                  "data": [{"name": name, "value": v}]}]},
    "multi": lambda vs: {"legend": {}, "series": [{"type": "gauge", "splitNumber": 10,
                                                  "data": [{"name": tr('指针{v0}', v0=i + 1), "value": v} for i, v in enumerate(vs)]}]},
    "fear_greed": lambda v: {"series": [{"type": "gauge", "min": 0, "max": 100, "splitNumber": 5, "startAngle": 180, "endAngle": 0,
                                         "axisLine": {"colors": [[0.25, "#ee6666"], [0.45, "#fc8452"], [0.55, "#fac858"],
                                                                 [0.75, "#91cc75"], [1, "#3ba272"]]},
                                         "data": [{"name": tr("恐慌贪婪指数"), "value": v}]}]},
}
