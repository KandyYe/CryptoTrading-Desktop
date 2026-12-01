# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""国际化（F26a）：tr(中文原文, **fmt) → 当前语言文本。

语言：auto（跟随系统，系统非中文则英文）/ zh_CN / en_US。英文词典以中文原文为键，
缺失时回退中文并在调试日志记录缺失键。切换语言后重启生效。
"""
from __future__ import annotations

import locale
import logging
import os

from .en_US import EN

log = logging.getLogger("cryptotrading.i18n")
LANGUAGES = ("auto", "zh_CN", "en_US")
_lang = "zh_CN"
_missing: set[str] = set()


def system_language() -> str:
    code = ""
    try:
        from PySide6.QtCore import QLocale
        code = QLocale.system().name()
    except Exception:
        try:
            code = locale.getlocale()[0] or ""
        except Exception:
            code = ""
    return "zh_CN" if code.lower().startswith("zh") else "en_US"


def resolve(setting: str) -> str:
    env = os.environ.get("CRYPTOTRADING_LANG")
    if env in ("zh_CN", "en_US"):
        return env
    return setting if setting in ("zh_CN", "en_US") else system_language()


def set_language(setting: str) -> str:
    global _lang
    _lang = resolve(setting)
    return _lang


def current_language() -> str:
    return _lang


def is_english() -> bool:
    return _lang == "en_US"


def tr(text: str, **fmt) -> str:
    out = text
    if _lang == "en_US":
        out = EN.get(text)
        if out is None:
            if text not in _missing:
                _missing.add(text)
                log.debug("i18n missing key: %s", text)
            out = text
    if fmt:
        try:
            out = out.format(**fmt)
        except (KeyError, IndexError, ValueError):
            pass
    return out


def missing_keys() -> set[str]:
    return set(_missing)


def format_number(v: float, digits: int = 2) -> str:
    return f"{v:,.{digits}f}"


def format_date(dt) -> str:
    return dt.strftime("%Y-%m-%d" if _lang == "zh_CN" else "%b %d, %Y")


def source_text(text: str) -> str:
    """英文显示文本 → 中文原文（用于按列名判断样式）；非英文或查不到则原样返回。"""
    global _rev
    try:
        _rev
    except NameError:
        _rev = {v: k for k, v in EN.items()}
    return _rev.get(text, text)
