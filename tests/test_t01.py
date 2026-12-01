# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.core.accounts import Account, AccountStore


def test_encrypted_roundtrip(tmp_path):
    st = AccountStore(tmp_path / "a.json", tmp_path / "k")
    st.add(Account("OKX", "测试", "abcd1234efgh", "SECRETVALUE", "pp"))
    raw = (tmp_path / "a.json").read_text("utf-8")
    assert "SECRETVALUE" not in raw and "abcd1234efgh" not in raw
    st2 = AccountStore(tmp_path / "a.json", tmp_path / "k")
    a = st2.accounts[0]
    assert a.api_secret == "SECRETVALUE" and a.testnet and a.masked() == "abcd****efgh"
    st2.remove(a.id)
    assert AccountStore(tmp_path / "a.json", tmp_path / "k").accounts == []


def test_page(qapp, tmp_path):
    from cryptotrading.ui.pages.account_page import AccountPage
    import asyncio
    from cryptotrading.core.account_verify import VerifyResult

    async def ver(acc):
        return VerifyResult(True, "", ["读取", "交易"])
    p = AccountPage(store=AccountStore(tmp_path / "a.json", tmp_path / "k"), verifier=ver)
    p.keyEdit.setText("k" * 10)
    p.secretEdit.setText("s")
    p.passEdit.setText("pp")
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    p.add_from_form()
    loop.run_until_complete(p._task)
    assert p.table.rowCount() == 1
