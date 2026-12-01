# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F17q 主图指标：Vegas 通道（维加斯隧道）、唐奇安通道 Donchian —— 计算手算校验、默认参数、开关与参数修改后重绘、多图同步。"""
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


def test_donchian_hand_calc():
    h = [10, 12, 11, 15, 13, 9]
    l = [8, 9, 7, 10, 11, 6]
    up, mid, lo = ind.donchian(h, l, 3)
    assert np.isnan(up[:2]).all() and np.isnan(lo[:2]).all() and np.isnan(mid[:2]).all()
    assert list(up[2:]) == [12, 15, 15, 15]
    assert list(lo[2:]) == [7, 7, 7, 6]
    assert list(mid[2:]) == [9.5, 11, 11, 10.5]
    up, _, _ = ind.donchian(h, l, 10)   # 数据不足 N 根全为 NaN
    assert np.isnan(up).all()


def test_ema_seeded_and_vegas_hand_calc():
    x = [1.0, 2.0, 3.0, 4.0, 5.0]
    e = ind.ema_seeded(x, 3)       # 种子 = (1+2+3)/3 = 2，α = 0.5
    assert np.isnan(e[:2]).all()
    assert list(e[2:]) == [2.0, 3.0, 4.0]
    v = ind.vegas(np.arange(1.0, 801.0))
    assert set(v) == {"FILTER", "T1A", "T1B"}            # 第二隧道默认关闭
    assert np.isnan(v["T1A"][:143]).all() and not np.isnan(v["T1A"][143])
    assert np.isnan(v["T1B"][:168]).all() and v["T1B"][168] == pytest.approx(np.mean(np.arange(1.0, 170.0)))
    v2 = ind.vegas(np.arange(1.0, 801.0), tunnel2=True)
    assert np.isnan(v2["T2B"][:675]).all() and not np.isnan(v2["T2B"][675])


def test_defaults_and_labels():
    s = isx.settings()
    assert s["VEGAS"]["params"] == {"filter": 12, "t1a": 144, "t1b": 169, "tunnel2": False,
                                    "t2a": 576, "t2b": 676, "alpha": 0.15}
    assert s["DC"]["params"] == {"period": 20, "alpha": 0.12}
    assert s.label("VEGAS") == "Vegas(12,144,169)"
    assert s.label("DC") == "DC(20)"
    cfg = s.get("VEGAS")
    cfg["params"]["tunnel2"] = True
    s.update("VEGAS", cfg)
    assert s.label("VEGAS") == "Vegas(12,144,169,576,676)"


@pytest.mark.parametrize("key,mutate", [
    ("VEGAS", lambda c: c["params"].update(t1a=0)),
    ("VEGAS", lambda c: c["params"].update(t2b=1001)),
    ("VEGAS", lambda c: c["params"].update(alpha=1.5)),
    ("VEGAS", lambda c: c["params"].update(tunnel2="yes")),
    ("DC", lambda c: c["params"].update(period="x")),
    ("DC", lambda c: c["params"].update(alpha=-0.1)),
])
def test_invalid_rejected(key, mutate):
    cfg = isx.settings().get(key)
    mutate(cfg)
    with pytest.raises(ValueError):
        isx.settings().update(key, cfg)


def _page(n=800):
    from cryptotrading.ui.pages.chart_page import ChartPage
    pg = ChartPage()
    pg.set_candles(demo_candles("BTC/USDT", "15m", n))
    pg.set_main_indicator("无")
    return pg


def test_toggle_and_redraw(qapp):
    pg = _page()
    pg.set_main_enabled("VEGAS", True)
    assert len(pg.mainItems) == 3 and len(pg.fillItems) == 1           # EMA12/144/169 + 一段隧道填充
    assert pg.legend_text("VEGAS", 799).startswith("Vegas(12,144,169)  EMA12 ")
    pg.set_main_enabled("DC", True)
    assert pg.mainEnabled == ["VEGAS", "DC"]
    assert len(pg.mainItems) == 6 and len(pg.fillItems) == 2
    assert "DC(20)" in pg.mainLegends["DC"].text()
    # 第二隧道开启 + 修改周期/透明度 → 重绘
    cfg = isx.settings().get("VEGAS")
    cfg["params"].update(tunnel2=True, t1a=100, alpha=0.3)
    isx.settings().update("VEGAS", cfg)
    assert len(pg.mainItems) == 8 and len(pg.fillItems) == 3
    assert "Vegas(12,100,169,576,676)" in pg.mainLegends["VEGAS"].text()
    names = [n for n, _ in pg.main_lines()]
    assert "EMA100" in names and "EMA676" in names
    assert pg.fillItems[0].brush().color().alphaF() == pytest.approx(0.3, abs=0.01)
    # 唐奇安：改周期、隐藏中轨
    closes_h = [c.high for c in pg.candles]
    cfg = isx.settings().get("DC")
    cfg["params"]["period"] = 5
    cfg["lines"][1]["visible"] = False
    isx.settings().update("DC", cfg)
    dc = dict(pg.main_lines())
    assert "DC中" not in dc and dc["DC上"][-1] == max(closes_h[-5:])
    assert len(pg.mainItems) == 7
    # 关闭
    pg.set_main_enabled("VEGAS", False)
    pg.set_main_enabled("DC", False)
    assert pg.mainItems == [] and pg.fillItems == []
    assert not pg.mainLegends["DC"].isVisibleTo(pg.mainLegendBox)
    pg.close()


def test_dialogs(qapp):
    pg = _page(50)
    d = pg.make_indicator_dialog("VEGAS")
    assert set(d.paramEdits) == {"filter", "t1a", "t1b", "tunnel2", "t2a", "t2b", "alpha"}
    d.paramEdits["tunnel2"].setChecked(True)
    d.paramEdits["alpha"].setText("0.25")
    assert d.validate() and d.cfg["params"]["tunnel2"] is True and d.cfg["params"]["alpha"] == 0.25
    d.paramEdits["alpha"].setText("2")
    assert not d.validate()
    dc = pg.make_indicator_dialog("DC")
    dc.paramEdits["period"].setText("55")
    dc.lineRows[1]["visible"].setChecked(False)
    assert dc.validate() and dc.cfg["params"]["period"] == 55 and dc.cfg["lines"][1]["visible"] is False
    pg.close()


def test_multi_sync(qapp, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")
    from cryptotrading.ui.pages.multi_chart import MultiChartPage
    multi = MultiChartPage()
    multi.set_layout("2")
    cells = multi.visible_cells()
    for cp in cells:
        cp.set_candles(demo_candles(cp.symbol, "15m", 200))
        cp.set_main_enabled("DC", True)
    cfg = isx.settings().get("DC")
    cfg["params"]["period"] = 30
    isx.settings().update("DC", cfg)
    for cp in cells:
        assert "DC(30)" in cp.mainLegends["DC"].text()
        assert dict(cp.main_lines())["DC下"][-1] == min(c.low for c in cp.candles[-30:])
    multi.close()
