# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio
from types import SimpleNamespace

from cryptotrading.core import journal_sync as SY
from cryptotrading.core.accounts import Account, AccountStore
from cryptotrading.core.journal import Journal


class FakeCli:
    bitget_product = "SUSDT-FUTURES"

    def __init__(self, pages, fail=False):
        self.pages, self.fail, self.calls = pages, fail, []

    async def _get(self, path, params=None, base=None):
        if self.fail:
            raise RuntimeError("403 forbidden")
        self.calls.append((path, dict(params or {})))
        return self.pages.pop(0) if self.pages else {"data": []}


def okx_page(n, start, now):
    return {"data": [{"instId": "BTC-USDT-SWAP", "side": "buy", "fillSz": "1", "fillPx": "100", "ts": str(now),
                      "fee": "-0.1", "tradeId": str(start + i), "billId": str(start + i)} for i in range(n)]}


def test_okx_paging_dedupe_incremental(tmp_path):
    import time
    now = int(time.time() * 1000)
    j = Journal(tmp_path / "j.sqlite")
    a = Account("okx", "主", "k", "s", "p", True)
    # 100 条 → 继续翻页；第 2 页 5 条；其余类型空
    pages = [okx_page(100, 1000, now), okx_page(5, 5000, now)]
    cli = FakeCli(pages)
    r = asyncio.run(SY.sync_accounts(j, [a], lambda _a: cli))
    assert r["new"] == 105 and not r["errors"]
    assert any(p.get("after") for _, p in cli.calls)
    # 再同步同样数据：去重
    cli2 = FakeCli([okx_page(100, 1000, now), okx_page(5, 5000, now)])
    r2 = asyncio.run(SY.sync_accounts(j, [a], lambda _a: cli2))
    assert r2["new"] == 0
    assert j.get_cursor(SY.account_label(a)) > 0


def test_partial_failure():
    import time
    j = Journal(":memory:")
    a1, a2 = Account("okx", "坏", "k", "s", "p"), Account("bybit", "好", "k", "s")
    good = {"result": {"list": [{"symbol": "BTCUSDT", "side": "Buy", "execQty": "1", "execPrice": "1",
                                 "execTime": str(int(time.time() * 1000)), "execFee": "0", "execId": "e1"}]}}

    def fac(a):
        return FakeCli([], fail=True) if a.exchange == "okx" else FakeCli([good] + [{"result": {"list": []}}] * 40)
    r = asyncio.run(SY.sync_accounts(j, [a1, a2], fac))
    assert r["new"] >= 1 and list(r["errors"].values()) == ["权限不足"]


def test_review_page_accounts_and_sync(qapp, tmp_path):
    from cryptotrading.ui.pages.review_page import ReviewPage
    st = AccountStore(tmp_path / "a.json", tmp_path / "k")
    st.add(Account("okx", "模拟A", "k", "s", "p", True))
    cli = FakeCli([], fail=True)
    pg = ReviewPage(journal=Journal(tmp_path / "j.sqlite"), demo=False, store=st, client_factory=lambda a: cli)
    labels = [pg.accountBox.itemText(i) for i in range(pg.accountBox.count())]
    assert any("模拟A" in x and "模拟盘" in x for x in labels)
    st.add(Account("bybit", "新户", "k", "s"))
    labels = [pg.accountBox.itemText(i) for i in range(pg.accountBox.count())]
    assert any("新户" in x for x in labels)

    async def go():
        t = pg.start_sync()
        assert not pg.refreshBtn.isEnabled()
        assert pg.start_sync() is None
        while t.is_alive() or pg.syncing:
            await asyncio.sleep(0.02)
            qapp.processEvents()
    asyncio.run(go())
    assert pg.refreshBtn.isEnabled() and "失败" in pg.sub.text()


def test_okx_error_code_not_silent():
    """OKX 返回业务错误码时不能被当作空数据，失败原因要带上 code/msg。"""
    j = Journal(":memory:")
    a = Account("okx", "主", "k", "s", "p")
    cli = FakeCli([{"code": "50110", "msg": "Your IP is not in the whitelist", "data": []}])
    r = asyncio.run(SY.sync_accounts(j, [a], lambda _a: cli))
    reason = list(r["errors"].values())[0]
    assert "IP 白名单" in reason and "50110" in reason
    cli2 = FakeCli([{"code": "51000", "msg": "Parameter begin error", "data": []}])
    r2 = asyncio.run(SY.sync_accounts(Journal(":memory:"), [a], lambda _a: cli2))
    assert "51000" in list(r2["errors"].values())[0]


def test_default_factory_uses_proxy(monkeypatch):
    """默认客户端与看盘持仓坞一致使用设置里的代理。"""
    from cryptotrading.config import cfg
    seen = {}

    class P:
        bitget_product = "USDT-FUTURES"

        def __init__(self, acc, proxy=None):
            seen["proxy"] = proxy

        async def _get(self, *a, **k):
            return {"code": "0", "data": []}
    monkeypatch.setattr(SY, "PrivateClient", P)
    monkeypatch.setattr(cfg, "proxy_url", lambda: "http://127.0.0.1:7890")
    asyncio.run(SY.sync_accounts(Journal(":memory:"), [Account("okx", "主", "k", "s", "p")]))
    assert seen["proxy"] == "http://127.0.0.1:7890"
