# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio

import pytest

from cryptotrading.core import screener as S
from cryptotrading.core import screener_scan as N
from cryptotrading.core.models import Candle, Ticker
from cryptotrading.ui.pages import screener_page as P


class FakeProv:
    up = ["AAA/USDT"]

    def __init__(self, scheme):
        self.scheme = scheme

    async def tickers(self):
        return [Ticker(s, 110, 100, 111, 99, 1, 9e7) for s in self.up] + [Ticker("BBB/USDT", 90, 100, 101, 89, 1, 8e7)]

    async def candles(self, sym, period, limit):
        n = max(limit, 80)
        closes = [100.0] * (n - 12) + [100 * 1.03 ** k for k in range(1, 13)] if sym.startswith("A") else [100.0] * n
        return [Candle(i * 86400_000, c, c * 1.01, c * 0.99, c, 1e6) for i, c in enumerate(closes)]

    async def contract(self, sym):
        return {"funding": 0.1, "oi_chg": 5.0, "ls": 1.0}


@pytest.fixture
def mk(qapp, tmp_path):
    sent = []

    def make(prov=FakeProv):
        p = P.ScreenerPage(store=S.SchemeStore(tmp_path / "s.json"), provider_factory=prov,
                           scan_store=N.ScanStore(tmp_path / "c.json", tmp_path / "st.json"),
                           notifier=lambda t, b: sent.append((t, b)))
        p.load_scheme(S.Scheme("t", [S.Condition("change24", ">", 3)], min_qvol=1e6, id="tid"))
        return p
    make.sent = sent
    return make


def test_scan_toggle_persists_and_notifies_once(mk):
    p = mk()
    assert not p.scanSwitch.isChecked() and not p.scanTimer.isActive()
    p.scanSwitch.setChecked(True)
    assert p.scanTimer.isActive() and p.scanTimer.interval() == 60 * 60000
    cfg_ = p.scanStore.config
    assert cfg_.enabled and cfg_.scheme_obj().name == "t" and cfg_.scheme_obj().id.startswith("tid-")
    new = asyncio.run(p.scan_once())
    assert [h.symbol for h in new] == ["AAA/USDT"] and len(mk.sent) == 1
    title, body = mk.sent[0]
    assert title == "选币提醒 · t" and "AAA/USDT" in body and "1 个新入选" in body
    assert "新入选 1 个" in p.scanStatus.text()
    assert asyncio.run(p.scan_once()) == [] and len(mk.sent) == 1               # 第二次不重复推送
    FakeProv.up = ["AAA/USDT", "CCC/USDT"]
    try:
        again = asyncio.run(p.scan_once())
        assert [h.symbol for h in again] == ["CCC/USDT"] and len(mk.sent) == 2    # 只推新增的
    finally:
        FakeProv.up = ["AAA/USDT"]
    p.scanIntervalBox.setCurrentIndex(p.scanIntervalBox.findData(15))
    assert p.scanTimer.interval() == 15 * 60000 and p.scanStore.config.interval_min == 15
    p.scanSwitch.setChecked(False)
    assert not p.scanTimer.isActive() and not p.scanStore.config.enabled


def test_scan_restores_on_restart(mk, tmp_path, qapp):
    p = mk()
    p.scanSwitch.setChecked(True)
    p2 = P.ScreenerPage(store=S.SchemeStore(tmp_path / "s.json"), provider_factory=FakeProv,
                        scan_store=N.ScanStore(tmp_path / "c.json", tmp_path / "st.json"))
    assert p2.scanSwitch.isChecked() and p2.scanTimer.isActive() and "t" in p2.scanStatus.text()


def test_scan_failure_and_notifier_error_do_not_raise(mk):
    class Boom(FakeProv):
        async def tickers(self):
            raise ConnectionError("x")
    p = mk(Boom)
    p.scanSwitch.setChecked(True)
    assert asyncio.run(p.scan_once()) == [] and "扫描失败" in p.scanStatus.text()
    p2 = mk()
    p2.notifier = lambda t, b: (_ for _ in ()).throw(RuntimeError("tg down"))
    p2.scanSwitch.setChecked(True)
    assert len(asyncio.run(p2.scan_once())) == 1                                  # 推送失败不影响扫描结果


def test_scan_requires_conditions(mk):
    p = mk()
    while p.rows:
        p._remove_row(p.rows[0])
    p.scanSwitch.setChecked(True)
    assert not p.scanSwitch.isChecked() and not p.scanStore.config.enabled


def test_backtest_table(mk):
    p = mk()
    res = asyncio.run(p.backtest_async())
    assert res is not None and p.btResult is res and res.signals >= 1
    assert p.btTable.item(0, 0).text() == "1 天" and p.btTable.item(2, 0).text() == "7 天"
    assert p.btTable.item(0, 1).text() == str(res.stats[1]["n"]) and p.btTable.item(0, 2).text().startswith("+")
    assert "不代表实盘" in p.btStatus.text() and "新入选信号" in p.btStatus.text() and p.btBtn.isEnabled()


def test_backtest_dropped_contract_note_and_failure(mk):
    p = mk()
    p.load_scheme(S.Scheme("c", [S.Condition("change24", ">", 3), S.Condition("funding", ">", 0.01)], min_qvol=1e6))
    asyncio.run(p.backtest_async())
    assert "已忽略" in p.btStatus.text() and "资金费率" in p.btStatus.text()

    class Boom(FakeProv):
        async def tickers(self):
            raise ConnectionError("x")
    q = mk(Boom)
    assert asyncio.run(q.backtest_async()) is None and "回看失败" in q.btStatus.text() and q.btBtn.isEnabled()
