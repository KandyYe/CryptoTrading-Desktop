# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import time
from qfluentwidgets import isDarkTheme


def test_toggle_theme_fast_and_consistent(qapp):
    from cryptotrading.app import create_window
    w = create_window()
    w.show()
    qapp.processEvents()
    before = isDarkTheme()
    t = time.time()
    w.toggleTheme()
    qapp.processEvents()
    dt = time.time() - t
    assert isDarkTheme() != before
    assert dt < 3.0  # 优化前约 2s（离屏），优化后约 0.5s；粗略上限
    w.toggleTheme()
    assert isDarkTheme() == before
