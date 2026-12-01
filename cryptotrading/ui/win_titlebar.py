# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F17t 兜底：Windows 上让原生标题栏随主题变暗。

对每个顶层窗口调用 DwmSetWindowAttribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, &BOOL, 4)；
Windows 10 20H1 起属性号为 20，更早的 1809–1909 为 19（20 失败时回退 19）。
非 Windows 平台直接跳过。无边框窗口调用也无害。
"""
from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QApplication, QWidget

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19


def _dwm_set(hwnd: int, attr: int, value: int) -> int:
    """调用 dwmapi.DwmSetWindowAttribute，返回 HRESULT（0 = S_OK）。测试中会被替换。"""
    v = ctypes.c_int(value)
    return ctypes.windll.dwmapi.DwmSetWindowAttribute(
        ctypes.c_void_p(hwnd), ctypes.c_uint(attr), ctypes.byref(v), ctypes.sizeof(v))


def is_windows() -> bool:
    return sys.platform == "win32"


def set_dark_title_bar(widget: QWidget, dark: bool) -> bool:
    """设置单个顶层窗口原生标题栏深浅。返回是否成功（非 Windows 返回 False）。"""
    if not is_windows() or widget is None or not widget.isWindow():
        return False
    try:
        hwnd = int(widget.winId())
        val = 1 if dark else 0
        if _dwm_set(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, val) == 0:
            return True
        return _dwm_set(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, val) == 0
    except Exception:   # 老系统没有 dwmapi 或属性不支持
        return False


def apply_to_all(dark: bool | None = None) -> int:
    """对所有已显示的顶层窗口重设标题栏，返回成功个数。"""
    if not is_windows():
        return 0
    if dark is None:
        from qfluentwidgets import isDarkTheme
        dark = isDarkTheme()
    n = 0
    for w in QApplication.topLevelWidgets():
        if w.isWindow() and w.isVisible():
            n += set_dark_title_bar(w, dark)
    return n


class _ShowFilter(QObject):
    """顶层窗口首次显示时按当前主题设置标题栏。"""

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow():
            from qfluentwidgets import isDarkTheme
            set_dark_title_bar(obj, isDarkTheme())
        return False


_installed: _ShowFilter | None = None


def install(app: QApplication) -> bool:
    """在 Windows 上安装：窗口显示时设置，主题切换时对所有窗口重设。"""
    global _installed
    if not is_windows() or _installed is not None:
        return False
    from qfluentwidgets import qconfig
    _installed = _ShowFilter(app)
    app.installEventFilter(_installed)
    qconfig.themeChanged.connect(lambda *_: apply_to_all())
    return True
