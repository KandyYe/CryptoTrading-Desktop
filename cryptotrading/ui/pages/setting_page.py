# Copyright (C) 2026 KandyYe <kandy.ye@outlook.com>
# SPDX-License-Identifier: GPL-3.0-or-later
"""设置页：外观（主题/主题色）、网络代理、行情默认值、交易安全。"""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import QHBoxLayout, QWidget
from qfluentwidgets import (
    ComboBoxSettingCard,
    CustomColorSettingCard,
    ExpandLayout,
    FluentIcon as FIF,
    LineEdit,
    OptionsSettingCard,
    ScrollArea,
    PushSettingCard,
    SettingCard,
    SettingCardGroup,
    SpinBox,
    SwitchSettingCard,
    TitleLabel,
    setTheme,
    setThemeColor,
)

from ...i18n import tr, LANGUAGES
from ...config import cfg, EXCHANGES, PERIODS
from ...config.config import PROXY_TYPES

EXCHANGE_NAMES = {"okx": "OKX", "binance": "Binance", "bybit": "Bybit", "bitget": "Bitget"}


from ..theme import PAGE_MARGINS, page_title

class ProxyAddressCard(SettingCard):
    """代理地址：主机 + 端口。"""

    def __init__(self, parent=None):
        super().__init__(FIF.GLOBE, tr("代理地址"), tr("HTTP / SOCKS5 代理的主机与端口"), parent)
        self.hostEdit = LineEdit(self)
        self.hostEdit.setPlaceholderText("127.0.0.1")
        self.hostEdit.setFixedWidth(180)
        self.hostEdit.setText(cfg.get(cfg.proxyHost))
        self.portEdit = LineEdit(self)
        self.portEdit.setPlaceholderText("7890")
        self.portEdit.setValidator(QIntValidator(1, 65535, self))
        self.portEdit.setFixedWidth(120)
        self.portEdit.setText(str(cfg.get(cfg.proxyPort)))
        self.hBoxLayout.addWidget(self.hostEdit, 0, Qt.AlignmentFlag.AlignRight)
        self.hBoxLayout.addSpacing(8)
        self.hBoxLayout.addWidget(self.portEdit, 0, Qt.AlignmentFlag.AlignRight)
        self.hBoxLayout.addSpacing(16)
        self.hostEdit.editingFinished.connect(lambda: cfg.set(cfg.proxyHost, self.hostEdit.text()))
        self.portEdit.editingFinished.connect(self._commit_port)
        cfg.proxyEnabled.valueChanged.connect(self._sync_enabled)
        self._sync_enabled()

    def _commit_port(self):
        t = self.portEdit.text().strip()
        if t.isdigit() and 1 <= int(t) <= 65535:
            cfg.set(cfg.proxyPort, int(t))
        else:
            self.portEdit.setText(str(cfg.get(cfg.proxyPort)))

    def _sync_enabled(self, *_):
        on = bool(cfg.get(cfg.proxyEnabled))
        self.hostEdit.setEnabled(on)
        self.portEdit.setEnabled(on)


class SettingPage(ScrollArea):
    def _on_language(self, *_):
        from qfluentwidgets import InfoBar
        InfoBar.success(tr("语言已更改"), tr("重启 CryptoTrading 后生效"), duration=4000, parent=self.window())

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("settingPage")
        self.view = QWidget()
        self.view.setObjectName("settingView")
        self.expandLayout = ExpandLayout(self.view)
        self.titleLabel = page_title(tr("设置"), self.view)

        # 外观
        self.appearanceGroup = SettingCardGroup(tr("外观"), self.view)
        self.themeCard = OptionsSettingCard(
            cfg.themeMode, FIF.BRUSH, tr("应用主题"), tr("切换浅色 / 深色 / 跟随系统"),
            texts=[tr("浅色"), tr("深色"), tr("跟随系统")], parent=self.appearanceGroup)
        self.colorCard = CustomColorSettingCard(
            cfg.themeColor, FIF.PALETTE, tr("主题色"), tr("修改应用强调色"), self.appearanceGroup)
        cc = self.colorCard      # 汉化 qfluentwidgets 内置英文文案
        cc.defaultRadioButton.setText(tr("默认颜色")); cc.customRadioButton.setText(tr("自定义颜色"))
        cc.customLabel.setText(tr("自定义颜色")); cc.chooseColorButton.setText(tr("选择颜色"))
        cc.choiceLabel.setText(cc.customRadioButton.text() if cc.customRadioButton.isChecked() else cc.defaultRadioButton.text())
        self.upColorCard = SwitchSettingCard(
            FIF.MARKET, tr("绿涨红跌"), tr("关闭则为红涨绿跌"), cfg.upColorGreen, self.appearanceGroup)
        self.upColorCard.switchButton.setOnText(tr("开")); self.upColorCard.switchButton.setOffText(tr("关"))
        for c in (self.themeCard, self.colorCard, self.upColorCard):
            self.appearanceGroup.addSettingCard(c)

        self.languageCard = ComboBoxSettingCard(
            cfg.language, FIF.LANGUAGE, tr("语言 / Language"), tr("界面语言，切换后重启生效"),
            texts=[tr("跟随系统（非中文系统用英文）"), tr("简体中文"), "English"], parent=self.appearanceGroup)
        self.languageCard.comboBox.currentIndexChanged.connect(self._on_language)
        self.appearanceGroup.addSettingCard(self.languageCard)

        # 网络
        self.networkGroup = SettingCardGroup(tr("网络代理"), self.view)
        self.proxyEnableCard = SwitchSettingCard(
            FIF.GLOBE, tr("启用代理"), tr("访问受限地区的交易所时使用"), cfg.proxyEnabled, self.networkGroup)
        self.proxyEnableCard.switchButton.setOnText(tr("开")); self.proxyEnableCard.switchButton.setOffText(tr("关"))
        self.proxyTypeCard = ComboBoxSettingCard(
            cfg.proxyType, FIF.CONNECT, tr("代理类型"), tr("HTTP 或 SOCKS5"),
            texts=[t.upper() for t in PROXY_TYPES], parent=self.networkGroup)
        self.proxyAddrCard = ProxyAddressCard(self.networkGroup)
        for c in (self.proxyEnableCard, self.proxyTypeCard, self.proxyAddrCard):
            self.networkGroup.addSettingCard(c)

        # 行情
        self.marketGroup = SettingCardGroup(tr("行情"), self.view)
        self.exchangeCard = ComboBoxSettingCard(
            cfg.defaultExchange, FIF.IOT, tr("默认交易所"), tr("启动时打开的交易所"),
            texts=[EXCHANGE_NAMES[e] for e in EXCHANGES], parent=self.marketGroup)
        self.periodCard = ComboBoxSettingCard(
            cfg.defaultPeriod, FIF.STOP_WATCH, tr("默认周期"), tr("K线默认时间周期"),
            texts=PERIODS, parent=self.marketGroup)
        self.startPageCard = ComboBoxSettingCard(
            cfg.startPage, FIF.HOME, tr("启动默认页"), tr("下次启动时打开的页面"), texts=[tr("首页（市场概览）"), tr("看盘")],
            parent=self.marketGroup)
        for c in (self.exchangeCard, self.periodCard, self.startPageCard):
            self.marketGroup.addSettingCard(c)

        # 交易安全
        self.tradeGroup = SettingCardGroup(tr("交易安全"), self.view)
        self.testnetCard = SwitchSettingCard(
            FIF.DEVELOPER_TOOLS, tr("使用测试网 / 模拟盘"), tr("开发阶段默认开启"), cfg.useTestnet, self.tradeGroup)
        self.confirmCard = SwitchSettingCard(
            FIF.CERTIFICATE, tr("下单二次确认"), tr("每次下单前弹出确认"), cfg.confirmOrder, self.tradeGroup)
        for c in (self.testnetCard, self.confirmCard):
            c.switchButton.setOnText(tr("开")); c.switchButton.setOffText(tr("关"))
            self.tradeGroup.addSettingCard(c)

        # 数据目录
        from ...config.config import config_dir
        from ...config.paths import fallback_reason
        self.dataGroup = SettingCardGroup(tr("数据"), self.view)
        self.dataDir = config_dir()
        tip = str(self.dataDir) + (f"（{fallback_reason()}）" if fallback_reason() else "")
        self.dataDirCard = PushSettingCard(tr("打开"), FIF.FOLDER, tr("数据目录"), tip, self.dataGroup)
        self.dataDirCard.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.dataDir))))
        self.dataGroup.addSettingCard(self.dataDirCard)

        # 关于（F21d）
        import platform
        import PySide6
        from ... import APP_NAME, __version__
        self.aboutGroup = SettingCardGroup(tr("关于"), self.view)
        self.versionCard = SettingCard(FIF.INFO, f"{APP_NAME} {__version__}",
                                       f"Python {platform.python_version()} · PySide6 {PySide6.__version__} · {platform.system()}",
                                       self.aboutGroup)
        self.riskCard = SettingCard(FIF.CERTIFICATE, tr("风险提示"),
                                    tr("回测与模拟结果不代表实盘；API Key 与钱包私钥仅在本机加密存储；默认使用测试网/模拟盘"),
                                    self.aboutGroup)
        self.licenseCard = SettingCard(FIF.DOCUMENT, tr("开源许可"),
                                       tr("界面基于 PySide6 与 PySide6-Fluent-Widgets（GPLv3，非商业用途）"), self.aboutGroup)
        self.disclaimerCard = PushSettingCard(tr("查看"), FIF.CERTIFICATE, tr("免责声明"),
                                              tr("查看完整的免责声明与风险提示"), self.aboutGroup)
        self.disclaimerCard.clicked.connect(lambda: __import__(
            "cryptotrading.ui.disclaimer_dialog", fromlist=["x"]).show_disclaimer(self, require_accept=False))
        self.updateSwitchCard = SwitchSettingCard(FIF.UPDATE, tr("自动检查更新"),
                                                  tr("启动后后台检查 GitHub 新版本（每天最多一次），不自动下载"),
                                                  cfg.autoUpdateCheck, self.aboutGroup)
        self.updateNowCard = PushSettingCard(tr("立即检查"), FIF.SYNC, tr("检查更新"),
                                             tr("手动检查是否有新版本"), self.aboutGroup)
        self.updateNowCard.clicked.connect(lambda: setattr(self, "_upd", __import__(
            "cryptotrading.ui.update_notifier", fromlist=["x"]).run_check(self.window(), force=True)))
        self.aboutGroup.addSettingCard(self.updateSwitchCard)
        self.aboutGroup.addSettingCard(self.updateNowCard)
        for c in (self.versionCard, self.riskCard, self.disclaimerCard, self.licenseCard):
            self.aboutGroup.addSettingCard(c)
        from ..about_section import add_about_cards, DonateSection
        self.aboutExtraCards = add_about_cards(self.aboutGroup, self.aboutGroup)
        self.donateGroup = SettingCardGroup(tr("捐赠支持"), self.view)
        self.donateSection = DonateSection(self.donateGroup)
        self.donateGroup.vBoxLayout.addWidget(self.donateSection)

        self.expandLayout.setSpacing(24)
        self.expandLayout.setContentsMargins(*PAGE_MARGINS)
        for w in (self.titleLabel, self.appearanceGroup, self.networkGroup, self.marketGroup, self.tradeGroup, self.dataGroup, self.aboutGroup, self.donateGroup):
            self.expandLayout.addWidget(w)

        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWidget(self.view)
        self.setWidgetResizable(True)
        self.enableTransparentBackground()

        cfg.themeChanged.connect(lambda t: setTheme(t, lazy=True))  # F17w：隐藏页面延迟到显示时再套样式
        self.colorCard.colorChanged.connect(setThemeColor)
