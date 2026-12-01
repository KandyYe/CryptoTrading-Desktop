# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F17m 市场页：根因（无事件循环时静默放弃加载）修复、缓存优先显示、后台更新、失败提示与重试。"""
import asyncio

import pytest
from PySide6.QtCore import QItemSelectionModel, Qt

from cryptotrading.core.models import Ticker
from cryptotrading.core.ticker_cache import TickerCache
from cryptotrading.core.watchlist import Watchlist, shared_watchlist


@pytest.fixture(autouse=True)
def _no_demo(monkeypatch, tmp_path, qapp):
    monkeypatch.delenv("CRYPTOTRADING_DEMO", raising=False)
    monkeypatch.setenv("CRYPTOTRADING_HOME", str(tmp_path))   # 每个用例独立缓存目录
    yield


def _old():
    return [Ticker("BTC/USDT", 100, 90, 110, 80, 1, 5e9), Ticker("ETH/USDT", 50, 60, 70, 40, 1, 2e6),
            Ticker("SOL/USDT", 10, 10, 11, 9, 1, 3e3)]


def _new():
    return [Ticker("BTC/USDT", 120, 90, 125, 80, 1, 6e9), Ticker("ETH/USDT", 55, 60, 70, 40, 1, 2e6),
            Ticker("SOL/USDT", 11, 10, 12, 9, 1, 3e3), Ticker("XRP/USDT", 1, 1, 1, 1, 1, 1e5)]


class FakeAdapter:
    def __init__(self, result):
        self.result = result

    async def fetch_tickers(self, market="spot"):
        if isinstance(self.result, Exception):
            raise self.result
        return list(self.result)


def _patch_adapter(monkeypatch, result):
    import cryptotrading.exchanges as exs
    monkeypatch.setattr(exs, "create_adapter", lambda name, proxy=None: FakeAdapter(result))


def _page():
    from cryptotrading.ui.pages.market_table import MarketTablePage
    return MarketTablePage("m", "市场", False)


def _syms(pg):
    return [pg.proxy.index(r, 1).data() for r in range(pg.proxy.rowCount())]


def test_cache_roundtrip(tmp_path):
    c = TickerCache(tmp_path / "tc")
    assert c.load("okx") is None
    ts = c.save("okx", "spot", _old())
    rows, got = c.load("okx")
    assert got == ts and [t.symbol for t in rows] == ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
    assert rows[0].quote_vol24h == 5e9


def test_no_loop_marks_pending_instead_of_silently_empty():
    pg = _page()
    pg.load()                       # MainWindow 构造时就是这种情况
    assert pg._pendingLoad is True  # 原来直接 return，之后再也不加载 → 市场页为空
    assert "等待加载" in pg.cacheLabel.text()


def test_cache_shown_immediately():
    pg = _page()
    TickerCache().save(pg.model.exchange, "spot", _old())
    pg.load()                       # 无事件循环也立即显示缓存
    assert pg.proxy.rowCount() == 3
    assert pg.cacheLabel.text().startswith("缓存数据 · 更新于 ")
    assert pg.statusLabel.text() == "3 个交易对"


def test_background_update_replaces_and_keeps_sort_selection(monkeypatch):
    pg = _page()
    pg.resize(900, 300)
    TickerCache().save(pg.model.exchange, "spot", _old())
    pg.load()
    pg.table.sortByColumn(2, Qt.SortOrder.AscendingOrder)       # 按最新价升序
    eth = _syms(pg).index("ETH/USDT")
    pg.table.selectionModel().select(pg.proxy.index(eth, 0),
                                     QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
    assert pg.selected_symbols() == ["ETH/USDT"]
    _patch_adapter(monkeypatch, _new())
    asyncio.run(pg._fetch())
    assert pg.proxy.rowCount() == 4
    assert _syms(pg) == ["XRP/USDT", "SOL/USDT", "ETH/USDT", "BTC/USDT"]   # 排序保持
    assert pg.selected_symbols() == ["ETH/USDT"]                          # 选中保持
    assert pg.cacheLabel.text().startswith("更新于 ") and not pg._data_cached
    assert pg.errorBar.isHidden()
    rows, _ = TickerCache().load(pg.model.exchange, "spot")             # 新数据写入缓存
    assert len(rows) == 4
    # 同一批交易对再次更新：就地更新，不重置模型
    resets = []
    pg.model.modelReset.connect(lambda: resets.append(1))
    _patch_adapter(monkeypatch, [Ticker(t.symbol, t.last * 2, t.open24h, t.high24h, t.low24h, 1, t.quote_vol24h)
                                 for t in _new()])
    asyncio.run(pg._fetch())
    assert resets == [] and pg.selected_symbols() == ["ETH/USDT"]
    btc = [r for r in range(4) if pg.model.rows[r].symbol == "BTC/USDT"][0]
    assert pg.model.index(btc, 2).data() == "240.0000"


def test_network_failure_keeps_cache_and_shows_retry(monkeypatch):
    pg = _page()
    TickerCache().save(pg.model.exchange, "spot", _old())
    pg.load()
    _patch_adapter(monkeypatch, ConnectionError("proxy refused"))
    asyncio.run(pg._fetch())
    assert pg.proxy.rowCount() == 3                     # 缓存保留
    assert not pg.errorBar.isHidden()
    assert "加载失败" in pg.errorLabel.text() and "ConnectionError" in pg.errorLabel.text()
    assert "缓存" in pg.errorLabel.text()
    assert pg.retryBtn.text() == "重试"
    # 重试：恢复网络后成功并隐藏提示
    _patch_adapter(monkeypatch, _new())
    called = []
    monkeypatch.setattr(pg, "load", lambda: called.append(1) or asyncio.run(pg._fetch()))
    pg.retryBtn.click()
    assert called and pg.errorBar.isHidden() and pg.proxy.rowCount() == 4


def test_failure_without_cache_is_not_silent(monkeypatch):
    pg = _page()
    _patch_adapter(monkeypatch, TimeoutError())
    asyncio.run(pg._fetch())
    assert pg.proxy.rowCount() == 0
    assert not pg.errorBar.isHidden() and "TimeoutError" in pg.errorLabel.text()


def test_watchlist_page_uses_cache_then_updates(monkeypatch):
    from cryptotrading.ui.pages.market_table import MarketTablePage
    wl = shared_watchlist()
    wl.add(Watchlist.key("bybit", "ETH/USDT"))
    TickerCache().save("bybit", "spot", _old())
    wp = MarketTablePage("w", "自选", True)
    wp.load()
    r = [i for i in range(wp.model.rowCount()) if wp.model.rows[i].symbol == "ETH/USDT"][0]
    assert wp.model.index(r, 2).data() == "50.0000"          # 缓存价立即显示
    assert wp.cacheLabel.text().startswith("缓存数据")
    _patch_adapter(monkeypatch, _new())
    asyncio.run(wp._fetch_groups({("bybit", "spot"): ["ETH/USDT"]}))
    r = [i for i in range(wp.model.rowCount()) if wp.model.rows[i].symbol == "ETH/USDT"][0]
    assert wp.model.index(r, 2).data() == "55.0000"
    assert wp.cacheLabel.text().startswith("更新于")
    wl.remove(Watchlist.key("bybit", "ETH/USDT"))
