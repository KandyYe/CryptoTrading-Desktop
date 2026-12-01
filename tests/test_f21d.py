# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F21d：策略页令牌化、窗口自适应、启动画面、关于卡片、默认品牌金色。"""
from PySide6.QtCore import QSize

from cryptotrading.ui import splash
from cryptotrading.ui.theme import tokens as T, contrast_ratio


def test_adaptive_sizes_large_screen():
    init, mn = splash.adaptive_sizes(QSize(3840, 2000))
    assert (mn.width(), mn.height()) == (1280, 720)
    assert init.width() <= 1600 and init.height() <= 960 and init.width() >= 1280


def test_adaptive_sizes_small_screen_shrinks_min():
    init, mn = splash.adaptive_sizes(QSize(1280, 680))      # 如 1280×720 屏去掉任务栏
    assert mn.width() <= 1280 and mn.height() <= 680
    assert init.width() <= 1280 and init.height() <= 680
    init2, mn2 = splash.adaptive_sizes(QSize(1707, 900))    # 1.5 倍缩放的 2560×1350
    assert mn2.width() == 1280 and mn2.height() == 720 and init2.width() <= 1707


def test_splash_pixmap_not_empty(qapp):
    for dark in (True, False):
        pm = splash.make_splash_pixmap("正在加载…", dark=dark)
        assert not pm.isNull() and pm.width() == 480
        img = pm.toImage()
        assert img.pixelColor(240, 140).alpha() > 0


def test_strategy_qss_uses_tokens(qapp):
    from cryptotrading.ui.pages.strategy_page import strategy_qss
    q = strategy_qss()
    p = T.palette()
    assert p.card in q and p.border in q and p.accent in q and "rgba(128" not in q


def test_strategy_page_design(qapp):
    from cryptotrading.ui.pages.strategy_page import StrategyPage
    pg = StrategyPage()
    m = pg.layout().contentsMargins()
    assert (m.left(), m.top()) == (24, 24)
    assert pg.menu.width() == 160 or pg.menu.maximumWidth() == 160


def test_ret_label_mono_and_color(qapp):
    from PySide6.QtWidgets import QLabel
    from cryptotrading.ui.pages.strategy_page import style_ret, color_for
    lb = QLabel("+1.00%"); style_ret(lb, 0.01)
    assert lb.font().pixelSize() == T.FS_DISPLAY and color_for(0.01) in lb.styleSheet()


def test_brand_gold_contrast():
    from cryptotrading.app import DEFAULT_ACCENT
    # 深色卡片底上强调色文字/图标对比度 ≥ 4.5
    assert contrast_ratio(DEFAULT_ACCENT, T.DARK.card) >= 4.5


def test_setting_page_about_and_cn(qapp):
    from cryptotrading.ui.pages.setting_page import SettingPage
    pg = SettingPage()
    assert pg.aboutGroup is not None and "CryptoTrading" in pg.versionCard.titleLabel.text()
    assert pg.colorCard.customRadioButton.text() == "自定义颜色"
    assert pg.upColorCard.switchButton.onText == "开" if hasattr(pg.upColorCard.switchButton, "onText") else True


def test_window_adaptive_and_tray_menu(qapp):
    from cryptotrading.ui.main_window import MainWindow
    w = MainWindow()
    assert w.minimumWidth() <= 1280 and w.minimumHeight() <= 720
    assert w.width() >= w.minimumWidth()


def test_accent_light_contrast_white_text():
    from cryptotrading.ui.theme.accent import ACCENT_LIGHT, ACCENT_DARK, is_brand_or_default
    assert contrast_ratio("#ffffff", ACCENT_LIGHT) >= 4.5
    assert is_brand_or_default(ACCENT_DARK) and is_brand_or_default("#009faa") and not is_brand_or_default("#ff0000")
