# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F17r 全面改名：包名、配置目录迁移、环境变量新旧名兼容。"""
import json
import os
from pathlib import Path

import pytest

from cryptotrading.config import paths


@pytest.fixture
def fake_home(tmp_path, monkeypatch):
    """把用户主目录指向临时目录，并清掉新旧 HOME 变量，走默认目录逻辑。"""
    home = tmp_path / "user"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for k in ("CRYPTOTRADING_HOME", "CRYPTOVIEW_HOME"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(paths, "_writable", lambda d: False)  # F17u：这些用例测的是用户目录回退路径
    return home


def _make_legacy(home: Path) -> Path:
    old = home / ".cryptoview"
    old.mkdir()
    (old / "config.json").write_text(json.dumps({"Market": {"DefaultSymbol": "ETH/USDT"}}), "utf-8")
    (old / "watchlist.json").write_text(json.dumps(["okx:BTC/USDT:spot"]), "utf-8")
    (old / "alerts.json").write_text("[]", "utf-8")
    (old / "candles.db").write_bytes(b"SQLite format 3\x00" + b"\x01" * 64)
    (old / "tickers_cache").mkdir()
    (old / "tickers_cache" / "okx_spot.json").write_text('{"ts": 1}', "utf-8")
    return old


def _tree(d: Path) -> dict:
    return {str(p.relative_to(d)): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file()}


def test_package_import_and_app_name():
    import cryptotrading
    from cryptotrading import APP_NAME
    assert APP_NAME == "CryptoTrading"
    assert Path(cryptotrading.asset_path("cryptotrading.ico")).exists()
    from cryptotrading.app import main  # noqa: F401  入口可导入


def test_migration_copies_everything(fake_home):
    old = _make_legacy(fake_home)
    from cryptotrading.config import config_dir
    d = config_dir()
    assert d == fake_home / ".cryptotrading"
    assert (d / paths.MIGRATION_MARKER).exists()
    new_files = _tree(d)
    new_files.pop(paths.MIGRATION_MARKER)
    assert new_files == _tree(old)                 # 内容完全一致
    assert (old / "config.json").exists()          # 复制而非移动，旧目录保留
    assert not list(fake_home.glob(".cryptotrading.migrating-*"))


def test_existing_new_dir_not_overwritten(fake_home):
    _make_legacy(fake_home)
    new = fake_home / ".cryptotrading"
    new.mkdir()
    (new / "config.json").write_text("{}", "utf-8")
    from cryptotrading.config import config_dir
    assert config_dir() == new
    assert (new / "config.json").read_text("utf-8") == "{}"
    assert not (new / "watchlist.json").exists()
    assert not (new / paths.MIGRATION_MARKER).exists()


def test_no_legacy_dir_creates_fresh(fake_home):
    from cryptotrading.config import config_dir
    d = config_dir()
    assert d.is_dir() and not (d / paths.MIGRATION_MARKER).exists()


def test_migration_runs_once(fake_home):
    old = _make_legacy(fake_home)
    from cryptotrading.config import config_dir
    d = config_dir()
    (d / "watchlist.json").write_text("[]", "utf-8")       # 用户在新目录里改了数据
    (old / "watchlist.json").write_text('["x"]', "utf-8")
    config_dir()
    assert (d / "watchlist.json").read_text("utf-8") == "[]"


def test_encrypted_accounts_survive_migration(fake_home, monkeypatch):
    from cryptotrading.core.accounts import Account, AccountStore
    old = fake_home / ".cryptoview"
    old.mkdir()
    # 模拟旧版本：账户与密钥写在旧目录（临时把配置目录指向旧目录，避免提前触发迁移）
    monkeypatch.setenv("CRYPTOTRADING_HOME", str(old))
    st = AccountStore()
    st.add(Account("okx", "主账户", "abcd1234efgh", "SECRETVALUE", "pp"))
    monkeypatch.delenv("CRYPTOTRADING_HOME")
    assert "SECRETVALUE" not in (old / "accounts.enc.json").read_text("utf-8")

    st2 = AccountStore()            # 默认路径 → 触发迁移，读新目录
    assert st2.path == fake_home / ".cryptotrading" / "accounts.enc.json"
    assert st2.key_path.read_bytes() == (old / "accounts.key").read_bytes()
    a = st2.accounts[0]
    assert (a.api_key, a.api_secret, a.passphrase) == ("abcd1234efgh", "SECRETVALUE", "pp")


def test_home_env_priority(fake_home, tmp_path, monkeypatch):
    new_dir, old_dir = tmp_path / "new", tmp_path / "old"
    monkeypatch.setenv("CRYPTOVIEW_HOME", str(old_dir))
    from cryptotrading.config import config_dir
    assert config_dir() == old_dir                    # 只有旧名：兼容回退
    monkeypatch.setenv("CRYPTOTRADING_HOME", str(new_dir))
    assert config_dir() == new_dir                    # 新旧都有：新名优先
    monkeypatch.delenv("CRYPTOVIEW_HOME")
    assert config_dir() == new_dir
    assert not (fake_home / ".cryptotrading").exists()  # 自定义目录时不做默认目录迁移


def test_demo_env_priority(monkeypatch):
    from cryptotrading.core.datahub import demo_enabled
    for k in ("CRYPTOTRADING_DEMO", "CRYPTOVIEW_DEMO"):
        monkeypatch.delenv(k, raising=False)
    assert not demo_enabled()
    monkeypatch.setenv("CRYPTOVIEW_DEMO", "1")
    assert demo_enabled()                             # 旧名兼容
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "0")
    assert not demo_enabled()                         # 新名优先（即使为 0）
    monkeypatch.delenv("CRYPTOVIEW_DEMO")
    monkeypatch.setenv("CRYPTOTRADING_DEMO", "1")
    assert demo_enabled()


def test_failed_migration_falls_back_to_legacy(fake_home, monkeypatch):
    old = _make_legacy(fake_home)

    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(paths.shutil, "copytree", boom)
    assert paths.resolve_home() == old
    assert not (fake_home / ".cryptotrading").exists()
