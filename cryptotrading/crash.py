# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""崩溃记录：启动失败或运行中未捕获异常时写 data/logs/crash.log，并弹窗显示原因。

pythonw / 打包 exe 没有控制台，异常会让程序“静默退出”，这里保证一定留下记录。
"""
from __future__ import annotations

import datetime
import faulthandler
import os
import platform
import sys
import traceback
from pathlib import Path

_fault_file = None


def log_dir() -> Path:
    try:
        from .config import config_dir
        d = Path(config_dir()) / "logs"
    except Exception:
        d = Path.home() / ".cryptotrading" / "logs"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception:
        d = Path(os.environ.get("TEMP") or "/tmp")
    return d


def crash_log_path() -> Path:
    return log_dir() / "crash.log"


def _header() -> str:
    try:
        from . import __version__
    except Exception:
        __version__ = "?"
    return (f"\n===== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} CryptoTrading {__version__} | "
            f"Python {sys.version.split()[0]} | {platform.platform()} | frozen={getattr(sys, 'frozen', False)} =====\n")


def write_crash(exc_type, exc, tb) -> str:
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    try:
        with open(crash_log_path(), "a", encoding="utf-8") as f:
            f.write(_header() + text)
    except Exception:
        pass
    if sys.stderr is not None:
        try:
            sys.stderr.write(text)
        except Exception:
            pass
    return text


def show_crash_dialog(text: str, fatal: bool = True) -> None:
    """尽力弹窗；Qt 不可用时静默。"""
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
        if QApplication.instance() is None:
            return
        for w in QApplication.topLevelWidgets():   # 关闭启动画面，避免挡住对话框
            if w.inherits("QSplashScreen"):
                w.close()
        box = QMessageBox()
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle("CryptoTrading 启动失败" if fatal else "CryptoTrading 出错")
        box.setText(("程序启动时出错，已停止。" if fatal else "程序遇到一个错误。")
                    + f"\n错误日志：{crash_log_path()}")
        box.setDetailedText(text)
        box.exec()
    except Exception:
        pass


def install() -> None:
    """启用 faulthandler（记录段错误等硬崩溃）与全局异常钩子。"""
    global _fault_file
    try:
        _fault_file = open(log_dir() / "fault.log", "a", encoding="utf-8")
        _fault_file.write(_header())
        _fault_file.flush()
        faulthandler.enable(file=_fault_file, all_threads=True)
    except Exception:
        pass

    def hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        text = write_crash(exc_type, exc, tb)
        show_crash_dialog(text, fatal=False)

    sys.excepthook = hook
