# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""崩溃日志：异常写入 logs/crash.log，不依赖控制台。"""
import sys


def test_write_crash_creates_log(tmp_path, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_HOME", str(tmp_path))
    from cryptotrading import crash
    monkeypatch.setattr(crash, "log_dir", lambda: tmp_path)
    try:
        raise RuntimeError("boom-启动")
    except RuntimeError:
        crash.write_crash(*sys.exc_info())
    text = (tmp_path / "crash.log").read_text(encoding="utf-8")
    assert "boom-启动" in text and "CryptoTrading" in text


def test_write_crash_without_stderr(tmp_path, monkeypatch):
    from cryptotrading import crash
    monkeypatch.setattr(crash, "log_dir", lambda: tmp_path)
    monkeypatch.setattr(sys, "stderr", None)   # pythonw / 打包 exe
    try:
        raise ValueError("x")
    except ValueError:
        crash.write_crash(*sys.exc_info())
    assert (tmp_path / "crash.log").exists()
