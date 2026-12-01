# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""Windows 任务栏/标题栏图标（F20c-fix2）：AppUserModelID + WM_SETICON。非 Windows 全部安全跳过。"""
from __future__ import annotations

import sys

APP_ID = "CryptoTrading.Desktop"
WM_SETICON, ICON_SMALL, ICON_BIG = 0x0080, 0, 1
IMAGE_ICON, LR_LOADFROMFILE = 1, 0x10


def set_app_user_model_id(app_id: str = APP_ID) -> bool:
    """必须在创建 QApplication 之前调用，任务栏才会按本应用分组并显示应用图标。"""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        return True
    except Exception:
        return False


def apply_window_icon(widget, ico_path: str | None = None) -> bool:
    """用 ctypes 加载 .ico 并对窗口发送 WM_SETICON（大图标 32/48，小图标 16）。"""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from .. import asset_path
        path = ico_path or asset_path("cryptotrading.ico")
        user32 = ctypes.windll.user32
        user32.LoadImageW.restype = ctypes.c_void_p
        user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        hwnd = int(widget.winId())
        ok = False
        for kind, size in ((ICON_BIG, 48), (ICON_SMALL, 16)):
            h = user32.LoadImageW(None, path, IMAGE_ICON, size, size, LR_LOADFROMFILE)
            if h:
                user32.SendMessageW(hwnd, WM_SETICON, kind, h)
                ok = True
        return ok
    except Exception:
        return False
