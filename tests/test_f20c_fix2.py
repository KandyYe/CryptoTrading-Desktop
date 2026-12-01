# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import os
import re
import sys
from pathlib import Path

from cryptotrading.ui import win_icon

ROOT = Path(__file__).resolve().parents[1]


def test_non_windows_safe(qapp):
    if sys.platform != "win32":
        assert win_icon.set_app_user_model_id() is False
        from PySide6.QtWidgets import QWidget
        assert win_icon.apply_window_icon(QWidget()) is False


def test_app_id_before_qapplication():
    src = (ROOT / "cryptotrading" / "app.py").read_text(encoding="utf-8")
    i_id = src.index("set_app_user_model_id()")
    i_app = src.index("QApplication.instance() or QApplication")
    assert i_id < i_app
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    assert main.index("set_app_user_model_id()") < main.index("from cryptotrading.app import main")


def test_ico_in_packaging_and_assets():
    from cryptotrading import asset_path
    assert os.path.exists(asset_path("cryptotrading.ico"))
    nu = (ROOT / "packaging" / "build_nuitka.py").read_text(encoding="utf-8")
    assert "--windows-icon-from-ico=cryptotrading/assets/cryptotrading.ico" in nu
    assert "--include-package-data=cryptotrading" in nu


def test_meipass_lookup(tmp_path, monkeypatch):
    from cryptotrading import asset_path
    d = tmp_path / "cryptotrading" / "assets"; d.mkdir(parents=True)
    (d / "cryptotrading.ico").write_bytes(b"x")
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert asset_path("cryptotrading.ico") == str(d / "cryptotrading.ico")


def test_assets_page_trimmed(qapp, tmp_path):
    from cryptotrading.ui.pages.assets_page import AssetsPage, BODY_TABS, demo_service
    p = AssetsPage(None, service=demo_service(tmp_path / "a.db", tmp_path / "g.json"))
    assert list(BODY_TABS) == ["coins", "accounts", "calendar", "ledger", "report"]
    assert not hasattr(p.totalCard, "statusBtns")
    texts = {b.text() for b in p.totalCard.findChildren(type(p.totalCard.principalBtn))}
    assert not texts & {"资产异动", "资产日报", "账号状态", "流水明细"}
