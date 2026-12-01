# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from PySide6.QtCore import Qt
from cryptotrading.ui.pages.review_stats import ReviewStatsPanel
from cryptotrading.ui.pages import review_page as rp


def test_stats_headers_centered(qapp):
    w = ReviewStatsPanel()
    for t in (w.groupTable, w.errTable):
        for c in range(t.columnCount()):
            assert t.horizontalHeaderItem(c).textAlignment() & Qt.AlignmentFlag.AlignHCenter
