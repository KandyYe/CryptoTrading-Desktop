# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""通用设计组件（F21a）：Card、StatTile、SectionHeader、EmptyState、Skeleton、Badge、PillTabs。
全部取自 tokens，随主题切换自动换色（监听 qconfig.themeChanged）。"""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, Signal, Property
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from qfluentwidgets import CaptionLabel

from . import tokens as T
from .qss import alpha, badge_qss, label_qss, qcolor


def _on_theme(widget, fn):
    """主题变化时调用 fn；控件销毁后自动断开。"""
    try:
        from qfluentwidgets import qconfig
        qconfig.themeChanged.connect(fn)
        widget.destroyed.connect(lambda *_: _safe_disconnect(fn))
    except Exception:
        pass


def _safe_disconnect(fn):
    try:
        from qfluentwidgets import qconfig
        qconfig.themeChanged.disconnect(fn)
    except Exception:
        pass


def mono_font(px: int = T.FS_BODY, bold: bool = False) -> QFont:
    f = QFont(); f.setFamilies(list(T.MONO_FAMILIES)); f.setStyleHint(QFont.StyleHint.Monospace)
    f.setPixelSize(px); f.setBold(bold)
    return f


class Card(QFrame):
    """圆角 12 + 1px 描边 + 底部淡阴影的卡片；内部默认 16 内边距的垂直布局（body）。"""

    clicked = Signal()

    def __init__(self, parent=None, padding: int = T.SP_MD, hoverable: bool = False, radius: int = T.RADIUS_LG):
        super().__init__(parent)
        self.radius, self.hoverable = radius, hoverable
        self._hover = False
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(padding, padding, padding, padding); self.body.setSpacing(T.SP_SM)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, hoverable)
        if hoverable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        _on_theme(self, lambda *_: self.update())

    def enterEvent(self, e):
        self._hover = True; self.update(); super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False; self.update(); super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if self.hoverable and e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)

    def paintEvent(self, _):
        p = T.palette()
        qp = QPainter(self); qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -1.5)
        # 底部 1px 淡阴影
        sh = QColor(0, 0, 0, 48 if p.name == "dark" else 14)
        qp.setPen(Qt.PenStyle.NoPen); qp.setBrush(sh)
        qp.drawRoundedRect(r.translated(0, 1), self.radius, self.radius)
        qp.setBrush(QColor(p.card_hover if (self._hover and self.hoverable) else p.card))
        qp.setPen(QPen(QColor(p.border), 1))
        qp.drawRoundedRect(r, self.radius, self.radius)


class SectionHeader(QWidget):
    """区块标题：16px 半粗标题 + 可选 12px 说明 + 右侧操作区（addAction）。"""

    def __init__(self, title: str, subtitle: str = "", parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(T.SP_SM)
        col = QVBoxLayout(); col.setSpacing(2); col.setContentsMargins(0, 0, 0, 0)
        self.titleLabel = QLabel(title, self); self.subLabel = QLabel(subtitle, self)
        self.subLabel.setVisible(bool(subtitle))
        col.addWidget(self.titleLabel); col.addWidget(self.subLabel)
        h.addLayout(col); h.addStretch(1)
        self.actions = QHBoxLayout(); self.actions.setSpacing(T.SP_SM); h.addLayout(self.actions)
        self._apply(); _on_theme(self, lambda *_: self._apply())

    def addAction(self, w: QWidget):
        self.actions.addWidget(w)

    def _apply(self):
        self.titleLabel.setStyleSheet(label_qss("subtitle")); self.subLabel.setStyleSheet(label_qss("caption_sub"))


class StatTile(Card):
    """指标磁贴：小标题 + 大号等宽数值 + 涨跌/说明行。tone: up/down/neutral。"""

    def __init__(self, title: str, value: str = "--", sub: str = "", tone: str = "neutral", parent=None):
        super().__init__(parent, padding=T.SP_MD)
        self.body.setSpacing(4)
        self.titleLabel, self.valueLabel, self.subLabel = QLabel(title, self), QLabel(value, self), QLabel(sub, self)
        self.valueLabel.setFont(mono_font(T.FS_TITLE, True))
        for w in (self.titleLabel, self.valueLabel, self.subLabel):
            self.body.addWidget(w)
        self.subLabel.setVisible(bool(sub)); self.tone = tone
        self._apply(); _on_theme(self, lambda *_: self._apply())

    def set_value(self, value: str, sub: str | None = None, tone: str | None = None):
        self.valueLabel.setText(value)
        if sub is not None:
            self.subLabel.setText(sub); self.subLabel.setVisible(bool(sub))
        if tone is not None:
            self.tone = tone
        self._apply()

    def tone_color(self) -> str:
        up, down = T.updown_colors()
        return {"up": up, "down": down}.get(self.tone, T.palette().text)

    def _apply(self):
        p = T.palette()
        self.titleLabel.setStyleSheet(label_qss("caption_sub"))
        self.valueLabel.setStyleSheet(f"color:{self.tone_color()};background:transparent;")
        self.subLabel.setStyleSheet(f"color:{self.tone_color() if self.tone != 'neutral' else p.text_mute};"
                                    f"font-size:{T.FS_CAPTION}px;background:transparent;")


class EmptyState(QWidget):
    """空/错误态：图形占位圆 + 标题 + 说明 + 可选按钮。kind: empty/error。"""

    def __init__(self, title: str, hint: str = "", kind: str = "empty", action: QWidget | None = None, parent=None):
        super().__init__(parent)
        self.kind = kind
        v = QVBoxLayout(self); v.setAlignment(Qt.AlignmentFlag.AlignCenter); v.setSpacing(T.SP_SM)
        self.glyph = QLabel("!" if kind == "error" else "∅", self)
        self.glyph.setFixedSize(48, 48); self.glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.titleLabel, self.hintLabel = QLabel(title, self), QLabel(hint, self)
        for w in (self.titleLabel, self.hintLabel):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter); w.setWordWrap(True); w.setMaximumWidth(480)
        v.addWidget(self.glyph, 0, Qt.AlignmentFlag.AlignHCenter)
        v.addWidget(self.titleLabel); v.addWidget(self.hintLabel)
        self.hintLabel.setVisible(bool(hint))
        if action is not None:
            v.addSpacing(T.SP_SM); v.addWidget(action, 0, Qt.AlignmentFlag.AlignHCenter)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._apply(); _on_theme(self, lambda *_: self._apply())

    def _apply(self):
        p = T.palette(); c = p.danger if self.kind == "error" else p.text_mute
        self.glyph.setStyleSheet(f"color:{c};background:{alpha(c, 0.12)};border-radius:24px;"
                                 f"font-size:{T.FS_TITLE}px;font-weight:600;")
        self.titleLabel.setStyleSheet(label_qss("bodyl"))
        self.hintLabel.setStyleSheet(label_qss("caption_sub"))


class Skeleton(QWidget):
    """加载骨架块：圆角灰块 + 来回扫过的高光（1.2s 一周期）。"""

    def __init__(self, w: int = 120, h: int = 16, radius: int = T.RADIUS_SM, parent=None):
        super().__init__(parent)
        self.setFixedHeight(h)
        if w > 0:
            self.setFixedWidth(w)
        self.radius, self._pos = radius, 0.0
        self._anim = QPropertyAnimation(self, b"sweep", self)
        self._anim.setStartValue(0.0); self._anim.setEndValue(1.0); self._anim.setDuration(1200)
        self._anim.setLoopCount(-1); self._anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        _on_theme(self, lambda *_: self.update())

    def get_sweep(self) -> float:
        return self._pos

    def set_sweep(self, v: float):
        self._pos = v; self.update()

    sweep = Property(float, get_sweep, set_sweep)

    def showEvent(self, e):
        self._anim.start(); super().showEvent(e)

    def hideEvent(self, e):
        self._anim.stop(); super().hideEvent(e)

    def paintEvent(self, _):
        p = T.palette(); qp = QPainter(self); qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        qp.setPen(Qt.PenStyle.NoPen); qp.setBrush(QColor(p.skeleton)); qp.drawRoundedRect(r, self.radius, self.radius)
        qp.setClipRect(r)
        bw = r.width() * 0.4; x = -bw + (r.width() + bw) * self._pos
        qp.setBrush(QColor(p.skeleton_hi)); qp.setOpacity(0.7)
        qp.drawRoundedRect(QRectF(x, 0, bw, r.height()), self.radius, self.radius)


class Badge(QLabel):
    """小徽标：kind = success/warning/danger/info/accent/neutral，高 20、半透明底 + 同色描边。"""

    def __init__(self, text: str = "", kind: str = "info", parent=None):
        super().__init__(text, parent)
        self.kind = kind
        self.setFixedHeight(20); self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._apply(); _on_theme(self, lambda *_: self._apply())

    def set_kind(self, kind: str):
        self.kind = kind; self._apply()

    def _apply(self):
        self.setStyleSheet(badge_qss(self.kind))


class PillTabs(QWidget):
    """胶囊分段标签：选中项为强调色淡底 + 强调色文字；currentChanged(key)。"""

    currentChanged = Signal(str)

    def __init__(self, items: list[tuple[str, str]] | list[str], parent=None):
        super().__init__(parent)
        self._keys: list[str] = []; self._labels: dict[str, str] = {}; self._cur = ""
        self._rects: list[tuple[QRectF, str]] = []; self._hover = ""
        self.setMouseTracking(True); self.setFixedHeight(T.BTN_H); self.setCursor(Qt.CursorShape.PointingHandCursor)
        for it in items:
            k, lab = (it, it) if isinstance(it, str) else it
            self._keys.append(k); self._labels[k] = lab
        self._cur = self._keys[0] if self._keys else ""
        self._font = QFont(); self._font.setPixelSize(T.FS_BODY)
        self.setMinimumWidth(self._layout_width())
        _on_theme(self, lambda *_: self.update())

    def keys(self) -> list[str]:
        return list(self._keys)

    def current(self) -> str:
        return self._cur

    def set_current(self, key: str, emit: bool = True):
        if key in self._labels and key != self._cur:
            self._cur = key; self.update()
            if emit:
                self.currentChanged.emit(key)

    def _layout_width(self) -> int:
        from PySide6.QtGui import QFontMetrics
        fm = QFontMetrics(self._font)
        return sum(fm.horizontalAdvance(self._labels[k]) + 2 * T.SP_MD for k in self._keys) + T.SP_XS * (len(self._keys) + 1)

    def _compute(self):
        from PySide6.QtGui import QFontMetrics
        fm = QFontMetrics(self._font); x = T.SP_XS; self._rects = []
        for k in self._keys:
            w = fm.horizontalAdvance(self._labels[k]) + 2 * T.SP_MD
            self._rects.append((QRectF(x, T.SP_XS, w, self.height() - 2 * T.SP_XS), k)); x += w

    def sizeHint(self):
        from PySide6.QtCore import QSize
        return QSize(self._layout_width(), T.BTN_H)

    def mouseMoveEvent(self, e):
        h = next((k for r, k in self._rects if r.contains(e.position())), "")
        if h != self._hover:
            self._hover = h; self.update()

    def leaveEvent(self, e):
        self._hover = ""; self.update()

    def mousePressEvent(self, e):
        k = next((k for r, k in self._rects if r.contains(e.position())), "")
        if k:
            self.set_current(k)

    def paintEvent(self, _):
        self._compute(); p = T.palette()
        qp = QPainter(self); qp.setRenderHint(QPainter.RenderHint.Antialiasing); qp.setFont(self._font)
        full = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        qp.setPen(QPen(QColor(p.border), 1)); qp.setBrush(qcolor(p.text, 0.04))
        qp.drawRoundedRect(full, T.RADIUS_MD, T.RADIUS_MD)
        for r, k in self._rects:
            sel = k == self._cur
            if sel:
                qp.setPen(Qt.PenStyle.NoPen); qp.setBrush(qcolor(p.accent, 0.18))
                qp.drawRoundedRect(r, T.RADIUS_MD - 2, T.RADIUS_MD - 2)
            elif k == self._hover:
                qp.setPen(Qt.PenStyle.NoPen); qp.setBrush(qcolor(p.text, 0.06))
                qp.drawRoundedRect(r, T.RADIUS_MD - 2, T.RADIUS_MD - 2)
            qp.setPen(QColor(p.accent if sel else p.text_sub))
            qp.drawText(r, Qt.AlignmentFlag.AlignCenter, self._labels[k])


class ThemedLabel(QLabel):
    """按文字角色（见 qss.label_qss）取样式并随主题自动换色的标签；mono=True 用等宽字体。"""

    def __init__(self, text: str = "", role: str = "body", mono: bool = False, parent=None):
        super().__init__(text, parent)
        self.role, self.mono = role, mono
        self.setTextFormat(Qt.TextFormat.RichText if "<" in text else Qt.TextFormat.AutoText)
        self._apply(); _on_theme(self, lambda *_: self._apply())

    def _apply(self):
        self.setStyleSheet(label_qss(self.role, mono=self.mono))


PAGE_MARGINS = (T.SP_LG, T.SP_LG, T.SP_LG, T.SP_LG)


def page_title(text: str, parent=None) -> "ThemedLabel":
    """页面标题：20px 半粗（design.md 字号层级）。"""
    return ThemedLabel(text, "title", parent=parent)


class TableCard(Card):
    """卡片里放表格 + 空状态：行数为 0 显示空状态，否则显示表格；表格已套 style_table。"""

    def __init__(self, table, empty_title: str, empty_hint: str = "", parent=None, stretch: bool = True):
        super().__init__(parent, padding=T.SP_SM)
        from PySide6.QtWidgets import QStackedLayout
        from .table import style_table
        self.table = style_table(table, stretch=stretch)
        self.empty = EmptyState(empty_title, empty_hint, parent=self)
        self.stack = QStackedLayout(); self.stack.addWidget(self.table); self.stack.addWidget(self.empty)
        self.body.addLayout(self.stack)
        self.update_state()

    def update_state(self):
        self.stack.setCurrentWidget(self.empty if self.table.rowCount() == 0 else self.table)


class ElidedCaption(CaptionLabel):
    """单行省略号标签：宽度不足时以 … 截断，tooltip 显示全文（F22e）。沿用 Fluent CaptionLabel 的字号与主题色。"""
    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._full = text
        # 用 Fluent 主题化提示代替原生 QToolTip（原生提示在 Windows 深色样式下是黑底黑字的长条）
        try:
            from qfluentwidgets import ToolTipFilter, ToolTipPosition
            self._ttf = ToolTipFilter(self, 300, ToolTipPosition.TOP); self.installEventFilter(self._ttf)
        except Exception:
            pass
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)
        self.setFullText(text)

    def fullText(self) -> str:
        return self._full

    def setFullText(self, text: str):
        self._full = text
        self.setToolTip(text)
        self._elide()

    def _elide(self):
        w = max(0, self.width() - 2)
        t = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, w) if w else self._full
        CaptionLabel.setText(self, t)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide()

    def minimumSizeHint(self):
        return QSize(0, self.fontMetrics().height() + 2)

    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self._full) + 2, self.fontMetrics().height() + 2)
