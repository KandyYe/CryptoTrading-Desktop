# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import importlib
from cryptotrading import i18n


def test_core_messages_have_english():
    from cryptotrading.i18n.en_US import EN
    assert EN["Passphrase 错误"] == "Wrong passphrase"
    assert EN["下单失败"] == "Order failed"
    assert "{v0}" in EN["交易所返回错误 {v0}：{v1}"]


def test_core_modules_import():
    for m in ["account_verify", "alerts", "screener", "orders", "journal_review", "strategy.catalog",
              "strategy.dex_copy", "strategy_exec", "exec_runner", "market_overview", "indicator_settings"]:
        importlib.import_module("cryptotrading.core." + m)
    importlib.import_module("cryptotrading.exchanges.private_ws")
