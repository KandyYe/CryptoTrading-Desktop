# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
from PySide6.QtTest import QTest
from cryptotrading.config import cfg


def test_proxy_port_input(qapp):
    from cryptotrading.ui.pages.setting_page import ProxyAddressCard
    cfg.set(cfg.proxyEnabled, True)
    c = ProxyAddressCard()
    assert c.portEdit.isEnabled()
    c.portEdit.clear()
    QTest.keyClicks(c.portEdit, "1080")
    c.portEdit.editingFinished.emit()
    assert cfg.get(cfg.proxyPort) == 1080
    cfg.set(cfg.proxyEnabled, False)
    assert not c.portEdit.isEnabled()


def test_multi_cells_chart_only(qapp):
    from cryptotrading.ui.pages.multi_chart import MultiChartPage
    m = MultiChartPage()
    for cp in m.visible_cells():
        assert not cp.tradePanel.isVisibleTo(cp) and not cp.positionDock.isVisibleTo(cp)
        assert not cp.rightPanel.isVisibleTo(cp)
