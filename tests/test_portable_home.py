# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import sys
from pathlib import Path

import pytest

from cryptotrading.config import paths


@pytest.fixture(autouse=True)
def _noenv(monkeypatch):
    monkeypatch.delenv("CRYPTOTRADING_HOME", raising=False)
    monkeypatch.delenv("CRYPTOVIEW_HOME", raising=False)


def test_source_base_dir_is_repo_root():
    assert (paths.app_base_dir() / "main.py").exists()


def test_frozen_base_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "app.exe"))
    assert paths.app_base_dir() == tmp_path.resolve()


def _setup(monkeypatch, tmp_path):
    base = tmp_path / "app"
    base.mkdir()
    monkeypatch.setattr(paths, "app_base_dir", lambda: base)
    monkeypatch.setattr(Path, "home", classmethod(lambda c: tmp_path / "home"))
    (tmp_path / "home").mkdir()
    return base


def test_fresh_portable(monkeypatch, tmp_path):
    base = _setup(monkeypatch, tmp_path)
    assert paths.resolve_home() == base / "data"
    assert paths.fallback_reason() == ""


def test_migration_copies_and_keeps_old(monkeypatch, tmp_path):
    base = _setup(monkeypatch, tmp_path)
    old = tmp_path / "home" / ".cryptotrading"
    old.mkdir()
    (old / "accounts.key").write_text("k")
    d = paths.resolve_home()
    assert (d / "accounts.key").read_text() == "k"
    assert (d / paths.PORTABLE_MARKER).exists()
    assert (old / "accounts.key").exists()


def test_unwritable_fallback(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    monkeypatch.setattr(paths, "_writable", lambda d: False)
    d = paths.resolve_home()
    assert d == tmp_path / "home" / ".cryptotrading"
    assert "不可写" in paths.fallback_reason()


def test_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("CRYPTOTRADING_HOME", str(tmp_path / "x"))
    assert paths.resolve_home() == tmp_path / "x"
