# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""捐赠地址常量（写死，不从网络拉取，防篡改）。未填写（空串）的币种不显示。"""
from __future__ import annotations

# (币种, 网络, 地址)
DONATE_ADDRESSES = [
    ("USDT", "TRC20", "TVN21TR7Lhev6XMq1aEsB4BM1GDwViyvaY"),
    ("USDT", "ERC20", "0x8E916E8933f763B999f10e390709F2F7841d0eF1"),
    ("USDC", "ERC20", ""),
    ("BTC", "Bitcoin", ""),
    ("ETH", "Ethereum", "0x8E916E8933f763B999f10e390709F2F7841d0eF1"),
    ("SOL", "Solana", ""),
]

THIRD_PARTY = [
    ("PySide6", "LGPLv3"), ("PySide6-Fluent-Widgets", "GPLv3"), ("pyqtgraph", "MIT"),
    ("qasync", "BSD"), ("numpy", "BSD"), ("pandas", "BSD"), ("aiohttp", "Apache-2.0"),
    ("websockets", "BSD"), ("cryptography", "Apache-2.0 / BSD"),
    ("hyperliquid-python-sdk", "MIT"), ("segno", "BSD"),
]


def active_addresses():
    return [(c, n, a.strip()) for c, n, a in DONATE_ADDRESSES if a and a.strip()]


def qr_matrix(text: str):
    """返回二维码布尔矩阵（本地生成）。"""
    import segno
    return [[bool(v) for v in row] for row in segno.make(text, error="m").matrix]
