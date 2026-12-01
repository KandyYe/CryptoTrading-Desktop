# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""图表组件基类：主题、配色、标题、图例、tooltip、导出、空态。ECharts option 子集。"""
from __future__ import annotations
from cryptotrading.i18n import tr
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QPainter, QColor, QFont, QPen, QBrush, QPixmap
from PySide6.QtWidgets import QWidget

ECHARTS_COLORS = ["#5470c6", "#91cc75", "#fac858", "#ee6666", "#73c0de",
                  "#3ba272", "#fc8452", "#9a60b4", "#ea7ccc"]


def is_dark() -> bool:
    try:
        from qfluentwidgets import isDarkTheme
        return bool(isDarkTheme())
    except Exception:
        return False


class ChartBase(QWidget):
    def __init__(self, option: dict | None = None, parent=None, dark: bool | None = None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumSize(240, 160)
        self._dark = dark
        self.option: dict = {}
        self.hidden_series: set[int] = set()
        self.loading = False
        self._legend_rects: list[tuple[QRectF, int]] = []
        self._hover: QPointF | None = None
        if option:
            self.set_option(option)

    # ---- 公共 API ----
    def set_option(self, option: dict):
        self.option = dict(option or {})
        self.hidden_series = set()
        self.on_option()
        self.update()

    def set_loading(self, v: bool):
        self.loading = v
        self.update()

    def set_dark(self, dark: bool | None):
        self._dark = dark
        self.update()

    def series(self) -> list[dict]:
        s = self.option.get("series", [])
        return s if isinstance(s, list) else [s]

    def is_empty(self) -> bool:
        return not any(s.get("data") for s in self.series())

    def palette(self) -> list[str]:
        return list(self.option.get("color") or ECHARTS_COLORS)

    def color_of(self, i: int) -> QColor:
        p = self.palette()
        s = self.series()
        c = s[i].get("color") if i < len(s) else None
        return QColor(c or p[i % len(p)])

    def theme(self) -> dict:
        d = is_dark() if self._dark is None else self._dark
        if d:
            return dict(bg=QColor("#1e1f24"), text=QColor("#d0d3da"), sub=QColor("#8a8f9a"),
                        grid=QColor("#33363d"), axis=QColor("#5a5f6b"),
                        tip_bg=QColor(20, 21, 25, 235), tip_fg=QColor("#e6e8ee"))
        return dict(bg=QColor("#ffffff"), text=QColor("#333333"), sub=QColor("#6e7079"),
                    grid=QColor("#e0e6f1"), axis=QColor("#6e7079"),
                    tip_bg=QColor(255, 255, 255, 240), tip_fg=QColor("#333333"))

    def export_png(self, path: str) -> bool:
        return self.grab().save(path, "PNG")

    # ---- 子类钩子 ----
    def on_option(self):
        pass

    def paint_body(self, p: QPainter, rect: QRectF, th: dict):
        pass

    def tooltip_lines(self) -> tuple[str, list[tuple[QColor, str]]] | None:
        return None

    # ---- 绘制 ----
    def legend_names(self) -> list[str]:
        return [str(s.get("name", f"series{i}")) for i, s in enumerate(self.series())]

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        th = self.theme()
        if self.option.get("backgroundColor") != "transparent":
            p.fillRect(self.rect(), th["bg"])
        top = 8.0
        title = self.option.get("title")
        if isinstance(title, dict) and title.get("text"):
            f = QFont(self.font()); f.setPointSize(11); f.setBold(True)
            p.setFont(f); p.setPen(th["text"])
            p.drawText(QRectF(12, top, self.width() - 24, 22), Qt.AlignLeft | Qt.AlignVCenter, str(title["text"]))
            top += 26
        self._legend_rects = []
        if self.option.get("legend") is not None and self.series():
            top = self._paint_legend(p, th, top)
        body = QRectF(0, top, self.width(), max(10.0, self.height() - top))
        if self.is_empty() or self.loading:
            p.setPen(th["sub"]); p.setFont(self.font())
            p.drawText(body, Qt.AlignCenter, tr("加载中…") if self.loading else tr("暂无数据"))
        else:
            self.paint_body(p, body, th)
            tip = self.tooltip_lines() if self._hover is not None and self.option.get("tooltip", {}) is not None else None
            if tip:
                self._paint_tip(p, th, *tip)
        p.end()

    def _paint_legend(self, p, th, top):
        p.setFont(self.font())
        fm = p.fontMetrics()
        x, y = 12.0, top
        for i, name in enumerate(self.legend_names()):
            w = fm.horizontalAdvance(name) + 34
            if x + w > self.width() - 8 and x > 12:
                x = 12.0; y += 20
            r = QRectF(x, y, w, 18)
            off = i in self.hidden_series
            c = QColor("#999999") if off else self.color_of(i)
            p.setPen(Qt.NoPen); p.setBrush(c)
            p.drawRoundedRect(QRectF(x, y + 4, 18, 10), 2, 2)
            p.setPen(th["sub"] if off else th["text"])
            p.drawText(QRectF(x + 24, y, w - 24, 18), Qt.AlignVCenter | Qt.AlignLeft, name)
            self._legend_rects.append((r, i))
            x += w + 8
        return y + 26

    def _paint_tip(self, p, th, head, rows):
        p.setFont(self.font()); fm = p.fontMetrics()
        w = max([fm.horizontalAdvance(head)] + [fm.horizontalAdvance(t) + 16 for _, t in rows]) + 20
        h = 12 + 18 * (len(rows) + 1)
        x = self._hover.x() + 14; y = self._hover.y() + 10
        if x + w > self.width(): x = self._hover.x() - w - 14
        if y + h > self.height(): y = max(0, self.height() - h - 4)
        p.setPen(QPen(th["grid"])); p.setBrush(th["tip_bg"])
        p.drawRoundedRect(QRectF(x, y, w, h), 4, 4)
        p.setPen(th["tip_fg"]); p.drawText(QRectF(x + 10, y + 6, w, 18), Qt.AlignVCenter, head)
        for k, (c, t) in enumerate(rows):
            yy = y + 6 + 18 * (k + 1)
            p.setPen(Qt.NoPen); p.setBrush(c); p.drawEllipse(QPointF(x + 14, yy + 9), 4, 4)
            p.setPen(th["tip_fg"]); p.drawText(QRectF(x + 24, yy, w, 18), Qt.AlignVCenter, t)

    # ---- 交互 ----
    def mouseMoveEvent(self, e):
        self._hover = e.position(); self.update()

    def leaveEvent(self, e):
        self._hover = None; self.update()

    def mousePressEvent(self, e):
        for r, i in self._legend_rects:
            if r.contains(e.position()):
                self.hidden_series ^= {i}
                self.update()
                return
