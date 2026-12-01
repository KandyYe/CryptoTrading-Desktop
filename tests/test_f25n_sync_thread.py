# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
import time

from PySide6.QtCore import QTimer

from cryptotrading.core.journal import Journal
from cryptotrading.core.accounts import Account, AccountStore
from cryptotrading.ui.pages.review_page import ReviewPage


class SlowCli:
    """每次请求阻塞 0.5s（模拟慢网络，在工作线程的事件循环里 sleep），共 20 页 3000 条。"""

    def __init__(self):
        self.page = 0

    async def _get(self, path, params=None, base=None):
        import asyncio
        if "fills-history" in path:
            await asyncio.sleep(0.5)
            if params.get("instType") != "SWAP" or self.page >= 20:
                return {"code": "0", "data": []}
            self.page += 1
            rows = [{"instId": "BTC-USDT-SWAP", "side": "buy" if i % 2 else "sell", "fillSz": "1",
                     "fillPx": "100", "ts": str(int(__import__("time").time() * 1000) - 3600_000 + self.page * 100 + i), "fee": "-0.1",
                     "tradeId": f"{self.page}-{i}", "billId": f"{self.page}{i:03d}", "posSide": "long"}
                    for i in range(150)]
            return {"code": "0", "data": rows}
        return {"code": "0", "data": []}


def test_sync_does_not_block_ui(qapp, tmp_path):
    st = AccountStore(tmp_path / "a.json", tmp_path / "k")
    st.add(Account("okx", "模拟A", "k", "s", "p", True))
    cli = SlowCli()
    pg = ReviewPage(journal=Journal(tmp_path / "j.sqlite"), demo=False, store=st, client_factory=lambda a: cli)
    gaps, last = [], [time.perf_counter()]

    def beat():
        now = time.perf_counter()
        gaps.append(now - last[0])
        last[0] = now
    tm = QTimer()
    tm.setInterval(10)
    tm.timeout.connect(beat)
    tm.start()
    pg.start_sync()
    t0 = time.time()
    while pg.syncing and time.time() - t0 < 60:
        qapp.processEvents()
        time.sleep(0.005)
    tm.stop()
    assert not pg.syncing
    assert len(gaps) > 20
    assert max(gaps) < 0.35, max(gaps)   # 放宽余量避免 CI 抖动；旧实现会阻塞数秒
    assert pg.journal.db.execute("SELECT COUNT(*) FROM fills").fetchone()[0] == 3000
    assert "已同步 3000" in pg.sub.text()
