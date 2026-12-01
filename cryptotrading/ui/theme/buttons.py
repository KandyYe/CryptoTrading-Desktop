# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""统一按钮体系（F25s）：主/次/文字链接/图标/行内小按钮/危险/玻璃（渐变卡片上）。
通过应用级事件过滤器在按钮显示时套用 QSS，随深浅主题重套。按钮可用动态属性 btnKind 指定类型：
primary | secondary | link | icon | small | danger | glass；未指定时按类名推断。"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QApplication, QPushButton, QToolButton

from . import tokens as T
from .qss import alpha

KINDS = ("primary", "secondary", "link", "icon", "small", "danger", "glass")
_SKIP = ("Segmented", "Pivot", "Tab", "Header", "Close", "Min", "Max", "Switch", "Spin", "Combo", "Dropdown", "Title", "NavigationBut", "NavigationTree", "NavigationPush")


def kind_of(w) -> str:
    k = w.property("btnKind")
    if k in KINDS:
        return k
    n = type(w).__name__
    if "Primary" in n:
        return "primary"
    if isinstance(w, QToolButton) or "ToolButton" in n:
        return "icon"
    if "Hyperlink" in n or n.startswith("Transparent"):
        return "link"
    return "secondary"


def button_qss(kind: str, dark: bool | None = None) -> str:
    p = T.palette(dark); r = T.RADIUS_MD; fs = T.FS_BODY
    base = f"font-size:{fs}px; border-radius:{r}px; padding:0 {T.SP_MD}px; min-height:{T.BTN_H}px; max-height:{T.BTN_H}px;"
    if kind == "primary":
        return (f"QPushButton,QToolButton{{{base} background:{p.accent}; color:{p.accent_text}; border:none; font-weight:600;}}"
                f"QPushButton:hover,QToolButton:hover{{background:{alpha(p.accent, 0.86)};}}"
                f"QPushButton:pressed,QToolButton:pressed{{background:{alpha(p.accent, 0.72)}; padding-top:1px;}}"
                f"QPushButton:disabled,QToolButton:disabled{{background:{alpha(p.text, 0.12)}; color:{p.text_mute};}}")
    if kind == "danger":
        return (f"QPushButton,QToolButton{{{base} background:{alpha(p.danger, 0.12)}; color:{p.danger}; border:1px solid {alpha(p.danger, 0.45)};}}"
                f"QPushButton:hover,QToolButton:hover{{background:{p.danger}; color:#ffffff;}}"
                f"QPushButton:pressed,QToolButton:pressed{{background:{alpha(p.danger, 0.8)}; color:#ffffff;}}"
                f"QPushButton:disabled,QToolButton:disabled{{color:{p.text_mute}; border-color:{p.border}; background:transparent;}}")
    if kind == "link":
        return (f"QPushButton,QToolButton{{font-size:{fs}px; background:transparent; color:{p.accent}; border:none; padding:0 {T.SP_XS}px; border-radius:{T.RADIUS_SM}px;}}"
                f"QPushButton:hover,QToolButton:hover{{background:{alpha(p.accent, 0.12)};}}"
                f"QPushButton:pressed,QToolButton:pressed{{background:{alpha(p.accent, 0.2)};}}"
                f"QPushButton:disabled,QToolButton:disabled{{color:{p.text_mute};}}")
    if kind == "icon":
        return (f"QToolButton,QPushButton{{background:transparent; border:1px solid transparent; border-radius:{r}px; padding:0; min-width:{T.BTN_H}px; max-width:{T.BTN_H}px; min-height:{T.BTN_H}px; max-height:{T.BTN_H}px;}}"
                f"QToolButton:hover,QPushButton:hover{{background:{alpha(p.text, 0.08)}; border-color:{p.border};}}"
                f"QToolButton:pressed,QPushButton:pressed{{background:{alpha(p.text, 0.14)};}}"
                f"QToolButton:checked,QPushButton:checked{{background:{alpha(p.accent, 0.18)};}}"
                f"QToolButton:disabled,QPushButton:disabled{{background:transparent; opacity:0.4;}}")
    if kind == "small":
        return (f"QPushButton,QToolButton{{font-size:{T.FS_CAPTION}px; border-radius:{T.RADIUS_SM + 2}px; padding:0 {T.SP_SM}px; min-height:28px; max-height:28px; background:{alpha(p.text, 0.05)}; color:{p.text}; border:1px solid {p.border};}}"
                f"QPushButton:hover,QToolButton:hover{{background:{alpha(p.accent, 0.14)}; border-color:{alpha(p.accent, 0.6)}; color:{p.accent};}}"
                f"QPushButton:pressed,QToolButton:pressed{{background:{alpha(p.accent, 0.24)};}}"
                f"QPushButton:disabled,QToolButton:disabled{{color:{p.text_mute};}}")
    if kind == "glass":
        return (f"QPushButton,QToolButton{{{base} background:rgba(255,255,255,0.18); color:#ffffff; border:1px solid rgba(255,255,255,0.35);}}"
                f"QPushButton:hover,QToolButton:hover{{background:rgba(255,255,255,0.30);}}"
                f"QPushButton:pressed,QToolButton:pressed{{background:rgba(255,255,255,0.12);}}"
                f"QPushButton:disabled,QToolButton:disabled{{color:rgba(255,255,255,0.5);}}")
    return (f"QPushButton,QToolButton{{{base} background:{alpha(p.text, 0.05)}; color:{p.text}; border:1px solid {p.border};}}"
            f"QPushButton:hover,QToolButton:hover{{background:{alpha(p.text, 0.10)}; border-color:{alpha(p.accent, 0.55)};}}"
            f"QPushButton:pressed,QToolButton:pressed{{background:{alpha(p.text, 0.16)}; padding-top:1px;}}"
            f"QPushButton:disabled,QToolButton:disabled{{color:{p.text_mute}; background:transparent;}}")


def _icon_qss(w, k: str) -> str:
    """Fluent PushButton 自己在 x=12 处绘制图标，必须给文字留出左内边距，否则图标压字（F25s 回归）。"""
    if k == "icon" or not isinstance(w, QPushButton):
        return ""
    try:
        has_icon = (not w.icon().isNull()) or bool(w.property("hasIcon"))
    except Exception:
        has_icon = False
    if not has_icon or not w.text():
        return ""
    iw = max(16, w.iconSize().width())
    right = T.SP_SM if k == "link" else T.SP_MD   # 文字链接按钮（TransparentPushButton，如“指标”“策略信号”）同样要让出图标位
    return f"QPushButton{{padding-left:{12 + iw + 8}px; padding-right:{right}px;}}"


def style_button(w, kind: str | None = None):
    """给单个按钮套用统一样式（可显式指定类型）。"""
    if kind:
        w.setProperty("btnKind", kind)
    k = kind_of(w)
    w.setProperty("btnStyled", True)
    w.setStyleSheet(button_qss(k) + _icon_qss(w, k))
    from PySide6.QtCore import Qt
    w.setCursor(Qt.CursorShape.PointingHandCursor)


def _eligible(w) -> bool:
    if not isinstance(w, (QPushButton, QToolButton)):
        return False
    if w.property("btnSkip"):
        return False
    n = type(w).__name__
    if any(s in n for s in _SKIP) or n in ("QToolButton",) and w.parent() is not None and type(w.parent()).__name__ in ("QMenu", "QTabBar"):
        return False
    if w.isCheckable() and "Primary" not in n and n in ("QPushButton",) and w.property("btnKind") is None:
        return False
    return True


class _Filter(QObject):
    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.Show and isinstance(obj, (QPushButton, QToolButton)) and not obj.property("btnStyled"):
            try:
                if _eligible(obj):
                    style_button(obj)
            except Exception:
                pass
        return False


_filter: _Filter | None = None


def install(app: QApplication | None = None):
    """安装应用级按钮样式（幂等），并在主题切换时重套已样式化的按钮。"""
    global _filter
    app = app or QApplication.instance()
    if app is None or _filter is not None:
        return
    _filter = _Filter(app)
    app.installEventFilter(_filter)
    try:
        from qfluentwidgets import qconfig
        qconfig.themeChanged.connect(lambda *_: restyle_all())
    except Exception:
        pass


def restyle_all():
    app = QApplication.instance()
    if app is None:
        return
    for w in app.allWidgets():
        if isinstance(w, (QPushButton, QToolButton)) and w.property("btnStyled"):
            try:
                k = kind_of(w)
                w.setStyleSheet(button_qss(k) + _icon_qss(w, k))
            except RuntimeError:
                pass
