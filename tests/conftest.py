# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# 旧环境变量会作为兼容回退生效，测试中清掉以免干扰
for _legacy in ("CRYPTOVIEW_HOME", "CRYPTOVIEW_DEMO"):
    os.environ.pop(_legacy, None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(scope="session", autouse=True)
def cv_home(tmp_path_factory):
    home = tmp_path_factory.mktemp("cvhome")
    os.environ["CRYPTOTRADING_HOME"] = str(home)
    return home


@pytest.fixture(scope="session")
def qapp(cv_home):
    from cryptotrading.app import create_app
    return create_app([])


import pytest as _pytest


@_pytest.fixture(autouse=True)
def _reset_language():
    from cryptotrading import i18n
    i18n.set_language("zh_CN")
    yield
    i18n.set_language("zh_CN")
