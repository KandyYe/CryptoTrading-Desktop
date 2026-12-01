# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio
from cryptotrading.core.accounts import Account
from cryptotrading.core.assets import AssetService, SnapshotDB, convert
from cryptotrading.exchanges.private import (Balance, LedgerEntry, parse_okx_funding_balances,
                                             parse_okx_bills, parse_bybit_ledger)


class FakeClient:
    def __init__(self, acc):
        self.acc = acc

    async def fetch_balances(self):
        return [Balance("USDT", 100, 20), Balance("BTC", 0.1, 0)]

    async def fetch_funding_balances(self):
        if self.acc.exchange == "bybit":
            raise RuntimeError("boom")
        return [Balance("USDT", 50, 0)]

    async def fetch_ledger(self):
        return [LedgerEntry(10, "trading", "USDT", "fee", -1, 99)]


def make(tmp_path, now):
    accs = [Account("okx", "a", id="A1"), Account("bybit", "b", id="B1")]
    async def prices():
        return {"BTC": 1000.0}
    return AssetService(accs, FakeClient, prices, SnapshotDB(tmp_path / "a.db"),
                        tmp_path / "g.json", now=lambda: now[0])


def test_refresh_and_totals(tmp_path):
    s = make(tmp_path, [1_700_000_000.0])
    asyncio.run(s.refresh())
    assert s.total_usdt(["A1"]) == 270 and s.total_usdt(["B1"]) == 220
    assert "B1:funding" in s.errors
    assert s.by_asset()["USDT"]["value"] == 120 * 2 + 50
    assert s.total_usdt(sub="funding") == 50


def test_pnl_and_snapshot(tmp_path):
    now = [1_700_000_000.0]
    s = make(tmp_path, now)
    asyncio.run(s.refresh())
    assert len(s.db.series(0)) == 1
    now[0] += 60
    asyncio.run(s.refresh())
    assert len(s.db.series(0)) == 1
    s.db.set_principal(400)
    p = s.pnl()
    assert p["history"] == 90 and abs(p["history_pct"] - 22.5) < 1e-9
    assert p["today"] == 0
    assert round(s.pnl("CNY")["total"], 2) == round(490 * 7.2, 2)
    now[0] += 3601
    asyncio.run(s.refresh())
    assert len(s.db.series(0)) == 2


def test_convert():
    assert convert(100, "BTC", 50) == 2 and convert(100, "USD") == 100


def test_groups(tmp_path):
    s = make(tmp_path, [1.0])
    assert [g.id for g in s.groups()] == ["all", "ex:okx", "ex:bybit"]
    g = s.add_group("我的", ["A1", "ZZ"])
    s.update_group(g.id, name="改名")
    got = [x for x in s.groups() if x.id == g.id][0]
    assert got.name == "改名" and got.account_ids == ["A1"]
    s.remove_group(g.id)
    assert len(s.groups()) == 3


def test_ledger_and_parsers(tmp_path):
    s = make(tmp_path, [1.0])
    rows = asyncio.run(s.fetch_ledger(["A1"]))
    assert len(rows) == 1 and rows[0]["account"] == "okx:a"
    assert parse_okx_funding_balances({"data": [{"ccy": "USDT", "availBal": "5", "frozenBal": "1"}]})[0].total == 6
    assert parse_okx_bills({"data": [{"ts": "2000", "ccy": "BTC", "type": "2", "balChg": "1", "bal": "3"}]})[0].ts == 2
    assert parse_bybit_ledger({"result": {"list": [{"transactionTime": "3000", "currency": "X", "type": "T",
                                                    "change": "1", "cashBalance": "2"}]}})[0].balance == 2
