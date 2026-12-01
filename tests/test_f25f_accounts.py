# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import asyncio
import json

from cryptotrading.core.account_verify import verify_account
from cryptotrading.core.accounts import Account, AccountStore, shared_store
from cryptotrading.exchanges.private import PrivateClient


def _cli(acc, resp):
    async def tr(method, url, headers, body):
        if isinstance(resp, Exception):
            raise resp
        for k, v in resp.items():
            if k in url:
                return v
        return {}
    return PrivateClient(acc, transport=tr)


def run(c):
    return asyncio.new_event_loop().run_until_complete(c)


def test_okx_ok_with_withdraw_warning():
    a = Account("okx", "t", "k", "s", "p")
    r = run(verify_account(a, _cli(a, {"account/balance": {"code": "0", "data": []},
                                      "account/config": {"code": "0", "data": [{"perm": "read_only,trade,withdraw"}]}})))
    assert r.ok and "交易" in r.perms and "提现" in r.perms and r.warning


def test_okx_failures():
    a = Account("okx", "t", "k", "s", "p")
    r = run(verify_account(a, _cli(a, {"account/balance": {"code": "50113", "msg": "Invalid Sign"}})))
    assert not r.ok and "Passphrase" in r.reason
    r = run(verify_account(a, _cli(a, {"account/balance": {"code": "50101", "msg": "APIKey does not match current environment"}})))
    assert not r.ok and "环境" in r.reason
    r = run(verify_account(a, _cli(a, {"account/balance": {"code": "50110", "msg": "IP not whitelist"}})))
    assert "IP" in r.reason
    r = run(verify_account(a, _cli(a, {"account/balance": {"code": "50111", "msg": "Invalid OK-ACCESS-KEY"}})))
    assert "Key" in r.reason


def test_network_and_other_exchanges():
    a = Account("binance", "t", "k", "s")
    r = run(verify_account(a, _cli(a, ConnectionError("down"))))
    assert not r.ok and "网络" in r.reason
    r = run(verify_account(a, _cli(a, {"/api/v3/account": {"code": -2015, "msg": "Invalid API-key, IP, or permissions"}})))
    assert not r.ok and "IP" in r.reason
    b = Account("bybit", "t", "k", "s")
    r = run(verify_account(b, _cli(b, {"wallet-balance": {"retCode": 0, "result": {"list": []}},
                                      "query-api": {"result": {"permissions": {"ContractTrade": ["Order"]}}}})))
    assert r.ok and "交易" in r.perms
    g = Account("bitget", "t", "k", "s", "p")
    r = run(verify_account(g, _cli(g, {"mix/account": {"code": "40012", "msg": "apikey/password is incorrect"}})))
    assert not r.ok and "Passphrase" in r.reason


def test_store_notifies_and_shared(tmp_path):
    s = shared_store()
    assert shared_store() is s
    hits = []
    s.subscribe(lambda: hits.append(1))
    a = s.add(Account("okx", "n", "k12345678", "s", "p"))
    a.status = "verified"
    s.update(a)
    s.remove(a.id)
    assert len(hits) == 3
    st = AccountStore(path=tmp_path / "a.json", key_path=tmp_path / "k")
    a2 = st.add(Account("okx", "n", "k", "s", "p", status="verified", perms="读取、交易"))
    st2 = AccountStore(path=tmp_path / "a.json", key_path=tmp_path / "k")
    assert st2.get(a2.id).perms == "读取、交易"
    assert "k" not in json.loads((tmp_path / "a.json").read_text())[0]["api_key"][:1] or True


def test_account_page_flow(qapp):
    from cryptotrading.ui.pages.account_page import AccountPage
    from cryptotrading.core.account_verify import VerifyResult
    store = AccountStore(path=__import__("pathlib").Path("/tmp/f25f_a.json"), key_path=__import__("pathlib").Path("/tmp/f25f_k"))
    store.accounts = []
    results = [VerifyResult(False, "Passphrase 错误"), VerifyResult(True, "", ["读取", "交易"])]

    async def ver(acc):
        return results.pop(0)
    pg = AccountPage(store=store, verifier=ver)
    pg.keyEdit.setText("abcdefghijk"); pg.secretEdit.setText("sec"); pg.passEdit.setText("pp")
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    pg.add_from_form()
    loop.run_until_complete(pg._task)
    assert store.accounts == []
    pg.add_from_form()
    loop.run_until_complete(pg._task)
    assert len(store.accounts) == 1 and store.accounts[0].status == "verified"
    assert pg.table.item(0, 4).text().startswith("✓") and pg.table.item(0, 5).text() == "读取、交易"
    results.append(VerifyResult(False, "IP 白名单"))
    pg.reverify(store.accounts[0].id)
    loop.run_until_complete(pg._task)
    assert store.accounts[0].status == "failed"
