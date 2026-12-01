# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""应用图标：资源存在、窗口与应用使用该图标、打包脚本引用 .ico。"""
import os
from pathlib import Path

from cryptotrading import asset_path


def test_icon_assets_exist():
    for name in ("cryptotrading.ico", "icon_256.png"):
        assert os.path.exists(asset_path(name))


def test_ico_has_small_and_large_sizes():
    from PIL import Image
    sizes = Image.open(asset_path("cryptotrading.ico")).info["sizes"]
    assert (16, 16) in sizes and (256, 256) in sizes


def test_app_icon_not_null(qtbot=None):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from cryptotrading import app_icon
    icon = app_icon()
    assert not icon.isNull()
    assert icon.availableSizes()


def test_packaging_uses_icon():
    root = Path(__file__).resolve().parents[1] / "packaging"
    assert "cryptotrading.ico" in (root / "_common.py").read_text(encoding="utf-8")
    assert "windows-icon-from-ico" in (root / "build_nuitka.py").read_text(encoding="utf-8")
