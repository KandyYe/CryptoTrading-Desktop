# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QSignalSpy
from qfluentwidgets import Theme, setTheme

from cryptotrading.ui import theme as th
from cryptotrading.ui.theme import tokens as T


def test_grid_and_scale():
    assert all(v % 4 == 0 for v in (T.SP_XS, T.SP_SM, T.SP_MD, T.SP_LG, T.SP_XL))
    assert (T.SP_SM, T.SP_MD, T.SP_LG) == (8, 16, 24)
    assert (T.RADIUS_MD, T.RADIUS_LG) == (8, 12)
    assert T.FONT_SIZES == (12, 13, 14, 16, 20, 28)
    assert 150 <= T.ANIM_FAST <= T.ANIM_NORMAL <= 200


@pytest.mark.parametrize("pal", [T.DARK, T.LIGHT])
def test_text_contrast(pal):
    assert T.contrast_ratio(pal.text, pal.card) >= 4.5
    assert T.contrast_ratio(pal.text_sub, pal.card) >= 4.5
    assert T.contrast_ratio(pal.text_sub, pal.bg) >= 4.5
    assert T.contrast_ratio(pal.text_mute, pal.card) >= 3.5
    assert T.contrast_ratio(pal.accent, pal.card) >= 4.5
    for c in (pal.success, pal.danger, pal.info, pal.warning):
        assert T.contrast_ratio(c, pal.card) >= 4.5


def test_palette_follows_theme(qapp):
    setTheme(Theme.DARK); assert T.palette().name == "dark"
    setTheme(Theme.LIGHT); assert T.palette().name == "light"
    setTheme(Theme.DARK)


def test_updown_follows_config(qapp):
    from cryptotrading.config.config import cfg
    old = cfg.upColorGreen.value
    try:
        cfg.upColorGreen.value = True; assert th.updown_colors() == (T.UP_GREEN, T.DOWN_RED)
        cfg.upColorGreen.value = False; assert th.updown_colors() == (T.DOWN_RED, T.UP_GREEN)
    finally:
        cfg.upColorGreen.value = old


def test_qss_generation():
    assert "border-radius:12px" in th.card_qss("x", dark=True)
    assert T.DARK.card in th.card_qss("x", dark=True) and T.LIGHT.card in th.card_qss("x", dark=False)
    assert ":hover" in th.card_qss("x", hover=True)
    assert "font-size:20px" in th.label_qss("title") and "Consolas" in th.label_qss("body", mono=True)
    assert "alternate-background-color" in th.table_qss(True)
    assert th.alpha("#ff8000", 0.5) == "rgba(255,128,0,0.5)"
    assert "rgba" in th.badge_qss("success", True)


def test_components_construct_and_theme_switch(qapp):
    card = th.Card(); card.resize(200, 80)
    tile = th.StatTile("总资产", "12,345.67", "+1.2%", tone="up"); tile.resize(200, 100)
    hdr = th.SectionHeader("持仓", "共 3 个"); hdr.addAction(th.Badge("模拟盘", "accent"))
    empty = th.EmptyState("暂无数据", "添加后显示"); err = th.EmptyState("加载失败", "网络不可用", kind="error")
    sk = th.Skeleton(120, 16)
    for w in (card, tile, hdr, empty, err, sk):
        w.show(); w.grab()
    setTheme(Theme.LIGHT)
    for w in (card, tile, hdr, empty, err, sk):
        w.grab()
    assert T.LIGHT.text_sub in hdr.subLabel.styleSheet()
    setTheme(Theme.DARK)
    assert T.DARK.text_sub in hdr.subLabel.styleSheet()
    assert err.glyph.text() == "!" and empty.glyph.text() != "!"
    assert not empty.hintLabel.isHidden() and not hdr.subLabel.isHidden()


def test_stat_tile_set_value(qapp):
    t = th.StatTile("盈亏", "--"); t.set_value("-3.5%", "今日", tone="down")
    assert t.valueLabel.text() == "-3.5%" and t.tone == "down"
    assert th.updown_colors()[1] in t.valueLabel.styleSheet() or th.updown_colors()[0] in t.valueLabel.styleSheet()


def test_pill_tabs(qapp):
    tabs = th.PillTabs([("spot", "现货"), ("perp", "合约"), ("opt", "期权")]); tabs.resize(300, 32); tabs.show()
    spy = QSignalSpy(tabs.currentChanged)
    assert tabs.current() == "spot" and tabs.keys() == ["spot", "perp", "opt"]
    tabs.set_current("perp")
    assert tabs.current() == "perp" and spy.count() == 1 and spy.at(0)[0] == "perp"
    tabs.set_current("perp"); tabs.set_current("nope"); assert spy.count() == 1
    tabs.set_current("opt", emit=False); assert spy.count() == 1
    tabs.grab()
    from PySide6.QtTest import QTest
    r = tabs._rects[0][0]
    QTest.mouseClick(tabs, Qt.MouseButton.LeftButton, pos=r.center().toPoint())
    assert tabs.current() == "spot"


def test_card_click(qapp):
    from PySide6.QtTest import QTest
    c = th.Card(hoverable=True); c.resize(100, 60); c.show()
    spy = QSignalSpy(c.clicked)
    QTest.mouseClick(c, Qt.MouseButton.LeftButton, pos=c.rect().center())
    assert spy.count() == 1


def test_qcolor_alpha():
    c = th.qcolor("#ff8000", 0.5)
    assert c.isValid() and (c.red(), c.green(), c.blue()) == (255, 128, 0) and abs(c.alphaF() - 0.5) < 0.01
