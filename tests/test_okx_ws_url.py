# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.exchanges import okx


def test_okx_ws_urls_no_legacy_port():
    assert okx.WS_PUBLIC == "wss://ws.okx.com/ws/v5/public"
    assert okx.WS_BUSINESS == "wss://ws.okx.com/ws/v5/business"
