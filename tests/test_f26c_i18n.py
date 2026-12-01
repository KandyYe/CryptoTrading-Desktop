# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""F26c：资产、复盘、账户页面英文化。"""
import subprocess, sys
import pytest
from cryptotrading import i18n
from cryptotrading.i18n import tr

FILES = ["ui/pages/assets_page.py", "ui/pages/assets_table.py", "ui/pages/assets_tabs.py", "ui/pages/review_page.py",
         "ui/pages/review_stats.py", "ui/pages/trade_review_dialog.py", "ui/pages/account_page.py", "ui/pages/portfolio_page.py"]


@pytest.fixture
def en():
    i18n.set_language("en_US")
    yield
    i18n.set_language("zh_CN")


def test_f26c_translated(en):
    assert tr("盈亏日历") == "PnL Calendar"
    assert tr("第 {p}/{n} 页，共 {t} 条", p=1, n=2, t=30) == "Page 1/2, 30 rows"
    assert tr("同步中 {i}/{n} 账户", i=1, n=3) == "Syncing 1/3 accounts"


def test_f26c_no_missing_keys():
    r = subprocess.run([sys.executable, "tools/i18n_missing.py"] + ["cryptotrading/" + f for f in FILES],
                       capture_output=True, text=True, timeout=60)
    assert r.stdout.splitlines()[0] == "0", r.stdout
