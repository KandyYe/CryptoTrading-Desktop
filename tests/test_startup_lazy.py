# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""启动提速：非必需页面懒加载，策略子页按需创建，联网加载延后到窗口显示之后。"""
import time


def test_lazy_pages_and_forwarding(qapp):
    from cryptotrading.ui.main_window import MainWindow
    w = MainWindow(); w.show(); qapp.processEvents()
    for name in ("homePage", "multiChartPage", "screenerPage", "assetsPage", "strategyPage", "reviewPage", "settingPage"):
        assert not getattr(w, name).is_built(), name
    w.switchTo(w.settingPage)
    for _ in range(30):
        qapp.processEvents(); time.sleep(0.01)
    assert w.settingPage.is_built()
    w.toggleTheme(); w.toggleTheme()   # 未创建的页面不被主题切换强制创建
    assert not w.multiChartPage.is_built()


def test_strategy_subviews_lazy(qapp):
    from cryptotrading.ui.pages.strategy_page import StrategyPage
    p = StrategyPage()
    assert set(p._views) == {0}            # 只创建了当前的策略广场
    p.tick()                               # 未创建的子页不参与推进
    assert set(p._views) == {0}
    pass  # 公开版无内置策略视图
    p.menu.setCurrentRow(1)
    assert p.stack.currentWidget() is p.botsView
