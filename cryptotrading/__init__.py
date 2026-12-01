# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""CryptoTrading：数字货币桌面专业看盘软件。"""

__version__ = "1.0.0"
APP_NAME = "CryptoTrading"
AUTHOR = "KandyYe"
AUTHOR_EMAIL = "kandy.ye@outlook.com"
COPYRIGHT = "Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>"


def asset_path(name: str) -> str:
    """返回内置资源文件的绝对路径（兼容 Nuitka 打包）。"""
    import os
    import sys
    base = getattr(sys, "_MEIPASS", None)
    if base:
        cand = os.path.join(base, "cryptotrading", "assets", name)
        if os.path.exists(cand):
            return cand
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", name)
    if not os.path.exists(here):   # Nuitka standalone 备用位置：exe 同级的 cryptotrading/assets
        alt = os.path.join(os.path.dirname(os.path.abspath(sys.argv[0] if sys.argv and sys.argv[0] else sys.executable)),
                           "cryptotrading", "assets", name)
        if os.path.exists(alt):
            return alt
    return here


def app_icon():
    """应用图标（窗口、任务栏、托盘共用）。"""
    import sys
    from PySide6.QtGui import QIcon
    icon = QIcon(asset_path("cryptotrading.ico"))
    icon.addFile(asset_path("icon_256.png"))
    return icon
