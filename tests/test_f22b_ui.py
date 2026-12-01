# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import time

from PySide6.QtCore import Qt

from cryptotrading.config import cfg
from cryptotrading.core import market_overview as MO
from cryptotrading.ui.pages import home_page as H


def test_formatters():
    assert H.fmt_usd(2.3e12) == "$2.30T" and H.fmt_usd(3.1e11) == "$310.00B" and H.fmt_usd(None) == "--"
    assert H.fmt_pct(-0.12) == "-0.12%" and H.fmt_pct(56.67, False) == "56.67%" and H.fmt_pct(None) == "--"
    assert H.fmt_price(57968.341) == "57,968.34" and H.fmt_price(142.6) == "142.60" and H.fmt_price(0.391) == "0.391"
    assert H.fmt_price(0.0000092) == "0.0000092" and H.fmt_price(1.44) == "1.44"


def test_line_options():
    rows = [[1_700_000_000 + i * 86400, 100.0 + i] for i in range(10)]
    o = H.fng_option(rows, 5, "#fac858")
    assert len(o["series"][0]["data"]) == 5 and "areaStyle" in o["series"][0]
    sn = [[1_700_000_000 + i * 3600, 56.0 + i, 11.0, 1, 1] for i in range(3)]
    so = H.share_option(sn)
    assert len(so["series"]) == 2 and so["xAxis"]["data"][0].endswith("时")
    assert H.altseason_option(34)["series"][0]["data"][0]["value"] == 34


def test_demo_page_fills_everything(qapp, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")
    p = H.HomePage()
    p.load()
    assert p.capTile.valueLabel.text() == "$2.30T" and p.fngTile.valueLabel.text() == "12"
    assert p.btcTile.valueLabel.text() == "56.67%"
    assert p.tables["gainers"].rowCount() == 10 and p.tables["gainers"].item(0, 0).text() == "PEPE"
    assert p.tables["volume"].item(0, 2).text().startswith("$")
    assert p.derivTable.item(0, 0).text() == "BTC" and p.derivTable.item(1, 1).text() == "-0.0034%"
    assert p.altLabel.text().startswith("过渡期") and "口径" in p.altNote.text()
    assert all(c.stack.currentWidget() is c.content for c in p.cards.values())
    got = []
    p.symbolActivated.connect(lambda *a: got.append(a))
    p._open_row(p.tables["gainers"], 1)
    assert got == [("okx", "DOGE/USDT", "spot")]


def test_cache_then_error_state(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "0")
    st = MO.OverviewStore(tmp_path / "o.sqlite")
    demo = MO.demo_overview()
    st.put("fng", demo["fng"])
    st.put_error("tvl", "RuntimeError: down")                  # 无缓存 + 失败 -> 错误态
    st.put("stable", demo["stable"]); st.put_error("stable", "timeout")   # 有缓存 + 失败 -> 数据 + 警告徽标
    p = H.HomePage(store=st)
    p._read_cache(); p._fill_all()
    assert p.cards["tvl"].stack.currentWidget() is p.cards["tvl"].err
    assert "down" in p.cards["tvl"].err.hintLabel.text()
    sc = p.cards["stable"]
    assert sc.stack.currentWidget() is sc.content and sc.badge.isVisibleTo(p)
    assert p.fngTile.valueLabel.text() == "12"
    assert p.capTile.valueLabel.text() == "--"                  # 未获取到的数据不编造
    assert p.cards["fng"].footer.text().startswith("来源：alternative.me")


def test_main_window_chart_first_and_start_page(qapp):
    """启动默认看盘；首页等页面懒加载，设置为首页时仍可从首页启动。"""
    from cryptotrading.ui.main_window import MainWindow
    w = MainWindow()
    assert cfg.startPage.value == "chart"
    assert w.stackedWidget.currentWidget() is w.chartPage
    assert not w.homePage.is_built() and not w.strategyPage.is_built()
    old = cfg.startPage.value
    try:
        cfg.startPage.value = "home"
        w2 = MainWindow()
        assert w2.stackedWidget.currentWidget() is w2.homePage
    finally:
        cfg.startPage.value = old
