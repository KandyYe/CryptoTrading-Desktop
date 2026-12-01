# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""版本功能开关（编译时决定）。

打包脚本按 --no-builtin-strategies 生成 cryptotrading/_build_flags.py（不入库），
源码运行时没有该文件，默认全部功能开启；也可用环境变量 CT_BUILTIN_STRATEGIES=0 模拟精简版。
"""
from __future__ import annotations

import os

try:  # 打包时生成
    from ._build_flags import BUILTIN_STRATEGIES as _BUILD_BUILTIN  # type: ignore
except Exception:  # noqa: BLE001
    _BUILD_BUILTIN = False  # 公开版：不含内置策略


def builtin_strategies_enabled() -> bool:
    """是否提供内置策略（40 个翻转策略：策略页「内置策略」、看盘页「策略信号」、内置策略机器人）。"""
    env = os.environ.get("CT_BUILTIN_STRATEGIES", "").strip().lower()
    if env in ("0", "false", "no", "off"):
        return False
    return bool(_BUILD_BUILTIN)


RELEASE_REPO = "KandyYe/CryptoTrading-Desktop"
