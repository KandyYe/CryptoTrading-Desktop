# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from qfluentwidgets import Theme, isDarkTheme


def test_main_window_starts(qapp):
    from cryptotrading.app import create_window

    w = create_window()
    w.show()
    qapp.processEvents()
    names = {w.stackedWidget.widget(i).objectName() for i in range(w.stackedWidget.count())}
    assert {"chartPage", "multiChartPage", "watchlistPage", "marketPage", "alertPage", "settingPage"} <= names
    w.close()


def test_theme_toggle(qapp):
    from cryptotrading.app import create_window
    from cryptotrading.config import cfg

    w = create_window()
    before = isDarkTheme()
    w.toggleTheme()
    assert isDarkTheme() != before
    assert cfg.get(cfg.themeMode) == (Theme.DARK if not before else Theme.LIGHT)
    w.toggleTheme()
    assert isDarkTheme() == before
    w.close()


def test_navigation_switch(qapp):
    from cryptotrading.app import create_window

    w = create_window()
    w.switchTo(w.settingPage)
    qapp.processEvents()
    assert w.stackedWidget.currentWidget() is w.settingPage
    w.close()


def test_entry_smoke(qapp):
    from cryptotrading.app import main

    assert main(["--smoke", "0.3"]) == 0
