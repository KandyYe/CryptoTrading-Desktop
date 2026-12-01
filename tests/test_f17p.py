# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F17p 指标参数设置：默认参数、计算随参数变化、indicators.json 保存/加载、恢复默认、非法输入、看盘页与多图页同步。"""
import json

import numpy as np
import pytest

from cryptotrading.core import indicator_settings as isx
from cryptotrading.core import indicators as ind
from cryptotrading.core.datahub import demo_candles


@pytest.fixture(autouse=True)
def fresh_settings():
    isx.settings().reset()
    yield
    isx.settings().reset()


def periods(key):
    return [ln["period"] for ln in isx.settings()[key]["lines"]]


def test_defaults():
    s = isx.settings()
    assert periods("MA") == [5, 10, 20, 30, 60]
    assert periods("EMA") == [12, 26]
    assert periods("RSI") == [6, 12, 24]
    assert s["BOLL"]["params"] == {"period": 20, "mult": 2.0}
    assert s["MACD"]["params"] == {"fast": 12, "slow": 26, "signal": 9}
    assert s["KDJ"]["params"] == {"n": 9, "m1": 3, "m2": 3}
    for k in isx.ALL_KEYS:
        assert s[k]["width"] == 1.2
        assert all(ln["visible"] and ln["color"].startswith("#") for ln in s[k]["lines"])
    assert [s.label(k) for k in ("MA", "BOLL", "MACD", "RSI", "KDJ")] == [
        "MA(5,10,20,30,60)", "BOLL(20,2)", "MACD(12,26,9)", "RSI(6,12,24)", "KDJ(9,3,3)"]


def test_kdj_params_default_unchanged():
    x = np.cumsum(np.random.default_rng(3).normal(size=60)) + 50
    k, d, j = ind.kdj(x + 1, x - 1, x)
    k2, d2, j2 = ind.kdj(x + 1, x - 1, x, 9, 3, 3)
    assert np.allclose(k, k2) and np.allclose(j, 3 * k - 2 * d)
    k5, _, _ = ind.kdj(x + 1, x - 1, x, 9, 5, 3)
    assert not np.allclose(k, k5)


def test_save_load_and_reset(tmp_path):
    p = tmp_path / "indicators.json"
    s = isx.IndicatorSettings(p)
    cfg = s.get("BOLL")
    cfg["params"] = {"period": 26, "mult": 2.5}
    cfg["lines"][1]["color"] = "#112233"
    s.update("BOLL", cfg)
    raw = json.loads(p.read_text(encoding="utf-8"))
    assert raw["BOLL"]["params"] == {"period": 26, "mult": 2.5}
    s2 = isx.IndicatorSettings(p)
    assert s2["BOLL"]["params"]["period"] == 26 and s2["BOLL"]["lines"][1]["color"] == "#112233"
    assert s2.label("BOLL") == "BOLL(26,2.5)"
    s2.reset("BOLL")
    assert isx.IndicatorSettings(p)["BOLL"] == isx.defaults("BOLL")
    # 文件损坏的单项回退默认
    raw = json.loads(p.read_text(encoding="utf-8"))
    raw["MACD"]["params"]["fast"] = "abc"
    p.write_text(json.dumps(raw), encoding="utf-8")
    assert isx.IndicatorSettings(p)["MACD"] == isx.defaults("MACD")


def test_global_file_in_config_dir(cv_home):
    s = isx.settings()
    cfg = s.get("RSI")
    cfg["lines"] = cfg["lines"][:2]
    s.update("RSI", cfg)
    assert s.path == cv_home / "indicators.json"
    assert len(json.loads(s.path.read_text(encoding="utf-8"))["RSI"]["lines"]) == 2


@pytest.mark.parametrize("key,mutate", [
    ("MA", lambda c: c["lines"][0].update(period=0)),
    ("MA", lambda c: c["lines"][0].update(period=501)),
    ("MA", lambda c: c["lines"][0].update(period="7.5")),
    ("MA", lambda c: c["lines"][0].update(period="abc")),
    ("MA", lambda c: c.update(lines=[])),
    ("MA", lambda c: c["lines"][0].update(color="red")),
    ("BOLL", lambda c: c["params"].update(mult=0)),
    ("BOLL", lambda c: c["params"].update(mult="-1")),
    ("MACD", lambda c: c["params"].update(fast=30)),      # 快线须小于慢线
    ("KDJ", lambda c: c["params"].update(n=-3)),
    ("EMA", lambda c: c.update(width=0)),
])
def test_invalid_rejected(key, mutate):
    s = isx.settings()
    before = s.get(key)
    cfg = s.get(key)
    mutate(cfg)
    with pytest.raises(ValueError):
        s.update(key, cfg)
    assert s[key] == before


def test_ma_period_change_recalc(qapp):
    from cryptotrading.ui.pages.chart_page import ChartPage
    pg = ChartPage()
    pg.set_candles(demo_candles("BTC/USDT", "15m", 120))
    closes = [c.close for c in pg.candles]
    cfg = isx.settings().get("MA")
    cfg["lines"] = [{"period": 7, "color": "#ff0000", "visible": True}]
    isx.settings().update("MA", cfg)
    name, arr = pg.main_lines()[0]
    assert name == "MA7" and len(pg.mainItems) == 1
    assert np.isnan(arr[5]) and arr[6] == pytest.approx(sum(closes[:7]) / 7)
    assert arr[-1] == pytest.approx(sum(closes[-7:]) / 7)
    assert pg.legend_text("MA", len(closes) - 1).startswith("MA(7)  MA7 ")
    pg.close()


def test_dialog_validation(qapp):
    from cryptotrading.ui.pages.chart_page import ChartPage
    pg = ChartPage()
    d = pg.make_indicator_dialog("MA")
    assert [r["period"].text() for r in d.lineRows] == ["5", "10", "20", "30", "60"]
    d.lineRows[0]["period"].setText("0")
    assert not d.validate() and d.cfg is None and "周期" in d.errLabel.text()
    d.lineRows[0]["period"].setText("abc")
    assert not d.validate()
    d.lineRows[0]["period"].setText("7")
    d._add_new_line()
    assert len(d.lineRows) == 6
    d._remove_row(d.lineRows[-1])
    assert d.validate() and d.cfg["lines"][0]["period"] == 7
    # 倍数为正小数
    b = pg.make_indicator_dialog("BOLL")
    b.paramEdits["mult"].setText("0")
    assert not b.validate()
    b.paramEdits["mult"].setText("2.5")
    b.paramEdits["period"].setText("26")
    assert b.validate() and b.cfg["params"] == {"period": 26, "mult": 2.5}
    # 恢复默认按钮重建表单
    b.resetBtn.click()
    assert b.validate() and b.cfg == isx.defaults("BOLL")
    # 输入框是 NumEdit（可键入）而非 SpinBox
    from cryptotrading.ui.pages.num_edit import NumEdit
    assert isinstance(b.paramEdits["period"], NumEdit)
    pg.close()


def test_dialog_follows_theme(qapp):
    """深色主题下对话框为深底、标题为浅色字；浅色主题相反。"""
    from qfluentwidgets import Theme, setTheme
    from cryptotrading.ui.pages.chart_page import ChartPage
    pg = ChartPage()
    pg.resize(900, 700)
    try:
        for theme, dark in ((Theme.DARK, True), (Theme.LIGHT, False)):
            setTheme(theme)
            qapp.processEvents()
            d = pg.make_indicator_dialog("MACD")
            d.resize(900, 700)
            d.widget.adjustSize()
            img = d.widget.grab().toImage()
            bg = img.pixelColor(img.width() // 2, 8)
            assert (bg.lightness() < 100) == dark, bg.name()
            fg = d.titleLabel.palette().color(d.titleLabel.foregroundRole())
            assert (fg.lightness() > 150) == dark, fg.name()
            pg.show_indicator_menu()
            assert ("#2b2d31" in pg.indMenu.styleSheet()) == dark
            pg.indMenu.hide()
            d.deleteLater()
    finally:
        setTheme(Theme.LIGHT)
    pg.close()


def test_menu_and_legend_open_settings(qapp, monkeypatch):
    from cryptotrading.ui.pages.chart_page import ChartPage
    pg = ChartPage()
    pg.set_candles(demo_candles("BTC/USDT", "15m", 150))
    pg.show_indicator_menu()
    m = pg.indMenu
    assert m.checks["MA"].isChecked() and m.radios["MACD"].isChecked()
    m.checks["BOLL"].click()
    assert pg.mainEnabled == ["MA", "BOLL"]
    m.radios["KDJ"].click()
    assert pg.subIndicator == "KDJ"
    opened = []
    monkeypatch.setattr(pg, "open_indicator_settings", lambda k: opened.append(k))
    m._open("BOLL")
    qapp.processEvents()
    # 图例单击
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    pg.mainLegends["MA"].clicked.emit("MA")
    QTest.mouseClick(pg.subLegend, Qt.MouseButton.LeftButton, pos=QPoint(3, 3))
    assert opened[:1] == ["BOLL"]
    assert pg.mainLegends["BOLL"].isVisibleTo(pg.mainLegendBox) and "BOLL(20,2)" in pg.mainLegends["BOLL"].text()
    assert "KDJ(9,3,3)" in pg.subLegend.text()
    m.hide()
    pg.close()


def test_open_settings_applies(qapp, monkeypatch):
    """open_indicator_settings：对话框确定后写入全局并重绘。"""
    from cryptotrading.ui.pages.chart_page import ChartPage
    from cryptotrading.ui.pages import indicator_dialog as idlg
    pg = ChartPage()
    pg.set_candles(demo_candles("BTC/USDT", "15m", 150))
    pg.set_sub_indicator("MACD")

    def fake_exec(self):
        self.paramEdits["fast"].setText("8")
        self.paramEdits["slow"].setText("21")
        self.paramEdits["signal"].setText("5")
        return 1 if self.validate() else 0
    monkeypatch.setattr(idlg.IndicatorSettingsDialog, "exec", fake_exec)
    assert pg.open_indicator_settings("MACD")
    assert isx.settings()["MACD"]["params"] == {"fast": 8, "slow": 21, "signal": 5}
    assert "MACD(8,21,5)" in pg.subLegend.text()
    pg.close()


def test_sync_chart_and_multi(qapp, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")
    from cryptotrading.ui.pages.chart_page import ChartPage
    from cryptotrading.ui.pages.multi_chart import MultiChartPage
    single = ChartPage()
    single.set_candles(demo_candles("BTC/USDT", "15m", 150))
    multi = MultiChartPage()
    multi.set_layout("4")
    for i, cp in enumerate(multi.visible_cells()):
        cp.set_candles(demo_candles(cp.symbol, "15m", 150))
    charts = [single, *multi.visible_cells()]
    assert all(len(c.mainItems) == 5 for c in charts)
    cfg = isx.settings().get("MA")
    cfg["lines"] = cfg["lines"][:2] + [{"period": 99, "color": "#00ff00", "visible": True}]
    cfg["lines"][1]["visible"] = False
    isx.settings().update("MA", cfg)
    for c in charts:
        assert [n for n, _ in c.main_lines()] == ["MA5", "MA99"]
        assert len(c.mainItems) == 2
        assert "MA(5,99)" in c.mainLegends["MA"].text()
    isx.settings().reset()
    assert all(len(c.mainItems) == 5 for c in charts)
    single.close()
    multi.close()
