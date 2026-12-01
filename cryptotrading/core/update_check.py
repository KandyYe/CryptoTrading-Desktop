# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""检查更新（F26f）：请求 GitHub Releases 最新版本，失败静默，不自动下载。"""
from __future__ import annotations

import json
import re
import time
import urllib.request

from .. import __version__, edition


def parse_version(s: str) -> tuple:
    m = re.match(r"\s*v?(\d+)(?:\.(\d+))?(?:\.(\d+))?", s or "")
    if not m:
        return (0, 0, 0)
    return tuple(int(x or 0) for x in m.groups())


def fetch_latest(proxy: str | None = None, timeout: float = 8.0) -> dict | None:
    url = f"https://api.github.com/repos/{edition.RELEASE_REPO}/releases/latest"
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                                   "User-Agent": "CryptoTrading"})
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"https": proxy, "http": proxy}) if proxy else urllib.request.ProxyHandler())
        with opener.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None


def evaluate(release: dict | None, current: str = __version__, ignored: str = "",
             lite: bool | None = None) -> dict | None:
    """返回 {version, notes, url} 表示有新版本；无新版/失败/已忽略返回 None。"""
    if not release:
        return None
    tag = str(release.get("tag_name") or "")
    if not tag or parse_version(tag) <= parse_version(current):
        return None
    if ignored and parse_version(ignored) == parse_version(tag):
        return None
    if lite is None:
        lite = not edition.builtin_strategies_enabled()
    if lite:
        names = [str(a.get("name", "")) for a in release.get("assets") or []]
        if not any("-lite" in n for n in names):
            return None
    notes = str(release.get("body") or "").strip()
    return {"version": tag.lstrip("v"), "notes": notes[:200],
            "url": release.get("html_url") or f"https://github.com/{edition.RELEASE_REPO}/releases"}


def due(last_ts: int, now: float | None = None) -> bool:
    return (now or time.time()) - float(last_ts or 0) >= 86400


def check(cfg, force: bool = False, fetcher=fetch_latest) -> dict | None:
    if not force and (not cfg.get(cfg.autoUpdateCheck) or not due(cfg.get(cfg.updateLastCheck))):
        return None
    cfg.set(cfg.updateLastCheck, int(time.time()))
    return evaluate(fetcher(cfg.proxy_url()), ignored="" if force else cfg.get(cfg.updateIgnored))
