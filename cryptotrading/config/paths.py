# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""配置目录与环境变量（F17r 改名兼容层，仅依赖标准库）。

- 配置目录：环境变量 CRYPTOTRADING_HOME 指定的目录，否则 ~/.cryptotrading/。
- 旧名兼容：旧环境变量 CRYPTOVIEW_HOME / CRYPTOVIEW_DEMO 仍可用，但新名优先
  （只要设置了新名，哪怕值为 "0"，都以新名为准）。
- 自动迁移：使用默认目录时，若 ~/.cryptotrading 不存在而旧目录 ~/.cryptoview 存在，
  把旧目录全部内容 **复制**（不移动，旧目录原样保留）到新目录，并写入标记文件
  .migrated_from_cryptoview。新目录已存在则不做任何事。
  先复制到同级临时目录、写好标记后再原子改名为新目录，中途失败不会留下半成品；
  复制失败时本次会话退回使用旧目录，下次启动再尝试。
  账户加密密钥（accounts.key）与密文（accounts.enc.json）都是目录内普通文件，
  密钥不依赖目录名或包名，随目录复制后仍可解密。
"""
from __future__ import annotations

import logging
import os
import shutil
import sys
from pathlib import Path

log = logging.getLogger("cryptotrading.config")

HOME_ENV = "CRYPTOTRADING_HOME"
DEMO_ENV = "CRYPTOTRADING_DEMO"
LEGACY_ENV = {HOME_ENV: "CRYPTOVIEW_HOME", DEMO_ENV: "CRYPTOVIEW_DEMO"}

DIR_NAME = ".cryptotrading"
LEGACY_DIR_NAME = ".cryptoview"
MIGRATION_MARKER = ".migrated_from_cryptoview"
# 旧目录内若有文件名带旧名的文件，迁移后改为新名（目前无，预留）
LEGACY_FILE_RENAMES: dict[str, str] = {}


def env(name: str, default: str | None = None) -> str | None:
    """读环境变量：新名优先，未设置时回退旧名（CRYPTOVIEW_*）。"""
    if name in os.environ:
        return os.environ[name]
    old = LEGACY_ENV.get(name)
    if old and old in os.environ:
        return os.environ[old]
    return default


def demo_enabled() -> bool:
    return env(DEMO_ENV) == "1"


def default_home() -> Path:
    return Path.home() / DIR_NAME


def legacy_home() -> Path:
    return Path.home() / LEGACY_DIR_NAME


def migrate_legacy_home(new: Path, old: Path) -> bool:
    """新目录不存在且旧目录存在时，复制旧目录全部内容到新目录。返回是否发生了迁移。

    失败时抛出异常且不会留下新目录。
    """
    new, old = Path(new), Path(old)
    if new.exists() or not old.is_dir():
        return False
    tmp = new.with_name(f"{new.name}.migrating-{os.getpid()}")
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    try:
        shutil.copytree(old, tmp, symlinks=True)
        for src, dst in LEGACY_FILE_RENAMES.items():
            p = tmp / src
            if p.exists() and not (tmp / dst).exists():
                p.rename(tmp / dst)
        (tmp / MIGRATION_MARKER).write_text(f"migrated from {old}\n", "utf-8")
        if new.exists():          # 并发启动的另一个实例已经建好了新目录
            shutil.rmtree(tmp, ignore_errors=True)
            return False
        os.replace(tmp, new)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    log.info("配置目录已从 %s 复制迁移到 %s", old, new)
    return True


PORTABLE_MARKER = ".migrated_from_home"
_fallback_reason: str = ""


def app_base_dir() -> Path:
    """程序所在目录：打包后（Nuitka）为 exe 所在目录，源码运行为仓库根目录。"""
    if getattr(sys, "frozen", False) or "__compiled__" in globals():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def portable_home() -> Path:
    return app_base_dir() / "data"


def fallback_reason() -> str:
    """数据目录回退到用户目录的原因（空串表示未回退）。"""
    return _fallback_reason


def _writable(d: Path) -> bool:
    try:
        d.mkdir(parents=True, exist_ok=True)
        t = d / f".w{os.getpid()}"
        t.write_text("x")
        t.unlink()
        return True
    except OSError:
        return False


def _migrate_into(new: Path) -> None:
    """data/ 不存在时，从 ~/.cryptotrading 或 ~/.cryptoview 复制（不删除旧目录）。"""
    for old in (default_home(), legacy_home()):
        if old.is_dir():
            migrate_legacy_home(new, old)
            if new.exists():
                (new / PORTABLE_MARKER).write_text(f"copied from {old}\n", "utf-8")
            return


def resolve_home() -> Path:
    """数据目录：CRYPTOTRADING_HOME > 程序目录/data（便携）> 不可写时回退 ~/.cryptotrading。"""
    global _fallback_reason
    custom = env(HOME_ENV)
    if custom:
        d = Path(custom)
        d.mkdir(parents=True, exist_ok=True)
        return d
    d = portable_home()
    try:
        if not d.exists() and _writable(d.parent):
            _migrate_into(d)
    except Exception:
        log.exception("迁移到便携数据目录失败")
    if _writable(d):
        _fallback_reason = ""
        return d
    _fallback_reason = f"程序目录 {d.parent} 不可写，数据保存在用户目录"
    home = default_home()
    try:
        migrate_legacy_home(home, legacy_home())
    except Exception:
        log.exception("旧配置目录迁移失败，本次继续使用旧目录")
        if legacy_home().is_dir():
            return legacy_home()
    home.mkdir(parents=True, exist_ok=True)
    return home
