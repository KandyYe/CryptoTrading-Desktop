# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""Nuitka standalone 打包。

用法（在仓库根目录）：
    python packaging/build_nuitka.py             # 产物 dist-nuitka/CryptoTrading/CryptoTrading.exe
    python packaging/build_nuitka.py --console   # 带控制台窗口，便于看报错
    python packaging/build_nuitka.py --no-builtin-strategies  # 精简版：不含内置策略
    python packaging/build_nuitka.py --jobs 8    # 并行编译数

编译器：装了 Visual Studio 2022 生成工具（含“使用 C++ 的桌面开发”）会自动用 MSVC；
没装时 Nuitka 会自动下载 MinGW64（仅 Python 3.12 及以下），首次需联网。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys

from _common import build_flags, strategy_modules, APP, ENTRY, EXCLUDES, ICON, ROOT, check_python, numeric_version, rm, version

OUT = ROOT / "dist-nuitka"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--console", action="store_true", help="保留控制台窗口（调试）")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 4)
    ap.add_argument("--no-clean", action="store_true", help="保留 main.build 缓存，二次编译更快")
    ap.add_argument("--no-builtin-strategies", action="store_true",
                    help="不打包 40 个内置策略（精简版：隐藏「内置策略」与看盘页「策略信号」）")
    a = ap.parse_args()
    builtin = not a.no_builtin_strategies
    check_python()

    rm(OUT / f"{APP}")
    rm(OUT / "main.dist")
    if not a.no_clean:
        rm(OUT / "main.build")

    cmd = [
        sys.executable, "-m", "nuitka", "--standalone",
        "--assume-yes-for-downloads",
        f"--jobs={a.jobs}",
        "--enable-plugin=pyside6",
        f"--windows-console-mode={'force' if a.console else 'disable'}",
        f"--windows-icon-from-ico={ICON}",
        f"--company-name={APP}", f"--product-name={APP}",
        "--copyright=Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>",
        f"--file-version={numeric_version()}", f"--product-version={numeric_version()}",
        f"--file-description={APP} {version()}",
        f"--output-dir={OUT}", f"--output-filename={APP}",
        # 本项目：策略按名字动态 import，整个包都编进去，并带上图标等资源
        "--include-package=cryptotrading",
        "--include-package-data=cryptotrading",
        # 第三方
        "--include-package-data=qfluentwidgets",
        "--include-package-data=pyqtgraph",
        "--nofollow-import-to=pyqtgraph.opengl", "--nofollow-import-to=pyqtgraph.examples",
        "--include-package=hyperliquid", "--include-package=eth_account",
        "--include-package-data=tzdata",     # Windows 没有系统时区库
        "--include-module=qasync",
    ]
    for mod in EXCLUDES + ([] if builtin else strategy_modules()):
        cmd.append(f"--nofollow-import-to={mod}")   # 官方说明：优先级高于 --include-package
    cmd.append(str(ENTRY))

    print("[run]", " ".join(cmd))
    with build_flags(builtin):
        rc = subprocess.call(cmd, cwd=ROOT)
    if rc != 0:
        return rc
    src, dst = OUT / "main.dist", OUT / APP
    if src.exists():
        shutil.move(str(src), str(dst))
    print(f"[ok] {dst / (APP + '.exe')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
