# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import os
os.environ["CRYPTOTRADING_DEMO"] = "1"
import asyncio
import pytest
from cryptotrading.ui.pages.assets_page import AssetsPage, demo_service


def make(tmp_path):
    return AssetsPage(None, service=demo_service(tmp_path / "a.db", tmp_path / "g.json"))


def test_table_rows_merge(qapp, tmp_path):
    p = make(tmp_path)
    assets = [p.coinTable.item(i, 0).text() for i in range(p.coinTable.rowCount())]
    assert assets.count("USDT") == 1 and "BTC" in assets
    assert p.coinTable.columnCount() == 9


def test_hide_small(qapp, tmp_path):
    p = make(tmp_path)
    n = p.coinTable.rowCount()
    p.small_threshold = 5000
    p.hideSmallBox.setChecked(True)
    assert p.coinTable.rowCount() < n


def test_breakdown_and_series(tmp_path):
    p = None
    from cryptotrading.ui.pages.assets_page import demo_service as d
    s = d(tmp_path / "a.db", tmp_path / "g.json")
    bd = s.account_breakdown("BTC")
    assert len(bd) == 2
    assert s.coin_series("NOPE") == []


def test_transfer_validate(qapp, tmp_path):
    p = make(tmp_path)
    dlg = p.transfer_dialog("USDT", auto=True)
    dlg.qtyEdit.setText("1"); assert dlg.validate() == "请先勾选确认"
    dlg.confirmBox.setChecked(True); assert dlg.validate() is None
    dlg.qtyEdit.setText("99999999"); assert dlg.validate() == "数量超出可用范围"


def test_transfer_service_unsupported(tmp_path):
    from cryptotrading.ui.pages.assets_page import demo_service as d
    s = d(tmp_path / "a.db", tmp_path / "g.json")
    with pytest.raises(NotImplementedError):
        asyncio.run(s.transfer("demo1", "USDT", 1, "trading", "funding"))
    with pytest.raises(ValueError):
        asyncio.run(s.transfer("demo1", "USDT", 0, "trading", "funding"))
