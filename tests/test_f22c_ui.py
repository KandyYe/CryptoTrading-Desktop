# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio

import pytest

from cryptotrading.core import screener as S
from cryptotrading.core.models import Candle, Ticker
from cryptotrading.ui.pages import screener_page as P


class FakeProv:
    def __init__(self, scheme):
        self.scheme = scheme

    async def tickers(self):
        return [Ticker("AAA/USDT", 110, 100, 111, 99, 1, 9e7), Ticker("BBB/USDT", 90, 100, 101, 89, 1, 8e7)]

    async def candles(self, sym, period, limit):
        base = 100 if sym.startswith("A") else 200
        step = 1 if sym.startswith("A") else -1
        return [Candle(i * 3600_000, base + i * step, base + i * step + 1, base + i * step - 1, base + i * step, 10.0) for i in range(max(limit, 60))]

    async def contract(self, sym):
        return {"funding": 0.1, "oi_chg": 5.0, "ls": 1.0}


@pytest.fixture
def page(qapp, tmp_path):
    return P.ScreenerPage(store=S.SchemeStore(tmp_path / "s.json"), provider_factory=FakeProv)


def test_loads_presets_and_conditions(page):
    names = [i.text() for i in [page.schemeList.item(k) for k in range(page.schemeList.count())]]
    assert names[0].startswith("—") and "强势突破" in names and "低波动收敛" in names and names.count("— 我的方案 —") == 1
    page.schemeList.setCurrentRow(names.index("超跌反弹"))
    assert page.scheme.id == "p_rebound" and len(page.rows) == 3 and page.logicBox.currentData() == "or"
    cur = page.current_scheme()
    assert [c.field for c in cur.conditions] == ["rsi", "dist_high", "macd_golden"] and cur.min_qvol == 1e7
    assert cur.conditions[0].op == "<" and cur.conditions[0].value == 30 and cur.conditions[0].period == "1h"
    assert not page.deleteBtn.isEnabled()                       # 预设不可删


def test_condition_row_roundtrip_and_visibility(qapp):
    r = P.ConditionRow(S.Condition("rsi", "<", 25, "4h", 10, 2.0))
    c = r.condition()
    assert (c.field, c.op, c.value, c.period, c.n, c.weight) == ("rsi", "<", 25.0, "4h", 10, 2.0)
    r2 = P.ConditionRow(S.Condition("macd_golden", period="15m"))
    assert r2.opBox.isHidden() and r2.valueEdit.isHidden() and not r2.periodBox.isHidden()
    assert r2.condition().period == "15m"
    r3 = P.ConditionRow(S.Condition("price", ">", 1))
    assert r3.periodBox.isHidden() and r3.nEdit.isHidden()
    r3.fieldBox.setCurrentIndex(r3.fieldBox.findData("funding"))   # 切换字段套用默认值
    assert r3.valueEdit.text() == "0.05" and r3.unitLabel.text() == "%"
    r3.valueEdit.setText("")
    assert r3.condition().value == 0.0


def test_run_results_and_actions(page, monkeypatch):
    page.load_scheme(S.Scheme("t", [S.Condition("change24", ">", 3), S.Condition("ma_bull", period="1h")], min_qvol=1e6))
    hits = asyncio.run(page.run_async())
    assert [h.symbol for h in hits] == ["AAA/USDT"] and page.table.rowCount() == 1
    assert page.table.item(0, 0).text() == "AAA" and page.table.item(0, 2).text() == "+10.00%"
    assert "均线多头" in page.table.item(0, 5).text() and page.table.item(0, 4).text() == "100"
    assert page.table.cellWidget(0, 6) is not None and len(page.table.cellWidget(0, 6).data) == 30
    assert page.resultTitle.text().endswith("1 个") and page.status.text().startswith("完成")
    got = []
    page.symbolActivated.connect(lambda *a: got.append(a))
    page._open_row(0)
    assert got == [("okx", "AAA/USDT", "spot")]
    from cryptotrading.core import watchlist as W
    wl = W.Watchlist(page.store.path.parent / "wl.json")
    monkeypatch.setattr(P, "shared_watchlist", lambda: wl)
    assert page.add_watchlist() == 1 and wl.has("okx", "AAA/USDT")
    assert page.add_watchlist() == 0                              # 重复不再新增
    reqs = []
    page.alertsRequested.connect(reqs.extend)
    out = page.batch_alerts()
    assert out == [("okx", "AAA/USDT", 110.0)] and reqs == out


def test_invalid_input_and_empty(page):
    page.load_scheme(S.Scheme("t", [S.Condition("price", ">", 1)]))
    while page.rows:
        page._remove_row(page.rows[0])
    assert asyncio.run(page.run_async()) == [] and page.table.rowCount() == 0
    assert page.add_watchlist() == 0 and page.batch_alerts() == []


def test_run_failure_shows_status(qapp, tmp_path):
    class Boom(FakeProv):
        async def tickers(self):
            raise ConnectionError("down")
    p = P.ScreenerPage(store=S.SchemeStore(tmp_path / "s.json"), provider_factory=Boom)
    p.load_scheme(S.Scheme("t", [S.Condition("price", ">", 1)]))
    assert asyncio.run(p.run_async()) == [] and "筛选失败" in p.status.text() and p.runBtn.isEnabled()


def test_save_and_delete_scheme(page):
    page.load_scheme(S.Scheme("t", [S.Condition("rsi", "<", 20, "4h")], "or", "bybit", "swap", min_qvol=3e6))
    page.nameEdit.setText("")
    page.save_scheme()
    assert page.store.custom == []                                # 没有名称不保存
    page.nameEdit.setText("我的超卖")
    page.save_scheme()
    assert [s.name for s in page.store.custom] == ["我的超卖"] and page.scheme.id == page.store.custom[0].id
    s = page.store.custom[0]
    assert s.exchange == "bybit" and s.market == "swap" and s.logic == "or" and s.min_qvol == 3e6 and s.conditions[0].period == "4h"
    assert page.deleteBtn.isEnabled()
    page.delete_scheme()
    assert page.store.custom == []


def test_demo_provider_end_to_end(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")
    p = P.ScreenerPage(store=S.SchemeStore(tmp_path / "s.json"))
    p.load_scheme(S.Scheme("d", [S.Condition("price", ">", 0), S.Condition("rsi", ">", 0, "1h")], min_qvol=1e6))
    hits = asyncio.run(p.run_async())
    assert len(hits) > 5 and all(len(h.spark) == 30 for h in hits)
    p.exBox.setCurrentText("OKX")
    p.marketBox.setCurrentIndex(1)
    assert asyncio.run(p.run_async())


def test_main_window_integration(qapp):
    from cryptotrading.ui.main_window import MainWindow
    w = MainWindow()
    assert w.screenerPage.objectName() == "screenerPage"
    n = len(w.alertPage.store.rules)
    w._add_screener_alerts([("okx", "AAA/USDT", 100.0)])
    rules = w.alertPage.store.rules[n:]
    assert sorted(r.price for r in rules) == [95.0, 105.0] and {r.direction for r in rules} == {"above", "below"}
    got = []
    w.openChart = lambda *a: got.append(a)
    w.screenerPage.symbolActivated.emit("okx", "BTC/USDT", "spot")
