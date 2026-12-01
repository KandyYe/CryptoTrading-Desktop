# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import importlib
import logging

import cryptotrading.i18n as i18n


def test_tr_fallback_and_switch(monkeypatch, caplog):
    monkeypatch.delenv("CRYPTOTRADING_LANG", raising=False)
    i18n.set_language("zh_CN")
    assert i18n.tr("看盘") == "看盘"
    i18n.set_language("en_US")
    try:
        assert i18n.tr("看盘") == "Chart"
        with caplog.at_level(logging.DEBUG, logger="cryptotrading.i18n"):
            assert i18n.tr("不存在的词条xyz") == "不存在的词条xyz"
        assert "不存在的词条xyz" in i18n.missing_keys()
        assert i18n.tr("专业数字货币看盘 · v{v}", v="1") == "Pro crypto charting · v1"
    finally:
        i18n.set_language("zh_CN")


def test_resolve_auto(monkeypatch):
    monkeypatch.delenv("CRYPTOTRADING_LANG", raising=False)
    monkeypatch.setattr(i18n, "system_language", lambda: "en_US")
    assert i18n.resolve("auto") == "en_US"
    assert i18n.resolve("zh_CN") == "zh_CN"


def test_nav_english(qapp, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_LANG", "en_US")
    i18n.set_language("en_US")
    try:
        from cryptotrading.app import create_window
        w = create_window()
        texts = [w.navigationInterface.widget(k).text() for k in ("homePage", "chartPage", "settingPage")]
        assert texts == ["Home", "Chart", "Settings"]
    finally:
        i18n.set_language("zh_CN")


def test_checker_runs():
    from pathlib import Path
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import i18n_check
    assert i18n_check.scan_file(Path(__file__).resolve().parents[1] / "cryptotrading" / "ui" / "pages" / "setting_page.py") is not None
