# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.core import accounts as A
from cryptotrading.core.accounts import Account
from cryptotrading.ui.pages import bot_dialog as D


def test_demo_default():
    assert D.account_options()[0] == ("OKX 模拟盘", "okx-demo")
    it, err = D.build_item("okx-demo", "k", "BTC-USDT")
    assert err is None and it.testnet and it.symbol == "BTC-USDT-SWAP" and it.period == "4h" and it.leverage == 1


def test_live_needs_ack_and_perm():
    st = A.shared_store()
    a = st.add(Account("binance", "real", "k", "s", testnet=False, status="verified", perms="读取,交易"))
    assert D.build_item(a.id, "k", "ETH-USDT")[1] == "实盘账户必须勾选风险确认"
    it, err = D.build_item(a.id, "k", "ETH-USDT", risk_ack=True)
    assert err is None and it.exchange == "binance" and it.symbol == "ETHUSDT" and it.live_confirmed
    b = st.add(Account("okx", "ro", "k", "s", status="verified", perms="读取"))
    assert "交易权限" in D.build_item(b.id, "k", "BTC-USDT")[1]
    c = st.add(Account("okx", "nv", "k", "s"))
    assert "验证" in D.build_item(c.id, "k", "BTC-USDT")[1]
    assert D.build_item("nope", "k", "BTC-USDT")[0] is None
    assert any(i == a.id for _, i in D.account_options()) and all(i != c.id for _, i in D.account_options())
    assert D.build_item("okx-demo", "k", "BTC-USDT", capital=0)[1]
