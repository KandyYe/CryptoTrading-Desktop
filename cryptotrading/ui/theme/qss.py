# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""QSS 生成（F21a）：按令牌与当前主题生成通用样式片段，页面里 setStyleSheet(qss) 即可，避免手写色值。"""
from __future__ import annotations

from . import tokens as T


def card_qss(name: str, dark: bool | None = None, hover: bool = False, radius: int = T.RADIUS_LG) -> str:
    p = T.palette(dark)
    s = f"QFrame#{name}{{background:{p.card};border:1px solid {p.border};border-radius:{radius}px;}}"
    if hover:
        s += f"QFrame#{name}:hover{{background:{p.card_hover};}}"
    return s


def label_qss(role: str = "body", dark: bool | None = None, mono: bool = False) -> str:
    """role: caption/body/subtitle/title/display；颜色 text/sub/mute 通过 role 后缀 _sub/_mute 指定。"""
    p = T.palette(dark)
    base, _, tone = role.partition("_")
    size = {"caption": T.FS_CAPTION, "body": T.FS_BODY, "bodyl": T.FS_BODY_L, "subtitle": T.FS_SUBTITLE,
            "title": T.FS_TITLE, "display": T.FS_DISPLAY}.get(base, T.FS_BODY)
    color = {"": p.text, "sub": p.text_sub, "mute": p.text_mute}.get(tone, p.text)
    weight = 600 if base in ("subtitle", "title", "display") else 400
    fam = f"font-family:{','.join(repr(f) if ' ' in f else f for f in T.MONO_FAMILIES)};" if mono else ""
    return f"color:{color};font-size:{size}px;font-weight:{weight};background:transparent;{fam}"


def badge_qss(kind: str = "info", dark: bool | None = None) -> str:
    p = T.palette(dark)
    c = {"success": p.success, "warning": p.warning, "danger": p.danger, "info": p.info,
         "accent": p.accent, "neutral": p.text_sub}.get(kind, p.info)
    return (f"color:{c};background:{_alpha(c, 0.14)};border:1px solid {_alpha(c, 0.35)};"
            f"border-radius:{T.RADIUS_SM}px;padding:0 {T.SP_SM - 2}px;font-size:{T.FS_CAPTION}px;")


def table_qss(dark: bool | None = None) -> str:
    """表格：行高 32、斑马纹、选中淡金、无网格线。"""
    p = T.palette(dark)
    return (f"QTableWidget,QTableView{{background:transparent;border:none;gridline-color:transparent;"
            f"alternate-background-color:{_alpha(p.text, 0.03)};font-size:{T.FS_BODY}px;color:{p.text};}}"
            f"QTableView::item{{padding:0 {T.SP_SM}px;border:none;}}"
            f"QTableView::item:selected{{background:{_alpha(p.accent, 0.16)};color:{p.text};}}"
            f"QHeaderView::section{{background:transparent;color:{p.text_sub};border:none;"
            f"border-bottom:1px solid {p.divider};padding:0 {T.SP_SM}px;font-size:{T.FS_CAPTION}px;}}")


def _alpha(hex_color: str, a: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{a})"


def alpha(hex_color: str, a: float) -> str:
    return _alpha(hex_color, a)


def qcolor(hex_color: str, a: float = 1.0):
    """#rrggbb + 透明度 → QColor（QColor 不认 rgba() 字符串）。"""
    from PySide6.QtGui import QColor
    c = QColor(hex_color); c.setAlphaF(a)
    return c
