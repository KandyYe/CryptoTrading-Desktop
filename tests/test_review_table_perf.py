# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""回归：复盘列表 ResizeToContents 下逐格 setItem 导致 O(n²) 测量，关单笔复盘窗口后主界面卡 10 秒以上。"""
import time

from PySide6.QtWidgets import QApplication


def test_review_reload_fast(tmp_path, monkeypatch):
    monkeypatch.setenv("CRYPTOTRADING_HOME", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    from cryptotrading.ui.pages.review_page import ReviewPage
    p = ReviewPage(demo=True)
    p.resize(1600, 1000)
    p.show()
    app.processEvents()
    t = time.perf_counter()
    p.reload()
    app.processEvents()
    assert (time.perf_counter() - t) < 2.0
    hh = p.table.horizontalHeader()
    assert hh.sectionResizeMode(0).name == "ResizeToContents"   # 填完恢复原列宽模式
