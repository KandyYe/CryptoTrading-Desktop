# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from cryptotrading.config import cfg
from cryptotrading.core import update_check as u

REL = {"tag_name": "v9.0.0", "body": "x" * 500, "html_url": "http://r",
       "assets": [{"name": "CT-9-win.zip"}, {"name": "CT-9-lite-win.zip"}]}


def test_new_and_none():
    assert u.evaluate(REL, "0.1.0", lite=False)["version"] == "9.0.0"
    assert len(u.evaluate(REL, "0.1.0", lite=False)["notes"]) == 200
    assert u.evaluate(REL, "9.0.0", lite=False) is None
    assert u.evaluate(None, "0.1.0") is None


def test_ignored_and_lite():
    assert u.evaluate(REL, "0.1.0", ignored="9.0.0", lite=False) is None
    r = dict(REL, assets=[{"name": "a.zip"}])
    assert u.evaluate(r, "0.1.0", lite=True) is None
    assert u.evaluate(REL, "0.1.0", lite=True) is not None


def test_check_daily_and_fail(qapp):
    cfg.set(cfg.autoUpdateCheck, True)
    cfg.set(cfg.updateLastCheck, 0)
    cfg.set(cfg.updateIgnored, "")
    assert u.check(cfg, fetcher=lambda p: None) is None      # 网络失败静默
    assert u.check(cfg, fetcher=lambda p: REL) is None       # 一天内不再查
    assert u.check(cfg, force=True, fetcher=lambda p: REL) is not None
    cfg.set(cfg.autoUpdateCheck, False)
    cfg.set(cfg.updateLastCheck, 0)
    assert u.check(cfg, fetcher=lambda p: REL) is None
    cfg.set(cfg.autoUpdateCheck, True)
