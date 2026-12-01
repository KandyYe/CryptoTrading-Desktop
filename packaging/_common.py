# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""打包脚本共用：路径、版本、清理。"""
from __future__ import annotations

import sys as _sys
for _s in (_sys.stdout, _sys.stderr):  # Windows 控制台 cp1252 下打印中文不崩
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import contextlib
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = "CryptoTrading"
ICON = ROOT / "cryptotrading" / "assets" / "cryptotrading.ico"
ENTRY = ROOT / "main.py"

# 运行时不需要、却会被分析器顺带拉进来的大包
EXCLUDES = ["tkinter", "pytest", "_pytest", "IPython", "matplotlib", "scipy", "PyQt5", "PyQt6", "PySide2"]


def version() -> str:
    text = (ROOT / "cryptotrading" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    return m.group(1) if m else "0.0.0"


def numeric_version() -> str:
    """Windows 文件版本要求 a.b.c.d 纯数字。"""
    nums = [int(x) for x in re.findall(r"\d+", version())][:4]
    return ".".join(str(n) for n in (nums + [0, 0, 0, 0])[:4])


def rm(path: Path) -> None:
    if path.exists():
        print(f"[clean] {path}")
        shutil.rmtree(path, ignore_errors=True)


def check_python() -> None:
    v = sys.version_info
    print(f"[info] Python {sys.version.split()[0]} ({'64' if sys.maxsize > 2**32 else '32'} 位) @ {sys.executable}")
    if sys.maxsize <= 2**32:
        sys.exit("[error] 需要 64 位 Python")
    if v < (3, 10):
        sys.exit("[error] 需要 Python 3.10 及以上（推荐 3.11 / 3.12）")


STRATEGY_PKG = "cryptotrading.strategies"
BUILD_FLAGS = ROOT / "cryptotrading" / "_build_flags.py"


def strategy_modules() -> list[str]:
    """内置策略相关的全部子模块（策略本体 + 基类/指标库），精简版打包时整体排除。"""
    d = ROOT / "cryptotrading" / "strategies"
    return sorted(f"{STRATEGY_PKG}.{p.stem}" for p in d.glob("*.py") if p.stem != "__init__")


@contextlib.contextmanager
def build_flags(builtin_strategies: bool):
    """打包期间写入 cryptotrading/_build_flags.py，结束后删除（不入库）。"""
    BUILD_FLAGS.write_text(
        "# 由打包脚本生成，勿手改、勿提交\n"
        f"BUILTIN_STRATEGIES = {bool(builtin_strategies)}\n", encoding="utf-8")
    print(f"[info] 内置策略：{'打包' if builtin_strategies else '不打包（精简版）'}")
    try:
        yield
    finally:
        BUILD_FLAGS.unlink(missing_ok=True)
