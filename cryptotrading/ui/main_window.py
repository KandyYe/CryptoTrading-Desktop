# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""主窗口：MSFluentWindow + 导航（看盘/自选/市场/预警/设置）+ 深浅主题快捷切换。"""
from __future__ import annotations

from cryptotrading.i18n import tr

from PySide6.QtCore import QSize, QTimer
from qfluentwidgets import (
    FluentIcon as FIF,
    MSFluentWindow,
    NavigationItemPosition,
    Theme,
    isDarkTheme,
    qconfig,
    setTheme,
)

from .. import APP_NAME, __version__, app_icon
from ..config import cfg
from .pages.market_table import MarketTablePage
from .pages.chart_page import ChartPage
from .pages.alert_page import AlertPage
from .pages.lazy_page import LazyPage
from .widgets import WalletIcon


def _make(module: str, cls: str):
    """懒加载工厂：用到时才导入页面模块并创建。"""
    def factory(parent):
        import importlib
        mod = importlib.import_module(f".pages.{module}", __package__)
        return getattr(mod, cls)(parent)
    return factory


class MainWindow(MSFluentWindow):
    def __init__(self):
        super().__init__()
        # 启动只创建看盘/行情/自选/预警（预警需后台监控）；其余页面首次打开时再创建（LazyPage）
        self.chartPage = ChartPage(self)
        self.watchlistPage = MarketTablePage("watchlistPage", tr("自选"), True, self)
        self.marketPage = MarketTablePage("marketPage", tr("市场"), False, self)
        self.alertPage = AlertPage(self)
        lazy = lambda name, fn: LazyPage(name, fn, self)
        self.homePage = lazy("homePage", _make("home_page", "HomePage"))
        self.multiChartPage = lazy("multiChartPage", _make("multi_chart", "MultiChartPage"))
        self.screenerPage = lazy("screenerPage", _make("screener_page", "ScreenerPage"))
        self.accountPage = lazy("accountPage", _make("account_page", "AccountPage"))
        self.portfolioPage = lazy("portfolioPage", _make("portfolio_page", "PortfolioPage"))
        self.derivativesPage = lazy("derivativesPage", _make("derivatives_page", "DerivativesPage"))
        self.chartGalleryPage = lazy("chartGalleryPage", _make("chart_gallery_page", "ChartGalleryPage"))
        self.assetsPage = lazy("assetsPage", _make("assets_page", "AssetsPage"))
        self.strategyPage = lazy("strategyPage", _make("strategy_page", "StrategyPage"))
        self.reviewPage = lazy("reviewPage", _make("review_page", "ReviewPage"))
        self.settingPage = lazy("settingPage", _make("setting_page", "SettingPage"))

        self._wire_account_sync()
        self.chartPage.tradePanel.gotoAccounts.connect(lambda: self.switchTo(self.accountPage))
        self.addSubInterface(self.homePage, FIF.HOME, tr("首页"), position=NavigationItemPosition.SCROLL)
        self.addSubInterface(self.chartPage, FIF.MARKET, tr("看盘"), position=NavigationItemPosition.SCROLL)
        self.addSubInterface(self.multiChartPage, FIF.LAYOUT, tr("多图"), position=NavigationItemPosition.SCROLL)
        self.addSubInterface(self.watchlistPage, FIF.HEART, tr("自选"), position=NavigationItemPosition.SCROLL)
        self.addSubInterface(self.marketPage, FIF.GLOBE, tr("市场"), position=NavigationItemPosition.SCROLL)
        self.addSubInterface(self.screenerPage, FIF.SEARCH, tr("选币"), position=NavigationItemPosition.SCROLL)
        self.addSubInterface(self.alertPage, FIF.RINGER, tr("预警"), position=NavigationItemPosition.SCROLL)
        self.addSubInterface(self.accountPage, FIF.PEOPLE, tr("账户"), position=NavigationItemPosition.SCROLL)
        self.addSubInterface(self.portfolioPage, FIF.DOCUMENT, tr("持仓"), position=NavigationItemPosition.SCROLL)
        self.addSubInterface(self.derivativesPage, FIF.PIE_SINGLE, tr("合约数据"), position=NavigationItemPosition.SCROLL)
        self.addSubInterface(self.chartGalleryPage, FIF.ALBUM, tr("图表"), position=NavigationItemPosition.SCROLL)
        self.addSubInterface(self.assetsPage, WalletIcon(), tr("资产"), position=NavigationItemPosition.SCROLL)
        self.addSubInterface(self.strategyPage, FIF.ROBOT if hasattr(FIF, "ROBOT") else FIF.APPLICATION, tr("策略"), position=NavigationItemPosition.SCROLL)
        self.addSubInterface(self.reviewPage, FIF.EDIT, tr("复盘"), position=NavigationItemPosition.SCROLL)
        self.navigationInterface.addItem(
            routeKey="themeToggle", icon=FIF.CONSTRACT, text=tr("主题"),
            onClick=self.toggleTheme, selectable=False,
            position=NavigationItemPosition.BOTTOM)
        self.addSubInterface(self.settingPage, FIF.SETTING, tr("设置"),
                             position=NavigationItemPosition.BOTTOM)

        # 导航项放在滚动区，窗口较矮时可滚动；切换页面时把选中项滚动到可见处
        self.stackedWidget.currentChanged.connect(lambda *_: QTimer.singleShot(0, self._reveal_nav_item))

        # 自选同步（F17k）：看盘页/多图/交易对弹框/市场页/自选页共用 shared_watchlist()，
        # 其 changed 信号由各页面自行订阅刷新，不再在这里按表格点击临时同步。
        # 双击行情列表进入看盘
        for pgx in (self.marketPage, self.watchlistPage):
            pgx.symbolActivated.connect(self.openChart)
        self.homePage.when_built(lambda p: p.symbolActivated.connect(self.openChart))
        self.screenerPage.when_built(lambda p: (p.symbolActivated.connect(self.openChart),
                                                 p.alertsRequested.connect(self._add_screener_alerts)))
        self.derivativesPage.when_built(lambda p: p.load())

        # 默认启动页为看盘（首页按需创建）；联网加载放到窗口显示之后，看盘优先，行情列表稍后
        if cfg.startPage.value == "home":
            self.switchTo(self.homePage)
        else:
            self.switchTo(self.chartPage)
        QTimer.singleShot(0, self.chartPage.load)
        # 市场/自选页不可见时不填表（大表排序会卡住看盘页），首次打开时加载；市场行情后台预取进缓存
        QTimer.singleShot(0, self.marketPage.load_when_visible)
        QTimer.singleShot(0, self.watchlistPage.load_when_visible)
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.setWindowIcon(app_icon())
        self._setup_tray()
        from .splash import apply_adaptive_size
        apply_adaptive_size(self)   # F21d：按屏幕自适应，最小 1280×720（小屏自动缩小）

    def showEvent(self, e):
        super().showEvent(e)
        if not getattr(self, "_icon_applied", False):   # Windows 任务栏/标题栏图标（其他系统为空操作）
            self._icon_applied = True
            from .win_icon import apply_window_icon
            apply_window_icon(self)

    def _reveal_nav_item(self):
        nb = self.navigationInterface
        w = self.stackedWidget.currentWidget()
        item = nb.items.get(w.objectName()) if w is not None else None
        sa = getattr(nb, "scrollArea", None)
        if item is not None and sa is not None and sa.isAncestorOf(item):
            sa.ensureWidgetVisible(item, 0, 12)

    def _setup_tray(self):
        """系统托盘：图标、显示主窗口、退出；价格预警通过托盘气泡提示。"""
        from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(app_icon(), self)
        tray.setToolTip(APP_NAME)
        menu = QMenu(self)
        head = menu.addAction(f"{APP_NAME} {__version__}")
        head.setEnabled(False)
        menu.addSeparator()
        menu.addAction(tr("显示主窗口"), self._show_from_tray)
        for text, attr in ((tr("首页"), "homePage"), (tr("看盘"), "chartPage"), (tr("资产"), "assetsPage"), (tr("策略"), "strategyPage")):
            menu.addAction(tr(text), lambda *_, a=attr: (self._show_from_tray(), self.switchTo(getattr(self, a))))
        menu.addAction(tr("切换深浅主题"), self.toggleTheme)
        menu.addSeparator()
        menu.addAction(tr("退出"), QApplication.quit)
        tray.setContextMenu(menu)
        tray.activated.connect(
            lambda r: self._show_from_tray() if r == QSystemTrayIcon.ActivationReason.Trigger else None)
        tray.show()
        self.tray = tray
        self.alertPage.tray = tray

    def _show_from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _add_screener_alerts(self, reqs: list):
        """选币页批量预警：每个币在现价 ±5% 各设一条（上破/下破，触发一次）。"""
        from ..core.alerts import ABOVE, BELOW, AlertRule
        for ex, sym, price in reqs:
            for d, k in ((ABOVE, 1.05), (BELOW, 0.95)):
                self.alertPage.add_rule(AlertRule(ex, sym, d, round(price * k, 8), False))

    def openChart(self, exchange: str, symbol: str, market: str = "spot"):
        self.chartPage.switch_symbol(exchange, symbol, market)
        self.switchTo(self.chartPage)

    def _wire_account_sync(self):
        """账户增删改后，各页立即刷新（全局共享 AccountStore）。"""
        from ..core.accounts import shared_store
        st = shared_store()
        self._acct_cbs = [self.chartPage.tradePanel.reload_accounts, self.chartPage.positionDock.refresh]
        for cb in self._acct_cbs:
            st.subscribe(cb)
        # 懒加载页面：创建后再订阅
        self.portfolioPage.when_built(lambda p: (self._acct_cbs.append(p.reload_accounts), st.subscribe(p.reload_accounts)))
        self.assetsPage.when_built(lambda p: (self._acct_cbs.append(p.reload_service), st.subscribe(p.reload_service)))

    def toggleTheme(self):
        """深浅主题一键切换，并写入配置。"""
        theme = Theme.LIGHT if isDarkTheme() else Theme.DARK
        # F17w：只触发一次（cfg.themeChanged → 懒更新的 setTheme），不再重复全量套样式
        self.setUpdatesEnabled(False)
        try:
            qconfig.set(cfg.themeMode, theme)
            if qconfig.theme != theme:
                setTheme(theme, lazy=True)
            from .theme.accent import apply_brand_accent
            apply_brand_accent(theme == Theme.DARK)
            self.chartPage.apply_theme()
            for lp in (self.multiChartPage, self.derivativesPage):   # 未创建的页面创建时自然用新主题
                if lp.is_built():
                    lp.page().apply_theme()
        finally:
            self.setUpdatesEnabled(True)
