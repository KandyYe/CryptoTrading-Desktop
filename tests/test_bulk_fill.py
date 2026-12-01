# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import time
from PySide6.QtWidgets import QHeaderView, QTableWidget, QTableWidgetItem
from cryptotrading.ui.theme.table import bulk_fill


class W:
    def __init__(self):
        self.t = QTableWidget(0, 8)
        self.t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)

    @bulk_fill("t")
    def fill(self, n):
        self.t.setRowCount(n)
        for r in range(n):
            for c in range(8):
                self.t.setItem(r, c, QTableWidgetItem(f"{r}-{c}"))


def test_bulk_fill_fast_and_restores(qapp):
    w = W()
    t0 = time.time()
    w.fill(100)
    assert time.time() - t0 < 1
    assert w.t.rowCount() == 100
    assert w.t.horizontalHeader().sectionResizeMode(0) == QHeaderView.ResizeMode.ResizeToContents
